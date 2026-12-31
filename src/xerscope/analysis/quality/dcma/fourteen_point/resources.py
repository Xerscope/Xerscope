"""DCMA point 10: tasks with a duration and neither hours nor dollars."""

from __future__ import annotations

from ....schedule.populations import flagged_activities
from ...rules import RuleOutput, rule
from .population import open_task_funnel

# What is said when an export table holds rows but no quantity or cost column: each row then counts.
_NOTE_BY_TABLE_WITHOUT_AMOUNTS = {
    "TASKRSRC": "no quantity nor cost in the export: an assignment counts as loaded",
    "PROJCOST": "no cost in the export: an expense counts as loaded",
}


@rule("dcma_10_resources", "%")
def dcma_10_resources(context) -> RuleOutput:
    """Tasks with no dollars or hours assigned.
    Counts: without resources / checked
    Excludes: completed tasks, level of effort, milestones, tasks with no original duration.

    DCMA-EA PAM 200.1 §4.10: "all tasks with durations greater than zero have dollars or hours assigned";
    incomplete tasks without them over incomplete tasks; §4.0 exclusions apply. Loaded = units or a cost on an
    assignment or an expense, not the row alone (``has_hours_or_cost``; UNRESOLVED: a material quantity without
    cost counts, and so does any of planned, actual or remaining). The test applies to a resource-loaded
    schedule only: n/a when the
    project has no assignment and no budgeted labour hours on its tasks (expenses alone do not load it);
    hours without assignments still fail, with a note on the export. Target 0 %, the pamphlet and Acumen
    giving none
    """  # noqa: D205
    snapshot = context.snapshot
    if snapshot.assignments.empty and not _has_labour_hours(snapshot):
        return RuleOutput(
            note="PAM 200.1 §4.10: applies to a resource-loaded schedule only; "
            "no resource assignment and no labour hours"
        )
    note = _export_note(snapshot)
    funnel = open_task_funnel(context).exclude("no_duration", "PAM 200.1")
    tasks = funnel.rows
    without_cost = tasks[~tasks["has_hours_or_cost"]]
    return RuleOutput(
        flagged_activities(without_cost), len(without_cost), len(tasks), note=note, checked=tasks, funnel=funnel
    )


def _has_labour_hours(snapshot) -> bool:
    """Tell whether a task of the project has budgeted labour hours."""
    return (snapshot.activities["labor_budget_hr"] > 0).any()


def _export_note(snapshot) -> str:
    """Return what the export lacks to judge the loading; empty when it lacks nothing."""
    remarks = []
    if snapshot.assignments.empty:
        remarks.append("labour hours on tasks but no resource assignment: check the export (TASKRSRC)")
    tables = snapshot.options["tables_without_amounts"]
    remarks += [_NOTE_BY_TABLE_WITHOUT_AMOUNTS[table] for table in tables]
    return "; ".join(remarks)
