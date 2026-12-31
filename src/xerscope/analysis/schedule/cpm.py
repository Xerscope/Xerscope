"""Critical path method, as Primavera P6 (Professional 23.12 / 24) schedules a project.

Every date is computed on the activity's own calendar to the minute (``TimeAxis``), with
P6's conventions: a start is the beginning of a working period, a finish the end of one,
so a 1-day task starting Monday 08:00 finishes Monday 17:00 and its FS successor starts
Tuesday 08:00.

Forward pass (early dates), in topological order, for each open activity:

- start  >= data date; suspended work: start >= resume date
- FS: start  >= pred finish + lag        SS: start  >= pred start + lag
- FF: finish >= pred finish + lag        SF: finish >= pred start + lag
- lag counted on the calendar the project names (successor by default, predecessor, 24 h,
  project default)
- SS / SF lag of a started predecessor, option "Calculate start-to-start lag from": Early
  Start (default) = the predecessor's remaining early start + the lag not yet expired
  (expired = working time from its actual start to the data date, less the time it sat
  suspended); Actual Start = its actual start + the full lag (a finished predecessor's
  too) + the time it sat suspended (``lag_with_suspension``)
- constraints: start on / on or after -> start >= date; finish on / on or after -> finish
  >= date; a primary mandatory start / finish pins the date whatever the logic, except that
  the early dates never fall before the data date; in the second slot it bounds as a start
  on / finish on (``second_constraint_type``); a constraint of the wrong kind on a milestone
  (finish constraint on a start milestone) is ignored
- in progress: actual start kept; the remaining duration starts at the data date, after
  open predecessors too under Retained Logic (P6 default) and Actual Dates; under Progress
  Override its start is an actual, so FS / SS predecessors no longer bound it while FF / SF
  predecessors still bound its finish
- expected finish (option on): the early finish, or the early start when it falls before
  it (remaining 0); an FF / SF bound later than that wins; ALAP ignores it (``expected_finish``);
  work with an assignment ignores one that leaves no working time (``set_aside_ignored_expected_finish``);
  an unstarted milestone sits at the later of its logic and it, its remaining staying 0
  (``milestone_expected_finish``)
- finished, under Retained Logic: logic passes through it (out-of-sequence progress, see
  ``pred_bounds``)
- finish = start + remaining duration (minutes of the activity's calendar)
- resource dependent: the bound is taken on the activity's calendar, each driving
  assignment is placed from it on its resource's calendar (+ assignment lag, duration =
  remaining units / units per hour, or its remaining window without a rate), the activity
  starts at the earliest assignment start on its own calendar and the assignments run
  forward from there (``rsrc_early``)

Backward pass (late dates), in reverse order: the same relationships mirrored (an SS/SF lag that has
partly expired in the forward pass is shortened the same way, but the time a predecessor sat
suspended counts as expired here), started from the project's "must finish by" date when it has one
(else the latest early finish), open ends there too (or at their own early finish if the project
makes open ends critical), and no late finish after it; a finished successor passes back the late
date its own successors give it, less the full FS / FF lag or the unexpired SS / SF lag (between two
finished activities only the carried date; a lag still running there is open, docs/cpm.md); under
Progress Override FS / SS links into a started successor bind nothing (its start is an actual), FF /
SF links still do; start on / on or before -> late start <= date (on resource-dependent work not
started they and a mandatory start pin a late finish, ``resource_pin_finish``); finish on / on or
before -> late finish <= date; mandatory dates pinned. Under Actual Dates, a started successor
bounds its predecessors by its actual dates (out-of-sequence progress gives negative float, as
Oracle warns).

Float, in working hours of the activity's calendar: total = late - early finish (P6
option "finish float", default), or start, or the smaller of the two (``FLOAT_TYPE``);
free = time to the earliest successor constraint (under Progress Override, work under way
runs past its own SS / SF links and past finished successors). As-late-as-possible
activities then move right by their free float. Level-of-effort activities run from the
earliest date their start-type links give (SS / FS predecessors, SS / SF successors) to
the latest their finish-type links give (FF / SF predecessors, FF / FS successors), their
late dates the same way from their links' late dates; they drive nothing.

Validated against P6's own output: the P6 Professional 23.12.1 held-out corpus
(tests/test_p6_heldout.py, which names the corpus activity each rule above was taken from)
and four real exports whose every stored date the engine reproduces (tests/test_cpm.py).
MPXJ's PrimaveraScheduler is a second opinion only (crosscheck.P6_SETTLED, UNRESOLVED).
See docs/cpm.md.

Not modelled (reported in ``warnings``): leveling, multiple float paths. Links to other projects
in the file are not used as logic; those to projects not in the file are honoured through the stored
external early start and late finish, unless "Ignore relationships to and from other projects" is set.
"""

from __future__ import annotations

import functools
import math
import re
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, fields, replace

import pandas as pd
from pandas.errors import OutOfBoundsDatetime

from ...xer import Snapshot
from ...xer.calendar import TimeAxis, WorkCalendar, hours_to_days
from ...xer.model import CONSTRAINT, axis_date_range
from .resource_placement import (
    Assignment,
    finish_run_from,
    lagged_start,
    place_backward,
    place_forward,
    shift,
    start_printed_at_bound,
)

START_LIKE = {"CS_MSO": "start", "CS_MSOA": "start", "CS_MEO": "finish", "CS_MEOA": "finish"}  # forward
LATE_LIKE = {"CS_MSO": "start", "CS_MSOB": "start", "CS_MEO": "finish", "CS_MEOB": "finish"}  # backward
MANDATORY = {"CS_MANDSTART": "start", "CS_MANDFIN": "finish"}
HOLDING_A_FINISH = ("CS_MEO", "CS_MEOA", "CS_MANDFIN")  # the constraints that keep a finish late
# What a mandatory date in the second slot is scheduled as: it bounds both passes and pins nothing
AS_SECOND_CONSTRAINT = {"CS_MANDSTART": "CS_MSO", "CS_MANDFIN": "CS_MEO"}
# On work under way, one of these in either slot removes both constraints from the backward pass
DROPS_LATE_SIDE_UNDER_WAY = ("CS_MSOB", "CS_MANDSTART", "CS_MANDFIN")
PROGRESSED = ("retained_logic", "progress_override", "actual_dates")
H24 = WorkCalendar("__24h__", "24 hours", 24.0, (((0, 1440),),) * 7, {}, from_data=False)
LINK_TYPES = ("FS", "SS", "FF", "SF")
# The end of a level of effort each relationship ties: its start through these, its finish through the others
# (Boyle, "constructing LOE activities in P6").
LOE_START_FROM_PREDECESSOR = ("SS", "FS")
LOE_START_FROM_SUCCESSOR = ("SS", "SF")
# Longest remaining duration, lag, assignment duration or asked delay the engine schedules, in hours
# (114 years of 24 h days). Beyond it, or non-finite, the value is refused as a ScheduleError before the passes
# run; a bounded value that still lands past year 2262 (pandas' limit) on a sparse calendar is
# translated to the same error in _schedule. The model clamps such values on load with a warning.
MAX_HOURS = 1e6


class ScheduleError(ValueError):
    """The snapshot cannot be scheduled; ``members`` name the activities (or links) at fault."""

    def __init__(self, message: str, members: tuple[str, ...] = ()):
        super().__init__(message)
        self.members = members


class CycleError(ScheduleError):
    """The logic has a loop; ``members`` are the activities on a loop (not the ones downstream of it)."""


class _Components:
    """Strongly connected components of ``candidates``: the groups of activities that all reach each
    other through the links (Tarjan's algorithm, with its own stack instead of recursion).

    Each activity gets a number in the order it is first met (``index``) and the smallest number it
    can reach back to (``low``). An activity whose two numbers are equal closes a component: the
    activities met since it, still on ``stack``, all reach each other.
    """

    def __init__(self, candidates: set[str], successors: dict[str, list]):
        self.candidates, self.successors = candidates, successors
        self.index: dict[str, int] = {}
        self.low: dict[str, int] = {}
        self.stack: list[str] = []
        self.on_stack: set[str] = set()
        self.components: list[list[str]] = []
        for root in sorted(candidates):
            if root not in self.index:
                self._walk_from(root)

    def _open(self, code: str) -> tuple[str, Iterator]:
        """Number the activity, put it on the stack; what the walk keeps: the code and its links left to follow."""
        self.index[code] = self.low[code] = len(self.index)
        self.stack.append(code)
        self.on_stack.add(code)
        return code, iter(self.successors[code])

    def _next_unmet(self, code: str, remaining: Iterator) -> str | None:
        """First successor not met yet among the links left; one met and still on the stack is a way back."""
        for successor, _, _ in remaining:
            if successor not in self.candidates:
                continue
            if successor not in self.index:
                return successor
            if successor in self.on_stack:
                self.low[code] = min(self.low[code], self.index[successor])
        return None

    def _walk_from(self, root: str) -> None:
        """Follow the links depth first from ``root``, closing each component as its first activity is left."""
        work = [self._open(root)]
        while work:
            code, remaining = work[-1]
            successor = self._next_unmet(code, remaining)
            if successor is not None:
                work.append(self._open(successor))
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                self.low[parent] = min(self.low[parent], self.low[code])
            if self.low[code] == self.index[code]:
                self.components.append(self._closed_by(code))

    def _closed_by(self, code: str) -> list[str]:
        """Activities taken off the stack down to ``code``: one component."""
        component = []
        while True:
            member = self.stack.pop()
            self.on_stack.discard(member)
            component.append(member)
            if member == code:
                return component


def _loop_members(candidates: set[str], successors: dict[str, list]) -> list[str]:
    """Activities of ``candidates`` that lie on a loop: strongly connected components of more than
    one activity, or an activity linked to itself."""
    members: list[str] = []
    for component in _Components(candidates, successors).components:
        code = component[-1]
        if len(component) > 1 or any(successor == code for successor, _, _ in successors[code]):
            members.extend(component)
    return sorted(members)


def loop_members(snapshot: Snapshot) -> list[str]:
    """Activities on a logic loop, read from the links alone: no date, duration or lag is needed.

    The network is the one the passes schedule (`Recalculation._network`): the activities that are not level
    of effort, and the relationships of a known type between two of them. The engine names the
    same activities when it refuses a loop (``CycleError.members``).
    """
    activities = snapshot.by_code
    nodes = {code for code, is_loe in activities["is_loe"].items() if not is_loe}
    links = snapshot.relationships
    links = links[links["type"].isin(LINK_TYPES) & links["pred_code"].isin(nodes) & links["succ_code"].isin(nodes)]
    successors: dict[str, list] = defaultdict(list)
    for predecessor, successor in zip(links["pred_code"], links["succ_code"], strict=True):
        # the shape of `Recalculation.succs`: type and lag unread here
        successors[predecessor].append((successor, None, None))
    return _loop_members(nodes, successors)


# SCHEDOPTIONS.sched_float_type -> which float "Compute Total Float as" reports, on the
# activity's calendar. P6's dialog writes FT_FF (Finish Float = LF - EF), FT_SS (Start
# Float = LS - ES) and FT_Min (the smaller). FT_Start and FT_Total only come from imported
# files: P6 keeps the code and reports a start float run to the late finish less the span
# (``start_float_to_late_finish``), which is the finish float except on As Late As Possible
# resource work stretched to its start bound (P6 23.12.1, public probes round21-2026-10-21 and
# held-out corpus H27 to H30; 26.8 not measured). Only resource-dependent work tells the start
# and finish floats apart; on task-dependent work the late dates are placed by duration on the
# same calendar, so they are equal (test_float_type_codes_read_as_p6_does).
FLOAT_TYPE = {"FT_FF": "finish", "FT_SS": "start", "FT_Min": "min", "FT_Start": "start", "FT_Total": "start"}


# First ERMHDR major version whose files keep the stored remaining when the expected finish is
# earlier than the early start. Evidence: P6 23.12 corpus, 94 of 94 cases collapse to remaining 0;
# P6 26.5 / 26.8 project exports (Project Management Cloud), 112 cases over 14 updates, none
# collapses. Versions 24 and 25 are unverified; an absent or unreadable version keeps the corpus rule.
KEEP_EARLY_EXPECTED_FINISH_FROM = 26


def collapses_early_expected_finish(version: str) -> bool:
    match = re.match(r"\s*(\d+)", version or "")
    return match is None or int(match.group(1)) < KEEP_EARLY_EXPECTED_FINISH_FROM


@dataclass(frozen=True)
class Options:
    """P6 scheduling options (SCHEDOPTIONS / PROJECT) the computation depends on."""

    progressed: str = "retained_logic"  # "When scheduling progressed activities use"
    float_type: str = "FT_FF"  # "Compute Total Float as": see FLOAT_TYPE
    lag_calendar: str = "rcal_Successor"  # Oracle: the successor's when none is selected
    open_critical: bool = False
    lag_from_early_start: bool = True  # SS lag of a started predecessor: "Early Start"
    use_expected_finish: bool = True
    must_finish_by: pd.Timestamp | None = None
    # "Ignore relationships to and from other projects" unchecked (SD_Both): the external
    # early start / late finish P6 stored for lost links to other projects bound the dates
    honor_external: bool = True
    # An expected finish earlier than the early start brings the remaining duration to 0
    # (False: the stored remaining is kept and the expected finish is ignored for that activity);
    # work with an assignment ignores it either way (set_aside_ignored_expected_finish)
    collapse_early_expected_finish: bool = True

    def __post_init__(self):
        if self.progressed not in PROGRESSED:
            raise ValueError(f"progressed must be one of {PROGRESSED}")

    @classmethod
    def from_snapshot(cls, snapshot: Snapshot) -> Options:
        export_version = (snapshot.options.get("export", {}) or {}).get("version", "")
        sched_options = snapshot.options.get("sched", {}) or {}

        def flag(key, default):
            value = sched_options.get(key, "")
            return default if value in ("", None) else value == "Y"

        return cls(
            progressed=snapshot.options.get("progressed", "retained_logic"),
            float_type=sched_options.get("sched_float_type") or "FT_FF",
            lag_calendar=snapshot.options.get("lag_calendar", "rcal_Successor"),
            open_critical=flag("sched_open_critical_flag", False),
            lag_from_early_start=flag("sched_lag_early_start_flag", True),
            use_expected_finish=flag("sched_use_expect_end_flag", True),
            must_finish_by=snapshot.options.get("must_finish_by"),
            honor_external=(sched_options.get("sched_outer_depend_type") or "SD_Both") == "SD_Both",
            collapse_early_expected_finish=collapses_early_expected_finish(export_version),
        )


@dataclass(frozen=True)
class Schedule:
    """One recalculation. ``schedule`` hands every caller its own copy of the frames, the warnings
    and the minutes, so an edit by one caller never reaches another or the cached result."""

    frame: pd.DataFrame  # index task_code: RESULT_COLS (es, ef, ls, lf, tf_hr, ff_hr, rem_override_hr, ...)
    finish: pd.Timestamp | None  # latest early finish of the activities, As Late As Possible slides included
    options: Options
    warnings: list[str] = field(default_factory=list)
    assignments: pd.DataFrame = field(default_factory=pd.DataFrame)  # one row per open assignment
    assignment_minutes: dict[str, float] = field(default_factory=dict)  # taskrsrc_id -> remaining minutes as placed
    # one row per relationship (LINK_COLS) on the plain recalculation only: a delayed or re-optioned run
    # (the critical path test, a what-if) does not need them and does not pay for them (empty)
    links: pd.DataFrame = field(default_factory=pd.DataFrame)
    # the plain recalculation (file options, no delay), the one cached on the snapshot: its
    # comparison with the stored dates is cached too (compare_with_stored)
    plain: bool = False

    def copy(self) -> Schedule:
        return replace(
            self,
            frame=self.frame.copy(),
            warnings=list(self.warnings),
            assignments=self.assignments.copy(),
            assignment_minutes=dict(self.assignment_minutes),
            links=self.links.copy(),
        )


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


class CalendarAxes:
    """One TimeAxis per calendar, built once over the schedule's date range."""

    def __init__(self, snapshot: Snapshot, first, last):
        self.snapshot, self.first, self.last = snapshot, first, last
        self._axes: dict[str, TimeAxis] = {}
        self._periods: dict[TimeAxis, int] = {}  # shared by the axes: their periods are bounded together

    def __getitem__(self, calendar: WorkCalendar) -> TimeAxis:
        key = calendar.clndr_id or "__default__"
        if key not in self._axes:
            self._axes[key] = TimeAxis(calendar, self.first, self.last, self._periods)
        return self._axes[key]

    def of(self, clndr_id: str) -> TimeAxis:
        return self[self.snapshot.calendar(clndr_id)]


LINK_COLUMNS = ["pred_code", "succ_code", "type", "lag_hr"]  # the only columns of a link the engine reads
NOT_READ = {"calendars"}  # the table as the file gives it: the engine reads ``work_calendars``


def has_same_inputs(one: Snapshot, other: Snapshot) -> bool:
    """Tell whether the engine reads the same thing in both snapshots, so ``schedule`` gives the same result.

    Every field counts but ``NOT_READ``: one added to ``Snapshot`` counts without a change here. A difference
    the engine would not see (a task renamed, a row moved, 8 against 8.0) also answers False: the cost is a
    recalculation, never a wrong date.
    """
    names = [read.name for read in fields(Snapshot) if read.name not in NOT_READ]
    return all(_is_same(name, getattr(one, name), getattr(other, name)) for name in names)


def _is_same(name: str, one, other) -> bool:
    if one is other:
        return True
    if name == "relationships":
        one, other = one[LINK_COLUMNS], other[LINK_COLUMNS]
    if isinstance(one, pd.DataFrame):
        return one.reset_index(drop=True).equals(other.reset_index(drop=True))
    if name == "work_calendars":
        return _calendar_values(one) == _calendar_values(other)
    return bool(one == other)


def _calendar_values(calendars: dict[str, WorkCalendar]) -> list[tuple]:
    """Each calendar with its exceptions, which ``WorkCalendar`` leaves out of its own equality.

    In order: the first calendar is the default of a project that names none.
    """
    return [(key, calendar, calendar.exceptions) for key, calendar in calendars.items()]


def schedule(
    snapshot: Snapshot,
    extra_hours: dict[str, float] | None = None,
    options: Options | None = None,
    base: Schedule | None = None,
) -> Schedule:
    """Recompute early/late dates and float of every activity of ``snap``.

    The plain recalculation (no extra delay, file options) is cached on the snapshot: the
    integrity check, the critical path test and the weekly history share it. Each call returns
    its own copy (0.1 ms on Hotel against 1 s of scheduling), so a caller may edit what it gets
    without reaching the cache. The snapshot is immutable; an edited one is a new snapshot
    (``dataclasses.replace``) with an empty cache.

    Raises ``CycleError`` on a logic loop and ``ScheduleError`` (its base) when a remaining
    duration, a lag, an assignment duration or a delay of ``extra_hours`` is not finite or exceeds
    ``MAX_HOURS``, or when the file holds no date to schedule from. The dates and the lags are
    checked before the loops are looked for, the durations after.

    ``base``: the plain recalculation, given with ``extra_hours``. A delayed activity then drops
    its expected finish, which would absorb the delay, and runs its remaining duration in
    ``base`` (the one the expected finish set, if any) plus the delay.
    """
    if not extra_hours and options is None:
        cached = getattr(snapshot, "_xs_schedule", None)
        if cached is None:
            cached = replace(_schedule(snapshot, None, None, with_links=True), plain=True)
            object.__setattr__(snapshot, "_xs_schedule", cached)
        return cached.copy()
    return _schedule(snapshot, extra_hours, options, base)


