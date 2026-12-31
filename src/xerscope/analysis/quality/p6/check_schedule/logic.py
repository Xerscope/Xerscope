"""P6-01, Logic: activities missing a predecessor or a successor."""

from __future__ import annotations

from ....schedule.populations import (
    flagged_activities,
    has_predecessor_in_project,
    has_successor_in_project,
    open_end_reason,
)
from ...rules import RuleOutput, rule
from .population import open_activities


@rule("p6_01_logic", "%")
def p6_01_logic(context) -> RuleOutput:
    """Missing a predecessor or a successor.
    Counts: open-ended / checked
    Excludes: completed tasks.
    No predecessor required for: started tasks.

    101248: completed and WBS summary tasks not included; started tasks need no predecessor.
    101248 also exempts start milestones, but a P6 Professional 26.8 report lists a not-started start
    milestone without predecessor (tests/test_p6_checksched.py), as the r22.12 report analysed by Ten Six
    lists its Notice to Proceed milestone: the reports win. A finish milestone without successor is
    counted (same reports); external links pass (46291). UNRESOLVED: 46291 says "Activities with external
    predecessors or successors pass the check"; read as: an external link stands for the predecessor or
    the successor it is, so a task with an external predecessor and no successor still misses a successor
    """  # noqa: D205
    funnel = open_activities(context)
    activities = funnel.rows
    has_predecessor = has_predecessor_in_project(context.snapshot, activities) | activities["has_external_pred"]
    has_successor = has_successor_in_project(context.snapshot, activities) | activities["has_external_succ"]
    started = activities["is_started"]

    missing_predecessor = ~has_predecessor & ~started
    missing_successor = ~has_successor
    flagged = activities[missing_predecessor | missing_successor]
    reason = open_end_reason(missing_predecessor, missing_successor)[flagged.index]
    return RuleOutput(
        flagged_activities(flagged, reason=reason), len(flagged), len(activities), checked=activities, funnel=funnel
    )
