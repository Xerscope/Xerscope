"""Figures of a monthly report: the month read week by week, gathered once.

A month compared end to end gives the right total and the wrong causes: a duration raised before a task
starts reads as slow progress once the task has started. So each week is read against the one before it and
the weeks are added up; the finish moves of the weeks add up to the month's (AACE RP 29R-03 3.4.E.16), unless
the project calendar changed: each week is counted on its own update's, the month on the last one's.
Nothing is calculated here that ``analysis/`` does not give.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

import pandas as pd

from ..analysis import Baseline
from ..analysis.against_baseline.evm import BaselineOf, evm_series_on_own_baselines, forecast_curve, pv_curve
from ..analysis.schedule.cpm import ScheduleError
from ..analysis.updates.changelog import RETROACTIVE_ACTUALS, plan_changes
from ..analysis.updates.delay_by_code import delay_by_code
from ..analysis.updates.forensics import half_step_series
from ..analysis.updates.longest_path import (
    STAYED,
    dates_missed_off_path,
    due_soon,
    next_lowest_float,
    open_path,
    path_changes,
    unknown_path_words,
)
from ..analysis.updates.progress import (
    baseline_date_and_gap,
    finish_shift_since_first,
    milestone_slips,
    milestone_trend,
    missed_commitments,
    past_late_dates,
    ppc_series,
)
from ..store import SnapshotStore, update_labels
from ..xer import Snapshot
from .figures import (
    EarlierBaselines,
    Results,
    baseline_kind,
    earlier_baselines,
    quality_table,
    renamed_tasks,
    renamed_values,
)

DAYS_AHEAD = 31  # calendar days the "Next month" section looks ahead
NEXT_TASKS = 6  # tasks listed under "Next lowest float"
CHARTED_UPDATES = 8  # updates of the finish chart at least: a month alone is three or four points
NAMELESS_CHANGES = ("Durations", "Progress", "Constraints", "Relationships")  # before / after hold no name


@dataclass(frozen=True)
class Span:
    """A month of a store: the update that opens it (``start``) and its last one (``end``), as indexes."""

    month: pd.Period
    start: int
    end: int


@dataclass(frozen=True)
class MonthFigures:
    """What the monthly sections print. ``weeks``: ``half_step_series`` with the finish shift of each week.

    A week that cannot be recalculated has its reason in ``note`` and no figure. ``by_code``: one row per code
    value, one column per week; None when no code was picked. ``changes``: ``plan_changes`` with the ``name`` of
    each (``change_names``). ``progress`` and its curves: None without a baseline.
    """

    project: str
    sources: tuple[str, str]
    month: pd.Period
    start_date: pd.Timestamp
    data_date: pd.Timestamp
    baseline: str
    baseline_kind: str
    earlier_baselines: EarlierBaselines
    finish: pd.Timestamp
    finish_shift_wd: float | None
    since_first_wd: float | None
    first_date: pd.Timestamp
    weeks: pd.DataFrame
    charted: pd.DataFrame
    code_type: str | None
    by_code: pd.DataFrame | None
    unattributed_wd: float
    milestones: pd.DataFrame
    progress: pd.DataFrame | None
    planned_curve: pd.DataFrame | None
    forecast: pd.DataFrame
    ppc: pd.DataFrame
    missed: pd.DataFrame
    late: pd.DataFrame
    path_moves: pd.DataFrame
    path: pd.DataFrame
    dates_missed: pd.DataFrame
    next_float: pd.DataFrame
    changes: pd.DataFrame
    ahead: pd.DataFrame
    quality: pd.DataFrame
    path_unknown: str = ""  # why the two longest paths are not compared

    @property
    def rewritten(self) -> pd.DataFrame:
        """The actual dates already reported, then changed or removed in the month."""
        return self.changes[self.changes["change"].isin(RETROACTIVE_ACTUALS)]

    @property
    def spi(self) -> tuple[float | None, float | None]:
        """SPI in labor units at the start and at the end of the month, None when it has none."""
        if self.progress is None:
            return None, None
        # by date: an update without a baseline has no row, and no other one stands for it
        by_date = self.progress.set_index("data_date")["spi"].reindex([self.start_date, self.data_date])
        first, last = (None if pd.isna(value) else float(value) for value in by_date)
        return first, last


def month_of(snapshot: Snapshot) -> pd.Period:
    """Return the month an update reports: a status date on the 1st closes the month before."""
    return (snapshot.data_date - pd.Timedelta(days=1)).to_period("M")


def months(store: SnapshotStore) -> list[Span]:
    """Return the months a report can be made of, oldest first.

    A month opens with the last update before it, so no day falls between two reports; the first month of the
    series opens with its own first update.
    """
    dated = [(index, month_of(snapshot)) for index, snapshot in enumerate(store) if snapshot.data_date is not None]
    spans = []
    for month in sorted({month for _index, month in dated}):
        inside = [index for index, own in dated if own == month]
        before = [index for index, own in dated if own < month]
        start = before[-1] if before else inside[0]
        if start < inside[-1]:
            spans.append(Span(month, start, inside[-1]))
    return spans


def _between(store: SnapshotStore, start: int, end: int) -> SnapshotStore:
    return SnapshotStore(list(store)[start : end + 1])


def _weeks(store: SnapshotStore) -> pd.DataFrame:
    """Return the half-step of each week with the finish P6 shows and its shift."""
    shown = store.summary.iloc[1:].reset_index(drop=True)
    return half_step_series(store).assign(finish=shown["forecast_finish"], finish_shift_wd=shown["finish_shift_wd"])


def week_heading(update_label: str) -> str:
    """Return the heading of a week's column in the table by code value."""
    return f"Week to {update_label} (wd)"


