"""Changes of durations and of progress, on the activities both updates hold.

Example. A 10-day activity is under way with 6 days left. In the next update it has 4 days left and still reports
20 % Physical % complete: "remaining duration cut", -2 wd, because nothing was built. Had the Physical % complete
gone up, the two days would be progress and no duration row.

Durations are compared in hours, as P6 stores them: a calendar change alone re-expresses the same hours in other
days. ``delta`` is in days of the later calendar, the earlier duration converted on it.
"""

from __future__ import annotations

from collections.abc import Iterator

import pandas as pd

from .rows import Amount, Change, amount_rows, differs, values_where

STATUS_ORDER = {"Not started": 0, "In progress": 1, "Complete": 2}
PERCENT_COMPLETE = Amount("pct_complete", "Progress", "% complete", "% complete", "pts")


def duration_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the original durations changed, then the remaining durations increased and cut."""
    return [
        *_original_duration_rows(previous, current),
        *_remaining_increase_rows(previous, current),
        *_remaining_cut_rows(previous, current),
    ]


def _original_duration_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities whose original duration in hours differs."""
    earlier_d = previous["target_drtn_hr_cnt"] / current["hours_per_day"]
    delta_wd = current["original_d"] - earlier_d
    is_changed = differs(previous["target_drtn_hr_cnt"], current["target_drtn_hr_cnt"])
    rows = values_where(is_changed, previous["original_d"], current["original_d"], delta_wd)
    return [
        Change("Durations", "original duration changed", code, "original duration", before, after, delta, "wd")
        for code, before, after, delta in rows
    ]


def _remaining_increase_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities, not complete, with more remaining hours than before."""
    # 1e-9 h: two equal durations read as floats, not a change
    is_longer = current["remain_drtn_hr_cnt"] > previous["remain_drtn_hr_cnt"] + 1e-9
    is_increased = is_longer & ~current["is_complete"]
    return [
        Change("Durations", "remaining duration increased", code, "remaining duration", before, after, delta, "wd")
        for code, before, after, delta in _remaining_values(is_increased, previous, current)
    ]


def _remaining_cut_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities whose remaining hours fell without progress: a change of the plan.

    Work under way loses remaining duration as it progresses, so only a cut with no progress to it counts.
    """
    is_shorter = current["remain_drtn_hr_cnt"] < previous["remain_drtn_hr_cnt"] - 1e-9
    has_no_progress = ~current["is_started"] | is_without_physical_progress(previous, current)
    return [
        Change("Durations", "remaining duration cut", code, "remaining duration", before, after, delta, "wd")
        for code, before, after, delta in _remaining_values(is_shorter & has_no_progress, previous, current)
    ]


def _remaining_values(is_listed: pd.Series, previous: pd.DataFrame, current: pd.DataFrame) -> Iterator[tuple]:
    """Return the Activity ID, the remaining days before and after, and the difference of the rows listed."""
    earlier_d = previous["remain_drtn_hr_cnt"] / current["hours_per_day"]
    delta_wd = current["remaining_d"] - earlier_d
    return values_where(is_listed, previous["remaining_d"], current["remaining_d"], delta_wd)


def is_without_physical_progress(previous: pd.DataFrame, current: pd.DataFrame) -> pd.Series:
    """Tell which activities, not complete, report the same Physical % complete in both updates.

    Both tables hold the same activities in the same order. A % complete that is not of the Duration or Units
    type is read as Physical (``xer.model.percent_complete``). Level of effort and WBS summaries are left
    out: P6 computes their durations. AACE RP 29R-03 3.4.K.4: a remaining duration "changed without a
    change in percent complete" is a non-progress revision.
    """
    is_entered = ~current["complete_pct_type"].isin(["CP_Drtn", "CP_Units"])
    for computed in ("is_complete", "is_loe", "is_wbs_summary"):
        is_entered &= ~current[computed].astype(bool)
    before, after = _physical_pct(previous), _physical_pct(current)
    return is_entered & ((after - before).abs() < 1e-9)


def _physical_pct(activities: pd.DataFrame) -> pd.Series:
    """Return the Physical % complete of each activity, 0 when blank."""
    return pd.to_numeric(activities["phys_complete_pct"], errors="coerce").fillna(0.0)


def progress_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the status changes, the actual dates rewritten or removed, and the % complete changes."""
    return [
        *_status_rows(previous, current),
        *_actual_date_rows("act_start_date", "actual start", previous, current),
        *_actual_date_rows("act_end_date", "actual finish", previous, current),
        *amount_rows(PERCENT_COMPLETE, previous, current),
    ]


def _status_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return one row per activity whose status differs: started, finished or status reverted."""
    is_changed = differs(previous["status"], current["status"])
    return [
        Change("Progress", _status_change(before, after), code, "status", before, after)
        for code, before, after in values_where(is_changed, previous["status"], current["status"])
    ]


def _status_change(before: str, after: str) -> str:
    """Return the word for a change of status: reverted when the activity went back."""
    if STATUS_ORDER.get(after, 0) < STATUS_ORDER.get(before, 0):
        return "status reverted"
    return "finished" if after == "Complete" else "started"


def _actual_date_rows(column: str, label: str, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the actual dates already reported then changed, then those removed.

    A first actual date is progress and has no row here.
    """
    before, after = previous[column], current[column]
    is_rewritten = before.notna() & after.notna() & (before != after)
    is_removed = before.notna() & after.isna()
    changes = []
    for code, old_date, new_date in values_where(is_rewritten, before, after):
        changes.append(Change("Progress", f"{label} changed (retroactive)", code, label, old_date, new_date))
    for code, old_date in values_where(is_removed, before):
        changes.append(Change("Progress", f"{label} removed", code, label, old_date, None))
    return changes
