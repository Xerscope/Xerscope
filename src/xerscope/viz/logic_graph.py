"""The logic explorer: one activity, its predecessors on the left, its successors on the right.

``logic_graph_data`` places the activities and words their changes; ``logic_graph.js`` and
``logic_graph.css`` draw them as a Streamlit component (app/ui.py: LOGIC_GRAPH). Encoding:
- One column per level, nearest the task first; the stripe of a card is its float category, as in the Gantt.
- A link's line and label say what happened to it: added, deleted, changed; thick where it drives.
- A gain or a loss is written with its sign, as in the changelog: a later date reads negative.

As for the Gantt, schedule text reaches the browser only as data and is written with textContent.
"""

from __future__ import annotations

import pandas as pd

from .gantt import DARK_PALETTE, PALETTE, categorise, component_assets
from .gantt_logic import LINK_COLOURS

CARD_PX = (212, 92)  # width, height of an activity's card
GAP_PX = (132, 16)  # between two columns (the links and their labels), between two cards
HEAD_PX = 34  # the column headings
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
    hidden: dict[int, int],
    since: str,
    by_update: dict | None = None,
    layers: tuple[int, int] = (1, 1),
) -> dict:
    """Return the component's data, all plain JSON values, from the fields of ``analysis.logic_graph.LogicGraph``.

    ``since``: the date of the update compared with, "" when there is none. ``by_update``: the series seen
    from the task, ``{"updates": status dates, "states": analysis.logic_history.change_by_update, "task":
    analysis.logic_history.task_by_update}``; without it the cards have no strip and the drawer no table.
    ``layers``: the links followed before and after the task, as the drawer's steppers show them.
    """
    by_update = by_update or {"updates": [], "states": {}, "task": None}
    nodes = nodes.assign(category=categorise(nodes)).set_index("task_code", drop=False)
    columns = _columns(nodes, links)
    tallest = max(len(codes) for codes in columns.values())
    left = min(columns)
    cards = []
    for level, codes in columns.items():
        top = HEAD_PX + (tallest - len(codes)) * _step(1) / 2  # each column centred on the tallest
        for row, code in enumerate(codes):
            cards.append(
                _card(nodes.loc[code], changes[changes["task_code"] == code])
                | {"x": (level - left) * _step(0), "y": top + row * _step(1)}
                | {"strip": by_update["states"].get(code, [])}
            )
    return {
        "nodes": cards,
        "links": [_link(link) for link in links.itertuples()],
        "columns": [
            {"x": (level - left) * _step(0), "title": _heading(level), "hidden": hidden.get(level, 0)}
            for level in columns
        ],
        "size": [len(columns) * _step(0) - GAP_PX[0], HEAD_PX + tallest * _step(1)],
        "card": list(CARD_PX),
        "palette": PALETTE,
        "darkPalette": DARK_PALETTE,
        "linkColours": LINK_COLOURS,
        "since": since,
        "updates": [_short_day(date) for date in by_update["updates"]],
        "byUpdate": _task_columns(by_update["task"]),
        "layers": list(layers),
        "maxLayers": MAX_LAYERS,
    }


def _short_day(date) -> str:
    return "–" if pd.isna(date) else f"{date:%d %b %y}".lstrip("0")


def _number(value, pattern: str) -> str:
    return "–" if value is None or pd.isna(value) else pattern.format(value)


def _task_columns(task: pd.DataFrame | None) -> list[dict]:
    """Return the task in each update holding it (``logic_history.task_by_update``), as the drawer's table writes it."""
    if task is None:
        return []
    columns = []
    for row in task.to_dict("records"):
        variance_wd = row["finish_variance_wd"]
        counts = [row["links_added"], row["links_deleted"], row["links_changed"]]
        columns.append(
            {
                "index": int(row["snapshot_idx"]),
                "finish": _short_day(row["finish"]),
                "variance": _variance_text(variance_wd),
                "tone": _signed_tone(None if pd.isna(variance_wd) else round(variance_wd)),
                "remaining": _number(row["remaining_d"], "{:.0f} wd"),
                "float": _number(row["total_float_d"], "{:.0f} wd"),
                "isNegative": bool(pd.notna(row["total_float_d"]) and row["total_float_d"] < 0),
                "path": _path_text(row["on_longest_path"], row["is_critical"]),
                "links": [0 if count is None or pd.isna(count) else int(count) for count in counts],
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
    """Return the distance between two columns (axis 0) or two cards of a column (axis 1), in px."""
    return CARD_PX[axis] + GAP_PX[axis]


def _heading(level: int) -> str:
    if level == 0:
        return "Task"
    side = "Predecessors" if level < 0 else "Successors"
    return side if abs(level) == 1 else f"{side} · level {abs(level)}"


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
        "float": _number(total_float_d, "TF {:.0f}"),
        "isNegative": bool(pd.notna(total_float_d) and total_float_d < 0),
        "isOnPath": _is_true(node.get("on_longest_path")),
        "dates": f"{_short_day(node.get('start'))} → {_short_day(node.get('finish'))}",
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


def _link(link) -> dict:
    """Return one link: its label, "before → after" when it changed, and whether it drives.

    The driving flag is the newer update's, the older one's when the link is deleted.
    """
    state = {"": "unchanged", "added": "added", "deleted": "deleted"}.get(link.change, "changed")
    label = f"{link.before} → {link.after}" if state == "changed" else link.after or link.before
    drives = link.driving_before if state == "deleted" else link.driving
    return {
        "from": link.pred_code,
        "to": link.succ_code,
        "state": state,
        "label": {"added": "+ ", "deleted": "− "}.get(state, "") + label,
        "driving": bool(drives),
        "drivingChange": _driving_change(link) if state in ("unchanged", "changed") else "",
    }


def _driving_change(link) -> str:
    if link.driving is None or link.driving_before is None or link.driving == link.driving_before:
        return ""
    return "now driving" if link.driving else "no longer driving"


def logic_graph_assets() -> dict[str, str]:
    """Return the component's markup, stylesheet and script (app/ui.py registers them once)."""
    return component_assets("logic_graph", element_id="logic")
