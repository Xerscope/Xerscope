"""A lead (negative lag) out of work under way lays nothing: the successor starts no earlier than the
predecessor's remaining start.

P6 23.12.1: held-out corpus H5-07 A1140, H24-05 A1150 and A1440, probe ZZ-CPP-H3S-RE (an SS -8 h).
P6 26.8 is not measured. The corpus activities are pinned in tests/test_p6_heldout.py.

The hand network, on C8 (Monday to Friday, 08:00 to 17:00), data date Monday 2 March 2026 08:00:
X (40 h, not started) -FS-> P (started Monday 23 February) -link-> S (16 h). X runs to Friday 6 March
17:00, so P's remaining work is held to Monday 9 March 08:00 (Retained Logic).
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import snap

from xerscope.analysis.schedule.cpm import schedule

FINISH_MILESTONE = {"task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}


def _hours(code: str, hours: int, **fields) -> dict:
    return {"task_code": code, "target_drtn_hr_cnt": str(hours), "remain_drtn_hr_cnt": str(hours), **fields}


def _started(code: str) -> dict:
    return _hours(code, 40, status_code="TK_Active", act_start_date="2026-02-23 08:00")


def _successor_start(tasks: list[dict], links: list[tuple]) -> pd.Timestamp:
    ends = [(code, "Z", "FS", 0) for code in ("P", "S")]
    frame = schedule(snap([*tasks, {"task_code": "Z", **FINISH_MILESTONE}], [*links, *ends])).frame
    return frame.loc["S", "es"]


HELD = [_hours("X", 40), _started("P"), _hours("S", 16)]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("lag_hr", [-16, -8, -1, 0, 8])
def test_an_ss_link_out_of_held_work_starts_the_successor_at_the_remaining_start(lag_hr):
    """A lead of any length and a lag of 0 give P's remaining start. A lag of 8 h gives it too: P started
    five working days before the data date, so the lag is spent."""
    start = _successor_start(HELD, [("X", "P", "FS", 0), ("P", "S", "SS", lag_hr)])
    assert start == pd.Timestamp("2026-03-09 08:00")


@pytest.mark.oracle("p6")
def test_a_lead_out_of_work_that_is_not_held_starts_the_successor_at_the_data_date():
    start = _successor_start([_started("P"), _hours("S", 16)], [("P", "S", "SS", -8)])
    assert start == pd.Timestamp("2026-03-02 08:00")


@pytest.mark.oracle("property")
def test_a_lead_out_of_work_not_started_still_pulls_the_successor_earlier():
    """A (8 h) holds X to Tuesday 3 March 08:00; X -SS -8 h-> S puts S back to Monday 2 March 08:00."""
    tasks = [_hours("A", 8), _hours("P", 8), _hours("S", 16)]
    start = _successor_start(tasks, [("A", "P", "FS", 0), ("P", "S", "SS", -8)])
    assert start == pd.Timestamp("2026-03-02 08:00")


@pytest.mark.oracle("property")
def test_an_sf_lead_out_of_held_work_finishes_the_successor_no_earlier_than_the_remaining_start():
    """SF -8 h out of P, held to Monday 9 March 08:00: S (16 h) runs from Thursday 5 March, its finish written
    at the bound, the same working instant as Friday 6 March 17:00. No P6 value holds an SF lead of this shape."""
    ends = [(code, "Z", "FS", 0) for code in ("P", "S")]
    links = [("X", "P", "FS", 0), ("P", "S", "SF", -8), *ends]
    frame = schedule(snap([*HELD, {"task_code": "Z", **FINISH_MILESTONE}], links)).frame
    assert (frame.loc["S", "es"], frame.loc["S", "ef"]) == (
        pd.Timestamp("2026-03-05 08:00"),
        pd.Timestamp("2026-03-09 08:00"),
    )
