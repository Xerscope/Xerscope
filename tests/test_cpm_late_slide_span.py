"""As Late As Possible resource-dependent work against a start-to-start successor: the bound carries the working
time the early placement takes on the activity's calendar, not the stored remaining duration.

P6 23.12.1: probes ZZ-CPP-QC2, -QC6 (folder h28-causes-2026-10-20 of the pinned corpus repository), -RC1, -RC3;
held-out corpus H28-06 A1230 and H30-02 A1520 (pinned in tests/test_p6_heldout.py). 26.8 is not measured. The
dates below are hand calculations from that rule.

C8 = Monday to Friday, 08:00 to 17:00; C10 = Monday to Friday, 08:00 to 18:00; data date Monday 2 March 2026
08:00. P (40 h) -FS-> S (8 h); F, on C8, 20 h of work on a resource of C10, As Late As Possible, -SS-> S;
L (120 h) sets the project's finish.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import hours, labour_assignment, snap, todo

from xerscope.analysis.schedule.cpm import schedule

RESOURCE = {"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": "C10"}
FINISH_MILESTONE = {"task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("stored_hr", [16, 20, 30])
def test_the_slide_is_the_same_whatever_duration_is_stored(stored_hr):
    """F's early placement, Monday 08:00 to Tuesday 18:00 on C10, takes 16 h of C8. S starts Monday 9 March
    08:00: the bound is Tuesday 10 17:00. 20 h back on C10 from there start on Friday 6 at 17:00, outside C8:
    F moves on to Monday 9 08:00, when S starts."""
    tasks = [
        todo("P", **hours(40)),
        todo("S", **hours(8)),
        todo("F", task_type="TT_Rsrc", cstr_type="CS_ALAP", **hours(stored_hr)),
        todo("L", **hours(120)),
        {"task_code": "Z", **FINISH_MILESTONE},
    ]
    links = [("P", "S", "FS", 0), ("F", "S", "SS", 0), ("S", "Z", "FS", 0), ("L", "Z", "FS", 0)]
    snapshot = snap(tasks, links, resources=[RESOURCE], assign=[labour_assignment("F", "R1", 20)])
    assert schedule(snapshot).frame.at["F", "es"] == pd.Timestamp("2026-03-09 08:00")
