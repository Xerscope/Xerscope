"""Changes of the project as a whole: status date, forecast finish, totals, calendars, scheduling options.

Example. The status date goes from Monday 2 to Monday 9 March and the forecast finish from Friday 13 to Tuesday 17
March, on a Monday to Friday calendar: "status date" reads +5 wd (elapsed), "forecast finish" -2 wd (lost).
"""

from __future__ import annotations

from ....xer import Snapshot
from ....xer.calendar import WorkCalendar
from ....xer.model import SCHEDULE_OPTIONS
from .rows import Change


def project_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return the four Project rows every log has: status date, forecast finish, activities, relationships."""
    return [*_date_rows(old, new), *_total_rows(old, new)]


def _date_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return the status date and forecast finish rows, in working days of the project calendar."""
    elapsed_wd = None
    if old.data_date is not None:
        elapsed_wd = new.project_working_days(old.data_date, new.data_date)
    gained_wd = None
    if old.finish_date is not None:
        # days lost read negative; 0.0 - x, not -x: a finish that did not move stays 0.0, never -0.0
        gained_wd = 0.0 - new.project_working_days(old.finish_date, new.finish_date)
    return [
        Change("Project", "status date", "", "status date", old.data_date, new.data_date, elapsed_wd, "wd"),
        Change("Project", "forecast finish", "", "forecast finish", old.finish_date, new.finish_date, gained_wd, "wd"),
    ]


def _total_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return the number of activities and of relationships of both updates."""
    old_count, new_count = len(old.by_code), len(new.by_code)
    old_links, new_links = len(old.relationships), len(new.relationships)
    return [
        Change("Project", "activities", "", "activities", old_count, new_count, new_count - old_count),
        Change("Project", "relationships", "", "relationships", old_links, new_links, new_links - old_links),
    ]


def project_input_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return the changes of the project calendar and of the planned start, which the recalculation reads."""
    changes = []
    if old.project_clndr_id != new.project_clndr_id:
        names = old.calendar().name, new.calendar().name
        changes.append(Change("Calendars", "project calendar changed", "", "project calendar", *names))
    is_read = _is_planned_start_read(old) or _is_planned_start_read(new)
    if is_read and old.planned_start != new.planned_start:
        dates = old.planned_start, new.planned_start
        changes.append(Change("Options", "project planned start changed", "", "planned start", *dates))
    return changes


def _is_planned_start_read(snapshot: Snapshot) -> bool:
    """Tell whether the planned start bounds the remaining work: it is after the status date."""
    if snapshot.planned_start is None:
        return False
    return snapshot.data_date is None or snapshot.planned_start > snapshot.data_date


def calendar_definition_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return one row per calendar of both updates whose working time differs.

    A calendar edited in P6 moves every date on it without any activity row changing.
    """
    changes = []
    for clndr_id in sorted(set(old.work_calendars) & set(new.work_calendars)):
        before, after = old.work_calendars[clndr_id], new.work_calendars[clndr_id]
        if _working_time(before) != _working_time(after):
            changes.append(Change("Calendars", "working time changed", "", after.name, before.name, after.name))
    return changes


def _working_time(calendar: WorkCalendar) -> tuple:
    """Return what makes a calendar's working time: hours per day, the week, the dated exceptions.

    ``WorkCalendar`` compares without its exceptions (they are a cache-friendly dict); a holiday added or
    removed moves dates all the same, so they are compared here.
    """
    return (calendar.hours_per_day, calendar.week, tuple(sorted(calendar.exceptions.items())))


def option_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return one row per scheduling option of ``SCHEDULE_OPTIONS`` that differs, under its P6 names.

    The same file scheduled under another option gives other dates, so a half-step reading must know of it
    (``xer.model.ScheduleOption``).
    """
    changes = []
    for option in SCHEDULE_OPTIONS:
        before, after = _option_value(old.options, option.keys), _option_value(new.options, option.keys)
        if before != after:
            named = option.value_name(before), option.value_name(after)
            changes.append(Change("Options", "scheduling option changed", "", option.name, *named))
    return changes


def _option_value(options: dict, keys: tuple[str, ...]) -> object:
    """Return the value at ``keys`` in ``Snapshot.options``; None when absent or blank, so both read equal.

    ``options["sched"][...]`` is the SCHEDOPTIONS row.
    """
    value: object = options
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return None if value in ("", None) else value
