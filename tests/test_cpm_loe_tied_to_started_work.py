"""Late dates of a level of effort tied to work under way.

Two rules P6 23.12.1 shows on the held-out corpus, observed, not explained (tests/test_p6_heldout.py names the
activities): an FS successor already started counts from its actual start; under Progress Override an SS or SF
predecessor under way gives no late start. 26.8 is not measured. The dates below are hand calculations.

C8 = Monday to Friday, 08:00 to 17:00; data date Monday 2 March 2026 08:00.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import FM, active, hours, snap, todo

from xerscope.analysis.schedule.cpm import schedule

LEVEL_OF_EFFORT = {"task_type": "TT_LOE", "target_drtn_hr_cnt": "8", "remain_drtn_hr_cnt": "8"}
PROGRESS_OVERRIDE = {"sched_retained_logic": "N", "sched_progress_override": "Y"}


def _level_of_effort(successor: dict, link_type: str) -> pd.Series:
    """A (started, 8 h left) -SS-> L -link_type-> B (40 h left); A and B end at Z."""
    tasks = [
        active("A", act_start_date="2026-02-23 08:00", remain_drtn_hr_cnt="8"),
        {"task_code": "L", **LEVEL_OF_EFFORT},
        successor,
        todo("Z", **FM),
    ]
    links = [("A", "L", "SS", 0), ("L", "B", link_type, 0), ("A", "Z", "FS", 0), ("B", "Z", "FS", 0)]
    return schedule(snap(tasks, links)).frame.loc["L"]


STARTED = active("B", act_start_date="2026-02-26 08:00", remain_drtn_hr_cnt="40")
NOT_STARTED = todo("B", **hours(40))


@pytest.mark.oracle("p6")
def test_an_fs_successor_already_started_gives_its_actual_start_as_the_late_finish():
    """B started Thursday 26 February: L is late by Thursday and Friday, 16 h, and its late finish is written at
    the close of Wednesday 25."""
    row = _level_of_effort(STARTED, "FS")
    assert (row["lf"], row["tf_hr"]) == (pd.Timestamp("2026-02-25 17:00"), -16)


@pytest.mark.oracle("p6")
def test_an_fs_successor_already_started_ends_the_early_dates_at_its_actual_start_too():
    """B started on 26 February and is held to Monday 9 March by X (40 h): L, which begins at the data date, has
    nothing left before B's actual start, and finishes early where it starts."""
    tasks = [
        active("A", act_start_date="2026-02-23 08:00", remain_drtn_hr_cnt="8"),
        {"task_code": "L", **LEVEL_OF_EFFORT},
        todo("X", **hours(40)),
        STARTED,
        todo("Z", **FM),
    ]
    links = [("A", "L", "SS", 0), ("L", "B", "FS", 0), ("X", "B", "FS", 0), ("A", "Z", "FS", 0), ("B", "Z", "FS", 0)]
    row = schedule(snap(tasks, links)).frame.loc["L"]
    assert row["ef"] == row["es"] == pd.Timestamp("2026-03-02 08:00")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("successor", "link_type"), [(NOT_STARTED, "FS"), (STARTED, "FF")], ids=["FS", "FF"])
def test_the_late_finish_of_the_other_successors_is_read_as_before(successor, link_type):
    """A successor not started gives its late start, an FF one its late finish."""
    row = _level_of_effort(successor, link_type)
    assert row["tf_hr"] == 0 if link_type == "FS" else row["lf"] == pd.Timestamp("2026-03-06 17:00")


def _behind_work_under_way(mode: dict | None, *, unstarted_tie: bool = False) -> pd.Series:
    """A (started, 16 h left) -SS-> L -FF-> B (24 h); E (40 h) ends the project Friday 6 March."""
    tasks = [
        active("A", act_start_date="2026-02-26 08:00", remain_drtn_hr_cnt="16"),
        {"task_code": "L", **LEVEL_OF_EFFORT},
        todo("B", **hours(24)),
        todo("E", **hours(40)),
        todo("Z", **FM),
    ]
    links = [("A", "L", "SS", 0), ("L", "B", "FF", 0), ("A", "Z", "FS", 0), ("B", "Z", "FS", 0), ("E", "Z", "FS", 0)]
    if unstarted_tie:
        tasks.insert(0, todo("N", **hours(8)))
        links += [("N", "L", "SS", 0), ("N", "Z", "FS", 0)]
    return schedule(snap(tasks, links, sched=mode)).frame.loc["L"]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("mode", "late_start"),
    [(None, "2026-03-05 08:00"), (PROGRESS_OVERRIDE, "2026-03-06 17:00")],
    ids=["retained logic", "progress override"],
)
def test_under_progress_override_a_predecessor_under_way_gives_no_late_start(mode, late_start):
    """L's late finish is B's, Friday 6 March 17:00. A has 16 h to fit before it: under Retained Logic L's late
    start is Thursday 08:00; under Progress Override it is the late finish."""
    row = _behind_work_under_way(mode)
    assert (row["ls"], row["lf"]) == (pd.Timestamp(late_start), pd.Timestamp("2026-03-06 17:00"))


@pytest.mark.oracle("property")
def test_a_predecessor_not_started_still_gives_its_late_start_beside_it():
    """N (8 h, not started) has its late start Friday 6 March 08:00."""
    assert _behind_work_under_way(PROGRESS_OVERRIDE, unstarted_tie=True)["ls"] == pd.Timestamp("2026-03-06 08:00")
