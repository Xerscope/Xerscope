"""Links that hold the finish of work under way.

Two rules of P6 23.12.1, 26.8 not measured:
- "Calculate start-to-start lag from: Actual Start" is for SS links: an SF out of work under way stays on the
  remaining start (probes ZZ-CPP-SPLR and -SPLN, pair S5; folder h3-situations-2026-10-14);
- on resource-dependent work without a driving assignment, an FF or SF bound later on the clock than the expected
  finish wins, even when no working time separates the two (held-out corpus H24-01 A1170, one activity, pinned in
  tests/test_p6_heldout.py).

The hand networks: C8 is Monday to Friday 08:00 to 17:00, C7D every day 08:00 to 16:00, data date Monday
2 March 2026 08:00.
"""

from __future__ import annotations

import pandas as pd
import pytest
from test_cpm_suspended_predecessor_lag import probe_frame
from xerkit import snap

from xerscope.analysis.schedule.cpm import schedule

FINISH_MILESTONE = {"task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}
OPTION = {"early start": "Y", "actual start": "N"}


def _hours(code: str, hours: int, **fields) -> dict:
    return {"task_code": code, "target_drtn_hr_cnt": str(hours), "remain_drtn_hr_cnt": str(hours), **fields}


def _started(code: str, hours: int, **fields) -> dict:
    return _hours(code, hours, status_code="TK_Active", act_start_date="2026-02-26 08:00", **fields)


def _lagged_frame(link_type: str, lag_from: str) -> pd.DataFrame:
    """X (40 h) -FS-> A (started Thursday 26 February, 8 h left) -link_type +48 h-> B (8 h); both end at Z."""
    tasks = [_hours("X", 40), _started("A", 8), _hours("B", 8), {"task_code": "Z", **FINISH_MILESTONE}]
    links = [("X", "A", "FS", 0), ("A", "B", link_type, 48), ("A", "Z", "FS", 0), ("B", "Z", "FS", 0)]
    sched = {
        "sched_retained_logic": "Y",
        "sched_progress_override": "N",
        "sched_lag_early_start_flag": OPTION[lag_from],
    }
    return schedule(snap(tasks, links, sched=sched)).frame


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("lag_from", OPTION)
def test_an_sf_from_work_under_way_stays_on_its_remaining_start_under_both_options(lag_from):
    """A restarts Monday 9 March; 16 h of the lag have elapsed, 32 h are left: B finishes Thursday 12 March
    17:00 and A, on a network without constraint, has no negative float."""
    frame = _lagged_frame("SF", lag_from)
    assert frame.at["B", "ef"] == pd.Timestamp("2026-03-12 17:00")
    assert frame.at["A", "tf_hr"] == 0


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("lag_from", "start"), [("early start", "2026-03-13 08:00"), ("actual start", "2026-03-06 08:00")]
)
def test_an_ss_from_work_under_way_follows_the_option(lag_from, start):
    """Early Start: the restart, Monday 9, plus the 32 h left. Actual Start: 26 February plus 48 h is Thursday
    5 March 17:00."""
    assert _lagged_frame("SS", lag_from).at["B", "es"] == pd.Timestamp(start)


@pytest.mark.oracle("p6")
def test_the_probe_pair_s5_keeps_its_sf_on_the_restart_under_actual_start():
    """ZZ-CPP-SPLN, pair S5 (tests/test_cpm_suspended_predecessor_lag.py): P5 restarts Monday 14 December, 16 h
    of the SF +48 h are left, so S5 (8 h) runs on Tuesday 15."""
    assert probe_frame("actual-start").at["S5", "es"] == pd.Timestamp("2026-12-15 08:00")


def _held_finish(predecessor_hours: int, task_type: str) -> pd.Series:
    """A (started, 16 h left, expected finish Friday 6 March 17:00) behind P (every day, from the data date)
    through an FF link."""
    tasks = [
        _hours("P", predecessor_hours, clndr_id="C7D"),
        _started("A", 16, task_type=task_type, expect_end_date="2026-03-06 17:00"),
    ]
    links = [("P", "A", "FF", 0)]
    return schedule(snap(tasks, links, sched={"sched_use_expect_end_flag": "Y"})).frame.loc["A"]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("predecessor_hours", "start", "finish"),
    [
        (40, "2026-03-02 08:00", "2026-03-06 17:00"),  # bound Friday 6 16:00, before it: the expected finish
        (48, "2026-03-05 08:00", "2026-03-09 08:00"),  # bound Saturday 7 16:00, later on the clock only: the bound
        (64, "2026-03-05 16:00", "2026-03-09 16:00"),  # bound Monday 9 16:00, later in working time: 16 h back from it
    ],
)
def test_a_link_bound_past_the_expected_finish_of_resource_dependent_work_wins(predecessor_hours, start, finish):
    row = _held_finish(predecessor_hours, "TT_Rsrc")
    assert (row["remaining_start"], row["ef"]) == (pd.Timestamp(start), pd.Timestamp(finish))


@pytest.mark.oracle("characterization")
def test_task_dependent_work_still_compares_the_two_in_working_time():
    """No P6 value tells the two readings apart on task-dependent work: the bound of Saturday 7 March 16:00 and
    the expected finish of Friday 17:00 tie, and the expected finish holds."""
    assert _held_finish(48, "TT_Task")["ef"] == pd.Timestamp("2026-03-06 17:00")
