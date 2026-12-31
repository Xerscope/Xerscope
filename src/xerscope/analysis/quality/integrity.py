"""Integrity: is the file what P6 would calculate from its own logic? One function per check.

Not a published standard: checks that make the other standards trustworthy. Thresholds
come from ``standards/integrity.toml``.

Worked example (INT-02). Activity A is not started; B, its finish-to-start successor, has an actual start. P6
logs B as out of sequence: the check counts 1 of the 1 started task and lists B, "ahead of" "A (FS)".

The checks, by what they read. The file follows their numbers but for INT-03, defined last (the registry keeps the
order of definition):

1. Against the recalculation of the engine (``analysis/schedule/cpm/``): the dates and float of the tasks
   (INT-01) and the dates of the resource assignments (INT-03). A file is what P6 calculated when they agree.
2. The progress and the logic as stored: out of sequence progress (INT-02), loops (INT-04), activities without
   a predecessor or a successor (INT-05), actual dates after the status date (INT-06).
3. The recalculated dates against what the file asks: constraints (INT-07) and relationships (INT-08).

INT-01, 03, 07 and 08 need the recalculation: on a file the engine cannot schedule they give no value, and the
note says why.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ...xer import Snapshot
from ..schedule.cpm import ScheduleError, compare_assignments, compare_with_stored, loop_members, schedule
from ..schedule.populations import (
    Funnel,
    activity_funnel,
    actual_after,
    as_flag,
    flagged_activities,
    flagged_relationships,
    has_predecessor_in_project,
    has_successor_in_project,
    links_between,
    open_end_reason,
    predecessors_ahead,
)
from ..updates.progress.commitments import values_of
from .rules import COMPARE, RuleOutput, link_funnel, rule

STORED_FIELDS = ["early_start_date", "early_end_date", "late_start_date", "late_end_date", "total_float_hr_cnt"]


def _not_scheduled(error: ScheduleError) -> RuleOutput:
    """The output of a check that needs the recalculation, on a file the engine cannot schedule."""
    return RuleOutput(note=f"cannot schedule: {error}")


# --- INT-01: stored dates against the recalculation ---------------------------------------------


@rule("int_01_recalculated", "%")
def int_01_recalculated(context) -> RuleOutput:
    """Stored dates differ from the recalculation.
    Counts: different / open tasks

    Open tasks whose stored dates or float differ from a P6-style recalculation.

    A difference means the file was edited after the last F9, or uses a scheduling
    feature xerscope does not model (see analysis/schedule/cpm/). Exact to the minute.
    """
    try:
        comparison = compare_with_stored(context.snapshot)
    except ScheduleError as exc:  # a loop, or a duration / lag the engine cannot place
        return _not_scheduled(exc)
    comparison = comparison[comparison["field"].isin(STORED_FIELDS) & comparison["stored"].notna()]
    funnel = _tasks_with_stored_values(context.snapshot, comparison)
    if comparison.empty:
        return RuleOutput(
            numerator=0, denominator=0, note="no stored dates to compare", checked=funnel.rows, funnel=funnel
        )
    differences = _differences_by_task(comparison)
    return RuleOutput(
        _differing_tasks(context.snapshot, differences),
        len(differences),
        len(funnel.rows),
        note=f"{_reproduced_note(comparison, differences)}; {_finish_note(context.snapshot)}",
        checked=funnel.rows,
        funnel=funnel,
    )


def _tasks_with_stored_values(snapshot: Snapshot, comparison: pd.DataFrame) -> Funnel:
    """The tasks of the file that have a stored date or float to compare."""
    funnel = Funnel(snapshot.by_code.reset_index().sort_values("task_code"))
    funnel.keep(
        "with stored dates to compare", "xerscope", lambda rows: rows["task_code"].isin(comparison["task_code"])
    )
    return funnel


def _differences_by_task(comparison: pd.DataFrame) -> dict[str, list[str]]:
    """Activity ID -> its values that differ, each written 'field: stored -> computed'."""
    differences: dict[str, list[str]] = {}
    columns = ["task_code", "field", "stored", "computed", "agree"]
    for task_code, field_name, stored, computed, agrees in comparison[columns].itertuples(index=False):
        if not agrees:
            differences.setdefault(task_code, []).append(f"{field_name}: {stored} -> {computed}")
    return differences


def _differing_tasks(snapshot: Snapshot, differences: dict[str, list[str]]) -> pd.DataFrame:
    """The list of the tasks that differ, by Activity ID, with their differences."""
    flagged = snapshot.by_code.loc[sorted(differences)].reset_index()
    texts = ["; ".join(differences[task_code]) for task_code in flagged["task_code"]]
    return flagged_activities(flagged, differences=texts)


def _reproduced_note(comparison: pd.DataFrame, differences: dict[str, list[str]]) -> str:
    """How many of the stored values the recalculation gives back."""
    different_values = sum(len(found) for found in differences.values())
    return f"{len(comparison) - different_values} of {len(comparison)} stored values reproduced"


def _finish_note(snapshot: Snapshot) -> str:
    """The log's 'Latest Early Finish Date' (stored vs recalculated) and its count of tasks with external dates."""
    stored, recalculated = snapshot.finish_date, schedule(snapshot).finish
    external_dates = snapshot.activities.reindex(columns=["external_early_start_date", "external_late_end_date"])
    tasks_with_external_dates = int(external_dates.notna().any(axis=1).sum())
    return (
        f"latest early finish stored {_date_text(stored)}, recalculated {_date_text(recalculated)}; "
        f"{tasks_with_external_dates} tasks with external dates"
    )


