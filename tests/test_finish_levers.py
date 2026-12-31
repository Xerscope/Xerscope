"""Days each driving task, lag or date holds the finish: ``finish_levers``.

Definition of the expected values. Jan van den Berg, "Drag and Drag Cost: What Your Schedule Isn't Telling You"
(Substack, 2026): "Set the activity's remaining duration to zero, reschedule, and see how far the Project finish moves.
That movement is the drag." Wikipedia, "Critical path drag" (revision of 2026-11-03): "Critical path drag is the amount
of time that an activity or constraint on the critical path is adding to the project duration." The same test is made on
a lag (set to 0) and on a dated constraint (removed). A row that wins nothing is not listed.

Every expected value is a hand calculation, written in the test. Status date Monday 2026-03-02 08:00, tasks not started
unless said, lag of a link in days of 8 h. Two calendars of ``xerkit``:

- C7D, seven days of 8 h: day n ends on 2 March + (n - 1), so day 30 is 31 March;
- C8, Monday to Friday, 8 h, holiday Friday 3 April. Days counted from the status date: day 5 = 6 March, day 10 =
  13 March, 15 = 20 March, 20 = 27 March, 24 = 2 April, 25 = 6 April (the holiday is skipped), 30 = 13 April,
  35 = 20 April, 40 = 27 April.

"A 0-10" reads: A starts after 0 days of work and ends after 10. The days won are the difference between the last end
before and after the change.
"""

from __future__ import annotations

import random
from pathlib import Path

import pandas as pd
import pytest
from conftest import P6_CORPUS_HINT, missing
from xerkit import FM, active, clndr_data, done, hours, labour_assignment, snap, todo

from xerscope.analysis.schedule.cpm import Recalculation, schedule
from xerscope.analysis.schedule.recovery.driving_network import driving_network, is_only_way
from xerscope.analysis.schedule.recovery.finish_levers import critical_path_drags_wd, finish_levers
from xerscope.analysis.schedule.recovery.replay import days_won, plain_run, without_work
from xerscope.xer import load_snapshot

T = pd.Timestamp
COLUMNS = ["kind", "task_code", "task_name", "what", "pred_code", "size_d", "won_wd"]
EXPECTED_FINISH_ON = {"sched_use_expect_end_flag": "Y"}
RETAINED_LOGIC = {"sched_retained_logic": "Y", "sched_progress_override": "N"}
PROGRESS_OVERRIDE = {"sched_retained_logic": "N", "sched_progress_override": "Y"}
EIGHT_HOURS = [("08:00", "12:00"), ("13:00", "17:00")]
ONE_DAY_A_WEEK = {"day_hr_cnt": "8", "week_hr_cnt": "8"}
MONDAYS_ONLY = {
    "clndr_id": "77",
    "clndr_name": "Mondays 8h",
    "clndr_data": clndr_data(range(2, 3), EIGHT_HOURS),
    **ONE_DAY_A_WEEK,
}
SATURDAYS_ONLY = {
    "clndr_id": "79",
    "clndr_name": "Saturdays 8h",
    "clndr_data": clndr_data(range(7, 8), EIGHT_HOURS),
    **ONE_DAY_A_WEEK,
}


def work(code: str, days: float, **fields) -> dict:
    """A task not started, of ``days`` days of 8 h."""
    return todo(code, **hours(days * 8), **fields)


def link(predecessor: str, successor: str, link_type: str = "FS", lag_d: int = 0) -> tuple:
    return predecessor, successor, link_type, lag_d * 8


def seven_day_network(durations: dict[str, int], pairs: list[str]):
    """Finish-to-start network on the seven-day calendar, the project's calendar too: ``pairs`` like "AB"."""
    tasks = [work(code, days, clndr_id="C7D") for code, days in durations.items()]
    return snap(tasks, [link(*pair) for pair in pairs], project={"clndr_id": "C7D"})


def won_days(levers) -> dict[tuple[str, str], float]:
    """Days won by (kind, task) of every row of the table."""
    table = levers.table
    assert not table.duplicated(["kind", "task_code"]).any()  # a row lost in the dict would pass unseen
    return {(row.kind, row.task_code): row.won_wd for row in table.itertuples()}


def rows_of(levers, kind: str) -> pd.DataFrame:
    return levers.table[levers.table["kind"] == kind]


# Wikipedia's diagram: A 10, B 20, C 5, D 10, E 20 in a row; F (10), G (5) and H (15) beside them.
WIKIPEDIA_DURATIONS = {"A": 10, "B": 20, "C": 5, "D": 10, "E": 20, "F": 10, "G": 5, "H": 15}
WIKIPEDIA_LINKS = ["AB", "BC", "CD", "DE", "AF", "FD", "CG", "GE", "AH", "HE"]
# van den Berg's: "activity A (25 days) on one, B (15 days) followed by C (6 days) on the other. Both paths merge into D
# (10 days)."
VAN_DEN_BERG = ({"A": 25, "B": 15, "C": 6, "D": 10}, ["AD", "BC", "CD"])


@pytest.mark.oracle("standard")
def test_the_days_held_are_those_of_the_worked_example_of_wikipedia():
    """Published example. "Activities A and E have nothing in parallel and therefore have drags of 10 days and 20 days";
    "B has a duration of 20 and drag of 15 (equal to F's float), while C has a duration of only 5 days and thus drag of
    only 5"; D: "its drag is equal to 5, the float of G".

    By recalculation: the path A-B-C-D-E is 65 d, its last day 2 March + 64 = 5 May. A at 0: 55. B at 0: A-F-D-E = 50.
    C at 0: A-B-D-E = 60. D at 0: A-B-C-G-E = 60. E at 0: A-B-C-D = 45. F, G, H have float: not driving, not listed.
    """
    levers = finish_levers(seven_day_network(WIKIPEDIA_DURATIONS, WIKIPEDIA_LINKS))
    assert levers.finish == T("2026-05-05 16:00")
    assert won_days(levers) == {
        ("duration", "A"): 10,
        ("duration", "B"): 15,
        ("duration", "C"): 5,
        ("duration", "D"): 5,
        ("duration", "E"): 20,
    }
    assert levers.driving == {"duration": 5, "lag": 0, "constraint": 0}


@pytest.mark.oracle("standard")
def test_the_days_held_are_those_of_the_worked_example_of_van_den_berg():
    """Published example. "Drag of A: 35 − 31 = 4 days"; "Drag of D: 35 − 25 = 10 days"; "Drag cost of B and C: €0".
    Finish: day 35 of the seven-day calendar = 5 April. B and C (21 d beside A's 25) do not drive: 2 candidates."""
    levers = finish_levers(seven_day_network(*VAN_DEN_BERG))
    assert levers.finish == T("2026-04-05 16:00")
    assert won_days(levers) == {("duration", "A"): 4, ("duration", "D"): 10}
    assert levers.driving["duration"] == 2


@pytest.mark.oracle("standard")
def test_the_rows_come_most_days_first_then_by_activity_id():
    """Order of the rows on Wikipedia's example: E 20, B 15, A 10, then C and D, 5 each, by Activity ID."""
    levers = finish_levers(seven_day_network(WIKIPEDIA_DURATIONS, WIKIPEDIA_LINKS))
    assert list(levers.table["task_code"]) == ["E", "B", "A", "C", "D"]
    assert list(levers.table["won_wd"]) == [20, 15, 10, 5, 5]


