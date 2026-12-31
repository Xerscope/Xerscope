"""The recalculated dates beside the ones P6 stored in the file, value by value.

Example: P6 stored an early finish on Tuesday 17:00 and the engine gives Wednesday 17:00: ``gap_hr`` is 8 (one
working day) and ``agree`` is False.
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from ....xer import Snapshot
from ....xer.calendar import TimeAxis
from ....xer.model import axis_date_range
from .engine import schedule
from .network.recalculation import CalendarAxes
from .results import Schedule

# (recalculated column, column of the file)
FIELDS = [
    ("es", "early_start_date"),
    ("ef", "early_end_date"),
    ("ls", "late_start_date"),
    ("lf", "late_end_date"),
    ("tf_hr", "total_float_hr_cnt"),
    ("ff_hr", "free_float_hr_cnt"),
]
ASSIGNMENT_FIELDS = [
    ("restart", "restart_date"),
    ("reend", "reend_date"),
    ("rem_late_start", "rem_late_start_date"),
    ("rem_late_end", "rem_late_end_date"),
]


def compare_with_stored(snapshot: Snapshot, recomputed: Schedule | None = None) -> pd.DataFrame:
    """Return one row per open activity and field: what P6 stored, what the engine gives, the gap.

    ``agree`` needs the exact clock time. ``gap_hr`` is in working hours of the activity's calendar: 0 without
    ``agree`` is the same instant shown differently (Wednesday 17:00 and Thursday 08:00). For work under way
    P6 stores its remaining start as its early start.

    Against the plain recalculation (the default) the table is held on the snapshot, as ``schedule`` holds it.
    Each call returns its own copy.
    """
    return _held_on_snapshot(snapshot, recomputed, "_xs_comparison", _comparison)


def compare_assignments(snapshot: Snapshot, recomputed: Schedule | None = None) -> pd.DataFrame:
    """Return one row per open assignment and date: what P6 stored, what the engine gives, the gap.

    Held on the snapshot as ``compare_with_stored`` is.
    """
    return _held_on_snapshot(snapshot, recomputed, "_xs_assignment_comparison", _assignment_comparison)


def _held_on_snapshot(snapshot: Snapshot, recomputed: Schedule | None, attribute: str, build: Callable) -> pd.DataFrame:
    """Return a copy of the table held for the plain recalculation; for another one, a table built anew."""
    recomputed = schedule(snapshot) if recomputed is None else recomputed
    if not recomputed.plain:
        return build(snapshot, recomputed)
    held = getattr(snapshot, attribute, None)
    if held is None:
        held = build(snapshot, recomputed)
        object.__setattr__(snapshot, attribute, held)
    return held.copy()


# --- the two tables ------------------------------------------------------------------------------------------
# They read whole columns: one DataFrame lookup per value cost more than the comparison itself (30,000
# activities: 6.4 s by cell, 0.4 s by column).


def _comparison(snapshot: Snapshot, recomputed: Schedule) -> pd.DataFrame:
    activities = snapshot.by_code.loc[recomputed.frame.index]
    is_compared = ~((activities["status_code"] == "TK_Complete") | activities["is_loe"])
    activities, computed = activities[is_compared], recomputed.frame[is_compared]
    is_under_way = activities["status_code"] == "TK_Active"
    computed = computed.assign(es=computed["remaining_start"].where(is_under_way, computed["es"]))
    axes = CalendarAxes(snapshot, *axis_date_range(snapshot))
    axis_of_row = [axes.of(clndr_id) for clndr_id in activities["clndr_id"]]
    tables = [
        _compared_field(
            activities.index, axis_of_row, name, _column(activities, name), computed[computed_name].tolist()
        )
        for computed_name, name in FIELDS
    ]
    rows = [row for rows_of_activity in zip(*tables, strict=True) for row in rows_of_activity]
    return pd.DataFrame(rows, columns=["task_code", "field", "stored", "computed", "gap_hr", "agree"])


def _assignment_comparison(snapshot: Snapshot, recomputed: Schedule) -> pd.DataFrame:
    computed = recomputed.assignments
    columns = ["taskrsrc_id", "task_code", "rsrc", "field", "stored", "computed", "gap_hr", "agree"]
    if snapshot.assignments.empty or computed.empty:
        return pd.DataFrame(columns=columns)
    stored = snapshot.assignments.assign(taskrsrc_id=snapshot.assignments["taskrsrc_id"].astype(str))
    stored = stored.drop_duplicates("taskrsrc_id").set_index("taskrsrc_id").loc[computed["taskrsrc_id"]]
    axes = CalendarAxes(snapshot, *axis_date_range(snapshot))
    axis_of_row = [axes.of(clndr_id) for clndr_id in snapshot.by_code["clndr_id"].loc[computed["task_code"]]]
    tables = [
        _compared_field(
            computed["task_code"], axis_of_row, name, stored[name].tolist(), computed[computed_name].tolist()
        )
        for computed_name, name in ASSIGNMENT_FIELDS
    ]
    assignments = zip(
        computed["taskrsrc_id"].tolist(), computed["rsrc"].tolist(), zip(*tables, strict=True), strict=True
    )
    rows = [
        {"taskrsrc_id": taskrsrc_id, "rsrc": rsrc, **row}
        for taskrsrc_id, rsrc, rows_of_assignment in assignments
        for row in rows_of_assignment
    ]
    return pd.DataFrame(rows, columns=columns)


def _column(table: pd.DataFrame, name: str) -> list:
    """Return the values of a column of the file, None on every row when the file does not have it."""
    return table[name].tolist() if name in table else [None] * len(table)


def _compared_field(codes, axis_of_row: list[TimeAxis], name: str, stored: list, computed: list) -> list[dict]:
    """Return one row per activity (or assignment) for one field."""
    compare = _compared_hours if name.endswith("_hr_cnt") else _compared_dates
    rows = []
    for code, axis, before, after in zip(codes, axis_of_row, stored, computed, strict=True):
        is_missing = before is None or pd.isna(before) or after is None or pd.isna(after)
        gap_hr, agree = (None, False) if is_missing else compare(axis, before, after)
        rows.append(
            {"task_code": code, "field": name, "stored": before, "computed": after, "gap_hr": gap_hr, "agree": agree}
        )
    return rows


def _compared_hours(_axis: TimeAxis, stored, computed) -> tuple[float, bool]:
    gap_hr = round(float(computed) - float(stored), 2)
    return gap_hr, gap_hr == 0


def _compared_dates(axis: TimeAxis, stored, computed) -> tuple[float, bool]:
    return axis.between(stored, computed) / 60, pd.Timestamp(stored) == pd.Timestamp(computed)
