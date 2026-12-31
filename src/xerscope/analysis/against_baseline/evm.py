"""Earned value in labour hours, computed the way P6 computes its labour-unit EV fields.

- BAC = the baseline's labour units on the EV basis chosen (P6 Admin Preferences, Earned
  Value): budgeted units by default, at-completion units (actual + remaining) under
  "at completion".
- PV = BL labour units x Schedule % Complete. Oracle: Schedule % Complete is the share of
  the activity's baseline duration elapsed at the data date (0 before the baseline start,
  100 after the baseline finish), so PV grows linearly in *working time* of the
  activity's calendar between its baseline start and finish. Computed exactly with the
  calendar's TimeAxis, to the minute.
- EV = BL labour units x Performance % Complete. The technique is set per WBS element
  (PROJWBS.ev_compute_type): activity % complete (P6 default, per the activity's % complete
  type), 0/100, 50/50, or a custom % once started. "WBS milestones" and "resource curves"
  are not modelled: they fall back to activity % complete and are reported.
- Activities not in the baseline earn nothing (listed). BAC, PV and EV are summed over the
  activities of the update: P6 totals its earned value fields over the activities of the current
  project ("adding the values for each activity in the summary", P6 Professional 25, How data is
  summarized), so a baseline activity deleted since has no BAC, PV or EV there. It stays in
  ``earned()`` (``in_snapshot`` False) and its PV is reported apart (``EvPoint.pv_deleted_hr``).
- AC = actual labour units and ETC = remaining labour units of every activity in the
  update, baselined or not; EAC = AC + ETC.
- ETC technique: P6 sets it per WBS element too (PROJWBS.ev_etc_compute_type): remaining
  units, or a performance factor PF with ETC = PF x (BAC - EV) (Oracle Pro 25, Earned Value
  tab - WBS Details). xerscope always uses the remaining units; ``etc_settings`` reports
  the WBS that use a PF.
- SPI = EV / PV, SV = EV - PV; CPI = EV / AC as P6 gives it (all actual labour units);
  ``productivity`` = EV / AC measured on baselined work only (EV exists for nothing else),
  the hours spent outside the baseline being reported apart.

Cost (P6 Professional 26 help, glossary, "Budget At Completion", "Planned Value Cost",
"Earned Value Cost", "Schedule Performance Index"; version 26 read from the PDF G57535-02):

- BAC cost = BL total cost = Σ TASKRSRC.target_cost (labour, nonlabour, material) +
  Σ PROJCOST.target_cost of the baseline (``bl_cost``).
- PV cost = per resource assignment, BAC of the assignment x (data date - assignment start) /
  (assignment finish - assignment start), clipped to 0..1; the activity's PV cost is the sum.
  Expenses and activities without a resource: BAC x the same ratio on the activity's BL dates.
  The text writes a difference of dates: working time (the assignment's resource calendar,
  else the activity's) is assumed, unverified; ``PV_COST_WORKING_TIME = False`` switches to
  calendar time. Resource curves (``curv_id``) are not modelled and listed in
  ``EvPoint.not_modelled_cost``; manual future-period values are not read.
- EV cost = BAC cost x Performance % Complete (same technique as the hours).
- SPI (cost) = EV cost / PV cost, the P6 column "Schedule Performance Index"; the labour
  units index (``spi``) stays beside it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from itertools import pairwise

import numpy as np
import pandas as pd

from ...store import SnapshotStore
from ...xer import Snapshot
from ...xer.calendar import TimeAxis, WorkCalendar, union_of
from ...xer.model import remaining_starts
from ..quality.checks import AnalysisContext, CheckResult, run_metric
from ..quality.standards import Metric
from ..schedule.baseline import Baseline, held_by_both, is_same_plan, relinked, restricted
from ..schedule.ev_techniques import NOT_MODELLED_TECHNIQUES, ev_technique, performance_pct
from ..schedule.task_filters import CodeFilter

# Planned Value Cost spreads an assignment over the date difference of the P6 glossary: working
# time of the assignment's calendar (assumed, no P6 output settles it) or calendar time (False).
PV_COST_WORKING_TIME = True


# PROJWBS.ev_etc_compute_type values found in the reference files; any other value is shown as it is.
ETC_TECHNIQUES = {"EE_Rem_hr": "remaining units", "EE_PF_1": "PF = 1", "EE_PF_cpi": "PF = 1/CPI"}


def etc_technique(code: object) -> str:
    """PROJWBS.ev_etc_compute_type -> label; an unknown code is returned as it is, a blank one as "(blank)"."""
    text = str(code or "").strip()
    return ETC_TECHNIQUES.get(text, text or "(blank)")


def uses_pf(code: object) -> bool:
    """The WBS computes its ETC with a performance factor (Oracle: PF = 1, 1/CPI, 1/(CPI x SPI) or entered)."""
    return str(code or "").strip().startswith("EE_PF")


def etc_settings(snapshot: Snapshot) -> pd.DataFrame:
    """One row per WBS element of the project (the project node left out): EV and ETC techniques
    as stored (``ev_compute_type``, ``ev_etc_compute_type``, ``ev_etc_user_value``), their labels,
    and the number of activities on the element."""
    wbs = snapshot.wbs
    wbs = wbs[wbs["proj_node_flag"] != "Y"] if "proj_node_flag" in wbs else wbs
    activities = snapshot.activities["wbs_id"].value_counts()
    return pd.DataFrame(
        {
            "wbs_code": wbs["wbs_code"],
            "ev_compute_type": wbs["ev_compute_type"],
            "ev_technique": wbs["ev_compute_type"].map(ev_technique),
            "ev_etc_compute_type": wbs["ev_etc_compute_type"],
            "etc_technique": wbs["ev_etc_compute_type"].map(etc_technique),
            "ev_etc_user_value": wbs["ev_etc_user_value"],
            "activities": wbs["wbs_id"].map(activities).fillna(0).astype(int),
        }
    ).reset_index(drop=True)


def settings_using_pf(settings: pd.DataFrame) -> pd.DataFrame:
    """The rows of ``etc_settings`` whose WBS element computes its ETC with a performance factor."""
    return settings[settings["ev_etc_compute_type"].map(uses_pf)]


def etc_technique_counts(settings: pd.DataFrame) -> pd.DataFrame:
    """WBS elements and activities per ETC technique, from ``etc_settings``."""
    return (
        settings.groupby(["ev_etc_compute_type", "etc_technique"], as_index=False)
        .agg(wbs=("wbs_code", "size"), activities=("activities", "sum"))
        .sort_values(["wbs", "etc_technique"], ascending=[False, True])
        .reset_index(drop=True)
    )


def _ramp_sum(work_starts: np.ndarray, work_finishes: np.ndarray, hours: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Sum over rows of hours * clip((g - start) / (finish - start), 0, 1) at every grid value g.

    Piecewise linear: one slope change at each start and finish, so the sum is
    evaluated in O((rows + grid) log rows) instead of rows x grid.
    """
    if len(work_starts) == 0:
        return np.zeros(len(grid))
    durations = (work_finishes - work_starts).astype(float)
    breakpoints = np.concatenate([work_starts, work_finishes]).astype(float)
    slope_changes = np.concatenate([hours / durations, -hours / durations])
    order = np.argsort(breakpoints, kind="stable")
    sorted_breakpoints, slope = breakpoints[order], np.cumsum(slope_changes[order])  # slope just after each one
    values = np.concatenate([[0.0], np.cumsum(slope[:-1] * np.diff(sorted_breakpoints))])  # value at each one
    position = np.searchsorted(sorted_breakpoints, grid, side="right") - 1
    nearest = np.clip(position, 0, len(sorted_breakpoints) - 1)
    result = values[nearest] + slope[nearest] * (grid - sorted_breakpoints[nearest])
    return np.where(position < 0, 0.0, result)


@dataclass
class _Spread:
    """Hours spread linearly in working time between two dates, per calendar."""

    groups: list[tuple[TimeAxis, np.ndarray, np.ndarray, np.ndarray]] = field(default_factory=list)
    steps: list[tuple[np.ndarray, np.ndarray]] = field(default_factory=list)  # zero-duration rows

    @classmethod
    def build(
        cls, snapshot: Snapshot, frame: pd.DataFrame, hours: str, start: str, finish: str, calendar: str
    ) -> _Spread:
        rows = frame[(frame[hours] != 0) & frame[start].notna() & frame[finish].notna()]
        spread = cls()
        if rows.empty:
            return spread
        dates = pd.concat([rows[start], rows[finish]])
        first_day, last_day = dates.min().date(), dates.max().date()
        for calendar_id, group in rows.groupby(rows[calendar].fillna(""), sort=False):
            axis = TimeAxis(snapshot.calendar(calendar_id), first_day, last_day)
            work_starts, work_finishes = axis.work_many(group[start]), axis.work_many(group[finish])
            group_hours = group[hours].to_numpy(float)
            # as elapsed_share (Schedule %): a span of zero or negative working time (finish not after start)
            # is all at once at its finish
            instant = work_finishes <= work_starts
            if (~instant).any():
                spread.groups.append((axis, work_starts[~instant], work_finishes[~instant], group_hours[~instant]))
            if instant.any():
                spread.steps.append((group[finish].to_numpy("datetime64[ns]")[instant], group_hours[instant]))
        return spread

    def at(self, stamps) -> np.ndarray:
        stamps = pd.DatetimeIndex(pd.to_datetime(pd.Series(stamps).reset_index(drop=True))).as_unit("ns")
        total = np.zeros(len(stamps))
        for axis, work_starts, work_finishes, hours in self.groups:
            total += _ramp_sum(work_starts, work_finishes, hours, axis.work_many(stamps).astype(float))
        for instants, hours in self.steps:
            order = np.argsort(instants)
            cumulative = np.concatenate([[0.0], np.cumsum(hours[order])])
            total += cumulative[np.searchsorted(instants[order], stamps.values, side="right")]
        return total


