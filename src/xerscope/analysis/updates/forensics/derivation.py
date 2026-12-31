"""How a step builds its plan: values copied from the later update onto the plan of the step before.

Activities are matched by Activity ID (``task_code``). Nothing here changes a snapshot: each function returns a
new table or a new snapshot.

Example: the plan before holds A with 40 h remaining and the later update 16 h. ``with_later_columns`` of
``remain_drtn_hr_cnt`` for A returns the activities with A at 16 h, every other value as it was.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

from ....xer import Snapshot
from ..changelog import with_earlier_calendar_ids


@dataclass(frozen=True)
class UpdatePair:
    """Both updates and the Activity IDs they share: what every step reads."""

    old: Snapshot
    new: Snapshot
    common: list[str]

    @property
    def added(self) -> list[str]:
        """Activity IDs of the later update only."""
        return sorted(set(self.new.by_code.index) - set(self.old.by_code.index))

    @property
    def deleted(self) -> list[str]:
        """Activity IDs of the earlier update only."""
        return sorted(set(self.old.by_code.index) - set(self.new.by_code.index))


def update_pair(old: Snapshot, new: Snapshot) -> UpdatePair:
    """Both updates, the later one's calendars numbered as the earlier one's (``with_earlier_calendar_ids``)."""
    common = sorted(set(old.by_code.index) & set(new.by_code.index))
    return UpdatePair(old, with_earlier_calendar_ids(old, new), common)


def with_later_columns(tasks: pd.DataFrame, pair: UpdatePair, codes, columns: list[str]) -> pd.DataFrame:
    """``tasks`` with ``columns`` of the activities ``codes`` read from the later update.

    A column the later update's file does not carry is left as it is.
    """
    result = tasks.copy()
    is_copied = result["task_code"].isin(codes)
    if not is_copied.any():
        return result
    for column in columns:
        if column in pair.new.by_code.columns:
            result[column] = _column_with_later_values(result, is_copied, pair.new.by_code[column])
    return result


def _column_with_later_values(tasks: pd.DataFrame, is_copied: pd.Series, later: pd.Series) -> pd.Series:
    """Return the column of ``later`` (by Activity ID) in the rows ``is_copied``, the values of ``tasks`` elsewhere.

    The column takes the type that holds both updates' values: a file whose hours are all whole reads
    them as integers, and the next may hold 19.2.
    """
    copied_codes = tasks.loc[is_copied, "task_code"]
    later_values = later.reindex(copied_codes)
    copied = pd.Series(later_values.to_numpy(), index=tasks.index[is_copied])
    kept = tasks.loc[~is_copied, later.name]
    return pd.concat([kept, copied]).reindex(tasks.index)


def with_later_assignments(before: Snapshot, pair: UpdatePair, codes) -> pd.DataFrame:
    """Return the assignments of ``before``, those of the activities ``codes`` read from the later update.

    The table itself when they are the same: rows moved to the end would have the engine run again for nothing.
    """
    later = pair.new.assignments
    is_replaced = before.assignments["task_code"].isin(codes)
    replaced = before.assignments[is_replaced].reset_index(drop=True)
    copied = later[later["task_code"].isin(codes)].reset_index(drop=True)
    if copied.equals(replaced):
        return before.assignments
    return pd.concat([before.assignments[~is_replaced], copied], ignore_index=True)


def with_named_calendars(snapshot: Snapshot, pair: UpdatePair) -> Snapshot:
    """Return ``snapshot`` with the later update's calendars that it names and lacks.

    The engine reads the project's calendar in the place of a missing one. ``snapshot`` itself when it lacks
    none; the calendars it holds keep their definition until the last step.
    """
    named = set(snapshot.tasks["clndr_id"])
    if "rsrc_clndr_id" in snapshot.assignments:
        named |= set(snapshot.assignments["rsrc_clndr_id"])
    later = pair.new.work_calendars
    missing = {key: later[key] for key in later.keys() - snapshot.work_calendars.keys() if key in named}
    if not missing:
        return snapshot
    return replace(snapshot, work_calendars=snapshot.work_calendars | dict(sorted(missing.items())))
