"""Figures of a report: the analyses of one update against the one before it, gathered once.

Nothing is calculated here that a page does not already show; ``gather`` only calls the analyses.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace

import pandas as pd

from ..analysis import AnalysisContext, Baseline, builtin_standards, run_standard, standard_score
from ..analysis.against_baseline.evm import BaselineOf, evm_series_on_own_baselines
from ..analysis.quality.checks import CheckResult
from ..analysis.schedule.baseline import (
    KIND_CHOSEN,
    KIND_FALLBACK,
    KIND_NONE,
    KIND_PLANNED,
    KIND_PROBABLE,
    KIND_TEXT,
)
from ..analysis.schedule.cpm import ScheduleError
from ..analysis.updates.changelog import RETROACTIVE_ACTUALS, category_totals, changelog
from ..analysis.updates.changelog import summary as change_summary
from ..analysis.updates.delay_by_code import DelayByCode, delay_by_code
from ..analysis.updates.forensics import HalfStep, half_step, longest_path_float_d
from ..analysis.updates.longest_path import (
    STAYED,
    change_counts,
    dates_missed_off_path,
    due_soon,
    path_changes,
    unknown_path_words,
)
from ..analysis.updates.progress import (
    committed,
    finish_shift_since_first,
    milestone_slips,
    milestone_trend,
    ppc_series,
)
from ..store import SnapshotStore
from ..xer import Snapshot

DAYS_AHEAD = 14  # calendar days the "Next two weeks" section looks ahead
IDENTITY = ["task_code", "task_name"]  # the columns of a report table that name a task

Results = Mapping[str, tuple[list[CheckResult], list[CheckResult]]]  # standard -> its checks now, and before
DOUBTFUL_KINDS = (KIND_PROBABLE, KIND_CHOSEN, KIND_FALLBACK)  # not the baseline the update names
# words of earlier baselines -> the status dates of the updates measured against them
EarlierBaselines = tuple[tuple[str, tuple[pd.Timestamp, ...]], ...]


@dataclass(frozen=True)
class Figures:
    """What the sections print.

    ``read`` and ``by_code`` are None when the period cannot be recalculated, or is not read by code;
    ``unread`` then says why. ``spi`` / ``spi_before``: None without a baseline
    or without labor units planned to date. ``baseline``: the label of the
    latest update's, which names files and projects; ``baseline_kind``: how it relates to the update, in words
    that name nothing; ``earlier_baselines``: the same for the SPI before, when its baseline is doubtful.
    """

    project: str
    sources: tuple[str, str]
    data_date: pd.Timestamp
    previous_date: pd.Timestamp
    first_date: pd.Timestamp
    baseline: str
    baseline_kind: str
    earlier_baselines: EarlierBaselines
    updates: pd.DataFrame  # SnapshotStore.summary
    since_first_wd: float | None
    path_float_d: float | None
    path_counts: dict[str, int]
    path_moves: pd.DataFrame
    dates_missed: pd.DataFrame  # imposed dates missed off the longest path
    ppc: pd.DataFrame
    missed: pd.DataFrame
    ahead: pd.DataFrame
    milestones: pd.DataFrame
    quality: pd.DataFrame
    change_totals: pd.DataFrame
    rewritten: pd.DataFrame  # actual dates already reported, then edited or removed
    spi: float | None
    spi_before: float | None
    read: HalfStep | None
    code_type: str | None
    by_code: DelayByCode | None
    unread: str = ""
    path_unknown: str = ""  # why the two longest paths are not compared


def _ratio(value: float | None) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


def _spi(store: SnapshotStore, baseline_for: BaselineOf) -> tuple[float | None, float | None]:
    """SPI of the last update and of the one before, in labor units, each against its own baseline."""
    last_two = evm_series_on_own_baselines(SnapshotStore([store[-2], store[-1]]), baseline_for)
    if "spi" not in last_two:
        return None, None
    before, now = last_two["spi"].tolist()
    return _ratio(now), _ratio(before)


def baseline_kind(baseline: Baseline | None) -> str:
    """Return how ``baseline`` relates to its update, in the app's words; "" for one built outside the app.

    The planned dates of an update are said whatever chose them: a late start does not show in them.
    """
    if baseline is None:
        return KIND_TEXT[KIND_NONE]
    words = [KIND_TEXT.get(baseline.kind, "")]
    if baseline.is_planned and baseline.kind != KIND_PLANNED:
        words.append(KIND_TEXT[KIND_PLANNED])
    return ", ".join(filter(None, words))


def is_doubtful(baseline: Baseline | None) -> bool:
    """Tell whether ``baseline`` is not the one its update names, or is only its planned dates."""
    return baseline is not None and (baseline.kind in DOUBTFUL_KINDS or baseline.is_planned)


def earlier_baselines(updates: Iterable[Snapshot], baseline_for: BaselineOf) -> EarlierBaselines:
    """Return the ``updates`` measured against a doubtful baseline or their planned dates, by its words."""
    dates: dict[str, list[pd.Timestamp]] = {}
    for update in updates:
        baseline = baseline_for(update)
        if is_doubtful(baseline):
            dates.setdefault(baseline_kind(baseline), []).append(update.data_date)
    return tuple((words, tuple(found)) for words, found in dates.items())


def _named(result_id: str, names: dict[str, str]) -> str:
    return f"{result_id} {names[result_id]}" if result_id in names else result_id


def _began_to_fail(results: list[CheckResult], others: list[CheckResult]) -> list[str]:
    """Return the criteria failing in ``results`` and not in ``others``, the same checks on another update.

    A check ``others`` did not evaluate (no baseline that week) is left out: nothing says it changed.
    """
    evaluated = {result.metric.id for result in others if result.status in ("pass", "fail")}
    comparable = [result for result in results if result.metric.id in evaluated]
    failed_there = standard_score(others).failed_ids
    return [label for label in standard_score(comparable).failed_ids if label not in failed_there]


def quality_table(results: Results) -> pd.DataFrame:
    """One row per standard: criteria passed now and before, those that began to fail and those fixed."""
    rows = []
    for standard, (now, before) in results.items():
        score, earlier = standard_score(now), standard_score(before)
        names = {result.metric.id: result.metric.name for result in now}
        rows.append(
            {
                "standard": standard,
                "passed_now": f"{score.passed} / {score.evaluated}",
                "passed_before": f"{earlier.passed} / {earlier.evaluated}",
                "newly_failing": "; ".join(_named(label, names) for label in _began_to_fail(now, before)),
                "fixed": "; ".join(_named(label, names) for label in _began_to_fail(before, now)),
            }
        )
    return pd.DataFrame(rows, columns=["standard", "passed_now", "passed_before", "newly_failing", "fixed"])


def check_results(store: SnapshotStore, baseline: Baseline | None, start: int = -2, end: int = -1) -> Results:
    """Return the built-in standards on updates ``end`` and ``start`` (the last two), against one baseline.

    ``store`` is the whole series: some checks read the update before.
    """
    now, before = (AnalysisContext(store[index], store, baseline=baseline) for index in (end, start))
    return {
        standard.name: (run_standard(standard, now), run_standard(standard, before))
        for standard in builtin_standards().values()
    }


def _recalculated(old: Snapshot, new: Snapshot, code_type: str | None) -> dict:
    """Return the fields of ``Figures`` read on recalculated schedules, or None and the reason in ``unread``."""
    fields: dict = dict(read=None, path_float_d=None, by_code=None, unread="")
    try:
        fields.update(read=half_step(old, new), path_float_d=longest_path_float_d(new))
        if code_type is not None and code_type in set(old.code_values["code_type"]):
            fields.update(by_code=delay_by_code(old, new, code_type))
    except ScheduleError as error:
        fields.update(unread=str(error))
    return fields


def gather(store: SnapshotStore, results: Results, baseline_for: BaselineOf, code_type: str | None) -> Figures:
    """Return the figures of the last update of ``store`` against the one before it.

    ``results``: the checks of both updates (``check_results``). ``baseline_for``: the baseline of each update.
    ``code_type``: the task code the slip is read by, None for none.
    """
    old, new = store[-2], store[-1]
    recalculated = _recalculated(old, new, code_type)
    log = changelog(old, new)
    moves = path_changes(old, new)
    commitments = committed(old, new)
    milestones = milestone_slips(milestone_trend(store), store)
    spi, spi_before = _spi(store, baseline_for)
    baseline = baseline_for(new)
    return Figures(
        project=new.project_code,
        sources=(old.source, new.source),
        data_date=new.data_date,
        previous_date=old.data_date,
        first_date=store.first.data_date,
        baseline="" if baseline is None else baseline.label,
        baseline_kind=baseline_kind(baseline),
        earlier_baselines=() if None in (spi, spi_before) else earlier_baselines([old], baseline_for),
        updates=store.summary,
        since_first_wd=finish_shift_since_first(store),
        path_counts=change_counts(moves),
        path_moves=moves[moves["change"] != STAYED],
        path_unknown=unknown_path_words(old, new),
        dates_missed=dates_missed_off_path(new),
        ppc=ppc_series(store),
        missed=commitments[commitments["in_update"].astype(bool) & ~commitments["kept"].astype(bool)],
        ahead=due_soon(new, DAYS_AHEAD),
        milestones=milestones[~milestones["complete"].astype(bool) & ~milestones["deleted"]].rename(
            columns={"slip_wd": "since_first_wd"}
        ),
        quality=quality_table(results),
        change_totals=category_totals(change_summary(log)),
        rewritten=log[log["change"].isin(RETROACTIVE_ACTUALS)],
        spi=spi,
        spi_before=spi_before,
        code_type=code_type,
        **recalculated,
    )


def renamed_tasks(frame: pd.DataFrame, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> pd.DataFrame:
    """``frame`` with its Task IDs and names replaced; its other columns are xerscope's own words, dates and counts."""
    renamed = rename(frame[IDENTITY])
    return frame.assign(**{column: renamed[column] for column in IDENTITY})


