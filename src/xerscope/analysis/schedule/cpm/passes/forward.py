"""Forward pass: the soonest each activity can start and finish (early dates).

It walks the activities so that every predecessor is dated before its successors. For each one it collects the
dates the start and the finish may not come before (``Bounds``), keeps the latest, and counts the remaining
duration on the activity's calendar.

Example: A ends Monday 17:00; B follows it finish-to-start, no lag, 2 days, calendar Monday to Friday
08:00-17:00: B starts Tuesday 08:00 and finishes Wednesday 17:00.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..network.activity import EARLY_CONSTRAINTS, Activity, Dates, Link
from ..network.lags import earliest_date_through
from ..network.recalculation import Recalculation
from .expected_finish import dates_with_expected_finish, ignore_if_no_working_time
from .resource_work import place_early, place_early_after_finish_floors, show_second_placements


@dataclass
class Bounds:
    """The dates the start and the finish of an activity may not come before."""

    starts: list[pd.Timestamp] = field(default_factory=list)
    finishes: list[pd.Timestamp] = field(default_factory=list)


def forward_pass(run: Recalculation) -> None:
    """Write the early dates of every scheduled activity, and the project finish."""
    for activity in run.order:
        if activity.is_finished:
            _date_finished_work(run, activity)
        else:
            _date_open_work(run, activity)
    # read before the last changes to the early dates (second placements here, As Late As Possible later): the
    # backward pass, the open ends and the longest path run from this one
    run.finish = latest_early_finish(run)
    show_second_placements(run)


def latest_early_finish(run: Recalculation) -> pd.Timestamp | None:
    """Return the latest early finish of the scheduled activities, None without any.

    Under Retained Logic finished work counts at the date it passes on: an actual finish after the data date,
    which is invalid progress, does not set the end of the project.
    """
    return max((activity.passed_early or activity.early_finish for activity in run.scheduled), default=None)


# --- finished work ----------------------------------------------------------------------------------


def _date_finished_work(run: Recalculation, activity: Activity) -> None:
    """Keep the actual dates; under Retained Logic, note the date the predecessors still impose."""
    activity.early_start, activity.early_finish = actual_dates(run, activity)
    # read by an SS / SF link into a level of effort, or into work not started outside Retained Logic. No Oracle
    # page describes a finished activity without an actual start; not measured in P6
    activity.remaining_start = activity.actual_start or run.data_date
    if run.is_retained_logic:
        still_imposed = [earliest_date_through(run, link) for link in activity.predecessors]
        activity.passed_early = max([run.data_date, *still_imposed])


def actual_dates(run: Recalculation, activity: Activity) -> Dates:
    """Return the actual start and finish of a finished activity.

    One missing takes the other, both missing take the data date, with a warning: files of other tools hold
    such statuses, which no Oracle page describes.
    """
    start, finish = activity.actual_start, activity.actual_finish
    if start is None or finish is None:
        run.warnings.append(f"{activity.code}: complete without actual dates")
    either = start or finish or run.data_date
    return start or either, finish or either


# --- open work ----------------------------------------------------------------------------------------


def _date_open_work(run: Recalculation, activity: Activity) -> None:
    """Place one open activity, from the least to the most binding: logic, constraints, expected finish."""
    bounds = _bounds_from_logic(run, activity)
    if activity.is_under_way and activity.constraints:
        run.with_constraint_not_applied.append(activity.code)  # it keeps its actual start
    if activity.mandatory_start is not None:
        # the date, whatever the logic, but never before the data date
        bounds = Bounds(starts=[max(activity.mandatory_start, run.data_date)])
    bounds.starts += _constraint_dates(activity, "start")
    ignore_if_no_working_time(activity, max(bounds.starts))

    if activity.mandatory_finish is not None and activity.expected_finish is None:
        start, finish = _dates_under_mandatory_finish(run, activity, activity.mandatory_finish)
    elif activity.is_placed_by_resources:
        start, finish = _dates_of_resource_work(run, activity, bounds)
    else:
        bounds.finishes += _finish_constraint_dates(activity)
        if activity.is_milestone and activity.is_not_started and activity.expected_finish is not None:
            bounds.finishes.append(activity.expected_finish)  # the later of the logic and the expected finish
        start, finish = earliest_dates(activity, bounds)
        if not activity.is_milestone and activity.expected_finish is not None:
            start, finish = dates_with_expected_finish(run, activity, bounds.starts, bounds.finishes, (start, finish))
    _record(run, activity, start, finish)


def _bounds_from_logic(run: Recalculation, activity: Activity) -> Bounds:
    """Return the bounds of everything but the constraints: data date, resume date, predecessors, other projects."""
    bounds = Bounds(starts=[run.data_date])
    if activity.is_under_way and activity.resume_date is not None:
        bounds.starts.append(max(run.data_date, activity.resume_date))
    for link in _binding_links(run, activity):
        ends = bounds.starts if link.to_start else bounds.finishes
        ends.append(earliest_date_through(run, link))
    if run.options.honor_external and activity.external_early_start is not None:
        # not a link of this project: Progress Override does not release work under way from it
        bounds.starts.append(activity.external_early_start)
        run.bounded_by_other_projects.add(activity.code)
    return bounds


def _binding_links(run: Recalculation, activity: Activity) -> list[Link]:
    """Return the links that still hold an activity back.

    All of them, except on work already under way: under Progress Override its start is an actual, so only the
    links to its finish hold; under Actual Dates finished predecessors hold it no more.
    """
    if not activity.is_under_way or run.is_retained_logic:
        return activity.predecessors
    if run.is_progress_override:
        return [link for link in activity.predecessors if not link.to_start]
    return [link for link in activity.predecessors if not link.predecessor.is_finished]


def _constraint_dates(activity: Activity, end: str) -> list[pd.Timestamp]:
    """Return the dates of the "On" and "On or After" constraints on one end; none on work under way."""
    if activity.is_under_way:
        return []
    return [date for constraint, date in activity.constraints if EARLY_CONSTRAINTS.get(constraint) == end]


def _finish_constraint_dates(activity: Activity) -> list[pd.Timestamp]:
    """Return the dates the constraints keep the finish from coming before; none beside an expected finish.

    Work with an expected finish in force finishes on it (docs/cpm-evidence.md, "Expected finish and finish
    constraints").
    """
    return _constraint_dates(activity, "finish") if activity.expected_finish is None else []


def _dates_of_resource_work(run: Recalculation, activity: Activity, bounds: Bounds) -> Dates:
    """Return the early dates of work its resources place."""
    floors = _finish_constraint_dates(activity)
    dates = place_early(run, activity, bounds.starts, bounds.finishes, activity.expected_finish)
    return place_early_after_finish_floors(run, activity, floors, dates)


def _dates_under_mandatory_finish(run: Recalculation, activity: Activity, date: pd.Timestamp) -> Dates:
    """Return the early dates under a Mandatory Finish: that finish, the start a duration before.

    From the data date when that start would fall before it. Work its resources place takes the start only: its
    assignments run on from it on their own calendars, and may finish before or after the date.
    """
    axis = activity.axis
    minutes = 0 if activity.is_milestone else activity.remaining_minutes
    finish = axis.keep_or_previous(date)
    start = axis.add(finish, -minutes, finish=False) if minutes else finish
    if start < run.data_date:
        start = axis.snap_start(run.data_date)
        finish = axis.add(start, minutes, finish=True) if minutes else start
    if activity.is_placed_by_resources:
        return place_early(run, activity, [start], [])
    return start, finish


def earliest_dates(activity: Activity, bounds: Bounds) -> Dates:
    """Return the earliest start and finish within the bounds, written the way P6 shows them.

    - work starts when a working period opens and finishes when one closes: after a predecessor that ends at
      17:00, it starts the next morning at 08:00;
    - a start milestone, and work with nothing left to do, sit at an opening;
    - a finish milestone stays on its bound (17:00, right after its predecessor), or moves to the next opening
      when the bound is off working time.
    """
    axis, minutes = activity.axis, activity.remaining_minutes
    if activity.is_finish_milestone:
        instant = axis.keep_or_next(max(bounds.starts + bounds.finishes))
        return instant, instant
    if activity.is_start_milestone or minutes == 0:
        instant = axis.snap_start(max(bounds.starts + bounds.finishes))
        return instant, instant
    start = axis.snap_start(max(bounds.starts))
    finish = axis.add(start, minutes, finish=True)
    if bounds.finishes:
        finish_bound = axis.keep_or_next(max(bounds.finishes))
        if finish_bound > finish:  # the finish waits, so the work starts later
            start, finish = axis.add(finish_bound, -minutes, finish=False), finish_bound
    return start, finish


def _record(run: Recalculation, activity: Activity, start: pd.Timestamp, finish: pd.Timestamp) -> None:
    """Write the early dates; work under way shows its actual start, its remaining start apart."""
    if activity.is_under_way and activity.actual_start is None:
        run.warnings.append(f"{activity.code}: in progress without an actual start")
    shows_actual_start = activity.is_under_way and activity.actual_start is not None and not activity.is_milestone
    activity.early_start = activity.actual_start if shows_actual_start else start
    activity.remaining_start = start
    activity.early_finish = finish
