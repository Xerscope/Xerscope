"""One earned value point per update of a project: the series behind the S-curve and the index charts.

Each update is measured against the same baseline (``evm_series``) or against its own
(``evm_series_on_own_baselines``): a baseline is made again in the life of a project, and an update is
true at its status date. For example an update with EV 24 h and PV 40 h has an SPI of 0.60; after one at
0.75, ``change_since_previous`` gives -0.15, but only when both are read on the same plan.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from itertools import pairwise

import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...quality.checks import AnalysisContext, CheckResult, run_metric
from ...quality.standards import Metric
from ...schedule.baseline import Baseline, is_same_plan, relinked, restricted
from ...schedule.task_filters import CodeFilter
from .point import ev_point

BaselineOf = Callable[[Snapshot], Baseline | None]  # the baseline of each update, its own; None without one


def evm_series(
    store: SnapshotStore, baseline: Baseline, link_by_guid: bool = False, code_filter: CodeFilter | None = None
) -> pd.DataFrame:
    """Return one ``ev_point`` row per update, all against ``baseline``.

    ``link_by_guid``: each update against the baseline with that update's renumbered tasks under their
    new Activity IDs (``relinked``); ``code_filter``: each update's tasks of that code only
    (``update_and_baseline_of_code``).
    """
    rows = [_point_row(snapshot, baseline, link_by_guid, code_filter) for snapshot in store]
    return pd.DataFrame(rows)


def evm_series_on_own_baselines(
    store: SnapshotStore,
    baseline_for: BaselineOf,
    link_by_guid: bool = False,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """Return ``evm_series`` with each update read against its own baseline, the one ``baseline_for`` gives it.

    One baseline over the whole series would give the earlier updates a plan they did not have. An update
    without a baseline keeps its date and nothing else. ``baseline_changed``: the update before it was not
    read on the same plan, so the difference of the two is no progress; False for the first update.
    """
    baselines = [baseline_for(snapshot) for snapshot in store]
    rows = [
        _own_row(snapshot, baseline, link_by_guid, code_filter)
        for snapshot, baseline in zip(store, baselines, strict=True)
    ]
    changed = [not is_same_plan(before, after) for before, after in pairwise(baselines)]
    return pd.DataFrame(rows).assign(baseline_changed=[False, *changed])


def _own_row(snapshot: Snapshot, baseline: Baseline | None, link_by_guid: bool, code_filter: CodeFilter | None) -> dict:
    """Return the figures of ``snapshot`` against ``baseline``, or its date alone without one."""
    if baseline is None:
        return {"data_date": snapshot.data_date}
    return _point_row(snapshot, baseline, link_by_guid, code_filter)


def _point_row(snapshot: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None) -> dict:
    """Return the series row of ``snapshot`` against ``baseline``."""
    update, its_baseline = update_as_read(snapshot, baseline, link_by_guid, code_filter)
    return ev_point(update, its_baseline).as_row()


def update_as_read(
    snapshot: Snapshot, baseline: Baseline, link_by_guid: bool, code_filter: CodeFilter | None
) -> tuple[Snapshot, Baseline]:
    """Return the update and the baseline as the window's two options have them read: linked, then filtered."""
    linked = relinked(baseline, snapshot) if link_by_guid else baseline
    return update_and_baseline_of_code(snapshot, linked, code_filter)


def update_and_baseline_of_code(
    snapshot: Snapshot, baseline: Baseline, code_filter: CodeFilter | None
) -> tuple[Snapshot, Baseline]:
    """Return both with only the tasks ``code_filter`` holds in ``snapshot``; as given without a filter.

    The earned value functions then measure that part of the project by their usual formulas: BAC, PV and
    EV on the baseline tasks kept, AC and ETC on the update's. The codes are read in the update, so a
    baseline without codes (a P6 XML export) is filtered too. The update's other tables (assignments,
    links, WBS) stay whole: only what reads its tasks follows.
    """
    if code_filter is None:
        return snapshot, baseline
    kept = code_filter.tasks(snapshot)
    tasks = snapshot.tasks
    return replace(snapshot, tasks=tasks[tasks["task_code"].isin(kept)]), restricted(baseline, kept)


