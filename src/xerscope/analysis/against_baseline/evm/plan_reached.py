"""Earned Schedule: the instant of the plan at which its PV equals the EV, and so how far behind in time.

Lipke, "Schedule is Different", The Measurable News, 2003. ES is that instant, AT the time elapsed to
the status date, PD the length of the plan, all counted from the plan start in plan time: the time when
at least one baseline calendar of the tasks measured works (a weekend worked by one crew counts, a
shutdown of every one does not). A plan of 80 h over 10 days with EV = 24 h on day 5: the plan had 24 h
after day 3, so ES = 3, AT = 5, SV(t) = -2 days and SPI(t) = 0.60.

Read in this order: ``earned_schedule`` computes; ``EarnedSchedule`` holds ES, AT, PD and what follows
from them; ``schedule_gap_by_status`` and ``copied_lag`` say which tasks make the gap.
docs/formulas.md, "3. Earned value".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import pandas as pd

from ....xer import Snapshot
from ....xer.calendar import TimeAxis, WorkCalendar, union_of
from ...schedule.baseline import Baseline
from .activity_values import earned
from .spread import WorkSpread

MINUTE_NS = 60_000_000_000

# why an Earned Schedule figure is not computed (``EarnedSchedule.note``, ``EarnedScheduleMinMax.note``)
NO_STATUS_DATE = "no status date"
PLANNED_DATES_BASELINE = "baseline = the planned dates of the update: a late start does not show in them"
BEFORE_THE_PLAN = "status date before the plan starts"


@dataclass(frozen=True)
class EarnedSchedule:
    """ES, AT and PD of one update in minutes of plan time, and the hours they rest on.

    The plan runs from the first EV date to the last. AT runs to ``at_date``: the status date, or once
    every hour is earned the last actual finish. A plan day is the project calendar's hours per day.
    ``note`` says why no ES is computed (``es_min`` is then None).
    """

    plan_start: pd.Timestamp | None
    plan_finish: pd.Timestamp | None
    pd_min: int | None
    at_min: int | None
    es_min: int | None
    bac_hr: float
    pv_hr: float
    ev_hr: float
    ev_left_out_hr: float  # earned on baseline activities without both EV dates: no PV curve holds them
    hours_per_day: float  # of the project calendar: the length of a plan day
    note: str = ""
    status_date: pd.Timestamp | None = None
    at_date: pd.Timestamp | None = None  # the instant AT is read at
    es_date: pd.Timestamp | None = None  # the instant of the plan reached: the ES as a date
    plan_time: WorkCalendar | None = None  # when at least one calendar of the tasks measured works
    measured_finish: pd.Timestamp | None = None  # latest Finish, in the update, of the tasks measured

    def plan_days(self, minutes: int | None) -> float | None:
        """Return ``minutes`` of plan time in plan days."""
        return None if minutes is None else minutes / 60 / self.hours_per_day

    @property
    def sv_min(self) -> int | None:
        """SV(t) = ES - AT: negative = behind the plan."""
        return None if self.es_min is None or self.at_min is None else self.es_min - self.at_min

    @property
    def spi_t(self) -> float | None:
        """SPI(t) = ES / AT. None while AT is not above zero: work finished before its plan starts."""
        if self.es_min is None or self.at_min is None or self.at_min <= 0:
            return None
        return self.es_min / self.at_min

    @property
    def gap_calendar_d(self) -> float | None:
        """Date reached - status date in calendar days, weekends included: negative = behind the plan.

        None without an ES, and once every hour is earned (ES = PD): the gap of finished work is its
        finish against the plan's, which the status date does not give.
        """
        if self.es_date is None or self.status_date is None or self.es_min == self.pd_min:
            return None
        return (self.es_date - self.status_date) / pd.Timedelta(days=1)

    @property
    def tspi(self) -> float | None:
        """To Complete Schedule Performance Index for the planned finish, (PD - ES) / (PD - AT).

        The pace needed from now on to end on the plan's last date: Lipke's TSPI, the total duration
        wanted taken as PD. None without an ES, once every hour is earned (ES = PD) or once the planned
        finish is passed (AT >= PD).
        """
        if self.es_min is None or self.at_min is None or self.pd_min is None:
            return None
        if self.es_min >= self.pd_min or self.at_min >= self.pd_min:
            return None
        return (self.pd_min - self.es_min) / (self.pd_min - self.at_min)

    def finish_at(self, pace: float | None) -> pd.Timestamp | None:
        """Return the date the plan ends when what is left of it (PD - ES) is done at ``pace``.

        ``pace`` is plan time gained per plan time elapsed, from the status date on: Lipke's performance
        factor PF(t) in IEAC(t) = AT + (PD - ES) / PF(t). None without an ES, once every hour is earned,
        without a pace above zero, or past the calendar's range.
        """
        if self.es_min is None or self.pd_min is None or self.plan_time is None or self.es_min == self.pd_min:
            return None
        if pace is None or not pace > 0:
            return None
        return date_after(self.plan_time, self.status_date, (self.pd_min - self.es_min) / pace)

    def as_row(self) -> dict:
        """Return the figures as one row of a table, the durations in plan days."""
        return {
            "plan_start": self.plan_start,
            "plan_finish": self.plan_finish,
            "bac_hr": self.bac_hr,
            "pv_hr": self.pv_hr,
            "ev_hr": self.ev_hr,
            "ev_left_out_hr": self.ev_left_out_hr,
            "pd_plan_d": self.plan_days(self.pd_min),
            "at_plan_d": self.plan_days(self.at_min),
            "es_plan_d": self.plan_days(self.es_min),
            "sv_t_plan_d": self.plan_days(self.sv_min),
            "spi_t": self.spi_t,
            "note": self.note,
        }


def date_after(calendar: WorkCalendar, date: pd.Timestamp, minutes: float) -> pd.Timestamp | None:
    """Return ``date`` moved by ``minutes`` of working time of ``calendar``; None beyond what it can hold."""
    try:
        return calendar.axis().add(date, minutes)
    except ValueError:
        return None


def earned_schedule(
    snapshot: Snapshot, baseline: Baseline, earned_values: pd.DataFrame | None = None
) -> EarnedSchedule:
    """Return ES, AT and PD of ``snapshot`` against ``baseline``.

    The tasks measured are those of ``ev_point`` with hours and both EV dates: the PV read at the status
    date is ``ev_point``'s. ``earned_values``: ``earned`` of the same pair when already computed.
    """
    values = earned(snapshot, baseline) if earned_values is None else earned_values
    measured = _measured_tasks(values)
    result = _hours_of_the_plan(snapshot, values, measured)
    data_date = snapshot.data_date
    if data_date is None:
        return replace(result, note=NO_STATUS_DATE)
    reason = _why_no_plan(baseline, measured)
    if reason:
        return replace(result, note=reason)
    frame = baseline.frame.loc[measured.index]
    plan = _plan_axis(baseline.snapshot, measured, frame, result.hours_per_day)
    result = _with_durations(result, plan, data_date)
    if data_date < plan.start:
        return replace(result, note=BEFORE_THE_PLAN)
    spread = WorkSpread.build(baseline.snapshot, frame, "ev_labor_hr", "ev_start", "ev_finish", "bl_clndr_id")
    result = _with_plan_reached(result, plan, spread, data_date)
    return _at_completion(result, plan, snapshot.by_code.loc[measured.index, "act_end_date"], data_date)


def _tasks_with_hours(values: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of ``earned`` that the update holds and that have baseline hours."""
    return values[values["in_snapshot"] & (values["bl_labor_hr"] != 0)]


