"""DCMA 14-Point Schedule Assessment (DCMA-EA PAM 200.1, Oct 2012): one function per check.

Section 4.0 sets the population: incomplete tasks, without LOE and milestones. Threshold
and pass/fail come from ``standards/dcma.toml``; the function only decides what is flagged.
"""

from __future__ import annotations

import operator
from typing import Literal

import pandas as pd

from ....xer.calendar import hours_to_days
from ....xer.model import CONSTRAINT, HARD_CONSTRAINTS
from ...schedule.populations import (
    Funnel,
    activity_funnel,
    actual_after,
    as_flag,
    at_grain,
    constrained_by,
    finish_driver,
    flagged_activities,
    flagged_relationships,
    forecast_before,
    forecast_blank,
    has_predecessor_in_project,
    has_successor_in_project,
    invalid_date_reason,
    lag_flagged,
    no_float_note,
    not_judged_note,
    open_end_reason,
    with_baseline,
)
from ..rules import RuleOutput, bei_from_snapshot, critical_path_output, link_funnel, rule, share_of_type

DCMA_HIGH_DAYS = 44  # PAM 200.1 §4.6 and §4.8: "two months" of work, in working days of the activity's calendar
# The pamphlet gives no slip length (§4.12); 600 working days is xerscope's choice.
DCMA_SLIP_DAYS = 600

# Start On, Start On or Before, Finish On, Finish On or Before, Mandatory Start, Mandatory Finish:
# the model's set.
DCMA_HARD_CONSTRAINTS = HARD_CONSTRAINTS


def _discrete_tasks(funnel: Funnel) -> Funnel:
    """PAM 200.1 section 4.0: LOE and milestones are not tasks.

    UNRESOLVED: a milestone is the P6 activity type; a task of another type with no original duration
    stays in the population. Only §3.1.2.4 step 1 ("zero duration tasks (milestones)", DCMA-14) and
    §4.10 ("tasks with durations greater than zero", DCMA-10) name the duration, and those two checks
    leave such a task out (``no_duration``). Step 1 equates the two, and in MS Project, which the
    pamphlet describes, a milestone is a zero duration task: read that way, §4.0 would remove it from
    every check.
    """
    return funnel.exclude("loe", "PAM 200.1").exclude("milestones", "PAM 200.1")


def _open_tasks(context) -> Funnel:
    """The DCMA population: incomplete, non-LOE, non-milestone tasks."""
    return _discrete_tasks(activity_funnel(context.snapshot).exclude("complete", "PAM 200.1"))


def _links_into_open_tasks(context) -> Funnel:
    """PAM 200.1 section 4.0: a link counts when its successor is an incomplete, non-LOE, non-milestone task."""
    return link_funnel(context, "all", exclude=("complete", "loe", "milestones"), source="PAM 200.1")


@rule("dcma_01_logic", "%")
def dcma_01_logic(context) -> RuleOutput:
    """Missing a predecessor or a successor.
    Counts: open-ended / checked
    Excludes: completed tasks, level of effort, milestones.

    DCMA-EA PAM 200.1 §4.1: any incomplete task missing a predecessor and/or a successor; no project
    start/finish exemption and no dangling case; §4.0: milestones excluded; a link to another project
    counts as logic (rule default). UNRESOLVED: §4.1 does not say whether a link to or from a level of
    effort is logic; it counts, on both sides
    """
    funnel = _open_tasks(context)
    tasks = funnel.rows
    has_predecessor = has_predecessor_in_project(context.snapshot, tasks) | tasks["has_external_pred"]
    has_successor = has_successor_in_project(context.snapshot, tasks) | tasks["has_external_succ"]

    missing_predecessor = ~has_predecessor
    missing_successor = ~has_successor
    flagged = tasks[missing_predecessor | missing_successor]
    reason = open_end_reason(missing_predecessor, missing_successor)[flagged.index]
    return RuleOutput(
        flagged_activities(flagged, reason=reason), len(flagged), len(tasks), checked=tasks, funnel=funnel
    )


