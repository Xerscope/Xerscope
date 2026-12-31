"""P6-02 and P6-03, Hard and Soft Constraints."""

from __future__ import annotations

from .....xer.model import CONSTRAINT
from ....schedule.populations import constrained_by, flagged_activities
from ...rules import RuleOutput, rule
from .population import open_activities_without_loe

# Mandatory Start, Start On, Mandatory Finish, Finish On.
P6_HARD_CONSTRAINTS = ["CS_MANDSTART", "CS_MSO", "CS_MANDFIN", "CS_MEO"]
# Start on or before, Start on or after, Finish on or before, Finish on or after, As late as possible.
SOFT_CONSTRAINTS = ["CS_MSOB", "CS_MSOA", "CS_MEOB", "CS_MEOA", "CS_ALAP"]


@rule("p6_02_hard_constraints", "%")
def p6_02_hard_constraints(context) -> RuleOutput:
    """Constrained tasks.

    Counts: constrained / checked
    Excludes: completed tasks, level of effort.
    Constraint types: Mandatory start, Start on, Mandatory finish, Finish on.

    46286: WBS summary, actual-finish and LOE removed; start constraints ignored once started

    UNRESOLVED: a constraint counts whether it is primary or secondary. 46286 counts activities and
    gives the report a Position column (primary or secondary), but no Oracle text says that an activity
    whose only hard constraint is the secondary one is counted, and no P6 report settles it
    """
    return _constrained_output(context, P6_HARD_CONSTRAINTS)


@rule("p6_03_soft_constraints", "%")
def p6_03_soft_constraints(context) -> RuleOutput:
    """Constrained tasks.

    Counts: constrained / checked
    Excludes: completed tasks, level of effort.
    Constraint types: Start on or before, Start on or after, Finish on or before,
        Finish on or after, As late as possible.

    101248 and 113176: Start on or before / on or after, Finish on or before / on or after, As late as
    possible. 46285 (EPPM): WBS summary, actual-finish and LOE removed; start constraints ignored once
    started (its own soft set, with Start on and Finish on, is EPPM's)
    """
    return _constrained_output(context, SOFT_CONSTRAINTS)


def _constrained_output(context, constraint_types: list[str]) -> RuleOutput:
    """List the open activities, LOE left out, holding one of ``constraint_types``.

    A start constraint on a started activity is not counted.
    """
    funnel = open_activities_without_loe(context)
    activities = funnel.rows
    is_constrained = constrained_by(activities, constraint_types, ignore_started_starts=True)

    flagged = activities[is_constrained]
    secondary_constraint = flagged["cstr_type2"].map(CONSTRAINT)
    return RuleOutput(
        flagged_activities(flagged, constraint2=secondary_constraint),
        len(flagged),
        len(activities),
        checked=activities,
        funnel=funnel,
    )
