"""Trace Logic: one activity, its predecessors on the left, its successors on the right.

``logic_graph_data`` places the activities and words their changes; ``logic_graph.js`` and
``logic_graph.css`` draw them as a Streamlit component (app/base/ui.py: LOGIC_GRAPH). Encoding:
- One box per layer, nearest the task first; a card on the longest path carries the Gantt's amber line.
- A link's line and label say what happened to it: added, deleted, changed; thick where it drives.
- A gain or a loss is written with its sign, as in the changelog: a later date reads negative.

As for the Gantt, schedule text reaches the browser only as data and is written with textContent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from .dates import day_text, span_text
from .gantt import DARK_PALETTE, PALETTE, categorise, component_assets
from .gantt_logic import LINK_COLOURS

CARD_PX = (240, 88)  # width, height of an activity's card
GAP_PX = (130, 16)  # between two columns (the links and their labels), between two cards
FOLD_PX = CARD_PX[0] + GAP_PX[1]  # between two columns of one level
COLUMN_CARDS = 12  # the cards of one column, at least, before a level is folded
PAGE_SHAPE = 1.6  # width over height of the page a folded level is meant to fill
HEAD_PX = 44  # the column headings
MAX_LAYERS = 6  # links followed from the task on each side, at most
CARD_LINES = 2  # changes written on a card; the others are in its tooltip
# what a card says first: the changelog's categories, in this order; a start mostly repeats its finish, so it
# comes after them all
CATEGORY_RANK = {name: rank for rank, name in enumerate(["Scope", "Dates", "Float", "Constraints", "Durations"])}
SIGNED = ["Dates", "Float"]  # categories whose negative change is a loss
LOSSES = ["became critical"]
GAINS = ["no longer critical"]


def logic_graph_data(
    nodes: pd.DataFrame,
    links: pd.DataFrame,
    changes: pd.DataFrame,
    since: str,
    by_update: dict | None = None,
    layers: tuple[int, int] = (1, 1),
    previous: str = "",
) -> dict:
    """Return the component's data, plain JSON values, from the fields of ``analysis.updates.logic_graph.LogicGraph``.

    ``since``: the date of the update compared with, "" when there is none. ``by_update``: the series seen
    from the task, ``{"updates": status dates, "states": analysis.updates.logic_history.change_by_update, "task":
    analysis.updates.logic_history.task_by_update}``; without it the cards have no cell per update and there is no
    history. ``layers``: the links followed before and after the task, as the steppers show them. ``previous``: the
    name of the task traced before this one, "" for the first.
    """
    by_update = by_update or {"updates": [], "states": {}, "task": None}
    nodes = nodes.assign(category=categorise(nodes)).set_index("task_code", drop=False)
    levels = _columns(nodes, links)
    layout = _layout(levels)
    cards = [
        _card(nodes.loc[code], changes[changes["task_code"] == code])
        | dict(zip("xy", layout.places[code], strict=True))
        | {"strip": by_update["states"].get(code, [])}
        for codes in levels.values()
        for code in codes
    ]
    return {
        "nodes": cards,
        "links": [_link(link) for link in links.itertuples()],
        "columns": [
            {"x": left, "width": width, "title": _heading(level, len(levels[level]))}
            for level, (left, width) in layout.boxes.items()
        ],
        "size": layout.size,
        "card": list(CARD_PX),
        "palette": PALETTE,
        "darkPalette": DARK_PALETTE,
        "linkColours": LINK_COLOURS,
        "since": since,
        "updates": [day_text(date) for date in by_update["updates"]],
        "byUpdate": _task_columns(by_update["task"]),
        "layers": list(layers),
        "maxLayers": MAX_LAYERS,
        "previous": previous,
    }


def _number(value, pattern: str) -> str:
    return "–" if value is None or pd.isna(value) else pattern.format(value)


def _task_columns(task: pd.DataFrame | None) -> list[dict]:
    """Return the task in each update holding it (``logic_history.task_by_update``), as the history writes it."""
    if task is None:
        return []
    columns = []
    for row in task.to_dict("records"):
        variance_wd = row["finish_variance_wd"]
        counts = [row["links_added"], row["links_deleted"], row["links_changed"]]
        columns.append(
            {
                "index": int(row["snapshot_idx"]),
                "finish": day_text(row["finish"]),
                "variance": _variance_text(variance_wd),
                "tone": _signed_tone(None if pd.isna(variance_wd) else round(variance_wd)),
                "remaining": _number(row["remaining_d"], "{:.0f} wd"),
                "float": _number(row["total_float_d"], "{:.0f} wd"),
                "isNegative": bool(pd.notna(row["total_float_d"]) and row["total_float_d"] < 0),
                "path": _path_text(row["on_longest_path"], row["is_critical"]),
                "links": [0 if count is None or pd.isna(count) else int(count) for count in counts],
                "linkChanges": [_link_words(pair) | {"change": pair.change} for pair in row["link_changes"]],
            }
        )
    return columns


def _variance_text(variance_wd) -> str:
    """Return a variance to the working day, with its sign; "0 wd" for none, a dash for a blank."""
    if variance_wd is None or pd.isna(variance_wd):
        return "–"
    return f"{round(variance_wd):+d} wd" if round(variance_wd) else "0 wd"


def _is_true(value) -> bool:
    """Return whether a flag is set: a blank (an activity of another project) is not."""
    return bool(pd.notna(value) and value)


def _path_text(on_longest_path, is_critical) -> str:
    if _is_true(on_longest_path):
        return "longest path"
    return "critical" if _is_true(is_critical) else "–"


def _signed_tone(value) -> str:
    """Return "loss" for a negative variance, "gain" for a positive one, "" for none or a blank."""
    if value is None or pd.isna(value) or not value:
        return ""
    return "loss" if value < 0 else "gain"


def _step(axis: int) -> int:
    """Return the distance between two levels (axis 0) or two cards of a column (axis 1), in px."""
    return CARD_PX[axis] + GAP_PX[axis]


@dataclass(frozen=True)
class _Layout:
    """Where everything stands, in px.

    ``places``: Task ID -> (x, y) of its card. ``boxes``: level -> (x, width) of its box. ``size``: the whole.
    """

    places: dict[str, tuple[float, float]]
    boxes: dict[int, tuple[int, int]]
    size: list[int]


def _layout(levels: dict[int, list[str]]) -> _Layout:
    """Place the levels left to right, each centred on the tallest.

    A level of more than COLUMN_CARDS tasks is folded into several columns side by side, the first ones
    nearest the task: eighty predecessors in one column would be read a tenth at a time.
    """
    rows = {level: _rows(len(codes)) for level, codes in levels.items()}
    tallest = max(min(rows[level], len(codes)) for level, codes in levels.items())
    places: dict[str, tuple[float, float]] = {}
    boxes, left = {}, 0
    for level, codes in levels.items():
        top = HEAD_PX + (tallest - min(rows[level], len(codes))) * _step(1) / 2
        for code, (column, row) in zip(codes, _cells(level, len(codes), rows[level]), strict=True):
            places[code] = (left + column * FOLD_PX, top + row * _step(1))
        width = math.ceil(len(codes) / rows[level]) * FOLD_PX - GAP_PX[1]
        boxes[level] = (left, width)
        left += width + GAP_PX[0]
    return _Layout(places, boxes, [left - GAP_PX[0], HEAD_PX + tallest * _step(1)])


def _cells(level: int, count: int, rows: int) -> list[tuple[int, int]]:
    """Return the (column, row) of each card of a level folded into columns of ``rows`` cards.

    The task is on the right of its predecessors: their columns are filled from the right.
    """
    cells = [divmod(index, rows) for index in range(count)]
    if level >= 0:
        return cells
    last_column = math.ceil(count / rows) - 1
    return [(last_column - column, row) for column, row in cells]


def _rows(count: int) -> int:
    """Return the cards per column of a level of ``count``: as wide as a page is, once it is folded."""
    return max(COLUMN_CARDS, math.ceil(math.sqrt(count * FOLD_PX / (_step(1) * PAGE_SHAPE))))


def _heading(level: int, count: int) -> str:
    """Return a level's title with how many tasks it holds: a tall one runs past the page."""
    if level == 0:
        return "Task"
    side = "Predecessors" if level < 0 else "Successors"
    return f"{side}, {count}" if abs(level) == 1 else f"{side}, level {abs(level)}, {count}"


