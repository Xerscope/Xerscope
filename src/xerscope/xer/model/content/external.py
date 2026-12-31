"""The links to and from other projects, and the activities at their other end with their stored dates.

Example: B, task 7 of another project of the file, follows our activity A finish-to-start: A gets
``has_external_succ`` and ``has_external_driving_succ``, and ``external_links`` one row "out" from A to [ext]7.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..cells import ensure_columns
from ..codes import REL_TYPE
from ..inputs import BuildInputs, type_dates
from .activities import TASK_DATE_COLS
from .relationships import ProjectLogic, lag_hours


@dataclass(frozen=True)
class ExternalLinks:
    """``external_tasks`` and ``external_links`` of the snapshot.

    The CPM uses the activities as fixed dates, as P6 does when relationships to other projects count.
    """

    tasks: pd.DataFrame
    links: pd.DataFrame


def external_links(inputs: BuildInputs, tasks: pd.DataFrame, logic: ProjectLogic) -> ExternalLinks:
    """Return the other projects' side of the logic, and add the ``has_external_*`` flags to ``tasks``."""
    links_out = _links_to_other_projects(inputs, tasks)
    _add_external_flags(tasks, logic, links_out)
    is_external = logic.relationships["is_external"].astype(bool)
    return _other_side(inputs, logic.relationships[is_external], links_out, tasks)


def _links_to_other_projects(inputs: BuildInputs, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the other projects' TASKPRED rows whose predecessor is one of our activities."""
    all_relationships = inputs.all_relationships
    if all_relationships.empty or "proj_id" not in all_relationships.columns:
        return pd.DataFrame(columns=["task_id", "pred_task_id", "pred_type", "lag_hr_cnt"])
    from_other_projects = all_relationships["proj_id"] != inputs.project_id
    return all_relationships[from_other_projects & all_relationships["pred_task_id"].isin(tasks["task_id"])]


def _add_external_flags(tasks: pd.DataFrame, logic: ProjectLogic, links_out: pd.DataFrame) -> None:
    """Flag the activities linked to another project, and those where that link drives a date.

    A successor outside drives our finish when the link is FS or FF.
    """
    tasks["has_external_pred"] = tasks["task_id"].isin(logic.external_predecessors)
    tasks["has_external_succ"] = tasks["task_id"].isin(set(links_out["pred_task_id"]))
    tasks["has_external_driving_pred"] = tasks["task_id"].isin(logic.external_driving_predecessors)
    out_types = ensure_columns(links_out.copy(), ["pred_type"])["pred_type"].map(REL_TYPE)
    drives_our_finish = out_types.isin(("FS", "FF"))
    tasks["has_external_driving_succ"] = tasks["task_id"].isin(set(links_out.loc[drives_our_finish, "pred_task_id"]))


def _other_side(
    inputs: BuildInputs, links_in: pd.DataFrame, links_out: pd.DataFrame, tasks: pd.DataFrame
) -> ExternalLinks:
    """Return the other projects' activities at the end of a link, and the links, inbound first."""
    links_out = ensure_columns(links_out.copy(), ["pred_type", "lag_hr_cnt"])
    other_ids = set(links_out["task_id"]) | set(links_in["pred_task_id"])
    if not other_ids:
        no_links = pd.DataFrame(columns=["pred_code", "succ_code", "type", "lag_hr", "direction"])
        return ExternalLinks(pd.DataFrame(), no_links)
    external_tasks = _external_tasks(inputs, other_ids)
    external_code = external_tasks.set_index("task_id")["task_code"]
    inbound = _inbound_links(links_in, external_code)
    outbound = _outbound_links(inputs, links_out, tasks, external_code)
    links = pd.concat([inbound, outbound], ignore_index=True).dropna(subset=["pred_code", "succ_code"])
    return ExternalLinks(external_tasks, links)


def _external_tasks(inputs: BuildInputs, other_ids: set) -> pd.DataFrame:
    """Return the TASK rows of those ids, dates typed, each named ``[ext]<task_id>``."""
    all_tasks = inputs.all_tasks
    external_tasks = ensure_columns(
        all_tasks[all_tasks["task_id"].isin(other_ids)].copy(),
        ["task_code", "status_code", "clndr_id"] + TASK_DATE_COLS,
    )
    type_dates(external_tasks, TASK_DATE_COLS, "TASK", inputs)
    external_tasks["task_code"] = "[ext]" + external_tasks["task_id"].astype(str)
    return external_tasks


def _inbound_links(links_in: pd.DataFrame, external_code: pd.Series) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "pred_code": links_in["pred_task_id"].map(external_code),
            "succ_code": links_in["succ_code"],
            "type": links_in["type"],
            "lag_hr": links_in["lag_hr"],
            "direction": "in",
        }
    )


def _outbound_links(
    inputs: BuildInputs, links_out: pd.DataFrame, tasks: pd.DataFrame, external_code: pd.Series
) -> pd.DataFrame:
    own_code = tasks.set_index("task_id")["task_code"]
    predecessor_codes = links_out["pred_task_id"].map(own_code)
    successor_codes = links_out["task_id"].map(external_code)
    link_names = predecessor_codes.astype(str) + "->" + successor_codes.astype(str)
    return pd.DataFrame(
        {
            "pred_code": predecessor_codes,
            "succ_code": successor_codes,
            "type": links_out["pred_type"].map(REL_TYPE).fillna(links_out["pred_type"]),
            "lag_hr": lag_hours(links_out["lag_hr_cnt"], link_names, inputs),
            "direction": "out",
        }
    )
