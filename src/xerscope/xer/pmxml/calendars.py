"""The CALENDAR table from the ``Calendar`` elements: the XML's elements written as the XER's clndr_data."""

from __future__ import annotations

import xml.etree.ElementTree as ET  # nosec B405 - the type of an element; nothing is parsed here
from datetime import date, datetime, timedelta

from ..calendar import clndr_data_node
from .fields import field_text

EXCEL_EPOCH = date(1899, 12, 30)  # CALENDAR.clndr_data dates are Excel serial numbers
CALENDAR_TYPE = {"Global": "CA_Base", "Project": "CA_Project", "Resource": "CA_Rsrc"}
WEEKDAY_NUMBER = {"Sunday": 1, "Monday": 2, "Tuesday": 3, "Wednesday": 4, "Thursday": 5, "Friday": 6, "Saturday": 7}


def calendar_rows(root: ET.Element, namespace: str) -> list[dict]:
    """Return one CALENDAR row per calendar of the document, wherever it lies.

    A date or a time P6 would not write raises ``ValueError``.
    """
    return [_calendar_row(calendar, namespace) for calendar in root.iter(namespace + "Calendar")]


def _calendar_row(calendar: ET.Element, namespace: str) -> dict:
    """Return the CALENDAR row of one calendar."""
    clndr_data = _clndr_data(calendar, namespace)
    return {
        "clndr_id": field_text(calendar, namespace, "ObjectId"),
        "clndr_name": field_text(calendar, namespace, "Name"),
        "clndr_type": CALENDAR_TYPE.get(field_text(calendar, namespace, "Type"), ""),
        "base_clndr_id": field_text(calendar, namespace, "BaseCalendarObjectId"),
        "proj_id": field_text(calendar, namespace, "ProjectObjectId"),
        "default_flag": "Y" if field_text(calendar, namespace, "IsDefault") in ("1", "true") else "N",
        "day_hr_cnt": field_text(calendar, namespace, "HoursPerDay"),
        "week_hr_cnt": field_text(calendar, namespace, "HoursPerWeek"),
        "month_hr_cnt": field_text(calendar, namespace, "HoursPerMonth"),
        "year_hr_cnt": field_text(calendar, namespace, "HoursPerYear"),
        "clndr_data": clndr_data,
    }


def _clndr_data(calendar: ET.Element, namespace: str) -> str:
    """Return the calendar's standard week and exceptions as the XER writes them in clndr_data."""
    days_of_week = clndr_data_node("DaysOfWeek", children=_day_nodes(calendar, namespace))
    exceptions = clndr_data_node("Exceptions", children=_exception_nodes(calendar, namespace))
    return clndr_data_node("CalendarData", children=days_of_week + exceptions)


def _day_nodes(calendar: ET.Element, namespace: str) -> str:
    """Return the seven days of the calendar's standard week, 1 = Sunday .. 7 = Saturday, with their periods."""
    periods_by_day = _periods_by_day_number(calendar, namespace)
    day_nodes = [clndr_data_node(day, children=periods_by_day.get(day, "")) for day in range(1, 8)]
    return "".join(day_nodes)


def _periods_by_day_number(calendar: ET.Element, namespace: str) -> dict[int, str]:
    """Return the working periods of each day the calendar's standard week names."""
    standard_work_week = calendar.find(namespace + "StandardWorkWeek")
    if standard_work_week is None:
        return {}
    periods_by_day = {}
    for day_hours in standard_work_week.findall(namespace + "StandardWorkHours"):
        day_number = WEEKDAY_NUMBER.get(field_text(day_hours, namespace, "DayOfWeek"))
        if day_number:
            periods_by_day[day_number] = _work_periods(day_hours, namespace)
    return periods_by_day


def _exception_nodes(calendar: ET.Element, namespace: str) -> str:
    """Return each holiday or exception of the calendar, with its working periods (none on a day off)."""
    holidays_or_exceptions = calendar.find(namespace + "HolidayOrExceptions")
    if holidays_or_exceptions is None:
        return ""
    nodes = []
    for index, exception in enumerate(holidays_or_exceptions.findall(namespace + "HolidayOrException")):
        exception_date = field_text(exception, namespace, "Date")[:10]
        if exception_date:
            excel_serial = _excel_serial(exception_date)  # first: of a bad date and a bad time, the date is refused
            periods = _work_periods(exception, namespace)
            nodes.append(clndr_data_node(index, attributes=f"d|{excel_serial}", children=periods))
    return "".join(nodes)


def _excel_serial(exception_date: str) -> int:
    """Return 2026-03-02 as the day number clndr_data writes; ``ValueError`` when it is no date."""
    return (date.fromisoformat(exception_date) - EXCEL_EPOCH).days


def _work_periods(element: ET.Element, namespace: str) -> str:
    """Return the WorkTime children as clndr_data periods; one without a start or a finish is left out."""
    periods = []
    for index, work_time in enumerate(element.findall(namespace + "WorkTime")):
        start = field_text(work_time, namespace, "Start")[:5]
        finish = field_text(work_time, namespace, "Finish")
        if not start or not finish:
            continue
        end = _minute_after(finish[:5])
        periods.append(clndr_data_node(index, attributes=f"s|{start}|f|{end}"))
    return "".join(periods)


def _minute_after(last_working_minute: str) -> str:
    """Return the XER's end of a period from the XML's last working minute: 11:59 gives 12:00, 23:59 gives 00:00."""
    return (datetime.strptime(last_working_minute, "%H:%M") + timedelta(minutes=1)).strftime("%H:%M")
