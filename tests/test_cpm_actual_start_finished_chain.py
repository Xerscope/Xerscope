"""With "Calculate start-to-start lag from: Actual Start", an SS link between two finished activities passes no
earlier date on.

P6 23.12.1, Retained Logic: the h6-situations probes of the pinned corpus repository (P11: "it carries no date
through", "along a chain of completed activities"; "FS, FF and SF links still carry the date"). 26.8 is not
measured. The corpus activities are pinned in tests/test_p6_heldout.py.

The hand network, on C8 (Monday to Friday, 08:00 to 17:00), data date Monday 2 March 2026 08:00:
A (16 h) -FS-> B (finished) -link-> C (finished) -FS-> D (8 h); A and D end at Z.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import done, snap, todo

from xerscope.analysis.schedule.cpm import schedule

FINISH_MILESTONE = {"task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}
CARRIED = "2026-03-04 08:00"  # the day after A, which runs Monday 2 and Tuesday 3 March
DATA_DATE_OPENING = "2026-03-02 08:00"


def _start_of_d(link_type: str, lag_from_early_start: str, *, lag_hr: int = 0, finished: str = "BC") -> pd.Timestamp:
    chain = list(finished)
    tasks = [
        todo("A", target_drtn_hr_cnt="16", remain_drtn_hr_cnt="16"),
        *(done(code) for code in chain),
        todo("D", target_drtn_hr_cnt="8", remain_drtn_hr_cnt="8"),
        {"task_code": "Z", **FINISH_MILESTONE},
    ]
    links = [("A", chain[0], "FS", 0)]
    links += [(first, second, link_type, lag_hr) for first, second in zip(chain, chain[1:], strict=False)]
    links += [(chain[-1], "D", "FS", 0), ("A", "Z", "FS", 0), ("D", "Z", "FS", 0)]
    sched = {"sched_retained_logic": "Y", "sched_lag_early_start_flag": lag_from_early_start}
    return schedule(snap(tasks, links, sched=sched)).frame.at["D", "es"]


@pytest.mark.oracle("p6")
def test_an_ss_between_two_finished_activities_passes_no_date_under_actual_start():
    assert _start_of_d("SS", "N") == pd.Timestamp(DATA_DATE_OPENING)


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("link_type", "lag_from_early_start"), [("SS", "Y"), ("FS", "N"), ("FF", "N"), ("SF", "N")]
)  # fmt: skip
def test_every_other_link_between_finished_activities_carries_the_date(link_type, lag_from_early_start):
    assert _start_of_d(link_type, lag_from_early_start) == pd.Timestamp(CARRIED)


@pytest.mark.oracle("property")
def test_a_chain_of_three_finished_activities_passes_no_date_either():
    assert _start_of_d("SS", "N", finished="BCE") == pd.Timestamp(DATA_DATE_OPENING)


@pytest.mark.oracle("property")
def test_the_lag_between_two_finished_activities_is_not_laid_under_early_start():
    assert _start_of_d("SS", "Y", lag_hr=80) == pd.Timestamp(CARRIED)
