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
   hold the start; a duration is ``cpm.schedule``'s ``extra_hours``.
3. ``delay_by_code``: the replay of each value alone, then of every delay together.

The values do not add up to the slip: two delays on parallel paths each move the finish alone, and
together move it once (``overlap_wd``). xerscope shows the overlap and does not share it out: that
is a matter of contract. A value names who carries the activity, not who answers for the delay.

This reading is xerscope's own; AACE RP 29R-03 gives the half-step only (MIP 3.4), and its section
4.2 on concurrency is not implemented. Rules and limits: docs/formulas.md 5.4, docs/adr/0033.
Shifts of the finish are working days of the later update's project calendar, days lost negative.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field, replace

import pandas as pd

from ...xer import Snapshot
from ..schedule.cpm import Schedule, schedule
from ..schedule.task_filters import NO_VALUE
from .forensics import finish_move_wd, progressed

WAIT_SUFFIX = "~wait"  # Activity ID of the wait inserted before a late starter
MINUTE_HR = 1 / 60  # P6 schedules to the minute: a smaller gap is rounding
START_LINKS = ("FS", "SS")  # the links that hold a successor's start
START_HOLDING_CONSTRAINTS = ("CS_MSO", "CS_MSOA", "CS_MANDSTART")  # they hold an early start (cpm.START_LIKE)
CONSTRAINT_SLOTS = (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2"))


@dataclass(frozen=True)
class OwnDelays:
    """Hours lost by each activity itself, on its own calendar: lost positive, gained negative."""

    start_hr: dict[str, float] = field(default_factory=dict)
    duration_hr: dict[str, float] = field(default_factory=dict)

    @property
    def task_codes(self) -> list[str]:
        """Activity IDs with a delay of either part, sorted."""
        return sorted(set(self.start_hr) | set(self.duration_hr))

    def of(self, task_codes: Collection[str]) -> OwnDelays:
        """Keep the delays of ``task_codes``."""
        return OwnDelays(
            {code: hours for code, hours in self.start_hr.items() if code in task_codes},
            {code: hours for code, hours in self.duration_hr.items() if code in task_codes},
        )


# --- the earlier plan with some delays put back in --------------------------------------------------


def _with_leads(plan: Snapshot, leads_hr: dict[str, float]) -> Snapshot:
    """Shorten the links that hold the start of each early starter by the hours it gained."""
    links = plan.relationships.copy()
    lead_hr = links["succ_code"].map(leads_hr).where(links["type"].isin(START_LINKS)).fillna(0.0)
    links["lag_hr"] = links["lag_hr"].astype(float) - lead_hr
    return replace(plan, relationships=links)


def _wait_rows(late_starters: pd.DataFrame, waits_hr: dict[str, float]) -> pd.DataFrame:
    """One activity per late starter, on its calendar, as long as its wait, holding its start constraints."""
    waits = late_starters.copy()
    hours = waits["task_code"].map(waits_hr)
    waits = waits.assign(
        task_id=waits["task_id"].astype(str) + WAIT_SUFFIX,
        task_code=waits["task_code"] + WAIT_SUFFIX,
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


def _replayed(plan: Snapshot, delays: OwnDelays) -> Schedule:
    """Schedule ``plan`` with ``delays`` put back in."""
    leads_hr = {code: -hours for code, hours in delays.start_hr.items() if hours < 0}
    waits_hr = {code: hours for code, hours in delays.start_hr.items() if hours > 0}
    if leads_hr:
        plan = _with_leads(plan, leads_hr)
    if waits_hr:
        plan = _with_waits(plan, waits_hr)
    return schedule(plan, delays.duration_hr, base=schedule(plan))


# --- what each activity lost by itself --------------------------------------------------------------


class _OwnDelayReading:
    """The search of ``own_delays``: the delays found so far, and the activities still to read."""

    def __init__(self, old: Snapshot, half: Snapshot):
        self.old, self.tasks = old, old.by_code
        self.actual = schedule(half).frame
        actual_start = half.by_code["act_start_date"].reindex(self.actual.index)
        self.actual_start = actual_start.fillna(self.actual["es"])
        links = old.relationships
        self.predecessors = links.groupby("succ_code")["pred_code"].agg(set).to_dict()
        self.held_by_links = set(links.loc[links["type"].isin(START_LINKS), "succ_code"])
        planned_hr = schedule(old).frame["rem_override_hr"]  # what an expected finish set, if any
        self.remaining_hr = planned_hr.fillna(self.tasks["remain_drtn_hr_cnt"]).astype(float)
        is_open = ~self.tasks["is_complete"].astype(bool) & ~self.tasks["is_loe"].astype(bool)
        self.unread_duration = set(self.tasks.index[is_open])
        self.unread_start = set(self.tasks.index[is_open & ~self.tasks["is_started"].astype(bool)])
        self.delays = OwnDelays()

    def _hours(self, code: str, planned: pd.Timestamp, actual: pd.Timestamp) -> float:
        """Working hours from ``planned`` to ``actual`` on the activity's calendar, 0 below a minute."""
        hours = self.old.calendar(self.tasks.at[code, "clndr_id"]).work_hours(planned, actual)
        return hours if abs(hours) > MINUTE_HR else 0.0

    def _start_gaps_hr(self, planned: pd.DataFrame) -> dict[str, float]:
        """Start gaps not read yet; an early start no link held is read with the duration."""
        gaps = {code: self._hours(code, planned.at[code, "es"], self.actual_start[code]) for code in self.unread_start}
        return {code: gap for code, gap in gaps.items() if gap > 0 or (gap < 0 and code in self.held_by_links)}

    def _finish_gaps_hr(self, planned: pd.DataFrame) -> dict[str, float]:
        actual = self.actual["ef"]
        gaps = {code: self._hours(code, planned.at[code, "ef"], actual[code]) for code in self.unread_duration}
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
        start_gaps, finish_gaps = self._start_gaps_hr(planned), self._finish_gaps_hr(planned)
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


def delay_by_code(old: Snapshot, new: Snapshot, code_type: str) -> DelayByCode:
    """Slip due to progress between two updates, by value of ``code_type`` (the label in ``old``'s file).

    The values are those the earlier update assigns: the plan the week was worked to. Raises
    ``ScheduleError`` when an update cannot be scheduled.
    """
    half = progressed(old, new)
    delays = own_delays(old, half)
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