def _columns(nodes: pd.DataFrame, links: pd.DataFrame) -> dict[int, list[str]]:
    """Return the activities of each level, left to right.

    Each stands beside the ones it is linked to in the column nearer the task, so that few links cross.
    """
    linked: dict[str, set[str]] = {}
    for predecessor, successor in zip(links["pred_code"], links["succ_code"], strict=True):
        linked.setdefault(predecessor, set()).add(successor)
        linked.setdefault(successor, set()).add(predecessor)
    columns: dict[int, list[str]] = {}
    for level in sorted(nodes["level"].unique(), key=abs):
        codes = nodes.index[nodes["level"] == level].tolist()
        nearer = columns.get(level - 1 if level > 0 else level + 1, [])
        columns[int(level)] = sorted(codes, key=lambda code: _mean_row(linked.get(code, set()), nearer))
    return dict(sorted(columns.items()))


def _mean_row(linked: set[str], column: list[str]) -> float:
    rows = [row for row, code in enumerate(column) if code in linked]
    return sum(rows) / len(rows) if rows else 0.0


def _short_float(total_float_d) -> str:
    """Return the float as a card writes it; "" for a completed task, which has none."""
    return "" if pd.isna(total_float_d) else f"{total_float_d:.0f} wd"


def _card(node: pd.Series, changes: pd.DataFrame) -> dict:
    lines = sorted((_change(change) for change in changes.itertuples()), key=lambda line: line["rank"])
    facts = [text for text in (_day("Finish", node["finish"]), _float_text(node["total_float_d"])) if text]
    total_float_d = node.get("total_float_d")
    rest = [
        _number(node.get("remaining_d"), "{:.0f} wd rem"),
        _number(node.get("pct_complete"), "{:.0f} %"),
        _text(node.get("wbs_l1")),
    ]
    return {
        "code": node["task_code"],
        "name": _text(node["task_name"]),
        "status": _text(node["status"]),
        "level": int(node["level"]),
        "state": node["state"],
        "category": None if node["state"] == "external" else node["category"],
        "facts": " · ".join(facts),
        "float": _short_float(total_float_d),
        "isNegative": bool(pd.notna(total_float_d) and total_float_d < 0),
        "isOnPath": _is_true(node.get("on_longest_path")),
        "dates": span_text(node.get("start"), node.get("finish")),
        "rest": " · ".join(text for text in rest if text and text != "–"),
        "changes": [{"text": line["text"], "detail": line["detail"], "tone": line["tone"]} for line in lines],
        "lines": CARD_LINES,
    }


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _day(label: str, date) -> str:
    return "" if pd.isna(date) else f"{label} {date:%d %b %Y}"


