"""Dates as the Gantt's sheet and Trace Logic write them: "7 Oct 26"."""

from __future__ import annotations

import pandas as pd


def day_text(date) -> str:
    """Return the day of ``date``, a dash without one."""
    return "–" if pd.isna(date) else f"{date:%d %b %y}".lstrip("0")


def span_text(start, finish) -> str:
    """Return "15 Oct to 30 Oct 26": the year is said once when both ends share it."""
    if pd.isna(start) or pd.isna(finish):
        return f"{day_text(start)} to {day_text(finish)}"
    if start.normalize() == finish.normalize():
        return day_text(finish)
    opening = f"{start:%d %b}".lstrip("0") if start.year == finish.year else day_text(start)
    return f"{opening} to {day_text(finish)}"