@rule("dcma_02_leads", "%", links=True)
def dcma_02_leads(context) -> RuleOutput:
    """Relationships with the lag in question.
    Counts: flagged / relationships checked
    Relationships whose successor is excluded: completed tasks, level of effort, milestones.
    Relationships counted: relationships into an incomplete successor.
    Flagged when lag < 0 hours.

    DCMA-EA PAM 200.1 §4.2: logic links with a lead (negative lag) in predecessor relationships for
    incomplete tasks; §4.0: completed, LOE, summary tasks and milestones are excluded, so a link counts
    when its successor is kept
    """
    funnel = _links_into_open_tasks(context)
    relationships = funnel.rows

    leads = lag_flagged(relationships, operator.lt, 0)
    return RuleOutput(
        flagged_relationships(leads), len(leads), len(relationships), checked=relationships, funnel=funnel
    )


@rule("dcma_03_lags", "%", links=True)
def dcma_03_lags(context) -> RuleOutput:
    """Relationships with a positive lag.
    Counts: flagged / relationships checked
    Relationships whose successor is excluded: completed tasks, level of effort, milestones.
    Relationships counted: relationships into an incomplete successor, a predecessor in another
        project of the file included.
    Flagged when lag > 0 hours (a negative lag is a lead, DCMA-02).

    DCMA-EA PAM 200.1 §4.3: lags in predecessor logic relationships for incomplete tasks; §4.0:
    completed, LOE, summary tasks and milestones are excluded, so a link counts when its successor is
    kept (xerscope's reading of §4.0, which names tasks, not links)
    """
    funnel = _links_into_open_tasks(context)
    relationships = funnel.rows

    lags = lag_flagged(relationships, operator.gt, 0)
    return RuleOutput(flagged_relationships(lags), len(lags), len(relationships), checked=relationships, funnel=funnel)


@rule("dcma_04_relationship_types", "%", links=True)
def dcma_04_relationship_types(context) -> RuleOutput:
    """Relationships of another type.
    Counts: of the required type / relationships checked
    Relationships whose successor is excluded: completed tasks, level of effort, milestones.
    Relationships counted: relationships into an incomplete successor.
    Counts relationships of type FS; the list shows the others.

    DCMA-EA PAM 200.1 §4.4: a count of incomplete tasks containing each type of logic link; §4.0:
    completed, LOE, summary tasks and milestones are excluded, so a link counts when its successor is
    kept
    """
    funnel = _links_into_open_tasks(context)
    share = share_of_type(funnel.rows, "FS")
    share.funnel = funnel
    return share


