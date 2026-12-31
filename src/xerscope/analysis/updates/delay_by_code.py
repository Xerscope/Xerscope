"""Slip due to progress of one week, read by value of a P6 activity code (a discipline, a contractor).

``forensics.half_step`` gives one number for the progress of a week. Here the same number is read by
code value: what the finish would have done had only the activities of that value left the plan.

1. ``own_delays``: what each activity lost by itself, beyond what its predecessors allowed. An
   activity pushed by a late predecessor has no own delay. Two parts, because a start-to-start
   successor follows the start of an activity and not its duration:
   - start: the activity could start and did not (or started ahead of its logic);
   - duration: once started, it took longer (or less) than planned.
2. ``_replayed``: the earlier plan rescheduled with some of these delays put back in. A late start is
   a wait, an activity inserted before the late one; an early start is a lead on the links that
   hold the start; a duration is ``cpm.schedule``'s ``extra_hours``. Where an FF or SF link holds
   the finish, the finish it asks for also moves, by the start and duration delays together; not for
   complete work an open predecessor still holds (``_held_finishes``).
3. ``delay_by_code``: the replay of each value alone, then of every delay together.

The values do not add up to the slip: two delays on parallel paths each move the finish alone, and
together move it once (``overlap_wd``). xerscope shows the overlap and does not share it out: that
is a matter of contract. A value names who carries the activity, not who answers for the delay.

This reading is xerscope's own; AACE RP 29R-03 gives the half-step only (MIP 3.4), and its section
4.2 on concurrency is not implemented. Rules and limits: docs/formulas.md 5.4, docs/adr/0033.
Shifts of the finish are working days of the later update's project calendar, days lost negative.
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
START_HOLDING_CONSTRAINTS = ("CS_MSO", "CS_MSOA", "CS_MANDSTART")  # they hold an early start (cpm.START_LIKE)
CONSTRAINT_SLOTS = (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2"))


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


# --- the earlier plan with some delays put back in --------------------------------------------------


def _with_leads(plan: Snapshot, leads_hr: dict[str, float], kinds=START_LINKS) -> Snapshot:
    """Shorten the links of ``kinds`` into each activity of ``leads_hr`` by the hours it gained."""
    links = plan.relationships.copy()
    lead_hr = links["succ_code"].map(leads_hr).where(links["type"].isin(kinds)).fillna(0.0)
    links["lag_hr"] = links["lag_hr"].astype(float) - lead_hr
    return replace(plan, relationships=links)


def _wait_rows(late_starters: pd.DataFrame, waits_hr: dict[str, float], suffix: str = WAIT_SUFFIX) -> pd.DataFrame:
    """One activity per late starter, on its calendar, as long as its wait, holding its start constraints."""
    waits = late_starters.copy()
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
    for kind, date in CONSTRAINT_SLOTS:
        _clear_constraint(waits, ~waits[kind].isin(START_HOLDING_CONSTRAINTS), kind, date)
    return waits


def _clear_constraint(tasks: pd.DataFrame, rows: pd.Series, kind: str, date: str) -> None:
    """Remove, in place, the constraint of ``rows`` held in the columns ``kind`` and ``date``."""
    tasks.loc[rows, kind] = ""
    tasks.loc[rows, date] = pd.NaT


def _with_waits(plan: Snapshot, waits_hr: dict[str, float]) -> Snapshot:
    """Insert a wait before each late starter: what held the start holds the wait, the activity follows it."""
    tasks, links = plan.tasks.copy(), plan.relationships.copy()
    is_late = tasks["task_code"].isin(waits_hr)
    waits = _wait_rows(tasks[is_late], waits_hr)
    for kind, date in CONSTRAINT_SLOTS:
        _clear_constraint(tasks, is_late & tasks[kind].isin(START_HOLDING_CONSTRAINTS), kind, date)
    if "external_early_start_date" in tasks:
        tasks.loc[is_late, "external_early_start_date"] = pd.NaT
    holds_start = links["succ_code"].isin(waits_hr) & links["type"].isin(START_LINKS)
    links.loc[holds_start, "succ_code"] += WAIT_SUFFIX
    late_codes = list(waits_hr)
    to_late = pd.DataFrame({"pred_code": [code + WAIT_SUFFIX for code in late_codes], "succ_code": late_codes})
    to_late = to_late.assign(type="FS", lag_hr=0.0)
    return replace(
        plan,
        tasks=pd.concat([tasks, waits], ignore_index=True),
        relationships=pd.concat([links, to_late], ignore_index=True),
    )


def _finish_delays_hr(plan: Snapshot, delays: OwnDelays) -> dict[str, float]:
    """Hours the finish of each activity held by a finish link moves by itself: start and duration together."""
    links = plan.relationships
    held = set(links.loc[links["type"].isin(list(FINISH_LINKS)), "succ_code"]) - delays.held_finish
    moves = {
        code: delays.start_hr.get(code, 0.0) + delays.duration_hr.get(code, 0.0)
        for code in held.intersection(delays.task_codes)
    }
    return {code: hours for code, hours in moves.items() if abs(hours) > MINUTE_HR}


def _with_finish_waits(plan: Snapshot, waits_hr: dict[str, float]) -> Snapshot:
    """Carry later the finish the links ask of each late finisher.

    The finish links into it hold a wait of its own instead, on its calendar and free of any date, and the
    activity finishes no earlier than the wait (FF).
    """
    waits = _wait_rows(plan.tasks[plan.tasks["task_code"].isin(waits_hr)], waits_hr, FINISH_WAIT_SUFFIX)
    waits = waits.assign(status_code="TK_NotStart", is_started=False, act_start_date=pd.NaT)
    waits = waits.assign(external_early_start_date=pd.NaT, suspend_date=pd.NaT, resume_date=pd.NaT)
    for kind, date in CONSTRAINT_SLOTS:
        _clear_constraint(waits, waits.index, kind, date)
    links = plan.relationships.copy()
    held = links["succ_code"].isin(waits_hr) & links["type"].isin(list(FINISH_LINKS))
    links.loc[held, "succ_code"] += FINISH_WAIT_SUFFIX
    links.loc[held, "type"] = links.loc[held, "type"].map(FINISH_LINKS)
    late_codes = list(waits_hr)
    to_late = pd.DataFrame({"pred_code": [code + FINISH_WAIT_SUFFIX for code in late_codes], "succ_code": late_codes})
    return replace(
        plan,
        tasks=pd.concat([plan.tasks, waits], ignore_index=True),
        relationships=pd.concat([links, to_late.assign(type="FF", lag_hr=0.0)], ignore_index=True),
    )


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


def _replayed(plan: Snapshot, delays: OwnDelays) -> Schedule:
    """Early dates and finish of ``plan`` with ``delays`` put back in (``cpm.early_dates``)."""
    plan = _with_moves(plan, delays.start_hr, _with_waits, START_LINKS)
    finish_hr = _finish_delays_hr(plan, delays)  # read on the plan that holds the start moves
    plan = _with_moves(plan, finish_hr, _with_finish_waits, tuple(FINISH_LINKS))
    base = early_dates(plan)
    return early_dates(plan, delays.duration_hr, base=base) if delays.duration_hr else base


# --- what each activity lost by itself --------------------------------------------------------------


def _held_finishes(half: Snapshot) -> frozenset[str]:
    """Activities complete in the half-step that an open predecessor still holds.

    Under Retained Logic such work passes on what that predecessor imposes, lag included, to the
    complete work after it too (``cpm.Recalculation.retained_bound``): putting its own gain back on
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


