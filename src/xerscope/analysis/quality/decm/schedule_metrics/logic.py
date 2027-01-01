"""DECM 06A204b, 06A205a and 06A208a: open ends, lags, and logic on summary tasks."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....schedule.baseline import Baseline
from ....schedule.populations import (
    Funnel,
    activity_funnel,
    as_flag,
    at_grain,
    flagged_activities,
    has_driving_predecessor,
    has_driving_successor,
    joined_sorted,
    values_of,
)
from ...rules import RuleOutput, rule


@dataclass(frozen=True)
class _OpenEnds:
    """Task by task, whether the logic leaves its start or its finish open."""

    open_start: pd.Series
    open_finish: pd.Series


@rule("decm_06a204b_dangling_logic", "%")
def decm_06a204b_dangling_logic(context) -> RuleOutput:
    """Open start or open finish.

    Counts: with an open start or finish / incomplete tasks and milestones
    Excludes: completed tasks, level of effort.
    Open start: a task whose predecessors are only FF / SF, or none; a milestone with no predecessor.
        Open finish: a task whose successors are only SS / SF, or none; a milestone with no successor.
    Exempt: the earliest baseline start (start test) and the latest baseline finish (finish test) of the
        whole IMS, LOE and finished activities included, every activity of the same date; the planned
        dates when no baseline is loaded or when the update is its own baseline.

    06A204b: open start = only FF/SF or no predecessor (milestone: none); open finish = only SS/SF or no
    successor (milestone: none); earliest baseline start / latest baseline finish exempt
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0").exclude("loe", "DECM 8.0")
    tasks = funnel.rows
    ends = _open_ends(tasks, context.snapshot.relationships)
    ends = _without_project_ends(context, tasks["task_code"], ends)
    reason = _open_end_text(tasks, ends)
    flagged = tasks[reason != ""]
    note = "first/last by baseline dates"
    if context.baseline is None:
        note = "no baseline: first/last by planned dates"
    return RuleOutput(
        flagged_activities(flagged, reason=reason[flagged.index]),
        len(flagged),
        len(tasks),
        note=note,
        checked=tasks,
        funnel=funnel,
    )


def _open_ends(tasks: pd.DataFrame, relationships: pd.DataFrame) -> _OpenEnds:
    """Read the open ends: a milestone needs any link on that end, a task one that drives that end."""
    codes = tasks["task_code"]
    has_predecessor = codes.isin(relationships["succ_code"]) | tasks["has_external_pred"]
    has_successor = codes.isin(relationships["pred_code"]) | tasks["has_external_succ"]
    # a link to another project counts by its type, as a link within the project does (block 9)
    is_start_driven = has_driving_predecessor(codes, relationships) | tasks["has_external_driving_pred"]
    drives_from_finish = has_driving_successor(codes, relationships) | tasks["has_external_driving_succ"]
    is_milestone = tasks["is_milestone"]
    return _OpenEnds(
        open_start=(~has_predecessor).where(is_milestone, ~is_start_driven),
        open_finish=(~has_successor).where(is_milestone, ~drives_from_finish),
    )


def _without_project_ends(context, codes: pd.Series, ends: _OpenEnds) -> _OpenEnds:
    """Exempt the project's first tasks from the start test and its last ones from the finish test.

    Both are looked up over every activity of the baseline, LOE and finished ones included (block 9: "earliest
    baseline start date in the IMS"): once the first activity is done, the next one in line is not the project
    start. Activities sharing the date are all exempt.
    """
    baseline_dates = _reference_baseline(context).frame
    start_days = at_grain(baseline_dates["bl_start"], "day")
    finish_days = at_grain(baseline_dates["bl_finish"], "day")
    is_first = values_of(start_days, codes) == start_days.min()
    is_last = values_of(finish_days, codes) == finish_days.max()
    return _OpenEnds(
        open_start=ends.open_start & ~as_flag(is_first),
        open_finish=ends.open_finish & ~as_flag(is_last),
    )


def _reference_baseline(context) -> Baseline:
    """Return the baseline that dates the project's ends: the planned dates when there is no other.

    An update that is its own baseline gives its planned dates, as P6's BL Project Start / Finish do
    (docs/standards.md, R1; EPPM 47222, BL1 Start "is set to the planned start date"), not the actual start of
    its started activities.
    """
    baseline = context.baseline
    if baseline is None or baseline.snapshot is context.snapshot:
        return Baseline.planned(context.snapshot)
    return baseline


def _open_end_text(tasks: pd.DataFrame, ends: _OpenEnds) -> pd.Series:
    """Say which end of each task is open; empty when neither is."""
    reason = pd.Series("", index=tasks.index)
    reason = reason.mask(ends.open_finish, "open finish (no FS/FF successor)")
    reason = reason.mask(ends.open_start, "open start (no FS/SS predecessor)")
    return reason.mask(ends.open_start & ends.open_finish, "open start and finish")


@rule("decm_06a205a_lags", "%")
def decm_06a205a_lags(context) -> RuleOutput:
    """Tasks with a lag on a predecessor.

    Counts: with a lag / incomplete tasks and milestones
    Excludes: completed tasks.
    Level of effort is kept; only positive lags count, leads (negative lags) do not.

    06A205a: X/Y <= 10%; the sheet does not say whether LOE count or whether leads (negative lags) do:
    LOE kept, positive lags only
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    tasks = funnel.rows
    relationships = context.snapshot.relationships
    positive_lags = relationships[relationships["lag_hr"].fillna(0) > 0]
    predecessors_with_lag = positive_lags.groupby("succ_code")["pred_code"].agg(joined_sorted)
    flagged = tasks[tasks["task_code"].isin(predecessors_with_lag.index)]
    lagged_from = flagged["task_code"].map(predecessors_with_lag)
    return RuleOutput(
        flagged_activities(flagged, lagged_from=lagged_from),
        len(flagged),
        len(tasks),
        note=_dropped_links_note(context.snapshot),
        checked=tasks,
        funnel=funnel,
    )


def _dropped_links_note(snapshot) -> str:
    """Count the links from a project not in the file: the model drops them, and no sheet says how they count."""
    dropped = snapshot.external_links_dropped
    return f"{dropped} link(s) from a project not in the file: not counted" if dropped else ""


@rule("decm_06a208a_summary_logic", "count")
def decm_06a208a_summary_logic(context) -> RuleOutput:
    """Summary tasks carrying logic.

    Counts: with logic /

    06A208a: X = 0 (summary tasks are the P6 WBS summaries; flagged when they have a predecessor or
    a successor)
    """
    funnel = Funnel(context.snapshot.tasks).keep("WBS summary", "DECM 8.0", lambda rows: rows["is_wbs_summary"])
    summaries = funnel.rows
    relationships = context.snapshot.relationships
    has_successor = summaries["task_code"].isin(relationships["pred_code"])
    has_predecessor = summaries["task_code"].isin(relationships["succ_code"])
    flagged = summaries[has_successor | has_predecessor]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(summaries), checked=summaries, funnel=funnel)
