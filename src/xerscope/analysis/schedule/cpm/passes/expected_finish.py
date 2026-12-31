"""Expected finish: the finish date the planner types, which sets the remaining duration of the work.

P6's option "Use Expected Finish Dates". The early finish becomes that date, and the remaining duration what
is left between the start and it. This file holds the case of work dated on its own calendar; work placed by
its resources is sized assignment by assignment (``resource_work.place_early``), and a milestone only waits for
the date (``forward._date_open_work``). Sources: docs/cpm-evidence.md, "Expected finish".

Example: A has 2 days left, from Monday 08:00, and is expected to finish on Thursday 17:00. It finishes then, its
remaining duration becomes 4 days (32 h), and its finish-to-start successor starts on Friday 08:00.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from ..network.activity import Activity, Dates
from ..network.lags import earliest_date_through

if TYPE_CHECKING:
    from ..network.recalculation import Recalculation


def ignore_if_no_working_time(activity: Activity, start_bound: pd.Timestamp) -> None:
    """Set the expected finish aside when it leaves no working time to work that has an assignment."""
    is_concerned = activity.has_assignment and not activity.is_milestone and not activity.is_placed_by_resources
    if not is_concerned or activity.expected_finish is None:
        return
    if activity.axis.between(activity.axis.snap_start(start_bound), activity.expected_finish) <= 0:
        activity.expected_finish = None
        activity.is_expected_finish_ignored = True


def dates_with_expected_finish(
    run: Recalculation,
    activity: Activity,
    start_bounds: list[pd.Timestamp],
    finish_bounds: list[pd.Timestamp],
    dates_of_file_duration: Dates,
) -> Dates:
    """Return the early dates of work with an expected finish, and size its remaining duration to them.

    The finish is the expected finish, or the start when the date is before it (nothing left to do). A finish
    bound (FF, SF) later than that wins: the work, sized the same way, is then placed back from the bound. In
    the cases of ``_is_file_duration_kept`` the date sizes nothing: ``dates_of_file_duration`` stand.
    """
    axis = activity.axis
    start = axis.snap_start(max(start_bounds))
    if activity.expected_finish < start and not run.options.collapse_early_expected_finish:
        return dates_of_file_duration
    # off working time, or on an opening, it closes the working period before it
    finish = max(axis.snap_finish(activity.expected_finish), start)
    finish_bound = axis.keep_or_next(max(finish_bounds)) if finish_bounds else None
    # compared in working time: 17:00 and the next 08:00 are the same instant of work
    is_bound_later = finish_bound is not None and axis.work(finish) < axis.work(finish_bound)
    if _is_file_duration_kept(run, activity, start, dates_of_file_duration[0], is_bound_later):
        return dates_of_file_duration
    activity.sized_minutes = float(axis.between(start, finish))
    if is_bound_later:
        return axis.add(finish_bound, -activity.sized_minutes, finish=False), finish_bound
    return start, finish


def _is_file_duration_kept(
    run: Recalculation, activity: Activity, start: pd.Timestamp, start_of_file_duration: pd.Timestamp, is_bound_later
) -> bool:
    """Tell whether the file's remaining duration stays, though there is an expected finish.

    - without an FF / SF predecessor: when a finish bound is later than the expected finish;
    - with one, when a finish bound is later or the date comes before the start: if no FS / SS predecessor
      holds the start, or if the finish bound already pushes the start with the file's duration.
    """
    has_finish_link = any(not link.to_start for link in activity.predecessors)
    if not has_finish_link and is_bound_later:
        return True
    if has_finish_link and (is_bound_later or activity.expected_finish < start):
        is_start_free = activity.is_under_way and run.is_progress_override  # its start is an actual
        has_start_link = any(link.to_start for link in activity.predecessors) and not is_start_free
        if start_of_file_duration > start or not has_start_link:
            return True
    return _is_finish_link_later_on_the_clock(run, activity, start)


def _is_finish_link_later_on_the_clock(run: Recalculation, activity: Activity, start: pd.Timestamp) -> bool:
    """Tell whether an FF / SF bound is after the expected finish and the start on the clock.

    On Resource Dependent work the bound then wins even when no working time separates them: observed on one
    activity. Task Dependent work, which has no P6 value, is compared in working time only.
    """
    if activity.task_type != "TT_Rsrc":
        return False
    finish_bounds = [earliest_date_through(run, link) for link in activity.predecessors if not link.to_start]
    return bool(finish_bounds) and max(finish_bounds) > max(activity.expected_finish, start)
