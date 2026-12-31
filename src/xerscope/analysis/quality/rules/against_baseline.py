"""The rules against the baseline: finishes later than planned, and the Baseline Execution Index."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from ...schedule.baseline import EV_COLS
from ...schedule.populations import (
    Funnel,
    as_flag,
    at_grain,
    flagged_activities,
    not_judged_note,
    with_baseline,
    without,
)
from .funnels import activities_funnel
from .parameters import Names
from .registry import AnalysisContext, RuleOutput, rule


@rule("late_vs_baseline", "%", needs_baseline=True)
def late_vs_baseline(
    context,
    exclude: Names = ("complete", "milestones", "loe"),
    tolerance_hours: float = 0,
    no_baseline: Literal["pass", "planned"] = "pass",
) -> RuleOutput:
    """Forecast to finish after their baseline finish.

    Counts: late / checked

    Tasks forecast to finish later than their baseline finish.

    P6's finish variance is working time on the task's calendar, so a finish at
    17:00 against a baseline of 08:00 the next working morning is not late.
    ``no_baseline``: a task with no baseline finish passes, or (``"planned"``, P6
    Professional) is late when its finish is later than its planned finish.
    """
    funnel = activities_funnel(context, exclude)
    population = with_baseline(context.baseline, funnel.rows)
    if no_baseline == "planned":
        population["bl_finish"] = population["bl_finish"].combine_first(population["target_end_date"])
    output = late_output(context, population, tolerance_hours)
    output.funnel = funnel
    return output


def late_output(context: AnalysisContext, population: pd.DataFrame, tolerance_hours: float = 0) -> RuleOutput:
    """Return the tasks finishing over ``tolerance_hours`` of working time later than ``bl_finish``.

    ``finish_variance_wd`` has P6's sign, baseline finish minus finish: a late finish reads negative
    (Finish Variance of the Check Schedule report of P6 26, tests/test_p6_checksched.py).
    """
    variance_hours = context.snapshot.work_hours(population["clndr_id"], population["bl_finish"], population["finish"])
    flagged = population[as_flag(variance_hours > tolerance_hours)]
    # 0.0 - x, not -x: a variance that rounds to 0.00 stays 0.0 and never prints as -0.0
    variance_days = 0.0 - (variance_hours[flagged.index] / flagged["hours_per_day"]).round(2)
    # A task with no finish date (a file never scheduled, or a blank early_end_date) has no variance: it
    # cannot be judged late, yet stays in the denominator. Said in the note, so the reader sees the count.
    note = not_judged_note(population["finish"].isna(), "a finish date")
    return RuleOutput(
        flagged_activities(flagged, bl_finish=flagged["bl_finish"], finish_variance_wd=variance_days),
        len(flagged),
        len(population),
        note=note,
        checked=population,
    )


@rule("bei", "ratio", needs_baseline=True)
def bei(
    context,
    exclude: Names = ("loe", "milestones"),
    missing_baseline: Literal["due", "ignore"] = "due",
    due_from: Literal["snapshot", "baseline"] = "snapshot",
) -> RuleOutput:
    """Due by the status date but not completed.

    Counts: completed / due by the status date

    Baseline Execution Index = tasks completed / tasks due by the status date.

    ``missing_baseline = "due"`` counts a task with no baseline finish as due (P6 EPPM); ``"ignore"`` leaves it
    out of the due and of the completed tasks. ``due_from = "baseline"`` (P6 Professional) counts the due tasks
    in the baseline itself, ``exclude`` applied there: a task added since is never due, one deleted since still
    is; ``missing_baseline`` is not read, and a standard that writes it is refused.
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = activities_funnel(context, exclude)
    population = with_baseline(context.baseline, funnel.rows)
    if due_from == "baseline":  # its due tasks are counted in the baseline, outside the file's funnel
        baseline_population = without(context.baseline.snapshot.activities, data_date, exclude)
        return bei_from_baseline(context, population, baseline_population)
    output = bei_from_snapshot(population, data_date, missing_baseline == "due")
    _add_due_step(funnel, output.checked["task_code"])  # type: ignore[index]  # bei_from_snapshot always sets it
    output.funnel = funnel
    return output


