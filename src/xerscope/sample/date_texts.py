"""How P6 writes the dates of the demo: a start at 08:00, a finish at 16:00.

A day index counts from START (2026-08-31). A finish index is the day after the last one worked: an
activity of 15 days from day 0 finishes at index 15, written "2026-09-14 16:00".
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from ..config import DATE_FMT, DATETIME_FMT
from .project import START, Activity


def day_date(day_index: int) -> date:
    """Return the date ``day_index`` days after START."""
    return START + timedelta(days=day_index)


def start_text(day_index: int | None) -> str:
    """Return the start-of-day timestamp of a day; "" for no day."""
    return "" if day_index is None else f"{day_date(day_index):{DATE_FMT}} 08:00"


def finish_text(day_index: int | None) -> str:
    """Return the end of the day before the exclusive day index; "" for no day."""
    return "" if day_index is None else f"{day_date(day_index - 1):{DATE_FMT}} 16:00"


def date_of_finish_text(finish_index: int, duration: int, kind: str) -> str:
    """Return the finish as P6 writes it: a start milestone, and a task of no duration, finish at 08:00."""
    if kind == "TT_Mile" or (duration == 0 and kind != "TT_FinMile"):
        return start_text(finish_index)
    return finish_text(finish_index)


def constraint_text(activity: Activity) -> str:
    """Return the constraint date: an "on or after" constraint is a start, the others a finish."""
    if not activity.constraint:
        return ""
    if activity.constraint == "CS_MSOA":
        return start_text(activity.constraint_day)
    return finish_text(activity.constraint_day)


def stamp(timestamp) -> str:
    """Return a timestamp of the recalculation as the file writes it; "" for none."""
    return "" if timestamp is None or pd.isna(timestamp) else f"{timestamp:{DATETIME_FMT}}"
