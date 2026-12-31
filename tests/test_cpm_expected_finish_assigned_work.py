"""An expected finish that leaves no working time, on work with and without assignment (CPM engine).

Source of the values: the corpus author's published account, CHANGELOG v2.9.53 of cpp-cpm-engine
(public repository, commit 3646369): "When the expected finish leaves no working time after the
remaining start (before the actual start, before the data date, on it, after the close of that
day, or before a restart an FS predecessor holds later), an activity with one or more resource
assignments keeps its remaining duration and the expected finish is ignored, whatever its duration
type (all four measured) and whatever the assignment carries (units remaining, none remaining, no
units at all, a material resource only). One working hour left after the remaining start is enough
for P6 to apply the expected finish to every activity alike."

Limit: this is a written account of P6 23.12.1 measurements whose rows are not published, not a P6
reading of this project; the marker is therefore ``standard``, never ``p6``. The account does not
cover 25.12 or 26.8: the expected values there apply the same rule to those versions. The cells
without assignment hold what xerscope already does (``characterization``): remaining brought to 0
for exports before 26, expected finish ignored from 26 when it is before the early start.

Every case is a hand-made schedule on xerkit's calendar C8 = Mon-Fri 08:00-12:00 / 13:00-17:00,
data date Monday 2026-03-02 08:00, option "Use Expected Finish Dates" on. A (80 h, 40 h left)
started Mon 23 Feb 08:00; B (8 h) follows it FS. The assignment is one row, 80 h of units.
"""

import pandas as pd
import pytest
from xerkit import active, hours, labour_assignment, snap, todo

from xerscope.analysis.schedule.cpm import critical_path_test, schedule

T = pd.Timestamp
OPTION_ON = {"sched_use_expect_end_flag": "Y"}
P6_23 = "23.12\t2026-03-02"
P6_25 = "25.12\t2026-03-02"
P6_26 = "26.8\t2026-03-02\tProject\tadmin\tPlanner\tdbxDatabaseNoName\tProject Management Cloud\tEUR"
HEADERS = [pytest.param(P6_23, id="23.12"), pytest.param(P6_25, id="25.12"), pytest.param(P6_26, id="26.8")]

HALF_DONE = {**labour_assignment("A", "R1", 80), "remain_qty": "40", "act_reg_qty": "40"}


def resource(kind: str = "RT_Labor") -> dict:
    return {"rsrc_id": "R1", "rsrc_short_name": "CREW", "rsrc_type": kind, "clndr_id": "C8"}


def under_way(expected_finish: str, header: str, assignment: dict | None, kind: str = "RT_Labor", **task):
    """The schedule of A (under way, 40 h left) and B (8 h, FS after A)."""
    tasks = [
        active("A", target_drtn_hr_cnt="80", remain_drtn_hr_cnt="40", expect_end_date=expected_finish, **task),
        todo("B", **hours(8)),
    ]
    assigned = {"assign": [assignment], "resources": [resource(kind)]} if assignment else {}
    return schedule(snap(tasks, [("A", "B", "FS", 0)], sched=OPTION_ON, header=header, **assigned)).frame


# --- row 1: assignment x export version x expected finish ----------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("header", HEADERS)
@pytest.mark.parametrize("expected_finish", ["2026-02-27 17:00", "2026-03-02 08:00"])
def test_assigned_work_ignores_an_expected_finish_without_working_time(header, expected_finish):
    """Fri 27 Feb 17:00 and Mon 2 Mar 08:00 leave no working minute after the remaining start
    (Mon 2 Mar 08:00). The account: the remaining 40 h are kept. A: Mon 2 to Fri 6 Mar, 5 x 8 h,
    finishes Fri 6 Mar 17:00. B starts at the next working minute, Mon 9 Mar 08:00."""
    frame = under_way(expected_finish, header, HALF_DONE)
    assert frame.at["A", "ef"] == T("2026-03-06 17:00")
    assert frame.at["B", "es"] == T("2026-03-09 08:00")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("header", HEADERS)