def plan_before(store: SnapshotStore, baseline_for: BaselineOf) -> Baseline | None:
    """Return the plan in force before the latest update's: the last one read by an earlier update that differs.

    None without a baseline on the latest update, or when no earlier one was read on another plan. A copy of
    the baseline under a new P6 id is the same plan (``is_same_plan``), and planned dates are none.
    """
    plans = plans_read(store, baseline_for)
    if not plans or plans[-1][0] is not store.latest:
        return None
    in_force = plans[-1][1]
    return next((earlier for _, earlier in reversed(plans) if not is_same_plan(earlier, in_force)), None)


def plans_read(store: SnapshotStore, baseline_for: BaselineOf) -> list[tuple[Snapshot, Baseline]]:
    """Return the updates read on a baseline, each with it.

    Left out: the updates without one, and those on their own planned dates, which move with each update.
    """
    read = [(snapshot, baseline_for(snapshot)) for snapshot in store]
    return [(snapshot, baseline) for snapshot, baseline in read if baseline is not None and not baseline.is_planned]


def update_and_previous(series: pd.DataFrame, data_date: pd.Timestamp) -> tuple[pd.Series, pd.Series | None]:
    """Return the row of the update at ``data_date`` and the row of the update before it, from ``evm_series``.

    The last row when several updates share the date; before it, the last one with an earlier date. None
    for the first update, and for one read on another plan than the update before it
    (``evm_series_on_own_baselines``).
    """
    row = series[series["data_date"] == data_date].iloc[-1]
    earlier = series[series["data_date"] < data_date]
    if earlier.empty or row.get("baseline_changed", False):
        return row, None
    return row, earlier.iloc[-1]


def change_since_previous(row: pd.Series, previous: pd.Series | None, column: str) -> float | None:
    """Return ``column`` of an update minus its value in the previous one (``update_and_previous``).

    None without a previous update or when either value is missing (an index of the first update, a cost
    SPI without planned value cost).
    """
    if previous is None or pd.isna(previous[column]) or pd.isna(row[column]):
        return None
    return row[column] - previous[column]


@dataclass(frozen=True)
class _BeiReading:
    """How ``bei_series`` gets the result of a metric on an update."""

    baseline_for: BaselineOf
    result_of: Callable[[Metric, Snapshot], CheckResult] | None
    code_filter: CodeFilter | None

    def result(self, metric: Metric, snapshot: Snapshot) -> CheckResult:
        """Return the result of ``metric`` on ``snapshot``, taken from ``result_of`` when that applies."""
        if self.result_of is not None and self.code_filter is None:
            return self.result_of(metric, snapshot)
        baseline = self.baseline_for(snapshot)
        if baseline is None:
            return run_metric(metric, AnalysisContext(snapshot, baseline=None))
        update, its_baseline = update_and_baseline_of_code(snapshot, baseline, self.code_filter)
        return run_metric(metric, AnalysisContext(update, baseline=its_baseline))


def bei_series(
    store: SnapshotStore,
    bei_metrics: Mapping[str, Metric],
    baseline_for: BaselineOf,
    result_of: Callable[[Metric, Snapshot], CheckResult] | None = None,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """Return the Baseline Execution Index of every update under the P6 and DCMA definitions.

    ``bei_metrics`` holds the ``bei`` metric of the "P6" and "DCMA" standards; ``baseline_for`` gives each
    update its own baseline. ``result_of(metric, snapshot)``, when given, supplies each result (the app's
    per-session cache). ``code_filter``: the index of each update's tasks of that code; ``result_of`` holds
    the whole project, so each result is then computed here. Columns: data_date, bei_p6, bei_dcma.
    """
    reading = _BeiReading(baseline_for, result_of, code_filter)
    rows = [
        {
            "data_date": snapshot.data_date,
            "bei_p6": reading.result(bei_metrics["P6"], snapshot).value,
            "bei_dcma": reading.result(bei_metrics["DCMA"], snapshot).value,
        }
        for snapshot in store
    ]
    return pd.DataFrame(rows)
