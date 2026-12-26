"""Finishes counted over windows of equal working time, on the project calendar.

A month with a holiday holds fewer working days than another: two windows are compared over the same working minutes,
not over the same dates.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ...xer import Snapshot


def discrete_tasks(tasks: pd.DataFrame) -> pd.DataFrame:
    """Return ``tasks`` less milestones and level of effort.

    NDIA PASEG v6.1, 10.4.8: "Avoid including LOE, Summary tasks and repetitive CDRL delivery task strings in the Rate
    Chart"; it also warns that milestones weigh on the results. WBS summaries are already out of ``Snapshot.by_code``.
    """
    return tasks[~tasks["is_milestone"] & ~tasks["is_loe"]]


def finish_positions(snapshot: Snapshot, dates: pd.Series) -> pd.Series:
    """Return the working minutes from the status date to each of ``dates``, negative before it, blank dates dropped."""
    dated = dates.dropna()
    axis = snapshot.calendar().axis()
    return pd.Series(axis.work_many(dated) - axis.work(snapshot.data_date), index=dated.index, dtype="int64")


def window_length(snapshot: Snapshot, weeks: int) -> int:
    """Return the working minutes from the status date to ``7 x weeks`` calendar days later."""
    until = snapshot.data_date + pd.Timedelta(weeks=weeks)
    return snapshot.calendar().axis().between(snapshot.data_date, until)


def most_in_window(positions: pd.Series, length: int) -> int:
    """Return the most ``positions`` any window of ``length`` working minutes holds, its start left out, its end in it.

    The fullest window can always be moved back until it ends on a position: only those are counted.
    """
    if length <= 0 or positions.empty:
        return 0
    ends = np.sort(positions.to_numpy())
    before_each_window = np.searchsorted(ends, ends - length, side="right")
    held_by_each_window = np.arange(1, len(ends) + 1) - before_each_window
    return int(held_by_each_window.max())
