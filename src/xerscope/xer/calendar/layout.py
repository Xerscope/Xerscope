"""The working periods of a calendar over a range of dates, as minutes from the midnight that opens it.

Example: 08:00-17:00 Monday to Friday, from Friday to Monday: Friday is (480, 1020), Saturday and Sunday nothing,
Monday (4800, 5340), three times 1440 minutes later.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

import numpy as np

from .periods import MINUTES_PER_DAY, Intervals, count_worked_periods

if TYPE_CHECKING:
    from .work_calendar import WorkCalendar


@dataclass(frozen=True, slots=True)
class _Block:
    """One working period repeated over several days: three arrays of the same length."""

    days: np.ndarray  # rank of each day in the range
    starts: np.ndarray  # minutes from the midnight that opens the range
    ends: np.ndarray


def lay_out_periods(calendar: WorkCalendar, first: date, last: date) -> tuple[np.ndarray, np.ndarray]:
    """Return the start and end minute of every working period of [first, last], in day then time order.

    The weekday pattern is laid out with numpy, and the exception days of the range replace it.
    """
    day_count = (last - first).days + 1
    dated = _exceptions_by_rank(calendar, first, last)
    blocks = [*_weekday_blocks(calendar, first.weekday(), day_count, dated), *_exception_blocks(dated)]
    if not blocks:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    days = np.concatenate([block.days for block in blocks])
    starts = np.concatenate([block.starts for block in blocks])
    ends = np.concatenate([block.ends for block in blocks])
    del blocks  # the memory of the blocks goes before the sort takes its own
    order = np.lexsort((starts, days))
    return starts[order], ends[order]


def _exceptions_by_rank(calendar: WorkCalendar, first: date, last: date) -> dict[int, Intervals]:
    """Return the exception days of [first, last], by their rank in the range."""
    return {(day - first).days: periods for day, periods in calendar.exceptions.items() if first <= day <= last}


def _weekday_blocks(
    calendar: WorkCalendar, first_weekday: int, day_count: int, dated: dict[int, Intervals]
) -> list[_Block]:
    """Return one block per working period of each weekday, over its days that are not exceptions."""
    dated_days = np.fromiter(dated, dtype=np.int64, count=len(dated))
    blocks = []
    for weekday in range(7):
        periods = [(start, end) for start, end in calendar.week[weekday] if end > start]
        if not periods:
            continue
        days = np.arange((weekday - first_weekday) % 7, day_count, 7, dtype=np.int64)
        if len(dated):
            days = days[~np.isin(days, dated_days)]
        midnights = days * MINUTES_PER_DAY
        blocks += [_Block(days, midnights + start, midnights + end) for start, end in periods]
    return blocks


def _exception_blocks(dated: dict[int, Intervals]) -> list[_Block]:
    """Return one block per working period of each exception day; a day off has none."""
    return [
        _Block(
            np.array([day], dtype=np.int64),
            np.array([day * MINUTES_PER_DAY + start], dtype=np.int64),
            np.array([day * MINUTES_PER_DAY + end], dtype=np.int64),
        )
        for day, periods in dated.items()
        for start, end in periods
        if end > start
    ]


def periods_between(calendar: WorkCalendar, first: date, last: date) -> int:
    """Return how many working periods ``calendar`` holds from ``first`` to ``last``, without laying them out.

    Each weekday's periods times the days it falls on, then the exception days corrected.
    """
    day_count = (last - first).days + 1
    total = 0
    for weekday, periods in enumerate(calendar.week):
        days_of_this_weekday = len(range((weekday - first.weekday()) % 7, day_count, 7))
        total += count_worked_periods(periods) * days_of_this_weekday
    for day, periods in calendar.exceptions.items():
        if first <= day <= last:
            total += count_worked_periods(periods) - count_worked_periods(calendar.week[day.weekday()])
    return total
