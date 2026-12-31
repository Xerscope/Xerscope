"""DCMA EVMS Compliance Metrics v8.0 (21 Aug 2025), Guideline 6 schedule tests: one function per metric.

Each docstring quotes the specification sheet. Threshold and pass/fail come from
``standards/decm.toml``; the function only decides what is flagged.

DECM vocabulary -> P6: status date = data date; incomplete = no actual finish and un-started = no actual
start, both read from the status (which agrees with the actual dates in P6's own exports); summary task
= WBS summary task. Each sheet's comparator is applied to the status date as written: "on or before"
(06A506b) counts a forecast on the status date itself, which P6's own check does not (P6-10a).
"""

from __future__ import annotations

import pandas as pd

from ....xer.calendar import hours_to_days
from ....xer.model import CONSTRAINT
from ...schedule.baseline import Baseline
from ...schedule.populations import (
    Funnel,
    activity_funnel,
    actual_after,
    as_flag,
    at_grain,
    constrained_by,
    flagged_activities,
    flagged_relationships,
    forecast_before,
    has_driving_predecessor,
    has_driving_successor,
    joined_sorted,
    no_float_note,
    successors_elsewhere_note,
    with_baseline,
)
from ..rules import RuleOutput, critical_path_output, rule

DECM_HARD_CONSTRAINTS = ["CS_MANDSTART", "CS_MANDFIN"]  # Primavera's hard constraints
# Defaults of the parameters below; decm.toml repeats each with its DECM v8.0 metric.
HIGH_FLOAT_DAYS = 44  # 06A211a: total float limit, working days of the activity's calendar
SLIP_DAYS = 600  # working days added to the first open critical task; xerscope's choice, the 06A401a sheet gives none
STATUS_PERIOD_DAYS = 28  # 06A504a / 06A504b / 06A506c: an update is compared with the one a period older
RIDING_WINDOW_WD = 3  # 06A506c: a forecast start this close to the data date "rides" it
RIDING_REMAINING_TOLERANCE_WD = 2  # 06A506c: a remaining duration that moved by no more "rides" it too


def _update_a_period_ago(context, status_period_days: float):
    """The latest update whose status date is at least one status period before the snapshot's, or None; in
    calendar days, the clock time of the two dates left aside.
    """
    store, snapshot = context.store, context.snapshot
    if store is None or snapshot.data_date is None:
        return None
    cutoff = snapshot.data_date.normalize() - pd.Timedelta(days=status_period_days)
    earlier = [update for update in store if update.data_date is not None and update.data_date.normalize() <= cutoff]
    return earlier[-1] if earlier else None


def _dropped_links_note(snapshot) -> str:
    """Links from a project not in the file, which the model drops; no sheet says how they count."""
    dropped = snapshot.external_links_dropped
    return f"{dropped} link(s) from a project not in the file: not counted" if dropped else ""


def _no_working_time_note(snapshot, links: pd.DataFrame) -> str:
    """Out-of-sequence links whose two compared dates hold no working time on the predecessor's calendar: the
    sheet's formula reads the clock and names no calendar, so they are counted.
    """
    tasks = snapshot.by_code
    successor_start, successor_finish = links["succ_code"].map(tasks["start"]), links["succ_code"].map(tasks["finish"])
    predecessor_start, predecessor_finish = (links["pred_code"].map(tasks[column]) for column in ("start", "finish"))
    successor_date = successor_start.where(links["type"].isin(("FS", "SS")), successor_finish)
    predecessor_date = predecessor_finish.where(links["type"].isin(("FS", "FF")), predecessor_start)
    calendars = links["pred_code"].map(tasks["clndr_id"])
    count = int((snapshot.work_hours(calendars, successor_date, predecessor_date) == 0).sum())
    return f"{count} of them with no working time between the two dates on the predecessor's calendar" if count else ""


