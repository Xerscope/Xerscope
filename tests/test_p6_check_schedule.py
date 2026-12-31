"""P6 Check Schedule, written from Oracle's help text (each docstring quotes its source).

Sources: P6 Professional 24 "Check Schedule dialog box" (pro24 101248, the authority) and
the P6 EPPM 25 dialog help (G18294_01 / 91574) for the default targets.

Overlaps tests/test_rules.py on purpose: here each test is one sentence of the source.
"""

import dataclasses

import pytest
from rulekit import STANDARDS, codes, counts, links, run
from xerkit import DD, FM, SM, active, done, snap, todo, with_second_project, xer_text

from xerscope.analysis import Baseline
from xerscope.xer import build_snapshot, parse_text

P6 = STANDARDS["P6"]
DCMA = STANDARDS["DCMA"]

BL_BEFORE_DD = "2026-02-20 17:00"  # a baseline finish ten days before the data date (2026-03-02)
LARGE_H = 44 * 8  # P6 "x" threshold: 44 working days on the 8 h calendar (p6.toml)


def chain(link_types, lags=None):
    """not-started activities T01..Tn linked in a row (n = links + 1); ``link_types``/``lags`` per link."""
    n = len(link_types) + 1
    if lags is None:
        lags = [0] * (n - 1)
    tasks = [todo(f"T{i:02d}") for i in range(1, n + 1)]
    links = [(f"T{i:02d}", f"T{i + 1:02d}", link_types[i - 1], lags[i - 1]) for i in range(1, n)]
    return snap(tasks, links)


# --- 1. target strictness ---------------------------------------------------------------------


def test_p6_08_lags_exactly_5_percent_fails_the_strict_target_dcma_03_passes():
    """'The default target is less than 5 percent.' (Lags option, G18294_01)"""
    s = chain(["FS"] * 20, lags=[8] + [0] * 19)  # 1 lagged link of 20 = 5%
    p6 = run(P6, "P6-08", s)
    assert counts(p6) == (1, 20)
    assert p6.status == "fail"
    dcma = run(DCMA, "DCMA-03", s)
    assert counts(dcma) == (1, 20)
    assert dcma.status == "pass"  # DCMA allows <= 5%


def test_p6_07_fs_exactly_90_percent_fails_the_strict_target_dcma_04_passes():
    """'The default target is greater than 90 percent.' (Relationship Types option, G18294_01)"""
    s = chain(["SS", "SS"] + ["FS"] * 18)  # 18 FS of 20 = 90%
    p6 = run(P6, "P6-07", s)
    assert counts(p6) == (18, 20)
    assert p6.status == "fail"
    dcma = run(DCMA, "DCMA-04", s)
    assert counts(dcma) == (18, 20)
    assert dcma.status == "pass"  # DCMA allows >= 90%


# --- 2. large duration boundary ---------------------------------------------------------------


