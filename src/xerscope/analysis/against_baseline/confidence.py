"""How far an SPI can be trusted when tasks changed between the two schedules it compares.

P6 keeps the hours of the plan compared against: a task whose budget changed is read at its old budget, one added
earns nothing, one deleted is not counted. The SPI stays P6's; what is said here is the share of the hours no change
touches, and how far the SPI would move if the changed tasks were counted another way.
"""

from __future__ import annotations

import math
from dataclasses import replace
from itertools import product

import numpy as np
import pandas as pd

from xerscope.analysis.against_baseline.evm import CodeFilter, earned
from xerscope.analysis.schedule.baseline import Baseline
from xerscope.analysis.schedule.ev_techniques import performance_pct
from xerscope.xer import Snapshot

SAME = "same"
REBUDGETED = "budget changed"
ADDED = "added"
DELETED = "deleted"
CONFIDENCE_LOW_BELOW = 90  # %: the share of matched tasks under which the pages already warn of a baseline
HOURS = ["pv_hr", "ev_hr", "pv_now_hr", "ev_now_hr"]
COMPARED_COLUMNS = ["task_name", "change", "budget_before_hr", "budget_now_hr", "pct_prev", "pct_now", *HOURS]


def compared_tasks(before: Snapshot, now: Snapshot, planned_and_earned: pd.DataFrame) -> pd.DataFrame:
    """Return one row per task of either schedule (index: task_code): what changed, and its hours read both ways.

    ``planned_and_earned``: ``pv_hr`` and ``ev_hr`` of the tasks of ``before``, at its budget, as P6 reads them.
    ``pv_now_hr`` and ``ev_now_hr`` start as these, or empty for a task added: the caller sets them for its period.
    """
    old, new = before.by_code, now.by_code
    codes = old.index.union(new.index)
    tasks = pd.DataFrame(
        {
            "task_name": new["task_name"].reindex(codes).fillna(old["task_name"].reindex(codes)),
            "change": SAME,
            "budget_before_hr": old["labor_budget_hr"].astype(float).reindex(codes),
            "budget_now_hr": new["labor_budget_hr"].astype(float).reindex(codes),
            "pct_prev": performance_pct(before)["perf_pct"].reindex(codes),
            "pct_now": performance_pct(now)["perf_pct"].reindex(codes),
        }
    )
    moved_hr = (tasks["budget_now_hr"] - tasks["budget_before_hr"]).abs().round(2)
    tasks.loc[moved_hr > 0, "change"] = REBUDGETED
    tasks.loc[~codes.isin(old.index), "change"] = ADDED
    tasks.loc[~codes.isin(new.index), "change"] = DELETED
    hours = planned_and_earned[["pv_hr", "ev_hr"]].reindex(codes).fillna(0.0)
    hours.loc[tasks["change"] == DELETED, "ev_hr"] = 0.0
    return tasks.join(hours).assign(pv_now_hr=hours["pv_hr"], ev_now_hr=hours["ev_hr"])[COMPARED_COLUMNS]


def tasks_since_baseline(snapshot: Snapshot, baseline: Baseline, code_filter: CodeFilter | None = None) -> pd.DataFrame:
    """Return ``compared_tasks`` of an update against its baseline, planned and earned up to the status date.

    Budgeted hours on every basis: under "At Completion values" the hours at completion are another unit than the
    budgets that tell a change. At the budget of the update, the planned hours of a task grow with it: more hours for
    the same work are no progress. A task added has no baseline date: nothing planned, its hours done counted as earned.
    ``code_filter``: the tasks it holds in the update, and those deleted since that it holds in the baseline.
    """
    budgets = replace(baseline, frame=baseline.frame.assign(ev_labor_hr=baseline.frame["bl_labor_hr"]))
    earned_values = earned(snapshot, budgets)
    tasks = compared_tasks(baseline.snapshot, snapshot, earned_values)
    growth = tasks["budget_now_hr"] / tasks["budget_before_hr"].where(tasks["budget_before_hr"] > 0)
    rebudgeted, added = tasks["change"] == REBUDGETED, tasks["change"] == ADDED
    done_hr = tasks["budget_now_hr"] * tasks["pct_now"] / 100
    planned_share = earned_values["schedule_pct"].reindex(tasks.index).fillna(0.0) / 100
    planned_hr = (tasks["pv_hr"] * growth).fillna(tasks["budget_now_hr"] * planned_share)  # a budget that was 0
    tasks["pv_now_hr"] = tasks["pv_now_hr"].mask(rebudgeted, planned_hr)
    tasks["ev_now_hr"] = (
        tasks["ev_now_hr"].mask(rebudgeted, (tasks["ev_hr"] * growth).fillna(done_hr)).mask(added, done_hr)
    )
    if code_filter is None:
        return tasks
    deleted = set(tasks.index[tasks["change"] == DELETED]) & code_filter.tasks(baseline.snapshot)
    return tasks[tasks.index.isin(code_filter.tasks(snapshot) | deleted)]


