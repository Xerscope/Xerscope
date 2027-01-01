"""The tables of the file of one week.

Every file has PROJECT, CALENDAR, SCHEDOPTIONS, PROJWBS, RSRC, TASK, TASKPRED and TASKRSRC. The ids of
activities, links and assignments start over at another number each week (task_id 100000 in week 0,
101000 in week 1), as after a re-import.
"""

from __future__ import annotations

from typing import NamedTuple

from ..xer.calendar import clndr_data_node
from .date_texts import finish_text, start_text
from .project import (
    CALENDAR_ID,
    CREATED,
    CREW,
    HOURS_PER_DAY,
    PROJECT_CODE,
    PROJECT_ID,
    RSRC_CREW,
    RSRC_VENDOR,
    Activity,
    Days,
    Link,
)
from .task_rows import XER_TASK_FIELDS, LabourHours, task_row

# every day 08:00-16:00, written in full (P6 exports always carry the blob; without it each
# reader would guess the working week its own way)
EIGHT_TO_FOUR = clndr_data_node(0, attributes="s|08:00|f|16:00")
CALENDAR_DATA = clndr_data_node(
    "CalendarData",
    children=clndr_data_node(
        "DaysOfWeek",
        children="".join(clndr_data_node(day_number, children=EIGHT_TO_FOUR) for day_number in range(1, 8)),
    )
    + clndr_data_node("Exceptions"),
)


XER_TASKRSRC_FIELDS = [
    "taskrsrc_id",
    "task_id",
    "proj_id",
    "rsrc_id",
    "target_qty",
    "act_reg_qty",
    "remain_qty",
    "target_qty_per_hr",
    "remain_qty_per_hr",
    "rollup_dates_flag",
    "restart_date",
    "reend_date",
    "rem_late_start_date",
    "rem_late_end_date",
]


class Table(NamedTuple):
    """One table of an XER file."""

    columns: list[str]
    rows: list[list]


def weekly_tables(
    snapshot_index: int,
    wbs: list[tuple],
    activities: dict[str, Activity],
    links: list[Link],
    early: dict[str, Days],
    data_day: int,
) -> dict[str, Table]:
    """Return the tables of one weekly file, in the order the file writes them."""
    first_id = _first_id(100000, snapshot_index, len(activities))
    task_ids = {code: first_id + index for index, code in enumerate(activities)}
    task_table, hours = _task_table(snapshot_index, activities, task_ids, early, data_day)
    finish_index = max(dates.finish for dates in early.values())
    return {
        "PROJECT": _project_table(data_day, finish_index),
        **_fixed_tables(wbs),
        "TASK": task_table,
        "TASKPRED": _link_table(snapshot_index, links, task_ids),
        "TASKRSRC": _assignment_table(snapshot_index, activities, task_ids, hours),
    }


def _first_id(table_start: int, snapshot_index: int, rows: int) -> int:
    """Return the id of the first of ``rows`` rows: every weekly file has ids of its own."""
    return table_start + snapshot_index * max(1000, 10 ** len(str(rows)))


def _task_table(
    snapshot_index: int,
    activities: dict[str, Activity],
    task_ids: dict[str, int],
    early: dict[str, Days],
    data_day: int,
) -> tuple[Table, dict[str, LabourHours]]:
    """TASK, and the labour hours of each activity, which TASKRSRC writes too."""
    rows = []
    hours: dict[str, LabourHours] = {}
    for code, activity in activities.items():
        row, hours[code] = task_row(snapshot_index, task_ids[code], activity, early[code], data_day)
        rows.append(row)
    return Table(XER_TASK_FIELDS, rows), hours


def _link_table(snapshot_index: int, links: list[Link], task_ids: dict[str, int]) -> Table:
    """TASKPRED: the lags in hours."""
    columns = ["task_pred_id", "task_id", "pred_task_id", "proj_id", "pred_proj_id", "pred_type", "lag_hr_cnt"]
    first_id = _first_id(900000, snapshot_index, len(links))
    rows = [
        [
            first_id + index,
            task_ids[link.successor],
            task_ids[link.predecessor],
            PROJECT_ID,
            PROJECT_ID,
            f"PR_{link.link_type}",
            link.lag_d * HOURS_PER_DAY,
        ]
        for index, link in enumerate(links)
    ]
    return Table(columns, rows)


def _assignment_table(
    snapshot_index: int, activities: dict[str, Activity], task_ids: dict[str, int], hours: dict[str, LabourHours]
) -> Table:
    """TASKRSRC: the crew of each resourced activity, then the vendor's supply."""
    crew_rows = _crew_rows(snapshot_index, activities, task_ids, hours)
    vendor_rows = _vendor_rows(snapshot_index, task_ids)
    return Table(XER_TASKRSRC_FIELDS, crew_rows + vendor_rows)