@rule("dcma_05_hard_constraints", "%")
def dcma_05_hard_constraints(context) -> RuleOutput:
    """Constrained tasks.
    Counts: constrained / checked
    Excludes: completed tasks, level of effort, milestones.
    Constraint types: Start on, Start on or before, Finish on, Finish on or before, Mandatory start,
        Mandatory finish.

    DCMA-EA PAM 200.1 §4.5 (and §4.0: milestones excluded); MSO = Start On / Mandatory Start, MFO = Finish
    On / Mandatory Finish, SNLT = Start On or Before, FNLT = Finish On or Before

    UNRESOLVED: §4.5 does not mention secondary constraints; a hard secondary constraint counts here.
    §4.5 divides "the total number of hard constraints" by the incomplete tasks: a task with a hard
    primary and a hard secondary constraint is counted once, where a count of constraints gives two
    """
    funnel = _open_tasks(context)
    tasks = funnel.rows
    hard = tasks[constrained_by(tasks, DCMA_HARD_CONSTRAINTS, ignore_started_starts=False)]
    return RuleOutput(
        flagged_activities(hard, constraint2=hard["cstr_type2"].map(CONSTRAINT)),
        len(hard),
        len(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("dcma_06_high_float", "%")
def dcma_06_high_float(context, limit_days: float = DCMA_HIGH_DAYS) -> RuleOutput:
    """Tasks outside the float limit.
    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.

    DCMA-EA PAM 200.1 §4.6: incomplete task with total float greater than 44 working days (2 months);
    §4.0: milestones excluded
    """
    funnel = _open_tasks(context)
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


@rule("dcma_07_negative_float", "%")
def dcma_07_negative_float(context) -> RuleOutput:
    """Tasks outside the float limit.
    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.
    Flagged when total float < 0 days.

    DCMA-EA PAM 200.1 §4.7: incomplete task with total float less than 0 working days; §4.0: milestones
    excluded
    """
    funnel = _open_tasks(context)
    tasks = funnel.rows
    negative_float = tasks[tasks["total_float_d"] < 0]
    return RuleOutput(
        flagged_activities(negative_float),
        len(negative_float),
        len(tasks),
        note=no_float_note(tasks),
        checked=tasks,
        funnel=funnel,
    )


@rule("dcma_08_high_duration", "%")
def dcma_08_high_duration(context, limit_days: float = DCMA_HIGH_DAYS) -> RuleOutput:
    """Tasks outside the duration limit.
    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.

    DCMA-EA PAM 200.1 §4.8: an incomplete task with a baseline duration greater than 44 working days (2
    months) and a baseline start within the detail planning period or rolling wave; §4.0: LOE and
    milestones excluded. UNRESOLVED: inputs are weekly XERs with no detail planning window, so every
    baseline start qualifies. The pamphlet names no calendar: the hours are divided by the hours per
    day of the task's calendar in the baseline, the duration being the baseline's. A task absent from
    the baseline is not flagged and the note counts them; n/a without a baseline, or when the baseline
    holds a duration for none of the tasks
    """
    if context.baseline is None:
        return RuleOutput(note="needs a baseline")
    funnel = _open_tasks(context)
    tasks = funnel.rows
    baseline_hours = tasks["task_code"].map(context.baseline.frame["bl_duration_hr"])
    baseline_hours_per_day = tasks["task_code"].map(context.baseline.frame["bl_hours_per_day"])
    long_tasks = tasks[hours_to_days(baseline_hours, baseline_hours_per_day) > limit_days]
    missing = int(baseline_hours.isna().sum())
    if missing and missing == len(tasks):
        return RuleOutput(note="no open task has a baseline duration", checked=tasks, funnel=funnel)
    note = f"{missing} without a baseline duration (kept in the checked population, cannot be flagged)"
    return RuleOutput(
        flagged_activities(long_tasks),
        len(long_tasks),
        len(tasks),
        note=note if missing else "",
        checked=tasks,
        funnel=funnel,
    )


@rule("dcma_09_invalid_dates", "%")
def dcma_09_invalid_dates(context, date_grain: Literal["timestamp", "day"] = "timestamp") -> RuleOutput:
    """Progress dates on the wrong side of the status date.
    Counts: with invalid dates / checked
    Excludes: level of effort, milestones, completed tasks.

    DCMA-EA PAM 200.1 §4.9: "Incomplete tasks that have a forecast start/finish date prior to the IMS
    status date, or has an actual start/finish date beyond the IMS status date are included in this
    metric.", compared by calendar day as the pamphlet does ("on or before 8/1/09, not after 8/1/09";
    ``date_grain``, "timestamp" being P6's reading); §4.0: "This analysis should exclude Completed
    tasks, LOE tasks, Subprojects (called Summary tasks in MS Project), and Milestones." A completed
    task whose actual finish is after the status date is out, not flagged: DECM 06A506a and P6's own
    check (P6-10b) report it. UNRESOLVED: what §4.9's "actual start/finish" meant for completed tasks;
    no other public version of the pamphlet settles it
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = _discrete_tasks(activity_funnel(context.snapshot)).exclude("complete", "PAM 200.1")
    tasks = funnel.rows

    forecast = forecast_before(tasks, data_date, date_grain)
    actual = actual_after(tasks, data_date, date_grain)
    invalid = forecast | actual
    reasons = invalid_date_reason(forecast, actual)[invalid]
    note = f"dates compared by {date_grain}"
    if unjudged := not_judged_note(forecast_blank(tasks) & ~invalid, "a forecast date"):
        note += f"; {unjudged}"
    return RuleOutput(
        flagged_activities(tasks[invalid], reason=reasons),
        int(invalid.sum()),
        len(tasks),
        note=note,
        checked=tasks,
        funnel=funnel,
    )


@rule("dcma_10_resources", "%")
def dcma_10_resources(context) -> RuleOutput:
    """Tasks with no dollars or hours assigned.
    Counts: without resources / checked
    Excludes: completed tasks, level of effort, milestones, tasks with no original duration.

    DCMA-EA PAM 200.1 §4.10: "all tasks with durations greater than zero have dollars or hours assigned";
    incomplete tasks without them over incomplete tasks; §4.0 exclusions apply. Loaded = units or a cost on an
    assignment or an expense, not the row alone (``has_hours_or_cost``; UNRESOLVED: a material quantity without
    cost counts, and so does any of planned, actual or remaining). The test applies to a resource-loaded
    schedule only: n/a when the
    project has no assignment and no budgeted labour hours on its tasks (expenses alone do not load it);
    hours without assignments still fail, with a note on the export. Target 0 %, the pamphlet and Acumen
    giving none
    """
    snapshot = context.snapshot
    if snapshot.assignments.empty:
        if not (snapshot.activities["labor_budget_hr"] > 0).any():
            return RuleOutput(
                note="PAM 200.1 §4.10: applies to a resource-loaded schedule only; "
                "no resource assignment and no labour hours"
            )
        note = "labour hours on tasks but no resource assignment: check the export (TASKRSRC)"
    else:
        note = ""
    said = {
        "TASKRSRC": "no quantity nor cost in the export: an assignment counts as loaded",
        "PROJCOST": "no cost in the export: an expense counts as loaded",
    }
    unknown = [said[table] for table in snapshot.options["tables_without_amounts"]]
    note = "; ".join([note, *unknown] if note else unknown)
    funnel = _open_tasks(context).exclude("no_duration", "PAM 200.1")
    tasks = funnel.rows
    without_cost = tasks[~tasks["has_hours_or_cost"]]
    return RuleOutput(
        flagged_activities(without_cost), len(without_cost), len(tasks), note=note, checked=tasks, funnel=funnel
    )


@rule("dcma_11_missed_tasks", "%", needs_baseline=True)
def dcma_11_missed_tasks(context, date_grain: Literal["timestamp", "day"] = "timestamp") -> RuleOutput:
    """Due by the status date and not finished on time.
    Counts: missed / due by the status date
    Excludes: level of effort, milestones.
    Due = baseline start and finish set, baseline finish on or before the status date. Missed = actual
        (else forecast) finish on a later calendar day than the baseline finish, or later by any
        working time on the task's calendar (the pamphlet's two readings, joined by "or").

    DCMA-EA PAM 200.1 (Oct 2012) 4.11: baseline finish on or before the status date, actual or forecast
    finish after it; base excludes tasks missing a baseline start or finish. 4.0 excludes completed
    tasks, LOE, summary tasks and milestones; 4.11 measures actual finishes, so completed tasks stay here
    (4.11 overrides 4.0 on that point). Due is read by calendar day, as the pamphlet does
    (``date_grain``; "timestamp" is P6's reading). Missed: "after the baseline finish date OR the
    Finish Variance (Early Finish minus Baseline Finish) is greater than zero", Finish Variance being
    working time in MS Project and P6: a Saturday actual against a Friday baseline is late by date, a
    17:00 actual against a 12:00 baseline the same day is late by variance; both count
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = Funnel(with_baseline(context.baseline, context.snapshot.activities), data_date)
    tasks = _discrete_tasks(funnel).rows
    unmatched = int((tasks["bl_start"].isna() | tasks["bl_finish"].isna()).sum())
    funnel.keep(
        "baseline finish on or before the status date",
        "PAM 200.1",
        lambda rows: (
            rows["bl_start"].notna() & (at_grain(rows["bl_finish"], date_grain) <= at_grain(data_date, date_grain))
        ),
    )
    due = funnel.rows
    date_after = as_flag(at_grain(due["finish"], date_grain) > at_grain(due["bl_finish"], date_grain))
    variance_hours = context.snapshot.work_hours(due["clndr_id"], due["bl_finish"], due["finish"])
    variance_after = as_flag(variance_hours > 0)
    missed = due[date_after | variance_after]
    reason = pd.Series("both", index=missed.index)
    reason[date_after[missed.index] & ~variance_after[missed.index]] = "date after baseline finish"
    only_variance = variance_after[missed.index] & ~date_after[missed.index]
    reason[only_variance] = [f"finish variance {h:g} h" for h in variance_hours[missed.index][only_variance]]
    # a baseline that matches few activities shrinks the due population silently: say so
    note = f"due by {date_grain}"
    if unmatched:
        note += f"; {unmatched} without baseline dates left out of {len(tasks)} tasks"
    if unjudged := not_judged_note(due["finish"].isna(), "a finish date"):
        note += f"; {unjudged}"
    return RuleOutput(
        flagged_activities(missed, bl_finish=missed["bl_finish"], reason=reason),
        len(missed),
        len(due),
        note=note,
        checked=due,
        funnel=funnel,
    )


@rule("dcma_12_critical_path_test", "pass/fail")
def dcma_12_critical_path_test(context, slip_days: float = DCMA_SLIP_DAYS) -> RuleOutput:
    """Add the slip (working days) to the first open critical task; the slip must reach the finish.

    DCMA-EA PAM 200.1 §4.12: the project completion date must move "in direct proportion" to the
    "intentional slip" introduced, "assuming zero float"; the defect it looks for is broken logic,
    missing predecessors or successors. The pamphlet gives no slip length, no task and no tolerance:
    600 working days and the first open task of the longest path are xerscope's choice (DECM 06A401a
    gives none either), and so is the reading of the result. Pass: the whole slip reaches the finish,
    or part of it with nothing stopping the rest (float on the delayed task's own finish, calendars on
    the way or a finish date on that task take the difference, given in the note). Fail: the activities
    that finish the project do not move, or an expected finish downstream absorbs part of the slip.
    UNRESOLVED: how much of the slip must arrive when the delayed task has float on its finish
    """
    return critical_path_output(context, slip_days)


Margin = tuple[RuleOutput | None, str, float, str, pd.Timestamp | None, str]


def _constraint_note(milestone: pd.Series) -> str:
    """The constraints of the milestone the CPLI measures, which it does not read; "" without one."""
    named = []
    for type_column, date_column in (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2")):
        constraint, date = milestone.get(type_column), milestone.get(date_column)
        if constraint in CONSTRAINT:
            on_date = f" {date:%Y-%m-%d}" if pd.notna(date) else ""
            named.append(f"{CONSTRAINT[constraint]}{on_date}")
    return f"; constraints of {milestone['task_code']}, not read: {', '.join(named)}" if named else ""


def _last_finish_milestones(activities: pd.DataFrame) -> pd.DataFrame:
    """The open finish milestones with the latest finish, by Activity ID; several when they end together."""
    ends = activities[
        ~activities["is_complete"] & ~activities["is_loe"] & (activities["task_type"] == "TT_FinMile")
    ].dropna(subset=["finish"])
    return ends[ends["finish"] == ends["finish"].max()].sort_values("task_code")


def _tie_note(activities: pd.DataFrame, measured: str) -> str:
    """The finish milestones ending last with the measured one, which the CPLI does not measure."""
    tied = _last_finish_milestones(activities)["task_code"].tolist()
    if measured not in tied or len(tied) == 1:
        return ""
    others = [code for code in tied if code != measured]
    return f"; {', '.join(others)} {'finishes' if len(others) == 1 else 'finish'} at the same instant"


def _no_margin(note: str) -> Margin:
    return RuleOutput(note=note), "", 0, "", None, ""


def _baseline_margin(context) -> Margin:
    """Margin of the open end milestone that finishes last to its baseline finish, in project working days.

    Of several ending at that instant: the least margin, then the lowest Activity ID; one without a
    baseline finish leaves the margin unknown. Returns (n/a output or None, milestone code, margin,
    baseline finish text, forecast finish, what the note adds of its constraints and of the milestones
    ending with it): the CPL is measured to that same milestone (PAM §3.1.2.3).
    """
    snapshot = context.snapshot
    ends = _last_finish_milestones(snapshot.activities)
    if context.baseline is None:
        constraints = "".join(_constraint_note(end) for _, end in ends.iterrows())
        return _no_margin(f"no Must Finish By date and no baseline: no reference date for the float{constraints}")
    if ends.empty:
        return _no_margin("no Must Finish By date and no open finish milestone to measure the float on")
    forecast = ends["finish"].iloc[0]  # the stored finish it was chosen on, as the Must Finish By branch reads it
    if context.baseline.is_planned:
        # the planned finish of a not-started milestone is its early finish (Oracle 47222): margin 0
        baseline_finishes = ends["finish"]
    else:
        baseline_finishes = ends["task_code"].map(context.baseline.frame["bl_finish"])
    if baseline_finishes.isna().any():
        code = ends.loc[baseline_finishes.isna(), "task_code"].iloc[0]
        return _no_margin(f"{code} has no baseline finish{_constraint_note(ends.iloc[0])}")
    margins = [0.0] * len(ends)
    if not context.baseline.is_planned:
        margins = [snapshot.project_working_days(forecast, finish) for finish in baseline_finishes]
    least = margins.index(min(margins))  # the first of equals: the lowest Activity ID
    code = ends["task_code"].iloc[least]
    remarks = _constraint_note(ends.iloc[least]) + _tie_note(snapshot.activities, code)
    return None, code, margins[least], f"{baseline_finishes.iloc[least]:%Y-%m-%d}", forecast, remarks


def _total_float_in_project_days(snapshot, activity: pd.Series) -> float:
    """Late finish minus finish in working days of the project calendar, PAM 200.1 §3.1.2.3; it may differ
    from the float P6 shows. Without a stored late finish, the stored float over the project's hours per day."""
    if pd.notna(activity["late_end_date"]):
        return snapshot.project_working_days(activity["finish"], activity["late_end_date"])
    return float(activity["total_float_hr_cnt"]) / snapshot.calendar().hours_per_day


@rule("dcma_13_cpli", "ratio")
def dcma_13_cpli(context) -> RuleOutput:
    """Critical Path Length Index = (CPL + TF) / CPL.

    DCMA-EA PAM 200.1 §3.1.2.3: CPLI = (CPL + TF) / CPL, TF being the total float of the completion
    milestone ("the amount of days a project can be delayed before delaying the project completion
    date"). CPL = working days from the status date to the forecast finish, TF = late finish minus finish, both
    in working days of the project calendar (PAM and Acumen say days without naming a calendar).
    P6 writes that late finish against the Must Finish By date. Without one, the open finish milestone ending
    last is the measured milestone (of several, the least margin, then the lowest Activity ID; all named): CPL
    runs to its forecast finish and TF is its margin to its baseline finish (PAM: CPL "until the next program
    milestone that is being measured"; the CPLI measures the path "relative to the baselined finish date,
    when constrained") (project calendar; negative when late). Both branches
    read the stored finish, the date P6 shows (a stored finish that the CPM would move is INT-01's
    finding); n/a without a baseline or without a baseline finish for it. With the planned
    dates baseline the value is reported for review, not judged: the planned finish of a not-started
    milestone follows its early finish (Oracle 47222), so the margin is 0 and the CPLI 1.00 by
    construction, whatever the schedule. No constraint is read; without a Must Finish By the note names those of the
    measured milestone.

    n/a with neither a Must Finish By date nor a baseline: PAM §3.1.2.3 "It measures critical path
    "realism" relative to the baselined finish date, when constrained." and "Total Float used for this
    method is the float for the completion milestone identified on the critical path."; unconstrained,
    P6 gives the last milestone LF = EF, so TF = 0 and a 1.00 that measures nothing would pass "A CPLI
    less than 0.95 should be considered a flag". UNRESOLVED: the margin to the baseline finish used
    without a Must Finish By is xerscope's reading; the pamphlet inserts a task, it adds no constraint
    """
    snapshot = context.snapshot
    last_task = finish_driver(snapshot)
    if snapshot.data_date is None:
        return RuleOutput(note="no status date")
    if last_task is None:
        return RuleOutput(note="no remaining work")
    margin_note = ""
    end_finish = last_task["finish"]
    if snapshot.options.get("must_finish_by") is None:
        unavailable, code, margin, baseline_finish, end_finish, constraints = _baseline_margin(context)
        if unavailable is not None:
            return unavailable
        margin_note = f"to {code}, margin of {code} to its BL finish {baseline_finish}: {margin:g} wd{constraints}"
    length = snapshot.project_working_days(snapshot.data_date, end_finish)
    if length <= 0:
        return RuleOutput(note="critical path length is 0")
    if margin_note:
        total_float = margin
        note = f"CPL {length:g} wd {margin_note}"
        if context.baseline.is_planned:
            note = (
                f"by construction: planned-dates baseline, the planned finish of a not-started milestone follows "
                f"its early finish (Oracle 47222), so the margin is {margin:g} wd and the CPLI "
                f"{(length + total_float) / length:.2f} whatever the schedule; {note}; choose a baseline file or "
                "set a Must Finish By for a measure"
            )
            return RuleOutput(value=(length + total_float) / length, note=note, status="info")
    else:
        if pd.isna(last_task["total_float_hr_cnt"]):
            code = last_task["task_code"]
            return RuleOutput(note=f"total float missing on {code}: CPLI not computed (a missing float is not 0)")
        if not snapshot.calendar().hours_per_day:
            return RuleOutput(note="project calendar has no hours per day: CPLI not computed")
        total_float = _total_float_in_project_days(snapshot, last_task)
        note = f"CPL {length:g} wd to {last_task['task_code']}, total float {total_float:g} wd"
        note += _tie_note(snapshot.activities, last_task["task_code"])
    return RuleOutput(value=(length + total_float) / length, note=note)


@rule("dcma_14_bei", "ratio", needs_baseline=True)
def dcma_14_bei(context, date_grain: Literal["timestamp", "day"] = "timestamp") -> RuleOutput:
    """Due by the status date but not completed.
    Counts: completed / due by the status date
    Excludes: level of effort, milestones, tasks with no original duration.
    Tasks without a baseline finish are counted as due. Due = baseline finish on or before the status
        date; completed = actual finish on or before it, early ones included; both compared at
        ``date_grain`` (by calendar day for the pamphlet).

    DCMA-EA PAM 200.1 §3.1.2.4: Baseline Execution Index = tasks completed / tasks due by the
    status date; step 1 filters out LOE, summary and zero duration tasks (milestones), so a task with
    no original duration is out whatever its type; steps 2 and 5 keep the baseline finishes and the
    actual finishes "up to the current reporting period", the same bound for both; tasks missing
    baseline finish dates are included in the denominator

    UNRESOLVED: "Tasks missing baseline finish dates are included in the denominator" is read as "with
    no baseline finish date" (as §4.11's "tasks missing baseline start or finish dates"), so a task
    added since the baseline is due. Steps 2-3 count only dates "up to the current reporting period",
    which a task with no date cannot pass, and the formula's second term is "Total # of Tasks Missing
    Baseline Finish Date"; a reading of "missing" as "missed" (incomplete and past its baseline finish)
    would leave those tasks out
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = Funnel(with_baseline(context.baseline, context.snapshot.activities), data_date)
    tasks = _discrete_tasks(funnel).exclude("no_duration", "PAM 200.1").rows
    zero_duration = funnel.steps[-1]
    funnel.keep(
        "due by the status date",
        "PAM 200.1",
        lambda rows: (
            as_flag(at_grain(rows["bl_finish"], date_grain) <= at_grain(data_date, date_grain))
            | rows["bl_finish"].isna()
        ),
    )
    bei = bei_from_snapshot(
        tasks, data_date, missing_baseline_is_due=True, completed_by_data_date=True, date_grain=date_grain
    )
    if len(zero_duration.removed):
        bei.note += f"; {len(zero_duration.removed)} without original duration left out (PAM step 1)"
    bei.funnel = funnel
    return bei
