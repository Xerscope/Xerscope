"""Changes of the labour budget and of the resource assignments, on the activities both updates hold.

An assignment is listed under its resource, or "role <name>". A resource assigned twice to one activity counts once.

Example. A crane is assigned to an activity for 80 units. In the next update it has 100: "budgeted units changed",
+20 units. Its remaining units also grew by 20: that is the same edit, so it has no second row. Had the remaining
units fallen on a started activity, that would be progress and they would have no row.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot
from .rows import Amount, Change, amount_rows, format_value, values_by_task_code

LABOUR_BUDGET = Amount("labor_budget_hr", "Resources", "budgeted labour hours changed", "budget labour h", "h")


def budget_rows(previous: pd.DataFrame, current: pd.DataFrame) -> list[Change]:
    """Return the activities whose budgeted labour hours differ."""
    return amount_rows(LABOUR_BUDGET, previous, current)


def assignment_rows(old: Snapshot, new: Snapshot, current: pd.DataFrame) -> list[Change]:
    """Return the resources assigned and removed, and the budgeted units changed, per activity and resource.

    ``current``: the activities of both updates; those added or deleted are in Scope already.
    """
    old_units, new_units = _budgeted_units(old), _budgeted_units(new)
    codes = set(current.index)
    return [
        *_assigned_rows(old_units, new_units, codes),
        *_removed_rows(old_units, new_units, codes),
        *_budgeted_units_rows(old_units, new_units),
    ]


def _budgeted_units(snapshot: Snapshot) -> dict[tuple[str, str], float]:
    """Return the budgeted units (TASKRSRC ``target_qty``) summed per (Activity ID, resource)."""
    assignments = snapshot.assignments
    if assignments.empty:
        return {}
    keys = [assignments["task_code"], _resource_labels(assignments)]
    return assignments["target_qty"].fillna(0.0).groupby(keys).sum().to_dict()


def _resource_labels(assignments: pd.DataFrame) -> pd.Series:
    """Return the name each assignment is listed under: the resource's, or "role <name>"."""
    resource = assignments["rsrc_short_name"].fillna(assignments["rsrc_name"])
    resource = resource.fillna(assignments["rsrc_id"]).astype(str)
    role = "role " + assignments["rsrc_name"].fillna(assignments["role_id"]).astype(str)
    return resource.where(assignments["rsrc_type"] != "role", role)


def _assigned_rows(old_units: dict, new_units: dict, codes: set[str]) -> list[Change]:
    """Return the resources the later update adds to an activity."""
    return [
        _assignment_change("resource assigned", code, resource, None, new_units[code, resource])
        for code, resource in sorted(set(new_units) - set(old_units))
        if code in codes
    ]


def _removed_rows(old_units: dict, new_units: dict, codes: set[str]) -> list[Change]:
    """Return the resources the later update takes off an activity."""
    return [
        _assignment_change("resource removed", code, resource, old_units[code, resource], None)
        for code, resource in sorted(set(old_units) - set(new_units))
        if code in codes
    ]


def _budgeted_units_rows(old_units: dict, new_units: dict) -> list[Change]:
    """Return the assignments of both updates whose budgeted units differ."""
    changes = []
    for code, resource in sorted(set(old_units) & set(new_units)):
        before, after = old_units[code, resource], new_units[code, resource]
        delta = round(after - before, 2)
        if delta:
            changes.append(_assignment_change("budgeted units changed", code, resource, before, after, delta))
    return changes


def _assignment_change(
    change: str, task_code: str, resource: str, before: object, after: object, delta: float | None = None
) -> Change:
    """Return a Resources row of one assignment; its ``delta``, when given, is in units."""
    unit = "units" if delta is not None else ""
    return Change("Resources", change, task_code, f"assignment {resource}", before, after, delta, unit)


@dataclass(frozen=True)
class AssignmentValues:
    """What the recalculation reads of one resource on one activity: one value per assignment of the pair."""

    units_per_hour: list[float]
    lag_hr: list[float]
    drives_dates: list[str]  # "yes" or "no"
    calendar: list[str]  # the resource calendar's name
    remaining_units: list[float]
    budgeted_units: list[float]


