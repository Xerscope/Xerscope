"""P6 work calendars: when work happens, and how much working time lies between two dates.

A calendar (``WorkCalendar``) is a work week and dated exceptions: holidays, and days with their own hours. Every
date of a schedule rests on it, through ``TimeAxis``: ``work(date)`` counts the working minutes up to a date,
``at(minutes)`` gives the date back.

Example, Monday to Friday 08:00-12:00 and 13:00-17:00: 12 h (720 minutes) of work from Thursday 5 March 2026
13:00 take 4 h on Thursday and 8 h on Friday, and finish on Friday 6 March at 17:00. The same count of minutes read
as a start is Monday 9 March at 08:00.

Read in this order:

1. ``work_calendar``: the calendar of a ``CALENDAR`` row, and hours turned into days.
2. ``clndr_data``: the work week and the exceptions written in that row (``node_tree``: the syntax).
3. ``time_axis``: the date arithmetic. It stands on ``layout`` (the periods of a date range) and ``window`` (the
   searches over them); ``periods`` holds one day's working periods, ``date_range`` the dates that can be held.
"""

from .clndr_data import EXCEL_EPOCH, LIMIT_MARK, parse_clndr_data
from .date_range import (
    AXIS_FIRST_DATE,
    AXIS_LAST_DATE,
    AXIS_MARGIN_DAYS,
    AXIS_SPAN_DAYS,
    EXCEPTION_FIRST_DATE,
    EXCEPTION_LAST_DATE,
)
from .layout import periods_between
from .node_tree import MAX_TREE_DEPTH, clndr_data_node
from .periods import MINUTES_PER_DAY, Intervals
from .time_axis import MAX_AXIS_PERIODS, TimeAxis
from .work_calendar import (
    DAY_START_MINUTE,
    DAYS_DECIMALS,
    DEFAULT_WORKING_DAYS,
    MIN_HOURS_PER_DAY,
    WorkCalendar,
    hours_to_days,
    union_of,
)

__all__ = [
    "AXIS_FIRST_DATE",
    "AXIS_LAST_DATE",
    "AXIS_MARGIN_DAYS",
    "AXIS_SPAN_DAYS",
    "DAYS_DECIMALS",
    "DAY_START_MINUTE",
    "DEFAULT_WORKING_DAYS",
    "EXCEL_EPOCH",
    "EXCEPTION_FIRST_DATE",
    "EXCEPTION_LAST_DATE",
    "LIMIT_MARK",
    "MAX_AXIS_PERIODS",
    "MAX_TREE_DEPTH",
    "MINUTES_PER_DAY",
    "MIN_HOURS_PER_DAY",
    "Intervals",
    "TimeAxis",
    "WorkCalendar",
    "clndr_data_node",
    "hours_to_days",
    "parse_clndr_data",
    "periods_between",
    "union_of",
]