# --- logic ---------------------------------------------------------------------------------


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
    relationships = context.snapshot.relationships
    codes = tasks["task_code"]
    external_predecessor, external_successor = tasks["has_external_pred"], tasks["has_external_succ"]
    has_predecessor = codes.isin(relationships["succ_code"]) | external_predecessor
    has_successor = codes.isin(relationships["pred_code"]) | external_successor
    # a link to another project counts by its type, as a link within the project does (block 9)
    driven_start = has_driving_predecessor(codes, relationships) | tasks["has_external_driving_pred"]
    drives_finish = has_driving_successor(codes, relationships) | tasks["has_external_driving_succ"]
    milestone = tasks["is_milestone"]
    open_start = (~has_predecessor).where(milestone, ~driven_start)
    open_finish = (~has_successor).where(milestone, ~drives_finish)

    # The project's first start and last finish are looked up over every activity of the baseline, LOE
    # and finished ones included (block 9: "earliest baseline start date in the IMS"): once the first
    # activity is done, the next one in line is not the project start. Ties share the exemption.
    # An update that is its own baseline gives its planned dates, as P6's BL Project Start / Finish do
    # (docs/standards.md, R1; EPPM 47222, BL1 Start "is set to the planned start date"), not the actual
    # start of its started activities.
    baseline = context.baseline
    if baseline is None or baseline.snapshot is context.snapshot:
        baseline = Baseline.planned(context.snapshot)
    frame = baseline.frame
    start_days, finish_days = at_grain(frame["bl_start"], "day"), at_grain(frame["bl_finish"], "day")
    is_first = codes.map(start_days) == start_days.min()
    is_last = codes.map(finish_days) == finish_days.max()
    open_start &= ~as_flag(is_first)
    open_finish &= ~as_flag(is_last)

    reason = pd.Series("", index=tasks.index)
    reason = reason.mask(open_finish, "open finish (no FS/FF successor)")
    reason = reason.mask(open_start, "open start (no FS/SS predecessor)")
    reason = reason.mask(open_start & open_finish, "open start and finish")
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
    lags = relationships[relationships["lag_hr"].fillna(0) > 0]
    lagged_from = lags.groupby("succ_code")["pred_code"].agg(joined_sorted)
    flagged = tasks[tasks["task_code"].isin(lagged_from.index)]
    return RuleOutput(
        flagged_activities(flagged, lagged_from=flagged["task_code"].map(lagged_from)),
        len(flagged),
        len(tasks),
        note=_dropped_links_note(context.snapshot),
        checked=tasks,
        funnel=funnel,
    )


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
    has_logic = summaries["task_code"].isin(relationships["pred_code"]) | summaries["task_code"].isin(
        relationships["succ_code"]
    )
    flagged = summaries[has_logic]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(summaries), checked=summaries, funnel=funnel)


@rule("decm_06a209a_hard_constraints", "%")
def decm_06a209a_hard_constraints(context) -> RuleOutput:
    """Constrained tasks.
    Counts: constrained / checked
    Excludes: completed tasks.
    Constraint types: Mandatory start, Mandatory finish.

    06A209a: X/Y = 0%; Primavera P6 hard constraints = Mandatory Start, Mandatory Finish; the sheet does
    not say whether LOE count: kept
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    tasks = funnel.rows
    hard = tasks[constrained_by(tasks, DECM_HARD_CONSTRAINTS, ignore_started_starts=False)]
    return RuleOutput(
        flagged_activities(hard, constraint2=hard["cstr_type2"].map(CONSTRAINT)),
        len(hard),
        len(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("decm_06a210a_loe_successors", "%")
def decm_06a210a_loe_successors(context) -> RuleOutput:
    """LOE driving discrete work.
    Counts: with a discrete successor / incomplete LOE
    Excludes: completed tasks.

    06A210a: X = 0 (incomplete LOE tasks with a discrete, non-LOE, successor)
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    funnel.keep("level of effort", "DECM 8.0", lambda rows: as_flag(rows["is_loe"]))
    open_loe = funnel.rows
    is_loe_by_code = context.snapshot.by_code["is_loe"]
    relationships = context.snapshot.relationships
    from_loe = relationships[
        relationships["pred_code"].isin(open_loe["task_code"]) & relationships["succ_code"].isin(is_loe_by_code.index)
    ]
    successor_is_loe = as_flag(from_loe["succ_code"].map(is_loe_by_code))
    drives = from_loe[~successor_is_loe].groupby("pred_code")["succ_code"].agg(joined_sorted)
    flagged = open_loe[open_loe["task_code"].isin(drives.index)]
    return RuleOutput(
        flagged_activities(flagged, drives=flagged["task_code"].map(drives)),
        len(flagged),
        len(open_loe),
        note=successors_elsewhere_note(open_loe, "incomplete LOE"),
        checked=open_loe,
        funnel=funnel,
    )


