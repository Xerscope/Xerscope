"""The budgeted cost of each baseline activity, and its assignments with their dates.

The budgeted cost is P6's "Budget At Completion" cost: the sum of ``TASKRSRC.target_cost`` of the
activity's assignments, every resource type, plus that of ``PROJCOST.target_cost`` of its expenses. The
assignments are kept one by one for the planned value cost, which spreads each over its own dates.
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ....xer.model import to_number
from .activity_rows import Dates

ASSIGNMENT_COST_COLS = ["task_code", "cost", "start", "finish", "clndr_id", "curve", "labor", "labor_hr"]


def assignment_cost_rows(snapshot: Snapshot, rows: pd.DataFrame, ev_basis: str) -> pd.DataFrame:
    """Return the assignments of the activities of ``rows``, with their cost, dates and calendar.

    ``curve``: the assignment names a resource curve (``curv_id``), which is not modelled. ``labor``:
    it is labour (labour resource or role, as ``xer.model._labor_hours``); ``labor_hr``: its
    ``target_qty``. A blank date takes the activity's ``ev_start`` / ``ev_finish``; the calendar is
    the resource's, else the activity's.
    """
    assignments = snapshot.assignments
    assignments = assignments[assignments["task_code"].isin(rows.index)]
    if assignments.empty:
        return pd.DataFrame(columns=ASSIGNMENT_COST_COLS)
    dates = _assignment_dates(assignments, ev_basis)
    task_codes = assignments["task_code"]
    start = dates.start.combine_first(task_codes.map(rows["ev_start"]))
    finish = dates.finish.combine_first(task_codes.map(rows["ev_finish"]))
    resource_calendar = assignments["rsrc_clndr_id"].where(assignments["rsrc_clndr_id"] != "")
    calendar = resource_calendar.combine_first(task_codes.map(rows["bl_clndr_id"]))
    curve_id = assignments["curv_id"].fillna("").astype(str).str.strip()
    return pd.DataFrame(
        {
            "task_code": task_codes.values,
            "cost": assignments["target_cost"].fillna(0.0).values,
            "start": start.values,
            "finish": finish.values,
            "clndr_id": calendar.values,
            "curve": (curve_id != "").values,
            "labor": assignments["rsrc_type"].isin(("RT_Labor", "role", "")).values,
            "labor_hr": assignments["target_qty"].fillna(0.0).values,
        }
    )


def budgeted_cost(snapshot: Snapshot, task_codes: pd.Index, assignment_costs: pd.DataFrame) -> pd.Series:
    """Return the cost of each activity of ``task_codes``: its assignments plus its expenses, 0 without."""
    total = assignment_costs.groupby("task_code")["cost"].sum()
    expenses = snapshot.expenses
    if "target_cost" in expenses.columns:
        codes_by_task_id = snapshot.tasks.drop_duplicates("task_id").set_index("task_id")["task_code"]
        codes = expenses["task_id"].map(codes_by_task_id)
        expense_cost = to_number(expenses["target_cost"]).groupby(codes.values).sum()
        total = total.add(expense_cost, fill_value=0.0)
    return total.reindex(task_codes).fillna(0.0)


def _assignment_dates(assignments: pd.DataFrame, ev_basis: str) -> Dates:
    """Return the dates of each assignment on the earned value basis, as the activity dates are chosen.

    Planned dates (target_*) on the planned basis, else actual, then remaining, then target.
    """
    planned_start = assignments["target_start_date"]
    planned_finish = assignments["target_end_date"]
    if ev_basis == "budgeted_planned":
        return Dates(planned_start, planned_finish)
    remaining_start = assignments["restart_date"].combine_first(planned_start)
    remaining_finish = assignments["reend_date"].combine_first(planned_finish)
    start = assignments["act_start_date"].combine_first(remaining_start)
    finish = assignments["act_end_date"].combine_first(remaining_finish)
    return Dates(start, finish)
