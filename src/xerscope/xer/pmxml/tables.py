"""The XER tables of one baseline, row by row, from the elements of its document."""

from __future__ import annotations

import xml.etree.ElementTree as ET  # nosec B405 - the type of an element; nothing is parsed here
from functools import partial

from ..parser import XerError
from .calendars import calendar_rows
from .fields import field_text, xer_date, xer_percent

ACTIVITY_STATUS = {"Not Started": "TK_NotStart", "In Progress": "TK_Active", "Completed": "TK_Complete"}
ACTIVITY_TYPE = {
    "Task Dependent": "TT_Task",
    "Resource Dependent": "TT_Rsrc",
    "Level of Effort": "TT_LOE",
    "Start Milestone": "TT_Mile",
    "Finish Milestone": "TT_FinMile",
    "WBS Summary": "TT_WBS",
}
PERCENT_COMPLETE_TYPE = {"Physical": "CP_Phys", "Duration": "CP_Drtn", "Units": "CP_Units"}
CONSTRAINT_TYPE = {
    "Start On": "CS_MSO",
    "Start On or Before": "CS_MSOB",
    "Start On or After": "CS_MSOA",
    "Finish On": "CS_MEO",
    "Finish On or Before": "CS_MEOB",
    "Finish On or After": "CS_MEOA",
    "As Late As Possible": "CS_ALAP",
    "Mandatory Start": "CS_MANDSTART",
    "Mandatory Finish": "CS_MANDFIN",
}
RELATIONSHIP_TYPE = {
    "Finish to Start": "PR_FS",
    "Finish to Finish": "PR_FF",
    "Start to Start": "PR_SS",
    "Start to Finish": "PR_SF",
}
RESOURCE_TYPE = {"Labor": "RT_Labor", "Nonlabor": "RT_Equip", "Material": "RT_Mat"}


def baseline_tables(root: ET.Element, namespace: str, proj_id: str, source: str) -> dict[str, list[dict]]:
    """Return the rows of each XER table of the one baseline of the document, ``proj_id`` its ObjectId.

    A value P6 would not write raises ``XerError``.
    """
    project = next(root.iter(namespace + "BaselineProject"))  # the only one of the document
    project_rows, wbs_rows = _project_and_wbs_rows(project, namespace, proj_id)
    project_node_id = wbs_rows[0]["wbs_id"]
    try:  # a percentage or a date P6 would not write: the load contract lets only XerError out
        tasks = [
            _task_row(activity, namespace, proj_id, project_node_id)
            for activity in project.findall(namespace + "Activity")
        ]
        calendars = calendar_rows(root, namespace)
    except ValueError as error:
        raise XerError(f"{source}: unreadable value in P6 XML ({error})") from error
    return {
        "PROJECT": project_rows,
        "PROJWBS": wbs_rows,
        "TASK": tasks,
        "TASKPRED": _link_rows(project, namespace, proj_id),
        "TASKRSRC": _assignment_rows(project, namespace, proj_id),
        "PROJCOST": _expense_rows(project, namespace, proj_id),
        "CALENDAR": calendars,
        "RSRC": _resource_rows(root, namespace),
    }


def _project_and_wbs_rows(project: ET.Element, namespace: str, proj_id: str) -> tuple[list[dict], list[dict]]:
    """Return PROJECT and PROJWBS: the project node first (its code and name), then each WBS element."""
    project_node_id = field_text(project, namespace, "WBSObjectId") or f"node-{proj_id}"
    project_node_row = {
        "wbs_id": project_node_id,
        "proj_id": proj_id,
        "parent_wbs_id": "",
        "proj_node_flag": "Y",
        "wbs_short_name": field_text(project, namespace, "Id"),
        "wbs_name": field_text(project, namespace, "Name"),
        "seq_num": "0",
    }
    wbs_rows = [_wbs_row(wbs, namespace, proj_id, project_node_id) for wbs in project.findall(namespace + "WBS")]
    return [_project_row(project, namespace, proj_id)], [project_node_row, *wbs_rows]