def test_assigned_work_applies_an_expected_finish_with_one_working_hour(header):
    """Mon 2 Mar 09:00 leaves one working hour after the remaining start: the account says P6
    applies it. A finishes Mon 2 Mar 09:00; B starts there, the next working minute."""
    frame = under_way("2026-03-02 09:00", header, HALF_DONE)
    assert frame.at["A", "ef"] == T("2026-03-02 09:00")
    assert frame.at["B", "es"] == T("2026-03-02 09:00")


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(
    "header, expected_finish, finish, successor_start",
    [
        # before 26: remaining brought to 0, A ends at the data date
        (P6_23, "2026-02-27 17:00", "2026-03-02 08:00", "2026-03-02 08:00"),
        (P6_23, "2026-03-02 08:00", "2026-03-02 08:00", "2026-03-02 08:00"),
        (P6_25, "2026-02-27 17:00", "2026-03-02 08:00", "2026-03-02 08:00"),
        (P6_25, "2026-03-02 08:00", "2026-03-02 08:00", "2026-03-02 08:00"),
        # 26.8: before the early start it is ignored (40 h kept), on it it is applied
        (P6_26, "2026-02-27 17:00", "2026-03-06 17:00", "2026-03-09 08:00"),
        (P6_26, "2026-03-02 08:00", "2026-03-02 08:00", "2026-03-02 08:00"),
        # one working hour: applied in every version
        (P6_23, "2026-03-02 09:00", "2026-03-02 09:00", "2026-03-02 09:00"),
        (P6_25, "2026-03-02 09:00", "2026-03-02 09:00", "2026-03-02 09:00"),
        (P6_26, "2026-03-02 09:00", "2026-03-02 09:00", "2026-03-02 09:00"),
    ],
)
def test_work_without_assignment_follows_the_export_version(header, expected_finish, finish, successor_start):
    """Without an assignment the account changes nothing. Remaining 0: A finishes at the data date,
    Mon 2 Mar 08:00, and B starts there. Remaining 40 h: Fri 6 Mar 17:00, B Mon 9 Mar 08:00. One
    hour: A finishes Mon 2 Mar 09:00, B starts there."""
    frame = under_way(expected_finish, header, None)
    assert frame.at["A", "ef"] == T(finish)
    assert frame.at["B", "es"] == T(successor_start)


# --- row 2: the four duration types --------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("duration_type", ["DT_FixedDrtn", "DT_FixedRate", "DT_FixedQty", "DT_FixedDUR2"])
def test_the_rule_holds_for_every_duration_type(duration_type):
    """ "whatever its duration type (all four measured)": 23.12, expected finish Fri 27 Feb 17:00,
    40 h kept, Mon 2 Mar 08:00 -> Fri 6 Mar 17:00."""
    frame = under_way("2026-02-27 17:00", P6_23, HALF_DONE, duration_type=duration_type)
    assert frame.at["A", "ef"] == T("2026-03-06 17:00")


# --- row 3: what the assignment carries ----------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    "assignment, kind",
    [
        pytest.param(HALF_DONE, "RT_Labor", id="units-left"),
        pytest.param({**HALF_DONE, "remain_qty": "0", "act_reg_qty": "80"}, "RT_Labor", id="none-left"),
        pytest.param(
            {
                **HALF_DONE,
                "target_qty": "0",
                "remain_qty": "0",
                "act_reg_qty": "0",
                "target_qty_per_hr": "0",
                "remain_qty_per_hr": "0",
            },
            "RT_Labor",
            id="no-units",
        ),
        pytest.param({**HALF_DONE, "rsrc_type": "RT_Mat"}, "RT_Mat", id="material-only"),
    ],
)
def test_the_rule_holds_whatever_the_assignment_carries(assignment, kind):
    """ "whatever the assignment carries": 23.12, expected finish Fri 27 Feb 17:00, 40 h kept,
    Mon 2 Mar 08:00 -> Fri 6 Mar 17:00."""
    frame = under_way("2026-02-27 17:00", P6_23, assignment, kind)
    assert frame.at["A", "ef"] == T("2026-03-06 17:00")


# --- row 4: the remaining start held after the data date -----------------------------------------


