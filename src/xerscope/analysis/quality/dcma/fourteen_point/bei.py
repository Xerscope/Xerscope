"""DCMA point 14: the Baseline Execution Index, tasks completed over tasks due by the status date."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from ....schedule.populations import Funnel, as_flag, at_grain, with_baseline
from ...rules import RuleOutput, bei_from_snapshot, rule
from .population import without_loe_and_milestones


@rule("dcma_14_bei", "ratio", needs_baseline=True)
def dcma_14_bei(context, date_grain: Literal["timestamp", "day"] = "timestamp") -> RuleOutput:
    """Due by the status date but not completed.

    Counts: completed / due by the status date
    Excludes: level of effort, milestones, tasks with no original duration.
    Tasks without a baseline finish are counted as due. Due = baseline finish on or before the status
        date; completed = actual finish on or before it, early ones included; both compared at
        ``date_grain`` (by calendar day for the pamphlet).

    DCMA-EA PAM 200.1 §3.1.2.4: Baseline Execution Index = tasks completed / tasks due by the
    status date; step 1 filters out LOE, summary and zero duration tasks (milestones), so a task with
    no original duration is out whatever its type; steps 2 and 5 keep the baseline finishes and the
    actual finishes "up to the current reporting period", the same bound for both; tasks missing
    baseline finish dates are included in the denominator

    UNRESOLVED: "Tasks missing baseline finish dates are included in the denominator" is read as "with
    no baseline finish date" (as §4.11's "tasks missing baseline start or finish dates"), so a task
    added since the baseline is due. Steps 2-3 count only dates "up to the current reporting period",
    which a task with no date cannot pass, and the formula's second term is "Total # of Tasks Missing
    Baseline Finish Date"; a reading of "missing" as "missed" (incomplete and past its baseline finish)
    would leave those tasks out
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = Funnel(with_baseline(context.baseline, context.snapshot.activities), data_date)
    tasks = without_loe_and_milestones(funnel).exclude("no_duration", "PAM 200.1").rows
    zero_duration_step = funnel.steps[-1]
    # this step is what the funnel shows; bei_from_snapshot picks the due tasks itself, from all of ``tasks``
    _keep_due_tasks(funnel, data_date, date_grain)
    bei = bei_from_snapshot(
        tasks, data_date, missing_baseline_is_due=True, completed_by_data_date=True, date_grain=date_grain
    )
    if len(zero_duration_step.removed):
        bei.note += f"; {len(zero_duration_step.removed)} without original duration left out (PAM step 1)"
    bei.funnel = funnel
    return bei


def _keep_due_tasks(funnel: Funnel, data_date: pd.Timestamp, date_grain: str) -> None:
    """Record the funnel step of the due tasks: baseline finish by the status date, or none."""
    funnel.keep(
        "due by the status date",
        "PAM 200.1",
        lambda rows: (
            as_flag(at_grain(rows["bl_finish"], date_grain) <= at_grain(data_date, date_grain))
            | rows["bl_finish"].isna()
        ),
    )
