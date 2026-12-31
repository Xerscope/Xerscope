"""Which work caused the slip of a week: the slip due to progress, read by value of a P6 activity code.

``forensics.half_step`` gives one number for the progress of a week. This file reads the same number by code value
(a discipline, a contractor): what the finish would have done had only the activities of that value left the plan.

Worked example (working days; a negative shift is days lost). M, 10 days, is on the critical path; E, 6 days, has
4 days of float; Z follows both. M carries the discipline CIV, E carries ELEC. Ten working days later M still
needs 8 days (8 lost) and E still needs 6 (10 lost, 4 of them inside its float).

=================================  =========================  ===================
Earlier plan rescheduled with      Result                     Shift of the finish
=================================  =========================  ===================
the delays of CIV only             ``alone_wd`` of CIV        -8
the delays of ELEC only            ``alone_wd`` of ELEC       -6
every delay                        ``together_wd``            -8
=================================  =========================  ===================

The values do not add up: -8 and -6 make -14, but the two delays run on parallel paths and together move the
finish once. The difference, +6, is ``overlap_wd``. xerscope shows it and does not share it out: that is a matter
of contract. A value names who carries the activity, not who answers for the delay.

Read in this order:

1. ``delay_by_code``: the steps of the reading.
2. ``own_delays``: what each activity lost by itself, beyond what its predecessors allowed. An activity pushed by
   a late predecessor has no own delay. Two parts, because a start-to-start successor follows the start of an
   activity and not its duration: a start delay (it could start and did not, or started ahead of its logic) and a
   duration delay (once started, it took longer or less than planned).
3. ``_replayed``: the earlier plan rescheduled with some of these delays put back in.

This reading is xerscope's own; AACE RP 29R-03 gives the half-step only (MIP 3.4), and its section 4.2 on
concurrency is not implemented. Rules and limits: docs/formulas.md, "Slip due to progress by activity code", and
docs/adr/0033. Shifts of the finish are working days of the later update's project calendar, days lost negative.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace

import pandas as pd

from ...xer import Snapshot
from ..schedule.cpm import Schedule, early_dates, schedule
from .forensics import finish_move_wd, progressed

NO_VALUE = "(no value)"
WAIT_SUFFIX = "~wait"  # Activity ID of the wait inserted before a late starter
FINISH_WAIT_SUFFIX = "~finish-wait"  # Activity ID of the wait inserted before a finish a link holds
MINUTE_HR = 1 / 60  # P6 schedules to the minute: a smaller gap is rounding
START_LINKS = ("FS", "SS")  # the links that hold a successor's start
FINISH_LINKS = {"FF": "FS", "SF": "SS"}  # the links that hold a successor's finish, and how each holds a wait
START_HOLDING_CONSTRAINTS = ("CS_MSO", "CS_MSOA", "CS_MANDSTART")  # they hold an early start (cpm.EARLY_CONSTRAINTS)
CONSTRAINT_SLOTS = (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2"))  # primary and secondary

VALUE_COLUMNS = ["code_value", "delayed_tasks", "alone_wd"]
DELAYED_TASK_COLUMNS = ["task_code", "task_name", "code_value", "start_move_d", "duration_move_d"]


@dataclass(frozen=True)
class OwnDelays:
    """Hours lost by each activity itself, on its own calendar: lost positive, gained negative."""

    start_hr: dict[str, float] = field(default_factory=dict)
    duration_hr: dict[str, float] = field(default_factory=dict)
    held_finish: frozenset[str] = frozenset()  # complete work an open predecessor still holds: see _held_finishes

    @property
    def task_codes(self) -> list[str]:
        """Activity IDs with a delay of either part, sorted."""
        return sorted(set(self.start_hr) | set(self.duration_hr))

    def of(self, task_codes: Collection[str]) -> OwnDelays:
        """Keep the delays of ``task_codes``."""
        return replace(
            self,
            start_hr={code: hours for code, hours in self.start_hr.items() if code in task_codes},
            duration_hr={code: hours for code, hours in self.duration_hr.items() if code in task_codes},
        )


@dataclass(frozen=True)
class DelayByCode:
    """The slip of a week by code value.

    ``values``: per value with an own delay, the activities concerned and the shift of the finish
    with their delays alone. ``tasks``: those activities, their own moves in days of their calendar.
    ``slip_wd``: the half-step's slip. ``together_wd``: the shift with every own delay.
    """

    values: pd.DataFrame
    tasks: pd.DataFrame
    slip_wd: float
    together_wd: float

    @property
    def overlap_wd(self) -> float:
        """Together minus the sum of the values alone.

        Positive: delays on parallel paths, counted by each value. Negative: delays that move the
        finish only once added up (each within the float).
        """
        return round(self.together_wd - float(self.values["alone_wd"].sum()), 2)

    @property
    def unattributed_wd(self) -> float:
        """The part of the slip no own delay explains: 0 when the reading accounts for the week."""
        return round(self.slip_wd - self.together_wd, 2)


# --- the slip by code value -------------------------------------------------------------------------


def delay_by_code(
    old: Snapshot, new: Snapshot, code_type: str, found: tuple[Snapshot, OwnDelays] | None = None
) -> DelayByCode:
    """Slip due to progress between two updates, by value of ``code_type`` (the label in ``old``'s file).

    The values are those the earlier update assigns: the plan the week was worked to. ``found``:
    ``half_step_and_delays`` of the two updates when already searched. Raises ``ScheduleError`` when an
    update cannot be scheduled.
    """
    half, delays = found or half_step_and_delays(old, new)
    planned_finish = schedule(old).finish
    tasks = _delayed_tasks(old, delays, value_of_tasks(old, code_type))
    values = _values_alone(old, new, delays, tasks, planned_finish)
    slip_wd = finish_move_wd(new, planned_finish, schedule(half).finish)
    together_wd = finish_move_wd(new, planned_finish, _replayed(old, delays).finish)
    return DelayByCode(values=values, tasks=tasks, slip_wd=slip_wd, together_wd=together_wd)


def half_step_and_delays(old: Snapshot, new: Snapshot) -> tuple[Snapshot, OwnDelays]:
    """Return the half-step of the two updates and the own delays found in it: no task code is read."""
    half = progressed(old, new)
    return half, own_delays(old, half)


def value_of_tasks(snapshot: Snapshot, code_type: str) -> dict[str, str]:
    """Value of ``code_type`` per Activity ID; several values are all named ("CIV + ELEC"), none is chosen."""
    assigned = snapshot.task_codes[snapshot.task_codes["code_type"] == code_type]
    paths = assigned["code_id"].map(snapshot.code_paths(code_type))
    paths_by_task = paths.groupby(assigned["task_code"])
    return paths_by_task.agg(lambda of_one_task: " + ".join(sorted(of_one_task))).to_dict()


def _delayed_tasks(old: Snapshot, delays: OwnDelays, value_of_task: dict[str, str]) -> pd.DataFrame:
    """One row per activity with an own delay, its moves in days of its calendar, days lost negative."""
    tasks = old.by_code.loc[delays.task_codes, ["task_name", "hours_per_day"]].reset_index()
    codes = tasks["task_code"]
    tasks["code_value"] = codes.map(value_of_task).fillna(NO_VALUE)
    for column, delay_hr in (("start_move_d", delays.start_hr), ("duration_move_d", delays.duration_hr)):
        lost_hr = codes.map(delay_hr).fillna(0.0).astype(float)
        tasks[column] = 0.0 - (lost_hr / tasks["hours_per_day"]).round(2)
    return tasks[DELAYED_TASK_COLUMNS]


def _values_alone(
    old: Snapshot, new: Snapshot, delays: OwnDelays, tasks: pd.DataFrame, planned_finish: pd.Timestamp | None
) -> pd.DataFrame:
    """One row per code value: the shift of the finish with its delays alone, the most days lost first."""
    rows = []
    for value, delayed in tasks.groupby("code_value"):
        alone = _replayed(old, delays.of(set(delayed["task_code"])))
        rows.append((value, len(delayed), finish_move_wd(new, planned_finish, alone.finish)))
    values = pd.DataFrame(rows, columns=VALUE_COLUMNS)
    return values.sort_values(["alone_wd", "code_value"], ignore_index=True)


# --- what each activity lost by itself --------------------------------------------------------------


def own_delays(old: Snapshot, half: Snapshot) -> OwnDelays:
    """Return what each activity of ``old`` lost by itself in ``half``, its half-step (``forensics.progressed``).

    The dates of the two are compared from the start of the network: the first gaps are the activities' own;
    put back in the plan, they explain the gaps of the successors they pushed, and what remains is
    read in turn. Each activity is read twice at most (start, then duration), so the search ends. Complete
    work and levels of effort are left out.
    """
    reading = _OwnDelayReading(old, half)
    while reading.read_first_gaps():
        pass
    return reading.delays


class _OwnDelayReading:
    """The search of ``own_delays``: the delays found so far, and the activities still to read.

    A gap is the working hours from the date of the plan, with the delays found so far put back, to the date
    of the half-step.
    """

    def __init__(self, old: Snapshot, half: Snapshot):
        self.old = old
        self.actual_start, self.actual_finish = _half_step_dates(half)
        tasks, links = old.by_code, old.relationships
        self.calendars = {code: old.calendar(clndr_id) for code, clndr_id in tasks["clndr_id"].items()}
        self.predecessors = links.groupby("succ_code")["pred_code"].agg(set).to_dict()
        self.held_by_start_links = set(links.loc[links["type"].isin(START_LINKS), "succ_code"])
        self.remaining_hr = _planned_remaining_hr(old)
        is_open = ~tasks["is_complete"].astype(bool) & ~tasks["is_loe"].astype(bool)
        self.unread_duration = set(tasks.index[is_open])
        self.unread_start = set(tasks.index[is_open & ~tasks["is_started"].astype(bool)])
        self.delays = OwnDelays(held_finish=_held_finishes(half))

    def read_first_gaps(self) -> list[str]:
        """Read the gaps no predecessor's gap precedes; return the activities read, none when none is left."""
        planned = _replayed(self.old, self.delays).frame
        start_gaps = self._start_gaps_hr(planned["es"].to_dict())
        finish_gaps = self._finish_gaps_hr(planned["ef"].to_dict())
        behind = set(start_gaps) | set(finish_gaps)
        first = [code for code in sorted(behind) if not self.predecessors.get(code, set()) & behind]
        for code in first:
            self._read(code, start_gaps, finish_gaps)
        return first

    def _start_gaps_hr(self, planned_start: dict) -> dict[str, float]:
        """Start gaps not read yet; an early start no link held is read with the duration."""
        gaps = {code: self._gap_hr(code, planned_start[code], self.actual_start[code]) for code in self.unread_start}
        return {code: gap for code, gap in gaps.items() if self._is_own_start_gap(code, gap)}

    def _is_own_start_gap(self, code: str, gap_hr: float) -> bool:
        """Return True for a late start, or an early one that an FS or SS link held in the plan."""
        return gap_hr > 0 or (gap_hr < 0 and code in self.held_by_start_links)

    def _finish_gaps_hr(self, planned_finish: dict) -> dict[str, float]:
        """Finish gaps of the durations not read yet."""
        actual = self.actual_finish
        gaps = {code: self._gap_hr(code, planned_finish[code], actual[code]) for code in self.unread_duration}
        return {code: gap for code, gap in gaps.items() if gap}

    def _gap_hr(self, code: str, planned: pd.Timestamp, actual: pd.Timestamp) -> float:
        """Working hours from ``planned`` to ``actual`` on the activity's calendar, 0 below a minute."""
        hours = self.calendars[code].work_hours(planned, actual)
        return hours if abs(hours) > MINUTE_HR else 0.0

    def _read(self, code: str, start_gaps: dict[str, float], finish_gaps: dict[str, float]) -> None:
        """Record the start gap of ``code``, else its finish gap: the duration is read once the start is in place."""
        if code in start_gaps:
            self.delays.start_hr[code] = start_gaps[code]
            self.unread_start.discard(code)
            return
        # a gain is at most the remaining duration
        self.delays.duration_hr[code] = max(finish_gaps[code], -self.remaining_hr[code])
        self.unread_duration.discard(code)


def _half_step_dates(half: Snapshot) -> tuple[dict, dict]:
    """Start and finish of each activity in the half-step: the actual start when it has one, else the early one."""
    recalculated = schedule(half).frame
    actual_start = half.by_code["act_start_date"].reindex(recalculated.index)
    starts = actual_start.fillna(recalculated["es"])
    return starts.to_dict(), recalculated["ef"].to_dict()


def _planned_remaining_hr(old: Snapshot) -> dict[str, float]:
    """Remaining hours the plan schedules for each activity: what an expected finish set, if any."""
    expected_hr = schedule(old).frame["rem_override_hr"]
    return expected_hr.fillna(old.by_code["remain_drtn_hr_cnt"]).astype(float).to_dict()


def _held_finishes(half: Snapshot) -> frozenset[str]:
    """Activities complete in the half-step that an open predecessor still holds, directly or through complete work.

    Under Retained Logic such work passes on what that predecessor imposes, lag included, to the
    complete work after it too (``passed_early`` of the forward pass): putting its own gain back on
    a link would remove it.
    """
    if half.options.get("progressed", "retained_logic") != "retained_logic":
        return frozenset()
    is_complete = half.by_code["is_complete"].astype(bool)
    links = half.relationships
    into_complete = links[links["succ_code"].isin(is_complete.index[is_complete])]
    holding = set(is_complete.index[~is_complete])
    held: set[str] = set()
    while holding:
        holding = set(into_complete.loc[into_complete["pred_code"].isin(holding), "succ_code"]) - held
        held |= holding
    return frozenset(held)


# --- the earlier plan with some delays put back in --------------------------------------------------


def _replayed(plan: Snapshot, delays: OwnDelays) -> Schedule:
    """Early dates and finish of ``plan`` with ``delays`` put back in (``cpm.early_dates``).

    A late start is a wait, an activity inserted before the late one; an early start is a lead on the links
    that hold the start; a duration is the ``extra_hours`` of the engine. Where an FF or SF link holds the
    finish, the finish it asks for moves too (``_finish_delays_hr``).
    """
    plan = _with_moves(plan, delays.start_hr, _with_waits, START_LINKS)
    finish_hr = _finish_delays_hr(plan, delays)  # read on the plan that holds the start moves
    plan = _with_moves(plan, finish_hr, _with_finish_waits, tuple(FINISH_LINKS))
    base = early_dates(plan)
    if not delays.duration_hr:
        return base
    return early_dates(plan, delays.duration_hr, base=base)


def _with_moves(
    plan: Snapshot,
    moves_hr: dict[str, float],
    with_waits: Callable[[Snapshot, dict[str, float]], Snapshot],
    kinds: tuple[str, ...],
) -> Snapshot:
    """``plan`` with the moves of ``moves_hr`` put back: the hours lost as waits, the hours gained as leads.

    ``with_waits`` inserts the waits and ``kinds`` are the links that take the leads: those of the start, or
    those of the finish.
    """
    leads_hr = {code: -hours for code, hours in moves_hr.items() if hours < 0}
    waits_hr = {code: hours for code, hours in moves_hr.items() if hours > 0}
    if leads_hr:
        plan = _with_leads(plan, leads_hr, kinds)
    if waits_hr:
        plan = with_waits(plan, waits_hr)
    return plan


def _with_leads(plan: Snapshot, leads_hr: dict[str, float], kinds=START_LINKS) -> Snapshot:
    """Shorten the links of ``kinds`` into each activity of ``leads_hr`` by the hours it gained."""
    links = plan.relationships.copy()
    lead_hr = links["succ_code"].map(leads_hr).where(links["type"].isin(kinds)).fillna(0.0)
    links["lag_hr"] = links["lag_hr"].astype(float) - lead_hr
    return replace(plan, relationships=links)


def _finish_delays_hr(plan: Snapshot, delays: OwnDelays) -> dict[str, float]:
    """Hours the finish of each activity held by a finish link moves by itself: start and duration together.

    Not for complete work an open predecessor still holds (``_held_finishes``).
    """
    links = plan.relationships
    held_by_finish_links = set(links.loc[links["type"].isin(list(FINISH_LINKS)), "succ_code"]) - delays.held_finish
    moves_hr = {
        code: delays.start_hr.get(code, 0.0) + delays.duration_hr.get(code, 0.0)
        for code in held_by_finish_links.intersection(delays.task_codes)
    }
    return {code: hours for code, hours in moves_hr.items() if abs(hours) > MINUTE_HR}


def _with_waits(plan: Snapshot, waits_hr: dict[str, float]) -> Snapshot:
    """Insert a wait before each late starter: what held the start holds the wait, the activity follows it."""
    tasks = plan.tasks.copy()
    is_late = tasks["task_code"].isin(waits_hr)
    waits = _wait_rows(tasks[is_late], waits_hr)
    _remove_start_holds(tasks, is_late)
    links = plan.relationships.copy()
    is_holding_start = links["succ_code"].isin(waits_hr) & links["type"].isin(START_LINKS)
    links.loc[is_holding_start, "succ_code"] += WAIT_SUFFIX
    from_waits = _links_from_waits(list(waits_hr), WAIT_SUFFIX, "FS")
    return replace(
        plan,
        tasks=pd.concat([tasks, waits], ignore_index=True),
        relationships=pd.concat([links, from_waits], ignore_index=True),
    )


def _remove_start_holds(tasks: pd.DataFrame, is_late: pd.Series) -> None:
    """Remove, in place, what holds the start of the late activities beside their links: the wait holds it now."""
    for type_column, date_column in CONSTRAINT_SLOTS:
        is_holding = is_late & tasks[type_column].isin(START_HOLDING_CONSTRAINTS)
        _clear_constraint(tasks, is_holding, type_column, date_column)
    if "external_early_start_date" in tasks:
        tasks.loc[is_late, "external_early_start_date"] = pd.NaT


def _with_finish_waits(plan: Snapshot, waits_hr: dict[str, float]) -> Snapshot:
    """Carry later the finish the links ask of each late finisher.

    The finish links into it hold a wait of its own instead, on its calendar and free of any date, and the
    activity finishes no earlier than the wait (FF).
    """
    late_finishers = plan.tasks[plan.tasks["task_code"].isin(waits_hr)]
    waits = _free_of_any_date(_wait_rows(late_finishers, waits_hr, FINISH_WAIT_SUFFIX))
    links = plan.relationships.copy()
    is_holding_finish = links["succ_code"].isin(waits_hr) & links["type"].isin(list(FINISH_LINKS))
    links.loc[is_holding_finish, "succ_code"] += FINISH_WAIT_SUFFIX
    links.loc[is_holding_finish, "type"] = links.loc[is_holding_finish, "type"].map(FINISH_LINKS)
    from_waits = _links_from_waits(list(waits_hr), FINISH_WAIT_SUFFIX, "FF")
    return replace(
        plan,
        tasks=pd.concat([plan.tasks, waits], ignore_index=True),
        relationships=pd.concat([links, from_waits], ignore_index=True),
    )


def _wait_rows(late_activities: pd.DataFrame, waits_hr: dict[str, float], suffix: str = WAIT_SUFFIX) -> pd.DataFrame:
    """One activity per late one, on its calendar, as long as its wait, holding its start constraints."""
    waits = late_activities.copy()
    hours = waits["task_code"].map(waits_hr)
    waits = waits.assign(
        task_id=waits["task_id"].astype(str) + suffix,
        task_code=waits["task_code"] + suffix,
        task_type="TT_Task",
        is_milestone=False,
        is_start_milestone=False,
        target_drtn_hr_cnt=hours,
        remain_drtn_hr_cnt=hours,
        expect_end_date=pd.NaT,
        external_late_end_date=pd.NaT,
    )
    for type_column, date_column in CONSTRAINT_SLOTS:
        _clear_constraint(waits, ~waits[type_column].isin(START_HOLDING_CONSTRAINTS), type_column, date_column)
    return waits


def _free_of_any_date(waits: pd.DataFrame) -> pd.DataFrame:
    """Return the waits as work not started, with no constraint, actual, external or suspend date."""
    waits = waits.assign(status_code="TK_NotStart", is_started=False, act_start_date=pd.NaT)
    waits = waits.assign(external_early_start_date=pd.NaT, suspend_date=pd.NaT, resume_date=pd.NaT)
    for type_column, date_column in CONSTRAINT_SLOTS:
        _clear_constraint(waits, waits.index, type_column, date_column)
    return waits


def _clear_constraint(tasks: pd.DataFrame, rows: pd.Series, type_column: str, date_column: str) -> None:
    """Remove, in place, the constraint of ``rows`` held in ``type_column`` and ``date_column``."""
    tasks.loc[rows, type_column] = ""
    tasks.loc[rows, date_column] = pd.NaT


def _links_from_waits(late_codes: list[str], suffix: str, link_type: str) -> pd.DataFrame:
    """One link of ``link_type``, no lag, from the wait of each late activity to the activity."""
    waits = [code + suffix for code in late_codes]
    links = pd.DataFrame({"pred_code": waits, "succ_code": late_codes})
    return links.assign(type=link_type, lag_hr=0.0)
