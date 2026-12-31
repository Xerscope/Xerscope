"""DECM 06A506c: forecasts that move along with the status date from one update to the next."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .....xer.calendar import hours_to_days
from .....xer.model import Snapshot
from ....schedule.populations import activity_funnel, as_flag, flagged_activities
from ...rules import RuleOutput, rule
from .earlier_update import STATUS_PERIOD_DAYS, update_a_period_ago

# The defaults of the two parameters below; decm.toml repeats them.
# A forecast start this close to the data date "rides" it, in working days.
RIDING_WINDOW_WD = 3
# A remaining duration that moved by no more than this "rides" the data date too, in working days.
RIDING_REMAINING_TOLERANCE_WD = 2


@dataclass(frozen=True)
class _TwoUpdates:
    """The open activities the earlier update holds too, as each of the two updates reports them."""

    snapshot: Snapshot  # this update
    tasks: pd.DataFrame
    previous: Snapshot  # the earlier update
    tasks_then: pd.DataFrame  # the same activities, row for row


@rule("decm_06a506c_riding_status_date", "%")
def decm_06a506c_riding_status_date(
    context,
    status_period_days: float = STATUS_PERIOD_DAYS,
    riding_window_wd: float = RIDING_WINDOW_WD,
    remaining_tolerance_wd: float = RIDING_REMAINING_TOLERANCE_WD,
) -> RuleOutput:
    """Forecasts riding the status date.

    Counts: riding the status date / checked
    Excludes: completed tasks.

    06A506c: X/Y <= 1%; start within the riding window of the status date in both updates, or remaining
    duration within the tolerance. Compared with the latest update at least one status period older: a
    not-started task rides when its forecast start is within the riding window of the status date in
    both; a started one when its actual start is on or before the earlier status date and its remaining
    duration moved by no more than the tolerance. A forecast before its status date is not counted (9.4)

    v8.0 block 10, step 3: forecast starts "within 3 working days" "(5 calendar days) of the status
    date", the calendar days restating the working days, not a second criterion; step 4: started work
    whose "remaining duration value has remained consistent within +/- 2 working days".
    Block 6 counts Y as "Total count of incomplete tasks/activities & milestones" of the current
    update: level of effort and tasks absent from the earlier update, which cannot ride, are in it.
    """
    previous = update_a_period_ago(context, status_period_days)
    if previous is None:
        return RuleOutput(note=f"needs an update {status_period_days:g} days older")
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    population = funnel.rows
    # only an activity the earlier update holds can ride
    tasks = population[population["task_code"].isin(previous.by_code.index)]
    tasks_then = previous.by_code.loc[tasks["task_code"]].set_index(tasks.index)
    updates = _TwoUpdates(context.snapshot, tasks, previous, tasks_then)

    start_rides = _start_rides_in_both(updates, riding_window_wd)
    remaining_rides = _remaining_duration_rides(updates, remaining_tolerance_wd)
    riding = as_flag(start_rides | remaining_rides)

    reason = pd.Series(f"start within {riding_window_wd:g} wd of the status date in both updates", index=tasks.index)
    reason = reason.mask(remaining_rides, "remaining duration unchanged")
    flagged = tasks[riding]
    return RuleOutput(
        flagged_activities(flagged, reason=reason[riding]),
        len(flagged),
        len(population),
        note=f"vs update of {previous.data_date:%Y-%m-%d}",
        checked=population,
        funnel=funnel,
    )


def _start_rides_in_both(updates: _TwoUpdates, riding_window_wd: float) -> pd.Series:
    """Return True where a task not started was due to start just after the status date in both updates."""
    tasks, tasks_then = updates.tasks, updates.tasks_then
    rides_now = _is_start_near_data_date(updates.snapshot, tasks, riding_window_wd) & ~tasks["is_started"]
    rode_then = _is_start_near_data_date(updates.previous, tasks_then, riding_window_wd) & ~tasks_then["is_started"]
    return rides_now & rode_then


def _remaining_duration_rides(updates: _TwoUpdates, remaining_tolerance_wd: float) -> pd.Series:
    """Return True where started work kept its remaining duration from the earlier status date to this one.

    It had started by the earlier status date; a forecast finish before its status date is not counted.
    """
    tasks, tasks_then, previous = updates.tasks, updates.tasks_then, updates.previous
    remaining_change = (tasks["remaining_d"] - tasks_then["remaining_d"]).abs()
    started_in_both = tasks["is_started"] & tasks_then["is_started"]
    started_by_then = as_flag(tasks["act_start_date"] <= previous.data_date)
    finish_passed_now = as_flag(tasks["finish"] < updates.snapshot.data_date)
    finish_passed_then = as_flag(tasks_then["finish"] < previous.data_date)
    has_invalid_finish = finish_passed_now | finish_passed_then
    unchanged = remaining_change <= remaining_tolerance_wd
    return started_in_both & started_by_then & ~has_invalid_finish & unchanged


def _is_start_near_data_date(snapshot, activities: pd.DataFrame, riding_window_wd: float) -> pd.Series:
    """Return True where the forecast start is on or after the status date and within the riding window of it."""
    data_dates = pd.Series(snapshot.data_date, index=activities.index)
    hours = snapshot.work_hours(activities["clndr_id"], data_dates, activities["start"])
    near = (hours >= 0) & (hours_to_days(hours, activities["hours_per_day"]) <= riding_window_wd)
    # a start before the status date is invalid even when no working time separates the two (0 hours)
    return near & as_flag(activities["start"] >= snapshot.data_date)
