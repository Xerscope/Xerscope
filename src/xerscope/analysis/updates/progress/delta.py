"""The progress delta, "actual W - actual W-1": the % complete and the earned hours each activity gained.

Example without a baseline: an activity of 200 budgeted hours goes from 30 % to 45 % in the week: ``pct_delta`` 15,
``earned_hr_week`` 200 x 15 / 100 = 30 hours. With a baseline the week's earned hours are its gain of earned value,
on the baseline hours and the WBS earned value technique.

The roll-up adds the hours per level-1 WBS, with a Project row for the total.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import Baseline, relinked, under_earlier_ids
from ...schedule.ev_techniques import performance_pct
from ...schedule.task_filters import CodeFilter

# --- per activity ---------------------------------------------------------------------------------------


def progress_delta(previous: Snapshot, current: Snapshot, baseline: Baseline | None = None) -> pd.DataFrame:
    """Return, per activity of either update, % complete W-1, W and its change, earned and actual hours of the week.

    An activity deleted since W-1 gives its earned hours back, so the week's figures still add up to the change in
    EV. A baseline without labour hours (``bac_hours`` 0) weighs nothing: read as no baseline.
    """
    codes = current.by_code.index.union(previous.by_code.index, sort=False)
    delta = _activities_of_either_update(previous, current, codes)
    _add_percent_complete(delta, previous, current, codes)
    if baseline is None or baseline.bac_hours <= 0:
        _add_earned_hours_of_budget(delta)
    else:
        _add_earned_hours_of_baseline(delta, previous, current, codes, baseline)
    _add_actual_hours(delta, previous, current, codes)
    delta["new"] = ~codes.isin(previous.by_code.index)
    delta["deleted"] = ~codes.isin(current.by_code.index)
    return delta.reset_index()


def linked_progress_delta(
    previous: Snapshot, current: Snapshot, baseline: Baseline | None, link_by_guid: bool
) -> tuple[pd.DataFrame, Snapshot]:
    """Return ``progress_delta`` and the later update as the delta reads it.

    With ``link_by_guid``, a task renumbered in the week is one task, under its earlier Activity ID, in the later
    update and in the baseline: it earns its change in EV. ``baseline``: as read, not linked to either update.
    """
    if not link_by_guid:
        return progress_delta(previous, current, baseline), current
    closing = under_earlier_ids(previous, current)
    linked_baseline = relinked(baseline, closing) if baseline is not None else None
    return progress_delta(previous, closing, linked_baseline), closing


def _activities_of_either_update(previous: Snapshot, current: Snapshot, codes: pd.Index) -> pd.DataFrame:
    """Return the activities ``codes`` as W gives them; one deleted since W-1 as W-1 gave it, status "deleted"."""
    columns = ["task_name", "wbs_code", "wbs_l1", "status", "labor_budget_hr", "labor_actual_hr"]
    delta = current.by_code[columns].reindex(codes)
    deleted = ~codes.isin(current.by_code.index)
    if deleted.any():
        delta.loc[deleted, columns] = previous.by_code.loc[codes[deleted], columns].to_numpy()
        delta.loc[deleted, "status"] = "deleted"
    return delta


def _add_percent_complete(delta: pd.DataFrame, previous: Snapshot, current: Snapshot, codes: pd.Index) -> None:
    """Write % complete in W-1 and W (0 when the activity is absent) and the points gained."""
    delta["pct_prev"] = previous.by_code["pct_complete"].reindex(codes).fillna(0.0)
    delta["pct_now"] = current.by_code["pct_complete"].reindex(codes).fillna(0.0)
    delta["pct_delta"] = (delta["pct_now"] - delta["pct_prev"]).round(2)


def _add_earned_hours_of_budget(delta: pd.DataFrame) -> None:
    """Write the hours earned without a baseline: budget hours x change in % complete."""
    # not pct_delta: it is rounded for display
    delta["earned_hr_week"] = delta["labor_budget_hr"] * (delta["pct_now"] - delta["pct_prev"]) / 100


def _add_earned_hours_of_baseline(
    delta: pd.DataFrame, previous: Snapshot, current: Snapshot, codes: pd.Index, baseline: Baseline
) -> None:
    """Write the week's gain of EV, as on the Earned value page, so the weekly figures add up to EV.

    Baseline hours x change in Performance % Complete (WBS EV technique). The budget column shows the baseline
    hours, the weights EV uses.
    """
    baseline_hours = baseline.frame["ev_labor_hr"].reindex(codes).fillna(0.0)
    performance_now = performance_pct(current)["perf_pct"].reindex(codes).fillna(0.0)
    performance_before = performance_pct(previous)["perf_pct"].reindex(codes).fillna(0.0)
    delta["labor_budget_hr"] = baseline_hours
    delta["earned_hr_week"] = baseline_hours * (performance_now - performance_before) / 100


def _add_actual_hours(delta: pd.DataFrame, previous: Snapshot, current: Snapshot, codes: pd.Index) -> None:
    """Write the actual labour hours booked in the week: those of W less those of W-1."""
    actual_now = current.by_code["labor_actual_hr"].reindex(codes).fillna(0.0)
    actual_before = previous.by_code["labor_actual_hr"].reindex(codes).fillna(0.0)
    delta["actual_hr_week"] = actual_now - actual_before


# --- the rows to show -------------------------------------------------------------------------------------


def progressed_tasks(delta: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of ``progress_delta`` that moved: % complete, earned hours or actual hours changed."""
    is_moved = (delta["pct_delta"] != 0) | (delta["earned_hr_week"] != 0) | (delta["actual_hr_week"] != 0)
    return delta[is_moved]


