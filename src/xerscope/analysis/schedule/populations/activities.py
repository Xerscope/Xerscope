"""What a check asks of activities: baseline dates, finish driver, predecessor, successor, constraint."""

from __future__ import annotations

from collections.abc import Collection

import pandas as pd

from ....xer import Snapshot
from ....xer.model import START_CONSTRAINTS
from ..baseline import Baseline


def with_baseline(baseline: Baseline, activities: pd.DataFrame) -> pd.DataFrame:
    """Return the activities with their baseline start and finish, blank where the baseline lacks them."""
    return activities.join(baseline.frame[["bl_start", "bl_finish"]], on="task_code")


def finish_driver(snapshot: Snapshot) -> pd.Series | None:
    """Return the open, non-LOE activity with the latest forecast finish; None when no work remains.

    Several ending at that instant: a missing total float first (the float of the end is then unknown),
    else the least total float (the critical one), then the lowest Activity ID.
    """
    activities = snapshot.activities
    is_open_work = ~activities["is_complete"] & ~activities["is_loe"] & activities["finish"].notna()
    remaining = activities[is_open_work]
    if remaining.empty:
        return None
    ending_last = remaining[remaining["finish"] == remaining["finish"].max()]
    ranked = ending_last.sort_values(["total_float_hr_cnt", "task_code"], na_position="first")
    return ranked.iloc[0]


def has_predecessor_in_project(snapshot: Snapshot, activities: pd.DataFrame) -> pd.Series:
    """Return True where the activity is the successor of a relationship inside this project."""
    return activities["task_code"].isin(_linked_in_project(snapshot, "succ_code"))


def has_successor_in_project(snapshot: Snapshot, activities: pd.DataFrame) -> pd.Series:
    """Return True where the activity is the predecessor of a relationship inside this project."""
    return activities["task_code"].isin(_linked_in_project(snapshot, "pred_code"))


def _linked_in_project(snapshot: Snapshot, end: str) -> pd.Series:
    """Return the Activity IDs at one ``end`` of the relationships that stay inside this project."""
    relationships = snapshot.relationships
    is_external = relationships["is_external"].astype(bool)
    return relationships.loc[~is_external, end]


def constrained_by(
    activities: pd.DataFrame, constraint_types: Collection[str], ignore_started_starts: bool
) -> pd.Series:
    """Return True where the primary or the secondary constraint is one of ``constraint_types``.

    With ``ignore_started_starts`` a start constraint on an activity that has started is not counted:
    it can no longer hold the start.
    """
    is_constrained = pd.Series(False, index=activities.index)
    for column in ("cstr_type", "cstr_type2"):
        is_counted = activities[column].isin(constraint_types)
        if ignore_started_starts:
            is_counted &= ~_is_spent_start_constraint(activities, column)
        is_constrained |= is_counted
    return is_constrained


def _is_spent_start_constraint(activities: pd.DataFrame, column: str) -> pd.Series:
    """Return True where ``column`` holds a start constraint and the activity has already started."""
    return activities[column].isin(START_CONSTRAINTS) & activities["is_started"]


def joined_sorted(values: pd.Series) -> str:
    """Return the values as one sorted, comma-separated string (to aggregate a group of rows)."""
    return ", ".join(sorted(values))


def values_of(values: pd.Series, codes: pd.Series) -> pd.Series:
    """Return the value of each of ``codes`` in ``values`` (indexed by Activity ID), in the rows of ``codes``."""
    # not codes.map: pandas cannot map onto the dates of an update without a single activity
    return values.reindex(codes).set_axis(codes.index)
