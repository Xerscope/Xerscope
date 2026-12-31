"""One baseline row per activity: its dates for variances and checks, its dates and hours for earned value."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

# What earned value spreads, set by P6's Admin Preferences > Earned Value > "When calculating earned value
# from a baseline use". The default is P6's out-of-the-box setting.
EV_BASES = {
    "budgeted_planned": "Budgeted values with planned dates",
    "budgeted_current": "Budgeted values with current dates",
    "at_completion_current": "At Completion values with current dates",
}
DEFAULT_EV_BASIS = "budgeted_planned"
EV_COLS = ["ev_start", "ev_finish", "ev_labor_hr"]  # what earned value spreads; no schedule check reads them


@dataclass
class Dates:
    """A start and a finish per activity."""

    start: pd.Series
    finish: pd.Series


def baseline_dates(activities: pd.DataFrame, ev_basis: str) -> Dates:
    """Return the start and finish of each activity of a baseline file, P6's "BL Project Start / Finish".

    Its planned dates (target_*) on the planned basis, else its current Start / Finish (actual, else
    remaining, else early). An activity without planned dates keeps its current dates.
    Sources: docs/standards.md, "P6 Check Schedule".
    """
    _check_basis(ev_basis)
    if ev_basis != "budgeted_planned":
        return Dates(activities["start"], activities["finish"])
    start = activities["target_start_date"].combine_first(activities["start"])
    finish = activities["target_end_date"].combine_first(activities["finish"])
    return Dates(start, finish)


def activity_rows(activities: pd.DataFrame, bl_dates: Dates, ev_basis: str) -> pd.DataFrame:
    """Return the baseline rows of ``activities``, indexed by Activity ID, the first row of each ID.

    ``bl_dates``: the dates to store as ``bl_start`` / ``bl_finish``. The calendar, its hours per day
    and the name are those of the file read.
    """
    _check_basis(ev_basis)
    earned_value = _earned_value_dates(activities, bl_dates, ev_basis)
    rows = pd.DataFrame(
        {
            "bl_start": bl_dates.start.values,
            "bl_finish": bl_dates.finish.values,
            "bl_labor_hr": activities["labor_budget_hr"].values,
            "bl_duration_hr": activities["target_drtn_hr_cnt"].values,
            "bl_clndr_id": activities["clndr_id"].values,
            "bl_hours_per_day": activities["hours_per_day"].values,
            "bl_name": activities["task_name"].values,
            "ev_start": earned_value.start.values,
            "ev_finish": earned_value.finish.values,
            "ev_labor_hr": _earned_value_hours(activities, ev_basis).values,
        },
        index=pd.Index(activities["task_code"], name="task_code"),
    )
    return rows[~rows.index.duplicated()]


def _check_basis(ev_basis: str) -> None:
    """Raise ValueError for a basis that is none of ``EV_BASES``."""
    if ev_basis not in EV_BASES:
        raise ValueError(f"ev_basis must be one of {sorted(EV_BASES)}")


def _earned_value_dates(activities: pd.DataFrame, bl_dates: Dates, ev_basis: str) -> Dates:
    """Return the planned dates (target_*) on the planned basis, else the current Start / Finish.

    An activity without planned dates (some exporters) falls back to its baseline dates.
    """
    if ev_basis != "budgeted_planned":
        return Dates(activities["start"], activities["finish"])
    start = activities["target_start_date"].combine_first(bl_dates.start)
    finish = activities["target_end_date"].combine_first(bl_dates.finish)
    return Dates(start, finish)


def _earned_value_hours(activities: pd.DataFrame, ev_basis: str) -> pd.Series:
    """Return the labour hours earned value spreads: budgeted, or actual + remaining (At Completion)."""
    at_completion = activities["labor_actual_hr"].fillna(0.0) + activities["labor_remaining_hr"].fillna(0.0)
    if ev_basis == "at_completion_current":
        return at_completion
    return activities["labor_budget_hr"]
