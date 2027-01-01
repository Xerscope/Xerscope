"""What one recalculation works on: the activities, their links and resources, and the date it starts from.

``Recalculation`` reads the snapshot once; the passes (``forward``, ``backward``, ``floats``...) are functions
that take it and write their dates on its activities.
"""

from __future__ import annotations

import pandas as pd

from .....xer import Snapshot
from .....xer.calendar import TimeAxis, WorkCalendar
from .....xer.model import axis_date_range
from ...resource_placement import Assignment
from ..errors import MAX_HOURS, ScheduleError, is_bounded
from ..options import Options
from ..results import Schedule
from .activity import TASK_COLUMNS, Activity, Dates, Link, read_activity
from .graph import LinkRow, read_links, topological_order
from .lags import lag_left

ALL_HOURS = WorkCalendar("__24h__", "24 hours", 24.0, (((0, 1440),),) * 7, {}, from_data=False)


class CalendarAxes:
    """One time axis per calendar, built once, over the range of dates of the schedule."""

    def __init__(self, snapshot: Snapshot, first, last):
        """Keep the range; each axis is built when first asked for."""
        self.snapshot, self.first, self.last = snapshot, first, last
        self._axes: dict[str, TimeAxis] = {}
        self._periods: dict[TimeAxis, int] = {}  # shared by the axes: their periods are bounded together

    def __getitem__(self, calendar: WorkCalendar) -> TimeAxis:
        """Return the axis of a calendar."""
        key = calendar.clndr_id or "__default__"
        if key not in self._axes:
            self._axes[key] = TimeAxis(calendar, self.first, self.last, self._periods)
        return self._axes[key]

    def of(self, clndr_id: str) -> TimeAxis:
        """Return the axis of the calendar a file names by its id."""
        return self[self.snapshot.calendar(clndr_id)]