@pytest.mark.oracle("standard")
def test_a_task_row_says_what_is_shortened_and_its_size():
    """The row of A in van den Berg's example: remaining duration 25 d, of which 4 hold the finish; no predecessor."""
    snapshot = seven_day_network(*VAN_DEN_BERG)
    table = finish_levers(snapshot).table
    assert list(table.columns) == COLUMNS
    row = table[table["task_code"] == "A"].iloc[0]
    assert (row["kind"], row["task_name"], row["what"]) == ("duration", "A", "Remaining duration")
    assert (row["size_d"], row["won_wd"]) == (25, 4)
    assert pd.isna(row["pred_code"]) or row["pred_code"] == ""


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("parallel_d", "won"), [(12, 3), (2, 5)])
def test_a_lag_holds_the_finish_up_to_the_parallel_work(parallel_d, won):
    """Equivalence class: lag > 0, with parallel work P that caps the days won (12 d) or not (2 d).
    A 0-5, lag 5 d, B 10-15: finish day 15. Without A, without B or without the lag, A-B is 10 d long: the finish is
    the later of day 10 and P's end. P 12 d: 15 - 12 = 3; P 2 d: 15 - 10 = 5. All three rows win the same."""
    tasks = [work("A", 5), work("B", 5), work("P", parallel_d)]
    levers = finish_levers(snap(tasks, [link("A", "B", lag_d=5)]))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("lag", "B"): won, ("duration", "A"): won, ("duration", "B"): won}
    assert levers.driving == {"duration": 2, "lag": 1, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_lag_row_names_its_link_and_its_size():
    """The row of a lag: the successor's Activity ID, the link type, the predecessor, and the lag of 5 d."""
    row = rows_of(finish_levers(snap([work("A", 5), work("B", 5)], [link("A", "B", lag_d=5)])), "lag").iloc[0]
    assert (row["task_code"], row["what"], row["pred_code"], row["size_d"]) == ("B", "Lag FS after", "A", 5)


@pytest.mark.oracle("property")
def test_of_two_links_of_one_pair_only_the_lag_that_drives_is_set_to_zero():
    """Decision table, two links A-B: FS lag 2 d (B from day 5 + 2 = 7) and SS lag 3 d (B from day 3). FS drives:
    B 7-12, finish day 12 = 17 March. B at 0: day 7, 5 won. A at 0: FS gives day 2, SS day 3 then holds B: 3-8, 4 won.
    FS lag at 0: B 5-10, 2 won. The SS lag does not drive: no candidate, no row."""
    links = [link("A", "B", "FS", 2), link("A", "B", "SS", 3)]
    levers = finish_levers(snap([work("A", 5), work("B", 5)], links))
    assert levers.finish == T("2026-03-17 17:00")
    assert won_days(levers) == {("duration", "B"): 5, ("duration", "A"): 4, ("lag", "B"): 2}
    assert list(rows_of(levers, "lag")["what"]) == ["Lag FS after"]
    assert levers.driving["lag"] == 1


@pytest.mark.oracle("property")
def test_a_negative_lag_is_no_candidate():
    """Boundary, lag below 0. A 0-5, FS lag -2 d, B 3-8. A at 0: B cannot start before the status date, 0-5, 3 won.
    B at 0: it sits at day 3, A still ends on day 5, 3 won. A lead brings the finish forward already: no lag row."""
    levers = finish_levers(snap([work("A", 5), work("B", 5)], [link("A", "B", lag_d=-2)]))
    assert levers.finish == T("2026-03-11 17:00")
    assert won_days(levers) == {("duration", "A"): 3, ("duration", "B"): 3}
    assert levers.driving["lag"] == 0


@pytest.mark.oracle("property")
def test_a_lag_of_zero_is_no_candidate():
    """Boundary, lag equal to 0. A 0-5, B 5-10: 5 won by each; a link without lag has nothing to take away."""
    levers = finish_levers(snap([work("A", 5), work("B", 5)], [link("A", "B")]))
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "B"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("constraint", "words"),
    [("CS_MSOA", "Start on or after"), ("CS_MSO", "Start on"), ("CS_MANDSTART", "Mandatory start")],
)
def test_a_start_constraint_that_drives_holds_the_days_after_the_logic(constraint, words):
    """Decision table, constraints on the start. A 0-10 (13 March). B starts on Wednesday 18 March 08:00 = after 12 days
    of work, 12-22, finish day 22 = 31 March. Constraint removed: B from Monday 16 March, 10-20, 2 won. B at 0: day 12,
    10 won. A at 0: B stays on its date, nothing won: no row."""
    tasks = [work("A", 10), work("B", 10, cstr_type=constraint, cstr_date="2026-03-18 08:00")]
    levers = finish_levers(snap(tasks, [link("A", "B")]))
    assert levers.finish == T("2026-03-31 17:00")
    assert won_days(levers) == {("duration", "B"): 10, ("constraint", "B"): 2}
    row = rows_of(levers, "constraint").iloc[0]
    assert row["what"] == f"{words} 2026-03-18"
    assert pd.isna(row["size_d"])
    assert levers.driving["constraint"] == 1


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("constraint", "words"), [("CS_MANDFIN", "Mandatory finish"), ("CS_MEOA", "Finish on or after")]
)
def test_a_finish_constraint_that_drives_holds_the_days_after_the_logic(constraint, words):
    """Decision table, constraints on the finish. By the logic A 0-10, B 10-20: 27 March. The date holds B's finish on
    Friday 10 April. From 30 March to 10 April: ten weekdays less the holiday of 3 April = 9 won without the constraint.
    B at 0, or A at 0: B still finishes on 10 April, nothing won: no row for a task. The date alone leads there, so that
    B needs no recalculation."""
    tasks = [work("A", 10), work("B", 10, cstr_type=constraint, cstr_date="2026-04-10 17:00")]
    snapshot = snap(tasks, [link("A", "B")])
    levers = finish_levers(snapshot)
    assert levers.finish == T("2026-04-10 17:00")
    assert won_days(levers) == {("constraint", "B"): 9}
    assert list(levers.table["what"]) == [f"{words} 2026-04-10"]
    network = driving_network(plain_run(snapshot))
    assert not is_only_way(network, network.duration_arc("B"))


@pytest.mark.oracle("property")
def test_a_constraint_that_does_not_drive_is_no_candidate_but_caps_what_a_task_wins():
    """Decision table, constraint date before the logic. A 0-10, B 10-20; B may start from 10 March = after 6 days of
    work. B at 0: 10 won. A at 0: B is then held at day 6, 6-16, 4 won. The date does not hold the finish today."""
    tasks = [work("A", 10), work("B", 10, cstr_type="CS_MSOA", cstr_date="2026-03-10 08:00")]
    levers = finish_levers(snap(tasks, [link("A", "B")]))
    assert won_days(levers) == {("duration", "B"): 10, ("duration", "A"): 4}
    assert levers.driving["constraint"] == 0


@pytest.mark.oracle("property")
def test_two_equal_chains_are_counted_but_not_listed():
    """Two parallel chains of the same length: A 0-5, B and C 5-15, D 15-20. B at 0: C still ends on day 15, nothing
    won, and the reverse. A and D are on both chains: 5 won each. Four tasks drive, two win."""
    links = [link("A", "B"), link("A", "C"), link("B", "D"), link("C", "D")]
    levers = finish_levers(snap([work("A", 5), work("B", 10), work("C", 10), work("D", 5)], links))
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "D"): 5}
    assert levers.driving["duration"] == 4


@pytest.mark.oracle("property")
def test_a_task_whose_shortening_lengthens_the_project_is_not_listed():
    """Links on the ends their type names. A 0-10, M 10-25; T (9 d) finishes with M (FF): 16-25; Z (5 d) starts with T
    (SS): 16-21. Finish day 25. A at 0: M 0-15, T 6-15, Z 6-11: day 15, 10 won. M at 0: T finishes on day 10, 1-10,
    Z 1-6: day 10, 15 won. T at 0: it sits on day 25, Z runs 25-30: 5 days lost, no row."""
    links = [link("A", "M"), link("M", "T", "FF"), link("T", "Z", "SS")]
    levers = finish_levers(snap([work("A", 10), work("M", 15), work("T", 9), work("Z", 5)], links))
    assert levers.finish == T("2026-04-06 17:00")
    assert won_days(levers) == {("duration", "M"): 15, ("duration", "A"): 10}


@pytest.mark.oracle("property")
def test_the_finish_can_be_that_of_a_milestone():
    """Partition: milestone in place of the project finish. A 0-10, milestone M at day 10 = 13 March 17:00; B 10-20
    comes after A but not before M. A at 0: M on day 0, 10 won. B does not lead to M."""
    tasks = [work("A", 10), work("B", 10), todo("M", **FM)]
    levers = finish_levers(snap(tasks, [link("A", "B"), link("A", "M")]), milestone="M")
    assert levers.finish == T("2026-03-13 17:00")
    assert won_days(levers) == {("duration", "A"): 10}
    assert levers.driving["duration"] == 1