def _week_by_code(old: Snapshot, new: Snapshot, code_type: str) -> tuple[pd.Series, float]:
    """Return one week's shift per code value and what no task explains; nothing when the week cannot be read."""
    if code_type not in set(old.code_values["code_type"]):
        return pd.Series(dtype=float), 0.0
    try:
        read = delay_by_code(old, new, code_type)
    except ScheduleError:  # the week's row in ``weeks`` says why
        return pd.Series(dtype=float), 0.0
    return read.values.set_index("code_value")["alone_wd"].astype(float), abs(read.unattributed_wd)


def _by_code(month: SnapshotStore, code_type: str | None) -> tuple[pd.DataFrame | None, float]:
    """Return the shift of the finish per code value and week, and what no task explains, in working days."""
    if code_type is None:
        return None, 0.0
    columns, unattributed = {}, 0.0
    labels = update_labels([update.data_date for update in month], "%d %b %Y")
    for index in range(1, len(month)):
        old, new = month[index - 1], month[index]
        columns[week_heading(labels[index])], unexplained = _week_by_code(old, new, code_type)
        unattributed += unexplained
    table = pd.DataFrame(columns).rename_axis("code_value").sort_index().reset_index()
    return table, unattributed


def _milestones(store: SnapshotStore, month: SnapshotStore, baseline: Baseline | None) -> pd.DataFrame:
    """Return the milestones still open: their date in the baseline, at the start of the month and now."""
    old, new = month.first, month.latest
    slips = milestone_slips(milestone_trend(SnapshotStore([old, new])), store).set_index("task_code")
    is_open = ~slips["complete"].astype(bool) & ~slips["deleted"]
    rows = []
    for code, slip in slips[is_open].iterrows():
        now = slip["latest_forecast"]
        planned, gap_wd = (None, None) if baseline is None else baseline_date_and_gap(new, code, now, baseline)
        is_new = code not in old.by_code.index
        rows.append(
            {
                "task_code": code,
                "task_name": slip["task_name"],
                "bl_finish": planned,
                "month_start": None if is_new else slip["first_forecast"],
                "latest_forecast": now,
                "month_wd": None if is_new else slip["slip_wd"],
                "baseline_wd": gap_wd,
            }
        )
    columns = ["task_code", "task_name", "bl_finish", "month_start", "latest_forecast", "month_wd", "baseline_wd"]
    frame = pd.DataFrame(rows, columns=columns)
    for column in columns[2:5]:
        frame[column] = pd.to_datetime(frame[column])
    return frame.astype({"month_wd": float, "baseline_wd": float})


def _week_mark(changes: pd.DataFrame) -> str:
    """Return a short mark of everything one week changed: another file for that week gives another mark.

    16 bits of the whole week's text: too few, and of too much at once, to find a task back from it.
    """
    text = changes[["category", "task_code", "task_name", "change", "field", "before", "after"]].to_json(
        orient="values"
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:4]


def change_names(changes: pd.DataFrame) -> list[str]:
    """Return the name of each change, to tie the planner's reason to it: its week, its place in it, its kind.

    No task is named, so a saved draft names none. The name holds the mark of its week: a reason written for a
    file since replaced finds no change (``reasons_unplaced``) rather than a wrong one.
    """
    by_week = changes.groupby("data_date")
    marks = {date: _week_mark(week) for date, week in by_week}
    places, sizes = by_week.cumcount() + 1, by_week["change"].transform("size")
    rows = zip(changes["data_date"], places, sizes, changes["change"], strict=True)
    return [f"{date:%Y-%m-%d} {place}/{size} #{marks[date]} {change}" for date, place, size, change in rows]


def _named_changes(month: SnapshotStore) -> pd.DataFrame:
    """Return the month's changes with their ``name``, taken before any task is renamed."""
    changes = plan_changes(month)
    return changes.assign(name=change_names(changes))


