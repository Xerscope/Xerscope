"""Backward pass: the latest each activity can start and finish without delaying the project (late dates).

It walks the activities from the last to the first, so that every successor is dated before its predecessors. For
each one it collects the dates the start and the finish may not come after (``Limits``), keeps the earliest, and
counts the remaining duration back.

Example: B lasts 2 days and must finish by Friday 17:00 for its successor: late finish Friday 17:00, late start
Thursday 08:00. If B can finish on Wednesday 17:00 at the earliest, its total float is 2 days.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from ...resource_placement import shift
from ..network.activity import LATE_CONSTRAINTS, Activity, Dates, Link
from ..network.lags import lag_to_take_back
from ..network.recalculation import Recalculation
from .resource_work import finish_that_pins_start, place_late

# On work under way, one of these in either slot removes both constraints from the backward pass
RELEASING_WORK_UNDER_WAY = ("CS_MSOB", "CS_MANDSTART", "CS_MANDFIN")


@dataclass
class Limits:
    """The dates the start and the finish of an activity may not come after."""

    starts: list[pd.Timestamp]
    finishes: list[pd.Timestamp]


def backward_pass(run: Recalculation) -> None:
    """Write the late dates of every open activity.

    They start from the date the project must finish by, or else from its latest early finish.
    """
    project_end = run.finish if run.options.must_finish_by is None else run.options.must_finish_by
    for activity in reversed(run.order):
        if not activity.is_finished:
            _date_open_work(run, activity, project_end)
        elif run.is_retained_logic:
            activity.passed_late = _date_passed_to_predecessors(run, activity, project_end)


def _date_open_work(run: Recalculation, activity: Activity, project_end: pd.Timestamp) -> None:
    from_successors = limits_from_successors(run, activity, _is_holding, _latest_date_through)
    limits = _limits_from_what_follows(run, activity, from_successors, project_end)
    limits = _limits_with_constraints(activity, limits, project_end)
    if activity.is_placed_by_resources:
        dates = place_late(run, activity, limits.starts, limits.finishes)
    else:
        dates = latest_dates(activity, limits, from_successors.finishes)
    activity.late_start, activity.late_finish = dates


# --- what follows the activity -----------------------------------------------------------------------------


def limits_from_successors(
    run: Recalculation,
    activity: Activity,
    is_holding: Callable[[Recalculation, Link], bool],
    latest_date_through: Callable[[Recalculation, Link], pd.Timestamp],
) -> Limits:
    """Return the latest dates the successors allow, through the links that hold the activity.

    The two rules are the caller's: the backward pass reads the successors' late dates (``_is_holding``,
    ``_latest_date_through`` below), the free float their early dates (those of ``floats``).
    """
    limits = Limits([], [])
    for link in activity.successors:
        if is_holding(run, link):
            ends = limits.starts if link.from_start else limits.finishes
            ends.append(latest_date_through(run, link))
    return limits


def _is_holding(run: Recalculation, link: Link) -> bool:
    """Tell whether a successor gives its predecessor a latest date.

    Under Progress Override a successor under way no longer holds what precedes its start, which is an actual.
    Outside Retained Logic a finished successor holds nothing, unless its actual dates are read (Actual Dates).
    """
    successor = link.successor
    if run.is_progress_override and successor.is_under_way and link.to_start:
        return False
    return not successor.is_finished or run.is_retained_logic or _reads_actual_dates(run, successor)


def _reads_actual_dates(run: Recalculation, successor: Activity) -> bool:
    """Tell whether the option Actual Dates makes the backward pass read the actual dates of a successor."""
    return run.is_actual_dates and not successor.is_not_started and successor.actual_start is not None


def _latest_date_through(run: Recalculation, link: Link) -> pd.Timestamp:
    """Return the latest date a link allows the predecessor: the date of the successor, less the lag.

    Logic passes through a successor finished under Retained Logic: the date is the one its own successors
    impose (``passed_late``); between two finished activities, without the lag.
    """
    successor = link.successor
    if successor.is_finished and run.is_retained_logic:
        read_date = successor.passed_late
        if link.predecessor.is_finished:
            return read_date
    else:
        start, finish = _late_dates_read_from(run, successor)
        read_date = start if link.to_start else finish
    return shift(link.axis, read_date, -lag_to_take_back(run, link, link.lag_minutes))


def _late_dates_read_from(run: Recalculation, successor: Activity) -> Dates:
    if not _reads_actual_dates(run, successor):
        return successor.late_start, successor.late_finish
    return successor.actual_start, successor.early_finish if successor.is_finished else successor.late_finish


def _limits_from_what_follows(
    run: Recalculation, activity: Activity, from_successors: Limits, project_end: pd.Timestamp
) -> Limits:
    """Return the limits of the successors, of the project's end and of the links to other projects.

    No late finish comes after the project's end. With "Make open-ended activities critical", an activity
    without any successor ends at its own early finish; one whose successors hold nothing (finished, a WBS
    summary) is not open-ended.
    """
    limits = Limits(list(from_successors.starts), list(from_successors.finishes))
    # the order counts: of two equal instants ``min`` keeps the first, and with it the resolution of the column
    if run.options.open_critical and not activity.has_successor:
        limits.finishes.append(activity.early_finish)
    limits.finishes.append(project_end)
    if run.options.honor_external and activity.external_late_finish is not None:
        limits.finishes.append(activity.external_late_finish)
        run.bounded_by_other_projects.add(activity.code)
    return limits


def _date_passed_to_predecessors(run: Recalculation, activity: Activity, project_end: pd.Timestamp) -> pd.Timestamp:
    """Return the late date finished work hands its predecessors: the earliest its successors allow."""
    if run.options.open_critical and not activity.has_successor:
        return min(activity.passed_early, project_end)
    limits = limits_from_successors(run, activity, _is_holding, _latest_date_through)
    return min([*limits.starts, *limits.finishes, project_end])


# --- constraints ---------------------------------------------------------------------------------------------


def _limits_with_constraints(activity: Activity, following: Limits, project_end: pd.Timestamp) -> Limits:
    """Return the limits once the constraints are read; a mandatory date takes the place of what follows.

    A second constraint tighter than the mandatory date still holds, and so does the project's end: the late
    dates then come before the mandatory date, and the float goes negative.
    """
    constraints = _late_constraints(activity)
    if activity.mandatory_start is not None:
        start = min([activity.mandatory_start, *constraints.starts])
        if activity.is_placed_by_resources:
            return Limits([], [finish_that_pins_start(activity, start), project_end, *constraints.finishes])
        return Limits([start], [*constraints.finishes, project_end])
    if activity.mandatory_finish is not None:
        if activity.expected_finish is not None:  # it no longer pins, it only limits
            return Limits(following.starts, [*following.finishes, activity.mandatory_finish])
        return Limits([], [min([activity.mandatory_finish, project_end, *constraints.finishes])])
    # Start On and Start On or Before pin only work its resources have something to place, unlike a mandatory start
    if activity.followed_minutes is not None:
        constraints = _as_finish_limits(activity, constraints)
    return Limits(following.starts + constraints.starts, following.finishes + constraints.finishes)


def _late_constraints(activity: Activity) -> Limits:
    """Return the dates of the "On" and "On or Before" constraints, by the end they hold.

    Work under way keeps only the ones on its finish, and none beside a Start On or Before or a mandatory date
    (docs/cpm-evidence.md, "Constraints on work under way").
    """
    if activity.is_under_way and any(code in RELEASING_WORK_UNDER_WAY for code, _ in activity.constraints):
        return Limits([], [])
    limits = Limits([], [])
    for constraint, date in activity.constraints:
        end = LATE_CONSTRAINTS.get(constraint)
        if end == "finish":
            limits.finishes.append(date)
        elif end == "start" and not activity.is_under_way:
            limits.starts.append(date)
    return limits


def _as_finish_limits(activity: Activity, limits: Limits) -> Limits:
    """Return the start limits as finish limits: on work its resources place, P6 holds the late finish."""
    return Limits([], [finish_that_pins_start(activity, date) for date in limits.starts] + limits.finishes)


# --- placement -------------------------------------------------------------------------------------------------


def latest_dates(activity: Activity, limits: Limits, link_finishes: list[pd.Timestamp]) -> Dates:
    """Return the latest start and finish within the limits, written the way P6 shows them.

    - work finishes when a working period closes: before a successor that starts at 08:00, it finishes at 17:00
      the evening before. So do a finish milestone and work with nothing left to do;
    - a start milestone stays on its limit, or moves back to the last working time when it is off it;
    - a limit on the start that is tighter than the finish places the work: it is written where it stands, or at
      the close before it when it is off working time (Friday 17:00, not Monday 07:00). When an FS / FF
      successor (``link_finishes``) gives the very same finish, the start is written at the opening instead.
    """
    axis, minutes = activity.axis, activity.remaining_minutes
    if activity.is_start_milestone:
        instant = axis.keep_or_previous(min(limits.starts + limits.finishes))
        return instant, instant
    if activity.is_finish_milestone or minutes == 0:
        instant = axis.snap_finish(min(limits.starts + limits.finishes))
        return instant, instant
    start = finish = None
    if limits.finishes:
        finish = axis.snap_finish(min(limits.finishes))
        start = axis.add(finish, -minutes, finish=False)
    if not limits.starts:
        return start, finish
    start_limit = axis.keep_or_previous(min(limits.starts))
    finish_from_limit = axis.add(start_limit, minutes, finish=True)
    is_same_as_link = finish_from_limit == finish and finish in link_finishes
    if start is None or (start_limit < start and not is_same_as_link):
        return start_limit, finish_from_limit
    return start, finish