@pytest.mark.oracle("property")
def test_a_resource_dependent_task_counts_its_longest_assignment():
    """Partition: duration given by the assignments. 80 h and 40 h at one unit an hour on a resource of the task's
    calendar: the longest ends after 10 d. Both taken away: 10 won, size 10 d."""
    snapshot = snap(
        [work("A", 10, task_type="TT_Rsrc")],
        resources=[
            {"rsrc_id": code, "rsrc_short_name": code, "rsrc_type": "RT_Labor", "clndr_id": "C8"}
            for code in ("R1", "R2")
        ],
        assign=[labour_assignment("A", "R1", 80), labour_assignment("A", "R2", 40)],
    )
    levers = finish_levers(snapshot)
    assert levers.finish == T("2026-03-13 17:00")
    assert won_days(levers) == {("duration", "A"): 10}
    assert list(levers.table["size_d"]) == [10]


@pytest.mark.oracle("property")
def test_a_task_under_an_expected_finish_counts_the_duration_that_finish_gives():
    """Expected finish in force. A has 10 d left but is expected to finish on 20 March 17:00: the calculation runs it
    15 d, 0-15; B 15-20. A at 0: B 0-5, 15 won, size 15 d. B at 0: 5 won."""
    tasks = [work("A", 10, expect_end_date="2026-03-20 17:00"), work("B", 5)]
    levers = finish_levers(snap(tasks, [link("A", "B")], sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-03-27 17:00")
    assert won_days(levers) == {("duration", "A"): 15, ("duration", "B"): 5}
    assert levers.table.set_index("task_code")["size_d"].to_dict() == {"A": 15, "B": 5}


@pytest.mark.oracle("property")
def test_a_complete_project_has_no_candidate():
    """Boundary: no open task. Nothing can be shortened: zero counts, an empty table with its columns."""
    snapshot = snap([done("A"), done("B")], [link("A", "B")])
    levers = finish_levers(snapshot)
    assert levers.finish == schedule(snapshot).finish
    assert levers.driving == {"duration": 0, "lag": 0, "constraint": 0}
    assert levers.table.empty
    assert list(levers.table.columns) == COLUMNS


@pytest.mark.oracle("property")
@pytest.mark.parametrize("milestone", ["NOPE", "A"])
def test_an_unknown_or_complete_milestone_is_refused(milestone):
    """Invalid partitions of ``milestone``: an Activity ID the update does not hold, and a complete task."""
    with pytest.raises(ValueError, match=f"^no open task {milestone} in this update$"):
        finish_levers(snap([done("A"), work("B", 5)], [link("A", "B")]), milestone=milestone)


def out_of_sequence(sched: dict):
    """A open (10 d), B complete although A comes before it, C (10 d) after B."""
    return snap([work("A", 10), done("B"), work("C", 10)], [link("A", "B"), link("B", "C")], sched=sched)


@pytest.mark.oracle("property")
def test_work_done_out_of_sequence_passes_on_its_open_predecessor_under_retained_logic():
    """Decision table, Retained Logic. C waits for A through the complete B: A 0-10, C 10-20, finish 27 March. A at 0:
    C 0-10, 10 won. C at 0: day 10, 10 won."""
    levers = finish_levers(out_of_sequence(RETAINED_LOGIC))
    assert levers.finish == T("2026-03-27 17:00")
    assert won_days(levers) == {("duration", "A"): 10, ("duration", "C"): 10}


@pytest.mark.oracle("property")
def test_work_done_out_of_sequence_holds_nothing_under_progress_override():
    """Decision table, Progress Override. C no longer waits: A and C both 0-10, finish 13 March. Either at 0 leaves the
    other on day 10: two candidates, no row."""
    levers = finish_levers(out_of_sequence(PROGRESS_OVERRIDE))
    assert levers.finish == T("2026-03-13 17:00")
    assert levers.table.empty
    assert levers.driving["duration"] == 2


@pytest.mark.oracle("property")
def test_an_expected_finish_holds_the_finish_and_leaves_the_start_to_the_logic():
    """A 0-10; B (10 d, expected finish 1 April 17:00 = day 23) 10-23; C (30 d) starts with B (SS): 10-40, finish
    27 April. A at 0: B 0-23, C 0-30, 10 won. C at 0: B's 1 April is the last end, 40 - 23 = 17 won. B at 0: C still
    starts after A, 10-40, nothing won: no row."""
    tasks = [work("A", 10), work("B", 10, expect_end_date="2026-04-01 17:00"), work("C", 30)]
    levers = finish_levers(snap(tasks, [link("A", "B"), link("B", "C", "SS")], sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-04-27 17:00")
    assert won_days(levers) == {("duration", "C"): 17, ("duration", "A"): 10}


@pytest.mark.oracle("property")
def test_work_under_way_is_held_by_a_finish_link_under_progress_override():
    """A 0-10; B under way, 2 d left, finishes 5 d after A (FF lag 5 d): day 15 = 20 March. A at 0: day 5, 10 won. Lag
    at 0: day 10, 5 won. B at 0: its finish still waits for A and the lag, nothing won: no row."""
    tasks = [work("A", 10), active("B", remain_drtn_hr_cnt="16")]
    levers = finish_levers(snap(tasks, [link("A", "B", "FF", 5)], sched=PROGRESS_OVERRIDE))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "A"): 10, ("lag", "B"): 5}


def work_that_waits_for_mondays():
    """A (2 d), then B, 8 h of a resource that works on Mondays only."""
    return snap(
        [work("A", 2), work("B", 1, task_type="TT_Rsrc")],
        [link("A", "B")],
        resources=[{"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": "77"}],
        assign=[labour_assignment("B", "R1", 8)],
        calendars=[MONDAYS_ONLY],
    )


@pytest.mark.oracle("property")
def test_work_that_waits_for_its_resource_is_still_held_by_the_task_before_it():
    """A ends on Tuesday 3 March; B's resource next works on Monday 9 March: finish 9 March 17:00 = day 6. A at 0: B on
    Monday 2 March, day 1, 5 won. B at 0: no work left sits where the resource next works, 9 March 08:00 = after 5 days,
    1 won."""
    levers = finish_levers(work_that_waits_for_mondays())
    assert levers.finish == T("2026-03-09 17:00")
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "B"): 1}