def test_p6_04_remaining_352h_is_not_large_353h_is_and_milestones_are_out():
    """'Activities that have a remaining duration greater than' the value (Large Durations option, 101248).

    101248 is silent on milestones, but a P6 Professional r22.12 Check Schedule report analysed by Ten Six
    (https://tensix.com/using-the-p6-check-schedule-tool/) says: "The Large Durations tasks assessment
    only considers remaining work. Milestones and LOE tasks are not included." (its other checks count
    the finish milestone in their total). P6 EPPM help 46282: "WBS summary activities, activities with
    an actual finish date, milestones, and Level of Effort activities are removed from the subset"."""
    s = snap(
        [
            todo("AT", remain_drtn_hr_cnt=str(LARGE_H)),
            todo("OVER", remain_drtn_hr_cnt=str(LARGE_H + 1)),
            todo("MS", task_type="TT_FinMile", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0"),
        ]
    )
    r = run(P6, "P6-04", s)
    assert counts(r) == (1, 2)
    assert codes(r) == ["OVER"]


def test_dcma_08_original_44_days_is_not_high_45_days_is():
    """DCMA 08 (baseline duration above 44 working days): 352 h = 44 d on C8, 360 h = 45 d."""
    s = snap([todo("AT", target_drtn_hr_cnt=str(LARGE_H)), todo("OVER", target_drtn_hr_cnt=str(LARGE_H + 8))])
    r = run(DCMA, "DCMA-08", s, Baseline.planned(s))
    assert counts(r) == (1, 2)
    assert codes(r) == ["OVER"]


# --- 3. exclusions ----------------------------------------------------------------------------

OFFENCES = {
    "P6-14": {"total_float_hr_cnt": "-8"},  # negative float
    "P6-06": {"total_float_hr_cnt": "400"},  # above LARGE_H
    "P6-04": {"remain_drtn_hr_cnt": "400"},  # above LARGE_H
    # hard finish; a start constraint would be dropped on DONE by the started exemption anyway
    "P6-02": {"cstr_type": "CS_MANDFIN", "cstr_date": "2026-03-09 08:00"},
}


def four_with_offence(offence):
    """The same offence on a not-started activity, a LOE, a WBS summary and a completed one."""
    return snap(
        [
            todo("TODO", **offence),
            todo("LOE", task_type="TT_LOE", **offence),
            todo("WBS", task_type="TT_WBS", **offence),
            done("DONE", **offence),
        ]
    )


@pytest.mark.parametrize("metric_id", sorted(OFFENCES))
def test_p6_completed_wbs_summary_and_loe_are_not_included(metric_id):
    """'Completed, WBS Summary, and Level of Effort activities are not included in this analysis.'
    (Large Float wording, 101248, reused here for all four metrics.)"""
    r = run(P6, metric_id, four_with_offence(OFFENCES[metric_id]))
    assert counts(r)[0] == 1
    assert r.denominator == 1  # only TODO is in the population
    assert codes(r) == ["TODO"]


def test_p6_01_wbs_summary_without_links_is_neither_flagged_nor_counted():
    """'Completed activities and WBS summary activities are not included in this analysis.' (Logic, 101248)"""
    s = snap([todo("A"), todo("B"), todo("WBS", task_type="TT_WBS")], [("A", "B", "FS", 0)])
    r = run(P6, "P6-01", s)
    assert "WBS" not in codes(r)
    assert r.denominator == 2  # A and B only


def test_p6_11_milestone_loe_and_wbs_are_excluded_completed_stays_in():
    """'Milestones, WBS Summary activities, and Level of Effort activities are not included in this analysis.'
    (Resource / Cost, 101248)"""
    s = snap(
        [
            todo("A"),
            todo("MS", task_type="TT_Mile", target_drtn_hr_cnt="0"),
            todo("LOE", task_type="TT_LOE"),
            todo("WBS", task_type="TT_WBS"),
            done("DONE"),
        ]
    )
    r = run(P6, "P6-11", s)
    assert counts(r) == (2, 2)
    assert codes(r) == ["A", "DONE"]


def test_p6_12_milestone_loe_wbs_and_completed_are_excluded():
    """'Milestones, WBS Summary activities, and Level of Effort activities are not included in this analysis.'
    (Late Activities, 101248). Report R1 (docs/standards.md) checks as many late activities as large
    durations, the same population: completed activities are out too."""
    base_end = "2026-02-13 17:00"  # baseline finish; a forecast finish later than it is late
    bl_tasks = [
        todo("A", early_end_date=base_end),
        todo("MS", task_type="TT_Mile", target_drtn_hr_cnt="0", early_end_date=base_end),
        todo("LOE", task_type="TT_LOE", early_end_date=base_end),
        todo("WBS", task_type="TT_WBS", early_end_date=base_end),
        todo("DONE", early_end_date=base_end),
    ]
    late_tasks = [
        todo("A"),  # default early finish 2026-03-13: late
        todo("MS", task_type="TT_Mile", target_drtn_hr_cnt="0"),
        todo("LOE", task_type="TT_LOE"),
        todo("WBS", task_type="TT_WBS"),
        done("DONE", act_end_date="2026-02-20 17:00"),  # a week after its baseline finish
    ]
    r = run(P6, "P6-12", snap(late_tasks), Baseline.from_snapshot(snap(bl_tasks)))
    assert counts(r) == (1, 1)
    assert codes(r) == ["A"]


# --- 4. started exemption ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("metric_id", "cstr_type", "expected"),
    [
        ("P6-02", "CS_MSO", 0),  # start constraint on a started activity
        ("P6-02", "CS_MEO", 1),  # finish constraint still counts
        ("P6-03", "CS_MSOB", 0),
        ("P6-03", "CS_MEOA", 1),
    ],
)
def test_start_constraints_on_started_activities_are_not_included(metric_id, cstr_type, expected):
    """'...and start constraints applied to started activities are not included in this analysis.'"""
    s = snap([active("A", cstr_type=cstr_type, cstr_date="2026-03-09 08:00")])
    assert run(P6, metric_id, s).numerator == expected