class Recalculation:
    """The state of one recalculation: read here, then dated pass by pass (``engine.run_all_passes``)."""

    def __init__(
        self, snapshot: Snapshot, extra_hours: dict[str, float], options: Options, base: Schedule | None = None
    ):
        """Read the snapshot, in the order that says first what is wrong first: the dates, the links, the durations."""
        self.snapshot, self.options, self.base = snapshot, options, base
        self.is_retained_logic = options.progressed == "retained_logic"
        self.is_progress_override = options.progressed == "progress_override"
        self.is_actual_dates = options.progressed == "actual_dates"
        self.warnings: list[str] = []
        self.data_date = _first_date_to_schedule(snapshot, self.warnings)
        self.axes = CalendarAxes(snapshot, *axis_date_range(snapshot))

        tasks = snapshot.by_code
        is_loe: dict[str, bool] = tasks["is_loe"].to_dict()
        links = read_links(snapshot, is_loe, self.warnings)
        scheduled = [code for code in tasks.index if not is_loe[code]]
        between_scheduled = [link for link in links if not is_loe[link.predecessor] and not is_loe[link.successor]]
        order = topological_order(scheduled, between_scheduled)

        rows = tasks[[column for column in TASK_COLUMNS if column in tasks]].to_dict("index")
        self.activities: dict[str, Activity] = {
            code: read_activity(code, row, self.axes.of(row["clndr_id"]), is_loe[code]) for code, row in rows.items()
        }
        self.scheduled = [self.activities[code] for code in scheduled]  # all but the levels of effort, in file order
        self.levels_of_effort = [activity for activity in self.activities.values() if activity.is_loe]
        self.order = [self.activities[code] for code in order]  # each after all its predecessors
        self.links = self._connect(links)  # between two scheduled activities, in file order
        self._read_durations(extra_hours)
        self._read_expected_finishes()
        self._read_assignments()

        self.finish: pd.Timestamp | None = None  # latest early finish, set by the forward pass
        self.assignment_early: dict[str, Dates] = {}  # taskrsrc_id -> start, finish
        self.assignment_late: dict[str, Dates] = {}
        self.assignment_minutes: dict[str, float] = {}  # taskrsrc_id -> remaining minutes as placed
        self.bounded_by_other_projects: set[str] = set()
        self.with_constraint_not_applied: list[str] = []  # work under way: its constraints move no early date
        self.codes_on_float_paths: set[str] | None = None  # filled by as_late_as_possible.is_on_float_paths

    # --- links -----------------------------------------------------------------------------------

    def _connect(self, rows: list[LinkRow]) -> list[Link]:
        """Hang each link on its two activities, or on the level of effort alone when it has one.

        A level of effort drives nothing: the work it is tied to does not see it. Return the links between two
        scheduled activities.
        """
        for code in set(self.snapshot.relationships["pred_code"]) & self.activities.keys():
            self.activities[code].has_successor = True
        between_scheduled = []
        for row in rows:
            predecessor, successor = self.activities[row.predecessor], self.activities[row.successor]
            axis = self.lag_axis(predecessor, successor)
            link = Link(predecessor, successor, row.link_type, row.lag_minutes, axis)
            if not predecessor.is_loe:
                successor.predecessors.append(link)
            if not successor.is_loe:
                predecessor.successors.append(link)
            if not predecessor.is_loe and not successor.is_loe:
                between_scheduled.append(link)
        return between_scheduled

    def lag_axis(self, predecessor: Activity, successor: Activity) -> TimeAxis:
        """Return the axis of the calendar the project counts the lag of a link on."""
        calendar = self.options.lag_calendar
        if calendar == "rcal_Predecessor":
            return predecessor.axis
        if calendar == "rcal_24Hour":
            return self.axes[ALL_HOURS]
        if calendar == "rcal_ProjDefault":
            return self.axes[self.snapshot.calendar()]
        return successor.axis

    # --- durations -------------------------------------------------------------------------------

    def _read_durations(self, extra_hours: dict[str, float]) -> None:
        """Give each open activity its remaining duration, the delay asked for included."""
        self._check_remaining_durations()
        for activity in self.scheduled:
            if activity.is_finished:
                continue
            delay_hr = extra_hours.get(activity.code, 0.0)
            activity.delay_minutes = delay_hr * 60
            activity.file_minutes = activity.remaining_hr * 60 + activity.delay_minutes
            if self.base is not None and activity.code in extra_hours:
                _delay_from(self.base, activity)

    def _check_remaining_durations(self) -> None:
        """Refuse a remaining duration the engine cannot place; warn of the negative ones, read as 0.

        The model clamps both on load; this keeps the engine safe on a snapshot built another way.
        """
        hours = self.snapshot.by_code.get("remain_drtn_hr_cnt", pd.Series(dtype=float))
        remaining = {
            activity.code: float(hours[activity.code])
            for activity in self.scheduled
            if not activity.is_finished and pd.notna(hours.get(activity.code))
        }
        unbounded = sorted(code for code, value in remaining.items() if not is_bounded(value))
        if unbounded:
            raise ScheduleError(
                f"{len(unbounded)} activities carry a remaining duration that is not finite or beyond "
                f"{MAX_HOURS:g} h: {unbounded[:8]}",
                tuple(unbounded),
            )
        negative = sorted(code for code, value in remaining.items() if value < 0)
        if negative:
            self.warnings.append(
                f"{len(negative)} activities with a negative remaining duration, read as 0: {negative[:5]}"
            )

    def _read_expected_finishes(self) -> None:
        """Keep the expected finishes in force.

        None is with the option off, on an activity delayed against another recalculation (it would absorb the
        delay), or on one As Late As Possible.
        """
        for activity in self.activities.values():
            is_set_aside = activity.is_delayed_from_base or activity.is_as_late_as_possible
            if not self.options.use_expected_finish or is_set_aside:
                activity.expected_finish = None

    # --- resources -------------------------------------------------------------------------------

    def _read_assignments(self) -> None:
        """Give each open activity its assignments, and those its dates come from when it is Resource Dependent."""
        table = self.snapshot.assignments
        self.assigned_activities: dict[str, Activity] = {}  # open assignment, in the order of the assignment table
        for code in set(table.get("task_code", [])) & self.activities.keys():
            self.activities[code].has_assignment = True
        unbounded: list[str] = []
        for row in table.itertuples(index=False) if not table.empty else []:
            activity = self.activities.get(row.task_code)
            if activity is None or activity.is_finished or activity.is_loe:
                continue
            assignment = self._read_assignment(activity, row)
            if assignment is None:
                unbounded.append(f"{activity.code}/{row.taskrsrc_id}")
                continue
            self.assigned_activities[activity.code] = activity
            activity.assignments.append(assignment)
        _refuse_unbounded_assignments(unbounded)
        self._choose_placing_assignments()

    def _read_assignment(self, activity: Activity, row) -> Assignment | None:
        """Return one assignment as the engine places it, None when its lag or its duration cannot be placed.

        It works on its resource's calendar when the activity is Resource Dependent, else on the activity's.
        Its duration is remaining units / units per hour. Without a rate, an assignment on a resource calendar
        lasts the working time between its own remaining start and finish, and only what is left of its lag
        counts (docs/cpm-evidence.md, "Assignment without a rate").
        """
        is_on_resource_calendar = activity.task_type == "TT_Rsrc" and bool(row.rsrc_clndr_id)
        axis = self.axes.of(row.rsrc_clndr_id) if is_on_resource_calendar else activity.axis
        lag_hr = _number_or_zero(row.relag_drtn_hr_cnt)
        units_per_hour = _number_or_zero(row.remain_qty_per_hr)
        lag_minutes, remaining_minutes = lag_hr * 60, None
        if units_per_hour > 0:
            remaining_minutes = _number_or_zero(row.remain_qty) / units_per_hour * 60
        elif is_on_resource_calendar:
            remaining_minutes = _minutes_between_its_dates(row, axis)
            lag_minutes = lag_left(self, activity, axis, lag_minutes)
        if not is_bounded(lag_hr) or (remaining_minutes is not None and not is_bounded(remaining_minutes / 60)):
            return None
        resource_name = str(row.rsrc_short_name or row.rsrc_name or row.rsrc_id or "")
        return Assignment(str(row.taskrsrc_id), resource_name, axis, lag_minutes, remaining_minutes, bool(row.driving))

    def _choose_placing_assignments(self) -> None:
        """Name the assignments each Resource Dependent activity is dated from: the driving ones with a duration.

        One without any is dated on its own calendar, with a warning.
        """
        lacking = []
        for activity in self.scheduled:
            if activity.task_type != "TT_Rsrc" or activity.is_finished:
                continue
            activity.placing_assignments = [
                assignment
                for assignment in activity.assignments
                if assignment.driving and assignment.duration_minutes is not None
            ]
            if not activity.placing_assignments:
                lacking.append(activity.code)
        if lacking:
            self.warnings.append(
                f"{len(lacking)} resource-dependent tasks without a driving assignment that has a "
                f"duration, scheduled on their task calendar: {lacking[:5]}"
            )