def _date_text(date) -> str:
    return "none" if date is None or pd.isna(date) else f"{date:%Y-%m-%d %H:%M}"


# --- INT-02 and INT-04 to INT-06: the progress and the logic as stored ---------------------------


@rule("int_02_out_of_sequence_progress", "count")
def int_02_out_of_sequence_progress(context) -> RuleOutput:
    """Out of sequence tasks.
    Counts: out of sequence / started

    Mirrors the P6 log warning 'Out of sequence tasks': tasks that have started before their
    predecessor has completed. Read at the status date, as P6 Check Schedule (P6-15) does: a started task
    whose FS predecessor is not complete, or whose SS predecessor has not started. FF and SF links, and
    predecessors that finished after the successor's actual start, are not listed. Counts tasks.
    """
    tasks = context.snapshot.by_code
    funnel = _started_tasks(context.snapshot)
    started = funnel.rows.set_index("task_code")
    ahead_of = _predecessors_still_ahead(context.snapshot, started, tasks)
    flagged = started.loc[ahead_of.index].reset_index()
    return RuleOutput(
        flagged_activities(flagged, ahead_of=flagged["task_code"].map(ahead_of)),
        len(flagged),
        len(started),
        checked=funnel.rows,
        funnel=funnel,
    )


def _started_tasks(snapshot: Snapshot) -> Funnel:
    """The started tasks of the file, one row per Activity ID."""
    funnel = activity_funnel(snapshot)
    funnel.keep("started", "xerscope", lambda rows: as_flag(rows["is_started"]))
    funnel.keep("first row of the Task ID", "xerscope", lambda rows: ~rows.duplicated("task_code"))
    return funnel


def _predecessors_still_ahead(snapshot: Snapshot, started: pd.DataFrame, tasks: pd.DataFrame) -> pd.Series:
    """Activity ID of an out of sequence task -> the predecessors it started ahead of, "A (FS), B (SS)"."""
    links = links_between(snapshot.relationships, started, tasks)
    ahead = predecessors_ahead(links, tasks)
    named = ahead["pred_code"] + " (" + ahead["type"] + ")"
    return named.groupby(ahead["succ_code"]).agg(", ".join)


