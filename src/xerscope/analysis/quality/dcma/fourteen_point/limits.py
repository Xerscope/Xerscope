"""DCMA points 5 to 8: hard constraints, high float, negative float and high duration."""

from __future__ import annotations

import operator
from collections.abc import Callable

import pandas as pd

from .....xer.calendar import hours_to_days
from .....xer.model import CONSTRAINT, HARD_CONSTRAINTS
from ....schedule.populations import constrained_by, flagged_activities, no_float_note
from ...rules import RuleOutput, rule
from .population import open_task_funnel

# PAM 200.1 §4.6 and §4.8: "two months" of work, in working days of the activity's calendar.
DCMA_HIGH_DAYS = 44
# Start On, Start On or Before, Finish On, Finish On or Before, Mandatory Start, Mandatory Finish:
# the model's set.
DCMA_HARD_CONSTRAINTS = HARD_CONSTRAINTS


@rule("dcma_05_hard_constraints", "%")
def dcma_05_hard_constraints(context) -> RuleOutput:
    """Constrained tasks.
    Counts: constrained / checked
    Excludes: completed tasks, level of effort, milestones.
    Constraint types: Start on, Start on or before, Finish on, Finish on or before, Mandatory start,
        Mandatory finish.

    DCMA-EA PAM 200.1 §4.5 (and §4.0: milestones excluded); MSO = Start On / Mandatory Start, MFO = Finish
    On / Mandatory Finish, SNLT = Start On or Before, FNLT = Finish On or Before

    UNRESOLVED: §4.5 does not mention secondary constraints; a hard secondary constraint counts here.
    §4.5 divides "the total number of hard constraints" by the incomplete tasks: a task with a hard
    primary and a hard secondary constraint is counted once, where a count of constraints gives two
    """  # noqa: D205
    funnel = open_task_funnel(context)
    tasks = funnel.rows
    hard = tasks[constrained_by(tasks, DCMA_HARD_CONSTRAINTS, ignore_started_starts=False)]
    secondary_constraint = hard["cstr_type2"].map(CONSTRAINT)
    return RuleOutput(
        flagged_activities(hard, constraint2=secondary_constraint),
        len(hard),
        len(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("dcma_06_high_float", "%")
def dcma_06_high_float(context, limit_days: float = DCMA_HIGH_DAYS) -> RuleOutput:
    """Tasks outside the float limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.

    DCMA-EA PAM 200.1 §4.6: incomplete task with total float greater than 44 working days (2 months);
    §4.0: milestones excluded
    """
    return _total_float_output(context, operator.gt, limit_days)


@rule("dcma_07_negative_float", "%")
def dcma_07_negative_float(context) -> RuleOutput:
    """Tasks outside the float limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.
    Flagged when total float < 0 days.

    DCMA-EA PAM 200.1 §4.7: incomplete task with total float less than 0 working days; §4.0: milestones
    excluded
    """
    return _total_float_output(context, operator.lt, 0)


def _total_float_output(context, is_outside: Callable, limit_days: float) -> RuleOutput:
    """Return the open tasks whose total float, in working days, is above or below ``limit_days``."""
    funnel = open_task_funnel(context)
    tasks = funnel.rows
    flagged = tasks[is_outside(tasks["total_float_d"], limit_days)]
    return RuleOutput(
        flagged_activities(flagged),
        len(flagged),
        len(tasks),
        note=no_float_note(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("dcma_08_high_duration", "%")
def dcma_08_high_duration(context, limit_days: float = DCMA_HIGH_DAYS) -> RuleOutput:
    """Tasks outside the duration limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.

    DCMA-EA PAM 200.1 §4.8: an incomplete task with a baseline duration greater than 44 working days (2
    months) and a baseline start within the detail planning period or rolling wave; §4.0: LOE and
    milestones excluded. UNRESOLVED: inputs are weekly XERs with no detail planning window, so every
    baseline start qualifies. The pamphlet names no calendar: the hours are divided by the hours per
    day of the task's calendar in the baseline, the duration being the baseline's. A task absent from
    the baseline is not flagged and the note counts them; n/a without a baseline, or when the baseline
    holds a duration for none of the tasks
    """
    if context.baseline is None:
        return RuleOutput(note="needs a baseline")
    funnel = open_task_funnel(context)
    tasks = funnel.rows
    baseline_hours = tasks["task_code"].map(context.baseline.frame["bl_duration_hr"])
    baseline_days = _baseline_duration_days(context.baseline, tasks, baseline_hours)
    long_tasks = tasks[baseline_days > limit_days]
    without_duration = int(baseline_hours.isna().sum())
    if without_duration and without_duration == len(tasks):
        return RuleOutput(note="no open task has a baseline duration", checked=tasks, funnel=funnel)
    return RuleOutput(
        flagged_activities(long_tasks),
        len(long_tasks),
        len(tasks),
        note=_without_duration_note(without_duration),
        checked=tasks,
        funnel=funnel,
    )


def _baseline_duration_days(baseline, tasks: pd.DataFrame, baseline_hours: pd.Series) -> pd.Series:
    """Return each task's baseline duration in days of its calendar in the baseline."""
    hours_per_day = tasks["task_code"].map(baseline.frame["bl_hours_per_day"])
    return hours_to_days(baseline_hours, hours_per_day)


def _without_duration_note(count: int) -> str:
    """Say how many tasks have no baseline duration; empty when none."""
    if not count:
        return ""
    return f"{count} without a baseline duration (kept in the checked population, cannot be flagged)"
