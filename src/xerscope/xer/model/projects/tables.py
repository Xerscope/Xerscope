"""PROJECT, TASK and TASKPRED as the whole file holds them, with their identity columns checked."""

from __future__ import annotations

import pandas as pd

from ... import validate
from ...load_warnings import STRUCTURE, LoadWarning
from ...parser import RawXer, XerError
from ..cells import require_columns, require_unique


def project_table(raw: RawXer, warnings: list[LoadWarning]) -> pd.DataFrame:
    """Return PROJECT with ``proj_id`` checked and unique (the first of two rows with one id is kept).

    A date with a time zone is blanked with a warning, as in TASK. On a copy: the header and the
    snapshot are both read from ``raw``, and each must warn.
    """
    _require_project_and_task(raw)
    projects = raw.table("PROJECT").copy()
    require_columns(projects, raw.source, "PROJECT", ["proj_id"])
    dates = [column for column in projects.columns if column.endswith("_date")]
    projects = validate.blank_timezones(projects, dates, "PROJECT", raw.source, warnings)
    return validate.unique_rows(projects, "proj_id", "PROJECT", raw.source, warnings)


def _require_project_and_task(raw: RawXer) -> None:
    if not {"PROJECT", "TASK"} <= set(raw.tables):
        raise XerError(f"{raw.source}: PROJECT or TASK table missing")
    for name in ("PROJECT", "TASK"):
        if raw.table(name).empty:
            raise XerError(f"{raw.source}: table {name} has no row")


def task_table(raw: RawXer, projects: pd.DataFrame, warnings: list[LoadWarning]) -> pd.DataFrame:
    """Return TASK with the identity columns checked; a missing proj_id is the file's only project."""
    tasks = raw.table("TASK")
    require_columns(tasks, raw.source, "TASK", ["task_id", "task_code"])
    require_unique(tasks, raw.source, "TASK", "task_id")
    if "proj_id" not in tasks.columns:
        tasks = _with_the_only_project(tasks, raw, projects, warnings)
    return tasks


def _with_the_only_project(
    tasks: pd.DataFrame, raw: RawXer, projects: pd.DataFrame, warnings: list[LoadWarning]
) -> pd.DataFrame:
    require_columns(projects, raw.source, "PROJECT", ["proj_id"])
    if len(projects) != 1:
        raise XerError(
            f"{raw.source}: table TASK has no column proj_id and PROJECT has {len(projects)} projects to choose from"
        )
    warnings.append(LoadWarning(STRUCTURE, "TASK.proj_id missing: taken from the only project in the file", raw.source))
    return tasks.assign(proj_id=projects["proj_id"].iloc[0])


def taskpred_table(raw: RawXer, all_tasks: pd.DataFrame, warnings: list[LoadWarning]) -> pd.DataFrame:
    """Return TASKPRED with proj_id / pred_proj_id taken from TASK when the export omits them.

    P6 always writes both; minimal files from other tools may not. proj_id is the successor's
    project, pred_proj_id the predecessor's. A predecessor absent from TASK gets "" there, so such
    a link reads as not external (no way to know better).
    """
    relationships = raw.table("TASKPRED")
    if relationships.empty:
        return relationships
    require_columns(relationships, raw.source, "TASKPRED", ["task_id", "pred_task_id"])
    project_of_task = all_tasks.drop_duplicates("task_id").set_index("task_id")["proj_id"]
    for column, task_column, end in (
        ("proj_id", "task_id", "successor"),
        ("pred_proj_id", "pred_task_id", "predecessor"),
    ):
        if column not in relationships.columns:
            taken = relationships[task_column].map(project_of_task).fillna("")
            relationships = relationships.assign(**{column: taken})
            message = f"TASKPRED.{column} missing: taken from the {end} task"
            warnings.append(LoadWarning(STRUCTURE, message, raw.source))
    return relationships
