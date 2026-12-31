"""Dates of resource-dependent work: when it starts and finishes, and when it must at the latest.

An activity of type Resource Dependent is not scheduled on its own calendar: each of its driving assignments
works its remaining minutes on the calendar of its resource, after its own lag, and the activity spans them.

Example: activity and crew work Monday to Friday 08:00-16:00, an inspector Tuesday to Thursday 08:00-16:00. The
crew has 16 h left, the inspector 8 h, and the activity can start on Monday 08:00.

- Forward: the crew works Monday 08:00 to Tuesday 16:00, the inspector Tuesday 08:00 to 16:00. The activity runs
  from Monday 08:00 to Tuesday 16:00.
- Backward, to finish by Friday 16:00: the crew works Thursday 08:00 to Friday 16:00. The inspector is off on
  Friday and works Thursday 08:00 to 16:00. The late dates are Thursday 08:00 and Friday 16:00.

Read ``place_forward`` (early dates), then ``place_backward`` (late dates). Each is followed by its steps, and the
moves both share come last. A bound is a date the activity's logic or constraints give. Going forward, the finish
bound is the earliest finish its FF and SF links allow. Going back, the finish bound is the latest finish allowed,
and the start bound the latest start an SS or SF link, or a start constraint, allows.

The functions are pure: assignments, the activity's time axis and its bounds in, dates out.
``cpm/passes/resource_work.py`` computes the bounds and records the answer. The P6 output each rule was read
from is in docs/cpm-evidence.md, "Resource work".
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ...xer.calendar import TimeAxis

AssignmentDates = dict[str, tuple[pd.Timestamp, pd.Timestamp]]  # taskrsrc_id -> start, finish
AssignmentMinutes = dict[str, float]  # taskrsrc_id -> remaining minutes


@dataclass
class Assignment:
    """One open assignment as the CPM schedules it."""

    taskrsrc_id: str
    rsrc: str
    axis: TimeAxis  # of the resource's calendar
    lag_minutes: float  # remaining assignment lag
    duration_minutes: float | None  # remaining duration (None = the activity's)
    driving: bool


# --- early dates ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ForwardPlacement:
    """Early dates of a resource-dependent activity and of each of its driving assignments."""

    start: pd.Timestamp
    finish: pd.Timestamp
    assignment_minutes: AssignmentMinutes  # as placed
    assignment_dates: AssignmentDates
    expected_finish_applies: bool


def place_forward(
    axis: TimeAxis,
    assignments: list[Assignment],
    minutes_before_expected_finish: AssignmentMinutes,
    lower_start: pd.Timestamp,
    finish_bound: pd.Timestamp | None,
    expected_date: pd.Timestamp | None,
) -> ForwardPlacement:
    """Return the early dates, given the earliest start the logic allows (``lower_start``).

    An expected finish resizes the work first. A finish bound may then move the start later. Every assignment
    runs forward from that one start. The activity starts where the first of them opens, before its lag, and
    finishes with the last.
    """
    minutes, expected_applies = sized_minutes(
        assignments, minutes_before_expected_finish, lower_start, finish_bound, expected_date
    )
    bound_start = start_set_by_finish_bound(axis, assignments, minutes, finish_bound)
    is_set_by_bound = bound_start is not None and bound_start > lower_start
    activity_start = bound_start if is_set_by_bound else lower_start
    openings, dates = assignment_dates_from(assignments, minutes, activity_start, finish_bound)
    finish = max(assignment_finish for _, assignment_finish in dates.values())
    if is_set_by_bound:
        finish = finish_printed_at_bound(axis, finish, finish_bound)
    return ForwardPlacement(min(openings), finish, minutes, dates, expected_applies)


def sized_minutes(
    assignments: list[Assignment],
    minutes_before_expected_finish: AssignmentMinutes,
    lower_start: pd.Timestamp,
    finish_bound: pd.Timestamp | None,
    expected_date: pd.Timestamp | None,
) -> tuple[AssignmentMinutes, bool]:
    """Return the remaining minutes of each assignment, and whether an expected finish set any of them.

    Where it applies, the work is what the assignment's calendar holds from its own start to the expected finish
    (docs/cpm-evidence.md, "Early placement").
    """
    minutes, expected_applies = {}, False
    for assignment in assignments:
        assignment_minutes = minutes_before_expected_finish[assignment.taskrsrc_id]
        assignment_start = lagged_start(assignment, lower_start)
        if is_expected_finish_applied(expected_date, assignment_start, finish_bound):
            assignment_minutes = float(assignment.axis.between(assignment_start, expected_date))
            expected_applies = True
        minutes[assignment.taskrsrc_id] = assignment_minutes
    return minutes, expected_applies


def is_expected_finish_applied(
    expected_date: pd.Timestamp | None, assignment_start: pd.Timestamp, finish_bound: pd.Timestamp | None
) -> bool:
    """Whether the expected finish sets the remaining work of an assignment.

    It does when there is one, after the assignment's start and not before the finish bound.
    """
    if expected_date is None or not expected_date > assignment_start:
        return False
    return finish_bound is None or expected_date >= finish_bound


def start_set_by_finish_bound(
    axis: TimeAxis, assignments: list[Assignment], minutes: AssignmentMinutes, finish_bound: pd.Timestamp | None
) -> pd.Timestamp | None:
    """Return the start a finish bound gives the activity, None when it gives none.

    A bound off the activity calendar's working time first moves to its next opening. Each assignment that counts
    reaches it at its own calendar's last close at or before it, its work and then its lag before. The earliest of
    those starts, at the activity calendar's next opening (docs/cpm-evidence.md, "Finish bound on resource work").
    """
    if finish_bound is None:
        return None
    bound = axis.keep_or_next(finish_bound)
    has_work = _has_work_left(assignments, minutes)
    latest_starts = [
        _latest_start_to_reach(assignment, minutes[assignment.taskrsrc_id], bound)
        for assignment in assignments
        if not _is_left_out_of_finish_bound(assignment, minutes[assignment.taskrsrc_id], has_work)
    ]
    return axis.snap_start(min(latest_starts)) if latest_starts else None


def _has_work_left(assignments: list[Assignment], minutes: AssignmentMinutes) -> bool:
    """Tell whether any assignment still has work to do."""
    return any(minutes[assignment.taskrsrc_id] > 0 for assignment in assignments)


def _is_left_out_of_finish_bound(assignment: Assignment, assignment_minutes: float, has_work: bool) -> bool:
    """Tell whether an assignment has no say in the start a finish bound gives.

    One with no work left has none, unless it has a lag and another assignment still has work.
    """
    is_lag_beside_work = assignment.lag_minutes > 0 and has_work
    return assignment_minutes <= 0 and not is_lag_beside_work


def _latest_start_to_reach(assignment: Assignment, assignment_minutes: float, bound: pd.Timestamp) -> pd.Timestamp:
    """Return the latest start from which an assignment still finishes by the bound, its work and lag before."""
    work_start = assignment.axis.add(bound, -assignment_minutes, finish=False)
    return shift(assignment.axis, work_start, -assignment.lag_minutes)


def assignment_dates_from(
    assignments: list[Assignment],
    minutes: AssignmentMinutes,
    activity_start: pd.Timestamp,
    finish_bound: pd.Timestamp | None,
) -> tuple[list[pd.Timestamp], AssignmentDates]:
    """Return where each assignment opens, and its start and finish, all run from one activity start.

    It opens at its own calendar's first working time at or after that start and works after its lag: a resource
    that opens later, or has that day off, starts later (docs/cpm-evidence.md, "Early placement"). One with no work
    left sits where it starts; a finish bound moves it only when no assignment has work left ("Assignment with no
    work left").
    """
    is_held_by_bound = finish_bound is not None and not _has_work_left(assignments, minutes)
    bound_if_no_work = finish_bound if is_held_by_bound else None
    openings, dates = [], {}
    for assignment in assignments:
        assignment_minutes = minutes[assignment.taskrsrc_id]
        opening, start, finish = _early_dates_from(assignment, assignment_minutes, activity_start, bound_if_no_work)
        openings.append(opening)
        dates[assignment.taskrsrc_id] = (start, finish)
    return openings, dates


def _early_dates_from(
    assignment: Assignment,
    assignment_minutes: float,
    activity_start: pd.Timestamp,
    bound_if_no_work: pd.Timestamp | None,
) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    """Return where one assignment opens, its start and its finish.

    ``bound_if_no_work`` is the finish bound when no assignment has work left, else None.
    """
    opening = assignment.axis.snap_start(activity_start)
    start = lagged_start(assignment, opening)
    if assignment_minutes > 0:
        return opening, start, assignment.axis.add(start, assignment_minutes, finish=True)
    if bound_if_no_work is not None:
        opening, start = _carried_to_finish_bound(assignment, opening, start, bound_if_no_work)
    return opening, start, start


def _carried_to_finish_bound(
    assignment: Assignment, opening: pd.Timestamp, start: pd.Timestamp, finish_bound: pd.Timestamp
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return the opening and start of an assignment with no work, held to the finish bound.

    Each moves on to the first working time at or after the bound (less the lag for the opening) where earlier.
    """
    start = max(start, assignment.axis.snap_start(finish_bound))
    opening = max(opening, shift(assignment.axis, start, -assignment.lag_minutes))
    return opening, start


def finish_printed_at_bound(axis: TimeAxis, finish: pd.Timestamp, finish_bound: pd.Timestamp) -> pd.Timestamp:
    """Return the early finish of work whose start the finish bound set.

    With no activity working time between the two, it is written no earlier than the bound as it stands on the
    activity calendar (at a close, or the next opening after it).
    """
    if axis.between(min(finish, finish_bound), max(finish, finish_bound)) == 0:
        return max(finish, axis.keep_or_next(finish_bound))
    return finish


# --- late dates -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BackwardPlacement:
    """Late dates of a resource-dependent activity and of each of its driving assignments."""

    start: pd.Timestamp
    finish: pd.Timestamp
    assignment_dates: AssignmentDates
    start_bound: pd.Timestamp | None = None  # as it binds, None where it does not


@dataclass(frozen=True)
class LateAssignment:
    """Late dates of one assignment, and what the activity's dates need from it."""

    start: pd.Timestamp
    finish: pd.Timestamp
    activity_start: pd.Timestamp  # the late start this assignment gives the activity
    has_taken_bound: bool = False  # its dates come from the start bound
    bound_taken_by_lag: pd.Timestamp | None = None  # the bound it took, for a lagged assignment with no work


def place_backward(
    axis: TimeAxis,
    assignments: list[Assignment],
    minutes: AssignmentMinutes,
    late_finish_bound: pd.Timestamp | None,
    late_start_bound: pd.Timestamp | None,
) -> BackwardPlacement:
    """Return the late dates, given the latest finish and the latest start the logic allows.

    Each assignment runs back from the activity calendar's last close at or before the finish bound. The start
    bound is used only where the late start does not already meet it and it moves some assignment's finish
    earlier (docs/cpm-evidence.md, "Late placement" and "Late start bound on resource work"). ``start_bound``
    of the answer is that bound, at the activity calendar's close before it when off its working time, for
    ``start_printed_at_bound``.
    """
    if late_finish_bound is None:
        late_finish_bound = _finish_run_from_start_bound(assignments, minutes, late_start_bound)
    finish_limit = axis.snap_finish(late_finish_bound)
    start_bound = held_start_bound(assignments, minutes, finish_limit, late_start_bound)
    bound_at = None if start_bound is None else axis.keep_or_previous(start_bound)
    placed = _late_assignments(axis, assignments, minutes, finish_limit, bound_at)
    if bound_at is not None and not _is_moving_a_finish_earlier(assignments, placed, late_finish_bound):
        bound_at = None
        placed = _late_assignments(axis, assignments, minutes, finish_limit, bound_at)
    dates = {
        assignment.taskrsrc_id: (late.start, late.finish) for assignment, late in zip(assignments, placed, strict=True)
    }
    start = min(late.activity_start for late in placed)
    finish = max(late.finish for late in placed)
    return BackwardPlacement(start, finish, dates, bound_at)


def _finish_run_from_start_bound(
    assignments: list[Assignment], minutes: AssignmentMinutes, late_start_bound: pd.Timestamp
) -> pd.Timestamp:
    """Return the late finish of work with a pinned start and no finish bound: it runs forward from the pin."""
    return max(
        finish_run_from(assignment, lagged_start(assignment, late_start_bound), minutes[assignment.taskrsrc_id])
        for assignment in assignments
    )


def held_start_bound(
    assignments: list[Assignment],
    minutes: AssignmentMinutes,
    finish_limit: pd.Timestamp,
    late_start_bound: pd.Timestamp | None,
) -> pd.Timestamp | None:
    """Return the start bound, or None where the activity's late start already meets it.

    That late start is the earliest of the assignments' own, each run back from the finish limit with its work
    and its lag. Where it is earlier than the bound, no assignment takes the bound, not even one whose own late
    start is later.
    """
    if late_start_bound is None:
        return None
    earliest_late_start = min(
        shift(
            assignment.axis,
            run_back(assignment, minutes[assignment.taskrsrc_id], finish_limit),
            -assignment.lag_minutes,
        )
        for assignment in assignments
    )
    return None if late_start_bound > earliest_late_start else late_start_bound


def run_back(assignment: Assignment, assignment_minutes: float, finish_limit: pd.Timestamp) -> pd.Timestamp:
    """Return the start of work run back from the assignment's last close at or before a limit."""
    finish = assignment.axis.snap_finish(finish_limit)
    if assignment_minutes > 0:
        return assignment.axis.add(finish, -assignment_minutes, finish=False)
    return finish


def _late_assignments(
    axis: TimeAxis,
    assignments: list[Assignment],
    minutes: AssignmentMinutes,
    finish_limit: pd.Timestamp,
    bound_at: pd.Timestamp | None,
) -> list[LateAssignment]:
    """Return the late dates of each assignment, on a common finish where the start bound sets one."""
    placed = [
        assignment_late_dates(axis, assignment, minutes[assignment.taskrsrc_id], finish_limit, bound_at)
        for assignment in assignments
    ]
    if len(assignments) > 1 and any(late.has_taken_bound for late in placed):
        return common_late_finish(axis, assignments, minutes, placed)
    return placed


def assignment_late_dates(
    axis: TimeAxis,
    assignment: Assignment,
    assignment_minutes: float,
    finish_limit: pd.Timestamp,
    bound_at: pd.Timestamp | None,
) -> LateAssignment:
    """Return the late dates of one driving assignment, on its own calendar.

    It runs back from the finish limit. A start bound, read at the assignment's next opening at or after it,
    binds where it is no later than the late start so found. The assignment then starts at the bound, its lag
    later, and runs forward. With neither work nor lag, it sits at its last working time at or before the
    earlier of the limit and the bound (docs/cpm-evidence.md, "Late start bound on resource work").
    """
    calendar = assignment.axis
    lag_minutes = assignment.lag_minutes
    bound = None if bound_at is None else calendar.snap_start(bound_at)
    if assignment_minutes <= 0 and not lag_minutes:
        finish = calendar.snap_finish(finish_limit if bound is None else min(finish_limit, bound))
        return LateAssignment(finish, finish, finish)
    start = run_back(assignment, assignment_minutes, finish_limit)
    activity_start = shift(calendar, start, -lag_minutes)
    if bound is None or bound > activity_start:
        return LateAssignment(start, calendar.snap_finish(finish_limit), activity_start)
    activity_start = calendar.keep_or_previous(bound)
    start = calendar.snap_start(shift(calendar, activity_start, lag_minutes))
    if assignment_minutes <= 0:
        return lag_only_at_bound(axis, assignment, start, activity_start)
    return work_from_bound(axis, assignment, assignment_minutes, start)


def lag_only_at_bound(
    axis: TimeAxis, assignment: Assignment, start: pd.Timestamp, bound: pd.Timestamp
) -> LateAssignment:
    """Return the late dates of an assignment with no work and a lag that took the bound.

    It finishes where its lag lands, at the activity calendar's last working time at or before it. The activity
    gets the earlier of the bound and the lag counted back from that finish.
    """
    finish = axis.snap_finish(start)
    start_back_from_finish = assignment.axis.add(finish, -assignment.lag_minutes, finish=False)
    return LateAssignment(start, finish, min(bound, start_back_from_finish), True, bound)


def work_from_bound(
    axis: TimeAxis, assignment: Assignment, assignment_minutes: float, start: pd.Timestamp
) -> LateAssignment:
    """Return the late dates of an assignment with work that took the bound, run forward from its start.

    A finish the activity calendar does not work moves back to that calendar's close before it, or to the
    assignment's last working time before the close. The work then runs back from there.
    """
    calendar = assignment.axis
    finish = calendar.add(start, assignment_minutes, finish=True)
    close = calendar.snap_finish(axis.snap_finish(finish))
    if close < finish:
        finish = close
        start = calendar.add(finish, -assignment_minutes, finish=False)
    return LateAssignment(start, finish, shift(calendar, start, -assignment.lag_minutes), True)


def common_late_finish(
    axis: TimeAxis, assignments: list[Assignment], minutes: AssignmentMinutes, placed: list[LateAssignment]
) -> list[LateAssignment]:
    """Return every assignment run back from the one late finish a bound gives two or more of them.

    That finish is the latest any of them reaches, at the activity calendar's last close at or before it
    (docs/cpm-evidence.md, "Common late finish").
    """
    late_finish = axis.snap_finish(max(late.finish for late in placed))
    return [
        _run_back_from_common_finish(assignment, minutes[assignment.taskrsrc_id], late_finish, late)
        for assignment, late in zip(assignments, placed, strict=True)
    ]


def _run_back_from_common_finish(
    assignment: Assignment, assignment_minutes: float, late_finish: pd.Timestamp, late: LateAssignment
) -> LateAssignment:
    """Return the late dates of one assignment from the common finish.

    A lagged assignment with no work that did not take the bound keeps the dates it had.
    """
    calendar = assignment.axis
    finish = calendar.snap_finish(late_finish)
    if assignment_minutes > 0:
        start = calendar.add(finish, -assignment_minutes, finish=False)
        return LateAssignment(start, finish, shift(calendar, start, -assignment.lag_minutes), True)
    if not assignment.lag_minutes:
        return LateAssignment(finish, finish, finish, late.has_taken_bound)
    if late.bound_taken_by_lag is None:
        return late
    start_back_from_finish = calendar.add(finish, -assignment.lag_minutes, finish=False)
    activity_start = min(late.bound_taken_by_lag, start_back_from_finish)
    return LateAssignment(late.start, finish, activity_start, True, late.bound_taken_by_lag)


def _is_moving_a_finish_earlier(
    assignments: list[Assignment], placed: list[LateAssignment], late_finish_bound: pd.Timestamp
) -> bool:
    """Tell whether some assignment finishes before its own last close at or before the finish bound."""
    return any(
        late.finish < assignment.axis.snap_finish(late_finish_bound)
        for assignment, late in zip(assignments, placed, strict=True)
    )


def start_printed_at_bound(axis: TimeAxis, placement: BackwardPlacement) -> pd.Timestamp:
    """Return the late start to show: the assignments' late start, or the start bound as it binds.

    The bound when the late start is at or after it with no activity working time between the two
    (docs/cpm-evidence.md, "How a late start of resource work is written").
    """
    bound = placement.start_bound
    if bound is not None and placement.start >= bound and axis.between(bound, placement.start) == 0:
        return bound
    return placement.start


# --- moves both passes share ----------------------------------------------------------------------------


def shift(axis: TimeAxis, instant: pd.Timestamp, lag_minutes: float) -> pd.Timestamp:
    """``instant`` moved by a lag (a lead when negative) in working minutes of ``axis``."""
    return instant if lag_minutes == 0 else axis.add(instant, lag_minutes, finish=lag_minutes > 0)


def lagged_start(assignment: Assignment, measured_from: pd.Timestamp) -> pd.Timestamp:
    """Start of an assignment placed from an instant: shifted by its lag, on its calendar."""
    return assignment.axis.snap_start(shift(assignment.axis, measured_from, assignment.lag_minutes))


def finish_run_from(assignment: Assignment, assignment_start: pd.Timestamp, duration_minutes: float) -> pd.Timestamp:
    """Finish of an assignment that works its duration from a start, on its calendar.

    The start itself when no work is left.
    """
    if not duration_minutes:
        return assignment_start
    return assignment.axis.add(assignment_start, duration_minutes, finish=True)