@pytest.mark.oracle("property")
def test_a_mandatory_finish_that_cannot_be_met_does_not_hold_the_finish():
    """B has 10 d left for a mandatory finish on 6 March 17:00, five days away: it runs 0-10, past its date; C 10-15,
    finish 20 March. B at 0: it sits on its date, day 5, C 5-10, 5 won. C at 0: 5 won. Without the constraint nothing
    moves: no row, and the date is not counted among what leads to the finish."""
    tasks = [work("B", 10, cstr_type="CS_MANDFIN", cstr_date="2026-03-06 17:00"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("B", "C")]))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "B"): 5, ("duration", "C"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_the_driving_tasks_placed_by_their_resources_are_counted():
    """Partition of the driving tasks: one of the two is resource-dependent; none in Wikipedia's example."""
    assert finish_levers(work_that_waits_for_mondays()).resource_dependent == 1
    assert finish_levers(seven_day_network(WIKIPEDIA_DURATIONS, WIKIPEDIA_LINKS)).resource_dependent == 0


SEEDS = range(40)


def random_network(seed: int, longest_lag_d: int = 2) -> tuple[list[dict], list[tuple]]:
    """Ten tasks of 1 to 10 d, each after one or two earlier ones: FS, SS or FF, lag 0 to ``longest_lag_d``. One task in
    five is complete whatever comes before it: work done out of sequence."""
    rnd = random.Random(seed)
    codes = [f"T{i}" for i in range(10)]
    tasks = [done(code) if rnd.random() < 0.2 and code != "T0" else work(code, rnd.randint(1, 10)) for code in codes]
    links = [
        link(predecessor, successor, rnd.choice(["FS", "SS", "FF"]), rnd.randint(0, longest_lag_d))
        for position, successor in enumerate(codes[1:], start=1)
        for predecessor in rnd.sample(codes[:position], k=min(position, rnd.randint(1, 2)))
    ]
    return tasks, links


def open_hours(tasks: list[dict]) -> dict[str, int]:
    return {task["task_code"]: int(task["remain_drtn_hr_cnt"]) for task in tasks if int(task["remain_drtn_hr_cnt"]) > 0}


def without_duration(tasks: list[dict], code: str) -> list[dict]:
    """The same tasks, the remaining duration of ``code`` at 0, as typed in P6 before a new calculation."""
    return [{**task, "remain_drtn_hr_cnt": "0"} if task["task_code"] == code else task for task in tasks]


@pytest.mark.oracle("property")
def test_the_days_won_are_those_of_the_schedule_typed_again_with_the_task_at_zero():
    """Metamorphic relation, 40 seeded networks: the network rebuilt with the remaining duration of a listed task at 0
    and recalculated finishes earlier by the days of its row."""
    compared, wrong = 0, {}
    for seed in SEEDS:
        tasks, links = random_network(seed)
        snapshot = snap(tasks, links, sched=RETAINED_LOGIC)
        finish = schedule(snapshot).finish
        for row in rows_of(finish_levers(snapshot), "duration").itertuples():
            rebuilt = schedule(snap(without_duration(tasks, row.task_code), links, sched=RETAINED_LOGIC)).finish
            won = snapshot.project_working_days(rebuilt, finish)
            compared += 1
            if row.won_wd != pytest.approx(won, abs=0.005):
                wrong[seed, row.task_code] = (row.won_wd, won)
    assert not wrong
    assert compared >= len(SEEDS)  # one listed task a network on average: the relation was really read


@pytest.mark.oracle("property")
def test_no_task_left_out_of_the_table_brings_the_finish_forward():
    """Metamorphic relation, same networks: an open task without a row, set to 0, never makes the finish earlier."""
    compared, missing = 0, {}
    for seed in SEEDS:
        tasks, links = random_network(seed)
        snapshot = snap(tasks, links, sched=RETAINED_LOGIC)
        base = schedule(snapshot)
        listed = set(rows_of(finish_levers(snapshot), "duration")["task_code"])
        for code, remaining_hr in open_hours(tasks).items():
            if code in listed:
                continue
            shortened = schedule(snapshot, extra_hours={code: -remaining_hr}, base=base).finish
            won = snapshot.project_working_days(shortened, base.finish)
            compared += 1
            if won > 0.005:
                missing[seed, code] = won
    assert not missing
    assert compared >= len(SEEDS)


@pytest.mark.oracle("property")
def test_only_the_tasks_every_driving_chain_passes_by_are_recalculated(monkeypatch):
    """Operation count, in place of a time limit. START (5 d), two equal chains of five tasks of 5 d, END (5 d): 12
    candidates, 2 of them on both chains. Forward passes: the plain schedule, the uncut run, then one per candidate that
    can win = 2 + 2 = 4, not 2 + 12."""
    chains = [[f"{side}{i}" for i in range(5)] for side in ("L", "R")]
    codes = ["START", *chains[0], *chains[1], "END"]
    links = [
        link(predecessor, successor)
        for chain in chains
        for predecessor, successor in zip(["START", *chain], [*chain, "END"], strict=True)
    ]
    snapshot = snap([work(code, 5) for code in codes], links)
    passes = []
    forward = Recalculation.forward

    def counted_forward(run):
        passes.append(run)
        return forward(run)

    monkeypatch.setattr(Recalculation, "forward", counted_forward)
    levers = finish_levers(snapshot)
    assert levers.driving["duration"] == 12
    assert won_days(levers) == {("duration", "START"): 5, ("duration", "END"): 5}
    assert len(passes) == 4


@pytest.mark.oracle("property")
def test_a_complete_task_that_ends_the_project_still_waits_for_the_open_one_before_it():
    """Retained Logic, work done out of sequence at the end of the project. A 0-10; B, complete, may not finish before
    2 d after A (FF lag 2 d): the project ends on day 12 = 17 March. A at 0: day 2, 10 won. Lag at 0: day 10, 2 won."""
    snapshot = snap([work("A", 10), done("B")], [link("A", "B", "FF", 2)], sched=RETAINED_LOGIC)
    levers = finish_levers(snapshot)
    assert levers.finish == T("2026-03-17 17:00")
    assert won_days(levers) == {("duration", "A"): 10, ("lag", "B"): 2}


@pytest.mark.oracle("property")
def test_a_mandatory_start_leaves_out_the_links_that_end_where_the_task_does():
    """A Mandatory Start replaces the logic. A 0-10; B (5 d) starts on 9 March 08:00 = after 5 days: 5-10; A-B is FF, on
    day 10 too; C (5 d) follows B: 10-15. B at 0: it sits on day 5 whatever A does, C 5-10; A ends on day 10: 5 won.
    Constraint removed: B is held by A's finish, 5-10 again, nothing won. A does not lead to the finish."""
    tasks = [work("A", 10), work("B", 5, cstr_type="CS_MANDSTART", cstr_date="2026-03-09 08:00"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("A", "B", "FF"), link("B", "C")]))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "B"): 5, ("duration", "C"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 1}


@pytest.mark.oracle("property")
def test_a_second_constraint_that_drives_holds_the_days_after_the_logic():
    """Partition: the date is in the second slot, the first one does not drive. As with the first slot: A 0-10,
    B from 18 March = after 12 days, 12-22. That date removed: B 10-20, 2 won. B at 0: 10 won."""
    second = {"cstr_type2": "CS_MSOA", "cstr_date2": "2026-03-18 08:00"}
    tasks = [work("A", 10), work("B", 10, cstr_type="CS_MSOB", cstr_date="2026-06-01 08:00", **second)]
    levers = finish_levers(snap(tasks, [link("A", "B")]))
    assert won_days(levers) == {("duration", "B"): 10, ("constraint", "B"): 2}
    assert list(rows_of(levers, "constraint")["what"]) == ["Start on or after 2026-03-18"]


@pytest.mark.oracle("property")
def test_a_start_pulled_by_its_finish_carries_the_chain_on():
    """A 0-10; B (5 d) finishes with A (FF): 5-10; C (10 d) starts with B (SS): 5-15; P 0-15 beside them. The way A, B's
    finish, B's start, C is as long as P: neither P nor A is the only way to the finish."""
    tasks = [work("A", 10), work("B", 5), work("C", 10), work("P", 15)]
    network = driving_network(plain_run(snap(tasks, [link("A", "B", "FF"), link("B", "C", "SS")])))
    assert network.open_tasks == ["A", "B", "C", "P"]
    assert [code for code in network.open_tasks if is_only_way(network, network.duration_arc(code))] == []


# --- resource-dependent work whose remaining duration is not that of its assignments ---


def on_its_resource(code: str, remaining_d: int, assigned_d: float, clndr_id: str = "C8", **fields) -> dict:
    """Arguments of ``snap`` for one resource-dependent task: its row, its assignment and its resource."""
    return {
        "task": work(code, remaining_d, task_type="TT_Rsrc", **fields),
        "resources": [{"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": clndr_id}],
        "assign": [labour_assignment(code, "R1", assigned_d * 8)],
    }


@pytest.mark.oracle("property")
@pytest.mark.parametrize("remaining_d", [5, 15])
def test_resource_work_under_a_mandatory_finish_it_cannot_meet_is_taken_away_whole(remaining_d):
    """Partition of the remaining duration, shorter or longer than the assignment of 10 d. The date, 6 March 17:00 = day
    5, less 5 or 15 d of remaining duration gives the status date: A runs its assignment 0-10, C (5 d) 10-15, finish
    20 March. A typed again at 0 h, no units left: it sits on its date, day 5, C 5-10: 5 won. C at 0: 5 won."""
    placed = on_its_resource("A", remaining_d, 10, cstr_type="CS_MANDFIN", cstr_date="2026-03-06 17:00")
    levers = finish_levers(snap([placed.pop("task"), work("C", 5)], [link("A", "C")], **placed))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "C"): 5}
    assert levers.table.set_index("task_code")["size_d"].to_dict() == {"A": 10, "C": 5}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("constraint", ["CS_MANDFIN", "CS_MEOA"])