def pv_curve(baseline: Baseline, snapshot: Snapshot | None = None) -> pd.DataFrame:
    """Cumulative planned labour hours of the baseline at instants: every midnight from the first
    EV start's day to the day after the last EV finish, and ``snapshot``'s data date when given.
    ``pv_cum_hr`` is the PV at ``date``; ``pv_hr`` the hours planned since the previous row.

    Population: with ``snapshot``, the baseline activities the update holds, as ``ev_point``: the
    curve at the data date is the update's PV, ``pv_pct`` is over its BAC and the curve ends at that
    BAC (less the hours of activities without both EV dates, which never earn PV). Without, every
    baseline activity: the plan itself, ``pv_pct`` over ``baseline.bac_hours``."""
    frame = baseline.frame
    bac = baseline.bac_hours
    if snapshot is not None:
        frame = frame[frame.index.isin(snapshot.by_code.index)]
        bac = float(frame["ev_labor_hr"].sum())
    frame = frame[(frame["ev_labor_hr"] != 0) & frame["ev_start"].notna() & frame["ev_finish"].notna()]
    if frame.empty:
        return pd.DataFrame(columns=["date", "pv_hr", "pv_cum_hr", "pv_pct"])
    dates = pd.concat([frame["ev_start"], frame["ev_finish"]])  # a finish before its start: _Spread
    first, last = dates.min().normalize(), dates.max().normalize() + pd.Timedelta(days=1)
    instants = pd.date_range(first, last, freq="D")
    if snapshot is not None and snapshot.data_date is not None:
        instants = instants.union([snapshot.data_date])
    spread = _Spread.build(baseline.snapshot, frame, "ev_labor_hr", "ev_start", "ev_finish", "bl_clndr_id")
    curve = pd.DataFrame({"date": instants, "pv_cum_hr": spread.at(instants)})
    curve["pv_hr"] = curve["pv_cum_hr"].diff().fillna(curve["pv_cum_hr"])
    curve["pv_pct"] = 100 * curve["pv_cum_hr"] / bac if bac else np.nan
    return curve[["date", "pv_hr", "pv_cum_hr", "pv_pct"]]


def elapsed_share(
    snapshot: Snapshot, frame: pd.DataFrame, start: str, finish: str, calendar: str, when: pd.Timestamp,
    working_time: bool = True,
) -> pd.Series:  # fmt: skip
    """Share (0..1) of each row's start-to-finish span elapsed at ``when``, NaN where a date is
    missing. Working time of the row's calendar, or calendar time when ``working_time`` is False;
    a zero-length span is 0 before its instant and 1 from then on."""
    share = pd.Series(np.nan, index=frame.index)
    has_dates = frame[start].notna() & frame[finish].notna()
    if not has_dates.any():
        return share
    first_day = min(frame.loc[has_dates, start].min(), when).date()
    last_day = max(frame.loc[has_dates, finish].max(), when).date()
    for calendar_id, group in frame[has_dates].groupby(frame.loc[has_dates, calendar].fillna(""), sort=False):
        if working_time:
            axis = TimeAxis(snapshot.calendar(calendar_id), first_day, last_day)
            starts, finishes = axis.work_many(group[start]), axis.work_many(group[finish])
            now = axis.work(when)
        else:
            starts = group[start].to_numpy("datetime64[ns]").astype("int64")
            finishes = group[finish].to_numpy("datetime64[ns]").astype("int64")
            now = np.datetime64(when, "ns").astype("int64")
        durations = (finishes - starts).astype(float)
        fraction = np.where(
            durations > 0,
            np.clip((now - starts) / np.where(durations > 0, durations, 1), 0, 1),
            (group[finish].to_numpy("datetime64[ns]") <= np.datetime64(when)).astype(float),
        )
        share.loc[group.index] = fraction
    return share


def schedule_pct(baseline: Baseline, when: pd.Timestamp) -> pd.Series:
    """P6 Schedule % Complete of each baseline activity at ``when`` (on the EV basis dates).

    UNRESOLVED: the P6 Professional 26 help measures it on the baseline duration for Planned Value
    Labor Units and up to the current Planned Finish for Planned Value Cost; the baseline finish is
    used (docs/backlog.md, Earned value against Oracle P6)."""
    # unrounded: per-activity PV must sum to ev_point's PV; tables round on display
    return 100 * elapsed_share(baseline.snapshot, baseline.frame, "ev_start", "ev_finish", "bl_clndr_id", when)


def planned_value_cost(baseline: Baseline, when: pd.Timestamp) -> pd.Series:
    """Planned Value Cost of each baseline activity at ``when``: its assignments one by one on their
    own dates, the rest of its budget (expenses, no resource) on the activity's dates.

    The activity's share runs to the baseline finish, as in ``schedule_pct`` (UNRESOLVED there)."""
    snapshot, frame, costs = baseline.snapshot, baseline.frame, baseline.assignment_costs
    by_assignment = costs["cost"] * elapsed_share(
        snapshot, costs, "start", "finish", "clndr_id", when, PV_COST_WORKING_TIME
    ).fillna(0.0)
    planned = by_assignment.groupby(costs["task_code"]).sum().reindex(frame.index).fillna(0.0)
    assigned = costs.groupby("task_code")["cost"].sum().reindex(frame.index).fillna(0.0)
    activity_share = elapsed_share(snapshot, frame, "ev_start", "ev_finish", "bl_clndr_id", when, PV_COST_WORKING_TIME)
    return planned + (frame["bl_cost"] - assigned) * activity_share.fillna(0.0)


PV_LABOR_COLUMNS = [
    "data_date", "ev_basis", "baseline_activities", "activities", "deleted_activities",
    "assignments", "labor_assignments", "labor_assignments_with_curve",
    "bl_hr_with_curve", "bac_activity_hr", "bac_assignment_hr", "pv_activity_hr", "pv_assignment_hr", "gap_hr",
    "pv_calendar_time_hr", "pv_end_of_day_hr", "pv_calendar_time_end_of_day_hr",
]  # fmt: skip
PV_LABOR_STATUS_COLUMNS = ["status", "activities", "pv_activity_hr", "pv_assignment_hr", "gap_hr"]
SCHEDULE_STATUSES = ["not started", "in progress", "complete"]