@rule("decm_06a211a_high_float", "%")
def decm_06a211a_high_float(context, limit_days: float = HIGH_FLOAT_DAYS) -> RuleOutput:
    """Tasks outside the float limit.
    Counts: flagged / checked
    Excludes: completed tasks, level of effort.

    06A211a: the population DECM samples; X/Y <= 20% of the sample with inadequate rationale. The
    rationale review is yours
    """
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0").exclude("loe", "DECM 8.0")
    tasks = funnel.rows
    high_float = tasks[tasks["total_float_d"] > limit_days]
    return RuleOutput(
        flagged_activities(high_float),
        len(high_float),
        len(tasks),
        note=no_float_note(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("decm_06a212a_out_of_sequence", "count", links=True)
def decm_06a212a_out_of_sequence(context) -> RuleOutput:
    """Progressed out of logic sequence.
    Counts: out of sequence /
    Relationships counted: relationships from an incomplete predecessor (the sheet's population;
        once the predecessor has finished, a successor that started before it is no longer out of
        sequence, as in P6's own check).
    Actual dates first, else forecast; lags are not added, so a lead that lets work overlap is also an
        out-of-sequence condition. A level of effort predecessor counts like any other.

    UNRESOLVED: v8.0 block 10 takes "all the finish-to-start relationships in the IMS containing an
    incomplete predecessor task/activity or milestone" and says nothing of LOE, so an LOE predecessor
    is kept; an LOE -> discrete link is also what 06A210a counts, and an LOE finishing with the work it
    spans puts its started successors out of sequence.

    06A212a: X = 0; FS (S.AS|S.FS) < P.FF, SS (S.AS|S.FS) < P.FS, FF (S.AF|S.FF) < P.FF, SF (S.AF|S.FF) <
    P.FS
    """
    tasks = context.snapshot.by_code
    open_tasks = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0").rows
    funnel = Funnel(context.snapshot.relationships)
    funnel.keep("into a task", "model", lambda rows: rows["succ_code"].isin(tasks.index))
    funnel.keep("predecessor in the project", "model", lambda rows: ~rows["is_external"].astype(bool))
    left_out = len(funnel.steps[-1].removed) + context.snapshot.external_links_dropped
    funnel.keep("predecessor not complete", "DECM 8.0", lambda rows: rows["pred_code"].isin(open_tasks["task_code"]))
    links = funnel.rows
    remarks = [successors_elsewhere_note(open_tasks, "incomplete task(s)")]
    if left_out:
        remarks.insert(0, f"{left_out} link(s) from a predecessor in another project: not counted")
    note = "; ".join(remark for remark in remarks if remark)
    if links.empty:
        return RuleOutput(flagged_relationships(links), 0, 0, note=note, checked=links, funnel=funnel)
    pred_start, pred_finish = links["pred_code"].map(tasks["start"]), links["pred_code"].map(tasks["finish"])
    succ_start, succ_finish = links["succ_code"].map(tasks["start"]), links["succ_code"].map(tasks["finish"])
    kind = links["type"]
    out_of_sequence = (
        ((kind == "FS") & (succ_start < pred_finish))
        | ((kind == "SS") & (succ_start < pred_start))
        | ((kind == "FF") & (succ_finish < pred_finish))
        | ((kind == "SF") & (succ_finish < pred_start))
    )
    flagged = links[out_of_sequence]
    remarks.insert(0, _no_working_time_note(context.snapshot, flagged))
    note = "; ".join(remark for remark in remarks if remark)
    names = tasks["task_name"]
    shown = flagged_relationships(
        flagged.assign(pred_name=flagged["pred_code"].map(names), succ_name=flagged["succ_code"].map(names))
    )
    shown = shown.assign(
        pred_start=pred_start[flagged.index],
        pred_finish=pred_finish[flagged.index],
        succ_start=succ_start[flagged.index],
        succ_finish=succ_finish[flagged.index],
    )
    return RuleOutput(shown, len(flagged), len(links), note=note, checked=links, funnel=funnel)


# --- critical path -------------------------------------------------------------------------


@rule("decm_06a401a_critical_path_test", "pass/fail")
def decm_06a401a_critical_path_test(context, slip_days: float = SLIP_DAYS) -> RuleOutput:
    """Add the slip (working days) to the first open critical task; the slip must reach the finish.

    06A401a asks whether the critical path is the longest path; its sheet (v8.0) tests that with a
    hard constraint earlier than the baseline date of the end point and compares the critical sets. This rule runs the
    slip test of DCMA-12 instead, read as DCMA-12 reads it: an approximation of 06A401a, not its method
    """
    return critical_path_output(context, slip_days)


# --- baseline, forecast and actual dates ---------------------------------------------------


@rule("decm_06a501a_missing_baseline", "%", needs_baseline=True)
def decm_06a501a_missing_baseline(context) -> RuleOutput:
    """Missing a baseline start or finish.
    Counts: without baseline dates / tasks and milestones

    06A501a: X/Y <= 5%, summaries excluded
    """
    funnel = Funnel(with_baseline(context.baseline, context.snapshot.activities))
    tasks = funnel.rows
    flagged = tasks[tasks["bl_start"].isna() | tasks["bl_finish"].isna()]
    # a low match rate means the wrong baseline file or project, not a schedule defect
    note = f"{len(tasks) - len(flagged)} of {len(tasks)} tasks matched in {context.baseline.label}"
    return RuleOutput(flagged_activities(flagged), len(flagged), len(tasks), note=note, checked=tasks, funnel=funnel)


def _earlier_tasks_note(previous, checked: int, deleted: int) -> str:
    """The update the tasks checked come from, and how many are gone since; empty when no task is checked."""
    if not checked:
        return ""
    note = f"checked: tasks of the update of {previous.data_date:%Y-%m-%d}"
    return f"{note}, {deleted} of them deleted since" if deleted else note


def _actual_date_changed(context, column: str, status_period_days: float) -> RuleOutput:
    """Tasks whose actual date differs, by calendar day, from the one the update a status period older reported.

    Y = tasks with that date in the earlier update (v8.0 block 10 step 1: "in the previous month IMS"); X = those
    of them whose date is another day, or blank, in this one. UNRESOLVED: a task deleted since has no date to
    compare; the sheet does not say whether it is changed. It stays in Y, not in X, and the note counts them.
    """
    previous = _update_a_period_ago(context, status_period_days)
    if previous is None:
        return RuleOutput(note=f"needs an update {status_period_days:g} days older")
    now = context.snapshot.by_code
    before = previous.by_code[column].dropna()
    common = before.index.intersection(now.index)
    has_changed = now.loc[common, column].dt.normalize() != before[common].dt.normalize()  # True for a removed date
    changed = list(common[has_changed])
    flagged = now.loc[changed].reset_index()
    shown = flagged_activities(flagged, previous=[before[code] for code in changed], now=flagged.get(column))
    funnel = activity_funnel(previous).keep(
        "with that actual date in the earlier update", "DECM 8.0", lambda rows: rows[column].notna()
    )
    checked = funnel.rows
    note = _earlier_tasks_note(previous, checked=len(checked), deleted=len(before) - len(common))
    return RuleOutput(shown, len(flagged), len(checked), note=note, checked=checked, funnel=funnel)


@rule("decm_06a504a_actual_starts_changed", "%")
def decm_06a504a_actual_starts_changed(context, status_period_days: float = STATUS_PERIOD_DAYS) -> RuleOutput:
    """Actual date changed since the previous update.
    Counts: changed / with that actual date in the earlier update

    06A504a: X/Y <= 10%, Y = tasks with an actual start in the update one status period earlier
    (block 10 step 1). UNRESOLVED: a task deleted since stays in Y and not in X
    """
    return _actual_date_changed(context, "act_start_date", status_period_days)


@rule("decm_06a504b_actual_finishes_changed", "%")
def decm_06a504b_actual_finishes_changed(context, status_period_days: float = STATUS_PERIOD_DAYS) -> RuleOutput:
    """Actual date changed since the previous update.
    Counts: changed / with that actual date in the earlier update

    06A504b: X/Y <= 10%, Y = tasks with an actual finish in the update one status period earlier
    (block 10 step 1). UNRESOLVED: a task deleted since stays in Y and not in X
    """
    return _actual_date_changed(context, "act_end_date", status_period_days)


@rule("decm_06a505a_in_progress_without_actual_start", "%")
def decm_06a505a_in_progress_without_actual_start(context) -> RuleOutput:
    """In progress without an actual start, or with an actual finish.
    Counts: with wrong actual dates / in progress

    06A505a v8.0: X/Y <= 5%. In progress = EV percent complete above 0 and below 100 (block 9.1); the
    activity % complete stands in for it, xerscope's choice.
    """
    funnel = activity_funnel(context.snapshot).keep(
        "% complete above 0 and below 100",
        "DECM 8.0",
        lambda rows: as_flag(rows["pct_complete"] > 0) & as_flag(rows["pct_complete"] < 100),
    )
    in_progress = funnel.rows
    no_start, has_finish = in_progress["act_start_date"].isna(), in_progress["act_end_date"].notna()
    reason = pd.Series("no actual start", index=in_progress.index)
    reason = reason.mask(has_finish, "actual finish").mask(no_start & has_finish, "no actual start, actual finish")
    flagged = in_progress[no_start | has_finish]
    return RuleOutput(
        flagged_activities(flagged, reason=reason[flagged.index]),
        len(flagged),
        len(in_progress),
        checked=in_progress,
        funnel=funnel,
    )


@rule("decm_06a505b_complete_without_actual_finish", "%")
def decm_06a505b_complete_without_actual_finish(context) -> RuleOutput:
    """Progress without the matching actual.
    Counts: without the actual date / showing that progress

    06A505b: X/Y <= 5% (100 % complete, or status complete, but no actual finish)
    """
    funnel = activity_funnel(context.snapshot).keep(
        "completion reported",
        "DECM 8.0",
        lambda rows: as_flag(rows["pct_complete"] >= 100) | as_flag(rows["is_complete"]),
    )
    complete = funnel.rows
    flagged = complete[complete["act_end_date"].isna()]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(complete), checked=complete, funnel=funnel)


@rule("decm_06a506a_actual_dates_after_status_date", "%")
def decm_06a506a_actual_dates_after_status_date(context) -> RuleOutput:
    """Progress dates on the wrong side of the status date.
    Counts: with invalid dates / with an actual start

    06A506a: X/Y <= 5%, Y = tasks with an actual start (an actual start or finish after the status date).
    X is read on every task, as the sheet words it: a flagged task with no actual start is in X and not
    in Y, and the note says how many.
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    tasks = context.snapshot.activities
    flagged = tasks[actual_after(tasks, data_date)]
    funnel = activity_funnel(context.snapshot).keep(
        "with an actual start", "DECM 8.0", lambda rows: rows["act_start_date"].notna()
    )
    started = funnel.rows
    outside = int(flagged["act_start_date"].isna().sum())
    note = f"{outside} flagged task(s) without an actual start: in the count, not in the base" if outside else ""
    return RuleOutput(
        flagged_activities(flagged, reason="actual after status date"),
        len(flagged),
        len(started),
        note=note,
        checked=started,
        funnel=funnel,
    )


@rule("decm_06a506b_forecast_dates_before_status_date", "%")
def decm_06a506b_forecast_dates_before_status_date(context) -> RuleOutput:
    """Progress dates on the wrong side of the status date.
    Counts: with invalid dates / checked
    Excludes: completed tasks.

    06A506b: X = 0; an incomplete task is flagged when its forecast start (not started) or its forecast
    finish is on or before the status date, which is P6's data date (IPMR DID §3.7.1.3.5.13: "The
    progress line is the date on which the schedule is statused, also known as "time-now," "data
    date," or "status date.""). v8.0 block 6: "X = Count of incomplete tasks/activities & milestones
    with either forecast start or forecast finish on or before the status date"; history: "v8.0 Updated
    to include on or before status date 5, 6, 10". A not-started task whose remaining start is the data
    date is flagged. UNRESOLVED: block 10 step 3 still reads "forecast finish dates before the status
    date", and 06A506c (v8.0, no change) treats invalid as "< Status Date"; block 6 is applied.
    Block 9 reads incomplete as "no actual finish date in the IMS": a completed task has no forecast to
    check and is out of the population
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    tasks = funnel.rows
    flagged = tasks[forecast_before(tasks, data_date, include_data_date=True)]
    return RuleOutput(
        flagged_activities(flagged, reason="forecast on or before status date"),
        len(flagged),
        len(tasks),
        checked=tasks,
        funnel=funnel,
    )