def test_dcma_05_counts_a_start_constraint_on_a_started_activity():
    """Contrast: DCMA 05 has no started exemption (ignore_start_when_started = false)."""
    s = snap([active("A", cstr_type="CS_MSO", cstr_date="2026-03-09 08:00")])
    assert run(DCMA, "DCMA-05", s).numerator == 1


# --- 5. soft constraint set -------------------------------------------------------------------


def test_p6_03_counts_each_soft_constraint_type():
    """'Soft constraints are Start On or Before, Start On or After, Finish On or Before,
    Finish On or After, and As Late As Possible.'"""
    soft = ["CS_MSOB", "CS_MSOA", "CS_MEOB", "CS_MEOA", "CS_ALAP"]
    s = snap([todo(f"A{i}", cstr_type=t, cstr_date="2026-03-09 08:00") for i, t in enumerate(soft)])
    r = run(P6, "P6-03", s)
    assert counts(r) == (5, 5)
    assert codes(r) == ["A0", "A1", "A2", "A3", "A4"]


# --- 6. link populations ------------------------------------------------------------------------


def test_p6_07_numerator_counts_finish_to_start_links_and_flags_the_others():
    """'Specify the target for the acceptable percentage of relationships that must have a relationship type
    of Finish to Start.' (Relationship Types, 101248)"""
    s = snap(
        [todo("A"), todo("B"), todo("C"), todo("D")],
        [("A", "B", "FS", 0), ("B", "C", "FS", 0), ("C", "D", "SS", 0)],
    )
    r = run(P6, "P6-07", s)
    assert counts(r) == (2, 3)
    assert links(r) == [("C", "D")]


def test_p6_09_negative_lag_counts_done_to_todo_not_done_to_done_and_not_zero():
    """'Relationships between completed activities are not included in this analysis.' (Negative Lags, 101248)"""
    s = snap(
        [done("D1"), done("D2"), todo("T1"), todo("T2")],
        [("D1", "T1", "FS", -8), ("D1", "D2", "FS", -8), ("D2", "T2", "FS", 0)],
    )
    r = run(P6, "P6-09", s)
    assert counts(r) == (1, 2)  # D1->D2 is outside both
    assert links(r) == [("D1", "T1")]


@pytest.mark.oracle("standard")
def test_p6_09_a_lead_of_half_an_hour_is_a_negative_lag_and_no_lag_is_not():
    """Negative Lags (101248): a relationship whose lag is below 0. A -> B with a lag of -0.5 h is one;
    B -> C with no lag is not. 1 of 2."""
    s = snap([todo("A"), todo("B"), todo("C")], [("A", "B", "FS", -0.5), ("B", "C", "FS", 0)])
    r = run(P6, "P6-09", s)
    assert counts(r) == (1, 2)
    assert links(r) == [("A", "B")]


def test_p6_05_done_to_done_link_with_a_long_lag_is_outside_the_denominator():
    """'Relationships between completed activities are not included in this analysis.' (Long Lags, 101248)"""
    s = snap(
        [done("D1"), done("D2"), todo("T1")],
        [("D1", "D2", "FS", LARGE_H + 48), ("D2", "T1", "FS", 0)],  # 400 h lag, over the threshold
    )
    r = run(P6, "P6-05", s)
    assert counts(r) == (0, 1)
    assert links(r) == []


# --- 7. invalid progress dates ------------------------------------------------------------------

AFTER_DD = "2026-03-03 08:00"  # the day after the data date (DD is Monday 2026-03-02)
BEFORE_DD = "2026-02-27 08:00"  # the working day before the data date (Friday)


def test_p6_10b_actual_start_after_the_data_date_on_an_in_progress_activity_is_invalid():
    """'Invalid dates for in progress activities are remaining early start dates earlier than the data date
    or actual start dates later than the data date.' (Invalid Progress Dates, 101248)"""
    s = snap([active("A", act_start_date=AFTER_DD, early_start_date="2026-03-02 08:00"), active("B")])
    r = run(P6, "P6-10b", s)
    assert counts(r) == (1, 2)
    assert codes(r) == ["A"]


