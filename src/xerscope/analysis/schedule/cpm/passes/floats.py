"""Float: how much an activity can slip, in working hours of its calendar.

- total float: before the end of the project moves; late finish less early finish, or the start, as the project's
  option says (``options.FLOAT_TYPE``). 0: critical;
- free float: before its first successor moves; the gap to the earliest date a successor imposes.

Example: B finishes Wednesday 17:00. Its only successor C cannot start before Friday 08:00, because of another
predecessor. B's free float is Thursday, 8 h; its total float is larger if C itself can slip.
"""

from __future__ import annotations

import pandas as pd

from ...resource_placement import shift
from ..network.activity import Activity, Link
from ..network.lags import lag_to_take_back, lag_with_suspension
from ..network.recalculation import Recalculation
from ..options import FLOAT_TYPE
from .as_late_as_possible import is_on_float_paths, move_to_late_dates
from .backward import Limits, limits_from_successors


def compute_floats(run: Recalculation) -> None:
    """Write the floats of every open activity, and move the As Late As Possible ones to the right.

    The walk is in reverse order: such an activity then sees its successors already moved, and free float is
    measured against the dates P6 finally shows.
    """
    for activity in reversed(run.order):
        if activity.is_finished:
            continue
        limits = limits_from_successors(run, activity, _is_holding, _latest_date_through)
        if activity.is_as_late_as_possible:
            _move_right(run, activity, limits)
        activity.free_float_hr = _free_float(run, activity, limits)
        activity.total_float_hr = total_float(run, activity)


def _move_right(run: Recalculation, activity: Activity, limits: Limits) -> None:
    """Move an As Late As Possible activity up to its successors, to the project finish without any."""
    if not limits.starts and not limits.finishes:
        limits.finishes = [run.finish]
    move_to_late_dates(run, activity, limits.starts, limits.finishes)


# --- free float ----------------------------------------------------------------------------------------------


def _is_holding(run: Recalculation, link: Link) -> bool:
    """Tell whether a successor limits the free float of its predecessor.

    A finished one does under Retained Logic only. Under Progress Override a successor under way does not hold
    what precedes its start; and an activity under way runs past the links from its own start, an actual too.
    """
    if link.successor.is_finished:
        return run.is_retained_logic
    if not run.is_progress_override:
        return True
    is_past_successor = link.successor.is_under_way and link.to_start
    is_past_own_start = link.predecessor.is_under_way and link.from_start
    return not is_past_successor and not is_past_own_start


def _latest_date_through(run: Recalculation, link: Link) -> pd.Timestamp:
    """Return the latest date a link allows its predecessor: the successor's early date, less the lag."""
    successor = link.successor
    if successor.is_finished:
        read_date = successor.passed_early
    else:
        read_date = successor.remaining_start if link.to_start else successor.early_finish
    lag_minutes = lag_with_suspension(run, link) if link.from_start else link.lag_minutes
    return shift(link.axis, read_date, -lag_to_take_back(run, link, lag_minutes))


def _free_float(run: Recalculation, activity: Activity, limits: Limits) -> float:
    """Return the hours the activity can slip before a successor moves, never negative.

    Without a successor, to the early finish of the project, not to the date it must finish by.
    """
    if _has_no_free_float(run, activity):
        return 0.0
    axis = activity.axis
    gaps = [axis.between(activity.early_finish, limit) / 60 for limit in limits.finishes]
    gaps += [axis.between(activity.remaining_start, limit) / 60 for limit in limits.starts]
    if not gaps:
        gaps = [axis.between(activity.early_finish, run.finish) / 60]
    return max(0.0, min(gaps))


def _has_no_free_float(run: Recalculation, activity: Activity) -> bool:
    """Tell whether P6 gives no free float, whatever the successors allow.

    To work As Late As Possible, outside the paths of "Calculate multiple float paths"; to work with an
    expected finish; to work not started whose first constraint is mandatory. The last two are observed, not
    explained (docs/cpm-evidence.md, "No free float").
    """
    if activity.is_as_late_as_possible and not is_on_float_paths(run, activity):
        return True
    if activity.expected_finish is not None or activity.is_expected_finish_ignored:
        return True
    return activity.is_not_started and activity.has_mandatory_first_constraint


# --- total float -----------------------------------------------------------------------------------------------


def total_float(run: Recalculation, activity: Activity) -> float:
    """Return the total float in hours, read the way the project's option says; finish float when it is unknown."""
    axis = activity.axis
    finish_float = axis.between(activity.early_finish, activity.late_finish) / 60
    start_float = axis.between(activity.remaining_start, activity.late_start) / 60
    if _is_start_float_run_to_late_finish(run, activity):
        start_float = _start_float_to_late_finish(activity, finish_float)
    shown = FLOAT_TYPE.get(run.options.float_type, "finish")
    if shown == "min" and run.is_progress_override and activity.is_loe and _is_loe_under_way(run, activity):
        shown = "finish"  # observed, not explained (docs/cpm-evidence.md, "Smallest float of a level of effort")
    return {"finish": finish_float, "start": start_float, "min": min(finish_float, start_float)}[shown]


def _is_start_float_run_to_late_finish(run: Recalculation, activity: Activity) -> bool:
    """Tell whether P6 runs the start float to the late finish less the work, not to the late start.

    Under the two options that only come from imported files; and under Progress Override on work under way its
    resources place, unless P6's own "Start Float" is chosen (docs/cpm-evidence.md, "Start float").
    """
    float_type = run.options.float_type
    if float_type in ("FT_Start", "FT_Total"):
        return True
    is_released = activity.is_placed_by_resources and activity.is_under_way and run.is_progress_override
    return is_released and float_type != "FT_SS"


def _start_float_to_late_finish(activity: Activity, finish_float: float) -> float:
    """Return that start float: the finish float, except for As Late As Possible work stretched to a start limit.

    That work counts from the opening of its limit to the late finish less the work it spanned before it moved.
    """
    if activity.stretched_from is None:
        return finish_float
    opening, minutes_before = activity.stretched_from
    axis = activity.axis
    return axis.between(opening, axis.add(activity.late_finish, -minutes_before, finish=False)) / 60


def _is_loe_under_way(run: Recalculation, loe: Activity) -> bool:
    """Tell whether P6 has started a level of effort: the file says so, or a date it is tied to has come.

    That date is the actual start of an SS predecessor or the actual finish of a finished FS one, plus the lag.
    """
    if loe.is_under_way:
        return True
    dates = []
    for link in loe.predecessors:
        actual_date = None
        if link.link_type == "SS":
            actual_date = link.predecessor.actual_start
        elif link.link_type == "FS" and link.predecessor.is_finished:
            actual_date = link.predecessor.actual_finish
        if actual_date is not None:
            dates.append(shift(link.axis, actual_date, link.lag_minutes))
    return bool(dates) and loe.axis.between(run.data_date, min(dates)) <= 0
