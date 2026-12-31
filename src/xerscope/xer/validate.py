"""Which values of one file P6 would never write, what is read in their place, and which files are refused.

One public function per rule. A rule that can repair does so (a repeated key keeps its first row, an unusable
number reads as 0...) and adds one ``LoadWarning`` to the snapshot's warnings, so that the file still loads and
says what was done to it. A rule that cannot repair raises ``XerError``. xer/model/ calls each one on the tables it
is typing, before or right after. (A repeated task_id, wbs_id or clndr_id is refused by xer/model/ itself.)

Worked example. A file writes these three activities (TASK), remaining durations in hours::

    task_id  task_code  remain_drtn_hr_cnt
    10       A1000      -8
    11       A1010      2000000
    12                  40

The file loads with three activities: A1000 with 0 h left (below zero), A1010 with 0 h left (above
``MAX_HOURS``), and the third with its 40 h, under a blank Activity ID. The warnings say each of the three.

Read in this order: the rows (``unique_rows``, ``blank_activity_ids``, ``placeholder_clashes``), the dates
(``blank_timezones``, ``unreadable_cells``, ``unreadable_project_value``, ``unreadable_status_date``), the
numbers (``usable_hours``, ``nonnegative_remaining``, ``bounded_sequence``), the calendars
(``refuse_closed_calendars``, ``bounded_time_axes``), then ``unflagged_longest_path``.

Infinite numbers read as blank (a lag as 0); the remaining duration and the relationship lag alone are held
within ``MAX_HOURS``, other numbers are kept as written. Nothing here reads P6 semantics: the model does, and
keeps a link of an unknown type with its code.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from datetime import date, timedelta

import numpy as np
import pandas as pd

from . import calendar
from .calendar import WorkCalendar, time_axis
from .load_warnings import DATES, STRUCTURE, VALUES, LoadWarning
from .parser import XerError

MAX_HOURS = 1e6  # a duration or lag above this (114 years of 24 h days) is not a schedule value
MAX_SEQUENCE = 10**6 - 1  # PROJWBS.seq_num is formatted on six digits in the WBS sort key
LISTED = 5  # how many offending ids a warning names
# A closure this long stops TimeAxis, which gives up after 20 years without working time.
MAX_CLOSED_DAYS = 20 * 365
# "Z" or an ISO 8601 offset of any length at the end of a date cell, after a time of day (the "-02" of
# "2026-03-02" is no offset): P6 writes naive local times only, and pandas refuses to compare or mix a
# time-zoned one with them. Two patterns, each read once over the cell: one for both would be quadratic.
TIMEZONE_SUFFIX = re.compile(r"(?:Z|[+-]\d[\d:]*)\s*$")
TIME_OF_DAY = re.compile(r"\d[ T]\s*\d")


def _listed(values) -> list[str]:
    """Return the first ``LISTED`` of ``values`` as texts, for a warning to name."""
    return [str(value) for value in list(values)[:LISTED]]


def unique_rows(frame: pd.DataFrame, key: str, table: str, source: str, warnings: list[LoadWarning]) -> pd.DataFrame:
    """Return ``frame`` with one row per ``key`` (the first), and warn of the repeated keys."""
    repeated_keys = frame[key][frame[key].duplicated()]
    if repeated_keys.empty:
        return frame
    message = (
        f"{len(repeated_keys)} {table} row(s) repeat a {key} {_listed(repeated_keys.unique())}; the first row is kept"
    )
    warnings.append(LoadWarning(STRUCTURE, message, source))
    return frame.drop_duplicates(key, keep="first")


def blank_activity_ids(codes: pd.Series, source: str, warnings: list[LoadWarning]) -> None:
    """Warn of the activities whose Activity ID (TASK.task_code) is blank: they stay, under that ID."""
    count = int((codes.astype(str).str.strip() == "").sum())
    if count:
        message = f"{count} activity(ies) without an Activity ID (TASK.task_code blank)"
        warnings.append(LoadWarning(STRUCTURE, message, source))


def placeholder_clashes(
    local_codes: pd.Series, placeholders: pd.Series, source: str, warnings: list[LoadWarning]
) -> None:
    """Warn of the Activity IDs of the project written like the placeholder of an external predecessor.

    The placeholder is ``[ext]<task_id>``; an activity and a placeholder of one name read as one
    predecessor in the relationships.
    """
    clashes = sorted(set(local_codes) & set(placeholders))
    if clashes:
        message = (
            f"activity ID(s) {clashes[:LISTED]} are also the placeholder names of external "
            "predecessors; those links cannot be told apart"
        )
        warnings.append(LoadWarning(STRUCTURE, message, source))


def blank_timezones(
    frame: pd.DataFrame, columns: list[str], table: str, source: str, warnings: list[LoadWarning]
) -> pd.DataFrame:
    """Return ``frame`` with the time-zoned cells of its date ``columns`` blanked (they read as NaT), and warn.

    ``frame`` itself is changed.
    """
    count = 0
    for column in columns:
        is_zoned = timezone_cells(frame[column])
        if is_zoned.any():
            count += int(is_zoned.sum())
            frame[column] = frame[column].mask(is_zoned, "")
    if count:
        warnings.append(LoadWarning(DATES, f"{count} {table} date cell(s) carry a time zone; read as blank", source))
    return frame


def timezone_cells(values: pd.Series) -> pd.Series:
    """Return True for the cells that hold a time of day and end with a time-zone offset or "Z"."""
    text = values.astype(str)
    distinct = pd.Series(text.unique(), dtype=object)  # a date column repeats its dates: each is read once
    with_suffix = distinct[distinct.str.contains(TIMEZONE_SUFFIX, regex=True)]
    zoned = with_suffix[with_suffix.str.contains(TIME_OF_DAY, regex=True)]
    return text.isin(zoned)


def unreadable_cells(
    written: pd.Series,
    typed: pd.Series,
    where: str,
    codes: pd.Series,
    source: str,
    warnings: list[LoadWarning],
    category: str = VALUES,
    used_instead: str = "blank",
) -> None:
    """Warn of the cells of ``where`` ("TABLE.column") the file fills but typing read as blank.

    ``written``: the column as the file holds it; ``typed``: the same once typed (a number or a date).
    A text that is no number or date, an infinite number, or a date outside the range the model reads
    (``model.EARLIEST_DATE`` to ``LATEST_DATE``) does not type: the warning says which rows, by
    ``codes``, and ``used_instead``, the value the reader takes, so that it is not mistaken for an
    absent one. ``category``: DATES for a date column.
    """
    lost = _filled_yet_blank(written, typed)
    if not lost.any():
        return
    message = (
        f"{where}: {int(lost.sum())} value(s) unreadable or out of range, read as {used_instead} {_listed(codes[lost])}"
    )
    warnings.append(LoadWarning(category, message, source))


def _filled_yet_blank(written: pd.Series, typed: pd.Series) -> pd.Series:
    """Return True for the cells the file fills (not blank, not spaces) that typing read as blank."""
    return written.notna() & (written.astype(str).str.strip() != "") & typed.isna()


def unreadable_project_value(
    project_row: pd.Series,
    column: str,
    typed: object,
    instead: str,
    source: str,
    warnings: list[LoadWarning],
    category: str = VALUES,
) -> None:
    """Warn when PROJECT.``column`` is filled but ``typed``, its value once read, is None or NaN.

    ``instead`` says what applies without it.
    """
    written = project_row[column]
    lost = _filled_yet_blank(pd.Series([written]), pd.Series([typed]))
    if not lost.iloc[0]:
        return
    message = f"PROJECT.{column} {str(written).strip()!r} unreadable or out of range: {instead}"
    warnings.append(LoadWarning(category, message, source))


def unreadable_status_date(project_row: pd.Series, taken_from: str, source: str, warnings: list[LoadWarning]) -> None:
    """Warn when PROJECT.last_recalc_date is filled but unreadable.

    The status date then comes from ``taken_from`` (plan_start_date, or "" for none) instead of the
    date P6 last scheduled the project.
    """
    written = str(project_row.get("last_recalc_date") or "").strip()
    if not written or taken_from == "last_recalc_date":
        return
    instead = {"": "none read"}.get(taken_from, f"taken from {taken_from}")
    message = f"PROJECT.last_recalc_date {written!r} unreadable or out of range: status date {instead}"
    warnings.append(LoadWarning(DATES, message, source))


def usable_hours(values: pd.Series, what: str, names: pd.Series, source: str, warnings: list[LoadWarning]) -> pd.Series:
    """Return ``values`` (hours) with the infinite ones and those beyond ``MAX_HOURS`` read as 0.

    Blank stays blank. ``what`` and ``names`` say in the warning which values and which rows.
    """
    is_unusable = values.notna() & (~np.isfinite(values) | (values.abs() > MAX_HOURS))
    if not is_unusable.any():
        return values
    message = (
        f"{int(is_unusable.sum())} {what}(s) not finite or above {MAX_HOURS:g} h "
        f"{_listed(names[is_unusable])}; read as 0"
    )
    warnings.append(LoadWarning(VALUES, message, source))
    return values.mask(is_unusable, 0.0)


def nonnegative_remaining(values: pd.Series, source: str, warnings: list[LoadWarning]) -> pd.Series:
    """Return the remaining durations with those below zero read as 0."""
    is_negative = values < 0
    if not is_negative.any():
        return values
    message = f"{int(is_negative.sum())} activities with a negative remaining duration, read as 0"
    warnings.append(LoadWarning(VALUES, message, source))
    return values.mask(is_negative, 0.0)


def bounded_sequence(values: pd.Series, table: str, source: str, warnings: list[LoadWarning]) -> pd.Series:
    """Return ``seq_num`` as integers in [0, MAX_SEQUENCE]: blank or text is 0, beyond the bound is clipped."""
    numbers = pd.to_numeric(values, errors="coerce").fillna(0)
    is_outside = (numbers < 0) | (numbers > MAX_SEQUENCE)
    if is_outside.any():
        message = f"{int(is_outside.sum())} {table} seq_num value(s) outside 0..{MAX_SEQUENCE}; clipped"
        warnings.append(LoadWarning(VALUES, message, source))
    return numbers.clip(0, MAX_SEQUENCE).astype(int)


def refuse_closed_calendars(work_calendars: dict[str, WorkCalendar], source: str) -> None:
    """Raise XerError for a calendar with no working time for years: no date can be counted on it."""
    for work_calendar in work_calendars.values():
        if _is_closed_for_years(work_calendar):
            raise XerError(
                f"{source}: CALENDAR {work_calendar.clndr_id} {work_calendar.name!r}: no working time for "
                f"more than {MAX_CLOSED_DAYS} days on end; P6 does not write this"
            )


def _is_closed_for_years(work_calendar: WorkCalendar) -> bool:
    """Tell whether the exceptions leave no working time for more than ``MAX_CLOSED_DAYS`` days on end.

    A closure runs from a day off to a later one with no work met between them.
    """
    days_off = sorted(day for day, periods in work_calendar.exceptions.items() if not periods)
    closure_starts = _closure_start_of_each(work_calendar, days_off)
    return any((day - start).days >= MAX_CLOSED_DAYS for day, start in zip(days_off, closure_starts, strict=True))


def _closure_start_of_each(work_calendar: WorkCalendar, days_off: list[date]) -> list[date]:
    """Return, for each of the sorted ``days_off``, the day off its closure began with."""
    worked_exceptions = _sorted_working_exceptions(work_calendar)
    closure_starts = []
    previous = closure_start = None
    for day in days_off:
        if previous is None or _has_work_between(work_calendar, worked_exceptions, previous, day):
            closure_start = day
        closure_starts.append(closure_start)
        previous = day
    return closure_starts


def _sorted_working_exceptions(work_calendar: WorkCalendar) -> list[date]:
    """Return the exception dates that hold work, the earliest first."""
    return sorted(day for day, periods in work_calendar.exceptions.items() if periods)


def _has_work_between(work_calendar: WorkCalendar, worked_exceptions: list[date], after: date, before: date) -> bool:
    """Tell whether work lies between two days off with no other between them.

    A working day of the standard week shows in the first week after ``after``; further on, only a working
    exception can add work.
    """
    offsets = range(1, min((before - after).days, 8))
    if any(work_calendar.periods(after + timedelta(days=offset)) for offset in offsets):
        return True
    return _has_day_between(worked_exceptions, after, before)


def _has_day_between(days: list[date], after: date, before: date) -> bool:
    """Tell whether one of the sorted ``days`` lies after ``after`` and before ``before``."""
    later = bisect_right(days, after)
    return later < len(days) and days[later] < before


def bounded_time_axes(calendars: list[WorkCalendar], first: date, last: date, source: str) -> None:
    """Raise ``XerError`` when the calendars together hold too many working periods over the file's dates.

    The bound is ``time_axis.MAX_AXIS_PERIODS``: analyses lay the periods out, and more would fill
    the memory. The message names the calendars with the most.
    """
    period_counts = {used.clndr_id: calendar.periods_between(used, first, last) for used in calendars}
    total = sum(period_counts.values())
    if total > time_axis.MAX_AXIS_PERIODS:
        largest = sorted(period_counts, key=period_counts.get, reverse=True)[:LISTED]
        raise XerError(
            f"{source}: calendars {largest} hold {total:,} working periods over {first}..{last}, "
            f"more than {time_axis.MAX_AXIS_PERIODS:,}"
        )


def unflagged_longest_path(tasks: pd.DataFrame, source: str, warnings: list[LoadWarning]) -> None:
    """Warn when critical means Longest Path, work is open and no activity of the project is flagged."""
    has_flag = (tasks["driving_path_flag"] == "Y").any()
    if has_flag:  # P6 flagged a path: whether work is open no longer matters, and status_code is not read
        return
    has_open_work = (tasks["status_code"] != "TK_Complete").any()
    if has_open_work:
        message = (
            "critical is defined as the longest path, but no activity carries P6's Longest Path flag: "
            "none counts as critical"
        )
        warnings.append(LoadWarning(VALUES, message, source))
