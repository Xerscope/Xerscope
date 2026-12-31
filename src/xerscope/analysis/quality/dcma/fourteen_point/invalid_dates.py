"""DCMA point 9: forecast dates before the status date and actual dates after it."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from ....schedule.populations import (
    activity_funnel,
    actual_after,
    flagged_activities,
    forecast_before,
    forecast_blank,
    invalid_date_reason,
    not_judged_note,
)
from ...rules import RuleOutput, rule
from .population import without_loe_and_milestones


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
    """  # noqa: D205
    data_date = context.snapshot.data_date
    if data_date is None:
        return RuleOutput(note="no status date")
    funnel = without_loe_and_milestones(activity_funnel(context.snapshot)).exclude("complete", "PAM 200.1")
    tasks = funnel.rows

    forecast_in_the_past = forecast_before(tasks, data_date, date_grain)
    actual_in_the_future = actual_after(tasks, data_date, date_grain)
    invalid = forecast_in_the_past | actual_in_the_future
    reasons = invalid_date_reason(forecast_in_the_past, actual_in_the_future)[invalid]
    return RuleOutput(
        flagged_activities(tasks[invalid], reason=reasons),
        int(invalid.sum()),
        len(tasks),
        note=_date_grain_note(tasks, invalid, date_grain),
        checked=tasks,
        funnel=funnel,
    )


def _date_grain_note(tasks: pd.DataFrame, invalid: pd.Series, date_grain: str) -> str:
    """Say how dates were compared, and how many tasks had no forecast date to judge."""
    note = f"dates compared by {date_grain}"
    blank_and_not_flagged = forecast_blank(tasks) & ~invalid
    if unjudged := not_judged_note(blank_and_not_flagged, "a forecast date"):
        note += f"; {unjudged}"
    return note