def _project_row(project: ET.Element, namespace: str, proj_id: str) -> dict:
    """Return the PROJECT row of the baseline; it names no Project Baseline of its own."""
    text_of = partial(field_text, project, namespace)
    return {
        "proj_id": proj_id,
        "proj_short_name": text_of("Id"),
        "last_recalc_date": xer_date(text_of("DataDate")),
        "plan_start_date": xer_date(text_of("PlannedStartDate")),
        "scd_end_date": xer_date(text_of("ScheduledFinishDate")),
        "clndr_id": text_of("ActivityDefaultCalendarObjectId"),
        "orig_proj_id": text_of("OriginalProjectObjectId"),
        "sum_base_proj_id": "",
        # BaselineProject.LastBaselineUpdateDate, "the date this project baseline was last changed by Baseline
        # Update" (P6 EPPM REST and Web Services references): the XER's last_baseline_update_date
        "last_baseline_update_date": xer_date(text_of("LastBaselineUpdateDate")),
    }


def _wbs_row(wbs: ET.Element, namespace: str, proj_id: str, project_node_id: str) -> dict:
    """Return the PROJWBS row of one WBS element; without a parent it hangs under the project node."""
    text_of = partial(field_text, wbs, namespace)
    return {
        "wbs_id": text_of("ObjectId"),
        "proj_id": proj_id,
        "parent_wbs_id": text_of("ParentObjectId") or project_node_id,
        "proj_node_flag": "N",
        "wbs_short_name": text_of("Code"),
        "wbs_name": text_of("Name"),
        "seq_num": text_of("SequenceNumber") or "0",
    }


def _task_row(activity: ET.Element, namespace: str, proj_id: str, project_node_id: str) -> dict:
    """Return the TASK row of one activity."""
    text_of = partial(field_text, activity, namespace)  # text_of("Id"): the text of one field of the activity
    return {
        "task_id": text_of("ObjectId"),
        "proj_id": proj_id,
        "wbs_id": text_of("WBSObjectId") or project_node_id,
        "clndr_id": text_of("CalendarObjectId"),
        "task_code": text_of("Id"),
        "task_name": text_of("Name"),
        "task_type": ACTIVITY_TYPE.get(text_of("Type"), text_of("Type")),
        "status_code": ACTIVITY_STATUS.get(text_of("Status"), text_of("Status")),
        # a name with no XER code is passed on, for the model to say it
        "complete_pct_type": PERCENT_COMPLETE_TYPE.get(text_of("PercentCompleteType"), text_of("PercentCompleteType")),
        "phys_complete_pct": xer_percent(text_of("PhysicalPercentComplete")),
        **_task_quantities(text_of),
        **_task_dates(text_of),
        "cstr_type": CONSTRAINT_TYPE.get(text_of("PrimaryConstraintType"), ""),
        "cstr_date": xer_date(text_of("PrimaryConstraintDate")),
        "cstr_type2": CONSTRAINT_TYPE.get(text_of("SecondaryConstraintType"), ""),
        "cstr_date2": xer_date(text_of("SecondaryConstraintDate")),
        "suspend_date": xer_date(text_of("SuspendDate")),
        "resume_date": xer_date(text_of("ResumeDate")),
        "guid": "",  # the XML writes {8-4-4-4-12}, the XER another encoding: not compared
    }


def _task_quantities(text_of: partial) -> dict:
    """Return the durations and the units of an activity, all in hours."""
    return {
        "target_drtn_hr_cnt": text_of("PlannedDuration"),
        "remain_drtn_hr_cnt": text_of("RemainingDuration"),
        "target_work_qty": text_of("PlannedLaborUnits"),
        "act_work_qty": text_of("ActualLaborUnits"),
        "remain_work_qty": text_of("RemainingLaborUnits"),
        "target_equip_qty": text_of("PlannedNonLaborUnits"),
        "act_equip_qty": text_of("ActualNonLaborUnits"),
        "remain_equip_qty": text_of("RemainingNonLaborUnits"),
    }


def _task_dates(text_of: partial) -> dict:
    """Return the planned, actual, early, late and expected dates of an activity.

    The early dates are the remaining early ones, else the activity's StartDate and FinishDate.
    """
    return {
        "target_start_date": xer_date(text_of("PlannedStartDate")),
        "target_end_date": xer_date(text_of("PlannedFinishDate")),
        "act_start_date": xer_date(text_of("ActualStartDate")),
        "act_end_date": xer_date(text_of("ActualFinishDate")),
        "early_start_date": xer_date(text_of("RemainingEarlyStartDate") or text_of("StartDate")),
        "early_end_date": xer_date(text_of("RemainingEarlyFinishDate") or text_of("FinishDate")),
        "restart_date": xer_date(text_of("RemainingEarlyStartDate")),
        "reend_date": xer_date(text_of("RemainingEarlyFinishDate")),
        "late_start_date": xer_date(text_of("RemainingLateStartDate")),
        "late_end_date": xer_date(text_of("RemainingLateFinishDate")),
        "expect_end_date": xer_date(text_of("ExpectedFinishDate")),
    }