@pytest.mark.oracle("standard")
def test_work_held_by_a_predecessor_past_its_expected_finish_keeps_its_duration():
    """ "before a restart an FS predecessor holds later". P (16 h) runs Mon 2 and Tue 3 Mar, so A
    (not started, 40 h) starts Wed 4 Mar 08:00, after its expected finish Tue 3 Mar 17:00. 40 h:
    Wed 4, Thu 5, Fri 6, Mon 9, Tue 10 Mar, finish Tue 10 Mar 17:00."""
    tasks = [todo("P", **hours(16)), todo("A", expect_end_date="2026-03-03 17:00", **hours(40))]
    s = snap(
        tasks,
        [("P", "A", "FS", 0)],
        sched=OPTION_ON,
        header=P6_23,
        assign=[labour_assignment("A", "R1", 40)],
        resources=[resource()],
    )
    row = schedule(s).frame.loc["A"]
    assert (row["es"], row["ef"]) == (T("2026-03-04 08:00"), T("2026-03-10 17:00"))


# --- row 5: an expected finish off the calendar --------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("expected_finish", ["2026-03-02 07:00", "2026-03-01 12:00"])
def test_an_expected_finish_off_the_calendar_before_the_remaining_start_is_ignored(expected_finish):
    """Mon 2 Mar 07:00 (before the opening) and Sun 1 Mar 12:00 leave no working minute after Mon 2
    Mar 08:00: 40 h kept, A finishes Fri 6 Mar 17:00."""
    frame = under_way(expected_finish, P6_23, HALF_DONE)
    assert frame.at["A", "ef"] == T("2026-03-06 17:00")


# --- an ignored expected finish is not in force for the constraints -------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize("constraint_type", ["CS_MEO", "CS_MEOA", "CS_MANDFIN"])
def test_an_ignored_expected_finish_leaves_the_finish_constraints_in_force(constraint_type):
    """Ignored means: the dates of the same schedule without expected finish. A (not started, 40 h)
    must finish on Fri 13 Mar 17:00, so it runs Mon 9 to Fri 13 Mar; its stale expected finish of
    Fri 27 Feb changes nothing. No measurement covers a constraint."""
    constraint = {"cstr_type": constraint_type, "cstr_date": "2026-03-13 17:00"}
    task = todo("A", expect_end_date="2026-02-27 17:00", **hours(40), **constraint)
    s = snap(
        [task],
        sched=OPTION_ON,
        header=P6_23,
        assign=[labour_assignment("A", "R1", 40)],
        resources=[resource()],
    )
    row = schedule(s).frame.loc["A"]
    assert (row["es"], row["ef"]) == (T("2026-03-09 08:00"), T("2026-03-13 17:00"))


@pytest.mark.oracle("characterization")
def test_an_ignored_expected_finish_still_gives_no_free_float():
    """No source gives the free float of such work: it reads as under an applied expected finish.
    A (40 h) and C (56 h) precede B, so A alone would hold 16 h of free float."""
    stale = todo("A", expect_end_date="2026-02-27 17:00", **hours(40))
    s = snap(
        [stale, todo("C", **hours(56)), todo("B", **hours(8))],
        [("A", "B", "FS", 0), ("C", "B", "FS", 0)],
        sched=OPTION_ON,
        header=P6_23,
        assign=[labour_assignment("A", "R1", 40)],
        resources=[resource()],
    )
    frame = schedule(s).frame
    assert (frame.at["A", "ef"], frame.at["A", "ff_hr"]) == (T("2026-03-06 17:00"), 0.0)


# --- the boundary the code holds: one working minute ---------------------------------------------


@pytest.mark.oracle("characterization")
def test_assigned_work_applies_an_expected_finish_with_one_working_minute():
    """Mon 2 Mar 08:01 leaves one working minute after the remaining start. The account measured
    one hour, not one minute: the engine's threshold is any working time."""
    frame = under_way("2026-03-02 08:01", P6_23, HALF_DONE)
    assert frame.at["A", "ef"] == T("2026-03-02 08:01")


# --- DCMA-12: an expected finish downstream that the delayed schedule ignores ---------------------