def pv_labor_check(snapshot: Snapshot, baseline: Baseline | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Diagnostic, not used by any KPI: planned value labour units by activity (``earned`` pv_hr)
    against the same by assignment, at the data date.

    By assignment: Σ ``target_qty`` of the labour assignments x the share of their own
    start-to-finish elapsed, with the convention of the
    PV cost (``PV_COST_WORKING_TIME``); an activity without labour assignment keeps its activity
    value. Not the P6 24 glossary ("Planned Value Labor Units"), which takes the activity's
    Schedule % for assignments without a curve (docs/backlog.md): a diagnostic, to detect curves
    and assignment dates. The curve distribution is not modelled; assignments naming a curve
    are counted. ``gap_hr`` = assignment - activity. Variants of the activity value, to tell which
    convention P6 uses: ``pv_calendar_time_hr`` (Schedule % in calendar time, the glossary writes a
    date difference), ``pv_end_of_day_hr`` (working time, at the end of the data date's day) and
    both together. Baseline activities the update holds, as ``ev_point`` (``activities``, of
    ``baseline_activities``; ``deleted_activities`` left out), on ``ev_basis``. Returns the totals (one
    row) and the split by Schedule % (0 not started, 100 complete). No activity code in either.
    """
    if baseline is None or snapshot.data_date is None:
        return pd.DataFrame(columns=PV_LABOR_COLUMNS), pd.DataFrame(columns=PV_LABOR_STATUS_COLUMNS)
    values = earned(snapshot, baseline)
    values = values[values["in_snapshot"]]  # the population of ev_point
    costs = baseline.assignment_costs
    costs = costs[costs["task_code"].isin(values.index)]
    labor = costs[costs["labor"].astype(bool)]
    share = elapsed_share(
        baseline.snapshot, labor, "start", "finish", "clndr_id", snapshot.data_date, PV_COST_WORKING_TIME
    ).fillna(0.0)
    by_assignment = (labor["labor_hr"] * share).groupby(labor["task_code"]).sum()
    assigned_hr = labor.groupby("task_code")["labor_hr"].sum()
    has_labor = values.index.isin(labor["task_code"])
    values["pv_assignment_hr"] = np.where(has_labor, values.index.map(by_assignment).fillna(0.0), values["pv_hr"])
    values["gap_hr"] = values["pv_assignment_hr"] - values["pv_hr"]
    percent = values["schedule_pct"].fillna(0.0)
    values["status"] = np.where(percent <= 0, "not started", np.where(percent >= 100, "complete", "in progress"))
    curved = labor[labor["curve"].astype(bool)]
    end_of_day = snapshot.data_date.normalize() + pd.Timedelta(days=1)

    def activity_pv(when: pd.Timestamp, working_time: bool) -> float:
        frame = baseline.frame.loc[values.index]
        share = elapsed_share(baseline.snapshot, frame, "ev_start", "ev_finish", "bl_clndr_id", when, working_time)
        return float((frame["ev_labor_hr"] * share.fillna(0.0)).sum())

    totals = pd.DataFrame(
        [
            {
                "data_date": snapshot.data_date,
                "ev_basis": baseline.ev_basis,
                "baseline_activities": len(baseline.frame),
                "activities": len(values),
                "deleted_activities": len(baseline.frame) - len(values),
                "assignments": len(costs),
                "labor_assignments": len(labor),
                "labor_assignments_with_curve": len(curved),
                "bl_hr_with_curve": float(curved["labor_hr"].sum()),
                "bac_activity_hr": float(values["bl_labor_hr"].sum()),
                "bac_assignment_hr": float(assigned_hr.sum() + values.loc[~has_labor, "bl_labor_hr"].sum()),
                "pv_activity_hr": float(values["pv_hr"].sum()),
                "pv_assignment_hr": float(values["pv_assignment_hr"].sum()),
                "gap_hr": float(values["gap_hr"].sum()),
                "pv_calendar_time_hr": activity_pv(snapshot.data_date, working_time=False),
                "pv_end_of_day_hr": activity_pv(end_of_day, working_time=True),
                "pv_calendar_time_end_of_day_hr": activity_pv(end_of_day, working_time=False),
            }
        ]
    )
    split = values.groupby("status").agg(
        activities=("pv_hr", "size"), pv_activity_hr=("pv_hr", "sum"),
        pv_assignment_hr=("pv_assignment_hr", "sum"), gap_hr=("gap_hr", "sum"),
    ).reindex(SCHEDULE_STATUSES).fillna(0.0)  # fmt: skip
    split["activities"] = split["activities"].astype(int)
    return totals, split.rename_axis("status").reset_index()


PV_P6_TOLERANCE_HR = 0.01  # P6 shows two decimals: below this a difference is rounding
PV_P6_PCT_TOLERANCE = 0.01  # same, in percentage points of Schedule % Complete
PCT_BANDS = ["0", "in progress", "100", "absent"]
PV_P6_OPTIONAL = ["status", "bl_hr", "bl_start", "bl_finish", "start", "finish"]
PV_P6_REQUIRED = ["pv_hr", "ev_hr", "schedule_pct"]


@dataclass
class PvComparison:
    """``pv_p6_comparison``: four frames without activity code or name, and the per-activity list."""

    totals: pd.DataFrame
    cross: pd.DataFrame
    causes: pd.DataFrame
    by_calendar: pd.DataFrame
    activities: pd.DataFrame


def _pct_band(percent: pd.Series, present: pd.Series) -> pd.Series:
    rounded = percent.round(2)
    band = np.select([rounded <= 0, rounded >= 100], ["0", "100"], "in progress")
    return pd.Series(np.where(present, band, "absent"), index=percent.index)


def pv_p6_comparison(
    snapshot: Snapshot,
    baseline: Baseline,
    p6: pd.DataFrame,
    tolerance_hr: float = PV_P6_TOLERANCE_HR,
    p6_total_pv_hr: float | None = None,
) -> PvComparison:
    """Diagnostic, not used by any KPI: PV and EV labour units of ``earned`` against the same columns
    of a P6 Activities export, joined on Activity ID. ``p6`` is indexed by task_code with ``pv_hr``,
    ``ev_hr`` and ``schedule_pct``, and optionally ``PV_P6_OPTIONAL`` columns (``bl_hr`` the BL
    labour units; the others, P6 text shown as is). A blank value counts as 0. An update activity
    the baseline does not know has PV and EV 0 here, as in ``earned``. ``*_gap_hr`` = xerscope - P6;
    an activity is "in gap" when its PV or its EV gap exceeds ``tolerance_hr``.

    Returns, in this order:
    - ``totals``: one row per group with the activities, PV and EV on both sides and the gap. The
      groups all = matched + only P6 + only xerscope (xerscope = baseline plus update activities);
      "in update, not in baseline" and "in baseline, not in update" cut across matched / only.
      With ``p6_total_pv_hr`` (the project PV total read in P6, typed by hand), a last row
      "P6 total - export rows": that total less the PV of the export's rows, the PV P6 counts
      on activities its view does not show.
    - ``cross``: the PV gap by Schedule % band of xerscope x P6 (``absent``: no value on that side).
    - ``causes``: the count of activities in gap by candidate cause (several can hold for one
      activity; ``bl_hr_differs`` is blank without the BL hours column).
    - ``by_calendar``: the matched activities by calendar (``clndr_id``: the baseline's, else the update's).
    - ``activities``: the activities in gap, largest gap first. Only this one holds codes and names.
    """
    values = earned(snapshot, baseline)
    in_update_index = snapshot.by_code.index
    codes = values.index.union(in_update_index)
    values, update = values.reindex(codes), snapshot.by_code.reindex(codes)
    in_baseline, in_update = codes.isin(baseline.frame.index), codes.isin(in_update_index)
    ours = pd.DataFrame(
        {
            "task_name": update["task_name"].fillna(values["bl_name"]),
            "status": update["status"].where(in_update, "not in update"),
            "not_started": in_update & ~update["is_started"].fillna(True).astype(bool),
            "bl_labor_hr": values["bl_labor_hr"].fillna(0.0),
            "schedule_pct": values["schedule_pct"],
            "pv_hr": values["pv_hr"].fillna(0.0),
            "ev_hr": values["ev_hr"].fillna(0.0),
            "bl_start": values["bl_start"],
            "bl_finish": values["bl_finish"],
            "start": update["start"],
            "finish": update["finish"],
        }
    )
    theirs = p6.rename(columns={"pv_hr": "p6_pv_hr", "ev_hr": "p6_ev_hr", "schedule_pct": "p6_schedule_pct"}).rename(
        columns={name: f"p6_{name}" for name in PV_P6_OPTIONAL}
    )
    joined = ours.join(theirs, how="outer")
    in_ours, in_p6 = joined.index.isin(ours.index), joined.index.isin(p6.index)
    joined = joined.assign(
        in_baseline=pd.Series(in_baseline, index=ours.index).reindex(joined.index, fill_value=False),
        in_update=pd.Series(in_update, index=ours.index).reindex(joined.index, fill_value=False),
    )
    in_baseline, in_update = joined["in_baseline"].to_numpy(), joined["in_update"].to_numpy()
    for column in ["pv_hr", "ev_hr", "p6_pv_hr", "p6_ev_hr"]:
        joined[column] = joined[column].fillna(0.0)
    joined["pv_gap_hr"] = joined["pv_hr"] - joined["p6_pv_hr"]
    joined["ev_gap_hr"] = joined["ev_hr"] - joined["p6_ev_hr"]
    in_gap = (joined["pv_gap_hr"].abs() > tolerance_hr) | (joined["ev_gap_hr"].abs() > tolerance_hr)
    matched = in_ours & in_p6

    groups = {
        "all": np.ones(len(joined), dtype=bool),
        "matched": matched,
        "only P6": ~in_ours,
        "only xerscope": ~in_p6,
        "in update, not in baseline": in_update & ~in_baseline,
        "in baseline, not in update": in_baseline & ~in_update,
    }
    totals = pd.DataFrame(
        [
            {
                "group": name,
                "activities": int(mask.sum()),
                "pv_xerscope_hr": float(joined.loc[mask, "pv_hr"].sum()),
                "pv_p6_hr": float(joined.loc[mask, "p6_pv_hr"].sum()),
                "pv_gap_hr": float(joined.loc[mask, "pv_gap_hr"].sum()),
                "ev_xerscope_hr": float(joined.loc[mask, "ev_hr"].sum()),
                "ev_p6_hr": float(joined.loc[mask, "p6_ev_hr"].sum()),
                "ev_gap_hr": float(joined.loc[mask, "ev_gap_hr"].sum()),
            }
            for name, mask in groups.items()
        ]
    ).astype({"activities": "Int64"})
    if p6_total_pv_hr is not None:
        outside = p6_total_pv_hr - float(p6["pv_hr"].fillna(0.0).sum())
        totals.loc[len(totals)] = {"group": "P6 total - export rows", "pv_p6_hr": outside}

    ours_band = _pct_band(joined["schedule_pct"].fillna(0.0), in_baseline)
    p6_band = _pct_band(joined["p6_schedule_pct"].fillna(0.0), in_p6)
    cross = (
        joined.assign(xerscope_pct_band=ours_band, p6_pct_band=p6_band)
        .groupby(["xerscope_pct_band", "p6_pct_band"])
        .agg(activities=("pv_hr", "size"), pv_xerscope_hr=("pv_hr", "sum"), pv_p6_hr=("p6_pv_hr", "sum"),
             pv_gap_hr=("pv_gap_hr", "sum"))
        .reset_index()
    )  # fmt: skip
    for column in ["xerscope_pct_band", "p6_pct_band"]:
        cross[column] = pd.Categorical(cross[column], PCT_BANDS)
    cross = cross.sort_values(["xerscope_pct_band", "p6_pct_band"]).reset_index(drop=True)
    for column in ["xerscope_pct_band", "p6_pct_band"]:
        cross[column] = cross[column].astype(str)

    pct_differs = (
        matched
        & in_baseline
        & ((joined["schedule_pct"] - joined["p6_schedule_pct"].fillna(0.0)).abs() > PV_P6_PCT_TOLERANCE)
    )
    bl_differs = pd.NA
    if "p6_bl_hr" in joined:
        bl_differs = int((in_gap & matched & ((joined["bl_labor_hr"] - joined["p6_bl_hr"]).abs() > tolerance_hr)).sum())
    causes = pd.DataFrame(
        [
            {
                "gap_activities": int(in_gap.sum()),
                "pv_gap_hr": float(joined.loc[in_gap, "pv_gap_hr"].sum()),
                "ev_gap_hr": float(joined.loc[in_gap, "ev_gap_hr"].sum()),
                "only_p6": int((in_gap & ~in_ours).sum()),
                "only_xerscope": int((in_gap & ~in_p6).sum()),
                "bl_hr_differs": bl_differs,
                "schedule_pct_differs": int((in_gap & pct_differs).sum()),
                "not_started_in_update": int((in_gap & joined["not_started"].fillna(False).astype(bool)).sum()),
            }
        ]
    ).astype({"bl_hr_differs": "Int64"})

    own_calendar = baseline.frame["bl_clndr_id"].reindex(joined.index)
    calendar = own_calendar.where(joined["in_baseline"], update["clndr_id"].reindex(joined.index))
    by_calendar = (
        joined.loc[matched]
        .assign(clndr_id=calendar[matched], in_gap=in_gap[matched])
        .groupby("clndr_id", dropna=False)
        .agg(matched=("pv_hr", "size"), in_gap=("in_gap", "sum"), pv_xerscope_hr=("pv_hr", "sum"),
             pv_p6_hr=("p6_pv_hr", "sum"), pv_gap_hr=("pv_gap_hr", "sum"), ev_xerscope_hr=("ev_hr", "sum"),
             ev_p6_hr=("p6_ev_hr", "sum"), ev_gap_hr=("ev_gap_hr", "sum"))
        .reset_index()
    )  # fmt: skip

    listed = [
        "task_name", "status", "p6_status", "bl_labor_hr", "p6_bl_hr", "schedule_pct", "p6_schedule_pct",
        "pv_hr", "p6_pv_hr", "pv_gap_hr", "ev_hr", "p6_ev_hr", "ev_gap_hr", "start", "finish", "p6_start",
        "p6_finish", "bl_start", "bl_finish", "p6_bl_start", "p6_bl_finish",
    ]  # fmt: skip
    activities = joined.loc[in_gap, [column for column in listed if column in joined]]
    size = np.maximum(activities["pv_gap_hr"].abs(), activities["ev_gap_hr"].abs()).to_numpy()
    activities = activities.iloc[np.argsort(-size, kind="stable")].rename_axis("task_code").reset_index()
    return PvComparison(totals, cross, causes, by_calendar, activities)


@dataclass
class EvPoint:
    data_date: pd.Timestamp
    bac_hr: float
    pv_hr: float
    ev_hr: float
    ac_hr: float
    etc_hr: float
    unbaselined: list[str]
    not_modelled: list[str] = field(default_factory=list)  # activities on a fallback technique
    ac_unbaselined_hr: float = 0.0  # part of ac_hr spent on activities the baseline does not know
    bac_cost: float = 0.0
    pv_cost: float = 0.0
    ev_cost: float = 0.0
    not_modelled_cost: list[str] = field(default_factory=list)  # activities with a resource curve (PV cost)
    deleted: list[str] = field(default_factory=list)  # baseline activities the update no longer holds
    pv_deleted_hr: float = 0.0  # their PV, left out of pv_hr

    @property
    def eac_hr(self) -> float:
        return self.ac_hr + self.etc_hr

    @property
    def vac_hr(self) -> float:
        """Variance At Completion in labor hours, BAC - EAC: negative = overrun."""
        return self.bac_hr - self.eac_hr

    @property
    def ac_baselined_hr(self) -> float:
        """Actual hours spent on the activities the baseline has."""
        return self.ac_hr - self.ac_unbaselined_hr

    @property
    def spi(self) -> float | None:
        return self.ev_hr / self.pv_hr if self.pv_hr else None

    @property
    def spi_cost(self) -> float | None:
        """P6 "Schedule Performance Index": EV cost / PV cost; None without planned value cost."""
        return self.ev_cost / self.pv_cost if self.pv_cost else None

    @property
    def productivity(self) -> float | None:
        """EV per hour spent on baselined work: EV only exists for baselined activities,
        so hours spent on the others would make the ratio look worse than the work is."""
        return self.ev_hr / self.ac_baselined_hr if self.ac_baselined_hr else None

    @property
    def cpi(self) -> float | None:
        """P6 "Cost Performance Index - Labor Units": EV / all actual labour units."""
        return self.ev_hr / self.ac_hr if self.ac_hr else None

    def as_row(self) -> dict:
        def percent_of_bac(hours: float) -> float | None:
            return 100 * hours / self.bac_hr if self.bac_hr else None

        return {
            "data_date": self.data_date,
            "bac_hr": self.bac_hr,
            "pv_hr": self.pv_hr,
            "ev_hr": self.ev_hr,
            "ac_hr": self.ac_hr,
            "etc_hr": self.etc_hr,
            "eac_hr": self.eac_hr,
            "pv_pct": percent_of_bac(self.pv_hr),
            "ev_pct": percent_of_bac(self.ev_hr),
            "sv_hr": self.ev_hr - self.pv_hr,
            "spi": self.spi,
            "productivity": self.productivity,
            "cpi": self.cpi,
            "unbaselined": len(self.unbaselined),
            "ac_unbaselined_hr": self.ac_unbaselined_hr,
            "ac_baselined_hr": self.ac_baselined_hr,
            "deleted_since_bl": len(self.deleted),
            "pv_deleted_hr": self.pv_deleted_hr,
            "vac_hr": self.vac_hr,
            "bac_cost": self.bac_cost,
            "pv_cost": self.pv_cost,
            "ev_cost": self.ev_cost,
            "spi_cost": self.spi_cost,
        }


def earned(snapshot: Snapshot, baseline: Baseline) -> pd.DataFrame:
    """Per baseline activity: BL hours, Schedule % and Performance % now, PV and EV hours, BL cost, PV and EV cost.

    ``bl_labor_hr`` / ``bl_start`` / ``bl_finish`` here are the EV basis values (see
    baseline.EV_BASES): the hours and dates PV and EV are computed from.
    """
    activities = snapshot.by_code
    baseline_ev = baseline.frame.drop(columns=["bl_labor_hr", "bl_start", "bl_finish"]).rename(
        columns={"ev_labor_hr": "bl_labor_hr", "ev_start": "bl_start", "ev_finish": "bl_finish"}
    )
    current_columns = ["task_name", "wbs_code", "wbs_l1", "pct_complete", "labor_actual_hr", "labor_remaining_hr"]
    result = (
        baseline_ev[["bl_name", "bl_labor_hr", "bl_start", "bl_finish", "bl_cost"]]
        .join(activities[current_columns], how="left")
        .join(performance_pct(snapshot), how="left")
    )
    result["in_snapshot"] = result["task_name"].notna()
    result["pct_complete"] = result["pct_complete"].fillna(0.0)
    result["perf_pct"] = result["perf_pct"].fillna(0.0)
    result["ev_technique"] = result["ev_technique"].fillna("activity")
    result["schedule_pct"] = schedule_pct(baseline, snapshot.data_date) if snapshot.data_date is not None else np.nan
    result["pv_hr"] = result["bl_labor_hr"] * result["schedule_pct"].fillna(0.0) / 100
    result["ev_hr"] = result["bl_labor_hr"] * result["perf_pct"] / 100
    has_data_date = snapshot.data_date is not None
    result["pv_cost"] = planned_value_cost(baseline, snapshot.data_date) if has_data_date else 0.0
    result["ev_cost"] = result["bl_cost"] * result["perf_pct"] / 100
    return result


def ev_point(snapshot: Snapshot, baseline: Baseline, earned_values: pd.DataFrame | None = None) -> EvPoint:
    """BAC, PV, EV (hours and cost) over the baseline activities the update holds; AC and ETC over
    every activity of the update. ``earned_values``: ``earned`` of the same pair when already computed."""
    if earned_values is None:
        earned_values = earned(snapshot, baseline)
    current = earned_values[earned_values["in_snapshot"]]
    deleted = earned_values[~earned_values["in_snapshot"]]
    activities = snapshot.activities
    unbaselined = baseline.unbaselined(snapshot)
    on_fallback = current["ev_technique"].isin(NOT_MODELLED_TECHNIQUES)
    curves = baseline.assignment_costs
    curve_codes = set(curves.loc[curves["curve"].astype(bool), "task_code"]) & set(current.index)
    return EvPoint(
        snapshot.data_date,
        float(current["bl_labor_hr"].sum()),
        float(current["pv_hr"].sum()),
        float(current["ev_hr"].sum()),
        float(activities["labor_actual_hr"].sum()),
        float(activities["labor_remaining_hr"].sum()),
        unbaselined,
        sorted(current.index[on_fallback]),
        ac_unbaselined_hr=float(activities.loc[activities["task_code"].isin(unbaselined), "labor_actual_hr"].sum()),
        bac_cost=float(current["bl_cost"].sum()),
        pv_cost=float(current["pv_cost"].sum()),
        ev_cost=float(current["ev_cost"].sum()),
        not_modelled_cost=sorted(curve_codes),
        deleted=sorted(deleted.index),
        pv_deleted_hr=float(deleted["pv_hr"].sum()),
    )


def update_and_baseline_of_code(
    snapshot: Snapshot, baseline: Baseline, code_filter: CodeFilter | None
) -> tuple[Snapshot, Baseline]:
    """``snapshot`` and ``baseline`` with only the tasks ``code_filter`` holds in ``snapshot``; both as
    given without a filter. The earned value functions then measure that part of the project by their
    usual formulas: BAC, PV and EV on the baseline tasks kept, AC and ETC on the update's.

    The codes are read in the update, so a baseline without codes (a P6 XML export) is filtered too.
    The update's other tables (assignments, links, WBS) stay whole: only what reads its tasks follows.
    """
    if code_filter is None:
        return snapshot, baseline
    kept = code_filter.tasks(snapshot)
    tasks = snapshot.tasks
    return replace(snapshot, tasks=tasks[tasks["task_code"].isin(kept)]), restricted(baseline, kept)


BaselineOf = Callable[[Snapshot], Baseline | None]  # the baseline of each update, its own; None without one


def evm_series(
    store: SnapshotStore, baseline: Baseline, link_by_guid: bool = False, code_filter: CodeFilter | None = None
) -> pd.DataFrame:
    """One ``ev_point`` per update against ``baseline``; ``link_by_guid``: each update against the
    baseline with that update's renumbered tasks under their new Activity IDs (``relinked``);
    ``code_filter``: each update's tasks of that code only (``update_and_baseline_of_code``)."""
    rows = []
    for snapshot in store:
        linked = relinked(baseline, snapshot) if link_by_guid else baseline
        rows.append(ev_point(*update_and_baseline_of_code(snapshot, linked, code_filter)).as_row())
    return pd.DataFrame(rows)


def evm_series_on_own_baselines(
    store: SnapshotStore,
    baseline_for: BaselineOf,
    link_by_guid: bool = False,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """Return ``evm_series`` with each update read against its own baseline, the one ``baseline_for`` gives it.

    A baseline is made again in the life of a project, and an update is true at its status date: one
    baseline over the whole series would give the earlier updates a plan they did not have. An update
    without a baseline keeps its date and nothing else. ``baseline_changed``: the update before it was not
    read on the same plan, so the difference of the two is no progress; False for the first update.
    """
    baselines = [baseline_for(snapshot) for snapshot in store]
    rows = [
        _own_row(snapshot, baseline, link_by_guid, code_filter)
        for snapshot, baseline in zip(store, baselines, strict=True)
    ]
    changed = [not is_same_plan(before, after) for before, after in pairwise(baselines)]
    return pd.DataFrame(rows).assign(baseline_changed=[False, *changed])


def _own_row(snapshot: Snapshot, baseline: Baseline | None, link_by_guid: bool, code_filter: CodeFilter | None) -> dict:
    """The figures of ``snapshot`` against ``baseline``, or its date alone without one."""
    if baseline is None:
        return {"data_date": snapshot.data_date}
    linked = relinked(baseline, snapshot) if link_by_guid else baseline
    return ev_point(*update_and_baseline_of_code(snapshot, linked, code_filter)).as_row()


def plan_before(store: SnapshotStore, baseline_for: BaselineOf) -> Baseline | None:
    """Return the plan in force before the latest update's: the last one read by an earlier update that differs.

    None without a baseline on the latest update, or when no earlier one was read on another plan. A copy of
    the baseline under a new P6 id is the same plan (``is_same_plan``), and planned dates are none.
    """
    plans = _plans_read(store, baseline_for)
    if not plans or plans[-1][0] is not store.latest:
        return None
    in_force = plans[-1][1]
    return next((earlier for _, earlier in reversed(plans) if not is_same_plan(earlier, in_force)), None)


def _plans_read(store: SnapshotStore, baseline_for: BaselineOf) -> list[tuple[Snapshot, Baseline]]:
    """Return the updates read on a baseline, each with it: neither those without one nor those on planned dates,
    which move with each update."""
    read = [(snapshot, baseline_for(snapshot)) for snapshot in store]
    return [(snapshot, baseline) for snapshot, baseline in read if baseline is not None and not baseline.is_planned]


def update_and_previous(series: pd.DataFrame, data_date: pd.Timestamp) -> tuple[pd.Series, pd.Series | None]:
    """From :func:`evm_series`: the row of the update at ``data_date`` (the last one when several
    updates share the date) and the row of the update before it (the last one with an earlier
    date). None for the first update, and for one read on another plan than the update before it
    (:func:`evm_series_on_own_baselines`)."""
    row = series[series["data_date"] == data_date].iloc[-1]
    earlier = series[series["data_date"] < data_date]
    if earlier.empty or row.get("baseline_changed", False):
        return row, None
    return row, earlier.iloc[-1]


def change_since_previous(row: pd.Series, previous: pd.Series | None, column: str) -> float | None:
    """``column`` of an update minus its value in the previous update (rows of
    :func:`update_and_previous`); None without a previous update or when either value is missing
    (an index of the first update, a cost SPI without planned value cost)."""
    if previous is None or pd.isna(previous[column]) or pd.isna(row[column]):
        return None
    return row[column] - previous[column]


MINUTE_NS = 60_000_000_000


@dataclass(frozen=True)
class EarnedSchedule:
    """Earned Schedule (Lipke, "Schedule is Different", The Measurable News, 2003): the instant of the plan
    at which the PV equals the EV. Lipke's ES = C + (EV - PV_C) / (PV_C+1 - PV_C) per period; here the PV
    curve is read to the minute, the same value wherever the PV is linear within a period.

    Durations are minutes of plan time from the plan start (the first EV date): AT to ``at_date``, PD
    to the last EV date, ES to that instant. ``at_date``: the status date, or once every hour is earned
    the last actual finish (``_at_completion``). Plan time is when at least one baseline calendar of the
    tasks measured works (``union_of``): a weekend worked by one crew counts, a shutdown of every one
    does not. A plan day is the project calendar's hours per day. The tasks measured are those of
    ``ev_point`` with hours and both EV dates: the PV read at the status date is ``ev_point``'s.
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
        finish against the plan's, which the status date does not give."""
        if self.es_date is None or self.status_date is None or self.es_min == self.pd_min:
            return None
        return (self.es_date - self.status_date) / pd.Timedelta(days=1)

    @property
    def tspi(self) -> float | None:
        """To Complete Schedule Performance Index for the planned finish, (PD - ES) / (PD - AT): the pace
        needed from now on to end on the plan's last date. Lipke, TSPI = (PD - ES) / (TD - AT), the total
        duration wanted TD taken as PD ("Examination of Threshold for To Complete Indexes", The Measurable
        News 2016.01). None without an ES, once every hour is earned (ES = PD) or once the planned finish
        is passed (AT >= PD)."""
        if self.es_min is None or self.at_min is None or self.pd_min is None:
            return None
        if self.es_min >= self.pd_min or self.at_min >= self.pd_min:
            return None
        return (self.pd_min - self.es_min) / (self.pd_min - self.at_min)

    def finish_at(self, pace: float | None) -> pd.Timestamp | None:
        """The date the plan ends when what is left of it (PD - ES) is done at ``pace``, plan time gained
        per plan time elapsed, from the status date on. Lipke's long form, IEAC(t) = AT + (PD - ES) /
        PF(t), ``pace`` being the performance factor; with PF(t) = SPI(t) it is his short form, PD /
        SPI(t) ("Forecasting Schedule Variance Using Earned Schedule", PM World Journal, February 2017).
        None without an ES, once every hour is earned, without a pace above zero, or past the calendar's
        range."""
        if self.es_min is None or self.pd_min is None or self.plan_time is None or self.es_min == self.pd_min:
            return None
        if pace is None or not pace > 0:
            return None
        return date_after(self.plan_time, self.status_date, (self.pd_min - self.es_min) / pace)

    def as_row(self) -> dict:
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


def _first_minute(holds: Callable[[int], bool], low: int, high: int) -> int:
    """The first minute of [low, high] at which ``holds``; it holds at ``high`` and stays true after."""
    while low < high:
        middle = (low + high) // 2
        if holds(middle):
            high = middle
        else:
            low = middle + 1
    return low


def _es_minutes(spread: _Spread, ev: float, first: int, last: int) -> tuple[int, int]:
    """The minutes (since the epoch) from the first at which the PV reaches ``ev`` to the last at which it
    has not passed it. Equal minutes, or the second one minute before the first, when the PV rises
    through ``ev``; further apart over a stretch where the plan asks for no hours."""

    def pv(minute: int) -> float:
        return float(spread.at([pd.Timestamp(minute * MINUTE_NS)])[0])

    tolerance = 1e-9 * max(ev, 1.0)
    reached = _first_minute(lambda minute: pv(minute) >= ev - tolerance, first, last)
    passed = _first_minute(lambda minute: pv(minute) > ev + tolerance, first, last + 1)
    return reached, passed - 1


# why an Earned Schedule figure is not computed (``EarnedSchedule.note``, ``EarnedScheduleMinMax.note``)
NO_STATUS_DATE = "no status date"
PLANNED_DATES_BASELINE = "baseline = the planned dates of the update: a late start does not show in them"
BEFORE_THE_PLAN = "status date before the plan starts"


def date_after(calendar: WorkCalendar, date: pd.Timestamp, minutes: float) -> pd.Timestamp | None:
    """Return ``date`` moved by ``minutes`` of working time of ``calendar``; None beyond what it can hold."""
    try:
        return calendar.axis().add(date, minutes)
    except ValueError:
        return None


def _plan_time(baseline_snapshot: Snapshot, frame: pd.DataFrame, hours_per_day: float) -> WorkCalendar:
    """The working time of at least one of the calendars the rows of ``frame`` are spread on, as
    ``_Spread`` reads them (a blank id: the baseline's project calendar)."""
    calendar_ids = frame["bl_clndr_id"].fillna("").unique()
    return union_of([baseline_snapshot.calendar(calendar_id) for calendar_id in calendar_ids], hours_per_day)


def _at_completion(result: EarnedSchedule, snapshot: Snapshot, codes: pd.Index, axis: TimeAxis) -> EarnedSchedule:
    """``result``, with AT read at an actual finish once every hour is earned (ES = PD), never after the status date.

    Lipke gives AT = the actual duration at completion (Lipke and Henderson, "Earned Schedule: An Emerging
    Enhancement to EVM", Table 1); which finish ends it is xerscope's reading: the last actual finish of
    ``codes``, the activities with baseline hours, the status date while one of them has none (no SPI(t) when
    AT <= 0: ``spi_t``). A zero-hour finish milestone still open is not one of them and does not hold it back.
    """
    finishes = snapshot.by_code.loc[codes, "act_end_date"]
    if result.es_min != result.pd_min or finishes.isna().any():
        return result
    at_date = min(finishes.max(), snapshot.data_date)
    return replace(result, at_date=at_date, at_min=axis.work(at_date) - axis.work(result.plan_start))


def earned_schedule(
    snapshot: Snapshot, baseline: Baseline, earned_values: pd.DataFrame | None = None
) -> EarnedSchedule:
    """ES, AT and PD of ``snapshot`` against ``baseline`` (see ``EarnedSchedule``).

    Where the plan asks for no hours over a stretch ("down time", Lipke, "Earned Schedule Application
    to Small Projects", The Measurable News 2011.02), every instant of it has the earned value. Lipke's
    C + I takes its end, which counts a lead during down time; here the status date is taken when it
    lies in the stretch, so no lead or lag is counted while the plan asked for nothing (the article's
    own correction removes the down time from the durations of the forecast). Once all the hours are
    earned, ES = PD: the PV reaches the BAC at the plan finish only. ``earned_values``: ``earned`` of the
    same pair when already computed.
    """
    values = earned(snapshot, baseline) if earned_values is None else earned_values
    current = values[values["in_snapshot"] & (values["bl_labor_hr"] != 0)]
    has_dates = current["bl_start"].notna() & current["bl_finish"].notna()
    measured = current[has_dates]
    result = EarnedSchedule(
        None, None, None, None, None,
        bac_hr=float(measured["bl_labor_hr"].sum()),
        pv_hr=float(measured["pv_hr"].sum()),
        ev_hr=float(measured["ev_hr"].sum()),
        ev_left_out_hr=float(current.loc[~has_dates, "ev_hr"].sum()),
        hours_per_day=snapshot.calendar().hours_per_day,
        status_date=snapshot.data_date,
        measured_finish=snapshot.by_code.loc[measured.index, "finish"].max(),
    )  # fmt: skip
    if snapshot.data_date is None:
        return replace(result, note=NO_STATUS_DATE)
    if baseline.is_planned:
        return replace(result, note=PLANNED_DATES_BASELINE)
    if measured.empty:
        return replace(result, note="no baseline activity of the update with hours and both EV dates")
    dates = pd.concat([measured["bl_start"], measured["bl_finish"]])  # a finish before its start: _Spread
    plan_start, plan_finish = dates.min(), dates.max()
    frame = baseline.frame.loc[measured.index]
    plan_time = _plan_time(baseline.snapshot, frame, result.hours_per_day)
    axis = plan_time.axis()
    pd_min = axis.work(plan_finish) - axis.work(plan_start)
    at_min = axis.work(snapshot.data_date) - axis.work(plan_start)
    result = replace(
        result,
        plan_start=plan_start,
        plan_finish=plan_finish,
        pd_min=pd_min,
        at_min=at_min,
        at_date=snapshot.data_date,
        plan_time=plan_time,
    )
    if snapshot.data_date < plan_start:
        return replace(result, note=BEFORE_THE_PLAN)
    spread = _Spread.build(baseline.snapshot, frame, "ev_labor_hr", "ev_start", "ev_finish", "bl_clndr_id")
    minutes = _es_minutes(spread, result.ev_hr, plan_start.value // MINUTE_NS, plan_finish.value // MINUTE_NS)
    reached, last_held = sorted(pd.Timestamp(minute * MINUTE_NS) for minute in minutes)
    low, high = axis.work(reached) - axis.work(plan_start), axis.work(last_held) - axis.work(plan_start)
    es_date = min(max(snapshot.data_date, reached), last_held)
    result = replace(result, es_min=min(max(at_min, low), high), es_date=es_date)
    return _at_completion(result, snapshot, measured.index, axis)


def schedule_gap_by_status(snapshot: Snapshot, baseline: Baseline) -> pd.DataFrame:
    """EV - PV of the activities the Earned Schedule measures, by their status in ``snapshot``: count, BL
    hours, PV, EV, hours ahead (the positive gaps summed) and behind (the negative ones).

    ``planned_finish_passed``: activities whose EV finish is before the status date (their PV is whole).
    ``started_on_planned_start``: activities started on the day of their EV start. P6 no longer moves the
    planned dates of an activity once it has an actual start (Oracle, P6 EPPM User Guide, "Planned
    Dates"): a baseline copied from a project under way carries the lead or lag of its started
    activities, which the gaps of the started statuses and these two counts size.
    """
    values = earned(snapshot, baseline)
    has_dates = values["bl_start"].notna() & values["bl_finish"].notna()
    measured = values[values["in_snapshot"] & (values["bl_labor_hr"] != 0) & has_dates]
    activities = snapshot.by_code.loc[measured.index]
    gap_hr = measured["ev_hr"] - measured["pv_hr"]
    started_on_planned_start = activities["act_start_date"].dt.normalize() == measured["bl_start"].dt.normalize()
    per_activity = pd.DataFrame(
        {
            "status": activities["status"],
            "tasks": 1,
            "bl_labor_hr": measured["bl_labor_hr"],
            "pv_hr": measured["pv_hr"],
            "ev_hr": measured["ev_hr"],
            "ahead_hr": gap_hr.clip(lower=0),
            "behind_hr": gap_hr.clip(upper=0),
            "planned_finish_passed": (measured["bl_finish"] < pd.Timestamp(snapshot.data_date)).astype(int),
            "started_on_planned_start": started_on_planned_start.astype(int),
        }
    )
    return per_activity.groupby("status").sum().reset_index()


GAIN_COLUMNS = ["ev_gain_hr", "pv_gain_hr", "es_gain_min", "at_gain_min"]


def time_gains(opening: EarnedSchedule, closing: EarnedSchedule) -> tuple[float, float]:
    """(ES gained, time elapsed) from ``opening`` to ``closing``, in minutes of the opening update's plan time.

    Read from date to date: ``es_min`` and ``at_min`` count from the first baseline task each update still
    holds, an origin that moves when that task is deleted. Missing where either end has no value.

    The time elapsed runs between the instants AT is read at (``at_date``): a week opened after completion
    elapses none. It is negative when the closing update reports a finish dated before the opening's, so that
    the weeks add up to the time really taken; ``gain_ratio`` then gives no pace for that week.
    """
    if opening.plan_time is None or closing.plan_time is None:
        return float("nan"), float("nan")
    axis = opening.plan_time.axis()
    elapsed = float(axis.work(closing.at_date) - axis.work(opening.at_date))
    if opening.es_date is None or closing.es_date is None:
        return float("nan"), elapsed
    return float(axis.work(closing.es_date) - axis.work(opening.es_date)), elapsed


def _measured(
    snapshot: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> tuple[EvPoint, EarnedSchedule]:
    """``ev_point`` and ``earned_schedule`` of ``snapshot`` on ``baseline``, linked and filtered as
    ``evm_series`` does."""
    linked = relinked(baseline, snapshot) if link_by_guid else baseline
    update, its_baseline = update_and_baseline_of_code(snapshot, linked, code_filter)
    earned_values = earned(update, its_baseline)
    return ev_point(update, its_baseline, earned_values), earned_schedule(update, its_baseline, earned_values)


def _of_the_week(
    opening: Snapshot, closing: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> tuple[Baseline, Baseline]:
    """``baseline`` as each end of the week reads it: linked to that update, on the tasks of both (``held_by_both``)."""
    ends = []
    for update in (opening, closing):
        codes = code_filter.tasks(update) if code_filter else set(update.activities["task_code"])
        ends += [relinked(baseline, update) if link_by_guid else baseline, codes]
    return held_by_both(*ends)


def weekly_gains(
    store: SnapshotStore,
    baseline_for: BaselineOf,
    link_by_guid: bool = False,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """One row per update after the first: what the week since the previous update earned and what the
    plan asked for, in hours and in plan time, both ends read on the baseline of the previous update,
    the plan in force during the week, and on the tasks of it that both updates hold (and ``code_filter``
    keeps in both). A baseline made again, or a task deleted or recoded, thus adds no jump to the series.

    ``baseline_changed``: the update that closes the week names another plan than the one it is read
    on. ``baseline``: where the plan the week is read on comes from (its ``source``, else its label),
    so that a series measured against probable baselines or a fallback says which plan each week got.
    Gains are missing without a baseline, the time ones also without an ES at either end.
    ``link_by_guid``, ``code_filter``: as ``evm_series``.
    """
    rows = []
    for index in range(1, len(store)):
        opening, closing = store[index - 1], store[index]
        row: dict = {"data_date": closing.data_date, "week_start": opening.data_date}
        baseline, next_baseline = baseline_for(opening), baseline_for(closing)
        if baseline is not None:
            opening_plan, closing_plan = _of_the_week(opening, closing, baseline, link_by_guid, code_filter)
            point, schedule = _measured(opening, opening_plan, False, code_filter)
            next_point, next_schedule = _measured(closing, closing_plan, False, code_filter)
            row["ev_gain_hr"] = next_point.ev_hr - point.ev_hr
            row["pv_gain_hr"] = next_point.pv_hr - point.pv_hr
            row["es_gain_min"], row["at_gain_min"] = time_gains(schedule, next_schedule)
            row["baseline_changed"] = not is_same_plan(baseline, next_baseline)
            row["baseline"] = baseline.source or baseline.label
        rows.append(row)
    return pd.DataFrame(rows, columns=["data_date", "week_start", *GAIN_COLUMNS, "baseline_changed", "baseline"])


def _gap_days(schedule: EarnedSchedule) -> float:
    return float("nan") if schedule.gap_calendar_d is None else schedule.gap_calendar_d


def _is_change(snapshot: Snapshot, old: Baseline, new: Baseline, code_filter: CodeFilter | None) -> bool:
    """Tell whether ``new`` is another plan than ``old`` for the tasks ``code_filter`` holds in ``snapshot``."""
    _, old_part = update_and_baseline_of_code(snapshot, old, code_filter)
    _, new_part = update_and_baseline_of_code(snapshot, new, code_filter)
    return not is_same_plan(old_part, new_part)


def _change_row(
    snapshot: Snapshot, old: Baseline, new: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> dict:
    """``snapshot`` read on the plan it leaves and on the one it takes (see ``baseline_changes``)."""
    point_old, schedule_old = _measured(snapshot, old, link_by_guid, code_filter)
    point_new, schedule_new = _measured(snapshot, new, link_by_guid, code_filter)
    gap_old, gap_new = _gap_days(schedule_old), _gap_days(schedule_new)
    _, old_part = update_and_baseline_of_code(snapshot, old, code_filter)
    return {
        "data_date": snapshot.data_date,
        "gap_old_d": gap_old,
        "gap_new_d": gap_new,
        "absorbed_d": gap_new - gap_old,
        "bac_old_hr": point_old.bac_hr,
        "bac_new_hr": point_new.bac_hr,
        "added": len(set(point_old.unbaselined) - set(point_new.unbaselined)),
        "removed": len(old_part.frame.index.difference(new.frame.index)),
        "baseline_old": old.source or old.label,
        "baseline_new": new.source or new.label,
    }


def baseline_changes(
    store: SnapshotStore,
    baseline_for: BaselineOf,
    link_by_guid: bool = False,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """One row per update whose baseline is another plan than the last one read: the update read on both.
    Same tasks, dates, hours and costs: one plan (``is_same_plan``). An update without a baseline, or read on
    its own planned dates, which move with it, is passed over; a change outside ``code_filter`` is none.
    ``gap_old_d`` / ``gap_new_d``: its time gap (``EarnedSchedule.gap_calendar_d``) on the plan it leaves
    and on the one it takes; ``absorbed_d``: new - old, the lag the change takes out of every cumulative
    figure (Lipke, MetSIG webinar 2007: "information is always lost with a new baseline"). ``bac_old_hr``
    / ``bac_new_hr``: the hours of the update each plan holds; ``added``: tasks of the update the old
    plan did not hold and the new one does; ``removed``: tasks of the old plan the new one drops.
    ``baseline_old`` / ``baseline_new``: where each plan comes from. An absorbed lag with the same BAC is a
    copy of the project under way; a BAC that grows is scope added. ``link_by_guid``, ``code_filter``: as
    ``evm_series``."""
    rows = [
        _change_row(snapshot, old, new, link_by_guid, code_filter)
        for (_, old), (snapshot, new) in pairwise(_plans_read(store, baseline_for))
        if _is_change(snapshot, old, new, code_filter)
    ]
    columns = ["data_date", "gap_old_d", "gap_new_d", "absorbed_d", "bac_old_hr", "bac_new_hr", "added", "removed"]
    return pd.DataFrame(rows, columns=[*columns, "baseline_old", "baseline_new"])


def weeks_in_window(weeks: pd.DataFrame, data_date: pd.Timestamp, days: int = 28) -> pd.DataFrame:
    """The rows of ``weeks`` (one per week, ``week_start`` to ``data_date``) from the last update dated at least
    ``days`` calendar days before ``data_date`` up to it: days are compared, not hours. Empty without such an update."""
    upto = weeks[weeks["data_date"] <= data_date]
    too_recent_from = data_date.normalize() - pd.Timedelta(days=days - 1)
    starts = upto.loc[upto["week_start"] < too_recent_from, "week_start"]
    return upto[upto["week_start"] >= starts.max()]


def moving_window(gains: pd.DataFrame, data_date: pd.Timestamp, days: int = 28) -> pd.Series | None:
    """The weeks of ``weekly_gains`` summed from the last update dated at least ``days`` calendar days before
    ``data_date`` up to it: the four gains (missing when one week misses it), ``window_start``,
    ``weeks`` and ``baseline_changes``. None without such an update.

    A ratio of these sums weighs each week by what the plan asked: earned / planned hours is the SPI of
    the window, ES gained / time elapsed its pace (Lipke). The mean of the weekly ratios would not.
    """
    window = weeks_in_window(gains, data_date, days)
    if window.empty:
        return None
    sums = window[GAIN_COLUMNS].astype(float).sum(skipna=False)
    counts = {"window_start": window["week_start"].min(), "weeks": len(window)}
    return pd.Series({**sums, **counts, "baseline_changes": int(window["baseline_changed"].eq(True).sum())})


def window_weeks(gains: pd.DataFrame, data_date: pd.Timestamp, hours_per_day: float, days: int = 28) -> pd.DataFrame:
    """The weeks ``moving_window`` sums at ``data_date``, one row each, oldest first: the hours earned and
    planned, the plan days gained and elapsed (``es_gain_min`` and ``at_gain_min`` over ``hours_per_day``)
    ``baseline_changed`` and the ``baseline`` read. Empty without a window. Reading them apart from their
    sum shows which week weighs on the window, and which one closes on another plan than it is read on."""
    window = moving_window(gains, data_date, days)
    if window is None:
        columns = ["week_start", "data_date", "ev_gain_hr", "pv_gain_hr", "es_gain_plan_d", "at_gain_plan_d"]
        return pd.DataFrame(columns=[*columns, "baseline_changed", "baseline"])
    weeks = gains[(gains["week_start"] >= window["window_start"]) & (gains["data_date"] <= data_date)]
    minutes_per_day = 60 * hours_per_day
    return pd.DataFrame(
        {
            "week_start": weeks["week_start"],
            "data_date": weeks["data_date"],
            "ev_gain_hr": weeks["ev_gain_hr"].astype(float),
            "pv_gain_hr": weeks["pv_gain_hr"].astype(float),
            "es_gain_plan_d": weeks["es_gain_min"].astype(float) / minutes_per_day,
            "at_gain_plan_d": weeks["at_gain_min"].astype(float) / minutes_per_day,
            "baseline_changed": weeks["baseline_changed"],
            "baseline": weeks["baseline"],
        }
    ).reset_index(drop=True)


def copied_lag(snapshot: Snapshot, baseline: Baseline) -> tuple[int, float]:
    """The tasks in progress of ``snapshot`` that the baseline's own project had already started, with an
    EV finish before the baseline's status date, and the hours they are behind (PV - EV summed, among
    the tasks the Earned Schedule measures). P6 stops moving the planned dates of a task once it has
    started (Oracle, P6 EPPM User Guide, "Planned Dates"): a baseline copied from a project under way
    asks for these hours before its own status date, and the ES, the time gap, the TSPI and the
    forecasts of the update carry that lag from the copy on. A task late against a baseline made before
    it started is plainly late, not counted here."""
    values = earned(snapshot, baseline)
    has_dates = values["bl_start"].notna() & values["bl_finish"].notna()
    measured = values[values["in_snapshot"] & (values["bl_labor_hr"] != 0) & has_dates]
    copy_date = baseline.snapshot.data_date
    if copy_date is None or measured.empty:
        return 0, 0.0
    in_progress = snapshot.by_code.loc[measured.index, "status"] == "In progress"
    started_at_copy = baseline.snapshot.by_code.reindex(measured.index)["act_start_date"].notna()
    passed_at_copy = measured["bl_finish"] < pd.Timestamp(copy_date)
    lagging = measured[in_progress & started_at_copy & passed_at_copy]
    return len(lagging), float((lagging["pv_hr"] - lagging["ev_hr"]).sum())


def gain_ratio(sums: pd.Series | None, gained: str, asked: str) -> float | None:
    """``gained`` / ``asked`` of summed gains: earned over planned hours is the SPI of these weeks, ES
    gained over time elapsed their pace. None without sums, when one is missing, or when nothing was
    asked."""
    if sums is None or pd.isna(sums[gained]) or pd.isna(sums[asked]) or not sums[asked] > 0:
        return None
    return float(sums[gained] / sums[asked])


def gains_since_first(gains: pd.DataFrame, data_date: pd.Timestamp) -> pd.Series:
    """``GAIN_COLUMNS`` summed over the weeks of ``weekly_gains`` up to ``data_date`` that hold all four:
    a week read before the plan starts has no ES and is left out. ``weeks`` of them are loaded, ``weeks_read``
    are summed."""
    upto = gains[gains["data_date"] <= data_date]
    read = upto.dropna(subset=GAIN_COLUMNS)
    return pd.Series({**read[GAIN_COLUMNS].astype(float).sum(), "weeks": len(upto), "weeks_read": len(read)})


def spi_of_weeks(weeks: pd.DataFrame) -> float | None:
    """The hours earned over the hours asked in ``weeks``, summed; None when nothing was asked, or a week misses one."""
    return gain_ratio(weeks[["ev_gain_hr", "pv_gain_hr"]].astype(float).sum(skipna=False), "ev_gain_hr", "pv_gain_hr")


def spi_by_window(weeks: pd.DataFrame, days: int = 28) -> pd.DataFrame:
    """For each update that closes a week: ``spi_4w``, the ``spi_of_weeks`` of its ``weeks_in_window`` (missing
    without a window)."""
    ratios = [spi_of_weeks(weeks_in_window(weeks, when, days)) for when in weeks["data_date"]]
    return pd.DataFrame({"data_date": weeks["data_date"], "spi_4w": pd.Series(ratios, dtype=float)})


def priced_assignment_count(snapshot: Snapshot) -> int:
    """Number of resource assignments of the update that carry a budgeted cost (``target_cost``)."""
    return int((snapshot.assignments["target_cost"].fillna(0.0) != 0).sum())


def forecast_curve(snapshot: Snapshot) -> pd.DataFrame:
    """Cumulative hours at the data date (AC) then at every midnight to the day after the last
    finish: AC plus the remaining hours of open work spread over working time from each activity's
    remaining start (``remaining_starts``, not before the data date) to its finish. As in ``pv_curve``,
    a row holds the value at its instant."""
    activities = snapshot.activities
    open_work = activities[~activities["is_complete"]].copy()
    data_date = snapshot.data_date
    actual_hr = float(activities["labor_actual_hr"].sum())
    if data_date is None:
        return pd.DataFrame({"date": [], "fc_cum_hr": []})
    # remaining work cannot happen before the data date, nor finish before it starts
    starts = remaining_starts(open_work)
    open_work["fc_start"] = starts.where(starts > data_date, data_date)
    open_work["fc_finish"] = open_work["finish"].where(
        open_work["finish"] > open_work["fc_start"], open_work["fc_start"]
    )
    with_remaining = open_work[(open_work["labor_remaining_hr"] > 0) & open_work["fc_finish"].notna()]
    if with_remaining.empty:
        return pd.DataFrame({"date": [data_date], "fc_cum_hr": [actual_hr]})
    day = pd.Timedelta(days=1)
    midnights = pd.date_range(data_date.normalize() + day, with_remaining["fc_finish"].max().normalize() + day)
    instants = midnights.union([data_date])
    spread = _Spread.build(snapshot, with_remaining, "labor_remaining_hr", "fc_start", "fc_finish", "clndr_id")
    return pd.DataFrame({"date": instants, "fc_cum_hr": actual_hr + spread.at(instants)})


def bei_series(
    store: SnapshotStore,
    bei_metrics: Mapping[str, Metric],
    baseline_for: BaselineOf,
    result_of: Callable[[Metric, Snapshot], CheckResult] | None = None,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """Baseline Execution Index of every update under the P6 and DCMA definitions.

    ``bei_metrics`` holds the ``bei`` metric of the "P6" and "DCMA" standards; ``baseline_for``
    gives each snapshot its own baseline. ``result_of(metric, snapshot)``, when given, supplies
    each result instead (the app's per-session cache). ``code_filter``: the index of each update's
    tasks of that code against their own baseline tasks (``update_and_baseline_of_code``); the results
    of ``result_of`` are those of the whole project, so each one is then computed here.
    Columns: data_date, bei_p6, bei_dcma.
    """

    def run(metric: Metric, snapshot: Snapshot) -> CheckResult:
        if result_of is not None and code_filter is None:
            return result_of(metric, snapshot)
        baseline = baseline_for(snapshot)
        if baseline is None:
            return run_metric(metric, AnalysisContext(snapshot, baseline=None))
        update, its_baseline = update_and_baseline_of_code(snapshot, baseline, code_filter)
        return run_metric(metric, AnalysisContext(update, baseline=its_baseline))

    rows = [
        {
            "data_date": snapshot.data_date,
            "bei_p6": run(bei_metrics["P6"], snapshot).value,
            "bei_dcma": run(bei_metrics["DCMA"], snapshot).value,
        }
        for snapshot in store
    ]
    return pd.DataFrame(rows)
