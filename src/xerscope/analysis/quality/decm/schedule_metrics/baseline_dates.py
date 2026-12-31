"""DECM 06A501a, 06A504a and 06A504b: missing baseline dates, and actual dates changed since the last update."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....schedule.populations import Funnel, activity_funnel, flagged_activities, with_baseline
from ...rules import RuleOutput, rule
from .earlier_update import STATUS_PERIOD_DAYS, update_a_period_ago


@dataclass(frozen=True)
class _ChangedDates:
    """The tasks whose actual date is no longer the one the earlier update reported."""

    codes: list
    dates_then: list  # the earlier update's date of each, in the same order
    deleted_count: int  # tasks with that date then that are not in the schedule now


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


@rule("decm_06a504a_actual_starts_changed", "%")
def decm_06a504a_actual_starts_changed(context, status_period_days: float = STATUS_PERIOD_DAYS) -> RuleOutput:
    """Actual date changed since the previous update.

    Counts: changed / with that actual date in the earlier update

    06A504a: X/Y <= 10%, Y = tasks with an actual start in the update one status period earlier
    (block 10 step 1). UNRESOLVED: a task deleted since stays in Y and not in X
    """
    return _actual_date_changes(context, "act_start_date", status_period_days)


@rule("decm_06a504b_actual_finishes_changed", "%")
def decm_06a504b_actual_finishes_changed(context, status_period_days: float = STATUS_PERIOD_DAYS) -> RuleOutput:
    """Actual date changed since the previous update.

    Counts: changed / with that actual date in the earlier update

    06A504b: X/Y <= 10%, Y = tasks with an actual finish in the update one status period earlier
    (block 10 step 1). UNRESOLVED: a task deleted since stays in Y and not in X
    """
    return _actual_date_changes(context, "act_end_date", status_period_days)


def _actual_date_changes(context, column: str, status_period_days: float) -> RuleOutput:
    """Return the tasks whose actual date in ``column`` is another day than a status period ago reported.

    Y = tasks with that date in the earlier update (v8.0 block 10 step 1: "in the previous month IMS"); X = those
    of them whose date is another day, or blank, in this one. UNRESOLVED: a task deleted since has no date to
    compare; the sheet does not say whether it is changed. It stays in Y, not in X, and the note counts them.
    """
    previous = update_a_period_ago(context, status_period_days)
    if previous is None:
        return RuleOutput(note=f"needs an update {status_period_days:g} days older")
    now = context.snapshot.by_code
    changes = _changed_dates(previous.by_code[column], now[column])
    flagged = now.loc[changes.codes].reset_index()
    shown = flagged_activities(flagged, previous=changes.dates_then, now=flagged.get(column))
    funnel = activity_funnel(previous).keep(
        "with that actual date in the earlier update", "DECM 8.0", lambda rows: rows[column].notna()
    )
    checked = funnel.rows
    note = _earlier_tasks_note(previous, len(checked), changes.deleted_count)
    return RuleOutput(shown, len(flagged), len(checked), note=note, checked=checked, funnel=funnel)


def _changed_dates(dates_then: pd.Series, dates_now: pd.Series) -> _ChangedDates:
    """Compare by calendar day the actual dates of the two updates, both indexed by Activity ID."""
    reported = dates_then.dropna()
    still_there = reported.index.intersection(dates_now.index)
    day_now = dates_now.loc[still_there].dt.normalize()
    day_then = reported[still_there].dt.normalize()
    codes = list(still_there[day_now != day_then])  # a removed date differs too
    return _ChangedDates(
        codes=codes,
        dates_then=[reported[code] for code in codes],
        deleted_count=len(reported) - len(still_there),
    )


def _earlier_tasks_note(previous, checked_count: int, deleted_count: int) -> str:
    """Say which update the tasks checked come from, and how many are gone since; empty when none is checked."""
    if not checked_count:
        return ""
    note = f"checked: tasks of the update of {previous.data_date:%Y-%m-%d}"
    return f"{note}, {deleted_count} of them deleted since" if deleted_count else note
