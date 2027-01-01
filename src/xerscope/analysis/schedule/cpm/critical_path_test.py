"""The critical path test (DCMA-12, DECM 06A401a): whether a delay reaches the project finish.

The first open activity of the longest path is delayed by a number of working days and the project recalculated.
On a sound network the finish moves by as much. When it does not, something stops the delay on the way: a missing
link, a mandatory date, an expected finish that gives up the time. The note says what, and by how much.

Example: A (3 days) then B (2 days) from Monday 2 March finish on Friday 6 March. A delay of 2 days on A moves the
finish to Tuesday 10 March: passed. With a Mandatory Finish on 6 March on the closing milestone, the finish does not
move: failed, and the note names the milestone.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import pandas as pd

from ....xer import Snapshot
from ....xer.calendar import TimeAxis, hours_to_days
from ....xer.model import CONSTRAINT
from .engine import schedule
from .errors import ScheduleError
from .network.activity import MANDATORY
from .results import Schedule

HOLDING_A_FINISH = ("CS_MEO", "CS_MEOA", "CS_MANDFIN")  # the constraints that keep a finish late
A_FEW_SECONDS_HR = 1e-6  # below it, two durations in hours are the same


@dataclass
class CriticalPathTest:
    """The verdict of the test, and what explains it."""

    passed: bool
    note: str
    delayed: str | None = None  # Activity ID
    shift_h: float = 0.0  # how far the finish moved, working hours of the delayed activity
    blocking: list[dict] = field(default_factory=list)  # the activities that may hold the delay back
    held_task: str = ""  # the delayed activity, when a date on it absorbed part of the delay

    def copy(self) -> CriticalPathTest:
        """Return the same result with rows of its own."""
        return replace(self, blocking=[dict(row) for row in self.blocking])


def critical_path_test(snapshot: Snapshot, delay_days: float) -> CriticalPathTest:
    """Tell whether a delay on the first open activity of the critical path reaches the project finish.

    ``delay_days``: working days of that activity's calendar. The result, a failure included, is held on the
    snapshot per delay: DCMA-12 and 06A401a share one recalculation. Each call returns its own copy.
    """
    results = getattr(snapshot, "_xs_critical_path_tests", None)
    if results is None:
        results = {}
        object.__setattr__(snapshot, "_xs_critical_path_tests", results)
    if delay_days not in results:
        results[delay_days] = _result(snapshot, delay_days)
    return results[delay_days].copy()


def _result(snapshot: Snapshot, delay_days: float) -> CriticalPathTest:
    """Schedule the project twice, without and with the delay, and read what moved."""
    code = None
    try:
        base = schedule(snapshot)
        activity = _first_open_on_longest_path(snapshot.activities, base.frame)
        if activity is None:
            return CriticalPathTest(False, "no open task on the longest path: the critical path is not defined")
        code = activity["task_code"]
        delayed = schedule(snapshot, {code: delay_days * float(activity["hours_per_day"])}, base=base)
    except ScheduleError as error:  # a loop, or a duration or a lag the engine cannot place
        return CriticalPathTest(False, str(error), code)
    move = _measured_move(snapshot, activity, delay_days, base, delayed)
    note = _move_note(move) + _calendar_note(snapshot, move) + _absorbed_note(move) + _project_finish_note(move)
    blocking: list[dict] = []
    if not move.passed:
        blocking, reasons = _what_stops_the_delay(snapshot, move)
        note += reasons
    return CriticalPathTest(
        move.passed, note, code, move.shift_hr, blocking, held_task=code if move.finish_date else ""
    )


# --- what is delayed, and where the project finishes ---------------------------------------------------------


def _first_open_on_longest_path(activities: pd.DataFrame, frame: pd.DataFrame) -> pd.Series | None:
    """Return the open activity of the longest path that starts first, the lowest Activity ID among equals.

    The critical path is read as the longest path: with negative float, "total float <= 0" would also take in
    less critical paths. Milestones and levels of effort are not delayed.
    """
    is_candidate = ~activities["is_complete"] & ~activities["is_loe"] & ~activities["is_milestone"]
    candidates = activities[is_candidate].drop_duplicates("task_code")
    is_on_path = candidates["task_code"].map(frame["longest_path"]).fillna(False).astype(bool)
    if not is_on_path.any():
        return None
    on_path = candidates[is_on_path]
    on_path = on_path.assign(_starts=on_path["task_code"].map(frame["remaining_start"]))
    return on_path.sort_values(["_starts", "task_code"]).iloc[0]


def _end_points(snapshot: Snapshot, frame: pd.DataFrame) -> list[str]:
    """Return the activities no scheduled work follows, levels of effort apart.

    A level of effort drives nothing: it is no end, and does not make its predecessor something else than one.
    Nor does a successor missing from ``frame``: xerscope schedules no WBS summary (docs/cpm.md).
    """
    activities, links = snapshot.activities, snapshot.relationships
    levels_of_effort = set(activities.loc[activities["is_loe"].astype(bool), "task_code"])
    work = [code for code in frame.index if code not in levels_of_effort]
    # one set for all the activities: a search per activity took 33 s on Hotel
    followed = set(links.loc[links["succ_code"].isin(work), "pred_code"])
    return [code for code in work if code not in followed]


# --- how far the finish moved --------------------------------------------------------------------------------


@dataclass
class _Move:
    """What the delay did to the project finish: the measures the verdict and the note read."""

    code: str  # the delayed activity
    delay_days: float
    hours_per_day: float  # of its calendar
    base_finish: pd.Timestamp  # latest early finish of the end points, without the delay
    delayed_finish: pd.Timestamp  # the same, with it
    project_finish: pd.Timestamp  # latest early finish of all the work, without the delay
    shift_hr: float  # from one finish to the other, working hours of the delayed activity's calendar
    own_move: pd.Timedelta  # how far the delayed activity's own finish moved
    end_move: pd.Timedelta  # how far the project's finish moved
    is_reached: bool  # the end points that finish the project moved
    shortened_hr: pd.Series  # Activity ID -> hours an expected finish gave up, the delayed activity apart
    finish_date: str  # the constraint that sets the delayed activity's finish, "" without one
    absorbed_hr: float  # the part of the delay that date kept off that finish
    is_cut_on_path: bool  # an activity of the longest path gave up remaining duration to an expected finish

    @property
    def delay_hr(self) -> float:
        """The delay in working hours."""
        return self.delay_days * self.hours_per_day

    @property
    def is_whole(self) -> bool:
        """Tell whether the finish moved by the whole delay.

        In working hours of the delayed activity, or, when the path crosses calendars with other days off, in
        calendar days: the finish then moved at least as far as the delayed activity's own finish. A finish held
        by a date does not move, and proves nothing; nor do calendar days once work of the path was cut, a
        weekend then making up for it.
        """
        if self.shift_hr >= self.delay_hr - A_FEW_SECONDS_HR:
            return True
        if self.is_cut_on_path:
            return False
        return self.own_move > pd.Timedelta(0) and self.end_move >= self.own_move

    @property
    def passed(self) -> bool:
        """Tell whether the test passes: the whole delay arrived, or part of it and nothing stopped the rest.

        Part of it is no failure by itself: PAM 200.1 §4.12 reads its proportion "assuming zero float", and the
        delayed activity can have float on its own finish. A delay stopped on the way is one: the finish does
        not move, or an expected finish gives up remaining duration.
        """
        return self.is_whole or (self.is_reached and self.shortened_hr.empty)


def _measured_move(
    snapshot: Snapshot, activity: pd.Series, delay_days: float, base: Schedule, delayed: Schedule
) -> _Move:
    code, hours_per_day = activity["task_code"], float(activity["hours_per_day"])
    end_points = _end_points(snapshot, base.frame)
    finishes, delayed_finishes = base.frame.loc[end_points, "ef"], delayed.frame.loc[end_points, "ef"]
    base_finish, delayed_finish = finishes.max(), delayed_finishes.max()
    axis = _axis_over(snapshot, activity["clndr_id"], base_finish, delayed_finish)
    shortened_hr = _given_up_hr(snapshot, base, delayed)
    shortened_hr = shortened_hr[(shortened_hr > A_FEW_SECONDS_HR) & (shortened_hr.index != code)]
    is_on_path = base.frame["longest_path"].astype(bool)
    finish_date, absorbed_hr = _held_by_a_date(snapshot, activity, delay_days * hours_per_day, base, delayed)
    return _Move(
        code=code,
        delay_days=delay_days,
        hours_per_day=hours_per_day,
        base_finish=base_finish,
        delayed_finish=delayed_finish,
        project_finish=base.finish,
        shift_hr=axis.between(base_finish, delayed_finish) / 60,
        own_move=delayed.frame.at[code, "ef"] - base.frame.at[code, "ef"],
        end_move=delayed_finish - base_finish,
        is_reached=delayed_finishes[finishes == base_finish].max() > base_finish,
        shortened_hr=shortened_hr,
        finish_date=finish_date,
        absorbed_hr=absorbed_hr,
        is_cut_on_path=bool(is_on_path[shortened_hr.index].any()),
    )


def _axis_over(snapshot: Snapshot, clndr_id: str | None, first: pd.Timestamp, last: pd.Timestamp) -> TimeAxis:
    """Return the time axis of a calendar (the project's for None) from one date to the day after another."""
    calendar = snapshot.calendar() if clndr_id is None else snapshot.calendar(clndr_id)
    return TimeAxis(calendar, first.date(), (last + pd.Timedelta(days=1)).date())


def _given_up_hr(snapshot: Snapshot, base: Schedule, delayed: Schedule) -> pd.Series:
    """Return the remaining hours each activity loses to the delay, where an expected finish had set them.

    Once the date is ignored or a later bound wins, the work has the remaining duration of the file (0 before P6 26
    once pushed past the date, without an assignment), except on work its resources place, sized by its
    assignments.
    """
    hours_of_file = snapshot.by_code["remain_drtn_hr_cnt"].astype(float).fillna(0).clip(lower=0)
    is_sized_by_resources = base.frame["resource_dependent"].astype(bool)
    left_hr = delayed.frame["rem_override_hr"].reindex(base.frame.index)
    left_hr = left_hr.fillna(hours_of_file.reindex(base.frame.index).where(~is_sized_by_resources))
    return (base.frame["rem_override_hr"] - left_hr).fillna(0)


def _held_by_a_date(
    snapshot: Snapshot, activity: pd.Series, delay_hr: float, base: Schedule, delayed: Schedule
) -> tuple[str, float]:
    """Return the constraint that sets the delayed activity's own finish, and the hours of the delay it absorbs.

    ("", 0) when no date does, or when nothing is absorbed.
    """
    finish, delayed_finish = (result.frame.at[activity["task_code"], "ef"] for result in (base, delayed))
    dates = [date for date in (activity.get("cstr_date"), activity.get("cstr_date2")) if pd.notna(date)]
    axis = _axis_over(snapshot, activity["clndr_id"], min([finish, *dates]), max([delayed_finish, *dates]))
    absorbed_hr = delay_hr - axis.between(finish, delayed_finish) / 60
    finish_date = _date_setting_the_finish(activity, axis, finish) if absorbed_hr > A_FEW_SECONDS_HR else ""
    return (finish_date, absorbed_hr) if finish_date else ("", 0.0)


def _date_setting_the_finish(activity: pd.Series, axis: TimeAxis, finish: pd.Timestamp) -> str:
    """Return the constraint of the activity that falls on its finish, named as P6 does; "" without one."""
    for type_column, date_column in (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2")):
        constraint, date = activity.get(type_column), activity.get(date_column)
        if constraint in HOLDING_A_FINISH and pd.notna(date) and axis.between(date, finish) == 0:
            return f"{CONSTRAINT[constraint]} date of {activity['task_code']} ({date:%Y-%m-%d})"
    return ""


# --- the note ------------------------------------------------------------------------------------------------


def _move_note(move: _Move) -> str:
    """Say the delay asked, the finish before and after, and the move in working days."""
    note = (
        f"+{move.delay_days:g} wd on {move.code}: forecast finish {move.base_finish:%Y-%m-%d} -> "
        f"{move.delayed_finish:%Y-%m-%d}, moved {move.shift_hr / move.hours_per_day:+.1f} wd"
    )
    if not move.passed:
        note += f" instead of {move.delay_days:+g}"
    if move.shift_hr > move.delay_hr + A_FEW_SECONDS_HR:
        note += " (more: the path crosses other calendars' non-working days)"
    return note


def _calendar_note(snapshot: Snapshot, move: _Move) -> str:
    """Say the move on the project calendar and in calendar days, when it is less than the delay.

    It tells a calendar effect from an absorbed delay.
    """
    if move.shift_hr >= move.delay_hr - A_FEW_SECONDS_HR:
        return ""
    axis = _axis_over(snapshot, None, move.base_finish, move.delayed_finish)
    project_day_hr = snapshot.calendar().hours_per_day or move.hours_per_day
    shift_wd = axis.between(move.base_finish, move.delayed_finish) / 60 / project_day_hr
    return (
        f" ({shift_wd:+.1f} wd on the project calendar; {move.end_move.days:+d} calendar days against "
        f"{move.own_move.days:+d} for {move.code}'s own finish{_why_less(move)})"
    )


def _why_less(move: _Move) -> str:
    """Say why the finish moved less than the delay when nothing failed; a date is said by ``_absorbed_note``."""
    if move.finish_date:
        return ""
    if move.is_whole:
        return ": a calendar effect, the whole delay reached the finish"
    if move.passed:
        return f": the delay reaches the finish, less float on {move.code}'s own finish or a calendar effect"
    return ""


def _absorbed_note(move: _Move) -> str:
    """Say what the finish date of the delayed activity took of the delay."""
    if not move.finish_date:
        return ""
    absorbed_wd = hours_to_days(move.absorbed_hr, move.hours_per_day)
    return f"; the {move.finish_date} absorbed {absorbed_wd:.1f} of the {move.delay_days:g} wd"


def _project_finish_note(move: _Move) -> str:
    """Say P6's project finish when it is later than the finish the test reads.

    P6 takes "the latest early finish date of the last activity" (Oracle, Backward pass): work that another
    follows by its start alone can finish last.
    """
    if move.project_finish.date() <= move.base_finish.date():
        return ""
    return f"; P6's project finish is {move.project_finish:%Y-%m-%d}, on an activity this test does not end on"


# --- what stops the delay ------------------------------------------------------------------------------------


def _what_stops_the_delay(snapshot: Snapshot, move: _Move) -> tuple[list[dict], str]:
    """Return the activities that may hold a failed delay back, and what the note says of them."""
    links, note = snapshot.relationships, ""
    follows_its_finish = (links["pred_code"] == move.code) & links["type"].isin(["FS", "FF"])
    if not move.is_reached and not follows_its_finish.any():
        note += f"; {move.code} has no FS or FF successor: nothing follows its finish"
    pinned = _pinned_by_a_mandatory_date(snapshot.activities)
    if pinned:
        note += f"; mandatory constraints may absorb it: {', '.join(row['task_code'] for row in pinned[:5])}"
    absorbing = _absorbing_expected_finishes(snapshot.activities, move)
    if absorbing:
        listed = ", ".join(f"{row['task_code']} ({row['absorbed_wd']:g} wd)" for row in absorbing[:5])
        note += f"; expected finish dates absorb it (remaining duration cut when pushed past them): {listed}"
    return pinned + absorbing, note


def _pinned_by_a_mandatory_date(activities: pd.DataFrame) -> list[dict]:
    """Return the open activities with a mandatory date; that of a finished one is history."""
    is_mandatory = activities["cstr_type"].isin(MANDATORY) | activities["cstr_type2"].isin(MANDATORY)
    pinned = activities[is_mandatory & ~activities["is_complete"].astype(bool)]
    return [
        {**row, "reason": "mandatory date", "absorbed_wd": None}
        for row in pinned[["task_code", "task_name", "cstr_type", "cstr_type2"]].to_dict("records")
    ]


def _absorbing_expected_finishes(activities: pd.DataFrame, move: _Move) -> list[dict]:
    """Return the activities whose expected finish gave up remaining duration, the largest cut first."""
    by_code = activities.set_index("task_code")
    names, hours_per_day = by_code["task_name"], by_code["hours_per_day"].astype(float)
    return [
        {
            "task_code": code,
            "task_name": names.get(code, ""),
            "cstr_type": "",
            "cstr_type2": "",
            "reason": "expected finish",
            "absorbed_wd": round(float(given_up_hr / hours_per_day.get(code, move.hours_per_day)), 1),
        }
        for code, given_up_hr in move.shortened_hr.sort_values(ascending=False).items()
    ]