def _has_both_ev_dates(tasks: pd.DataFrame) -> pd.Series:
    """Tell, task by task, whether it has both its EV start and its EV finish."""
    return tasks["bl_start"].notna() & tasks["bl_finish"].notna()


def _measured_tasks(values: pd.DataFrame) -> pd.DataFrame:
    """Return the tasks the Earned Schedule measures: the PV curve can only hold those with both EV dates."""
    with_hours = _tasks_with_hours(values)
    return with_hours[_has_both_ev_dates(with_hours)]


def _hours_of_the_plan(snapshot: Snapshot, values: pd.DataFrame, measured: pd.DataFrame) -> EarnedSchedule:
    """Return the schedule with its hours and dates of the update, ES, AT and PD still unknown."""
    with_hours = _tasks_with_hours(values)
    undated = with_hours[~_has_both_ev_dates(with_hours)]
    return EarnedSchedule(
        plan_start=None,
        plan_finish=None,
        pd_min=None,
        at_min=None,
        es_min=None,
        bac_hr=float(measured["bl_labor_hr"].sum()),
        pv_hr=float(measured["pv_hr"].sum()),
        ev_hr=float(measured["ev_hr"].sum()),
        ev_left_out_hr=float(undated["ev_hr"].sum()),
        hours_per_day=snapshot.calendar().hours_per_day,
        status_date=snapshot.data_date,
        measured_finish=snapshot.by_code.loc[measured.index, "finish"].max(),
    )


