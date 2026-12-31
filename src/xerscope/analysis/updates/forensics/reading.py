"""One week read step by step: the earlier update takes each kind of change in turn and is recalculated."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot
from ...schedule.cpm import Schedule, has_same_inputs, schedule
from ..changelog import changelog
from .derivation import UpdatePair, update_pair
from .steps import STEP_NAMES, STEPS

STEP_COLUMNS = ["step", "finish", "shift_wd", "changes"]
AS_SCHEDULED = "as scheduled (earlier update)"


@dataclass(frozen=True)
class HalfStep:
    """One week read step by step.

    ``steps``: the ``AS_SCHEDULED`` row, then one row per step: ``finish`` the recalculated finish
    once the step is applied, ``shift_wd`` its move from the row before (project calendar of the
    later update, days lost negative), ``changes`` the changelog rows of the step's categories.
    ``residual_wd``: the later update's recalculated finish against the last step's, 0 when the
    steps account for every change. ``period_wd``: working days between the two status dates on
    the later update's project calendar, the bound of 3.4.K.4.g (a slip beyond it is suspect).
    ``old_engine_gap_wd`` / ``new_engine_gap_wd``: ``engine_gap_wd`` of each update.
    """

    steps: pd.DataFrame
    old_finish: pd.Timestamp | None
    new_finish: pd.Timestamp | None
    residual_wd: float
    period_wd: float
    old_engine_gap_wd: float
    new_engine_gap_wd: float
    matched: int
    added: int
    deleted: int

    @property
    def finish_before_replanning(self) -> pd.Timestamp | None:
        """Finish once progress alone is applied.

        Where the earlier plan lands with the later update's status, nothing replanned.
        """
        return self.steps.set_index("step").loc["progress", "finish"]

    @property
    def slip_wd(self) -> float:
        """What the week's progress did to the finish: the shift of the progress step."""
        return float(self.steps.set_index("step").loc["progress", "shift_wd"])

    @property
    def replanning_wd(self) -> float:
        """What the replanning did: the shifts of every step after progress, summed."""
        return float(self.steps.set_index("step").loc[STEP_NAMES[1:], "shift_wd"].sum())

    @property
    def is_finish_reproduced(self) -> bool:
        """Both updates recalculate to the finish P6 stored in them: the shifts are the schedule's."""
        return self.old_engine_gap_wd == 0.0 and self.new_engine_gap_wd == 0.0

    @property
    def is_slip_beyond_period(self) -> bool:
        """3.4.K.4.g: the progress step lost more than the period holds.

        A revision slipped into the half-step, or the lack of progress pushed work into a
        non-working stretch of a calendar.
        """
        return pd.notna(self.period_wd) and self.slip_wd < -self.period_wd - 0.005


def half_step(old: Snapshot, new: Snapshot) -> HalfStep:
    """Finish of ``old`` rescheduled with ``new``'s changes applied one step at a time (``STEPS``).

    A step that leaves every input of the engine as it was (``has_same_inputs``) keeps the finish before it.
    Raises ``ScheduleError`` when one of the snapshots, or a derived one, cannot be scheduled.
    """
    pair = update_pair(old, new)
    log = changelog(old, new)
    old_schedule, new_schedule = schedule(old), schedule(new)
    period_wd = _status_period_wd(old, new)
    rows = _step_rows(pair, log, old_schedule.finish, new)
    finish_after_every_step = rows[-1]["finish"]
    return HalfStep(
        steps=pd.DataFrame(rows, columns=STEP_COLUMNS),
        old_finish=old_schedule.finish,
        new_finish=new_schedule.finish,
        residual_wd=finish_move_wd(new, finish_after_every_step, new_schedule.finish),
        period_wd=period_wd,
        old_engine_gap_wd=engine_gap_wd(old, old_schedule),
        new_engine_gap_wd=engine_gap_wd(new, new_schedule),
        matched=len(pair.common),
        added=len(pair.added),
        deleted=len(pair.deleted),
    )


def _status_period_wd(old: Snapshot, new: Snapshot) -> float:
    """Working days between the two status dates on the later update's project calendar, missing without one."""
    if old.data_date is None:
        return float("nan")
    return new.project_working_days(old.data_date, new.data_date)


def _step_rows(pair: UpdatePair, log: pd.DataFrame, old_finish: pd.Timestamp | None, new: Snapshot) -> list[dict]:
    """Return the rows of ``HalfStep.steps``: the earlier update, then the plan after each step."""
    rows = [{"step": AS_SCHEDULED, "finish": old_finish, "shift_wd": float("nan"), "changes": 0}]
    plan = pair.old
    for step in STEPS:
        before, plan = plan, step.apply(pair, plan)
        finish_before = rows[-1]["finish"]
        finish = _finish_after_step(before, plan, finish_before)
        changes = int(step.is_carried(log).sum())
        shift_wd = finish_move_wd(new, finish_before, finish)
        rows.append({"step": step.name, "finish": finish, "shift_wd": shift_wd, "changes": changes})
    return rows


def _finish_after_step(before: Snapshot, after: Snapshot, finish_before: pd.Timestamp | None) -> pd.Timestamp | None:
    """Recalculated finish of ``after``; the one before the step when no input of the engine changed."""
    if has_same_inputs(before, after):
        return finish_before
    return schedule(after).finish


def finish_move_wd(new: Snapshot, before: pd.Timestamp | None, after: pd.Timestamp | None) -> float:
    """Working days from ``before`` to ``after`` on the later update's project calendar, days lost negative.

    ``0.0 - x``, not ``-x``: an unmoved finish reads 0.0, never -0.0.
    """
    if before is None or after is None:
        return float("nan")
    return 0.0 - round(new.project_working_days(before, after), 2)


def engine_gap_wd(snapshot: Snapshot, recomputed: Schedule | None = None) -> float:
    """Recalculated finish of ``snapshot`` against the finish P6 stored in the file.

    Working days of the project calendar, a recalculated finish later than the file's negative;
    0.0 when the engine reproduces P6's finish to the minute, missing when either is. The file's
    finish is its latest activity finish (``Snapshot.finish_date``).
    """
    recomputed = schedule(snapshot) if recomputed is None else recomputed
    return finish_move_wd(snapshot, snapshot.finish_date, recomputed.finish)
