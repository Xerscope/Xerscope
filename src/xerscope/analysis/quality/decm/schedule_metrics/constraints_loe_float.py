"""DECM 06A209a, 06A210a and 06A211a: hard constraints, LOE driving discrete work, high float."""

from __future__ import annotations

import pandas as pd

from .....xer.model import CONSTRAINT
from ....schedule.populations import (
    activity_funnel,
    as_flag,
    constrained_by,
    flagged_activities,
    joined_sorted,
    no_float_note,
    successors_elsewhere_note,
)
from ...rules import RuleOutput, rule

# Primavera's hard constraints.
DECM_HARD_CONSTRAINTS = ["CS_MANDSTART", "CS_MANDFIN"]
# 06A211a: total float limit, working days of the activity's calendar; decm.toml repeats it.
HIGH_FLOAT_DAYS = 44


@rule("decm_06a209a_hard_constraints", "%")
def decm_06a209a_hard_constraints(context) -> RuleOutput:
    """Constrained tasks.

    Counts: constrained / checked
    Excludes: completed tasks.
    Constraint types: Mandatory start, Mandatory finish.

    06A209a: X/Y = 0%; Primavera P6 hard constraints = Mandatory Start, Mandatory Finish; the sheet does
    not say whether LOE count: kept
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    tasks = funnel.rows
    hard = tasks[constrained_by(tasks, DECM_HARD_CONSTRAINTS, ignore_started_starts=False)]
    secondary_constraint = hard["cstr_type2"].map(CONSTRAINT)
    return RuleOutput(
        flagged_activities(hard, constraint2=secondary_constraint),
        len(hard),
        len(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("decm_06a210a_loe_successors", "%")
def decm_06a210a_loe_successors(context) -> RuleOutput:
    """LOE driving discrete work.

    Counts: with a discrete successor / incomplete LOE
    Excludes: completed tasks.

    06A210a: X = 0 (incomplete LOE tasks with a discrete, non-LOE, successor)
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    funnel.keep("level of effort", "DECM 8.0", lambda rows: as_flag(rows["is_loe"]))
    open_loe = funnel.rows
    driven_work = _discrete_successors(context.snapshot, open_loe)
    flagged = open_loe[open_loe["task_code"].isin(driven_work.index)]
    return RuleOutput(
        flagged_activities(flagged, drives=flagged["task_code"].map(driven_work)),
        len(flagged),
        len(open_loe),
        note=successors_elsewhere_note(open_loe, "incomplete LOE"),
        checked=open_loe,
        funnel=funnel,
    )


def _discrete_successors(snapshot, loe_tasks: pd.DataFrame) -> pd.Series:
    """Return, per LOE activity that has any, the Activity IDs of its successors that are not LOE."""
    is_loe_by_code = snapshot.by_code["is_loe"]
    relationships = snapshot.relationships
    from_these_loe = relationships["pred_code"].isin(loe_tasks["task_code"])
    into_a_task = relationships["succ_code"].isin(is_loe_by_code.index)
    links = relationships[from_these_loe & into_a_task]
    successor_is_loe = as_flag(links["succ_code"].map(is_loe_by_code))
    return links[~successor_is_loe].groupby("pred_code")["succ_code"].agg(joined_sorted)


@rule("decm_06a211a_high_float", "%")
def decm_06a211a_high_float(context, limit_days: float = HIGH_FLOAT_DAYS) -> RuleOutput:
    """Tasks outside the float limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort.

    06A211a: the population DECM samples; X/Y <= 20% of the sample with inadequate rationale. The
    rationale review is yours
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0").exclude("loe", "DECM 8.0")
    tasks = funnel.rows
    high_float = tasks[tasks["total_float_d"] > limit_days]
    return RuleOutput(
        flagged_activities(high_float),
        len(high_float),
        len(tasks),
        note=no_float_note(tasks),
        checked=tasks,
        funnel=funnel,
    )
