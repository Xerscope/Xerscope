"""Multiple float paths ending at a named activity: only that activity and what leads into it keep free float on
As Late As Possible work.

P6 23.12.1, rule FK of the probes ``key-activity-2026-10-20`` of the pinned corpus repository ("work that is
neither the end activity nor leads into it holds no free float"; "the end activity and every activity leading into
it keep theirs"); held-out corpus H28-10, H29-02, H30-03, H30-04 (pinned in tests/test_p6_heldout.py). 26.8 is not
measured. The 4 h of the hand network is a hand calculation.

W is Monday to Friday 07:00 to 17:00, the resource's calendar Monday to Thursday 08:00 to 16:00, data date Monday
1 March 2027 08:00. F (8 h, As Late As Possible) -FS-> T (4 h, Start On or After Friday 12 March 10:00) -FS-> FIN;
U (20 h) -FS-> FIN; L (150 h) -FS-> FIN. F slides to Thursday 11 March 16:00: 4 h of W before T starts.
"""

from __future__ import annotations

import pytest
from xerkit import clndr_data, hours, labour_assignment, snap, todo

from xerscope.analysis.schedule.cpm import schedule

CALENDARS = [
    {"clndr_id": "101", "clndr_name": "W", "day_hr_cnt": "10", "week_hr_cnt": "50",
     "clndr_data": clndr_data(range(2, 7), [("07:00", "17:00")])},
    {"clndr_id": "102", "clndr_name": "R", "day_hr_cnt": "8", "week_hr_cnt": "32",
     "clndr_data": clndr_data(range(2, 6), [("08:00", "16:00")])},
]  # fmt: skip
RESOURCE = {"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": "102"}
ACTIVITIES = ["F", "T", "U", "L", "FIN"]  # task_id 1 to 5, in this order


def _free_float(end: str, *, multiple_paths: str = "Y", link_into_fin: str = "FS", slid: str = "CS_ALAP") -> float:
    """Free float of F with the float paths ending at ``end`` (an activity, "" or an id the file does not have)."""
    on_w = {"clndr_id": "101"}
    tasks = [
        todo("F", task_type="TT_Rsrc", cstr_type=slid, **hours(8), **on_w),
        todo("T", cstr_type="CS_MSOA", cstr_date="2027-03-12 10:00", **hours(4), **on_w),
        todo("U", **hours(20), **on_w),
        todo("L", **hours(150), **on_w),
        todo("FIN", task_type="TT_FinMile", **hours(0), **on_w),
    ]
    links = [("F", "T", "FS", 0), ("T", "FIN", link_into_fin, 0), ("U", "FIN", "FS", 0), ("L", "FIN", "FS", 0)]
    end_id = str(ACTIVITIES.index(end) + 1) if end in ACTIVITIES else end
    snapshot = snap(
        tasks,
        links,
        data_date="2027-03-01 08:00",
        calendars=CALENDARS,
        resources=[RESOURCE],
        assign=[labour_assignment("F", "R1", 8)],
        sched={"enable_multiple_longest_path_calc": multiple_paths, "key_activity_for_multiple_longest_paths": end_id},
    )
    return schedule(snapshot).frame.at["F", "ff_hr"]


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("end", "free_float_hr"),
    [("", 4), ("FIN", 4), ("T", 4), ("F", 4), ("999", 4), ("U", 0), ("L", 0)],
    ids=["no end", "the finish", "a successor", "itself", "an id absent from the file", "off its path", "other chain"],
)
def test_as_late_as_possible_work_keeps_its_free_float_only_on_the_float_paths(end, free_float_hr):
    assert _free_float(end) == free_float_hr


@pytest.mark.oracle("p6")
def test_the_end_activity_changes_nothing_with_the_option_off():
    assert _free_float("FIN", multiple_paths="N") == 0


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("link_type", ["FF", "SS", "SF"])
def test_a_path_leads_into_its_end_through_every_type_of_link(link_type):
    assert _free_float("FIN", link_into_fin=link_type) == 4


@pytest.mark.oracle("p6")
def test_work_that_is_not_as_late_as_possible_has_the_same_free_float_off_the_paths():
    assert _free_float("U", slid="") == _free_float("", slid="")
