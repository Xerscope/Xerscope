"""One activity and one relationship as the passes read them, with the dates each pass writes.

The passes name things in plain words (``activity.is_finished``, ``link.predecessor``); the XER's names stay
in ``read_activity``, the only place that reads an activity's row of TASK into the passes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .....xer.calendar import TimeAxis
from ...resource_placement import Assignment

Dates = tuple[pd.Timestamp, pd.Timestamp]  # start, finish
Constraint = tuple[str, pd.Timestamp]  # P6's code, date

# P6's constraint codes -> the end of the activity they hold
EARLY_CONSTRAINTS = {"CS_MSO": "start", "CS_MSOA": "start", "CS_MEO": "finish", "CS_MEOA": "finish"}  # On, On or After
LATE_CONSTRAINTS = {"CS_MSO": "start", "CS_MSOB": "start", "CS_MEO": "finish", "CS_MEOB": "finish"}  # On, On or Before
MANDATORY = {"CS_MANDSTART": "start", "CS_MANDFIN": "finish"}
AS_LATE_AS_POSSIBLE = "CS_ALAP"
# A mandatory date in the second slot, on work not started, is scheduled as a Start On / Finish On: it bounds both
# passes and pins nothing (docs/cpm-evidence.md, "Second constraint")
AS_SECOND_CONSTRAINT = {"CS_MANDSTART": "CS_MSO", "CS_MANDFIN": "CS_MEO"}


@dataclass(slots=True, eq=False)
class Link:
    """One relationship between two activities.

    FS, SS, FF, SF: the first letter names the end of the predecessor it is measured from, the second the end
    of the successor it bounds.
    """

    predecessor: Activity
    successor: Activity
    link_type: str
    lag_minutes: float
    axis: TimeAxis  # of the calendar its lag is counted on
    from_start: bool = field(init=False)  # SS, SF: measured from the predecessor's start, else from its finish
    to_start: bool = field(init=False)  # FS, SS: bounds the successor's start, else its finish

    def __post_init__(self):
        """Read the two ends the type names."""
        self.from_start = self.link_type in ("SS", "SF")
        self.to_start = self.link_type in ("FS", "SS")


@dataclass(slots=True, eq=False)
class Activity:
    """One activity: what the file says of it, then what the passes find. Compared by identity."""

    # --- from the file
    code: str
    axis: TimeAxis  # of its own calendar
    calendar_id: str
    task_type: str
    status_code: str
    is_loe: bool  # level of effort
    actual_start: pd.Timestamp | None
    actual_finish: pd.Timestamp | None
    suspend_date: pd.Timestamp | None
    resume_date: pd.Timestamp | None
    external_early_start: pd.Timestamp | None  # from a link to a project missing from the file
    external_late_finish: pd.Timestamp | None
    constraints: list[Constraint]  # with a date, as P6 schedules them (``_scheduled_constraints``)
    has_mandatory_first_constraint: bool
    is_as_late_as_possible: bool
    remaining_hr: float  # never negative; 0 when the file gives none
    expected_finish: pd.Timestamp  # None without one, or when the options, a delay or the passes set it aside
    # --- its place in the network
    predecessors: list[Link] = field(default_factory=list)
    successors: list[Link] = field(default_factory=list)
    has_successor: bool = False  # of any kind, even one the passes do not schedule
    # --- its resources
    assignments: list[Assignment] = field(default_factory=list)  # the open ones
    has_assignment: bool = False  # any row of the file, whatever its units or its resource type
    # driving assignments its dates come from; empty for work scheduled on its own calendar
    placing_assignments: list[Assignment] = field(default_factory=list)
    # --- its duration, in working minutes of its calendar
    delay_minutes: float = 0.0  # the extra duration the caller asks for
    is_delayed_from_base: bool = False  # delayed against another recalculation
    file_minutes: float = 0.0  # remaining duration of the file, the delay included
    sized_minutes: float | None = None  # remaining duration an expected finish sets in its place, without the delay
    is_expected_finish_ignored: bool = False
    # --- early dates; None until the forward pass writes them
    early_start: pd.Timestamp = None  # the actual start once started
    remaining_start: pd.Timestamp = None  # where the work left starts
    early_finish: pd.Timestamp = None
    passed_early: pd.Timestamp = None  # finished work, Retained Logic: the date its predecessors still impose
    second_placement: Dates | None = None  # see resource_work._dates_for_successors
    followed_minutes: float | None = None  # working time of the dates its successors follow
    # --- late dates; None until the backward pass writes them
    late_start: pd.Timestamp = None
    late_finish: pd.Timestamp = None
    passed_late: pd.Timestamp = None  # finished work, Retained Logic: the date its successors still impose
    # --- float
    total_float_hr: float = float("nan")
    free_float_hr: float = float("nan")
    # work As Late As Possible carried to a start limit: its opening, the working time before the move
    stretched_from: tuple[pd.Timestamp, float] | None = None

    @property
    def is_finished(self) -> bool:
        """Tell whether the activity is complete."""
        return self.status_code == "TK_Complete"

    @property
    def is_under_way(self) -> bool:
        """Tell whether the activity has started and is not complete."""
        return self.status_code == "TK_Active"

    @property
    def is_not_started(self) -> bool:
        """Tell whether the activity is still to start."""
        return self.status_code == "TK_NotStart"

    @property
    def is_start_milestone(self) -> bool:
        """Tell whether the activity is a start milestone."""
        return self.task_type in ("TT_Mile", "TT_StartMile")

    @property
    def is_finish_milestone(self) -> bool:
        """Tell whether the activity is a finish milestone."""
        return self.task_type == "TT_FinMile"

    @property
    def is_milestone(self) -> bool:
        """Tell whether the activity is a start or a finish milestone."""
        return self.is_start_milestone or self.is_finish_milestone

    @property
    def is_placed_by_resources(self) -> bool:
        """Tell whether the dates come from the calendars of driving assignments (type Resource Dependent)."""
        return bool(self.placing_assignments)

    @property
    def remaining_minutes(self) -> float:
        """Remaining duration in working minutes: the file's, or the one an expected finish sets."""
        return self.file_minutes if self.sized_minutes is None else self.sized_minutes + self.delay_minutes

    @property
    def mandatory_start(self) -> pd.Timestamp | None:
        """The date a Mandatory Start pins the activity to; None once it is under way."""
        return self._pinned_date("CS_MANDSTART")

    @property
    def mandatory_finish(self) -> pd.Timestamp | None:
        """The date a Mandatory Finish pins the activity to; None once it is under way."""
        return self._pinned_date("CS_MANDFIN")

    def _pinned_date(self, mandatory: str) -> pd.Timestamp | None:
        if self.is_under_way:
            return None
        return next((date for constraint, date in self.constraints if constraint == mandatory), None)


