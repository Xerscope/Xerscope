"""Driving links, and the longest path they draw.

A link drives when it is what sets a date of its successor: without it, the successor would come earlier. The
longest path starts at the activities that finish last and goes back through driving links only: it is the chain
of work that gives the project its finish.

Example: C waits for A (ends Friday) and for B (ends Tuesday). Only A -> C drives; A is on the path, B is not.
"""

from __future__ import annotations

import pandas as pd

from ..resource_placement import shift
from .network.activity import MANDATORY, Activity, Link
from .network.lags import start_and_lag
from .network.recalculation import Recalculation
from .results import LINK_COLS

# --- one link -------------------------------------------------------------------------------------------


def is_driving(run: Recalculation, link: Link) -> bool:
    """Tell whether a link sets a date of its successor (Oracle, web services, Relationship.Driving)."""
    return _can_drive(run, link) and _is_date_set_by(link.successor, _earliest_date_through(run, link), link.to_start)


def _can_drive(run: Recalculation, link: Link) -> bool:
    """Tell whether a link may drive at all.

    Not with finished work at either end, nor into work under way under Progress Override, whose logic P6 ignores.
    """
    if link.predecessor.is_finished or link.successor.is_finished:
        return False
    return not (link.successor.is_under_way and run.is_progress_override)


def _earliest_date_through(run: Recalculation, link: Link) -> pd.Timestamp:
    """Return the earliest date the link allows its successor."""
    if not link.from_start:
        return shift(link.axis, link.predecessor.early_finish, link.lag_minutes)
    measured_from, lag_minutes = start_and_lag(run, link)
    return shift(link.axis, measured_from, lag_minutes)


def _is_date_set_by(activity: Activity, allowed: pd.Timestamp, is_start: bool) -> bool:
    """Tell whether the date a link allows is the activity's own start (or finish), in working time.

    Past a date a mandatory constraint sets, the link is overridden: the constraint drives, not the link (P6
    help: the longest path "is broken when activity dates are driven by constraints").
    """
    axis = activity.axis
    own = axis.work(activity.remaining_start if is_start else activity.early_finish)
    reached = axis.work(allowed)
    return reached == own or (reached > own and not _is_pinned(activity))


def _is_pinned(activity: Activity) -> bool:
    return activity.is_not_started and any(constraint in MANDATORY for constraint, _ in activity.constraints)


# --- the longest path --------------------------------------------------------------------------------------


def longest_path(run: Recalculation) -> set[str]:
    """Return the activities of the longest path.

    A level of effort is on it when one of its links drives an activity of the path. Its own dates come from
    its links, so the path does not go on through it.
    """
    on_path: set[Activity] = set()
    pending = _last_to_finish(run)
    while pending:
        activity = pending.pop()
        if activity not in on_path:
            on_path.add(activity)
            pending += [link.predecessor for link in activity.predecessors if is_driving(run, link)]
    supporting = [loe for loe in run.levels_of_effort if _is_loe_driving_one_of(loe, on_path)]
    return {activity.code for activity in [*on_path, *supporting]}


def _is_loe_driving_one_of(loe: Activity, activities: set[Activity]) -> bool:
    return any(link.successor in activities and _is_loe_driving(link) for link in loe.successors)


def _is_loe_driving(link: Link) -> bool:
    """Tell whether an unfinished level of effort sets a date of its successor."""
    loe = link.predecessor
    if loe.is_finished:
        return False
    measured_from = loe.remaining_start if link.from_start else loe.early_finish
    return _is_date_set_by(link.successor, shift(link.axis, measured_from, link.lag_minutes), link.to_start)


