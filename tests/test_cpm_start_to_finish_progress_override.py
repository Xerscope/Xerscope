"""Under Progress Override an SF link out of work under way still bounds the finish of its successor, from the data
date plus the lag not yet elapsed.

P6 23.12.1, probe ZZ-CPP-SPLO, pair S5 (folder susp-lag-rb-break-2026-10-18 of the pinned corpus repository): one
P6 activity tells this from a link that binds nothing. 26.8 is not measured.

The hand network, on C8 (Monday to Friday, 08:00 to 17:00), data date Monday 2 March 2026 08:00: A started
Thursday 26 February 08:00 (16 h elapsed) with 40 h left, -SF lag-> B (8 h), both into Z.
"""

from __future__ import annotations

import pandas as pd
import pytest
from test_cpm_suspended_predecessor_lag import probe_frame
from xerkit import active, snap, todo

from xerscope.analysis.schedule.cpm import schedule

FINISH_MILESTONE = {"task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}
EIGHT_HOURS = {"target_drtn_hr_cnt": "8", "remain_drtn_hr_cnt": "8"}
PROGRESS_OVERRIDE = {"sched_retained_logic": "N", "sched_progress_override": "Y", "sched_lag_early_start_flag": "Y"}


def _successor(lag_hr: int, sched: dict | None, successor: dict) -> pd.Series:
    tasks = [
        active("A", act_start_date="2026-02-26 08:00", remain_drtn_hr_cnt="40"),
        successor,
        {"task_code": "Z", **FINISH_MILESTONE},
    ]
    links = [("A", "B", "SF", lag_hr), ("A", "Z", "FS", 0), ("B", "Z", "FS", 0)]
    return schedule(snap(tasks, links, sched=sched)).frame.loc["B"]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("sched", [None, PROGRESS_OVERRIDE], ids=["retained logic", "progress override"])
def test_an_sf_from_work_under_way_bounds_the_finish_in_both_modes(sched):
    """32 h of the SF +48 h are left from Monday 2 March 08:00: B finishes Thursday 5 March 17:00, with 8 h of
    float against A's finish of Friday 6."""
    row = _successor(48, sched, todo("B", **EIGHT_HOURS))
    assert (row["es"], row["ef"], row["tf_hr"]) == (
        pd.Timestamp("2026-03-05 08:00"),
        pd.Timestamp("2026-03-05 17:00"),
        8.0,
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("lag_hr", "finish"),
    [(8, "2026-03-02 17:00"), (16, "2026-03-02 17:00"), (24, "2026-03-02 17:00"), (32, "2026-03-03 17:00")],
)
def test_the_lag_binds_under_progress_override_only_past_the_elapsed_time(lag_hr, finish):
    """16 h have elapsed: a lag of 8 or 16 h leaves nothing, one of 24 h leaves the 8 h B needs anyway, one of
    32 h leaves 16 h."""
    assert _successor(lag_hr, PROGRESS_OVERRIDE, todo("B", **EIGHT_HOURS))["ef"] == pd.Timestamp(finish)


@pytest.mark.oracle("property")
def test_an_sf_into_work_under_way_bounds_its_finish_under_progress_override():
    """No P6 value tells this from a link that binds nothing into started work."""
    started = active("B", act_start_date="2026-02-26 08:00", remain_drtn_hr_cnt="8")
    assert _successor(48, PROGRESS_OVERRIDE, started)["ef"] == pd.Timestamp("2026-03-05 17:00")


@pytest.mark.oracle("p6")
def test_the_probe_pair_s5_under_progress_override():
    """ZZ-CPP-SPLO, pair S5 (tests/test_cpm_suspended_predecessor_lag.py): 16 h of the SF +48 h are left from
    the data date, Wednesday 9 December 08:00, so S5 (8 h) runs on Thursday 10."""
    row = probe_frame("progress-override").loc["S5"]
    assert (row["es"], row["ef"]) == (pd.Timestamp("2026-12-10 08:00"), pd.Timestamp("2026-12-10 17:00"))
