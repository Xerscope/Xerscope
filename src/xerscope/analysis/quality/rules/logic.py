"""The rules on logic: open ends, dangling ends, lags and relationship types."""

from __future__ import annotations

import math
from typing import Literal

import pandas as pd

from ....xer import Snapshot
from ....xer.model import REL_TYPE
from ...schedule.populations import (
    flagged_activities,
    flagged_relationships,
    has_driving_predecessor,
    has_driving_successor,
    lag_flagged,
    open_end_reason,
)
from .funnels import activities_funnel, link_funnel
from .parameters import EXEMPT, Names, Op
from .registry import COMPARE, AnalysisContext, RuleOutput, rule

LinkPop = Literal["all", "not_both_complete", "succ_incomplete"]
Listed = Literal["others", "of_type"]  # which relationships a type rule lists: the others, or those of the type


@rule("missing_logic", "%")
def missing_logic(
    context,
    exclude: Names = ("complete",),
    pred_exempt: Names = (),
    succ_exempt: Names = (),
    external_passes: bool = True,
    dangling: bool = False,
) -> RuleOutput:
    """Missing a predecessor or a successor.

    Counts: open-ended / checked

    Tasks without a predecessor or a successor (open ends). ``pred_exempt`` / ``succ_exempt`` pass one
    side for: started, start_milestone, finish_milestone, project_start, project_finish (every task on
    the earliest start or latest finish), single_project_start, single_project_finish (only when alone
    there: two tasks sharing the date are both flagged). ``external_passes`` counts links to other
    projects. ``dangling`` also flags a start not driven by any FS/SS predecessor or a finish that drives
    no FS/FF successor, an external link read by its type (DECM 06A204b); no link, no dangling end.
    """
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    relationships = context.snapshot.relationships
    own = relationships[~relationships["is_external"].astype(bool)]  # links within the project; the others are optional
    has_predecessor = population["task_code"].isin(own["succ_code"])
    has_successor = population["task_code"].isin(own["pred_code"])
    if external_passes:
        has_predecessor |= population["has_external_pred"]
        has_successor |= population["has_external_succ"]
    exempt_masks = _exempt_masks(population, *_project_ends(context))
    is_open_start = _without_exempt_tasks(~has_predecessor, exempt_masks, pred_exempt)
    is_open_finish = _without_exempt_tasks(~has_successor, exempt_masks, succ_exempt)
    reason = open_end_reason(is_open_start, is_open_finish)
    if dangling:
        start_dangles = _is_dangling_start(population, relationships, has_predecessor, exempt_masks["project_start"])
        finish_dangles = _is_dangling_finish(population, relationships, has_successor, exempt_masks["project_finish"])
        # a task already listed as an open end keeps that reason
        reason = reason.mask((reason == "") & start_dangles, "dangling start (no FS/SS predecessor)")
        reason = reason.mask((reason == "") & finish_dangles, "dangling finish (no FS/FF successor)")
    flagged = population[reason != ""]
    return RuleOutput(
        flagged_activities(flagged, reason=reason[reason != ""]),
        len(flagged),
        len(population),
        checked=population,
        funnel=funnel,
    )


def _project_ends(context: AnalysisContext) -> tuple[set[str], set[str]]:
    """Tasks at the project's start (no predecessor, earliest start) and finish."""
    tasks = context.snapshot.activities
    relationships = context.snapshot.relationships
    no_predecessor = tasks[~tasks["task_code"].isin(relationships["succ_code"])]
    no_successor = tasks[~tasks["task_code"].isin(relationships["pred_code"])]
    is_first = no_predecessor["start"] == no_predecessor["start"].min()
    is_last = no_successor["finish"] == no_successor["finish"].max()
    start_codes = set(no_predecessor.loc[is_first, "task_code"])
    finish_codes = set(no_successor.loc[is_last, "task_code"])
    return start_codes, finish_codes


def _exempt_masks(population: pd.DataFrame, start_ids: set[str], finish_ids: set[str]) -> dict[str, pd.Series]:
    """One boolean mask per EXEMPT key: the tasks that pass the missing-logic test."""
    is_at_project_start = population["task_code"].isin(start_ids)
    is_at_project_finish = population["task_code"].isin(finish_ids)
    masks = {
        "started": population["is_started"],
        "start_milestone": population["is_start_milestone"],
        "finish_milestone": population["is_milestone"] & ~population["is_start_milestone"],
        "project_start": is_at_project_start,
        "project_finish": is_at_project_finish,
        "single_project_start": is_at_project_start & (len(start_ids) == 1),
        "single_project_finish": is_at_project_finish & (len(finish_ids) == 1),
    }
    return {key: masks[key] for key in EXEMPT}


def _without_exempt_tasks(is_open: pd.Series, exempt_masks: dict[str, pd.Series], exempt: Names) -> pd.Series:
    """Return the open ends left once the tasks of each ``exempt`` key pass."""
    for key in exempt:
        is_open = is_open & ~exempt_masks[key]
    return is_open


def _is_dangling_start(
    population: pd.DataFrame, relationships: pd.DataFrame, has_predecessor: pd.Series, is_project_start: pd.Series
) -> pd.Series:
    """Tell where there is a predecessor but none FS or SS, so nothing drives the start.

    A started task needs no driver; an FS or SS link from another project or the project's first task passes.
    """
    return (
        has_predecessor
        & ~has_driving_predecessor(population["task_code"], relationships)
        & ~population["is_started"]
        & ~population["has_external_driving_pred"]
        & ~is_project_start
    )


