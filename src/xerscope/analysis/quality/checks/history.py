"""Every check on every update of a series: the week-over-week health trend."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from ....store import SnapshotStore, update_labels
from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ..rules import AnalysisContext
from ..standards import Metric, Standard
from .result import CheckResult
from .running import run_standard

BaselineChoice = Baseline | Callable[[Snapshot], Baseline | None] | None  # one for all updates, or one each
ResultOf = Callable[[Metric, Snapshot], CheckResult]


def health_history(
    store: SnapshotStore,
    standard: Standard,
    baseline: BaselineChoice = None,
    result_of: ResultOf | None = None,
) -> pd.DataFrame:
    """Return every metric on every snapshot, one row each (long format).

    ``baseline`` is one Baseline for all snapshots, or a function giving each its own
    (e.g. ``Baseline.planned``). ``result_of(metric, update)``, when given, supplies each result
    instead (the app's per-session cache); ``baseline`` is then not read.
    """
    rows = []
    for index, update in enumerate(store):
        if result_of is None:
            results = _run_on_update(store, update, standard, baseline)
        else:
            results = [result_of(metric, update) for metric in standard.metrics]
        rows += [_history_row(index, update, result) for result in results]
    frame = pd.DataFrame(rows)
    frame[["found", "total"]] = frame[["found", "total"]].astype("Int64")
    return frame


def _run_on_update(
    store: SnapshotStore, update: Snapshot, standard: Standard, baseline: BaselineChoice
) -> list[CheckResult]:
    """Return the results of the standard run on one update, against the baseline chosen for it."""
    update_baseline = baseline(update) if callable(baseline) else baseline
    return run_standard(standard, AnalysisContext(update, store, update_baseline))


def _history_row(index: int, update: Snapshot, result: CheckResult) -> dict:
    """Return the row of one check on one update in ``health_history``."""
    return {
        "snapshot_idx": index,
        "data_date": update.data_date,
        "id": result.metric.id,
        "check": result.metric.name,
        "actual": result.value,
        "found": result.numerator,
        "total": result.denominator,
        "status": result.status,
    }


def health_wide(history: pd.DataFrame, standard: Standard) -> pd.DataFrame:
    """Return the history as a table: one row per check, one column per update (``update_labels``).

    ``history`` is the long frame from :func:`health_history`; rows follow the standard's order.
    """
    ids = [metric.id for metric in standard.metrics]
    # every dated update of the history: pivot_table drops one on which no check has a value. A file with no
    # status date has no column; a missing date among the others would leave them unsorted
    dates = sorted(set(history["data_date"].dropna()))
    wide = history.pivot_table(index="id", columns="data_date", values="actual", aggfunc="first")
    wide = wide.reindex(index=ids, columns=dates)
    label_of = dict(zip(dates, update_labels(dates), strict=True))
    wide.columns = [label_of[column] for column in wide.columns]
    check_names = [standard[metric_id].name for metric_id in wide.index]
    wide.insert(0, "check", check_names)
    return wide.reset_index()
