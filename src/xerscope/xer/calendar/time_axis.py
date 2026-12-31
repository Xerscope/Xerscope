"""Date arithmetic on one calendar: working minutes up to a date, and the date a count of minutes reaches.

``work(date)`` counts the working minutes up to a date; outside working time it gives the count of the next opening.
``at(minutes, finish)`` is its inverse. Two dates share one count at the end of a period, and ``finish`` picks:

- a start is the opening of a working period (Tuesday 08:00);
- a finish is the close of one (Monday 17:00).

Example, Monday to Friday 08:00-12:00 and 13:00-17:00: ``work`` gives Thursday 5 March 2026 at 12:00 and at 13:00
one count; 240 minutes more read as a finish are Thursday 17:00, as a start Friday 08:00.

Every scheduled date comes out of ``at`` with the right one, so durations land as P6 shows them.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from .date_range import AXIS_FIRST_DATE, AXIS_LAST_DATE
from .layout import lay_out_periods, periods_between
from .periods import count_worked_minutes
from .window import NANOSECONDS_PER_MINUTE, Window, build_window

if TYPE_CHECKING:
    from .work_calendar import WorkCalendar

# The periods the axes of one recalculation may hold together: about 1 GB (docs/formulas.md, "Working time").
MAX_AXIS_PERIODS = 6_000_000
GROWTH_DAYS = 400  # an axis grows by this much at least
MAX_EMPTY_DAYS = 20 * 366  # an axis this long without working time is refused


class TimeAxis:
    """One calendar's working periods on an absolute minute axis.

    It grows on demand (a 600-day critical path test runs years ahead, negative float back before the data date).
    Work counts from the first day it was opened on (the anchor), so a count stays valid after a growth, and can be
    negative; a later date never has a smaller count.
    The page and the score thread share an axis (ADR-0017): a growth puts a new ``Window`` in place at once, and a
    call reads one window.
    """

    def __init__(self, calendar: WorkCalendar, first: date, last: date, held: dict[TimeAxis, int] | None = None):
        """Lay out [first, last] of ``calendar``.

        ``held``, shared by the axes of one recalculation, counts their periods (without it, the axis counts its own):
        ``ValueError`` when they would hold more than ``MAX_AXIS_PERIODS``, before the periods are laid out.
        """
        self.cal = calendar
        self.held = {} if held is None else held
        self._check_range(first, last)
        self.anchor_ns = pd.Timestamp(first).value
        # the most working minutes any day of this calendar holds: bounds how far ``at`` may reach
        days = [*calendar.week, *calendar.exceptions.values()]
        self.max_day_minutes = max(1, *(count_worked_minutes(periods) for periods in days))
        self._window = self._built(first, last)

    @property
    def first(self) -> date:
        """The first day laid out."""
        return self._window.first

    @property
    def last(self) -> date:
        """The last day laid out."""
        return self._window.last

    # date -> work ---------------------------------------------------------------------------

    def work(self, instant) -> int:
        """Return the working minutes from the anchor to ``instant``."""
        window, minute = self._locate(instant)
        return window.worked_before(minute) - window.worked_before_anchor

    def _locate(self, instant) -> tuple[Window, int]:
        """Return a window holding ``instant``, and the minutes from its first day to ``instant``."""
        instant = instant if isinstance(instant, pd.Timestamp) else pd.Timestamp(instant)
        try:
            nanoseconds = instant.value
        except OverflowError as error:  # a Timestamp with a coarser unit, outside the nanosecond range
            message = f"date out of range: {instant} is outside {AXIS_FIRST_DATE}..{AXIS_LAST_DATE}"
            raise ValueError(message) from error
        window = self._window
        minute = (nanoseconds - window.first_midnight_ns) // NANOSECONDS_PER_MINUTE
        if minute < 0 or minute >= window.length_minutes:
            window = self._holding(window, instant)
            minute = (instant.value - window.first_midnight_ns) // NANOSECONDS_PER_MINUTE
        return window, int(minute)

    def work_many(self, instants) -> np.ndarray:
        """Return ``work`` of many instants at once; a missing one gives 0, so check for NaT yourself."""
        series = pd.Series(instants).reset_index(drop=True)
        dates = pd.DatetimeIndex(pd.to_datetime(series)).as_unit("ns")
        is_dated = ~dates.isna()
        if not is_dated.any():
            return np.zeros(len(dates), dtype=np.int64)
        window = self._holding(self._window, dates[is_dated].min())
        window = self._holding(window, dates[is_dated].max())  # holds both: a window only widens
        minutes = (dates.asi8 - window.first_midnight_ns) // NANOSECONDS_PER_MINUTE
        worked = window.worked_before_each(minutes) - window.worked_before_anchor
        return np.where(is_dated, worked, 0).astype(np.int64)

    def between(self, start, end) -> int:
        """Return the working minutes from ``start`` to ``end``, negative if ``end`` is earlier."""
        return self.work(end) - self.work(start)

    def is_working(self, instant) -> bool:
        """Tell whether ``instant`` lies inside a working period or on one of its bounds."""
        window, minute = self._locate(instant)
        period = int(np.searchsorted(window.ends, minute, side="left"))
        return period < len(window.starts) and window.starts[period] <= minute

    # work -> date ---------------------------------------------------------------------------

    def at(self, work_minutes: float, finish: bool) -> pd.Timestamp:
        """Return the date ``work_minutes`` working minutes after the anchor.

        On the boundary of two periods, the end of the first when ``finish``, else the opening of the next.
        """
        whole_minutes = int(round(work_minutes))
        window = self._window
        self._refuse_beyond_timestamp_range(window, whole_minutes)
        window = self._window_reaching(window, whole_minutes, finish)
        minute = window.minute_reaching(whole_minutes + window.worked_before_anchor, finish)
        return pd.Timestamp(window.first_midnight_ns + int(minute) * NANOSECONDS_PER_MINUTE)

    def _refuse_beyond_timestamp_range(self, window: Window, work_minutes: int) -> None:
        """Raise before the axis grows towards a count that needs more calendar days than a Timestamp has left.

        No day holds more than ``max_day_minutes`` of work, so the count needs at least that many days.
        """
        worked = work_minutes + window.worked_before_anchor
        days_needed = abs(worked) // self.max_day_minutes - 1
        days_left = (AXIS_LAST_DATE - window.first).days if worked >= 0 else (window.first - AXIS_FIRST_DATE).days
        if days_needed > days_left:
            raise ValueError(f"date out of range: {work_minutes} working minutes on calendar {self.cal.name!r}")

    def _window_reaching(self, window: Window, work_minutes: int, finish: bool) -> Window:
        """Return a window that holds the date of ``work_minutes``, grown as far as it takes."""
        while _is_before_window(window, work_minutes, finish):
            window = self._grown(window, earlier=True)
        while _is_after_window(window, work_minutes, finish):
            window = self._grown(window, earlier=False)
        return window

    def add(self, instant, minutes: float, finish: bool = True) -> pd.Timestamp:
        """Return the date ``minutes`` of work after ``instant`` (before it when negative)."""
        return self.at(self.work(instant) + minutes, finish)

    # snapping a date to working time --------------------------------------------------------

    def keep_or_next(self, instant) -> pd.Timestamp:
        """Return ``instant`` if working (bounds included), else the next period's start."""
        return pd.Timestamp(instant) if self.is_working(instant) else self.snap_start(instant)

    def keep_or_previous(self, instant) -> pd.Timestamp:
        """Return ``instant`` if working (bounds included), else the previous period's end."""
        return pd.Timestamp(instant) if self.is_working(instant) else self.snap_finish(instant)

    def snap_start(self, instant) -> pd.Timestamp:
        """Return ``instant`` read as a start: on a period's end or outside working time, the next opening."""
        return self.at(self.work(instant), finish=False)

    def snap_finish(self, instant) -> pd.Timestamp:
        """Return ``instant`` read as a finish: on a period's start or outside working time, the previous close."""
        return self.at(self.work(instant), finish=True)

    # building and growing the window --------------------------------------------------------

    def _built(self, first: date, last: date) -> Window:
        """Return the window over [first, last], wider ahead when that holds no working time."""
        self._check_range(first, last)
        self._claim(first, last)
        starts, ends = lay_out_periods(self.cal, first, last)
        while len(starts) == 0:  # e.g. a short window over a shutdown: look further ahead
            if (last - first).days > MAX_EMPTY_DAYS:
                raise ValueError(f"calendar {self.cal.name!r} has no working time")
            if last == AXIS_LAST_DATE:
                raise ValueError(f"date out of range: calendar {self.cal.name!r} has no working time up to {last}")
            last = min(AXIS_LAST_DATE, last + timedelta(days=GROWTH_DAYS))
            self._claim(first, last)
            starts, ends = lay_out_periods(self.cal, first, last)
        return build_window(first, last, starts, ends, self.anchor_ns)

    def _check_range(self, first: date, last: date) -> None:
        """Raise when [first, last] leaves the dates an axis can hold."""
        if first < AXIS_FIRST_DATE or last > AXIS_LAST_DATE:
            raise ValueError(
                f"date out of range: calendar {self.cal.name!r} would run {first}..{last}, "
                f"outside {AXIS_FIRST_DATE}..{AXIS_LAST_DATE}"
            )

    def _claim(self, first: date, last: date) -> None:
        """Count the periods of [first, last] against the limit, before they are laid out."""
        self.held[self] = periods_between(self.cal, first, last)
        total = sum(self.held.values())
        if total > MAX_AXIS_PERIODS:
            # "date out of range": the words the recalculation turns into its own error
            raise ValueError(
                f"date out of range: calendar {self.cal.name!r} over {first}..{last} brings the time axes "
                f"to {total:,} working periods, more than {MAX_AXIS_PERIODS:,}"
            )

    def _grown(self, window: Window, earlier: bool) -> Window:
        """Put in place, and return, ``window`` doubled towards the past or the future, within the dates held."""
        span = timedelta(days=max(GROWTH_DAYS, (window.last - window.first).days))
        first = max(AXIS_FIRST_DATE, window.first - span) if earlier else window.first
        last = window.last if earlier else min(AXIS_LAST_DATE, window.last + span)
        if (first, last) == (window.first, window.last):
            raise ValueError(f"date out of range: calendar {self.cal.name!r} ends at {first}..{last}")
        wider = self._built(first, last)
        self._window = wider
        return wider

    def _holding(self, window: Window, instant: pd.Timestamp) -> Window:
        """Return ``window`` if it holds the day of ``instant``, else a wider one, put in place."""
        day = instant.date()
        if window.first <= day <= window.last:
            return window
        margin = timedelta(days=GROWTH_DAYS)
        first = min(window.first, max(AXIS_FIRST_DATE, day - margin))
        last = max(window.last, min(AXIS_LAST_DATE, day + margin))
        wider = self._built(first, last)  # raises "date out of range" when ``day`` itself is outside
        self._window = wider
        return wider


def _is_before_window(window: Window, work_minutes: int, finish: bool) -> bool:
    """Tell whether the date lies before the window: a finish on its first minute of work closes an earlier period."""
    worked = work_minutes + window.worked_before_anchor
    return worked < 0 or (finish and worked == 0)


def _is_after_window(window: Window, work_minutes: int, finish: bool) -> bool:
    """Tell whether the date lies after the window: a start on its last minute of work opens a later period."""
    worked = work_minutes + window.worked_before_anchor
    total = window.worked_before_period[-1]
    return worked > total or (not finish and worked == total)
