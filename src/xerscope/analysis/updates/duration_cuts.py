"""Remaining durations shortened before the work starts, and the finish of an update without them.

For each task not started in the update read: its first remaining duration in the updates loaded, against the one it
has now. No baseline is read, and a duration given back since is not shortened.

It gives durations and a finish, no ratio and no score (ADR-0041). Rules, sources and limits: docs/formulas.md 5.11.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from ...xer import Snapshot
from ...xer.calendar import hours_to_days
from ..schedule.cpm import schedule
from ..schedule.populations import as_flag, without
from .forensics import finish_move_wd

CUT_COLUMNS = ["task_code", "task_name", "first_d", "planned_d", "cut_d", "cut_hr"]
TOLERANCE_MINUTES = 1  # P6 schedules to the minute: a smaller difference is rounding


@dataclass(frozen=True)
class FinishWithoutCuts:
    """The finish of an update with the first remaining durations put back."""

    date: pd.Timestamp | None
    shift_wd: float  # forensics.finish_move_wd: working days the finish would lose, negative


def duration_cuts(updates: Sequence[Snapshot]) -> pd.DataFrame:
    """List the tasks not started whose remaining duration is shorter than at first (CUT_COLUMNS), largest cut first.

    ``updates`` in the order of their status dates; the last one is the update read. Days are those of the
    task's calendar in that update. Milestones, levels of effort and WBS summaries are left out.
    ``cut_hr`` is the cut before its rounding in days, for ``finish_without_cuts``.
    """
    tasks = _tasks_not_started(updates)
    # rounded: the noise of binary fractions of an hour would decide a cut of exactly TOLERANCE_MINUTES
    cut_minutes = (tasks["cut_hr"] * 60).round(6)
    cuts = tasks[cut_minutes > TOLERANCE_MINUTES].reset_index()
    cuts["first_d"] = hours_to_days(cuts["first_hr"], cuts["hours_per_day"])
    cuts["planned_d"] = hours_to_days(cuts["remain_drtn_hr_cnt"], cuts["hours_per_day"])
    cuts["cut_d"] = hours_to_days(cuts["cut_hr"], cuts["hours_per_day"])
    return cuts.sort_values(["cut_d", "task_code"], ascending=[False, True], ignore_index=True)[CUT_COLUMNS]


def finish_without_cuts(snapshot: Snapshot, cuts: pd.DataFrame) -> FinishWithoutCuts:
    """Recalculate the finish of ``snapshot`` with every cut of ``cuts`` added back to its duration.

    ``cuts``: the rows of ``duration_cuts`` read on ``snapshot``. Without a cut, the finish itself and 0.0.
    Raises ``ScheduleError`` when the update cannot be scheduled.
    """
    plain = schedule(snapshot)
    if cuts.empty:
        return FinishWithoutCuts(plain.finish, 0.0)
    cut_hr = cuts.set_index("task_code")["cut_hr"].to_dict()
    # ``base``: an expected finish would otherwise shorten the duration again and hide the hours put back
    finish = schedule(snapshot, extra_hours=cut_hr, base=plain).finish
    return FinishWithoutCuts(finish, finish_move_wd(snapshot, plain.finish, finish))


def shortened_reading(cuts: pd.DataFrame, first_update: Snapshot) -> str:
    """Say how many tasks are in ``cuts``, which is not empty, and the update their first durations come from.

    A task added later is not in ``first_update``, the first one loaded: no date is given then.
    """
    tasks = "1 task" if len(cuts) == 1 else f"{len(cuts)} tasks"
    shorter = f"The remaining duration of {tasks} not started is shorter than in the first update loaded"
    if has_first_durations(first_update, cuts):
        return f"{shorter} ({first_update.data_date:%d %b %Y})."
    return f"{shorter} that shows {'it' if len(cuts) == 1 else 'each of them'} not started."


def has_first_durations(update: Snapshot, cuts: pd.DataFrame) -> bool:
    """Tell whether ``update`` gives the first remaining duration of every task of ``cuts``.

    ``update``: the first of the updates ``cuts`` was read on. False when a task was added, or shown not started, later.
    """
    return bool(cuts["task_code"].isin(_remaining_hr_not_started(update).dropna().index).all())


def _tasks_not_started(updates: Sequence[Snapshot]) -> pd.DataFrame:
    """Give the tasks the last update shows not started, by Activity ID, with ``first_hr`` and ``cut_hr``.

    ``first_hr``: the remaining duration, in hours, in the first update that shows the task not started;
    ``cut_hr``: the hours it lost since.
    """
    update_read = updates[-1]
    # ``by_code`` already leaves out the WBS summaries
    tasks = without(update_read.by_code, update_read.data_date, ["milestones", "loe"])
    tasks = tasks[~as_flag(tasks["is_started"])]
    before_start_hr = pd.concat([_remaining_hr_not_started(update) for update in updates])
    tasks = tasks.join(before_start_hr.groupby(level="task_code").first().rename("first_hr"))
    return tasks.assign(cut_hr=tasks["first_hr"] - tasks["remain_drtn_hr_cnt"])


def _remaining_hr_not_started(update: Snapshot) -> pd.Series:
    """Remaining duration, in hours, of the tasks ``update`` shows not started, by Activity ID."""
    tasks = update.by_code
    return tasks.loc[~as_flag(tasks["is_started"]), "remain_drtn_hr_cnt"]