def test_p6_10b_completed_with_actual_finish_exactly_on_the_data_date_stays_in_and_is_not_invalid():
    """'Invalid dates for completed activities are actual finish dates later than the data date.' and
    'Completed activities with an actual finish earlier than the data date' are not included in this analysis.
    (Invalid Progress Dates, 101248)"""
    s = snap([done("ON", act_end_date=DD), done("BEFORE"), done("AFTER", act_end_date=AFTER_DD)])
    r = run(P6, "P6-10b", s)
    assert counts(r) == (1, 2)  # BEFORE is excluded; ON stays in
    assert codes(r) == ["AFTER"]


def test_p6_10a_not_started_start_before_the_data_date_is_invalid_loe_and_wbs_are_excluded():
    """'Invalid dates for not started activities are start dates earlier than the data date.' and
    'WBS summary activities, and Level of Effort activities are not included in this analysis.'
    (Invalid Progress Dates, 101248)"""
    s = snap(
        [
            todo("ON", early_start_date=DD),
            todo("EARLY", early_start_date=BEFORE_DD),
            todo("LOE", task_type="TT_LOE", early_start_date=BEFORE_DD),
            todo("WBS", task_type="TT_WBS", early_start_date=BEFORE_DD),
        ]
    )
    r = run(P6, "P6-10a", s)
    assert counts(r) == (1, 2)
    assert codes(r) == ["EARLY"]


# --- 8. resource / cost -------------------------------------------------------------------------


def test_p6_11_a_role_only_or_an_expense_only_activity_passes_and_nothing_assigned_is_flagged():
    """'An activity will be considered to pass this test if at least one resource, role, or expense has been
    assigned, regardless of whether any costs have been assigned to the resources or expenses.'
    (Resource / Cost, 101248)"""
    s = snap(
        [todo("ROLE"), todo("EXP"), todo("RES"), done("NONE"), todo("WBS", task_type="TT_WBS")],
        assign=[{"task_code": "ROLE", "role_id": "5", "rsrc_id": ""}],  # a role, no resource
        costs=["EXP"],
        rsrc=["RES"],
    )
    r = run(P6, "P6-11", s)
    assert counts(r) == (1, 4)
    assert codes(r) == ["NONE"]


# --- 9. BEI -------------------------------------------------------------------------------------


def test_p6_13_bei_is_completed_over_all_baseline_activities():
    """101248 says 'baseline activities calculated to finish before the open project's data date', but a
    P6 Professional report (R1) divides the completed activities by every baseline activity, whatever its
    finish date. The report wins."""
    # A finishes before the data date; B keeps xerkit's default early end (2026-03-13), after it
    baseline = Baseline.from_snapshot(snap([todo("A", early_end_date=BL_BEFORE_DD), todo("B")]))
    current = snap([done("A"), done("B")])
    r = run(P6, "P6-13", current, baseline)
    assert counts(r) == (2, 2)
    assert r.value == 1.0
    assert r.status == "pass"
    assert r.note == "2 completed / 2 baseline tasks"


@pytest.mark.oracle("hand")
@pytest.mark.parametrize(
    ("baseline_codes", "expected"),
    [(("A", "B"), (2, 2)), (("A", "B", "ADDED"), (2, 3))],
    ids=["baseline before the addition", "baseline updated since"],
)
def test_p6_13_a_completed_activity_counts_whether_the_baseline_holds_it_or_not(baseline_codes, expected):
    """A and ADDED are complete, B is open. The baseline of A and B alone: 2 completed / 2 = 1.0, ADDED included;
    once the baseline holds ADDED too: 2 / 3 (docs/standards.md, P6-13: the latest file prevails)."""
    baseline = Baseline.from_snapshot(snap([todo(code) for code in baseline_codes]))
    current = snap([done("A"), todo("B"), done("ADDED")])
    result = run(P6, "P6-13", current, baseline)
    assert counts(result) == expected
    assert result.value == pytest.approx(expected[0] / expected[1])


@pytest.mark.oracle("standard")
def test_p6_14_half_an_hour_of_negative_float_is_negative_and_no_float_is_not():
    """Negative Float (46283): total float below 0 hours. A at -0.5 h is negative; B at 0 h is not. 1 of 2."""
    s = snap([todo("A", total_float_hr_cnt="-0.5"), todo("B", total_float_hr_cnt="0")])
    r = run(P6, "P6-14", s)
    assert counts(r) == (1, 2)
    assert codes(r) == ["A"]