def _link_rows(project: ET.Element, namespace: str, proj_id: str) -> list[dict]:
    """Return TASKPRED: a link that names no project is of the baseline's own."""
    rows = []
    for relationship in project.findall(namespace + "Relationship"):
        text_of = partial(field_text, relationship, namespace)
        rows.append(
            {
                "task_pred_id": text_of("ObjectId"),
                "task_id": text_of("SuccessorActivityObjectId"),
                "pred_task_id": text_of("PredecessorActivityObjectId"),
                "proj_id": text_of("SuccessorProjectObjectId") or proj_id,
                "pred_proj_id": text_of("PredecessorProjectObjectId") or proj_id,
                "pred_type": RELATIONSHIP_TYPE.get(text_of("Type"), text_of("Type")),
                "lag_hr_cnt": text_of("Lag") or "0",
            }
        )
    return rows


def _assignment_rows(project: ET.Element, namespace: str, proj_id: str) -> list[dict]:
    """Return TASKRSRC: one row per resource assignment of the baseline."""
    return [
        _assignment_row(assignment, namespace, proj_id)
        for assignment in project.findall(namespace + "ResourceAssignment")
    ]


def _assignment_row(assignment: ET.Element, namespace: str, proj_id: str) -> dict:
    """Return the TASKRSRC row of one assignment; without a resource type or a resource it is a role's."""
    text_of = partial(field_text, assignment, namespace)
    fallback_type = "role" if not text_of("ResourceObjectId") else ""
    return {
        "taskrsrc_id": text_of("ObjectId"),
        "task_id": text_of("ActivityObjectId"),
        "proj_id": proj_id,
        "rsrc_id": text_of("ResourceObjectId"),
        "role_id": text_of("RoleObjectId"),
        "rsrc_type": RESOURCE_TYPE.get(text_of("ResourceType"), fallback_type),
        "target_qty": text_of("PlannedUnits"),
        "target_cost": text_of("PlannedCost"),
        "act_reg_qty": text_of("ActualRegularUnits"),
        "act_ot_qty": text_of("ActualOvertimeUnits"),
        "remain_qty": text_of("RemainingUnits"),
        "target_qty_per_hr": text_of("PlannedUnitsPerTime"),
        "remain_qty_per_hr": text_of("RemainingUnitsPerTime"),
        "target_lag_drtn_hr_cnt": text_of("PlannedLag"),
        "relag_drtn_hr_cnt": text_of("RemainingLag"),
        **_assignment_dates(text_of),
        "curv_id": text_of("ResourceCurveObjectId"),
    }


def _assignment_dates(text_of: partial) -> dict:
    """Return the planned, actual and remaining dates of an assignment."""
    return {
        "target_start_date": xer_date(text_of("PlannedStartDate")),
        "target_end_date": xer_date(text_of("PlannedFinishDate")),
        "act_start_date": xer_date(text_of("ActualStartDate")),
        "act_end_date": xer_date(text_of("ActualFinishDate")),
        "restart_date": xer_date(text_of("RemainingStartDate")),
        "reend_date": xer_date(text_of("RemainingFinishDate")),
    }


def _expense_rows(project: ET.Element, namespace: str, proj_id: str) -> list[dict]:
    """Return PROJCOST: one row per activity expense of the baseline."""
    rows = []
    for expense in project.findall(namespace + "ActivityExpense"):
        text_of = partial(field_text, expense, namespace)
        rows.append(
            {
                "cost_item_id": text_of("ObjectId"),
                "task_id": text_of("ActivityObjectId"),
                "proj_id": proj_id,
                "target_cost": text_of("PlannedCost"),
                "act_cost": text_of("ActualCost"),
                "remain_cost": text_of("RemainingCost"),
            }
        )
    return rows


def _resource_rows(root: ET.Element, namespace: str) -> list[dict]:
    """Return RSRC: the resources are of the file, the baselines share them."""
    rows = []
    for resource in root.findall(namespace + "Resource"):
        text_of = partial(field_text, resource, namespace)
        rows.append(
            {
                "rsrc_id": text_of("ObjectId"),
                "rsrc_short_name": text_of("Id"),
                "rsrc_name": text_of("Name"),
                "rsrc_type": RESOURCE_TYPE.get(text_of("ResourceType"), ""),
                "clndr_id": text_of("CalendarObjectId"),
            }
        )
    return rows