def _last_to_finish(run: Recalculation) -> list[Activity]:
    """Return the open activities that finish at the project finish: where the path starts."""
    at_finish = [activity for activity in run.scheduled if activity.early_finish == run.finish]
    only_milestones = bool(at_finish) and all(activity.is_milestone for activity in at_finish)
    last = []
    for activity in run.order:
        if activity.is_finished:
            continue
        if activity.early_finish == run.finish:
            last.append(activity)
        elif only_milestones and activity.axis.between(activity.early_finish, run.finish) == 0:
            _warn_of_other_calendars(run, activity, at_finish)
            last.append(activity)
    return last


def _warn_of_other_calendars(run: Recalculation, activity: Activity, milestones: list[Activity]) -> None:
    """Say when work is put on the path though its calendar is not the one of the milestone it ends at.

    It ends at the last close before the milestone (Friday 17:00, milestone Monday 08:00): no working minute
    separates them on its own calendar. Oracle says "equal" without saying whether working time counts; to test
    in P6 (docs/cpm-evidence.md, "Driving links and the longest path").
    """
    for milestone in milestones:
        if milestone.calendar_id == activity.calendar_id:
            continue
        gap = milestone.axis.between(activity.early_finish, run.finish)
        warning = (
            f"{activity.code}: on the longest path, finishing {activity.early_finish} before the finish milestone "
            f"{milestone.code} at {run.finish}; 0 working minutes on its calendar {activity.calendar_id}, {gap} on "
            f"{milestone.code}'s calendar {milestone.calendar_id} (read as 0, to test in P6)"
        )
        if warning not in run.warnings:
            run.warnings.append(warning)


# --- tables ---------------------------------------------------------------------------------------------------


def driving_links(run: Recalculation) -> pd.DataFrame:
    """Return every relationship of the recalculation (LINK_COLS) and whether it drives its successor."""
    rows = [_row(link, is_driving(run, link)) for link in _by_successor(run)]
    return pd.DataFrame(rows, columns=LINK_COLS)


def driving_links_on_p6_dates(run: Recalculation) -> pd.DataFrame:
    """Return the same table read on the dates P6 stored, the passes not run.

    P6 stores, for most links, the date they allow (TASKPRED.aref): always a start, whatever the type. A link
    with an open end P6 did not date is left out: nothing tells whether it drives.
    """
    _take_p6_dates(run)
    table = run.snapshot.relationships
    ends = zip(table["pred_code"], table["succ_code"], table["type"], strict=True)
    p6_allows = {link: date for link, date in zip(ends, table["aref"], strict=True) if pd.notna(date)}
    rows = []
    for link in _by_successor(run):
        is_dated = link.predecessor.early_finish is not None and link.successor.early_finish is not None
        allowed = p6_allows.get((link.predecessor.code, link.successor.code, link.link_type))
        if not _can_drive(run, link):
            rows.append(_row(link, False))
        elif is_dated and allowed is not None:
            rows.append(_row(link, _is_date_set_by(link.successor, allowed, is_start=True)))
        elif is_dated:
            rows.append(_row(link, is_driving(run, link)))
    return pd.DataFrame(rows, columns=LINK_COLS)


def _by_successor(run: Recalculation) -> list[Link]:
    """Return the links between scheduled activities, those of one successor together."""
    successors = dict.fromkeys(link.successor for link in run.links)
    return [link for successor in successors for link in successor.predecessors]


def _row(link: Link, driving: bool) -> tuple[str, str, str, bool]:
    return link.predecessor.code, link.successor.code, link.link_type, driving


def _take_p6_dates(run: Recalculation) -> None:
    """Give each activity P6 dated in full its stored remaining start and early finish."""
    stored = run.snapshot.by_code[["restart_date", "early_start_date", "reend_date", "early_end_date"]]
    starts = stored["restart_date"].fillna(stored["early_start_date"])
    finishes = stored["reend_date"].fillna(stored["early_end_date"])
    is_dated = starts.notna() & finishes.notna()
    for code, start, finish in zip(stored.index[is_dated], starts[is_dated], finishes[is_dated], strict=True):
        run.activities[code].remaining_start, run.activities[code].early_finish = start, finish
