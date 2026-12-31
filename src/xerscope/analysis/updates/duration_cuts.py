"""Duration cuts made before the work starts, followed to their outcome in a later update.

A recovery is often a list of durations made shorter on work not started. For each task: the first and the last
remaining duration while it was not started, in the updates loaded, then the time the work took. No baseline is read,
and a cut undone since is no cut.

Following a cut to its outcome is xerscope's own reading: it gives counts, no ratio and no score (ADR-0041). Rules,
sources and limits: docs/formulas.md 5.11.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ...xer import Snapshot
from ...xer.calendar import hours_to_days
from ..schedule.cpm import schedule
from ..schedule.populations import as_flag, without
from .forensics import finish_move_wd

CUT_COLUMNS = ["task_code", "task_name", "first_d", "planned_d", "cut_d", "cut_hr", "outcome", "actual_d"]
TO_COME, UNDER_WAY, KEPT, PARTLY_KEPT, LOST = "to come", "under way", "kept", "partly kept", "lost"
UNDER_WAY_LONGER = "under way, already longer"
NO_ACTUAL_DATES = "actual dates missing"
OUTCOME_ORDER = [TO_COME, UNDER_WAY_LONGER, UNDER_WAY, KEPT, PARTLY_KEPT, LOST, NO_ACTUAL_DATES]
TOLERANCE_MINUTES = 1  # P6 schedules to the minute: a smaller difference is rounding


@dataclass(frozen=True)
class CutsToCome:
    """The finish of an update with every cut to come put back."""

    date: pd.Timestamp | None
    shift_wd: float  # forensics.finish_move_wd: working days the finish would lose, negative


def duration_cuts(updates: Sequence[Snapshot]) -> pd.DataFrame:
    """List the tasks planned shorter before their start than at first (CUT_COLUMNS), open cuts first.

    ``updates`` in the order of their status dates; the last one is the update read. Days are those of the
    task's calendar in that update.
    ``cut_hr`` is the cut before its rounding in days, for ``finish_without_cuts``.
    ``actual_d`` runs to the status date while the work is under way, and is blank before it starts.
    """
    tasks = _followed_tasks(updates)
    cuts = tasks[_minutes_over(tasks["first_hr"], tasks["planned_hr"]) > TOLERANCE_MINUTES].reset_index()
    hours_per_day = cuts["hours_per_day"]
    cuts["first_d"] = hours_to_days(cuts["first_hr"], hours_per_day)
    cuts["planned_d"] = hours_to_days(cuts["planned_hr"], hours_per_day)
    cuts["cut_hr"] = cuts["first_hr"] - cuts["planned_hr"]
    cuts["cut_d"] = hours_to_days(cuts["cut_hr"], hours_per_day)
    cuts["actual_d"] = hours_to_days(cuts["actual_hr"], hours_per_day)
    cuts["outcome"] = _outcomes(cuts)
    return _in_reading_order(cuts)[CUT_COLUMNS]


def finish_without_cuts(snapshot: Snapshot, cuts: pd.DataFrame) -> CutsToCome:
    """Recalculate the finish of ``snapshot`` with every cut to come of ``cuts`` added back to its duration.

    ``cuts``: the rows of ``duration_cuts`` read on ``snapshot``. Without a cut to come, the finish itself and 0.0.
    Raises ``ScheduleError`` when the update cannot be scheduled.
    """
    plain = schedule(snapshot)
    cut_hr = cuts[cuts["outcome"] == TO_COME].set_index("task_code")["cut_hr"]
    if cut_hr.empty:
        return CutsToCome(plain.finish, 0.0)
    # ``base``: an expected finish would otherwise shorten the duration again and hide the hours put back
    finish = schedule(snapshot, extra_hours=cut_hr.to_dict(), base=plain).finish
    return CutsToCome(finish, finish_move_wd(snapshot, plain.finish, finish))


def uncut_durations_kept(updates: Sequence[Snapshot]) -> tuple[int, int]:
    """Count the finished tasks neither cut nor increased before their start: no longer than planned, and all.

    A task without both actual dates is in neither count.
    """
    tasks = _followed_tasks(updates)
    is_unchanged = _minutes_over(tasks["first_hr"], tasks["planned_hr"]).abs() <= TOLERANCE_MINUTES
    finished = tasks[is_unchanged & as_flag(tasks["is_complete"]) & tasks["actual_hr"].notna()]
    is_kept = _minutes_over(finished["actual_hr"], finished["planned_hr"]) <= TOLERANCE_MINUTES
    return int(is_kept.sum()), len(finished)


def _followed_tasks(updates: Sequence[Snapshot]) -> pd.DataFrame:
    """Give the tasks of the last update that one update at least shows not started, by Activity ID.

    Three columns are added, in hours: ``first_hr`` and ``planned_hr``, the first and the last remaining duration
    while not started, and ``actual_hr``.
    """
    update_read = updates[-1]
    # ``by_code`` already leaves out the WBS summaries
    tasks = without(update_read.by_code, update_read.data_date, ["milestones", "loe"])
    before_start_hr = pd.concat([_remaining_hr_not_started(update) for update in updates]).groupby(level="task_code")
    tasks = tasks.join(before_start_hr.first().rename("first_hr"), how="inner")
    tasks = tasks.join(before_start_hr.last().rename("planned_hr"))
    return tasks.assign(actual_hr=_actual_hr(update_read, tasks))


def _remaining_hr_not_started(update: Snapshot) -> pd.Series:
    """Remaining duration, in hours, of the tasks ``update`` shows not started, by Activity ID."""
    tasks = update.by_code
    return tasks.loc[~as_flag(tasks["is_started"]), "remain_drtn_hr_cnt"]


def _actual_hr(update: Snapshot, tasks: pd.DataFrame) -> pd.Series:
    """Count the working hours of each task, on its calendar, less the time suspended.

    From the actual start to the actual finish, or to the status date while in progress; missing before the start
    and without the dates. Oracle, P6 EPPM 26 help, Durations Columns (Actual Duration); P6 Professional 24 help,
    Suspend or resume an activity's progress: suspended time "is considered nonworktime".
    """
    is_complete = as_flag(tasks["is_complete"])
    status_date = pd.Series(update.data_date, index=tasks.index, dtype="datetime64[ns]")  # blank when the file has none
    worked_until = tasks["act_end_date"].where(is_complete, status_date)
    elapsed_hr = update.work_hours(tasks["clndr_id"], tasks["act_start_date"], worked_until)
    # work under way: a stop with no resume date, or one after the status date, lasts to the status date
    resumed = tasks["resume_date"].where(is_complete | (tasks["resume_date"] < status_date), status_date)
    suspended_hr = update.work_hours(tasks["clndr_id"], tasks["suspend_date"], resumed)
    # below 0: a suspend date after the status date, no time is suspended yet
    return elapsed_hr - suspended_hr.clip(lower=0).fillna(0)


def _minutes_over(hours: pd.Series, limit_hr: pd.Series) -> pd.Series:
    """Minutes by which ``hours`` exceeds ``limit_hr``.

    Rounded: the noise of binary fractions of an hour would decide a difference of exactly ``TOLERANCE_MINUTES``.
    """
    return ((hours - limit_hr) * 60).round(6)


def _outcomes(cuts: pd.DataFrame) -> np.ndarray:
    """Name what became of each cut, decided in hours: the first case that holds."""
    is_complete = as_flag(cuts["is_complete"])
    over_planned = _minutes_over(cuts["actual_hr"], cuts["planned_hr"])
    under_first = _minutes_over(cuts["first_hr"], cuts["actual_hr"])
    cases = [
        (~as_flag(cuts["is_started"]), TO_COME),
        (~is_complete & (over_planned > TOLERANCE_MINUTES), UNDER_WAY_LONGER),
        (~is_complete, UNDER_WAY),
        (cuts["actual_hr"].isna(), NO_ACTUAL_DATES),
        (over_planned <= TOLERANCE_MINUTES, KEPT),
        (under_first <= TOLERANCE_MINUTES, LOST),
    ]
    return np.select([holds for holds, _ in cases], [outcome for _, outcome in cases], default=PARTLY_KEPT)


def _in_reading_order(cuts: pd.DataFrame) -> pd.DataFrame:
    """``cuts`` by outcome (OUTCOME_ORDER), then the largest cut in days, then Activity ID."""
    ranked = cuts.assign(outcome_rank=cuts["outcome"].map(OUTCOME_ORDER.index))
    return ranked.sort_values(["outcome_rank", "cut_d", "task_code"], ascending=[True, False, True], ignore_index=True)