class _OwnDelayReading:
    """The search of ``own_delays``: the delays found so far, and the activities still to read."""

    def __init__(self, old: Snapshot, half: Snapshot):
        self.old = old
        tasks, actual = old.by_code, schedule(half).frame
        self.actual_finish = actual["ef"].to_dict()
        actual_start = half.by_code["act_start_date"].reindex(actual.index)
        self.actual_start = actual_start.fillna(actual["es"]).to_dict()
        self.calendars = {code: old.calendar(clndr_id) for code, clndr_id in tasks["clndr_id"].items()}
        links = old.relationships
        self.predecessors = links.groupby("succ_code")["pred_code"].agg(set).to_dict()
        self.held_by_links = set(links.loc[links["type"].isin(START_LINKS), "succ_code"])
        planned_hr = schedule(old).frame["rem_override_hr"]  # what an expected finish set, if any
        self.remaining_hr = planned_hr.fillna(tasks["remain_drtn_hr_cnt"]).astype(float).to_dict()
        is_open = ~tasks["is_complete"].astype(bool) & ~tasks["is_loe"].astype(bool)
        self.unread_duration = set(tasks.index[is_open])
        self.unread_start = set(tasks.index[is_open & ~tasks["is_started"].astype(bool)])
        self.delays = OwnDelays(held_finish=_held_finishes(half))

    def _hours(self, code: str, planned: pd.Timestamp, actual: pd.Timestamp) -> float:
        """Working hours from ``planned`` to ``actual`` on the activity's calendar, 0 below a minute."""
        hours = self.calendars[code].work_hours(planned, actual)
        return hours if abs(hours) > MINUTE_HR else 0.0

    def _start_gaps_hr(self, planned_start: dict) -> dict[str, float]:
        """Start gaps not read yet; an early start no link held is read with the duration."""
        gaps = {code: self._hours(code, planned_start[code], self.actual_start[code]) for code in self.unread_start}
        return {code: gap for code, gap in gaps.items() if gap > 0 or (gap < 0 and code in self.held_by_links)}

    def _finish_gaps_hr(self, planned_finish: dict) -> dict[str, float]:
        actual = self.actual_finish
        gaps = {code: self._hours(code, planned_finish[code], actual[code]) for code in self.unread_duration}
        return {code: gap for code, gap in gaps.items() if gap}

    def _read(self, code: str, start_gaps: dict[str, float], finish_gaps: dict[str, float]) -> None:
        """Record the start gap of ``code``, else its finish gap: the duration is read once the start is in place."""
        if code in start_gaps:
            self.delays.start_hr[code] = start_gaps[code]
            self.unread_start.discard(code)
            return
        self.delays.duration_hr[code] = max(finish_gaps[code], -self.remaining_hr[code])
        self.unread_duration.discard(code)

    def has_read_first_gaps(self) -> bool:
        """Read the gaps no other gap precedes; False when none is left."""
        planned = _replayed(self.old, self.delays).frame
        start_gaps = self._start_gaps_hr(planned["es"].to_dict())
        finish_gaps = self._finish_gaps_hr(planned["ef"].to_dict())
        behind = set(start_gaps) | set(finish_gaps)
        first = [code for code in behind if not self.predecessors.get(code, set()) & behind]
        for code in first:
            self._read(code, start_gaps, finish_gaps)
        return bool(first)


