"""The constraint As Late As Possible: the work moves right by its free float.

Its early dates become the latest its successors' early dates allow. The late dates stay those of the backward
pass.

Example: B can finish on Wednesday and its successor starts on Friday: B moves to finish on Thursday evening.
"""

from __future__ import annotations

import pandas as pd

from ...resource_placement import BackwardPlacement, ForwardPlacement, place_backward, place_forward
from ..network.activity import Activity, Dates
from ..network.recalculation import Recalculation
from .backward import Limits, latest_dates


def move_to_late_dates(
    run: Recalculation, activity: Activity, start_limits: list[pd.Timestamp], finish_limits: list[pd.Timestamp]
) -> None:
    """Move the early dates of an activity to the latest its successors allow, when that is later.

    Later: a later finish; or, on work its resources place, the same finish with a later start, when a resource
    has time to spare before it.
    """
    if activity.is_placed_by_resources:
        placement = _late_placement_of_resources(run, activity, start_limits, finish_limits)
        if placement is None:
            return
        start, finish = placement.start, placement.finish
        is_later = (finish, start) > (activity.early_finish, activity.remaining_start)
    else:
        placement = None
        start, finish = _late_dates_on_own_calendar(activity, start_limits, finish_limits)
        is_later = finish > activity.early_finish
    if not is_later:
        return
    activity.remaining_start, activity.early_finish = start, finish
    if activity.is_not_started:
        activity.early_start = start
    if placement is not None:
        run.assignment_early.update(placement.assignment_dates)


def _late_dates_on_own_calendar(
    activity: Activity, start_limits: list[pd.Timestamp], finish_limits: list[pd.Timestamp]
) -> Dates:
    """Return the latest dates within the limits; as early dates, work left to do starts at an opening."""
    start, finish = latest_dates(activity, Limits(start_limits, finish_limits), link_finishes=[])
    has_work = not activity.is_milestone and activity.remaining_minutes
    return activity.axis.snap_start(start) if has_work else start, finish


# --- work its resources place ----------------------------------------------------------------------------------


def _late_placement_of_resources(
    run: Recalculation, activity: Activity, start_limits: list[pd.Timestamp], finish_limits: list[pd.Timestamp]
) -> ForwardPlacement | BackwardPlacement | None:
    """Return where the assignments move to, None when there is no working time to move into.

    The work runs back from the earliest of its limits. A limit on the start (SS, SF) counts as that start plus
    the working time the early dates take, not the duration stored. With no work left, it runs forward from the
    limit. A start off the activity's calendar moves on to the next opening. Sources: docs/cpm-evidence.md, "As
    Late As Possible on resource work".
    """
    axis = activity.axis
    assignments = activity.placing_assignments
    limit = min(finish_limits + _start_limits_as_finishes(activity, start_limits))
    if axis.between(activity.early_finish, limit) <= 0:
        return None
    minutes = {assignment.taskrsrc_id: run.assignment_minutes[assignment.taskrsrc_id] for assignment in assignments}
    if not any(left > 0 for left in minutes.values()):
        return place_forward(axis, assignments, minutes, axis.snap_start(limit), None, None)
    placement = place_backward(axis, assignments, minutes, limit, None)
    stretched_finish = _finish_stretched_to_start_limit(activity, placement, start_limits, finish_limits)
    if stretched_finish is not None and stretched_finish > limit:
        placement = place_backward(axis, assignments, minutes, stretched_finish, None)
        if not has_multiple_float_paths(run):
            minutes_before = axis.between(activity.remaining_start, activity.early_finish)
            activity.stretched_from = (axis.snap_start(min(start_limits)), minutes_before)
    opening = axis.snap_start(placement.start)
    if opening != placement.start:
        return place_forward(axis, assignments, minutes, opening, None, None)
    return placement


def _start_limits_as_finishes(activity: Activity, start_limits: list[pd.Timestamp]) -> list[pd.Timestamp]:
    """Return the finish the earliest start limit gives, in a list; empty without a start limit."""
    if not start_limits:
        return []
    axis, first = activity.axis, min(start_limits)
    minutes = axis.between(activity.remaining_start, activity.early_finish) or activity.remaining_minutes
    return [axis.add(first, minutes, finish=True) if minutes > 0 else first]


def _finish_stretched_to_start_limit(
    activity: Activity,
    placement: BackwardPlacement,
    start_limits: list[pd.Timestamp],
    finish_limits: list[pd.Timestamp],
) -> pd.Timestamp | None:
    """Return the finish of work that, moved, would still start before its start limit; None when it does not.

    The work is carried to that limit with the working time it takes there, or its stored duration when longer,
    and no later than a finish limit.
    """
    axis = activity.axis
    if not start_limits or axis.between(placement.start, min(start_limits)) <= 0:
        return None
    minutes = max(axis.between(placement.start, placement.finish), activity.remaining_minutes)
    return min([axis.add(min(start_limits), minutes, finish=True), *finish_limits])


# --- multiple float paths ----------------------------------------------------------------------------------------


def has_multiple_float_paths(run: Recalculation) -> bool:
    """Tell whether the project asks P6 to calculate multiple float paths."""
    return (run.snapshot.options.get("sched", {}) or {}).get("enable_multiple_longest_path_calc") == "Y"


def is_on_float_paths(run: Recalculation, activity: Activity) -> bool:
    """Tell whether an activity is on the float paths the project asks for.

    The one they end at, or one that leads to it; every activity where the options name no end.
    """
    if not has_multiple_float_paths(run):
        return False
    if run.codes_on_float_paths is None:
        run.codes_on_float_paths = _activities_leading_to_the_end(run)
    return activity.code in run.codes_on_float_paths


def _activities_leading_to_the_end(run: Recalculation) -> set[str]:
    """Return the activity the float paths end at and all that lead to it, through links of any type."""
    end_id = str(run.snapshot.options["sched"].get("key_activity_for_multiple_longest_paths") or "")
    tasks = run.snapshot.tasks
    ends = tasks.loc[tasks["task_id"].astype(str) == end_id, "task_code"]
    if ends.empty:
        return set(run.activities)
    predecessors = run.snapshot.relationships.groupby("succ_code")["pred_code"].agg(list).to_dict()
    leading: set[str] = set()
    pending = [ends.iloc[0]]
    while pending:
        code = pending.pop()
        if code not in leading:
            leading.add(code)
            pending.extend(predecessors.get(code, []))
    return leading
