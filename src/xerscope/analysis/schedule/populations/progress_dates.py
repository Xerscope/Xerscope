"""Forecast and actual dates against the status date: which dates cannot be right.

With a status date of 2 March 08:00, two dates are invalid: a forecast start of 27 February on an activity
not started (it is already past), and an actual finish of 3 March (it has not happened yet).
"""

from __future__ import annotations

import operator

import numpy as np
import pandas as pd

from ....xer.model import forecast_dates
from .exclusions import as_flag

DATE_GRAINS = ("timestamp", "day")


def forecast_before(
    tasks: pd.DataFrame, data_date, grain: str = "timestamp", include_data_date: bool = False
) -> pd.Series:
    """Return True for incomplete activities whose forecast start (not started) or finish is before the status date.

    With ``include_data_date`` a date on the status date counts too.
    """
    early_start, early_finish = forecast_dates(tasks)  # the same reading as the model's Start / Finish
    early_start = at_grain(early_start, grain)
    early_finish = at_grain(early_finish, grain)
    data_date = at_grain(data_date, grain)
    is_before = operator.le if include_data_date else operator.lt
    is_start_past = ~tasks["is_started"] & is_before(early_start, data_date)
    is_finish_past = is_before(early_finish, data_date)
    return as_flag(~tasks["is_complete"] & (is_start_past | is_finish_past))


def forecast_blank(tasks: pd.DataFrame, start_only: bool = False) -> pd.Series:
    """Return True for incomplete activities that lack a forecast date ``forecast_before`` reads.

    That is the start of an activity not started, or the finish. ``start_only``: the start of every
    incomplete activity, the date a check of starts alone reads.
    """
    early_start, early_finish = forecast_dates(tasks)
    if start_only:
        return ~tasks["is_complete"] & early_start.isna()
    is_start_missing = ~tasks["is_started"] & early_start.isna()
    return ~tasks["is_complete"] & (is_start_missing | early_finish.isna())


def actual_after(tasks: pd.DataFrame, data_date, grain: str = "timestamp") -> pd.Series:
    """Return True for activities with an actual start or finish after the status date."""
    data_date = at_grain(data_date, grain)
    actual_start = at_grain(tasks["act_start_date"], grain)
    actual_finish = at_grain(tasks["act_end_date"], grain)
    return as_flag((actual_start > data_date) | (actual_finish > data_date))


def invalid_date_reason(forecast: pd.Series, actual: pd.Series) -> pd.Series:
    """Return why an activity has an invalid date; read it only where ``forecast`` or ``actual`` is True."""
    reasons = np.select(
        [forecast & actual, forecast],
        ["forecast before and actual after status date", "forecast before status date"],
        default="actual after status date",
    )
    return pd.Series(reasons, index=forecast.index)


def at_grain(dates: pd.Series | pd.Timestamp, grain: str):
    """Return the dates as a check compares them: as stored ("timestamp") or by calendar day ("day").

    "timestamp" is P6's reading: 12:00 is after a data date at 08:00. "day" is that of DCMA-EA PAM 200.1,
    which reasons in dates.
    """
    if grain not in DATE_GRAINS:
        raise ValueError(f"date grain {grain!r} not in {DATE_GRAINS}")
    if grain == "timestamp":
        return dates
    if isinstance(dates, pd.Series):
        return dates.dt.normalize()
    return dates.normalize()