# The columns ``read_activity`` reads. Only these go into each row: converting every column of TASK added about
# a fifth to the time of a recalculation
TASK_COLUMNS = [
    "task_type",
    "status_code",
    "clndr_id",
    "remain_drtn_hr_cnt",
    "act_start_date",
    "act_end_date",
    "suspend_date",
    "resume_date",
    "external_early_start_date",
    "external_late_end_date",
    "cstr_type",
    "cstr_date",
    "cstr_type2",
    "cstr_date2",
    "expect_end_date",
]


def read_activity(code: str, row: dict, axis: TimeAxis, is_loe: bool) -> Activity:
    """Read one activity from its row of the TASK table."""
    remaining_hr = row.get("remain_drtn_hr_cnt", 0.0)
    return Activity(
        code=code,
        axis=axis,
        calendar_id=row["clndr_id"],
        task_type=row["task_type"],
        status_code=row["status_code"],
        is_loe=is_loe,
        actual_start=date_or_none(row.get("act_start_date")),
        actual_finish=date_or_none(row.get("act_end_date")),
        suspend_date=date_or_none(row.get("suspend_date")),
        resume_date=date_or_none(row.get("resume_date")),
        external_early_start=date_or_none(row.get("external_early_start_date")),
        external_late_finish=date_or_none(row.get("external_late_end_date")),
        constraints=_scheduled_constraints(row),
        has_mandatory_first_constraint=row.get("cstr_type") in MANDATORY and pd.notna(row.get("cstr_date")),
        is_as_late_as_possible=AS_LATE_AS_POSSIBLE in (row.get("cstr_type"), row.get("cstr_type2")),
        remaining_hr=0.0 if pd.isna(remaining_hr) else max(0.0, float(remaining_hr)),
        expected_finish=date_or_none(row.get("expect_end_date")),
    )


def date_or_none(value) -> pd.Timestamp | None:
    """Return a date of the file, None where it gives none."""
    return None if value is None or pd.isna(value) else pd.Timestamp(value)


def _scheduled_constraints(row: dict) -> list[Constraint]:
    """Return the dated constraints of an activity, first slot first, as P6 schedules them.

    A constraint on the end a milestone does not have is left out: a finish constraint on a start milestone, a
    start constraint on a finish milestone. P6's dialog refuses them, an import keeps them.
    """
    second = row.get("cstr_type2", "")
    if row["status_code"] == "TK_NotStart":
        second = AS_SECOND_CONSTRAINT.get(second, second)
    slots = ((row.get("cstr_type"), row.get("cstr_date")), (second, row.get("cstr_date2")))
    return [
        (constraint, pd.Timestamp(date))
        for constraint, date in slots
        if constraint and isinstance(constraint, str) and constraint != AS_LATE_AS_POSSIBLE and pd.notna(date)
        if not _is_on_missing_end(constraint, row["task_type"])
    ]


def _is_on_missing_end(constraint: str, task_type: str) -> bool:
    held_end = {**EARLY_CONSTRAINTS, **LATE_CONSTRAINTS, **MANDATORY}.get(constraint)
    if task_type in ("TT_Mile", "TT_StartMile"):
        return held_end == "finish"
    return task_type == "TT_FinMile" and held_end == "start"
