"""Blocks 5 and 13 of the Debug page: the calendars of the file, their working week and exceptions.

A calendar working Monday to Friday, 08:00-12:00 and 13:00-17:00, has periods that add up to 40 h a
week and one day length of 8 h; with day_hr_cnt 10 stored, ``day_hr_cnt_matches_periods`` is False.

In order: the calendar list of block 5, then the three tables of block 13 (summary, week, exceptions)
and what one day's periods and one exception read as.
"""

from __future__ import annotations

import pandas as pd

from xerscope.xer.calendar import Intervals
from xerscope.xer.model import Snapshot

WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)  # WorkCalendar.week order

HOUR_COUNT_COLUMNS = ["day_hr_cnt", "week_hr_cnt", "month_hr_cnt", "year_hr_cnt"]  # P6 "Hours per Time Period"

CALENDAR_TEXT_COLUMNS = ["clndr_type", "default_flag", "base_clndr_id"]

EXCEPTION_KINDS = (
    "non-working day",
    "working day on a non-working weekday",
    "other working hours",
    "same hours as the weekday",
)


def calendars_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return each calendar of the file: hours per day and how many activities use it."""
    used = snapshot.activities["clndr_id"].value_counts()
    calendars = snapshot.calendars[["clndr_id", "day_hr_cnt"]].copy() if "clndr_id" in snapshot.calendars else None
    if calendars is None or calendars.empty:
        calendars = pd.DataFrame({"clndr_id": used.index, "day_hr_cnt": None})
    calendars["hours_per_day"] = [snapshot.calendar(clndr).hours_per_day for clndr in calendars["clndr_id"]]
    calendars["activities"] = calendars["clndr_id"].map(used).fillna(0).astype(int)
    calendars["project_default"] = calendars["clndr_id"] == snapshot.project_clndr_id
    return calendars.reset_index(drop=True)


def calendar_detail_frames(snapshot: Snapshot, anonymous: bool = False) -> dict[str, pd.DataFrame]:
    """Return block 13: every calendar, its weekly periods and its exceptions, named as in the zip."""
    return {
        "13_calendar_summary": calendar_summary_table(snapshot, anonymous),
        "13_calendar_week": calendar_week_table(snapshot),
        "13_calendar_exceptions": calendar_exceptions_table(snapshot),
    }


def calendar_summary_table(snapshot: Snapshot, anonymous: bool = False) -> pd.DataFrame:
    """Return one row per calendar of the file.

    The hours per time period P6 stores (CALENDAR.*_hr_cnt), the working time its periods (clndr_data)
    add up to, whether the two agree, and its exceptions by kind. ``anonymous``: without the calendar name.
    """
    activities_per_calendar = snapshot.activities["clndr_id"].value_counts()
    stored = _stored_calendars(snapshot)
    rows = []
    for clndr_id, calendar in snapshot.work_calendars.items():
        stored_row = stored.loc[clndr_id] if clndr_id in stored.index else pd.Series(dtype=object)
        rows.append(
            {
                "clndr_id": clndr_id,
                **({} if anonymous else {"clndr_name": calendar.name}),
                **_calendar_summary(calendar, stored_row),
                "activities": int(activities_per_calendar.get(clndr_id, 0)),
                "project_default": clndr_id == snapshot.project_clndr_id,
            }
        )
    return pd.DataFrame(rows)


def _stored_calendars(snapshot: Snapshot) -> pd.DataFrame:
    """Return the CALENDAR rows of the file by clndr_id; empty when the file has none."""
    rows = snapshot.calendars
    if "clndr_id" not in rows:
        return pd.DataFrame()
    return rows.drop_duplicates("clndr_id").set_index("clndr_id")


def _calendar_summary(calendar, stored_row: pd.Series) -> dict:
    """Return what one calendar stores beside what its periods add up to, and its exceptions by kind.

    ``stored_row``: its CALENDAR row.
    """
    stored_hours = {column: pd.to_numeric(stored_row.get(column), errors="coerce") for column in HOUR_COUNT_COLUMNS}
    return {
        **{column: stored_row.get(column, "") for column in CALENDAR_TEXT_COLUMNS},
        **stored_hours,
        **_week_figures(calendar, stored_hours),
        **_exception_figures(calendar),
    }


def _week_figures(calendar, stored_hours: dict) -> dict:
    """Return the working week the periods add up to, and whether the stored hours say the same."""
    day_lengths = sorted({working_hours_of(periods) for periods in calendar.week if periods})
    week_hours = sum(working_hours_of(periods) for periods in calendar.week)
    return {
        "periods_read_from": "clndr_data" if calendar.from_data else "guessed from day/week hours",
        "working_days_per_week": sum(1 for periods in calendar.week if periods),
        "week_hours_from_periods": week_hours,
        "day_lengths_from_periods": ", ".join(f"{hours:g}" for hours in day_lengths),
        "day_hr_cnt_matches_periods": len(day_lengths) == 1 and stored_hours["day_hr_cnt"] == day_lengths[0],
        "week_hr_cnt_matches_periods": stored_hours["week_hr_cnt"] == week_hours,
        "hours_per_day_used_for_days": calendar.hours_per_day,
    }


def _exception_figures(calendar) -> dict:
    """Return how many exceptions a calendar has, of which kind, and the first and last dates."""
    kinds = [exception_kind(periods, calendar.week[day.weekday()]) for day, periods in calendar.exceptions.items()]
    counts = pd.Series(kinds, dtype=object).value_counts()
    return {
        "exceptions": len(calendar.exceptions),
        **{f"exceptions_{kind.replace(' ', '_')}": int(counts.get(kind, 0)) for kind in EXCEPTION_KINDS},
        "first_exception": min(calendar.exceptions, default=None),
        "last_exception": max(calendar.exceptions, default=None),
    }


def calendar_week_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return one row per calendar and weekday: the working periods read from clndr_data (DaysOfWeek)."""
    rows = [
        {
            "clndr_id": clndr_id,
            "weekday": WEEKDAY_NAMES[weekday],
            "working_periods": working_periods_text(periods),
            "working_hours": working_hours_of(periods),
        }
        for clndr_id, calendar in snapshot.work_calendars.items()
        for weekday, periods in enumerate(calendar.week)
    ]
    return pd.DataFrame(rows, columns=["clndr_id", "weekday", "working_periods", "working_hours"])


