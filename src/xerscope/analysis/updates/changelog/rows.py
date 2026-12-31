"""One change, and the table the changes make; how two columns of values are compared."""

from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

import numpy as np
import pandas as pd

CATEGORIES = [
    "Project",
    "Scope",
    "Tasks",
    "Durations",
    "Relationships",
    "Progress",
    "Dates",
    "Float",
    "Constraints",
    "Resources",
    "Calendars",
    "Options",
]
COLS = ["category", "change", "task_code", "task_name", "wbs_code", "field", "before", "after", "delta", "unit"]


class Change(NamedTuple):
    """One change, before the table adds the activity's name and WBS. ``task_code`` "": of no activity."""

    category: str
    change: str
    task_code: str
    field: str
    before: object
    after: object
    delta: object = None
    unit: str = ""


def format_value(value: object) -> str:
    """Return ``value`` as the columns ``before`` and ``after`` show it: "" when missing."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    if isinstance(value, pd.Timestamp):
        return f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, (float, np.floating)):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


def values_by_task_code(activities: pd.DataFrame, column: str) -> dict:
    """Return the values of ``column`` by Activity ID.

    A lookup per change costs far less in this dict than in the table.
    """
    return dict(zip(activities.index, activities[column].tolist(), strict=True))


def rows_table(changes: list[Change], earlier: pd.DataFrame, later: pd.DataFrame) -> pd.DataFrame:
    """Return the changes as a table with the columns ``COLS``, in the order given.

    The activity's name and WBS are those of the later update, else of the earlier one (a deleted activity).
    """
    names = values_by_task_code(earlier, "task_name") | values_by_task_code(later, "task_name")
    wbs_codes = values_by_task_code(earlier, "wbs_code") | values_by_task_code(later, "wbs_code")
    rows = [
        (category, change, task_code, names.get(task_code), wbs_codes.get(task_code), *values)
        for category, change, task_code, *values in changes
    ]
    table = pd.DataFrame(rows, columns=COLS)
    for column in ("before", "after"):
        table[column] = table[column].map(format_value)
    table["delta"] = pd.to_numeric(table["delta"], errors="coerce")
    return table


def differs(before: pd.Series, after: pd.Series) -> pd.Series:
    """Return True where the value changed; two missing values are equal."""
    is_same = (before == after) | (before.isna() & after.isna())
    return ~is_same


def values_where(is_changed: pd.Series, *columns: pd.Series) -> Iterator[tuple]:
    """Return, for each activity where ``is_changed``, its Activity ID then its value in each of ``columns``.

    Whole columns are filtered: a table lookup per value was most of the time of a changelog.
    """
    return zip(is_changed.index[is_changed], *(column[is_changed].tolist() for column in columns), strict=True)


class Amount(NamedTuple):
    """An amount of an activity, compared to 0.01, and the row its change makes."""

    column: str
    category: str
    change: str
    field: str
    unit: str


def amount_rows(amount: Amount, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return one row per activity whose ``amount`` differs, with the difference as its delta."""
    before, after = previous[amount.column], current[amount.column]
    difference = (after - before).round(2)
    is_changed = difference.fillna(0) != 0
    return [
        Change(amount.category, amount.change, code, amount.field, *values, amount.unit)
        for code, *values in values_where(is_changed, before, after, difference)
    ]
