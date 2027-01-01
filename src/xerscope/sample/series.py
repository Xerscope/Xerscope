"""The weeks of the demo project, one file each (``generate``)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from ..config import DATE_FMT
from ..sample_units import unit_activities, unit_links, unit_wbs
from .date_texts import day_date
from .early_dates import early_dates
from .progress import record_progress
from .project import LINKS, PROJECT_CODE, STALLS, WBS, WBS_ID, Activity, Days, demo_activities, links_of_week
from .tables import weekly_tables
from .xer_file import store_p6_dates, write_xer


@dataclass
class Project:
    """The project simulated: every activity, link and WBS node of all the weeks."""

    activities: dict[str, Activity]
    links: list[tuple]
    wbs: list[tuple]


def generate(out_dir: str | Path, weeks: int = 8, seed: int = 7, units: int = 1) -> list[Path]:
    """Write the weekly files of the demo project in ``out_dir`` and return their paths.

    ``units``: how many times its process unit is repeated (sample_units.py), 27 activities each; 120 make a
    project of over 3,000.
    """
    output_dir = Path(out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    project = _demo_project(seed, units)
    return [_write_week(output_dir, project, snapshot_index, rng) for snapshot_index in range(weeks)]


def _demo_project(seed: int, units: int) -> Project:
    """Return the first unit and its repetitions, nothing done yet."""
    first_unit = demo_activities()
    repeated = unit_activities(first_unit, WBS_ID, units, random.Random(seed))  # its own draws: unit 1 stays the same
    activities = {activity.code: activity for activity in first_unit + repeated}
    for activity in activities.values():
        activity.remaining = activity.duration
    return Project(activities, LINKS + unit_links(LINKS, units), WBS + unit_wbs(WBS, units))


def _write_week(output_dir: Path, project: Project, snapshot_index: int, rng: random.Random) -> Path:
    """Progress the project by one week (none for the baseline), then write the file of its data date.

    The weeks are taken in order: each one starts from what the one before left.
    """
    data_day = 7 * snapshot_index
    activities = {code: activity for code, activity in project.activities.items() if activity.since <= snapshot_index}
    links = links_of_week(project.links, snapshot_index, activities)
    if snapshot_index > 0:
        record_progress(activities, links, data_day - 7, data_day, rng, STALLS.get(snapshot_index))
    if snapshot_index == 5:
        _delay_vendor(activities["P2030"])
    early = early_dates(activities, links, data_day)
    _set_targets(activities, early)

    tables = weekly_tables(snapshot_index, project.wbs, activities, links, early, data_day)
    data_date = day_date(data_day)
    export_date = data_date + timedelta(days=1)
    path = output_dir / f"{PROJECT_CODE}_{data_date:{DATE_FMT}}.xer"
    write_xer(path, tables, export_date)
    store_p6_dates(path, tables, export_date)
    return path


def _delay_vendor(fabrication: Activity) -> None:
    """Week 5: the vendor needs 10 more days, unless the fabrication is finished."""
    if fabrication.act_finish is None:
        fabrication.remaining += 10


def _set_targets(activities: dict[str, Activity], early: dict[str, Days]) -> None:
    """Planned dates and constraint dates are fixed the first time an activity is scheduled."""
    for code, activity in activities.items():
        if activity.target is not None:
            continue
        activity.target = early[code]
        if activity.constraint:
            anchor = activity.target.finish if activity.constraint == "CS_MEOB" else activity.target.start
            activity.constraint_day = anchor + activity.constraint_offset
