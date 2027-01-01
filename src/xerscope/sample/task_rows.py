"""What the TASK row of one activity says in the file of one week.

Worked example, week 0: E1010, 15 days, crew of 2 (ENG), not started: "TK_NotStart", 0 %, 120 h
remaining, 240 labour hours in budget and remaining, none actual.
"""

from __future__ import annotations

import math
from typing import NamedTuple

from .date_texts import constraint_text, date_of_finish_text, finish_text, start_text
from .project import CALENDAR_ID, CREATED, CREW, HOURS_PER_DAY, PROJECT_ID, WBS_ID, Activity, Days

XER_TASK_FIELDS = [
    "task_id",
    "proj_id",
    "wbs_id",
    "clndr_id",
    "phys_complete_pct",
    "complete_pct_type",
    "task_type",
    "duration_type",
    "status_code",
    "task_code",
    "task_name",
    "total_float_hr_cnt",
    "free_float_hr_cnt",
    "remain_drtn_hr_cnt",
    "target_drtn_hr_cnt",
    "cstr_date",
    "act_start_date",
    "act_end_date",
    "late_start_date",
    "late_end_date",
    "expect_end_date",
    "early_start_date",
    "early_end_date",
    "restart_date",
    "reend_date",
    "target_start_date",
    "target_end_date",
    "cstr_type",
    "driving_path_flag",
    "float_path",
    "create_date",
    "update_date",
    "target_work_qty",
    "act_work_qty",
    "remain_work_qty",
]


class Status(NamedTuple):
    """Where an activity stands at the data date."""

    status_code: str
    remaining_days: int
    percent: int


class LabourHours(NamedTuple):
    """The labour hours of an activity, in the order TASK and TASKRSRC write them."""

    budget_hr: int
    actual_hr: int
    remaining_hr: int


class EarlyTexts(NamedTuple):
    """Early start and finish as written."""

    start: str
    finish: str


def task_row(snapshot_index: int, task_id: int, activity: Activity, dates: Days, data_day: int) -> tuple:
    """Return one TASK row, in the order of XER_TASK_FIELDS, and the ``LabourHours`` that go with it."""
    status = _status(activity, dates, data_day)
    early = _early_texts(activity, dates, data_day)
    hours = _labour_hours(activity, status.remaining_days, data_day)
    in_progress = activity.act_start is not None and activity.act_finish is None
    row = [
        task_id,
        PROJECT_ID,
        activity.wbs_id or WBS_ID[activity.wbs],
        CALENDAR_ID,
        status.percent,
        "CP_Phys",
        activity.kind,
        "DT_FixedDUR2",
        status.status_code,
        activity.code,
        activity.name,
        "",  # total and free float, like the late dates below: written by xer_file.store_p6_dates
        "",
        status.remaining_days * HOURS_PER_DAY,
        activity.duration * HOURS_PER_DAY,
        constraint_text(activity),
        start_text(activity.act_start),
        _actual_finish_text(snapshot_index, activity, data_day),
        "",
        "",
        "",
        early.start,
        early.finish,
        start_text(data_day) if in_progress else "",
        early.finish if in_progress else "",
        start_text(activity.target.start),
        date_of_finish_text(activity.target.finish, activity.duration, activity.kind),
        activity.constraint,
        "N",  # on the Longest Path: written by xer_file.store_p6_dates for an open activity
        "",
        CREATED,
        start_text(data_day),
        *hours,
    ]
    return row, hours


def _status(activity: Activity, dates: Days, data_day: int) -> Status:
    """P6 status code, remaining days and percent complete of an activity at the data day."""
    if activity.act_finish is not None:
        return Status("TK_Complete", 0, 100)
    status_code = "TK_Active" if activity.act_start is not None else "TK_NotStart"
    return Status(status_code, _remaining_days(activity, dates, data_day), _percent_complete(activity))


def _remaining_days(activity: Activity, dates: Days, data_day: int) -> int:
    """Of an open activity: a level of effort runs to its early finish, the others have their work left."""
    if activity.kind == "TT_LOE":
        return max(0, dates.finish - data_day)
    return math.ceil(activity.remaining)


def _percent_complete(activity: Activity) -> int:
    """Return the share of the duration done: 0 before the start, never 100 while open."""
    if activity.act_start is None or not activity.duration:
        return 0
    return min(99, max(0, round(100 * (activity.duration - activity.remaining) / activity.duration)))


def _early_texts(activity: Activity, dates: Days, data_day: int) -> EarlyTexts:
    """Early start and finish as P6 writes them: actual, then remaining, then planned.

    An open finish milestone has no start of its own: it is written at its finish.
    """
    if activity.act_finish is not None:
        finish = date_of_finish_text(activity.act_finish, activity.duration, activity.kind)
        return EarlyTexts(start_text(activity.act_start), finish)
    texts = _open_early_texts(activity, dates, data_day)
    if activity.kind == "TT_FinMile":
        return EarlyTexts(texts.finish, texts.finish)
    return texts


def _open_early_texts(activity: Activity, dates: Days, data_day: int) -> EarlyTexts:
    """Return the dates from the data date when started, else the early dates."""
    if activity.act_start is not None:
        finish = date_of_finish_text(dates.finish, dates.finish - dates.start, activity.kind)
        return EarlyTexts(start_text(data_day), finish)
    return EarlyTexts(start_text(dates.start), date_of_finish_text(dates.finish, activity.duration, activity.kind))


def _actual_finish_text(snapshot_index: int, activity: Activity, data_day: int) -> str:
    """Actual finish as the file writes it; "" while the activity is open."""
    if activity.act_finish is None:
        return ""
    if snapshot_index >= 6 and activity.code == "C3010":  # injected data-quality issue
        return finish_text(data_day + 3)  # two days after the data date
    return date_of_finish_text(activity.act_finish, activity.duration, activity.kind)


def _labour_hours(activity: Activity, remaining_days: int, data_day: int) -> LabourHours:
    """Budget, actual and remaining labour hours of an activity: its crew, eight hours a day."""
    crew = CREW[activity.wbs] if activity.has_resource and activity.duration > 0 else 0
    return LabourHours(
        activity.duration * HOURS_PER_DAY * crew,
        _days_worked(activity, data_day) * HOURS_PER_DAY * crew,
        remaining_days * HOURS_PER_DAY * crew,
    )


def _days_worked(activity: Activity, data_day: int) -> int:
    """Return the days from the actual start to the data date, or to the finish if earlier."""
    if activity.act_start is None:
        return 0
    worked_until = data_day if activity.act_finish is None else min(data_day, activity.act_finish)
    return worked_until - activity.act_start