def early_dates(
    snapshot: Snapshot, extra_hours: dict[str, float] | None = None, base: Schedule | None = None
) -> Schedule:
    """``schedule`` for a reader of the early dates and the finish alone, without the passes behind them.

    The frame holds ``es``, ``ef`` and ``rem_override_hr``: those of ``schedule``, except for a level of
    effort, whose dates a later pass sets. With an open As Late As Possible activity, whose slide reads the
    late dates, the whole recalculation runs. Never cached on the snapshot. Raises as ``schedule`` does.
    """
    cached = getattr(snapshot, "_xs_schedule", None)
    if not extra_hours and cached is not None:
        return cached.copy()
    return _recalculated(snapshot, extra_hours, None, base, Recalculation.early_result)


def driving_on_p6_dates(snapshot: Snapshot) -> pd.DataFrame:
    """Return whether each relationship drives its successor on the dates P6 stored (LINK_COLS), nothing recalculated.

    The rule of ``Schedule.links``, read on the remaining start and the early finish of the file, and on
    P6's own date of the relationship (TASKPRED.aref) where P6 writes it. A relationship with an open end P6
    never dated is left out: nothing tells whether it drives.

    Raises as ``schedule`` does on a file it cannot read a network from.
    """
    return Recalculation(snapshot, {}, Options.from_snapshot(snapshot), None).driving_on_p6_dates()


def _number_or_zero(value) -> float:
    """A number of the assignment table as a float, 0 when the file gives none."""
    return float(value) if pd.notna(value) else 0.0


def _refuse_unbounded_assignments(unbounded: list[str]) -> None:
    """Refuse the assignments, listed as "Activity ID/assignment id", whose lag or duration is not finite
    or beyond ``MAX_HOURS``, naming their activities."""
    if unbounded:
        raise ScheduleError(
            f"{len(unbounded)} assignments carry a lag or a duration (units / units per hour) that is not "
            f"finite or beyond {MAX_HOURS:g} h: {unbounded[:8]}",
            tuple(sorted({entry.split("/")[0] for entry in unbounded})),
        )


def _refuse_unbounded_delays(extra_hours: dict[str, float]) -> None:
    """Refuse a delay that is not finite or beyond ``MAX_HOURS``, naming the activities to delay: the
    rule of a remaining duration and of a lag, for the one value that does not come from the file."""
    unbounded = sorted(task_code for task_code, delay_hr in extra_hours.items() if not _bounded(delay_hr))
    if unbounded:
        raise ScheduleError(
            f"{len(unbounded)} activities are asked a delay that is not finite or beyond {MAX_HOURS:g} h: "
            f"{unbounded[:8]}",
            tuple(unbounded),
        )


def _schedule(
    snapshot: Snapshot,
    extra_hours: dict[str, float] | None,
    options: Options | None,
    base: Schedule | None = None,
    with_links: bool = False,
) -> Schedule:
    return _recalculated(snapshot, extra_hours, options, base, lambda run: run.result(with_links))


def _recalculated(
    snapshot: Snapshot,
    extra_hours: dict[str, float] | None,
    options: Options | None,
    base: Schedule | None,
    passes: Callable[[Recalculation], Schedule],
) -> Schedule:
    """Run ``passes`` on the network of ``snapshot``, a date out of range refused as a ``ScheduleError``."""
    _refuse_unbounded_delays(extra_hours or {})
    try:
        return passes(Recalculation(snapshot, extra_hours or {}, options or Options.from_snapshot(snapshot), base))
    except ScheduleError:
        raise
    except (OverflowError, OutOfBoundsDatetime) as exc:  # a date past year 2262 the time axis cannot hold
        raise ScheduleError(f"a date falls outside the schedulable range: {exc}") from exc
    except ValueError as exc:  # the time axis refuses a date outside its range before growing to it
        if "date out of range" not in str(exc):
            raise
        raise ScheduleError(f"a date falls outside the schedulable range: {exc}") from exc


