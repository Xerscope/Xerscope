"""The logic of the project: its relationships, with their lag, and which come from another project.

Example: B follows A finish-to-start with a lag of 16 h, and A is on a calendar of 8 h a day: ``lag_hr`` 16,
``lag_d`` 2, whatever the calendar of B.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ... import validate
from ...calendar import hours_to_days
from ...load_warnings import STRUCTURE, LoadWarning
from ..cells import ensure_columns, to_number
from ..codes import REL_TYPE, codes_as_p6_writes
from ..inputs import BuildInputs, type_dates

REL_COLS_MODEL = ["pred_code", "succ_code", "type", "lag_hr", "lag_d", "is_external", "aref"]


@dataclass(frozen=True)
class ProjectLogic:
    """The schedulable relationships of the project, and what they say of other projects."""

    relationships: pd.DataFrame
    external_predecessors: set  # task_id of the successors that also have an external predecessor
    external_driving_predecessors: set  # those linked FS or SS to it: it drives their start
    external_links_dropped: int  # links from a project whose activities are not in the file


def project_logic(inputs: BuildInputs) -> ProjectLogic:
    """Return the relationships of the project whose both ends have a TASK row in the file."""
    if inputs.all_relationships.empty:
        columns = ["task_id", "pred_task_id", "succ_code", "pred_code", "type", "lag_hr", "lag_d", "is_external"]
        columns.append("aref")
        return ProjectLogic(pd.DataFrame(columns=columns), set(), set(), 0)
    relationships = _project_relationships(inputs)
    all_tasks = ensure_columns(inputs.all_tasks.copy(), ["clndr_id"])
    _add_activity_codes(relationships, all_tasks)
    _add_link_types(relationships, inputs)
    _add_lags(relationships, all_tasks, inputs)
    _add_external(relationships, all_tasks, inputs)
    # Taken before the unschedulable links go: those still have an external predecessor.
    external_predecessors = set(relationships.loc[relationships["is_external"], "task_id"])
    drives_the_start = relationships["is_external"] & relationships["type"].isin(("FS", "SS"))
    external_driving_predecessors = set(relationships.loc[drives_the_start, "task_id"])
    relationships = _without_left_out_rows(relationships, inputs)
    relationships, dropped = _without_missing_ends(relationships, inputs)
    return ProjectLogic(relationships, external_predecessors, external_driving_predecessors, dropped)


def _project_relationships(inputs: BuildInputs) -> pd.DataFrame:
    """Return the TASKPRED rows whose successor is in the project, ``aref`` typed."""
    all_relationships = inputs.all_relationships
    relationships = ensure_columns(
        all_relationships[all_relationships["proj_id"] == inputs.project_id].copy(),
        ["pred_proj_id", "pred_type", "lag_hr_cnt", "aref"],
    )
    type_dates(relationships, ["aref"], "TASKPRED", inputs)
    return relationships


def _add_activity_codes(relationships: pd.DataFrame, all_tasks: pd.DataFrame) -> None:
    code_of_task = all_tasks.set_index("task_id")["task_code"]
    relationships["succ_code"] = relationships["task_id"].map(code_of_task)
    relationships["pred_code"] = relationships["pred_task_id"].map(code_of_task)


def _add_link_types(relationships: pd.DataFrame, inputs: BuildInputs) -> None:
    relationships["pred_type"] = codes_as_p6_writes(
        relationships["pred_type"],
        REL_TYPE,
        "TASKPRED.pred_type",
        "kept with its code, ignored by the recalculation",
        inputs,
    )
    relationships["type"] = relationships["pred_type"].map(REL_TYPE).fillna(relationships["pred_type"])


def _add_lags(relationships: pd.DataFrame, all_tasks: pd.DataFrame, inputs: BuildInputs) -> None:
    """Add the lag in hours, as stored, and in working days of the predecessor's calendar.

    Oracle: "Lag entered in a unit other than hours is converted to hours based on the predecessor
    activity's calendar", whatever calendar the lag is then scheduled on (that one is the CPM's
    business, analysis/schedule/cpm/).
    """
    default_hours = inputs.fallback_hours_per_day
    hours_per_day_of_task = (
        all_tasks.set_index("task_id")["clndr_id"].map(inputs.hours_per_day).astype(float).fillna(default_hours)
    )
    link_names = relationships["pred_code"].astype(str) + "->" + relationships["succ_code"].astype(str)
    relationships["lag_hr"] = lag_hours(relationships["lag_hr_cnt"], link_names, inputs)
    predecessor_hours = relationships["pred_task_id"].map(hours_per_day_of_task)
    relationships["lag_d"] = hours_to_days(
        relationships["lag_hr"], predecessor_hours.astype(float).fillna(default_hours)
    )


def lag_hours(written: pd.Series, names: pd.Series, inputs: BuildInputs) -> pd.Series:
    """Return TASKPRED.lag_hr_cnt in hours; a blank, unreadable or unusable lag is 0, the last two warned."""
    typed = to_number(written)
    validate.unreadable_cells(
        written, typed, "TASKPRED.lag_hr_cnt", names, inputs.source, inputs.warnings, used_instead="0"
    )
    return validate.usable_hours(typed.fillna(0.0), "relationship lag", names, inputs.source, inputs.warnings)


def _add_external(relationships: pd.DataFrame, all_tasks: pd.DataFrame, inputs: BuildInputs) -> None:
    """Add ``is_external`` (predecessor in another project) and give such a predecessor its placeholder.

    A predecessor in another project of the same file is named ``[ext]<task_id>``, as in
    external_links: its own Activity ID may also exist here, and would read as a link from that one.
    """
    project_id = inputs.project_id
    predecessor_project = relationships["pred_proj_id"]
    relationships["is_external"] = predecessor_project.ne(project_id) & predecessor_project.ne("")
    external_in_file = relationships["is_external"] & relationships["pred_code"].notna()
    placeholders = "[ext]" + relationships.loc[external_in_file, "pred_task_id"].astype(str)
    relationships.loc[external_in_file, "pred_code"] = placeholders
    local_codes = all_tasks.loc[all_tasks["proj_id"] == project_id, "task_code"]
    validate.placeholder_clashes(local_codes, placeholders, inputs.source, inputs.warnings)


def _without_left_out_rows(relationships: pd.DataFrame, inputs: BuildInputs) -> pd.DataFrame:
    """Leave out the links of the TASK rows dropped for a repeated Activity ID, with a warning."""
    successor_left_out = relationships["task_id"].astype(str).isin(inputs.left_out_task_ids)
    predecessor_left_out = relationships["pred_task_id"].astype(str).isin(inputs.left_out_task_ids)
    of_left_out_rows = successor_left_out | predecessor_left_out
    if of_left_out_rows.any():
        message = (
            f"{int(of_left_out_rows.sum())} relationship(s) of the TASK rows left out for a "
            "repeated Activity ID; ignored by the schedule and the checks"
        )
        inputs.warnings.append(LoadWarning(STRUCTURE, message, inputs.source))
    return relationships[~of_left_out_rows]


def _without_missing_ends(relationships: pd.DataFrame, inputs: BuildInputs) -> tuple[pd.DataFrame, int]:
    """Leave out the links with an end that has no TASK row; also return how many came from outside.

    Such a link is one to another project (P6 exports the link, not the other project's activities) or
    a corrupt one. Either way it is not logic that can be scheduled; only the corrupt ones are reported.
    """
    is_missing_an_end = relationships["succ_code"].isna() | relationships["pred_code"].isna()
    corrupt = is_missing_an_end & ~relationships["is_external"]
    if corrupt.any():
        message = (
            f"{int(corrupt.sum())} relationship(s) to a task not in the file; ignored by the schedule and the checks"
        )
        inputs.warnings.append(LoadWarning(STRUCTURE, message, inputs.source))
    dropped = int((is_missing_an_end & relationships["is_external"]).sum())
    return relationships[~is_missing_an_end].copy(), dropped
