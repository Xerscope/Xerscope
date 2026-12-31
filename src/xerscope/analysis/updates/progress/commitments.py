"""What the update W-1 announced for the week, and which of it the update W shows done.

A commitment is one end of one activity: its start, or its finish. W-1 commits a start when the activity is not
started in W-1 and its W-1 start is before W's data date. It commits a finish when the activity is not complete in
W-1 and its W-1 finish is on or before W's data date. The commitment is kept when W gives the actual date, on or
before W's data date.

Example, W dated Monday 12 January 08:00: a finish dated the 12th at 08:00 is committed (it closes the week), a
start dated the 12th at 08:00 is not (it has had no working time in the week, and opens the next one). An activity
due to start on the 6th and finish on the 8th is two commitments.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot


@dataclass(frozen=True)
class End:
    """One end of an activity, "Start" or "Finish", and the columns of the model that tell about it."""

    name: str
    date: str  # P6's Start / Finish: actual, else forecast, else planned
    actual: str
    done: str
    late_date: str


START = End("Start", date="start", actual="act_start_date", done="is_started", late_date="late_start_date")
FINISH = End("Finish", date="finish", actual="act_end_date", done="is_complete", late_date="late_end_date")


def committed(previous: Snapshot, current: Snapshot, include_overdue: bool = True) -> pd.DataFrame:
    """Return W-1's commitments for the week to W's data date, one row each, with their outcome in W.

    Milestones (``committed_milestones``) and level of effort are left out: a milestone repeats its predecessor's
    date, so it would add a commitment the week the predecessor ends. ``include_overdue=False`` leaves out the
    dates W-1's data date had closed: work already late at W-1 is not this week's commitment. Without a W data
    date nothing is due, so there is no commitment (``ppc_series`` notes it).
    """
    work = previous.activities
    work = work[~work["is_milestone"] & ~work["is_loe"]]
    finishes, starts = _due(work, previous, current, include_overdue)
    return _commitments(finishes, starts, current)


def committed_milestones(previous: Snapshot, current: Snapshot, include_overdue: bool = True) -> pd.DataFrame:
    """Return the milestone commitments, read as ``committed`` reads tasks, listed apart and out of the PPC counts.

    A start milestone commits its start, a finish milestone its finish.
    """
    work = previous.activities
    work = work[work["is_milestone"]]
    finishes, starts = _due(work, previous, current, include_overdue)
    finishes = finishes[~finishes["is_start_milestone"]]
    starts = starts[starts["is_start_milestone"]]
    return _commitments(finishes, starts, current)


def unplanned_work(previous: Snapshot, current: Snapshot) -> pd.DataFrame:
    """Return the tasks new in W with an actual start on or before W's data date: work done that W-1 did not plan.

    New means an Activity ID absent from W-1. They are out of the PPC counts; milestones and level of effort are
    left out, as in ``committed``. A started status without the actual date is not evidence of work, as for a
    commitment.
    """
    work = current.activities
    is_new = ~work["task_code"].isin(previous.by_code.index)
    new_tasks = work[~work["is_milestone"] & ~work["is_loe"] & is_new]
    columns = ["task_code", "task_name", "wbs_code", "status", "act_start_date", "act_end_date"]
    if current.data_date is None:
        return new_tasks.loc[[], columns]
    has_started = new_tasks["act_start_date"] <= current.data_date
    return new_tasks.loc[has_started, columns].reset_index(drop=True)


def _due(
    work: pd.DataFrame, previous: Snapshot, current: Snapshot, include_overdue: bool
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the rows of ``work`` (W-1) due to finish, and those due to start, by W's data date."""
    due = current.data_date
    if due is None:
        return work.iloc[0:0], work.iloc[0:0]
    finishes = work[~work["is_complete"] & is_closed_by(work["finish"], "Finish", due)]
    starts = work[~work["is_started"] & is_closed_by(work["start"], "Start", due)]
    if not include_overdue and previous.data_date is not None:
        finishes = finishes[~is_closed_by(finishes["finish"], "Finish", previous.data_date)]
        starts = starts[~is_closed_by(starts["start"], "Start", previous.data_date)]
    return finishes, starts


def is_closed_by(dates: pd.Series, ends: str | pd.Series, data_date: pd.Timestamp) -> pd.Series:
    """Tell which dates belong to the weeks before ``data_date``. ``ends``: "Start" or "Finish" of each.

    A finish at the data date closes the week before it; a start there has had no working time in that
    week and opens the next one.
    """
    is_finish_at_data_date = (dates == data_date) & (ends == "Finish")
    return (dates < data_date) | is_finish_at_data_date


def _commitments(finishes: pd.DataFrame, starts: pd.DataFrame, current: Snapshot) -> pd.DataFrame:
    """Return one row per commitment with its outcome in W: the finishes first, then the starts."""
    finish_rows = _outcomes(finishes, current, FINISH)
    start_rows = _outcomes(starts, current, START)
    return pd.concat([finish_rows, start_rows], ignore_index=True)


def _outcomes(planned: pd.DataFrame, current: Snapshot, end: End) -> pd.DataFrame:
    """Return the commitments of one ``end`` made by the ``planned`` rows of W-1, with what W says of them.

    Kept: W holds the status (started or complete) and an actual date on or before its data date. An actual after
    it (P6 flags it as invalid progress) is a miss, and so is the status without the actual date. An actual
    entered late (before W-1's data date although W-1 showed the activity not started) still keeps it.
    """
    now, codes = current.by_code, planned["task_code"]
    actual_now = values_of(now[end.actual], codes)
    is_done = values_of(now[end.done], codes).eq(True)
    return pd.DataFrame(
        {
            "task_code": codes,
            "task_name": planned["task_name"],
            "wbs_code": planned["wbs_code"],
            "commitment": end.name,
            "planned_date": planned[end.date],
            "in_update": codes.isin(now.index),
            "kept": is_done & _is_on_time(actual_now, current.data_date),
            "actual_date": actual_now,
            "forecast_now": values_of(now[end.date], codes),
            "status_now": values_of(now["status"].astype(str), codes).fillna("deleted"),
        }
    )


def _is_on_time(actual_dates: pd.Series, due: pd.Timestamp | None) -> pd.Series | bool:
    """Tell which actual dates are given and on or before ``due``; none is without a data date."""
    if due is None:
        return False
    return actual_dates.notna() & (actual_dates <= due)


def values_of(values: pd.Series, codes: pd.Series) -> pd.Series:
    """Return the value of each of ``codes`` in ``values`` (indexed by Activity ID), in the rows of ``codes``."""
    # not codes.map: pandas cannot map onto the dates of an update without a single activity
    return values.reindex(codes).set_axis(codes.index)