def test_resource_work_that_starts_a_remaining_duration_before_its_date_is_taken_away_whole(constraint):
    """Decision table, dates on the finish of resource-dependent work. 10 April 17:00 = day 29, less the remaining
    duration of 5 d: A starts on day 24 and runs its assignment of 10 d, 24-34; C (5 d) 34-39, finish 24 April. A typed
    again at 0 h, no units left: day 29, C 29-34, 5 won. C at 0: 5 won. Date removed: A 0-10, C 10-15, 24 won."""
    placed = on_its_resource("A", 5, 10, cstr_type=constraint, cstr_date="2026-04-10 17:00")
    levers = finish_levers(snap([placed.pop("task"), work("C", 5)], [link("A", "C")], **placed))
    assert levers.finish == T("2026-04-24 17:00")
    assert won_days(levers) == {("constraint", "A"): 24, ("duration", "A"): 5, ("duration", "C"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 1}


@pytest.mark.oracle("property")
def test_the_start_a_finish_date_gives_to_resource_work_is_a_remaining_duration_before_it():
    """Same A and C with the same date, after P (21 d). The start the date gives, day 24, is after P's end: the date
    holds A, P does not lead to the finish. Date removed: A 21-31, C 31-36, 3 won. A at 0: day 29, 5 won. C: 5 won."""
    placed = on_its_resource("A", 5, 10, cstr_type="CS_MEOA", cstr_date="2026-04-10 17:00")
    tasks = [work("P", 21), placed.pop("task"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("P", "A"), link("A", "C")], **placed))
    assert levers.finish == T("2026-04-24 17:00")
    assert won_days(levers) == {("constraint", "A"): 3, ("duration", "A"): 5, ("duration", "C"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 1}


@pytest.mark.oracle("property")
def test_resource_work_that_opens_when_its_task_calendar_is_closed_still_leads_to_the_finish():
    """Boundary: B alone, 8 h of a resource that works on Saturdays, on a task calendar of weekdays. It is the only
    open task: whatever finish is read, it leads to it, and the sentence on resource-dependent work is due."""
    placed = on_its_resource("B", 1, 1, clndr_id="79")
    levers = finish_levers(snap([placed.pop("task")], calendars=[SATURDAYS_ONLY], **placed))
    assert levers.driving["duration"] == 1
    assert levers.resource_dependent == 1


@pytest.mark.oracle("property")
def test_resource_work_under_an_expected_finish_has_the_size_that_finish_gives():
    """Expected finish in force on resource-dependent work: 20 March 17:00 = day 15, for 10 d of units. The assignment
    runs 0-15, size 15 d. Taken away with the expected finish: day 0, 15 won."""
    placed = on_its_resource("A", 10, 10, expect_end_date="2026-03-20 17:00")
    levers = finish_levers(snap([placed.pop("task")], sched=EXPECTED_FINISH_ON, **placed))
    assert levers.table[["task_code", "size_d", "won_wd"]].values.tolist() == [["A", 15, 15]]


@pytest.mark.oracle("property")
def test_an_assignment_without_a_rate_is_taken_away_too():
    """Partition: an assignment at 0 unit an hour lasts from its remaining start, 2 March 08:00, to its remaining
    finish, 13 March 17:00: 10 d (``Recalculation._assignment_from_row``). A 0-10; taken away, 10 won, size 10 d."""
    placed = on_its_resource("A", 10, 10)
    window = {"remain_qty_per_hr": "0", "restart_date": "2026-03-02 08:00", "reend_date": "2026-03-13 17:00"}
    placed["assign"][0] |= window
    levers = finish_levers(snap([placed.pop("task")], **placed))
    assert levers.finish == T("2026-03-13 17:00")
    assert levers.table[["task_code", "size_d", "won_wd"]].values.tolist() == [["A", 10, 10]]


@pytest.mark.oracle("property")
def test_resource_work_that_does_not_lead_to_the_finish_is_not_counted():
    """A 0-9 = 12 March. B, 8 h of a resource that works on Mondays only, 0-1: it leads to nothing."""
    placed = on_its_resource("B", 1, 1, clndr_id="77")
    levers = finish_levers(snap([work("A", 9), placed.pop("task")], calendars=[MONDAYS_ONLY], **placed))
    assert levers.finish == T("2026-03-12 17:00")
    assert levers.resource_dependent == 0


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("other_d", "won"), [(1, 15), (13, 3)])
def test_a_finish_link_that_leads_to_an_earlier_start_does_not_hold_resource_work(other_d, won):
    """B, 8 h of a resource that works on Mondays only, waits for A (12 d, FS) and for D (FF). A 0-12, 17 March: B on
    Monday 23 March, day 16. D ends on day 1, or on day 13 = 18 March, after A: the Monday before that is 16 March, a
    start before A's end. D does not lead to the finish. A at 0: B on Monday 2 March, day 1, 15 won; or on 16 March,
    day 11, and D's day 13 is the last end, 3 won. B at 0: it sits on 23 March 08:00 = after 15 days, 1 won."""
    placed = on_its_resource("B", 1, 1, clndr_id="77")
    links = [link("A", "B"), link("D", "B", "FF")]
    tasks = [work("A", 12), work("D", other_d), placed.pop("task")]
    levers = finish_levers(snap(tasks, links, calendars=[MONDAYS_ONLY], **placed))
    assert levers.finish == T("2026-03-23 17:00")
    assert won_days(levers) == {("duration", "A"): won, ("duration", "B"): 1}
    assert levers.driving["duration"] == 2


@pytest.mark.oracle("property")
def test_a_finish_link_gives_resource_work_its_start_and_the_work_can_end_later():
    """A, 5.5 d, ends on Monday 9 March 12:00; B finishes with it (FF), 12 h of a resource that works seven days from
    08:00 to 16:00, on a task calendar of weekdays. Counted back from Monday 12:00: 4 h on Monday, 8 h on Sunday; B
    cannot start on a Sunday, so it runs 8 h on Monday and 4 h on Tuesday 10 March, until 12:00, past A. A at 0: B on
    Monday 2 and Tuesday 3 March until 12:00, 5 won. B at 0: it ends with A, Monday 12:00, 1 won."""
    placed = on_its_resource("B", 1, 1.5, clndr_id="C7D")
    levers = finish_levers(snap([work("A", 5.5), placed.pop("task")], [link("A", "B", "FF")], **placed))
    assert levers.finish == T("2026-03-10 12:00")
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "B"): 1}
    assert levers.driving["duration"] == 2


# --- what gives an end its date, and what does not ---