def own_delays(old: Snapshot, half: Snapshot) -> OwnDelays:
    """Return what each activity of ``old`` lost by itself in ``half``, its half-step (``forensics.progressed``).

    The dates of the two are compared from the start of the network: the first gaps are the activities' own;
    put back in the plan, they explain the gaps of the successors they pushed, and what remains is
    read in turn. Each activity is read twice at most, so the search ends. Complete work and levels
    of effort are left out.
    """
    reading = _OwnDelayReading(old, half)
    while reading.has_read_first_gaps():
        pass
    return reading.delays


# --- the slip by code value -------------------------------------------------------------------------

VALUE_COLUMNS = ["code_value", "delayed_tasks", "alone_wd"]
DELAYED_TASK_COLUMNS = ["task_code", "task_name", "code_value", "start_move_d", "duration_move_d"]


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


def value_of_tasks(snapshot: Snapshot, code_type: str) -> dict[str, str]:
    """Value of ``code_type`` per Activity ID; several values are all named ("CIV + ELEC"), none is chosen."""
    assigned = snapshot.task_codes[snapshot.task_codes["code_type"] == code_type]
    values = assigned["code_id"].map(snapshot.code_paths(code_type))
    return values.groupby(assigned["task_code"]).agg(lambda paths: " + ".join(sorted(paths))).to_dict()


def _delayed_tasks(old: Snapshot, delays: OwnDelays, value_of_task: dict[str, str]) -> pd.DataFrame:
    """One row per activity with an own delay, its moves in days of its calendar, days lost negative."""
    tasks = old.by_code.loc[delays.task_codes, ["task_name", "hours_per_day"]].reset_index()
    codes = tasks["task_code"]
    tasks["code_value"] = codes.map(value_of_task).fillna(NO_VALUE)
    for column, hours in (("start_move_d", delays.start_hr), ("duration_move_d", delays.duration_hr)):
        tasks[column] = 0.0 - (codes.map(hours).fillna(0.0).astype(float) / tasks["hours_per_day"]).round(2)
    return tasks[DELAYED_TASK_COLUMNS]


def half_step_and_delays(old: Snapshot, new: Snapshot) -> tuple[Snapshot, OwnDelays]:
    """Return the half-step of the two updates and the own delays found in it: no task code is read."""
    half = progressed(old, new)
    return half, own_delays(old, half)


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
    rows = []
    for value, delayed in tasks.groupby("code_value"):
        alone = _replayed(old, delays.of(set(delayed["task_code"])))
        rows.append((value, len(delayed), finish_move_wd(new, planned_finish, alone.finish)))
    values = pd.DataFrame(rows, columns=VALUE_COLUMNS).sort_values(["alone_wd", "code_value"], ignore_index=True)
    return DelayByCode(
        values=values,
        tasks=tasks,
        slip_wd=finish_move_wd(new, planned_finish, schedule(half).finish),
        together_wd=finish_move_wd(new, planned_finish, _replayed(old, delays).finish),
    )
