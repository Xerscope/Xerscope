"""A time-ordered series of weekly snapshots of the same project.

Everything the trend analysis needs is exposed as long-format ("tidy") frames keyed by
(snapshot_idx, task_code). Long format is what pandas, Plotly and Power BI all consume
directly, and it makes "compare week N with week N-1" a groupby + diff.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise
from pathlib import Path

import pandas as pd

from .config import DATE_FMT
from .xer import Snapshot, load_snapshot, xer_files
from .xer.load_warnings import CATEGORIES, DATES, STRUCTURE, LoadWarning
from .xer.model import ASSIGNMENT_COLS_MODEL, LABOR_COLS, REL_COLS_MODEL, projects_text

# The columns of fact_activity, in the order Power BI users know them: a subset of the model's
# TASK_COLS + LABOR_COLS (tests/test_store.py checks it). Left out on purpose, the internal keys
# and the raw P6 values that a derived column replaces: task_id, wbs_id,
# is_wbs_summary, status_code, ev_user_pct, cstr_date, cstr_type2, cstr_date2, total_float_hr_cnt,
# free_float_hr_cnt, target_drtn_hr_cnt, remain_drtn_hr_cnt, restart_date, reend_date, constraint,
# has_resource, has_expense, has_hours_or_cost, has_external_pred, has_external_succ, has_external_driving_pred,
# has_external_driving_succ.
HISTORY_COLS = [
    "task_code",
    "task_name",
    "wbs_code",
    "wbs_l1",
    "wbs_sort",
    "task_type",
    "type",
    "status",
    "clndr_id",
    "start",
    "finish",
    "early_start_date",
    "early_end_date",
    "late_start_date",
    "late_end_date",
    "act_start_date",
    "act_end_date",
    "target_start_date",
    "target_end_date",
    "total_float_d",
    "free_float_d",
    "remaining_d",
    "original_d",
    "hours_per_day",  # of the activity's calendar: the _d columns x hours_per_day = P6's hours
    "pct_complete",
    "complete_pct_type",
    "is_complete",
    "is_started",
    "is_milestone",
    "is_start_milestone",
    "is_loe",
    "is_critical",
    "on_longest_path",
    "cstr_type",
    "has_hard_constraint",
    *LABOR_COLS,
    "ev_compute_type",
]
REL_COLS = REL_COLS_MODEL
# every assignment column of the model but the internal keys
ASSIGNMENT_COLS = [column for column in ASSIGNMENT_COLS_MODEL if column not in {"task_id", "role_id"}]


def _by_data_date(snapshot: Snapshot) -> tuple[pd.Timestamp, str]:
    """Return what orders the updates: the data date, one without it last, then the file name."""
    return (snapshot.data_date if snapshot.data_date is not None else pd.Timestamp.max, snapshot.source)


@dataclass(frozen=True)
class Message:
    """One message of the series: what one or several files said in the same words.

    ``files``: the files that said it, in the order of the series ("" for a message on the series
    itself); ``rows``: the rows it counts, summed over the files, None when it counts none;
    ``details``: each file's own line, with its own row count.
    """

    category: str
    message: str
    files: tuple[str, ...]
    rows: int | None
    details: tuple[LoadWarning, ...]


def grouped_messages(warnings: Iterable[LoadWarning]) -> list[Message]:
    """Return one ``Message`` per distinct (category, message) of ``warnings``.

    Ordered by category (``CATEGORIES``), then by first appearance.
    """
    groups: dict[tuple[str, str], list[LoadWarning]] = {}
    for warning in warnings:
        groups.setdefault((warning.category, warning.message), []).append(warning)
    messages = [_message(category, message, lines) for (category, message), lines in groups.items()]
    return sorted(messages, key=lambda message: CATEGORIES.index(message.category))


def _message(category: str, message: str, lines: list[LoadWarning]) -> Message:
    counts = [line.rows for line in lines if line.rows is not None]
    files = tuple(dict.fromkeys(line.file for line in lines))
    return Message(category, message, files, sum(counts) if counts else None, tuple(lines))


def update_labels(data_dates: Iterable[pd.Timestamp], day_format: str = DATE_FMT) -> list[str]:
    """Return the text that names the update of each data date.

    It is the day, with the hour on a day that holds several of the dates given (ADR-0006: two statuses of one
    day are two updates); a missing date is a dash.
    """
    data_dates = list(data_dates)
    dated = {date for date in data_dates if pd.notna(date)}
    updates_per_day = Counter(date.normalize() for date in dated)
    labels = []
    for date in data_dates:
        if pd.isna(date):
            labels.append("–")
        elif updates_per_day[date.normalize()] > 1:
            labels.append(f"{date:{day_format}} {date:%H:%M}")
        else:
            labels.append(f"{date:{day_format}}")
    return labels


class DuplicateDataDate(ValueError):
    """Several files share a data date: the series holds one update per data date."""


def project_code_warnings(snapshots: Iterable[Snapshot]) -> list[LoadWarning]:
    """Return the line that says ``snapshots`` bear more than one project code; none when they bear one."""
    codes = {snapshot.project_code for snapshot in snapshots}
    if len(codes) < 2:
        return []
    message = f"project code differs across snapshots (renamed or other project): {sorted(codes)}"
    return [LoadWarning(STRUCTURE, message)]


def _sources_by_date(snapshots: Iterable[Snapshot]) -> dict[pd.Timestamp, list[str]]:
    """Return the files of each data date, hours included; those without one are left out."""
    by_date: dict[pd.Timestamp, list[str]] = {}
    for snapshot in snapshots:
        if snapshot.data_date is not None:
            by_date.setdefault(snapshot.data_date, []).append(snapshot.source)
    return by_date


def _refuse_a_shared_date(by_date: dict[pd.Timestamp, list[str]]) -> None:
    """Raise ``DuplicateDataDate`` when several files share a data date.

    The weekly series, the earned value and health histories are keyed on it. Such files are usually versions of
    one draft, or an update and its baseline copy: which one is the update is the user's call, not the file name's.
    """
    duplicates = {date: sources for date, sources in by_date.items() if len(sources) > 1}
    if duplicates:
        listed = "; ".join(f"{date:{DATE_FMT}}: {', '.join(sources)}" for date, sources in duplicates.items())
        raise DuplicateDataDate(f"several files per status date, keep one per date: {listed}")


def _same_day_warnings(by_date: dict[pd.Timestamp, list[str]]) -> list[LoadWarning]:
    """Return one line per day that holds several updates: kept in time order, two statuses of a day are two updates."""
    by_day: dict[pd.Timestamp, list[str]] = {}
    for date, sources in by_date.items():
        by_day.setdefault(date.normalize(), []).extend(sources)
    return [
        LoadWarning(DATES, f"several updates on {day:{DATE_FMT}} at other hours: {', '.join(sources)}")
        for day, sources in by_day.items()
        if len(sources) > 1
    ]


def _summary_row(index: int, snapshot: Snapshot) -> dict:
    """Return the row of one update in ``SnapshotStore.summary``, its finish shift left out."""
    activities = snapshot.activities
    is_started, is_complete = activities["is_started"], activities["is_complete"]
    return {
        "snapshot_idx": index,
        "data_date": snapshot.data_date,
        "source": snapshot.source,
        "project": snapshot.project_code,
        "forecast_finish": snapshot.finish_date,
        "activities": len(activities),
        "complete": int(is_complete.sum()),
        "in_progress": int((is_started & ~is_complete).sum()),
        "not_started": int((~is_started).sum()),
        "critical": int(activities["is_critical"].sum()),
        "relationships": len(snapshot.relationships),
        "pct_complete_count": round(100 * is_complete.mean(), 1) if len(activities) else 0.0,
    }


def _finish_shift_wd(previous: Snapshot, current: Snapshot) -> float | None:
    """Return the working days the finish moved on ``current``'s project calendar, negative when it goes later.

    None when either update has no finish.
    """
    if previous.finish_date is None or current.finish_date is None:
        return None
    # 0.0 - x, not -x: an unmoved finish reads 0.0, not -0.0
    return 0.0 - current.project_working_days(previous.finish_date, current.finish_date)


class SnapshotStore:
    def __init__(self, snapshots: Iterable[Snapshot]):
        self._snapshots: list[Snapshot] = sorted(snapshots, key=_by_data_date)
        if not self._snapshots:
            raise ValueError("no snapshot")
        by_date = _sources_by_date(self._snapshots)
        _refuse_a_shared_date(by_date)
        # each file's lines, then those on the series itself (no file)
        self.load_warnings: list[LoadWarning] = [
            warning for snapshot in self._snapshots for warning in snapshot.load_warnings
        ]
        self.load_warnings += _same_day_warnings(by_date) + project_code_warnings(self._snapshots)
        # what the files said, one entry per distinct message with the files it comes from
        self.messages: list[Message] = grouped_messages(self.load_warnings)

    @property
    def warnings(self) -> list[str]:
        """Every file's lines and the series' own, as they read: "file: message (N rows)"."""
        return [str(warning) for warning in self.load_warnings]

    # --- construction ----------------------------------------------------------
    @classmethod
    def from_paths(cls, paths: Iterable[str | Path], project_code: str | None = None) -> SnapshotStore:
        return cls(load_snapshot(path, project_code) for path in paths)

    @classmethod
    def from_folder(
        cls, folder: str | Path, pattern: str | None = None, project_code: str | None = None
    ) -> SnapshotStore:
        paths = xer_files(folder) if pattern is None else sorted(Path(folder).glob(pattern))
        if not paths:
            raise FileNotFoundError(f"no {pattern or '.xer'} files in {folder}")
        return cls.from_paths(paths, project_code)

    # --- access ----------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._snapshots)

    def __iter__(self) -> Iterator[Snapshot]:
        return iter(self._snapshots)

    def __getitem__(self, index: int) -> Snapshot:
        return self._snapshots[index]

    @property
    def first(self) -> Snapshot:
        return self._snapshots[0]

    @property
    def latest(self) -> Snapshot:
        return self._snapshots[-1]

    @property
    def labels(self) -> list[str]:
        return [snapshot.label for snapshot in self._snapshots]

    def index_of(self, snapshot: Snapshot) -> int:
        return next(index for index, held in enumerate(self._snapshots) if held is snapshot)

    def by_label(self, label: str) -> Snapshot:
        return self._snapshots[self.labels.index(label)]

    def previous(self, snapshot: Snapshot) -> Snapshot | None:
        index = self.index_of(snapshot)
        return self._snapshots[index - 1] if index > 0 else None

    def selection(self) -> pd.DataFrame:
        """One row per file in the series: the project taken from it and why."""
        return pd.DataFrame(
            [
                {
                    "file": snapshot.source,
                    "project": snapshot.project_code,
                    "selected_by": snapshot.selected_by,
                    "projects_in_file": projects_text(snapshot),
                    "data_date": snapshot.data_date,
                    "data_date_from": snapshot.data_date_source,
                    "baseline": snapshot.file_baseline.text,
                    "activities": len(snapshot.activities),
                }
                for snapshot in sorted(self._snapshots, key=lambda snapshot: snapshot.source)
            ]
        )

    # --- tidy frames -------------------------------------------------------------
    def _stack(self, attribute: str, columns: list[str]) -> pd.DataFrame:
        frames = []
        for index, snapshot in enumerate(self._snapshots):
            frame = getattr(snapshot, attribute)[columns].copy()
            frame.insert(0, "snapshot_idx", index)
            frame.insert(1, "data_date", snapshot.data_date)
            frames.append(frame)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=columns)

    @cached_property
    def history(self) -> pd.DataFrame:
        """One row per (snapshot, activity), WBS summary rows excluded."""
        return self._stack("activities", HISTORY_COLS)

    @cached_property
    def relationship_history(self) -> pd.DataFrame:
        return self._stack("relationships", REL_COLS)

    @cached_property
    def assignment_history(self) -> pd.DataFrame:
        """One row per (snapshot, resource assignment): units budgeted, actual, remaining."""
        return self._stack("assignments", ASSIGNMENT_COLS)

    @cached_property
    def summary(self) -> pd.DataFrame:
        """One row per update: its counts, its forecast finish and the working days it moved since the one before."""
        table = pd.DataFrame([_summary_row(index, snapshot) for index, snapshot in enumerate(self._snapshots)])
        moves = [_finish_shift_wd(previous, current) for previous, current in pairwise(self._snapshots)]
        table["finish_shift_wd"] = pd.Series([None, *moves], dtype=float)
        return table
