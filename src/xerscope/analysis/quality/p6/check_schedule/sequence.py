"""P6-15, P6-16 and P6-17: out of sequence progress, dangling starts and dangling finishes.

These three checks are not in the help of the Check Schedule dialog: they are written from a P6 report
(docs/standards.md, "P6 Check Schedule").
"""

from __future__ import annotations

import pandas as pd

from ....schedule.populations import (
    constrained_by,
    flagged_activities,
    has_driving_predecessor,
    has_driving_successor,
    links_between,
    predecessors_ahead,
)
from ...rules import RuleOutput, rule
from .population import every_activity

# The constraints the Dangling Finish options name (113174), not those of P6-02 / P6-03: Start On and
# Finish On are soft there.
DANGLING_SOFT_CONSTRAINTS = ["CS_MSO", "CS_MSOA", "CS_MSOB", "CS_MEO", "CS_MEOA", "CS_MEOB", "CS_ALAP"]
DANGLING_HARD_CONSTRAINTS = ["CS_MANDSTART", "CS_MANDFIN"]


@rule("p6_15_out_of_sequence", "%")
def p6_15_out_of_sequence(context) -> RuleOutput:
    """Progressed while a predecessor is still open.

    Counts: out of sequence / tasks
    One row per task and predecessor, as P6 lists them; the count is of tasks.

    P6 Professional report: 'Activities which are completed or in-progress before their predecessors'.
    Report R1 lists pairs and counts tasks once: each started task has an FS
    predecessor not completed at the status date; started tasks whose predecessor finished late but
    before the status date are not listed. SS: predecessor not started. UNRESOLVED: FF and SF
    """
    funnel = every_activity(context)
    activities = funnel.rows
    started = activities[activities["is_started"]]
    ahead = _links_progressed_ahead(context.snapshot, started)
    rows = _successor_of_each_link(started, ahead)
    extra = {"predecessor": ahead["pred_code"].to_numpy(), "type": ahead["type"].to_numpy()}
    out_of_sequence_count = ahead["succ_code"].nunique()
    return RuleOutput(
        flagged_activities(rows, **extra),
        out_of_sequence_count,
        len(activities),
        checked=activities,
        funnel=funnel,
    )


def _links_progressed_ahead(snapshot, started: pd.DataFrame) -> pd.DataFrame:
    """Return the links into a started activity whose predecessor has not yet allowed it, by successor."""
    tasks = snapshot.by_code
    links = links_between(snapshot.relationships, started.set_index("task_code"), tasks)
    return predecessors_ahead(links, tasks).sort_values(["succ_code", "pred_code"])


def _successor_of_each_link(started: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    """Return one activity row per link: P6 lists an activity once per predecessor."""
    by_code = started.drop_duplicates("task_code").set_index("task_code")
    return by_code.loc[links["succ_code"]].reset_index()


@rule("p6_16_dangling_start", "%")
def p6_16_dangling_start(context, ignore_in_progress: bool = True) -> RuleOutput:
    """Start not driven by any predecessor.

    Counts: dangling / tasks
    Counted among: not started tasks that are not milestones, in-progress tasks too when
        'Ignore in-progress activities' is off; the others stay in the denominator.
    A task with no predecessor at all is the Logic check's, not this one's.

    P6 Professional report: 'Activities with start dates that are not driven by predecessors', against the
    total of tasks; the report lists a task without any predecessor under Logic only. Read as:
    predecessors exist, none of them FS or SS. ``ignore_in_progress``: 113174 'Ignore in-progress
    activities for dangling start activities', checked in R1; Oracle documents no default. Read as: the
    task leaves the numerator, not the denominator. Milestones are out: the report shows 0 for milestones
    with FF / SS logic only. UNRESOLVED: completed tasks are never counted, a reading no Oracle text
    states. UNRESOLVED: a predecessor in another project of the file is read by its type, one from a project
    not in the file is not read (P6-01 lets it pass, 46291); Oracle (113174, 101496) does not say how
    Dangling Start treats them
    """
    funnel = every_activity(context)
    activities = funnel.rows
    relationships = context.snapshot.relationships
    candidates = _open_tasks_without_milestones(activities)
    if ignore_in_progress:
        candidates = candidates[~candidates["is_started"]]
    has_logic = candidates["task_code"].isin(relationships["succ_code"])
    is_driven = has_driving_predecessor(candidates["task_code"], relationships)
    flagged = candidates[has_logic & ~is_driven]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(activities), checked=activities, funnel=funnel)


@rule("p6_17_dangling_finish", "%")
def p6_17_dangling_finish(
    context, ignore_soft_constraints: bool = False, ignore_hard_constraints: bool = False
) -> RuleOutput:
    """Finish that drives no successor.

    Counts: dangling / tasks
    Counted among: not complete tasks that are not milestones, less the constrained tasks the
        dialog options leave out; the others stay in the denominator.
    A task with no successor at all is the Logic check's, not this one's.

    P6 Professional report: 'Activities with finish dates that do not drive successors', against the total
    of tasks; a task without any successor is listed under Logic only. Read as: successors
    exist, none of them FS or FF. ``ignore_soft_constraints`` / ``ignore_hard_constraints``: 113174
    'Ignore activities with soft constraints' (Start On, Start On or After, Start On or Before, Finish On,
    Finish On or After, Finish On or Before, As Late As Possible) and 'Ignore activities with hard
    constraints' (Mandatory Start, Mandatory Finish); Oracle documents no default. Read as: the primary or
    the secondary constraint is one of them, and the task leaves the numerator, not the denominator.
    UNRESOLVED: completed tasks are never counted, a reading no Oracle text states. UNRESOLVED: a
    successor in another project is not read here (P6-01 lets it pass, 46291); Oracle (113174, 101497)
    does not say how Dangling Finish treats it
    """
    funnel = every_activity(context)
    activities = funnel.rows
    relationships = context.snapshot.relationships
    candidates = _open_tasks_without_milestones(activities)
    ignored = _ignored_constraints(ignore_soft_constraints, ignore_hard_constraints)
    candidates = candidates[~constrained_by(candidates, ignored, ignore_started_starts=False)]
    has_logic = candidates["task_code"].isin(relationships["pred_code"])
    is_driving = has_driving_successor(candidates["task_code"], relationships)
    flagged = candidates[has_logic & ~is_driving]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(activities), checked=activities, funnel=funnel)


def _open_tasks_without_milestones(activities: pd.DataFrame) -> pd.DataFrame:
    """Return the activities the dangling checks examine: not complete, not a milestone."""
    return activities[~activities["is_complete"] & ~activities["is_milestone"]]


def _ignored_constraints(ignore_soft_constraints: bool, ignore_hard_constraints: bool) -> list[str]:
    """Return the constraint types the Dangling Finish options of the dialog leave out."""
    soft = DANGLING_SOFT_CONSTRAINTS if ignore_soft_constraints else []
    hard = DANGLING_HARD_CONSTRAINTS if ignore_hard_constraints else []
    return soft + hard
