"""P6-10a and P6-10b, Invalid Progress Dates: the two lines of the report, before and after the data date."""

from __future__ import annotations

import pandas as pd

from .....xer.model import forecast_dates
from ....schedule.populations import (
    Funnel,
    actual_after,
    as_flag,
    flagged_activities,
    forecast_blank,
    not_judged_note,
)
from ...rules import RuleOutput, rule
from .population import every_activity


@rule("p6_10a_invalid_progress_before", "%")
def p6_10a_invalid_progress_before(context) -> RuleOutput:
    """Forecast before the status date.

    Counts: with invalid dates / checked
    Excludes: level of effort, tasks completed before the status date.
    An in-progress task is flagged when its remaining early start is before the status date.

    101248: not started, start before the status date; in progress, remaining early start before it.
    P6 Professional 26.8 reports this half of Invalid Progress Dates on its own line, "Invalid Progress
    Before Data Date", with its own target (tests/test_p6_checksched.py)
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = _progress_date_activities(context)
    activities = funnel.rows
    early_start, _early_finish = forecast_dates(activities)

    # a finish before the data date has its start before it too
    starts_in_the_past = as_flag(~activities["is_complete"] & (early_start < data_date))
    flagged = activities[starts_in_the_past]
    return RuleOutput(
        flagged_activities(flagged, reason="forecast before status date"),
        len(flagged),
        len(activities),
        note=_forecast_start_note(activities),
        checked=activities,
        funnel=funnel,
    )


@rule("p6_10b_invalid_progress_after", "%")
def p6_10b_invalid_progress_after(context) -> RuleOutput:
    """Actual dates after the status date.

    Counts: with invalid dates / checked
    Excludes: level of effort, tasks completed before the status date.

    101248: in progress, actual start after the status date; completed, actual finish after it. P6
    Professional 26.8 reports this half of Invalid Progress Dates on its own line, "Invalid Progress
    After Data Date", with its own target (tests/test_p6_checksched.py)
    """
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = _progress_date_activities(context)
    activities = funnel.rows

    flagged = activities[actual_after(activities, data_date)]
    return RuleOutput(
        flagged_activities(flagged, reason="actual after status date"),
        len(flagged),
        len(activities),
        checked=activities,
        funnel=funnel,
    )


def _progress_date_activities(context) -> Funnel:
    """Return the activities of both checks (101248): no LOE, none completed before the status date."""
    return every_activity(context).exclude("loe", "101248").exclude("complete_before_data_date", "101248")


def _forecast_start_note(activities: pd.DataFrame) -> str:
    """Say which activities P6-10a could not judge, or judged on another date than P6's.

    P6 writes the remaining early start (``restart_date``) of an in-progress activity; a blank one falls back on
    the early start, which a non-P6 export may leave at the actual start: said, not changed.
    """
    note = not_judged_note(forecast_blank(activities, start_only=True), "a forecast date")
    in_progress = activities["is_started"] & ~activities["is_complete"]
    without_restart = int((in_progress & activities["restart_date"].isna()).sum())
    if not without_restart:
        return note
    fallback = f"{without_restart} in-progress task(s) without a remaining early start: early start read"
    return "; ".join(filter(None, [note, fallback]))