@pytest.mark.oracle("standard")
def test_p6_13_lists_the_tasks_due_by_the_status_date_and_not_completed():
    """The list of P6-13 holds the tasks whose baseline finish is on or before the status date
    (Mon 2026-03-02 08:00) and that are not completed.
    DUE: baseline finish at the status date to the minute, not completed: listed.
    LATER: baseline finish one minute after it, not completed: not due, not listed.
    DONE: baseline finish before it, completed: not listed.
    BEI itself is completed / baseline tasks = 1 / 3."""
    baseline = Baseline.from_snapshot(
        snap(
            [
                todo("DUE", early_end_date=DD),
                todo("LATER", early_end_date="2026-03-02 08:01"),
                todo("DONE", early_end_date=BL_BEFORE_DD),
            ]
        )
    )
    r = run(P6, "P6-13", snap([todo("DUE"), todo("LATER"), done("DONE")]), baseline)
    assert codes(r) == ["DUE"]
    assert counts(r) == (1, 3)


def test_p6_13_a_baseline_milestone_is_not_counted():
    """'In the project baseline, milestones, WBS Summary activities, Level of Effort activities, and activities
    with a finish date later than the open project's data date are not included in this analysis.'
    (BEI, 101248)"""
    baseline = Baseline.from_snapshot(
        snap(
            [
                todo("A", early_end_date=BL_BEFORE_DD),
                todo("MS", task_type="TT_FinMile", target_drtn_hr_cnt="0", early_end_date=BL_BEFORE_DD),
            ]
        )
    )
    current = snap([done("A"), todo("MS", task_type="TT_FinMile", target_drtn_hr_cnt="0")])
    r = run(P6, "P6-13", current, baseline)
    assert counts(r) == (1, 1)
    assert r.value == 1.0
    assert codes(r) == []


# --- 10. Out of sequence and dangling (P6 Professional report R1) -----------------------------------


def test_p6_15_out_of_sequence_is_progress_while_a_predecessor_is_still_open():
    """'Activities which are completed or in-progress before their predecessors.' A P6 Professional report
    (R1) lists pairs and counts each activity once: in every pair the FS predecessor finishes
    after the data date; pairs whose predecessor finished late but before the data date are not listed."""
    s = snap(
        [done("A"), active("B"), todo("A2"), active("A3"), active("C"), active("D")],
        [("A", "B", "FS", 0), ("A2", "C", "FS", 0), ("A3", "C", "FS", 0), ("A2", "D", "SS", 0)],
    )
    r = run(P6, "P6-15", s)
    assert counts(r) == (2, 6)  # C (two open FS predecessors) and D (SS predecessor not started)
    assert codes(r) == ["C", "C", "D"]  # one row per activity and predecessor, as the report lists them


def test_p6_15_reads_fs_and_ss_links_inside_the_project_only():
    """'Activities which are completed or in-progress before their predecessors' (R1). Pinned readings:
    D's SS predecessor P has started: not listed. E's FF predecessor Q is open: not listed (UNRESOLVED, FF
    and SF). F's FS predecessor X9 is in another project, not in the file: not read, not listed."""
    s = snap(
        [active("P"), todo("Q"), active("D"), active("E"), active("F")],
        [("P", "D", "SS", 0), ("Q", "E", "FF", 0), ("X9", "F", "FS", 0, "2")],
    )
    r = run(P6, "P6-15", s)
    assert (counts(r), codes(r)) == ((0, 5), [])


def test_p6_16_dangling_start_ignores_in_progress_and_activities_without_predecessor():
    """'Activities with start dates that are not driven by predecessors', 'Ignore In Progress Activities'
    checked. The report's Logic check lists the activity with no predecessor; the dangling check does not."""
    s = snap(
        [todo("P"), todo("X"), active("Y"), todo("Z")],
        [("P", "X", "FF", 0), ("P", "Y", "FF", 0), ("X", "Z", "FS", 0)],
    )
    r = run(P6, "P6-16", s)
    assert counts(r) == (1, 4)
    assert codes(r) == ["X"]


def test_p6_17_dangling_finish_needs_a_successor_that_is_not_driven():
    """'Activities with finish dates that do not drive successors.' An activity with no successor at all is
    the Logic check's (the report lists it there, not here)."""
    s = snap([todo("X"), todo("S"), todo("K")], [("X", "S", "SS", 0)])
    r = run(P6, "P6-17", s)
    assert counts(r) == (1, 3)
    assert codes(r) == ["X"]


