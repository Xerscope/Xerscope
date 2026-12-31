"""Work dated by its resources: an activity of type Resource Dependent, with driving assignments.

Each driving assignment has hours of work left and a rate; its duration is work / rate, counted on the
resource's calendar, not on the activity's. The activity spans its assignments.

Example: 40 h of work at 0.5 h per hour (a half-time person) last 80 working hours of that person's calendar; if
the person works Monday to Thursday, the activity stretches over the Fridays they are off.

The placement itself is in ``resource_placement`` (pure functions of dates); here, what one activity gives it and
what is kept of the answer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from ...resource_placement import (
    ForwardPlacement,
    place_backward,
    place_forward,
    start_printed_at_bound,
)
from ..network.activity import Activity, Dates

if TYPE_CHECKING:
    from ..network.recalculation import Recalculation


# --- early dates ----------------------------------------------------------------------------------------


def place_early(
    run: Recalculation,
    activity: Activity,
    start_bounds: list[pd.Timestamp],
    finish_bounds: list[pd.Timestamp],
    expected_finish: pd.Timestamp | None = None,
) -> Dates:
    """Return the early dates the successors follow, and keep those of each assignment.

    1. The start bound is taken on the activity's own calendar.
    2. Each driving assignment is placed from there on its resource's calendar, after its lag; a later finish
       bound pushes it back.
    3. The activity starts with its earliest assignment, and each assignment runs forward from that start.

    An expected finish not before the data date sizes the assignments it leaves time to.
    """
    if expected_finish is not None and expected_finish < run.data_date:
        expected_finish = None
    axis = activity.axis
    finish_bound = max(finish_bounds) if finish_bounds else None
    placement = place_forward(
        axis,
        activity.placing_assignments,
        _minutes_before_placement(run, activity),
        axis.snap_start(max(start_bounds)),
        finish_bound,
        expected_finish,
    )
    run.assignment_minutes.update(placement.assignment_minutes)
    run.assignment_early.update(placement.assignment_dates)
    if placement.expected_finish_applies:
        activity.sized_minutes = float(axis.between(placement.start, placement.finish))
    start, finish = _dates_for_successors(activity, placement, finish_bound, expected_finish)
    if any(minutes > 0 for minutes in placement.assignment_minutes.values()):
        activity.followed_minutes = axis.between(start, finish)
    return start, finish


def _minutes_before_placement(run: Recalculation, activity: Activity) -> dict[str, float]:
    """Return the minutes left of each driving assignment, the delay asked for included."""
    in_base = run.base.assignment_minutes if run.base is not None and activity.is_delayed_from_base else {}
    return {
        assignment.taskrsrc_id: in_base.get(assignment.taskrsrc_id, assignment.duration_minutes or 0.0)
        + activity.delay_minutes
        for assignment in activity.placing_assignments
    }


def _dates_for_successors(
    activity: Activity,
    placement: ForwardPlacement,
    finish_bound: pd.Timestamp | None,
    expected_finish: pd.Timestamp | None,
) -> Dates:
    """Return the dates the successors follow; keep apart the ones P6 shows when they differ.

    When the first placement starts off the activity's calendar, P6 places the work a second time from the
    next opening, shows that placement and measures float on it, but its successors follow the first
    (docs/cpm-evidence.md, "Second placement"). Under an expected finish, work not started keeps the second only.
    """
    opening = activity.axis.snap_start(placement.start)
    if opening == placement.start:
        return placement.start, placement.finish
    second = place_forward(
        activity.axis, activity.placing_assignments, placement.assignment_minutes, opening, finish_bound, None
    )
    activity.second_placement = (second.start, second.finish)
    if expected_finish is not None and activity.is_not_started:
        return activity.second_placement
    return placement.start, placement.finish


def show_second_placements(run: Recalculation) -> None:
    """Give work placed twice its second dates, once its successors are placed from the first ones."""
    for activity in run.order:
        if activity.second_placement is None:
            continue
        activity.remaining_start, activity.early_finish = activity.second_placement
        if activity.is_not_started:
            activity.early_start = activity.remaining_start


def place_early_after_finish_floors(
    run: Recalculation, activity: Activity, floors: list[pd.Timestamp], dates: Dates
) -> Dates:
    """Return the early dates once the finish constraints (Finish On, Finish On or After) are met.

    P6 compares starts here, not finishes: the constraint date less the remaining duration gives a start, and
    where that is later, the work is placed again from it. Its resources can then finish after the date.
    """
    axis, minutes = activity.axis, activity.remaining_minutes
    start, finish = dates
    for floor in floors:
        floor_start = axis.add(axis.snap_finish(floor), -minutes, finish=False) if minutes > 0 else floor
        if floor_start > start:
            start, finish = place_early(run, activity, [floor_start], [])
    return start, finish


# --- late dates -----------------------------------------------------------------------------------------


def place_late(
    run: Recalculation, activity: Activity, start_bounds: list[pd.Timestamp], finish_bounds: list[pd.Timestamp]
) -> Dates:
    """Return the late dates, each driving assignment run back on its calendar; the mirror of ``place_early``."""
    placement = place_backward(
        activity.axis,
        activity.placing_assignments,
        run.assignment_minutes,
        min(finish_bounds) if finish_bounds else None,
        min(start_bounds) if start_bounds else None,
    )
    run.assignment_late.update(placement.assignment_dates)
    return start_printed_at_bound(activity.axis, placement), placement.finish


def finish_that_pins_start(activity: Activity, date: pd.Timestamp) -> pd.Timestamp:
    """Return the late finish a start constraint gives work its resources place.

    P6 does not hold the late start: it holds the late finish, the date's next opening plus the working time of
    the early dates, and runs the assignments back from it. Observed, not explained (docs/cpm-evidence.md,
    "Start constraint on resource work").
    """
    opening = activity.axis.snap_start(date)
    minutes = activity.remaining_minutes if activity.followed_minutes is None else activity.followed_minutes
    return activity.axis.add(opening, minutes, finish=True) if minutes > 0 else opening
