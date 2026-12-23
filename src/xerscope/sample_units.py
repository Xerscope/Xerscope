"""The demo project repeated by process unit, to simulate a large project (``sample.generate``).

The first unit is the demo itself, with its planted findings; only its weekly pace draws other numbers. Each
further unit is a copy of its tasks and of its logic, with durations and pace of its own, under its own WBS
branch (area, unit, discipline). The crews go from one unit to the next, so that the units follow each other.
"""

from __future__ import annotations

import random
from dataclasses import replace

UNITS_PER_AREA = 10
ONCE = {"M1000", "M9999", "L0001"}  # one for the whole project: its start, its completion, its management
ALWAYS = (0, 99)  # the first and the last snapshot of a link that never changes
CREW_MOVES = [("E1010", 1), ("C3020", 2), ("X4020", 2)]  # a unit starts these so many days after the one before


def _code(code: str, unit: int) -> str:
    return code if code in ONCE or unit == 1 else f"U{unit:03d}-{code}"


def unit_activities(first_unit: list, wbs_ids: dict[str, str], units: int, rng: random.Random) -> list:
    """Return the activities of units 2 to ``units``."""
    return [
        replace(
            activity,
            code=_code(activity.code, unit),
            name=f"{activity.name} – unit {unit}",
            wbs_id=f"{wbs_ids[activity.wbs]}{unit:03d}",
            duration=round(activity.duration * rng.uniform(0.7, 1.4)),
            productivity=rng.uniform(0.7, 1.05),
        )
        for unit in range(2, units + 1)
        for activity in first_unit
        if activity.code not in ONCE
    ]


def unit_links(first_unit: list[tuple], units: int) -> list[tuple]:
    """Return the links of units 2 to ``units``, and those of the crews that move from unit to unit."""
    links: list[tuple] = []
    for unit in range(2, units + 1):
        links += [
            (_code(predecessor, unit), _code(successor, unit), *kind)
            for predecessor, successor, *kind in first_unit
            if not {predecessor, successor} <= ONCE
        ]
        links += [(_code(code, unit - 1), _code(code, unit), "SS", days, ALWAYS) for code, days in CREW_MOVES]
    return links


def unit_wbs(first_unit: list[tuple], units: int) -> list[tuple]:
    """Return the WBS of units 2 to ``units``: areas of ten units, each unit with the disciplines of the project."""
    root = first_unit[0][0]
    rows = []
    for unit in range(2, units + 1):
        area = (unit - 1) // UNITS_PER_AREA + 1
        area_id, unit_id = f"{root}A{area:02d}", f"{root}U{unit:03d}"
        if unit == 2 or unit % UNITS_PER_AREA == 1:  # the first of its area
            rows.append((area_id, f"A{area:02d}", f"Area {area}", root, "N"))
        rows.append((unit_id, f"U{unit:03d}", f"Process unit {unit}", area_id, "N"))
        rows += [(f"{wbs_id}{unit:03d}", short, name, unit_id, "N") for wbs_id, short, name, *_ in first_unit[1:-1]]
    return rows