def _why_no_plan(baseline: Baseline, measured: pd.DataFrame) -> str:
    """Return why the plan cannot be measured, or "" when it can."""
    if baseline.is_planned:
        return PLANNED_DATES_BASELINE
    if measured.empty:
        return "no baseline activity of the update with hours and both EV dates"
    return ""


@dataclass(frozen=True)
class _PlanAxis:
    """The plan from its first EV date to its last, and the time it is counted in."""

    plan_time: WorkCalendar
    axis: TimeAxis
    start: pd.Timestamp
    finish: pd.Timestamp

    def minutes_to(self, date: pd.Timestamp) -> int:
        """Return the plan time from the plan start to ``date``."""
        return self.axis.work(date) - self.axis.work(self.start)


def _plan_axis(
    baseline_snapshot: Snapshot, measured: pd.DataFrame, frame: pd.DataFrame, hours_per_day: float
) -> _PlanAxis:
    """Return the plan of the measured tasks; ``frame``: their baseline rows, for their calendars."""
    dates = pd.concat([measured["bl_start"], measured["bl_finish"]])  # a finish before its start: WorkSpread
    plan_time = _plan_time(baseline_snapshot, frame, hours_per_day)
    return _PlanAxis(plan_time, plan_time.axis(), dates.min(), dates.max())


def _plan_time(baseline_snapshot: Snapshot, frame: pd.DataFrame, hours_per_day: float) -> WorkCalendar:
    """Return the working time of at least one of the calendars the rows of ``frame`` are spread on.

    As ``WorkSpread`` reads them: a blank id is the baseline's project calendar.
    """
    calendar_ids = frame["bl_clndr_id"].fillna("").unique()
    return union_of([baseline_snapshot.calendar(calendar_id) for calendar_id in calendar_ids], hours_per_day)


def _with_durations(result: EarnedSchedule, plan: _PlanAxis, data_date: pd.Timestamp) -> EarnedSchedule:
    """Return ``result`` with the plan's dates, its duration PD and the time elapsed AT."""
    return replace(
        result,
        plan_start=plan.start,
        plan_finish=plan.finish,
        pd_min=plan.minutes_to(plan.finish),
        at_min=plan.minutes_to(data_date),
        at_date=data_date,
        plan_time=plan.plan_time,
    )


def _with_plan_reached(
    result: EarnedSchedule, plan: _PlanAxis, spread: WorkSpread, data_date: pd.Timestamp
) -> EarnedSchedule:
    """Return ``result`` with ES: the instant of the plan whose PV is the EV.

    Where the plan asks for no hours over a stretch ("down time"), every instant of it has that PV and the
    status date is taken when it lies in the stretch, so no lead or lag is counted while the plan asked
    for nothing. Once all the hours are earned, ES = PD: the PV reaches the BAC at the plan finish only.
    """
    first_minute = plan.start.value // MINUTE_NS
    last_minute = plan.finish.value // MINUTE_NS
    reached, last_held = _instants_at_the_pv(spread, result.ev_hr, first_minute, last_minute)
    es_date = min(max(data_date, reached), last_held)
    at_min = plan.minutes_to(data_date)
    es_min = min(max(at_min, plan.minutes_to(reached)), plan.minutes_to(last_held))
    return replace(result, es_min=es_min, es_date=es_date)


