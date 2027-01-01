"""Earned Schedule min and max: where the most delayed and the most advanced paths stand on the baseline.

Ballesteros-Pérez, Sanz-Ablanedo, Mora-Melià, González-Cruz, Fuentes-Bargues and Pellicer, "Earned
Schedule min-max: Two new EVM metrics for monitoring and controlling projects", Automation in
Construction 103 (2019) 279-290. ES_i = SD_i + PC_i x d_i (3); ESmin = MIN(ES_i + s_i) over PC_i in [0, 1)
(4); ESmax = MAX(ES_i) over PC_i in (0, 1] (5); EAC(t) = AT + PD - ESmin (1) and AT + PD - ESmax (2).

The article counts in working days of one calendar, on a baseline made before the work starts. What it
does not settle (calendars, % complete, level of effort, milestones, P6's float) is in ADR-0041.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from ...xer import Snapshot
from ...xer.calendar import TimeAxis, WorkCalendar, hours_to_days
from ..schedule.baseline import Baseline
from .evm import BEFORE_THE_PLAN, NO_STATUS_DATE, PLANNED_DATES_BASELINE, date_after

COLUMNS = [
    "bl_start",
    "bl_duration_d",
    "pct_complete",
    "earned_date",
    "es_wd",
    "bl_total_float_d",
    "late_earned_date",
    "late_es_wd",
]

NOTHING_MEASURED = "no activity of the update holds a baseline start and a baseline duration"


def _no_activities() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUMNS, index=pd.Index([], name="task_code"))


@dataclass(frozen=True)
class EarnedScheduleMinMax:
    """Hold ESmin, ESmax and the finishes they forecast, in working days of the project calendar.

    ``activities``: one row per measured activity (``COLUMNS``), the lowest late position first.
    ``es_min_task_code`` / ``es_max_task_code``: the activity that sets each. ESmin is None once no
    measured activity is below 100 % with a baseline float, ESmax while none is above 0 %; a finish is
    None once its path has reached the plan finish. ``started_in_baseline``: measured activities the
    baseline's file had already started, whose float is not the article's slack. ``note`` says why
    nothing is computed.
    """

    activities: pd.DataFrame = field(default_factory=_no_activities)
    plan_start: pd.Timestamp | None = None
    plan_finish: pd.Timestamp | None = None
    planned_duration_wd: float | None = None
    actual_time_wd: float | None = None
    es_min_wd: float | None = None
    es_max_wd: float | None = None
    es_min_task_code: str = ""
    es_max_task_code: str = ""
    finish_at_es_min: pd.Timestamp | None = None
    finish_at_es_max: pd.Timestamp | None = None
    started_in_baseline: int = 0
    note: str = ""


def _moved(axis: TimeAxis, date: pd.Timestamp, minutes: float, is_start: bool = False) -> pd.Timestamp:
    """Return ``date`` moved by ``minutes`` of working time, rounded to the minute; no move is ``date``.

    On a boundary the instant is the end of the earlier period, the start of the later one for a start.
    NaT past the range a calendar can hold.
    """
    whole_minutes = round(minutes)
    if not whole_minutes:
        return date
    try:
        return axis.add(date, whole_minutes, finish=not is_start)
    except ValueError:
        return pd.NaT


def _measured_baseline_rows(snapshot: Snapshot, baseline: Baseline, include_level_of_effort: bool) -> pd.DataFrame:
    """Return the baseline rows of the activities the update holds, with a baseline start and duration.

    Level of effort, in the update or in the baseline's file, is left out unless asked.
    """
    rows = baseline.frame
    is_measured = rows.index.isin(snapshot.by_code.index) & rows["bl_start"].notna() & rows["bl_duration_hr"].notna()
    if not include_level_of_effort:
        for activities in (snapshot.by_code, baseline.snapshot.by_code):
            is_measured &= ~rows.index.isin(activities.index[activities["is_loe"].astype(bool)])
    return rows[is_measured]


def _placed(snapshot: Snapshot, baseline: Baseline, rows: pd.DataFrame) -> pd.DataFrame:
    """Return, per measured activity, its earned date and its late earned date on its baseline calendar.

    A complete activity counts as 100 %, whatever percentage its type shows.
    """
    current = snapshot.by_code.reindex(rows.index)
    pct_complete = current["pct_complete"].mask(current["is_complete"].astype(bool), 100.0)
    float_hr = baseline.snapshot.by_code["total_float_hr_cnt"].reindex(rows.index)
    calendar_ids = rows["bl_clndr_id"].fillna("")
    calendars = {calendar_id: baseline.snapshot.calendar(calendar_id) for calendar_id in calendar_ids.unique()}
    axes = {calendar_id: calendar.axis() for calendar_id, calendar in calendars.items()}
    earned_dates, late_dates = [], []
    for start, duration_hr, calendar_id, percent, activity_float_hr in zip(
        rows["bl_start"], rows["bl_duration_hr"], calendar_ids, pct_complete, float_hr, strict=True
    ):
        axis = axes[calendar_id]
        earned_date = _moved(axis, start, percent / 100 * duration_hr * 60)
        has_late_date = pd.notna(activity_float_hr) and pd.notna(earned_date)
        earned_dates.append(earned_date)
        late_dates.append(_moved(axis, earned_date, activity_float_hr * 60, percent == 0) if has_late_date else pd.NaT)
    hours_per_day = calendar_ids.map(
        {calendar_id: calendar.hours_per_day for calendar_id, calendar in calendars.items()}
    )
    return pd.DataFrame(
        {
            "bl_start": rows["bl_start"],
            "bl_duration_d": hours_to_days(rows["bl_duration_hr"], hours_per_day),
            "pct_complete": pct_complete,
            "earned_date": pd.Series(earned_dates, index=rows.index, dtype="datetime64[ns]"),
            "bl_total_float_d": hours_to_days(float_hr, hours_per_day),
            "late_earned_date": pd.Series(late_dates, index=rows.index, dtype="datetime64[ns]"),
        }
    )


def earned_schedule_min_max(
    snapshot: Snapshot, baseline: Baseline, include_level_of_effort: bool = False
) -> EarnedScheduleMinMax:
    """Return ESmin, ESmax, their forecast finishes and the activities behind them.

    ESmin: the lowest ES_i + s_i of the activities below 100 %; ESmax: the highest ES_i of those above
    0 %; a tie goes to the first Activity ID in text order. Each finish is the status date moved by
    PD - ES working days of the project calendar (AT + PD - ES from the plan start), None when nothing
    of the plan is left (ES at or past PD). Measured: the baseline activities the update holds, with a
    baseline start and duration, milestones included.
    """
    if snapshot.data_date is None:
        return EarnedScheduleMinMax(note=NO_STATUS_DATE)
    if baseline.is_planned:
        return EarnedScheduleMinMax(note=PLANNED_DATES_BASELINE)
    rows = _measured_baseline_rows(snapshot, baseline, include_level_of_effort)
    if rows.empty:
        return EarnedScheduleMinMax(note=NOTHING_MEASURED)
    plan_start = rows["bl_start"].min()
    plan_finish = pd.concat([rows["bl_start"], rows["bl_finish"]]).max()
    if snapshot.data_date < plan_start:
        return EarnedScheduleMinMax(note=BEFORE_THE_PLAN)
    clock = _PlanClock(snapshot.calendar(), plan_start)
    activities = _placed(snapshot, baseline, rows)
    activities["es_wd"] = clock.working_days_to(activities["earned_date"])
    activities["late_es_wd"] = clock.working_days_to(activities["late_earned_date"])
    activities = activities[COLUMNS].sort_index().sort_values("late_es_wd", kind="stable", na_position="last")
    planned_duration_wd = clock.working_days(plan_finish)

    def finish_at(es_wd: float) -> pd.Timestamp | None:
        return clock.moved(snapshot.data_date, planned_duration_wd - es_wd)

    return EarnedScheduleMinMax(
        activities=activities,
        plan_start=plan_start,
        plan_finish=plan_finish,
        planned_duration_wd=planned_duration_wd,
        actual_time_wd=clock.working_days(snapshot.data_date),
        started_in_baseline=int(baseline.snapshot.by_code["act_start_date"].reindex(rows.index).notna().sum()),
        **_most_delayed(activities, finish_at),
        **_most_advanced(activities, finish_at),
    )


@dataclass(frozen=True)
class _PlanClock:
    """Count working days of the project calendar from the start of the plan."""

    calendar: WorkCalendar
    plan_start: pd.Timestamp

    def working_days_to(self, dates: pd.Series) -> pd.Series:
        """Return the working days from the plan start to each date, blank without one."""
        axis = self.calendar.axis()
        minutes = pd.Series(axis.work_many(dates) - axis.work(self.plan_start), index=dates.index, dtype=float)
        return hours_to_days(minutes / 60, self.calendar.hours_per_day).where(dates.notna())

    def working_days(self, date: pd.Timestamp) -> float:
        """Return the working days from the plan start to ``date``."""
        axis = self.calendar.axis()
        return float(hours_to_days((axis.work(date) - axis.work(self.plan_start)) / 60, self.calendar.hours_per_day))

    def moved(self, date: pd.Timestamp, days_left: float) -> pd.Timestamp | None:
        """Return ``date`` moved by ``days_left`` working days; None when nothing is left."""
        if days_left <= 0:
            return None
        return date_after(self.calendar, date, days_left * self.calendar.hours_per_day * 60)


def _most_delayed(activities: pd.DataFrame, finish_at: Callable[[float], pd.Timestamp | None]) -> dict:
    """Return ESmin, its activity and its finish: the lowest late position below 100 %; nothing without one."""
    unfinished = activities[(activities["pct_complete"] < 100) & activities["late_es_wd"].notna()]
    if unfinished.empty:
        return {}
    es_min_wd = float(unfinished["late_es_wd"].iloc[0])
    return {
        "es_min_wd": es_min_wd,
        "es_min_task_code": unfinished.index[0],
        "finish_at_es_min": finish_at(es_min_wd),
    }


def _most_advanced(activities: pd.DataFrame, finish_at: Callable[[float], pd.Timestamp | None]) -> dict:
    """Return ESmax, its activity and its finish: the highest position above 0 %; nothing without one."""
    started = activities[(activities["pct_complete"] > 0) & activities["es_wd"].notna()].sort_index()
    if started.empty:
        return {}
    es_max_wd = float(started["es_wd"].max())
    return {
        "es_max_wd": es_max_wd,
        "es_max_task_code": started["es_wd"].idxmax(),
        "finish_at_es_max": finish_at(es_max_wd),
    }