class Recalculation:
    """One recalculation: the network, then one method per pass, in the order P6 runs them.

    State is kept in plain dicts keyed by activity code (es, ef, rs, ls, lf, tf, ff): they
    are 10x faster than DataFrame lookups in the passes' inner loops.
    """

    def __init__(
        self, snapshot: Snapshot, extra_hours: dict[str, float], options: Options, base: Schedule | None = None
    ):
        self.snapshot, self.extra_hours, self.options, self.base = snapshot, extra_hours, options, base
        # Nothing is scheduled before the data date, nor before the project's planned start
        # (P6 keeps the later of the two as the earliest start of remaining work).
        self.warnings: list[str] = []
        known = [date for date in (snapshot.data_date, snapshot.planned_start) if date is not None]
        if not known:  # never scheduled: start from the earliest date any activity carries
            all_activities = snapshot.activities
            date_columns = [
                column
                for column in ("act_start_date", "early_start_date", "target_start_date")
                if column in all_activities
            ]
            stamps = (
                pd.concat([all_activities[column] for column in date_columns]).dropna()
                if date_columns
                else pd.Series(dtype="datetime64[ns]")
            )
            if stamps.empty:
                raise ScheduleError("no status date, no planned start and no task date: nothing to schedule from")
            known = [stamps.min()]
            self.warnings.append(
                f"no status date or planned start: scheduled from the earliest task date {known[0]:%Y-%m-%d %H:%M}"
            )
        self.data_date = max(known)
        self.activities = snapshot.by_code
        self.axes = CalendarAxes(snapshot, *axis_date_range(snapshot))
        self.project_calendar = snapshot.calendar()
        self._network()
        input_columns = [
            "task_type", "status_code", "clndr_id", "remain_drtn_hr_cnt", "act_start_date", "act_end_date",
            "cstr_type", "cstr_date", "cstr_type2", "cstr_date2", "expect_end_date",
            "external_early_start_date", "external_late_end_date", "suspend_date", "resume_date",
        ]  # fmt: skip
        self.inputs = self.activities[[column for column in input_columns if column in self.activities]].to_dict(
            "index"
        )
        self.cal_ax = {code: self.axes.of(self.inputs[code]["clndr_id"]) for code in self.activities.index}
        self.status = self.activities["status_code"].to_dict()
        self._durations()
        self._assignments()
        self.early_start: dict[str, pd.Timestamp] = {}
        self.early_finish: dict[str, pd.Timestamp] = {}
        self.remaining_start: dict[str, pd.Timestamp] = {}  # start used by SS/SF successors (remaining start)
        self.late_start: dict[str, pd.Timestamp] = {}
        self.late_finish: dict[str, pd.Timestamp] = {}
        self.total_float_hr: dict[str, float] = {}
        self.free_float_hr: dict[str, float] = {}
        self.assignment_early: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}  # taskrsrc_id -> start, finish
        self.assignment_minutes: dict[str, float] = {}  # taskrsrc_id -> remaining minutes as placed (expected finish)
        self.assignment_late: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
        # code -> working minutes, on the activity calendar, of the early dates resource-dependent work's successors
        # follow (rsrc_early); none where it has no work to place
        self.followed_span: dict[str, float] = {}
        # code -> start, finish of resource-dependent work placed again from the activity calendar's next
        # opening, where that differs from the first placement its successors follow (first_placement)
        self.second_placement: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
        # code -> opening of the start bound and duration before the slide, for As Late As Possible
        # resource-dependent work stretched to that bound (stretched_to_start_bound)
        self.stretched_from: dict[str, tuple[pd.Timestamp, float]] = {}
        # Retained Logic: finished activities pass logic through (see pred_bounds)
        self.retain = options.progressed == "retained_logic"
        self.duration_override: dict[str, float] = {}  # remaining minutes set by an expected finish
        self.ignored_expected_finish: set[str] = set()  # see set_aside_ignored_expected_finish
        self.carry: dict[str, pd.Timestamp] = {}  # finished activity -> early date it passes on
        self.lcarry: dict[str, pd.Timestamp] = {}  # finished activity -> late date it passes back
        self.external: set[str] = set()  # activities bounded by an external date
        self.unapplied: list[str] = []  # in-progress activities whose constraints the forward pass skips

    # --- network ---------------------------------------------------------------------------
    def _network(self) -> None:
        """Relationships between scheduled activities, LOE links apart, topological order."""
        activities = self.activities
        self.is_loe = activities["is_loe"].to_dict()
        self.nodes = [code for code in activities.index if not self.is_loe[code]]
        self.loe_codes = [code for code in activities.index if self.is_loe[code]]
        self.preds: dict[str, list] = defaultdict(list)
        self.succs: dict[str, list] = defaultdict(list)
        self.loe_preds: dict[str, list] = defaultdict(list)
        self.loe_succs: dict[str, list] = defaultdict(list)
        links = self.snapshot.relationships[LINK_COLUMNS]
        self.linked_on = set(links["pred_code"])  # has a successor of any kind (LOE, WBS summary included)
        links = self._readable_links(links)
        self._file_links(links)
        self._warn_of_loe_to_loe(links)
        self.order = self._topological_order()

    def _readable_links(self, links: pd.DataFrame) -> pd.DataFrame:
        """Links the passes have a rule for.

        Defensive reading of the link table (the model validates it too): a type the passes have
        no rule for is left out with a warning rather than read as SF by the FS/SS "else" branches;
        a lag the time axis cannot place is a typed error, never an OverflowError.
        """
        unknown = links[~links["type"].isin(LINK_TYPES)]
        if not unknown.empty:
            shown = unknown[["pred_code", "succ_code", "type"]].head(5).itertuples(index=False)
            self.warnings.append(
                f"{len(unknown)} relationships of a type not in {LINK_TYPES} ignored: "
                f"{[f'{p}->{s} {t}' for p, s, t in shown]}"
            )
            links = links[links["type"].isin(LINK_TYPES)]
        lags = pd.to_numeric(links["lag_hr"], errors="coerce").fillna(0.0)
        unbounded = links[~_bounded(lags)]
        if not unbounded.empty:
            raise ScheduleError(
                f"{len(unbounded)} relationships carry a lag that is not finite or beyond {MAX_HOURS:g} h: "
                f"{[f'{p}->{s}' for p, s in unbounded[['pred_code', 'succ_code']].head(8).itertuples(index=False)]}",
                tuple(sorted(set(unbounded["pred_code"]) | set(unbounded["succ_code"]))),
            )
        return links

    def _file_links(self, links: pd.DataFrame) -> None:
        """Each link under its two ends, lag in minutes: between two scheduled activities (``preds``,
        ``succs``), or between a level of effort and a scheduled activity (``loe_preds``, ``loe_succs``)."""
        node_set = set(self.nodes)
        loe_set = set(self.loe_codes)
        for predecessor, successor, link_type, lag in links.itertuples(index=False):
            lag_minutes = float(lag or 0) * 60
            if predecessor in node_set and successor in node_set:
                self.preds[successor].append((predecessor, link_type, lag_minutes))
                self.succs[predecessor].append((successor, link_type, lag_minutes))
            elif successor in loe_set and predecessor in node_set:
                self.loe_preds[successor].append((predecessor, link_type, lag_minutes))
            elif predecessor in loe_set and successor in node_set:
                self.loe_succs[predecessor].append((successor, link_type, lag_minutes))

    def _warn_of_loe_to_loe(self, links: pd.DataFrame) -> None:
        """An LOE takes its dates from the work it spans; a link between two LOEs gives neither a
        date here. Whether P6 schedules one LOE from another is not documented: counted, not lost."""
        loe_to_loe = [
            (predecessor, successor)
            for predecessor, successor in zip(links["pred_code"], links["succ_code"], strict=True)
            if self.is_loe.get(predecessor, False) and self.is_loe.get(successor, False)
        ]
        if loe_to_loe:
            self.warnings.append(
                f"{len(loe_to_loe)} relationship(s) between two level-of-effort activities, ignored: {loe_to_loe[:5]}"
            )

    def _topological_order(self) -> list[str]:
        """Scheduled activities, each after all its predecessors; a logic loop is refused (``CycleError``).

        The network is a directed graph: activities are nodes, relationships are edges
        (predecessor -> successor). We need an order in which every activity comes after all
        its predecessors (a topological sort, Kahn's algorithm): the forward pass can then
        compute an activity from predecessors already computed, and the backward pass walks
        the same order reversed, so successors are computed first.
        in_degree[x] = number of predecessors of x not placed yet; x is ready at 0.
        Example, A -> B -> D and A -> C -> D:
          start  A=0 B=1 C=1 D=2  -> place A
                 B=0 C=0 D=2      -> place B, then C
                 D=0              -> place D        order = [A, B, C, D]
        """
        in_degree = dict.fromkeys(self.nodes, 0)
        for successor, links in self.preds.items():
            in_degree[successor] = len(links)
        queue = deque(code for code in self.nodes if in_degree[code] == 0)
        order: list[str] = []
        while queue:
            code = queue.popleft()
            order.append(code)
            for successor, _, _ in self.succs[code]:
                in_degree[successor] -= 1
                if in_degree[successor] == 0:
                    queue.append(successor)
        # nodes left out never reached 0: they wait on each other, a cycle (A -> B -> A).
        # P6 refuses to schedule a loop too.
        if len(order) != len(self.nodes):
            loop = _loop_members(set(self.nodes) - set(order), self.succs)
            raise CycleError(f"logic loop among {loop[:8]}{'…' if len(loop) > 8 else ''}", tuple(loop))
        return order

    def _durations(self) -> None:
        """Remaining durations of the open activities the passes will place: finite and bounded (else a
        typed error), never negative (read as 0, warned). The model clamps the same values on load with
        its own warning; this keeps the engine safe on a snapshot built another way."""
        remaining = {
            code: self.inputs[code].get("remain_drtn_hr_cnt")
            for code in self.nodes
            if self.status[code] != "TK_Complete"
        }
        remaining = {code: float(value) for code, value in remaining.items() if pd.notna(value)}
        unbounded = sorted(code for code, value in remaining.items() if not _bounded(value))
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

    def _assignments(self) -> None:
        """Open assignments. Resource-dependent activities are scheduled from their driving
        assignments, each on its resource's calendar; the others use the activity calendar."""
        self.assignments_by_task: dict[str, list[Assignment]] = defaultdict(list)
        assignment_table = self.snapshot.assignments
        # any row counts here, whatever its units or resource type (set_aside_ignored_expected_finish)
        self.assigned_tasks = set(assignment_table.get("task_code", []))
        unbounded: list[str] = []
        for row in assignment_table.itertuples(index=False) if not assignment_table.empty else []:
            code = row.task_code
            if code not in self.inputs or self.status[code] == "TK_Complete" or self.is_loe[code]:
                continue
            assignment = self._assignment_from_row(code, row)
            if assignment is None:
                unbounded.append(f"{code}/{row.taskrsrc_id}")
                continue
            self.assignments_by_task[code].append(assignment)
        _refuse_unbounded_assignments(unbounded)
        self._record_resource_dependent()

    def _assignment_from_row(self, code: str, row) -> Assignment | None:
        """One row of the assignment table as the engine schedules it: on the resource calendar when the
        activity is of type Resource Dependent and the row names one, else on the activity calendar; its
        duration is remaining units / units per hour. None when its lag or its duration is not finite or
        beyond ``MAX_HOURS``.

        Without a rate above 0, an assignment on a resource calendar lasts the working time between its
        own remaining start and finish, and its lag runs as the lag of a link out of the activity does
        (``unexpired``). P6 23.12.1: 181 such assignments of the held-out corpus after P6's import, e.g.
        H25-09 A1480; probes zero-units. 26.8 not measured. Not measured either, and left without a
        duration: no remaining dates, or a resource without a calendar.
        """
        remaining_units = _number_or_zero(row.remain_qty)
        units_per_hour = _number_or_zero(row.remain_qty_per_hr)
        is_on_resource_calendar = self.inputs[code].get("task_type") == "TT_Rsrc" and bool(row.rsrc_clndr_id)
        axis = self.axes.of(row.rsrc_clndr_id) if is_on_resource_calendar else self.cal_ax[code]
        lag_hours = _number_or_zero(row.relag_drtn_hr_cnt)
        lag_minutes, remaining_minutes = lag_hours * 60, None
        if units_per_hour > 0:
            remaining_minutes = remaining_units / units_per_hour * 60
        elif is_on_resource_calendar:
            remaining_minutes = _window_minutes(row, axis)
            lag_minutes = self.unexpired(code, axis, lag_minutes)
        if not _bounded(lag_hours) or (remaining_minutes is not None and not _bounded(remaining_minutes / 60)):
            return None
        resource_name = str(row.rsrc_short_name or row.rsrc_name or row.rsrc_id or "")
        return Assignment(str(row.taskrsrc_id), resource_name, axis, lag_minutes, remaining_minutes, bool(row.driving))

    def _record_resource_dependent(self) -> None:
        """Keep the activities scheduled from their resources (``rsrc_dep``): unfinished, of type Resource
        Dependent, with a driving assignment that has a duration. Warn of those of that type without one."""
        of_resource_type = {
            code
            for code in self.nodes
            if self.inputs[code].get("task_type") == "TT_Rsrc" and self.status[code] != "TK_Complete"
        }
        self.rsrc_dep = {code for code in of_resource_type if self.driving(code)}
        lacking = [code for code in self.nodes if code in of_resource_type and code not in self.rsrc_dep]
        if lacking:
            self.warnings.append(
                f"{len(lacking)} resource-dependent tasks without a driving assignment that has a "
                f"duration, scheduled on their task calendar: {lacking[:5]}"
            )

    # --- helpers -----------------------------------------------------------------------------
    def lag_axis(self, predecessor: str, successor: str) -> TimeAxis:
        calendar = self.options.lag_calendar
        if calendar == "rcal_Predecessor":
            return self.cal_ax[predecessor]
        if calendar == "rcal_24Hour":
            return self.axes[H24]
        if calendar == "rcal_ProjDefault":
            return self.axes[self.project_calendar]
        return self.cal_ax[successor]

    shift = staticmethod(shift)

    def kind(self, code) -> str:
        task_type = self.inputs[code].get("task_type")
        if task_type in ("TT_Mile", "TT_StartMile"):
            return "start_ms"
        if task_type == "TT_FinMile":
            return "finish_ms"
        return "task"

    def delayed(self, code) -> bool:
        """True for an activity delayed against ``base``: its expected finish no longer applies."""
        return self.base is not None and code in self.extra_hours

    def base_minutes(self, code, assignment: Assignment) -> float:
        """Remaining minutes of an assignment before the delay (``base``'s when the activity is delayed)."""
        if self.delayed(code):
            return self.base.assignment_minutes.get(assignment.taskrsrc_id, assignment.duration_minutes)
        return assignment.duration_minutes

    def dur_min(self, code) -> float:
        if self.delayed(code):
            held = self.base.frame.at[code, "rem_override_hr"]
            if pd.notna(held):
                return float(held) * 60 + self.extra_hours[code] * 60
        elif code in self.duration_override:  # remaining duration recomputed from an expected finish
            return self.duration_override[code] + self.extra_hours.get(code, 0.0) * 60
        remaining_hr = self.inputs[code].get("remain_drtn_hr_cnt")
        remaining = 0.0 if pd.isna(remaining_hr) else max(0.0, float(remaining_hr)) * 60  # negative: 0 (_durations)
        return remaining + self.extra_hours.get(code, 0.0) * 60

    def driving(self, code) -> list[Assignment]:
        return [
            assignment
            for assignment in self.assignments_by_task[code]
            if assignment.driving and assignment.duration_minutes is not None
        ]

    def constraints(self, code) -> list[tuple[str, pd.Timestamp]]:
        """Dated constraints of ``c`` P6 schedules with. A finish constraint on a start
        milestone, or a start constraint on a finish milestone (P6's own dialog refuses
        them; an import keeps them), is ignored (P6 23.12 corpus, H6-03 A1130).

        Only the primary constraint pins: the second one is given as it is scheduled
        (``second_constraint_type``).
        """
        dated = []
        activity_kind = self.kind(code)
        written = self.inputs[code]
        slots = (
            (written.get("cstr_type"), written.get("cstr_date")),
            (self.second_constraint_type(code), written.get("cstr_date2")),
        )
        for constraint_type, date in slots:
            if constraint_type and isinstance(constraint_type, str) and constraint_type != "CS_ALAP" and pd.notna(date):
                side = (
                    START_LIKE.get(constraint_type) or LATE_LIKE.get(constraint_type) or MANDATORY.get(constraint_type)
                )
                if (activity_kind == "start_ms" and side == "finish") or (
                    activity_kind == "finish_ms" and side == "start"
                ):
                    continue
                dated.append((constraint_type, pd.Timestamp(date)))
        return dated

    def second_constraint_type(self, code):
        """The type of the second constraint as P6 schedules it.

        On work not started, a Mandatory Start / Finish in the second slot is a Start On / Finish On
        and pins nothing. P6 23.12.1, 26.8 not measured. Late side: probes xf-mandatory (Q9,
        Q10: it caps as an "On or Before" does). Early side: the same probes for a Mandatory Finish
        (the early finish of Q9 and Q10 is the date); for a Mandatory Start, held-out corpus H29-01
        A1300 and H24-05 A1350 (the early start is the date). Work under way keeps the type as
        written: no mandatory date bounds its late dates (``late_constraints``; H28-03 A1410).
        """
        written = self.inputs[code].get("cstr_type2")
        if self.status[code] == "TK_NotStart":
            return AS_SECOND_CONSTRAINT.get(written, written)
        return written

    def pred_bounds(self, code: str, started: bool, finish_only: bool = False) -> list[tuple[str, pd.Timestamp]]:
        """Lower bounds the predecessors of ``c`` put on its start or its finish.

        Returns ("start" | "finish", instant) pairs; ``finish_only`` keeps the FF / SF ones.
        A finished predecessor, under Retained Logic, passes on what its own unfinished
        predecessors still impose (``carry``: the data date when nothing does), plus the
        part of a positive lag not yet expired since
        its actual finish (FS, FF) or start (SS, SF); a lead is dropped, and between two
        finished activities only the carried date passes (none through an SS under "lag from Actual Start").
        Without Retained Logic a finished predecessor bounds unstarted work by its actual dates + lag, and
        started work not at all. An SS or SF link from a started predecessor is measured from its remaining early
        start (or its actual start, under the option) plus the unexpired lag; SF included
        (P6 23.12 corpus, H1-08 A1240). Out-of-sequence progress otherwise follows MPXJ's
        PrimaveraScheduler (its issue #972, checked there against real P6 schedules).
        """
        out = []
        for predecessor, link_type, lag in self.preds[code]:
            bounded_end = "start" if link_type in ("FS", "SS") else "finish"
            if finish_only and bounded_end == "start":
                continue
            if self.is_binding(predecessor, started, finish_only):
                out.append((bounded_end, self.pred_bound(code, predecessor, link_type, lag)))
        return out

    def is_binding(self, predecessor: str, started: bool, finish_only: bool) -> bool:
        """False for the link Progress Override releases: from a finished predecessor to the start of work
        under way; a finished FF / SF predecessor still bounds."""
        return self.status[predecessor] != "TK_Complete" or self.retain or not started or finish_only

    def pred_bound(self, code: str, predecessor: str, link_type: str, lag: float) -> pd.Timestamp:
        """Earliest instant one binding link allows: the predecessor's date the link reads, plus the lag."""
        link_axis = self.lag_axis(predecessor, code)
        if self.status[predecessor] == "TK_Complete" and self.retain:
            return self.retained_bound(code, predecessor, link_type, lag, link_axis)
        if link_type in ("FS", "FF"):
            return self.shift(link_axis, self.early_finish[predecessor], lag)
        predecessor_start, predecessor_lag = self.start_link(predecessor, link_type, link_axis, lag)
        return self.shift(link_axis, predecessor_start, predecessor_lag)

    def retained_bound(
        self, code: str, predecessor: str, link_type: str, lag: float, link_axis: TimeAxis
    ) -> pd.Timestamp:
        """Bound a finished predecessor gives under Retained Logic: the date it carries, plus the part of
        a positive lag not yet expired since its actual finish (FS, FF) or start (SS, SF), the time it sat
        suspended left out (``lag_with_suspension``; P6 23.12.1, probes ZZ-CPP-SPLR, -SPLN S8; 26.8 not measured).

        An SS under "lag from Actual Start" binds from the actual start and carries nothing, into finished
        work too (P6 23.12.1, probe P11 of h6-situations; corpus H17-05 A1210)."""
        measured_from = self.inputs[predecessor].get("act_end_date" if link_type in ("FS", "FF") else "act_start_date")
        has_actual = measured_from is not None and pd.notna(measured_from)
        if link_type == "SS" and not self.options.lag_from_early_start and has_actual:
            return self.shift(link_axis, measured_from, self.lag_with_suspension(predecessor, link_axis, lag))
        if self.status[code] == "TK_Complete":
            return self.carry[predecessor]
        if link_type in ("SS", "SF"):
            lag = self.lag_with_suspension(predecessor, link_axis, lag)
        unexpired_lag = lag
        if lag <= 0:
            unexpired_lag = 0.0
        elif has_actual:
            unexpired_lag = max(0.0, lag - max(0, link_axis.between(measured_from, self.data_date)))
        return self.shift(link_axis, self.carry[predecessor], unexpired_lag)

    def unexpired(self, predecessor: str, link_axis: TimeAxis, lag: float) -> float:
        """Minutes of a lag counted from the start of ``predecessor`` still to run after the data date:
        the lag of an SS / SF link out of it, or of one of its assignments without a rate. The whole
        lag when the activity is not under way; a lead is left as it is. A suspension counts as elapsed:
        the early dates ask for ``lag_with_suspension``, the backward pass for the lag as it is."""
        actual_start = self.inputs[predecessor].get("act_start_date")
        if self.status[predecessor] != "TK_Active" or lag <= 0 or actual_start is None or pd.isna(actual_start):
            return lag
        return max(0.0, lag - max(0, link_axis.between(actual_start, self.data_date)))

    def suspended_minutes(self, code: str, link_axis: TimeAxis, measured_from: pd.Timestamp) -> int:
        """Working minutes ``code`` sat suspended between ``measured_from`` and the data date: from its
        suspend date to its resume date, or to the data date when it has none."""
        suspend_date = self.inputs[code].get("suspend_date")
        if pd.isna(suspend_date):
            return 0
        resume_date = self.inputs[code].get("resume_date")
        suspended_from = max(suspend_date, measured_from)
        suspended_to = self.data_date if pd.isna(resume_date) else min(resume_date, self.data_date)
        return link_axis.between(suspended_from, suspended_to) if suspended_from < suspended_to else 0

    def lag_with_suspension(self, predecessor: str, link_axis: TimeAxis, lag: float) -> float:
        """Minutes an SS / SF lag takes from the actual start of ``predecessor``, for the early dates: the
        lag, longer by the time the predecessor sat suspended before the data date, which is not elapsed lag.

        P6 23.12.1: probes ZZ-CPP-SPLR, -SPLO, -SPLN; corpus H13-03 A1200, H27-07 A1240. 26.8 not measured.
        The backward pass counts the suspension as elapsed (H13-03 A1130, H13-10 A1200). A lead, a lag of 0
        and any lag under Actual Dates are left as they are.
        """
        actual_start = self.inputs[predecessor].get("act_start_date")
        has_started = self.status[predecessor] != "TK_NotStart" and pd.notna(actual_start)
        if not has_started or lag <= 0 or self.options.progressed == "actual_dates":
            return lag
        return lag + self.suspended_minutes(predecessor, link_axis, actual_start)

    def start_link(
        self, predecessor: str, link_type: str, link_axis: TimeAxis, lag: float
    ) -> tuple[pd.Timestamp, float]:
        """Instant an SS/SF link from ``p`` is measured from, and the lag to add.

        Oracle (Schedule Options, "Calculate start-to-start lag from"): Early Start =
        the predecessor's internal early start plus the lag not yet expired, expired =
        working time from its actual start to the data date; Actual Start = from its
        actual start (successor >= data date + remaining lag). The option is for SS: an SF
        out of work under way stays on the remaining start (P6 23.12.1, probes ZZ-CPP-SPLR
        and -SPLN S5). Under Actual Dates the option is disabled: actual start. The time ``p`` sat suspended is
        not expired lag (``lag_with_suspension``; P6 23.12.1, 26.8 not measured).
        """
        actual_start = self.inputs[predecessor].get("act_start_date")
        if self.status[predecessor] == "TK_NotStart" or actual_start is None or pd.isna(actual_start):
            return self.remaining_start[predecessor], lag
        lag_from_actual_start = self.lag_with_suspension(predecessor, link_axis, lag)
        if (
            self.status[predecessor] == "TK_Active"
            and (self.options.lag_from_early_start or link_type == "SF")
            and self.options.progressed != "actual_dates"
        ):
            # Progress Override: the remaining work of a started predecessor begins at the
            # data date, and that is where the link is measured from, not from its remaining
            # start on its own calendar (H17-10 A1270: a successor at the data date while
            # the predecessor's remaining start is the next working day)
            measured_from = (
                self.data_date if self.options.progressed == "progress_override" else self.remaining_start[predecessor]
            )
            # a lead has nothing left to lay: the successor starts no earlier than the remaining work
            # (P6 23.12.1, corpus H5-07 A1140, H24-05 A1150 and A1440, probe ZZ-CPP-H3S-RE)
            return measured_from, max(0.0, self.unexpired(predecessor, link_axis, lag_from_actual_start))
        return actual_start, lag_from_actual_start

    # --- forward pass --------------------------------------------------------------------------
    def forward(self) -> None:
        """Early dates: the soonest each activity can start and finish.

        Walks the topological order, so every predecessor is already dated. For an open
        activity it collects "not before" dates (lower bounds) and keeps the latest one:

        - start bounds: the data date (nothing remaining happens before "today"), a resume
          date, each finish-to-start predecessor's finish + lag (B starts after A finishes),
          each start-to-start predecessor's start + lag, links to other projects, start
          constraints set by the planner
        - finish bounds: each finish-to-finish predecessor's finish + lag, each
          start-to-finish predecessor's start + lag, finish constraints
        - a mandatory constraint overrides all of them

        (P6 and the code write these four relationship types FS, SS, FF and SF.)

        Then finish = start + remaining duration, counted in working minutes of the
        activity's calendar (``_early``); a later finish bound pushes both. Resource-dependent
        activities (dated by their resources' calendars) and an expected finish adjust the
        result. A finished activity keeps its actual dates (``forward_finished``).

        Example: A ends Monday 17:00; B follows A finish-to-start with no lag, lasts 2 days,
        on a Monday-to-Friday 08:00-17:00 calendar: B starts Tuesday 08:00 and finishes
        Wednesday 17:00.
        """
        for code in self.order:
            if self.status[code] == "TK_Complete":
                self.forward_finished(code)
            else:
                self.forward_open(code)
        self.open_ = [code for code in self.order if self.status[code] != "TK_Complete"]
        # before the As Late As Possible slides and the second placements: the backward pass, open ends and
        # the longest path run from this one (held-out corpus H16-10); the schedule reports the final one
        self.finish = self.latest_early_finish()
        self.show_second_placements()

    def latest_early_finish(self) -> pd.Timestamp | None:
        """Latest early finish of the activities as they stand, levels of effort apart, None without any.

        Under Retained Logic a finished activity ends, for its successors, at its carried date: an actual
        finish after the data date (invalid progress) does not set the end."""
        return max(
            (
                self.carry.get(code, self.early_finish[code])
                if self.status[code] == "TK_Complete"
                else self.early_finish[code]
                for code in self.nodes
            ),
            default=None,
        )

    def forward_open(self, code) -> None:
        """Early dates of one open activity: its bounds, its constraints, the placement, then what a
        Mandatory Finish and an expected finish change."""
        axis = self.cal_ax[code]
        started = self.status[code] == "TK_Active"
        activity_kind, duration = self.kind(code), self.dur_min(code)
        start_bounds, finish_bounds = self.early_bounds(code, started)
        milestone_expected = self.milestone_expected_finish(code)
        pinned, constraint_start_bounds, constraint_finish_bounds = self.forward_constraints(code, started)
        # Mandatory Start / Finish: the date, whatever the logic, in both passes; except
        # that unstarted work never starts before the data date (H3-04 A1100, H2-06
        # A1130: the early dates move to the data date, the late dates stay). A milestone's
        # expected finish still counts: it sits at the later of that date and the Mandatory Start
        # (P6 23.12.1 on the held-out corpus: 17 milestones; tests/test_cpm_milestone_mandatory_start.py).
        # So does the second constraint: the early dates take the later of the pin and its date
        # (H24-05 A1350, H24-04 A1210, H23-02 A1230; tests/test_cpm_second_constraint.py)
        if pinned and pinned[0] == "start":
            start_bounds, finish_bounds = [max(pinned[1], self.data_date)], []
        start_bounds += constraint_start_bounds
        constraint_finish_bounds = self.set_aside_ignored_expected_finish(
            code, axis, activity_kind, started, start_bounds, constraint_finish_bounds
        )
        constraint_finish_bounds, floors = self.finish_floors_apart(
            code, started, activity_kind, constraint_finish_bounds
        )
        finish_bounds += constraint_finish_bounds
        if milestone_expected is not None:
            finish_bounds.append(milestone_expected)
        if pinned and pinned[0] == "finish" and not self.has_expected_finish(code):
            start, finish_time = self.mandatory_finish_dates(code, axis, activity_kind, duration, pinned[1])
        elif code in self.rsrc_dep and activity_kind == "task":
            start, finish_time = self.resource_early_dates(code, axis, duration, start_bounds, finish_bounds, floors)
        else:
            start, finish_time = _early(axis, activity_kind, duration, start_bounds, finish_bounds)
        if self.has_task_expected_finish(code, activity_kind):
            start, finish_time = self.expected_finish(
                code,
                axis,
                pd.Timestamp(self.inputs[code].get("expect_end_date", pd.NaT)),
                start_bounds,
                finish_bounds,
                start,
                finish_time,
                self.options.collapse_early_expected_finish,
            )
        self.record_early(code, started, activity_kind, start, finish_time)

    def is_start_bound_by_logic(self, started: bool) -> bool:
        """False for work under way under Progress Override: its start is an actual, so FS / SS
        predecessors no longer bound it; FF / SF predecessors still bound its finish (H1-11 A1040).
        Mirrored in successor_limits."""
        return not (started and self.options.progressed == "progress_override")

    def resource_early_dates(self, code, axis, duration, start_bounds, finish_bounds, floors):
        """Early dates of resource-dependent work: placed from its bounds, then moved by its finish
        floors compared by start (``moved_by_finish_floors``)."""
        extra_minutes = self.extra_hours.get(code, 0.0) * 60
        dates = self.rsrc_early(code, start_bounds, finish_bounds, extra_minutes, self.resource_expected_finish(code))
        return self.moved_by_finish_floors(code, axis, duration, floors, *dates)

    def finish_floors_apart(self, code, started: bool, activity_kind: str, floors: list) -> tuple[list, list]:
        """The constraints' finish floors as finish bounds, and those that move the work by its start.

        Finish On or After, Finish On and a Mandatory Finish in the second slot move resource-dependent
        work not started, with no expected finish in force, by its start (``moved_by_finish_floors``);
        elsewhere they are finish bounds.
        """
        by_start = (
            code in self.rsrc_dep and activity_kind == "task" and not started and not self.has_expected_finish(code)
        )
        return ([], floors) if by_start else (floors, [])

    def moved_by_finish_floors(self, code, axis, duration, floors: list, start, finish_time):
        """Early dates of resource-dependent work under finish floors, compared by start.

        Each floor's date, at the activity calendar's last close at or before it, less the activity's
        remaining duration, gives a start; where that is later than the work's start, the work is
        placed again from it: its own calendars can finish it after the date and still start it
        earlier (probes ZZ-CPP-QD1, -RD1; corpus H28-09 A1220). P6 23.12.1, 26.8 not measured.
        """
        for floor in floors:
            floor_start = axis.add(axis.snap_finish(floor), -duration, finish=False) if duration > 0 else floor
            if floor_start > start:
                start, finish_time = self.rsrc_early(code, [floor_start], [], self.extra_hours.get(code, 0.0) * 60)
        return start, finish_time

    def early_bounds(self, code, started: bool) -> tuple[list, list]:
        """Earliest dates the start and the finish may take ("not before" bounds), constraints apart: the
        data date, a resume date, the predecessors and the early date a link to another project gives."""
        finish_bounds: list[pd.Timestamp]
        start_bounds, finish_bounds = [self.data_date], []
        resume = self.inputs[code].get("resume_date") if started else None
        if resume is not None and pd.notna(resume):
            # suspended work resumes on its resume date (H8-07 A1020)
            start_bounds.append(max(self.data_date, pd.Timestamp(resume)))
        for bounded_end, bound in self.pred_bounds(
            code, started, finish_only=not self.is_start_bound_by_logic(started)
        ):
            (start_bounds if bounded_end == "start" else finish_bounds).append(bound)
        external_date = self.inputs[code].get("external_early_start_date")
        if self.options.honor_external and external_date is not None and pd.notna(external_date):
            # a lost link to a project not in the database: not a link of this project, so Progress
            # Override does not release work under way from it (H8-08 A1020, H10-12 A1130, H15-09 A1110)
            start_bounds.append(pd.Timestamp(external_date))
            self.external.add(code)
        return start_bounds, finish_bounds

    def resource_expected_finish(self, code) -> pd.Timestamp | None:
        """Expected finish a resource-dependent activity is placed with: none when the option is off,
        the activity is delayed or as late as possible, or the date is before the data date."""
        use_expected = self.options.use_expected_finish and not self.delayed(code)
        expected_date = self.inputs[code].get("expect_end_date", pd.NaT) if use_expected else pd.NaT
        if pd.notna(expected_date) and not self.is_as_late_as_possible(code) and expected_date >= self.data_date:
            return pd.Timestamp(expected_date)
        return None

    def has_expected_finish(self, code) -> bool:
        """True when the activity has an expected finish the option applies to: it is on, the activity
        is not delayed and not as late as possible, and the date is not ignored."""
        if not self.options.use_expected_finish or self.delayed(code) or code in self.ignored_expected_finish:
            return False
        return pd.notna(self.inputs[code].get("expect_end_date", pd.NaT)) and not self.is_as_late_as_possible(code)

    def has_task_expected_finish(self, code, activity_kind: str) -> bool:
        """True when an expected finish sets the remaining duration of task-dependent work."""
        return activity_kind == "task" and self.has_expected_finish(code) and code not in self.rsrc_dep

    def set_aside_ignored_expected_finish(
        self, code, axis: TimeAxis, activity_kind: str, started: bool, start_bounds: list, finish_bounds: list
    ) -> list:
        """The constraints' finish bounds, after recording an expected finish that is ignored: work with
        an assignment row, no working time between its remaining start and that date (every version).

        Source: changelog v2.9.53 of cpp-cpm-engine, commit 3646369, a written account of P6 23.12.1
        measurements whose rows are not published. It gives no free float, which keeps reading the
        date as in force (``floats``); elsewhere the date no longer counts, so a Finish On applies.
        """
        if code not in self.assigned_tasks or not self.has_task_expected_finish(code, activity_kind):
            return finish_bounds
        expected_date = pd.Timestamp(self.inputs[code]["expect_end_date"])
        if axis.between(axis.snap_start(max(start_bounds)), expected_date) > 0:
            return finish_bounds
        self.ignored_expected_finish.add(code)
        # work under way takes no constraint here, and is reported once
        return finish_bounds if started else self.forward_constraints(code, started)[2]

    def milestone_expected_finish(self, code) -> pd.Timestamp | None:
        """The expected finish an unstarted milestone is placed at, or None.

        A bound on its early date: the milestone sits at the later of its logic and the expected finish.
        The date is passed as entered and written like any milestone date (``_early``): a finish
        milestone keeps a working instant and moves to the next opening otherwise, a start milestone
        takes the next opening. P6 23.12.1 (26.8 not measured): held-out corpus H23-09 A1200, H26-08
        A1390, H28-11 A1330, H26-11 A1370; probes h3-situations X8, X9 (Sunday 17:00 -> Monday 08:00),
        X11 (08:00 kept).
        """
        is_unstarted_milestone = self.status[code] == "TK_NotStart" and self.kind(code) != "task"
        if not is_unstarted_milestone or not self.has_expected_finish(code):
            return None
        return pd.Timestamp(self.inputs[code]["expect_end_date"])

    def mandatory_finish_dates(
        self, code, axis: TimeAxis, activity_kind: str, duration: float, date: pd.Timestamp
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Early dates under a Mandatory Finish: the finish at the date and the start a duration before;
        from the data date instead when that start would fall before it.

        Resource-dependent work takes that start only: its driving assignments run on from it on their
        own calendars and the early finish is theirs, before or after the date (P6 23.12.1: probe
        xf-mandatory Q2, early finish a day after the date; held-out corpus H28-04 A1100, a day
        before; 26.8 not measured).
        """
        has_duration = activity_kind == "task" and duration
        finish_time = axis.keep_or_previous(date)
        start = axis.add(finish_time, -duration, finish=False) if has_duration else finish_time
        if start < self.data_date:
            start = axis.snap_start(self.data_date)
            finish_time = axis.add(start, duration, finish=True) if has_duration else start
        if code in self.rsrc_dep and activity_kind == "task":
            return self.rsrc_early(code, [start], [], self.extra_hours.get(code, 0.0) * 60)
        return start, finish_time

    def record_early(self, code, started: bool, activity_kind: str, start, finish_time) -> None:
        """Keep the early dates: work under way shows its actual start, its remaining start apart."""
        actual_start = self.inputs[code].get("act_start_date") if started else None
        if started and (actual_start is None or pd.isna(actual_start)):
            # the mirror of "complete without actual dates": the early start is the remaining start
            self.warnings.append(f"{code}: in progress without an actual start")
            actual_start = None
        self.early_start[code] = actual_start if actual_start is not None and activity_kind == "task" else start
        self.early_finish[code] = finish_time
        self.remaining_start[code] = start

    def forward_finished(self, code) -> None:
        """A finished activity keeps its actuals; under Retained Logic it also passes on a date."""
        self.early_start[code], self.early_finish[code] = self.finished_dates(code)
        actual_start = self.inputs[code].get("act_start_date")
        # An SS or SF link from a level of effort, or from a task not yet started under Progress Override
        # or Actual Dates, reads this start; without an actual start it is the data date. A task under
        # Retained Logic reads the carried date below instead (retained_bound). No Oracle page describes
        # the case; not measured in P6.
        self.remaining_start[code] = actual_start if pd.notna(actual_start) else self.data_date
        if self.retain:
            self.carry[code] = max([self.data_date] + [bound for _, bound in self.pred_bounds(code, started=False)])

    def finished_dates(self, code) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Start and finish a finished activity is placed at: its actual dates. With one of them missing
        it takes the other, with both missing the data date, and a warning says so: a status without its
        dates, met in files other tools produce; no Oracle page describes it."""
        actual_start = self.inputs[code].get("act_start_date")
        actual_finish = self.inputs[code].get("act_end_date")
        if pd.notna(actual_start) and pd.notna(actual_finish):
            return actual_start, actual_finish
        self.warnings.append(f"{code}: complete without actual dates")
        if pd.notna(actual_start):
            return actual_start, actual_start
        if pd.notna(actual_finish):
            return actual_finish, actual_finish
        return self.data_date, self.data_date

    def forward_constraints(self, code, started: bool) -> tuple[tuple[str, pd.Timestamp] | None, list, list]:
        """The mandatory date of the activity if any (its end, the date), and the bounds its other
        constraints give to its early start and to its early finish.

        Work under way keeps its actual start, so its constraints are not applied here, only reported.

        An expected finish in force on work not started drops the early side of a Finish On and a
        Finish On or After: the work finishes at its expected finish (P6 23.12.1: probes oc-edges-xc
        N5, N7, xf-mandatory M7; 26.8 not measured). Their late side stays in the backward pass.
        """
        pinned = None
        start_bounds: list[pd.Timestamp] = []
        finish_bounds: list[pd.Timestamp] = []
        if started and self.constraints(code):
            self.unapplied.append(code)
        for constraint_type, date in [] if started else self.constraints(code):
            if constraint_type in MANDATORY:
                pinned = (MANDATORY[constraint_type], date)
            elif START_LIKE.get(constraint_type) == "start":
                start_bounds.append(date)
            elif START_LIKE.get(constraint_type) == "finish" and not self.has_expected_finish(code):
                finish_bounds.append(date)
        return pinned, start_bounds, finish_bounds

    def expected_finish(
        self,
        code,
        axis,
        expected_date,
        start_bounds,
        finish_bounds,
        start,
        finish_time,
        collapse_early=True,
    ):
        """Early dates of task-dependent work with an expected finish, as P6 23.12 places them
        (corpus witnesses: H1-02 A1170, H4-10 A1040, H24-07 A1210).

        The expected finish stands in for "early start + remaining duration": the early
        finish is the expected finish, or the early start when the expected finish falls
        before it (remaining duration 0), on whatever date the data date, the predecessors
        or a constraint give the start. An FF / SF bound later than that finish wins
        instead, with the file's remaining duration and the start placed back from it, as
        without an expected finish. The remaining duration the backward pass uses follows
        the early dates (``duration_override``).
        """
        early_start_time = axis.snap_start(max(start_bounds)) if start_bounds else start
        if not collapse_early and expected_date < early_start_time:  # P6 26.x: expected finish ignored
            return start, finish_time
        # an expected finish off the calendar or on a period start ends the previous working
        # period (P6 26.x exports: 31 Dec in a break -> 24 Dec 17:00, 08:00 -> 17:00 the day before)
        exp_fin = max(axis.snap_finish(expected_date), early_start_time)
        finish_bound = axis.keep_or_next(max(finish_bounds)) if finish_bounds else None
        # compared in working time: 17:00 and the next 08:00 are the same instant of work
        is_bound_later = finish_bound is not None and axis.work(exp_fin) < axis.work(finish_bound)
        if self.is_remaining_kept(code, expected_date, early_start_time, start, is_bound_later):
            return start, finish_time
        self.duration_override[code] = float(axis.between(early_start_time, exp_fin))
        if is_bound_later:
            return axis.add(finish_bound, -self.duration_override[code], finish=False), finish_bound
        return early_start_time, exp_fin

    def is_remaining_kept(self, code, expected_date, early_start_time, start, is_bound_later: bool) -> bool:
        """True where the file's remaining duration stays and the expected finish sizes nothing.

        With an FF / SF predecessor, once the finish falls before such a bound or the early start: when no
        FS / SS predecessor is in force (work under way under Progress Override has none), or the start
        placed back from the bound already passes the early start; otherwise the work is sized from the
        expected finish and the bound then moves it (changelog v2.9.52 of cpp-cpm-engine, P6 23.12.1; 26.8
        not measured). Without one, when a finish bound is later than the expected finish.
        """
        link_types = {link_type for _, link_type, _ in self.preds[code]}
        if not link_types & {"FF", "SF"}:
            if is_bound_later:
                return True
        elif is_bound_later or expected_date < early_start_time:
            is_logic_binding = self.is_start_bound_by_logic(self.status[code] == "TK_Active")
            if start > early_start_time or not (is_logic_binding and link_types & {"FS", "SS"}):
                return True
        return self.is_link_bound_past_expected_finish(code, expected_date, early_start_time)

    def is_link_bound_past_expected_finish(self, code, expected_date, early_start_time) -> bool:
        """True for resource-dependent work whose latest FF / SF bound is later on the clock than both its
        expected finish as entered and its early start: the bound then wins, even when no working time
        separates them (P6 23.12.1, observed on one activity, H24-01 A1170). Task-dependent work has no
        P6 value: working time only."""
        if self.inputs[code]["task_type"] != "TT_Rsrc":
            return False
        started = self.status[code] == "TK_Active"
        link_finishes = [bound for _, bound in self.pred_bounds(code, started, finish_only=True)]
        return bool(link_finishes) and max(link_finishes) > max(expected_date, early_start_time)

    def rsrc_early(
        self, code, start_bounds, finish_bounds, extra_minutes, expected_date=None
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Dates of a resource-dependent activity: its duration comes from its resources.

        In plain terms: each driving resource assignment has remaining hours of work and a
        rate (hours per hour); its duration is work / rate, counted on the resource's own
        calendar, not the activity's. The activity spans its assignments.

        Example: 40 h of work at 0.5 h per hour (a half-time person) lasts 80 working hours
        of that person's calendar; if the person works Monday to Thursday, the activity
        stretches over the Fridays they are off.

        Detail, as P6 23.12 places it (corpus H8-H30):

        1. the lower bound is taken on the activity's own calendar (H8-03 A1240: data date
           00:00, activity Mon-Thu from 07:00, resource every day from 06:00: starts 07:00);
        2. each driving assignment is placed from there on its resource calendar, with its
           lag, and pushed back behind a finish bound if one is later;
        3. the activity starts at the earliest assignment start, on its own calendar, and
           each assignment then runs forward from that start: a finish bound is met, not
           tight (H10-02 A1360: an FF bound at Fri 18:00 on a Mon-Sat 08-16 resource,
           placed Fri 08:00-16:00).

        ``expected_date``: the expected finish when the option applies (see below).
        """
        axis = self.cal_ax[code]
        lower_start = axis.snap_start(max(start_bounds))
        finish_bound = max(finish_bounds) if finish_bounds else None
        driving = self.driving(code)
        base_minutes = {
            assignment.taskrsrc_id: self.base_minutes(code, assignment) + extra_minutes for assignment in driving
        }
        # an applying expected finish sets the remaining work, measured on the resource calendar from
        # this placement (H26-11 A1090: 35.5 h from Tue 06:00, then run from the activity's Tue 07:00 to
        # Fri 06:30); one before the placement keeps the file's remaining duration (H14-05 A1040), and
        # an FF / SF bound later than it wins, as for task-dependent work
        placement = place_forward(axis, driving, base_minutes, lower_start, finish_bound, expected_date)
        self.assignment_minutes.update(placement.assignment_minutes)
        self.assignment_early.update(placement.assignment_dates)
        if placement.expected_finish_applies:
            # the backward pass follows
            self.duration_override[code] = float(axis.between(placement.start, placement.finish))
        start, finish = self.first_placement(code, axis, placement, finish_bound, expected_date)
        if any(minutes > 0 for minutes in placement.assignment_minutes.values()):
            self.followed_span[code] = axis.between(start, finish)
        return start, finish

    def first_placement(self, code, axis, placement, finish_bound, expected_date) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Early dates the successors of resource-dependent work follow; the dates shown are kept apart.

        P6 places the work a second time from the activity calendar's next opening after the first
        placement's start, each assignment keeping the size it was given, and shows that placement and
        measures float on it (``show_second_placements``), work under way too (H8-11 A1040). Under an
        expected finish, work not started keeps no first placement: its successors follow the second
        (H20-03 A1060, H23-12 A1230). P6 23.12.1, 26.8 not measured.
        """
        opening = axis.snap_start(placement.start)
        if opening == placement.start:
            return placement.start, placement.finish
        second = place_forward(axis, self.driving(code), placement.assignment_minutes, opening, finish_bound, None)
        self.second_placement[code] = (second.start, second.finish)
        if expected_date is not None and self.status[code] == "TK_NotStart":
            return second.start, second.finish
        return placement.start, placement.finish

    def show_second_placements(self) -> None:
        """Give resource-dependent work its second placement as early dates, once its successors are placed."""
        for code, (start, finish) in self.second_placement.items():
            if self.status[code] == "TK_NotStart":
                self.early_start[code] = start
            self.remaining_start[code] = start
            self.early_finish[code] = finish

    # --- backward pass -------------------------------------------------------------------------
    def successor_limits(self, code, late: bool) -> tuple[list, list]:
        """Latest start / finish ``c`` may have against its successors' late (or early) dates."""
        late_start_bounds: list[pd.Timestamp] = []
        late_finish_bounds: list[pd.Timestamp] = []
        for successor, link_type, lag in self.succs[code]:
            if self.is_binding_successor(code, successor, link_type, late):
                bound = self.successor_limit(code, successor, link_type, lag, late)
                (late_finish_bounds if link_type in ("FS", "FF") else late_start_bounds).append(bound)
        return late_start_bounds, late_finish_bounds

    def is_binding_successor(self, code, successor, link_type: str, late: bool) -> bool:
        """False for the links that give ``code`` no latest date: the ones Progress Override releases,
        and a finished successor outside Retained Logic, unless its actual dates are read."""
        status = self.status
        progress_override = self.options.progressed == "progress_override"
        if progress_override and status[successor] == "TK_Active" and link_type in ("FS", "SS"):
            # Progress Override: a started successor's start is an actual, so a link to it
            # binds no late date; links to its finish (FF, SF) still do (H5-06 A1030
            # against H3-03 A1030)
            return False
        is_start_link_or_done = link_type in ("SS", "SF") or status[successor] == "TK_Complete"
        if not late and progress_override and status[code] == "TK_Active" and is_start_link_or_done:
            # Progress Override again: the free float of work under way runs past its own
            # start-type links (its start is an actual too) and past finished successors,
            # to whatever is left (H2-05 A1030, H2-04 A1110; the former counter-examples
            # H4-08 A1010, H12-07 A1120, H17-04 A1040 now agree, see docs/backlog.md)
            return False
        if status[successor] == "TK_Complete" and not self.retain:
            return self.reads_actual_dates(successor, late)
        return True

    def reads_actual_dates(self, successor, late: bool) -> bool:
        """Actual Dates: the backward pass uses the actual dates of a successor that has started."""
        return (
            late
            and self.options.progressed == "actual_dates"
            and self.status[successor] != "TK_NotStart"
            and pd.notna(self.inputs[successor].get("act_start_date"))
        )

    def successor_limit(self, code, successor, link_type: str, lag: float, late: bool) -> pd.Timestamp:
        """Latest date one binding link allows: the successor's date the link reads, less the lag. Against
        early dates (free float, As Late As Possible) an SS / SF lag is the one the forward pass laid, the time
        ``code`` sat suspended left out (P6 23.12.1, probes ZZ-CPP-SPLR, -SPLN P1; 26.8 not measured)."""
        if late and self.retain and self.status[successor] == "TK_Complete":
            return self.carried_late_limit(code, successor, link_type, lag)
        successor_start, successor_finish = self.successor_dates(successor, late)
        link_axis = self.lag_axis(code, successor)
        if not late and link_type in ("SS", "SF"):
            lag = self.lag_with_suspension(code, link_axis, lag)
        read_date = successor_start if link_type in ("FS", "SS") else successor_finish
        return self.shift(link_axis, read_date, -self.lag_to_take_back(code, link_type, lag, link_axis))

    def carried_late_limit(self, code, successor, link_type: str, lag: float) -> pd.Timestamp:
        """Late date a finished successor passes back under Retained Logic.

        The late date its own successors give it, less this link's lag: in full for FS / FF (it
        runs from a finish still to come: H1-08 A1020), the part not yet expired since the actual
        start for SS / SF (H6-07 A1030), a lead from started work not at all; between two finished
        activities only the carried date passes (H1-08 A1050). MPXJ drops the FS lag; P6 does not.
        """
        carried_late = self.lcarry[successor]
        if self.status[code] == "TK_Complete":
            return carried_late
        link_axis = self.lag_axis(code, successor)
        return self.shift(link_axis, carried_late, -self.lag_to_take_back(code, link_type, lag, link_axis))

    def successor_dates(self, successor, late: bool) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Start and finish of a successor a link is measured from: its late dates in the backward
        pass, its early ones for the free float."""
        if self.reads_actual_dates(successor, late):
            # the finish of a finished successor as finished_dates placed it: its actual finish, or its
            # actual start when the file gives no finish
            successor_finish = (
                self.early_finish[successor] if self.status[successor] == "TK_Complete" else self.late_finish[successor]
            )
            return self.inputs[successor].get("act_start_date"), successor_finish
        if self.status[successor] == "TK_Complete" and not late and self.retain:
            # free float against a finished successor: it sits at its carried date
            return self.carry[successor], self.carry[successor]
        if late:
            return self.late_start[successor], self.late_finish[successor]
        return self.remaining_start[successor], self.early_finish[successor]

    def lag_to_take_back(self, code, link_type: str, lag: float, link_axis: TimeAxis) -> float:
        """Lag of a link out of ``code`` that still separates it from its successor."""
        if self.status[code] == "TK_Complete":
            # finished (Retained Logic, see lcarry): only the lag not yet expired since its
            # actual finish (FS, FF) or start (SS, SF) still counts; a lead is dropped (MPXJ)
            measured_from = self.inputs[code].get("act_end_date" if link_type in ("FS", "FF") else "act_start_date")
            done_lag = (
                max(0, link_axis.between(measured_from, self.data_date))
                if measured_from is not None and pd.notna(measured_from)
                else 0
            )
            return max(0.0, lag - done_lag) if lag > 0 else 0.0
        if link_type in ("FS", "FF"):
            return lag
        if lag < 0 and self.status[code] == "TK_Active":
            return 0.0  # a lead from work already started no longer pulls it earlier (MPXJ)
        # SS / SF from a started activity: the forward pass only waits for the lag not
        # yet expired, so the backward pass mirrors that, or a driving link would leave
        # negative float on an unconstrained network.
        return self.unexpired(code, link_axis, lag)

    def place_late(
        self, code, axis, activity_kind, duration, late_start_bounds, late_finish_bounds, alap: bool = False
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Latest start and finish within the bounds; ``alap`` when placing early dates, where a task
        with work left starts on an opening, not on the close a start bound is written at (H6-07 A1010)."""
        if code not in self.rsrc_dep or activity_kind != "task":
            link_finishes = [] if alap else self.successor_limits(code, late=True)[1]
            start, finish = _late(axis, activity_kind, duration, late_start_bounds, late_finish_bounds, link_finishes)
            if alap and activity_kind == "task" and duration:
                start = axis.snap_start(start)
            return start, finish
        if alap:
            return self.slid_resource_dates(code, axis, duration, late_start_bounds, late_finish_bounds)
        # Mirror of rsrc_early: the bounds are taken on the activity calendar first (H10-04
        # A1220: a successor's late start Tue 08:00 is Mon 16:00 on a Mon-Sat 08-16 activity,
        # the 24 h resource then runs back from there), then each driving assignment is
        # placed on its resource calendar (H9-08 A1230: the resource's holiday moves it)
        driving = self.driving(code)
        extra_minutes = self.extra_hours.get(code, 0.0) * 60
        durations = {
            assignment.taskrsrc_id: self.assignment_minutes.get(
                assignment.taskrsrc_id, self.base_minutes(code, assignment) + extra_minutes
            )
            for assignment in driving
        }
        late_start_bound = min(late_start_bounds) if late_start_bounds else None
        late_finish_bound = min(late_finish_bounds) if late_finish_bounds else None
        placement = place_backward(axis, driving, durations, late_finish_bound, late_start_bound)
        self.assignment_late.update(placement.assignment_dates)
        return placement.start if alap else start_printed_at_bound(axis, placement), placement.finish

    def backward(self) -> None:
        """Late dates: the latest each activity can start and finish without delaying the
        project end.

        Walks the topological order backwards, so every successor is already dated. For an
        open activity it collects "not after" dates (upper bounds) and keeps the earliest:
        the project end (the "must finish by" date the planner may set, else the latest
        early finish), each successor's late date less the lag, read through the same
        relationship types in the other direction (``successor_limits``), links to other
        projects and constraints. Late start = late finish -
        remaining duration on the activity's calendar (``place_late``).

        Total float (computed later, ``floats``) is late finish - early finish: how much the
        activity can slip before the project end moves. 0 = critical: any delay moves the end.

        Example: B (2 days) must finish by Friday 17:00 for its successor: late finish
        Friday 17:00, late start Thursday 08:00; with B's early finish on Wednesday 17:00 its
        float is 2 days.
        """
        end_anchor = self.options.must_finish_by if self.options.must_finish_by is not None else self.finish
        for code in reversed(self.order):
            if self.status[code] == "TK_Complete":
                if self.retain:
                    self.lcarry[code] = self.late_date_passed_back(code, end_anchor)
                continue
            late_start_bounds, late_finish_bounds = self.late_bounds(code, end_anchor)
            self.late_start[code], self.late_finish[code] = self.place_late(
                code, self.cal_ax[code], self.kind(code), self.dur_min(code), late_start_bounds, late_finish_bounds
            )

    def late_date_passed_back(self, code, end_anchor: pd.Timestamp) -> pd.Timestamp:
        """Late date finished work hands its predecessors under Retained Logic: the earliest its
        successors allow, else the project end. With "Make open-ended activities critical", work without
        any successor link is an open end at the date it carries, never past the project end (P6
        23.12.1, probe E1 of oc-edges-xc-2026-10-18; corpus H26-09 A1200)."""
        if self.options.open_critical and code not in self.linked_on:
            return min(self.carry[code], end_anchor)
        late_start_bounds, late_finish_bounds = self.successor_limits(code, late=True)
        return min(late_start_bounds + late_finish_bounds + [end_anchor])

    def late_bounds(self, code, end_anchor: pd.Timestamp) -> tuple[list, list]:
        """Latest dates an open activity may start at and finish at ("not after" bounds): what follows
        it and the project end, then its constraints; a mandatory date replaces them, except under a
        Mandatory Finish with an expected finish in force: the late finish is then the lesser of the
        successors' bound and the date."""
        following_start_bounds, following_finish_bounds = self.bounds_of_what_follows(code, end_anchor)
        pinned, constraint_start_bounds, constraint_finish_bounds = self.late_constraints(code)
        if pinned is None:
            if self.is_start_pinned_by_constraint(code):
                pins = [self.resource_pin_finish(code, date) for date in constraint_start_bounds]
                constraint_start_bounds, constraint_finish_bounds = [], pins + constraint_finish_bounds
            return (
                following_start_bounds + constraint_start_bounds,
                following_finish_bounds + constraint_finish_bounds,
            )
        end, date = pinned
        # a second constraint of the same end tighter than the mandatory date still
        # holds (H23-08 A1220: Finish On or Before four days before the Mandatory
        # Finish is the late finish); under a Mandatory Start, so does a finish date in the
        # second slot (H26-08 A1280: the late finish is the second date, the late start follows).
        # Not measured: a start date in the second slot under a primary Mandatory Finish (no corpus
        # or probe activity has it); it bounds nothing here, as before
        # The project's late finish still caps the pin: P6 keeps the late finish it gives and the late
        # start that much earlier, so the float goes negative; a pin before it holds (probes
        # ZZ-CPP-MSNP, -MSNR; corpus H12-09 A1330, H28-12 A1200). P6 23.12.1, 26.8 not measured
        if end == "start":
            start = min([date] + constraint_start_bounds)
            if code in self.rsrc_dep and self.kind(code) == "task":
                return [], [self.resource_pin_finish(code, start), end_anchor] + constraint_finish_bounds
            return [start], constraint_finish_bounds + [end_anchor]
        if self.has_expected_finish(code):
            # With an expected finish in force the Mandatory Finish date no longer pins work not
            # started, whether or not the expected finish sets the duration: the late finish is
            # the lesser of what the successors allow and the date. P6 23.12.1 (26.8 not
            # measured): probes xf-mandatory M1, M3, M9, M11, F3; held-out corpus H29-02 A1160,
            # H29-05 A1110, H29-11 A1230, H25-05 A1150 (resource-dependent), H23-07 A1250 (finish
            # milestone), H25-02 A1240 (an FF bound later than the expected finish). Not
            # measured: an expected finish after the date for a milestone, a start milestone, a
            # secondary constraint. Work under way never gets here (late_constraints)
            return following_start_bounds, following_finish_bounds + [date]
        return [], [min([date, end_anchor] + constraint_finish_bounds)]

    def is_start_pinned_by_constraint(self, code) -> bool:
        """True where a Start On or Start On or Before pins a late finish instead of bounding the late start."""
        return code in self.followed_span and self.kind(code) == "task"

    def resource_pin_finish(self, code, pinned_start: pd.Timestamp) -> pd.Timestamp:
        """Late finish a Mandatory Start, a Start On or a Start On or Before pins on resource-dependent
        work: the date's next opening on the activity calendar plus the span, on that calendar, of the
        early dates the successors follow (``first_placement``: under an expected finish on work not
        started, the second placement), or the stored remaining duration when the work has no placement.
        The assignments then run back from it (``place_backward``).

        Observed on P6 23.12.1, not explained: corpus H16-04 A1320, H24-10 A1130; probes QE4, RE1,
        MX1. 26.8 not measured.
        """
        axis = self.cal_ax[code]
        opening = axis.snap_start(pinned_start)
        span = self.followed_span.get(code, self.dur_min(code))
        return axis.add(opening, span, finish=True) if span > 0 else opening

    def bounds_of_what_follows(self, code, end_anchor: pd.Timestamp) -> tuple[list, list]:
        """Bounds the successors give, the project end and the late date a link to another project gives."""
        late_start_bounds, late_finish_bounds = self.successor_limits(code, late=True)
        if not late_start_bounds and not late_finish_bounds:
            # "Make open-ended activities critical": the late finish of an activity
            # without any successor link is its early finish, never past the project's
            # Must Finish By (H25-05 A1380); one whose successors bind nothing (finished,
            # a WBS summary) is not open-ended and ends at the project's end (H27-04 A1390)
            open_end = code not in self.linked_on
            late_finish_bounds.append(
                min(self.early_finish[code], end_anchor) if self.options.open_critical and open_end else end_anchor
            )
        else:
            # No late finish after the project's: an activity whose successors only bound
            # its start (SS, SF) would otherwise float past the end, and so would its
            # predecessors. P6 23.12.1 does so on the held-out corpus: H1-08 A1170 (latest
            # early finish), H3-08 A1290 and H4-04 A1260 (Must Finish By); 26.8 not measured.
            late_finish_bounds.append(end_anchor)
        external_date = self.inputs[code].get("external_late_end_date")
        if self.options.honor_external and external_date is not None and pd.notna(external_date):
            late_finish_bounds.append(pd.Timestamp(external_date))
            self.external.add(code)
        return late_start_bounds, late_finish_bounds

    def late_constraints(self, code) -> tuple[tuple[str, pd.Timestamp] | None, list, list]:
        """The mandatory date of the activity if any (its end, the date), and the bounds its other
        constraints give to its late start and to its late finish.

        Work under way has no mandatory date in the backward pass: P6 23.12.1 gives it the late dates
        of the network (probes oc-edges-xc U3, U6; held-out corpus H3-02 A1050, H8-06 A1010). 26.8
        not measured.
        """
        pinned = None
        start_bounds: list[pd.Timestamp] = []
        finish_bounds: list[pd.Timestamp] = []
        started = self.status[code] == "TK_Active"
        if started and self.is_late_side_dropped(code):
            return pinned, start_bounds, finish_bounds
        for constraint_type, date in self.constraints(code):
            if constraint_type in MANDATORY and not started:
                pinned = (MANDATORY[constraint_type], date)
            elif LATE_LIKE.get(constraint_type) == "start" and not started:
                start_bounds.append(date)
            elif LATE_LIKE.get(constraint_type) == "finish":
                finish_bounds.append(date)
        return pinned, start_bounds, finish_bounds

    def is_late_side_dropped(self, code) -> bool:
        """Whether work under way loses both its constraints on the late side: a Start On or Before, a
        Mandatory Start or a Mandatory Finish in either slot. P6 23.12.1 on the probes h1-situations
        (P7, P10, P14, K10: a Finish On or Before beside one of them is dropped too; beside a Start On or
        After or a Start On it holds, P8, P9) and h27-causes (KB1-KB5: a Finish On or Before and a
        Mandatory Finish in either order; KB6, KB7 each alone). 26.8 not measured. Not measured: a
        Finish On beside a Mandatory Finish; it is dropped here as the rule is stated."""
        return any(constraint_type in DROPS_LATE_SIDE_UNDER_WAY for constraint_type, _ in self.constraints(code))

    # --- float, as late as possible ------------------------------------------------------------
    def floats(self) -> None:
        """Float of each open activity: how much it can slip.

        - total float: late finish - early finish (or the start, per the project's option),
          in working hours of the activity's calendar: slip before the project end moves
        - free float: slip before the first successor moves (the gap to the earliest date a
          successor imposes)

        Example: B finishes Wednesday 17:00, its only successor C (finish-to-start, no lag)
        starts Friday 08:00 at the earliest because of another predecessor: B's free float is
        Thursday, 8 h; its total float may be larger if C itself has float.

        An "as late as possible" activity is moved right by its free float here. The walk is
        in reverse order, so such an activity sees its successors already moved, and free
        float is measured against the dates P6 finally shows."""
        for code in reversed(self.open_):
            axis = self.cal_ax[code]
            start_limits, finish_limits = self.successor_limits(code, late=False)
            if self.is_as_late_as_possible(code):
                if not start_limits and not finish_limits:
                    finish_limits = [self.finish]
                self.move_to_late_dates(code, axis, start_limits, finish_limits)
            self.free_float_hr[code] = self.free_float(code, axis, start_limits, finish_limits)
            self.total_float_hr[code] = self.total_float(code, axis)

    def is_as_late_as_possible(self, code) -> bool:
        """As Late As Possible moves the remaining work of started activities too
        (H27-05 A1170: in progress, remaining 3 h, placed at its late dates)."""
        return "CS_ALAP" in (self.inputs[code].get("cstr_type"), self.inputs[code].get("cstr_type2"))

    def move_to_late_dates(self, code, axis, start_limits: list, finish_limits: list) -> None:
        """Early dates of an "as late as possible" activity, moved to the latest its successors' early
        dates allow, when that is later; its driving assignments follow. The late dates of the backward
        pass are left as they were.

        Later means a later finish, or, on resource-dependent work, the same finish with a later start: a
        resource with time to spare before the finish starts later though the finish stays (H29-12 A1150,
        one P6 23.12.1 activity; 26.8 not measured)."""
        # only its driving assignments are written by the placement: those alone are put back
        driving = self.driving(code) if code in self.rsrc_dep else []
        late_ids = [assignment.taskrsrc_id for assignment in driving]
        keep = {key: self.assignment_late[key] for key in late_ids if key in self.assignment_late}
        placed_start, placed_finish = self.place_late(
            code, axis, self.kind(code), self.dur_min(code), start_limits, finish_limits, alap=True
        )
        is_later = placed_finish > self.early_finish[code]
        if code in self.rsrc_dep and placed_finish == self.early_finish[code]:
            is_later = placed_start > self.remaining_start[code]
        if is_later:
            self.early_finish[code], self.remaining_start[code] = placed_finish, placed_start
            if self.status[code] == "TK_NotStart":
                self.early_start[code] = placed_start
            for key in late_ids:
                self.assignment_early[key] = self.assignment_late[key]
        for key in late_ids:
            self.assignment_late.pop(key, None)
        self.assignment_late.update(keep)

    def free_float(self, code, axis, start_limits: list, finish_limits: list) -> float:
        """Hours the activity can slip before the first successor moves, on the activity's calendar."""
        gaps = [axis.between(self.early_finish[code], limit) / 60 for limit in finish_limits] + [
            axis.between(self.remaining_start[code], limit) / 60 for limit in start_limits
        ]
        # open end: free float runs to the project's early finish, not to "must finish by"
        free_float_hr = (
            max(0.0, min(gaps)) if gaps else max(0.0, axis.between(self.early_finish[code], self.finish) / 60)
        )
        if self.is_as_late_as_possible(code) and not self.is_on_float_paths(code):
            # As Late As Possible work holds no free float, even where its slide stops short of its
            # successors; not on the paths of "Calculate multiple float paths" (probes ZZ-CPP-AFF, -HSM,
            # -KEA, -KF2, -KF3; corpus H23-02 A1220, H28-10 A1140). P6 23.12.1, 26.8 not measured.
            return 0.0
        in_force = self.has_expected_finish(code) or code in self.ignored_expected_finish
        if in_force or self.is_unstarted_under_mandatory(code):
            # P6 23.12.1 gives no free float to an activity with an expected finish in force,
            # whether or not it sets the duration (held-out corpus: 707 of 707; H1-08 A1090,
            # H5-01 A1120), nor to unstarted work under a primary Mandatory Start / Finish
            # (508 of 508; probes: 76 of 76, e.g. oc-edges-xc E14). Observed, not explained;
            # 26.8 not measured.
            return 0.0
        return free_float_hr

    def is_start_float_run_to_late_finish(self, code) -> bool:
        """Whether P6 runs the start float to the late finish less the span, not to the late start.

        It does under FT_Start and FT_Total, on every activity (a level of effort too: its finish
        float), and on resource-dependent work under way under Progress Override, but not under FT_SS,
        the code P6's own dialog writes for "Start Float" (probes ZZ-CPP-RDTF, -FA2; corpus H9-01
        A1280, H11-10 A1220, H20-05 A1040). Under Retained Logic work under way keeps its own late
        start (probe ZZ-CPP-RDTR). P6 23.12.1, 26.8 not measured.
        """
        float_type = self.options.float_type
        if float_type in ("FT_Start", "FT_Total"):
            return True
        if code not in self.rsrc_dep or float_type == "FT_SS":
            return False
        return self.status[code] == "TK_Active" and self.options.progressed == "progress_override"

    def start_float_to_late_finish(self, code, axis, finish_float: float) -> float:
        """That start float: the finish float, or, for As Late As Possible work stretched to its start
        bound, from the bound's opening to the late finish less the working time it spanned before the
        slide (corpus H27-04 A1220). That span, not the stored duration, rests on one P6 activity where
        the two differ (H30-05 A1550); P6 23.12.1, 26.8 not measured."""
        if code not in self.stretched_from:
            return finish_float
        opening, duration_before = self.stretched_from[code]
        return axis.between(opening, axis.add(self.late_finish[code], -duration_before, finish=False)) / 60

    def has_multiple_float_paths(self) -> bool:
        """Whether the project asks P6 to calculate multiple float paths."""
        return (self.snapshot.options.get("sched", {}) or {}).get("enable_multiple_longest_path_calc") == "Y"

    def is_on_float_paths(self, code) -> bool:
        """True when the project calculates multiple float paths and ``code`` is the activity they end at
        or leads into it; every activity where no end of the project is named (rule FK of the probes
        key-activity-2026-10-20)."""
        if not self.has_multiple_float_paths():
            return False
        return self.float_path_activities is None or code in self.float_path_activities

    @functools.cached_property
    def float_path_activities(self) -> set[str] | None:
        """The activity the float paths end at and all that lead into it, through links of any type;
        None when the options name no activity of the file as the end."""
        options = self.snapshot.options.get("sched", {}) or {}
        end_id = str(options.get("key_activity_for_multiple_longest_paths") or "")
        tasks = self.snapshot.tasks
        ends = tasks.loc[tasks["task_id"].astype(str) == end_id, "task_code"]
        if ends.empty:
            return None
        predecessors = self.snapshot.relationships.groupby("succ_code")["pred_code"].agg(list).to_dict()
        covered: set[str] = set()
        pending = [ends.iloc[0]]
        while pending:
            code = pending.pop()
            if code not in covered:
                covered.add(code)
                pending.extend(predecessors.get(code, []))
        return covered

    def is_unstarted_under_mandatory(self, code) -> bool:
        """True for work not started whose primary constraint is a dated Mandatory Start / Finish."""
        primary_type, primary_date = self.inputs[code].get("cstr_type"), self.inputs[code].get("cstr_date")
        return self.status[code] == "TK_NotStart" and primary_type in MANDATORY and pd.notna(primary_date)

    def total_float(self, code, axis) -> float:
        """Total float in hours of the activity's calendar, read the way the project's float option says."""
        finish_float = axis.between(self.early_finish[code], self.late_finish[code]) / 60
        start_float = axis.between(self.remaining_start[code], self.late_start[code]) / 60
        if self.is_start_float_run_to_late_finish(code):
            start_float = self.start_float_to_late_finish(code, axis, finish_float)
        which = FLOAT_TYPE.get(self.options.float_type, "finish")  # unknown code: P6's default
        if which == "finish" or (which == "min" and self.has_finish_float_only(code)):
            return finish_float
        if which == "start":
            return start_float
        return min(finish_float, start_float)

    def has_finish_float_only(self, code) -> bool:
        """True for an LOE under way under Progress Override: under "smallest float" P6 shows its finish float
        (corpus H22-10 A1180, one activity; the corpus repository's changelog v2.10.21 states it). 23.12.1,
        observed, not explained."""
        is_override = self.options.progressed == "progress_override"
        return is_override and self.is_loe[code] and self.is_loe_under_way(code)

    def is_loe_under_way(self, code) -> bool:
        """True when the file has the LOE in progress, or when the earliest of its predecessor dates has come by
        the data date: the actual start of an SS predecessor, or the actual finish of a finished FS one, plus
        the lag. P6 starts it when it schedules (corpus changelog v2.10.22)."""
        if self.status[code] == "TK_Active":
            return True
        dates = []
        for predecessor, link_type, lag in self.loe_preds[code]:
            is_finished = self.status[predecessor] == "TK_Complete"
            column = "act_start_date" if link_type == "SS" else "act_end_date"
            actual = self.inputs[predecessor].get(column)
            if (link_type == "SS" or (link_type == "FS" and is_finished)) and pd.notna(actual):
                dates.append(self.shift(self.lag_axis(predecessor, code), actual, lag))
        return bool(dates) and self.cal_ax[code].between(self.data_date, min(dates)) <= 0

    # --- level of effort: spans what drives it ------------------------------------------------
    def level_of_effort(self) -> None:
        """Dates of level-of-effort activities (LOE): bars that span other work and drive
        nothing, for example site management for the length of a phase. An LOE has no
        duration of its own: it starts with the earliest work it is tied to and finishes
        with the latest.

        Example: "Supervision" tied to the start of A (Monday) and to the finish of D
        (Friday the week after) runs Monday to that Friday, and stretches if D slips.

        Detail: each relationship ties the end of the LOE it names: start-type ends (SS, FS
        predecessors; SS, SF successors) give its start, finish-type ends (FF, SF
        predecessors; FF, FS successors) its finish. An FF predecessor and an FF successor to
        the same activity give the same finish (Boyle, "constructing LOE activities in P6").
        It runs from the earliest start to the latest finish. Its late dates come the same
        way from the late dates of the activities it is tied to; a finished task contributes
        through an FS link by its actual finish plus the lag, and through an SS link by the
        late date it passes back (``lcarry``) plus the lag; with no start-type link
        left, or one later than the late finish, the late start is the late finish. Float as
        for any activity, free float 0 (H8-01 A1160, H10-11 A1210).
        """
        for code in self.loe_codes:
            if self.status[code] == "TK_Complete":
                self.early_start[code], self.early_finish[code] = self.finished_dates(code)
                continue
            self.record_loe_early_dates(code)
            self.record_loe_late_dates(code)

    def record_loe_early_dates(self, code) -> None:
        """Keep the early dates of an unfinished LOE: from the earliest start it is tied to, never before
        the data date, to the latest finish it is tied to; under way, it shows its actual start, when the
        file gives one, and its remaining start is the data date."""
        axis = self.cal_ax[code]
        tied_starts, tied_finishes = self.early_dates_tied_to(code)
        is_active = self.status[code] == "TK_Active"
        actual_start = self.inputs[code].get("act_start_date") if is_active else None
        if is_active and pd.isna(actual_start):
            # as a task under way without an actual start (record_early): it starts with what it is tied to
            self.warnings.append(f"{code}: in progress without an actual start")
        if actual_start is not None and pd.notna(actual_start):
            loe_start = actual_start
        elif tied_starts:
            loe_start = axis.snap_start(max(self.data_date, min(tied_starts)))
        else:
            loe_start = axis.snap_start(self.data_date)
        loe_finish = self.loe_early_finish(axis, tied_finishes, loe_start)
        earliest_finish = axis.snap_start(max(loe_start, self.data_date))
        self.early_start[code], self.early_finish[code] = loe_start, max(loe_finish, earliest_finish)
        self.remaining_start[code] = axis.snap_start(self.data_date) if is_active else loe_start

    def loe_early_finish(
        self, axis: TimeAxis, tied_finishes: list[pd.Timestamp], loe_start: pd.Timestamp
    ) -> pd.Timestamp:
        """Early finish of an LOE before the data date is applied: the latest finish it is tied to; tied
        to none, the project finish; and its own start when the project has no finish."""
        if tied_finishes:
            return axis.snap_finish(max(tied_finishes))
        if self.finish is not None:
            return axis.snap_finish(self.finish)
        return loe_start

    def early_dates_tied_to(self, code) -> tuple[list[pd.Timestamp], list[pd.Timestamp]]:
        """Early dates the relationships of an LOE give to its start, and those they give to its finish."""
        tied_starts: list[pd.Timestamp] = []
        tied_finishes: list[pd.Timestamp] = []
        for predecessor, link_type, lag in self.loe_preds[code]:
            tied_date = self.early_date_through_predecessor(predecessor, code, link_type, lag)
            (tied_starts if link_type in LOE_START_FROM_PREDECESSOR else tied_finishes).append(tied_date)
        for successor, link_type, lag in self.loe_succs[code]:
            tied_date = self.early_date_through_successor(code, successor, link_type, lag)
            (tied_starts if link_type in LOE_START_FROM_SUCCESSOR else tied_finishes).append(tied_date)
        return tied_starts, tied_finishes

    def early_date_through_predecessor(self, predecessor: str, code: str, link_type: str, lag: float) -> pd.Timestamp:
        """Early date a predecessor gives to the LOE ``code``: its remaining start (SS, SF) or its early
        finish (FS, FF) plus the lag; from work under way, an SS or SF link runs from the data date."""
        link_axis = self.lag_axis(predecessor, code)
        if link_type in ("SS", "SF") and self.status[predecessor] == "TK_Active":
            # from the data date plus the unexpired lag (H10-01 A1300, H12-08 A1290)
            return self.shift(link_axis, self.data_date, self.unexpired(predecessor, link_axis, lag))
        measured_from = (
            self.remaining_start[predecessor] if link_type in ("SS", "SF") else self.early_finish[predecessor]
        )
        return self.shift(link_axis, measured_from, lag)

    def early_date_through_successor(self, code: str, successor: str, link_type: str, lag: float) -> pd.Timestamp:
        """Early date a successor gives to the LOE ``code``: its remaining start (SS, FS) or its early
        finish (FF, SF), less the lag. An FS successor already under way gives its actual start (corpus H14-01
        A1310, H23-04 A1350)."""
        measured_to = self.remaining_start[successor] if link_type in ("SS", "FS") else self.early_finish[successor]
        actual_start = self.inputs[successor].get("act_start_date")
        if link_type == "FS" and self.status[successor] == "TK_Active" and pd.notna(actual_start):
            measured_to = actual_start
        return self.shift(self.lag_axis(code, successor), measured_to, -lag)

    def record_loe_late_dates(self, code) -> None:
        """Keep the late dates and the floats of an unfinished LOE: to the latest late finish it is tied
        to, or the project finish; from the earliest late start it is tied to, or its late finish."""
        axis = self.cal_ax[code]
        tied_late_starts, tied_late_finishes = self.late_dates_tied_to(code)
        open_end = axis.snap_finish(self.finish) if self.finish is not None else self.early_finish[code]
        late_finish = axis.snap_finish(max(tied_late_finishes)) if tied_late_finishes else open_end
        late_start = late_finish
        if tied_late_starts:
            # never after the late finish (H10-01 A1300)
            late_start = min(axis.snap_start(min(tied_late_starts)), late_finish)
        self.late_start[code], self.late_finish[code] = late_start, late_finish
        self.total_float_hr[code] = self.total_float(code, axis)
        self.free_float_hr[code] = 0.0

    def late_dates_tied_to(self, code) -> tuple[list[pd.Timestamp], list[pd.Timestamp]]:
        """Late dates the relationships of an LOE give to its start, and those they give to its finish.
        A finished successor gives none, nor does, under Progress Override, an SS or SF predecessor under
        way."""
        tied_late_starts: list[pd.Timestamp] = []
        tied_late_finishes: list[pd.Timestamp] = []
        for predecessor, link_type, lag in self.loe_preds[code]:
            if self.status[predecessor] == "TK_Complete":
                tied_late_starts.extend(
                    self.late_starts_through_finished_predecessor(predecessor, code, link_type, lag)
                )
            elif not self.is_silent_on_late_start(predecessor, link_type):
                tied_date = self.late_date_through_predecessor(predecessor, code, link_type, lag)
                (tied_late_starts if link_type in LOE_START_FROM_PREDECESSOR else tied_late_finishes).append(tied_date)
        for successor, link_type, lag in self.loe_succs[code]:
            if self.status[successor] == "TK_Complete":
                continue
            tied_date = self.late_date_through_successor(code, successor, link_type, lag)
            (tied_late_starts if link_type in LOE_START_FROM_SUCCESSOR else tied_late_finishes).append(tied_date)
        return tied_late_starts, tied_late_finishes

    def is_silent_on_late_start(self, predecessor: str, link_type: str) -> bool:
        """True for an SS or SF link from a predecessor under way, under Progress Override: an LOE's late
        start takes nothing from it (corpus H15-02 A1370, H14-09 A1320; observed, not explained)."""
        is_under_way = self.status[predecessor] == "TK_Active"
        return is_under_way and link_type in ("SS", "SF") and self.options.progressed == "progress_override"

    def late_date_through_predecessor(self, predecessor: str, code: str, link_type: str, lag: float) -> pd.Timestamp:
        """Late date a predecessor gives to the LOE ``code``: its late start (SS, SF) or late finish
        (FS, FF), plus the lag."""
        measured_from = self.late_start[predecessor] if link_type in ("SS", "SF") else self.late_finish[predecessor]
        return self.shift(self.lag_axis(predecessor, code), measured_from, lag)

    def late_date_through_successor(self, code: str, successor: str, link_type: str, lag: float) -> pd.Timestamp:
        """Late date a successor gives to the LOE ``code``: its late start (SS, FS) or late finish (FF, SF),
        less the lag. An FS successor already under way gives its actual start (corpus H23-04 A1350,
        H14-01 A1310, H20-05 A1310; observed, not explained)."""
        measured_to = self.late_start[successor] if link_type in ("SS", "FS") else self.late_finish[successor]
        actual_start = self.inputs[successor].get("act_start_date")
        if link_type == "FS" and self.status[successor] == "TK_Active" and pd.notna(actual_start):
            measured_to = actual_start
        return self.shift(self.lag_axis(code, successor), measured_to, -lag)

    def late_starts_through_finished_predecessor(
        self, predecessor: str, code: str, link_type: str, lag: float
    ) -> list[pd.Timestamp]:
        """Late start a finished predecessor gives to the LOE ``code``, in a list, empty when it gives
        none: through an SS link, the late date it passes back (``lcarry``) plus the lag; through an FS
        link from a task, its actual finish plus the lag; through an FS link from a start milestone, the
        late date it passes back plus the lag (Retained Logic; corpus H10-09 A1150, H8-02 A1250)."""
        is_from_start_milestone = link_type == "FS" and self.inputs[predecessor]["task_type"] == "TT_Mile"
        if (link_type == "SS" or is_from_start_milestone) and predecessor in self.lcarry:
            return [self.shift(self.lag_axis(predecessor, code), self.lcarry[predecessor], lag)]
        if link_type == "FS" and self.kind(predecessor) == "task":
            actual_finish = self.inputs[predecessor].get("act_end_date")
            if actual_finish is not None and not pd.isna(actual_finish):
                return [self.shift(self.lag_axis(predecessor, code), actual_finish, lag)]
        return []

    # --- longest path ------------------------------------------------------------------------
    def _ends_project(self, code, enders: list[str]) -> bool:
        """``code`` finishes at the project finish. Equal to the minute; or, when only milestones
        set the project finish, no working minute of ``code``'s calendar between its finish and
        the project finish (Fri 17:00 before a finish milestone written Mon 08:00).
        To test in P6 (plan, P6 measurement 6.5): Oracle states "equal" without saying whether
        working time counts; this reading is the maintainer's until then. When the milestone is
        on another calendar, the gap is still read as 0 on ``code``'s calendar, with a warning."""
        finish = self.early_finish[code]
        if finish == self.finish:
            return True
        if pd.isna(finish) or pd.isna(self.finish):
            return False
        if not enders or any(self.kind(c) == "task" for c in enders):
            return False
        if self.cal_ax[code].between(finish, self.finish) != 0:
            return False
        own = self.inputs[code]["clndr_id"]
        for ender in enders:
            other = self.inputs[ender]["clndr_id"]
            if other != own:
                gap = self.cal_ax[ender].between(finish, self.finish)
                warning = (
                    f"{code}: on the longest path, finishing {finish} before the finish milestone {ender} at "
                    f"{self.finish}; 0 working minutes on its calendar {own}, {gap} on {ender}'s calendar {other} "
                    "(read as 0, to test in P6)"
                )
                if warning not in self.warnings:
                    self.warnings.append(warning)
        return True

    def longest_path(self) -> set[str]:
        """From the activities that finish last, back through driving links (Oracle:
        "activities that have an early finish equal to the latest calculated early finish
        for the project", then "all driving relationships for those activities")."""
        longest: set[str] = set()
        pending = self.longest_path_ends()
        while pending:
            code = pending.pop()
            if code in longest:
                continue
            longest.add(code)
            pending.extend(self.driving_predecessors(code))
        # A level-of-effort activity is on the path when one of its links into a longest-path
        # activity drives that activity's date (P6 20.12 export: LOE spanning two activities
        # of the path, SS from the first, FF into the second, flagged). Its own dates come from
        # its links, so the trace stops there.
        for loe in self.loe_codes:
            if self.is_loe_driving_one_of(loe, longest):
                longest.add(loe)
        return longest

    def longest_path_ends(self) -> list[str]:
        """Unfinished activities that finish at the project finish: where the trace starts."""
        # the activities whose early finish is the project finish, found once per trace
        enders = [code for code in self.nodes if self.early_finish[code] == self.finish]
        return [code for code in self.open_ if self._ends_project(code, enders)]

    def driving_predecessors(self, code) -> list[str]:
        """Unfinished predecessors whose link drives a date of ``code``."""
        return [
            predecessor
            for predecessor, link_type, lag in self.preds[code]
            if self.is_driving_link(predecessor, code, link_type, lag)
        ]

    def is_driving_link(self, predecessor: str, code: str, link_type: str, lag: float) -> bool:
        """True when the link from ``predecessor`` drives a date of ``code`` (Oracle, web services
        Relationship.Driving: "this relationship determines the early dates for the successor activity").
        A finished predecessor drives nothing, nor does any link into finished work; work under way has
        no driving link under Progress Override: its logic is ignored."""
        if not self.can_drive(predecessor, code):
            return False
        if predecessor not in self.early_finish or code not in self.early_finish:
            return False
        bound = self.early_bound_through(predecessor, code, link_type, lag)
        return self.is_driven_by(code, link_type, bound)

    def can_drive(self, predecessor: str, code: str) -> bool:
        """False when no date makes the link drive: finished work at either end, or Progress Override."""
        if self.status[predecessor] == "TK_Complete" or self.status[code] == "TK_Complete":
            return False
        return self.status[code] != "TK_Active" or self.options.progressed != "progress_override"

    def driving_links(self) -> pd.DataFrame:
        """Every relationship of the run (LINK_COLS) and whether it drives its successor."""
        rows = []
        for code, links in self.preds.items():
            for predecessor, link_type, lag in links:
                driving = self.is_driving_link(predecessor, code, link_type, lag)
                rows.append({"pred_code": predecessor, "succ_code": code, "type": link_type, "driving": driving})
        return pd.DataFrame(rows, columns=LINK_COLS)

    def driving_on_p6_dates(self) -> pd.DataFrame:
        """``driving_links`` on the dates P6 stored: read, the passes not run."""
        self._read_p6_dates()
        relationships = self.snapshot.relationships
        ends = zip(relationships["pred_code"], relationships["succ_code"], relationships["type"], strict=True)
        p6_bounds = {link: bound for link, bound in zip(ends, relationships["aref"], strict=True) if pd.notna(bound)}
        rows = []
        for code, links in self.preds.items():
            for predecessor, link_type, lag in links:
                bound = p6_bounds.get((predecessor, code, link_type))
                driving = self._drives_on_p6_dates(predecessor, code, link_type, lag, bound)
                if driving is not None:
                    rows.append((predecessor, code, link_type, driving))
        return pd.DataFrame(rows, columns=LINK_COLS)

    def _read_p6_dates(self) -> None:
        """Take the remaining start and the early finish P6 stored for the open activities it dated in full."""
        dates = self.activities[["restart_date", "early_start_date", "reend_date", "early_end_date"]]
        starts = dates["restart_date"].fillna(dates["early_start_date"])
        finishes = dates["reend_date"].fillna(dates["early_end_date"])
        is_dated = starts.notna() & finishes.notna()
        self.remaining_start = starts[is_dated].to_dict()
        self.early_finish = finishes[is_dated].to_dict()

    def _drives_on_p6_dates(
        self, predecessor: str, code: str, link_type: str, lag: float, p6_bound: pd.Timestamp | None
    ) -> bool | None:
        """Tell whether the link drives on the dates P6 stored; None when P6 dated one of its ends in part.

        ``p6_bound``: TASKPRED.aref, the start the link allows its successor whatever the link's type
        (7,742 links of P6's exports, tests/test_driving.py).
        """
        if not self.can_drive(predecessor, code):
            return False
        if predecessor not in self.early_finish or code not in self.early_finish:
            return None
        if p6_bound is not None:
            return self.is_driven_by(code, "FS", p6_bound)
        return self.is_driven_by(code, link_type, self.early_bound_through(predecessor, code, link_type, lag))

    def early_bound_through(self, predecessor: str, code: str, link_type: str, lag: float) -> pd.Timestamp:
        """Earliest date a link from an unfinished predecessor allows ``code``: the predecessor's early
        finish (FS, FF) or the start an SS or SF link is measured from, plus the lag."""
        link_axis = self.lag_axis(predecessor, code)
        if link_type in ("FS", "FF"):
            return self.shift(link_axis, self.early_finish[predecessor], lag)
        predecessor_start, predecessor_lag = self.start_link(predecessor, link_type, link_axis, lag)
        return self.shift(link_axis, predecessor_start, predecessor_lag)

    def is_driven_by(self, code, link_type: str, bound: pd.Timestamp) -> bool:
        """True when the date a link allows is not before the date of ``code`` it bounds, its remaining
        start (FS, SS) or its early finish (FF, SF), in working time of its calendar. Past a mandatory date
        the link is overridden: the constraint sets the date (Oracle, P6 help: the longest path "is broken
        when activity dates are driven by constraints"; corpus H10-04 A1310, Mandatory Finish)."""
        own_instant = self.remaining_start[code] if link_type in ("FS", "SS") else self.early_finish[code]
        axis = self.cal_ax[code]
        if axis.work(bound) > axis.work(own_instant) and self.is_pinned(code):
            return False
        return axis.work(bound) >= axis.work(own_instant)

    def is_pinned(self, code) -> bool:
        """True when a mandatory start or finish sets the early dates of ``code``, not yet started."""
        if self.status[code] != "TK_NotStart":
            return False
        return any(constraint_type in MANDATORY for constraint_type, _ in self.constraints(code))

    def is_loe_driving_one_of(self, loe, longest: set[str]) -> bool:
        """True when a link from the unfinished LOE drives a date of one of the ``longest`` activities."""
        if self.status[loe] == "TK_Complete" or loe not in self.early_finish:
            return False
        for successor, link_type, lag in self.loe_succs[loe]:
            if successor not in longest:
                continue
            link_axis = self.lag_axis(loe, successor)
            measured_from = self.early_finish[loe] if link_type in ("FS", "FF") else self.remaining_start[loe]
            bound = self.shift(link_axis, measured_from, lag)
            if self.is_driven_by(successor, link_type, bound):
                return True
        return False

    # --- assignment dates --------------------------------------------------------------------
    def assignment_dates(self) -> pd.DataFrame:
        """Task dependent: the activity's remaining dates + assignment lag, for the assignment's
        own duration (units / units per hour) on the activity calendar. Checked against every
        assignment P6 stored in Hotel and Terminal (tests/test_cpm.py)."""
        rows = []
        for code, assignments in self.assignments_by_task.items():
            if code not in self.remaining_start or code not in self.late_start:
                continue
            for assignment in assignments:
                dates = self.early_and_late_dates(code, assignment)
                rows.append([assignment.taskrsrc_id, code, assignment.rsrc, assignment.driving, *dates])
        return pd.DataFrame(rows, columns=ASSIGNMENT_COLS)

    def early_and_late_dates(
        self, code: str, assignment: Assignment
    ) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp | None, pd.Timestamp | None]:
        """Remaining early start and finish, late start and finish of an assignment: those the forward
        pass placed for a driving assignment of resource-dependent work, with the late dates of the
        backward pass (none when it placed none), else those it takes from the activity."""
        if assignment.taskrsrc_id not in self.assignment_early:
            return self.dates_from_activity(code, assignment)
        assignment_start, assignment_finish = self.assignment_early[assignment.taskrsrc_id]
        late_assignment_start, late_assignment_finish = self.assignment_late.get(assignment.taskrsrc_id, (None, None))
        return assignment_start, assignment_finish, late_assignment_start, late_assignment_finish

    def dates_from_activity(
        self, code: str, assignment: Assignment
    ) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp | None, pd.Timestamp | None]:
        """Remaining early start and finish, late start and finish of an assignment the passes did not
        place: from the activity's remaining start and late start plus its lag, for its own duration, or
        the activity's when it has none."""
        duration_minutes = (
            assignment.duration_minutes if assignment.duration_minutes is not None else self.dur_min(code)
        )
        assignment_start = lagged_start(assignment, self.remaining_start[code])
        assignment_finish = finish_run_from(assignment, assignment_start, duration_minutes)
        late_start_after_lag = self.shift(assignment.axis, self.late_start[code], assignment.lag_minutes)
        # no work left: the late dates stay at the period end, as the task's (_late)
        late_assignment_start = (
            late_start_after_lag if not duration_minutes else assignment.axis.snap_start(late_start_after_lag)
        )
        late_assignment_finish = finish_run_from(assignment, late_assignment_start, duration_minutes)
        return assignment_start, assignment_finish, late_assignment_start, late_assignment_finish

    def slid_resource_dates(
        self, code, axis, duration, start_limits: list, finish_limits: list
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Dates "as late as possible" moves resource-dependent work to, its current ones when it stays.

        The bound is the earliest of what its FS / FF successors allow and, for an SS / SF one, that start plus
        the working time the early placement takes (not the duration stored: probes ZZ-CPP-QC2, -QC6, -RC1, -RC3;
        corpus H28-06 A1230). No slide without working time before the bound (ALZ; H25-01 A1310). The
        assignments run back from it, with no start bound; work with no work left runs forward from it (QF1,
        RF1; H28-12 A1080), as does a start off the activity calendar, from its next opening (ARU; H23-05
        A1060). P6 23.12.1, 26.8 not measured.
        """
        current = (self.remaining_start[code], self.early_finish[code])
        bounds = list(finish_limits)
        if start_limits:
            start_bound = min(start_limits)
            span = axis.between(*current) or duration  # no working span: the stored duration
            bounds.append(axis.add(start_bound, span, finish=True) if span > 0 else start_bound)
        bound = min(bounds)
        if axis.between(self.early_finish[code], bound) <= 0:
            return current
        driving = self.driving(code)
        durations = {assignment.taskrsrc_id: self.assignment_minutes.get(
            assignment.taskrsrc_id, self.base_minutes(code, assignment)) for assignment in driving}  # fmt: skip
        if not any(minutes > 0 for minutes in durations.values()):
            placement = place_forward(axis, driving, durations, axis.snap_start(bound), None, None)
        else:
            placement = self.slid_work(code, axis, driving, durations, duration, start_limits, finish_limits, bound)
        self.assignment_late.update(placement.assignment_dates)
        return placement.start, placement.finish

    def slid_work(self, code, axis, driving, durations, duration, start_limits, finish_limits, bound):
        """Placement of slid resource-dependent work that has work left: run back from the bound,
        stretched to an SS / SF bound it starts before, an off-hours start moved on to the next opening."""
        placement = place_backward(axis, driving, durations, bound, None)
        finish_bound = min(finish_limits) if finish_limits else None
        stretched = self.stretched_to_start_bound(
            axis, driving, durations, placement, duration, start_limits, finish_bound, bound
        )
        if stretched is not placement and not self.has_multiple_float_paths():
            span_before = axis.between(self.remaining_start[code], self.early_finish[code])
            self.stretched_from[code] = (axis.snap_start(min(start_limits)), span_before)
        opening = axis.snap_start(stretched.start)
        if opening != stretched.start:
            return place_forward(axis, driving, durations, opening, None, None)
        return stretched

    @staticmethod
    def stretched_to_start_bound(axis, driving, durations, placement, duration, start_limits, finish_bound, bound):
        """Slid work that starts before its SS / SF bound, placed back again from that bound.

        ``bound`` is the slide's own (``slid_resource_dates``). The remaining duration becomes the span
        the placement gives, or the duration stored for it where that is longer, carried from the SS /
        SF bound, no later than an FS / FF bound (probes ZZ-CPP-QB1, -KR1; corpus H27-04 A1220, H28-02
        A1410, H28-09 A1580). P6 23.12.1, 26.8 not measured. Under FT_Start and FT_Total the start float
        then runs from that bound (``start_float_to_late_finish``).
        """
        if not start_limits or axis.between(placement.start, min(start_limits)) <= 0:
            return placement
        span = max(axis.between(placement.start, placement.finish), duration)
        stretched_finish = axis.add(min(start_limits), span, finish=True)
        if finish_bound is not None:
            stretched_finish = min(stretched_finish, finish_bound)
        if stretched_finish <= bound:
            return placement
        return place_backward(axis, driving, durations, stretched_finish, None)

    # --- result ------------------------------------------------------------------------------
    def result(self, with_links: bool = False) -> Schedule:
        self.forward()
        self.backward()
        self.floats()
        self.level_of_effort()
        longest = self.longest_path()
        self._report()
        rows = [
            {
                "task_code": code,
                "status_code": self.status[code],
                "es": self.early_start[code],
                "ef": self.early_finish[code],
                "remaining_start": self.remaining_start.get(code),
                "ls": self.late_start.get(code),
                "lf": self.late_finish.get(code),
                "tf_hr": self.total_float_hr.get(code, float("nan")),  # NaN: finished, no float
                "ff_hr": self.free_float_hr.get(code, float("nan")),
                "resource_dependent": code in self.rsrc_dep,
                "longest_path": code in longest,
                # remaining hours an expected finish set in place of the file's (0 = finish before the start)
                "rem_override_hr": self.duration_override[code] / 60
                if code in self.duration_override
                else float("nan"),
            }
            for code in self.activities.index
            if code in self.early_start
        ]
        frame = pd.DataFrame(rows, columns=RESULT_COLS).set_index("task_code")  # no row: an empty Schedule
        return Schedule(
            frame,
            self.latest_early_finish(),
            self.options,
            self.warnings,
            self.assignment_dates(),
            self.assignment_minutes,
            links=self.driving_links() if with_links else pd.DataFrame(columns=LINK_COLS),
        )

    def early_result(self) -> Schedule:
        """Return the forward pass alone, or the whole result when an open activity is As Late As Possible."""
        if any(self.status[code] != "TK_Complete" and self.is_as_late_as_possible(code) for code in self.order):
            return self.result()
        self.forward()
        rows = [
            (code, self.early_start[code], self.early_finish[code], self.duration_override.get(code, float("nan")) / 60)
            for code in self.activities.index
            if code in self.early_start
        ]
        frame = pd.DataFrame(rows, columns=["task_code", "es", "ef", "rem_override_hr"]).set_index("task_code")
        finish = self.latest_early_finish()
        return Schedule(frame, finish, self.options, self.warnings, assignment_minutes=self.assignment_minutes)

    def _report(self) -> None:
        is_started = any(status != "TK_NotStart" for status in self.status.values())
        if self.options.progressed == "actual_dates" and is_started:
            self.warnings.append(
                "the project schedules progressed activities with Actual Dates: no P6 output xerscope is "
                "tested against uses it, compare with P6"
            )
        if (self.snapshot.options.get("sched", {}) or {}).get("enable_multiple_longest_path_calc") == "Y":
            self.warnings.append(
                "the project asks for multiple float paths: the float path numbers (float_path, "
                "float_path_order) are not calculated; dates and float are"
            )
        if self.external:
            self.warnings.append(
                f"{len(self.external)} tasks bounded by P6's external early start / late finish "
                f"(relationships to projects not in the file): {sorted(self.external)[:5]}"
            )
        if self.unapplied:
            self.warnings.append(
                f"{len(self.unapplied)} in-progress tasks carry a constraint: their start is kept and no "
                f"constraint moves their early dates; on the late dates only Finish On and Finish On or Before "
                f"hold, unless the other constraint is a Start On or Before or a mandatory date: "
                f"{self.unapplied[:5]}"
            )


LINK_COLS = ["pred_code", "succ_code", "type", "driving"]
ASSIGNMENT_COLS = ["taskrsrc_id", "task_code", "rsrc", "driving", "restart", "reend", "rem_late_start", "rem_late_end"]


def _bounded(hours) -> bool:
    """Finite and within ``MAX_HOURS`` in absolute value; element-wise on a Series."""
    if isinstance(hours, pd.Series):
        return hours.map(_bounded).astype(bool)
    return math.isfinite(hours) and abs(hours) <= MAX_HOURS


def _window_minutes(row, axis: TimeAxis) -> float | None:
    """Working minutes, on the assignment's calendar, from its remaining start to its remaining
    finish; None when a date is missing or the finish is not after the start."""
    start, finish = row.restart_date, row.reend_date
    if pd.isna(start) or pd.isna(finish) or finish <= start:
        return None
    return float(axis.between(start, finish))


def _early(
    axis: TimeAxis, kind: str, duration: float, start_bounds: list, finish_bounds: list
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Early start / finish from lower bounds, in clock time, snapped the way P6 shows them.

    Each rule is pinned by a reference file (tests/test_cpm.py):

    - task: starts at a period start (a predecessor ending 16:00 -> next morning 08:00),
      ends at a period end; a finish bound in non-working time moves to the next working
      time (Hotel HCSWB3Z2190: shown 08:00 after a holiday, not 16:00 before it)
    - start milestone: like a task start (xerlock MS-020: 08:00 the next morning)
    - finish milestone: the bound as it is when it is working time or a period edge
      (16:00 right after its predecessor), else the next working time
    """
    if kind == "finish_ms":
        value = axis.keep_or_next(max(start_bounds + finish_bounds))
        return value, value
    if kind == "start_ms" or duration == 0:
        value = axis.snap_start(max(start_bounds + finish_bounds))
        return value, value
    start = axis.snap_start(max(start_bounds))
    finish_time = axis.add(start, duration, finish=True)
    if finish_bounds:
        finish_bound = axis.keep_or_next(max(finish_bounds))
        if finish_bound > finish_time:
            finish_time, start = finish_bound, axis.add(finish_bound, -duration, finish=False)
    return start, finish_time


def _late(
    axis: TimeAxis, kind: str, duration: float, late_start_bounds: list, late_finish_bounds: list, link_finishes: list
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Late start / finish from upper bounds, snapped the way P6 shows them.

    - task: finishes at a period end (a successor starting 08:00 -> previous evening);
      a start bound (SS / SF successor, start constraint) is written at its own instant,
      the previous period end when it falls in non-working time (H3-02 A1240: Fri 17:00,
      not Mon 07:00; the same working minute). Where it gives the same late finish as the one an
      FS / FF successor sets at that very instant (``link_finishes``), the start is the opening
      counted back from the finish (probes h3-situations T, TF); a finish from the project end or
      a finish constraint keeps the close (TP, TC C1, C2)
    - start milestone: the bound as it is when working time or a period edge, else the
      previous working time (Hotel HCMEB4000: 16:00; xerlock MS-020: 08:00)
    - finish milestone: a period end
    - task with no remaining duration: a period end, like a finish milestone, although its
      early dates sit at a period start (P6 Professional 24 export: an open activity with
      remaining 0 and an FS successor starting 08:00 shows late start = late finish at the
      previous 17:00)
    """
    if kind == "start_ms":
        value = axis.keep_or_previous(min(late_start_bounds + late_finish_bounds))
        return value, value
    if kind == "finish_ms" or (kind == "task" and duration == 0):
        value = axis.snap_finish(min(late_start_bounds + late_finish_bounds))
        return value, value
    finish_time = axis.snap_finish(min(late_finish_bounds)) if late_finish_bounds else None
    start = axis.add(finish_time, -duration, finish=False) if finish_time is not None else None
    if late_start_bounds:
        latest_start = axis.keep_or_previous(min(late_start_bounds))
        start_bound_finish = axis.add(latest_start, duration, finish=True)
        is_tied_to_link = start_bound_finish == finish_time and finish_time in link_finishes
        if (start is None or latest_start < start) and not is_tied_to_link:
            start, finish_time = latest_start, start_bound_finish
    return start, finish_time


# --- comparison with the dates P6 stored ---------------------------------------------------

FIELDS = [
    ("es", "early_start_date"),
    ("ef", "early_end_date"),
    ("ls", "late_start_date"),
    ("lf", "late_end_date"),
    ("tf_hr", "total_float_hr_cnt"),
    ("ff_hr", "free_float_hr_cnt"),
]
ASSIGNMENT_FIELDS = [
    ("restart", "restart_date"),
    ("reend", "reend_date"),
    ("rem_late_start", "rem_late_start_date"),
    ("rem_late_end", "rem_late_end_date"),
]


def compare_with_stored(snapshot: Snapshot, recomputed: Schedule | None = None) -> pd.DataFrame:
    """One row per (open activity, field): what P6 stored, what the CPM gives, the gap.

    For in-progress activities P6 stores the remaining early start as early start.
    ``agree`` needs the exact clock time; ``gap_hr`` is the difference in working hours
    of the activity's calendar (0 with agree False = same instant shown differently,
    e.g. Wednesday 17:00 vs the next working morning).

    Against the plain recalculation (``recomputed`` None or ``schedule(snapshot)``, ``plain``) the
    table is cached on the snapshot, as ``schedule`` is: INT-01 and the Debug page share it. Each
    call returns its own copy.
    """
    return _held_on_snapshot(snapshot, recomputed, "_xs_comparison", _comparison)


def _held_on_snapshot(snapshot: Snapshot, recomputed: Schedule | None, attribute: str, build: Callable) -> pd.DataFrame:
    """The table ``build`` sets against the plain recalculation, kept on the snapshot and copied for each
    caller; against any other recalculation, built anew."""
    plain = schedule(snapshot) if recomputed is None else recomputed
    if not plain.plain:
        return build(snapshot, plain)
    cached = getattr(snapshot, attribute, None)
    if cached is None:
        cached = build(snapshot, plain)
        object.__setattr__(snapshot, attribute, cached)
    return cached.copy()


def _comparison(snapshot: Snapshot, recomputed: Schedule) -> pd.DataFrame:
    """The table of ``compare_with_stored``, built from whole columns: a DataFrame lookup per value
    costs more than the comparison itself (30 000 activities: 6.4 s by cell, 0.4 s by column)."""
    activities = snapshot.by_code.loc[recomputed.frame.index]
    is_compared = ~((activities["status_code"] == "TK_Complete") | activities["is_loe"])
    activities, frame = activities[is_compared], recomputed.frame[is_compared]
    stored_columns = [_stored_values(activities, stored_name) for _, stored_name in FIELDS]
    computed_columns = [_computed_values(frame, activities["status_code"], name) for name, _ in FIELDS]
    axes = CalendarAxes(snapshot, *axis_date_range(snapshot))
    rows = []
    for i, (code, clndr_id) in enumerate(zip(activities.index, activities["clndr_id"].tolist(), strict=True)):
        axis = axes.of(clndr_id)
        for (name, stored_name), stored, computed in zip(FIELDS, stored_columns, computed_columns, strict=True):
            rows.append(_cmp_row(axis, code, stored_name, stored[i], computed[i], hours=name.endswith("_hr")))
    return pd.DataFrame(rows, columns=["task_code", "field", "stored", "computed", "gap_hr", "agree"])


def _stored_values(activities: pd.DataFrame, stored_name: str) -> list:
    """The values P6 stored in one column, None for each activity when the file has no such column."""
    return activities[stored_name].tolist() if stored_name in activities else [None] * len(activities)


def _computed_values(frame: pd.DataFrame, status_codes: pd.Series, name: str) -> list:
    """One recalculated column; the early start of an activity in progress is its remaining start, as P6 stores it."""
    values = frame[name].tolist()
    if name != "es":
        return values
    remaining_starts = frame["remaining_start"].tolist()
    return [
        remaining_start if status_code == "TK_Active" else early_start
        for early_start, remaining_start, status_code in zip(values, remaining_starts, status_codes, strict=True)
    ]


def _cmp_row(axis: TimeAxis, code, field_name, stored, value, hours: bool) -> dict:
    if stored is None or pd.isna(stored) or value is None or pd.isna(value):
        gap = None
    elif hours:
        gap = round(float(value) - float(stored), 2)
    else:
        gap = axis.between(stored, value) / 60
    if hours:
        agree = gap == 0 if gap is not None else False
    else:  # dates: the same clock time, not just the same working minute
        agree = gap is not None and pd.Timestamp(stored) == pd.Timestamp(value)
    return {"task_code": code, "field": field_name, "stored": stored, "computed": value, "gap_hr": gap, "agree": agree}


def compare_assignments(snapshot: Snapshot, recomputed: Schedule | None = None) -> pd.DataFrame:
    """One row per (open assignment, date): TASKRSRC remaining early / late dates vs the CPM.

    Against the plain recalculation the table is cached on the snapshot, as ``compare_with_stored``
    is: INT-01 and the Debug page share it. Each call returns its own copy.
    """
    return _held_on_snapshot(snapshot, recomputed, "_xs_assignment_comparison", _assignment_comparison)


def _assignment_comparison(snapshot: Snapshot, recomputed: Schedule) -> pd.DataFrame:
    """The table of ``compare_assignments``, built from whole columns, as ``_comparison`` is."""
    assignments = snapshot.assignments
    computed = recomputed.assignments
    output_columns = ["taskrsrc_id", "task_code", "rsrc", "field", "stored", "computed", "gap_hr", "agree"]
    if assignments.empty or computed.empty:
        return pd.DataFrame(columns=output_columns)
    stored = (
        assignments.assign(taskrsrc_id=assignments["taskrsrc_id"].astype(str))
        .drop_duplicates("taskrsrc_id")
        .set_index("taskrsrc_id")
        .loc[computed["taskrsrc_id"]]
    )
    stored_columns = [stored[stored_name].tolist() for _, stored_name in ASSIGNMENT_FIELDS]
    computed_columns = [computed[computed_name].tolist() for computed_name, _ in ASSIGNMENT_FIELDS]
    calendar_ids = snapshot.by_code["clndr_id"].loc[computed["task_code"]].tolist()
    keys = zip(computed["taskrsrc_id"].tolist(), computed["task_code"].tolist(), computed["rsrc"].tolist(), strict=True)
    axes = CalendarAxes(snapshot, *axis_date_range(snapshot))
    rows = []
    for i, (taskrsrc_id, code, rsrc) in enumerate(keys):
        axis = axes.of(calendar_ids[i])
        for (_, stored_name), before, after in zip(ASSIGNMENT_FIELDS, stored_columns, computed_columns, strict=True):
            row = _cmp_row(axis, code, stored_name, before[i], after[i], False)
            rows.append({"taskrsrc_id": taskrsrc_id, "rsrc": rsrc, **row})
    return pd.DataFrame(rows, columns=output_columns)


# --- DCMA critical path test ----------------------------------------------------------------


@dataclass
class CptResult:
    passed: bool
    note: str
    delayed: str | None = None
    shift_h: float = 0.0
    blocking: list[dict] = field(default_factory=list)
    held_task: str = ""  # the delayed activity, when a date on it absorbed part of the delay

    def copy(self) -> CptResult:
        return replace(self, blocking=[dict(row) for row in self.blocking])


def _schedule_failure(error: ScheduleError, delayed: str | None = None) -> CptResult:
    return CptResult(False, str(error), delayed)


@dataclass
class _DelayOutcome:
    """What a delay on ``code`` did to the project's finish: the measures the verdict and its note read."""

    code: str
    delay_days: float
    hours_per_day: float  # of the delayed activity's calendar
    base_finish: pd.Timestamp  # latest early finish of the end points, plain schedule
    delayed_finish: pd.Timestamp  # the same, delayed schedule
    project_finish: pd.Timestamp  # latest early finish of the whole plain schedule (``Schedule.finish``)
    shift_hr: float  # from one finish to the other, working hours of the delayed activity's calendar
    own_move: pd.Timedelta  # how far the delayed activity's own finish moved
    end_move: pd.Timedelta  # how far the project's finish moved
    is_reached: bool  # the end points that finish the plain schedule moved
    shortened_hr: pd.Series  # task_code -> remaining hours an expected finish gave up (the delayed activity apart)
    finish_date: str  # the finish constraint that sets the delayed activity's plain finish, "" without one
    absorbed_hr: float  # the part of the delay ``finish_date`` kept off that finish

    @property
    def delay_hr(self) -> float:
        return self.delay_days * self.hours_per_day

    @property
    def is_whole(self) -> bool:
        """The finish moved by the whole delay.

        Measured on the delayed activity's calendar. It can move further when the path crosses
        calendars with other non-working days; it can also read less for the same reason (the
        window of the move holds non-working days of that calendar the downstream path does not
        observe), so the proportion is also read in calendar days: the finish must move at least
        as much as the delayed activity's own finish did. That reading needs the own finish to
        move: when a date holds it in place, both moves are zero and nothing reached the finish.
        """
        if self.shift_hr >= self.delay_hr - 1e-6:
            return True
        is_own_finish_moved = self.own_move > pd.Timedelta(0)
        return is_own_finish_moved and self.end_move >= self.own_move

    @property
    def passed(self) -> bool:
        """The whole delay arrived, or part of it did and nothing stopped the rest.

        Less than the whole on both readings is not a failure by itself: PAM 200.1 §4.12 reads its
        proportion "assuming zero float", and the delayed activity may have float on its own finish
        (it can be on the longest path by its start alone), or the path may cross calendars. A
        delay that stops on the way is: the end points that finish the plain schedule do not move,
        or an expected finish downstream gives up remaining duration: the shortening is the
        absorption (to 0, or to the stored remaining, once pushed past that date).
        """
        return self.is_whole or (self.is_reached and self.shortened_hr.empty)


def _first_open_on_longest_path(activities: pd.DataFrame, frame: pd.DataFrame) -> pd.Series | None:
    """Open activity of the longest path that starts first (the lowest Activity ID among equals), or None.

    The critical path = the longest path of the recalculated schedule (with negative float,
    "total float <= 0" would also take in less critical paths). Milestones and level of effort
    are not delayed.
    """
    open_ = activities[
        ~activities["is_complete"] & ~activities["is_loe"] & ~activities["is_milestone"]
    ].drop_duplicates("task_code")
    critical_path = open_[open_["task_code"].map(frame["longest_path"]).fillna(False).astype(bool)]
    if critical_path.empty:
        return None
    critical_path = critical_path.assign(_rs=critical_path["task_code"].map(frame["remaining_start"]))
    return critical_path.sort_values(["_rs", "task_code"]).iloc[0]


def _end_points(snapshot: Snapshot, frame: pd.DataFrame) -> list[str]:
    """Activities no scheduled work other than a level of effort follows.

    A level of effort is never one (P6 computes its dates from the activities it is linked to, it
    drives nothing), and a level-of-effort successor does not make its predecessor something
    other than an end. Neither does a successor missing from ``frame``: xerscope schedules no WBS
    summary (docs/cpm.md).
    """
    activities, links = snapshot.activities, snapshot.relationships
    loe = set(activities.loc[activities["is_loe"].astype(bool), "task_code"])
    scheduled_work = [code for code in frame.index if code not in loe]
    # built once: per activity it took 33 s on Hotel
    has_successor = set(links.loc[links["succ_code"].isin(scheduled_work), "pred_code"])
    return [code for code in scheduled_work if code not in has_successor]


def _date_setting_the_finish(activity: pd.Series, axis: TimeAxis, finish: pd.Timestamp) -> str:
    """The finish constraint of ``activity`` that sets ``finish``, as P6 names it with its date; "" when none
    does: the date is then behind the finish the logic gives."""
    for type_column, date_column in (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2")):
        constraint, date = activity.get(type_column), activity.get(date_column)
        if constraint in HOLDING_A_FINISH and pd.notna(date) and axis.between(date, finish) == 0:
            return f"{CONSTRAINT[constraint]} date of {activity['task_code']} ({date:%Y-%m-%d})"
    return ""


def _held_by_a_date(
    snapshot: Snapshot, activity: pd.Series, delay_hr: float, base: Schedule, late: Schedule
) -> tuple[str, float]:
    """The finish date that sets the delayed activity's plain finish, and the working hours of the delay it
    absorbed there: the delay less the move of that finish. ("", 0) when no date does or nothing is absorbed."""
    base_end, late_end = base.frame.at[activity["task_code"], "ef"], late.frame.at[activity["task_code"], "ef"]
    dates = [date for date in (activity.get("cstr_date"), activity.get("cstr_date2")) if pd.notna(date)]
    axis = TimeAxis(
        snapshot.calendar(activity["clndr_id"]),
        min([base_end, *dates]).date(),
        (max([late_end, *dates]) + pd.Timedelta(days=1)).date(),
    )
    absorbed_hr = delay_hr - axis.between(base_end, late_end) / 60
    finish_date = _date_setting_the_finish(activity, axis, base_end) if absorbed_hr > 1e-6 else ""
    return (finish_date, absorbed_hr) if finish_date else ("", 0.0)


def _delay_outcome(
    snapshot: Snapshot, target: pd.Series, delay_days: float, base: Schedule, late: Schedule
) -> _DelayOutcome:
    """Measures of the move from ``base`` (plain schedule) to ``late`` (``target`` delayed)."""
    code = target["task_code"]
    end_points = _end_points(snapshot, base.frame)
    base_finish = base.frame.loc[end_points, "ef"].max()
    delayed_finish = late.frame.loc[end_points, "ef"].max()
    axis = TimeAxis(
        snapshot.calendar(target["clndr_id"]), base_finish.date(), (delayed_finish + pd.Timedelta(days=1)).date()
    )
    ends = base.frame.loc[end_points, "ef"]
    shortened = _given_up_hr(snapshot, base, late)
    finish_date, absorbed_hr = _held_by_a_date(
        snapshot, target, delay_days * float(target["hours_per_day"]), base, late
    )
    return _DelayOutcome(
        code=code,
        delay_days=delay_days,
        hours_per_day=float(target["hours_per_day"]),
        base_finish=base_finish,
        delayed_finish=delayed_finish,
        project_finish=base.finish,
        shift_hr=axis.between(base_finish, delayed_finish) / 60,
        own_move=late.frame.at[code, "ef"] - base.frame.at[code, "ef"],
        end_move=delayed_finish - base_finish,
        is_reached=late.frame.loc[ends.index[ends == base_finish], "ef"].max() > base_finish,
        shortened_hr=shortened[(shortened > 1e-6) & (shortened.index != code)],
        finish_date=finish_date,
        absorbed_hr=absorbed_hr,
    )


def _given_up_hr(snapshot: Snapshot, base: Schedule, late: Schedule) -> pd.Series:
    """Remaining hours each activity works in ``base`` and no longer in ``late``, where an expected finish
    set them in ``base``. Without an override in ``late`` (date ignored, or a later FF / SF bound wins)
    the stored remaining is worked, except on resource-dependent work, sized by its assignments."""
    stored_hr = snapshot.by_code["remain_drtn_hr_cnt"].astype(float).fillna(0).clip(lower=0)
    late_hr = late.frame["rem_override_hr"].reindex(base.frame.index)
    is_resource_dependent = base.frame["resource_dependent"].astype(bool)
    late_hr = late_hr.fillna(stored_hr.reindex(base.frame.index).where(~is_resource_dependent))
    return (base.frame["rem_override_hr"] - late_hr).fillna(0)


def _move_note(outcome: _DelayOutcome) -> str:
    """The delay asked, the finish before and after, and the move in working days."""
    return (
        f"+{outcome.delay_days:g} wd on {outcome.code}: forecast finish {outcome.base_finish:%Y-%m-%d} -> "
        f"{outcome.delayed_finish:%Y-%m-%d}, moved {outcome.shift_hr / outcome.hours_per_day:+.1f} wd"
        + ("" if outcome.passed else f" instead of {outcome.delay_days:+g}")
        + (
            " (more: the path crosses other calendars' non-working days)"
            if outcome.shift_hr > outcome.delay_hr + 1e-6
            else ""
        )
    )


def _project_finish_note(outcome: _DelayOutcome) -> str:
    """P6's project finish when it is later than the finish the test reads: P6 takes "the latest early
    finish date of the last activity" (Oracle, Backward pass), which a successor by its start alone may follow."""
    if outcome.project_finish.date() <= outcome.base_finish.date():
        return ""
    return f"; P6's project finish is {outcome.project_finish:%Y-%m-%d}, on an activity this test does not end on"


def _delay_reading(outcome: _DelayOutcome) -> str:
    """Why the finish moved fewer working days than the delay, when nothing failed."""
    if outcome.is_whole:
        return ": a calendar effect, the whole delay reached the finish"
    if outcome.passed:
        return f": the delay reaches the finish, less float on {outcome.code}'s own finish or a calendar effect"
    return ""


def _absorbed_note(outcome: _DelayOutcome) -> str:
    """What the finish date of the delayed activity took of the delay, in its working days."""
    if not outcome.finish_date:
        return ""
    absorbed_wd = hours_to_days(outcome.absorbed_hr, outcome.hours_per_day)
    return f"; the {outcome.finish_date} absorbed {absorbed_wd:.1f} of the {outcome.delay_days:g} wd"


def _calendar_reading(snapshot: Snapshot, outcome: _DelayOutcome) -> str:
    """What the project calendar and the calendar days read, when the finish moved fewer working days
    than the delay on the delayed activity's calendar: a calendar effect is told from an absorbed delay."""
    if not outcome.shift_hr < outcome.delay_hr - 1e-6:
        return ""
    project = snapshot.calendar()
    project_axis = TimeAxis(project, outcome.base_finish.date(), (outcome.delayed_finish + pd.Timedelta(days=1)).date())
    project_shift_wd = (
        project_axis.between(outcome.base_finish, outcome.delayed_finish)
        / 60
        / (project.hours_per_day or outcome.hours_per_day)
    )
    reading = "" if outcome.finish_date else _delay_reading(outcome)  # a date is said by _absorbed_note
    return (
        f" ({project_shift_wd:+.1f} wd on the project calendar; {outcome.end_move.days:+d} calendar days against "
        f"{outcome.own_move.days:+d} for {outcome.code}'s own finish{reading})"
    )


def _pinned_by_a_mandatory_date(activities: pd.DataFrame) -> list[dict]:
    """Open activities with a mandatory date: only open work can absorb a delay, a finished
    activity's mandatory date is history."""
    mandatory = activities["cstr_type"].isin(MANDATORY) | activities["cstr_type2"].isin(MANDATORY)
    pinned = activities[mandatory & ~activities["is_complete"].astype(bool)]
    return [
        {**row, "reason": "mandatory date", "absorbed_wd": None}
        for row in pinned[["task_code", "task_name", "cstr_type", "cstr_type2"]].to_dict("records")
    ]


def _absorbing_expected_finishes(activities: pd.DataFrame, outcome: _DelayOutcome) -> list[dict]:
    """Activities whose expected finish gave up remaining duration, the largest cut first, in working days."""
    if outcome.shortened_hr.empty:
        return []
    names = activities.set_index("task_code")["task_name"]
    hours = activities.set_index("task_code")["hours_per_day"].astype(float)
    return [
        {
            "task_code": task, "task_name": names.get(task, ""), "cstr_type": "", "cstr_type2": "",
            "reason": "expected finish",
            "absorbed_wd": round(float(cut / hours.get(task, outcome.hours_per_day)), 1),
        }
        for task, cut in outcome.shortened_hr.sort_values(ascending=False).items()
    ]  # fmt: skip


def _what_stops_the_delay(snapshot: Snapshot, outcome: _DelayOutcome) -> tuple[list[dict], str]:
    """The activities that may hold a failed delay back, and what the note says of them."""
    links, code, note = snapshot.relationships, outcome.code, ""
    follows_the_finish = links[(links["pred_code"] == code) & links["type"].isin(["FS", "FF"])]
    if not outcome.is_reached and follows_the_finish.empty:
        note += f"; {code} has no FS or FF successor: nothing follows its finish"
    pinned = _pinned_by_a_mandatory_date(snapshot.activities)
    if pinned:
        note += f"; mandatory constraints may absorb it: {', '.join(pin['task_code'] for pin in pinned[:5])}"
    absorbing = _absorbing_expected_finishes(snapshot.activities, outcome)
    if absorbing:
        listed = ", ".join(f"{item['task_code']} ({item['absorbed_wd']:g} wd)" for item in absorbing[:5])
        note += f"; expected finish dates absorb it (remaining duration cut when pushed past them): {listed}"
    return pinned + absorbing, note


def critical_path_test(snapshot: Snapshot, delay_days: float) -> CptResult:
    """Tell whether a delay of ``delay_days`` on the first open activity of the critical path reaches the finish.

    ``delay_days`` are working days of the delayed activity's calendar. The result, a failure
    included, is held on the snapshot per delay, as ``schedule`` holds the plain recalculation:
    DCMA-12 and 06A401a share one delayed recalculation. Each call returns its own copy.
    """
    results = getattr(snapshot, "_xs_critical_path_tests", None)
    if results is None:
        results = {}
        object.__setattr__(snapshot, "_xs_critical_path_tests", results)
    if delay_days not in results:
        results[delay_days] = _critical_path_result(snapshot, delay_days)
    return results[delay_days].copy()


def _critical_path_result(snapshot: Snapshot, delay_days: float) -> CptResult:
    """Add ``delay_days`` to the first open activity of the critical path; the delay must reach the finish.

    The finish is measured on the project's end points (``_end_points``), in working time of the delayed
    activity's calendar. Pass = the whole delay reached it (further is a calendar effect), or part of it did
    and nothing stopped the rest: the end points that finish the plain schedule moved and no expected finish
    downstream gave up remaining duration. The rest is float on the delayed activity's own finish (on the
    longest path by its start alone), calendars on the way or a finish date on that activity; the note gives
    the amount. Fail = those end points do not move (nothing follows the delayed finish, or a mandatory date
    or a link that binds nothing stops the delay), or an expected finish absorbs part of it (past its date,
    its activity works its stored remaining, or 0 without assignment before P6 26); the note names them.
    """
    try:
        base = schedule(snapshot)
    except ScheduleError as exc:  # a loop, or a duration / lag the engine cannot place
        return _schedule_failure(exc)
    target = _first_open_on_longest_path(snapshot.activities, base.frame)
    if target is None:
        return CptResult(False, "no open task on the longest path: the critical path is not defined")
    code = target["task_code"]
    delay_hours = delay_days * float(target["hours_per_day"])
    try:
        late = schedule(snapshot, {code: delay_hours}, base=base)
    except ScheduleError as exc:
        return _schedule_failure(exc, code)
    outcome = _delay_outcome(snapshot, target, delay_days, base, late)
    note = _move_note(outcome) + _calendar_reading(snapshot, outcome)
    note += _absorbed_note(outcome) + _project_finish_note(outcome)
    blocking: list[dict] = []
    if not outcome.passed:
        blocking, reasons = _what_stops_the_delay(snapshot, outcome)
        note += reasons
    held_task = code if outcome.finish_date else ""
    return CptResult(outcome.passed, note, code, outcome.shift_hr, blocking, held_task)
