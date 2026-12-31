"""The searches over the laid-out periods: how much work lies before a minute, and the minute a work count reaches.

Example, one day 08:00-12:00 and 13:00-17:00, minutes from midnight: 240 minutes are worked before 12:30 (750), and
240 minutes of work end at 720 (12:00) read as a finish, at 780 (13:00) read as a start.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, replace
from datetime import date

import numpy as np
import pandas as pd

from .periods import MINUTES_PER_DAY

NANOSECONDS_PER_MINUTE = 60_000_000_000


@dataclass(frozen=True, slots=True)
class Window:
    """One build of a ``TimeAxis`` over [first, last].

    It never changes, so a thread that holds it reads one set of values while another puts a wider one in place.
    """

    first: date
    last: date
    first_midnight_ns: int  # midnight of ``first``: the minute offsets below count from it
    length_minutes: int
    starts: np.ndarray  # one entry per working period
    ends: np.ndarray
    worked_before_period: np.ndarray  # work before period i; one entry more, the last is all of it
    # The same three columns as Python lists, for one timestamp: a numpy call per value costs more than the search,
    # and ``TimeAxis.work`` is called a few hundred thousand times per schedule.
    starts_list: list[int]
    ends_list: list[int]
    worked_before_period_list: list[int]
    worked_before_anchor: int = 0  # work from ``first`` to the anchor of the axis

    def worked_before_each(self, minutes: np.ndarray) -> np.ndarray:
        """Return the working minutes from ``first`` to each of the minute offsets ``minutes``."""
        period = np.searchsorted(self.ends, minutes, side="left")  # first period ending at or after each
        inside = np.minimum(period, len(self.starts) - 1)
        before = self.worked_before_period[inside]
        worked = np.where(minutes <= self.starts[inside], before, before + (minutes - self.starts[inside]))
        return np.where(period >= len(self.starts), self.worked_before_period[-1], worked)

    def worked_before(self, minute: int) -> int:
        """Return ``worked_before_each`` for one minute offset: ``bisect_left`` on the lists is its left search."""
        period = bisect_left(self.ends_list, minute)  # first period ending at or after it
        if period >= len(self.starts_list):
            return self.worked_before_period_list[-1]
        if minute <= self.starts_list[period]:
            return self.worked_before_period_list[period]
        return self.worked_before_period_list[period] + (minute - self.starts_list[period])

    def minute_reaching(self, worked: int, finish: bool) -> int:
        """Return the minute offset at which ``worked`` minutes from ``first`` are done.

        On the boundary of two periods, a ``finish`` is the end of the first and a start the opening of the next.
        """
        worked_by_period_end = self.worked_before_period[1:]
        if finish:
            period = int(np.searchsorted(worked_by_period_end, worked, side="left"))  # first ending >= worked
            return self.ends[period] - (worked_by_period_end[period] - worked)
        period = int(np.searchsorted(worked_by_period_end, worked, side="right"))  # first ending > worked
        return self.starts[period] + (worked - self.worked_before_period[period])


def build_window(first: date, last: date, starts: np.ndarray, ends: np.ndarray, anchor_ns: int) -> Window:
    """Return the window of the periods of [first, last], its work counts anchored at ``anchor_ns``."""
    first_midnight_ns = pd.Timestamp(first).value
    worked = np.concatenate([[0], np.cumsum(ends - starts)]).astype(np.int64)
    length_minutes = ((last - first).days + 1) * MINUTES_PER_DAY
    lists = (starts.tolist(), ends.tolist(), worked.tolist())
    window = Window(first, last, first_midnight_ns, length_minutes, starts, ends, worked, *lists)
    anchor_minute = (anchor_ns - first_midnight_ns) // NANOSECONDS_PER_MINUTE
    return replace(window, worked_before_anchor=window.worked_before(anchor_minute))