def _is_dangling_finish(
    population: pd.DataFrame, relationships: pd.DataFrame, has_successor: pd.Series, is_project_finish: pd.Series
) -> pd.Series:
    """Tell where there is a successor but none FS or FF, so the finish drives nothing.

    An FS or FF link to another project or the project's last task passes.
    """
    return (
        has_successor
        & ~has_driving_successor(population["task_code"], relationships)
        & ~population["has_external_driving_succ"]
        & ~is_project_finish
    )


@rule("dangling", "%")
def dangling(context, end: Literal["start", "finish"] = "finish", exclude: Names = ("complete",)) -> RuleOutput:
    """Logic that does not drive the task.

    Counts: dangling / checked

    Tasks with logic on one end that does not drive it.

    ``end = "start"``: has predecessors but none FS or SS (the start floats free).
    ``end = "finish"``: has successors but none FS or FF (the finish drives nothing).
    A link to another project counts by its type (DECM 06A204b). Tasks with no logic at all on
    that end are left to ``missing_logic``.
    """
    funnel = activities_funnel(context, exclude)
    if end == "start":
        funnel.exclude("started", "xerscope")  # a started task needs no logic to drive its start
    population = funnel.rows
    relationships = context.snapshot.relationships
    codes = population["task_code"]
    if end == "start":
        has_logic = codes.isin(relationships["succ_code"]) | population["has_external_pred"]
        is_driven = has_driving_predecessor(codes, relationships) | population["has_external_driving_pred"]
    else:
        has_logic = codes.isin(relationships["pred_code"]) | population["has_external_succ"]
        is_driven = has_driving_successor(codes, relationships) | population["has_external_driving_succ"]
    flagged = population[has_logic & ~is_driven]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(population), checked=population, funnel=funnel)


@rule("lag", "%", links=True)
def lag(
    context,
    op: Op = ">",
    value: float = 0,
    unit: Literal["hours", "days", "project_pct"] = "hours",
    links: LinkPop = "succ_incomplete",
    exclude_loe: bool = False,
    exclude: Names = (),
) -> RuleOutput:
    """Relationships with the lag in question.

    Counts: flagged / relationships checked

    Relationships whose lag compares to ``value`` with ``op`` (<, >, <=, >=).

    Negative = lead (``op = "<"``, value 0); positive lag (``">"``, 0); long lag
    (``">"``, 352 hours). ``unit``: hours, or days on the lag calendar, or ``project_pct``:
    ``value`` is a percentage of the project's working hours (planned start to forecast finish
    on the project's default calendar) and the lag is compared in hours; a project without
    those dates gives no value.
    """
    funnel = link_funnel(context, links, exclude_loe, exclude)
    relationships = funnel.rows
    column, limit = _lag_limit(context.snapshot, unit, value)
    if math.isnan(limit):
        return RuleOutput(note="no planned start or forecast finish: the project's working hours are unknown")
    flagged = lag_flagged(relationships, COMPARE[op], limit, column)
    return RuleOutput(
        flagged_relationships(flagged), len(flagged), len(relationships), checked=relationships, funnel=funnel
    )


def _lag_limit(snapshot: Snapshot, unit: str, value: float) -> tuple[str, float]:
    """Return the lag column to read and the limit to compare it with, in that column's unit.

    ``value`` itself in hours or days, or ``value`` % of the project's working hours (NaN
    without dates).
    """
    if unit == "project_pct":
        return "lag_hr", value / 100 * snapshot.project_work_hours()
    return {"hours": "lag_hr", "days": "lag_d"}[unit], value


@rule("relationship_type", "%", links=True)
def relationship_type(
    context,
    type: Literal["FS", "SS", "FF", "SF"] = "FS",  # noqa: A002  the key a standard's TOML writes
    links: LinkPop = "succ_incomplete",
    exclude_loe: bool = False,
    exclude: Names = (),
    zero_lag: bool = False,
    listed: Listed = "others",
) -> RuleOutput:
    """Relationships of another type.

    Counts: of the required type / relationships checked

    Share of relationships of ``type`` (value), listing the others. ``zero_lag`` counts a
    relationship only when its lag is zero as well (blank = 0): "Finish-Start with 0d lag".
    ``listed = "of_type"`` lists the relationships of the type instead, for a type that is
    forbidden ("no Start-Finish").
    """
    funnel = link_funnel(context, links, exclude_loe, exclude)
    output = share_of_type(funnel.rows, type, zero_lag, listed)
    output.funnel = funnel
    return output


def share_of_type(
    relationships: pd.DataFrame, link_type: str, zero_lag: bool = False, listed: Listed = "others"
) -> RuleOutput:
    """Return the share of relationships of ``link_type`` (with a zero lag too when ``zero_lag``).

    The flagged list holds the others, or those of the type (``listed``); the note is the type mix.
    """
    is_of_type = relationships["type"] == link_type
    if zero_lag:
        is_of_type &= relationships["lag_hr"].fillna(0) == 0
    share = 100.0 * is_of_type.sum() / len(relationships) if len(relationships) else None
    is_listed = is_of_type if listed == "of_type" else ~is_of_type
    return RuleOutput(
        flagged_relationships(relationships[is_listed]),
        int(is_of_type.sum()),
        len(relationships),
        share,
        note=_type_mix(relationships),
        checked=relationships,
        counted=relationships[is_of_type],
    )


def _type_mix(relationships: pd.DataFrame) -> str:
    """How many relationships of each type, the most frequent first: "FS 40, SS 3"."""
    # tied counts in the order FS, SS, FF, SF, not in the order of the file's rows
    types = list(REL_TYPE.values())
    counts = relationships["type"].value_counts()

    def rank(kind):
        return -counts[kind], types.index(kind) if kind in types else len(types)

    return ", ".join(f"{kind} {counts[kind]}" for kind in sorted(counts.index, key=rank))
