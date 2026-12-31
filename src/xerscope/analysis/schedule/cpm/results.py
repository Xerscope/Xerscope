"""What a recalculation returns: ``Schedule``, and the tables it holds."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import pandas as pd

from ..resource_placement import Assignment, finish_run_from, lagged_start, shift
from .options import Options

if TYPE_CHECKING:
    from .network.activity import Activity
    from .network.recalculation import Recalculation

RESULT_COLS = [
    "task_code",
    "status_code",
    "es",
    "ef",
    "remaining_start",
    "ls",
    "lf",
    "tf_hr",
    "ff_hr",
    "resource_dependent",
    "longest_path",
    "rem_override_hr",
]
LINK_COLS = ["pred_code", "succ_code", "type", "driving"]
ASSIGNMENT_COLS = ["taskrsrc_id", "task_code", "rsrc", "driving", "restart", "reend", "rem_late_start", "rem_late_end"]


@dataclass(frozen=True)
class Schedule:
    """One recalculation.

    Every caller gets its own copy, so an edit by one never reaches another nor the result held on the snapshot.
    """

    frame: pd.DataFrame  # index task_code: RESULT_COLS (es, ef, ls, lf, tf_hr, ff_hr, rem_override_hr, ...)
    finish: pd.Timestamp | None  # latest early finish of the activities, As Late As Possible moves included
    options: Options
    warnings: list[str] = field(default_factory=list)
    assignments: pd.DataFrame = field(default_factory=pd.DataFrame)  # ASSIGNMENT_COLS, one row per open assignment
    assignment_minutes: dict[str, float] = field(default_factory=dict)  # taskrsrc_id -> remaining minutes as placed
    # LINK_COLS, on the plain recalculation only: a delayed one, or one with other options, does not need them
    links: pd.DataFrame = field(default_factory=pd.DataFrame)
    plain: bool = False  # the file's options and no delay: the one held on the snapshot

    def copy(self) -> Schedule:
        """Return the same results in tables of their own."""
        return replace(
            self,
            frame=self.frame.copy(),
            warnings=list(self.warnings),
            assignments=self.assignments.copy(),
            assignment_minutes=dict(self.assignment_minutes),
            links=self.links.copy(),
        )


def dates_table(run: Recalculation, longest_path: set[str]) -> pd.DataFrame:
    """Return the dates and the floats of every activity (RESULT_COLS), in file order.

    ``rem_override_hr``: the remaining hours an expected finish set in place of the file's. Finished work has
    no float.
    """
    rows = [
        (
            activity.code,
            activity.status_code,
            activity.early_start,
            activity.early_finish,
            activity.remaining_start,
            activity.late_start,
            activity.late_finish,
            activity.total_float_hr,
            activity.free_float_hr,
            activity.is_placed_by_resources,
            activity.code in longest_path,
            _sized_hours(activity),
        )
        for activity in run.activities.values()
    ]
    return pd.DataFrame(rows, columns=RESULT_COLS).set_index("task_code")


def early_dates_table(run: Recalculation) -> pd.DataFrame:
    """Return the early dates of the scheduled activities, those of the forward pass alone."""
    rows = [
        (activity.code, activity.early_start, activity.early_finish, _sized_hours(activity))
        for activity in run.scheduled
    ]
    return pd.DataFrame(rows, columns=["task_code", "es", "ef", "rem_override_hr"]).set_index("task_code")


def _sized_hours(activity: Activity) -> float:
    return float("nan") if activity.sized_minutes is None else activity.sized_minutes / 60


# --- assignments ----------------------------------------------------------------------------------------------


def assignments_table(run: Recalculation) -> pd.DataFrame:
    """Return the remaining early and late dates of every open assignment (ASSIGNMENT_COLS)."""
    rows = [
        (assignment.taskrsrc_id, activity.code, assignment.rsrc, assignment.driving)
        + _assignment_dates(run, activity, assignment)
        for activity in run.assigned_activities.values()
        for assignment in activity.assignments
    ]
    return pd.DataFrame(rows, columns=ASSIGNMENT_COLS)


def _assignment_dates(run: Recalculation, activity: Activity, assignment: Assignment) -> tuple:
    """Return the early start and finish, then the late ones: as the passes placed them, else from the activity."""
    if assignment.taskrsrc_id not in run.assignment_early:
        return _dates_from_activity(activity, assignment)
    late_dates = run.assignment_late.get(assignment.taskrsrc_id, (None, None))
    return run.assignment_early[assignment.taskrsrc_id] + late_dates


def _dates_from_activity(activity: Activity, assignment: Assignment) -> tuple:
    """Return the dates an assignment takes from its activity: its starts plus the lag, for its own duration.

    For the activity's duration when it has none.
    """
    minutes = assignment.duration_minutes
    if minutes is None:
        minutes = activity.remaining_minutes
    start = lagged_start(assignment, activity.remaining_start)
    late_start = shift(assignment.axis, activity.late_start, assignment.lag_minutes)
    if minutes:  # with no work left it stays at the close, as the activity does
        late_start = assignment.axis.snap_start(late_start)
    return (
        start,
        finish_run_from(assignment, start, minutes),
        late_start,
        finish_run_from(assignment, late_start, minutes),
    )
