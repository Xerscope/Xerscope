"""Gantt grouped by WBS, as in P6's Activities view: a tree grid on the left, the
timeline on the right, one row each, WBS rows folding open and closed in the browser.

Python builds the rows (``gantt_rows``) and the data (``gantt_data``); ``gantt.js``, its helpers
(GANTT_SCRIPTS) and ``gantt.css`` draw them as a Streamlit component (app/base/ui.py: GANTT). Encoding, as the
page's reading says it (analysis/readings.py):
- Full part of a bar = the % complete, the lighter part what is left; hatched = complete; red frame =
  negative total float. No colour says the float: open work is one grey, completed work a lighter one.
- Amber line under a bar = the longest path runs there; blue = the task picked with its driving chain.
- Thin grey line under a bar = the same activity in the comparison update or baseline.
- Diamonds = milestones. Thin bar = WBS summary.
- Dashed vertical line = data date; amber vertical line = forecast finish of the project or branch drawn.
  Links: viz/gantt_logic.py.

Schedule text (activity and WBS names come from the XER file) reaches the browser only as
the component's data, never in its markup, and the script writes it with the DOM property textContent.
Page colours and font follow the theme in the browser (gantt.css, --st-* variables).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from importlib.resources import files

import numpy as np
import pandas as pd

from ..analysis.schedule.wbs import ROOT
from ..config import DEFAULT_SETTINGS, Settings
from .gantt_logic import LINK_COLOURS, drawn_links, mark_path

# Bar colours of the light page. Open work is one neutral grey whatever its float (>= 3:1 on the page): the
# longest path is a line under the bar, a negative float a frame round it, a completed task hatched
# (gantt.css), so that each reads without its colour. The float category stays in the row's data.
PALETTE = {"Critical": "#8a877e", "Near critical": "#8a877e", "Normal": "#8a877e", "Complete": "#b9b6ad"}
# On the dark page the same, on anthracite (>= 3:1 for open work).
DARK_PALETTE = {"Critical": "#6e7986", "Near critical": "#6e7986", "Normal": "#6e7986", "Complete": "#454d57"}
CATEGORY_ORDER = ["Critical", "Near critical", "Normal", "Complete"]
ROW_PX = 26  # px per row; sent to the browser as rowPx, which gantt.js writes to --row for gantt.css
CHROME_PX = 144  # px of the toolbar, the header (70) and the legend around the rows
MIN_ROWS = 4  # rows the component is sized for at least: the "no activity" notice needs the room
# The scales the page offers, in the order of its control; gantt_time.js (SCALES) holds what each one is: its density
# in px per day and the units of its header. "project" fits the whole project in the width, the others scroll.
TIMESCALES = ("project", "quarter", "month", "week")
SPAN_PAD = pd.Timedelta(days=7)  # margin around the project in the window
ISO_MINUTE = "%Y-%m-%dT%H:%M"  # the date text gantt.js reads: date and time to the minute

# The tree grid's columns after the name: (row key, header, kind). "number" is right-aligned as sent,
# "date" shows the day of the row's ISO_MINUTE text. A WBS row has no original or remaining duration.
GRID_COLUMNS = [  # two only, so that the names are read: the start and the % complete are in the sheet and the tooltip
    ("float_d", "Float (wd)", "number"),
    ("finish", "Finish", "date"),
]
ACTIVITIES_COLUMNS = [
    ("original_d", "Original (wd)", "number"),
    ("remaining_d", "Remaining (wd)", "number"),
    ("pct", "% complete", "number"),
    ("start", "Start", "date"),
    ("finish", "Finish", "date"),
    ("float_d", "Total float (wd)", "number"),
]


def categorise(tasks: pd.DataFrame, settings: Settings = DEFAULT_SETTINGS) -> pd.Series:
    """The category of each task, one of ``CATEGORY_ORDER``: complete first, then critical, then
    near critical (total float within ``settings.near_critical_float_days``), else normal."""
    total_float_d = tasks["total_float_d"]
    categories = np.select(
        [tasks["is_complete"], tasks["is_critical"], total_float_d <= settings.near_critical_float_days],
        ["Complete", "Critical", "Near critical"],
        default="Normal",
    )
    return pd.Series(categories, index=tasks.index)


def open_row_ids(
    rows: list[dict],
    nodes: pd.DataFrame,
    branch_ids: set[str],
    focus: str,
    picked_wbs_id: str | None = None,
    filtering: bool = False,
) -> set[str]:
    """The WBS rows drawn open (``"w:<wbs_id>"``): every WBS row of ``rows`` when a filter is on,
    so each match shows; otherwise the node in ``focus`` alone. With a picked activity, also the
    nodes from its own (``picked_wbs_id``) up to the top, those of the branch drawn: its row shows
    and is scrolled to."""
    open_ids = {row["id"] for row in rows if row["kind"] == "wbs"} if filtering else {f"w:{focus}"}
    if picked_wbs_id is not None:
        chain = nodes.loc[nodes["wbs_id"] == picked_wbs_id, "ancestors"]
        ancestors = chain.iloc[0] if len(chain) else []
        open_ids |= {f"w:{ancestor}" for ancestor in ancestors if ancestor in branch_ids}
    return open_ids


def _iso_text(value) -> str | None:
    """One date as ``ISO_MINUTE`` text, None when it is missing."""
    return None if value is None or pd.isna(value) else pd.Timestamp(value).strftime(ISO_MINUTE)


def _rounded_number(value) -> float | None:
    """One number rounded to one decimal, None when it is missing or not finite."""
    return None if value is None or pd.isna(value) or not math.isfinite(float(value)) else round(float(value), 1)


# The column forms below are not ``_iso_text`` and ``_rounded_number`` mapped over a column:
# the pandas methods are faster on thousands of activities, and numpy rounds half-way values
# (2.675 to 2 decimals) differently from ``round``, so the rows would change.


def _iso_text_column(dates: pd.Series) -> list[str | None]:
    """A column of dates as ``ISO_MINUTE`` text, None where a date is missing."""
    text = dates.dt.strftime(ISO_MINUTE).tolist()
    return [value if isinstance(value, str) else None for value in text]  # NaT is not a string


def _rounded_number_column(values: pd.Series) -> list[float | None]:
    """A column of numbers rounded to one decimal, None where one is missing or not finite."""
    rounded = pd.to_numeric(values, errors="coerce").astype(float).round(1).tolist()
    return [value if math.isfinite(value) else None for value in rounded]  # NaN and inf are not JSON


def _compare_columns(activities: pd.DataFrame, compare: pd.DataFrame | None, snapshot) -> pd.DataFrame:
    """Comparison start / finish and the finish shift (working days of each activity's calendar):
    comparison finish minus finish, so an activity finishing later than the comparison reads negative."""
    if compare is None or compare.empty:
        return activities.assign(cmp_start=pd.NaT, cmp_finish=pd.NaT, shift_wd=np.nan)
    comparison = compare.drop_duplicates("task_code").set_index("task_code")[["start", "finish"]]
    activities = activities.assign(
        cmp_start=activities["task_code"].map(comparison["start"]),
        cmp_finish=activities["task_code"].map(comparison["finish"]),
    )
    if snapshot is None:
        return activities.assign(shift_wd=np.nan)
    # 0.0 - x, not -x: an activity that did not move stays 0.0 and never reads -0.0
    working_days = snapshot.working_days(activities["clndr_id"], activities["cmp_finish"], activities["finish"])
    return activities.assign(shift_wd=0.0 - working_days)


def _wbs_row(node, top: str, top_depth: int, shown: set[str]) -> dict:
    """The row of one WBS node (a roll-up row of ``analysis.schedule.wbs.rollup``) for the component."""
    parent = None if node.wbs_id == top else (node.parent if node.depth > 1 else ROOT)
    return {
        "id": f"w:{node.wbs_id}",
        "parent": f"w:{parent}" if parent in shown else None,
        "depth": int(node.depth) - top_depth,
        "kind": "wbs",
        "code": "" if node.wbs_id == ROOT else str(node.wbs_code),
        "name": str(node.label if node.wbs_id == ROOT else node.wbs_name),
        "start": _iso_text(node.start),
        "finish": _iso_text(node.finish),
        "pct": _rounded_number(node.pct_complete),
        "float_d": _rounded_number(node.min_float_d),
        "shift_wd": _rounded_number(node.finish_variance_wd),
        "activities": int(node.activities),
    }


def _task_rows(activities: pd.DataFrame) -> list[dict]:
    """Activity rows, built column by column (one pass, not one pandas lookup per cell)."""
    milestone = [
        ("start" if start else "finish") if is_milestone else None
        for start, is_milestone in zip(activities["is_start_milestone"], activities["is_milestone"], strict=True)
    ]
    columns = {
        "id": ("a:" + activities["task_code"].astype(str)).tolist(),
        "parent": ("w:" + activities["node"].astype(str)).tolist(),
        "kind": ["task"] * len(activities),
        "code": activities["task_code"].astype(str).tolist(),
        "name": activities["task_name"].astype(str).tolist(),
        "start": _iso_text_column(activities["start"]),
        "finish": _iso_text_column(activities["finish"]),
        "cmp_start": _iso_text_column(activities["cmp_start"]),
        "cmp_finish": _iso_text_column(activities["cmp_finish"]),
        "category": activities["category"].tolist(),
        "milestone": milestone,
        "status": activities["status"].astype(str).tolist(),
        "pct": _rounded_number_column(activities["pct_complete"]),
        "float_d": _rounded_number_column(activities["total_float_d"]),
        "original_d": _rounded_number_column(activities["original_d"]),
        "remaining_d": _rounded_number_column(activities["remaining_d"]),
        "shift_wd": _rounded_number_column(activities["shift_wd"]),
    }
    return [dict(zip(columns, values, strict=True)) for values in zip(*columns.values(), strict=True)]


def _used_wbs_ids(wbs_ids, ancestors: pd.Series, shown: set[str]) -> set[str]:
    """The WBS nodes with an activity below them: each of ``wbs_ids`` and its ancestors in ``shown``."""
    used: set[str] = set()
    for wbs_id in wbs_ids:
        used |= {ancestor for ancestor in ancestors.get(wbs_id, [wbs_id]) if ancestor in shown}
    return used


def gantt_rows(
    tasks: pd.DataFrame,
    nodes: pd.DataFrame,
    *,
    compare: pd.DataFrame | None = None,
    snapshot=None,
    keep_empty: bool = True,
) -> list[dict]:
    """One row per WBS node, each followed by its own activities, in P6 order.

    ``nodes`` is analysis.schedule.wbs.rollup output for the branch to draw, its first row the
    branch's top node; ``tasks`` the activities to draw, with a ``category`` column.
    Activities on a node outside ``nodes`` go under the top node. ``keep_empty`` False
    drops WBS rows with no activity below them (a filter is on). WBS rows carry the
    roll-up of every activity below them, filtered or not, and the finish variance
    against the baseline; activity rows the finish shift against ``compare``.
    """
    shown = set(nodes["wbs_id"])
    top, top_depth = nodes["wbs_id"].iloc[0], int(nodes["depth"].iloc[0])
    drawn = tasks.assign(node=tasks["wbs_id"].where(tasks["wbs_id"].isin(shown), top))
    drawn = _compare_columns(drawn, compare, snapshot).sort_values(["start", "task_code"], na_position="last")
    ancestors = nodes.set_index("wbs_id")["ancestors"]
    used = _used_wbs_ids(drawn["node"].unique(), ancestors, shown)
    by_node: dict[str, list[dict]] = {}
    for row, wbs_id in zip(_task_rows(drawn), drawn["node"], strict=True):
        by_node.setdefault(wbs_id, []).append(row)
    rows = []
    for node in nodes.itertuples():
        if not keep_empty and node.wbs_id not in used:
            continue
        rows.append(_wbs_row(node, top, top_depth, shown))
        depth = int(node.depth) - top_depth + 1
        for row in by_node.get(node.wbs_id, []):
            row["depth"] = depth
            rows.append(row)
    return rows


def _row_dates(rows: list[dict], keys: tuple[str, ...]) -> list[str]:
    """The dates ``rows`` hold under ``keys``, blank ones left out."""
    values = []
    for row in rows:
        values += [row.get(key) for key in keys]
    return [value for value in values if value]


def _window(rows: list[dict], span) -> tuple[pd.Timestamp, pd.Timestamp]:
    """The project's window, ``SPAN_PAD`` before and after: ``span`` (start, finish) when it has a start, else
    the earliest start and the latest finish of ``rows``; widened to the comparison dates of the rows."""
    has_span = span is not None and not pd.isna(span[0])
    edges = list(span) if has_span else _row_dates(rows, ("start", "finish"))
    dates = pd.to_datetime(edges + _row_dates(rows, ("cmp_start", "cmp_finish")))
    return (dates.min() - SPAN_PAD, dates.max() + SPAN_PAD) if len(dates) else (pd.Timestamp.now(),) * 2


def _known_timescale(timescale: str) -> str:
    """``timescale``, refused when it is not one of ``TIMESCALES``."""
    if timescale not in TIMESCALES:
        raise ValueError(f"timescale {timescale!r} is not one of {TIMESCALES}")
    return timescale


def visible_rows(rows: list[dict], open_ids: set[str]) -> int:
    """How many rows the component draws with ``open_ids`` open (gantt.js: visibleRows)."""
    shown: set[str] = set()
    for row in rows:
        if row["parent"] is None or (row["parent"] in shown and row["parent"] in open_ids):
            shown.add(row["id"])
    return len(shown)


def fitted_height(rows: list[dict], open_ids: set[str], height: int) -> int:
    """``height`` at most, less when the rows drawn need less: no blank space under a short tree.
    Branches the viewer opens in the browser scroll inside."""
    return min(height, CHROME_PX + ROW_PX * max(MIN_ROWS, visible_rows(rows, open_ids)))


def _rows_and_links(rows: list[dict], links: pd.DataFrame | None, is_held: bool) -> dict:
    """The rows and links to send: none when the browser holds the ``drawing`` they belong to (it asks for
    them, trigger "missing", when it has not)."""
    if is_held:
        return {"rows": None, "links": []}
    return {"rows": rows, "links": [] if links is None else drawn_links(rows, links)}


def gantt_data(
    rows: list[dict],
    *,
    links: pd.DataFrame | None = None,
    path: dict[str, str] | None = None,
    task: dict | None = None,
    data_date: pd.Timestamp | None = None,
    span: tuple[pd.Timestamp, pd.Timestamp] | None = None,
    timescale: str = "month",
    open_ids: set[str] | None = None,
    selected: str | None = None,
    sequence: Collection[str] = (),
    compare_label: str = "",
    height: int = 640,
    open_epoch: int = 0,
    columns: list[tuple[str, str, str]] | None = None,
    timeline: bool = True,
    logic_since: str = "",
    logic_request: int = 0,
    level_bands: bool = False,
    drawing: str = "",
    is_held: bool = False,
) -> dict:
    """The component's data: rows, links, window and options, all plain JSON values.

    ``links``, ``path``: ``analysis.updates.relationship_changes.RelationshipChanges`` (no link drawn without them);
    ``logic_since``: the update they are compared with; ``task``: ``task_sheet.task_sheet`` of the one picked;
    ``logic_request``: not 0 when the links are awaited; the chart asks for them once (trigger "logic").
    ``sequence``: the row ids highlighted until a task is picked.
    ``height``: the most the component takes; the browser then fits the rows it draws. ``open_ids``: the rows
    drawn open (default: the top one); ``open_epoch`` changes when the page computes them again, and the
    browser drops the ones it kept. ``span`` (start, finish) and the comparison dates of ``rows`` give
    ``projectWindow``, the window of every ``timescale`` (``TIMESCALES``); another raises ``ValueError``.
    ``columns``: the grid's, after the name (default ``GRID_COLUMNS``).
    ``timeline`` False draws the grid alone; ``level_bands`` shades each WBS row by its level, as P6.
    """
    if path is not None:
        mark_path(rows, path)
    window = _window(rows, span)
    open_rows = open_ids if open_ids is not None else {row["id"] for row in rows[:1]}
    payload = {
        "drawing": drawing,
        **_rows_and_links(rows, links, is_held),
        "hasLogic": links is not None,
        "isDrivingKnown": links is not None and bool(links["driving"].notna().any()),
        "hasP6Driving": links is not None and bool(links["driving_on_p6_dates"].notna().any()),
        "linkColours": LINK_COLOURS,
        "logicSince": logic_since,
        "isLogicPending": bool(logic_request),
        "logicRequest": logic_request,
        "task": task,
        "dataDate": _iso_text(data_date),
        "projectWindow": [_iso_text(window[0]), _iso_text(window[1])],
        "timescale": _known_timescale(timescale),
        "palette": PALETTE,
        "darkPalette": DARK_PALETTE,
        "open": sorted(open_rows),
        "selected": selected,
        "sequence": list(sequence),
        "compareLabel": compare_label,
        "height": fitted_height(rows, set(open_rows), height),
        "maxHeight": height,
        "rowPx": ROW_PX,
        "openEpoch": open_epoch,
        "columns": [{"key": key, "label": label, "kind": kind} for key, label, kind in columns or GRID_COLUMNS],
        "timeline": timeline,
        "levelBands": level_bands,
    }
    return payload


# what every component of this folder is written with, then the parts of the Gantt; each file says what it does
SHARED_SCRIPTS = ["dom.js", "page_cover.js", "trace_request.js", "long_press.js"]
GANTT_SCRIPTS = [
    "gantt_logic.js",
    "gantt_time.js",
    "gantt_bars.js",
    "gantt_overview.js",
    "gantt_splitter.js",
    "gantt_keys.js",
    "gantt_columns.js",
    "gantt_side.js",
    "gantt_bar.js",
    "gantt_tip.js",
    "gantt_links.js",
]


def gantt_assets() -> dict[str, str]:
    """The component's markup, stylesheet and script (app/base/ui.py registers them once)."""
    return component_assets("gantt", helpers=GANTT_SCRIPTS)


def component_assets(name: str, helpers: Sequence[str] = ()) -> dict[str, str]:
    """The markup, stylesheet and script of the component ``name``: the shared parts, then its own.

    Streamlit takes one script per component: the shared functions, those of ``helpers`` and the component
    are put one after the other in one module. The markup is the element drawn in and the dialog that
    covers the page with it (page_cover.js).
    """
    folder = files(__package__)

    def joined(names: Sequence[str]) -> str:
        return "\n".join(folder.joinpath(name).read_text(encoding="utf-8") for name in names)

    return {
        "html": f'<div id="{name}"></div><dialog class="cover"></dialog>',
        "css": joined(["theme.css", "page_cover.css", f"{name}.css"]),
        "js": joined([*SHARED_SCRIPTS, *helpers, f"{name}.js"]),
    }