def renamed_values(frame: pd.DataFrame, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> pd.DataFrame:
    """``frame`` with the values of its ``code_value`` column replaced."""
    return frame.assign(code_value=rename(frame[["code_value"]])["code_value"])


def _by_code_renamed(by_code: DelayByCode, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> DelayByCode:
    """Return the reading by code with its tasks renamed and its values coded, as in every download."""
    tasks = renamed_tasks(by_code.tasks, rename)
    return replace(
        by_code,
        values=renamed_values(by_code.values, rename),
        tasks=renamed_values(tasks, rename),
    )


def without_names(figures: Figures, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> Figures:
    """Return the same figures with nothing that names the project, a file, a task or a code value.

    ``rename`` gives a table of Task IDs and names its new ones (``Anonymizer.frame``).
    """
    tables = ("path_moves", "dates_missed", "missed", "ahead", "milestones", "rewritten")
    renamed = {name: renamed_tasks(getattr(figures, name), rename) for name in tables}
    return replace(
        figures,
        **renamed,
        project="",
        sources=("", ""),
        baseline="",
        updates=figures.updates.assign(source="", project=""),
        by_code=None if figures.by_code is None else _by_code_renamed(figures.by_code, rename),
        code_type=None if figures.code_type is None else "task code",
        unread="this update cannot be recalculated" if figures.unread else "",
    )
