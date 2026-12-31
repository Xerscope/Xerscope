"""One P6 calendar, read from its ``CALENDAR`` row: the work week, the exceptions and the hours of a day.

Example: ``day_hr_cnt`` 8 and Monday to Friday 08:00-12:00, 13:00-17:00: from Monday 08:00 to Tuesday 12:00 are
12 working hours, 1.5 days.

A row whose ``clndr_data`` gives no working weekday gets one inferred from its hour counts, and says so in ``notes``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

from ...config import DEFAULT_SETTINGS
from ..parser import XerError
from .clndr_data import Week, parse_clndr_data
from .date_range import AXIS_MARGIN_DAYS, AXIS_SPAN_DAYS
from .periods import MINUTES_PER_DAY, Intervals, merge_periods
from .time_axis import TimeAxis

DAY_START_MINUTE = 8 * 60  # a calendar without a blob works from 08:00
DEFAULT_WORKING_DAYS = 5  # a calendar with neither blob nor week hours is Monday to Friday
MIN_HOURS_PER_DAY = 1 / 60  # a working day shorter than a minute has no working time on the axis
DAYS_DECIMALS = 6  # a minute is 7e-4 day of a 24 h day: rounding at 1e-6 day merges no two minutes


@dataclass(frozen=True)
class WorkCalendar:
    """A work week, its exceptions, and the hours P6 counts as one day."""

    clndr_id: str
    name: str
    hours_per_day: float
    week: Week  # Monday .. Sunday
    exceptions: dict[date, Intervals] = field(default_factory=dict, hash=False, compare=False)
    from_data: bool = True  # False = workweek guessed from the day/week hour counts
    notes: tuple[str, ...] = field(default=(), compare=False, hash=False)  # what from_row had to repair
    # the calendar's own TimeAxis, built on first use (a cache, not part of the value)
    _axis: TimeAxis | None = field(default=None, init=False, repr=False, hash=False, compare=False)

    @classmethod
    def from_row(
        cls, row: pd.Series, default_hours_per_day: float = DEFAULT_SETTINGS.default_hours_per_day
    ) -> WorkCalendar:
        """Return the calendar of one ``CALENDAR`` row; ``XerError`` when its ``clndr_data`` is malformed."""
        notes: list[str] = []
        hours_per_day = _read_hours_per_day(row, default_hours_per_day, notes)
        parsed = _parse_row_data(row, notes)
        has_working_weekday = parsed is not None and any(parsed[0])
        if not has_working_weekday:
            return cls._with_inferred_week(row, hours_per_day, parsed, notes)
        week, exceptions = parsed
        clndr_id, name = str(row["clndr_id"]), str(row.get("clndr_name", ""))
        return cls(clndr_id, name, hours_per_day, week, exceptions, notes=tuple(notes))

    @classmethod
    def _with_inferred_week(
        cls, row: pd.Series, hours_per_day: float, parsed: tuple | None, notes: list[str]
    ) -> WorkCalendar:
        """Return the calendar of a row without a working weekday: as many days as its week hours hold.

        The exceptions of the blob still hold (docs/formulas.md, "Working time").
        """
        missing = "no work periods" if parsed is None else "no working weekday"
        notes.append(f"{missing} in clndr_data; workweek inferred from the hour counts")
        working_days = _inferred_working_days(row.get("week_hr_cnt"), hours_per_day, notes)
        week = _week_of(_default_day(hours_per_day), working_days)
        exceptions = parsed[1] if parsed is not None else {}
        clndr_id, name = str(row["clndr_id"]), str(row.get("clndr_name", ""))
        return cls(clndr_id, name, hours_per_day, week, exceptions, from_data=False, notes=tuple(notes))

    @classmethod
    def standard(cls, hours_per_day: float = DEFAULT_SETTINGS.default_hours_per_day) -> WorkCalendar:
        """Return the calendar used when the file has none: Monday to Friday from 08:00."""
        week = _week_of(_default_day(hours_per_day), DEFAULT_WORKING_DAYS)
        return cls("", "Standard (Mon-Fri)", hours_per_day, week, {}, from_data=False)

    def periods(self, day: date) -> Intervals:
        """Return the working periods of a date: its exception, else those of its weekday."""
        return self.exceptions.get(day, self.week[day.weekday()])

    def axis(self) -> TimeAxis:
        """Return this calendar's ``TimeAxis``, built once: one arithmetic for all who ask.

        It opens around the first exception date, else around 2020, and grows to the dates asked of it; results never
        depend on where it opened, since ``work_hours`` is a difference. Two threads may each build the first axis:
        both are right and the last one stays.
        """
        time_axis = self._axis
        if time_axis is None:
            origin = min(self.exceptions) if self.exceptions else date(2020, 1, 1)
            first = origin - timedelta(days=AXIS_MARGIN_DAYS)
            time_axis = TimeAxis(self, first, origin + timedelta(days=AXIS_SPAN_DAYS))
            object.__setattr__(self, "_axis", time_axis)  # the dataclass is frozen
        return time_axis

    def work_hours(self, start: pd.Timestamp, end: pd.Timestamp) -> float:
        """Return the working hours from ``start`` to ``end``, to the minute.

        Negative if ``end`` is earlier; NaN when a date is missing.
        """
        if start is None or end is None or pd.isna(start) or pd.isna(end):
            return float("nan")
        return self.axis().between(pd.Timestamp(start), pd.Timestamp(end)) / 60

    def working_days(self, start: pd.Timestamp, end: pd.Timestamp) -> float:
        """Return the working time from ``start`` to ``end`` in days of this calendar; NaN when a date is missing."""
        hours = self.work_hours(start, end)
        return float("nan") if pd.isna(hours) else float(hours_to_days(hours, self.hours_per_day))


def _read_hours_per_day(row: pd.Series, default_hours_per_day: float, notes: list[str]) -> float:
    """Return ``day_hr_cnt`` of the row, or the default when it is blank, under a minute or not finite."""
    hours = pd.to_numeric(row.get("day_hr_cnt"), errors="coerce")
    if hours in (np.inf, -np.inf):
        notes.append(f"day_hr_cnt is not a finite number; {default_hours_per_day} h/day used")
        hours = None
    if pd.notna(hours) and 0 < hours < MIN_HOURS_PER_DAY:
        notes.append(f"day_hr_cnt {hours} is under one minute; {default_hours_per_day} h/day used")
    is_usable = pd.notna(hours) and hours >= MIN_HOURS_PER_DAY
    return float(hours) if is_usable else default_hours_per_day


def _parse_row_data(row: pd.Series, notes: list[str]) -> tuple[Week, dict[date, Intervals]] | None:
    """Return what ``clndr_data`` of the row says; a malformed blob is an ``XerError`` naming the calendar."""
    try:
        return parse_clndr_data(row.get("clndr_data", ""), notes)
    except ValueError as error:
        raise XerError(
            f"CALENDAR {row['clndr_id']} {str(row.get('clndr_name', ''))!r}: {error}; P6 does not write this"
        ) from error


def _inferred_working_days(week_hr_cnt: object, hours_per_day: float, notes: list[str]) -> int:
    """Return how many days, 1 to 7, a week of ``week_hr_cnt`` hours holds; five without a count."""
    week_hours = pd.to_numeric(week_hr_cnt, errors="coerce")
    if pd.isna(week_hours) or week_hours <= 0:
        return DEFAULT_WORKING_DAYS
    days = float(week_hours) / hours_per_day
    if np.isinf(days):
        notes.append(f"week_hr_cnt is not a finite number of working days; {DEFAULT_WORKING_DAYS} days used")
        return DEFAULT_WORKING_DAYS
    return int(min(max(round(days), 1), 7))


def _default_day(hours_per_day: float) -> Intervals:
    """Return one period from 08:00, ``hours_per_day`` long, at least a minute, at most to midnight."""
    if hours_per_day >= 24:
        return ((0, MINUTES_PER_DAY),)
    end = min(MINUTES_PER_DAY, DAY_START_MINUTE + int(round(hours_per_day * 60)))
    return ((DAY_START_MINUTE, max(end, DAY_START_MINUTE + 1)),)


def _week_of(day: Intervals, working_days: int) -> Week:
    """Return a week, Monday first, that works ``day`` on its first ``working_days`` days."""
    return (day,) * working_days + ((),) * (7 - working_days)


def union_of(calendars: list[WorkCalendar], hours_per_day: float) -> WorkCalendar:
    """Return the working time of at least one of ``calendars``, weekday by weekday and exception by exception.

    ``hours_per_day`` is the one durations are read in.
    """
    week = tuple(
        merge_periods(period for calendar in calendars for period in calendar.week[weekday]) for weekday in range(7)
    )
    exception_dates = {day for calendar in calendars for day in calendar.exceptions}
    exceptions = {day: _merged_on(calendars, day) for day in exception_dates}
    name = "union of " + ", ".join(calendar.name for calendar in calendars)
    return WorkCalendar("union", name, hours_per_day, week, exceptions)


def _merged_on(calendars: list[WorkCalendar], day: date) -> Intervals:
    """Return the working periods of a date on at least one of the calendars."""
    return merge_periods(period for calendar in calendars for period in calendar.periods(day))


def hours_to_days(hours, hours_per_day):
    """Return working days from working hours, for a number, a Series or an array.

    P6 stores N days as N x the hours per day, in decimal hours, and the binary division does not always give N back:
    360.8 h / 8.2 is 44.00000000000001, which would count as more than 44 days. Rounded to ``DAYS_DECIMALS``.
    """
    return np.round(hours / hours_per_day, DAYS_DECIMALS)