def _is_of_month(change: str, figures: MonthFigures) -> bool:
    """Tell whether the date that opens a change's name is in the month read; True when none can be read."""
    date = pd.to_datetime(change[:10], format="%Y-%m-%d", errors="coerce")
    return pd.isna(date) or figures.start_date.normalize() < date <= figures.data_date


def reasons_unplaced(figures: MonthFigures, reasons: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """Return the reasons of this month that no change bears: their file was replaced since. None is printed.

    One dated in another month is left out: it waits for that month. One without a date to read is kept.
    """
    borne = set(figures.changes["name"])
    left = [(change, reason) for change, reason in reasons if change not in borne]
    return [written for written in left if _is_of_month(written[0], figures)]


def _progress(store: SnapshotStore, baseline_for: BaselineOf) -> pd.DataFrame:
    """Return the earned value of the updates that have a baseline, each read against its own."""
    return evm_series_on_own_baselines(store, baseline_for).dropna(subset=["bac_hr"]).reset_index(drop=True)


def _with_spi(updates: list[Snapshot], progress: pd.DataFrame | None) -> list[Snapshot]:
    """Return the ``updates`` whose SPI the month prints: those with a value in ``progress``."""
    if progress is None:
        return []
    printed = set(progress.dropna(subset=["spi"])["data_date"])
    return [update for update in updates if update.data_date in printed]


def gather_month(
    store: SnapshotStore, results: Results, baseline_for: BaselineOf, code_type: str | None, span: Span
) -> MonthFigures:
    """Return the figures of one month of ``store``.

    ``results``: the checks of its last and of its opening update, as ``figures.gather`` takes them, as
    ``baseline_for``, the baseline of each update.
    """
    until_end, month = _between(store, 0, span.end), _between(store, span.start, span.end)
    old, new = month.first, month.latest
    baseline = baseline_for(new)
    progress = None if baseline is None else _progress(until_end, baseline_for)
    charted = _weeks(_between(store, min(span.start, max(0, span.end + 1 - CHARTED_UPDATES)), span.end))
    by_code, unattributed_wd = _by_code(month, code_type)
    moves = path_changes(old, new)
    return MonthFigures(
        project=new.project_code,
        sources=(old.source, new.source),
        month=span.month,
        start_date=old.data_date,
        data_date=new.data_date,
        baseline="" if baseline is None else baseline.label,
        baseline_kind=baseline_kind(baseline),
        earlier_baselines=earlier_baselines(_with_spi(list(month)[:-1], progress), baseline_for),
        finish=new.finish_date,
        finish_shift_wd=finish_shift_since_first(month),
        since_first_wd=finish_shift_since_first(until_end),
        first_date=store.first.data_date,
        weeks=charted.tail(len(month) - 1).reset_index(drop=True),
        charted=charted,
        code_type=code_type,
        by_code=by_code,
        unattributed_wd=unattributed_wd,
        milestones=_milestones(until_end, month, baseline),
        progress=progress,
        planned_curve=None if baseline is None else pv_curve(baseline, new),
        forecast=forecast_curve(new),
        ppc=ppc_series(until_end).tail(len(month) - 1).reset_index(drop=True),
        missed=missed_commitments(month),
        late=past_late_dates(old, new),
        path_moves=moves[moves["change"] != STAYED],
        path_unknown=unknown_path_words(old, new),
        path=open_path(new),
        dates_missed=dates_missed_off_path(new),
        next_float=next_lowest_float(new, NEXT_TASKS),
        changes=_named_changes(month),
        ahead=due_soon(new, DAYS_AHEAD),
        quality=quality_table(results),
    )


def _changes_renamed(changes: pd.DataFrame, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> pd.DataFrame:
    """Return the changes with their tasks renamed, and no field or value that can name something."""
    named = ~changes["category"].isin(NAMELESS_CHANGES)
    hidden = {
        column: changes[column].mask(named & (changes[column] != ""), "[hidden]") for column in ("before", "after")
    }
    return renamed_tasks(changes, rename).assign(**hidden, field="")


def month_without_names(figures: MonthFigures, rename: Callable[[pd.DataFrame], pd.DataFrame]) -> MonthFigures:
    """Return the same figures with nothing that names the project, a file, a task or a code value.

    ``rename``: as ``figures.without_names`` takes it.
    """
    tables = ("milestones", "missed", "late", "path_moves", "path", "dates_missed", "next_float", "ahead")
    by_code = figures.by_code
    if by_code is not None:
        by_code = renamed_values(by_code, rename)
    has_note = figures.weeks["note"] != ""
    return replace(
        figures,
        **{name: renamed_tasks(getattr(figures, name), rename) for name in tables},
        project="",
        sources=("", ""),
        baseline="",
        weeks=figures.weeks.assign(note=figures.weeks["note"].mask(has_note, "not read")),
        code_type=None if figures.code_type is None else "task code",
        by_code=by_code,
        changes=_changes_renamed(figures.changes, rename),
    )
