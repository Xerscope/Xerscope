"""DCMA point 13: the Critical Path Length Index, CPLI = (CPL + TF) / CPL.

CPL is the critical path length, from the status date to the end measured; TF is the total float of that end.
Both are in working days of the project calendar. Where the float comes from depends on the project: with a
Must Finish By date it is read on the last task, without one it is the margin of the last finish milestone to
its baseline finish.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .....xer.model import CONSTRAINT
from ....schedule.populations import finish_driver
from ...rules import RuleOutput, rule


@dataclass(frozen=True)
class _MilestoneMargin:
    """The finish milestone the CPLI is measured to when the project has no Must Finish By."""

    task_code: str
    margin_wd: float  # working days from its forecast finish to its baseline finish; negative when late
    baseline_finish: str  # as the note writes it
    forecast_finish: pd.Timestamp
    remarks: str  # its constraints, and the milestones finishing with it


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
    if snapshot.options.get("must_finish_by") is None:
        return _cpli_to_the_last_milestone(context)
    return _cpli_to_must_finish_by(snapshot, last_task)


def _cpli_to_the_last_milestone(context) -> RuleOutput:
    """Return the CPLI whose float is the margin of the last finish milestone to its baseline finish."""
    milestone = _last_milestone_margin(context)
    if isinstance(milestone, RuleOutput):
        return milestone
    snapshot = context.snapshot
    length = snapshot.project_working_days(snapshot.data_date, milestone.forecast_finish)
    if length <= 0:
        return _no_path_length()
    cpli = (length + milestone.margin_wd) / length
    code = milestone.task_code
    note = (
        f"CPL {length:g} wd to {code}, margin of {code} to its BL finish {milestone.baseline_finish}: "
        f"{milestone.margin_wd:g} wd{milestone.remarks}"
    )
    if context.baseline.is_planned:
        return _cpli_by_construction(cpli, milestone.margin_wd, note)
    return RuleOutput(value=cpli, note=note)


def _cpli_by_construction(cpli: float, margin_wd: float, measure: str) -> RuleOutput:
    """Return the CPLI of a planned-dates baseline, for review only: its margin is 0 whatever the schedule."""
    note = (
        f"by construction: planned-dates baseline, the planned finish of a not-started milestone follows "
        f"its early finish (Oracle 47222), so the margin is {margin_wd:g} wd and the CPLI "
        f"{cpli:.2f} whatever the schedule; {measure}; choose a baseline file or "
        "set a Must Finish By for a measure"
    )
    return RuleOutput(value=cpli, note=note, status="info")


def _cpli_to_must_finish_by(snapshot, last_task: pd.Series) -> RuleOutput:
    """Return the CPLI whose float is the last task's late finish (from the Must Finish By) minus its finish."""
    length = snapshot.project_working_days(snapshot.data_date, last_task["finish"])
    if length <= 0:
        return _no_path_length()
    code = last_task["task_code"]
    if pd.isna(last_task["total_float_hr_cnt"]):
        return RuleOutput(note=f"total float missing on {code}: CPLI not computed (a missing float is not 0)")
    if not snapshot.calendar().hours_per_day:
        return RuleOutput(note="project calendar has no hours per day: CPLI not computed")
    total_float = _total_float_in_project_days(snapshot, last_task)
    note = f"CPL {length:g} wd to {code}, total float {total_float:g} wd"
    note += _tie_note(snapshot.activities, code)
    return RuleOutput(value=(length + total_float) / length, note=note)


def _no_path_length() -> RuleOutput:
    """Return the n/a result of a path with nothing left between the status date and its end."""
    return RuleOutput(note="critical path length is 0")


