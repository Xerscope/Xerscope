"""What each week gained, in hours and in plan time, and the windows of weeks summed from it.

A week runs from one update to the next; both are read on the plan in force during the week. If EV rose
from 10 h to 24 h and PV from 0 h to 40 h, the week earned 14 h of the 40 h asked. Over four weeks the
gains are summed and then divided: earned / asked is the SPI of the window, ES gained / time elapsed
its pace.

Read in this order:

1. ``weekly_gains``: one row per week.
2. ``moving_window``, ``window_weeks``, ``spi_by_window``, ``gains_since_first``: weeks summed.
3. ``baseline_changes``: what a new baseline made disappear from the cumulative figures.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.baseline import Baseline, held_by_both, is_same_plan, relinked
from ...schedule.task_filters import CodeFilter
from .activity_values import earned
from .plan_reached import EarnedSchedule, earned_schedule
from .point import EvPoint, ev_point
from .series import BaselineOf, plans_read, update_and_baseline_of_code, update_as_read

GAIN_COLUMNS = ["ev_gain_hr", "pv_gain_hr", "es_gain_min", "at_gain_min"]


def weekly_gains(
    store: SnapshotStore,
    baseline_for: BaselineOf,
    link_by_guid: bool = False,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """Return one row per update after the first: what the week before it earned and what the plan asked.

    Both ends are read on the baseline of the opening update, and on the tasks of it that both updates hold
    (and ``code_filter`` keeps in both): a baseline made again, or a task deleted or recoded, adds no jump.
    ``baseline_changed``: the closing update names another plan; ``baseline``: where the plan read comes
    from, so that probable or fallback baselines show week by week. Gains are missing without a baseline,
    the time ones also without an ES at either end. ``link_by_guid``: as ``evm_series``.
    """
    rows = [
        _week_row(store[index - 1], store[index], baseline_for, link_by_guid, code_filter)
        for index in range(1, len(store))
    ]
    return pd.DataFrame(rows, columns=["data_date", "week_start", *GAIN_COLUMNS, "baseline_changed", "baseline"])


def _week_row(
    opening: Snapshot,
    closing: Snapshot,
    baseline_for: BaselineOf,
    link_by_guid: bool,
    code_filter: CodeFilter | None,
) -> dict:
    """Return the gains of the week from ``opening`` to ``closing``; its two dates alone without a baseline."""
    row: dict = {"data_date": closing.data_date, "week_start": opening.data_date}
    baseline, next_baseline = baseline_for(opening), baseline_for(closing)
    if baseline is None:
        return row
    opening_plan, closing_plan = _plan_of_the_week(opening, closing, baseline, link_by_guid, code_filter)
    # both plans are linked already (_plan_of_the_week): not a second time
    opening_figures = _figures_on_plan(opening, opening_plan, link_by_guid=False, code_filter=code_filter)
    closing_figures = _figures_on_plan(closing, closing_plan, link_by_guid=False, code_filter=code_filter)
    row["ev_gain_hr"] = closing_figures.point.ev_hr - opening_figures.point.ev_hr
    row["pv_gain_hr"] = closing_figures.point.pv_hr - opening_figures.point.pv_hr
    row["es_gain_min"], row["at_gain_min"] = time_gains(opening_figures.schedule, closing_figures.schedule)
    row["baseline_changed"] = not is_same_plan(baseline, next_baseline)
    row["baseline"] = baseline.source or baseline.label
    return row


def _plan_of_the_week(
    opening: Snapshot, closing: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> tuple[Baseline, Baseline]:
    """Return ``baseline`` as each end of the week reads it: linked to that update, on the tasks of both."""
    opening_plan, opening_codes = _end_of_the_week(opening, baseline, link_by_guid, code_filter)
    closing_plan, closing_codes = _end_of_the_week(closing, baseline, link_by_guid, code_filter)
    return held_by_both(opening_plan, opening_codes, closing_plan, closing_codes)


def _end_of_the_week(
    update: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> tuple[Baseline, set[str]]:
    """Return the plan linked to ``update`` and the tasks of ``update`` the week may count."""
    codes = code_filter.tasks(update) if code_filter else set(update.activities["task_code"])
    linked = relinked(baseline, update) if link_by_guid else baseline
    return linked, codes


@dataclass(frozen=True)
class _Figures:
    """One update on one plan: its earned value point and its Earned Schedule."""

    point: EvPoint
    schedule: EarnedSchedule


def _figures_on_plan(
    snapshot: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> _Figures:
    """Return the figures of ``snapshot`` on ``baseline``, linked and filtered as ``evm_series`` does."""
    update, its_baseline = update_as_read(snapshot, baseline, link_by_guid, code_filter)
    earned_values = earned(update, its_baseline)
    point = ev_point(update, its_baseline, earned_values)
    return _Figures(point, earned_schedule(update, its_baseline, earned_values))


def time_gains(opening: EarnedSchedule, closing: EarnedSchedule) -> tuple[float, float]:
    """Return (ES gained, time elapsed) from ``opening`` to ``closing``, in minutes of the opening plan time.

    Read from date to date: ``es_min`` and ``at_min`` count from the first baseline task each update still
    holds, an origin that moves when that task is deleted. NaN where either end has no value. The time
    elapsed runs between the ``at_date``: none for a week opened after completion, negative when a finish
    dated before the opening's is reported, so that the weeks add up to the time really taken
    (``gain_ratio`` then gives no pace).
    """
    if opening.plan_time is None or closing.plan_time is None:
        return float("nan"), float("nan")
    axis = opening.plan_time.axis()
    elapsed = float(axis.work(closing.at_date) - axis.work(opening.at_date))
    if opening.es_date is None or closing.es_date is None:
        return float("nan"), elapsed
    return float(axis.work(closing.es_date) - axis.work(opening.es_date)), elapsed


def weeks_in_window(weeks: pd.DataFrame, data_date: pd.Timestamp, days: int = 28) -> pd.DataFrame:
    """Return the weeks from the last update dated at least ``days`` calendar days before ``data_date`` up to it.

    ``weeks``: one row per week, ``week_start`` to ``data_date``. Days are compared, not hours. Empty
    without such an update.
    """
    weeks_so_far = weeks[weeks["data_date"] <= data_date]
    too_recent_from = data_date.normalize() - pd.Timedelta(days=days - 1)
    early_enough_starts = weeks_so_far.loc[weeks_so_far["week_start"] < too_recent_from, "week_start"]
    return weeks_so_far[weeks_so_far["week_start"] >= early_enough_starts.max()]


def moving_window(gains: pd.DataFrame, data_date: pd.Timestamp, days: int = 28) -> pd.Series | None:
    """Return the weeks of ``weekly_gains`` in the window (``weeks_in_window``) summed; None without one.

    The four gains (missing when one week misses it), ``window_start``, ``weeks`` and
    ``baseline_changes``. A ratio of these sums weighs each week by what the plan asked (Lipke); the mean
    of the weekly ratios would not.
    """
    window = weeks_in_window(gains, data_date, days)
    if window.empty:
        return None
    sums = window[GAIN_COLUMNS].astype(float).sum(skipna=False)
    change_count = int(window["baseline_changed"].eq(True).sum())
    return pd.Series(
        {**sums, "window_start": window["week_start"].min(), "weeks": len(window), "baseline_changes": change_count}
    )


def window_weeks(gains: pd.DataFrame, data_date: pd.Timestamp, hours_per_day: float, days: int = 28) -> pd.DataFrame:
    """Return the weeks ``moving_window`` sums at ``data_date``, one row each, oldest first; empty without one.

    The hours earned and planned, the plan days gained and elapsed, ``baseline_changed`` and the
    ``baseline`` read: apart from their sum, they show which week weighs on the window.
    """
    window = moving_window(gains, data_date, days)
    if window is None:
        columns = ["week_start", "data_date", "ev_gain_hr", "pv_gain_hr", "es_gain_plan_d", "at_gain_plan_d"]
        return pd.DataFrame(columns=[*columns, "baseline_changed", "baseline"])
    is_in_window = (gains["week_start"] >= window["window_start"]) & (gains["data_date"] <= data_date)
    weeks = gains[is_in_window]
    minutes_per_day = 60 * hours_per_day
    table = pd.DataFrame(
        {
            "week_start": weeks["week_start"],
            "data_date": weeks["data_date"],
            "ev_gain_hr": weeks["ev_gain_hr"].astype(float),
            "pv_gain_hr": weeks["pv_gain_hr"].astype(float),
            "es_gain_plan_d": weeks["es_gain_min"].astype(float) / minutes_per_day,
            "at_gain_plan_d": weeks["at_gain_min"].astype(float) / minutes_per_day,
            "baseline_changed": weeks["baseline_changed"],
            "baseline": weeks["baseline"],
        }
    )
    return table.reset_index(drop=True)


def gain_ratio(sums: pd.Series | None, gained: str, asked: str) -> float | None:
    """Return ``gained`` / ``asked`` of summed gains; None without sums, when one is missing or nothing was asked.

    Earned over planned hours is the SPI of these weeks, ES gained over time elapsed their pace.
    """
    if sums is None or pd.isna(sums[gained]) or pd.isna(sums[asked]) or not sums[asked] > 0:
        return None
    return float(sums[gained] / sums[asked])


def gains_since_first(gains: pd.DataFrame, data_date: pd.Timestamp) -> pd.Series:
    """Return ``GAIN_COLUMNS`` summed over the weeks up to ``data_date`` that hold all four.

    A week read before the plan starts has no ES and is left out. ``weeks`` of ``weekly_gains`` are loaded,
    ``weeks_read`` are summed.
    """
    weeks_so_far = gains[gains["data_date"] <= data_date]
    read = weeks_so_far.dropna(subset=GAIN_COLUMNS)
    return pd.Series({**read[GAIN_COLUMNS].astype(float).sum(), "weeks": len(weeks_so_far), "weeks_read": len(read)})


def spi_of_weeks(weeks: pd.DataFrame) -> float | None:
    """Return the hours earned over the hours asked in ``weeks``, summed.

    None when nothing was asked, or a week misses one.
    """
    sums = weeks[["ev_gain_hr", "pv_gain_hr"]].astype(float).sum(skipna=False)
    return gain_ratio(sums, "ev_gain_hr", "pv_gain_hr")


def spi_by_window(weeks: pd.DataFrame, days: int = 28) -> pd.DataFrame:
    """Return, for each update that closes a week, ``spi_4w``: the ``spi_of_weeks`` of its ``weeks_in_window``."""
    ratios = [spi_of_weeks(weeks_in_window(weeks, when, days)) for when in weeks["data_date"]]
    return pd.DataFrame({"data_date": weeks["data_date"], "spi_4w": pd.Series(ratios, dtype=float)})


def baseline_changes(
    store: SnapshotStore,
    baseline_for: BaselineOf,
    link_by_guid: bool = False,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """Return one row per update whose baseline is another plan than the last one read, read on both.

    Same tasks, dates, hours and costs make one plan (``is_same_plan``). Updates without a baseline, or on
    their own planned dates, are passed over; a change outside ``code_filter`` is none. ``absorbed_d`` =
    ``gap_new_d`` - ``gap_old_d``, the time gap in calendar days the change takes out of the cumulative
    figures: with the same BAC, a copy of the project under way; a BAC that grows is scope added.
    ``link_by_guid``: as ``evm_series``.
    """
    rows = [
        _change_row(snapshot, old, new, link_by_guid, code_filter)
        for (_, old), (snapshot, new) in pairwise(plans_read(store, baseline_for))
        if _is_change(snapshot, old, new, code_filter)
    ]
    columns = ["data_date", "gap_old_d", "gap_new_d", "absorbed_d", "bac_old_hr", "bac_new_hr", "added", "removed"]
    return pd.DataFrame(rows, columns=[*columns, "baseline_old", "baseline_new"])


def _is_change(snapshot: Snapshot, old: Baseline, new: Baseline, code_filter: CodeFilter | None) -> bool:
    """Tell whether ``new`` is another plan than ``old`` for the tasks ``code_filter`` holds in ``snapshot``."""
    _, old_part = update_and_baseline_of_code(snapshot, old, code_filter)
    _, new_part = update_and_baseline_of_code(snapshot, new, code_filter)
    return not is_same_plan(old_part, new_part)


def _change_row(
    snapshot: Snapshot, old: Baseline, new: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> dict:
    """Return ``snapshot`` read on the plan it leaves and on the one it takes (see ``baseline_changes``)."""
    on_old = _figures_on_plan(snapshot, old, link_by_guid, code_filter)
    on_new = _figures_on_plan(snapshot, new, link_by_guid, code_filter)
    gap_old_d, gap_new_d = _gap_days(on_old.schedule), _gap_days(on_new.schedule)
    _, old_part = update_and_baseline_of_code(snapshot, old, code_filter)
    return {
        "data_date": snapshot.data_date,
        "gap_old_d": gap_old_d,
        "gap_new_d": gap_new_d,
        "absorbed_d": gap_new_d - gap_old_d,
        "bac_old_hr": on_old.point.bac_hr,
        "bac_new_hr": on_new.point.bac_hr,
        "added": len(set(on_old.point.unbaselined) - set(on_new.point.unbaselined)),
        "removed": len(old_part.frame.index.difference(new.frame.index)),
        "baseline_old": old.source or old.label,
        "baseline_new": new.source or new.label,
    }


def _gap_days(schedule: EarnedSchedule) -> float:
    """Return the time gap in calendar days, NaN without one."""
    return float("nan") if schedule.gap_calendar_d is None else schedule.gap_calendar_d
