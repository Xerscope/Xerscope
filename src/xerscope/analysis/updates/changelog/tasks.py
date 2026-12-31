"""Activities added and deleted (Scope), and how those of both updates are described (Tasks).

Described means name, type, calendar and place in the WBS.

Example. WBS element "L01" is given the code "L1" and keeps its place: its 40 activities have not moved, and the
log holds one row, "WBS code changed". An activity dragged from "L1" to "L2" is one row, "moved to another WBS".
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from .rows import Change, differs, values_where


def scope_rows(earlier: pd.DataFrame, later: pd.DataFrame) -> list[Change]:
    """Return one row per activity of one update only, by Activity ID: added, then deleted."""
    changes = []
    for code in sorted(set(later.index) - set(earlier.index)):
        changes.append(Change("Scope", "added", code, "activity", None, later.loc[code, "task_name"]))
    for code in sorted(set(earlier.index) - set(later.index)):
        changes.append(Change("Scope", "deleted", code, "activity", earlier.loc[code, "task_name"], None))
    return changes


def description_rows(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities moved to another WBS, renamed, or of another type or calendar."""
    return [
        *_move_rows(old, new, previous, current),
        *_changed_rows("task_name", "renamed", previous, current),
        *_changed_rows("type", "type changed", previous, current),
        *_calendar_rows(old, new, previous, current),
    ]


def _move_rows(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities whose WBS path differs because they were moved, not because a code changed."""
    has_other_path = differs(previous["wbs_code"], current["wbs_code"])
    is_moved = has_other_path & ~_is_at_same_place(old, new, previous, current)
    return [
        Change("Tasks", "moved to another WBS", code, "wbs_code", before, after)
        for code, before, after in values_where(is_moved, previous["wbs_code"], current["wbs_code"])
    ]


def _changed_rows(column: str, change: str, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return one Tasks row per activity whose ``column`` differs."""
    is_changed = differs(previous[column], current[column])
    return [
        Change("Tasks", change, code, column, before, after)
        for code, before, after in values_where(is_changed, previous[column], current[column])
    ]


def _calendar_rows(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities given another calendar, the calendars shown by name rather than id."""
    old_names = {clndr_id: calendar.name for clndr_id, calendar in old.work_calendars.items()}
    new_names = {clndr_id: calendar.name for clndr_id, calendar in new.work_calendars.items()}
    names = new_names | old_names  # the old update's name wins when both define an id
    is_changed = differs(previous["clndr_id"], current["clndr_id"])
    return [
        Change("Tasks", "calendar changed", code, "clndr_id", names.get(before, before), names.get(after, after))
        for code, before, after in values_where(is_changed, previous["clndr_id"], current["clndr_id"])
    ]


def _is_at_same_place(old: Snapshot, new: Snapshot, previous: pd.DataFrame, current: pd.DataFrame) -> pd.Series:
    """Tell which activities, the same in both tables, are under the same WBS elements in both updates."""
    before, after = _wbs_places(old), _wbs_places(new)
    pairs = zip(previous["wbs_id"], current["wbs_id"], strict=True)
    is_same = [was == now and before.get(was) == after.get(now) for was, now in pairs]
    return pd.Series(is_same, index=current.index, dtype=bool)


def _wbs_places(snapshot: Snapshot) -> dict[str, tuple[str, ...]]:
    """Return, per ``wbs_id``, the ids from the element up to the top of the tree.

    This is where the element sits, whatever its codes are.
    """
    if snapshot.wbs.empty:  # a file without PROJWBS
        return {}
    parents = dict(zip(snapshot.wbs["wbs_id"], snapshot.wbs["parent_wbs_id"], strict=True))
    return {wbs_id: _chain_to_top(wbs_id, parents) for wbs_id in parents}


def _chain_to_top(wbs_id: str, parents: dict) -> tuple[str, ...]:
    """Return ``wbs_id`` and its parents, stopping at the root or where the file's parents loop."""
    chain, current = [], wbs_id
    while current in parents and current not in chain:
        chain.append(current)
        current = parents[current]
    return tuple(chain)


def wbs_code_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return one row per WBS element left in its place and given another code.

    The row is of no activity, and the paths of the element's descendants follow it. The project node is left out.
    """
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
            changes.append(Change("Tasks", "WBS code changed", "", "wbs_code", *paths))
    return changes
