"""Figures of a report: the analyses of one update against the one before it, gathered once.

Nothing is calculated here that a page does not already show; ``gather`` only calls the analyses.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

import pandas as pd

from ..analysis import AnalysisContext, Baseline, builtin_standards, run_standard, standard_score
from ..analysis.changelog import RETROACTIVE_ACTUALS, category_totals, changelog
from ..analysis.changelog import summary as change_summary
from ..analysis.checks import CheckResult
from ..analysis.cpm import ScheduleError
from ..analysis.delay_by_code import DelayByCode, delay_by_code
from ..analysis.evm import evm_series
from ..analysis.forensics import HalfStep, half_step, longest_path_float_d
from ..analysis.longest_path import STAYED, change_counts, due_soon, path_changes
from ..analysis.progress import (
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


@dataclass(frozen=True)
class Figures:
    """What the sections print.

    ``read`` and ``by_code`` are None when the period cannot be recalculated, or is not read by code;
    ``unread`` then says why. ``spi`` / ``spi_before``: None without a baseline.
    """

    project: str
    sources: tuple[str, str]
    data_date: pd.Timestamp
    previous_date: pd.Timestamp
    first_date: pd.Timestamp
    baseline: str
    updates: pd.DataFrame  # SnapshotStore.summary
    since_first_wd: float | None
    path_float_d: float | None
    path_counts: dict[str, int]
    path_moves: pd.DataFrame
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


def _ratio(value: float | None) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


def _spi(store: SnapshotStore, baseline: Baseline | None) -> tuple[float | None, float | None]:
    """SPI of the last two updates, in labor units."""
    if baseline is None:
        return None, None
    before, now = evm_series(store, baseline)["spi"].tolist()[-2:]
    return _ratio(now), _ratio(before)


def _named(result_id: str, names: dict[str, str]) -> str:
    return f"{result_id} {names[result_id]}" if result_id in names else result_id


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
                "newly_failing": "; ".join(_named(i, names) for i in score.failed_ids if i not in earlier.failed_ids),
                "fixed": "; ".join(_named(i, names) for i in earlier.failed_ids if i not in score.failed_ids),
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


def gather(store: SnapshotStore, results: Results, baseline: Baseline | None, code_type: str | None) -> Figures:
    """Return the figures of the last update of ``store`` against the one before it.

    ``results``: the checks of both updates (``check_results``). ``baseline``: the one the earned value reads.
    ``code_type``: the task code the slip is read by, None for none.
    """
    old, new = store[-2], store[-1]
    recalculated = _recalculated(old, new, code_type)
    log = changelog(old, new)
    moves = path_changes(old, new)
    commitments = committed(old, new)
    milestones = milestone_slips(milestone_trend(store), store)
    spi, spi_before = _spi(store, baseline)
    return Figures(
        project=new.project_code,
        sources=(old.source, new.source),
        data_date=new.data_date,
        previous_date=old.data_date,
        first_date=store.first.data_date,
        baseline="" if baseline is None else baseline.label,
        updates=store.summary,
        since_first_wd=finish_shift_since_first(store),
        path_counts=change_counts(moves),
        path_moves=moves[moves["change"] != STAYED],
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


def _by_code_renamed(by_code: DelayByCode, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> DelayByCode:
    """Return the reading by code with its tasks renamed and its values numbered in the order of the table."""
    numbered = {value: f"Value {number}" for number, value in enumerate(by_code.values["code_value"], 1)}
    tasks = renamed_tasks(by_code.tasks, rename)
    return replace(
        by_code,
        values=by_code.values.assign(code_value=by_code.values["code_value"].map(numbered)),
        tasks=tasks.assign(code_value=tasks["code_value"].map(numbered)),
    )


def without_names(figures: Figures, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> Figures:
    """Return the same figures with nothing that names the project, a file, a task or a code value.

    ``rename`` gives a table of Task IDs and names its new ones (``Anonymizer.frame``).
    """
    tables = ("path_moves", "missed", "ahead", "milestones", "rewritten")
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