def _last_milestone_margin(context) -> _MilestoneMargin | RuleOutput:
    """Return the margin of the last finish milestone to its baseline finish, or the n/a result that says why not.

    Of several finishing at that instant, the least margin is taken, then the lowest Activity ID. The CPL is
    measured to that same milestone (PAM §3.1.2.3).
    """
    snapshot = context.snapshot
    milestones = _last_finish_milestones(snapshot.activities)
    if context.baseline is None:
        return _no_reference_date(milestones)
    if milestones.empty:
        return RuleOutput(note="no Must Finish By date and no open finish milestone to measure the float on")
    # the stored finish they were chosen on, as the Must Finish By branch reads it
    forecast_finish = milestones["finish"].iloc[0]
    baseline_finishes = _baseline_finishes(context.baseline, milestones)
    if baseline_finishes.isna().any():
        return _without_baseline_finish(milestones, baseline_finishes)
    margins = _margins_wd(snapshot, context.baseline, forecast_finish, baseline_finishes)
    least = margins.index(min(margins))  # the first of equals: the lowest Activity ID
    code = milestones["task_code"].iloc[least]
    return _MilestoneMargin(
        task_code=code,
        margin_wd=margins[least],
        baseline_finish=f"{baseline_finishes.iloc[least]:%Y-%m-%d}",
        forecast_finish=forecast_finish,
        remarks=_constraint_note(milestones.iloc[least]) + _tie_note(snapshot.activities, code),
    )


def _no_reference_date(milestones: pd.DataFrame) -> RuleOutput:
    """Return the n/a result of a project with neither a Must Finish By date nor a baseline."""
    constraints = "".join(_constraint_note(milestone) for _, milestone in milestones.iterrows())
    return RuleOutput(note=f"no Must Finish By date and no baseline: no reference date for the float{constraints}")


def _baseline_finishes(baseline, milestones: pd.DataFrame) -> pd.Series:
    """Return the baseline finish of each milestone."""
    if baseline.is_planned:
        # the planned finish of a not-started milestone is its early finish (Oracle 47222): margin 0
        return milestones["finish"]
    return milestones["task_code"].map(baseline.frame["bl_finish"])


def _without_baseline_finish(milestones: pd.DataFrame, baseline_finishes: pd.Series) -> RuleOutput:
    """Return the n/a result of a last milestone the baseline gives no finish: the margin is unknown."""
    code = milestones.loc[baseline_finishes.isna(), "task_code"].iloc[0]
    return RuleOutput(note=f"{code} has no baseline finish{_constraint_note(milestones.iloc[0])}")


def _margins_wd(snapshot, baseline, forecast_finish: pd.Timestamp, baseline_finishes: pd.Series) -> list:
    """Return, per milestone, the working days from the forecast finish to its baseline finish."""
    if baseline.is_planned:
        return [0.0] * len(baseline_finishes)
    return [snapshot.project_working_days(forecast_finish, finish) for finish in baseline_finishes]


def _total_float_in_project_days(snapshot, last_task: pd.Series) -> float:
    """Return late finish minus finish in working days of the project calendar (PAM 200.1 §3.1.2.3).

    It may differ from the float P6 shows. Without a stored late finish, the stored float is divided by the
    project's hours per day.
    """
    if pd.notna(last_task["late_end_date"]):
        return snapshot.project_working_days(last_task["finish"], last_task["late_end_date"])
    return float(last_task["total_float_hr_cnt"]) / snapshot.calendar().hours_per_day


def _last_finish_milestones(activities: pd.DataFrame) -> pd.DataFrame:
    """Return the open finish milestones with the latest finish, by Activity ID; several when they end together."""
    is_open = ~activities["is_complete"] & ~activities["is_loe"]
    is_finish_milestone = activities["task_type"] == "TT_FinMile"
    open_milestones = activities[is_open & is_finish_milestone].dropna(subset=["finish"])
    latest = open_milestones[open_milestones["finish"] == open_milestones["finish"].max()]
    return latest.sort_values("task_code")


def _constraint_note(milestone: pd.Series) -> str:
    """Name the constraints of the measured milestone, which the CPLI does not read; empty without one."""
    named = []
    for type_column, date_column in (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2")):
        constraint, date = milestone.get(type_column), milestone.get(date_column)
        if constraint in CONSTRAINT:
            on_date = f" {date:%Y-%m-%d}" if pd.notna(date) else ""
            named.append(f"{CONSTRAINT[constraint]}{on_date}")
    return f"; constraints of {milestone['task_code']}, not read: {', '.join(named)}" if named else ""


def _tie_note(activities: pd.DataFrame, measured_code: str) -> str:
    """Name the finish milestones ending last with the measured task, which the CPLI does not measure."""
    tied = _last_finish_milestones(activities)["task_code"].tolist()
    if measured_code not in tied or len(tied) == 1:
        return ""
    others = [code for code in tied if code != measured_code]
    verb = "finishes" if len(others) == 1 else "finish"
    return f"; {', '.join(others)} {verb} at the same instant"
