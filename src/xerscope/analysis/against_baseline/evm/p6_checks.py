"""Two diagnostics that set xerscope's PV and EV against P6's figures. No KPI uses them.

``pv_labor_check``: PV by task against PV summed assignment by assignment. A task of 80 h half elapsed
reads 40 h; assignments of 60 h over the first half of the task and 20 h over the second read 60 h at the
same date, a gap of +20 h.
``pv_p6_comparison``: PV and EV against the columns of a P6 Activities export, task by task.

docs/formulas.md, "3. Earned value", part "Diagnostics against P6", gives every column.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import Baseline
from . import activity_values
from .activity_values import earned
from .spread import elapsed_share

PV_LABOR_COLUMNS = [
    "data_date", "ev_basis", "baseline_activities", "activities", "deleted_activities",
    "assignments", "labor_assignments", "labor_assignments_with_curve",
    "bl_hr_with_curve", "bac_activity_hr", "bac_assignment_hr", "pv_activity_hr", "pv_assignment_hr", "gap_hr",
    "pv_calendar_time_hr", "pv_end_of_day_hr", "pv_calendar_time_end_of_day_hr",
]  # fmt: skip
PV_LABOR_STATUS_COLUMNS = ["status", "activities", "pv_activity_hr", "pv_assignment_hr", "gap_hr"]
SCHEDULE_STATUSES = ["not started", "in progress", "complete"]

PV_P6_TOLERANCE_HR = 0.01  # P6 shows two decimals: below this a difference is rounding
PV_P6_PCT_TOLERANCE = 0.01  # same, in percentage points of Schedule % Complete
PCT_BANDS = ["0", "in progress", "100", "absent"]
PV_P6_OPTIONAL = ["status", "bl_hr", "bl_start", "bl_finish", "start", "finish"]
PV_P6_REQUIRED = ["pv_hr", "ev_hr", "schedule_pct"]


@dataclass
class _LaborPv:
    """The tasks and labour assignments ``pv_labor_check`` counts."""

    values: pd.DataFrame  # the tasks of ``earned`` the update holds, with their PV by assignment
    costs: pd.DataFrame  # every assignment of those tasks
    labor: pd.DataFrame  # the labour ones among them
    has_labor: np.ndarray  # per task of ``values``


def pv_labor_check(snapshot: Snapshot, baseline: Baseline | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the PV labour units by task against the same by assignment, at the data date.

    Two tables without any task code: the totals (one row), then the split by Schedule % (not started, in
    progress, complete). ``gap_hr`` = assignment - task. Empty without a baseline or a data date. A
    diagnostic for curves and assignment dates, not P6's rule (docs/formulas.md, "3. Earned value").
    """
    if baseline is None or snapshot.data_date is None:
        return pd.DataFrame(columns=PV_LABOR_COLUMNS), pd.DataFrame(columns=PV_LABOR_STATUS_COLUMNS)
    check = _labor_pv(snapshot, baseline)
    totals = _labor_totals(snapshot.data_date, baseline, check)
    return totals, _labor_by_status(check.values)


def _labor_pv(snapshot: Snapshot, baseline: Baseline) -> _LaborPv:
    """Return each task's PV by its labour assignments; a task without one keeps its own PV."""
    values = earned(snapshot, baseline)
    values = values[values["in_snapshot"]]  # the population of ev_point
    costs = baseline.assignment_costs
    costs = costs[costs["task_code"].isin(values.index)]
    labor = costs[costs["labor"].astype(bool)]
    shares = elapsed_share(
        baseline.snapshot, labor, "start", "finish", "clndr_id", snapshot.data_date,
        activity_values.PV_COST_WORKING_TIME,
    ).fillna(0.0)  # fmt: skip
    planned_hr = labor["labor_hr"] * shares
    by_assignment = planned_hr.groupby(labor["task_code"]).sum()
    has_labor = values.index.isin(labor["task_code"])
    assignment_pv = values.index.map(by_assignment).fillna(0.0)
    values["pv_assignment_hr"] = np.where(has_labor, assignment_pv, values["pv_hr"])
    values["gap_hr"] = values["pv_assignment_hr"] - values["pv_hr"]
    return _LaborPv(values, costs, labor, has_labor)


