"""DCMA points 1 to 4: open ends, leads, lags and relationship types."""

from __future__ import annotations

import operator

from ....schedule.populations import (
    flagged_activities,
    flagged_relationships,
    has_predecessor_in_project,
    has_successor_in_project,
    lag_flagged,
    open_end_reason,
)
from ...rules import RuleOutput, rule, share_of_type
from .population import open_successor_link_funnel, open_task_funnel


@rule("dcma_01_logic", "%")
def dcma_01_logic(context) -> RuleOutput:
    """Missing a predecessor or a successor.

    Counts: open-ended / checked
    Excludes: completed tasks, level of effort, milestones.

    DCMA-EA PAM 200.1 §4.1: any incomplete task missing a predecessor and/or a successor; no project
    start/finish exemption and no dangling case; §4.0: milestones excluded; a link to another project
    counts as logic (rule default). UNRESOLVED: §4.1 does not say whether a link to or from a level of
    effort is logic; it counts, on both sides
    """
    funnel = open_task_funnel(context)
    tasks = funnel.rows
    has_predecessor = has_predecessor_in_project(context.snapshot, tasks) | tasks["has_external_pred"]
    has_successor = has_successor_in_project(context.snapshot, tasks) | tasks["has_external_succ"]

    missing_predecessor = ~has_predecessor
    missing_successor = ~has_successor
    flagged = tasks[missing_predecessor | missing_successor]
    reason = open_end_reason(missing_predecessor, missing_successor)[flagged.index]
    return RuleOutput(
        flagged_activities(flagged, reason=reason), len(flagged), len(tasks), checked=tasks, funnel=funnel
    )


@rule("dcma_02_leads", "%", links=True)
def dcma_02_leads(context) -> RuleOutput:
    """Relationships with the lag in question.

    Counts: flagged / relationships checked
    Relationships whose successor is excluded: completed tasks, level of effort, milestones.
    Relationships counted: relationships into an incomplete successor.
    Flagged when lag < 0 hours.

    DCMA-EA PAM 200.1 §4.2: logic links with a lead (negative lag) in predecessor relationships for
    incomplete tasks; §4.0: completed, LOE, summary tasks and milestones are excluded, so a link counts
    when its successor is kept
    """
    funnel = open_successor_link_funnel(context)
    relationships = funnel.rows

    leads = lag_flagged(relationships, operator.lt, 0)
    return RuleOutput(
        flagged_relationships(leads), len(leads), len(relationships), checked=relationships, funnel=funnel
    )


@rule("dcma_03_lags", "%", links=True)
def dcma_03_lags(context) -> RuleOutput:
    """Relationships with a positive lag.

    Counts: flagged / relationships checked
    Relationships whose successor is excluded: completed tasks, level of effort, milestones.
    Relationships counted: relationships into an incomplete successor, a predecessor in another
        project of the file included.
    Flagged when lag > 0 hours (a negative lag is a lead, DCMA-02).

    DCMA-EA PAM 200.1 §4.3: lags in predecessor logic relationships for incomplete tasks; §4.0:
    completed, LOE, summary tasks and milestones are excluded, so a link counts when its successor is
    kept (xerscope's reading of §4.0, which names tasks, not links)
    """
    funnel = open_successor_link_funnel(context)
    relationships = funnel.rows

    lags = lag_flagged(relationships, operator.gt, 0)
    return RuleOutput(flagged_relationships(lags), len(lags), len(relationships), checked=relationships, funnel=funnel)


@rule("dcma_04_relationship_types", "%", links=True)
def dcma_04_relationship_types(context) -> RuleOutput:
    """Relationships of another type.

    Counts: of the required type / relationships checked
    Relationships whose successor is excluded: completed tasks, level of effort, milestones.
    Relationships counted: relationships into an incomplete successor.
    Counts relationships of type FS; the list shows the others.

    DCMA-EA PAM 200.1 §4.4: a count of incomplete tasks containing each type of logic link; §4.0:
    completed, LOE, summary tasks and milestones are excluded, so a link counts when its successor is
    kept
    """
    funnel = open_successor_link_funnel(context)
    finish_to_start_share = share_of_type(funnel.rows, "FS")
    finish_to_start_share.funnel = funnel
    return finish_to_start_share
