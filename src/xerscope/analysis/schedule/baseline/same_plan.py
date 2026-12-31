"""Whether two baselines ask for the same thing.

Two questions, asked of two things. ``content_digest``: are two baseline projects copies of one, field by
field? ``is_same_plan``: do two baselines, once read, give the same activities, dates, hours and costs?
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from ....xer import Snapshot
from .plan import Baseline

# Left out of ``content_digest``: the ids a P6 database gives anew to each copy of a project. An
# activity is known by its Activity ID (task_code), its place in the WBS by the codes below the project.
COPY_COLUMNS = ["task_id", "proj_id", "wbs_id", "taskrsrc_id"]
FIELD_SEPARATOR = "\x1f"  # between the fields of a row in the text digested: the ASCII unit separator

# What makes two baselines one plan (``is_same_plan``). The name, the calendar's id and the duration of an
# activity may differ between two copies of a plan without a date, an hour or a cost of it moving.
PLAN_DATES = ["bl_start", "bl_finish", "ev_start", "ev_finish"]
PLAN_AMOUNTS = ["bl_labor_hr", "ev_labor_hr", "bl_cost"]


def content_digest(snapshot: Snapshot) -> str:
    """Return the sha256 of what the analyses read from a baseline project.

    Its status date, every field of its activities and of their assignments, its expenses, and the working
    time of each calendar they name in place of the calendar's id. Two copies of one baseline, which P6
    stores under different ids, have the same digest; any other difference there gives another one.
    """
    task_codes = snapshot.tasks.drop_duplicates("task_id").set_index("task_id")["task_code"]
    expenses = snapshot.expenses.assign(task_code=snapshot.expenses["task_id"].map(task_codes))
    parts = [
        str(snapshot.data_date),
        _table_as_text(snapshot, snapshot.activities, "clndr_id"),
        _table_as_text(snapshot, snapshot.assignments, "rsrc_clndr_id"),
        _table_as_text(snapshot, expenses.drop(columns="cost_item_id", errors="ignore"), ""),
    ]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def is_same_plan(one: Baseline | None, other: Baseline | None) -> bool:
    """Tell whether two baselines ask for the same thing: the same activities, dates, hours and costs.

    Whatever the P6 id of each: the weekly copy of a project carries its baseline under another one. Hours
    and costs are compared as numbers, to the hundredth: 40 and 40.0 are one budget. An activity moved to
    another calendar between the same dates is not seen.
    """
    if one is None or other is None:
        return False
    first = one.frame.sort_index()
    second = other.frame.sort_index()
    if not first[PLAN_DATES].equals(second[PLAN_DATES]):  # the activities too: they are the index
        return False
    amounts = first[PLAN_AMOUNTS].to_numpy(dtype=float)
    other_amounts = second[PLAN_AMOUNTS].to_numpy(dtype=float)
    return np.allclose(amounts, other_amounts, rtol=0, atol=0.005, equal_nan=True)


def _table_as_text(snapshot: Snapshot, table: pd.DataFrame, calendar_column: str) -> str:
    """Return the rows of ``table`` as text, in an order that does not depend on the copy read.

    ``calendar_column`` holds calendar ids, written as the working time of the calendar; "" for none.
    """
    copy_ids = [column for column in COPY_COLUMNS if column in table.columns]
    rows = table.drop(columns=copy_ids).map(str)
    if calendar_column in rows.columns:
        rows[calendar_column] = _as_working_time(snapshot, rows[calendar_column])
    rows = rows.sort_values(list(rows.columns))
    header = FIELD_SEPARATOR.join(rows.columns)
    lines = [FIELD_SEPARATOR.join(row) for row in rows.itertuples(index=False, name=None)]
    return "\n".join([header, *lines])


def _as_working_time(snapshot: Snapshot, calendar_ids: pd.Series) -> pd.Series:
    """Return each calendar id as the working time of that calendar; a blank stays blank."""
    written = {clndr_id: _working_time(snapshot, clndr_id) for clndr_id in calendar_ids.unique() if clndr_id != ""}
    written[""] = ""
    return calendar_ids.map(written)


def _working_time(snapshot: Snapshot, clndr_id: str) -> str:
    """Return what a calendar is, apart from its id: name, hours per day, week and exceptions."""
    calendar = snapshot.calendar(clndr_id)
    return repr((calendar.name, calendar.hours_per_day, calendar.week, sorted(calendar.exceptions.items())))