def _float_text(total_float_d) -> str:
    return "" if pd.isna(total_float_d) else f"TF {total_float_d:.1f}"


def _change(change) -> dict:
    """Return one row of the changelog: its short text, its values before and after, and whether it is a loss."""
    is_measured = pd.notna(change.delta)
    text = f"{change.field} {change.delta:+g} {change.unit}".strip() if is_measured else change.change
    detail = f"{change.before or '–'} → {change.after or '–'}" if change.before or change.after else ""
    is_ranked = change.category in CATEGORY_RANK and change.field != "start"
    rank = CATEGORY_RANK[change.category] if is_ranked else len(CATEGORY_RANK)
    return {"text": text, "detail": detail, "tone": _tone(change), "rank": rank}


def _tone(change) -> str:
    if change.change in LOSSES:
        return "loss"
    if change.change in GAINS:
        return "gain"
    if change.category in SIGNED and pd.notna(change.delta):
        return "loss" if change.delta < 0 else "gain"
    return ""


def _link_words(link) -> dict:
    """Return the ends of a link, what became of it, and its label, "before → after" when it changed."""
    state = {"": "unchanged", "added": "added", "deleted": "deleted"}.get(link.change, "changed")
    label = f"{link.before} → {link.after}" if state == "changed" else link.after or link.before
    return {
        "from": link.pred_code,
        "to": link.succ_code,
        "state": state,
        "label": {"added": "+ ", "deleted": "− "}.get(state, "") + label,
    }


def _known(flag) -> bool | None:
    """Return a driving flag as the page reads it: None is not known, not "not driving"."""
    return None if flag is None else bool(flag)


def _link(link) -> dict:
    """Return one link with whether it drives: in the newer update, in the older one when it is deleted.

    None: not known (``links_with_driving``), which the page does not write as "not driving".
    """
    words = _link_words(link)
    is_deleted = words["state"] == "deleted"
    drives = link.driving_before if is_deleted else link.driving
    shown = (link.after or link.before).split(", ")
    types = [[label[:2], _known(link.by_type[label[:2]][0 if is_deleted else 1])] for label in shown]
    return words | {
        "types": types,
        "driving": _known(drives),
        "drivingChange": _driving_change(link) if words["state"] in ("unchanged", "changed") else "",
    }


def _driving_change(link) -> str:
    if link.driving is None or link.driving_before is None or link.driving == link.driving_before:
        return ""
    return "now driving" if link.driving else "no longer driving"


def logic_graph_assets() -> dict[str, str]:
    """Return the component's markup, stylesheet and script (app/base/ui.py registers them once)."""
    return component_assets("logic_graph", helpers=["pan_zoom.js", "logic_graph_words.js", "logic_graph_cards.js"])
