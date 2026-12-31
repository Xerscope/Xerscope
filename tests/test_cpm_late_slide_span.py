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

from xerscope.analysis.schedule.cpm import Options, Recalculation, schedule
from xerscope.analysis.schedule.cpm.passes.backward import backward_pass
from xerscope.analysis.schedule.cpm.passes.floats import compute_floats
from xerscope.analysis.schedule.cpm.passes.forward import forward_pass

T = pd.Timestamp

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


@pytest.mark.oracle("p6")
def test_a_slide_that_keeps_the_finish_starts_the_resource_work_later():
    """F, on C10, has two assignments: 15 h on C8, and 8 h on a resource that works Tuesdays only. It runs
    Monday 08:00 to Tuesday 17:00, the Tuesday one setting the finish. S, F's FS successor, is held to
    Tuesday 18:00 and starts Wednesday 08:00, so F slides: the Tuesday assignment stays, the 15 h one runs
    back from Tuesday 17:00 and starts Monday 09:00, an hour later. The finish does not move; the start
    does, as P6 23.12.1 shows on H29-12 A1150 (pinned in tests/test_p6_heldout.py)."""
    resources = [dict(RESOURCE, clndr_id="C8"), dict(RESOURCE, rsrc_id="R2", rsrc_short_name="R2", clndr_id="TUE")]
    hours_of_tuesday = "(0||0(s|08:00|f|12:00)())(0||1(s|13:00|f|17:00)())"
    week = "".join(f"(0||{day}()({hours_of_tuesday if day == 3 else ''}))" for day in range(1, 8))
    tuesdays = {
        "clndr_id": "TUE", "clndr_name": "Tuesdays", "day_hr_cnt": "8", "clndr_type": "CA_Base",
        "clndr_data": f"(0||CalendarData()((0||DaysOfWeek()({week}))(0||Exceptions()())))",
    }  # fmt: skip
    tasks = [
        todo("F", clndr_id="C10", task_type="TT_Rsrc", cstr_type="CS_ALAP", **hours(15)),
        todo("S", clndr_id="C10", cstr_type="CS_MSOA", cstr_date="2026-03-03 18:00", **hours(8)),
        todo("L", **hours(120)),
    ]
    assignments = [labour_assignment("F", "R1", 15), labour_assignment("F", "R2", 8)]
    links = [("F", "S", "FS", 0)]
    result = schedule(snap(tasks, links, resources=resources, assign=assignments, calendars=[tuesdays]))
    assert (result.frame.at["F", "es"], result.frame.at["F", "ef"]) == (T("2026-03-02 09:00"), T("2026-03-03 17:00"))
    starts = dict(zip(result.assignments["rsrc"], result.assignments["restart"], strict=True))
    assert starts == {"R1": T("2026-03-02 09:00"), "R2": T("2026-03-03 08:00")}


@pytest.mark.oracle("p6")
def test_a_slide_that_keeps_the_start_still_finishes_the_resource_work_later():
    """F has 8 h on a Mondays-only resource and 8 h on a C8 one, both on Monday 2. S, F's FS successor,
    starts on or after Friday 6, so F slides: the Monday assignment has no later Monday before the bound and
    holds F's start, the C8 one runs back from Thursday 17:00 and runs on Thursday 5. The finish moves."""
    resources = [dict(RESOURCE, clndr_id="MON"), dict(RESOURCE, rsrc_id="R2", rsrc_short_name="R2", clndr_id="C8")]
    day = "(0||0(s|08:00|f|12:00)())(0||1(s|13:00|f|17:00)())"
    week = "".join(f"(0||{number}()({day if number == 2 else ''}))" for number in range(1, 8))
    mondays = {
        "clndr_id": "MON", "clndr_name": "Mondays", "day_hr_cnt": "8", "clndr_type": "CA_Base",
        "clndr_data": f"(0||CalendarData()((0||DaysOfWeek()({week}))(0||Exceptions()())))",
    }  # fmt: skip
    tasks = [
        todo("F", task_type="TT_Rsrc", cstr_type="CS_ALAP", **hours(8)),
        todo("S", cstr_type="CS_MSOA", cstr_date="2026-03-06 08:00", **hours(8)),
        todo("L", **hours(120)),
    ]
    assignments = [labour_assignment("F", "R1", 8), labour_assignment("F", "R2", 8)]
    result = schedule(snap(tasks, [("F", "S", "FS", 0)], resources=resources, assign=assignments, calendars=[mondays]))
    assert (result.frame.at["F", "es"], result.frame.at["F", "ef"]) == (T("2026-03-02 08:00"), T("2026-03-05 17:00"))
    starts = dict(zip(result.assignments["rsrc"], result.assignments["restart"], strict=True))
    assert starts == {"R1": T("2026-03-02 08:00"), "R2": T("2026-03-05 08:00")}


class _NeverEmptied(dict):
    def clear(self):
        raise AssertionError("every late assignment date of the schedule rewritten for one activity")


@pytest.mark.oracle("property")
def test_a_slide_rewrites_only_the_late_dates_of_its_own_assignments():
    """The slide of one As Late As Possible activity leaves the late dates the backward pass placed, and
    does so without copying those of every other assignment: the cost would grow as activities x
    assignments."""
    tasks = [
        todo("F", task_type="TT_Rsrc", cstr_type="CS_ALAP", **hours(16)),
        todo("G", task_type="TT_Rsrc", **hours(16)),
        todo("L", **hours(120)),
    ]
    snapshot = snap(tasks, resources=[RESOURCE], assign=[labour_assignment(code, "R1", 16) for code in "FG"])
    recalculation = Recalculation(snapshot, {}, Options.from_snapshot(snapshot))
    recalculation.assignment_late = _NeverEmptied()
    forward_pass(recalculation)
    backward_pass(recalculation)
    placed = dict(recalculation.assignment_late)
    compute_floats(recalculation)
    assert recalculation.activities["F"].early_start > recalculation.activities["G"].early_start  # F did slide
    assert recalculation.assignment_late == placed
