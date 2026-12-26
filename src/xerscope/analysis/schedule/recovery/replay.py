"""The finish of an update recalculated without some of its remaining work."""

from __future__ import annotations

from dataclasses import replace

import pandas as pd

from ....xer import Snapshot
from ...cpm import Options, Recalculation, schedule


def recalculated(snapshot: Snapshot) -> Recalculation:
    """Return the forward pass alone, with the options of the file.

    Neither the floats nor the slide of As Late As Possible work, which need the backward pass, move the project finish.
    That slide does move the finish of such a task: ``early_finish`` is then before the date P6 shows.
    """
    run = Recalculation(snapshot, {}, Options.from_snapshot(snapshot))
    run.forward()
    return run


def plain_run(snapshot: Snapshot) -> Recalculation:
    """Return the forward pass of the update as it stands; ``ScheduleError`` when it cannot be scheduled."""
    schedule(snapshot)  # says what is wrong with a file the passes cannot read, dates out of range included
    return recalculated(snapshot)


def without_work(run: Recalculation, code: str) -> Recalculation:
    """Return the forward pass with no work left on a task of ``run``, as if typed in the file.

    Its remaining duration is 0 h, its assignments have no units left, and its expected finish, which would give it a
    duration again, is removed. An assignment that places the task without a rate, from its remaining start to its
    remaining finish (``Recalculation._assignment_from_row``), is given one: no units at any rate is no work. The others
    keep theirs: with a rate, one that has no duration would place a task that runs on its own calendar.
    """
    snapshot = run.snapshot
    tasks = snapshot.tasks.copy()
    is_task = tasks["task_code"] == code
    tasks.loc[is_task, "remain_drtn_hr_cnt"] = 0.0
    tasks.loc[is_task, "expect_end_date"] = pd.NaT
    assignments = snapshot.assignments.copy()
    if not assignments.empty:
        placing = {work.taskrsrc_id for work in run.driving(code)}
        assignments.loc[assignments["task_code"] == code, "remain_qty"] = 0.0
        assignments.loc[assignments["taskrsrc_id"].astype(str).isin(placing), "remain_qty_per_hr"] = 1.0
    return recalculated(replace(snapshot, tasks=tasks, assignments=assignments))


def finish_of(run: Recalculation, milestone: str | None) -> pd.Timestamp:
    """Return the project finish of the run, or the early finish of ``milestone``."""
    return run.finish if milestone is None else run.early_finish[milestone]


def days_won(snapshot: Snapshot, before: pd.Timestamp, after: pd.Timestamp) -> float:
    """Working days of the project calendar from ``after`` back to ``before``: positive when the finish is earlier."""
    return 0.0 - round(snapshot.project_working_days(before, after), 2)


def driving_minutes(run: Recalculation, code: str) -> list[float]:
    """Remaining minutes the engine runs an open task for; empty when no work is left.

    One value, or one per driving assignment of a resource-dependent task, as placed (an expected finish may have
    set it).
    """
    if code not in run.rsrc_dep:
        minutes = [run.dur_min(code)]
    else:
        minutes = [run.assignment_minutes[work.taskrsrc_id] for work in run.driving(code)]
    return [value for value in minutes if value > 0]
