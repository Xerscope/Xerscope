"""From a parsed XER to the Snapshot of one of its projects: the steps, in the order they run."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ...config import DEFAULT_SETTINGS, Settings
from .. import validate
from ..load_warnings import DATES, STRUCTURE, LoadWarning
from ..parser import RawXer
from .cells import filled_cells, parse_date
from .codes import CONSTRAINT
from .content.activities import activity_table, warn_of_leveling
from .content.activity_codes import activity_codes
from .content.amounts import add_labor_units, has_hours_or_cost, project_expenses
from .content.calendars import FileCalendars, read_calendars
from .content.external import external_links
from .content.options import scheduling_options
from .content.relationships import project_logic
from .content.resources import assignment_table
from .content.user_fields import user_fields
from .content.wbs import wbs_table
from .inputs import BuildInputs
from .projects.header import require_ended
from .projects.listing import file_projects
from .projects.selection import ProjectChoice, data_date, select_project
from .projects.tables import project_table, task_table, taskpred_table
from .snapshot import Snapshot, axis_date_range, check_snapshot_columns


@dataclass(frozen=True)
class _FileTables:
    """PROJECT, TASK and TASKPRED of every project of the file."""

    projects: pd.DataFrame
    tasks: pd.DataFrame
    relationships: pd.DataFrame


@dataclass(frozen=True)
class _ProjectDates:
    planned_start: pd.Timestamp | None
    data_date: pd.Timestamp | None
    data_date_source: str


@dataclass(frozen=True)
class _ProjectContent:
    """What the chosen project holds: the tables of the snapshot and what goes with them."""

    project_name: str | None  # of the project's WBS node
    options: dict
    wbs: pd.DataFrame
    tasks: pd.DataFrame
    relationships: pd.DataFrame
    external_links_dropped: int
    external_tasks: pd.DataFrame
    external_links: pd.DataFrame
    assignments: pd.DataFrame
    expenses: pd.DataFrame
    code_values: pd.DataFrame
    task_codes: pd.DataFrame
    finish: pd.Timestamp | None
    scheduled_finish: pd.Timestamp | None


def build_snapshot(
    raw: RawXer,
    project_code: str | None = None,
    settings: Settings = DEFAULT_SETTINGS,
    project_id: str | None = None,
) -> Snapshot:
    """Turn a parsed XER into a typed Snapshot for one project.

    If the file contains several projects, ``project_code`` selects one; otherwise the
    project with the most activities is used and a warning is recorded. ``project_id``
    (PROJECT.proj_id) selects one exactly, over ``project_code``.
    """
    require_ended(raw)
    warnings = _parser_warnings(raw)  # appended to in the order the steps run: that order is observable
    tables = _file_tables(raw, warnings)
    choice = select_project(raw.source, tables.projects, tables.tasks, warnings, project_code, project_id)
    dates = _project_dates(choice.row, raw.source, warnings)
    calendars = read_calendars(raw, settings, warnings)
    inputs = BuildInputs(
        raw, tables.tasks, tables.relationships, choice.row, calendars.hours_per_day, settings, warnings
    )
    content = _project_content(inputs)
    snapshot = _snapshot(inputs, tables, choice, dates, calendars, content)
    check_snapshot_columns(snapshot)
    _refuse_too_long_time_axes(snapshot)
    return snapshot


def _parser_warnings(raw: RawXer) -> list[LoadWarning]:
    """Return the parser's notes, on the file's tables and lines, as STRUCTURE lines of the file."""
    return [LoadWarning(STRUCTURE, note, raw.source) for note in raw.warnings]


def _file_tables(raw: RawXer, warnings: list[LoadWarning]) -> _FileTables:
    projects = project_table(raw, warnings)
    tasks = task_table(raw, projects, warnings)
    relationships = taskpred_table(raw, tasks, warnings)
    return _FileTables(projects, tasks, relationships)


def _project_dates(project_row: pd.Series, source: str, warnings: list[LoadWarning]) -> _ProjectDates:
    planned_start = parse_date(project_row["plan_start_date"])
    date, date_column = data_date(project_row)
    validate.unreadable_status_date(project_row, date_column, source, warnings)
    if date is None:
        warnings.append(LoadWarning(DATES, "no status date (last_recalc_date / plan_start_date blank)", source))
    return _ProjectDates(planned_start, date, date_column)


def _project_content(inputs: BuildInputs) -> _ProjectContent:
    """Read the chosen project: WBS and options, then activities, logic, resources and costs."""
    wbs, project_name = wbs_table(inputs.raw, inputs.project_id, inputs.warnings)
    options = scheduling_options(inputs)
    tasks = activity_table(inputs, wbs, options)
    logic = project_logic(inputs)
    external = external_links(inputs, tasks, logic)
    assignments = assignment_table(inputs, tasks)
    tasks["has_resource"] = tasks["task_id"].isin(assignments["task_id"])
    options["labor_source"] = add_labor_units(tasks, assignments)
    warn_of_leveling(tasks, inputs)
    expenses = project_expenses(inputs, tasks)
    tasks["has_expense"] = tasks["task_id"].isin(expenses["task_id"])
    tasks["has_hours_or_cost"] = has_hours_or_cost(tasks, assignments, expenses, inputs)
    options["tables_without_amounts"] = inputs.tables_without_amounts
    tasks["constraint"] = tasks["cstr_type"].map(CONSTRAINT).fillna(tasks["cstr_type"])
    code_values, task_codes = activity_codes(inputs.raw, tasks)
    finish = _latest_finish(tasks)
    scheduled_finish = _scheduled_finish(finish, inputs)
    return _ProjectContent(
        project_name=project_name,
        options=options,
        wbs=wbs,
        tasks=tasks,
        relationships=logic.relationships,
        external_links_dropped=logic.external_links_dropped,
        external_tasks=external.tasks,
        external_links=external.links,
        assignments=assignments,
        expenses=expenses,
        code_values=code_values,
        task_codes=task_codes,
        finish=finish,
        scheduled_finish=scheduled_finish,
    )


def _latest_finish(tasks: pd.DataFrame) -> pd.Timestamp | None:
    """Return the forecast finish: the latest activity finish, WBS summaries left out."""
    activities = tasks[~tasks["is_wbs_summary"]]
    return activities["finish"].max() if activities["finish"].notna().any() else None


def _scheduled_finish(finish: pd.Timestamp | None, inputs: BuildInputs) -> pd.Timestamp | None:
    """PROJECT.scd_end_date, with a warning when it is more than a day from the latest activity finish.

    Real P6 exports can carry a stale value there: the activities win.
    """
    scheduled_finish = parse_date(inputs.project_row["scd_end_date"])
    if finish is None or scheduled_finish is None:
        return scheduled_finish
    if abs(scheduled_finish - finish) > pd.Timedelta(days=1):
        message = (
            f"PROJECT.scd_end_date {scheduled_finish:%Y-%m-%d} differs from the "
            f"latest task finish {finish:%Y-%m-%d}; using the tasks"
        )
        inputs.warnings.append(LoadWarning(DATES, message, inputs.source))
    return scheduled_finish


def _snapshot(
    inputs: BuildInputs,
    tables: _FileTables,
    choice: ProjectChoice,
    dates: _ProjectDates,
    calendars: FileCalendars,
    content: _ProjectContent,
) -> Snapshot:
    raw, project_row = inputs.raw, inputs.project_row
    return Snapshot(
        source=raw.source,
        project_id=inputs.project_id,
        project_code=project_row["proj_short_name"],
        project_name=content.project_name or project_row["proj_short_name"],
        data_date=dates.data_date,
        data_date_source=dates.data_date_source,
        finish_date=content.finish,
        planned_start=dates.planned_start,
        export_date=raw.export_date,
        tasks=content.tasks.reset_index(drop=True),
        relationships=content.relationships.reset_index(drop=True),
        wbs=content.wbs,
        calendars=calendars.table,
        assignments=content.assignments.reset_index(drop=True),
        project_task_counts=choice.task_counts,
        selected_by=choice.selected_by,
        load_warnings=inputs.warnings,
        scheduled_finish=content.scheduled_finish,
        options=content.options,
        work_calendars=calendars.work_calendars,
        external_tasks=content.external_tasks.reset_index(drop=True),
        external_links=content.external_links.reset_index(drop=True),
        external_links_dropped=content.external_links_dropped,
        project_clndr_id=str(project_row["clndr_id"] or ""),
        expenses=content.expenses.reset_index(drop=True),
        code_values=content.code_values,
        task_codes=content.task_codes,
        udf_fields=user_fields(raw, content.tasks, inputs.project_id),
        file_projects=file_projects(tables.projects, tables.tasks),
        xer_tables={name: (len(table), len(table.columns)) for name, table in raw.tables.items()},
        xer_columns={name: filled_cells(table) for name, table in raw.tables.items()},
    )


def _refuse_too_long_time_axes(snapshot: Snapshot) -> None:
    """Refuse the file when the calendars its activities use would not fit the time axes."""
    early_dates = snapshot.activities[["early_start_date", "early_end_date"]]
    if snapshot.data_date is None and early_dates.isna().all().all():
        return  # nothing to schedule from: the recalculation says so
    used = [*snapshot.activities["clndr_id"], *snapshot.assignments["rsrc_clndr_id"], snapshot.project_clndr_id]
    calendars = {calendar.clndr_id: calendar for calendar in map(snapshot.calendar, set(used))}
    validate.bounded_time_axes(list(calendars.values()), *axis_date_range(snapshot), snapshot.source)
