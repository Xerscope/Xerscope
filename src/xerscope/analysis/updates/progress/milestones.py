"""Milestone trend analysis (MTA): the forecast date of each milestone in every update, and how it moved.

Plotted against the update date, a flat line is a stable forecast, a rising one a slipping milestone.

Example: a milestone forecast on Friday 30 January in the first update and on Friday 6 February in the latest has
slipped 5 working days on a 5-day calendar: ``slip_wd`` reads -5 (later is negative). A start milestone is followed
on its start, any other on its finish.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.baseline import Baseline

# --- which milestones -------------------------------------------------------------------------------------


def milestone_codes(store: SnapshotStore, open_only: bool = False) -> list[str]:
    """Return the milestones present in any update, ordered by their latest forecast.

    ``open_only`` keeps those in the latest update and not complete there (a deleted milestone is not open).
    """
    history = store.history
    rows = history[history["is_milestone"]].sort_values("snapshot_idx")
    milestones = rows.groupby("task_code").last()
    if open_only:
        in_latest = milestones.index.isin(store.latest.by_code.index)
        milestones = milestones[in_latest & ~milestones["is_complete"].astype(bool)]
    return milestones.sort_values("finish").index.tolist()


def codes_to_follow(tasks: pd.DataFrame, at_most: int) -> list[str]:
    """Return the Task IDs of ``tasks`` whose trend is worth a line: the milestones first, then the latest finishes."""
    rows = tasks.sort_values(["is_milestone", "finish"], ascending=[False, False], kind="stable")
    return rows["task_code"].head(at_most).tolist()


# --- the trend ----------------------------------------------------------------------------------------


def milestone_trend(store: SnapshotStore, codes: list[str] | None = None) -> pd.DataFrame:
    """Return the forecast of each of ``codes`` (all milestones by default) in every update that holds it."""
    history = store.history
    codes = milestone_codes(store) if codes is None else codes
    milestones = history[history["task_code"].isin(codes)].copy()
    # a start milestone's date is its start; anything else is tracked on its finish
    milestones["forecast"] = np.where(milestones["is_start_milestone"], milestones["start"], milestones["finish"])
    milestones["forecast"] = pd.to_datetime(milestones["forecast"])
    columns = ["snapshot_idx", "data_date", "task_code", "task_name", "forecast", "is_complete", "is_milestone"]
    return milestones[columns].sort_values(["task_code", "snapshot_idx"]).reset_index(drop=True)


def plotted_trend(trend: pd.DataFrame) -> pd.DataFrame:
    """Return the chart rows of ``trend``: an update hides a milestone complete before its data date.

    Such a point only repeats the actual date below the diagonal: its forecast is blanked (NaT), the row kept, so
    the line breaks there instead of joining across the update. Every other update keeps the milestone: open,
    reopened, or complete on a date not before the data date (P6 would flag that actual as invalid; shown so it
    can be seen). Slippage (``milestone_slips``) still reads the full trend.
    """
    is_repeat_of_actual = trend["is_complete"].astype(bool) & (trend["forecast"] < trend["data_date"])
    return trend.assign(forecast=trend["forecast"].mask(is_repeat_of_actual))


# --- the slips ----------------------------------------------------------------------------------------


def milestone_slips(trend: pd.DataFrame, store: SnapshotStore) -> pd.DataFrame:
    """Return each milestone's first and latest forecast, with its slip and its move in the last update.

    ``slip_wd`` = first forecast minus latest, in working days of its own calendar (latest update): a milestone
    that went later reads negative. ``last_week_wd``: the same from the update before. ``deleted``: not in the
    latest update (the changelog's Scope / deleted), which has no last move.
    """
    latest = store.latest
    slips = _first_and_latest_forecasts(trend)
    slips["deleted"] = ~slips.index.isin(latest.by_code.index)
    slips["slip_wd"] = _moves_wd(latest, slips.index, slips["first_forecast"], slips["latest_forecast"])
    previous = _previous_forecasts(trend).reindex(slips.index)
    slips["last_week_wd"] = _moves_wd(latest, slips.index, previous, slips["latest_forecast"])
    # a move measured from an older update is not the last update's
    missed = _has_missed_update_before(slips, trend, store)
    slips["last_week_wd"] = slips["last_week_wd"].mask(slips["deleted"] | missed)
    return slips.reset_index().sort_values("latest_forecast")


def _first_and_latest_forecasts(trend: pd.DataFrame) -> pd.DataFrame:
    """Return one row per milestone: its name, first and latest forecast, completion, number of updates."""
    by_milestone = trend.groupby("task_code")
    return pd.DataFrame(
        {
            "task_name": by_milestone["task_name"].last(),
            "first_forecast": by_milestone["forecast"].first(),
            # the latest update's own forecast, missing included: not an earlier one carried over
            "latest_forecast": by_milestone["forecast"].last(skipna=False),
            "complete": by_milestone["is_complete"].last(),
            "updates": by_milestone.size(),
        }
    )


def _previous_forecasts(trend: pd.DataFrame) -> pd.Series:
    """Return the forecast of each milestone one row of ``trend`` before its latest, the only one if alone."""
    last_two = trend.sort_values("snapshot_idx").groupby("task_code").tail(2)
    return last_two.groupby("task_code")["forecast"].first(skipna=False)


def _moves_wd(update: Snapshot, codes: pd.Index, earlier: pd.Series, later: pd.Series) -> list[float]:
    """Return the working days from each later date to its earlier one, on the calendar ``update`` gives the code."""
    calendar_ids = update.by_code["clndr_id"]
    moves = []
    for code, earlier_date, later_date in zip(codes, earlier, later, strict=True):
        working_days = update.activity_working_days(calendar_ids.get(code), earlier_date, later_date)
        # 0.0 - x, not -x: a milestone that did not move stays 0.0 and never reads -0.0
        moves.append(0.0 - round(working_days, 1))
    return moves


def _has_missed_update_before(slips: pd.DataFrame, trend: pd.DataFrame, store: SnapshotStore) -> pd.Series:
    """Tell which milestones of an earlier update are not in the update before the latest."""
    in_update_before = trend.loc[trend["snapshot_idx"] == len(store) - 2, "task_code"]
    return (slips["updates"] > 1) & ~slips.index.isin(in_update_before)


# --- against a baseline -------------------------------------------------------------------------------


def milestones_against_baseline(
    slips: pd.DataFrame, snapshot: Snapshot, baseline: Baseline | None, before: Baseline | None
) -> pd.DataFrame:
    """Return ``slips`` (``milestone_slips``) with each milestone's date in the baseline of ``snapshot``.

    ``bl_date`` and ``baseline_wd``: that date and the working days the latest forecast is from it, late
    negative. ``plan_before_wd``: the same against ``before``, the plan in force before (``evm.plan_before``):
    what a plan made again took out of the first is the difference of the two. Columns without a plan to read
    are not added; a milestone deleted since has no gap.
    """
    compared = slips.copy()
    if baseline is not None:
        in_force = _dates_and_gaps(slips, snapshot, baseline)
        compared["bl_date"], compared["baseline_wd"] = in_force["planned"], in_force["gap_wd"]
    if before is not None:
        compared["plan_before_wd"] = _dates_and_gaps(slips, snapshot, before)["gap_wd"]
    return compared


def _dates_and_gaps(slips: pd.DataFrame, snapshot: Snapshot, plan: Baseline) -> pd.DataFrame:
    """Return ``baseline_date_and_gap`` of each milestone of ``slips`` on ``plan``; blank for one deleted since."""
    milestones = zip(slips["task_code"], slips["latest_forecast"], strict=True)
    found = [_date_and_gap_if_held(snapshot, code, forecast, plan) for code, forecast in milestones]
    table = pd.DataFrame(found, columns=["planned", "gap_wd"], index=slips.index)
    return table.assign(planned=pd.to_datetime(table["planned"]), gap_wd=table["gap_wd"].astype(float))


def _date_and_gap_if_held(
    snapshot: Snapshot, task_code: str, forecast: pd.Timestamp, plan: Baseline
) -> tuple[pd.Timestamp | None, float | None]:
    """Return ``baseline_date_and_gap``, or a pair of None for a task ``snapshot`` no longer holds."""
    if task_code not in snapshot.by_code.index:
        return None, None
    return baseline_date_and_gap(snapshot, task_code, forecast, plan)


def baseline_date_and_gap(
    snapshot: Snapshot, task_code: str, forecast: pd.Timestamp, baseline: Baseline
) -> tuple[pd.Timestamp | None, float | None]:
    """Return the date ``baseline`` gives a milestone and the working days ``forecast`` is from it, late negative.

    On the milestone's own calendar in ``snapshot``; a start milestone is read on its start. None for a
    milestone the baseline does not hold or dates nowhere, and no gap without a forecast.
    """
    task = snapshot.by_code.loc[task_code]
    end = "start" if task["is_start_milestone"] else "finish"
    planned = baseline.frame[f"bl_{end}"].get(task_code)
    if pd.isna(planned):
        return None, None
    if pd.isna(forecast):
        return planned, None
    late_wd = snapshot.activity_working_days(task["clndr_id"], planned, forecast)
    return planned, round(0.0 - late_wd, 1)  # 0.0 - x: a milestone on its date never reads -0.0
