"""The rules on dates against the status date (P6's data date)."""

from __future__ import annotations

import operator
from typing import Literal

import pandas as pd

from ....xer.model import forecast_dates
from ...schedule.populations import (
    actual_after,
    as_flag,
    at_grain,
    flagged_activities,
    forecast_blank,
    invalid_date_reason,
    not_judged_note,
)
from .funnels import activities_funnel
from .parameters import Names
from .registry import RuleOutput, rule


@rule("invalid_dates", "%")
def invalid_dates(
    context,
    kind: Literal["forecast", "actual", "both"] = "both",
    exclude: Names = ("loe", "complete_before_data_date"),
    denominator: Literal["population", "started"] = "population",
    include_data_date: bool = False,
    in_progress: Literal["finish", "start"] = "finish",
) -> RuleOutput:
    """Progress dates on the wrong side of the status date.

    Counts: with invalid dates / checked

    Progress dates on the wrong side of the status date.

    ``forecast``: incomplete task scheduled before the status date (not-started start or finish; in-progress remaining
    finish, or remaining start with ``in_progress = "start"``, P6 Professional's reading). ``actual``: actual start or
    finish after it. ``denominator``: the population, or ``started`` (tasks with an actual start, as DECM 06A506a; only
    theirs are then flagged for a forecast). ``include_data_date`` also flags a forecast exactly on the status date: off
    by default, P6's reading (101248: "start dates earlier than the data date"); DECM 06A506b reads "on or before the
    status date", the status date being the data date.
    """
    data_date = context.snapshot.data_date
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    if data_date is None:
        return RuleOutput(note="no status date")
    forecast = _is_forecast_too_early(population, data_date, include_data_date, in_progress)
    actual = actual_after(population, data_date)
    if denominator == "started":  # the forecasts counted are among the tasks of the base
        forecast &= population["act_start_date"].notna()
    if kind == "forecast":  # a side the check does not count is no reason it gives
        actual &= False
    if kind == "actual":
        forecast &= False
    is_invalid = forecast | actual
    flagged = population[is_invalid]
    checked = population[population["act_start_date"].notna()] if denominator == "started" else population
    reasons = invalid_date_reason(forecast, actual)[is_invalid]
    note = "" if kind == "actual" else _blank_forecast_note(checked, is_invalid, in_progress)
    return RuleOutput(
        flagged_activities(flagged, reason=reasons),
        len(flagged),
        len(checked),
        note=note,
        checked=checked,
        funnel=funnel if denominator == "population" else None,  # "started" cuts the denominator outside the funnel
    )


def _is_forecast_too_early(
    tasks: pd.DataFrame, data_date: pd.Timestamp, include_data_date: bool, in_progress: str
) -> pd.Series:
    """Incomplete tasks whose forecast lies before the status date (or on it with ``include_data_date``)."""
    before = operator.le if include_data_date else operator.lt
    is_open = ~tasks["is_complete"]
    early_start, early_finish = forecast_dates(tasks)  # the same reading as the model's Start / Finish
    if in_progress == "start":
        return as_flag(is_open & before(early_start, data_date))  # a finish before it has its start before it too
    not_started_early = (~tasks["is_started"]) & before(early_start, data_date)
    return as_flag(is_open & (not_started_early | before(early_finish, data_date)))


def _blank_forecast_note(checked: pd.DataFrame, is_invalid: pd.Series, in_progress: str) -> str:
    """How many tasks checked have no forecast date to judge and are not flagged for another reason."""
    blank = forecast_blank(checked, start_only=in_progress == "start")
    return not_judged_note(blank & ~is_invalid[checked.index], "a forecast date")


@rule("on_data_date", "%")
def on_data_date(
    context, exclude: Names = ("complete",), date_grain: Literal["day", "timestamp"] = "day"
) -> RuleOutput:
    """Starting or finishing on the data date.

    Counts: on the data date / checked

    Tasks whose start (actual, else forecast) or finish (actual, else forecast) falls on the
    data date: the model's Start and Finish. ``date_grain = "day"`` compares calendar days, as a
    reader of the Gantt does; ``"timestamp"`` the stored date and time.
    """  # noqa: D401 (the first line is the title the app shows)
    data_date = context.snapshot.data_date
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    if data_date is None:
        return RuleOutput(note="no status date")
    status_date = at_grain(data_date, date_grain)
    starts = as_flag(at_grain(population["start"], date_grain) == status_date)
    finishes = as_flag(at_grain(population["finish"], date_grain) == status_date)
    reason = pd.Series("", index=population.index).mask(finishes, "finishes on the data date")
    reason = reason.mask(starts, "starts on the data date")  # both: the start is what is said
    flagged = population[starts | finishes]
    return RuleOutput(
        flagged_activities(flagged, reason=reason[starts | finishes]),
        len(flagged),
        len(population),
        checked=population,
        funnel=funnel,
    )
