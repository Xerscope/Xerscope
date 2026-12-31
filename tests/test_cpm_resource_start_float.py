"""Start float of resource-dependent work: run to the late finish less its span (CPM engine).

Source of the rule: P6 Professional 23.12.1 on the public probes ZZ-CPP-RDTF T1-T11, -RDTR, -FA2 and
the held-out corpus (H9-01 A1280, H11-10 A1220, H20-05 A1040). The project's reference, 26.8, is not
measured.
Rule: on resource-dependent work under FT_Start or FT_Total, and on such work under way under Progress
Override, P6 runs start float to the late finish less the remaining span on the activity calendar, not to
the late start its assignments set: it equals finish float, except on As Late As Possible work stretched
to its start bound, where it runs from that bound (last test). Not under FT_SS, the code P6's dialog writes
for "Start Float"; under Retained Logic, work under way keeps its own late start.
The expected values below are hand calculations from that rule, not P6 readings.

Data date Mon 2026-03-02 08:00. T on C10 = Mon-Fri 08:00-18:00, under way since Fri 27 Feb, 8 h of
work left on a resource of SHORTFRI = Mon-Thu 08:00-12:00 / 13:00-17:00, Fri 08:00-10:00: it works
Mon 08:00-17:00. Z (C10, 50 h) ends the project Fri 6 Mar 18:00. Late: the resource's last close at
or before Fri 18:00 is Fri 10:00; 8 h back: Fri 2 h, Thu 13:00-17:00, Thu 10:00-12:00: late start Thu
10:00, late finish Fri 10:00. Finish float on C10: Mon 17:00 -> Fri 10:00 = 1 + 30 + 2 = 33 h; start
float to the assignments' late start: Mon 08:00 -> Thu 10:00 = 10 + 20 + 2 = 32 h.
"""

import pytest
from xerkit import FM, active, hours, labour_assignment, snap, todo

from xerscope.analysis.schedule.cpm import schedule

pytestmark = pytest.mark.oracle("p6")

RESOURCES = [{"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": "SHORTFRI"}]
DAY = "(0||0(s|08:00|f|12:00)())(0||1(s|13:00|f|17:00)())"
FRIDAY = "(0||0(s|08:00|f|10:00)())"
WEEK = "".join(f"(0||{day}()({DAY if day in (2, 3, 4, 5) else FRIDAY if day == 6 else ''}))" for day in range(1, 8))
SHORT_FRIDAY = {
    "clndr_id": "SHORTFRI", "clndr_name": "Short Friday", "day_hr_cnt": "8", "clndr_type": "CA_Base",
    "clndr_data": f"(0||CalendarData()((0||DaysOfWeek()({WEEK}))(0||Exceptions()())))",
}  # fmt: skip


def total_float_of_t(**sched) -> float:
    task = active("T", clndr_id="C10", task_type="TT_Rsrc", act_start_date="2026-02-27 08:00", remain_drtn_hr_cnt="9")
    snapshot = snap([task, todo("Z", clndr_id="C10", **hours(50))], sched=sched, resources=RESOURCES,
                    assign=[labour_assignment("T", "R1", 8)], calendars=[SHORT_FRIDAY])  # fmt: skip
    return schedule(snapshot).frame.at["T", "tf_hr"]


def test_under_progress_override_the_smallest_float_is_the_finish_float():
    """FT_Min under Progress Override: start float equals finish float, 33 h."""
    sched = {"sched_float_type": "FT_Min", "sched_retained_logic": "N", "sched_progress_override": "Y"}
    assert total_float_of_t(**sched) == 33


def test_under_retained_logic_work_under_way_keeps_its_own_late_start():
    """FT_Min under Retained Logic: the smaller of 33 h and 32 h, 32 h."""
    sched = {"sched_float_type": "FT_Min", "sched_retained_logic": "Y", "sched_progress_override": "N"}
    assert total_float_of_t(**sched) == 32


def test_under_ft_ss_start_float_runs_to_the_assignments_late_start():
    """FT_SS under Progress Override: start float to the assignments' late start, 32 h."""
    sched = {"sched_float_type": "FT_SS", "sched_retained_logic": "N", "sched_progress_override": "Y"}
    assert total_float_of_t(**sched) == 32


