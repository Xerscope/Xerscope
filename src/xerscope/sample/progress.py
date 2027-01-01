"""What was done between the previous data date and this one.

Worked example: an activity with 10 days remaining, productivity 0.8 (drawn between 0.9 and 1.1 times
that each week, here 0.8), works the whole 7-day week: 5.6 days of work done, 4.4 remain.
"""

from __future__ import annotations

import math
import random

from .project import Activity, Link, codes_in_logic_order, links_arriving


def record_progress(
    activities: dict[str, Activity],
    links: list[Link],
    previous_data_day: int,
    data_day: int,
    rng: random.Random,
    lost_days: dict[str, int] | None = None,
) -> None:
    """Advance the work from ``previous_data_day`` to ``data_day``, FS and SS logic kept by the actual dates.

    ``lost_days``: per activity, the working days of this period on which nothing was done. The activities
    are taken in logic order, one draw of ``rng`` for each that works.
    """
    arriving = links_arriving(links)
    for code in codes_in_logic_order(activities, links):
        activity = activities[code]
        if activity.kind == "TT_LOE":
            _start_level_of_effort(activity, activities)
        elif activity.act_finish is None:
            work_from = _start_when_allowed(activity, arriving[code], activities, previous_data_day, data_day)
            if work_from is not None:
                _work(activity, work_from, data_day, (lost_days or {}).get(code, 0), rng)


def _start_level_of_effort(activity: Activity, activities: dict[str, Activity]) -> None:
    """Start a level of effort with the project (M1000), once that has started."""
    if activity.act_start is None:
        activity.act_start = activities["M1000"].act_start


def _start_when_allowed(
    activity: Activity,
    arriving: list[Link],
    activities: dict[str, Activity],
    previous_data_day: int,
    data_day: int,
) -> int | None:
    """Return the day ``activity`` works from in this period; None when it has no work to do.

    One already started works from the previous data day. One not started starts on the day its
    logic allows, when that day is in the period. No work: it cannot start yet, or it is a
    milestone, reached at once.
    """
    if activity.act_start is not None:
        return previous_data_day
    allowed = _day_logic_allows(activity, arriving, activities, previous_data_day)
    if allowed >= data_day:
        return None
    activity.act_start = int(allowed)
    if activity.duration == 0:
        activity.act_finish = activity.act_start
        return None
    return activity.act_start


def _day_logic_allows(
    activity: Activity, arriving: list[Link], activities: dict[str, Activity], previous_data_day: int
) -> float:
    """Return the first day ``activity`` may start, infinite while a predecessor holds it back.

    An FS link holds it until its predecessor finishes, an SS link until it starts; FF and SF
    links hold no start back.
    """
    allowed: float = previous_data_day
    for link in arriving:
        predecessor = activities[link.predecessor]
        if predecessor.kind == "TT_LOE" or link.link_type in ("FF", "SF"):
            continue
        reached = predecessor.act_finish if link.link_type == "FS" else predecessor.act_start
        allowed = max(allowed, reached + link.lag_d) if reached is not None else math.inf
    if activity.constraint == "CS_MSOA" and activity.constraint_day is not None:
        allowed = max(allowed, activity.constraint_day)
    return allowed


def _work(activity: Activity, work_from: int, data_day: int, days_lost: int, rng: random.Random) -> None:
    """Take the work of one period off what remains; the activity finishes when nothing remains."""
    productivity_today = activity.productivity * rng.uniform(0.9, 1.1)
    days_of_work = max(0, data_day - work_from - days_lost) * productivity_today
    if days_of_work >= activity.remaining:
        days_needed = math.ceil(activity.remaining / productivity_today)
        activity.act_finish = min(data_day, work_from + days_lost + days_needed)
        activity.remaining = 0
    else:
        activity.remaining -= days_of_work
