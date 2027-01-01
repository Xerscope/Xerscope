"""Which project of a file is read, and its data date.

Example: a file holds UPD and BL, 3 activities each, and UPD names BL as its Project Baseline: BL is set aside
and UPD is read, ``selected_by`` "only project not a baseline copy".
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ...load_warnings import STRUCTURE, LoadWarning
from ...parser import XerError
from ..cells import ensure_columns, parse_date


def data_date(project_row: pd.Series) -> tuple[pd.Timestamp | None, str]:
    """Return the data date and the PROJECT column it comes from: last_recalc_date, else plan_start_date.

    last_recalc_date is "Last Recalc Date" in Oracle's XER data map, which names no column "Data Date".
    MPXJ reads it as the status date (16.10, TableProjectReader) and writes the status date there; the
    reference files' stored dates confirm it (docs/cpm.md).
    """
    for column in ("last_recalc_date", "plan_start_date"):
        date = parse_date(project_row[column])
        if date is not None:
            return date, column
    return None, ""


def baseline_copies(projects: pd.DataFrame) -> dict[str, str]:
    """Return the baseline copies among the PROJECT rows, each with the project it is the baseline of.

    A copy is named as that project's Project Baseline (``sum_base_proj_id``), else copied from it
    (``orig_proj_id``). ``projects`` holds ``proj_id``, ``sum_base_proj_id``, ``orig_proj_id``.
    """
    ids = set(projects["proj_id"])
    copies = {
        own: origin
        for own, origin in zip(projects["proj_id"], projects["orig_proj_id"], strict=True)
        if origin and origin != own and origin in ids
    }
    copies.update(
        (pointer, own)
        for own, pointer in zip(projects["proj_id"], projects["sum_base_proj_id"], strict=True)
        if pointer and pointer != own and pointer in ids
    )
    return copies


@dataclass(frozen=True)
class ProjectChoice:
    """The PROJECT row a file is read for, why, and the projects of the file that own activities."""

    row: pd.Series
    task_counts: dict[str, int]  # TASK rows by proj_id, in file order
    codes: dict[str, str]  # project code by proj_id (two projects may share one code)
    selected_by: str


def select_project(
    source: str,
    projects: pd.DataFrame,
    all_tasks: pd.DataFrame,
    warnings: list[LoadWarning],
    project_code: str | None = None,
    project_id: str | None = None,
) -> ProjectChoice:
    """Return the project asked for, else the default one, among those that own activities.

    ``project_id`` names a project exactly; ``project_code`` names the projects of that code, of which
    ``_default_project`` takes one: a baseline copy can carry the code of the project it was copied from.
    """
    pointers = ensure_columns(projects.copy(), ["sum_base_proj_id", "orig_proj_id"])
    copies = set(baseline_copies(pointers))
    owners = _projects_with_tasks(source, pointers, all_tasks)
    task_counts = {str(proj_id): int(tasks) for proj_id, tasks in zip(owners["proj_id"], owners["_n"], strict=True)}
    named = zip(owners["proj_id"], owners["proj_short_name"], strict=True)
    codes = {str(proj_id): str(code) for proj_id, code in named}
    if project_id:
        row = _project_of_id(source, owners, project_id, task_counts)
        return ProjectChoice(row, task_counts, codes, "chosen")
    if project_code:
        row = _project_of_code(source, owners, project_code, codes, copies)
        return ProjectChoice(row, task_counts, codes, "chosen")
    row, rule = _default_project(owners, copies)
    if len(owners) > 1:
        message = f"{len(owners)} projects in file, using {row['proj_short_name']}"
        warnings.append(LoadWarning(STRUCTURE, message, source))
    return ProjectChoice(row, task_counts, codes, rule)


def _projects_with_tasks(source: str, projects: pd.DataFrame, all_tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the PROJECT rows that own activities, with their number of TASK rows in ``_n``."""
    rows_by_project = all_tasks["proj_id"].value_counts()
    owners = ensure_columns(
        projects[projects["proj_id"].isin(rows_by_project.index)].copy(),
        [
            "proj_short_name",
            "last_recalc_date",
            "plan_start_date",
            "scd_end_date",
            "clndr_id",
            "critical_path_type",
            "critical_drtn_hr_cnt",
            "plan_end_date",
        ],
    )
    if owners.empty:
        raise XerError(f"{source}: no project owns any task")
    owners["_n"] = owners["proj_id"].map(rows_by_project)
    return owners


def _project_of_id(source: str, projects: pd.DataFrame, project_id: str, task_counts: dict) -> pd.Series:
    selected = projects[projects["proj_id"] == project_id]
    if selected.empty:
        raise XerError(f"{source}: project {project_id!r} not found (has {list(task_counts)})")
    return selected.iloc[0]


def _project_of_code(
    source: str, projects: pd.DataFrame, project_code: str, codes: dict[str, str], copies: set[str]
) -> pd.Series:
    selected = projects[projects["proj_short_name"] == project_code]
    if selected.empty:
        raise XerError(f"{source}: project {project_code!r} not found (has {list(codes.values())})")
    return _default_project(selected, copies)[0]


def _default_project(projects: pd.DataFrame, copies: set[str]) -> tuple[pd.Series, str]:
    """Return the PROJECT row a file is read for when none is asked for, and the rule that picked it.

    Baseline copies (``copies``) are set aside; of the others, the most TASK rows (``_n``), then the
    latest data date, then the first in the file. When every project is a baseline copy, the most TASK
    rows, then the first in the file. TASK rows come first: a file exported with other projects of a
    portfolio can hold a small project recalculated later than the main one.
    """
    rows = [row for _, row in projects.iterrows()]  # file order
    if len(rows) == 1:
        return rows[0], "only project"
    not_copies = [row for row in rows if row["proj_id"] not in copies]
    every_project_is_a_copy = not not_copies
    pool = rows if every_project_is_a_copy else not_copies
    names, keys = _ranking_keys(pool, every_project_is_a_copy)
    # sorted is stable, reverse included: projects with the same keys keep their file order
    order = sorted(range(len(pool)), key=keys.__getitem__, reverse=True)
    best = order[0]
    if len(pool) == 1:
        return pool[best], "only project not a baseline copy"
    rule = _deciding_rule(names, keys[best], keys[order[1]])
    set_aside = len(rows) - len(pool)
    if every_project_is_a_copy:
        rule += ", every project a baseline copy"
    elif set_aside:
        rule += f", {set_aside} baseline cop{'y' if set_aside == 1 else 'ies'} set aside"
    return pool[best], rule


def _ranking_keys(
    pool: list[pd.Series], every_project_is_a_copy: bool
) -> tuple[list[str], list[tuple[int | pd.Timestamp, ...]]]:
    """Return the names of the keys that rank ``pool``, and the keys of each project, the higher first."""
    if every_project_is_a_copy:
        return ["most TASK rows"], [(row["_n"],) for row in pool]
    keys = [(row["_n"], data_date(row)[0] or pd.Timestamp.min) for row in pool]
    return ["most TASK rows", "latest data date"], keys


def _deciding_rule(names: list[str], best_key: tuple, second_key: tuple) -> str:
    """Return the name of the first key on which the project picked and the next one differ."""
    for name, best_value, second_value in zip(names, best_key, second_key, strict=True):
        if best_value != second_value:
            return name
    return "first in file"