@pytest.mark.oracle("property")
def test_a_task_before_an_expected_finish_does_not_lead_to_the_finish():
    """A 0-10; B (10 d, expected finish 1 April 17:00 = day 23) 10-23; C (5 d) 23-28, finish 9 April. B finishes on
    1 April whatever A lasts: two driving tasks, B and C. B at 0, its expected finish dropped: day 10, C 10-15, 13 won.
    C at 0: 5 won."""
    tasks = [work("A", 10), work("B", 10, expect_end_date="2026-04-01 17:00"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("A", "B"), link("B", "C")], sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-04-09 17:00")
    assert won_days(levers) == {("duration", "B"): 13, ("duration", "C"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_lag_and_a_constraint_before_an_expected_finish_do_not_lead_to_the_finish():
    """Same B and C, as counts: A (5 d) starts on 4 March 08:00 = after 2 days by its constraint, B after a lag of 3 d,
    2 + 5 + 3 = day 10. Neither the date nor the lag moves B's finish."""
    tasks = [
        work("A", 5, cstr_type="CS_MSOA", cstr_date="2026-03-04 08:00"),
        work("B", 10, expect_end_date="2026-04-01 17:00"),
        work("C", 5),
    ]
    links = [link("A", "B", lag_d=3), link("B", "C")]
    levers = finish_levers(snap(tasks, links, sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-04-09 17:00")
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_date_on_the_finish_does_not_count_under_an_expected_finish():
    """A 0-10; B (5 d) is expected on 6 March = day 5, before it can start: it is given no work left on day 10, finish
    of the project. The expected finish drops B's Finish on or after 10 April, which holds nothing. A at 0: B 0-5, ends
    on 6 March = day 5, 5 won."""
    date = {"cstr_type": "CS_MEOA", "cstr_date": "2026-04-10 17:00"}
    tasks = [work("A", 10), work("B", 5, expect_end_date="2026-03-06 17:00", **date)]
    levers = finish_levers(snap(tasks, [link("A", "B")], sched=EXPECTED_FINISH_ON))
    assert won_days(levers) == {("duration", "A"): 5}
    assert levers.driving == {"duration": 1, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_milestone_waits_for_its_expected_finish():
    """A 0-5; finish milestone M is expected on 16 March 17:00 = day 11; C (5 d) 11-16, finish 23 March. A does not lead
    to it. C at 0: 5 won."""
    tasks = [work("A", 5), todo("M", expect_end_date="2026-03-16 17:00", **FM), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("A", "M"), link("M", "C")], sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-03-23 17:00")
    assert won_days(levers) == {("duration", "C"): 5}
    assert levers.driving == {"duration": 1, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_milestone_with_hours_written_on_it_is_no_candidate():
    """Invalid partition: a file that gives a milestone 8 h left. It has no duration to take away: A 0-5 is the only
    task with work left, 5 won."""
    levers = finish_levers(snap([work("A", 5), todo("M", **{**FM, **hours(8)})], [link("A", "M")]))
    assert levers.finish == T("2026-03-06 17:00")
    assert won_days(levers) == {("duration", "A"): 5}
    assert levers.driving["duration"] == 1


@pytest.mark.oracle("property")
def test_suspended_work_waits_for_its_resume_date():
    """A 0-5; B, under way and suspended, resumes on 16 March 08:00 = after 10 days with 5 d left: 10-15, finish
    20 March. A does not lead to it. B at 0: the finish is the later of A's day 5 and B's day 10, 5 won."""
    suspended = {"suspend_date": "2026-02-24 17:00", "resume_date": "2026-03-16 08:00"}
    tasks = [work("A", 5), active("B", remain_drtn_hr_cnt="40", **suspended)]
    levers = finish_levers(snap(tasks, [link("A", "B")]))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "B"): 5}
    assert levers.driving == {"duration": 1, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("other_projects", "finish", "won"),
    [
        ("SD_Both", "2026-03-20 17:00", {("duration", "B"): 5}),
        ("SD_None", "2026-03-13 17:00", {("duration", "A"): 5, ("duration", "B"): 5}),
    ],
)
def test_the_early_date_of_another_project_holds_only_when_the_option_reads_it(other_projects, finish, won):
    """Decision table, "Ignore relationships to and from other projects" off or on. A 0-5, B (5 d) after it, its
    external early start on 16 March 08:00 = after 10 days. Read: B 10-15, A does not lead to it, 5 won by B. Ignored:
    B 5-10, 5 won by each."""
    tasks = [work("A", 5), work("B", 5, external_early_start_date="2026-03-16 08:00")]
    levers = finish_levers(snap(tasks, [link("A", "B")], sched={"sched_outer_depend_type": other_projects}))
    assert levers.finish == T(finish)
    assert won_days(levers) == won
    assert levers.driving == {"duration": len(won), "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_constraint_on_work_under_way_holds_nothing():
    """A 0-5; B, under way, 5 d left, waits for A under Retained Logic: 5-10, finish 13 March. Its Start on or after
    10 April no longer applies: it has started. A and B at 0: 5 won each."""
    tasks = [work("A", 5), active("B", cstr_type="CS_MSOA", cstr_date="2026-04-10 08:00")]
    levers = finish_levers(snap(tasks, [link("A", "B")], sched=RETAINED_LOGIC))
    assert levers.finish == T("2026-03-13 17:00")
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "B"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_work_under_way_does_not_wait_for_a_start_link_under_progress_override():
    """A 0-10; B, under way, 20 d left, goes on whatever A does: 0-20, finish 27 March. One driving task. B at 0: A's
    day 10 is the last end, 10 won."""
    tasks = [work("A", 10), active("B", remain_drtn_hr_cnt="160")]
    levers = finish_levers(snap(tasks, [link("A", "B")], sched=PROGRESS_OVERRIDE))
    assert levers.finish == T("2026-03-27 17:00")
    assert won_days(levers) == {("duration", "B"): 10}
    assert levers.driving["duration"] == 1


@pytest.mark.oracle("property")
def test_a_start_to_finish_link_from_work_under_way_holds_nothing_under_progress_override():
    """A, under way, 2 d left: 0-2. B (3 d) 0-3, finish 4 March: the SF lag of 10 d is counted from a start that is an
    actual, and binds nothing. One driving task, no lag. B at 0: A's day 2, 1 won."""
    tasks = [active("A", remain_drtn_hr_cnt="16"), work("B", 3)]
    levers = finish_levers(snap(tasks, [link("A", "B", "SF", 10)], sched=PROGRESS_OVERRIDE))
    assert levers.finish == T("2026-03-04 17:00")
    assert won_days(levers) == {("duration", "B"): 1}
    assert levers.driving == {"duration": 1, "lag": 0, "constraint": 0}


# --- lags with a complete task at one end ---


@pytest.mark.oracle("property")
@pytest.mark.parametrize("progress", [RETAINED_LOGIC, PROGRESS_OVERRIDE])
def test_a_lag_after_a_complete_task_holds_the_finish_while_it_runs(progress):
    """Drying time, both ways to schedule progress. A finished on Friday 13 February; B (5 d) waits 20 d after it, of
    which ten weekdays, 16 to 27 February, have gone by: 10 d are left. B 10-15, finish 20 March. Lag at 0: B 0-5, 10
    won, size 20 d. B at 0: 5 won."""
    levers = finish_levers(snap([done("A"), work("B", 5)], [link("A", "B", lag_d=20)], sched=progress))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("lag", "B"): 10, ("duration", "B"): 5}
    assert levers.driving == {"duration": 1, "lag": 1, "constraint": 0}
    lag = rows_of(levers, "lag").iloc[0]
    assert (lag["what"], lag["pred_code"], lag["size_d"]) == ("Lag FS after", "A", 20)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("lag_d", "finish", "won"), [(10, "2026-03-06", {}), (11, "2026-03-09", {("lag", "B"): 1})])
def test_a_lag_that_has_run_out_since_a_complete_task_is_not_counted(lag_d, finish, won):
    """Boundary: ten weekdays have gone by since A finished. Lag of 10 d: nothing left, B 0-5, finish 6 March, no lag
    leads to it. Lag of 11 d: 1 d left, B 1-6, finish 9 March, 1 won."""
    levers = finish_levers(snap([done("A"), work("B", 5)], [link("A", "B", lag_d=lag_d)], sched=RETAINED_LOGIC))
    assert levers.finish == T(f"{finish} 17:00")
    assert won_days(levers) == {("duration", "B"): 5, **won}
    assert levers.driving["lag"] == len(won)


@pytest.mark.oracle("property")
def test_a_lag_into_a_complete_task_passes_through_it_under_retained_logic():
    """Work done out of sequence. A 0-10; B, complete, passes on A's end and the lag of 2 d: day 12; C (5 d) 12-17,
    finish 24 March. Lag at 0: C 10-15, 2 won. A at 0: C 2-7, 10 won. C at 0: 5 won."""
    links = [link("A", "B", lag_d=2), link("B", "C")]
    levers = finish_levers(snap([work("A", 10), done("B"), work("C", 5)], links, sched=RETAINED_LOGIC))
    assert levers.finish == T("2026-03-24 17:00")
    assert won_days(levers) == {("duration", "A"): 10, ("duration", "C"): 5, ("lag", "B"): 2}


@pytest.mark.oracle("property")
def test_a_complete_task_passes_on_the_latest_of_its_open_predecessors_only():
    """Retained Logic. A 0-10 and D 0-3 come before B, complete; C (5 d) after B: 10-15. D does not lead to the finish:
    two driving tasks. A at 0: C waits for D, 3-8, 7 won. C at 0: 5 won."""
    tasks = [work("A", 10), work("D", 3), done("B"), work("C", 5)]
    links = [link("A", "B"), link("D", "B"), link("B", "C")]
    levers = finish_levers(snap(tasks, links, sched=RETAINED_LOGIC))
    assert won_days(levers) == {("duration", "A"): 7, ("duration", "C"): 5}
    assert levers.driving["duration"] == 2


@pytest.mark.oracle("property")
def test_a_lag_that_runs_over_a_weekend_holds_the_finish_of_a_project_that_works_seven_days():
    """Two calendars. A 0-5 on weekdays, until Friday 6 March 17:00; milestone M, on the seven-day calendar of the
    project, 8 h later: Saturday 7 March 16:00. No working minute of A's calendar lies between the two, but M alone is
    the last end. Lag at 0: Friday, 1 won. A at 0: M on Monday 2 March 16:00, five days before Saturday, 5 won."""
    tasks = [work("A", 5), todo("M", clndr_id="C7D", **FM)]
    levers = finish_levers(snap(tasks, [link("A", "M", lag_d=1)], project={"clndr_id": "C7D"}))
    assert levers.finish == T("2026-03-07 16:00")
    assert won_days(levers) == {("duration", "A"): 5, ("lag", "M"): 1}


@pytest.mark.oracle("property")
def test_a_lag_between_two_complete_tasks_holds_nothing():
    """A 0-10; B and C, complete, pass A's end on; the lag of 20 d between them is not read ("between two finished
    activities only the carried date passes", ``Recalculation.pred_bounds``). D (5 d) 10-15, finish 20 March."""
    tasks = [work("A", 10), done("B"), done("C"), work("D", 5)]
    links = [link("A", "B"), link("B", "C", lag_d=20), link("C", "D")]
    levers = finish_levers(snap(tasks, links, sched=RETAINED_LOGIC))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "A"): 10, ("duration", "D"): 5}
    assert levers.driving["lag"] == 0


@pytest.mark.oracle("property")
def test_a_lag_after_a_complete_task_beside_an_equal_chain_is_not_the_only_way():
    """A, complete, FS lag 15 d of which 5 are left, B (5 d) 5-10; P (10 d) 0-10 beside them. Taking the lag away leaves
    P on day 10: counted, not listed. Two ways lead to the finish, one from the status date that A passes on: neither
    the lag nor P is the only one."""
    snapshot = snap([done("A"), work("B", 5), work("P", 10)], [link("A", "B", lag_d=15)], sched=RETAINED_LOGIC)
    levers = finish_levers(snapshot)
    assert levers.finish == T("2026-03-13 17:00")
    assert levers.table.empty
    assert levers.driving == {"duration": 2, "lag": 1, "constraint": 0}
    network = driving_network(plain_run(snapshot))
    assert not is_only_way(network, network.lags["A", "B", "FS"])
    assert not is_only_way(network, network.duration_arc("P"))


@pytest.mark.oracle("property")
@pytest.mark.parametrize("progress", [RETAINED_LOGIC, PROGRESS_OVERRIDE])
def test_the_days_won_by_a_lag_are_those_of_the_schedule_typed_again_with_the_lag_at_zero(progress):
    """Metamorphic relation, ten seeded networks with lags up to 14 d, longer than the time gone by since the complete
    tasks: each lag above 0, set to 0 in the file, brings the finish forward by the days of its row; no row, no day."""
    listed, wrong = 0, {}
    for seed in SEEDS[:10]:
        tasks, links = random_network(seed, longest_lag_d=14)
        snapshot = snap(tasks, links, sched=progress)
        finish = schedule(snapshot).finish
        rows = rows_of(finish_levers(snapshot), "lag")
        shown = {(row.pred_code, row.task_code, row.what.split()[1]): row.won_wd for row in rows.itertuples()}
        listed += len(shown)
        for position, (predecessor, successor, link_type, lag_hr) in enumerate(links):
            if not lag_hr:
                continue
            retyped = [*links[:position], (predecessor, successor, link_type, 0), *links[position + 1 :]]
            won = max(0.0, snapshot.project_working_days(schedule(snap(tasks, retyped, sched=progress)).finish, finish))
            if shown.get((predecessor, successor, link_type), 0.0) != pytest.approx(won, abs=0.005):
                wrong[seed, predecessor, successor, link_type] = (shown.get((predecessor, successor, link_type)), won)
    assert not wrong
    assert listed >= 10


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("task_type", "words"), [("TT_LOE", "Level of effort"), ("TT_WBS", "WBS summary")])
def test_a_task_that_spans_others_is_refused_as_what_it_is(task_type, words):
    """Invalid partitions of ``milestone``: the update holds an open level of effort or WBS summary, whose finish is
    that of others."""
    tasks = [work("A", 10), work("L", 10, task_type=task_type)]
    with pytest.raises(ValueError, match=f"^L is of type {words}: it takes its finish from the tasks it spans"):
        finish_levers(snap(tasks, [link("A", "L", "SS"), link("A", "L", "FF")]), milestone="L")


@pytest.mark.oracle("property")
def test_a_milestone_that_is_as_late_as_possible_is_refused():
    """Invalid partition of ``milestone``. A 0-5, finish milestone M after it, As Late As Possible, P 0-20 beside them:
    M is on day 5 by its predecessors, and on day 20 = 27 March, the project finish, where the calculation puts it. A at
    0 moves neither the 20 d of P nor M: no days to give. The project finish itself can still be read: P holds it."""
    tasks = [work("A", 5), work("P", 20), todo("M", cstr_type="CS_ALAP", **FM)]
    snapshot = snap(tasks, [link("A", "M")])
    assert schedule(snapshot).frame.at["M", "ef"] == T("2026-03-27 17:00")
    with pytest.raises(ValueError, match="^M is As Late As Possible: it takes its finish from what comes after it"):
        finish_levers(snapshot, milestone="M")
    assert won_days(finish_levers(snapshot)) == {("duration", "P"): 15}


# --- an expected finish that a finish link puts aside ---


@pytest.mark.oracle("property")
def test_an_expected_finish_put_aside_by_a_link_is_counted_since_a_task_before_it_can_win_days():
    """A 0-10; B (12 d, expected finish 4 March = day 3) finishes with A (FF). Day 10 is later than day 3: B keeps its
    12 d, 0-12, finish 17 March, and A does not lead to it. A typed at 0: B is expected on day 3, 4 March, 9 won; that
    row is missing, hence the count. B at 0: A's day 10, 2 won."""
    tasks = [work("A", 10), work("B", 12, expect_end_date="2026-03-04 17:00")]
    links = [link("A", "B", "FF")]
    levers = finish_levers(snap(tasks, links, sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-03-17 17:00")
    assert won_days(levers) == {("duration", "B"): 2}
    typed_again = schedule(snap(without_duration(tasks, "A"), links, sched=EXPECTED_FINISH_ON))
    assert typed_again.finish == T("2026-03-04 17:00")
    assert levers.expected_finish_put_aside == 1


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("link_type", "expected", "option", "version"),
    [
        ("FF", "2026-03-20 17:00", "Y", "23.12"),
        ("FF", "2026-03-04 17:00", "N", "23.12"),
        ("FF", "", "Y", "23.12"),
        ("FS", "2026-03-04 17:00", "Y", "26.8"),
    ],
)
def test_an_expected_finish_that_no_link_puts_aside_is_not_counted(link_type, expected, option, version):
    """Decision table on the same A and B: an expected finish later than the link (day 15), which applies; the option
    off; no expected finish; and an FS link in a file of P6 26, where a date before the start is ignored. In the last
    three B's finish depends on what the network holds alone: nothing is missing, nothing is said."""
    tasks = [work("A", 10), work("B", 12, expect_end_date=expected)]
    snapshot = snap(
        tasks,
        [link("A", "B", link_type)],
        sched={"sched_use_expect_end_flag": option},
        header=f"{version}\t2026-03-02",
    )
    assert finish_levers(snapshot).expected_finish_put_aside == 0


# --- resource work placed on its task calendar ---


@pytest.mark.oracle("property")
def test_resource_work_placed_on_its_task_calendar_stays_on_it_when_taken_away():
    """Partition: B (3 d) is resource-dependent, but its assignment has neither a rate nor remaining dates: it runs on
    the task calendar. A 0-2, B 2-5, C (5 d) 5-10, finish 13 March. B typed at 0: day 2, C 2-7, 3 won; its resource,
    which works on Mondays only, does not come into it. A at 0: 2 won, C: 5 won."""
    placed = on_its_resource("B", 3, 0, clndr_id="77")
    placed["assign"][0]["remain_qty_per_hr"] = "0"
    tasks = [work("A", 2), placed.pop("task"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("A", "B"), link("B", "C")], calendars=[MONDAYS_ONLY], **placed))
    assert levers.finish == T("2026-03-13 17:00")
    assert won_days(levers) == {("duration", "A"): 2, ("duration", "B"): 3, ("duration", "C"): 5}
    assert levers.resource_dependent == 0


# --- dates the forward pass does not apply, bounds that are equal ---


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("constraint", "date"), [("CS_MANDFIN", "2026-03-13 17:00"), ("CS_MANDSTART", "2026-04-10 08:00")]
)
def test_a_mandatory_date_on_work_under_way_holds_nothing(constraint, date):
    """Decision table, mandatory dates on work that has started. A 0-5; B, under way, 5 d left, waits for A under
    Retained Logic: 5-10, finish 13 March, the Mandatory Finish's own date or before the Mandatory Start's. The link
    holds B, not the date: A and B at 0, 5 won each, no date."""
    tasks = [work("A", 5), active("B", cstr_type=constraint, cstr_date=date)]
    levers = finish_levers(snap(tasks, [link("A", "B")], sched=RETAINED_LOGIC))
    assert levers.finish == T("2026-03-13 17:00")
    assert won_days(levers) == {("duration", "A"): 5, ("duration", "B"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_mandatory_finish_does_not_count_under_an_expected_finish_of_the_same_day():
    """A 0-5, B (5 d) with a Mandatory Finish and an expected finish both on 13 March = day 10, C (5 d) 10-15. The
    expected finish gives the day, the Mandatory Finish is not read: no date. B at 0: its expected finish goes, the
    Mandatory Finish then gives day 10 again, nothing won. C at 0: 5 won."""
    day = "2026-03-13 17:00"
    tasks = [work("A", 5), work("B", 5, cstr_type="CS_MANDFIN", cstr_date=day, expect_end_date=day), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("A", "B"), link("B", "C")], sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "C"): 5}
    assert levers.driving == {"duration": 2, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_a_date_whose_start_is_before_the_predecessor_ends_does_not_hold_resource_work():
    """A, 5 d left, runs its assignment of 10 d; Finish on or after 10 April = day 29, so a start on day 24, before P
    (26 d) ends: A 26-36, C (5 d) 36-41, finish 28 April. P leads to it, the date does not. P at 0: A from day 24,
    24-34, C 34-39, 2 won. A at 0: day 29, C 29-34, 7 won. C at 0: 5 won."""
    placed = on_its_resource("A", 5, 10, cstr_type="CS_MEOA", cstr_date="2026-04-10 17:00")
    tasks = [work("P", 26), placed.pop("task"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("P", "A"), link("A", "C")], **placed))
    assert levers.finish == T("2026-04-28 17:00")
    assert won_days(levers) == {("duration", "A"): 7, ("duration", "C"): 5, ("duration", "P"): 2}
    assert levers.driving == {"duration": 3, "lag": 0, "constraint": 0}