def _crew_rows(
    snapshot_index: int, activities: dict[str, Activity], task_ids: dict[str, int], hours: dict[str, LabourHours]
) -> list[list]:
    """Units per hour = crew size, so remaining units / rate = the activity's remaining hours."""
    first_id = _first_id(800000, snapshot_index, len(task_ids))
    return [
        [
            first_id + index,
            task_ids[code],
            PROJECT_ID,
            RSRC_CREW,
            *hours[code],
            CREW[activity.wbs],
            CREW[activity.wbs],
            "Y",
            "",
            "",
            "",
            "",
        ]
        for index, (code, activity) in enumerate(activities.items())
        if activity.has_resource and activity.duration > 0
    ]


def _vendor_rows(snapshot_index: int, task_ids: dict[str, int]) -> list[list]:
    """Return the vendor's supply on the fabrication and delivery: one unit of material, no hours."""
    first_id = _first_id(890000, snapshot_index, len(task_ids))
    return [
        [first_id + index, task_ids[code], PROJECT_ID, RSRC_VENDOR, 1, 0, 1, 0, 0, "N", "", "", "", ""]
        for index, code in enumerate(("P2030", "P2040"))
        if code in task_ids
    ]


def _project_table(data_day: int, finish_index: int) -> Table:
    """PROJECT: the one project, its data date and its scheduled finish."""
    columns = [
        "proj_id",
        "proj_short_name",
        "clndr_id",
        "plan_start_date",
        "plan_end_date",
        "scd_end_date",
        "last_recalc_date",
        "add_date",
    ]
    row = [
        PROJECT_ID,
        PROJECT_CODE,
        CALENDAR_ID,
        start_text(0),
        "",
        finish_text(finish_index),
        start_text(data_day),
        CREATED,
    ]
    return Table(columns, [row])


def _fixed_tables(wbs: list[tuple]) -> dict[str, Table]:
    """Return the tables that are the same in every weekly file."""
    return {
        "CALENDAR": _calendar_table(),
        "SCHEDOPTIONS": _schedule_options_table(),
        "PROJWBS": _wbs_table(wbs),
        "RSRC": _resource_table(),
    }


def _calendar_table() -> Table:
    """CALENDAR: 7 days a week, 8 hours a day."""
    columns = [
        "clndr_id",
        "default_flag",
        "clndr_name",
        "proj_id",
        "base_clndr_id",
        "clndr_type",
        "day_hr_cnt",
        "week_hr_cnt",
        "month_hr_cnt",
        "year_hr_cnt",
        "clndr_data",
    ]
    row = [
        CALENDAR_ID,
        "Y",
        "7 jours / 8 h",
        "",
        "",
        "CA_Base",
        HOURS_PER_DAY,
        HOURS_PER_DAY * 7,
        HOURS_PER_DAY * 30,
        HOURS_PER_DAY * 365,
        CALENDAR_DATA,
    ]
    return Table(columns, [row])


def _schedule_options_table() -> Table:
    """SCHEDOPTIONS: P6's default scheduling options, written out so every reader applies the same."""
    columns = [
        "schedoptions_id",
        "proj_id",
        "sched_retained_logic",
        "sched_progress_override",
        "sched_lag_early_start_flag",
        "sched_open_critical_flag",
        "sched_float_type",
        "sched_calendar_on_relationship_lag",
        "sched_use_expect_end_flag",
        "sched_outer_depend_type",
    ]
    return Table(columns, [["1", PROJECT_ID, "Y", "N", "Y", "N", "FT_FF", "rcal_Predecessor", "Y", "SD_Both"]])


def _wbs_table(wbs: list[tuple]) -> Table:
    """PROJWBS, numbered in the order of ``wbs``."""
    columns = ["wbs_id", "proj_id", "seq_num", "proj_node_flag", "wbs_short_name", "wbs_name", "parent_wbs_id"]
    rows = [
        [wbs_id, PROJECT_ID, number, flag, short_name, name, parent]
        for number, (wbs_id, short_name, name, parent, flag) in enumerate(wbs)
    ]
    return Table(columns, rows)


def _resource_table() -> Table:
    """RSRC: one labour crew and one material vendor."""
    rows = [
        [RSRC_CREW, "CREW", "Site crew", "RT_Labor", CALENDAR_ID],
        [RSRC_VENDOR, "VENDOR", "Vendor", "RT_Mat", CALENDAR_ID],
    ]
    return Table(["rsrc_id", "rsrc_short_name", "rsrc_name", "rsrc_type", "clndr_id"], rows)
