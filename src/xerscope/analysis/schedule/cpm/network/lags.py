"""How much of a lag still counts, and the instant a link is measured from.

A lag starts to run when the predecessor starts (SS, SF) or finishes (FS, FF). Once that has happened, only the
part not yet elapsed at the data date separates the two activities.

Example: SS + 3 days, the predecessor started 2 working days ago: 1 day of lag is left.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from .....xer.calendar import TimeAxis
from ...resource_placement import shift
from .activity import Activity, Link

if TYPE_CHECKING:
    from .recalculation import Recalculation


def lag_left(run: Recalculation, activity: Activity, axis: TimeAxis, lag_minutes: float) -> float:
    """Return what is left at the data date of a lag that runs from the start of an activity.

    The whole lag when the activity is not under way. A lead (a negative lag) is returned as it is. Time spent
    suspended counts as elapsed here: the early dates add it back first (``lag_with_suspension``).
    """
    if not activity.is_under_way or lag_minutes <= 0 or activity.actual_start is None:
        return lag_minutes
    return max(0.0, lag_minutes - _minutes_elapsed(run, axis, activity.actual_start))


def _minutes_elapsed(run: Recalculation, axis: TimeAxis, since: pd.Timestamp) -> float:
    """Return the working minutes from an instant to the data date, 0 when it is later."""
    return max(0, axis.between(since, run.data_date))


# --- forward: from the predecessor to the successor --------------------------------------------------


def lag_with_suspension(run: Recalculation, link: Link) -> float:
    """Return the lag of an SS / SF link counted from the predecessor's actual start, for the early dates.

    It is longer by the time the predecessor sat suspended before the data date: a suspended activity does not
    run its lag. The backward pass does count that time as elapsed (docs/cpm-evidence.md, "Suspended
    predecessor"). A lead, a lag of 0 and any lag under Actual Dates stay as they are.
    """
    predecessor = link.predecessor
    has_started = not predecessor.is_not_started and predecessor.actual_start is not None
    if not has_started or link.lag_minutes <= 0 or run.is_actual_dates:
        return link.lag_minutes
    return link.lag_minutes + _minutes_suspended(run, predecessor, link.axis)


def _minutes_suspended(run: Recalculation, activity: Activity, axis: TimeAxis) -> int:
    """Return the working minutes an activity sat suspended between its actual start and the data date."""
    if activity.suspend_date is None or activity.actual_start is None:
        return 0
    suspended_from = max(activity.suspend_date, activity.actual_start)
    resumed_at = run.data_date if activity.resume_date is None else min(activity.resume_date, run.data_date)
    return axis.between(suspended_from, resumed_at) if suspended_from < resumed_at else 0


def start_and_lag(run: Recalculation, link: Link) -> tuple[pd.Timestamp, float]:
    """Return the instant an SS / SF link is measured from, and the lag to add to it.

    P6's option "Calculate start-to-start lag from" decides for a predecessor under way:

    - Early Start (default): from the start of its remaining work, plus the lag not yet elapsed;
    - Actual Start: from its actual start, plus the whole lag. An SF link stays on Early Start.

    Under Actual Dates the option is disabled: actual start. A predecessor not started has one start and the
    whole lag; a finished one is measured from its actual start.
    """
    predecessor = link.predecessor
    if predecessor.is_not_started or predecessor.actual_start is None:
        return predecessor.remaining_start, link.lag_minutes
    lag_from_actual_start = lag_with_suspension(run, link)
    is_from_early_start = run.options.lag_from_early_start or link.link_type == "SF"
    if not predecessor.is_under_way or not is_from_early_start or run.is_actual_dates:
        return predecessor.actual_start, lag_from_actual_start
    # Progress Override measures from the data date itself, not from the next opening of the predecessor's
    # calendar (docs/cpm-evidence.md, "SS lag under Progress Override")
    remaining_start = run.data_date if run.is_progress_override else predecessor.remaining_start
    # a lead is over: the successor starts no earlier than the remaining work
    return remaining_start, max(0.0, lag_left(run, predecessor, link.axis, lag_from_actual_start))


def earliest_date_through(run: Recalculation, link: Link) -> pd.Timestamp:
    """Return the earliest date a link allows the end of the successor it bounds.

    Example: A finishes Monday 17:00, FS + 1 day: Tuesday 17:00, so B can start on Wednesday morning.
    """
    if link.predecessor.is_finished and run.is_retained_logic:
        return _early_date_through_finished_work(run, link)
    if link.from_start:
        measured_from, lag_minutes = start_and_lag(run, link)
        return shift(link.axis, measured_from, lag_minutes)
    return shift(link.axis, link.predecessor.early_finish, link.lag_minutes)


def _early_date_through_finished_work(run: Recalculation, link: Link) -> pd.Timestamp:
    """Return the earliest date a finished predecessor allows under Retained Logic.

    Logic passes through finished work: if A (open) -> B (finished out of sequence) -> C, C still waits for A.
    B passes on the date A imposes (``passed_early``), plus the part of a positive lag not yet elapsed since B's
    actual finish (FS, FF) or start (SS, SF). Between two finished activities only the date passes. An SS link
    under "lag from Actual Start" starts from the actual start and passes nothing on.
    """
    predecessor = link.predecessor
    measured_from = predecessor.actual_start if link.from_start else predecessor.actual_finish
    if link.link_type == "SS" and not run.options.lag_from_early_start and measured_from is not None:
        return shift(link.axis, measured_from, lag_with_suspension(run, link))
    if link.successor.is_finished:
        return predecessor.passed_early
    lag_minutes = lag_with_suspension(run, link) if link.from_start else link.lag_minutes
    if lag_minutes <= 0:
        lag_minutes = 0.0
    elif measured_from is not None:
        lag_minutes = max(0.0, lag_minutes - _minutes_elapsed(run, link.axis, measured_from))
    return shift(link.axis, predecessor.passed_early, lag_minutes)


# --- backward: from the successor to the predecessor ---------------------------------------------------


def lag_to_take_back(run: Recalculation, link: Link, lag_minutes: float) -> float:
    """Return the lag that still separates the predecessor from the successor, going back.

    It mirrors the forward pass, which waits only for the lag not yet elapsed: otherwise a link that drives would
    leave negative float on a network without constraint. A lead from work already started counts for nothing
    (docs/cpm-evidence.md, "Lead from started work").
    """
    predecessor = link.predecessor
    if predecessor.is_finished:
        measured_from = predecessor.actual_start if link.from_start else predecessor.actual_finish
        elapsed = 0 if measured_from is None else _minutes_elapsed(run, link.axis, measured_from)
        return max(0.0, lag_minutes - elapsed) if lag_minutes > 0 else 0.0
    if not link.from_start:
        return lag_minutes
    if lag_minutes < 0 and predecessor.is_under_way:
        return 0.0
    return lag_left(run, predecessor, link.axis, lag_minutes)
