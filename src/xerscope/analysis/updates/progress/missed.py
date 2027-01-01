"""What was announced, or was due at the latest, and did not take place.

``missed_commitments`` reads the weekly commitments over all the updates. ``past_late_dates`` compares two
updates on P6's late dates instead: what the older one could not put off any longer.

Example: the finish of activity A was committed for the week to 12 January, missed, committed again for the week
to 19 January and missed again: one row, ``times_missed`` 2, ``first_planned`` the date first announced.
"""

from __future__ import annotations

import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.populations import values_of
from .commitments import FINISH, START, End, committed

MISSED_COLUMNS = ["task_code", "task_name", "commitment", "times_missed", "first_planned", "forecast_now"]


def missed_commitments(store: SnapshotStore) -> pd.DataFrame:
    """Return the commitments missed over the updates of ``store``, one row per task and end, the most missed first.

    ``times_missed``: weeks it was announced and did not take place; ``first_planned``: the date first
    announced; ``forecast_now``: its date in the last update. A task since deleted is left out.
    """
    if len(store) < 2:  # no week to read
        return pd.DataFrame(columns=MISSED_COLUMNS)
    weeks = [committed(store[index - 1], store[index]) for index in range(1, len(store))]
    commitments = pd.concat(weeks, ignore_index=True)
    is_held = commitments["task_code"].isin(store.latest.by_code.index)
    missed = commitments[~commitments["kept"].astype(bool) & is_held]
    found = _missed_by_task_and_end(missed)
    found["forecast_now"] = _dates_in(store.latest, found)
    found = found.sort_values(["times_missed", "first_planned"], ascending=[False, True], ignore_index=True)
    return found[MISSED_COLUMNS]


def _missed_by_task_and_end(missed: pd.DataFrame) -> pd.DataFrame:
    """Return one row per task and end of the missed commitments: its name, how often, the date first announced."""
    by_end = missed.groupby(["task_code", "commitment"], sort=False)
    found = by_end.agg(
        task_name=("task_name", "last"), times_missed=("kept", "size"), first_planned=("planned_date", "first")
    )
    return found.reset_index()


def _dates_in(update: Snapshot, commitments: pd.DataFrame) -> list:
    """Return the date ``update`` gives each commitment: the task's Start or Finish."""
    tasks = update.by_code
    dates = {START.name: tasks[START.date], FINISH.name: tasks[FINISH.date]}
    codes_and_ends = zip(commitments["task_code"], commitments["commitment"], strict=True)
    return [dates[end].get(code) for code, end in codes_and_ends]


def past_late_dates(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return the starts and finishes whose late date in ``old`` had come by ``new``'s status date, still open.

    ``late_date``: P6's stored late start or late finish in ``old``, on or before the status date of ``new``.
    ``due``: "Start" or "Finish"; ``forecast_now``: its date in ``new``. Level of effort is left out, and a
    milestone has one end, as in ``committed_milestones``.
    """
    is_loe = old.activities["is_loe"].astype(bool)
    is_in_new = old.activities["task_code"].isin(new.by_code.index)
    work = old.activities[~is_loe & is_in_new]
    starts = _passed_late_dates(work, new, START)
    finishes = _passed_late_dates(work, new, FINISH)
    return pd.concat([starts, finishes]).sort_values(["late_date", "task_code"], kind="stable", ignore_index=True)


def _passed_late_dates(work: pd.DataFrame, new: Snapshot, end: End) -> pd.DataFrame:
    """Return the rows of ``past_late_dates`` for one ``end`` of the tasks ``work`` of the older update."""
    now = new.by_code.loc[work["task_code"]]
    is_open = ~work[end.done].astype(bool).to_numpy() & ~now[end.done].astype(bool).to_numpy()
    status_date = pd.NaT if new.data_date is None else new.data_date  # nothing has passed without one
    is_passed = is_open & (work[end.late_date] <= status_date).to_numpy()
    passed = work[is_passed & _has_end(work, end).astype(bool).to_numpy()]
    forecast = values_of(new.by_code[end.date], passed["task_code"])
    rows = passed[["task_code", "task_name"]]
    return rows.assign(due=end.name, late_date=passed[end.late_date], forecast_now=forecast)


def _has_end(tasks: pd.DataFrame, end: End) -> pd.Series:
    """Tell which tasks have that end: a start milestone has only a start, a finish milestone only a finish."""
    if end == FINISH:
        return ~tasks["is_start_milestone"].astype(bool)
    is_finish_milestone = tasks["is_milestone"] & ~tasks["is_start_milestone"]
    return ~is_finish_milestone.astype(bool)
