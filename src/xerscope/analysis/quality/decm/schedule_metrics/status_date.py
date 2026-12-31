"""DECM 06A505a to 06A506b: progress that does not fit the actual dates or the status date."""

from __future__ import annotations

import pandas as pd

from ....schedule.populations import (
    activity_funnel,
    actual_after,
    as_flag,
    flagged_activities,
    forecast_before,
)
from ...rules import RuleOutput, rule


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
    has_no_start = in_progress["act_start_date"].isna()
    has_finish = in_progress["act_end_date"].notna()
    reason = _wrong_actual_dates_text(has_no_start, has_finish)
    flagged = in_progress[has_no_start | has_finish]
    return RuleOutput(
        flagged_activities(flagged, reason=reason[flagged.index]),
        len(flagged),
        len(in_progress),
        checked=in_progress,
        funnel=funnel,
    )


def _wrong_actual_dates_text(has_no_start: pd.Series, has_finish: pd.Series) -> pd.Series:
    """Say what is wrong with the actual dates of a task in progress (read on the flagged rows only)."""
    reason = pd.Series("no actual start", index=has_no_start.index)
    reason = reason.mask(has_finish, "actual finish")
    return reason.mask(has_no_start & has_finish, "no actual start, actual finish")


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
    without_start = int(flagged["act_start_date"].isna().sum())
    note = f"{without_start} flagged task(s) without an actual start: in the count, not in the base"
    return RuleOutput(
        flagged_activities(flagged, reason="actual after status date"),
        len(flagged),
        len(started),
        note=note if without_start else "",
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
