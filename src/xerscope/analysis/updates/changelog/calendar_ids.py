"""The calendars of the later update written under the numbers the earlier one gives them.

``clndr_id`` is P6's internal key: it holds within one database, so an export of another database, or of a plan
imported again, carries the same calendars under other numbers. Updates are joined on what the planner reads
(docs/adr/0003), here the calendar's name.

Example. W-1 holds "Site" as 8 and "Office" as 9. W, imported again, holds "Office" as 8 and "Site" as 9. Read by
number, every activity would have changed calendar; W rewritten with "Site" as 8 and "Office" as 9 shows no change.

docs/formulas.md, "5. Changelog", gives the matching rule and its limits.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import count

from ....xer import Snapshot


def with_earlier_calendar_ids(old: Snapshot, new: Snapshot) -> Snapshot:
    """Return ``new`` with its calendars numbered as in ``old``; ``new`` itself when they already are."""
    numbers = _new_numbers(old, new)
    if not numbers:
        return new
    return _with_calendar_ids(new, numbers)


def _new_numbers(old: Snapshot, new: Snapshot) -> dict[str, str]:
    """Return the number each calendar id of ``new`` must take, where it is not its own."""
    matched = _matched_numbers(old, new)
    numbers = matched | _left_over_numbers(old, new, matched)
    return {key: number for key, number in numbers.items() if key != number}


def _matched_numbers(old: Snapshot, new: Snapshot) -> dict[str, str]:
    """Return the id in ``old`` of each calendar id of ``new`` that names a calendar of ``old``.

    Matched by name, when one calendar of each file holds it; else by id, among the calendars the names did
    not match.
    """
    old_ids, new_ids = _ids_by_name(old), _ids_by_name(new)
    numbers = {new_ids[name]: old_ids[name] for name in old_ids.keys() & new_ids.keys()}
    matched = set(numbers.values())
    for key in new.work_calendars.keys() - numbers.keys():
        if key in old.work_calendars and key not in matched:
            numbers[key] = key
    return numbers


def _ids_by_name(snapshot: Snapshot) -> dict[str, str]:
    """Return the id of each calendar whose name is not blank and is held by no other calendar of the file."""
    calendars = snapshot.work_calendars
    held = Counter(calendar.name for calendar in calendars.values())
    return {calendar.name: key for key, calendar in calendars.items() if calendar.name and held[calendar.name] == 1}


def _left_over_numbers(old: Snapshot, new: Snapshot, matched: dict[str, str]) -> dict[str, str]:
    """Return the number of each calendar id of ``new`` that ``matched`` leaves out.

    Such a calendar is new: it keeps its id unless ``old`` or a match uses it, then takes the first free number.
    """
    taken = set(matched.values()) | set(old.work_calendars)
    left_over = sorted((set(new.work_calendars) | _referenced_ids(new)) - matched.keys())
    free = (str(number) for number in count(1) if str(number) not in taken | set(left_over))
    return {key: next(free) if key in taken else key for key in left_over}


def _referenced_ids(snapshot: Snapshot) -> set[str]:
    """Return the calendar ids the activities, the resources' assignments and the project name."""
    ids = set(snapshot.tasks["clndr_id"].astype(str)) | {snapshot.project_clndr_id}
    if "rsrc_clndr_id" in snapshot.assignments:
        ids |= set(snapshot.assignments["rsrc_clndr_id"].astype(str))
    return ids - {""}


def _with_calendar_ids(snapshot: Snapshot, numbers: dict[str, str]) -> Snapshot:
    """Return a copy of ``snapshot`` with every calendar id replaced, wherever the file writes it."""
    tasks = snapshot.tasks.assign(clndr_id=snapshot.tasks["clndr_id"].replace(numbers))
    assignments = snapshot.assignments
    if "rsrc_clndr_id" in assignments:
        assignments = assignments.assign(rsrc_clndr_id=assignments["rsrc_clndr_id"].replace(numbers))
    calendars = snapshot.calendars
    if "clndr_id" in calendars:
        calendars = calendars.assign(clndr_id=calendars["clndr_id"].astype(str).replace(numbers))
    work_calendars = {
        numbers.get(key, key): replace(calendar, clndr_id=numbers.get(key, key))
        for key, calendar in snapshot.work_calendars.items()
    }
    return replace(
        snapshot,
        tasks=tasks,
        assignments=assignments,
        calendars=calendars,
        work_calendars=work_calendars,
        project_clndr_id=numbers.get(snapshot.project_clndr_id, snapshot.project_clndr_id),
    )