def _start_near_data_date(snapshot, activities: pd.DataFrame, riding_window_wd: float) -> pd.Series:
    """True where the forecast start is on or after the status date and within the riding window of it."""
    data_dates = pd.Series(snapshot.data_date, index=activities.index)
    hours = snapshot.work_hours(activities["clndr_id"], data_dates, activities["start"])
    near = (hours >= 0) & (hours_to_days(hours, activities["hours_per_day"]) <= riding_window_wd)
    return near & as_flag(activities["start"] >= snapshot.data_date)  # no working time can separate an invalid start


@rule("decm_06a506c_riding_status_date", "%")
def decm_06a506c_riding_status_date(
    context,
    status_period_days: float = STATUS_PERIOD_DAYS,
    riding_window_wd: float = RIDING_WINDOW_WD,
    remaining_tolerance_wd: float = RIDING_REMAINING_TOLERANCE_WD,
) -> RuleOutput:
    """Forecasts riding the status date.
    Counts: riding the status date / checked
    Excludes: completed tasks.

    06A506c: X/Y <= 1%; start within the riding window of the status date in both updates, or remaining
    duration within the tolerance. Compared with the latest update at least one status period older: a
    not-started task rides when its forecast start is within the riding window of the status date in
    both; a started one when its actual start is on or before the earlier status date and its remaining
    duration moved by no more than the tolerance. A forecast before its status date is not counted (9.4)

    v8.0 block 10, step 3: forecast starts "within 3 working days" "(5 calendar days) of the status
    date", the calendar days restating the working days, not a second criterion; step 4: started work
    whose "remaining duration value has remained consistent within +/- 2 working days".
    Block 6 counts Y as "Total count of incomplete tasks/activities & milestones" of the current
    update: level of effort and tasks absent from the earlier update, which cannot ride, are in it.
    """
    previous = _update_a_period_ago(context, status_period_days)
    if previous is None:
        return RuleOutput(note=f"needs an update {status_period_days:g} days older")
    previous_tasks = previous.by_code
    funnel = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0")
    population = funnel.rows
    # only an activity the earlier update holds can ride
    tasks = population[population["task_code"].isin(previous_tasks.index)]
    before = previous_tasks.loc[tasks["task_code"]].set_index(tasks.index)

    start_rides = _start_near_data_date(context.snapshot, tasks, riding_window_wd) & ~tasks["is_started"]
    start_rode = _start_near_data_date(previous, before, riding_window_wd) & ~before["is_started"]
    remaining_change = (tasks["remaining_d"] - before["remaining_d"]).abs()
    both_started = tasks["is_started"] & before["is_started"]
    started_by_then = as_flag(tasks["act_start_date"] <= previous.data_date)
    has_invalid_finish = as_flag(tasks["finish"] < context.snapshot.data_date) | as_flag(
        before["finish"] < previous.data_date
    )
    finish_rides = both_started & started_by_then & ~has_invalid_finish & (remaining_change <= remaining_tolerance_wd)
    riding = as_flag((start_rides & start_rode) | finish_rides)

    reason = pd.Series(f"start within {riding_window_wd:g} wd of the status date in both updates", index=tasks.index)
    reason = reason.mask(finish_rides, "remaining duration unchanged")
    flagged = tasks[riding]
    return RuleOutput(
        flagged_activities(flagged, reason=reason[riding]),
        len(flagged),
        len(population),
        note=f"vs update of {previous.data_date:%Y-%m-%d}",
        checked=population,
        funnel=funnel,
    )