def _instants_at_the_pv(
    spread: WorkSpread, ev_hr: float, first_minute: int, last_minute: int
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return the first and last instants, to the minute, at which the planned value is ``ev_hr``.

    Lipke's ES = C + (EV - PV_C) / (PV_C+1 - PV_C) per period: here the PV curve itself is searched, the
    same value wherever the PV is linear within a period. The two instants are a minute apart at most
    where the PV rises through ``ev_hr``, and further apart over a stretch without planned hours.
    """
    tolerance = 1e-9 * max(ev_hr, 1.0)

    def pv(minute: int) -> float:
        return float(spread.at([pd.Timestamp(minute * MINUTE_NS)])[0])

    def has_reached_the_ev(minute: int) -> bool:
        return pv(minute) >= ev_hr - tolerance

    def has_passed_the_ev(minute: int) -> bool:
        return pv(minute) > ev_hr + tolerance

    reached = _first_minute(has_reached_the_ev, first_minute, last_minute)
    passed = _first_minute(has_passed_the_ev, first_minute, last_minute + 1)
    earlier, later = sorted(pd.Timestamp(minute * MINUTE_NS) for minute in (reached, passed - 1))
    return earlier, later


def _first_minute(holds: Callable[[int], bool], low: int, high: int) -> int:
    """Return the first minute of [low, high] at which ``holds``; it holds at ``high`` and stays true after."""
    while low < high:
        middle = (low + high) // 2
        if holds(middle):
            high = middle
        else:
            low = middle + 1
    return low


def _at_completion(
    result: EarnedSchedule, plan: _PlanAxis, finishes: pd.Series, data_date: pd.Timestamp
) -> EarnedSchedule:
    """Return ``result``, with AT read at an actual finish once every hour is earned (ES = PD).

    Lipke gives AT = the actual duration at completion; which finish ends it is xerscope's reading: the
    last of ``finishes``, the actual finishes of the tasks with baseline hours, never after the status date,
    and the status date while one of them has none. A zero-hour finish milestone is not one of those tasks.
    """
    if result.es_min != result.pd_min or finishes.isna().any():
        return result
    at_date = min(finishes.max(), data_date)
    return replace(result, at_date=at_date, at_min=plan.minutes_to(at_date))


def schedule_gap_by_status(snapshot: Snapshot, baseline: Baseline) -> pd.DataFrame:
    """Return EV - PV of the tasks the Earned Schedule measures, by their status in ``snapshot``.

    Per status: count, BL hours, PV, EV, hours ahead (the positive gaps summed) and behind (the negative
    ones). ``planned_finish_passed``: tasks whose EV finish is before the status date (their PV is whole).
    ``started_on_planned_start``: tasks started on the day of their EV start. P6 no longer moves the
    planned dates of a started task, so a baseline copied from a project under way carries the lead or
    lag of its started tasks, which the started statuses and these two counts size.
    """
    measured = _measured_tasks(earned(snapshot, baseline))
    activities = snapshot.by_code.loc[measured.index]
    gap_hr = measured["ev_hr"] - measured["pv_hr"]
    started_day = activities["act_start_date"].dt.normalize()
    planned_start_day = measured["bl_start"].dt.normalize()
    is_past_planned_finish = measured["bl_finish"] < pd.Timestamp(snapshot.data_date)
    per_activity = pd.DataFrame(
        {
            "status": activities["status"],
            "tasks": 1,
            "bl_labor_hr": measured["bl_labor_hr"],
            "pv_hr": measured["pv_hr"],
            "ev_hr": measured["ev_hr"],
            "ahead_hr": gap_hr.clip(lower=0),
            "behind_hr": gap_hr.clip(upper=0),
            "planned_finish_passed": is_past_planned_finish.astype(int),
            "started_on_planned_start": (started_day == planned_start_day).astype(int),
        }
    )
    return per_activity.groupby("status").sum().reset_index()


def copied_lag(snapshot: Snapshot, baseline: Baseline) -> tuple[int, float]:
    """Return the count of tasks, and their hours behind (PV - EV), whose lag the baseline was copied with.

    Such a task is in progress, the baseline's own project had already started it, and its EV finish is
    before the baseline's status date: a baseline copied from a project under way asks for these hours
    before its own status date, and the ES, the time gap, the TSPI and the forecasts of the update carry
    that lag from the copy on. A task late against a baseline made before it started is not counted.
    """
    measured = _measured_tasks(earned(snapshot, baseline))
    copy_date = baseline.snapshot.data_date
    if copy_date is None or measured.empty:
        return 0, 0.0
    is_in_progress = snapshot.by_code.loc[measured.index, "status"] == "In progress"
    was_started_at_copy = baseline.snapshot.by_code.reindex(measured.index)["act_start_date"].notna()
    was_due_at_copy = measured["bl_finish"] < pd.Timestamp(copy_date)
    lagging = measured[is_in_progress & was_started_at_copy & was_due_at_copy]
    return len(lagging), float((lagging["pv_hr"] - lagging["ev_hr"]).sum())