@pytest.mark.oracle("property")
def test_two_tasks_that_end_together_both_lead_to_the_resource_work_after_them():
    """A and D, both 0-2, before B, 8 h of a resource that works on Mondays only: Monday 9 March. One of them at 0
    leaves the other on day 2: three driving tasks, A and D win nothing. B at 0: 9 March 08:00, 1 won."""
    placed = on_its_resource("B", 1, 1, clndr_id="77")
    tasks = [work("A", 2), work("D", 2), placed.pop("task")]
    levers = finish_levers(snap(tasks, [link("A", "B"), link("D", "B")], calendars=[MONDAYS_ONLY], **placed))
    assert levers.finish == T("2026-03-09 17:00")
    assert won_days(levers) == {("duration", "B"): 1}
    assert levers.driving["duration"] == 3


@pytest.mark.oracle("property")
def test_a_finish_link_that_ends_on_the_expected_finish_does_not_hold_it():
    """A 0-10; B (5 d) finishes with A (FF) and is expected on the same day, 13 March = day 10; C (5 d) 10-15. The
    expected finish gives B its date whatever A lasts: two driving tasks, B and C. B at 0, its expected finish dropped:
    A's day 10, nothing won. C at 0: 5 won."""
    tasks = [work("A", 10), work("B", 5, expect_end_date="2026-03-13 17:00"), work("C", 5)]
    levers = finish_levers(snap(tasks, [link("A", "B", "FF"), link("B", "C")], sched=EXPECTED_FINISH_ON))
    assert levers.finish == T("2026-03-20 17:00")
    assert won_days(levers) == {("duration", "C"): 5}
    assert levers.driving["duration"] == 2


