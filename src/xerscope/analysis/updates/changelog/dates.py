"""Changes of dates, float and constraints, on the activities both updates hold.

Example, on a Monday to Friday calendar. An open activity was to finish on Friday 13 March in W-1 and is to finish
on Tuesday 17 March in W: "finish moved", -2 wd (days lost). Its total float went from 2 days to 0: "total float
changed", -2 wd, and "became critical". It was given a Finish On or Before date: "primary constraint added".

Moved dates and float are listed for open work only: what happened to finished work is in the progress rows.
The other dates the recalculation reads (``DATE_INPUTS``) are listed under Durations or Progress.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd

from ....xer import Snapshot
from .rows import Change, differs, format_value, values_where


def date_move_rows(new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the starts, then the finishes, that moved on open work, on the activity's calendar in ``new``."""
    return [
        *_moved_rows("start", new, previous, current),
        *_moved_rows("finish", new, previous, current),
    ]


def _moved_rows(column: str, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return one Dates row per open activity whose ``column`` moved by more than 0.005 working day."""
    shift_wd = new.working_days(current["clndr_id"], previous[column], current[column]).round(2)
    gained_wd = 0.0 - shift_wd  # days gained (+) or lost (-): a date that goes later reads negative
    has_moved = ~current["is_complete"] & (gained_wd.abs() > 0.005)
    rows = values_where(has_moved, previous[column], current[column], gained_wd)
    return [
        Change("Dates", f"{column} moved", code, column, before, after, delta, "wd")
        for code, before, after, delta in rows
    ]


def float_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the total float changes of open work, then the activities that became or stopped being critical."""
    return _total_float_rows(previous, current) + _critical_rows(previous, current)


def _total_float_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return one Float row per open activity whose total float changed by more than 0.005 day."""
    change_wd = total_float_change_wd(previous, current)
    is_changed = ~current["is_complete"] & (change_wd.abs() > 0.005)
    rows = values_where(is_changed, previous["total_float_d"], current["total_float_d"], change_wd)
    return [
        Change("Float", "total float changed", code, "total float", before, after, delta, "wd")
        for code, before, after, delta in rows
    ]


def total_float_change_wd(previous: pd.DataFrame, current: pd.DataFrame) -> pd.Series:
    """Return the total float gained (+) or lost (-) by each activity, in working days rounded to 0.01.

    ``previous`` and ``current`` hold the same activities in the same order. Float is compared in hours,
    as P6 stores it, and written in days of the activity's calendar in ``current``, as for durations: a
    calendar change alone re-expresses the same hours in other days and is no change. Blank where the
    activity has no total float on one side (complete, or not scheduled).
    """
    change_hr = current["total_float_hr_cnt"] - previous["total_float_hr_cnt"]
    has_both_floats = previous["total_float_d"].notna() & current["total_float_d"].notna()
    return (change_hr / current["hours_per_day"]).where(has_both_floats).round(2)


def _critical_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities that became critical, then the open ones that no longer are."""
    was_critical, is_critical = previous["is_critical"], current["is_critical"]
    became = previous.index[~was_critical & is_critical]
    stopped = previous.index[was_critical & ~is_critical & ~current["is_complete"]]
    return [
        *(Change("Float", "became critical", code, "critical", "no", "yes") for code in became),
        *(Change("Float", "no longer critical", code, "critical", "yes", "no") for code in stopped),
    ]


class ConstraintColumns(NamedTuple):
    """One of the two constraints P6 gives an activity: its name in the log, and where TASK stores it."""

    label: str
    type_column: str
    date_column: str


CONSTRAINT_COLUMNS = (
    ConstraintColumns("primary constraint", "cstr_type", "cstr_date"),
    ConstraintColumns("secondary constraint", "cstr_type2", "cstr_date2"),
)


def constraint_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the primary, then the secondary, constraints added, removed or changed (type or date)."""
    changes = []
    for constraint in CONSTRAINT_COLUMNS:
        changes += _one_constraint_rows(constraint, previous, current)
    return changes


def _one_constraint_rows(constraint: ConstraintColumns, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return one row per activity whose ``constraint`` differs, written as its type and date."""
    label, type_column, date_column = constraint
    type_before = previous[type_column].replace("", np.nan)
    type_after = current[type_column].replace("", np.nan)
    has_other_date = differs(previous[date_column], current[date_column])
    # the date counts only under a constraint: a date left behind without a type is none
    is_changed = differs(type_before, type_after) | (type_before.notna() & has_other_date)
    changes = []
    for code in previous.index[is_changed]:
        before = _constraint_text(type_before[code], previous, code, date_column)
        after = _constraint_text(type_after[code], current, code, date_column)
        change = _constraint_change(pd.notna(type_before[code]), pd.notna(type_after[code]))
        changes.append(Change("Constraints", f"{label} {change}", code, label, before, after))
    return changes


def _constraint_text(constraint_type: object, activities: pd.DataFrame, code: str, date_column: str) -> str:
    """Return "CS_MSO 2026-03-02 08:00", the type alone without a date, or "" without a constraint."""
    if pd.isna(constraint_type):
        return ""
    return f"{constraint_type} {format_value(activities.loc[code, date_column])}".strip()


def _constraint_change(had_before: bool, has_after: bool) -> str:
    """Return the word for a constraint that differs."""
    if not had_before:
        return "added"
    return "changed" if has_after else "removed"


class DateInput(NamedTuple):
    """A date of an activity that the recalculation reads, and the row its change makes."""

    category: str
    change: str
    column: str
    field: str
    only_while_open: bool  # not listed once the activity is complete


DATE_INPUTS = [
    DateInput("Durations", "expected finish changed", "expect_end_date", "expected finish", True),
    DateInput("Progress", "suspend date changed", "suspend_date", "suspend date", False),
    DateInput("Progress", "resume date changed", "resume_date", "resume date", False),
    DateInput("Progress", "external early start changed", "external_early_start_date", "external early start", True),
    DateInput("Progress", "external late finish changed", "external_late_end_date", "external late finish", True),
]


def date_input_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the changes of the dates of ``DATE_INPUTS``: they move the recalculation and no other row holds them."""
    changes = []
    is_open = ~current["is_complete"].astype(bool)
    for date in DATE_INPUTS:
        is_changed = differs(previous[date.column], current[date.column])
        if date.only_while_open:
            is_changed &= is_open
        for code, before, after in values_where(is_changed, previous[date.column], current[date.column]):
            changes.append(Change(date.category, date.change, code, date.field, before, after))
    return changes
