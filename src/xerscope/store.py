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


def _sort_key(s: Snapshot):
    return (s.data_date if s.data_date is not None else pd.Timestamp.max, s.source)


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
    codes = {s.project_code for s in snapshots}
    if len(codes) < 2:
        return []
    message = f"project code differs across snapshots (renamed or other project): {sorted(codes)}"
    return [LoadWarning(STRUCTURE, message)]


class SnapshotStore:
    def __init__(self, snapshots: Iterable[Snapshot]):
        snaps = sorted(snapshots, key=_sort_key)
        if not snaps:
            raise ValueError("no snapshot")
        # One update per data date: the weekly series, the earned-value and health histories
        # are keyed on it. Files sharing a data date are usually versions of one draft or an
        # update and its baseline copy; which one is the update is the user's call, not the
        # file name's.
        by_date: dict[pd.Timestamp, list[str]] = {}
        for s in snaps:
            if s.data_date is not None:
                by_date.setdefault(s.data_date, []).append(s.source)
        duplicates = {date: sources for date, sources in by_date.items() if len(sources) > 1}
        if duplicates:
            raise DuplicateDataDate(
                "several files per status date, keep one per date: "
                + "; ".join(f"{date:{DATE_FMT}}: {', '.join(sources)}" for date, sources in duplicates.items())
            )
        self._snaps: list[Snapshot] = snaps
        # each file's lines, then those on the series itself (no file)
        self.load_warnings: list[LoadWarning] = [warning for s in snaps for warning in s.load_warnings]
        by_day: dict[pd.Timestamp, list[str]] = {}
        for date, sources in by_date.items():
            by_day.setdefault(date.normalize(), []).extend(sources)
        for day, sources in by_day.items():
            if len(sources) > 1:  # kept, in time order: two statuses of one day are two updates
                self.load_warnings.append(
                    LoadWarning(DATES, f"several updates on {day:{DATE_FMT}} at other hours: {', '.join(sources)}")
                )
        self.load_warnings += project_code_warnings(self._snaps)
        # what the files said, one entry per distinct message with the files it comes from
        self.messages: list[Message] = grouped_messages(self.load_warnings)

    @property
    def warnings(self) -> list[str]:
        """Every file's lines and the series' own, as they read: "file: message (N rows)"."""
        return [str(warning) for warning in self.load_warnings]

    # --- construction ----------------------------------------------------------
    @classmethod
    def from_paths(cls, paths: Iterable[str | Path], project_code: str | None = None) -> SnapshotStore:
        return cls(load_snapshot(p, project_code) for p in paths)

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
        return len(self._snaps)

    def __iter__(self) -> Iterator[Snapshot]:
        return iter(self._snaps)

    def __getitem__(self, i: int) -> Snapshot:
        return self._snaps[i]

    @property
    def first(self) -> Snapshot:
        return self._snaps[0]

    @property
    def latest(self) -> Snapshot:
        return self._snaps[-1]

    @property
    def labels(self) -> list[str]:
        return [s.label for s in self._snaps]

    def index_of(self, snap: Snapshot) -> int:
        return next(i for i, s in enumerate(self._snaps) if s is snap)

    def by_label(self, label: str) -> Snapshot:
        return self._snaps[self.labels.index(label)]

    def previous(self, snap: Snapshot) -> Snapshot | None:
        i = self.index_of(snap)
        return self._snaps[i - 1] if i > 0 else None

    def selection(self) -> pd.DataFrame:
        """One row per file in the series: the project taken from it and why."""
        return pd.DataFrame(
            [
                {
                    "file": s.source,
                    "project": s.project_code,
                    "selected_by": s.selected_by,
                    "projects_in_file": projects_text(s),
                    "data_date": s.data_date,
                    "data_date_from": s.data_date_source,
                    "baseline": s.file_baseline.text,
                    "activities": len(s.activities),
                }
                for s in sorted(self._snaps, key=lambda snap: snap.source)
            ],
            columns=[
                "file",
                "project",
                "selected_by",
                "projects_in_file",
                "data_date",
                "data_date_from",
                "baseline",
                "activities",
            ],
        )

    # --- tidy frames -------------------------------------------------------------
    def _stack(self, attribute: str, columns: list[str]) -> pd.DataFrame:
        frames = []
        for index, snapshot in enumerate(self._snaps):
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
        rows = []
        for i, s in enumerate(self._snaps):
            a = s.activities
            n = len(a)
            rows.append(
                {
                    "snapshot_idx": i,
                    "data_date": s.data_date,
                    "source": s.source,
                    "project": s.project_code,
                    "forecast_finish": s.finish_date,
                    "activities": n,
                    "complete": int(a["is_complete"].sum()),
                    "in_progress": int((a["is_started"] & ~a["is_complete"]).sum()),
                    "not_started": int((~a["is_started"]).sum()),
                    "critical": int(a["is_critical"].sum()),
                    "relationships": len(s.relationships),
                    "pct_complete_count": round(100 * a["is_complete"].mean(), 1) if n else 0.0,
                }
            )
        df = pd.DataFrame(rows)
        # working days on the newer update's project calendar, like every other "wd" figure; a finish
        # that goes later reads negative (days lost), and 0.0 - x keeps an unmoved finish at 0.0
        shifts: list[float | None] = [None]
        for prev, cur in zip(self._snaps, self._snaps[1:], strict=False):
            a, b = prev.finish_date, cur.finish_date
            shifts.append(None if a is None or b is None else 0.0 - cur.project_working_days(a, b))
        df["finish_shift_wd"] = pd.Series(shifts, dtype=float)
        return df