# --- the critical path drag of given tasks, 0 included ---

HELD_OUT = Path(__file__).parent / "reference" / "data" / "p6-heldout" / "validation" / "held-out"


@pytest.mark.oracle("property")
def test_the_drag_of_a_task_before_an_expected_finish_put_aside_is_recalculated():
    """The A and B of the count above: A at 0, B is expected on day 3 again, 17 March to 4 March: 9 won. B at 0: A's
    day 10, 2 won. ``finish_levers`` has no row for A; its drag is not 0 for all that."""
    tasks = [work("A", 10), work("B", 12, expect_end_date="2026-03-04 17:00")]
    snapshot = snap(tasks, [link("A", "B", "FF")], sched=EXPECTED_FINISH_ON)
    assert critical_path_drags_wd(snapshot, ["A", "B"]) == {"A": 9, "B": 2}


@pytest.mark.oracle("property")
def test_the_drag_of_a_task_with_an_expected_and_a_mandatory_finish_is_recalculated_off_the_network():
    """P 0-10, A after it, expected on 20 March = day 15 and a Mandatory Finish on 4 March = day 3; C (10 d) starts with
    A (SS): 10-20, finish 27 March. The network goes P, start of A, C: it leaves out the finish of A. A at 0: its
    expected finish goes, the mandatory date applies and replaces the link from P: day 3, C 3-13, 7 won. P at 0: A
    starts on day 0 and is expected on day 15, 5 won. C at 0: day 15 is A's, 5 won."""
    dates = {"expect_end_date": "2026-03-20 17:00", "cstr_type": "CS_MANDFIN", "cstr_date": "2026-03-04 17:00"}
    links = [link("P", "A"), link("A", "C", "SS")]
    snapshot = snap([work("P", 10), work("A", 2, **dates), work("C", 10)], links, sched=EXPECTED_FINISH_ON)
    assert plain_run(snapshot).finish == T("2026-03-27 17:00")
    assert critical_path_drags_wd(snapshot, ["P", "A", "C"]) == {"P": 5, "A": 7, "C": 5}


@pytest.mark.oracle("property")
def test_a_task_the_update_does_not_hold_or_has_no_work_left_has_no_drag():
    """Partitions of the Activity IDs given: A 0-5, its finish milestone M, D complete, X in no table. A alone has a
    remaining duration to take away: 5 won."""
    snapshot = snap([work("A", 5), todo("M", **FM), done("D")], [link("A", "M")])
    assert critical_path_drags_wd(snapshot, ["A", "M", "D", "X"]) == {"A": 5}


@pytest.mark.oracle("property")
def test_a_task_beside_an_equal_chain_is_0_without_being_recalculated(monkeypatch):
    """Operation count, in place of a time limit. A 0-5, then B and C side by side, both 5-10, then D 10-15. A at 0: 10,
    D at 0: 10, 5 won each; B or C at 0 leaves the other. Forward passes: the plain schedule, the uncut run, then A
    and D = 4, not 6."""
    snapshot = seven_day_network({"A": 5, "B": 5, "C": 5, "D": 5}, ["AB", "AC", "BD", "CD"])
    passes = []
    forward = Recalculation.forward
    monkeypatch.setattr(Recalculation, "forward", lambda run: passes.append(run) or forward(run))
    assert critical_path_drags_wd(snapshot, "ABCD") == {"A": 5, "B": 0, "C": 0, "D": 5}
    assert len(passes) == 4


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("name", "off_the_network"),
    [("H25-05", {"A1290", "A1340"}), ("H29-03", {"A1020"}), ("H30-05", {"A1230", "A1410"})],
)
def test_the_drags_are_those_of_each_task_typed_at_zero_where_the_network_misses_some(name, off_the_network):
    """Metamorphic relation on the held-out P6 files where a task wins days although one way through the network avoids
    it (docs/backlog.md, Delay analysis): resource-dependent work, an expected finish beside a Mandatory Finish. Each
    open task is taken away in turn, the network not used; a finish that goes later is no day won, 0."""
    path = HELD_OUT / name[:3] / "cases" / f"{name}.xer"
    if not path.is_file():
        missing("p6-corpus", P6_CORPUS_HINT)
    snapshot = load_snapshot(path)
    run = plain_run(snapshot)
    drags = critical_path_drags_wd(snapshot, run.open_)
    typed_at_zero = {code: days_won(snapshot, run.finish, without_work(run, code).finish) for code in drags}
    assert drags == {code: max(0.0, days) for code, days in typed_at_zero.items()}
    listed = {code for kind, code in won_days(finish_levers(snapshot)) if kind == "duration"}
    assert {code for code, days in drags.items() if days > 0} - listed == off_the_network
