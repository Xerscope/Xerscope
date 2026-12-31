"""The session's caches of what the pages compute: memoised analyses, the checks' results, the score job."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import pandas as pd
import streamlit as st

from xerscope.analysis import AnalysisContext, Baseline, Standard
from xerscope.analysis.against_baseline.evm import EvPoint, ev_point
from xerscope.analysis.quality.checks import CheckResult, run_metric, run_standard
from xerscope.analysis.quality.standards import Metric
from xerscope.analysis.schedule.task_filters import CodeFilter
from xerscope.analysis.updates.progress import ppc_series
from xerscope.app.baseline.baselines import baseline_for, baseline_for_checks, data_identity, snapshot_identity
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot

MEMO_SIZE = 128  # entries per session, and one more per check of the uploaded standard (at most MAX_CHECKS)


def memo(key: tuple, function, *arguments, keep: bool = True, baseline: bool = True):
    """Return the value cached per session, keyed on the loaded files and the baseline.

    Heavy analyses run once per data set.

    The full key: ``data_identity`` (files, projects, and the baseline with its EV basis unless the
    analysis reads no baseline: ``baseline`` False), then ``key``, which names the
    analysis and everything else it reads. ``function(*arguments)`` runs only on a cache miss;
    ``keep=False`` then returns the value without storing it (a series over every update that
    should not hold each update's frames). The cache lives in the session's state, never
    process-wide; past MEMO_SIZE entries the least recently used goes. Callers do not modify what
    it returns: the next reader gets the same object.
    """
    cache = st.session_state.setdefault("_memo", {})
    full_key = data_identity(baseline) + key
    if full_key in cache:
        cache[full_key] = cache.pop(full_key)  # most recently used last
        return cache[full_key]
    value = function(*arguments)
    if keep:
        uploaded = st.session_state.get("uploaded_standards", {})
        while len(cache) >= MEMO_SIZE + sum(len(standard.metrics) for standard in uploaded.values()):
            cache.pop(next(iter(cache)))
        cache[full_key] = value
    return value


def drop_memo(name: str) -> None:
    """Drop every value cached for the analysis ``name``, the first part of its key, whatever it was computed on."""
    cache = st.session_state.get("_memo", {})
    start = len(data_identity(False))
    for full_key in [full_key for full_key in cache if full_key[start : start + 1] == (name,)]:
        del cache[full_key]


def project_point(snapshot: Snapshot) -> EvPoint | None:
    """Return the earned value of the whole project as Earned value reads it, None without baseline hours."""
    own = baseline_for(snapshot)
    if own is None or own.bac_hours <= 0:
        return None
    return memo(("project_point", snapshot.source, str(snapshot.data_date)), ev_point, snapshot, own)


def ppc_by_week(
    store: SnapshotStore, include_overdue: bool = True, code_filter: CodeFilter | None = None
) -> pd.DataFrame:
    """Return the PPC of every week, once per session (``ppc_series``)."""
    key = ("ppc", include_overdue, code_filter)
    return memo(key, ppc_series, store, include_overdue, code_filter, baseline=False)


def metric_result(metric: Metric, snapshot: Snapshot, store: SnapshotStore, keep: bool = True) -> CheckResult:
    """Return ``metric`` on ``snapshot`` against the baseline the checks read for it, once per session.

    ``baseline_for_checks``: the one assigned in the update's file when it holds one, else the sidebar's.
    Health, Audit and the BEI of Earned value read the same entry. Key (with ``memo``'s): the metric as
    written (rule, parameters, target, standard: its repr) and the update (file, data date). The EV
    basis is in ``memo``'s key: it sets the dates of a separate baseline (``Baseline.from_snapshot``).
    """

    def computed() -> CheckResult:  # built on a miss only
        return run_metric(metric, AnalysisContext(snapshot, store, baseline_for_checks(snapshot)))

    return memo(_metric_key(metric, snapshot), computed, keep=keep)


def _metric_key(metric: Metric, snapshot: Snapshot) -> tuple:
    """Return the memo key of one metric on one update: the metric's definition, the file and its data date."""
    return ("metric", repr(metric), *snapshot_identity(snapshot))


def standard_results(standard: Standard, snapshot: Snapshot, store: SnapshotStore) -> list[CheckResult]:
    """Return every check of ``standard`` on ``snapshot``, each through :func:`metric_result`."""
    return [metric_result(metric, snapshot, store) for metric in standard.metrics]


def hold_standard_results(standard: Standard, snapshot: Snapshot, results: list[CheckResult]) -> None:
    """Store the results computed outside the script run (ScoreJob) where ``metric_result`` reads."""
    for metric, result in zip(standard.metrics, results, strict=True):
        memo(_metric_key(metric, snapshot), lambda result=result: result)


@dataclass
class ScoreJob:
    """Hold the standards' checks on one update, computed in a thread for the Overview's score cards.

    ``results`` fills per standard id as each finishes.
    """

    identity: tuple
    snapshot: Snapshot
    store: SnapshotStore
    baseline: Baseline | None
    standards: dict[str, Standard]
    results: dict[str, list[CheckResult] | str] = field(default_factory=dict)
    held: set[str] = field(default_factory=set)  # standard ids written to the memo at least once
    done: bool = False
    cancelled: bool = False  # set when another data set or baseline replaces this one
    thread: threading.Thread | None = None

    def run(self) -> None:
        """Compute each standard in turn into ``results``, then set ``done``."""
        context = AnalysisContext(self.snapshot, self.store, self.baseline)
        for key, standard in self.standards.items():
            results: list[CheckResult] | str
            try:
                results = run_standard(standard, context, stopped=lambda: self.cancelled)
            except Exception as exc:  # noqa: BLE001 - shown as an error on the Overview, not lost
                results = str(exc)
            if self.cancelled:
                break  # computed for another data set or baseline: not kept
            self.results[key] = results
        self.done = True


def _score_identity(snapshot: Snapshot, standards_: dict[str, Standard]) -> tuple:
    """Return what a score job is computed on: the data set, the update and the standards as written.

    A standard enters by its repr (its metrics, their parameters and targets), not its id alone: one
    uploaded again under the same id with another threshold is another standard, and starts another job.
    """
    standards_as_written = tuple((key, repr(standard)) for key, standard in standards_.items())
    return (*data_identity(), snapshot.source, str(snapshot.data_date), standards_as_written)


def score_job(snapshot: Snapshot, store: SnapshotStore, standards_: dict[str, Standard]) -> ScoreJob:
    """Return the job computing ``standards_`` on ``snapshot`` for the current data set, started on the first call.

    A new data set, baseline or standard (``_score_identity``) starts another. The results already in are
    written to the memo, so Schedule health reads them, and again once it has dropped them.
    """
    identity = _score_identity(snapshot, standards_)
    job: ScoreJob | None = st.session_state.get("_score_job")
    if job is None or job.identity != identity:
        if job is not None:
            job.cancelled = True  # its results are for another data set or baseline
        job = ScoreJob(identity, snapshot, store, baseline_for_checks(snapshot), dict(standards_))
        job.thread = threading.Thread(target=job.run, name="xerscope-scores", daemon=True)
        job.thread.start()
        st.session_state["_score_job"] = job
    _hold_job_results(job, snapshot)
    return job


def _hold_job_results(job: ScoreJob, snapshot: Snapshot) -> None:
    """Write to the memo each result of ``job`` it does not hold: not written yet, or dropped since.

    A dropped one is written again from the job: a finished job computes nothing more.
    """
    for key, results in list(job.results.items()):
        if isinstance(results, str):
            continue
        if key not in job.held or standard_results_held(job.standards[key], snapshot) is None:
            hold_standard_results(job.standards[key], snapshot, results)
            job.held.add(key)


def score_errors(snapshot: Snapshot, standards_: dict[str, Standard]) -> dict[str, str]:
    """Return the message of each standard that raised in the score job of the current data set, by standard id.

    Empty when no job was started for this data set and these standards. A standard in error has no result
    to hold, so the Overview reads here that it is settled and stops polling for it. Starts nothing.
    """
    job: ScoreJob | None = st.session_state.get("_score_job")
    if job is None or job.identity != _score_identity(snapshot, standards_):
        return {}
    return {key: results for key, results in job.results.items() if isinstance(results, str)}


def standard_results_held(standard: Standard, snapshot: Snapshot) -> list[CheckResult] | None:
    """Return the results :func:`standard_results` would return, if every one is already cached, else None.

    Computes nothing.
    """
    results = [memo(_metric_key(metric, snapshot), lambda: None, keep=False) for metric in standard.metrics]
    return None if any(result is None for result in results) else results