@pytest.mark.oracle("property")  # what does not reach the finish is what the expected finish gave up
@pytest.mark.parametrize(
    "header, is_assigned",
    [(P6_23, True), (P6_26, True), (P6_26, False)],
    ids=["23.12 assigned", "26.8 assigned", "26.8 unassigned"],
)
def test_critical_path_test_sees_an_expected_finish_it_pushes_past(header, is_assigned):
    """A (80 h) runs Mon 2 to Fri 13 Mar. S follows it, 8 h stored, expected finish Fri 27 Mar
    17:00: it runs Mon 16 to Fri 27 Mar, 80 h. A + 600 wd pushes S past that date, which is then
    ignored: S works its stored 8 h. The finish moves 600 wd less S's 72 h (9 wd): 591 wd."""
    tasks = [todo("A", **hours(80)), todo("S", expect_end_date="2026-03-27 17:00", **hours(8))]
    assigned = {"assign": [labour_assignment("S", "R1", 8)], "resources": [resource()]} if is_assigned else {}
    s = snap(tasks, [("A", "S", "FS", 0)], sched=OPTION_ON, header=header, **assigned)
    result = critical_path_test(s, 600)
    assert not result.passed
    assert "moved +591.0 wd instead of +600" in result.note
    assert [(item["task_code"], item["reason"], item["absorbed_wd"]) for item in result.blocking] == [
        ("S", "expected finish", 9.0)
    ]


@pytest.mark.oracle("property")
def test_critical_path_test_counts_nothing_given_up_by_resource_dependent_work():
    """S is resource dependent: 80 h of assignment work, 8 h stored, expected finish Fri 27 Mar. It
    works 80 h whether A pushes it past that date or not. A (80 h) is on the longest path by its
    start: P (88 h) starts with it (SS) and D (80 h) follows both, Tue 17 to Mon 30 Mar. A + 600 wd
    puts D after A, whose own finish had one day of float: +599 wd, nothing absorbs, pass."""
    tasks = [
        todo("A", **hours(80)),
        todo("P", **hours(88)),
        todo("D", **hours(80)),
        todo("S", task_type="TT_Rsrc", expect_end_date="2026-03-27 17:00", **hours(8)),
    ]
    links = [("A", "P", "SS", 0), ("P", "D", "FS", 0), ("A", "D", "FS", 0), ("A", "S", "FS", 0)]
    assigned = {"assign": [labour_assignment("S", "R1", 80)], "resources": [resource()]}
    result = critical_path_test(snap(tasks, links, sched=OPTION_ON, header=P6_23, **assigned), 600)
    assert result.passed
    assert "moved +599.0 wd" in result.note
    assert result.blocking == []


@pytest.mark.oracle("property")  # what does not reach the finish is what the expected finish held back
@pytest.mark.parametrize("header", [P6_23, P6_26], ids=["23.12", "26.8"])
def test_critical_path_test_sees_an_expected_finish_a_later_link_overtakes(header):
    """A (80 h) runs Mon 2 to Fri 13 Mar; T (8 h) and S (8 h stored, expected finish Fri 27 Mar)
    follow it, and T bounds S's finish (FF, lag 40 h). The expected finish sets S to 80 h, to Fri
    27 Mar. A + 600 wd: the FF bound is then the later one, so it wins and S works its stored 8 h,
    finishing 6 wd after A (1 for T, 5 of lag) instead of 10: +596 wd. S is named with the 72 h
    (9 wd) it no longer works, which is more than the 4 wd the finish misses. No assignment."""
    tasks = [todo("A", **hours(80)), todo("T", **hours(8)), todo("S", expect_end_date="2026-03-27 17:00", **hours(8))]
    links = [("A", "T", "FS", 0), ("A", "S", "FS", 0), ("T", "S", "FF", 40)]
    result = critical_path_test(snap(tasks, links, sched=OPTION_ON, header=header), 600)
    assert not result.passed
    assert "moved +596.0 wd instead of +600" in result.note
    assert [(item["task_code"], item["absorbed_wd"]) for item in result.blocking] == [("S", 9.0)]
