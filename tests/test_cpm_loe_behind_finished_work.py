"""A level of effort behind a finished start milestone, and its smallest float under Progress Override.

Two rules observed on the P6 23.12.1 held-out corpus, not explained, on few activities (tests/test_p6_heldout.py
names them): under Retained Logic, an FS link from a finished start milestone holds the LOE's late start at the late
date the milestone passes back; under FT_Min and Progress Override, an LOE under way shows its finish float. 26.8
is not measured. The dates below are hand calculations.

C8 = Monday to Friday, 08:00 to 17:00; data date Monday 2 March 2026 08:00.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import FM, active, done, hours, snap, todo

from xerscope.analysis.schedule.cpm import schedule

LEVEL_OF_EFFORT = {"task_type": "TT_LOE", "target_drtn_hr_cnt": "8", "remain_drtn_hr_cnt": "8"}
RETAINED_LOGIC = {"sched_retained_logic": "Y", "sched_progress_override": "N"}
PROGRESS_OVERRIDE = {"sched_retained_logic": "N", "sched_progress_override": "Y"}
FINISHED = {"act_start_date": "2026-02-27 08:00", "act_end_date": "2026-02-27 17:00"}
START_MILESTONE = {"task_type": "TT_Mile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}


def _behind(finished: dict, mode: dict) -> pd.Series:
    """M (finished) -FS-> L (LOE) and -FS-> D (8 h); L -FF-> B (24 h); E (40 h) ends the project Friday 6 March."""
    tasks = [
        finished,
        {"task_code": "L", **LEVEL_OF_EFFORT},
        todo("D", **hours(8)),
        todo("B", **hours(24)),
        todo("E", **hours(40)),
        todo("Z", **FM),
    ]
    links = [("M", "L", "FS", 0), ("M", "D", "FS", 0), ("L", "B", "FF", 0)]
    links += [(code, "Z", "FS", 0) for code in ("D", "B", "E")]
    return schedule(snap(tasks, links, sched=mode)).frame.loc["L"]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("mode", "late_start"),
    [(RETAINED_LOGIC, "2026-03-06 08:00"), (PROGRESS_OVERRIDE, "2026-03-06 17:00")],
    ids=["retained logic", "progress override"],
)
def test_a_finished_start_milestone_holds_the_late_start_under_retained_logic(mode, late_start):
    """M passes back D's late start, Friday 6 March 08:00. Under Progress Override finished work passes nothing:
    the late start is the late finish."""
    assert _behind(done("M", **START_MILESTONE, **FINISHED), mode)["ls"] == pd.Timestamp(late_start)


@pytest.mark.oracle("property")
def test_a_finished_task_holds_the_late_start_at_its_actual_finish_as_before():
    row = _behind(done("M", **FINISHED), RETAINED_LOGIC)
    assert row["ls"] == pd.Timestamp("2026-03-02 08:00")


def _float(float_type: str, mode: dict, *, lag_hr: int = 0) -> float:
    """A (finished 23 to 26 February) -FS lag-> L (LOE) -FF-> B (started, 8 h left); E (40 h) ends the project."""
    tasks = [
        done("A", act_start_date="2026-02-23 08:00", act_end_date="2026-02-26 17:00"),
        {"task_code": "L", **LEVEL_OF_EFFORT},
        active("B", act_start_date="2026-02-26 08:00", remain_drtn_hr_cnt="8"),
        todo("E", **hours(40)),
        todo("Z", **FM),
    ]
    links = [("A", "L", "FS", lag_hr), ("L", "B", "FF", 0), ("B", "Z", "FS", 0), ("E", "Z", "FS", 0)]
    sched = {**mode, "sched_float_type": float_type}
    return schedule(snap(tasks, links, sched=sched)).frame.at["L", "tf_hr"]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("float_type", "mode", "expected"),
    [
        ("FT_FF", RETAINED_LOGIC, 32),
        ("FT_SS", RETAINED_LOGIC, -8),
        ("FT_Min", RETAINED_LOGIC, -8),
        ("FT_FF", PROGRESS_OVERRIDE, 32),
        ("FT_SS", PROGRESS_OVERRIDE, -8),
        ("FT_Min", PROGRESS_OVERRIDE, 32),
    ],
)
def test_the_smallest_float_of_an_effort_under_way_is_its_finish_float_under_progress_override(
    float_type, mode, expected
):
    """L runs Monday 2 March 08:00 to 17:00, late from Friday 27 February 08:00 to Friday 6 March 17:00: finish
    float 32 h, start float -8 h."""
    assert _float(float_type, mode) == expected


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("lag_hr", "expected"), [(8, 32), (9, 0)], ids=["on the data date", "after it"])
def test_an_effort_is_under_way_when_its_earliest_predecessor_date_has_passed(lag_hr, expected):
    """A finished Thursday 26 February 17:00. A lag of 8 h ends on Friday 27 at 17:00, the same working instant
    as the data date: under way, the finish float. A ninth hour falls after it: the smaller float, here the start
    float, 0 h, L's late start being its early start."""
    assert _float("FT_Min", PROGRESS_OVERRIDE, lag_hr=lag_hr) == expected