def _delay_from(base: Schedule, activity: Activity) -> None:
    """Delay an activity from the duration an expected finish set in ``base``: the delay adds to the work as placed."""
    activity.is_delayed_from_base = True
    held_hr = base.frame.at[activity.code, "rem_override_hr"]
    if pd.notna(held_hr):
        activity.file_minutes = float(held_hr) * 60 + activity.delay_minutes


def _first_date_to_schedule(snapshot: Snapshot, warnings: list[str]) -> pd.Timestamp:
    """Return the date no remaining work starts before: the data date, or the planned start when it is later.

    A project never scheduled has neither: the earliest date of its activities, with a warning.
    """
    known = [date for date in (snapshot.data_date, snapshot.planned_start) if date is not None]
    if known:
        return max(known)
    tasks = snapshot.activities
    columns = [name for name in ("act_start_date", "early_start_date", "target_start_date") if name in tasks]
    dates = pd.concat([tasks[name] for name in columns]).dropna() if columns else pd.Series(dtype="datetime64[ns]")
    if dates.empty:
        raise ScheduleError("no status date, no planned start and no task date: nothing to schedule from")
    first = dates.min()
    warnings.append(f"no status date or planned start: scheduled from the earliest task date {first:%Y-%m-%d %H:%M}")
    return first


def _number_or_zero(value) -> float:
    return float(value) if pd.notna(value) else 0.0


def _minutes_between_its_dates(row, axis: TimeAxis) -> float | None:
    """Return the working minutes between the remaining start and finish of an assignment, None without both."""
    start, finish = row.restart_date, row.reend_date
    if pd.isna(start) or pd.isna(finish) or finish <= start:
        return None
    return float(axis.between(start, finish))


def _refuse_unbounded_assignments(unbounded: list[str]) -> None:
    """Refuse the assignments the engine cannot place, listed as "Activity ID/assignment id"."""
    if unbounded:
        raise ScheduleError(
            f"{len(unbounded)} assignments carry a lag or a duration (units / units per hour) that is not "
            f"finite or beyond {MAX_HOURS:g} h: {unbounded[:8]}",
            tuple(sorted({entry.split("/")[0] for entry in unbounded})),
        )