def confidence_pct(tasks: pd.DataFrame) -> float | None:
    """Return the share of the hours planned or earned that is on tasks no change touched; None without any hour.

    Each task weighs the largest of its hours planned and earned, at either budget: a task added weighs what it did, a
    task deleted what it was asked.
    """
    weight = hours_at_stake(tasks)
    if weight.sum() <= 0:
        return None
    return float(100 * weight[tasks["change"] == SAME].sum() / weight.sum())


def hours_at_stake(tasks: pd.DataFrame) -> pd.Series:
    """Return the weight of each task of ``compared_tasks``: the largest of its hours planned and earned."""
    return tasks[HOURS].abs().max(axis=1).fillna(0.0)


def spi_range(tasks: pd.DataFrame) -> tuple[float, float] | None:
    """Return the lowest and highest SPI over the ways of counting the changed tasks; None when nothing was planned.

    A budget changed: read at the old budget (P6), at the new one, or left out. A task added: left out (P6), or its
    hours earned. A task deleted: left out (P6), or its hours planned and not done.
    """
    hours = tasks.groupby("change")[HOURS].sum().reindex([SAME, REBUDGETED, ADDED, DELETED], fill_value=0.0)
    same, rebudgeted, added, deleted = hours.itertuples(index=False)
    ways = product(
        [(0.0, 0.0), (rebudgeted.pv_hr, rebudgeted.ev_hr), (rebudgeted.pv_now_hr, rebudgeted.ev_now_hr)],
        [(0.0, 0.0), (0.0, added.ev_now_hr)],
        [(0.0, 0.0), (deleted.pv_hr, 0.0)],
    )
    totals = np.array([(same.pv_hr, same.ev_hr)]) + np.array([np.sum(way, axis=0) for way in ways])
    planned = totals[totals[:, 0].round(2) > 0]
    if len(planned) == 0:
        return None
    ratios = planned[:, 1] / planned[:, 0]
    return float(ratios.min()), float(ratios.max())


def changed_tasks(tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the tasks added, deleted or given another budget, those with the most hours at stake first."""
    changed = tasks[tasks["change"] != SAME]
    # by value: a task changed in two weeks is there twice
    return changed.assign(at_stake_hr=hours_at_stake(changed)).sort_values(
        "at_stake_hr", ascending=False, kind="stable"
    )


def confidence_reading(tasks: pd.DataFrame, index: str = "SPI", ev_basis: str = "") -> str:
    """Say the confidence in ``index``, its range and what changed, in one or two sentences; empty without hours.

    On the ``ev_basis`` at completion, ``index`` is in other hours than these: said.
    """
    said = _confidence_sentences(tasks, index)
    if said and ev_basis == "at_completion_current":
        said += f" The confidence is read on budgeted hours, the {index} on At Completion hours."
    return said


def _confidence_sentences(tasks: pd.DataFrame, index: str) -> str:
    """Return the confidence, what changed and the range; empty without hours."""
    share = confidence_pct(tasks)
    if share is None:
        return ""
    counts = pd.Series(tasks.index, index=tasks["change"]).groupby(level=0).nunique()  # a task counts once
    said = {ADDED: "added", DELETED: "deleted", REBUDGETED: "with another budget"}
    changes = ", ".join(f"{counts[change]} {text}" for change, text in said.items() if change in counts)
    # rounded down: 100 % is said only when no hour is on a changed task
    head = f"Confidence in the {index}: {math.floor(round(share, 6))} %."
    if not changes:
        return f"{head} Same tasks and budgets in both schedules."
    reach = spi_range(tasks)
    # P6 reads the tasks not deleted, at the old budget: without planned hours there the index has no value to bound
    p6_planned_hr = tasks.loc[tasks["change"].isin([SAME, REBUDGETED]), "pv_hr"].sum()
    if reach is None or round(p6_planned_hr, 2) <= 0:
        return f"{head} Tasks: {changes}."
    low, high = (f"{value:.2f}" for value in reach)
    if low == high:
        return f"{head} Tasks: {changes}. It is {low} however they are counted."
    return f"{head} Tasks: {changes}. Counted another way, it would be between {low} and {high}."