def calendar_exceptions_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return one row per calendar exception (clndr_data Exceptions).

    Its date, what it does to the weekday it replaces, and the working periods of both.
    """
    rows = [
        _exception_row(clndr_id, day, periods, calendar.week[day.weekday()])
        for clndr_id, calendar in snapshot.work_calendars.items()
        for day, periods in sorted(calendar.exceptions.items())
    ]
    columns = [
        "clndr_id",
        "date",
        "weekday",
        "kind",
        "working_periods",
        "working_hours",
        "weekday_working_periods",
        "weekday_working_hours",
    ]
    return pd.DataFrame(rows, columns=columns)


def _exception_row(clndr_id: str, day, periods: Intervals, normal_periods: Intervals) -> dict:
    """Return one exception: the day's own periods beside those of the weekday it replaces."""
    return {
        "clndr_id": clndr_id,
        "date": day,
        "weekday": WEEKDAY_NAMES[day.weekday()],
        "kind": exception_kind(periods, normal_periods),
        "working_periods": working_periods_text(periods),
        "working_hours": working_hours_of(periods),
        "weekday_working_periods": working_periods_text(normal_periods),
        "weekday_working_hours": working_hours_of(normal_periods),
    }


def exception_kind(exception_periods: Intervals, normal_periods: Intervals) -> str:
    """Return what a calendar exception does to the day it replaces."""
    if not exception_periods:
        return "non-working day"
    if not normal_periods:
        return "working day on a non-working weekday"
    if exception_periods != normal_periods:
        return "other working hours"
    return "same hours as the weekday"


def working_periods_text(periods: Intervals) -> str:
    """Return one day's working periods as written in P6, "08:00-12:00, 13:00-17:00".

    "" for a non-working day.
    """

    def clock(minute_of_day: int) -> str:
        """Return a minute of the day as hours and minutes."""
        return f"{minute_of_day // 60:02d}:{minute_of_day % 60:02d}"  # the end of a 24 h day reads 24:00

    return ", ".join(f"{clock(start)}-{clock(end)}" for start, end in periods)


def working_hours_of(periods: Intervals) -> float:
    """Return the working hours of one day's periods."""
    return sum(end - start for start, end in periods) / 60