def _labor_totals(data_date: pd.Timestamp, baseline: Baseline, check: _LaborPv) -> pd.DataFrame:
    """Return the one row of totals, with the task PV under the other conventions P6 might use."""
    values, labor = check.values, check.labor
    assigned_hr = labor.groupby("task_code")["labor_hr"].sum()
    curved = labor[labor["curve"].astype(bool)]
    end_of_day = data_date.normalize() + pd.Timedelta(days=1)
    frame = baseline.frame.loc[values.index]
    calendar_time_hr = _task_pv_hr(baseline, frame, data_date, working_time=False)
    end_of_day_hr = _task_pv_hr(baseline, frame, end_of_day, working_time=True)
    calendar_time_end_of_day_hr = _task_pv_hr(baseline, frame, end_of_day, working_time=False)
    row = {
        "data_date": data_date,
        "ev_basis": baseline.ev_basis,
        "baseline_activities": len(baseline.frame),
        "activities": len(values),
        "deleted_activities": len(baseline.frame) - len(values),
        "assignments": len(check.costs),
        "labor_assignments": len(labor),
        "labor_assignments_with_curve": len(curved),
        "bl_hr_with_curve": float(curved["labor_hr"].sum()),
        "bac_activity_hr": float(values["bl_labor_hr"].sum()),
        "bac_assignment_hr": float(assigned_hr.sum() + values.loc[~check.has_labor, "bl_labor_hr"].sum()),
        "pv_activity_hr": float(values["pv_hr"].sum()),
        "pv_assignment_hr": float(values["pv_assignment_hr"].sum()),
        "gap_hr": float(values["gap_hr"].sum()),
        "pv_calendar_time_hr": calendar_time_hr,
        "pv_end_of_day_hr": end_of_day_hr,
        "pv_calendar_time_end_of_day_hr": calendar_time_end_of_day_hr,
    }
    return pd.DataFrame([row])


def _task_pv_hr(baseline: Baseline, frame: pd.DataFrame, when: pd.Timestamp, working_time: bool) -> float:
    """Return the task PV of ``frame`` at ``when``, in working time or in calendar time."""
    shares = elapsed_share(baseline.snapshot, frame, "ev_start", "ev_finish", "bl_clndr_id", when, working_time)
    return float((frame["ev_labor_hr"] * shares.fillna(0.0)).sum())


def _labor_by_status(values: pd.DataFrame) -> pd.DataFrame:
    """Return the two PVs and their gap by Schedule %: 0 not started, 100 complete."""
    percent = values["schedule_pct"].fillna(0.0)
    started_status = np.where(percent >= 100, "complete", "in progress")
    status = np.where(percent <= 0, "not started", started_status)
    split = values.assign(status=status).groupby("status").agg(
        activities=("pv_hr", "size"), pv_activity_hr=("pv_hr", "sum"),
        pv_assignment_hr=("pv_assignment_hr", "sum"), gap_hr=("gap_hr", "sum"),
    )  # fmt: skip
    split = split.reindex(SCHEDULE_STATUSES).fillna(0.0)
    split["activities"] = split["activities"].astype(int)
    return split.rename_axis("status").reset_index()


@dataclass
class PvComparison:
    """``pv_p6_comparison``: four frames without activity code or name, and the per-activity list."""

    totals: pd.DataFrame
    cross: pd.DataFrame
    causes: pd.DataFrame
    by_calendar: pd.DataFrame
    activities: pd.DataFrame


@dataclass
class _Joined:
    """Both sides of the comparison, one row per Activity ID, with what the tables are cut by."""

    table: pd.DataFrame  # xerscope's columns, then P6's under a ``p6_`` prefix
    update: pd.DataFrame  # the update's activities, on the Activity IDs of xerscope's side
    in_ours: np.ndarray  # the row is on xerscope's side: baseline or update
    in_p6: np.ndarray  # the row is in the export
    in_gap: pd.Series  # its PV or its EV differs by more than the tolerance

    @property
    def is_matched(self) -> np.ndarray:
        """The activity is on both sides."""
        return self.in_ours & self.in_p6


def pv_p6_comparison(
    snapshot: Snapshot,
    baseline: Baseline,
    p6: pd.DataFrame,
    tolerance_hr: float = PV_P6_TOLERANCE_HR,
    p6_total_pv_hr: float | None = None,
) -> PvComparison:
    """Return the PV and EV labour units of ``earned`` set against a P6 Activities export, by Activity ID.

    ``p6``: indexed by task_code, with ``PV_P6_REQUIRED`` and optionally ``PV_P6_OPTIONAL`` columns. A blank
    value counts as 0; ``*_gap_hr`` = xerscope - P6, "in gap" beyond ``tolerance_hr``. ``p6_total_pv_hr``:
    the project PV total read in P6. Only ``activities`` holds codes and names; the columns of every table
    are in docs/formulas.md, "3. Earned value", part "Diagnostics against P6".
    """
    joined = _join_with_p6(snapshot, baseline, p6, tolerance_hr)
    totals = _group_totals(joined, p6, p6_total_pv_hr)
    cross = _gap_by_pct_band(joined)
    causes = _gap_causes(joined, tolerance_hr)
    by_calendar = _gap_by_calendar(joined, baseline)
    return PvComparison(totals, cross, causes, by_calendar, _activities_in_gap(joined))


