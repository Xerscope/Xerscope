"""The sheet beside the Gantt: the task picked, all its predecessors and successors (``gantt_side.js`` draws it)."""

from __future__ import annotations

import pandas as pd

from .dates import day_text, span_text

PREDECESSOR, SUCCESSOR = "Predecessor", "Successor"


def task_sheet(task: pd.Series, links: pd.DataFrame, updates: int) -> dict:
    """Return the sheet of ``task`` (a row of the update's tasks), all plain JSON values.

    ``links``: ``app.page.activity_details.logic``, one row per relationship, none left out. ``updates``: how many
    updates its history can cover.
    """
    total_float_d = task["total_float_d"]
    return {
        "code": task["task_code"],
        "name": task["task_name"],
        "when": f"{span_text(task['start'], task['finish'])}, {_done_text(task['pct_complete'])}",
        "float": "" if pd.isna(total_float_d) else f"Total float {total_float_d:.0f} wd",
        "isNegative": bool(pd.notna(total_float_d) and total_float_d < 0),
        "predecessors": _neighbours(links, PREDECESSOR),
        "successors": _neighbours(links, SUCCESSOR),
        "updates": updates,
    }


def _done_text(pct_complete: float) -> str:
    return "progress not known" if pd.isna(pct_complete) else f"{pct_complete:.0f} % done"


def _neighbours(links: pd.DataFrame, side: str) -> list[dict]:
    """Return the tasks on one side, the driving relationships first, then by date."""
    rows = links[links["relationship"] == side]
    drives = rows["driving_link"].eq(True)
    rows = rows.assign(is_driving=drives).sort_values(["is_driving", "finish"], ascending=[False, True], kind="stable")
    return [_neighbour(row) for row in rows.to_dict("records")]


def _neighbour(row: dict) -> dict:
    is_in_update = isinstance(row["task_name"], str)
    is_done = row["status"] == "Complete"
    when = f"done {day_text(row['finish'])}" if is_done else span_text(row["start"], row["finish"])
    return {
        "code": row["task_code"],
        "name": row["task_name"] if is_in_update else "",
        "when": when if is_in_update else "another project",
        "relation": row["link type"] + (f"{row['lag_d']:+g}d" if row["lag_d"] else ""),
        "isDriving": bool(row["is_driving"]),
        "isInUpdate": is_in_update,
    }
