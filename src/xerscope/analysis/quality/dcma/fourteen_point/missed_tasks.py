"""DCMA point 11: tasks due by the status date that finished, or will finish, after their baseline finish."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from ....schedule.populations import (
    Funnel,
    as_flag,
    at_grain,
    flagged_activities,
    not_judged_note,
    with_baseline,
)
from ...rules import RuleOutput, rule
from .population import without_loe_and_milestones


@dataclass(frozen=True)
class _Lateness:
    """The two ways PAM 4.11 calls a due task missed, task by task."""

    date_after: pd.Series  # it finishes on a later date than its baseline finish
    variance_after: pd.Series  # it finishes later in working time: Finish Variance above 0
    variance_hours: pd.Series  # that working time, in hours


@rule("dcma_11_missed_tasks", "%", needs_baseline=True)
def dcma_11_missed_tasks(context, date_grain: Literal["timestamp", "day"] = "timestamp") -> RuleOutput:
    """Due by the status date and not finished on time.

    Counts: missed / due by the status date
    Excludes: level of effort, milestones.
    Due = baseline start and finish set, baseline finish on or before the status date. Missed = actual
        (else forecast) finish on a later calendar day than the baseline finish, or later by any
        working time on the task's calendar (the pamphlet's two readings, joined by "or").

    DCMA-EA PAM 200.1 (Oct 2012) 4.11: baseline finish on or before the status date, actual or forecast
    finish after it; base excludes tasks missing a baseline start or finish. 4.0 excludes completed
    tasks, LOE, summary tasks and milestones; 4.11 measures actual finishes, so completed tasks stay here
    (4.11 overrides 4.0 on that point). Due is read by calendar day, as the pamphlet does
    (``date_grain``; "timestamp" is P6's reading). Missed: "after the baseline finish date OR the
    Finish Variance (Early Finish minus Baseline Finish) is greater than zero", Finish Variance being
    working time in MS Project and P6: a Saturday actual against a Friday baseline is late by date, a
    17:00 actual against a 12:00 baseline the same day is late by variance; both count
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = Funnel(with_baseline(context.baseline, context.snapshot.activities), data_date)
    tasks = without_loe_and_milestones(funnel).rows
    unmatched = int((tasks["bl_start"].isna() | tasks["bl_finish"].isna()).sum())
    _keep_due_tasks(funnel, data_date, date_grain)
    due = funnel.rows
    lateness = _lateness(context.snapshot, due, date_grain)
    missed = due[lateness.date_after | lateness.variance_after]
    return RuleOutput(
        flagged_activities(missed, bl_finish=missed["bl_finish"], reason=_missed_reason(lateness, missed)),
        len(missed),
        len(due),
        note=_due_note(due, date_grain, unmatched, len(tasks)),
        checked=due,
        funnel=funnel,
    )


def _keep_due_tasks(funnel: Funnel, data_date: pd.Timestamp, date_grain: str) -> None:
    """Record the funnel step of the due tasks: both baseline dates, baseline finish by the status date."""
    funnel.keep(
        "baseline finish on or before the status date",
        "PAM 200.1",
        lambda rows: (
            rows["bl_start"].notna() & (at_grain(rows["bl_finish"], date_grain) <= at_grain(data_date, date_grain))
        ),
    )


def _lateness(snapshot, due: pd.DataFrame, date_grain: str) -> _Lateness:
    """Compare each due task's finish (actual, else forecast) with its baseline finish."""
    finish_date = at_grain(due["finish"], date_grain)
    baseline_finish_date = at_grain(due["bl_finish"], date_grain)
    variance_hours = snapshot.work_hours(due["clndr_id"], due["bl_finish"], due["finish"])
    return _Lateness(
        date_after=as_flag(finish_date > baseline_finish_date),
        variance_after=as_flag(variance_hours > 0),
        variance_hours=variance_hours,
    )


def _missed_reason(lateness: _Lateness, missed: pd.DataFrame) -> pd.Series:
    """Say which of the two criteria each missed task meets."""
    date_after = lateness.date_after[missed.index]
    variance_after = lateness.variance_after[missed.index]
    reason = pd.Series("both", index=missed.index)
    reason[date_after & ~variance_after] = "date after baseline finish"
    only_variance = variance_after & ~date_after
    hours = lateness.variance_hours[missed.index][only_variance]
    reason[only_variance] = [f"finish variance {value:g} h" for value in hours]
    return reason


def _due_note(due: pd.DataFrame, date_grain: str, unmatched: int, task_count: int) -> str:
    """Say how "due" was read and which tasks could not be judged."""
    note = f"due by {date_grain}"
    # a baseline that matches few activities shrinks the due population silently: say so
    if unmatched:
        note += f"; {unmatched} without baseline dates left out of {task_count} tasks"
    if unjudged := not_judged_note(due["finish"].isna(), "a finish date"):
        note += f"; {unjudged}"
    return note
