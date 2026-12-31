"""P6-11, P6-12 and P6-13: activities without resources, late activities and the BEI."""

from __future__ import annotations

import pandas as pd

from ....schedule.populations import activity_funnel, as_flag, flagged_activities, with_baseline, without
from ...rules import RuleOutput, late_output, rule
from .population import every_activity


@rule("p6_11_resource_cost", "%")
def p6_11_resource_cost(context) -> RuleOutput:
    """Tasks with no resource assignment.

    Counts: without resources / checked
    Excludes: milestones, level of effort.

    46279: WBS summary, milestones and LOE removed (completed tasks stay in); a role assignment counts
    """
    funnel = every_activity(context).exclude("milestones", "101248").exclude("loe", "101248")
    activities = funnel.rows
    has_resource_or_expense = activities["has_resource"] | activities["has_expense"]

    flagged = activities[~has_resource_or_expense]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(activities), checked=activities, funnel=funnel)


@rule("p6_12_late_activities", "%", needs_baseline=True)
def p6_12_late_activities(context) -> RuleOutput:
    """Forecast to finish after their baseline finish.

    Counts: late / checked
    Excludes: completed tasks, milestones, level of effort.
    Variance is working time on the task's calendar, as P6's Finish Variance: negative = late.
    A task with no baseline finish is late when its finish is later than its planned finish.

    101248: milestones, WBS summary and LOE not included; a P6 Professional report checks the Large
    Durations population here, so completed tasks are out too. No baseline counterpart = late when
    the remaining early finish is later than the planned finish. 46278: finish variance in working time
    """
    funnel = every_activity(context).exclude("complete", "R1").exclude("milestones", "101248").exclude("loe", "101248")
    activities = with_baseline(context.baseline, funnel.rows)
    # no baseline finish: the planned finish stands for it
    activities["bl_finish"] = activities["bl_finish"].combine_first(activities["target_end_date"])
    late = late_output(context, activities)
    late.funnel = funnel
    return late


@rule("p6_13_bei", "ratio", needs_baseline=True)
def p6_13_bei(context) -> RuleOutput:
    """Completed tasks against the baseline's tasks.

    Counts: completed / baseline tasks
    Excludes: level of effort, milestones.
    The list shows the tasks due by the status date in the baseline and not completed.

    101248 says baseline tasks finishing before the status date, but a P6 Professional report (R1,
    docs/standards.md) divides by a total equal to its Resources/Cost total: P6 counts every baseline
    task, whatever its finish date. The report wins. Milestones, WBS summary
    and LOE not included on either side
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    tasks_now = without(context.snapshot.activities, data_date, ("milestones", "loe"))
    current_activities = with_baseline(context.baseline, tasks_now)
    funnel = activity_funnel(context.baseline.snapshot).exclude("milestones", "101248").exclude("loe", "101248")
    baseline_activities = funnel.rows
    is_complete = current_activities["is_complete"]
    completed = int(is_complete.sum())
    due_and_open = current_activities[as_flag(current_activities["bl_finish"] <= data_date) & ~is_complete]
    total = len(baseline_activities)
    index = completed / total if total else None
    return RuleOutput(
        flagged_activities(due_and_open, bl_finish=due_and_open["bl_finish"]),
        completed,
        total,
        index,
        _bei_note(context.snapshot, baseline_activities, completed),
        checked=baseline_activities,
        counted=current_activities[is_complete],
        funnel=funnel,
    )


def _bei_note(snapshot, baseline_activities: pd.DataFrame, completed: int) -> str:
    """Say the two numbers of the index, and how many baseline activities the schedule no longer holds."""
    gone = len(set(baseline_activities["task_code"]) - set(snapshot.activities["task_code"]))
    note = f"{completed} completed / {len(baseline_activities)} baseline tasks"
    if gone:
        note += f"; {gone} of them no longer in the schedule"
    return note
