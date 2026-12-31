"""The resource and role assignments of the project's activities (TASKRSRC), typed and named.

Example: an assignment without a resource, for the role "Welder", with 10 h of regular and 2 h of overtime
actual units: ``rsrc_type`` "role", ``rsrc_name`` "Welder", ``act_qty`` 12.
"""

from __future__ import annotations

import pandas as pd

from ... import validate
from ..cells import ensure_columns, require_columns
from ..codes import RSRC_TYPE, codes_as_p6_writes
from ..inputs import BuildInputs, type_dates, type_numbers

ASSIGNMENT_DATE_COLS = [
    "restart_date",
    "reend_date",
    "rem_late_start_date",
    "rem_late_end_date",
    "act_start_date",
    "act_end_date",
    "target_start_date",
    "target_end_date",
]
ASSIGNMENT_NUM_COLS = [
    "target_qty",
    "act_reg_qty",
    "act_ot_qty",
    "remain_qty",
    "remain_qty_per_hr",
    "target_qty_per_hr",
    "relag_drtn_hr_cnt",
    "target_lag_drtn_hr_cnt",
    "target_cost",
    "cost_per_qty",
    "act_reg_cost",
    "act_ot_cost",
    "remain_cost",
]
ASSIGNMENT_COLS_MODEL = [
    "taskrsrc_id",
    "task_id",
    "task_code",
    "role_id",
    "rsrc_id",
    "rsrc_short_name",
    "rsrc_name",
    "rsrc_type",
    "driving",
    "target_qty",
    "act_qty",
    "remain_qty",
    "restart_date",
    "reend_date",
    "act_start_date",
    "act_end_date",
]


def assignment_table(inputs: BuildInputs, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the TASKRSRC rows of the project's activities (``Snapshot.assignments``).

    ``rsrc_type``: RT_Labor / RT_Equip (nonlabor) / RT_Mat, or "role" for a role assigned without a
    resource. ``driving`` is P6's "Drive activity dates". ``rsrc_clndr_id`` is the calendar a
    resource-dependent activity's assignment is scheduled on.
    """
    written = inputs.raw.table("TASKRSRC")
    columns = (
        [
            "taskrsrc_id",
            "task_id",
            "task_code",
            "rsrc_id",
            "role_id",
            "rsrc_type",
            "rsrc_name",
            "rsrc_short_name",
            "rsrc_clndr_id",
            "driving",
            "curv_id",
            "act_qty",
        ]
        + ASSIGNMENT_NUM_COLS
        + ASSIGNMENT_DATE_COLS
    )
    if written.empty:
        return pd.DataFrame(columns=columns)
    assignments = _typed_assignments(inputs, written, tasks)
    resources = _resources_by_id(inputs)
    has_no_resource = assignments["rsrc_id"].astype(str).str.strip() == ""
    has_role = assignments["role_id"].astype(str).str.strip() != ""
    role_only = has_no_resource & has_role
    _add_resource_types(assignments, resources, role_only, inputs)
    _add_names(assignments, resources, role_only, inputs)
    resource_calendar = assignments["rsrc_id"].map(resources["clndr_id"]).astype(object)
    assignments["rsrc_clndr_id"] = resource_calendar.fillna("").astype(str)
    assignments["driving"] = assignments["rollup_dates_flag"] != "N"  # P6's default: assignments drive dates
    return assignments[columns].reset_index(drop=True)


def _typed_assignments(inputs: BuildInputs, written: pd.DataFrame, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the rows on the project's activities, with their Activity ID, typed, and ``act_qty``."""
    require_columns(written, inputs.source, "TASKRSRC", ["task_id"])
    if "proj_id" in written.columns:
        written = written[written["proj_id"] == inputs.project_id]
    assignments = ensure_columns(
        written.copy(),
        ["taskrsrc_id", "rsrc_id", "role_id", "rsrc_type", "rollup_dates_flag", "curv_id"]
        + ASSIGNMENT_NUM_COLS
        + ASSIGNMENT_DATE_COLS,
    )
    assignments = assignments[assignments["task_id"].isin(tasks["task_id"])]
    assignments["task_code"] = assignments["task_id"].map(tasks.set_index("task_id")["task_code"])
    type_numbers(assignments, ASSIGNMENT_NUM_COLS, "TASKRSRC", inputs)
    type_dates(assignments, ASSIGNMENT_DATE_COLS, "TASKRSRC", inputs)
    # P6 stores regular and overtime actual units apart
    assignments["act_qty"] = assignments["act_reg_qty"].fillna(0) + assignments["act_ot_qty"].fillna(0)
    return assignments


def _resources_by_id(inputs: BuildInputs) -> pd.DataFrame:
    """RSRC by rsrc_id, the first row of each."""
    resources = ensure_columns(
        inputs.raw.table("RSRC").copy(), ["rsrc_id", "rsrc_type", "rsrc_name", "rsrc_short_name", "clndr_id"]
    ).set_index("rsrc_id")
    return resources[~resources.index.duplicated()]


def _add_resource_types(
    assignments: pd.DataFrame, resources: pd.DataFrame, role_only: pd.Series, inputs: BuildInputs
) -> None:
    """Set ``rsrc_type``: the assignment's own (P6 8+), else the resource's; "role" for a role alone."""
    own_type = assignments["rsrc_type"].astype(object)
    resource_type = assignments["rsrc_id"].map(resources["rsrc_type"]).astype(object)
    has_own_type = own_type.astype(str).str.strip() != ""
    assignments["rsrc_type"] = own_type.where(has_own_type, resource_type).fillna("").astype(str)
    # "role" is xerscope's own word, not P6's: the roles, and a file that writes it, are left as they are
    is_coded = ~role_only & (assignments["rsrc_type"] != "role")
    assignments.loc[is_coded, "rsrc_type"] = codes_as_p6_writes(
        assignments.loc[is_coded, "rsrc_type"],
        {code: label for code, label in RSRC_TYPE.items() if code != "role"},
        "TASKRSRC or RSRC rsrc_type",
        "kept with its code, its hours counted neither as labour nor as nonlabour",
        inputs,
    )
    assignments.loc[role_only, "rsrc_type"] = "role"


def _add_names(assignments: pd.DataFrame, resources: pd.DataFrame, role_only: pd.Series, inputs: BuildInputs) -> None:
    """Add the resource's name and short name; a role assigned alone takes the role's name."""
    assignments["rsrc_name"] = assignments["rsrc_id"].map(resources["rsrc_name"]).astype(object)
    assignments["rsrc_short_name"] = assignments["rsrc_id"].map(resources["rsrc_short_name"]).astype(object)
    roles = inputs.raw.table("ROLES")
    if roles.empty or not {"role_id", "role_name"} <= set(roles.columns):
        return
    roles = validate.unique_rows(roles, "role_id", "ROLES", inputs.source, inputs.warnings)
    role_names = roles.set_index("role_id")["role_name"]
    assignments.loc[role_only, "rsrc_name"] = assignments.loc[role_only, "role_id"].map(role_names)
