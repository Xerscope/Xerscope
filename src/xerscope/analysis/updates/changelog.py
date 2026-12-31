"""What changed between two XER files of the same project (activities matched by ID).

One row per change: ``category, change, task_code, task_name, wbs_code, field, before,
after, delta, unit``. ``before`` / ``after`` are display strings (dates, numbers and text
mix in one column); ``delta`` is numeric where it means something: working days on the
activity's calendar for dates and durations, points for % complete, hours for budgets.

Sign of ``delta``. A start, a finish or the forecast finish of the project: working days gained
(+) or lost (-), so a date that goes later reads negative, as the finish variances do. Every
other row is after minus before (a duration from 10 to 15 days reads +5); the status date row
is the working days elapsed between the two updates.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from itertools import count
from typing import NamedTuple

import numpy as np
import pandas as pd

from ...store import SnapshotStore, update_labels
from ...xer import Snapshot
from ...xer.model import SCHEDULE_OPTIONS
from ..schedule.populations import joined_sorted

CATEGORIES = [
    "Project",
    "Scope",
    "Tasks",
    "Durations",
    "Relationships",
    "Progress",
    "Dates",
    "Float",
    "Constraints",
    "Resources",
    "Calendars",
    "Options",
]
COLS = ["category", "change", "task_code", "task_name", "wbs_code", "field", "before", "after", "delta", "unit"]


def _format_value(value) -> str:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    if isinstance(value, pd.Timestamp):
        return f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, (float, np.floating)):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


def _change(category, change, task_code, field, before, after, delta=None, unit=""):
    """One change as a plain tuple; :func:`_to_frame` adds the activity name and WBS."""
    return (category, change, task_code, field, before, after, delta, unit)


def _to_frame(changes: list[tuple], previous: pd.DataFrame, current: pd.DataFrame) -> pd.DataFrame:
    """Rows with the activity name and WBS looked up in the new update, else in the old one."""
    names = _by_task_code(previous, "task_name") | _by_task_code(current, "task_name")
    wbs_codes = _by_task_code(previous, "wbs_code") | _by_task_code(current, "wbs_code")
    rows = [
        (category, change, task_code, names.get(task_code), wbs_codes.get(task_code), *values)
        for category, change, task_code, *values in changes
    ]
    frame = pd.DataFrame(rows, columns=COLS)
    for column in ("before", "after"):
        frame[column] = frame[column].map(_format_value)
    frame["delta"] = pd.to_numeric(frame["delta"], errors="coerce")
    return frame


def _by_task_code(activities: pd.DataFrame, column: str) -> dict:
    """The values of ``column`` by Task ID: a lookup per change costs far less here than in the table."""
    return dict(zip(activities.index, activities[column].tolist(), strict=True))


def _differs(before: pd.Series, after: pd.Series) -> pd.Series:
    """True where the value changed (two missing values are equal)."""
    return ~((before == after) | (before.isna() & after.isna()))


def _rows_where(is_changed: pd.Series, *columns: pd.Series) -> Iterator[tuple]:
    """The Task ID, then the value of each of ``columns``, for every activity where ``is_changed``.

    Whole columns are filtered: a table lookup per value was most of the time of a changelog.
    """
    return zip(is_changed.index[is_changed], *(column[is_changed].tolist() for column in columns), strict=True)


# --- calendars of two updates ----------------------------------------------------------------------
#
# ``clndr_id`` is P6's internal key: it holds within one database, so an export of another database, or of a
# plan imported again, carries the same calendars under other numbers. Updates join on what the planner reads
# (docs/adr/0003), here the calendar's name: before two updates are compared, the later one is written on the
# earlier one's numbers.


def _ids_by_name(snapshot: Snapshot) -> dict[str, str]:
    """Id of each calendar whose name is not blank and no other calendar of the file holds."""
    calendars = snapshot.work_calendars
    held = Counter(calendar.name for calendar in calendars.values())
    return {calendar.name: key for key, calendar in calendars.items() if calendar.name and held[calendar.name] == 1}


def _referenced_ids(snapshot: Snapshot) -> set[str]:
    """Calendar ids the activities, the resources' assignments and the project name."""
    ids = set(snapshot.tasks["clndr_id"].astype(str)) | {snapshot.project_clndr_id}
    if "rsrc_clndr_id" in snapshot.assignments:
        ids |= set(snapshot.assignments["rsrc_clndr_id"].astype(str))
    return ids - {""}


def _matched_numbers(old: Snapshot, new: Snapshot) -> dict[str, str]:
    """Id in ``old`` of each calendar id of ``new`` that names a calendar of ``old``.

    Matched by name, when one calendar of each file holds it; else by id, among the calendars the names did
    not match.
    """
    old_names, new_names = _ids_by_name(old), _ids_by_name(new)
    numbers = {new_names[name]: old_names[name] for name in old_names.keys() & new_names.keys()}
    matched = set(numbers.values())
    for key in new.work_calendars.keys() - numbers.keys():
        if key in old.work_calendars and key not in matched:
            numbers[key] = key
    return numbers


