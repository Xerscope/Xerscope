"""The rules on what a task carries: its constraints, its total float, its duration."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from ....xer.calendar import hours_to_days
from ....xer.model import CONSTRAINT
from ...schedule.baseline import Baseline
from ...schedule.populations import as_flag, constrained_by, flagged_activities, not_judged_note
from .funnels import activities_funnel
from .parameters import Names, Op
from .registry import COMPARE, RuleOutput, rule

BandOp = Literal["<", "<=", ">", ">=", "between"]  # "between": value <= measured <= value_max


@rule("constraints", "%")
def constraints(
    context, types: Names = (), exclude: Names = ("complete",), ignore_start_when_started: bool = True
) -> RuleOutput:
    """Constrained tasks.

    Counts: constrained / checked

    Tasks with a primary or secondary constraint in ``types`` (P6 codes, e.g. CS_MANDSTART; required).
    """
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    flagged = population[constrained_by(population, types, ignore_start_when_started)]
    secondary = flagged["cstr_type2"].map(CONSTRAINT)
    return RuleOutput(
        flagged_activities(flagged, constraint2=secondary),
        len(flagged),
        len(population),
        checked=population,
        funnel=funnel,
    )


@rule("float", "%")
def total_float(
    context,
    op: BandOp = ">",
    value: float = 44,
    unit: Literal["hours", "days"] = "days",
    exclude: Names = ("complete",),
    value_max: float = 0,
) -> RuleOutput:
    """Tasks outside the float limit.

    Counts: flagged / checked

    Tasks whose total float compares to ``value`` (hours as stored, or working days).
    ``op = "between"`` flags a float from ``value`` to ``value_max``, both included.
    """
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    column = {"hours": "total_float_hr_cnt", "days": "total_float_d"}[unit]
    flagged = population[as_flag(_within(population[column], op, value, value_max))]
    note = not_judged_note(population[column].isna(), "total float")
    return RuleOutput(
        flagged_activities(flagged), len(flagged), len(population), note=note, checked=population, funnel=funnel
    )


def _within(measured: pd.Series, op: str, value: float, value_max: float) -> pd.Series:
    """``measured`` compared with ``op`` to ``value``; for "between", inside [value, value_max]."""
    if op == "between":
        return measured.between(value, value_max, inclusive="both")
    return COMPARE[op](measured, value)


@rule("duration", "%")
def duration(
    context,
    field: Literal["original", "remaining", "baseline"] = "original",
    op: Op = ">",
    value: float = 44,
    unit: Literal["hours", "days"] = "days",
    exclude: Names = ("complete",),
) -> RuleOutput:
    """Tasks outside the duration limit.

    Counts: flagged / checked

    Tasks whose ``original``, ``remaining`` or ``baseline`` duration compares to ``value``.

    ``baseline`` (DCMA-EA PAM 200.1 4.8) is the baseline's planned duration, matched by Task ID. In
    days it is divided by the hours per day of the task's calendar in the baseline. A task absent
    from the baseline has no baseline duration, so it is never flagged but stays in the denominator.
    Without a baseline the rule has no value (n/a).
    """
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    if field == "baseline":
        if context.baseline is None:
            return RuleOutput(note="needs a baseline")
        measured = _baseline_duration(context.baseline, population, unit)
    else:
        measured = population[_duration_column(field, unit)]
    flagged = population[as_flag(COMPARE[op](measured, value))]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(population), checked=population, funnel=funnel)


def _baseline_duration(baseline: Baseline, population: pd.DataFrame, unit: str) -> pd.Series:
    """Return the baseline's planned duration of each task, blank for a task the baseline lacks."""
    hours = population["task_code"].map(baseline.frame["bl_duration_hr"])
    hours_per_day = population["task_code"].map(baseline.frame["bl_hours_per_day"])
    return hours if unit == "hours" else hours_to_days(hours, hours_per_day)


def _duration_column(field: str, unit: str) -> str:
    columns = {
        ("original", "hours"): "target_drtn_hr_cnt",
        ("remaining", "hours"): "remain_drtn_hr_cnt",
        ("original", "days"): "original_d",
        ("remaining", "days"): "remaining_d",
    }
    return columns[(field, unit)]
