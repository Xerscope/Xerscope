"""Earned Schedule min-max: the lower end of the started activities.

Ballesteros-Pérez et al., Automation in Construction 103 (2019) 279-290, equation (5): ESmax = MAX(ES_i) over
the activities with PC_i in (0, 1]. The other cases are in tests/test_earned_schedule_min_max_blind.py.
"""

import pytest
from xerkit import active, snap, todo

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.earned_schedule_min_max import earned_schedule_min_max

WEEK_ONE = dict(target_start_date="2026-03-02 08:00", target_end_date="2026-03-06 17:00", target_drtn_hr_cnt="40")
WEEK_TWO = dict(target_start_date="2026-03-09 08:00", target_end_date="2026-03-13 17:00", target_drtn_hr_cnt="40")


@pytest.mark.oracle("standard")
def test_an_activity_at_half_a_percent_is_started_and_sets_es_max():
    """Two 5-day activities on one calendar, week one and week two; the first stands at 0.5 %, physical.

    (5) takes every PC_i above 0: ES_1 = 0 + 0.005 x 5 = 0.025 day, the only started activity, so
    ESmax = 0.025 and the first activity sets it. A reading that starts at 1 % would give no ESmax.
    """
    baseline_file = snap(
        [
            todo("FIRST", **WEEK_ONE, remain_drtn_hr_cnt="40", total_float_hr_cnt="0"),
            todo("SECOND", **WEEK_TWO, remain_drtn_hr_cnt="40", total_float_hr_cnt="0"),
        ],
        data_date="2026-03-02 08:00",
    )
    update = snap(
        [
            active(
                "FIRST",
                **WEEK_ONE,
                act_start_date="2026-03-02 08:00",
                remain_drtn_hr_cnt="40",
                complete_pct_type="CP_Phys",
                phys_complete_pct="0.5",
            ),
            todo("SECOND", **WEEK_TWO, remain_drtn_hr_cnt="40"),
        ],
        data_date="2026-03-03 08:00",
    )
    result = earned_schedule_min_max(update, Baseline.from_snapshot(baseline_file))
    assert result.activities.loc["FIRST", "pct_complete"] == pytest.approx(0.5)
    assert result.es_max_wd == pytest.approx(0.025)
    assert result.es_max_task_code == "FIRST"