def progress_of_code(
    delta: pd.DataFrame, code_filter: CodeFilter, previous: Snapshot, current: Snapshot
) -> pd.DataFrame:
    """Return the rows of ``progress_delta`` of the tasks ``code_filter`` holds.

    Held in W's file; in W-1's for a task deleted since, which has no code in W.
    """
    held_before = delta["task_code"].isin(code_filter.tasks(previous))
    held_now = delta["task_code"].isin(code_filter.tasks(current))
    return delta[delta["deleted"] & held_before | ~delta["deleted"] & held_now]


# --- the roll-up --------------------------------------------------------------------------------------


def rollup_delta(delta: pd.DataFrame, by: str = "wbs_l1") -> pd.DataFrame:
    """Return the hours and the %-points gained per group, weighted by budget hours, and a Project row."""
    groups = delta.groupby(by, sort=False)
    progressed = (delta["pct_delta"] > 0).groupby(delta[by], sort=False).sum()
    rollup = pd.DataFrame(
        {
            "budget_hr": groups["labor_budget_hr"].sum(),
            "earned_hr_week": groups["earned_hr_week"].sum(),
            "actual_hr_week": groups["actual_hr_week"].sum(),
            "activities_progressed": progressed,
        }
    )
    has_budget = rollup["budget_hr"] > 0
    rollup["progress_pts"] = np.where(has_budget, 100 * rollup["earned_hr_week"] / rollup["budget_hr"], np.nan)
    rollup.loc["Project"] = _project_total(rollup)
    return rollup.reset_index().rename(columns={"index": by})


def _project_total(rollup: pd.DataFrame) -> pd.Series:
    """Return the sums of the groups, the %-points taken from the total hours."""
    total = rollup.sum(numeric_only=True)
    total["progress_pts"] = 100 * total["earned_hr_week"] / total["budget_hr"] if total["budget_hr"] else np.nan
    return total


def project_progress(rollup: pd.DataFrame) -> pd.Series:
    """Return the Project row of ``rollup_delta`` by level-1 WBS: the total of every group."""
    return rollup[rollup["wbs_l1"] == "Project"].iloc[0]
