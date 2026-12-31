"""Per baseline task, at the status date: Schedule % and Performance %, PV and EV, in hours and in cost.

PV = baseline hours x Schedule % Complete, the share of the baseline duration elapsed in working time.
EV = baseline hours x Performance % Complete, by the technique of the task's WBS element (activity %
complete, 0/100, 50/50 or a custom %). A task of 80 h, half way through its baseline dates and 30 %
complete: PV = 40 h, EV = 24 h. Cost: BAC from the budgeted costs, PV assignment by assignment,
EV = BAC x Performance %. docs/formulas.md, "3. Earned value".
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ...schedule.ev_techniques import performance_pct
from .spread import elapsed_share

# Planned Value Cost spreads an assignment over the date difference of the P6 glossary: working
# time of the assignment's calendar (assumed, no P6 output settles it) or calendar time (False).
PV_COST_WORKING_TIME = True


def earned(snapshot: Snapshot, baseline: Baseline) -> pd.DataFrame:
    """Return one row per baseline task: BL hours and cost, Schedule % and Performance % now, PV and EV.

    ``bl_labor_hr`` / ``bl_start`` / ``bl_finish`` here are the EV basis values (``baseline.EV_BASES``):
    the hours and dates PV and EV are computed from. ``in_snapshot``: the update holds the task.
    """
    result = _baseline_and_update_values(snapshot, baseline)
    result["in_snapshot"] = result["task_name"].notna()
    result["pct_complete"] = result["pct_complete"].fillna(0.0)
    result["perf_pct"] = result["perf_pct"].fillna(0.0)
    result["ev_technique"] = result["ev_technique"].fillna("activity")
    has_data_date = snapshot.data_date is not None
    result["schedule_pct"] = schedule_pct(baseline, snapshot.data_date) if has_data_date else np.nan
    result["pv_hr"] = result["bl_labor_hr"] * result["schedule_pct"].fillna(0.0) / 100
    result["ev_hr"] = result["bl_labor_hr"] * result["perf_pct"] / 100
    result["pv_cost"] = planned_value_cost(baseline, snapshot.data_date) if has_data_date else 0.0
    result["ev_cost"] = result["bl_cost"] * result["perf_pct"] / 100
    return result


def _baseline_and_update_values(snapshot: Snapshot, baseline: Baseline) -> pd.DataFrame:
    """Return the baseline's tasks with what the update says of each, empty where it no longer holds one."""
    without_bl_values = baseline.frame.drop(columns=["bl_labor_hr", "bl_start", "bl_finish"])
    baseline_ev = without_bl_values.rename(
        columns={"ev_labor_hr": "bl_labor_hr", "ev_start": "bl_start", "ev_finish": "bl_finish"}
    )
    planned = baseline_ev[["bl_name", "bl_labor_hr", "bl_start", "bl_finish", "bl_cost"]]
    current_columns = ["task_name", "wbs_code", "wbs_l1", "pct_complete", "labor_actual_hr", "labor_remaining_hr"]
    with_current = planned.join(snapshot.by_code[current_columns], how="left")
    return with_current.join(performance_pct(snapshot), how="left")


def schedule_pct(baseline: Baseline, when: pd.Timestamp) -> pd.Series:
    """Return the P6 Schedule % Complete of each baseline task at ``when``, on the EV basis dates.

    UNRESOLVED: the P6 Professional 26 help measures it on the baseline duration for Planned Value
    Labor Units and up to the current Planned Finish for Planned Value Cost; the baseline finish is
    used (docs/backlog.md, "Earned value against Oracle P6").
    """
    # unrounded: per-activity PV must sum to ev_point's PV; tables round on display
    return 100 * elapsed_share(baseline.snapshot, baseline.frame, "ev_start", "ev_finish", "bl_clndr_id", when)


def planned_value_cost(baseline: Baseline, when: pd.Timestamp) -> pd.Series:
    """Return the Planned Value Cost of each baseline task at ``when``.

    Its assignments count one by one on their own dates, the rest of its budget (expenses, no resource)
    on the task's dates. The task's share runs to the baseline finish, as in ``schedule_pct``
    (UNRESOLVED there).
    """
    frame, costs = baseline.frame, baseline.assignment_costs
    assignment_shares = elapsed_share(
        baseline.snapshot, costs, "start", "finish", "clndr_id", when, PV_COST_WORKING_TIME
    )
    planned_by_assignment = costs["cost"] * assignment_shares.fillna(0.0)
    planned_on_assignments = planned_by_assignment.groupby(costs["task_code"]).sum()
    planned_on_assignments = planned_on_assignments.reindex(frame.index).fillna(0.0)
    budget_on_assignments = costs.groupby("task_code")["cost"].sum().reindex(frame.index).fillna(0.0)
    task_shares = elapsed_share(
        baseline.snapshot, frame, "ev_start", "ev_finish", "bl_clndr_id", when, PV_COST_WORKING_TIME
    )
    budget_elsewhere = frame["bl_cost"] - budget_on_assignments
    return planned_on_assignments + budget_elsewhere * task_shares.fillna(0.0)