def test_p6_16_and_17_leave_milestones_out():
    """A milestone has a single date. On report R1, start and finish milestones with only FF or SS logic
    are not dangling: none found by either check. Those milestones had Start on or after constraints, soft
    for 'Ignore activities with soft constraints' (113174); the options' state in R1 is not recorded, so
    for P6-17 the constraint alone could explain the 0. Rebuilt here without constraint: this pins the
    milestone exclusion as a reading (UNRESOLVED, docs/standards.md)."""
    s = snap(
        [todo("P"), todo("FM", **FM), todo("SM", **SM), todo("S")],
        [("P", "FM", "FF", 0), ("SM", "S", "SS", 0)],
    )
    assert counts(run(P6, "P6-16", s)) == (0, 4)
    assert counts(run(P6, "P6-17", s)) == (0, 4)


def test_p6_10a_says_when_an_in_progress_task_has_no_remaining_early_start():
    """101248: 'in progress, remaining early start before the data date'. P6 writes restart_date for an
    in-progress task (test_p6_checksched.py, CS1020). A blank one falls back on early_start_date; when an
    exporter left that at the actual start, the task is flagged. Count pinned, the note says it."""
    s = snap([active("A", early_start_date="2026-02-23 08:00"), active("B", restart_date=DD)])
    r = run(P6, "P6-10a", s)
    assert (counts(r), codes(r)) == ((1, 2), ["A"])
    assert "1 in-progress task(s) without a remaining early start: early start read" in r.note
    assert not run(P6, "P6-10a", snap([active("B", restart_date=DD)])).note


def _with_external_ss(in_file: bool):
    """A -> B FS inside project T, and an SS link from X9 of project 2 into A; X9 is in the file or not."""
    if not in_file:
        return snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("X9", "A", "SS", 0, "2")])
    text = with_second_project(xer_text([todo("A"), todo("B")], [("A", "B", "FS", 0)]), "P2", ["X9"], DD)
    lines = text.splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="9", task_id="1", pred_task_id="100", proj_id="1", pred_proj_id="2", pred_type="PR_SS")
    row.update(lag_hr_cnt="0")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    return build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")


def test_relationship_checks_say_which_external_links_they_hold():
    """UNRESOLVED (docs/standards.md): EPPM 46287 says a subset of the external links of the open
    projects is checked, P6 Professional does not say which. Pinned:
    the link is counted when its project is in the file, dropped when not, and the note says which.
    P6-07: FS share 1 / 1 without X9, 1 / 2 with it; P6-08: 0 / 1 and 0 / 2."""
    out, inside = _with_external_ss(False), _with_external_ss(True)
    assert out.external_links_dropped == 1 and inside.external_links_dropped == 0
    for metric_id, expected_out, expected_in in (("P6-07", (1, 1), (1, 2)), ("P6-08", (0, 1), (0, 2))):
        r_out, r_in = run(P6, metric_id, out), run(P6, metric_id, inside)
        assert (counts(r_out), counts(r_in)) == (expected_out, expected_in), metric_id
        assert "1 link(s) from a project not in the file: not counted" in r_out.note, metric_id
        assert "1 link(s) from another project of the file: counted" in r_in.note, metric_id
    for metric_id in ("P6-05", "P6-09"):
        assert "not counted" in run(P6, metric_id, out).note
    assert not run(P6, "P6-08", snap([todo("A"), todo("B")], [("A", "B", "FS", 0)])).note


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize("in_file", [True, False])
def test_relationship_checks_say_which_activities_have_a_successor_in_another_project(in_file):
    """A -> B inside project T and a link from A to a task of project 2, that project in the file or not (the
    usual one-project export). The link is not counted (UNRESOLVED, docs/standards.md): the note says so."""
    main = xer_text([todo("A"), todo("B")], [("A", "B", "FS", 0)])
    lines = (with_second_project(main, "P2", ["Y9"], DD) if in_file else main).splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="9", task_id="100", pred_task_id="1", proj_id="2", pred_proj_id="1", pred_type="PR_SS")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    snapshot = build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")
    for metric_id in ("P6-05", "P6-07", "P6-08", "P6-09"):
        result = run(P6, metric_id, snapshot)
        assert result.denominator == 1, metric_id
        assert "1 activity(ies) with a successor in another project: that link is not read" in result.note, metric_id


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(
    ("pred_type", "expected_type"),
    [("PR_FS", "FS"), ("PR_SS", "SS"), ("PR_FF", "FF"), ("PR_SF", "SF")],  # REL_TYPE (xer/model/codes.py)
)
def test_an_outbound_external_link_keeps_its_relationship_type_as_fs_ss_ff_sf(pred_type, expected_type):
    """A link from A of project T into X9 of project 2 (X9 in the file): REL_TYPE turns the XER code
    (PR_SS) into the short type the inbound links already carry."""
    text = with_second_project(xer_text([todo("A"), todo("B")], [("A", "B", "FS", 0)]), "P2", ["X9"], DD)
    lines = text.splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="9", task_id="100", pred_task_id="1", proj_id="2", pred_proj_id="1")
    row.update(pred_type=pred_type, lag_hr_cnt="0")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    snapshot = build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")
    links = snapshot.external_links[["pred_code", "succ_code", "type", "lag_hr", "direction"]]
    assert links.to_dict("records") == [
        {"pred_code": "A", "succ_code": "[ext]100", "type": expected_type, "lag_hr": 0.0, "direction": "out"}
    ]