@dataclass(frozen=True)
class AssignmentPair:
    """One resource on one activity, in the earlier and in the later update."""

    task_code: str
    resource: str
    was: AssignmentValues
    now: AssignmentValues


def assignment_input_rows(old: Snapshot, new: Snapshot, current: pd.DataFrame) -> list[Change]:
    """Return the changes of the assignments that the recalculation reads and the rows above do not hold.

    Units per hour, lag, "drives dates" flag, resource calendar and remaining units, for the resources held by
    an activity of both updates, not complete in the later one.
    """
    codes = current.index[~current["is_complete"].astype(bool)]
    before, after = _assignment_values(old, codes), _assignment_values(new, codes)
    is_started = values_by_task_code(current, "is_started")
    task_type = values_by_task_code(current, "task_type")
    changes = []
    for code, resource in sorted(set(before) & set(after)):
        pair = AssignmentPair(code, resource, before[code, resource], after[code, resource])
        changes += _value_rows(pair, task_type[code])
        changes += _remaining_units_rows(pair, is_started[code])
    return changes


def _assignment_values(snapshot: Snapshot, codes: pd.Index) -> dict[tuple[str, str], AssignmentValues]:
    """Return the values of the assignments of the activities ``codes``, per (Activity ID, resource)."""
    assignments = snapshot.assignments
    if assignments.empty:
        return {}
    assignments = assignments[assignments["task_code"].isin(codes)]
    calendar_names = {key: calendar.name for key, calendar in snapshot.work_calendars.items()}
    values = pd.DataFrame(
        {
            "task_code": assignments["task_code"],
            "resource": _resource_labels(assignments),
            "units_per_hour": assignments["remain_qty_per_hr"].astype(float).fillna(0.0),
            "lag_hr": assignments["relag_drtn_hr_cnt"].astype(float).fillna(0.0),
            "drives_dates": assignments["driving"].map({True: "yes", False: "no"}),
            "calendar": assignments["rsrc_clndr_id"].map(calendar_names).fillna(""),
            "remaining_units": assignments["remain_qty"].astype(float).fillna(0.0),
            "budgeted_units": assignments["target_qty"].astype(float).fillna(0.0),
        }
    )
    records = values.groupby(["task_code", "resource"]).agg(list).to_dict("index")
    return {key: AssignmentValues(**record) for key, record in records.items()}


def _value_rows(pair: AssignmentPair, task_type: str) -> list[Change]:
    """Return the values of one assignment that differ.

    Its calendar is compared on Resource Dependent work only: no other activity is scheduled on it.
    """
    was, now = pair.was, pair.now
    compared = [
        ("remaining units per hour changed", was.units_per_hour, now.units_per_hour),
        ("assignment lag changed", was.lag_hr, now.lag_hr),
        ("assignment drives dates changed", was.drives_dates, now.drives_dates),
    ]
    if task_type == "TT_Rsrc":
        compared.append(("resource calendar changed", was.calendar, now.calendar))
    return [
        _assignment_change(change, pair.task_code, pair.resource, _listed(before), _listed(after))
        for change, before, after in compared
        if sorted(before) != sorted(after)
    ]


def _listed(values: list) -> str:
    """Return the values of a resource's assignments on one activity, sorted: "4, 8"."""
    return ", ".join(format_value(value) for value in sorted(values))


def _remaining_units_rows(pair: AssignmentPair, is_started: bool) -> list[Change]:
    """Return the row of the remaining units, if they changed otherwise than by progress or with the budget.

    A fall on started work is progress; a change equal to that of the budgeted units has their row.
    """
    before, after = sum(pair.was.remaining_units), sum(pair.now.remaining_units)
    delta = round(after - before, 2)
    is_progress = is_started and delta < 0
    budget_delta = round(sum(pair.now.budgeted_units) - sum(pair.was.budgeted_units), 2)
    if not delta or is_progress or delta == budget_delta:
        return []
    return [_assignment_change("remaining units changed", pair.task_code, pair.resource, before, after, delta)]