@rule("int_04_relationship_loops", "count")
def int_04_relationship_loops(context) -> RuleOutput:
    """Tasks in a relationship loop.
    Counts: in a loop / tasks
    Excludes: tasks downstream of a loop, level of effort (its links are not part of the network).

    Mirrors the P6 log error 'Activities that have invalid relationship loops'. The loops are read from
    the links alone (``cpm.loop_members``), on the network the CPM schedules: a file the
    engine refuses for another reason (no date, a lag out of range) has its loops counted all the same.
    """
    members = loop_members(context.snapshot)
    funnel = activity_funnel(context.snapshot)
    activities = funnel.rows
    flagged = activities[activities["task_code"].isin(members)]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(activities), checked=activities, funnel=funnel)


@rule("int_05_without_predecessors_or_successors", "count")
def int_05_without_predecessors_or_successors(context) -> RuleOutput:
    """Tasks without a predecessor or a successor.
    Counts: without logic / tasks

    Mirrors the P6 log warnings 'Activities without predecessors' and 'Activities without successors': the
    raw list, every task (completed, started, milestones, level of effort) with no relationship in
    that direction; a relationship to another project counts. P6-01 applies the Check Schedule exclusions.
    """
    funnel = activity_funnel(context.snapshot)
    activities = funnel.rows
    missing_predecessor = ~(has_predecessor_in_project(context.snapshot, activities) | activities["has_external_pred"])
    missing_successor = ~(has_successor_in_project(context.snapshot, activities) | activities["has_external_succ"])
    flagged = activities[missing_predecessor | missing_successor]
    reason = open_end_reason(missing_predecessor, missing_successor)[flagged.index]
    return RuleOutput(
        flagged_activities(flagged, reason=reason), len(flagged), len(activities), checked=activities, funnel=funnel
    )