def _with_params(metric_id, **params):
    return {metric_id: dataclasses.replace(P6[metric_id], params={**P6[metric_id].params, **params})}


def test_p6_16_ignore_in_progress_option():
    """113174: 'Ignore in-progress activities for dangling start activities: Mark to disregard activities that
    are in progress'. Checked (p6.toml, as in R1): Y, in progress with an FF predecessor only, is not counted;
    unchecked it is. D, completed, is counted in neither case; every task stays in the denominator."""
    s = snap(
        [todo("P"), todo("X"), active("Y"), done("D"), todo("Z")],
        [("P", "X", "FF", 0), ("P", "Y", "FF", 0), ("P", "D", "FF", 0), ("X", "Z", "FS", 0)],
    )
    assert P6["P6-16"].params == {"ignore_in_progress": True}
    checked = run(P6, "P6-16", s)
    assert (counts(checked), codes(checked)) == ((1, 5), ["X"])
    unchecked = run(_with_params("P6-16", ignore_in_progress=False), "P6-16", s)
    assert (counts(unchecked), codes(unchecked)) == ((2, 5), ["X", "Y"])


def test_p6_17_constraint_options():
    """113174: 'Ignore activities with soft constraints' (Start On, Start On or After, Start On or Before,
    Finish On, Finish On or After, Finish On or Before, As Late As Possible) and 'Ignore activities with
    hard constraints' (Mandatory Start, Mandatory Finish), for Dangling Finish. Each of U, SO, MF, SEC has a
    single SS successor K. SO is Start On, soft here (hard in P6-02); MF Mandatory Finish; SEC Mandatory
    Start with a Finish On or Before secondary, so either option leaves it out. Denominator: the 5 tasks."""
    on = "2026-03-10 08:00"
    s = snap(
        [
            todo("U"),
            todo("SO", cstr_type="CS_MSO", cstr_date=on),
            todo("MF", cstr_type="CS_MANDFIN", cstr_date=on),
            todo("SEC", cstr_type="CS_MANDSTART", cstr_date=on, cstr_type2="CS_MEOB", cstr_date2=on),
            todo("K"),
        ],
        [("U", "K", "SS", 0), ("SO", "K", "SS", 0), ("MF", "K", "SS", 0), ("SEC", "K", "SS", 0)],
    )
    assert P6["P6-17"].params == {"ignore_soft_constraints": False, "ignore_hard_constraints": False}
    cases = {
        (False, False): ["MF", "SEC", "SO", "U"],
        (True, False): ["MF", "U"],
        (False, True): ["SO", "U"],
        (True, True): ["U"],
    }
    for (soft, hard), expected in cases.items():
        standard = _with_params("P6-17", ignore_soft_constraints=soft, ignore_hard_constraints=hard)
        r = run(standard, "P6-17", s)
        assert (counts(r), codes(r)) == ((len(expected), 5), expected), (soft, hard)


