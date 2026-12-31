"""The Snapshot every page reads: one project of one file, typed, with the columns it must carry."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from operator import attrgetter

import numpy as np
import pandas as pd

from ...config import DATE_FMT
from ..calendar import TimeAxis, WorkCalendar, hours_to_days
from ..load_warnings import LoadWarning
from ..parser import XerError
from .content.activity_codes import CODE_VALUE_COLUMNS, TASK_CODE_COLUMNS
from .content.amounts import LABOR_COLS
from .content.relationships import REL_COLS_MODEL
from .content.resources import ASSIGNMENT_COLS_MODEL
from .content.user_fields import UDF_FIELD_COLUMNS
from .projects.baselines import FileBaseline, file_baseline
from .projects.listing import FILE_PROJECT_COLUMNS, project_counts_text

# Snapshot column contract: the minimum every frame carries (the code reads these by name).
# The frames may hold more (raw XER columns); build_snapshot fails fast if one goes missing.
TASK_COLS = [
    # identity
    "task_id",
    "task_code",
    "task_name",
    "task_type",
    "wbs_id",
    "wbs_code",
    "wbs_l1",
    "wbs_sort",
    "clndr_id",
    "hours_per_day",
    "is_wbs_summary",
    # P6 stored values
    "status_code",
    "complete_pct_type",
    "ev_compute_type",
    "ev_user_pct",
    "cstr_type",
    "cstr_date",
    "cstr_type2",
    "cstr_date2",
    "total_float_hr_cnt",
    "free_float_hr_cnt",
    "target_drtn_hr_cnt",
    "remain_drtn_hr_cnt",
    "early_start_date",
    "early_end_date",
    "late_start_date",
    "late_end_date",
    "act_start_date",
    "act_end_date",
    "target_start_date",
    "target_end_date",
    "restart_date",
    "reend_date",
    # derived flags
    "status",
    "type",
    "is_complete",
    "is_started",
    "is_milestone",
    "is_start_milestone",
    "is_loe",
    "is_critical",
    "on_longest_path",
    "has_hard_constraint",
    "constraint",
    "has_resource",
    "has_expense",
    "has_hours_or_cost",
    "has_external_pred",
    "has_external_succ",
    "has_external_driving_pred",
    "has_external_driving_succ",
    # working days
    "start",
    "finish",
    "total_float_d",
    "free_float_d",
    "remaining_d",
    "original_d",
    "pct_complete",
]


@dataclass(frozen=True)
class Snapshot:
    """One parsed file, read-only once built.

    Analyses cache their results on it (``by_code``, the CPM's ``_xs_schedule`` / ``_xs_comparison`` /
    ``_xs_assignment_comparison`` / ``_xs_critical_path_tests``, written with ``object.__setattr__``), so a
    changed snapshot is a new one: ``dataclasses.replace(snapshot, tasks=...)`` starts with an empty
    cache, an in-place edit of a table would not (docs/cpm.md, Performance).
    """

    source: str
    project_id: str
    project_code: str
    project_name: str
    data_date: pd.Timestamp | None
    finish_date: pd.Timestamp | None  # latest activity finish = forecast finish
    planned_start: pd.Timestamp | None
    export_date: str | None
    tasks: pd.DataFrame
    relationships: pd.DataFrame
    wbs: pd.DataFrame
    calendars: pd.DataFrame
    assignments: pd.DataFrame  # TASKRSRC rows, may be empty
    project_task_counts: dict[str, int] = field(default_factory=dict)  # TASK rows by proj_id
    selected_by: str = ""  # why this project of the file: chosen, only project, most TASK rows
    data_date_source: str = ""  # PROJECT column the data date was read from
    load_warnings: list[LoadWarning] = field(default_factory=list)  # what reading the file said, in run order
    scheduled_finish: pd.Timestamp | None = None  # PROJECT.scd_end_date, as stored
    options: dict = field(default_factory=dict)  # P6 scheduling options that affect results
    work_calendars: dict[str, WorkCalendar] = field(default_factory=dict)
    project_clndr_id: str = ""
    expenses: pd.DataFrame = field(default_factory=pd.DataFrame)  # PROJCOST rows, may be empty
    external_tasks: pd.DataFrame = field(default_factory=pd.DataFrame)  # other projects' linked tasks
    external_links: pd.DataFrame = field(default_factory=pd.DataFrame)  # links to/from them
    # links into this project from a project whose activities are not in the file: not in relationships
    external_links_dropped: int = 0
    # P6 activity codes: the values of each code type the project's activities use, and which
    # value each activity is assigned (content/activity_codes.py)
    code_values: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=CODE_VALUE_COLUMNS))
    task_codes: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=TASK_CODE_COLUMNS))
    # user defined fields holding a value in the project read, one row per field (content/user_fields.py)
    udf_fields: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=UDF_FIELD_COLUMNS))
    file_projects: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=FILE_PROJECT_COLUMNS))
    xer_tables: dict[str, tuple[int, int]] = field(default_factory=dict)  # every %T table: (rows, columns)
    # every %F column of every %T table: the rows of the whole file holding a value in it
    xer_columns: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def warnings(self) -> list[str]:
        """Return what reading the file said, one line each as it reads: "file: message (N rows)"."""
        return [str(warning) for warning in self.load_warnings]

    def calendar(self, clndr_id: str | None = None) -> WorkCalendar:
        """Return the calendar of that id; the project's default calendar when the id is blank or unknown."""
        for candidate in (clndr_id, self.project_clndr_id):
            if candidate and candidate in self.work_calendars:
                return self.work_calendars[candidate]
        default = next(iter(self.work_calendars.values()), None)
        return default or WorkCalendar.standard()

    def project_work_hours(self) -> float:
        """Return the working hours from the planned start to the forecast finish.

        On the project's default calendar (P6's project duration in hours); NaN when either date is
        missing (``work_hours``).
        """
        return self.calendar().work_hours(self.planned_start, self.finish_date)

    def _calendar_of(self, clndr_id: object) -> WorkCalendar:
        """``calendar`` for a cell value: anything but a string (NaN, None) means the default."""
        return self.calendar(clndr_id if isinstance(clndr_id, str) else None)

    def work_hours(self, clndr: pd.Series, start: pd.Series, end: pd.Series) -> pd.Series:
        """Return the working hours from ``start`` to ``end``, row by row, on each row's calendar.

        Exact to the minute (the CPM's TimeAxis); a blank or unknown calendar id falls back to the
        project calendar; NaN where a date is missing; negative when ``end < start``.
        """
        hours = pd.Series(np.nan, index=start.index, dtype=float)
        has_both_dates = start.notna() & end.notna()
        if not has_both_dates.any():
            return hours
        first_day = min(start[has_both_dates].min(), end[has_both_dates].min()).date()
        last_day = max(start[has_both_dates].max(), end[has_both_dates].max()).date()
        calendar_ids = clndr[has_both_dates].map(self._calendar_of).map(attrgetter("clndr_id"))
        for calendar_id, rows in calendar_ids.groupby(calendar_ids).groups.items():
            axis = TimeAxis(self.calendar(calendar_id or None), first_day, last_day)
            hours[rows] = (axis.work_many(end[rows]) - axis.work_many(start[rows])) / 60
        return hours

    def working_days(self, clndr: pd.Series, start: pd.Series, end: pd.Series) -> pd.Series:
        """Return ``work_hours`` in days of each row's calendar (its hours per day)."""
        hours_per_day = clndr.map(self._calendar_of).map(attrgetter("hours_per_day"))
        return hours_to_days(self.work_hours(clndr, start, end), hours_per_day.astype(float))

    def project_working_days(self, start: pd.Timestamp, end: pd.Timestamp) -> float:
        """Return the working days from ``start`` to ``end`` on the project calendar.

        For project-level dates (data date, forecast finish, a WBS node's finish).
        """
        return self.calendar().working_days(start, end)

    def activity_working_days(self, clndr_id: str | None, start: pd.Timestamp, end: pd.Timestamp) -> float:
        """Return the working days from ``start`` to ``end`` on one activity's calendar.

        The project calendar when the id is blank or unknown. ``working_days`` does it row by row.
        """
        return self.calendar(clndr_id).working_days(start, end)

    @cached_property
    def file_baseline(self) -> FileBaseline:
        """Return the baseline the file names for this project, resolved once: a snapshot is read-only."""
        return file_baseline(self.file_projects, self.project_id)

    @property
    def label(self) -> str:
        """Return the data date and the file name, as the pages name a snapshot."""
        date_text = self.data_date.strftime(DATE_FMT) if self.data_date is not None else "no status date"
        return f"{date_text} · {self.source}"

    @property
    def activities(self) -> pd.DataFrame:
        """Return the tasks without WBS-summary rows: what every count and chart should use."""
        return self.tasks[~self.tasks["is_wbs_summary"]]

    def code_paths(self, code_type: str) -> dict[str, str]:
        """Return the values of one activity code type by id, sorted by their label.

        The label is the value's path in the code's hierarchy ("B1 / L1").
        """
        values = self.code_values[self.code_values["code_type"] == code_type]
        parent = dict(zip(values["code_id"], values["parent_id"], strict=True))
        short = dict(zip(values["code_id"], values["value"], strict=True))
        paths = {code_id: " / ".join(short[c] for c in reversed(_chain(code_id, parent))) for code_id in short}
        return dict(sorted(paths.items(), key=lambda item: item[1]))

    def tasks_with_codes(self, code_type: str, code_ids: Iterable[str]) -> set[str]:
        """Return the Activity IDs assigned one of ``code_ids`` of ``code_type``.

        Exactly, as P6's filter "Activity code equals": a parent value does not take its sub-values'
        activities.
        """
        assigned = self.task_codes[self.task_codes["code_type"] == code_type]
        return set(assigned.loc[assigned["code_id"].isin(set(code_ids)), "task_code"])

    @cached_property
    def by_code(self) -> pd.DataFrame:
        """Return the activities indexed by task_code (first row wins); read-only, it is cached."""
        return self.activities.drop_duplicates("task_code").set_index("task_code")