def _add_due_step(funnel: Funnel, due_codes: pd.Series) -> None:
    """Add the last step of the funnel: its rows left are the denominator."""
    funnel.keep("due by the status date", "xerscope", lambda rows: rows["task_code"].isin(due_codes))


def bei_from_baseline(
    context: AnalysisContext, population: pd.DataFrame, baseline_population: pd.DataFrame
) -> RuleOutput:
    """BEI whose due tasks are counted in the baseline (``baseline_population``: its kept tasks).

    A task added since is never due, one deleted since still is.
    """
    baseline = context.baseline
    done = int(population["is_complete"].sum())
    kept = baseline.frame[baseline.frame.index.isin(baseline_population["task_code"])]
    due_codes = set(kept.index[kept["bl_finish"] <= context.snapshot.data_date])
    late = population[population["task_code"].isin(due_codes) & ~population["is_complete"]]
    note = _due_in_baseline_note(done, due_codes, context.snapshot.activities)
    index = done / len(due_codes) if due_codes else None
    completed = population[population["is_complete"]]
    return RuleOutput(
        flagged_activities(late, bl_finish=late["bl_finish"]),
        done,
        len(due_codes),
        index,
        note,
        checked=_baseline_rows(kept, due_codes),
        counted=completed,
    )


def _due_in_baseline_note(done: int, due_codes: set[str], activities: pd.DataFrame) -> str:
    gone = len(due_codes - set(activities["task_code"]))
    note = f"{done} completed / {len(due_codes)} due in the baseline"
    if gone:
        note += f"; {gone} of them no longer in the schedule"
    return note


def _baseline_rows(baseline_tasks: pd.DataFrame, due_codes: set[str]) -> pd.DataFrame:
    """Return the due tasks as the baseline holds them, ordered by Activity ID."""
    due = baseline_tasks.loc[sorted(due_codes)]
    # without the EV basis's columns: a check's result is the same whatever the EV basis (the app caches it so)
    return due.drop(columns=EV_COLS).rename_axis("task_code").reset_index()


def bei_from_snapshot(
    population: pd.DataFrame,
    data_date,
    missing_baseline_is_due: bool,
    completed_by_data_date: bool = False,
    date_grain: str = "timestamp",
) -> RuleOutput:
    """BEI whose due tasks are the snapshot's own, ``population`` carrying its ``bl_finish``.

    Due: baseline finish on or before the status date, compared at ``date_grain``.
    ``completed_by_data_date``: only an actual finish on or before the status date counts as completed
    (DCMA-EA PAM 200.1 §3.1.2.4 step 5), compared at the same ``date_grain`` as due (step 2 applies
    the same filter to the baseline finish); P6's report counts every completed activity.
    """
    is_done = as_flag(population["is_complete"])
    finished_later = pd.Series(False, index=population.index)
    if completed_by_data_date:
        finished_later = is_done & _is_finished_after(population, data_date, date_grain)
        is_done &= ~finished_later
    without_baseline = population["bl_finish"].isna()
    if not missing_baseline_is_due:  # left out of the due tasks: left out of the completed ones too
        is_done &= ~without_baseline
    done = int(is_done.sum())
    is_due = as_flag(at_grain(population["bl_finish"], date_grain) <= at_grain(data_date, date_grain))
    if missing_baseline_is_due:
        is_due |= without_baseline
    due = population[is_due]
    late = due[~is_done[due.index]]
    note = _due_in_snapshot_note(done, len(due), finished_later, without_baseline)
    index = done / len(due) if len(due) else None
    completed = population[is_done]
    return RuleOutput(
        flagged_activities(late, bl_finish=late["bl_finish"]),
        done,
        len(due),
        index,
        note,
        checked=due,
        counted=completed,
    )


def _is_finished_after(tasks: pd.DataFrame, data_date, date_grain: str) -> pd.Series:
    """Tasks whose actual finish is after the status date."""
    return as_flag(at_grain(tasks["act_end_date"], date_grain) > at_grain(data_date, date_grain))


def _due_in_snapshot_note(done: int, due: int, finished_later: pd.Series, without_baseline: pd.Series) -> str:
    note = f"{done} completed / {due} due"
    if finished_later.any():
        note += f"; {int(finished_later.sum())} completed after the status date, not counted"
    if without_baseline.any():
        note += f"; {int(without_baseline.sum())} without baseline finish"
    return note