def _left_over_numbers(old: Snapshot, new: Snapshot, matched: dict[str, str]) -> dict[str, str]:
    """Number of each calendar id of ``new`` that ``matched`` leaves out.

    Such a calendar is new: it keeps its id unless ``old`` or a match uses it.
    """
    taken = set(matched.values()) | set(old.work_calendars)
    left_over = sorted((set(new.work_calendars) | _referenced_ids(new)) - matched.keys())
    free = (str(number) for number in count(1) if str(number) not in taken | set(left_over))
    return {key: next(free) if key in taken else key for key in left_over}


def _new_numbers(old: Snapshot, new: Snapshot) -> dict[str, str]:
    """Number each calendar id of ``new`` must take, where it is not its own."""
    matched = _matched_numbers(old, new)
    numbers = matched | _left_over_numbers(old, new, matched)
    return {key: number for key, number in numbers.items() if key != number}


def with_earlier_calendar_ids(old: Snapshot, new: Snapshot) -> Snapshot:
    """Return ``new`` with its calendars numbered as in ``old``; ``new`` itself when they already are."""
    numbers = _new_numbers(old, new)
    if not numbers:
        return new
    tasks = new.tasks.assign(clndr_id=new.tasks["clndr_id"].replace(numbers))
    assignments = new.assignments
    if "rsrc_clndr_id" in assignments:
        assignments = assignments.assign(rsrc_clndr_id=assignments["rsrc_clndr_id"].replace(numbers))
    calendars = new.calendars
    if "clndr_id" in calendars:
        calendars = calendars.assign(clndr_id=calendars["clndr_id"].astype(str).replace(numbers))
    work_calendars = {
        numbers.get(key, key): replace(calendar, clndr_id=numbers.get(key, key))
        for key, calendar in new.work_calendars.items()
    }
    return replace(
        new,
        tasks=tasks,
        assignments=assignments,
        calendars=calendars,
        work_calendars=work_calendars,
        project_clndr_id=numbers.get(new.project_clndr_id, new.project_clndr_id),
    )


# --- the changelog -----------------------------------------------------------------------------------


