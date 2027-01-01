"""One row per project of the file: its activities, baseline pointers, data date and settings."""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from ..cells import ensure_columns
from ..codes import PCT_COMPLETE_TYPE
from .selection import data_date

# Every PROJECT row of the file: TASK rows, and the baseline pointers P6 writes (EPPM XER data map,
# table PROJECT, v23: sum_base_proj_id "Project Baseline", orig_proj_id "Original Project",
# last_baseline_update_date "Last Update Date", add_date "Date Added"; same XER format on 26, unverified).
# use_project_baseline_flag has no label in the data map; its name matches the Project Details >
# Settings choice of the baseline earned value uses (the project baseline or each user's primary
# baseline, P6 Professional help, Earned Value tab of Admin Preferences), unverified. Both as stored.
# data_date: the project's data date, read as for the analysed project (selection.data_date).
FILE_PROJECT_COLUMNS = [
    "proj_id", "proj_short_name", "tasks", "sum_base_proj_id", "orig_proj_id", "last_baseline_update_date",
    "data_date", "add_date", "use_project_baseline_flag",
]  # fmt: skip
# Project settings carried along with the rows above, as stored, None when the file has no such
# column, except the two FILE_PROJECT_COLUMNS among them, blank as the baseline resolution reads
# them (Debug block 11; no KPI reads the others). What each one is: app/debug/project_settings.py, SETTINGS_MEANING.
PROJECT_SETTING_COLUMNS = [
    "use_project_baseline_flag", "sum_base_proj_id", "baselines_to_export", "baseline_names_to_export",
    "def_complete_pct_type", "add_act_remain_flag", "act_this_per_link_flag", "act_pct_link_flag",
    "rem_target_link_flag", "reset_planned_flag", "def_task_type", "def_duration_type", "next_data_date",
    "last_recalc_date",
]  # fmt: skip
# TASK rows of the project by complete_pct_type (PCT_COMPLETE_TYPE, then blank, then any other code);
# None when TASK has no complete_pct_type column.
PCT_TYPE_COUNT_COLUMNS = [*(f"tasks_{kind}" for kind in PCT_COMPLETE_TYPE), "tasks_pct_blank", "tasks_pct_other"]


def file_projects(projects: pd.DataFrame, all_tasks: pd.DataFrame) -> pd.DataFrame:
    """Return one row per PROJECT row of the file, in file order.

    Columns: ``FILE_PROJECT_COLUMNS``, then the ``PROJECT_SETTING_COLUMNS`` not among them and the
    ``PCT_TYPE_COUNT_COLUMNS``.
    """
    settings_not_in_file = [
        column
        for column in PROJECT_SETTING_COLUMNS
        if column not in projects.columns and column not in FILE_PROJECT_COLUMNS
    ]
    table = ensure_columns(projects.copy(), FILE_PROJECT_COLUMNS + PROJECT_SETTING_COLUMNS + ["plan_start_date"])
    table["tasks"] = table["proj_id"].map(all_tasks["proj_id"].value_counts()).fillna(0).astype(int)
    table["data_date"] = pd.to_datetime([data_date(row)[0] for _, row in table.iterrows()])
    table[settings_not_in_file] = None
    table = _with_pct_type_counts(table, all_tasks)
    settings = [column for column in PROJECT_SETTING_COLUMNS if column not in FILE_PROJECT_COLUMNS]
    return table[FILE_PROJECT_COLUMNS + settings + PCT_TYPE_COUNT_COLUMNS].reset_index(drop=True)


def project_counts_text(counts: Mapping[str, int], codes: Mapping[str, str]) -> str:
    """Return the "Projects in file" line: TASK rows by project, each named by its code ("UPD (3) · BL (2)").

    ``counts`` and ``codes`` are keyed by ``proj_id``, so two projects with one code both appear.
    """
    return " · ".join(f"{codes.get(proj_id, proj_id)} ({tasks})" for proj_id, tasks in counts.items())


def _with_pct_type_counts(table: pd.DataFrame, all_tasks: pd.DataFrame) -> pd.DataFrame:
    """``table`` with the ``PCT_TYPE_COUNT_COLUMNS`` of each of its projects."""
    if "complete_pct_type" not in all_tasks.columns:
        table[PCT_TYPE_COUNT_COLUMNS] = None
        return table
    written = all_tasks["complete_pct_type"].fillna("")
    count_column = written.map(_pct_count_column)
    counts = all_tasks.groupby(["proj_id", count_column]).size().unstack(fill_value=0)
    counts = counts.reindex(columns=PCT_TYPE_COUNT_COLUMNS, fill_value=0)
    table = table.join(counts, on="proj_id")
    table[PCT_TYPE_COUNT_COLUMNS] = table[PCT_TYPE_COUNT_COLUMNS].fillna(0).astype(int)
    return table


def _pct_count_column(written: str) -> str:
    """Return the column of ``PCT_TYPE_COUNT_COLUMNS`` that counts this complete_pct_type."""
    if written in PCT_COMPLETE_TYPE:
        return f"tasks_{written}"
    return "tasks_pct_blank" if written == "" else "tasks_pct_other"
