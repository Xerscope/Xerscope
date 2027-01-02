"""If a task lasts longer: the tasks that finish later, recalculated as P6 does with a longer Remaining Duration.

Every date is worked out by hand, in the docstring of each test. C8 works Monday to Friday 08:00-12:00 and 13:00-17:00,
Friday 3 April 2026 off; C10 Monday to Friday 08:00-18:00; C7D every day 08:00-16:00. The status date is Monday 2 March
2026 08:00, "A (5)" is a task of 5 days on C8, and a link is finish to start (FS) without lag unless a test says so.
A task is listed from 1 working day later: the threshold is xerscope's, no source sets one.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import FM, SM, active, done, hours, snap, todo

from xerscope.analysis.schedule import cpm
from xerscope.analysis.schedule.what_if import longer_task

pytestmark = pytest.mark.oracle("property")


def lasting(code: str, days: float, **fields) -> dict:
    """A task not started of ``days`` days of 8 hours."""
    return todo(code, **hours(round(days * 8)), **fields)


def following(*codes: str) -> list[tuple]:
    """The FS links, without lag, that put ``codes`` one after the other."""
    return [(before, after, "FS", 0) for before, after in zip(codes, codes[1:], strict=False)]


def days_later(result) -> dict[str, float]:
    """Each task listed, with the working days its finish is later by."""
    return dict(zip(result.moved["task_code"], result.moved["finish_later_d"], strict=True))


def effect(tasks, links, days: float, **file_parts) -> tuple[dict[str, float], float]:
    """The tasks listed when A lasts ``days`` longer, and the working days the project finish is later by."""
    result = longer_task.recalculate_longer(snap(tasks, links, **file_parts), "A", days)
    return days_later(result), result.project_finish_later_d


def at(day: str) -> pd.Timestamp:
    """A month-day and hour of 2026."""
    return pd.Timestamp(f"2026-{day}")


# --- the table ------------------------------------------------------------------------------------


def as_late_as_possible_downstream():
    """Z (2) waits for X (5) and P (1, As Late As Possible), P for A (3); Z and P come first in the file."""
    tasks = [lasting("Z", 2), lasting("P", 1, cstr_type="CS_ALAP"), lasting("A", 3), lasting("X", 5)]
    return snap(tasks, [*following("A", "P", "Z"), *following("X", "Z")])


def test_a_successor_as_late_as_possible_is_listed_with_its_dates():
    """In the plan X ends Fri 6, so Z runs Mon 9 to Tue 10 and P sits against it, on Fri 6. A, 3 days then 8, ends
    Wed 11: P is on Thu 12 and Z runs Fri 13 to Mon 16. Fri 6 to Thu 12 and Tue 10 to Mon 16 are 4 days each.
    """
    result = longer_task.recalculate_longer(as_late_as_possible_downstream(), "A", 5)
    assert list(result.moved.columns) == longer_task.MOVED_COLUMNS
    assert result.moved.to_dict("records") == [
        {
            "task_code": "P",
            "task_name": "P",
            "start_before": at("03-06 08:00"),
            "start_after": at("03-12 08:00"),
            "finish_before": at("03-06 17:00"),
            "finish_after": at("03-12 17:00"),
            "finish_later_d": 4.0,
            "float_before_d": 0.0,
            "immediate_successor": True,
        },
        {
            "task_code": "Z",
            "task_name": "Z",
            "start_before": at("03-09 08:00"),
            "start_after": at("03-13 08:00"),
            "finish_before": at("03-10 17:00"),
            "finish_after": at("03-16 17:00"),
            "finish_later_d": 4.0,
            "float_before_d": 0.0,
            "immediate_successor": False,
        },
    ]
    assert (result.finish_before, result.finish_after) == (at("03-10 17:00"), at("03-16 17:00"))
    assert result.project_finish_later_d == 4


def test_the_float_is_the_one_of_the_plan():
    """A (1) on Mon 2, B (1) on Tue 3, X (5) to Fri 6, Z (1) on Mon 9: B has Wed, Thu and Fri free, 3 days.

    A, 2 days longer, ends Wed 4: B is on Thu 5, with 1 day left; the 3 of the plan are shown. Z does not move.
    """
    tasks = [lasting("A", 1), lasting("B", 1), lasting("X", 5), lasting("Z", 1)]
    plan = snap(tasks, [*following("A", "B", "Z"), *following("X", "Z")])
    result = longer_task.recalculate_longer(plan, "A", 2)
    assert result.moved[["task_code", "finish_later_d", "float_before_d"]].values.tolist() == [["B", 2, 3]]
    assert result.project_finish_later_d == 0


def test_the_soonest_start_comes_first_whatever_the_order_of_the_file():
    """A (5), then D, C and B (1 each) one after the other: Mon 9, Tue 10 and Wed 11, listed in the file B, C, D."""
    tasks = [lasting("B", 1), lasting("C", 1), lasting("D", 1), lasting("A", 5)]
    result = longer_task.recalculate_longer(snap(tasks, following("A", "D", "C", "B")), "A", 5)
    assert result.moved["task_code"].tolist() == ["D", "C", "B"]
    assert result.moved["immediate_successor"].tolist() == [True, False, False]


def test_the_order_is_by_start_not_by_finish():
    """After A (5), B (10) and C (1) both start Mon 9, D (1) after C on Tue 10; C and D finish long before B."""
    tasks = [lasting("A", 5), lasting("D", 1), lasting("C", 1), lasting("B", 10)]
    result = longer_task.recalculate_longer(snap(tasks, [*following("A", "B"), *following("A", "C", "D")]), "A", 5)
    assert result.moved["task_code"].tolist() == ["B", "C", "D"]


def test_the_float_shown_is_the_total_float_not_the_free_float():
    """A, B and C (1 each) run Mon 2 to Wed 4, X (5) ends Fri 6 and Z (1) waits for both until Mon 9.

    B and C have Thu and Fri, 2 days of total float; B has no free float, as C follows it at once.
    """
    tasks = [lasting("A", 1), lasting("B", 1), lasting("C", 1), lasting("X", 5), lasting("Z", 1)]
    plan = snap(tasks, [*following("A", "B", "C", "Z"), *following("X", "Z")])
    result = longer_task.recalculate_longer(plan, "A", 2)
    assert result.moved[["task_code", "float_before_d"]].values.tolist() == [["B", 2], ["C", 2]]


def test_the_total_float_is_in_days_of_the_calendar_of_the_task():
    """On C10, 10 h a day: A and B (1 day each) are on Mon 2 and Tue 3, X (5) ends Fri 6, Z (1) is on Mon 9.

    B has Wed, Thu and Fri: 30 h, 3 days of 10 h (3.75 days of 8 h).
    """
    tasks = [todo(code, clndr_id="C10", **hours(hr)) for code, hr in (("A", 10), ("B", 10), ("X", 50), ("Z", 10))]
    plan = snap(tasks, [*following("A", "B", "Z"), *following("X", "Z")])
    result = longer_task.recalculate_longer(plan, "A", 2)
    assert result.moved[["task_code", "float_before_d"]].values.tolist() == [["B", 3]]


def test_an_immediate_successor_is_one_by_any_type_of_link():
    """A (5) ends Fri 6, then Fri 13. F (2) finishes with A (FF); S (1) follows F and is linked to A start to start,
    which alone would not move it; N (1) follows F only."""
    tasks = [lasting("A", 5), lasting("F", 2), lasting("S", 1), lasting("N", 1)]
    links = [("A", "F", "FF", 0), ("A", "S", "SS", 0), *following("F", "S"), *following("F", "N")]
    moved = longer_task.recalculate_longer(snap(tasks, links), "A", 5).moved
    immediate = dict(zip(moved["task_code"], moved["immediate_successor"], strict=True))
    assert immediate == {"F": True, "N": False, "S": True}


def test_a_milestone_is_listed():
    """A (5) ends Fri 6, M with it, Z is on Mon 9. A, 5 days longer, ends Fri 13: M on Fri 13, Z on Mon 16."""
    tasks = [lasting("A", 5), todo("M", **FM), lasting("Z", 1)]
    assert effect(tasks, following("A", "M", "Z"), 5) == ({"M": 5, "Z": 5}, 5)


def test_a_level_of_effort_is_not_listed():
    """L spans A's start to Z's finish: it ends Fri 20 instead of Fri 13 and is left out, Z (5) is listed."""
    tasks = [lasting("A", 5), lasting("Z", 5), todo("L", task_type="TT_LOE")]
    assert effect(tasks, [*following("A", "Z"), ("A", "L", "SS", 0), ("Z", "L", "FF", 0)], 5) == ({"Z": 5}, 5)


def test_a_level_of_effort_does_not_pass_the_delay_on():
    """L spans A (5) and ends with it, Fri 6 then Fri 13; Y (1) and Z (1, mandatory start Wed 4) follow L alone.

    A level of effort drives nothing: Y does not move, and the date of Z stops nothing.
    """
    held = lasting("Z", 1, cstr_type="CS_MANDSTART", cstr_date="2026-03-04 08:00")
    tasks = [lasting("A", 5), lasting("L", 1, task_type="TT_LOE"), lasting("Y", 1), held]
    links = [("A", "L", "SS", 0), ("A", "L", "FF", 0), *following("L", "Y"), *following("L", "Z")]
    result = longer_task.recalculate_longer(snap(tasks, links), "A", 5)
    assert (days_later(result), result.held_by) == ({}, [])


# --- listed from 1 working day --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hours_of_a", "expected"),
    [(7, {}), (8, {"Z": 1}), (9, {"Z": 1.125})],
    ids=["7 hours later", "1 day later", "9 hours later"],
)
def test_a_task_is_listed_from_one_working_day_later(hours_of_a, expected):
    """X (5) ends Fri 6 and lets Z (1) run on Mon 9 until 17:00. A, 40 h longer, holds Z 7, 8 or 9 hours later.

    47 h end Mon 9 16:00, Z ends Tue 10 16:00; 48 h end Mon 9 17:00, Z ends Tue 10 17:00; 49 h end Tue 10 09:00, Z ends
    Wed 11 09:00. The project finish is Z's: it is later by the same hours, listed or not.
    """
    tasks = [lasting("X", 5), todo("A", **hours(hours_of_a)), lasting("Z", 1)]
    moved, project_finish_later_d = effect(tasks, [*following("X", "Z"), *following("A", "Z")], 5)
    assert moved == pytest.approx(expected, abs=0.01)
    assert project_finish_later_d == pytest.approx(hours_of_a / 8, abs=0.01)


def test_two_minutes_short_of_a_day_is_not_a_day():
    """Z (1) waits for X (5) until Mon 9. A (7 h 58 min), 40 h longer, ends Mon 9 16:58 and holds Z 7 h 58 min later."""
    tasks = [lasting("X", 5), todo("A", **hours(8 - 2 / 60)), lasting("Z", 1)]
    assert effect(tasks, [*following("X", "Z"), *following("A", "Z")], 5)[0] == {}


@pytest.mark.parametrize(("days", "expected"), [(4, ({}, 0)), (5, ({"Z": 1}, 1))])
def test_nobody_moves_up_to_the_free_float(days, expected):
    """A (1) is on Mon 2 and Z (1) waits for X (5) until Mon 9: 4 days of free float. 5 days longer, Z is on Tue 10."""
    tasks = [lasting("A", 1), lasting("X", 5), lasting("Z", 1)]
    links = [*following("A", "Z"), *following("X", "Z")]
    assert effect(tasks, links, days) == expected
    assert longer_task.recalculate_longer(snap(tasks, links), "A", days).free_float_d == 4


@pytest.mark.parametrize(("days", "left"), [(1, 3), (4, 0), (5, 0)])
def test_the_free_float_left_is_recalculated(days, left):
    """A (1) is on Mon 2 and Z (1) waits for X (5) until Mon 9: 4 days of free float, less the days longer."""
    tasks = [lasting("A", 1), lasting("X", 5), lasting("Z", 1)]
    plan = snap(tasks, [*following("A", "Z"), *following("X", "Z")])
    assert longer_task.recalculate_longer(plan, "A", days).free_float_left_d == left


def test_the_free_float_is_all_left_when_a_link_holds_the_finish_of_the_task():
    """X (10) holds the finish of A (5) on Fri 13 and Y (15) the start of Z on Mon 23: A has Mon 16 to Fri 20 free.

    5 days longer, A starts on Mon 2 and ends Fri 13 still: the 5 days of free float are all left.
    """
    tasks = [lasting("X", 10), lasting("Y", 15), lasting("A", 5), lasting("Z", 1)]
    plan = snap(tasks, [("X", "A", "FF", 0), *following("A", "Z"), *following("Y", "Z")])
    result = longer_task.recalculate_longer(plan, "A", 5)
    assert (result.free_float_d, result.free_float_left_d) == (5, 5)


def test_the_free_float_left_is_in_days_of_the_calendar_of_the_task():
    """A (20 h on C10, 10 h a day) ends Tue 3 and Y (12) holds Z until Wed 18: Wed 4 to Tue 17 free, 10 days of 10 h.

    3 days longer, A ends Fri 6: 7 days, 70 h, are left. They would read 8.75 in days of 8 h.
    """
    tasks = [todo("A", clndr_id="C10", **hours(20)), lasting("Y", 12), lasting("Z", 2)]
    result = longer_task.recalculate_longer(snap(tasks, [*following("A", "Z"), *following("Y", "Z")]), "A", 3)
    assert (result.free_float_d, result.free_float_left_d) == (10, 7)


# --- two calendars --------------------------------------------------------------------------------


def test_a_task_moves_in_days_of_its_own_calendar_and_the_project_in_days_of_its_own():
    """A (4, C8), 2 days longer, ends Mon 9 instead of Thu 5. Z (1) works 7 days a week: Fri 6, then Tue 10.

    Fri, Sat, Sun and Mon are 4 days of Z's week. Fri 6 16:00 to Tue 10 16:00 is 2 days of C8, the project's.
    """
    assert effect([lasting("A", 4), lasting("Z", 1, clndr_id="C7D")], following("A", "Z"), 2) == ({"Z": 4}, 2)


def test_the_project_finish_is_counted_on_the_calendar_of_the_project():
    """A (5, 7 days a week) ends Fri 6; 5 days longer, Wed 11. The project works on C8: Mon, Tue and Wed, 3 days."""
    assert effect([lasting("A", 5, clndr_id="C7D")], [], 5) == ({}, 3)


def test_the_days_added_are_days_of_the_calendar_of_the_task():
    """A (50 h on C10, 10 h a day) ends Fri 6; 5 days longer is 50 h more, to Fri 13: Z goes from Mon 9 to Mon 16.

    Days of 8 hours would end A on Thu 12 and put Z on Fri 13.
    """
    tasks = [todo("A", clndr_id="C10", **hours(50)), todo("Z", clndr_id="C10", **hours(10))]
    assert effect(tasks, following("A", "Z"), 5) == ({"Z": 5}, 5)


def test_a_holiday_is_not_a_day_later():
    """From Mon 9 March A (19) ends Thu 2 April and Z (1) is on Mon 6, Fri 3 being off. A, 5 days longer, ends Fri 10
    (Mon 6 to Fri 10): Z is on Mon 13, 5 days later."""
    tasks = [lasting("A", 19), lasting("Z", 1)]
    assert effect(tasks, following("A", "Z"), 5, data_date="2026-03-09 08:00") == ({"Z": 5}, 5)


# --- types of link, lag, work under way -----------------------------------------------------------


def test_a_start_to_start_successor_does_not_move():
    """B (5), start to start with 1 day of lag, runs Tue 3 to Mon 9 whatever A (5) lasts. A then ends Fri 13: the
    project finish goes from Mon 9 to Fri 13, 4 days."""
    assert effect([lasting("A", 5), lasting("B", 5)], [("A", "B", "SS", 8)], 5) == ({}, 4)


def test_a_finish_to_finish_successor_under_way_moves_with_its_remaining_start():
    """B, 5 days left, ends Fri 6. A (2), 5 days longer, ends Tue 10, and B cannot end before: its remaining work
    goes from Mon 2 - Fri 6 to Wed 4 - Tue 10, 2 days."""
    plan = snap([lasting("A", 2), active("B", **hours(40))], [("A", "B", "FF", 0)])
    result = longer_task.recalculate_longer(plan, "A", 5)
    assert (days_later(result), result.project_finish_later_d) == ({"B": 2}, 2)
    dates = result.moved[["start_before", "start_after", "finish_before", "finish_after"]].iloc[0].tolist()
    assert dates == [at("03-02 08:00"), at("03-04 08:00"), at("03-06 17:00"), at("03-10 17:00")]


def test_a_lag_is_kept_between_the_two_tasks():
    """A (5) ends Fri 6, 2 days of lag (Mon 9, Tue 10), Z (1) on Wed 11. A ends Fri 13: Z on Wed 18, 5 days later."""
    assert effect([lasting("A", 5), lasting("Z", 1)], [("A", "Z", "FS", 16)], 5) == ({"Z": 5}, 5)


def test_a_task_under_way_lasts_longer_from_its_remaining_duration():
    """A, 5 days left, ends Fri 6, then Fri 13: Z goes from Mon 9 to Mon 16."""
    assert effect([active("A", **hours(40)), lasting("Z", 1)], following("A", "Z"), 5) == ({"Z": 5}, 5)


# --- out of sequence: the scheduling option -------------------------------------------------------

WAITING_FOR_A = {"B": 5}  # B goes from Wed 4 to Wed 11


@pytest.mark.parametrize(
    ("retained", "override", "option", "moved"),
    [("Y", "N", "Retained Logic", WAITING_FOR_A), ("N", "Y", "Progress Override", {}),
     ("N", "N", "Actual Dates", WAITING_FOR_A)],
)  # fmt: skip
def test_work_out_of_sequence_follows_the_scheduling_option_of_the_file(retained, override, option, moved):
    """B started before A (2) was done, with 1 day left. A ends Tue 3, then Tue 10.

    Retained Logic and Actual Dates: the rest of B waits for A, Wed 4 then Wed 11, and the project ends with B, 5 days
    later. Progress Override: B goes on, on Mon 2 both times, and the project ends with A, Tue 3 then Tue 10: 5 days.
    """
    options = {"sched_retained_logic": retained, "sched_progress_override": override}
    plan = snap([lasting("A", 2), active("B", **hours(8))], following("A", "B"), sched=options)
    result = longer_task.recalculate_longer(plan, "A", 5)
    assert (result.scheduling_option, days_later(result), result.project_finish_later_d) == (option, moved, 5)


def test_a_complete_task_passes_the_delay_on_and_is_not_listed():
    """C was done before A (5), still open: Z (5) waits for A through C, from Mon 9 to Mon 16 (Retained Logic)."""
    plan = snap([lasting("A", 5), done("C"), lasting("Z", 5)], following("A", "C", "Z"))
    result = longer_task.recalculate_longer(plan, "A", 5)
    assert (days_later(result), result.scheduling_option) == ({"Z": 5}, "Retained Logic")
    assert result.moved["immediate_successor"].tolist() == [False]


def test_the_option_is_not_given_when_no_work_is_out_of_sequence():
    """B is under way and its predecessor C is complete: in sequence."""
    plan = snap([lasting("A", 2), done("C"), active("B")], following("C", "B"), sched={"sched_retained_logic": "Y"})
    assert longer_task.recalculate_longer(plan, "A", 5).scheduling_option == ""


# --- a date that stops the delay ------------------------------------------------------------------


def held_by_a_mandatory_start(*more_tasks: dict):
    held = lasting("Z", 5, cstr_type="CS_MANDSTART", cstr_date="2026-03-09 08:00")
    return snap([lasting("A", 5), held, lasting("Y", 1), *more_tasks], following("A", "Z", "Y"))


def test_a_mandatory_date_downstream_stops_the_delay():
    """Z starts Mon 9 whatever the logic. A (5) ends Fri 13; Z (5) still ends Fri 13 and Y (1) is on Mon 16."""
    result = longer_task.recalculate_longer(held_by_a_mandatory_start(), "A", 5)
    assert (days_later(result), result.project_finish_later_d) == ({}, 0)
    assert result.held_by == [("Z", "mandatory date")]


@pytest.mark.parametrize(("days", "expected"), [(4, []), (5, [("Z", "mandatory date")])])
def test_a_mandatory_date_the_delay_does_not_reach_is_not_named(days, expected):
    """A (1) is on Mon 2, C after it is complete, and Z starts Mon 9 whatever the logic: Tue 3 to Fri 6 are free.

    4 days longer, A ends Fri 6: the float takes the whole delay. 5 days longer, A ends Mon 9, past the date of Z.
    """
    held = lasting("Z", 5, cstr_type="CS_MANDSTART", cstr_date="2026-03-09 08:00")
    plan = snap([lasting("A", 1), done("C"), held], following("A", "C", "Z"))
    assert longer_task.recalculate_longer(plan, "A", days).held_by == expected


def held_on(code: str, day: str) -> dict:
    """A task of 1 day whose mandatory start is ``day``, a month-day of 2026."""
    return lasting(code, 1, cstr_type="CS_MANDSTART", cstr_date=f"2026-{day} 08:00")


@pytest.mark.parametrize(("days", "reached"), [(5, ["Z1"]), (15, ["Z1"]), (16, ["Z1", "Z2"])])
def test_of_two_mandatory_dates_only_the_one_reached_is_named(days, reached):
    """A (5) leads to Z1, held on Mon 9 March, and to Z2, held on Mon 30 March.

    5 days longer, A ends Fri 13, past Z1 only; 15 days longer, Fri 27, just before Z2; 16 days longer, Mon 30.
    """
    tasks = [lasting("A", 5), held_on("Z1", "03-09"), held_on("Z2", "03-30")]
    plan = snap(tasks, [*following("A", "Z1"), *following("A", "Z2")])
    held_by = longer_task.recalculate_longer(plan, "A", days).held_by
    assert held_by == [(code, "mandatory date") for code in reached]


@pytest.mark.parametrize(("days", "expected"), [(3, []), (4, [("Z", "mandatory date")])])
def test_the_lag_counts_in_what_reaches_a_mandatory_date(days, expected):
    """Z is held on Mon 16, 2 days of lag after A (5). 3 days longer, A ends Wed 11 and the lag Fri 13: in time.
    4 days longer, A ends Thu 12 and the lag Mon 16: past the date."""
    plan = snap([lasting("A", 5), held_on("Z", "03-16")], [("A", "Z", "FS", 16)])
    assert longer_task.recalculate_longer(plan, "A", days).held_by == expected


@pytest.mark.parametrize(("days", "expected"), [(1, []), (2, [("Z", "mandatory date")])])
def test_a_mandatory_finish_is_reached_through_a_finish_to_finish_link(days, expected):
    """Z (1) finishes on Mon 9 whatever the logic, and not before A (5). A, 1 day longer, ends Mon 9; 2, Tue 10."""
    held = lasting("Z", 1, cstr_type="CS_MANDFIN", cstr_date="2026-03-09 17:00")
    plan = snap([lasting("A", 5), held], [("A", "Z", "FF", 0)])
    assert longer_task.recalculate_longer(plan, "A", days).held_by == expected


@pytest.mark.parametrize(("days", "expected"), [(5, []), (6, [("Z", "mandatory date")])])
def test_a_mandatory_date_another_task_goes_past_already_is_named_once_this_one_goes_further(days, expected):
    """X (10) ends Fri 13, past the date of Z, Mon 9. A (5), 5 days longer, ends Fri 13 too: nothing changes for Z.
    6 days longer, A ends Mon 16 and pushes further."""
    tasks = [lasting("X", 10), lasting("A", 5), held_on("Z", "03-09")]
    plan = snap(tasks, [*following("X", "Z"), *following("A", "Z")])
    assert longer_task.recalculate_longer(plan, "A", days).held_by == expected


def test_an_expected_finish_downstream_stops_the_delay():
    """A (5), 3 days longer, ends Wed 11: Z starts Thu 12 instead of Mon 9 and still ends on its expected finish,
    Fri 13. Its finish does not move, so it is not listed."""
    tasks = [lasting("A", 5), lasting("Z", 5, expect_end_date="2026-03-13 17:00")]
    plan = snap(tasks, following("A", "Z"), sched={"sched_use_expect_end_flag": "Y"})
    result = longer_task.recalculate_longer(plan, "A", 3)
    assert (days_later(result), result.project_finish_later_d) == ({}, 0)
    assert result.held_by == [("Z", "expected finish")]


def test_a_mandatory_date_the_task_does_not_lead_to_stops_nothing():
    """U has a mandatory start and no link with A: Z (5) moves from Mon 9 to Mon 16, and no date is named."""
    elsewhere = lasting("U", 1, cstr_type="CS_MANDSTART", cstr_date="2026-03-04 08:00")
    result = longer_task.recalculate_longer(
        snap([lasting("A", 5), lasting("Z", 5), elsewhere], following("A", "Z")), "A", 5
    )
    assert (days_later(result), result.held_by) == ({"Z": 5}, [])


@pytest.mark.parametrize(("in_use", "expected"), [("Y", at("03-13 17:00")), ("N", None)])
def test_the_expected_finish_of_the_task_itself_is_given_when_it_is_in_force(in_use, expected):
    """A (5), expected finish Fri 13: with the option on, P6 ends it Fri 13 whatever its Remaining Duration, so the
    date is put aside. A goes from Fri 13 to Fri 20, or from Fri 6 to Fri 13 with the option off: 5 days each."""
    tasks = [lasting("A", 5, expect_end_date="2026-03-13 17:00"), lasting("Z", 5)]
    plan = snap(tasks, following("A", "Z"), sched={"sched_use_expect_end_flag": in_use})
    result = longer_task.recalculate_longer(plan, "A", 5)
    assert (result.expected_finish, days_later(result)) == (expected, {"Z": 5})


# --- the finish of the task itself ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("tasks", "links", "before", "after"),
    [
        ([lasting("A", 5), lasting("Z", 5)], following("A", "Z"), "03-06", "03-13"),
        ([lasting("A", 5, expect_end_date="2026-03-13 17:00")], [], "03-13", "03-20"),
        ([lasting("X", 10), lasting("A", 5)], [("X", "A", "FF", 0)], "03-13", "03-13"),
        ([lasting("X", 10), lasting("A", 8)], [("X", "A", "FF", 0)], "03-13", "03-18"),
        ([lasting("A", 5, cstr_type="CS_MANDFIN", cstr_date="2026-03-13 17:00")], [], "03-13", "03-13"),
        ([lasting("A", 5), lasting("Y", 15)], [], "03-06", "03-13"),
    ],
    ids=["free", "expected finish", "finish link", "finish link, in part", "mandatory finish", "with total float"],
)
def test_the_finish_of_the_task_itself_is_given_before_and_after(tasks, links, before, after):
    """5 days longer. Free: A (5) ends Fri 6, then Fri 13. Expected finish Fri 13, put aside: Fri 20. X (10) holds the
    finish on Fri 13: A (5) fits its 10 days before it, A (8) has 13 from Mon 2 and ends Wed 18. Mandatory: Fri 13.
    Total float: Y (15) ends the project on Fri 20, the late finish of A both times; its early finish is Fri 6, then 13.
    """
    result = longer_task.recalculate_longer(snap(tasks, links, sched={"sched_use_expect_end_flag": "Y"}), "A", 5)
    assert (result.task_finish_before, result.task_finish_after) == (at(f"{before} 17:00"), at(f"{after} 17:00"))


# --- the finish of the task itself is held --------------------------------------------------------


def test_a_task_held_by_a_finish_link_starts_earlier():
    """X (10) ends Fri 13 and A (5) may not end before: A runs Mon 9 to Fri 13, Z (5) Mon 16 to Fri 20.

    5 days longer, A runs Mon 2 to Fri 13: it starts 5 days earlier and nobody moves.
    """
    tasks = [lasting("X", 10), lasting("A", 5), lasting("Z", 5)]
    result = longer_task.recalculate_longer(snap(tasks, [("X", "A", "FF", 0), *following("A", "Z")]), "A", 5)
    assert (days_later(result), result.project_finish_later_d, result.starts_earlier_d) == ({}, 0, 5)


def test_a_task_held_by_a_finish_date_starts_earlier():
    """A (5), finish on or after Fri 13, runs Mon 9 to Fri 13; 5 days longer, Mon 2 to Fri 13."""
    held = lasting("A", 5, cstr_type="CS_MEOA", cstr_date="2026-03-13 17:00")
    result = longer_task.recalculate_longer(snap([held, lasting("Z", 5)], following("A", "Z")), "A", 5)
    assert (days_later(result), result.project_finish_later_d, result.starts_earlier_d) == ({}, 0, 5)


def test_the_task_held_by_its_own_mandatory_finish_is_not_named_as_stopping_the_delay():
    """P (5) ends Fri 6 and A (5), mandatory finish Fri 13, runs Mon 9 to Fri 13; 5 days longer, Mon 2 to Fri 13.

    A starts before P ends, as a mandatory date overrides the logic: the page says it starts earlier, and that is all.
    """
    held = lasting("A", 5, cstr_type="CS_MANDFIN", cstr_date="2026-03-13 17:00")
    plan = snap([lasting("P", 5), held, lasting("Z", 5)], following("P", "A", "Z"))
    result = longer_task.recalculate_longer(plan, "A", 5)
    assert (days_later(result), result.starts_earlier_d, result.held_by) == ({}, 5, [])


@pytest.mark.parametrize(
    "held",
    [lasting("A", 2, clndr_id="C7D"), active("A", act_start_date="2026-02-16 08:00", **hours(16))],
    ids=["7 days a week", "under way"],
)
def test_the_days_earlier_are_those_of_the_remaining_work_on_the_calendar_of_the_task(held):
    """X (15) ends Fri 20 March and A, 2 days left, may not end before: its remaining work is on Thu 19 and Fri 20.

    5 days longer, 7 days are left. 7 days a week, they start on Sat 14: 5 days of A's week, 4 of the project's. Under
    way since 16 February, on C8, they start on Thu 12, 5 days before Thu 19; the actual start does not move.
    """
    plan = snap([lasting("X", 15), held], [("X", "A", "FF", 0)])
    assert longer_task.recalculate_longer(plan, "A", 5).starts_earlier_d == 5


def test_a_task_whose_finish_is_free_starts_no_earlier():
    """A (5) starts on Mon 2, whatever it lasts."""
    plan = snap([lasting("A", 5), lasting("Z", 5)], following("A", "Z"))
    assert longer_task.recalculate_longer(plan, "A", 5).starts_earlier_d == 0


def test_the_project_can_finish_earlier():
    """X (10) holds the finish of A (5) on Fri 13, so A starts Mon 9 and B (20), start to start, with it: 19 days to
    Thu 2 April, Fri 3 off, the last on Mon 6 April. A, 5 days longer, starts Mon 2 and B ends Fri 27 March.

    Mon 30, Tue 31, Wed 1, Thu 2 and Mon 6: 5 days earlier, written -5.
    """
    tasks = [lasting("X", 10), lasting("A", 5), lasting("B", 20)]
    result = longer_task.recalculate_longer(snap(tasks, [("X", "A", "FF", 0), ("A", "B", "SS", 0)]), "A", 5)
    assert (days_later(result), result.project_finish_later_d, result.starts_earlier_d) == ({}, -5, 5)
    assert (result.finish_before, result.finish_after) == (at("04-06 17:00"), at("03-27 17:00"))


# --- the dates of the file ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start_of_z", "finish_of_z", "expected"),
    [("03-09", "03-13", 0), ("03-09", "03-16", 1), ("03-10", "03-13", 1), ("03-10", "03-16", 1)],
    ids=["the same", "another finish", "another start", "both others"],
)
def test_the_tasks_whose_dates_in_the_file_are_others_are_counted(start_of_z, finish_of_z, expected):
    """A (5) runs Mon 2 to Fri 6, Z (5) Mon 9 to Fri 13. The file holds no late date: only start and finish count,
    and a task with one of them different counts once."""
    tasks = [
        lasting("A", 5, early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00"),
        lasting("Z", 5, early_start_date=f"2026-{start_of_z} 08:00", early_end_date=f"2026-{finish_of_z} 17:00"),
    ]
    assert longer_task.recalculate_longer(snap(tasks, following("A", "Z")), "A", 5).tasks_dated_otherwise == expected


# --- the tasks for which the question is not offered ----------------------------------------------


@pytest.mark.parametrize(
    ("task", "reason"),
    [
        (done("A"), "This task is complete: it has no Remaining Duration to make longer."),
        (lasting("A", 5, task_type="TT_LOE"),
         "This task is a level of effort: its dates come from the tasks it is linked to."),
        (todo("A", **FM), "This task is a milestone: it has no duration."),
        (todo("A", **SM), "This task is a milestone: it has no duration."),
        (active("A", **hours(0)), "This task has no Remaining Duration left to make longer."),
        (lasting("A", 5, cstr_type="CS_ALAP"),
         "This task is As Late As Possible: made longer, it starts earlier instead of finishing later."),
        (lasting("A", 5, cstr_type2="CS_ALAP"),
         "This task is As Late As Possible: made longer, it starts earlier instead of finishing later."),
        (lasting("A", 5), ""),
        (active("A"), ""),
    ],
    ids=["complete", "level of effort", "finish milestone", "start milestone", "nothing left", "ALAP", "ALAP second",
         "not started", "under way"],
)  # fmt: skip
def test_why_the_question_is_not_offered(task, reason):
    """One sentence per case, and none for a task that can last longer."""
    assert longer_task.why_not_offered(snap([task, lasting("Z", 5)], following("A", "Z")), "A") == reason


# --- what it costs --------------------------------------------------------------------------------


def test_one_task_costs_one_recalculation_beyond_the_plan(monkeypatch):
    """A (5) on 8 hours a day, 5 days longer: one run with 40 h more on A alone, measured from the plan."""
    runs = []

    def recorded(snapshot, extra_hours=None, options=None, base=None):
        runs.append((extra_hours, base is not None))
        return cpm.schedule(snapshot, extra_hours, options, base)

    monkeypatch.setattr(longer_task, "schedule", recorded)
    longer_task.recalculate_longer(snap([lasting("A", 5), lasting("Z", 5)], following("A", "Z")), "A", 5)
    assert [run for run in runs if run[0]] == [({"A": 40}, True)]
