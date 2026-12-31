"""The named ways to leave activities out of a population: the one vocabulary of the checks.

A check, and a rule of your own standard, names them by key: ``without(activities, data_date, ["complete", "loe"])``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Exclusion:
    """One named way to leave activities out of a population."""

    label: str  # the funnel step, which says what is kept, e.g. "not complete"
    text: str  # the words of the "Excludes:" line, e.g. "completed activities"
    removes: Callable[[pd.DataFrame, pd.Timestamp | None], pd.Series]  # (rows, data date) -> True: taken out


def without(rows: pd.DataFrame, data_date, exclude: Sequence[str]) -> pd.DataFrame:
    """Return ``rows`` less the activities that any key of ``exclude`` (``EXCLUSIONS``) removes."""
    is_removed = pd.Series(False, index=rows.index)
    for key in exclude:
        is_removed |= as_flag(EXCLUSIONS[key].removes(rows, data_date))
    return rows[~is_removed]


def as_flag(column: pd.Series) -> pd.Series:
    """Return a True / False column, a blank read as False."""
    return column.fillna(False).astype(bool)


def _completed(rows: pd.DataFrame, data_date: pd.Timestamp | None) -> pd.Series:
    return rows["is_complete"]


def _completed_before_data_date(rows: pd.DataFrame, data_date: pd.Timestamp | None) -> pd.Series:
    """Return True for an actual finish before the status date; without a status date, for every completed one."""
    if data_date is None:
        return rows["is_complete"]
    return rows["act_end_date"] < data_date


def _started(rows: pd.DataFrame, data_date: pd.Timestamp | None) -> pd.Series:
    return rows["is_started"]


def _level_of_effort(rows: pd.DataFrame, data_date: pd.Timestamp | None) -> pd.Series:
    return rows["is_loe"]


def _milestones(rows: pd.DataFrame, data_date: pd.Timestamp | None) -> pd.Series:
    return rows["is_milestone"]


def _without_original_duration(rows: pd.DataFrame, data_date: pd.Timestamp | None) -> pd.Series:
    """Return True for an original duration of 0 or blank."""
    original_hours = rows["target_drtn_hr_cnt"].fillna(0)
    return ~(original_hours > 0)


EXCLUSIONS: dict[str, Exclusion] = {
    "complete": Exclusion("not complete", "completed tasks", _completed),
    "complete_before_data_date": Exclusion(
        "not completed before the status date", "tasks completed before the status date", _completed_before_data_date
    ),
    "started": Exclusion("not started", "started tasks", _started),
    "loe": Exclusion("not level of effort", "level of effort", _level_of_effort),
    "milestones": Exclusion("not milestone", "milestones", _milestones),
    "no_duration": Exclusion(
        "original duration above 0", "tasks with no original duration", _without_original_duration
    ),
}