def changelog(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    new = with_earlier_calendar_ids(old, new)  # calendars are matched by name, not by P6's internal id
    previous_all = old.by_code
    current_all = new.by_code
    common = sorted(set(previous_all.index) & set(current_all.index))
    previous, current = previous_all.loc[common], current_all.loc[common]
    changes = (
        _project_changes(old, new, previous_all, current_all)
        + _scope_changes(previous_all, current_all)
        + _activity_changes(old, new, previous, current)
        + _wbs_code_changes(old, new)
        + _duration_changes(previous, current)
        + _progress_changes(previous, current)
        + _date_and_float_changes(new, previous, current)
        + _constraint_changes(previous, current)
        + _budget_changes(previous, current)
        + _assignment_changes(old, new, previous_all, current_all)
        + _date_input_changes(previous, current)
        + _assignment_input_changes(old, new, previous, current)
        + _project_input_changes(old, new)
        + _relationship_changes(old, new)
        + _calendar_definition_changes(old, new)
        + _option_changes(old, new)
    )
    frame = _to_frame(changes, previous_all, current_all)
    frame["category"] = pd.Categorical(frame["category"], CATEGORIES, ordered=True)
    return frame.sort_values(["category", "change", "task_code"], kind="stable").reset_index(drop=True)


def _project_changes(old: Snapshot, new: Snapshot, previous_all: pd.DataFrame, current_all: pd.DataFrame) -> list:
    data_date_shift = new.project_working_days(old.data_date, new.data_date) if old.data_date is not None else None
    # days lost read negative; 0.0 - x, not -x: a finish that did not move stays 0.0, never -0.0
    finish_shift = (
        0.0 - new.project_working_days(old.finish_date, new.finish_date) if old.finish_date is not None else None
    )
    old_links, new_links = len(old.relationships), len(new.relationships)
    old_count, new_count = len(previous_all), len(current_all)
    return [
        _change("Project", "status date", "", "status date", old.data_date, new.data_date, data_date_shift, "wd"),
        _change(
            "Project", "forecast finish", "", "forecast finish", old.finish_date, new.finish_date, finish_shift, "wd"
        ),
        _change("Project", "activities", "", "activities", old_count, new_count, new_count - old_count),
        _change("Project", "relationships", "", "relationships", old_links, new_links, new_links - old_links),
    ]


def _scope_changes(previous_all: pd.DataFrame, current_all: pd.DataFrame) -> list:
    changes = []
    for code in sorted(set(current_all.index) - set(previous_all.index)):
        changes.append(_change("Scope", "added", code, "activity", None, current_all.loc[code, "task_name"]))
    for code in sorted(set(previous_all.index) - set(current_all.index)):
        changes.append(_change("Scope", "deleted", code, "activity", previous_all.loc[code, "task_name"], None))
    return changes


def _wbs_places(snapshot: Snapshot) -> dict[str, tuple[str, ...]]:
    """wbs_id -> the ids from the element up to the top of the tree: where it sits, whatever its codes are."""
    if snapshot.wbs.empty:  # a file without PROJWBS
        return {}
    parents = dict(zip(snapshot.wbs["wbs_id"], snapshot.wbs["parent_wbs_id"], strict=True))
    places = {}
    for wbs_id in parents:
        chain, current = [], wbs_id
        while current in parents and current not in chain:
            chain.append(current)
            current = parents[current]
        places[wbs_id] = tuple(chain)
    return places


def _is_at_same_place(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> pd.Series:
    """Tell which activities, the same in both tables, are under the same WBS elements in both updates."""
    before, after = _wbs_places(old), _wbs_places(new)
    pairs = zip(previous["wbs_id"], current["wbs_id"], strict=True)
    is_same = [was == now and before.get(was) == after.get(now) for was, now in pairs]
    return pd.Series(is_same, index=current.index, dtype=bool)


def _wbs_code_changes(old: Snapshot, new: Snapshot) -> list:
    """One row per WBS element left in its place and given another code; its descendants' paths follow it."""
    if old.wbs.empty or new.wbs.empty:
        return []
    before, after = old.wbs.set_index("wbs_id"), new.wbs.set_index("wbs_id")
    places_before, places_after = _wbs_places(old), _wbs_places(new)
    changes = []
    for wbs_id, element in after[after["proj_node_flag"] != "Y"].iterrows():
        if places_before.get(wbs_id) != places_after[wbs_id]:
            continue
        earlier = before.loc[wbs_id]
        if earlier["wbs_short_name"] != element["wbs_short_name"]:
            paths = earlier["wbs_code"], element["wbs_code"]
            changes.append(_change("Tasks", "WBS code changed", "", "wbs_code", *paths))
    return changes


def _activity_changes(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list:
    # show calendar names rather than ids; the old update's name wins when both define an id
    calendar_names = {cid: cal.name for cid, cal in new.work_calendars.items()} | {
        cid: cal.name for cid, cal in old.work_calendars.items()
    }
    changes = []
    is_moved = _differs(previous["wbs_code"], current["wbs_code"]) & ~_is_at_same_place(old, new, previous, current)
    for code, before, after in _rows_where(is_moved, previous["wbs_code"], current["wbs_code"]):
        changes.append(_change("Tasks", "moved to another WBS", code, "wbs_code", before, after))
    for column, change in [
        ("task_name", "renamed"),
        ("type", "type changed"),
        ("clndr_id", "calendar changed"),
    ]:
        names = calendar_names if column == "clndr_id" else {}
        is_changed = _differs(previous[column], current[column])
        for code, before, after in _rows_where(is_changed, previous[column], current[column]):
            changes.append(_change("Tasks", change, code, column, names.get(before, before), names.get(after, after)))
    return changes


def _duration_changes(previous: pd.DataFrame, current: pd.DataFrame) -> list:
    """Durations compared in hours, as P6 stores them: a calendar change alone re-expresses the same
    hours in other days. The delta is in days of the new calendar, the old duration converted on it."""
    changes = []
    original_delta_d = current["original_d"] - previous["target_drtn_hr_cnt"] / current["hours_per_day"]
    is_changed = _differs(previous["target_drtn_hr_cnt"], current["target_drtn_hr_cnt"])
    for code, before, after, delta in _rows_where(
        is_changed, previous["original_d"], current["original_d"], original_delta_d
    ):
        changes.append(
            _change("Durations", "original duration changed", code, "original duration", before, after, delta, "wd")
        )
    remaining = previous["remaining_d"], current["remaining_d"]
    remaining_delta_d = current["remaining_d"] - previous["remain_drtn_hr_cnt"] / current["hours_per_day"]
    grew = (current["remain_drtn_hr_cnt"] > previous["remain_drtn_hr_cnt"] + 1e-9) & ~current["is_complete"]
    for code, before, after, delta in _rows_where(grew, *remaining, remaining_delta_d):
        changes.append(
            _change("Durations", "remaining duration increased", code, "remaining duration", before, after, delta, "wd")
        )
    # work under way loses remaining duration as it progresses; a cut with no progress to it is a plan change
    no_progress = ~current["is_started"] | is_without_physical_progress(previous, current)
    cut = (current["remain_drtn_hr_cnt"] < previous["remain_drtn_hr_cnt"] - 1e-9) & no_progress
    for code, before, after, delta in _rows_where(cut, *remaining, remaining_delta_d):
        changes.append(
            _change("Durations", "remaining duration cut", code, "remaining duration", before, after, delta, "wd")
        )
    return changes


def is_without_physical_progress(previous: pd.DataFrame, current: pd.DataFrame) -> pd.Series:
    """Tell which activities, not complete, report the same Physical % complete in both updates.

    Both tables hold the same activities in the same order. A % complete that is not of the Duration or Units
    type is read as Physical (``xer.model.percent_complete``). Level of effort and WBS summaries are left
    out: P6 computes their durations. AACE RP 29R-03 3.4.K.4: a remaining duration "changed without a
    change in percent complete" is a non-progress revision.
    """
    entered = ~current["complete_pct_type"].isin(["CP_Drtn", "CP_Units"])
    for computed in ("is_complete", "is_loe", "is_wbs_summary"):
        entered &= ~current[computed].astype(bool)
    before, after = (
        pd.to_numeric(rows["phys_complete_pct"], errors="coerce").fillna(0.0) for rows in (previous, current)
    )
    return entered & ((after - before).abs() < 1e-9)


def _progress_changes(previous: pd.DataFrame, current: pd.DataFrame) -> list:
    changes = []
    status_rank = {"Not started": 0, "In progress": 1, "Complete": 2}
    is_changed = _differs(previous["status"], current["status"])
    for code, before, after in _rows_where(is_changed, previous["status"], current["status"]):
        if status_rank.get(after, 0) < status_rank.get(before, 0):
            change = "status reverted"
        elif after == "Complete":
            change = "finished"
        else:
            change = "started"
        changes.append(_change("Progress", change, code, "status", before, after))
    for column, label in [("act_start_date", "actual start"), ("act_end_date", "actual finish")]:
        before, after = previous[column], current[column]
        moved = before.notna() & after.notna() & (before != after)
        removed = before.notna() & after.isna()
        for code, old_date, new_date in _rows_where(moved, before, after):
            changes.append(_change("Progress", f"{label} changed (retroactive)", code, label, old_date, new_date))
        for code, old_date in _rows_where(removed, before):
            changes.append(_change("Progress", f"{label} removed", code, label, old_date, None))
    pct_gain = (current["pct_complete"] - previous["pct_complete"]).round(2)
    has_gain = pct_gain.fillna(0) != 0
    for code, before, after, delta in _rows_where(
        has_gain, previous["pct_complete"], current["pct_complete"], pct_gain
    ):
        changes.append(_change("Progress", "% complete", code, "% complete", before, after, delta, "pts"))
    return changes


def total_float_change_wd(previous: pd.DataFrame, current: pd.DataFrame) -> pd.Series:
    """Return the total float gained (+) or lost (-) by each activity, in working days rounded to 0.01.

    ``previous`` and ``current`` hold the same activities in the same order. Float is compared in hours,
    as P6 stores it, and written in days of the activity's calendar in ``current``, as for durations: a
    calendar change alone re-expresses the same hours in other days and is no change. Blank where the
    activity has no total float on one side (complete, or not scheduled).
    """
    change_hr = current["total_float_hr_cnt"] - previous["total_float_hr_cnt"]
    has_both_floats = previous["total_float_d"].notna() & current["total_float_d"].notna()
    return (change_hr / current["hours_per_day"]).where(has_both_floats).round(2)


def _date_and_float_changes(new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list:
    """Open work only: actuals of finished work are covered by the progress changes."""
    changes = []
    is_open = ~current["is_complete"]
    for column, label in [("start", "start moved"), ("finish", "finish moved")]:
        # working days gained (+) or lost (-): a date that goes later reads negative
        move = 0.0 - new.working_days(current["clndr_id"], previous[column], current[column]).round(2)
        has_moved = is_open & (move.abs() > 0.005)
        for code, before, after, delta in _rows_where(has_moved, previous[column], current[column], move):
            changes.append(_change("Dates", label, code, column, before, after, delta, "wd"))
    float_change = total_float_change_wd(previous, current)
    is_changed = is_open & (float_change.abs() > 0.005)
    for code, before, after, delta in _rows_where(
        is_changed, previous["total_float_d"], current["total_float_d"], float_change
    ):
        changes.append(_change("Float", "total float changed", code, "total float", before, after, delta, "wd"))
    for code in previous.index[~previous["is_critical"] & current["is_critical"]]:
        changes.append(_change("Float", "became critical", code, "critical", "no", "yes"))
    for code in previous.index[previous["is_critical"] & ~current["is_critical"] & is_open]:
        changes.append(_change("Float", "no longer critical", code, "critical", "yes", "no"))
    return changes


def constraint_changes(old: Snapshot, new: Snapshot, task_codes: list[str]) -> pd.DataFrame:
    """The changelog's Constraints rows (primary and secondary: added, removed, changed) of the
    activities ``task_codes`` present in both updates; the same rows ``changelog`` lists for them."""
    common = [code for code in task_codes if code in old.by_code.index and code in new.by_code.index]
    previous, current = old.by_code.loc[common], new.by_code.loc[common]
    return _to_frame(_constraint_changes(previous, current), previous, current)


def _constraint_changes(previous: pd.DataFrame, current: pd.DataFrame) -> list:
    changes = []
    for type_column, date_column, label in [
        ("cstr_type", "cstr_date", "primary constraint"),
        ("cstr_type2", "cstr_date2", "secondary constraint"),
    ]:
        type_before = previous[type_column].replace("", np.nan)
        type_after = current[type_column].replace("", np.nan)
        date_changed = _differs(previous[date_column], current[date_column])
        differs = _differs(type_before, type_after) | (type_before.notna() & date_changed)
        for code in previous.index[differs]:
            had_before, has_after = pd.notna(type_before[code]), pd.notna(type_after[code])
            before = f"{type_before[code]} {_format_value(previous.loc[code, date_column])}" if had_before else ""
            after = f"{type_after[code]} {_format_value(current.loc[code, date_column])}" if has_after else ""
            if not had_before:
                change = "added"
            elif not has_after:
                change = "removed"
            else:
                change = "changed"
            changes.append(_change("Constraints", f"{label} {change}", code, label, before.strip(), after.strip()))
    return changes


def _budget_changes(previous: pd.DataFrame, current: pd.DataFrame) -> list:
    hours_change = (current["labor_budget_hr"] - previous["labor_budget_hr"]).round(2)
    has_changed = hours_change.fillna(0) != 0
    budgets = previous["labor_budget_hr"], current["labor_budget_hr"]
    return [
        _change("Resources", "budgeted labour hours changed", code, "budget labour h", before, after, delta, "h")
        for code, before, after, delta in _rows_where(has_changed, *budgets, hours_change)
    ]


def _resource_labels(assignments: pd.DataFrame) -> pd.Series:
    """Return the name each assignment is listed under: the resource's, or "role <name>"."""
    who = assignments["rsrc_short_name"].fillna(assignments["rsrc_name"]).fillna(assignments["rsrc_id"]).astype(str)
    role_name = "role " + assignments["rsrc_name"].fillna(assignments["role_id"]).astype(str)
    return who.where(assignments["rsrc_type"] != "role", role_name)


def _assignment_change(change, task_code, who, before, after, delta=None):
    unit = "units" if delta is not None else ""
    return _change("Resources", change, task_code, f"assignment {who}", before, after, delta, unit)


def _assignment_changes(old: Snapshot, new: Snapshot, previous_all: pd.DataFrame, current_all: pd.DataFrame) -> list:
    """Resource assignments added / removed, and budgeted units changed, per activity and resource."""

    def units(snapshot: Snapshot) -> dict[tuple[str, str], float]:
        assignments = snapshot.assignments
        if assignments.empty:
            return {}
        who = _resource_labels(assignments)
        return assignments["target_qty"].fillna(0.0).groupby([assignments["task_code"], who]).sum().to_dict()

    old_units, new_units = units(old), units(new)
    changes = []
    # added / deleted activities are in Scope already
    both = set(previous_all.index) & set(current_all.index)
    for code, who in sorted(set(new_units) - set(old_units)):
        if code in both:
            changes.append(_assignment_change("resource assigned", code, who, None, new_units[code, who]))
    for code, who in sorted(set(old_units) - set(new_units)):
        if code in both:
            changes.append(_assignment_change("resource removed", code, who, old_units[code, who], None))
    for key in sorted(set(old_units) & set(new_units)):
        delta = round(new_units[key] - old_units[key], 2)
        if delta:
            # key is a (task_code, resource) pair, the keys of ``units``: *key fills task_code and who
            changes.append(
                _assignment_change(  # type: ignore[call-arg]
                    "budgeted units changed", *key, old_units[key], new_units[key], delta
                )
            )
    return changes


# --- what the recalculation reads and no row above holds ------------------------------------------------


# (category, change, column, field, only while open): the dates of an activity the recalculation reads
DATE_INPUTS = [
    ("Durations", "expected finish changed", "expect_end_date", "expected finish", True),
    ("Progress", "suspend date changed", "suspend_date", "suspend date", False),
    ("Progress", "resume date changed", "resume_date", "resume date", False),
    ("Progress", "external early start changed", "external_early_start_date", "external early start", True),
    ("Progress", "external late finish changed", "external_late_end_date", "external late finish", True),
]


def _date_input_changes(previous: pd.DataFrame, current: pd.DataFrame) -> list:
    changes = []
    is_open = ~current["is_complete"].astype(bool)
    for category, change, column, field, only_while_open in DATE_INPUTS:
        is_changed = _differs(previous[column], current[column])
        if only_while_open:
            is_changed &= is_open
        for code, before, after in _rows_where(is_changed, previous[column], current[column]):
            changes.append(_change(category, change, code, field, before, after))
    return changes


def _assignment_inputs(snapshot: Snapshot, codes: pd.Index) -> dict[tuple[str, str], dict]:
    """Return what the recalculation reads of the assignments of ``codes``, per (Task ID, resource).

    A resource assigned twice to a task gives its values sorted.
    """
    assignments = snapshot.assignments
    if assignments.empty:
        return {}
    assignments = assignments[assignments["task_code"].isin(codes)]
    calendar_names = {key: calendar.name for key, calendar in snapshot.work_calendars.items()}
    values = pd.DataFrame(
        {
            "task_code": assignments["task_code"],
            "who": _resource_labels(assignments),
            "rate": assignments["remain_qty_per_hr"].astype(float).fillna(0.0),
            "lag_hr": assignments["relag_drtn_hr_cnt"].astype(float).fillna(0.0),
            "drives": assignments["driving"].map({True: "yes", False: "no"}),
            "calendar": assignments["rsrc_clndr_id"].map(calendar_names).fillna(""),
            "remaining": assignments["remain_qty"].astype(float).fillna(0.0),
            "budget": assignments["target_qty"].astype(float).fillna(0.0),
        }
    )
    return values.groupby(["task_code", "who"]).agg(list).to_dict("index")


def _listed(values: list) -> str:
    return ", ".join(_format_value(value) for value in sorted(values))


def _assignment_input_changes(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list:
    """Rows for the units per hour, lag, "drives dates" flag, resource calendar and remaining units of the
    assignments held by a task of both updates, not complete in the later one.
    """
    codes = current.index[~current["is_complete"].astype(bool)]
    before, after = _assignment_inputs(old, codes), _assignment_inputs(new, codes)
    is_started = _by_task_code(current, "is_started")
    task_type = _by_task_code(current, "task_type")
    changes = []
    for code, who in sorted(set(before) & set(after)):
        was, now = before[code, who], after[code, who]
        changes += _value_changes(code, who, was, now, task_type[code])
        changes += _remaining_units_changes(code, who, was, now, is_started[code])
    return changes


def _value_changes(code: str, who: str, was: dict, now: dict, task_type: str) -> list:
    """Rows for the values of one assignment that differ; its calendar is read on Resource Dependent work only."""
    compared = [
        ("remaining units per hour changed", "rate"),
        ("assignment lag changed", "lag_hr"),
        ("assignment drives dates changed", "drives"),
    ]
    if task_type == "TT_Rsrc":
        compared.append(("resource calendar changed", "calendar"))
    return [
        _assignment_change(change, code, who, _listed(was[name]), _listed(now[name]))
        for change, name in compared
        if sorted(was[name]) != sorted(now[name])
    ]


def _remaining_units_changes(code: str, who: str, was: dict, now: dict, is_started: bool) -> list:
    """The row of the remaining units, none when they fell on started work (that is progress) or changed as
    much as the budgeted units, which have their row."""
    delta = round(sum(now["remaining"]) - sum(was["remaining"]), 2)
    is_progress = is_started and delta < 0
    if not delta or is_progress or delta == round(sum(now["budget"]) - sum(was["budget"]), 2):
        return []
    sums = sum(was["remaining"]), sum(now["remaining"])
    return [_assignment_change("remaining units changed", code, who, *sums, delta)]


def _is_planned_start_read(snapshot: Snapshot) -> bool:
    """Tell whether the planned start bounds the remaining work: it is after the status date."""
    if snapshot.planned_start is None:
        return False
    return snapshot.data_date is None or snapshot.planned_start > snapshot.data_date


def _project_input_changes(old: Snapshot, new: Snapshot) -> list:
    changes = []
    if old.project_clndr_id != new.project_clndr_id:
        names = old.calendar().name, new.calendar().name
        changes.append(_change("Calendars", "project calendar changed", "", "project calendar", *names))
    is_read = _is_planned_start_read(old) or _is_planned_start_read(new)
    if is_read and old.planned_start != new.planned_start:
        dates = old.planned_start, new.planned_start
        changes.append(_change("Options", "project planned start changed", "", "planned start", *dates))
    return changes


Link = tuple[str, float, float]  # relationship type, lag in hours, lag in days
PairedLinks = dict[tuple[str, str], set[Link]]  # (predecessor, successor) -> its links


def _relationship_changes(old: Snapshot, new: Snapshot) -> list:
    old_links, new_links = links_by_pair(old.relationships), links_by_pair(new.relationships)
    changes = []
    for pair in sorted(set(new_links) - set(old_links)):
        changes.append(_relationship_change("added", pair, "", _links_label(new_links[pair])))
    for pair in sorted(set(old_links) - set(new_links)):
        changes.append(_relationship_change("deleted", pair, _links_label(old_links[pair]), ""))
    for pair in sorted(set(old_links) & set(new_links)):
        change = _what_changed(old_links[pair], new_links[pair])
        if change:
            before, after = _links_label(old_links[pair]), _links_label(new_links[pair])
            changes.append(_relationship_change(change, pair, before, after))
    return changes


class PairLinks(NamedTuple):
    """The links of a (predecessor, successor) pair in two updates, as the changelog writes them.

    ``before`` and ``after``: "FS, SS+2d", "" when the update has none. ``change``: the changelog's word
    (added, deleted, type changed, lag changed), or "".
    """

    pred_code: str
    succ_code: str
    before: str
    after: str
    change: str


def links_compared(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return one row (``PairLinks``) per pair of activities linked in either update."""
    pairs = pairs_compared(links_by_pair(old.relationships), links_by_pair(new.relationships))
    return pd.DataFrame(pairs, columns=list(PairLinks._fields))


def pairs_compared(old_links: PairedLinks, new_links: PairedLinks) -> list[PairLinks]:
    """Return every pair linked before or after, in order, with what changed in its links."""
    rows = []
    for pair in sorted(old_links.keys() | new_links.keys()):
        before, after = old_links.get(pair, set()), new_links.get(pair, set())
        if before and after:
            change = _what_changed(before, after)
        else:
            change = "added" if after else "deleted"
        rows.append(PairLinks(*pair, _links_label(before), _links_label(after), change))
    return rows


def links_by_pair(relationships: pd.DataFrame) -> PairedLinks:
    """The links of each (predecessor, successor) pair: two activities may be tied more than once.

    A link is identified by its lag in hours (what P6 stores); the days are kept for display only,
    since they depend on the predecessor's calendar."""
    pairs: PairedLinks = {}
    # by column, not itertuples: Trace Logic calls this per task and per update, on a few rows each time
    columns = [relationships[column] for column in ("pred_code", "succ_code", "type", "lag_hr", "lag_d")]
    for predecessor, successor, link_type, lag_hr, lag_d in zip(*columns, strict=True):
        link = (link_type, round(float(lag_hr or 0), 2), round(float(lag_d or 0), 2))
        pairs.setdefault((predecessor, successor), set()).add(link)
    return pairs


def _links_label(links: set[Link]) -> str:
    """The links of a pair as the log writes them: "FS, SS+2d"."""
    return ", ".join(f"{link_type}{lag_d:+g}d" if lag_hr else link_type for link_type, lag_hr, lag_d in sorted(links))


def _what_changed(old_links: set[Link], new_links: set[Link]) -> str:
    """What moved between two updates of a pair's links: "type changed", "lag changed", or "" for neither."""
    if {link[:2] for link in old_links} == {link[:2] for link in new_links}:
        return ""
    same_types = {link[0] for link in old_links} == {link[0] for link in new_links}
    return "lag changed" if same_types else "type changed"


def _relationship_change(change: str, pair: tuple[str, str], before: str, after: str):
    predecessor, successor = pair
    return _change("Relationships", change, successor, f"{predecessor} → {successor}", before, after)


def _calendar_definition(calendar) -> tuple:
    """What makes a calendar's working time: hours per day, the week, the dated exceptions.
    ``WorkCalendar`` compares without its exceptions (they are a cache-friendly dict); a holiday
    added or removed moves dates all the same, so they are compared here."""
    return (calendar.hours_per_day, calendar.week, tuple(sorted(calendar.exceptions.items())))


def _calendar_definition_changes(old: Snapshot, new: Snapshot) -> list:
    """One row per calendar of both updates whose working time differs: a calendar edited in P6
    moves every date on it without any activity row changing."""
    changes = []
    for clndr_id in sorted(set(old.work_calendars) & set(new.work_calendars)):
        before, after = old.work_calendars[clndr_id], new.work_calendars[clndr_id]
        if _calendar_definition(before) != _calendar_definition(after):
            changes.append(_change("Calendars", "working time changed", "", after.name, before.name, after.name))
    return changes


def _option_value(options: dict, keys: tuple[str, ...]):
    """Value at ``keys`` in ``Snapshot.options`` (``options["sched"][...]`` for the SCHEDOPTIONS row); None when absent
    or blank, so a blank and an absent option read equal."""
    value: object = options
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return None if value in ("", None) else value


def _option_changes(old: Snapshot, new: Snapshot) -> list:
    """One row per scheduling option of ``SCHEDULE_OPTIONS`` that differs: the same file scheduled
    under another option gives other dates, so a half-step reading must know of it. The option and
    its values carry their P6 names (``xer.model.ScheduleOption``)."""
    changes = []
    for option in SCHEDULE_OPTIONS:
        before, after = _option_value(old.options, option.keys), _option_value(new.options, option.keys)
        if before != after:
            named = option.value_name(before), option.value_name(after)
            changes.append(_change("Options", "scheduling option changed", "", option.name, *named))
    return changes


def summary(log: pd.DataFrame) -> pd.DataFrame:
    """Count of changes per category and kind (project rows excluded)."""
    without_project = log[log["category"] != "Project"]
    return without_project.groupby(["category", "change"], observed=True).size().rename("count").reset_index()


def category_totals(counts: pd.DataFrame) -> pd.DataFrame:
    """Per category: total number of changes and the sorted kinds of change seen (from :func:`summary`)."""
    totals = counts.groupby("category", observed=True)["count"].sum().rename("total").reset_index()
    kinds = counts.groupby("category", observed=True)["change"].apply(joined_sorted).rename("kinds")
    return totals.merge(kinds.reset_index(), on="category")


# the kinds _progress_changes writes for an actual date edited or removed after being reported
RETROACTIVE_ACTUALS = (
    "actual start changed (retroactive)",
    "actual finish changed (retroactive)",
    "actual start removed",
    "actual finish removed",
)


def count_changes(counts: pd.DataFrame, category: str, *changes: str) -> int:
    """Number of changes in a category, optionally only of the given kinds (from :func:`summary`)."""
    in_category = counts["category"] == category
    wanted = counts["change"].isin(changes) if changes else True
    return int(counts[in_category & wanted]["count"].sum())


CALCULATED = ("Project", "Dates", "Float")  # categories that follow from the others: nobody typed them


def plan_changes(store: SnapshotStore) -> pd.DataFrame:
    """Return every change someone made to the plan, week by week: what a monthly report must explain.

    The changelog of each consecutive pair, ``data_date`` being the later one's, less what the calculation
    moved (``CALCULATED``) and less progress, save an actual date already reported then changed or removed.
    """
    logs = []
    for index in range(1, len(store)):
        log = changelog(store[index - 1], store[index])
        is_made = ~log["category"].isin(CALCULATED)
        is_record = log["change"].isin(RETROACTIVE_ACTUALS)
        kept = log[is_made & ((log["category"] != "Progress") | is_record)]
        logs.append(kept.assign(data_date=store[index].data_date))
    columns = ["data_date", "category", "task_code", "task_name", "change", "field", "before", "after", "delta"]
    return pd.concat(logs, ignore_index=True)[columns]


def headline_counts(counts: pd.DataFrame) -> dict[str, int]:
    """The counts the Changelog page shows above its tables (from :func:`summary`): tasks added
    and deleted, relationship changes, duration changes, actual dates edited or removed after
    being reported, tasks that became critical."""
    return {
        "added": count_changes(counts, "Scope", "added"),
        "deleted": count_changes(counts, "Scope", "deleted"),
        "logic": count_changes(counts, "Relationships"),
        "durations": count_changes(counts, "Durations"),
        "retroactive_actuals": count_changes(counts, "Progress", *RETROACTIVE_ACTUALS),
        "became_critical": count_changes(counts, "Float", "became critical"),
    }


def forecast_finish(log: pd.DataFrame) -> tuple[pd.Timestamp | None, float | None]:
    """The forecast finish of the newer update and its shift since the older one, read in the
    project row every log has (:func:`_project_changes`). The finish is None when the newer
    update has none. The shift is in working days of the project calendar, days lost negative;
    None when the older update has no finish."""
    row = log[(log["category"] == "Project") & (log["change"] == "forecast finish")].iloc[0]
    finish = pd.Timestamp(row["after"]) if row["after"] else None
    shift_wd = None if pd.isna(row["delta"]) else float(row["delta"])
    return finish, shift_wd


def weekly_change_counts(store: SnapshotStore) -> pd.DataFrame:
    """:func:`summary` of every consecutive pair of updates, tagged as ``week`` with the newer update's label
    (``update_labels``)."""
    frames = []
    labels = update_labels([snapshot.data_date for snapshot in store])
    for index in range(1, len(store)):
        counts = summary(changelog(store[index - 1], store[index]))
        counts["week"] = labels[index]
        frames.append(counts)
    return pd.concat(frames, ignore_index=True)


def weekly_change_matrix(weekly: pd.DataFrame) -> pd.DataFrame:
    """Counts per (category, change) as rows and one column per week, from :func:`weekly_change_counts`."""
    return (
        weekly.pivot_table(index=["category", "change"], columns="week", values="count", aggfunc="sum", observed=True)
        .fillna(0)
        .astype(int)
        .reset_index()
    )
