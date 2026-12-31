"""The finish a recalculation reports is the latest early finish of the activities, once every date is final.

Source: Oracle, P6 Professional 26 help, schedule dates: "Finish: The latest early finish date calculated when
P6 Professional last scheduled the project." The backward pass keeps running from the finish before the As Late
As Possible slides (held-out corpus, tests/test_p6_heldout.py). The dates below are hand calculations.

C8 = Monday to Friday, 08:00 to 17:00; data date Monday 2 March 2026 08:00. C (80 h) -FS-> B (8 h);
A (40 h, As Late As Possible) -SF-> B. C ends Friday 13 March, B Monday 16; A may slide until B's finish, and
runs from Tuesday 17 to Monday 23 March.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest
from rulekit import run
from xerkit import hours, snap, todo

from xerscope.analysis import builtin_standards
from xerscope.analysis.schedule.cpm import schedule

pytestmark = pytest.mark.oracle("standard")


def _network(slid: str = "CS_ALAP"):
    tasks = [todo("A", cstr_type=slid, **hours(40)), todo("B", **hours(8)), todo("C", **hours(80))]
    return snap(tasks, [("C", "B", "FS", 0), ("A", "B", "SF", 0)])


def test_the_finish_counts_work_that_slides_past_the_others():
    recalculated = schedule(_network())
    assert recalculated.finish == pd.Timestamp("2026-03-23 17:00")


def test_the_late_dates_still_run_from_the_finish_before_the_slide():
    row = schedule(_network()).frame.loc["B"]
    assert (row["lf"], row["tf_hr"]) == (pd.Timestamp("2026-03-16 17:00"), 0)


@pytest.mark.oracle("property")
def test_without_work_that_slides_the_finish_is_the_last_early_finish_as_before():
    assert schedule(_network(slid="")).finish == pd.Timestamp("2026-03-16 17:00")


def test_integrity_shows_no_gap_with_a_file_whose_finish_is_the_slid_one():
    snapshot = _network()
    stored = replace(snapshot, finish_date=pd.Timestamp("2026-03-23 17:00"))
    note = run(builtin_standards()["INTEGRITY"], "INT-01", stored).note
    assert "stored 2026-03-23 17:00, recalculated 2026-03-23 17:00" in note