def test_work_not_started_under_progress_override_keeps_its_own_late_start():
    """The same work not started, 9 h left, under FT_Min and Progress Override (probe ZZ-CPP-RDTF T9;
    corpus H9-01 A1060): it runs Mon 08:00-17:00 as above, the smaller float is the start float, 32 h."""
    sched = {"sched_float_type": "FT_Min", "sched_retained_logic": "N", "sched_progress_override": "Y"}
    task = todo("T", clndr_id="C10", task_type="TT_Rsrc", **hours(9))
    snapshot = snap([task, todo("Z", clndr_id="C10", **hours(50))], sched=sched, resources=RESOURCES,
                    assign=[labour_assignment("T", "R1", 8)], calendars=[SHORT_FRIDAY])  # fmt: skip
    assert schedule(snapshot).frame.at["T", "tf_hr"] == 32


def _week(clndr_id: str, hours_of_day: tuple[str, str], days: range) -> dict:
    """A calendar working ``hours_of_day`` on ``days`` (P6 numbers them from 1, Sunday)."""
    start, finish = hours_of_day
    period = f"(0||0(s|{start}|f|{finish})())"
    week = "".join(f"(0||{day}()({period if day in days else ''}))" for day in range(1, 8))
    return {
        "clndr_id": clndr_id, "clndr_name": clndr_id, "day_hr_cnt": "8", "clndr_type": "CA_Base",
        "clndr_data": f"(0||CalendarData()((0||DaysOfWeek()({week}))(0||Exceptions()())))",
    }  # fmt: skip


def stretched_total_float_of_f(float_type: str) -> float:
    """The probe ZZ-CPP-FA4 rebuilt: F, As Late As Possible resource work (15 h left, 16 units on a
    Mon-Thu 08-16 resource) on a Mon-Fri 07-17 calendar, stretched to the start S gives it (SS)."""
    calendars = [
        _week("W10", ("07:00", "17:00"), range(2, 7)),
        _week("E12", ("06:00", "18:00"), range(1, 8)),
        _week("MT8", ("08:00", "16:00"), range(2, 6)),
    ]
    resources = [{"rsrc_id": "R8", "rsrc_short_name": "CREW", "rsrc_type": "RT_Labor", "clndr_id": "MT8"}]
    tasks = [
        todo("L", clndr_id="W10", **hours(200)),
        todo("F", clndr_id="W10", task_type="TT_Rsrc", cstr_type="CS_ALAP", **hours(15)),
        todo("S", clndr_id="E12", cstr_type="CS_MSOA", cstr_date="2027-03-08 06:00", **hours(4)),
        todo("FIN", clndr_id="W10", **FM),
    ]
    links = [("F", "S", "SS", 0), ("F", "FIN", "FS", 0), ("S", "FIN", "FS", 0), ("L", "FIN", "FS", 0)]
    snapshot = snap(tasks, links, data_date="2027-03-01 08:00", sched={"sched_float_type": float_type},
                    resources=resources, assign=[labour_assignment("F", "R8", 16, 1.23076923076923)],
                    calendars=calendars)  # fmt: skip
    return schedule(snapshot).frame.at["F", "tf_hr"]


@pytest.mark.parametrize(
    "float_type, total_float",
    [("FT_Start", 124), ("FT_Total", 124), ("FT_SS", 112), ("FT_FF", 112), ("FT_Min", 112)],
)
def test_work_stretched_to_its_start_bound_under_each_float_type(float_type, total_float):
    """Public probes round21-2026-10-21 of cpp-cpm-engine, P6 23.12.1 (26.8 not measured): FA4 gives 124 h
    under FT_Total, as under FT_Start (round 21 README), and FA5, FA6 and RG4 give 112 h under the other
    codes. By hand: the start bound Mon 8 Mar 07:00, the late finish Thu 25 Mar 16:00 less 15 h = Wed 24
    Mar 11:00, 12 days x 10 h + 4 h = 124 h."""
    assert stretched_total_float_of_f(float_type) == total_float
