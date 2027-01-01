"""Blocks 6, 7 and 9 of the Debug page: what the file holds, counted as it is written.

The user asks whether the file was levelled, carries costs, which tables and user defined fields it
has, and whether the assignments keep dates of their own. Two labour assignments, one starting after its
activity, give labor_assignments 2 and planned_start_later_than_activity 1.

In order: leveling and the project finish, costs, tables and fields, then the labour assignments.
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from xerscope.app.base.table_filters import as_dates
from xerscope.xer.model import Snapshot, leveled, to_number

ABSENT = "absent"

LABOR_KINDS = ("RT_Labor", "role", "")  # as xer.model.content.amounts.add_labor_units


def leveling_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return the activities the leveling load warning counts (``xer.model.leveled``)."""
    tasks = snapshot.tasks
    columns = ["task_code", "status_code", "early_start_date", "restart_date", "act_start_date"]
    return tasks.loc[leveled(tasks), columns].reset_index(drop=True)


def finish_table(snapshot: Snapshot, latest: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return PROJECT.scd_end_date against the latest activity finish, and the activities that end last."""
    project = pd.DataFrame(
        [{"scd_end_date": snapshot.scheduled_finish, "latest_activity_finish": snapshot.finish_date}]
    )
    activities = snapshot.activities[["task_code", "task_type", "status_code", "finish"]]
    return project, activities.nlargest(latest, "finish").reset_index(drop=True)


def costs_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return whether the file carries costs (P6 computes its cost SPI from them): TASKRSRC and PROJCOST.

    Per table: rows, rows whose ``target_cost`` is above 0, ``target_cost`` total, and for
    TASKRSRC the smallest and largest ``cost_per_qty``. "absent": the column is missing or blank
    on every row.
    """
    return pd.DataFrame(
        [
            {"table": "TASKRSRC", **_cost_figures(snapshot.assignments, with_rate=True)},
            {"table": "PROJCOST", **_cost_figures(snapshot.expenses, with_rate=False)},
        ]
    )


def _cost_figures(frame: pd.DataFrame, with_rate: bool) -> dict:
    """Return the cost figures of one table.

    ``with_rate``: its ``cost_per_qty`` range too (TASKRSRC has one).
    """
    cost = _numbers_of(frame, "target_cost")
    figures: dict[str, object] = {
        "rows": len(frame),
        "rows_with_cost": int((cost > 0).sum()) if len(cost) else ABSENT,
        "target_cost_total": float(cost.sum()) if len(cost) else ABSENT,
        "cost_per_qty_min": "",
        "cost_per_qty_max": "",
    }
    if with_rate:
        rate = _numbers_of(frame, "cost_per_qty")
        figures["cost_per_qty_min"] = float(rate.min()) if len(rate) else ABSENT
        figures["cost_per_qty_max"] = float(rate.max()) if len(rate) else ABSENT
    return figures


def _numbers_of(frame: pd.DataFrame, column: str) -> pd.Series:
    """Return the numbers a column holds; none when the column is missing or blank on every row."""
    return to_number(frame[column]).dropna() if column in frame.columns else pd.Series(dtype=float)


def xer_tables_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return block 09: one row per %T table of the XER read (name, rows, columns), no cell value."""
    return pd.DataFrame(
        [{"table": name, "rows": rows, "columns": cols} for name, (rows, cols) in snapshot.xer_tables.items()],
        columns=["table", "rows", "columns"],
    )


def udf_fields_table(snapshot: Snapshot, anonymous: bool = False) -> pd.DataFrame:
    """Return block 09: the user defined fields holding a value in the project read.

    ``anonymous``: without the label, a text of the file.
    """
    return snapshot.udf_fields.drop(columns="label") if anonymous else snapshot.udf_fields


def assignment_dates_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return one row of counts: do the labour assignments (TASKRSRC) carry their own dates or not.

    No code. Original Lag is TASKRSRC.target_lag_drtn_hr_cnt and Remaining Lag relag_drtn_hr_cnt
    (Oracle XER data map, TASKRSRC). "Planned start later" / "planned finish earlier": the assignment's
    Planned Start / Finish (target_*) differ from its activity's. Task dependent activities with an
    assignment on a resource calendar other than the activity's: P6 schedules those assignments on the
    activity's calendar (P6 help, "Task dependent activity"), while the planned value spreads them on
    the resource's.
    """
    assignments = _labor_assignments(snapshot)
    activities = snapshot.by_code
    counts = {
        "labor_assignments": len(assignments),
        **_lag_counts(assignments),
        **_planned_date_counts(assignments, activities),
        **_task_type_counts(assignments, activities),
    }
    return pd.DataFrame([counts])


def _labor_assignments(snapshot: Snapshot) -> pd.DataFrame:
    """Return the TASKRSRC rows of labour resources and roles."""
    assignments = snapshot.assignments
    if assignments.empty:
        return assignments
    return assignments[assignments["rsrc_type"].isin(LABOR_KINDS)]


def _lag_counts(assignments: pd.DataFrame) -> dict[str, int]:
    """Return the assignments with an Original Lag, and with a Remaining Lag."""
    original_lag_hr = _column_or(assignments, "target_lag_drtn_hr_cnt", to_number, 0.0)
    remaining_lag_hr = _column_or(assignments, "relag_drtn_hr_cnt", to_number, 0.0)
    return {
        "with_original_lag": int((original_lag_hr > 0).sum()),
        "with_remaining_lag": int((remaining_lag_hr > 0).sum()),
    }


def _planned_date_counts(assignments: pd.DataFrame, activities: pd.DataFrame) -> dict[str, int]:
    """Return the assignments without Planned dates, or planned inside their activity's."""
    activity_start = _column_or(activities, "target_start_date", as_dates, pd.NaT)
    activity_finish = _column_or(activities, "target_end_date", as_dates, pd.NaT)
    task_start = _of_own_activity(assignments, activity_start)
    task_finish = _of_own_activity(assignments, activity_finish)
    own_start = _column_or(assignments, "target_start_date", as_dates, pd.NaT)
    own_finish = _column_or(assignments, "target_end_date", as_dates, pd.NaT)
    return {
        "planned_dates_blank": int((own_start.isna() | own_finish.isna()).sum()),
        "planned_start_later_than_activity": int((own_start > task_start).sum()),
        "planned_finish_earlier_than_activity": int((own_finish < task_finish).sum()),
    }


def _task_type_counts(assignments: pd.DataFrame, activities: pd.DataFrame) -> dict[str, int]:
    """Return the task dependent activities' assignments on another calendar, and the resource dependent ones."""
    task_type = pd.Series("", index=assignments.index)
    if "task_type" in activities:
        task_type = assignments["task_code"].map(activities["task_type"])
    task_calendar = _of_own_activity(assignments, activities["clndr_id"]).fillna("").astype(str)
    resource_calendar = pd.Series("", index=assignments.index)
    if "rsrc_clndr_id" in assignments:
        resource_calendar = assignments["rsrc_clndr_id"].fillna("").astype(str)
    is_other_calendar = (resource_calendar != "") & (resource_calendar != task_calendar)
    return {
        "task_dependent_on_other_calendar": int((is_other_calendar & (task_type == "TT_Task")).sum()),
        "resource_dependent": int((task_type == "TT_Rsrc").sum()),
    }


def _of_own_activity(assignments: pd.DataFrame, values: pd.Series) -> pd.Series:
    """Return ``values``, one per activity, repeated on its assignments.

    Not ``map``: pandas cannot map onto the columns of an update without a single activity.
    """
    return values.reindex(assignments["task_code"]).set_axis(assignments.index)


def _column_or(frame: pd.DataFrame, column: str, convert: Callable[[pd.Series], pd.Series], fill: object) -> pd.Series:
    """Return the column through ``convert``; ``fill`` on every row when the frame has no such column."""
    if column in frame:
        return convert(frame[column])
    return pd.Series(fill, index=frame.index)