def _chain(code_id: str, parent: dict[str, str]) -> list[str]:
    """``code_id`` then its parents up to the top value; a cycle in a broken file ends it."""
    chain, current = [], code_id
    while current in parent and current not in chain:
        chain.append(current)
        current = parent[current]
    return chain


def check_snapshot_columns(snapshot: Snapshot) -> None:
    """Raise XerError when a built frame lacks a declared column (a model change dropped it)."""
    for name, declared, frame in (
        ("tasks", [*TASK_COLS, *LABOR_COLS], snapshot.tasks),
        ("relationships", REL_COLS_MODEL, snapshot.relationships),
        ("assignments", ASSIGNMENT_COLS_MODEL, snapshot.assignments),
    ):
        missing = [column for column in declared if column not in frame.columns]
        if missing:
            raise XerError(f"{snapshot.source}: snapshot.{name} lacks declared columns {missing}")


def projects_text(snapshot: Snapshot) -> str:
    """Return ``project_counts_text`` of a snapshot, the codes read from its ``file_projects``."""
    projects = snapshot.file_projects
    return project_counts_text(
        snapshot.project_task_counts, dict(zip(projects["proj_id"], projects["proj_short_name"], strict=True))
    )


def axis_date_range(snapshot: Snapshot):
    """Return the first and last day of the time axes.

    The earliest and latest activity dates and data date of the file, 60 days before and 400 days after.
    """
    activities = snapshot.activities
    date_columns = [
        "early_start_date",
        "early_end_date",
        "late_start_date",
        "late_end_date",
        "act_start_date",
        "act_end_date",
        "cstr_date",
        "cstr_date2",
        "target_end_date",
    ]
    stamps = pd.concat([activities[column] for column in date_columns if column in activities]).dropna()
    first, last = snapshot.data_date, snapshot.data_date
    if len(stamps):
        known_data_date = [] if snapshot.data_date is None else [snapshot.data_date]
        first = min([stamps.min()] + known_data_date)
        last = max([stamps.max()] + known_data_date)
    # margins: before the earliest stored date (negative lags, constraints) and far past the
    # last one, so the time axis covers everything the passes can reach
    return (first - pd.Timedelta(days=60)).date(), (last + pd.Timedelta(days=400)).date()
