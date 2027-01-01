"""When each activity can start and finish, seen from the data date of one week.

A forward pass in whole days: it says what can start in the week simulated and fixes the planned dates.
The late dates, the floats and the Longest Path of a file come from ``analysis.schedule.cpm``
(``xer_file.store_p6_dates``).
"""

from __future__ import annotations

import math

from .project import Activity, Days, Link, codes_in_logic_order, links_arriving


def early_dates(activities: dict[str, Activity], links: list[Link], data_day: int) -> dict[str, Days]:
    """Return the early start and finish of every activity, in logic order.

    A level of effort starts when it started (else at the data date) and ends with the latest of the
    other activities.
    """
    order = codes_in_logic_order(activities, links)
    early = _early_of_the_work(order, activities, links, data_day)
    project_finish = max(days.finish for days in early.values())
    dates: dict[str, Days] = {}
    for code in order:
        activity = activities[code]
        if activity.kind == "TT_LOE":
            dates[code] = _level_of_effort_days(activity, data_day, project_finish)
        else:
            dates[code] = early[code]
    return dates


def _early_of_the_work(
    order: list[str], activities: dict[str, Activity], links: list[Link], data_day: int
) -> dict[str, Days]:
    """Return the early dates of everything but the levels of effort."""
    arriving = links_arriving(links)
    early: dict[str, Days] = {}
    for code in order:
        if activities[code].kind != "TT_LOE":
            early[code] = _early_days(activities[code], arriving[code], activities, early, data_day)
    return early


def _level_of_effort_days(activity: Activity, data_day: int, project_finish: int) -> Days:
    """Return the days of a level of effort, which follows the rest."""
    start = activity.act_start if activity.act_start is not None else data_day
    return Days(start, project_finish)


def _early_days(
    activity: Activity, arriving: list[Link], activities: dict[str, Activity], early: dict[str, Days], data_day: int
) -> Days:
    """Early start and finish of one activity: its actual dates, else what its predecessors allow."""
    if activity.act_start is not None and activity.act_finish is not None:  # finished, so started
        return Days(activity.act_start, activity.act_finish)
    remaining_days = _remaining_days(activity)
    if activity.act_start is not None:
        return Days(activity.act_start, data_day + remaining_days)
    start = _earliest_start(activity, arriving, activities, early, data_day, remaining_days)
    return Days(start, start + remaining_days)


def _remaining_days(activity: Activity) -> int:
    """Return the whole days still to work; none once finished."""
    return 0 if activity.act_finish is not None else math.ceil(activity.remaining)


def _earliest_start(
    activity: Activity,
    arriving: list[Link],
    activities: dict[str, Activity],
    early: dict[str, Days],
    data_day: int,
    remaining_days: int,
) -> int:
    """Return the latest of the data date, what the links allow and a "start on or after" constraint."""
    start = data_day
    for link in arriving:
        if activities[link.predecessor].kind != "TT_LOE":
            start = max(start, _start_a_link_allows(link, early[link.predecessor], remaining_days))
    if activity.constraint == "CS_MSOA" and activity.constraint_day is not None:
        start = max(start, activity.constraint_day)
    return start


def _start_a_link_allows(link: Link, predecessor: Days, remaining_days: int) -> int:
    """Return the earliest start one link leaves to its successor, which has ``remaining_days`` to do."""
    return {
        "FS": predecessor.finish + link.lag_d,
        "SS": predecessor.start + link.lag_d,
        "FF": predecessor.finish + link.lag_d - remaining_days,
        "SF": predecessor.start + link.lag_d - remaining_days,
    }[link.link_type]