@rule("int_06_actual_date_after_data_date", "count")
def int_06_actual_date_after_data_date(context) -> RuleOutput:
    """Tasks with an actual date after the status date.
    Counts: with an actual date after the status date / tasks

    Mirrors the P6 log warning 'Activities with actual date later than data date' (EPPM help): any actual start
    or actual finish later than the status date, every task (level of effort and milestones included). P6-10b
    reads the same dates with the Check Schedule exclusions (06A506a for DECM).
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = activity_funnel(context.snapshot)
    activities = funnel.rows
    flagged = activities[actual_after(activities, data_date)]
    return RuleOutput(
        flagged_activities(flagged, actual_start=flagged["act_start_date"], actual_finish=flagged["act_end_date"]),
        len(flagged),
        len(activities),
        checked=activities,
        funnel=funnel,
    )


# --- INT-07: constraints against the recalculated dates ------------------------------------------


@dataclass(frozen=True)
class _ConstraintRule:
    """What a constraint type asks of the recalculated early date."""

    side: str  # the side of the activity the date bounds: "start" or "finish"
    requirement: str  # how the recalculated date stands to the constraint date: "<=", ">=" or "=="
    label: str  # P6's name of the constraint


@dataclass(frozen=True)
class _DatesAsked:
    """One constraint type read over the activities: the date asked of each, and the early date it bounds."""

    constraint: _ConstraintRule
    wanted: pd.Series
    early: pd.Series


@dataclass
class _ConstraintFindings:
    """What the constraints of the file give against the recalculated dates."""

    constrained: set[str] = field(default_factory=set)  # Activity IDs with a constraint that is read
    reasons: dict[str, list[str]] = field(default_factory=dict)  # Activity ID -> its constraints not met


CONSTRAINT_RULES = {
    "CS_MSOB": _ConstraintRule("start", "<=", "Start on or before"),
    "CS_MSOA": _ConstraintRule("start", ">=", "Start on or after"),
    "CS_MSO": _ConstraintRule("start", "==", "Start on"),
    "CS_MANDSTART": _ConstraintRule("start", "==", "Mandatory start"),
    "CS_MEOB": _ConstraintRule("finish", "<=", "Finish on or before"),
    "CS_MEOA": _ConstraintRule("finish", ">=", "Finish on or after"),
    "CS_MEO": _ConstraintRule("finish", "==", "Finish on"),
    "CS_MANDFIN": _ConstraintRule("finish", "==", "Mandatory finish"),
}
# the columns of the primary and of the secondary constraint
CONSTRAINT_COLUMNS = (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2"))


@rule("int_07_unsatisfied_constraints", "count")
def int_07_unsatisfied_constraints(context) -> RuleOutput:
    """Tasks whose recalculated dates do not meet their constraint.
    Counts: unsatisfied / constrained
    Excludes: completed tasks, level of effort, start constraints of started tasks.

    xerscope's reading of the P6 log exception 'Activities with unsatisfied constraints', not confirmed
    against a P6 log: the recalculated early start (or finish) must be on the required side of the
    constraint date (Start on or before: not later; Start on or after: not earlier; Start on, Finish on,
    Mandatory start and finish: equal). Primary and secondary constraints are both read. Compared in
    working time of the activity's calendar, as the CPM places them: a date in non-working time is the
    start of the next working period, so a Start On at 00:00 is met by an early start at 08:00.
    """
    try:
        dates = schedule(context.snapshot).frame
    except ScheduleError as exc:  # a loop, or a duration / lag the engine cannot place
        return _not_scheduled(exc)
    funnel = _open_tasks_recalculated(context.snapshot, dates)
    activities = funnel.rows
    findings = _judged_constraints(context.snapshot, activities, dates)
    flagged = activities[activities["task_code"].isin(findings.reasons)]
    texts = flagged["task_code"].map(lambda code: "; ".join(findings.reasons[code]))
    funnel.keep("constrained", "xerscope", lambda rows: rows["task_code"].isin(findings.constrained))
    return RuleOutput(
        flagged_activities(flagged, unsatisfied=texts),
        len(flagged),
        len(findings.constrained),
        checked=funnel.rows,
        funnel=funnel,
    )


def _open_tasks_recalculated(snapshot: Snapshot, dates: pd.DataFrame) -> Funnel:
    """The tasks not complete and not level of effort that have recalculated dates, one per Activity ID."""
    funnel = activity_funnel(snapshot).exclude("complete", "xerscope").exclude("loe", "xerscope")
    funnel.keep("first row of the Task ID", "xerscope", lambda rows: ~rows.duplicated("task_code"))
    funnel.keep("in the recalculation", "xerscope", lambda rows: rows["task_code"].isin(dates.index))
    return funnel


def _judged_constraints(snapshot: Snapshot, activities: pd.DataFrame, dates: pd.DataFrame) -> _ConstraintFindings:
    """Each primary and secondary constraint of the activities, against their recalculated early dates."""
    early_dates = {
        "start": activities["task_code"].map(dates["es"]),
        "finish": activities["task_code"].map(dates["ef"]),
    }
    findings = _ConstraintFindings()
    for type_column, date_column in CONSTRAINT_COLUMNS:
        for constraint_type, constraint in CONSTRAINT_RULES.items():
            applies = (activities[type_column] == constraint_type) & activities[date_column].notna()
            if constraint.side == "start":
                applies &= ~activities["is_started"]  # a start that happened is no longer constrained
            asked = _DatesAsked(constraint, activities[date_column], early_dates[constraint.side])
            is_met = _is_constraint_met(snapshot, activities["clndr_id"], asked)
            findings.constrained |= set(activities.loc[applies, "task_code"])
            broken = activities.index[applies & ~is_met.fillna(False)]
            _record_unmet(findings, activities.loc[broken, "task_code"], asked)
    return findings


def _is_constraint_met(snapshot: Snapshot, calendar_ids: pd.Series, asked: _DatesAsked) -> pd.Series:
    """Whether the early date is on the required side of the constraint date, in working time."""
    late_by_hours = snapshot.work_hours(calendar_ids, asked.wanted, asked.early)  # working hours
    return COMPARE[asked.constraint.requirement](late_by_hours, 0)


def _record_unmet(findings: _ConstraintFindings, codes: pd.Series, asked: _DatesAsked) -> None:
    """Write, for each activity of ``codes``, the constraint it does not meet and its early date."""
    label, side = asked.constraint.label, asked.constraint.side
    for index, code in codes.items():
        reason = f"{label} {asked.wanted[index]:%Y-%m-%d %H:%M}: early {side} {asked.early[index]:%Y-%m-%d %H:%M}"
        findings.reasons.setdefault(code, []).append(reason)


# --- INT-08: relationships against the recalculated dates -----------------------------------------

SUCCESSOR_END = {"FS": "start", "SS": "start", "FF": "finish", "SF": "finish"}  # the end a link bounds
PREDECESSOR_END = {"FS": "finish", "SS": "start", "FF": "finish", "SF": "start"}  # the end it is bounded by


@dataclass(frozen=True)
class _ReadDates:
    """The dates a relationship is judged on, by Activity ID: the actual, else the recalculated early one."""

    start: pd.Series
    finish: pd.Series


@rule("int_08_unsatisfied_relationships", "count", links=True)
def int_08_unsatisfied_relationships(context) -> RuleOutput:
    """Relationships the successor's dates break.
    Counts: unsatisfied / relationships checked
    Excludes: level of effort, relationships to other projects, relationships with a lead (negative lag),
        relationships whose successor end is an actual date.

    xerscope's reading of the P6 log exception 'Activities with unsatisfied relationships'. The
    successor end the relationship bounds (start for FS / SS, finish for FF / SF) must be a recalculated
    date: an actual date there is out-of-sequence progress, which the log lists under its own warning
    and not here (P6 Professional 26.8 log, tests/test_p6_checksched.py). The predecessor is read at its
    actual date, else at its recalculated early date. FS: the successor starts before the predecessor
    finishes; SS: before it starts; FF: the successor finishes before the predecessor finishes; SF:
    before it starts. The lag is not added (it needs a calendar), so a relationship with a positive lag
    is listed only when it is broken even at zero lag.
    """
    try:
        dates = schedule(context.snapshot).frame
    except ScheduleError as exc:  # a loop, or a duration / lag the engine cannot place
        return _not_scheduled(exc)
    tasks = context.snapshot.by_code
    read = _ReadDates(
        start=tasks["act_start_date"].combine_first(pd.to_datetime(dates["es"])),
        finish=tasks["act_end_date"].combine_first(pd.to_datetime(dates["ef"])),
    )
    funnel = _judged_relationships(context, tasks, dates)
    links = funnel.rows
    flagged = links[_is_broken(links, read)]
    return RuleOutput(
        flagged_relationships(flagged).assign(reason=_broken_reasons(flagged, read)),
        len(flagged),
        len(links),
        checked=links,
        funnel=funnel,
    )


def _judged_relationships(context, tasks: pd.DataFrame, dates: pd.DataFrame) -> Funnel:
    """The relationships that can be judged: recalculated at both ends, no lead, successor end not actual."""
    funnel = link_funnel(context, "all", exclude_loe=True, source="xerscope")
    funnel.keep(
        "between recalculated tasks",
        "xerscope",
        lambda rows: rows["pred_code"].isin(dates.index) & rows["succ_code"].isin(dates.index),
    )
    funnel.keep("no lead", "xerscope", lambda rows: rows["lag_hr"].fillna(0) >= 0)
    funnel.keep("successor end not an actual date", "xerscope", lambda rows: ~_is_successor_end_actual(rows, tasks))
    return funnel


def _is_successor_end_actual(links: pd.DataFrame, tasks: pd.DataFrame) -> pd.Series:
    """Whether the date the link bounds on its successor has happened: that is out of sequence progress."""
    bounds_start = links["type"].isin(("FS", "SS"))
    has_actual_start = values_of(tasks["act_start_date"], links["succ_code"]).notna()
    has_actual_finish = values_of(tasks["act_end_date"], links["succ_code"]).notna()
    return has_actual_start.where(bounds_start, has_actual_finish)


def _is_broken(links: pd.DataFrame, read: _ReadDates) -> pd.Series:
    """Whether the successor's date comes before the predecessor's date the link holds it to, at zero lag."""
    successor_start = values_of(read.start, links["succ_code"])
    successor_finish = values_of(read.finish, links["succ_code"])
    predecessor_start = values_of(read.start, links["pred_code"])
    predecessor_finish = values_of(read.finish, links["pred_code"])
    return (
        ((links["type"] == "FS") & (successor_start < predecessor_finish))
        | ((links["type"] == "SS") & (successor_start < predecessor_start))
        | ((links["type"] == "FF") & (successor_finish < predecessor_finish))
        | ((links["type"] == "SF") & (successor_finish < predecessor_start))
    )


def _broken_reasons(links: pd.DataFrame, read: _ReadDates) -> list[str]:
    """One sentence per broken link: 'successor start <date> before predecessor finish <date>'."""
    ends = zip(links["type"], links["pred_code"], links["succ_code"], strict=True)
    return [_broken_reason(link_type, predecessor, successor, read) for link_type, predecessor, successor in ends]


def _broken_reason(link_type: str, predecessor: str, successor: str, read: _ReadDates) -> str:
    """Name the successor end the link bounds, the predecessor end that bounds it, and their two dates."""
    successor_end, predecessor_end = SUCCESSOR_END[link_type], PREDECESSOR_END[link_type]
    successor_date = getattr(read, successor_end)[successor]
    predecessor_date = getattr(read, predecessor_end)[predecessor]
    return (
        f"successor {successor_end} {successor_date:%Y-%m-%d %H:%M} "
        f"before predecessor {predecessor_end} {predecessor_date:%Y-%m-%d %H:%M}"
    )


# --- INT-03: stored assignment dates against the recalculation ----------------------------------


@rule("int_03_assignments_recalculated", "%")
def int_03_assignments_recalculated(context) -> RuleOutput:
    """Assignment dates differ from the recalculation.
    Counts: different / open assignments

    Open resource assignments whose stored remaining early/late dates differ from a recalculation.

    Same idea as ``int_01_recalculated``, on TASKRSRC: task dates + assignment lag, duration
    = remaining units / units per hour, on the resource's calendar for resource-dependent
    tasks.
    """
    try:
        comparison = compare_assignments(context.snapshot)
    except ScheduleError as exc:  # a loop, or a duration / lag the engine cannot place
        return _not_scheduled(exc)
    comparison = comparison[comparison["stored"].notna()]
    if comparison.empty:
        return RuleOutput(
            numerator=0, denominator=0, note="no stored assignment dates to compare", checked=pd.DataFrame()
        )
    different = comparison[~comparison["agree"]]
    compared = comparison.groupby("taskrsrc_id")[["task_code", "rsrc"]].first().reset_index()
    return RuleOutput(
        _differing_assignments(different),
        different["taskrsrc_id"].nunique(),
        len(compared),
        note=f"{len(comparison) - len(different)} of {len(comparison)} stored assignment dates reproduced",
        checked=compared.rename(columns={"rsrc": "resource"}),
    )


def _differing_assignments(different: pd.DataFrame) -> pd.DataFrame:
    """One row per assignment with a date that differs: task, resource and the differences."""
    if different.empty:
        return pd.DataFrame()
    by_assignment = different.groupby("taskrsrc_id")
    listed = pd.DataFrame(
        {
            "task_code": by_assignment["task_code"].first(),
            "resource": by_assignment["rsrc"].first(),
            "differences": by_assignment.apply(_describe_differences, include_groups=False),
        }
    )
    return listed.reset_index()


def _describe_differences(group: pd.DataFrame) -> str:
    """One assignment's stored-vs-recalculated fields as 'field: stored -> computed; ...'."""
    pairs = group[["field", "stored", "computed"]].itertuples(index=False)
    return "; ".join(f"{field_name}: {stored} -> {computed}" for field_name, stored, computed in pairs)
