"""The two cumulative curves in hours: what the plan asked for by each day, and what is left to do when.

The PV curve of a task of 80 h over two weeks of 8 h days reads 40 h at the Saturday between them and
80 h after the second. The forecast curve starts at the actual hours (32 h) at the status date and ends
at the EAC (88 h) once the last open task has finished.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ....xer import Snapshot
from ....xer.model import remaining_starts
from ...schedule.baseline import Baseline
from .spread import WorkSpread


def pv_curve(baseline: Baseline, snapshot: Snapshot | None = None) -> pd.DataFrame:
    """Return the cumulative planned labour hours of the baseline, instant by instant.

    Instants: every midnight from the first EV start's day to the day after the last EV finish, and
    ``snapshot``'s data date. ``pv_cum_hr`` is the PV at ``date``, ``pv_hr`` the hours since the row before.
    With ``snapshot``: the baseline tasks the update holds, as ``ev_point``, ``pv_pct`` over their BAC.
    Without: the plan itself, every baseline task, over ``baseline.bac_hours``.
    """
    planned, bac = _planned_tasks(baseline, snapshot)
    if planned.empty:
        return pd.DataFrame(columns=["date", "pv_hr", "pv_cum_hr", "pv_pct"])
    instants = _curve_instants(planned, snapshot)
    spread = WorkSpread.build(baseline.snapshot, planned, "ev_labor_hr", "ev_start", "ev_finish", "bl_clndr_id")
    curve = pd.DataFrame({"date": instants, "pv_cum_hr": spread.at(instants)})
    curve["pv_hr"] = curve["pv_cum_hr"].diff().fillna(curve["pv_cum_hr"])
    curve["pv_pct"] = 100 * curve["pv_cum_hr"] / bac if bac else np.nan
    return curve[["date", "pv_hr", "pv_cum_hr", "pv_pct"]]


def _planned_tasks(baseline: Baseline, snapshot: Snapshot | None) -> tuple[pd.DataFrame, float]:
    """Return the baseline tasks that earn PV, and the BAC the curve's percentages are over.

    The BAC also holds the hours of tasks without both EV dates, which never earn PV.
    """
    frame = baseline.frame
    bac = baseline.bac_hours
    if snapshot is not None:
        frame = frame[frame.index.isin(snapshot.by_code.index)]
        bac = float(frame["ev_labor_hr"].sum())
    has_pv = (frame["ev_labor_hr"] != 0) & frame["ev_start"].notna() & frame["ev_finish"].notna()
    return frame[has_pv], bac


def _curve_instants(planned: pd.DataFrame, snapshot: Snapshot | None) -> pd.DatetimeIndex:
    """Return the instants the PV curve is read at: the midnights of the plan and the update's data date."""
    dates = pd.concat([planned["ev_start"], planned["ev_finish"]])  # a finish before its start: WorkSpread
    first_midnight = dates.min().normalize()
    last_midnight = dates.max().normalize() + pd.Timedelta(days=1)
    instants = pd.date_range(first_midnight, last_midnight, freq="D")
    if snapshot is not None and snapshot.data_date is not None:
        instants = instants.union([snapshot.data_date])
    return instants


def forecast_curve(snapshot: Snapshot) -> pd.DataFrame:
    """Return the cumulative hours at the data date (AC), then at every midnight to the day after the last finish.

    AC plus the remaining hours of open work spread over working time from each task's remaining start
    (``remaining_starts``, not before the data date) to its finish. As in ``pv_curve``, a row holds the
    value at its instant.
    """
    activities = snapshot.activities
    data_date = snapshot.data_date
    actual_hr = float(activities["labor_actual_hr"].sum())
    if data_date is None:
        return pd.DataFrame({"date": [], "fc_cum_hr": []})
    with_remaining = _remaining_work(activities, data_date)
    if with_remaining.empty:
        return pd.DataFrame({"date": [data_date], "fc_cum_hr": [actual_hr]})
    day = pd.Timedelta(days=1)
    midnights = pd.date_range(data_date.normalize() + day, with_remaining["fc_finish"].max().normalize() + day)
    instants = midnights.union([data_date])
    spread = WorkSpread.build(snapshot, with_remaining, "labor_remaining_hr", "fc_start", "fc_finish", "clndr_id")
    return pd.DataFrame({"date": instants, "fc_cum_hr": actual_hr + spread.at(instants)})


def _remaining_work(activities: pd.DataFrame, data_date: pd.Timestamp) -> pd.DataFrame:
    """Return the open tasks with hours left, dated ``fc_start`` to ``fc_finish``.

    Remaining work cannot happen before the data date, nor finish before it starts.
    """
    open_work = activities[~activities["is_complete"]].copy()
    starts = remaining_starts(open_work)
    open_work["fc_start"] = starts.where(starts > data_date, data_date)
    ends_after_start = open_work["finish"] > open_work["fc_start"]
    open_work["fc_finish"] = open_work["finish"].where(ends_after_start, open_work["fc_start"])
    return open_work[(open_work["labor_remaining_hr"] > 0) & open_work["fc_finish"].notna()]
