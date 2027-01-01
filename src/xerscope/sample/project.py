"""The demo project: its WBS, activities and links, and the network they make in one week."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date
from typing import NamedTuple

HOURS_PER_DAY = 8
PROJECT_ID = "4501"
PROJECT_CODE = "PRJ-ALPHA"
CREATED = "2026-08-24 09:00"  # create / add date of everything in the demo
RSRC_CREW = "5001"
RSRC_VENDOR = "5002"
PROJECT_NAME = "Usine de traitement – Phase 1"  # en dash + accent: exercises cp1252
CALENDAR_ID = "601"
START = date(2026, 8, 31)

WBS = [  # wbs_id, short name, name, parent, proj_node_flag
    ("7000", PROJECT_CODE, PROJECT_NAME, "", "Y"),
    ("7001", "ENG", "Ingénierie", "7000", "N"),
    ("7002", "PRC", "Procurement", "7000", "N"),
    ("7003", "CIV", "Civil works", "7000", "N"),
    ("7004", "MEC", "Mechanical & electrical", "7000", "N"),
    ("7005", "COM", "Commissioning", "7000", "N"),
    ("7006", "PM", "Project management", "7000", "N"),
]
WBS_ID = {short: wid for wid, short, *_ in WBS}
CREW = {"ENG": 2, "PRC": 1, "CIV": 4, "MEC": 3, "COM": 2, "PM": 1}


class Days(NamedTuple):
    """Start and finish of an activity in days from START; the finish day is the one after the last worked."""

    start: int
    finish: int


@dataclass
class Activity:
    """One activity of the demo: what is planned of it, then what the weeks simulated make of it."""

    code: str
    name: str
    wbs: str
    duration: int
    kind: str = "TT_Task"
    constraint: str = ""
    constraint_offset: int = 0  # constraint date = first-schedule date + offset
    productivity: float = 1.0
    has_resource: bool = True
    since: int = 0  # first snapshot index the activity exists in
    wbs_id: str = ""  # of its discipline in the first unit (WBS_ID) when empty
    # runtime
    remaining: float = 0.0
    act_start: int | None = None
    act_finish: int | None = None  # exclusive day index
    target: Days | None = None
    constraint_day: int | None = None


def demo_activities() -> list[Activity]:
    """Return the activities of the project (of its first unit), none started."""
    return [
        Activity("M1000", "Notice to proceed", "PM", 0, "TT_Mile"),
        Activity("E1010", "Basic design", "ENG", 15),
        Activity("E1020", "Detailed design – civil", "ENG", 20),
        Activity("E1030", "Detailed design – mechanical", "ENG", 25, productivity=0.7),
        Activity("E1040", "Detailed design – electrical", "ENG", 20),
        Activity("E1050", "IFC drawings issued", "ENG", 5, has_resource=False),
        Activity("P2010", "Long-lead equipment RFQ", "PRC", 10),
        Activity("P2020", "Bid evaluation & award", "PRC", 10),
        Activity("P2030", "Equipment fabrication", "PRC", 60, productivity=0.8),
        Activity("P2040", "Equipment delivery", "PRC", 10, constraint="CS_MSOA"),
        Activity("P2050", "Bulk materials procurement", "PRC", 30),
        Activity("C3010", "Site mobilisation", "CIV", 5),
        Activity("C3020", "Earthworks", "CIV", 15),
        Activity("C3030", "Foundations", "CIV", 20, productivity=0.85),
        Activity("C3040", "Underground utilities", "CIV", 15),
        Activity("C3045", "Additional drainage works", "CIV", 10, since=4),
        Activity("C3050", "Structural steel erection", "CIV", 25),
        Activity("C3060", "Roads & paving", "CIV", 10),
        Activity("M3099", "Civil works complete", "CIV", 0, "TT_FinMile"),
        Activity("X4010", "Equipment setting", "MEC", 15),
        Activity("X4020", "Piping installation", "MEC", 30),
        Activity("X4030", "Electrical installation", "MEC", 30),
        Activity("X4040", "Instrumentation", "MEC", 20),
        Activity("X4050", "Mechanical completion", "MEC", 0, "TT_FinMile", constraint="CS_MEOB", constraint_offset=3),
        Activity("K5010", "Pre-commissioning", "COM", 15),
        Activity("K5020", "Commissioning", "COM", 15),
        Activity("K5030", "Performance test", "COM", 10),
        Activity("K5040", "Handover documentation", "COM", 20, has_resource=False),
        Activity("L0001", "Project management & controls", "PM", 0, "TT_LOE"),
        Activity("M9999", "Project completion", "PM", 0, "TT_FinMile"),
    ]


# pred, succ, type, lag (days), (first snapshot, last snapshot) the link exists in
LINKS: list[tuple[str, str, str, int, tuple[int, int]]] = [
    ("M1000", "E1010", "FS", 0, (0, 99)),
    ("M1000", "C3010", "FS", 0, (0, 99)),
    ("E1010", "E1020", "FS", 0, (0, 99)),
    ("E1010", "E1030", "FS", 0, (0, 99)),
    ("E1010", "E1040", "SS", 5, (0, 99)),
    ("E1010", "P2010", "FS", 0, (0, 99)),
    ("E1020", "E1050", "FS", 0, (0, 99)),
    ("E1030", "E1050", "FS", 0, (0, 99)),
    ("E1040", "E1050", "FS", -3, (0, 99)),  # lead
    ("P2010", "P2020", "FS", 0, (0, 99)),
    ("P2020", "P2030", "FS", 0, (0, 99)),
    ("P2030", "P2040", "FS", 0, (0, 99)),
    ("E1050", "P2050", "FS", 0, (0, 99)),
    ("C3010", "C3020", "FS", 0, (0, 99)),
    ("E1020", "C3020", "FS", 0, (0, 99)),
    ("C3020", "C3030", "FS", 0, (0, 99)),
    ("C3020", "C3040", "SS", 5, (0, 99)),
    ("C3030", "C3050", "FS", 0, (0, 99)),
    ("P2050", "C3050", "FS", 0, (0, 99)),
    ("C3040", "C3060", "FS", 0, (0, 3)),
    ("C3040", "C3045", "FS", 0, (4, 99)),
    ("C3045", "C3060", "FS", 0, (4, 99)),
    ("C3050", "M3099", "FS", 0, (0, 99)),
    ("C3060", "M3099", "FS", 0, (0, 99)),
    ("C3030", "X4010", "FS", 0, (0, 99)),
    ("P2040", "X4010", "FS", 0, (0, 99)),
    ("X4010", "X4020", "FS", 0, (0, 99)),
    ("P2050", "X4020", "FS", 0, (0, 99)),
    ("C3050", "X4030", "SS", 10, (0, 5)),
    ("C3050", "X4030", "FS", 0, (6, 99)),
    ("X4030", "X4040", "FS", 0, (0, 99)),
    ("X4020", "X4050", "FS", 0, (0, 99)),
    ("X4040", "X4050", "FS", 0, (0, 99)),
    ("M3099", "X4050", "FS", 0, (0, 99)),
    ("X4050", "K5010", "FS", 0, (0, 99)),
    ("K5010", "K5020", "FS", 0, (0, 99)),
    ("K5020", "K5030", "FS", 0, (0, 99)),
    ("K5030", "M9999", "FS", 0, (0, 99)),
    ("K5010", "K5040", "SS", 5, (0, 99)),  # K5040 has no successor: open end
    ("M1000", "L0001", "SS", 0, (0, 99)),
    ("L0001", "M9999", "FF", 0, (0, 99)),
]


STALLS = {4: {"E1040": 3}, 6: {"E1020": 7}}  # snapshot -> {activity: working days lost}


class Link(NamedTuple):
    """A link that exists in the week simulated, its lag in days."""

    predecessor: str
    successor: str
    link_type: str
    lag_d: int


def links_of_week(all_links: list[tuple], snapshot_index: int, activities: dict[str, Activity]) -> list[Link]:
    """Return the links that exist in this week between activities that exist in it."""
    return [
        Link(predecessor, successor, link_type, lag_d)
        for predecessor, successor, link_type, lag_d, (first_snapshot, last_snapshot) in all_links
        if first_snapshot <= snapshot_index <= last_snapshot and predecessor in activities and successor in activities
    ]


def codes_in_logic_order(activities: dict[str, Activity], links: list[Link]) -> list[str]:
    """Return the Activity IDs, each after all its predecessors."""
    predecessor_count = dict.fromkeys(activities, 0)
    successors_of = defaultdict(list)
    for link in links:
        successors_of[link.predecessor].append(link.successor)
        predecessor_count[link.successor] += 1
    order = _released_in_order(predecessor_count, successors_of)
    if len(order) != len(activities):
        raise ValueError("cycle in sample network")
    return order


def _released_in_order(predecessor_count: dict[str, int], successors_of: dict[str, list]) -> list[str]:
    """Return the activities without predecessor, then each as soon as its predecessors are listed."""
    queue = deque(code for code, count in predecessor_count.items() if count == 0)
    order = []
    while queue:
        code = queue.popleft()
        order.append(code)
        _release(successors_of[code], predecessor_count, queue)
    return order


def _release(successors: list[str], predecessor_count: dict[str, int], queue: deque) -> None:
    """One predecessor less for each successor; one that has none left joins the queue."""
    for successor in successors:
        predecessor_count[successor] -= 1
        if predecessor_count[successor] == 0:
            queue.append(successor)


def links_arriving(links: list[Link]) -> dict[str, list[Link]]:
    """Return, for each activity, the links that arrive at it, in the order of the links."""
    arriving = defaultdict(list)
    for link in links:
        arriving[link.successor].append(link)
    return arriving