def _join_with_p6(snapshot: Snapshot, baseline: Baseline, p6: pd.DataFrame, tolerance_hr: float) -> _Joined:
    """Return the outer join of xerscope's activities (baseline plus update) with the export's."""
    ours, update = _our_side(snapshot, baseline)
    prefixed = p6.rename(columns={"pv_hr": "p6_pv_hr", "ev_hr": "p6_ev_hr", "schedule_pct": "p6_schedule_pct"})
    theirs = prefixed.rename(columns={name: f"p6_{name}" for name in PV_P6_OPTIONAL})
    table = ours.drop(columns=["in_baseline", "in_update"]).join(theirs, how="outer")
    in_ours, in_p6 = table.index.isin(ours.index), table.index.isin(p6.index)
    table = table.assign(
        in_baseline=ours["in_baseline"].reindex(table.index, fill_value=False),
        in_update=ours["in_update"].reindex(table.index, fill_value=False),
    )
    for column in ["pv_hr", "ev_hr", "p6_pv_hr", "p6_ev_hr"]:
        table[column] = table[column].fillna(0.0)
    table["pv_gap_hr"] = table["pv_hr"] - table["p6_pv_hr"]
    table["ev_gap_hr"] = table["ev_hr"] - table["p6_ev_hr"]
    in_gap = (table["pv_gap_hr"].abs() > tolerance_hr) | (table["ev_gap_hr"].abs() > tolerance_hr)
    return _Joined(table, update, in_ours, in_p6, in_gap)


def _our_side(snapshot: Snapshot, baseline: Baseline) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return xerscope's columns for the baseline's and the update's activities, and the update on the same rows."""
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
    ours["in_baseline"] = in_baseline
    ours["in_update"] = in_update
    return ours, update


def _group_totals(joined: _Joined, p6: pd.DataFrame, p6_total_pv_hr: float | None) -> pd.DataFrame:
    """Return PV, EV and their gaps per group of activities.

    "all" = matched + only P6 + only xerscope; "in update, not in baseline" and "in baseline, not in
    update" cut across the three. With ``p6_total_pv_hr``, a last row holds the PV P6 counts on
    activities its view does not show: that total less the PV of the export's rows.
    """
    in_baseline, in_update = joined.table["in_baseline"].to_numpy(), joined.table["in_update"].to_numpy()
    groups = {
        "all": np.ones(len(joined.table), dtype=bool),
        "matched": joined.is_matched,
        "only P6": ~joined.in_ours,
        "only xerscope": ~joined.in_p6,
        "in update, not in baseline": in_update & ~in_baseline,
        "in baseline, not in update": in_baseline & ~in_update,
    }
    rows = [_group_row(joined.table, name, is_member) for name, is_member in groups.items()]
    totals = pd.DataFrame(rows).astype({"activities": "Int64"})
    if p6_total_pv_hr is not None:
        outside = p6_total_pv_hr - float(p6["pv_hr"].fillna(0.0).sum())
        totals.loc[len(totals)] = {"group": "P6 total - export rows", "pv_p6_hr": outside}
    return totals


def _group_row(table: pd.DataFrame, name: str, is_member: np.ndarray) -> dict:
    """Return the count and the sums of the activities of one group."""
    return {
        "group": name,
        "activities": int(is_member.sum()),
        "pv_xerscope_hr": float(table.loc[is_member, "pv_hr"].sum()),
        "pv_p6_hr": float(table.loc[is_member, "p6_pv_hr"].sum()),
        "pv_gap_hr": float(table.loc[is_member, "pv_gap_hr"].sum()),
        "ev_xerscope_hr": float(table.loc[is_member, "ev_hr"].sum()),
        "ev_p6_hr": float(table.loc[is_member, "p6_ev_hr"].sum()),
        "ev_gap_hr": float(table.loc[is_member, "ev_gap_hr"].sum()),
    }


def _pct_band(percent: pd.Series, is_present: pd.Series) -> pd.Series:
    """Return "0", "in progress" or "100" for each Schedule %, "absent" where the side has no value."""
    rounded = percent.round(2)
    band = np.select([rounded <= 0, rounded >= 100], ["0", "100"], "in progress")
    return pd.Series(np.where(is_present, band, "absent"), index=percent.index)