def test_p6_16_and_17_never_count_a_completed_task():
    """UNRESOLVED (docs/standards.md): no Oracle text takes completed tasks out of Dangling. Pinned reading:
    C (completed, FF predecessor only, SS successor only) is counted by neither check, whatever the
    in-progress option; it stays in the denominator."""
    s = snap([todo("P"), done("C"), todo("S")], [("P", "C", "FF", 0), ("C", "S", "SS", 0), ("P", "S", "FS", 0)])
    for standard in (P6, _with_params("P6-16", ignore_in_progress=False)):
        assert counts(run(standard, "P6-16", s)) == (0, 3)
    assert counts(run(P6, "P6-17", s)) == (0, 3)


def _with_link_to_second_project(text: str, pred_task_id: str, succ_task_id: str, link_type: str) -> str:
    """``text`` plus a TASKPRED row of project 2 whose predecessor is ``pred_task_id`` of project 1."""
    lines = text.splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="99", task_id=succ_task_id, pred_task_id=pred_task_id, proj_id="2", pred_proj_id="1")
    row.update(pred_type=f"PR_{link_type}", lag_hr_cnt="0")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    return "\n".join(lines) + "\n"


def test_p6_16_and_17_do_not_read_links_to_other_projects():
    """UNRESOLVED (docs/standards.md): the Dangling help (113174) does not say how P6 treats a link to an
    activity of another project. Pinned reading: P6-16 and P6-17 read the relationships of the project, a
    predecessor in another project of the file included, not one from a project not in the file nor a successor
    in another project, where P6-01 lets an external link pass (46291)."""
    # B: FF from A and FS from X9 of project 2 (not in the file). Only the FF is read: B is listed.
    s = snap([todo("A"), todo("B"), todo("C")], [("A", "B", "FF", 0), ("X9", "B", "FS", 0, "2"), ("B", "C", "FS", 0)])
    r = run(P6, "P6-16", s)
    assert (counts(r), codes(r)) == ((1, 3), ["B"])
    # A: its only predecessor is an FF from project 2. No predecessor read: not listed, P6-01 passes it.
    s = snap([todo("A"), todo("B")], [("X9", "A", "FF", 0, "2"), ("A", "B", "FS", 0)])
    assert counts(run(P6, "P6-16", s)) == (0, 2)
    assert codes(run(P6, "P6-01", s)) == ["B"]
    # A: SS to B, FS to Z of project 2 (in the file). Only the SS is read: A is listed.
    text = with_second_project(xer_text([todo("A"), todo("B")], [("A", "B", "SS", 0)]), "P2", ["Z"], DD)
    s = build_snapshot(parse_text(_with_link_to_second_project(text, "1", "100", "FS"), source="t.xer"), "T")
    assert s.activities.set_index("task_code").loc["A", "has_external_succ"]
    r = run(P6, "P6-17", s)
    assert (counts(r), codes(r)) == ((1, 2), ["A"])
    # A: its only predecessor is an FF from Z of project 2, in the file: read, so A is listed.
    text = with_second_project(xer_text([todo("A"), todo("B")], [("A", "B", "FS", 0)]), "P2", ["Z"], DD)
    lines = text.splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="9", task_id="1", pred_task_id="100", proj_id="1", pred_proj_id="2", pred_type="PR_FF")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    s = build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")
    assert codes(run(P6, "P6-16", s)) == ["A"]


def test_p6_12_and_13_with_the_planned_dates_baseline_reproduce_p6():
    """Report R1 (docs/standards.md) is reproduced exactly with the "planned dates in each file" baseline:
    the same late activities with the same finish variance to the hour, and the same BEI. P6 moves a
    not-started activity's planned dates with the schedule (variance 0) and freezes them at its actual
    start, so only an activity in progress drifts from them."""
    current = snap(
        [
            # in progress: planned finish frozen two weeks before the forecast finish -> late, 10 wd
            active("RUN", target_end_date="2026-02-27 17:00", early_end_date="2026-03-13 17:00"),
            # not started: planned dates follow the schedule -> on time
            todo("WAIT", target_end_date="2026-03-13 17:00", early_end_date="2026-03-13 17:00"),
            done("DONE", target_end_date="2026-02-13 17:00"),
        ]
    )
    baseline = Baseline.planned(current)
    late = run(P6, "P6-12", current, baseline)
    assert counts(late) == (1, 2)  # completed activities are not checked
    assert codes(late) == ["RUN"]
    assert late.flagged.iloc[0]["finish_variance_wd"] == pytest.approx(-10)  # P6: -80 h on an 8 h day
    bei = run(P6, "P6-13", current, baseline)
    assert counts(bei) == (1, 3)  # completed / every activity of the baseline (the file itself)