def _gap_by_pct_band(joined: _Joined) -> pd.DataFrame:
    """Return the PV gap by Schedule % band of xerscope x P6, in the order of ``PCT_BANDS``."""
    table = joined.table
    our_band = _pct_band(table["schedule_pct"].fillna(0.0), table["in_baseline"].to_numpy())
    p6_band = _pct_band(table["p6_schedule_pct"].fillna(0.0), joined.in_p6)
    banded = table.assign(xerscope_pct_band=our_band, p6_pct_band=p6_band)
    cross = banded.groupby(["xerscope_pct_band", "p6_pct_band"]).agg(
        activities=("pv_hr", "size"), pv_xerscope_hr=("pv_hr", "sum"), pv_p6_hr=("p6_pv_hr", "sum"),
        pv_gap_hr=("pv_gap_hr", "sum"),
    )  # fmt: skip
    cross = cross.reset_index()
    band_columns = ["xerscope_pct_band", "p6_pct_band"]
    for column in band_columns:
        cross[column] = pd.Categorical(cross[column], PCT_BANDS)
    cross = cross.sort_values(band_columns).reset_index(drop=True)
    for column in band_columns:
        cross[column] = cross[column].astype(str)
    return cross


def _gap_causes(joined: _Joined, tolerance_hr: float) -> pd.DataFrame:
    """Return the count of activities in gap by candidate cause; several can hold for one activity."""
    table, in_gap = joined.table, joined.in_gap
    row = {
        "gap_activities": int(in_gap.sum()),
        "pv_gap_hr": float(table.loc[in_gap, "pv_gap_hr"].sum()),
        "ev_gap_hr": float(table.loc[in_gap, "ev_gap_hr"].sum()),
        "only_p6": int((in_gap & ~joined.in_ours).sum()),
        "only_xerscope": int((in_gap & ~joined.in_p6).sum()),
        "bl_hr_differs": _count_other_bl_hours(joined, tolerance_hr),
        "schedule_pct_differs": int((in_gap & _has_other_schedule_pct(joined)).sum()),
        "not_started_in_update": int((in_gap & table["not_started"].fillna(False).astype(bool)).sum()),
    }
    return pd.DataFrame([row]).astype({"bl_hr_differs": "Int64"})


def _has_other_schedule_pct(joined: _Joined) -> pd.Series:
    """Tell, per matched baseline activity, whether P6 gives another Schedule %."""
    table = joined.table
    difference = (table["schedule_pct"] - table["p6_schedule_pct"].fillna(0.0)).abs()
    return joined.is_matched & table["in_baseline"].to_numpy() & (difference > PV_P6_PCT_TOLERANCE)


def _count_other_bl_hours(joined: _Joined, tolerance_hr: float):
    """Return the number of matched activities in gap whose BL hours differ; blank without the BL hours column."""
    table = joined.table
    if "p6_bl_hr" not in table:
        return pd.NA
    is_other = (table["bl_labor_hr"] - table["p6_bl_hr"]).abs() > tolerance_hr
    return int((joined.in_gap & joined.is_matched & is_other).sum())


def _gap_by_calendar(joined: _Joined, baseline: Baseline) -> pd.DataFrame:
    """Return the matched activities by calendar (``clndr_id``: the baseline's, else the update's)."""
    table = joined.table
    baseline_calendar = baseline.frame["bl_clndr_id"].reindex(table.index)
    update_calendar = joined.update["clndr_id"].reindex(table.index)
    calendar = baseline_calendar.where(table["in_baseline"], update_calendar)
    matched = table.loc[joined.is_matched]
    matched = matched.assign(clndr_id=calendar[joined.is_matched], in_gap=joined.in_gap[joined.is_matched])
    by_calendar = matched.groupby("clndr_id", dropna=False).agg(
        matched=("pv_hr", "size"), in_gap=("in_gap", "sum"), pv_xerscope_hr=("pv_hr", "sum"),
        pv_p6_hr=("p6_pv_hr", "sum"), pv_gap_hr=("pv_gap_hr", "sum"), ev_xerscope_hr=("ev_hr", "sum"),
        ev_p6_hr=("p6_ev_hr", "sum"), ev_gap_hr=("ev_gap_hr", "sum"),
    )  # fmt: skip
    return by_calendar.reset_index()


def _activities_in_gap(joined: _Joined) -> pd.DataFrame:
    """Return the activities in gap, largest PV or EV gap first, with their codes and names."""
    listed = [
        "task_name", "status", "p6_status", "bl_labor_hr", "p6_bl_hr", "schedule_pct", "p6_schedule_pct",
        "pv_hr", "p6_pv_hr", "pv_gap_hr", "ev_hr", "p6_ev_hr", "ev_gap_hr", "start", "finish", "p6_start",
        "p6_finish", "bl_start", "bl_finish", "p6_bl_start", "p6_bl_finish",
    ]  # fmt: skip
    table = joined.table
    activities = table.loc[joined.in_gap, [column for column in listed if column in table]]
    largest_gap = np.maximum(activities["pv_gap_hr"].abs(), activities["ev_gap_hr"].abs()).to_numpy()
    ranked = activities.iloc[np.argsort(-largest_gap, kind="stable")]
    return ranked.rename_axis("task_code").reset_index()
