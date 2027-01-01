"""Each rule on a hand-made schedule small enough to count by eye.

The cases target where P6 and DCMA disagree, since that is where a wrong population
or exemption would silently shift a result.
"""

import re

import pandas as pd
import pytest
from rulekit import STANDARDS, codes, counts, links, run
from xerkit import FM, SM, active, done, hours, snap, todo, with_second_project, xer_text

from xerscope.analysis import AnalysisContext, Baseline, builtin_standards, run_metric
from xerscope.analysis.schedule.cpm import critical_path_test
from xerscope.xer import build_snapshot, parse_text

P6 = STANDARDS["P6"]
DCMA = STANDARDS["DCMA"]


# --- logic --------------------------------------------------------------------------------

LOGIC = snap(
    [
        done("D0"),
        active("S1"),
        todo("M0", task_type="TT_Mile", target_drtn_hr_cnt="0"),
        todo("A"),
        todo("B"),
        todo("C"),
        todo("F", task_type="TT_FinMile", target_drtn_hr_cnt="0", early_end_date="2026-04-30 17:00"),
    ],
    [("D0", "A", "FS", 0), ("A", "B", "SS", 8), ("B", "F", "FS", 0), ("M0", "C", "FS", 0), ("S1", "B", "FS", 0)],
)


def test_p6_logic_exemptions():
    """101248: "Started activities and start milestones are not required by this analysis to have predecessors."
    And: "Completed activities and WBS summary activities are not included in this analysis."
    The P6 Professional reports exempt only the started ones: a 26.8 report lists a not-started start
    milestone without predecessor (test_p6_checksched.py), and the r22.12 report analysed by Ten Six
    (tensix.com/using-the-p6-check-schedule-tool/) notes "The W1000 Notice to Proceed task
    has no predecessor and the W1030 Project Complete task has no successor."
    """
    # S1: started, no predecessor -> passes; M0: start milestone, not started -> flagged; C has no
    # successor; F: finish milestone with no successor -> flagged; A only drives B via SS (not an open end).
    r = run(P6, "P6-01", LOGIC)
    assert codes(r) == ["C", "F", "M0"]
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))["M0"] == "no predecessor"
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))["F"] == "no successor"
    assert r.denominator == 6  # D0 removed (actual finish)


def test_p6_logic_flags_the_finish_milestone_without_successor():
    """Ten Six: "the schedule would have passed if not for the Project Complete milestone with no successor." """
    s = snap(
        [
            todo("Start", task_type="TT_Mile", target_drtn_hr_cnt="0"),
            todo("A"),
            todo("B"),
            todo("Finish", task_type="TT_FinMile", target_drtn_hr_cnt="0"),
        ],
        [("Start", "A", "FS", 0), ("A", "B", "FS", 0), ("B", "Finish", "FS", 0)],
    )
    r = run(P6, "P6-01", s)
    # Finish has no successor; Start, not started, has no predecessor (test_p6_logic_exemptions)
    assert codes(r) == ["Finish", "Start"]
    assert (r.numerator, r.denominator) == (2, 4)


def test_dcma_01_follows_pam_200_1():
    """DCMA-EA PAM 200.1 (Oct 2012) 4.1: "Any incomplete task that is missing a predecessor and/or a
    successor is included in this metric."

    4.0 excludes completed tasks, LOE, subprojects and milestones; 4.1 has no project start/finish
    exemption and no "dangling" (an SS-only finish) case: only a missing predecessor or successor counts.
    """
    r = run(DCMA, "DCMA-01", LOGIC)
    # Population: D0 (complete), M0 and F (milestones) are out; S1, A, B, C remain -> 4.
    # S1: started, no predecessor (no exemption for the project start). C: no successor.
    # A drives B by SS only: it has a successor, so it is not flagged (no "dangling").
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "S1": "no predecessor",
        "C": "no successor",
    }
    assert (r.numerator, r.denominator) == (2, 4)


@pytest.mark.oracle("standard")
def test_dcma_01_counts_a_link_to_another_project_as_logic():
    """DCMA-01 (dcma_01_logic docstring): "a link to another project counts as logic". An external
    predecessor answers the predecessor test of its task, an external successor the successor test, and
    each only its own end."""

    # A: external predecessor X9 and successor B, passes; B: predecessor A, no successor, flagged -> 1 / 2
    r = run(DCMA, "DCMA-01", snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("X9", "A", "FS", 0, "2")]))
    assert (dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)), counts(r)) == (
        {"B": "no successor"},
        (1, 2),
    )
    # B: predecessor A and an external successor Y1 (a task of project 2 that B drives, written as a
    # TASKPRED row of project 2), passes; A: no predecessor, flagged -> 1 / 2
    text = with_second_project(
        xer_text([todo("A"), todo("B")], [("A", "B", "FS", 0)]), "P2", ["Y1"], "2026-03-02 08:00"
    )
    lines = text.splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="99", task_id="100", pred_task_id=snap([todo("A"), todo("B")]).by_code.at["B", "task_id"])
    row.update(proj_id="2", pred_proj_id="1", pred_type="PR_FS", lag_hr_cnt="0")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    with_successor = build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")
    assert with_successor.by_code.at["B", "has_external_succ"]
    r = run(DCMA, "DCMA-01", with_successor)
    assert (dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)), counts(r)) == (
        {"A": "no predecessor"},
        (1, 2),
    )
    # an external predecessor alone leaves A without a successor
    only_predecessor = run(DCMA, "DCMA-01", snap([todo("A")], [("X9", "A", "FS", 0, "2")]))
    assert (codes(only_predecessor), counts(only_predecessor)) == (["A"], (1, 1))


def test_missing_logic_keeps_exemptions_and_dangling_for_custom_standards():
    """The parameters DCMA-01 no longer uses stay available (custom-template.toml CUS-01)."""
    from xerscope.analysis.quality.rules import RULES

    r = RULES["missing_logic"].function(
        AnalysisContext(LOGIC),
        exclude=["complete", "loe"],
        pred_exempt=["project_start"],
        succ_exempt=["project_finish"],
        dangling=True,
    )
    # The pre-PAM 200.1 DCMA-01 result on LOGIC, unchanged: D0 (complete) out -> 6 checked;
    # A drives B by SS only, so it is a dangling finish.
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "S1": "no predecessor",
        "M0": "no predecessor",
        "C": "no successor",
        "A": "dangling finish (no FS/FF successor)",
    }
    assert r.denominator == 6


def _dangling_start_of_m0(exempt, link):
    """The reason M0, a start milestone, is flagged by ``missing_logic`` with ``dangling``, or None. A comes first
    (the project's start) and M0 has ``link`` from it (None: no predecessor); Z closes the network."""
    from xerscope.analysis.quality.rules import RULES

    links = [("A", "Z", "FS", 0), ("M0", "Z", "FS", 0)] + ([("A", "M0", link, 0)] if link else [])
    milestone = todo("M0", **SM, early_start_date="2026-03-03 08:00")
    r = RULES["missing_logic"].function(
        AnalysisContext(snap([todo("A"), milestone, todo("Z")], links)),
        pred_exempt=["project_start"] + (["start_milestone"] if exempt else []),
        succ_exempt=["project_finish"],
        dangling=True,
    )
    return dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)).get("M0")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("exempt", "link", "reason"),
    [
        (True, None, None),
        (True, "FF", "dangling start (no FS/SS predecessor)"),
        (True, "FS", None),
        (False, None, "no predecessor"),
        (False, "FF", "dangling start (no FS/SS predecessor)"),
        (False, "FS", None),
    ],
)
def test_missing_logic_finds_no_dangling_end_without_a_link(exempt, link, reason):
    """``dangling`` flags "a start not driven by any FS/SS predecessor" (the rule's docstring), and the rule
    ``dangling`` leaves a task with no logic on that end to ``missing_logic``: an exemption from having a
    predecessor is not turned into a dangling one."""
    assert _dangling_start_of_m0(exempt, link) == reason


@pytest.mark.oracle("standard")
def test_missing_logic_finds_no_dangling_finish_on_an_exempt_activity_without_successor():
    """The finish side of the same rule: S, started and without successor, is passed by ``succ_exempt``."""
    from xerscope.analysis.quality.rules import RULES

    last = todo("Z", early_end_date="2026-03-27 17:00")
    s = snap([todo("A"), active("S"), last], [("A", "S", "FS", 0), ("A", "Z", "FS", 0)])
    r = RULES["missing_logic"].function(
        AnalysisContext(s), pred_exempt=["project_start"], succ_exempt=["started", "project_finish"], dangling=True
    )
    assert (codes(r), counts(r)) == ([], (0, 3))


@pytest.mark.oracle("standard")
def test_missing_logic_dangling_start_ignores_a_started_task():
    """With dangling=True a task whose only predecessor is FF has a dangling start (no FS/SS predecessor), unless it
    has started: its start is an actual date. S and N both follow P by FF only; S has started, N has not. P has no
    predecessor and Z no successor, both exempt as the project start and finish."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [todo("P"), active("S"), todo("N"), todo("Z")],
        [("P", "S", "FF", 0), ("P", "N", "FF", 0), ("S", "Z", "FS", 0), ("N", "Z", "FS", 0)],
    )
    r = RULES["missing_logic"].function(
        AnalysisContext(s),
        exclude=["complete", "loe"],
        pred_exempt=["project_start"],
        succ_exempt=["project_finish"],
        dangling=True,
    )
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "N": "dangling start (no FS/SS predecessor)"
    }


def test_dangling_start_and_finish_rule():
    # Not a P6 Professional 24 check (EPPM only): kept as a rule for your own standard.
    from xerscope.analysis.quality.rules import RULES

    def dangling(s, end):
        return sorted(RULES["dangling"].function(AnalysisContext(s), end=end).flagged["task_code"])

    assert dangling(LOGIC, "finish") == ["A"]  # A -> B is SS only
    assert dangling(snap([todo("A"), todo("B")], [("A", "B", "FF", 0)]), "start") == ["B"]


def test_external_successor_passes_p6_logic():
    text_tasks = [todo("A"), todo("B")]
    s = snap(text_tasks, [("A", "B", "FS", 0), ("X9", "A", "FS", 0, "2")])  # A has an external predecessor
    r = run(P6, "P6-01", s)
    assert codes(r) == ["B"]  # A passes thanks to the external link; B has no successor


def test_p6_01_external_link_passes_only_its_own_end():
    """UNRESOLVED (docs/standards.md): 46291 'Activities with external predecessors or successors pass the
    check'. Pinned reading: A's external predecessor answers the predecessor test only; A, with no
    successor, is still listed."""
    r = run(P6, "P6-01", snap([todo("A")], [("X9", "A", "FS", 0, "2")]))
    assert (counts(r), codes(r)) == ((1, 1), ["A"])


def test_external_link_counts_only_when_the_option_says_so():
    from xerscope.analysis.quality.rules import RULES

    s = snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("X9", "A", "FS", 0, "2")])
    r = RULES["missing_logic"].function(AnalysisContext(s), exclude=[], external_passes=False)
    assert sorted(r.flagged["task_code"]) == ["A", "B"]  # A: the external link no longer counts


def test_link_to_an_activity_not_in_the_file_is_dropped():
    # TASKPRED names a predecessor id no TASK row has (an export of one project out of a
    # linked set): the link is not logic P6 can schedule, so it counts for no check.
    s = snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("999", "A", "FS", 8)])
    assert len(s.relationships) == 1
    assert any("not in the file" in w for w in s.warnings)
    assert codes(run(P6, "P6-01", s)) == ["A", "B"]  # A has no predecessor after all; B no successor
    assert run(P6, "P6-08", s).denominator == 1  # the lagged ghost link is not in the population


# --- relationships -------------------------------------------------------------------------

LINKS = snap(
    [done("D1"), done("D2"), todo("A"), todo("B")],
    [
        ("D1", "D2", "FS", 16),
        ("D2", "A", "FS", 400),
        ("A", "D1", "SS", 8),
        ("A", "B", "FS", -8),
        ("D1", "B", "FF", 352),
    ],
)


def test_link_populations_differ():
    # P6 drops only links between two finished activities (D1->D2); DCMA drops every link
    # into finished work (D1->D2 and the out-of-sequence A->D1).
    assert run(P6, "P6-08", LINKS).denominator == 4
    assert run(DCMA, "DCMA-03", LINKS).denominator == 3


def test_lead_long_lag_and_fs_share():
    assert run(DCMA, "DCMA-02", LINKS).numerator == 1  # A->B -8 h
    long = run(P6, "P6-05", LINKS)  # > 352 h: 400 yes, 352 no
    assert [(r.pred_code, r.succ_code) for r in long.flagged.itertuples()] == [("D2", "A")]
    fs = run(DCMA, "DCMA-04", LINKS)  # D2->A FS, A->B FS, D1->B FF
    assert (fs.numerator, fs.denominator) == (2, 3)
    assert fs.value == pytest.approx(200 / 3)


@pytest.mark.oracle("standard")
def test_dcma_02_and_03_count_a_lead_and_a_lag_of_half_an_hour():
    """PAM 200.1 §4.2 counts a lead (negative lag) and §4.3 a lag, whatever their length.
    A -> B: lead of 0.5 h. B -> C: lag of 0.5 h. C -> D: neither. One lead and one lag of 3 links."""
    s = snap(
        [todo("A"), todo("B"), todo("C"), todo("D")],
        [("A", "B", "FS", -0.5), ("B", "C", "FS", 0.5), ("C", "D", "FS", 0)],
    )
    leads, lags = run(DCMA, "DCMA-02", s), run(DCMA, "DCMA-03", s)
    assert links(leads) == [("A", "B")] and counts(leads) == (1, 3)
    assert links(lags) == [("B", "C")] and counts(lags) == (1, 3)


def test_dcma_02_03_04_follow_pam_200_1():
    """DCMA-EA PAM 200.1 (Oct 2012) 4.2: "the number of logic links with a lead (negative lag) in
    predecessor relationships for incomplete tasks"; 4.3: "the number of lags in predecessor logic
    relationships for incomplete tasks"; 4.4: "a count of incomplete tasks containing each type of
    logic link".

    4.0 excludes completed tasks, LOE, subprojects and milestones, so a link counts when its
    successor is a retained task. A link whose predecessor is a milestone still counts (M->C).
    """
    s = snap(
        [done("D1"), done("D2"), todo("A"), todo("B"), todo("C"), todo("M", task_type="TT_FinMile")],
        [
            ("D1", "D2", "FS", 16),  # out: successor complete
            ("D2", "A", "FS", 400),  # in: lag
            ("A", "D1", "SS", 8),  # out: successor complete
            ("A", "B", "FS", -8),  # in: lead
            ("D1", "B", "FF", 352),  # in: lag, not FS
            ("B", "M", "FS", 8),  # out: successor is a milestone
            ("M", "C", "FS", 8),  # in: predecessor milestone still counts
        ],
    )
    leads = run(DCMA, "DCMA-02", s)
    assert links(leads) == [("A", "B")]
    assert counts(leads) == (1, 4)
    lags = run(DCMA, "DCMA-03", s)
    assert links(lags) == [("D1", "B"), ("D2", "A"), ("M", "C")]
    assert counts(lags) == (3, 4)
    fs = run(DCMA, "DCMA-04", s)
    assert links(fs) == [("D1", "B")]  # the only link that is not FS
    assert counts(fs) == (3, 4)


# --- constraints, float, durations ------------------------------------------------------------


def test_constraint_sets_differ_between_p6_and_dcma():
    s = snap(
        [
            todo("MS", cstr_type="CS_MSO", cstr_date="2026-04-01 08:00"),
            todo("MF", cstr_type="CS_MANDFIN", cstr_date="2026-04-01 17:00"),
            todo("LB", cstr_type="CS_MEOB", cstr_date="2026-04-01 17:00"),
            active("ST", cstr_type="CS_MSOA", cstr_date="2026-02-23 08:00"),
            todo("SEC", cstr_type2="CS_MANDSTART", cstr_date2="2026-04-01 08:00"),
        ]
    )
    # P6 Professional: Start On / Finish On are hard; secondary counts; ST: start constraint ignored once started
    assert codes(run(P6, "P6-02", s)) == ["MF", "MS", "SEC"]
    assert codes(run(P6, "P6-03", s)) == ["LB"]
    assert codes(run(DCMA, "DCMA-05", s)) == ["LB", "MF", "MS", "SEC"]


def test_dcma_05_follows_pam_200_1():
    """DCMA-EA PAM 200.1 (Oct 2012) 4.5: "Divide the total number of hard constraints by the number of
    incomplete tasks."

    Hard constraints are MFO, MSO, SNLT and FNLT (a started task is not exempt); soft ones (SNET,
    FNET, ASAP) are not. 4.0 excludes completed tasks, LOE, subprojects and milestones: MSF, a finish
    milestone with FNLT, is out of numerator and population. SEC, whose only hard constraint is the
    secondary one, is counted by xerscope's reading, not by the pamphlet, which does not mention
    secondary constraints (UNRESOLVED, dcma_05_hard_constraints).
    """
    s = snap(
        [
            todo("MS", cstr_type="CS_MSO", cstr_date="2026-04-01 08:00"),
            todo("MF", cstr_type="CS_MANDFIN", cstr_date="2026-04-01 17:00"),
            todo("LB", cstr_type="CS_MEOB", cstr_date="2026-04-01 17:00"),
            todo("SEC", cstr_type2="CS_MANDSTART", cstr_date2="2026-04-01 08:00"),
            active("STB", cstr_type="CS_MSOB", cstr_date="2026-03-09 08:00"),
            active("ST", cstr_type="CS_MSOA", cstr_date="2026-02-23 08:00"),
            todo(
                "MSF",
                task_type="TT_FinMile",
                target_drtn_hr_cnt="0",
                cstr_type="CS_MEOB",
                cstr_date="2026-04-01 17:00",
            ),
        ]
    )
    r = run(DCMA, "DCMA-05", s)
    assert codes(r) == ["LB", "MF", "MS", "SEC", "STB"]
    assert (r.numerator, r.denominator) == (5, 6)
    # the "Secondary constraint" column names the secondary type: SEC has only that one, MS only a primary
    flagged = r.flagged.set_index("task_code")
    assert flagged.at["SEC", "constraint2"] == "Mandatory start"
    assert pd.isna(flagged.at["MS", "constraint2"])


@pytest.mark.oracle("characterization")
def test_secondary_constraint_characterization():
    """UNRESOLVED (p6_02_hard_constraints, dcma_05_hard_constraints): no text says how a secondary
    constraint is counted. Pinned reading, five tasks:
    SEC, Mandatory Start as secondary only: hard for P6-02 and DCMA-05.
    BOTH, Start On or Before primary and Finish On or Before secondary: two soft constraints for P6,
    one task in P6-03; two hard constraints for DCMA, one task in DCMA-05.
    STARTED, in progress, Start On or Before as secondary only: a start constraint on a started task,
    ignored by P6-03 (46285), counted by DCMA-05.
    SOFT2, Start On or After as secondary only: soft for P6-03, not hard for DCMA-05.
    NONE: no constraint.
    """
    on = "2026-04-01 08:00"
    s = snap(
        [
            todo("SEC", cstr_type2="CS_MANDSTART", cstr_date2=on),
            todo("BOTH", cstr_type="CS_MSOB", cstr_date=on, cstr_type2="CS_MEOB", cstr_date2="2026-04-10 17:00"),
            active("STARTED", cstr_type2="CS_MSOB", cstr_date2="2026-02-23 08:00"),
            todo("SOFT2", cstr_type2="CS_MSOA", cstr_date2=on),
            todo("NONE"),
        ]
    )
    expected = {
        (P6, "P6-02"): (1, ["SEC"]),
        (P6, "P6-03"): (2, ["BOTH", "SOFT2"]),
        (DCMA, "DCMA-05"): (3, ["BOTH", "SEC", "STARTED"]),
    }
    for (standard, metric), (found, flagged) in expected.items():
        r = run(standard, metric, s)
        assert ((r.numerator, r.denominator), codes(r)) == ((found, 5), flagged), metric


@pytest.mark.oracle("characterization")
def test_secondary_hard_constraint_on_a_started_task_characterization():
    """UNRESOLVED (p6_02_hard_constraints, dcma_05_hard_constraints), a started task whose only hard
    constraint is the secondary one. Pinned reading, three tasks:
    STARTED, in progress, Mandatory Start as secondary: a start constraint on a started task, ignored
    by P6-02 (46286), counted by DCMA-05.
    FINISH, in progress, Mandatory Finish as secondary: counted by both.
    NONE: no constraint.
    """
    s = snap(
        [
            active("STARTED", cstr_type2="CS_MANDSTART", cstr_date2="2026-02-23 08:00"),
            active("FINISH", cstr_type2="CS_MANDFIN", cstr_date2="2026-04-01 17:00"),
            todo("NONE"),
        ]
    )
    r = run(P6, "P6-02", s)
    assert ((r.numerator, r.denominator), codes(r)) == ((1, 3), ["FINISH"])
    r = run(DCMA, "DCMA-05", s)
    assert ((r.numerator, r.denominator), codes(r)) == ((2, 3), ["FINISH", "STARTED"])


def test_float_threshold_in_hours_vs_working_days():
    # 10 h/day calendar: 400 h = 40 working days. P6 (> 352 h) flags it, DCMA (> 44 d) does not.
    s = snap(
        [
            todo("A", clndr_id="C10", total_float_hr_cnt="400"),
            todo("B", total_float_hr_cnt="353"),
            todo("C", total_float_hr_cnt="352"),
            todo("N", total_float_hr_cnt="-8"),
        ]
    )
    assert codes(run(P6, "P6-06", s)) == ["A", "B"]
    assert codes(run(DCMA, "DCMA-06", s)) == ["B"]  # 353 / 8 = 44.1 d
    assert codes(run(P6, "P6-14", s)) == ["N"]


def test_p6_06_and_14_say_how_many_tasks_have_no_total_float():
    """113175: 'activities calculated by the scheduler to have a float'; P6's handling of a task with no
    float is not documented. Count unchanged (U stays in the denominator), the note gives it."""
    s = snap(
        [todo("A", total_float_hr_cnt="400"), todo("N", total_float_hr_cnt="-8"), todo("U", total_float_hr_cnt="")]
    )
    for metric_id, flagged in (("P6-06", ["A"]), ("P6-14", ["N"])):
        r = run(P6, metric_id, s)
        assert (counts(r), codes(r)) == ((1, 3), flagged), metric_id
        assert "1 task(s) without total float: not judged, still counted" in r.note, metric_id
    assert not run(P6, "P6-14", snap([todo("A", total_float_hr_cnt="0")])).note


def test_the_x_threshold_is_the_same_in_p6_toml_and_in_the_rules():
    """352 h is written in p6.toml (the value used) and as the rules' default (check_schedule.LARGE_HOURS,
    used when a standard sets no x): one cannot move without the other."""
    from xerscope.analysis.quality.p6.check_schedule import LARGE_HOURS
    from xerscope.analysis.quality.rules import RULES

    for metric_id in ("P6-04", "P6-05", "P6-06"):
        metric = P6[metric_id]
        assert metric.params["limit_hours"] == RULES[metric.rule].params["limit_hours"] == LARGE_HOURS, metric_id


def test_the_x_threshold_of_the_built_in_checks_is_a_parameter():
    """The dialog's x (P6, hours) and DCMA's 44 days are parameters: the default is the standard's
    value, another value moves the count. Float 400 h (C10 = 40 d), 353 h (44.1 d), 352 h, 160 h (20 d)."""
    import dataclasses

    s = snap(
        [
            todo("A", clndr_id="C10", total_float_hr_cnt="400"),
            todo("B", total_float_hr_cnt="353"),
            todo("C", total_float_hr_cnt="352"),
            todo("D", total_float_hr_cnt="160"),
        ]
    )

    def with_limit(std, metric_id, **params):
        metric = dataclasses.replace(std[metric_id], params=params)
        return run_metric(metric, AnalysisContext(s))

    assert codes(run(P6, "P6-06", s)) == ["A", "B"]  # default x = 352 h
    assert codes(with_limit(P6, "P6-06", limit_hours=200)) == ["A", "B", "C"]
    assert codes(with_limit(P6, "P6-06", limit_hours=400)) == []
    assert codes(run(DCMA, "DCMA-06", s)) == ["B"]  # default 44 d
    assert codes(with_limit(DCMA, "DCMA-06", limit_days=20)) == ["A", "B", "C"]  # 40, 44.1, 44 > 20; D = 20 is not


def test_dcma_06_07_follow_pam_200_1():
    """DCMA-EA PAM 200.1 (Oct 2012) 4.6: "An incomplete task with total float greater than 44 working
    days (2 months) is counted in this metric." 4.7: "An incomplete task with total float less than 0
    working days is included in this metric."

    4.0 excludes completed tasks, LOE, subprojects and milestones: the milestones MH (high float) and
    MN (negative float) are out of numerator and population. Float is in the task's calendar days.
    """
    s = snap(
        [
            todo("A", clndr_id="C10", total_float_hr_cnt="400"),  # 40 d
            todo("B", total_float_hr_cnt="353"),  # 44.1 d
            todo("C", total_float_hr_cnt="352"),  # 44 d
            todo("N", total_float_hr_cnt="-8"),
            todo("MH", task_type="TT_FinMile", target_drtn_hr_cnt="0", total_float_hr_cnt="400"),
            todo("MN", task_type="TT_FinMile", target_drtn_hr_cnt="0", total_float_hr_cnt="-8"),
        ]
    )
    high = run(DCMA, "DCMA-06", s)
    assert (codes(high), high.denominator) == (["B"], 4)
    neg = run(DCMA, "DCMA-07", s)
    assert (codes(neg), neg.denominator) == (["N"], 4)


def test_large_duration_remaining_vs_original():
    s = snap(
        [
            active("A", target_drtn_hr_cnt="800", remain_drtn_hr_cnt="100"),
            todo("B", target_drtn_hr_cnt="360", remain_drtn_hr_cnt="360"),
            todo("M", task_type="TT_FinMile", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0"),
        ]
    )
    assert codes(run(P6, "P6-04", s)) == ["B"]  # remaining > 352 h
    assert run(P6, "P6-04", s).denominator == 2  # milestone out: Ten Six P6 r22.12 report, EPPM 46282 (101248 silent)
    assert codes(run(DCMA, "DCMA-08", s, Baseline.planned(s))) == ["A", "B"]  # baseline > 44 d


BL8 = snap(
    [todo("A", target_drtn_hr_cnt="800"), todo("B", target_drtn_hr_cnt="360"), todo("C", target_drtn_hr_cnt="352")]
)


def test_dcma_08_uses_the_baseline_duration_not_the_re_estimated_one():
    """PAM 200.1 4.8: baseline duration > 44 wd. A was re-estimated to 50 d (still flagged: baseline 100 d);
    B shrank to 10 d (flagged: baseline 45 d); C is 44 d (not above). NEWD (800 h) is not in the baseline: it
    has no baseline duration so it is not flagged, but it stays in the denominator (incomplete, not excluded).
    The milestone is excluded. Without a baseline the check is n/a."""
    s = snap(
        [
            active("A", target_drtn_hr_cnt="400"),
            todo("B", target_drtn_hr_cnt="80"),
            todo("C", target_drtn_hr_cnt="352"),
            todo("M", task_type="TT_FinMile", target_drtn_hr_cnt="0"),
            todo("NEWD", target_drtn_hr_cnt="800"),
        ]
    )
    r = run(DCMA, "DCMA-08", s, Baseline.from_snapshot(BL8))
    assert codes(r) == ["A", "B"]
    assert counts(r) == (2, 4)
    n = run(DCMA, "DCMA-08", s)
    assert (n.status, n.numerator, n.note) == ("n/a", None, "needs a baseline")


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(
    ("in_baseline", "expected", "note"),
    [
        ([], ("n/a", None, None), "no open task has a baseline duration"),
        (["A"], ("pass", 0, 2), "1 without a baseline duration (kept in the checked population, cannot be flagged)"),
        (["A", "B"], ("pass", 0, 2), ""),
    ],
)
def test_dcma_08_says_which_open_tasks_have_no_baseline_duration(in_baseline, expected, note):
    """PAM 200.1 §4.8 counts baseline durations above 44 days and is silent on a task without one. None for any
    open task is no baseline for this metric (n/a, as without a baseline file); where some have one, the others
    stay in the base and the note counts them. A and B last 8 h in the baseline that holds them."""
    held = [todo(code, **hours(8)) for code in in_baseline]
    baseline = Baseline.from_snapshot(snap([*held, todo("OTHER", **hours(8))]))
    r = run(DCMA, "DCMA-08", snap([todo("A", **hours(800)), todo("B", **hours(800))]), baseline)
    assert (r.status, r.numerator, r.denominator) == expected
    assert r.note == note


@pytest.mark.oracle("characterization")
def test_dcma_08_with_no_open_task_has_nothing_to_check():
    """A population left empty by §4.0 is not a missing baseline."""
    s = snap([done("A")])
    r = run(DCMA, "DCMA-08", s, Baseline.from_snapshot(s))
    assert (r.status, r.denominator, r.note) == ("n/a", 0, "nothing to check")


@pytest.mark.oracle("characterization")
def test_generic_duration_rule_on_the_baseline_duration_converts_hours_to_days():
    """The generic ``duration`` rule with field="baseline" (``duration`` docstring): in days the baseline hours are
    divided by the task's hours per day (8 h). Baseline BL8: A 800 h = 100 d, B 360 h = 45 d, C 352 h = 44 d.
    Above 44 d flags A and B, not C (44 is not above); above 352 h flags A and B, not C. NEWD is not in the
    baseline: never flagged, but it stays in the denominator."""
    import dataclasses

    s = snap([todo("A"), todo("B"), todo("C"), todo("NEWD", target_drtn_hr_cnt="800")])
    baseline = Baseline.from_snapshot(BL8)
    on_baseline = dataclasses.replace(
        STANDARDS["DCMA"]["DCMA-08"],
        rule="duration",
        params={"field": "baseline", "unit": "days", "op": ">", "value": 44},
    )
    in_days = run_metric(on_baseline, AnalysisContext(s, baseline=baseline))
    assert (codes(in_days), counts(in_days)) == (["A", "B"], (2, 4))
    in_hours = dataclasses.replace(on_baseline, params={**on_baseline.params, "unit": "hours", "value": 352})
    result = run_metric(in_hours, AnalysisContext(s, baseline=baseline))
    assert (codes(result), counts(result)) == (["A", "B"], (2, 4))
    without = run_metric(on_baseline, AnalysisContext(s))
    assert (without.status, without.note) == ("n/a", "needs a baseline")


# --- progress, resources --------------------------------------------------------------------


def test_invalid_progress_dates():
    s = snap(
        [
            todo("EARLY", early_start_date="2026-02-27 08:00"),
            active("RUN", restart_date="2026-02-26 08:00", reend_date="2026-02-27 17:00"),
            active("LATE", restart_date="2026-02-27 08:00", reend_date="2026-03-05 17:00"),  # not re-scheduled
            done("FUT", act_end_date="2026-03-04 17:00"),
            done("OK"),
            todo("FINE"),
        ]
    )
    # Pro 24 help (101248): in progress = remaining early start before the data date; P6 reports the
    # forecast (P6-10a) and the actual (P6-10b) halves on two lines
    assert codes(run(P6, "P6-10a", s)) == ["EARLY", "LATE", "RUN"]
    assert codes(run(P6, "P6-10b", s)) == ["FUT"]
    assert run(P6, "P6-10a", s).denominator == run(P6, "P6-10b", s).denominator == 5  # OK finished: removed
    assert run(DCMA, "DCMA-09", s).numerator == 2  # remaining finish: LATE passes; FUT complete: out (§4.0)


@pytest.mark.oracle("standard")
def test_dcma_09_names_why_a_progress_date_is_invalid():
    """PAM 200.1 4.9: a forecast before the status date, an actual beyond it, or both. The status date is Mon
    2026-03-02 08:00. EARLY forecasts a start on 02-27; FUT is incomplete with an actual start on 03-04;
    BOTH has a remaining finish on 02-27 and an actual start on 03-04."""
    s = snap(
        [
            todo("EARLY", early_start_date="2026-02-27 08:00"),
            active("FUT", act_start_date="2026-03-04 08:00"),
            active(
                "BOTH",
                act_start_date="2026-03-04 08:00",
                restart_date="2026-02-26 08:00",
                reend_date="2026-02-27 17:00",
            ),
        ]
    )
    r = run(DCMA, "DCMA-09", s)
    reasons = dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))
    assert reasons == {
        "EARLY": "forecast before status date",
        "FUT": "actual after status date",
        "BOTH": "forecast before and actual after status date",
    }


@pytest.mark.oracle("characterization")
def test_dcma_01_counts_a_link_to_a_level_of_effort_as_logic():
    """UNRESOLVED (PAM 200.1 §4.1 says "a predecessor and/or a successor"): P has only a level of effort as
    predecessor and S only one as successor, and neither is open; the two other ends, with no link, are."""
    s = snap([todo("L", task_type="TT_LOE"), todo("P"), todo("S")], [("L", "P", "SS", 0), ("S", "L", "FF", 0)])
    r = run(DCMA, "DCMA-01", s)
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "P": "no successor",
        "S": "no predecessor",
    }


def _blank_forecasts():
    """Data date Mon 2026-03-02 08:00. NOFINISH has no forecast finish, NOSTART (not started) no forecast start
    but a finish; RUN is started, so its start is not a forecast; LATE is flagged and has no finish either."""
    blank_start = dict(early_start_date="", restart_date="", target_start_date="")
    blank_finish = dict(early_end_date="", reend_date="", target_end_date="")
    return [
        todo("NOFINISH", **blank_finish),
        todo("NOSTART", **blank_start),
        active("RUN", **blank_start),
        todo("LATE", early_start_date="2026-02-27 08:00", **blank_finish),
        todo("OK"),
    ]


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(("standard", "metric_id"), [(DCMA, "DCMA-09"), (P6, "P6-10a")])
def test_invalid_dates_say_how_many_tasks_have_no_forecast_date(standard, metric_id):
    """A blank forecast date is neither before the status date nor after it: the task is not judged on it and
    the note says how many such tasks pass, NOFINISH and NOSTART here (LATE is flagged already)."""
    r = run(standard, metric_id, snap(_blank_forecasts()))
    assert (codes(r), r.denominator) == (["LATE"], 5)
    assert "2 task(s) without a forecast date: not judged, still counted" in r.note
    complete = run(standard, metric_id, snap([todo("OK")]))
    assert "without a forecast date" not in complete.note


@pytest.mark.oracle("characterization")
def test_dcma_11_says_how_many_due_tasks_have_no_finish_date():
    """Both are due by the status date; NOFINISH has no forecast finish, so it cannot be judged late."""
    due = dict(early_start_date="2026-02-16 08:00", early_end_date="2026-02-20 17:00")
    baseline = Baseline.from_snapshot(snap([todo("NOFINISH", **due), todo("OK", **due)]))
    blank = dict(early_end_date="", reend_date="", target_end_date="")
    r = run(DCMA, "DCMA-11", snap([todo("NOFINISH", **blank), todo("OK", **due)]), baseline)
    assert (codes(r), r.denominator) == ([], 2)
    assert r.note.endswith("1 task(s) without a finish date: not judged, still counted")


def test_dcma_09_follows_pam_200_1():
    """DCMA-EA PAM 200.1 (Oct 2012) 4.9: "Incomplete tasks that have a forecast start/finish date prior to
    the IMS status date, or has an actual start/finish date beyond the IMS status date are included in
    this metric."

    4.0: "This analysis should exclude Completed tasks, LOE tasks, Subprojects (called Summary tasks in
    MS Project), and Milestones." FUT, complete with an actual finish beyond the status date, is out:
    the metric's subject is "Incomplete tasks" (DECM 06A506a and P6-10b report that date).
    """
    s = snap(
        [
            todo("EARLY", early_start_date="2026-02-27 08:00"),  # forecast start before DD: flagged
            active("RUN", restart_date="2026-02-26 08:00", reend_date="2026-02-27 17:00"),  # remaining finish: flagged
            todo("MEARLY", task_type="TT_Mile", target_drtn_hr_cnt="0", early_start_date="2026-02-27 08:00"),
            done("OK"),  # finished 2026-02-13, before DD: out
            done("FUT", act_end_date="2026-03-04 17:00"),  # complete: out, even with an actual beyond DD
            todo("FINE"),
            todo("LOE", task_type="TT_LOE", early_start_date="2026-02-27 08:00"),
        ]
    )
    r = run(DCMA, "DCMA-09", s)
    # Population: EARLY, RUN, FINE = 3 (MEARLY milestone, OK and FUT complete, LOE out).
    assert codes(r) == ["EARLY", "RUN"]
    assert (r.numerator, r.denominator) == (2, 3)


def _resources(tasks, assign=(), costs=()):
    """DCMA-10 on open tasks of 80 h with those TASKRSRC and PROJCOST rows."""
    return run(DCMA, "DCMA-10", snap([todo(code) for code in tasks], assign=list(assign), costs=list(costs)))


ASSIGNMENT_AMOUNTS = ["target_qty", "act_reg_qty", "act_ot_qty", "remain_qty"]
ASSIGNMENT_COSTS = ["target_cost", "act_reg_cost", "act_ot_cost", "remain_cost"]
EXPENSE_COSTS = ["target_cost", "act_cost", "remain_cost"]


def _zeros(task_code, columns, **amounts):
    return {"task_code": task_code, **dict.fromkeys(columns, "0"), **amounts}


@pytest.mark.oracle("standard")
def test_dcma_10_asks_for_dollars_or_hours_not_for_a_row():
    """PAM 200.1 §4.10: "all tasks with durations greater than zero have dollars or hours assigned". A has 80 h
    assigned; B an assignment with every quantity and cost at 0; C an expense at 0; E nothing: 3 / 4. P6-11 counts
    the row, as P6 does ("regardless of whether any costs have been assigned", Oracle 101248): E only."""
    s = snap(
        [todo("A"), todo("B"), todo("C"), todo("E")],
        assign=[
            _zeros("A", ASSIGNMENT_AMOUNTS + ASSIGNMENT_COSTS, target_qty="80"),
            _zeros("B", ASSIGNMENT_AMOUNTS + ASSIGNMENT_COSTS),
        ],
        costs=[_zeros("C", EXPENSE_COSTS)],
    )
    r = run(DCMA, "DCMA-10", s)
    assert (codes(r), counts(r), r.status, r.note) == (["B", "C", "E"], (3, 4), "fail", "")
    assert codes(run(P6, "P6-11", s)) == ["E"]


@pytest.mark.oracle("standard")
def test_dcma_10_fails_a_project_whose_assignments_are_all_empty():
    """The project has assignments, so the check applies: nothing assigned on either task, 2 / 2."""
    empty = [_zeros(code, ASSIGNMENT_AMOUNTS + ASSIGNMENT_COSTS) for code in ("A", "B")]
    r = _resources(["A", "B"], assign=empty)
    assert (counts(r), r.status) == ((2, 2), "fail")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("column", ASSIGNMENT_AMOUNTS + ASSIGNMENT_COSTS)
def test_dcma_10_counts_each_amount_of_an_assignment(column):
    """Planned, actual or remaining, units or cost: any one loads its task, a negative one too."""
    columns = ASSIGNMENT_AMOUNTS + ASSIGNMENT_COSTS
    r = _resources(["A", "B"], assign=[_zeros("A", columns, **{column: "-5"}), _zeros("B", columns)])
    assert codes(r) == ["B"]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("column", EXPENSE_COSTS)
def test_dcma_10_counts_each_cost_of_an_expense(column):
    """An expense alone does not make the project resource-loaded: C carries the assignment."""
    loaded = _zeros("C", ASSIGNMENT_AMOUNTS + ASSIGNMENT_COSTS, target_qty="8")
    expenses = [_zeros("A", EXPENSE_COSTS, **{column: "100"}), _zeros("B", EXPENSE_COSTS)]
    assert codes(_resources(["A", "B", "C"], assign=[loaded], costs=expenses)) == ["B"]


@pytest.mark.oracle("standard")
def test_dcma_10_counts_the_hours_of_a_task_that_has_an_assignment_without_quantities():
    """The task's own 40 budgeted labour hours, its assignment row blank: hours are assigned."""
    blank = {"task_code": "A", **dict.fromkeys(ASSIGNMENT_AMOUNTS, "")}
    s = snap([todo("A", target_work_qty="40")], assign=[blank])
    assert codes(run(DCMA, "DCMA-10", s)) == []


@pytest.mark.oracle("characterization")
def test_dcma_10_counts_a_row_of_a_table_without_any_amount_column():
    """An export whose TASKRSRC or PROJCOST has no quantity nor cost column says nothing of the amounts: its rows
    count, and the note says so."""
    r = _resources(["A", "B"], assign=[{"task_code": "A", "rsrc_id": "R1"}])
    assert (codes(r), r.note) == (["B"], "no quantity nor cost in the export: an assignment counts as loaded")
    loaded = _zeros("A", ASSIGNMENT_AMOUNTS, target_qty="8")
    r = _resources(["A", "B", "C"], assign=[loaded], costs=["B"])
    assert (codes(r), r.note) == (["C"], "no cost in the export: an expense counts as loaded")


@pytest.mark.oracle("characterization")
def test_dcma_10_counts_a_material_quantity_without_cost():
    """UNRESOLVED: a material quantity is neither dollars nor hours by the letter of §4.10; it counts."""
    material = {"task_code": "A", "rsrc_type": "RT_Mat", "target_qty": "12", "target_cost": "0"}
    assert codes(_resources(["A"], assign=[material])) == []


def test_resource_or_expense():
    s = snap(
        [todo("R"), todo("E"), todo("NONE"), done("DONE"), todo("M", task_type="TT_Mile", target_drtn_hr_cnt="0")],
        rsrc=["R"],
        costs=["E"],
    )
    assert codes(run(P6, "P6-11", s)) == ["DONE", "NONE"]  # P6 keeps completed activities
    assert codes(run(DCMA, "DCMA-10", s)) == ["NONE"]


def test_dcma_10_is_na_for_a_project_without_resource_assignment():
    """PAM 200.1 §4.10 applies to a resource-loaded schedule. A and B share a file: A has 1 assignment
    (R of R, NONE), B none, and its assignments are not A's: B is n/a, A is 1 of 2."""
    text = with_second_project(
        xer_text([todo("R"), todo("NONE")], rsrc=["R"], project={"proj_short_name": "A"}),
        "B",
        ["X", "Y"],
        "2026-03-02 08:00",
    )
    a = run(DCMA, "DCMA-10", build_snapshot(parse_text(text, source="t.xer"), project_code="A"))
    b = run(DCMA, "DCMA-10", build_snapshot(parse_text(text, source="t.xer"), project_code="B"))
    assert (a.status, counts(a), codes(a)) == ("fail", (1, 2), ["NONE"])
    assert b.status == "n/a" and "resource-loaded" in b.note


def test_dcma_10_resource_loaded_project_flags_the_unassigned_activity():
    s = snap([todo("R"), todo("NONE")], rsrc=["R"])
    r = run(DCMA, "DCMA-10", s)
    assert (r.status, counts(r), codes(r)) == ("fail", (1, 2), ["NONE"])


def test_dcma_10_labour_hours_without_assignment_still_fail_with_a_note():
    """Hours budgeted on the tasks (TASK.target_work_qty) but no TASKRSRC row: the export is suspect, not the
    schedule unloaded. Both tasks are counted: 2 of 2."""
    s = snap([todo("H", target_work_qty="40"), todo("NONE")])
    r = run(DCMA, "DCMA-10", s)
    assert (r.status, counts(r)) == ("fail", (2, 2))
    assert "labour hours on tasks but no resource assignment" in r.note


def test_dcma_10_expenses_alone_do_not_load_the_project():
    s = snap([todo("E"), todo("NONE")], costs=["E"])
    assert run(DCMA, "DCMA-10", s).status == "n/a"


# --- baseline -----------------------------------------------------------------------------

BL = snap(
    [
        todo("A", early_end_date="2026-02-27 17:00"),
        todo("B", early_end_date="2026-02-27 17:00"),
        todo("C", early_end_date="2026-02-27 17:00"),
        todo("D", early_end_date="2026-04-30 17:00"),
    ]
)
NOW = snap(
    [
        done("A", act_end_date="2026-02-26 17:00"),
        done("B", act_end_date="2026-02-28 17:00"),  # finished, but after its baseline finish
        todo("C", early_end_date="2026-03-20 17:00"),  # due, not finished, late
        todo("D", early_end_date="2026-04-29 17:00"),
        todo("NEW", early_end_date="2026-03-10 17:00"),
    ]
)  # not in the baseline


def test_bei_p6_counts_due_in_the_baseline_dcma_in_the_schedule():
    bl = Baseline.from_snapshot(BL)
    p6 = run(P6, "P6-13", NOW, bl)
    # P6 Professional report: every baseline activity counts (101248 says those finishing before the
    # data date, but report R1, docs/standards.md, divides by all of them); NEW is not one
    assert (p6.numerator, p6.denominator) == (2, 4)  # A, B done / A, B, C, D
    gone = snap([done("A", act_end_date="2026-02-26 17:00"), todo("D", early_end_date="2026-04-29 17:00")])
    r = run(P6, "P6-13", gone, bl)
    assert (r.numerator, r.denominator) == (1, 4)  # B and C deleted since the baseline: still counted
    assert "2 of them no longer in the schedule" in r.note
    # DCMA-EA PAM 200.1 (Oct 2012) 3.1.2.4: "Tasks missing baseline finish dates are included in the
    # denominator." (step 1: "Filter out Level of Effort (LOE) tasks, summary tasks, and zero duration
    # tasks (milestones)."). NEW has no baseline finish: due, not finished -> A, B done / A, B, C, NEW.
    # Pins the "with no baseline finish" reading of "missing" (UNRESOLVED in dcma_14_bei).
    dcma = run(DCMA, "DCMA-14", NOW, bl)
    assert (dcma.numerator, dcma.denominator) == (2, 4)
    assert dcma.value == pytest.approx(2 / 4)
    # The funnel shows the same four: D (baseline finish after the status date) is out, NEW (no baseline
    # finish) is in.
    assert sorted(dcma.funnel.rows["task_code"]) == ["A", "B", "C", "NEW"]


def test_missed_tasks_and_late_activities():
    bl = Baseline.from_snapshot(BL)
    r = run(DCMA, "DCMA-11", NOW, bl)
    assert codes(r) == ["B", "C"] and "1 without baseline dates" in r.note  # NEW is not in BL
    assert codes(run(P6, "P6-12", NOW, bl)) == ["C"]  # B: Sat 17:00 vs Fri 17:00, no working time
    # P6 Professional report: completed activities are out (Late Activities checks the Large Durations
    # population); no baseline -> against the planned finish
    now = snap(
        [
            done("A", act_end_date="2026-03-02 17:00"),  # a working day after its baseline finish
            todo("NEW", early_end_date="2026-03-10 17:00", target_end_date="2026-03-09 17:00"),
            todo("NEW2", early_end_date="2026-03-10 17:00", target_end_date="2026-03-10 17:00"),
        ]
    )
    r = run(P6, "P6-12", now, bl)
    assert codes(r) == ["NEW"] and r.denominator == 2


def test_dcma_11_follows_pam_200_1():
    """DCMA-EA PAM 200.1 (Oct 2012) 4.11: a task is due when its baseline finish is on or before the status
    date; it is missed when its actual or forecast finish is after the baseline finish by calendar date,
    or when its Finish Variance (working time) is greater than zero. The base is the tasks "not missing
    baseline start or finish dates". 4.0 leaves out completed tasks, LOE, summary tasks and milestones;
    4.11 counts actual finishes, so completed tasks stay (4.11 overrides 4.0 there).
    """
    st = "2026-02-02 08:00"
    s = snap(
        [
            done("A", act_end_date="2026-02-26 17:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
            done("B", act_end_date="2026-02-28 17:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
            todo("C", early_end_date="2026-03-20 17:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
            todo("E", early_end_date="2026-03-02 17:00", target_start_date=st, target_end_date="2026-03-02 08:00"),
            todo("M", task_type="TT_Mile", target_start_date=st, target_end_date="2026-02-27 17:00"),
            todo("NS", early_end_date="2026-03-20 17:00", target_end_date="2026-02-27 17:00"),
        ]
    )
    r = run(DCMA, "DCMA-11", s, Baseline.planned(s))
    # Data date 2026-03-02 08:00. M is a milestone and NS has no baseline start: out of the base.
    # A, B, C, E have both baseline dates and a baseline finish <= data date: 4 due.
    # A 02-26 <= 02-27 on time; B 02-28 > 02-27 missed; C forecast 03-20 > 02-27 missed;
    # E forecast 03-02 17:00 against a baseline finish 03-02 08:00: same calendar date, but a Finish
    # Variance of 8 working hours, the pamphlet's second criterion ("or"): missed.
    assert codes(r) == ["B", "C", "E"]
    assert (r.numerator, r.denominator) == (3, 4)


def test_baseline_metrics_are_na_without_baseline():
    assert run(P6, "P6-13", NOW).status == "n/a"


# --- critical path ---------------------------------------------------------------------------

CHAIN = [
    todo("A", total_float_hr_cnt="0"),
    todo("B", total_float_hr_cnt="0"),
    todo(
        "Z",
        task_type="TT_FinMile",
        target_drtn_hr_cnt="0",
        remain_drtn_hr_cnt="0",
        total_float_hr_cnt="0",
        early_end_date="2026-03-27 17:00",
    ),
]


def test_critical_path_test_passes_on_clean_logic():
    s = snap(CHAIN, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "pass" and "A" in r.note


def test_critical_path_test_fails_when_a_mandatory_date_absorbs_the_delay():
    chain = CHAIN[:2] + [dict(CHAIN[2], cstr_type="CS_MANDFIN", cstr_date="2026-03-27 17:00")]
    s = snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "fail" and "Z" in r.note


def test_critical_path_test_names_the_expected_finish_that_absorbs_the_delay():
    """B (10 wd) holds an expected finish at its own early finish. Pushed 600 wd later by A, B's
    remaining duration falls to 0 (an expected finish before the early start, as P6 does): the end
    moves +590 wd instead of +600. The test fails and names B and the 10 wd it absorbed."""
    b = todo(
        "B", early_start_date="2026-03-16 08:00", early_end_date="2026-03-27 17:00", expect_end_date="2026-03-27 17:00"
    )
    s = snap([CHAIN[0], b, CHAIN[2]], [("A", "B", "FS", 0), ("B", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "fail" and "moved +590.0 wd instead of +600" in r.note
    assert "expected finish dates absorb it" in r.note and "B (10 wd)" in r.note
    assert codes(r) == ["B"] and r.flagged.iloc[0]["reason"] == "expected finish"
    assert r.flagged.iloc[0]["absorbed_wd"] == 10


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("delay_days", "moved"), [(2, "+0.0"), (7, "+5.0")])
def test_critical_path_test_fails_when_an_expected_finish_on_the_path_absorbs_the_delay_over_a_weekend(
    delay_days, moved
):
    """A (3 d) then B (2 d, expected finish Fri 6 March) from Mon 2 March 2026. A, 2 or 7 wd longer, ends on a
    Friday at 17:00; B's remaining falls to 0 and B ends the next Monday at 08:00: the same working instant as
    that Friday's end. The finish moves 0 of 2 wd, or 5 of 7: B absorbed its own 2 d (PAM 200.1 §4.12: the
    finish moves in proportion to the slip). In calendar days the weekend alone makes up the difference."""
    b = todo("B", expect_end_date="2026-03-06 17:00", **hours(16))
    snapshot = snap([todo("A", **hours(24)), b], [("A", "B", "FS", 0)])
    result = critical_path_test(snapshot, delay_days)
    assert not result.passed, result.note
    assert f"moved {moved} wd instead of +{delay_days}" in result.note and "B (2 wd)" in result.note
    assert "the whole delay reached the finish" not in result.note


@pytest.mark.oracle("standard")
def test_critical_path_test_counts_the_absorbed_days_on_the_calendar_of_the_absorbing_activity():
    """A, the delayed activity, runs 10 wd on C10 (a 10 h day) and ends Fri 13 Mar 18:00; B, on the 8 h
    project calendar, holds an expected finish at its own early finish, Fri 27 Mar 17:00: 10 wd, 80 h.
    Pushed by A, B gives up its 80 h, which is 80 / 8 = 10 wd of its own calendar, not 80 / 10 = 8 wd of
    A's."""
    a = dict(todo("A", **hours(100), total_float_hr_cnt="0"), clndr_id="C10")
    b = todo(
        "B", early_start_date="2026-03-16 08:00", early_end_date="2026-03-27 17:00", expect_end_date="2026-03-27 17:00"
    )
    s = snap([a, b, CHAIN[2]], [("A", "B", "FS", 0), ("B", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-12", s)
    assert codes(r) == ["B"]
    assert r.flagged.iloc[0]["absorbed_wd"] == 10
    assert "B (10 wd)" in r.note


def test_critical_path_test_reads_the_proportion_in_calendar_days_across_calendars():
    """A runs on a calendar with a week off (Mon 3 to Fri 7 Jul 2028) that falls after A's own delayed
    finish and before the project's: measured on A's calendar the finish moves +595 wd, on the project
    calendar +599, yet nothing absorbed the delay: the project finish moved as many calendar days as
    A's own finish. The test passes and says why."""
    from datetime import date

    from xerkit import clndr_data

    first_day_off = (date(2028, 7, 3) - date(1899, 12, 30)).days  # Excel serial, as P6 stores exception days
    week_off = tuple(first_day_off + k for k in range(5))
    calendar = {
        "clndr_id": "11", "clndr_name": "week off", "day_hr_cnt": "8", "week_hr_cnt": "40",
        "clndr_data": clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], week_off),
    }  # fmt: skip
    b = todo("B", early_start_date="2026-03-16 08:00", early_end_date="2026-03-27 17:00")
    s = snap(
        [dict(CHAIN[0], clndr_id="11"), b, CHAIN[2]], [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], calendars=[calendar]
    )
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "pass"
    assert "moved +595.0 wd (+599.0 wd on the project calendar; +840 calendar days against +840" in r.note
    assert "a calendar effect, the whole delay reached the finish" in r.note


@pytest.mark.oracle("standard")
def test_critical_path_test_passes_when_float_on_the_delayed_finish_takes_part_of_the_delay():
    """A (1 wd) is on the longest path by its start: it drives B (5 wd) start-to-start, and B ends the
    project on Fri 6. A's own finish goes to Z through C (1 wd), which could end three days later: 3 wd
    of float. +600 wd on A move Z by 597 wd: the logic carries the delay, the float took 3 wd of it.
    PAM 200.1 §4.12 reads the proportion "assuming zero float" and names missing predecessors or
    successors as the defect: there is none here."""
    tasks = [todo("A", **hours(8)), todo("B", **hours(40)), todo("C", **hours(8)), todo("Z", **FM)]
    s = snap(tasks, [("A", "B", "SS", 0), ("B", "Z", "FS", 0), ("A", "C", "FS", 0), ("C", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "pass" and "+600 wd on A:" in r.note and "moved +597.0 wd" in r.note
    assert "the delay reaches the finish, less float on A's own finish or a calendar effect" in r.note
    assert run(STANDARDS["DECM"], "06A401a", s).status == "pass"  # the same test, read the same way


@pytest.mark.oracle("standard")
def test_critical_path_test_fails_when_nothing_follows_the_finish_of_the_delayed_task():
    """Same start-to-start driver, without C: A's finish has no successor. Its delay moves nothing, and
    the note says why (P6-17 lists A as a dangling finish)."""
    tasks = [todo("A", **hours(8)), todo("B", **hours(40)), todo("Z", **FM)]
    s = snap(tasks, [("A", "B", "SS", 0), ("B", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "fail" and "moved +0.0 wd instead of +600" in r.note
    assert "A has no FS or FF successor: nothing follows its finish" in r.note and codes(r) == []
    assert codes(run(P6, "P6-17", s)) == ["A"]


@pytest.mark.oracle("standard")
def test_critical_path_test_fails_when_the_delay_only_reaches_another_open_end():
    """Z ends the project and holds a Mandatory Finish; S (1 wd, no successor) follows A too and ends
    earlier. +600 wd on A move S past Z, 591 wd later than Z's date, but Z itself does not move: the
    delay did not reach the activity that ends the project. A has successors by its finish, so the
    note does not call its finish dangling."""
    chain = CHAIN[:2] + [dict(CHAIN[2], cstr_type="CS_MANDFIN", cstr_date="2026-03-27 17:00"), todo("S", **hours(8))]
    r = run(DCMA, "DCMA-12", snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0), ("A", "S", "FS", 0)]))
    assert r.status == "fail" and "moved +591.0 wd instead of +600" in r.note and codes(r) == ["Z"]
    assert "no FS or FF successor" not in r.note


@pytest.mark.oracle("standard")
def test_critical_path_test_passes_when_the_path_leaves_a_week_off_behind():
    """B (10 wd) runs on a calendar closed Mon 9 to Fri 13 Mar 2026: in the plain schedule it starts
    Tue 3 and ends Mon 23, across that week; delayed, it runs in 2028 without it. Z moves 834 calendar
    days against 841 for A's own finish, 595 wd on A's calendar: nothing absorbed the delay, the week
    off is no longer on the way."""
    from datetime import date

    from xerkit import clndr_data

    first_day_off = (date(2026, 3, 9) - date(1899, 12, 30)).days  # Excel serial, as P6 stores exception days
    week_off = tuple(first_day_off + k for k in range(5))
    calendar = {
        "clndr_id": "11", "clndr_name": "week off", "day_hr_cnt": "8", "week_hr_cnt": "40",
        "clndr_data": clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], week_off),
    }  # fmt: skip
    tasks = [todo("A", **hours(8)), todo("B", clndr_id="11"), todo("Z", **FM)]
    s = snap(tasks, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], calendars=[calendar])
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "pass"
    assert "2026-03-23 -> 2028-07-04, moved +595.0 wd" in r.note
    assert "+834 calendar days against +841 for A's own finish: the delay reaches the finish" in r.note


@pytest.mark.oracle("standard")
def test_critical_path_test_delays_the_lowest_activity_id_among_the_tasks_starting_first():
    """Two open tasks of the longest path start together on Mon 2: the start-to-start driver and the task
    it drives. The lowest Activity ID is delayed, so the same network passes or fails with the names:
    the task whose finish ends the project (pass), or the driver nothing follows (fail)."""
    from xerscope.analysis.schedule.cpm import critical_path_test

    for driver, driven, passed in (("A2", "A1", True), ("A1", "A2", False)):
        tasks = [todo(driver, **hours(8)), todo(driven, **hours(40)), todo("Z", **FM)]
        r = critical_path_test(snap(tasks, [(driver, driven, "SS", 0), (driven, "Z", "FS", 0)]), 600)
        assert (r.delayed, r.passed) == ("A1", passed)


@pytest.mark.oracle("standard")
def test_critical_path_test_never_delays_a_start_milestone():
    """A start milestone heads the longest path and starts on Mon 2 with B, the first task after it. It has
    the lowest Activity ID, but a milestone has no duration to stretch: the first open task, B, is the one
    delayed."""
    from xerscope.analysis.schedule.cpm import critical_path_test

    tasks = [todo("A0", **SM), todo("B", **hours(40)), todo("Z", **FM)]
    r = critical_path_test(snap(tasks, [("A0", "B", "FS", 0), ("B", "Z", "FS", 0)]), 600)
    assert (r.delayed, r.passed) == ("B", True)


@pytest.mark.oracle("standard")
def test_critical_path_test_does_not_take_a_level_of_effort_for_the_finish():
    """L (level of effort, no successor) spans A to B and ends with the project; Z, the finish milestone,
    holds a Mandatory Finish. +600 wd on A stretch L with B, but Z does not move: the delay did not reach
    the finish. P6 computes a level-of-effort duration from the activities it is linked to (Oracle, Level
    of effort activity), so L moving shows nothing. Without Z, B is the finish though L follows it: pass."""
    spans = [("A", "L", "SS", 0), ("B", "L", "FF", 0)]
    pinned = CHAIN[:2] + [dict(CHAIN[2], cstr_type="CS_MANDFIN", cstr_date="2026-03-27 17:00")]
    loe = todo("L", task_type="TT_LOE")
    r = run(DCMA, "DCMA-12", snap([*pinned, loe], [("A", "B", "FS", 0), ("B", "Z", "FS", 0), *spans]))
    assert r.status == "fail" and "moved +0.0 wd instead of +600" in r.note and codes(r) == ["Z"]
    r = run(DCMA, "DCMA-12", snap([*CHAIN[:2], loe], [("A", "B", "FS", 0), *spans]))
    assert r.status == "pass" and "2026-03-27 -> " in r.note and "moved +600.0 wd" in r.note


@pytest.mark.oracle("property")
@pytest.mark.parametrize("standard, metric_id", [("DCMA", "DCMA-12"), ("DECM", "06A401a")])
def test_critical_path_test_gives_a_verdict_when_only_a_wbs_summary_follows_the_last_work(standard, metric_id):
    """State of the rule (pass, fail, n/a, error) on A (8 h) FS B (8 h) FS W, a WBS summary xerscope does not
    schedule (docs/cpm.md). B ends the network; one calendar and no constraint, so +600 wd on A move B by
    600 wd: pass, on both rules that hold the test."""
    s = snap(
        [todo("A", **hours(8)), todo("B", **hours(8)), todo("W", task_type="TT_WBS")],
        [("A", "B", "FS", 0), ("B", "W", "FS", 0)],
    )
    r = run(STANDARDS[standard], metric_id, s)
    assert r.status == "pass", r.note


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("constraint", ["CS_MANDFIN", "CS_MEOA"])
def test_critical_path_test_fails_when_a_date_holds_the_delayed_task_in_place(constraint):
    """A (10 wd) FS B (10 wd), data date Mon 2 Mar 2026; A holds a finish constraint on Fri 1 Mar 2030
    17:00. +600 wd end A's logic on Mon 3 Jul 2028 (hand count: 610 wd from Mon 2 Mar 2026, Mon-Fri,
    holiday Fri 3 Apr 2026), before that date: neither A nor B moves. The finish must move by as much
    as the delay (docs/standards.md, DCMA-12): a finish that does not move at all is a fail, not a
    calendar effect."""
    delayed = todo("A", cstr_type=constraint, cstr_date="2030-03-01 17:00")
    snapshot = snap([delayed, todo("B")], [("A", "B", "FS", 0)])
    result = run(DCMA, "DCMA-12", snapshot)
    assert result.status == "fail" and "moved +0.0 wd instead of +600" in result.note
    assert "the whole delay reached the finish" not in result.note
    assert run(STANDARDS["DECM"], "06A401a", snapshot).status == "fail"


@pytest.mark.oracle("standard")
def test_critical_path_test_passes_on_resource_dependent_work_beside_an_expected_finish():
    """A is resource dependent: 80 h of a resource working 8 h a day, 7 days a week. A FS C (10 wd),
    and A FS B (1 wd, float, expected finish Fri 20 Mar 2026). No date holds A: +600 wd of 8 h are
    4800 h, 600 days of that resource, so A's finish and the project's both move 600 calendar days.
    The whole delay reached the finish (docs/standards.md, DCMA-12); B, off the path to the finish,
    gives up its day without failing the test."""
    from xerkit import labour_assignment

    resources = [{"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": "C7D"}]
    beside = todo("B", expect_end_date="2026-03-20 17:00", **hours(8))
    snapshot = snap(
        [todo("A", task_type="TT_Rsrc"), beside, todo("C")],
        [("A", "C", "FS", 0), ("A", "B", "FS", 0)],
        resources=resources,
        assign=[labour_assignment("A", "R1", 80)],
    )
    result = run(DCMA, "DCMA-12", snapshot)
    assert result.status == "pass", result.note
    assert "+600 calendar days against +600 for A's own finish" in result.note


@pytest.mark.oracle("standard")
def test_critical_path_test_writes_p6s_project_finish_beside_the_fail():
    """A (80 h) SS Z (16 h) from Mon 2 March 2026. A ends Fri 13, Z Tue 3. A has no FS or FF successor, so the
    test reads Z's finish and fails; P6 schedules the project to the latest early finish (Oracle, Backward
    pass), A's: the note writes it too. A chain that ends on its latest finish says nothing of it."""
    r = run(DCMA, "DCMA-12", snap([todo("A", **hours(80)), todo("Z", **hours(16))], [("A", "Z", "SS", 0)]))
    assert r.status == "fail" and "forecast finish 2026-03-03 -> 2026-03-03" in r.note
    assert "P6's project finish is 2026-03-13" in r.note
    chain = snap(CHAIN, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)])
    assert "P6's project finish" not in run(DCMA, "DCMA-12", chain).note


@pytest.mark.oracle("standard")
def test_critical_path_test_says_nothing_of_a_project_finish_before_the_one_it_reads():
    """D carries an actual finish on 1 June 2026, after the data date (invalid data); A (10 wd) FS B (10 wd) from
    Mon 2 March ends Fri 27. The test reads D's finish, the later one; the latest early finish is B's, which the
    test ends on: no second date to write."""
    completed = done("D", act_start_date="2026-05-18 08:00", act_end_date="2026-06-01 17:00")
    result = run(DCMA, "DCMA-12", snap([completed, todo("A"), todo("B")], [("A", "B", "FS", 0)]))
    assert "forecast finish 2026-06-01" in result.note
    assert "P6's project finish" not in result.note


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    "constraint, name",
    [("CS_MEOA", "Finish on or after"), ("CS_MEO", "Finish on"), ("CS_MANDFIN", "Mandatory finish")],
)
def test_critical_path_test_says_what_a_date_on_the_delayed_task_absorbed(constraint, name):
    """A (10 wd) FS B (5 wd) from Mon 2 March 2026; A holds a finish date on Tue 20 July 2027, its 361st
    working day (Mon-Fri, Fri 3 April 2026 off). +600 wd end A's work on its 610th, Mon 3 July 2028: its
    finish moves 249 wd and the date took the other 351. The test passes (the logic is not broken), says so,
    and names A as the task to trace."""
    delayed = todo("A", cstr_type=constraint, cstr_date="2027-07-20 17:00")
    snapshot = snap([delayed, todo("B", **hours(40))], [("A", "B", "FS", 0)])
    for standard, metric_id in ((DCMA, "DCMA-12"), (STANDARDS["DECM"], "06A401a")):
        result = run(standard, metric_id, snapshot)
        assert result.status == "pass" and "moved +249.0 wd" in result.note
        assert f"the {name} date of A (2027-07-20) absorbed 351.0 of the 600 wd" in result.note
        assert "whole delay" not in result.note and result.trace_task == "A"


@pytest.mark.oracle("standard")
def test_critical_path_test_says_nothing_of_a_date_that_holds_nothing():
    """The same chain with a Finish On or After on Mon 2 March 2026, before A's own end: the logic sets A's
    finish, the whole delay moves it, and there is nothing to trace."""
    delayed = todo("A", cstr_type="CS_MEOA", cstr_date="2026-03-02 17:00")
    result = run(DCMA, "DCMA-12", snap([delayed, todo("B")], [("A", "B", "FS", 0)]))
    assert result.status == "pass" and "moved +600.0 wd" in result.note
    assert "absorbed" not in result.note and result.trace_task == ""


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("standard, metric_id", [("DCMA", "DCMA-12"), ("DECM", "06A401a")])
def test_critical_path_test_is_na_when_only_milestones_and_level_of_effort_are_left(standard, metric_id):
    """A is complete; the finish milestone Z and a level of effort L are still open. PAM 200.1 §4.12 fails a slip
    that was introduced and did not arrive: there is no task to introduce one on, so the check does not apply."""
    tasks = [done("A"), todo("L", task_type="TT_LOE"), todo("Z", **FM)]
    result = run(STANDARDS[standard], metric_id, snap(tasks, [("A", "Z", "FS", 0), ("A", "L", "SS", 0)]))
    assert (result.status, result.note) == ("n/a", "no open task to delay")


def test_critical_path_test_does_not_blame_a_completed_mandatory_date():
    # a finished activity cannot absorb a delay: its mandatory date is not listed
    chain = CHAIN[:2] + [dict(CHAIN[2], cstr_type="CS_MANDFIN", cstr_date="2026-03-27 17:00")]
    s = snap(
        chain + [done("D", cstr_type="CS_MANDSTART", cstr_date="2026-02-02 08:00")],
        [("A", "B", "FS", 0), ("B", "Z", "FS", 0)],
    )
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "fail" and codes(r) == ["Z"]


def test_critical_path_test_with_must_finish_by_fails_when_a_mandatory_date_absorbs_the_delay():
    """PAM 4.12 also reads "negative total float" on the completion date. The float to the Must Finish By
    date falls by exactly what the finish moves, so it adds no pass to the finish test, and a Mandatory
    Finish keeps the end's float at 0: Z ends Wed 25 whatever the slip, the test still fails."""
    chain = CHAIN[:2] + [dict(CHAIN[2], cstr_type="CS_MANDFIN", cstr_date="2026-03-25 17:00")]
    s = snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], project={"plan_end_date": "2026-03-25 17:00"})
    r = run(DCMA, "DCMA-12", s)
    assert r.status == "fail" and "moved +0.0 wd" in r.note and codes(r) == ["Z"]


MFB = {"project": {"plan_end_date": "2026-03-25 17:00"}}  # Must Finish By: the float's reference


def test_cpli_uses_the_finish_float():
    # Finish 2026-03-27 = 20 working days from Mon 2026-03-02; total float -16 h = -2 d.
    chain = CHAIN[:2] + [dict(CHAIN[2], total_float_hr_cnt="-16")]
    r = run(DCMA, "DCMA-13", snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], **MFB))
    assert r.value == pytest.approx((20 - 2) / 20)
    assert r.status == "fail"


def test_cpli_reads_the_least_float_among_the_tasks_ending_last_together():
    """Two open tasks end last at the same instant. PAM 200.1 §3.1.2.3 reads the float of the completion
    milestone of the critical path and does not say which of two: the least float, the critical one, then the
    lowest Activity ID, whatever the order of the rows. CPL 20 wd, float -16 h = -2 d."""
    links = [("A", "B", "FS", 0), ("B", "Y", "FS", 0), ("B", "Z", "FS", 0)]
    ahead = dict(CHAIN[2], task_code="Y", total_float_hr_cnt="80")
    behind = dict(CHAIN[2], total_float_hr_cnt="-16")
    for last_two in ([ahead, behind], [behind, ahead]):
        r = run(DCMA, "DCMA-13", snap(CHAIN[:2] + last_two, links, **MFB))
        assert r.value == pytest.approx((20 - 2) / 20) and "to Z" in r.note
        assert "Y finishes at the same instant" in r.note
    same = dict(ahead, total_float_hr_cnt="-16")
    for last_two in ([same, behind], [behind, same]):
        assert "to Y" in run(DCMA, "DCMA-13", snap(CHAIN[:2] + last_two, links, **MFB)).note
    unknown = dict(ahead, total_float_hr_cnt="")
    for last_two in ([unknown, behind], [behind, unknown]):
        r = run(DCMA, "DCMA-13", snap(CHAIN[:2] + last_two, links, **MFB))
        assert r.status == "n/a" and "total float missing on Y" in r.note


@pytest.mark.oracle("standard")
def test_cpli_ignores_a_level_of_effort_task_ending_last():
    """finish_driver (populations/activities.py): 'the open, non-LOE task with the latest forecast finish'. L is a
    level of effort ending at the same instant as Z with a smaller float: CPL 20 wd, Z's float -16 h = -2 d gives
    (20 - 2) / 20 = 0.9; reading L's -80 h = -10 d would give 0.5."""
    links = [("A", "B", "FS", 0), ("B", "Z", "FS", 0), ("A", "L", "SS", 0)]
    behind = dict(CHAIN[2], total_float_hr_cnt="-16")
    effort = dict(CHAIN[2], task_code="L", task_type="TT_LOE", total_float_hr_cnt="-80")
    for last_two in ([behind, effort], [effort, behind]):
        r = run(DCMA, "DCMA-13", snap(CHAIN[:2] + last_two, links, **MFB))
        assert r.value == pytest.approx((20 - 2) / 20) and "to Z" in r.note and "to L" not in r.note


def test_cpli_is_na_without_must_finish_by_or_baseline():
    """Without a Must Finish By, P6 gives the last activity 0 float (1.0 whatever the schedule); without a
    baseline there is no finish for the margin either: n/a. With a baseline, see the tests below."""
    chain = CHAIN[:2] + [dict(CHAIN[2], total_float_hr_cnt="0")]
    r = run(DCMA, "DCMA-13", snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)]))
    assert r.status == "n/a" and "Must Finish By" in r.note


def test_calendar_holiday_counts_in_cpl():
    # Same, finishing 2026-04-10: 30 weekdays minus Good Friday (calendar exception) = 29.
    chain = CHAIN[:2] + [dict(CHAIN[2], early_end_date="2026-04-10 17:00")]
    r = run(DCMA, "DCMA-13", snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], **MFB))
    assert "CPL 29 wd" in r.note


def test_cpli_counts_in_working_days_of_the_project_calendar():
    """PAM and Acumen give days without naming a calendar: the project's (C8) here, for the length and the
    float. Z runs on C10: its -16 h are -2 d of 8 h (not -1.6 d), CPL 20 wd -> (20 - 2) / 20."""
    chain = CHAIN[:2] + [dict(CHAIN[2], total_float_hr_cnt="-16", clndr_id="C10")]
    r = run(DCMA, "DCMA-13", snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], **MFB))
    assert r.value == pytest.approx(0.9)
    assert "total float -2 wd" in r.note


# Without a Must Finish By the float is measured against the baseline finish of the end milestone.
A160 = dict(todo("A", **hours(160)), early_end_date="2026-03-27 17:00")  # Mon 2 to Fri 27 Mar: 20 wd


def _end(code="Z", finish="2026-03-27 17:00"):
    return dict(todo(code), **FM, early_end_date=finish)


def _cpli(tasks, preds, baseline_finishes):
    """DCMA-13 on ``tasks`` with a baseline whose activities finish at ``baseline_finishes``."""
    bl = snap([dict(todo(code), early_end_date=finish) for code, finish in baseline_finishes.items()])
    return run(DCMA, "DCMA-13", snap(tasks, preds), Baseline.from_snapshot(bl))


def _late(calendar, float_hr, finish, late_finish):
    """One open activity on ``calendar``, under a Must Finish By, with the float and late finish P6 stores."""
    task = todo("A", clndr_id=calendar, total_float_hr_cnt=float_hr, early_end_date=finish, late_end_date=late_finish)
    return run(DCMA, "DCMA-13", snap([task], project={"plan_end_date": "2026-03-20 17:00"}))


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("calendar", "day_end", "late_day", "float_hr", "value", "status"),
    [
        ("C8", "17:00", "2026-03-20", "40", 1.5, "pass"),
        ("C10", "18:00", "2026-03-20", "50", 1.5, "pass"),
        ("C7D", "16:00", "2026-03-20", "56", (9.875 + 5) / 9.875, "pass"),
        ("C8", "17:00", "2026-03-06", "-40", 0.5, "fail"),
        ("C10", "18:00", "2026-03-06", "-50", 0.5, "fail"),
        ("C7D", "16:00", "2026-03-06", "-56", (9.875 - 5) / 9.875, "fail"),
    ],
)
def test_cpli_reads_the_float_in_days_of_the_project_calendar(calendar, day_end, late_day, float_hr, value, status):
    """PAM 200.1 §3.1.2.3: "late finish minus early finish equals total float", added to a CPL counted in
    working days of the project calendar. Mon 2 to Fri 13 March: CPL 10 wd. Late finish one week after or
    before: TF = +5 or -5 project days, (10 ± 5) / 10, whatever the activity's calendar stores in hours. The seven-day
    calendar ends its day at 16:00, one hour short of the project's: CPL 9.875 wd there."""
    r = _late(calendar, float_hr, f"2026-03-13 {day_end}", f"{late_day} {day_end}")
    assert (r.value, r.status) == (pytest.approx(value), status)


@pytest.mark.oracle("standard")
def test_cpli_without_a_late_finish_keeps_the_stored_float_and_needs_a_float():
    """No late finish stored: the stored float over the project's 8 h a day, (10 + 40 / 8) / 10. A blank
    float is not 0 and not replaced by the late finish."""
    r = _late("C8", "40", "2026-03-13 17:00", "")
    assert r.value == pytest.approx(1.5)
    assert _late("C8", "", "2026-03-13 17:00", "2026-03-20 17:00").status == "n/a"


def test_cpli_without_must_finish_by_uses_the_margin_to_the_baseline_finish_of_the_end_milestone():
    """Z ends Fri 27 Mar 17:00 (CPL 20 wd); baseline finish Tue 31 Mar 17:00: Mon 30 + Tue 31 = +2 wd,
    (20 + 2) / 20."""
    r = _cpli([A160, _end()], [("A", "Z", "FS", 0)], {"Z": "2026-03-31 17:00"})
    assert r.value == pytest.approx(1.1) and r.status == "pass"
    assert "margin of Z to its BL finish 2026-03-31: 2 wd" in r.note


def test_cpli_without_must_finish_by_is_below_one_when_the_end_is_after_its_baseline():
    """Baseline finish Wed 25 Mar 17:00, forecast Fri 27: -2 wd, (20 - 2) / 20."""
    r = _cpli([A160, _end()], [("A", "Z", "FS", 0)], {"Z": "2026-03-25 17:00"})
    assert r.value == pytest.approx(0.9) and r.status == "fail"


@pytest.mark.oracle("standard")
def test_cpli_is_not_computed_when_the_status_date_is_on_the_finish():
    """CPL = working days from the status date (Mon 2 Mar 08:00) to the finish: nothing is left to measure
    when the finish is that very instant, and the quotient (CPL + TF) / CPL has no value (n/a), where one
    working day later, Mon 2 Mar 17:00, the CPL is 1 wd and, with a baseline finish on the same day,
    TF = 0: (1 + 0) / 1."""
    on_status_date = _cpli([_end(finish="2026-03-02 08:00")], [], {"Z": "2026-03-02 08:00"})
    assert on_status_date.value is None
    assert on_status_date.note == "critical path length is 0"
    one_day = _cpli([_end(finish="2026-03-02 17:00")], [], {"Z": "2026-03-02 17:00"})
    assert one_day.value == pytest.approx(1.0)
    assert "CPL 1 wd to Z" in one_day.note


def test_cpli_takes_the_end_milestone_that_finishes_last():
    """Z1 ends Fri 27 Mar, Z2 (after B, 8 h) Mon 30 Mar: CPL 21 wd to Z2, baseline Wed 1 Apr = +2 wd,
    (21 + 2) / 21; Z1 (+2 wd on 20) would give 1.1."""
    b = dict(todo("B", **hours(8)), early_end_date="2026-03-30 17:00")
    tasks = [A160, b, _end("Z1"), _end("Z2", "2026-03-30 17:00")]
    preds = [("A", "Z1", "FS", 0), ("A", "B", "FS", 0), ("B", "Z2", "FS", 0)]
    r = _cpli(tasks, preds, {"Z1": "2026-03-31 17:00", "Z2": "2026-04-01 17:00"})
    assert r.value == pytest.approx(23 / 21) and "margin of Z2" in r.note


@pytest.mark.oracle("standard")
def test_cpli_names_the_constraint_of_the_milestone_it_measures():
    """Z, forecast Fri 27 Mar, holds a Finish On or Before on Fri 20 Mar: without a Must Finish By the float is
    still the margin to the baseline finish, Tue 31 Mar, (20 + 2) / 20, and the note says the date was not read.
    Without a baseline there is no margin: n/a, with the same words."""
    end = dict(_end(), cstr_type="CS_MEOB", cstr_date="2026-03-20 17:00", cstr_type2="CS_ALAP")
    said = "constraints of Z, not read: Finish on or before 2026-03-20, As late as possible"
    r = _cpli([A160, end], [("A", "Z", "FS", 0)], {"Z": "2026-03-31 17:00"})
    assert r.value == pytest.approx(1.1) and said in r.note
    without = run(DCMA, "DCMA-13", snap([A160, end], [("A", "Z", "FS", 0)]))
    assert without.status == "n/a" and said in without.note
    free = _cpli([A160, _end()], [("A", "Z", "FS", 0)], {"Z": "2026-03-31 17:00"})
    assert "not read" not in free.note


@pytest.mark.oracle("standard")
def test_cpli_measures_the_least_margin_of_the_milestones_finishing_last_together():
    """Two finish milestones end Fri 27 Mar 17:00: CPL 20 wd. One has a baseline finish Fri 20 Mar (-5 wd), the
    other Fri 27 Mar (0 wd). The least margin is measured, the critical one, as the Must Finish By branch reads
    the least float: (20 - 5) / 20 = 0.75, whatever their names and the order of the rows. With equal margins,
    the lowest Activity ID. Both are named."""
    preds = [("A", "Z1", "FS", 0), ("A", "Z2", "FS", 0)]
    for late, on_time in (("Z1", "Z2"), ("Z2", "Z1")):
        baseline = {late: "2026-03-20 17:00", on_time: "2026-03-27 17:00"}
        for ends in ([_end("Z1"), _end("Z2")], [_end("Z2"), _end("Z1")]):
            r = _cpli([A160, *ends], preds, baseline)
            assert r.value == pytest.approx(0.75) and f"to {late}," in r.note
            assert f"{on_time} finishes at the same instant" in r.note
    equal = _cpli([A160, _end("Z2"), _end("Z1")], preds, dict.fromkeys(("Z1", "Z2"), "2026-03-27 17:00"))
    assert "to Z1," in equal.note and "Z2 finishes at the same instant" in equal.note
    unknown = _cpli([A160, _end("Z1"), _end("Z2")], preds, {"Z1": "2026-03-20 17:00"})
    assert unknown.status == "n/a" and "Z2 has no baseline finish" in unknown.note


@pytest.mark.oracle("standard")
def test_cpli_measures_only_an_open_finish_milestone():
    """PAM 200.1 §3.1.2.3: the end is a finish milestone still to come. Z2 (open TT_FinMile, ends Mon 30
    Mar, baseline Wed 1 Apr) stays the end though other activities finish after it and have a baseline
    finish: S, a start milestone (Fri 3 Apr, baseline Fri 10 Apr), and Zd, a completed finish milestone
    (Fri 3 Apr, baseline Fri 10 Apr). CPL 21 wd to Z2, margin +2 wd: (21 + 2) / 21."""
    b = dict(todo("B", **hours(8)), early_end_date="2026-03-30 17:00")
    start_milestone = dict(todo("S"), **SM, early_end_date="2026-04-03 17:00")
    finished_end = done("Zd", **FM, act_end_date="2026-04-03 17:00", early_end_date="2026-04-03 17:00")
    tasks = [A160, b, _end("Z2", "2026-03-30 17:00"), start_milestone, finished_end]
    preds = [("A", "B", "FS", 0), ("B", "Z2", "FS", 0)]
    r = _cpli(tasks, preds, {"Z2": "2026-04-01 17:00", "S": "2026-04-10 17:00", "Zd": "2026-04-10 17:00"})
    assert r.value == pytest.approx(23 / 21)
    assert "CPL 21 wd to Z2" in r.note and "margin of Z2 to its BL finish 2026-04-01: 2 wd" in r.note


def test_cpli_without_must_finish_by_reads_the_stored_finish_as_the_must_finish_by_branch_does():
    """PAM 200.1 §3.1.2.3: "The CPL is the length in work days from time now until the next program
    milestone that is being measured": one finish date. Z is chosen on its stored finish, so CPL and the
    margin run to that same stored finish (Wed 1 Apr 17:00), not to a recalculated one (A -> Z FS would
    put it on Fri 27 Mar); stored against recalculated dates is INT-01's business. CPL: 20 wd in March
    + Mon 30, Tue 31, Wed 1 = 23 wd; baseline finish Wed 1 Apr 17:00: margin 0 wd; (23 + 0) / 23."""
    r = _cpli([A160, _end(finish="2026-04-01 17:00")], [("A", "Z", "FS", 0)], {"Z": "2026-04-01 17:00"})
    assert r.value == pytest.approx(1.0)
    assert "CPL 23 wd to Z" in r.note and "margin of Z to its BL finish 2026-04-01: 0 wd" in r.note


def test_cpli_is_na_without_a_baseline():
    """PAM 200.1 §3.1.2.3: "It measures critical path "realism" relative to the baselined finish date,
    when constrained." Neither a Must Finish By date nor a baseline: no finish to measure against, n/a
    (TF = 0 by construction would give 1.00 whatever the schedule)."""
    r = run(DCMA, "DCMA-13", snap([A160, _end()], [("A", "Z", "FS", 0)]))
    assert r.status == "n/a" and "baseline" in r.note


def test_cpli_is_reported_for_review_with_the_planned_dates_baseline():
    """Oracle 47222: the planned finish of a not-started milestone follows its early finish, so the margin
    to it is 0 by construction: 1.00 is shown, with the reason, but not judged against the target."""
    s = snap([A160, _end()], [("A", "Z", "FS", 0)])
    r = run(DCMA, "DCMA-13", s, Baseline.planned(s))
    assert r.status == "info" and r.value == 1.0
    assert "by construction" in r.note and "47222" in r.note and "CPL 20 wd to Z" in r.note


def test_cpli_is_na_when_the_end_milestone_has_no_baseline_finish():
    r = _cpli([A160, _end()], [("A", "Z", "FS", 0)], {"A": "2026-03-27 17:00"})
    assert r.status == "n/a" and "baseline finish" in r.note


def test_cpli_is_na_without_an_open_end_milestone():
    r = _cpli(
        [A160, dict(todo("Z"), early_end_date="2026-03-27 17:00")], [("A", "Z", "FS", 0)], {"Z": "2026-03-31 17:00"}
    )
    assert r.status == "n/a" and "milestone" in r.note


def test_cpli_with_must_finish_by_ignores_the_baseline():
    chain = CHAIN[:2] + [dict(CHAIN[2], total_float_hr_cnt="-16")]
    s = snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], **MFB)
    bl = Baseline.from_snapshot(snap([dict(todo("Z"), early_end_date="2026-04-30 17:00")]))
    assert run(DCMA, "DCMA-13", s, bl).value == pytest.approx(0.9)


# --- framework -----------------------------------------------------------------------------


def test_broken_rule_reports_error_not_crash(monkeypatch):
    from xerscope.analysis.quality import rules

    def boom(_context, **_):
        raise RuntimeError("kaput")

    monkeypatch.setitem(rules.RULES, "p6_06_large_float", rules.Rule("p6_06_large_float", boom, "%", ""))
    r = run(P6, "P6-06", LOGIC)
    assert r.status == "error" and "kaput" in r.note


def test_results_have_no_nan_status():
    s = snap([todo("A")])
    for std in builtin_standards().values():
        for m in std.metrics:
            r = run_metric(m, AnalysisContext(s))
            assert r.status in {"pass", "fail", "info", "n/a"}, (m.id, r.note)
            assert r.value is None or pd.notna(r.value)


def test_start_milestone_without_successor_is_an_open_end_for_p6():
    # No milestone passes the successor check; a start milestone must drive something, and a
    # not-started one needs a predecessor too (test_p6_logic_exemptions).
    s = snap([todo("S", task_type="TT_Mile", target_drtn_hr_cnt="0"), todo("A")], [("S", "A", "FS", 0)])
    assert codes(run(P6, "P6-01", s)) == ["A", "S"]  # A: no successor; S: no predecessor
    s = snap([todo("S", task_type="TT_Mile", target_drtn_hr_cnt="0"), todo("A")], [("A", "S", "FS", 0)])
    assert codes(run(P6, "P6-01", s)) == ["A", "S"]  # A: no predecessor; S: no successor


# --- integrity ------------------------------------------------------------------------------

INTEGRITY = builtin_standards()["INTEGRITY"]


def test_recalculated_flags_stale_dates():
    # A's stored dates are what P6 would compute; B's float was not updated after an edit.
    s = snap(
        [
            todo(
                "A",
                early_end_date="2026-03-02 17:00",
                late_start_date="2026-03-02 08:00",
                late_end_date="2026-03-02 17:00",
                target_drtn_hr_cnt="8",
                remain_drtn_hr_cnt="8",
            ),
            todo(
                "B",
                early_start_date="2026-03-03 08:00",
                early_end_date="2026-03-03 17:00",
                late_start_date="2026-03-03 08:00",
                late_end_date="2026-03-03 17:00",
                target_drtn_hr_cnt="8",
                remain_drtn_hr_cnt="8",
                total_float_hr_cnt="40",
            ),
        ],
        [("A", "B", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-01", s)
    assert codes(r) == ["B"] and r.status == "fail"
    assert "total_float_hr_cnt: 40 -> 0.0" in r.flagged.iloc[0]["differences"]


@pytest.mark.oracle("characterization")
def test_recalculated_ignores_a_stored_free_float_that_differs():
    """INT-01 compares the stored early and late dates and total float, not free float (integrity.py STORED_FIELDS).
    B starts Tue 2026-03-03 08:00, the next working period after A's early finish Mon 17:00, so A's free float is
    0 h: the stored 40 h differs, and every compared field of A and B matches."""
    s = snap(
        [
            todo(
                "A",
                early_end_date="2026-03-02 17:00",
                late_start_date="2026-03-02 08:00",
                late_end_date="2026-03-02 17:00",
                target_drtn_hr_cnt="8",
                remain_drtn_hr_cnt="8",
                total_float_hr_cnt="0",
                free_float_hr_cnt="40",
            ),
            todo(
                "B",
                early_start_date="2026-03-03 08:00",
                early_end_date="2026-03-03 17:00",
                late_start_date="2026-03-03 08:00",
                late_end_date="2026-03-03 17:00",
                target_drtn_hr_cnt="8",
                remain_drtn_hr_cnt="8",
                total_float_hr_cnt="0",
            ),
        ],
        [("A", "B", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-01", s)
    assert codes(r) == [] and r.status == "pass"


def test_recalculated_note_gives_the_latest_early_finish_and_external_dates():
    """Scheduling Results 'Latest Early Finish Date': stored (latest activity finish) against recalculated."""
    s = snap(
        [
            todo("A", early_end_date="2026-03-02 17:00", **hours(8)),
            todo("B", early_start_date="2026-03-03 08:00", early_end_date="2026-03-05 17:00", **hours(8)),
            todo("C", external_early_start_date="2026-03-02 08:00", early_end_date="2026-03-02 17:00", **hours(8)),
        ],
        [("A", "B", "FS", 0)],
    )
    note = run(INTEGRITY, "INT-01", s).note
    assert "latest early finish stored 2026-03-05 17:00, recalculated 2026-03-03 17:00" in note
    assert "1 tasks with external dates" in note


def test_out_of_sequence_progress_is_listed():
    s = snap([todo("A"), active("B"), done("C"), active("D")], [("A", "B", "FS", 0), ("C", "D", "FS", 0)])
    r = run(INTEGRITY, "INT-02", s)
    assert codes(r) == ["B"] and r.denominator == 3  # B, C, D started; D follows a finished C
    assert r.flagged.iloc[0]["ahead_of"] == "A (FS)"


def test_out_of_sequence_follows_the_status_at_the_data_date():
    """P6 log 'Out of sequence activities': started before the predecessor has completed.

    Calibrated on a P6 Check Schedule report: FS predecessor not complete, SS predecessor not started;
    FF and SF links, and a predecessor that completed after the successor's start, are not listed.
    """
    s = snap(
        [
            todo("A"),  # not started, FS -> B: listed
            active("B"),
            active("C", act_start_date="2026-02-23 08:00"),  # started, SS -> D: D started earlier, not listed
            active("D", act_start_date="2026-02-20 08:00"),
            todo("E"),  # not started, SS -> F: listed
            active("F"),
            active("G"),  # not complete, FF -> H: not listed
            active("H"),
            done("I", act_end_date="2026-02-25 17:00"),  # completed after J started, FS -> J: not listed
            active("J", act_start_date="2026-02-23 08:00"),
        ],
        [
            ("A", "B", "FS", 0),
            ("C", "D", "SS", 0),
            ("E", "F", "SS", 0),
            ("G", "H", "FF", 0),
            ("I", "J", "FS", 0),
        ],
    )
    r = run(INTEGRITY, "INT-02", s)
    assert codes(r) == ["B", "F"] and counts(r) == (2, 8)
    assert dict(zip(r.flagged["task_code"], r.flagged["ahead_of"], strict=True)) == {"B": "A (FS)", "F": "E (SS)"}


def test_relationship_loop_lists_the_activities_on_the_loop():
    """P6 log error 'Activities that have invalid relationship loops': A -> B -> C -> A, D hangs off C."""
    s = snap(
        [todo("A"), todo("B"), todo("C"), todo("D"), todo("E")],
        [("A", "B", "FS", 0), ("B", "C", "FS", 0), ("C", "A", "FS", 0), ("C", "D", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-04", s)
    assert codes(r) == ["A", "B", "C"] and counts(r) == (3, 5) and r.status == "fail"
    clean = snap([todo("A"), todo("B")], [("A", "B", "FS", 0)])
    assert counts(run(INTEGRITY, "INT-04", clean)) == (0, 2) and run(INTEGRITY, "INT-04", clean).status == "pass"


def test_log_lists_activities_without_predecessors_or_successors_unfiltered():
    """P6 log warnings: the raw list. P6-01 exempts started activities and skips completed ones."""
    s = snap(
        [todo("M", **SM), todo("A"), todo("B"), active("S"), done("D")],
        [("M", "A", "FS", 0), ("A", "B", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-05", s)
    reasons = dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))
    assert reasons == {
        "M": "no predecessor",
        "B": "no successor",
        "S": "no predecessor, no successor",
        "D": "no predecessor, no successor",
    }
    assert counts(r) == (4, 5) and r.status == "info"
    assert codes(run(P6, "P6-01", s)) == ["B", "M", "S"]


@pytest.mark.oracle("standard")
def test_log_counts_a_link_to_another_project_as_a_predecessor_or_a_successor():
    """INT-05 (integrity.py docstring): 'a relationship to another project counts'. Each external link answers
    only its own end."""
    # A: external predecessor X9 and successor B, flagged by nothing; B: predecessor A, no successor -> 1 / 2
    r = run(INTEGRITY, "INT-05", snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("X9", "A", "FS", 0, "2")]))
    reasons = dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))
    assert reasons == {"B": "no successor"} and counts(r) == (1, 2)
    # B drives Y1, a task of project 2 (a TASKPRED row of project 2): B has an external successor; A has no predecessor
    text = with_second_project(
        xer_text([todo("A"), todo("B")], [("A", "B", "FS", 0)]), "P2", ["Y1"], "2026-03-02 08:00"
    )
    lines = text.splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    row = dict.fromkeys(header, "")
    row.update(task_pred_id="99", task_id="100", pred_task_id=snap([todo("A"), todo("B")]).by_code.at["B", "task_id"])
    row.update(proj_id="2", pred_proj_id="1", pred_type="PR_FS", lag_hr_cnt="0")
    lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    with_successor = build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")
    r = run(INTEGRITY, "INT-05", with_successor)
    reasons = dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))
    assert reasons == {"A": "no predecessor"} and counts(r) == (1, 2)


def test_log_lists_every_actual_date_after_the_data_date():
    """P6 log warning: 'The activities in which the data date is before the actual date'; no exclusion.

    The data date is Mon 2026-03-02 08:00.
    """
    s = snap(
        [
            active("A", act_start_date="2026-03-05 08:00"),  # started after the data date
            done("B", act_end_date="2026-03-04 17:00"),  # finished after it
            done("C"),  # both actuals in February
            active("L", task_type="TT_LOE", act_start_date="2026-03-05 08:00"),  # LOE: P6-10b leaves it out
            todo("N"),
        ]
    )
    r = run(INTEGRITY, "INT-06", s)
    assert codes(r) == ["A", "B", "L"] and counts(r) == (3, 5) and r.status == "fail"
    assert codes(run(P6, "P6-10b", s)) == ["A", "B"]


def test_unsatisfied_constraint_is_a_constraint_the_recalculated_date_misses():
    """B follows A (8 h each, FS), so its early start is Tue 2026-03-03 08:00 and its early finish Tue 17:00."""
    s = snap(
        [
            todo("A", **hours(8)),
            todo("B", cstr_type="CS_MSOB", cstr_date="2026-03-02 08:00", **hours(8)),  # Start on or before Mon: missed
            todo("C", cstr_type="CS_MSOA", cstr_date="2026-03-02 08:00", **hours(8)),  # no earlier than Mon: met
            todo("D", cstr_type="CS_MSOB", cstr_date="2026-03-10 08:00", **hours(8)),  # met
            todo("E", cstr_type="CS_ALAP", **hours(8)),  # no date to meet
        ],
        [("A", "B", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-07", s)
    assert codes(r) == ["B"] and counts(r) == (1, 3) and r.status == "info"
    assert r.flagged.iloc[0]["unsatisfied"].startswith("Start on or before 2026-03-02 08:00: early start 2026-03-03")


@pytest.mark.oracle("standard")
def test_unsatisfied_constraint_reads_the_secondary_constraint_too():
    """INT-07 reads the primary and the secondary constraint (cstr_type2, cstr_date2). B follows A (8 h each, FS), so
    its early finish is Tue 2026-03-03 17:00: its secondary Finish on or before Mon 17:00 is missed, its primary
    Start on or after Mon 08:00 is met. F has only a met secondary constraint. G has both missed (start and finish)."""
    s = snap(
        [
            todo("A", **hours(8)),
            todo(
                "B",
                cstr_type="CS_MSOA",
                cstr_date="2026-03-02 08:00",
                cstr_type2="CS_MEOB",
                cstr_date2="2026-03-02 17:00",
                **hours(8),
            ),
            todo("F", cstr_type2="CS_MSOB", cstr_date2="2026-03-10 08:00", **hours(8)),
            todo(
                "G",
                cstr_type="CS_MSOB",
                cstr_date="2026-03-02 08:00",
                cstr_type2="CS_MEOB",
                cstr_date2="2026-03-02 17:00",
                **hours(8),
            ),
        ],
        [("A", "B", "FS", 0), ("A", "G", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-07", s)
    assert codes(r) == ["B", "G"] and counts(r) == (2, 3)
    texts = dict(zip(r.flagged["task_code"], r.flagged["unsatisfied"], strict=True))
    assert "Finish on or before 2026-03-02 17:00: early finish 2026-03-03" in texts["B"]
    assert "Start on or before" not in texts["B"]
    assert texts["G"].startswith("Start on or before 2026-03-02 08:00: early start 2026-03-03")
    assert "; Finish on or before 2026-03-02 17:00: early finish 2026-03-03" in texts["G"]


def test_a_constraint_met_in_working_time_is_satisfied():
    """A constraint date and a recalculated date that name the same working minute meet. The CPM
    places A's Start On at Tue 00:00 at Tue 08:00 (a date in non-working time is the start of the
    next working period, docs/formulas.md): compared as clock times, 08:00 is not 00:00 and A was
    reported unsatisfied (the P6 23.12 corpus has 215 Start on or After and 149 Finish on or Before
    dates at 00:00). B (Start on or before Mon, held to Tue by its FS predecessor) still is; G's
    Mandatory Finish at Mon 08:00 is met as written."""
    s = snap(
        [
            todo("P", **hours(8)),
            todo("A", cstr_type="CS_MSO", cstr_date="2026-03-03 00:00", **hours(8)),
            todo("B", cstr_type="CS_MSOB", cstr_date="2026-03-02 08:00", **hours(8)),
            todo("G", cstr_type="CS_MANDFIN", cstr_date="2026-03-09 08:00", **hours(40)),
        ],
        [("P", "B", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-07", s)
    assert codes(r) == ["B"] and counts(r) == (1, 3)


def test_unsatisfied_relationship_is_a_link_the_successor_dates_break():
    """B has a Mandatory start on Mon 2026-03-02, while its FS predecessor A (80 h) finishes Fri 2026-03-13 17:00."""
    s = snap(
        [
            todo("A", **hours(80)),
            todo("B", cstr_type="CS_MANDSTART", cstr_date="2026-03-02 08:00", **hours(8)),
            todo("C", **hours(8)),
            todo("D", **hours(8)),
        ],
        [("A", "B", "FS", 0), ("C", "D", "FS", 0)],
    )
    r = run(INTEGRITY, "INT-08", s)
    assert links(r) == [("A", "B")] and counts(r) == (1, 2) and r.status == "info"
    assert r.flagged.iloc[0]["reason"] == "successor start 2026-03-02 08:00 before predecessor finish 2026-03-13 17:00"


@pytest.mark.oracle("standard")
def test_unsatisfied_relationship_reads_a_start_to_finish_link_against_the_predecessor_start():
    """SF: the successor must not finish before the predecessor starts (integrity.py docstring, P6 log exception
    'Tasks with unsatisfied relationships'). A (8 h) has a Mandatory start Mon 2026-03-16 08:00, so it starts 08:00
    and finishes 17:00. B1 has a Mandatory finish Mon 2026-03-02 17:00, two weeks before A starts: broken.
    B2 finishes Mon 2026-03-16 12:00, after A's start but before A's finish: not broken, which separates the
    comparison against the predecessor start from one against its finish."""
    a = todo("A", cstr_type="CS_MANDSTART", cstr_date="2026-03-16 08:00", **hours(8))
    broken = snap(
        [a, todo("B1", cstr_type="CS_MANDFIN", cstr_date="2026-03-02 17:00", **hours(8))], [("A", "B1", "SF", 0)]
    )
    r = run(INTEGRITY, "INT-08", broken)
    assert links(r) == [("A", "B1")] and counts(r) == (1, 1)
    assert r.flagged.iloc[0]["reason"] == "successor finish 2026-03-02 17:00 before predecessor start 2026-03-16 08:00"
    met = snap(
        [a, todo("B2", cstr_type="CS_MANDFIN", cstr_date="2026-03-16 12:00", **hours(8))], [("A", "B2", "SF", 0)]
    )
    r = run(INTEGRITY, "INT-08", met)
    assert links(r) == [] and counts(r) == (0, 1)


def test_late_activities_use_working_time():
    # Finished Fri 17:00 against a baseline of Mon 08:00: the same working minute, not late.
    bl = Baseline.from_snapshot(snap([todo("A", early_end_date="2026-03-09 08:00")]))
    now = snap([todo("A", early_end_date="2026-03-06 17:00")])
    assert codes(run(P6, "P6-12", now, bl)) == []
    later = snap([todo("A", early_end_date="2026-03-09 09:00")])
    r = run(P6, "P6-12", later, bl)
    # one working hour late on an 8 h day; P6 prints a late finish as a negative variance
    assert codes(r) == ["A"] and r.flagged.iloc[0]["finish_variance_wd"] == pytest.approx(-1 / 8, abs=0.01)


def test_a_late_finish_too_small_to_show_reads_zero_without_a_sign():
    """One working minute late on an 8 h day: 1 / 480 day, 0.00 at the two decimals of the column.
    The task is late and listed; its variance prints 0.0, never -0.0."""
    bl = Baseline.from_snapshot(snap([todo("A", early_end_date="2026-03-09 09:00")]))
    now = snap([todo("A", early_end_date="2026-03-09 09:01")])
    r = run(P6, "P6-12", now, bl)
    assert codes(r) == ["A"]
    assert str(r.flagged.iloc[0]["finish_variance_wd"]) == "0.0"


def test_the_generic_late_rule_gives_the_variance_with_p6s_sign():
    """late_vs_baseline is the parameterised form of P6-12: its finish_variance_wd reads as P6's
    Finish Variance, baseline finish minus finish, so a late task reads negative.

    A: baseline finish Mon 2026-03-02 17:00, finish Fri 2026-03-13 17:00, 8 h days:
    Tue 3 to Fri 6 (4 days) + Mon 9 to Fri 13 (5 days) = 9 working days = 72 h.
    Tolerance 40 h: late, variance -9.0. Tolerance 72 h: not later by more than 72 h, not late."""
    from xerscope.analysis.quality.rules import RULES

    bl = Baseline.from_snapshot(snap([todo("A", early_end_date="2026-03-02 17:00")]))
    now = snap([todo("A", early_end_date="2026-03-13 17:00")])
    late = RULES["late_vs_baseline"].function(AnalysisContext(now, baseline=bl), tolerance_hours=40)
    assert codes(late) == ["A"] and counts(late) == (1, 1)
    assert late.flagged.iloc[0]["finish_variance_wd"] == pytest.approx(-9.0)
    assert codes(RULES["late_vs_baseline"].function(AnalysisContext(now, baseline=bl), tolerance_hours=72)) == []


def test_assignment_dates_integrity():
    stored = dict(
        restart_date="2026-03-02 08:00",
        reend_date="2026-03-03 17:00",
        rem_late_start_date="2026-03-02 08:00",
        rem_late_end_date="2026-03-03 17:00",
    )
    asg = [
        {"task_code": "A", "rsrc_id": "R8", "remain_qty": "16", "remain_qty_per_hr": "1", **stored},
        {"task_code": "B", "rsrc_id": "R8", "remain_qty": "16", "remain_qty_per_hr": "1", **stored},
    ]
    s = snap(
        [
            todo("A", target_drtn_hr_cnt="16", remain_drtn_hr_cnt="16"),
            todo("B", target_drtn_hr_cnt="16", remain_drtn_hr_cnt="16"),
        ],
        [("A", "B", "FS", 0)],
        assign=asg,
        resources=[{"rsrc_id": "R8", "rsrc_short_name": "FITTER", "rsrc_type": "RT_Labor", "clndr_id": "C8"}],
    )
    r = run(INTEGRITY, "INT-03", s)
    assert (r.numerator, r.denominator) == (1, 2)  # B's assignment was not moved after A
    assert r.flagged.iloc[0]["task_code"] == "B" and r.flagged.iloc[0]["resource"] == "FITTER"


# --- DCMA DECM v8.0 ---------------------------------------------------------------------------

DECM = builtin_standards()["DECM"]
D_BL = Baseline.from_snapshot(
    snap(
        [
            todo("A", early_start_date="2026-03-02 08:00"),
            *[todo(c, early_start_date="2026-03-03 08:00") for c in "BDME"],
            todo("Z", early_start_date="2026-03-20 17:00", early_end_date="2026-03-20 17:00"),
        ]
    )
)
D_NOW = snap(
    [
        todo("A"),
        todo("B"),
        todo("M", task_type="TT_FinMile", target_drtn_hr_cnt="0"),
        todo("D"),
        todo("Z", task_type="TT_FinMile", target_drtn_hr_cnt="0"),
        active("E"),
    ],
    [
        ("A", "B", "FF", 0),
        ("A", "M", "FF", 0),
        ("B", "Z", "FS", 0),
        ("M", "Z", "FS", 0),
        ("A", "D", "FS", 0),
        ("D", "Z", "SS", 0),
        ("E", "Z", "FS", 8),
    ],
)


def test_decm_dangling_logic():
    # B: only an FF predecessor (open start); M: a milestone only needs a predecessor;
    # D: only an SS successor (open finish); E: in progress counts too, no predecessor;
    # A (earliest baseline start) and Z (latest baseline finish) are exempt.
    r = run(DECM, "06A204b", D_NOW, D_BL)
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "B": "open start (no FS/SS predecessor)",
        "D": "open finish (no FS/FF successor)",
        "E": "open start (no FS/SS predecessor)",
    }
    assert r.denominator == 6 and r.status == "fail"


@pytest.mark.oracle("standard")
def test_decm_06a209a_flags_mandatory_constraints_on_either_slot_of_incomplete_tasks():
    """06A209a: X/Y = 0 %, hard constraints = Mandatory Start, Mandatory Finish, on incomplete tasks.
    A: mandatory start; B: mandatory finish as the secondary constraint; C: a soft constraint;
    D: complete (out of the population); E: started, mandatory start (a started task still counts).
    Flagged A, B, E: 3 of the 4 incomplete tasks (A, B, C, E)."""
    s = snap(
        [
            todo("A", cstr_type="CS_MANDSTART", cstr_date="2026-03-04 08:00"),
            todo(
                "B",
                cstr_type="CS_MSOA",
                cstr_date="2026-03-04 08:00",
                cstr_type2="CS_MANDFIN",
                cstr_date2="2026-03-09 17:00",
            ),
            todo("C", cstr_type="CS_MSOA", cstr_date="2026-03-04 08:00"),
            done("D", cstr_type="CS_MANDFIN", cstr_date="2026-02-13 17:00"),
            active("E", cstr_type="CS_MANDSTART", cstr_date="2026-02-23 08:00"),
        ]
    )
    r = run(DECM, "06A209a", s)
    assert codes(r) == ["A", "B", "E"]
    assert (r.numerator, r.denominator) == (3, 4)


# Block 7 "METRIC THRESHOLD" of each DECM v8.0 sheet (ssitools.com/helpandsuport/DECM/<id>.pdf). "= 0%" and
# "X=0" are written <= 0: a count is never negative. Two exceptions: 06A211a's "X/Y <= 20%" is of a sample whose
# rationale a person judges (info), and 06A401a's "X=0" is by the constraint method (the slip test passes or fails).
DECM_THRESHOLDS = {
    "06A204b": ("<=", 0, "%"),
    "06A205a": ("<=", 10, "%"),
    "06A208a": ("<=", 0, "count"),
    "06A209a": ("<=", 0, "%"),
    "06A210a": ("<=", 0, "%"),
    "06A211a": (None, None, "%"),
    "06A212a": ("<=", 0, "count"),
    "06A401a": ("==", 1, "pass/fail"),
    "06A501a": ("<=", 5, "%"),
    "06A504a": ("<=", 10, "%"),
    "06A504b": ("<=", 10, "%"),
    "06A505a": ("<=", 5, "%"),
    "06A505b": ("<=", 5, "%"),
    "06A506a": ("<=", 5, "%"),
    "06A506b": ("<=", 0, "count"),
    "06A506c": ("<=", 1, "%"),
}


@pytest.mark.oracle("standard")
def test_decm_limits_are_those_of_the_sheets():
    limits = {metric.id: (metric.comparator, metric.threshold, metric.unit) for metric in DECM.metrics}
    assert limits == DECM_THRESHOLDS


@pytest.mark.oracle("standard")
def test_decm_06a208a_counts_a_summary_with_a_predecessor_only():
    """Block 6: "summary tasks/activities with logic applied (# predecessors > 0 or # successors > 0)"."""
    s = snap([todo("A"), todo("W", task_type="TT_WBS")], [("A", "W", "FS", 0)])
    r = run(DECM, "06A208a", s)
    assert (r.numerator, r.status) == (1, "fail")


@pytest.mark.oracle("standard")
def test_decm_06a210a_leaves_out_a_finished_level_of_effort():
    """Block 9.1: "Incomplete LOE tasks/activities equals no actual finish date in the IMS"."""
    s = snap([done("L", task_type="TT_LOE"), todo("T")], [("L", "T", "FS", 0)])
    r = run(DECM, "06A210a", s)
    assert (counts(r), r.status) == ((0, 0), "n/a")


@pytest.mark.oracle("standard")
def test_decm_06a501a_counts_a_missing_start_or_a_missing_finish():
    """Block 10.2: tasks "without a baseline start date or a baseline finish date": NOSTART and NOFINISH."""
    s = snap([todo("NOSTART"), todo("NOFINISH")])
    baseline = Baseline.from_snapshot(s)
    baseline.frame.loc["NOSTART", "bl_start"] = pd.NaT
    baseline.frame.loc["NOFINISH", "bl_finish"] = pd.NaT
    r = run(DECM, "06A501a", s, baseline)
    assert (counts(r), r.status) == ((2, 2), "fail")


@pytest.mark.oracle("standard")
def test_decm_06a506c_does_not_count_a_forecast_before_the_status_date():
    """Block 9.4: forecast dates before the status date are invalid and "not counted in this metric". A's
    forecast start is three weeks before the data date in both updates; B's is months after it."""
    from xerscope.store import SnapshotStore

    updates = [
        snap([todo("A", early_start_date=past), todo("B", early_start_date="2026-07-01 08:00")], data_date=data_date)
        for data_date, past in (("2026-03-02 08:00", "2026-02-09 08:00"), ("2026-04-06 08:00", "2026-03-16 08:00"))
    ]
    store = SnapshotStore(updates)
    assert run_metric(DECM["06A506c"], AnalysisContext(store[1], store)).numerator == 0


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("hours_of_the_two", [("17:00", "08:00"), ("08:00", "17:00")])
@pytest.mark.parametrize(("earlier_day", "is_a_period_older"), [("2026-03-03", False), ("2026-03-02", True),
                                                                ("2026-03-01", True)])  # fmt: skip
def test_decm_compares_the_update_a_status_period_older_by_calendar_day(
    hours_of_the_two, earlier_day, is_a_period_older
):
    """06A504a / 06A506c compare the month's IMS with the previous one; the period is 28 calendar days, whatever
    the clock time of the two status dates. The later one is Mon 30 March 2026: 3, 2 and 1 March are 27, 28 and
    29 days before."""
    from xerscope.store import SnapshotStore

    earlier_hour, later_hour = hours_of_the_two
    updates = [
        snap([active("A")], data_date=f"{earlier_day} {earlier_hour}"),
        snap([active("A")], data_date=f"2026-03-30 {later_hour}"),
    ]
    store = SnapshotStore(updates)
    for metric_id in ("06A504a", "06A506c"):
        r = run_metric(DECM[metric_id], AnalysisContext(store[1], store))
        assert (r.status != "n/a") == is_a_period_older, metric_id


def _linked_to_other_projects():
    """T: A -> B and a level of effort L -> A, with four links to other projects: from X (project P2, in the
    file) into B, from a project not in the file into A, and from A and from L into Y (project P2)."""
    main = xer_text(
        [todo("A"), todo("B"), todo("L", task_type="TT_LOE")],
        [("A", "B", "FS", 0), ("L", "A", "SS", 0), ("100", "B", "FS", 8, "2"), ("900", "A", "FS", 8, "9")],
    )
    lines = with_second_project(main, "P2", ["X", "Y"], "2026-03-02 08:00").splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    for link, predecessor in (("8", "1"), ("9", "3")):  # A and L, into Y (task 101 of project 2)
        row = dict(task_pred_id=link, task_id="101", pred_task_id=predecessor, proj_id="2", pred_proj_id="1")
        row |= dict(pred_type="PR_FS", lag_hr_cnt="8")
        lines.insert(at + 2, "%R\t" + "\t".join(row.get(column, "") for column in header))
    return build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")


@pytest.mark.oracle("characterization")
def test_decm_link_checks_say_which_links_to_other_projects_they_leave_out():
    """How DCMA counts a link to another project no sheet says; the counts are unchanged and the note gives what
    they leave out. 06A212a shows the in-file predecessor as its own step, not as one that is not complete."""
    s = _linked_to_other_projects()
    lags = run(DECM, "06A205a", s)
    assert (codes(lags), lags.note) == (["B"], "1 link(s) from a project not in the file: not counted")
    level = run(DECM, "06A210a", s)
    assert level.note == "1 incomplete LOE with a successor in another project: that link is not read"
    order = run(DECM, "06A212a", s)
    removed = {step.label: len(step.removed) for step in order.funnel.steps}
    assert removed["predecessor in the project"] == 1 and removed["predecessor not complete"] == 0
    assert "2 link(s) from a predecessor in another project: not counted" in order.note
    assert "2 incomplete task(s) with a successor in another project: that link is not read" in order.note
    alone = snap([todo("A"), todo("B")], [("A", "B", "FS", 0)])
    assert [run(DECM, metric_id, alone).note for metric_id in ("06A205a", "06A210a", "06A212a")] == [
        "",
        "nothing to check",
        "",
    ]


@pytest.mark.oracle("characterization")
def test_decm_06a212a_says_how_many_flagged_links_hold_no_working_time():
    """The sheet's [(S.AS|S.FS) < P.FS] reads the clock and names no calendar, so S, starting at 07:00 when its
    predecessor P starts at 08:00 the same Monday, is out of sequence; the note says no working time of P's
    calendar separates the two. T starts a working day before its predecessor."""
    s = snap(
        [
            todo("P"),
            todo("S", early_start_date="2026-03-02 07:00"),
            todo("Q", early_start_date="2026-03-03 08:00"),
            todo("T"),
        ],
        [("P", "S", "SS", 0), ("Q", "T", "SS", 0)],
    )
    r = run(DECM, "06A212a", s)
    assert links(r) == [("P", "S"), ("Q", "T")]
    assert r.note == "1 of them with no working time between the two dates on the predecessor's calendar"


@pytest.mark.oracle("characterization")
def test_decm_06a211a_says_how_many_tasks_have_no_total_float():
    """A task without a total float cannot be above the limit: it stays in the base and the note says so, as
    for DCMA-06."""
    r = run(DECM, "06A211a", snap([todo("A", total_float_hr_cnt=""), todo("B")]))
    assert (counts(r), r.note) == ((0, 2), "1 without total float (kept in the checked population, cannot be flagged)")
    assert run(DECM, "06A211a", snap([todo("B")])).note == ""


@pytest.mark.oracle("characterization")
def test_decm_reads_completeness_from_the_status():
    """The sheets say "no actual finish date"; xerscope reads the status, which agrees with the dates in P6's own
    exports. STATUS is complete without an actual finish: out of the incomplete tasks (06A505b lists it). DATE has
    an actual finish and an active status: still among them."""
    hard = dict(cstr_type="CS_MANDFIN", cstr_date="2026-03-13 17:00")
    s = snap(
        [
            todo("STATUS", status_code="TK_Complete", **hard),
            active("DATE", act_end_date="2026-02-27 17:00", **hard),
        ]
    )
    assert (codes(run(DECM, "06A209a", s)), counts(run(DECM, "06A209a", s))) == (["DATE"], (1, 1))
    assert codes(run(DECM, "06A505b", s)) == ["STATUS"]


FORECAST_AHEAD = dict(early_end_date="2026-05-29 17:00")  # a finish after both status dates (06A506c, block 9.4)


@pytest.mark.oracle("standard")
def test_decm_06a506c_boundaries_of_the_dates_the_sheet_reads():
    """Block 9.4: a forecast before the status date is invalid and not counted, start or finish, in either
    update (10.4.b does not itself ask it of the earlier finish; 9.4 does). Block 10.4.a.ii: started work
    rides only with an actual start "on or prior to the previous IMS status date". Status dates: Mon 2 and
    Mon 30 March 2026, 08:00; a start or finish on the status date itself is valid, one minute before is not."""
    from xerscope.store import SnapshotStore

    then, now = "2026-03-02 08:00", "2026-03-30 08:00"
    later = "2026-04-03 17:00"

    def update(data_date, **changed):
        not_started = dict.fromkeys(("START_AT", "START_BEFORE", "START_BEFORE_EARLIER"), data_date)
        finishes = dict.fromkeys(("RUN", "NEW_START", "FINISH_AT", "FINISH_BEFORE", "FINISH_EARLIER"), later)
        actual_starts = dict.fromkeys(finishes, then)
        for table, values in ((not_started, "start"), (finishes, "finish"), (actual_starts, "actual")):
            table.update(changed.get(values, {}))
        tasks = [todo(code, early_start_date=start, **hours(8)) for code, start in not_started.items()]
        tasks += [
            active(code, act_start_date=actual_starts[code], early_end_date=finish) for code, finish in finishes.items()
        ]
        return snap(tasks, data_date=data_date)

    earlier = update(
        then, start={"START_BEFORE_EARLIER": "2026-03-02 07:59"}, finish={"FINISH_EARLIER": "2026-03-02 07:59"}
    )
    latest = update(
        now,
        start={"START_BEFORE": "2026-03-30 07:59"},
        finish={"FINISH_AT": now, "FINISH_BEFORE": "2026-03-30 07:59"},
        actual={"NEW_START": "2026-03-02 08:01"},
    )
    store = SnapshotStore([earlier, latest])
    r = run_metric(DECM["06A506c"], AnalysisContext(store[1], store))
    assert codes(r) == ["FINISH_AT", "RUN", "START_AT"]
    assert r.denominator == 8


@pytest.mark.oracle("characterization")
def test_decm_06a505b_takes_the_complete_status_below_100_percent():
    """xerscope's convention: the sheet defines complete by the percentage alone (block 9.1), the rule also takes
    P6's status "complete"."""
    finished = todo("F", status_code="TK_Complete", complete_pct_type="CP_Phys", phys_complete_pct="90")
    under_way = active("Q", complete_pct_type="CP_Phys", phys_complete_pct="90")
    r = run(DECM, "06A505b", snap([finished, under_way]))
    assert (codes(r), counts(r)) == (["F"], (1, 1))


def test_decm_lags_summary_logic_and_loe():
    assert codes(run(DECM, "06A205a", D_NOW)) == ["Z"]  # E -> Z has an 8 h lag
    s = snap(
        [todo("W", task_type="TT_WBS"), todo("A"), todo("L", task_type="TT_LOE"), todo("L2", task_type="TT_LOE")],
        [("W", "A", "FS", 0), ("L", "A", "FS", 0), ("L2", "L", "SS", 0)],
    )
    assert run(DECM, "06A208a", s).numerator == 1
    r = run(DECM, "06A210a", s)
    assert codes(r) == ["L"] and r.denominator == 2  # L2 only drives another LOE


def test_decm_out_of_sequence_counts_relationships():
    s = snap(
        [todo("A", early_end_date="2026-03-06 17:00"), active("B"), todo("C"), todo("D")],
        [("A", "B", "FS", 0), ("C", "D", "FS", -8)],
    )
    s.tasks.loc[s.tasks["task_code"] == "D", "start"] = pd.Timestamp("2026-03-13 09:00")  # overlap via the lead
    s.tasks.loc[s.tasks["task_code"] == "C", "finish"] = pd.Timestamp("2026-03-13 17:00")
    r = run(DECM, "06A212a", s)
    assert links(r) == [("A", "B"), ("C", "D")]
    assert r.status == "fail"


def test_decm_out_of_sequence_ignores_a_completed_predecessor():
    # the sheet counts relationships with an incomplete predecessor: a successor started
    # before a predecessor that has since finished is no longer out of sequence
    s = snap(
        [
            done("P1", act_end_date="2026-02-27 17:00"),
            active("S1", act_start_date="2026-02-23 08:00"),
            active("P2", act_start_date="2026-02-23 08:00"),
            active("S2", act_start_date="2026-02-25 08:00"),
        ],
        [("P1", "S1", "FS", 0), ("P2", "S2", "FS", 0)],
    )
    r = run(DECM, "06A212a", s)
    assert links(r) == [("P2", "S2")] and r.denominator == 1


def test_decm_06a212a_keeps_a_level_of_effort_predecessor():
    """UNRESOLVED (06A212a v8.0 does not mention LOE; block 10 takes "all the finish-to-start
    relationships in the IMS containing an incomplete predecessor task/activity or milestone"). Pins the
    current reading: LOE (to 13/03) -> A FS, A started 23/02: out of sequence."""
    s = snap([active("LOE", task_type="TT_LOE"), active("A")], [("LOE", "A", "FS", 0)])
    r = run(DECM, "06A212a", s)
    assert (links(r), r.denominator) == ([("LOE", "A")], 1)


def test_decm_06a212a_threshold_is_a_count_of_zero():
    """06A212a v8.0, block 6: "X = Count of out of sequence conditions"; block 7: "X = 0". One
    condition among 100 links from incomplete predecessors (1 %) fails; none passes. T000..T100 run one
    hour each, back to back."""
    hour = pd.Timestamp("2026-03-02 08:00")
    chain = [
        todo(f"T{i:03}", early_start_date=f"{hour + pd.Timedelta(hours=i):%Y-%m-%d %H:%M}",
             early_end_date=f"{hour + pd.Timedelta(hours=i + 1):%Y-%m-%d %H:%M}")
        for i in range(101)
    ]  # fmt: skip
    in_sequence = [(f"T{i:03}", f"T{i + 1:03}", "FS", 0) for i in range(100)]
    assert run(DECM, "06A212a", snap(chain, in_sequence)).status == "pass"
    chain[100] = active("T100", act_start_date="2026-02-23 08:00")  # started before T099 finishes
    r = run(DECM, "06A212a", snap(chain, in_sequence))
    assert (links(r), r.denominator, r.status) == ([("T099", "T100")], 100, "fail")


def test_decm_baseline_and_actual_dates():
    bl = Baseline.from_snapshot(snap([todo("A"), todo("B")]))
    now = snap(
        [
            todo("A"),
            todo("B"),
            todo("NEW"),
            todo("P", phys_complete_pct="50", complete_pct_type="CP_Phys"),  # progress, no actual start
            done("F", act_end_date="2026-03-04 17:00"),
        ]
    )  # actual after the data date
    r = run(DECM, "06A501a", now, bl)
    assert codes(r) == ["F", "NEW", "P"] and "2 of 5 tasks" in r.note
    assert codes(run(DECM, "06A505a", now)) == ["P"]
    # In progress = % complete above 0 and below 100 (06A505a block 9.1): P, at 50 %, is; S (TK_Active, 0 %,
    # no actual start), Q (started, 0 %) and Z (not started) are at 0 % and are not.
    shows = snap(
        [
            todo("P", phys_complete_pct="50", complete_pct_type="CP_Phys"),
            todo("S", status_code="TK_Active", target_drtn_hr_cnt="40", remain_drtn_hr_cnt="40"),
            active("Q", target_drtn_hr_cnt="40"),
            todo("Z"),
        ]
    )
    r = run(DECM, "06A505a", shows)
    assert (codes(r), r.denominator) == (["P"], 1)
    r = run(DECM, "06A506a", now)
    assert codes(r) == ["F"] and r.denominator == 1  # of the activities with an actual start


def _progress(code, percent, **kw):
    """One activity showing ``percent`` as Physical % Complete."""
    return todo(code, complete_pct_type="CP_Phys", phys_complete_pct=str(percent), **kw)


@pytest.mark.oracle("standard")
def test_decm_06a505a_counts_wrong_actual_dates_on_work_in_progress():
    """06A505a v8.0, block 6: "X = Count of in progress tasks/activities & milestones with no actual start date
    or an actual finish date"; "Y = Total count of in progress tasks/activities & milestones"; block 9.1: in
    progress is "EV percent complete > 0% and < 100%". Nine finished at 100 % are not in progress; GOOD has its
    actual start; NOSTART has none; ENDED has an actual finish; ZERO, started at 0 %, is not in progress. 2 / 3."""
    started = dict(status_code="TK_Active", act_start_date="2026-02-23 08:00")
    finished = dict(status_code="TK_Complete", act_start_date="2026-02-02 08:00", act_end_date="2026-02-06 17:00")
    s = snap(
        [_progress(f"D{i}", 100, **finished) for i in range(9)]
        + [
            _progress("GOOD", 50, **started),
            _progress("NOSTART", 50),
            _progress("ENDED", 50, **started, act_end_date="2026-02-27 17:00"),
            _progress("ZERO", 0, **started),
        ]
    )
    r = run(DECM, "06A505a", s)
    assert (counts(r), r.status) == ((2, 3), "fail")
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "ENDED": "actual finish",
        "NOSTART": "no actual start",
    }


@pytest.mark.oracle("standard")
def test_decm_06a505a_in_progress_is_above_0_and_below_100_percent():
    """Block 9.1 bounds: 0 % and 100 % are out; 1 %, 99 % and 40 % (with an actual finish and no actual start,
    counted once) are in. 3 / 3. Without any of them there is nothing to check."""
    out = [_progress("ZERO", 0), _progress("ALL", 100)]
    in_progress = [
        _progress("ONE", 1),
        _progress("MOST", 99),
        _progress("BOTH", 40, act_end_date="2026-02-27 17:00"),
    ]
    r = run(DECM, "06A505a", snap(out + in_progress))
    assert (codes(r), r.denominator) == (["BOTH", "MOST", "ONE"], 3)
    assert r.flagged.set_index("task_code").at["BOTH", "reason"] == "no actual start, actual finish"
    assert run(DECM, "06A505a", snap(out)).status == "n/a"


def test_decm_100_percent_is_100_percent():
    """06A505b counts tasks showing 100 % complete without an actual finish. Units % Complete is
    actual / at completion units x 100 (Oracle, Percent Complete Columns of the Activity Table):
    19,999 of 20,000 h is 99.995 %, not complete. Rounded to 2 decimals it read 100.0 and was
    counted."""
    s = snap(
        [
            active("U", complete_pct_type="CP_Units", act_work_qty="19999", remain_work_qty="1"),
            active("C", complete_pct_type="CP_Phys", phys_complete_pct="100"),
        ]
    )
    assert s.by_code.at["U", "pct_complete"] == pytest.approx(99.995, abs=1e-9)
    r = run(DECM, "06A505b", s)
    assert codes(r) == ["C"] and r.denominator == 1


def test_decm_actuals_changed_needs_the_previous_update():
    from xerscope.store import SnapshotStore

    # DECM compares status periods: the update 28 days earlier, not last week's
    w1 = snap([active("A"), done("B")])  # data date 2 March
    w2 = snap([active("A", act_start_date="2026-02-24 08:00"), done("B")], data_date="2026-03-30 08:00")
    store = SnapshotStore([w1, w2])
    r = run_metric(DECM["06A504a"], AnalysisContext(store[1], store))
    assert codes(r) == ["A"] and r.denominator == 2
    assert run_metric(DECM["06A504b"], AnalysisContext(store[1], store)).numerator == 0
    assert run_metric(DECM["06A504a"], AnalysisContext(w2)).status == "n/a"
    week = snap([active("A", act_start_date="2026-02-24 08:00"), done("B")], data_date="2026-03-09 08:00")
    assert run_metric(DECM["06A504a"], AnalysisContext(week, SnapshotStore([w1, week]))).status == "n/a"  # 7 days


def one_month_later(metric_id, before, now):
    """``metric_id`` on the update of 30 March, ``now``, compared with the one of 2 March, ``before``."""
    from xerscope.store import SnapshotStore

    store = SnapshotStore([snap(before), snap(now, data_date="2026-03-30 08:00")])
    return run_metric(DECM[metric_id], AnalysisContext(store[1], store))


def dated(metric_id, code, day):
    """An activity whose actual start (06A504a) or actual finish (06A504b) is ``day``."""
    if metric_id == "06A504a":
        return active(code, act_start_date=f"{day} 08:00")
    return done(code, act_start_date="2026-02-09 08:00", act_end_date=f"{day} 17:00")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("metric_id", ["06A504a", "06A504b"])
def test_actuals_changed_divides_by_the_activities_dated_in_the_earlier_update(metric_id):
    """06A504a v8.0 block 10 step 1: "Identify and count the total number of tasks/activities & milestones with
    an actual start date in the previous month IMS; this is the denominator (Y)"; 06A504b says the same of the
    actual finish. Block 7: "X/Y <= 10%".

    Partition "dated since". Dated in the earlier month: A and B, Y = 2. A's date moves by one day, B's does not:
    X = 1. N0 to N7 get their date on 16 March, after the earlier month: not in Y. 1 / 2 = 50 %, over 10 %."""
    since = [f"N{i}" for i in range(8)]
    before = [dated(metric_id, "A", "2026-02-25"), dated(metric_id, "B", "2026-02-25"), *map(todo, since)]
    now = [
        dated(metric_id, "A", "2026-02-26"),
        dated(metric_id, "B", "2026-02-25"),
        *(dated(metric_id, code, "2026-03-16") for code in since),
    ]
    found = one_month_later(metric_id, before, now)
    assert (counts(found), found.value, found.status, codes(found)) == ((1, 2), 50.0, "fail", ["A"])


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("metric_id", ["06A504a", "06A504b"])
def test_actuals_changed_keeps_a_deleted_activity_in_the_denominator(metric_id):
    """06A504a / b v8.0 block 10 step 1: Y is counted in "the previous month's IMS".

    Partition "deleted since". A and B are dated in the earlier month: Y = 2, though B is gone from this one."""
    before = [dated(metric_id, "A", "2026-02-25"), dated(metric_id, "B", "2026-02-25")]
    found = one_month_later(metric_id, before, [dated(metric_id, "A", "2026-02-25")])
    assert found.denominator == 2


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize("metric_id", ["06A504a", "06A504b"])
def test_actuals_changed_notes_a_deleted_activity_and_does_not_count_it_as_changed(metric_id):
    """UNRESOLVED: 06A504a / b v8.0 block 10 step 2 compares the date "from the current month's IMS", and a deleted
    activity has none; the sheet does not say whether it is changed. Convention kept here: not in X, and the note
    says how many there are.

    Partition "deleted since". A keeps its date, B is deleted: X = 0, 0 / 2 passes, and the note holds the count 1."""
    before = [dated(metric_id, "A", "2026-02-25"), dated(metric_id, "B", "2026-02-25")]
    found = one_month_later(metric_id, before, [dated(metric_id, "A", "2026-02-25")])
    assert (found.numerator, found.status, codes(found)) == (0, "pass", [])
    assert re.search(r"\b1\b", found.note), found.note


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize("metric_id", ["06A504a", "06A504b"])
def test_actuals_changed_notes_the_update_whose_tasks_are_checked(metric_id):
    """The note goes with the sets in the exports: it says the ``checked`` rows are those of the update of 2 March.

    Decision table: nothing deleted, the update alone; B deleted, the update and the count 1; nothing dated in the
    earlier update, no rows to place: "nothing to check"."""
    a, b = dated(metric_id, "A", "2026-02-25"), dated(metric_id, "B", "2026-02-25")
    assert one_month_later(metric_id, [a, b], [a, b]).note == "checked: tasks of the update of 2026-03-02"
    deleted = one_month_later(metric_id, [a, b], [a])
    assert deleted.note == "checked: tasks of the update of 2026-03-02, 1 of them deleted since"
    assert one_month_later(metric_id, [todo("A")], [a]).note == "nothing to check"


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("metric_id", ["06A504a", "06A504b"])
def test_actuals_changed_is_na_when_nothing_was_dated_in_the_earlier_update(metric_id):
    """06A504a / b v8.0 block 10 step 1: Y is counted in "the previous month's IMS".

    Partition "nothing dated earlier". A gets its date after the earlier month: Y = 0, X/Y has no value."""
    found = one_month_later(metric_id, [todo("A")], [dated(metric_id, "A", "2026-03-16")])
    assert (counts(found), found.status) == ((0, 0), "n/a")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("metric_id", ["06A504a", "06A504b"])
@pytest.mark.parametrize(("changed", "share_pct", "status"), [(1, 10.0, "pass"), (2, 20.0, "fail")])
def test_actuals_changed_passes_at_ten_percent_of_the_earlier_update(metric_id, changed, share_pct, status):
    """06A504a / b v8.0 block 7: "X/Y <= 10%"; block 10 step 1: Y is counted in "the previous month's IMS".

    Boundary value. Ten activities dated in the earlier month: Y = 10. One changed, 1 / 10 = 10 %, on the
    threshold: pass. Two changed, 2 / 10 = 20 %: fail. Ten more dated since are not in Y (with them the shares
    would read 5 % and 10 %, both passing)."""
    earlier = [f"E{i}" for i in range(10)]
    since = [f"N{i}" for i in range(10)]
    before = [*(dated(metric_id, code, "2026-02-25") for code in earlier), *map(todo, since)]
    now = [
        *(dated(metric_id, code, "2026-02-26") for code in earlier[:changed]),
        *(dated(metric_id, code, "2026-02-25") for code in earlier[changed:]),
        *(dated(metric_id, code, "2026-03-16") for code in since),
    ]
    found = one_month_later(metric_id, before, now)
    assert (counts(found), found.value, found.status) == ((changed, 10), share_pct, status)


def test_decm_06a506b_counts_incomplete_tasks_only():
    """06A506b v8.0, block 6: "X = Count of incomplete tasks/activities & milestones with either forecast
    start or" "forecast finish on or before the status date"; block 9: "Incomplete tasks/activities or
    milestones equals no actual finish date in the IMS." D1, D2 finished: out. L, not started, forecast
    start Fri 27 Feb before the data date (Mon 2 Mar 08:00): flagged. 1 / 1."""
    s = snap([done("D1"), done("D2"), todo("L", early_start_date="2026-02-27 08:00")])
    r = run(DECM, "06A506b", s)
    assert (codes(r), r.denominator) == (["L"], 1)


def test_decm_riding_the_status_date():
    from xerscope.store import SnapshotStore

    # R's forecast start is the data date in both updates, a month apart: it rides.
    # NOW rides only in the current update (start 2026-03-30 is 20 wd after the first data date 2026-03-02,
    # outside the 3 wd window; 2026-04-06 is the second data date): "in both updates" leaves it out.
    # GONE is the mirror: it rode in the first update and starts 2026-05-04, 20 wd after the second.
    m1 = snap(
        [
            todo("R", early_start_date="2026-03-02 08:00"),
            todo("OK", early_start_date="2026-03-02 08:00"),
            todo("NOW", early_start_date="2026-03-30 08:00"),
            todo("GONE", early_start_date="2026-03-02 08:00"),
        ]
    )
    m2 = snap(
        [
            todo("R", early_start_date="2026-04-06 08:00"),
            active("OK", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="16"),
            todo("NOW", early_start_date="2026-04-06 08:00"),
            todo("GONE", early_start_date="2026-05-04 08:00"),
        ],
        data_date="2026-04-06 08:00",
    )
    store = SnapshotStore([m1, m2])
    r = run_metric(DECM["06A506c"], AnalysisContext(store[1], store))
    assert codes(r) == ["R"] and r.denominator == 4


def test_decm_riding_the_status_date_takes_the_status_period_as_a_parameter():
    from xerscope.analysis.quality.audit import with_settings
    from xerscope.store import SnapshotStore

    # Two weekly updates: R's forecast start is the data date in both. The 28-day default has no earlier
    # update to compare with; a 7-day period compares the two and R rides.
    w1 = snap([todo("R", early_start_date="2026-03-02 08:00")])
    w2 = snap([todo("R", early_start_date="2026-03-09 08:00")], data_date="2026-03-09 08:00")
    store = SnapshotStore([w1, w2])
    context = AnalysisContext(store[1], store)
    default = run_metric(DECM["06A506c"], context)
    assert default.status == "n/a" and "28 days older" in default.note
    shorter = run_metric(with_settings(DECM["06A506c"], params={"status_period_days": 7}), context)
    assert codes(shorter) == ["R"] and counts(shorter) == (1, 1)
    assert run_metric(with_settings(DECM["06A506c"], params={"status_period_days": 8}), context).status == "n/a"


@pytest.mark.oracle("standard")
def test_decm_06a506c_counts_every_incomplete_activity():
    """06A506c v8.0: block 6, "Y = Total count of incomplete tasks/activities & milestones"; block 10.1 counts all of
    them in the current IMS; 10.4.d: a remaining duration within +/- 2 working days rides. L (level of effort, started)
    keeps 80 h and rides; T goes from 80 h to 40 h, 5 working days of progress; NEW is not in the earlier update and
    cannot ride; DONE, a finished level of effort, is out. 1 / 3."""
    from xerscope.store import SnapshotStore

    level = dict(task_type="TT_LOE", **FORECAST_AHEAD)
    m1 = snap([active("L", remain_drtn_hr_cnt="80", **level), active("T", remain_drtn_hr_cnt="80")])
    m2 = snap(
        [active("L", remain_drtn_hr_cnt="80", **level), active("T"), todo("NEW"), done("DONE", **level)],
        data_date="2026-04-06 08:00",
    )
    store = SnapshotStore([m1, m2])
    r = run_metric(DECM["06A506c"], AnalysisContext(store[1], store))
    assert (codes(r), counts(r), r.status) == (["L"], (1, 3), "fail")
    assert r.flagged.set_index("task_code").at["L", "reason"] == "remaining duration unchanged"


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("new_work", "flagged", "expected", "status"),
    [(120, ["R"], (1, 121), "pass"), (0, ["R"], (1, 1), "fail")],
)
def test_decm_06a506c_new_activities_are_in_the_total(new_work, flagged, expected, status):
    """R's forecast start is the data date in both updates: it rides. Activities added since the earlier update are
    incomplete work of the present one (block 10.1): 1 / 121 = 0.83 %, within the 1 % of block 7."""
    from xerscope.store import SnapshotStore

    m1 = snap([todo("R", early_start_date="2026-03-02 08:00")])
    added = [todo(f"N{i}", early_start_date="2026-05-04 08:00") for i in range(new_work)]
    m2 = snap([todo("R", early_start_date="2026-04-06 08:00"), *added], data_date="2026-04-06 08:00")
    store = SnapshotStore([m1, m2])
    r = run_metric(DECM["06A506c"], AnalysisContext(store[1], store))
    assert (codes(r), counts(r), r.status) == (flagged, expected, status)


@pytest.mark.oracle("standard")
def test_decm_06a506c_is_checked_when_every_activity_is_new():
    """Three incomplete activities, none in the earlier update: 0 riding out of 3, not "n/a" (block 10.1)."""
    from xerscope.store import SnapshotStore

    store = SnapshotStore([snap([done("OLD")]), snap([todo("A"), todo("B"), todo("C")], data_date="2026-04-06 08:00")])
    r = run_metric(DECM["06A506c"], AnalysisContext(store[1], store))
    assert (counts(r), r.status) == ((0, 3), "pass")


def test_decm_riding_the_status_date_started_work():
    from xerscope.store import SnapshotStore

    # Started a month ago in both updates. S keeps 40 h remaining (5 wd) while the data date
    # moved a month: its finish slid with the status date. M went from 40 h to 16 h: progress.
    m1 = snap(
        [
            active("S", act_start_date="2026-02-23 08:00", remain_drtn_hr_cnt="40", **FORECAST_AHEAD),
            active("M", act_start_date="2026-02-23 08:00", remain_drtn_hr_cnt="40", **FORECAST_AHEAD),
        ]
    )
    m2 = snap(
        [
            active("S", act_start_date="2026-02-23 08:00", remain_drtn_hr_cnt="40", **FORECAST_AHEAD),
            active("M", act_start_date="2026-02-23 08:00", remain_drtn_hr_cnt="16", **FORECAST_AHEAD),
        ],
        data_date="2026-04-06 08:00",
    )
    store = SnapshotStore([m1, m2])
    r = run_metric(DECM["06A506c"], AnalysisContext(store[1], store))
    assert codes(r) == ["S"] and r.denominator == 2
    assert r.flagged.set_index("task_code").at["S", "reason"] == "remaining duration unchanged"


def test_decm_open_ends_on_a_progressed_schedule():
    # D finished; S started with an FS predecessor and no successor: open finish (started
    # tasks count); T not started, FF-only predecessor: open start. Z, the baseline's last
    # finish, is exempt. The update is its own baseline: its planned dates (target_*) are read.
    def plan(start, finish):
        return dict(target_start_date=start, target_end_date=finish)

    s = snap(
        [
            done("D", **plan("2026-02-02 08:00", "2026-02-13 17:00")),
            active("S", early_end_date="2026-03-13 17:00", **plan("2026-02-23 08:00", "2026-03-13 17:00")),
            todo("T", early_end_date="2026-03-13 17:00", **plan("2026-03-02 08:00", "2026-03-13 17:00")),
            todo(
                "Z",
                early_start_date="2026-03-16 08:00",
                early_end_date="2026-03-20 17:00",
                **plan("2026-03-16 08:00", "2026-03-20 17:00"),
            ),
        ],
        [("D", "S", "FS", 0), ("D", "T", "FF", 0), ("T", "Z", "FS", 0)],
    )
    r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
    flagged = r.flagged.set_index("task_code")["reason"]
    assert codes(r) == ["S", "T"] and r.denominator == 3  # D is complete: out of the population
    assert flagged["S"].startswith("open finish") and flagged["T"].startswith("open start")


def test_decm_milestone_needs_only_one_link_per_side():
    s = snap(
        [
            todo("A", early_end_date="2026-03-03 17:00"),
            todo("MS", task_type="TT_FinMile", target_drtn_hr_cnt="0", early_end_date="2026-03-03 17:00"),
            todo("T", early_end_date="2026-03-06 17:00"),
            todo("Z", early_end_date="2026-03-20 17:00"),
        ],
        [("A", "MS", "FS", 0), ("A", "T", "FS", 0), ("MS", "Z", "SS", 0), ("T", "Z", "SS", 0)],
    )
    r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
    assert "T" in codes(r) and "MS" not in codes(r)  # same SS-only successor: open for a task only


def test_decm_project_start_exemption_does_not_move_once_work_is_done():
    # D (finished) is the project's first start in the baseline; B, next in line and
    # without a predecessor, is an open start, not the project start.
    s = snap(
        [
            done("D", target_start_date="2026-02-02 08:00", target_end_date="2026-02-06 17:00"),
            todo("B", target_start_date="2026-02-09 08:00", target_end_date="2026-02-13 17:00"),
            todo("C", target_start_date="2026-02-16 08:00", target_end_date="2026-02-20 17:00"),
        ],
        [("B", "C", "FS", 0)],
    )
    r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
    assert "B" in codes(r)  # open start
    assert "C" not in codes(r)  # the last finish of the whole baseline: exempt


@pytest.mark.oracle("standard")
def test_decm_06a204b_exempts_every_first_and_last_task_of_the_same_date():
    """06A204b v8.0, block 9: the first tasks have the earliest baseline start *date* in the IMS, the last the
    latest baseline finish date. A and B start on 2 March at 07:00 and 08:00, Y and Z finish on 6 March at 17:00
    and 18:00: all four are exempt, though none of B and Y has the earliest or latest instant. C starts on 3
    March and X finishes on 5 March, each without the link on that side: flagged. 2 / 6."""
    tasks = [
        planned("A", "2026-03-02 07:00", "2026-03-04 17:00"),
        planned("B", "2026-03-02 08:00", "2026-03-04 17:00"),
        planned("C", "2026-03-03 08:00", "2026-03-04 17:00"),
        planned("X", "2026-03-05 08:00", "2026-03-05 17:00"),
        planned("Y", "2026-03-05 08:00", "2026-03-06 17:00"),
        planned("Z", "2026-03-05 08:00", "2026-03-06 18:00"),
    ]
    preds = [("A", "Y", "FS", 0), ("B", "Z", "FS", 0), ("C", "Y", "FS", 0), ("A", "X", "FS", 0)]
    s = snap(tasks, preds)
    result = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
    assert (codes(result), result.denominator) == (["C", "X"], 6)


def planned(code: str, start: str, finish: str, **extra) -> dict:
    """A not-started task whose baseline (planned) and forecast dates are ``start`` -> ``finish``."""
    dates = dict(target_start_date=start, target_end_date=finish, early_start_date=start, early_end_date=finish)
    return todo(code, **dates, **hours(8), **extra)


@pytest.mark.parametrize(("link_type", "expected"), [("FF", ["X"]), ("SF", ["X"]), ("FS", []), ("SS", [])])
def test_decm_06a204b_reads_a_link_to_another_project_by_its_type(link_type, expected):
    """06A204b v8.0, block 9: an open start is a task whose predecessors are "only finish to finish,
    start to finish, or blanks"; the sheet does not set links to other projects apart. X's only
    predecessor is X9 of project 2 (not in the file): linked FF or SF, X is an open start; FS or SS, not.
    A (first start) -> B (last finish) and X -> B, all FS: nothing else is open."""
    tasks = [
        planned("A", "2026-03-02 08:00", "2026-03-02 17:00"),
        planned("X", "2026-03-03 08:00", "2026-03-03 17:00"),
        planned("B", "2026-03-04 08:00", "2026-03-05 17:00"),
    ]
    s = snap(tasks, [("A", "B", "FS", 0), ("X", "B", "FS", 0), ("X9", "X", link_type, 0, "2")])
    r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
    assert (codes(r), r.denominator) == (expected, 3)


def test_decm_06a204b_reads_a_link_to_another_project_as_successor_by_its_type():
    """06A204b v8.0, block 9, open finish: successors "only start to start, start to finish, or blanks".
    A (first start) -> M and A -> Z (last finish), FS. M's only successor is Y1 in project 2 of the same
    file: linked SS, M is an open finish; linked FS, it is not."""
    tasks = [
        planned("A", "2026-03-02 08:00", "2026-03-02 17:00"),  # task_id 1
        planned("M", "2026-03-03 08:00", "2026-03-03 17:00"),  # task_id 2
        planned("Z", "2026-03-04 08:00", "2026-03-05 17:00"),  # task_id 3
    ]
    for link_type, expected in (("SS", ["M"]), ("FS", [])):
        text = xer_text(tasks, [("A", "M", "FS", 0), ("A", "Z", "FS", 0)])
        lines = with_second_project(text, "P2", ["Y1"], "2026-03-02 08:00").splitlines()  # Y1: task_id 100
        i = lines.index("%T\tTASKPRED")
        header = lines[i + 1].split("\t")[1:]
        row = dict.fromkeys(header, "")
        row.update(task_pred_id="9", task_id="100", pred_task_id="2", proj_id="2", pred_proj_id="1",
                   pred_type=f"PR_{link_type}", lag_hr_cnt="0")  # fmt: skip
        lines.insert(i + 2, "%R\t" + "\t".join(row[c] for c in header))
        s = build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), project_code="T")
        r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
        assert (codes(r), r.denominator) == (expected, 3)


def test_decm_06a204b_first_and_last_are_read_in_the_whole_ims():
    """06A204b v8.0, block 9: "The first tasks/activities & milestones have the earliest baseline start
    date in the IMS and should be excluded from the open start portion of this metric." and "The last
    tasks/activities & milestones have the latest baseline finish date in the IMS..."; "Non-LOE" is in
    X, Y and the steps only, not in these assumptions (rewritten in v3.4-v3.6 after "Non-LOE" came in
    v3.3). FIRST 03/03 -> LAST 04/03 (FS); FIRST has no predecessor, LAST no successor.
    - Without LOE: FIRST is first, LAST is last: nothing flagged, 0 / 2.
    - LOE 02/03-31/03, strictly earlier and later: FIRST and LAST lose the exemption, 2 / 2.
    - LOE 03/03 08:00-04/03 17:00, tied with both: "The first tasks/activities & milestones" (plural)
      share the earliest start, so FIRST and LAST keep it, 0 / 2.
    """
    discrete = [
        planned("FIRST", "2026-03-03 08:00", "2026-03-03 17:00"),
        planned("LAST", "2026-03-04 08:00", "2026-03-04 17:00"),
    ]
    wider = planned("LOE", "2026-03-02 08:00", "2026-03-31 17:00", task_type="TT_LOE")
    tied = planned("LOE", "2026-03-03 08:00", "2026-03-04 17:00", task_type="TT_LOE")
    for tasks, expected in ((discrete, []), ([wider, *discrete], ["FIRST", "LAST"]), ([tied, *discrete], [])):
        s = snap(tasks, [("FIRST", "LAST", "FS", 0)])
        r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
        assert (codes(r), r.denominator) == (expected, 2)


def test_decm_06a204b_own_baseline_reads_planned_starts():
    """06A204b v8.0, block 9: "The first tasks/activities & milestones have the earliest baseline start
    date in the IMS". When the update is its own baseline, P6's BL Project Start is the planned start
    (docs/standards.md, R1; EPPM 47222: BL1 Start "is set to the planned start date"; Planned Start "is
    not changed by the project scheduler after the activity has started"), not the actual start.
    S (start milestone, planned 02/03 08:00, no predecessor) -> A -> F (finish milestone, 31/03).
    T started 23/02, planned 09/03, no predecessor, T -> F: its baseline start is 09/03, so S stays the
    first and T is an open start. D, finished, planned 09/03-20/03, actual start 02/02, no logic: out
    of the population, and its planned start does not take S's exemption either. 1 / 4."""
    tasks = [
        todo("S", **SM, target_start_date="2026-03-02 08:00", target_end_date="2026-03-02 08:00"),
        planned("A", "2026-03-03 08:00", "2026-03-13 17:00"),
        todo("F", **FM, target_start_date="2026-03-31 17:00", target_end_date="2026-03-31 17:00"),
        active("T", target_start_date="2026-03-09 08:00", target_end_date="2026-03-20 17:00"),
        done("D", target_start_date="2026-03-09 08:00", target_end_date="2026-03-20 17:00"),
    ]
    s = snap(tasks, [("S", "A", "FS", 0), ("A", "F", "FS", 0), ("T", "F", "FS", 0)])
    r = run(DECM, "06A204b", s, Baseline.from_snapshot(s))
    assert (codes(r), r.denominator) == (["T"], 4)


def test_actuals_changed_counts_a_removed_date_on_both_sides():
    """A loses its actual start, B's moves: 2 of the 2 activities dated in the earlier update
    (the share was 200 % when the denominator counted only today's dates)."""
    from xerkit import active, todo

    from xerscope.analysis import AnalysisContext
    from xerscope.store import SnapshotStore

    a = snap([active("A"), active("B"), todo("C")])
    b = snap([todo("A"), active("B", act_start_date="2026-02-24 08:00"), todo("C")], data_date="2026-03-30 08:00")
    store = SnapshotStore([a, b])
    out = run_metric(DECM["06A504a"], AnalysisContext(store[1], store))
    assert sorted(out.flagged["task_code"]) == ["A", "B"] and (out.numerator, out.denominator) == (2, 2)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("metric_id", "column", "moved_to", "is_changed"),
    [
        ("06A504a", "act_start_date", "2026-02-23 00:00", False),
        ("06A504a", "act_start_date", "2026-02-23 23:59", False),
        ("06A504a", "act_start_date", "2026-02-22 23:59", True),
        ("06A504a", "act_start_date", "2026-02-24 00:00", True),
        ("06A504b", "act_end_date", "2026-02-27 09:00", False),
        ("06A504b", "act_end_date", "2026-02-28 00:00", True),
    ],
)
def test_actuals_changed_compares_dates_not_hours(metric_id, column, moved_to, is_changed):
    """06A504a / b v8.0 block 10 step 3: "the actual start dates are different between the previous and current
    month". A ran from Mon 23 Feb 08:00 to Fri 27 Feb 17:00: another hour of that day is the same date."""
    from xerscope.store import SnapshotStore

    dates = {"act_start_date": "2026-02-23 08:00", "act_end_date": "2026-02-27 17:00"}
    before = snap([done("A", **dates)])
    now = snap([done("A", **{**dates, column: moved_to})], data_date="2026-03-30 08:00")
    store = SnapshotStore([before, now])
    found = run_metric(DECM[metric_id], AnalysisContext(store[1], store))
    assert (found.numerator, found.denominator) == (int(is_changed), 1)


# --- no data date ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("std", "metric"), [(P6, "P6-13"), (DCMA, "DCMA-11"), (DCMA, "DCMA-12"), (DCMA, "DCMA-13"), (DCMA, "DCMA-14")]
)
def test_data_date_checks_are_na_without_a_data_date(std, metric):
    s = snap(
        [done("A"), active("B"), todo("C", early_end_date="2026-03-20 17:00")],
        [("A", "B", "FS", 0), ("B", "C", "FS", 0)],
        project={"last_recalc_date": "", "plan_start_date": ""},
    )
    assert s.data_date is None
    r = run(std, metric, s, Baseline.planned(s))
    assert r.status == "n/a" and "status date" in r.note


def test_decm_out_of_sequence_without_incomplete_activity_finds_nothing():
    s = snap([done("A"), done("B")], [("A", "B", "FS", 0)])
    r = run(DECM, "06A212a", s)
    assert r.status != "error" and r.numerator == 0


# --- Audit L2 (PAM 200.1 confrontation): date grain, inter-project links, BEI base, missing float ----


def test_dcma_09_compares_dates_by_day_p6_by_timestamp():
    """DCMA-EA PAM 200.1 §4.9 reasons in dates ("on or before 8/1/09, not after 8/1/09"): an actual start
    on the status date, later in the day, is not beyond it. P6 Check Schedule keeps the timestamp
    (an actual at 12:00 is after a data date at 08:00). `date_grain` carries the difference. SAMEDAY
    and LATE are under way (§4.9 counts incomplete tasks): 1 / 3."""
    s = snap(
        [
            active("SAMEDAY", act_start_date="2026-03-02 12:00", early_end_date="2026-03-13 17:00"),
            active("LATE", act_start_date="2026-03-03 09:00", early_end_date="2026-03-13 17:00"),
            todo("FINE"),
        ]
    )
    r = run(DCMA, "DCMA-09", s)
    assert (codes(r), r.denominator) == (["LATE"], 3)
    assert "day" in r.note
    assert codes(run(P6, "P6-10b", s)) == ["LATE", "SAMEDAY"]


def test_dcma_11_due_by_day():
    """PAM 200.1 §4.11: due when the baseline finish is on or before the status date. Data date Monday
    08:00; a baseline finish that Monday at 17:00 is due (and missed when the forecast is Thursday)."""
    st = "2026-02-02 08:00"
    s = snap(
        [
            todo("SAME", early_end_date="2026-03-05 17:00", target_start_date=st, target_end_date="2026-03-02 17:00"),
            todo("REF", early_end_date="2026-03-05 17:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
            todo("NEXT", early_end_date="2026-03-05 17:00", target_start_date=st, target_end_date="2026-03-03 08:00"),
        ]
    )
    r = run(DCMA, "DCMA-11", s, Baseline.planned(s))
    assert (codes(r), r.denominator) == (["REF", "SAME"], 2)  # NEXT is due tomorrow: out


def test_dcma_14_counts_completed_by_the_status_date_only():
    """PAM 200.1 §3.1.2.4 step 5: "Filter the Actual Finish data to include only dates up to the current
    reporting period". A task finished after the status date is due but not completed yet."""
    st = "2026-02-02 08:00"
    bl = dict(target_start_date=st, target_end_date="2026-02-27 17:00")
    s = snap(
        [
            done("LATEACT", act_end_date="2026-03-04 17:00", **bl),
            done("OK", **bl),
            todo("MISS", early_end_date="2026-03-20 17:00", **bl),
        ]
    )
    r = run(DCMA, "DCMA-14", s, Baseline.planned(s))
    assert (r.numerator, r.denominator) == (1, 3)
    assert r.value == pytest.approx(1 / 3)
    assert "1 completed after the status date" in r.note


def test_dcma_14_leaves_out_zero_duration_tasks_and_says_so():
    """PAM 200.1 §3.1.2.4 step 1: "Filter out ... zero duration tasks (milestones)": a TT_Task with no
    original duration is out of the base, and the funnel step records what was removed."""
    st = "2026-02-02 08:00"
    bl = dict(target_start_date=st, target_end_date="2026-02-27 17:00")
    s = snap(
        [
            done("OK", **bl),
            todo("ZERO", target_drtn_hr_cnt="0", **bl),
            todo("MISS", early_end_date="2026-03-20 17:00", **bl),
        ]
    )
    r = run(DCMA, "DCMA-14", s, Baseline.planned(s))
    assert (r.numerator, r.denominator) == (1, 2)
    step = next(step for step in r.funnel.steps if "original duration" in step.label)
    assert list(step.removed["task_code"]) == ["ZERO"]
    assert "1 without original duration" in r.note


@pytest.mark.oracle("characterization")
def test_zero_duration_task_characterization():
    """UNRESOLVED (without_loe_and_milestones, fourteen_point/population.py): PAM 200.1 §4.0 excludes
    milestones and does not name the duration. Pinned reading: ZERO, a TT_Task with no original duration,
    is a task of every check but the two whose text names the duration, DCMA-10 (§4.10) and DCMA-14
    (§3.1.2.4 step 1).

    ZERO, A and NONE: not started, no logic, planned finish 2026-02-27 before the status date; A alone
    has a resource. Population 3 where ZERO stays, 2 where it is left out.
    """
    planned = dict(target_start_date="2026-02-02 08:00", target_end_date="2026-02-27 17:00")
    s = snap(
        [todo("ZERO", target_drtn_hr_cnt="0", **planned), todo("A", **planned), todo("NONE", **planned)],
        rsrc=["A"],
    )
    expected = {
        "DCMA-01": ((3, 3), ["A", "NONE", "ZERO"]),
        "DCMA-05": ((0, 3), []),
        "DCMA-06": ((0, 3), []),
        "DCMA-07": ((0, 3), []),
        "DCMA-08": ((0, 3), []),
        "DCMA-09": ((0, 3), []),
        "DCMA-10": ((1, 2), ["NONE"]),
        "DCMA-11": ((3, 3), ["A", "NONE", "ZERO"]),
        "DCMA-14": ((0, 2), ["A", "NONE"]),
    }
    for metric, (found, flagged) in expected.items():
        r = run(DCMA, metric, s, Baseline.planned(s))
        assert ((r.numerator, r.denominator), codes(r)) == (found, flagged), metric


@pytest.mark.oracle("characterization")
def test_links_into_a_zero_duration_task_characterization():
    """UNRESOLVED (without_loe_and_milestones, fourteen_point/population.py): ZERO, a TT_Task with no
    original duration, is a task of the relationship checks too. A -> ZERO (FS, lag 8 h) and ZERO -> B (FS, lag 0): both
    relationships are checked by DCMA-02, DCMA-03 and DCMA-04, and the lag into ZERO is counted.
    """
    s = snap(
        [todo("A"), todo("ZERO", target_drtn_hr_cnt="0"), todo("B")],
        preds=[("A", "ZERO", "FS", 8), ("ZERO", "B", "FS", 0)],
    )
    r = run(DCMA, "DCMA-02", s)
    assert ((r.numerator, r.denominator), links(r)) == ((0, 2), [])
    r = run(DCMA, "DCMA-03", s)
    assert ((r.numerator, r.denominator), links(r)) == ((1, 2), [("A", "ZERO")])
    r = run(DCMA, "DCMA-04", s)
    assert (r.numerator, r.denominator) == (2, 2)


def test_dcma_06_07_name_open_tasks_without_float():
    """PAM 200.1 is silent on a missing float: the task stays in "# of incomplete tasks" and cannot be
    flagged; the note says how many and why."""
    s = snap(
        [
            todo("A", total_float_hr_cnt="400"),
            todo("NOFLOAT", total_float_hr_cnt=""),
            todo("N", total_float_hr_cnt="-8"),
        ]
    )
    high = run(DCMA, "DCMA-06", s)
    assert (codes(high), high.denominator) == (["A"], 3)
    assert "1 without total float (kept in the checked population, cannot be flagged)" in high.note
    neg = run(DCMA, "DCMA-07", s)
    assert (codes(neg), neg.denominator) == (["N"], 3)
    assert "1 without total float" in neg.note


def test_dcma_13_has_no_value_when_the_float_is_missing():
    """A missing total float is not 0: with a Must Finish By and no float on the finish driver the
    CPLI is n/a, with the reason, instead of 1.00."""
    chain = CHAIN[:2] + [dict(CHAIN[2], total_float_hr_cnt="")]
    r = run(DCMA, "DCMA-13", snap(chain, [("A", "B", "FS", 0), ("B", "Z", "FS", 0)], **MFB))
    assert r.value is None
    assert "total float missing" in r.note


def test_dcma_11_missed_is_date_after_or_working_variance_above_zero():
    """DCMA-EA PAM 200.1 §4.11: missed when "the actual finish date or forecast finish date ... is after
    the baseline finish date OR the Finish Variance (Early Finish minus Baseline Finish) is greater than
    zero". Two readings joined by "or": calendar date, or working time on the task's calendar.
    Five-day calendar, status date Mon 2026-03-02 08:00, four tasks due (baseline finish Fri 02-27)."""
    st = "2026-02-02 08:00"
    s = snap(
        [
            done("SAT", act_end_date="2026-02-28 09:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
            done("SAMEDAY", act_end_date="2026-02-27 17:00", target_start_date=st, target_end_date="2026-02-27 12:00"),
            done("MON", act_end_date="2026-03-02 09:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
            done("ONTIME", act_end_date="2026-02-27 17:00", target_start_date=st, target_end_date="2026-02-27 17:00"),
        ]
    )
    r = run(DCMA, "DCMA-11", s, Baseline.planned(s))
    # SAT: date after, 0 h of working time; SAMEDAY: same date, 12:00 -> 17:00 = 4 working hours on the
    # fixture's calendar (12:00-13:00 is a break); MON: both; ONTIME: neither.
    assert (codes(r), r.denominator) == (["MON", "SAMEDAY", "SAT"], 4)
    reason_by_task = dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True))
    assert reason_by_task == {"SAT": "date after baseline finish", "SAMEDAY": "finish variance 4 h", "MON": "both"}


def test_cpli_without_must_finish_by_measures_cpl_and_float_on_the_same_milestone():
    """Without a Must Finish By the pamphlet measures CPL "until the next program milestone that is
    being measured" and TF on that milestone (§3.1.2.3). TAIL, unlinked, ends 10 Apr, after the end
    milestone Z (27 Mar, CPL 20 wd, baseline 31 Mar = +2 wd): CPL stops at Z, (20 + 2) / 20."""
    tail = dict(todo("TAIL", **hours(8)), early_end_date="2026-04-10 17:00")
    r = _cpli([A160, _end(), tail], [("A", "Z", "FS", 0)], {"Z": "2026-03-31 17:00"})
    assert r.value == pytest.approx(1.1)
    assert "CPL 20 wd to Z" in r.note


def test_dcma_11_timestamp_grain_reads_the_finish_as_stored():
    """With date_grain="timestamp" (P6's reading, not the DCMA default) the "after" criterion compares
    the stored finish: 17:00 against a 12:00 baseline the same day is after; with "day" it is not after
    by date, and only the working-time variance makes it missed."""
    from xerscope.analysis import AnalysisContext
    from xerscope.analysis.quality.dcma.fourteen_point import dcma_11_missed_tasks

    st = "2026-02-02 08:00"
    s = snap(
        [done("SAMEDAY", act_end_date="2026-02-27 17:00", target_start_date=st, target_end_date="2026-02-27 12:00")]
    )
    context = AnalysisContext(s, baseline=Baseline.planned(s))
    by_timestamp = dcma_11_missed_tasks(context, date_grain="timestamp")
    by_day = dcma_11_missed_tasks(context, date_grain="day")
    assert list(by_timestamp.flagged["reason"]) == ["both"]
    assert list(by_day.flagged["reason"]) == ["finish variance 4 h"]


def test_dcma_14_counts_a_finish_on_the_status_date_as_completed():
    """PAM 200.1 §3.1.2.4 step 5 reads dates: an actual finish on the status date, later in the day,
    is "up to the current reporting period" and counts as completed; one the day after does not."""
    st = "2026-02-02 08:00"
    bl = dict(target_start_date=st, target_end_date="2026-02-27 17:00")
    s = snap(
        [done("SAMEDAY", act_end_date="2026-03-02 12:00", **bl), done("NEXTDAY", act_end_date="2026-03-03 09:00", **bl)]
    )
    r = run(DCMA, "DCMA-14", s, Baseline.planned(s))
    assert (r.numerator, r.denominator) == (1, 2)
    assert "1 completed after the status date" in r.note


# --- rules for a company standard: one project start, one project finish; float between two bounds


@pytest.mark.oracle("standard")
def test_single_project_start_and_finish_pass_one_task_only():
    """A standard that allows exactly one task without a predecessor and one without a successor
    (requirement "the first activity is the only activity permitted to not have a predecessor").
    Hand count: S1 and S2 both start on the earliest date with no predecessor, so neither is the
    single first task and both are flagged; F1 finishes last alone and passes. ``project_start``
    (the lenient exemption) passes both S1 and S2."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [
            todo("S1", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00"),
            todo("S2", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00"),
            todo("S3", early_start_date="2026-03-16 08:00", early_end_date="2026-03-20 17:00"),
            todo("F1", early_start_date="2026-03-23 08:00", early_end_date="2026-03-27 17:00"),
        ],
        [("S1", "F1", "FS", 0), ("S2", "F1", "FS", 0), ("S3", "F1", "FS", 0)],
    )
    strict = RULES["missing_logic"].function(
        AnalysisContext(s), exclude=[], pred_exempt=["single_project_start"], succ_exempt=["single_project_finish"]
    )
    assert dict(zip(strict.flagged["task_code"], strict.flagged["reason"], strict=True)) == {
        "S1": "no predecessor",
        "S2": "no predecessor",
        "S3": "no predecessor",
    }
    assert (strict.numerator, strict.denominator) == (3, 4)
    lenient = RULES["missing_logic"].function(
        AnalysisContext(s), exclude=[], pred_exempt=["project_start"], succ_exempt=["project_finish"]
    )
    assert codes(lenient) == ["S3"]


@pytest.mark.oracle("standard")
def test_single_project_start_passes_the_only_earliest_task():
    """One task alone on the earliest start: it is the single first task and passes; the later
    open start is flagged. Symmetric for the finish: F1 and F2 both end last, both flagged."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [
            todo("S1", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00"),
            todo("S3", early_start_date="2026-03-16 08:00", early_end_date="2026-03-20 17:00"),
            todo("F1", early_start_date="2026-03-23 08:00", early_end_date="2026-03-27 17:00"),
            todo("F2", early_start_date="2026-03-23 08:00", early_end_date="2026-03-27 17:00"),
        ],
        [("S1", "F1", "FS", 0), ("S3", "F2", "FS", 0)],
    )
    r = RULES["missing_logic"].function(
        AnalysisContext(s), exclude=[], pred_exempt=["single_project_start"], succ_exempt=["single_project_finish"]
    )
    assert dict(zip(r.flagged["task_code"], r.flagged["reason"], strict=True)) == {
        "S3": "no predecessor",
        "F1": "no successor",
        "F2": "no successor",
    }


@pytest.mark.oracle("standard")
def test_float_between_two_bounds_includes_both_bounds():
    """Requirement "between 5 % and 15 % of the remaining activities have 0d-20d total float":
    ``op = "between"`` flags a float within [value, value_max], bounds included (ISO 29119-4
    boundary values: -1, 0, 20, 21 working days of an 8 h day, so -8, 0, 160, 168 hours).
    Hand count: 0 and 20 d in, -1 and 21 d out -> 2 / 4."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [
            todo("N", total_float_hr_cnt="-8"),
            todo("Z", total_float_hr_cnt="0"),
            todo("T", total_float_hr_cnt="160"),
            todo("O", total_float_hr_cnt="168"),
        ]
    )
    r = RULES["float"].function(AnalysisContext(s), op="between", value=0, value_max=20, unit="days", exclude=[])
    assert (codes(r), r.numerator, r.denominator) == (["T", "Z"], 2, 4)
    in_hours = RULES["float"].function(
        AnalysisContext(s), op="between", value=0, value_max=160, unit="hours", exclude=[]
    )
    assert codes(in_hours) == ["T", "Z"]


@pytest.mark.oracle("standard")
def test_float_between_with_bounds_reversed_is_refused_on_load():
    """``value_max`` below ``value`` would flag nothing and pass silently: refused when the standard
    is read, with the metric named."""
    from xerscope.analysis.quality.standards import loads_standard

    text = """
[standard]
id = "T"
name = "t"
[[metric]]
id = "T-1"
name = "float band"
rule = "float"
target = ">= 5%"
params = { op = "between", value = 20, value_max = 0, unit = "days" }
"""
    with pytest.raises(ValueError, match=r"T-1.*value_max"):
        loads_standard(text, "t.toml")
    accepted = loads_standard(text.replace("value_max = 0", "value_max = 20"), "t.toml")
    assert accepted.metrics[0].params["value_max"] == 20


# --- rules for a company standard: relationships of a type with no lag, and which links are listed


@pytest.mark.oracle("standard")
def test_relationship_type_with_zero_lag_counts_the_type_and_the_lag_together():
    """Requirement "90 % of relationships are Finish-Start with 0d lag": a link counts when it is
    of the type and its lag is zero (blank = 0; a lead is not zero). Hand count on 6 links: A->B FS 0,
    B->C FS 0, C->D FS blank, D->E FS 8 h, B->E FS -4 h, A->E SS 0. Type alone: 5 / 6; type and zero
    lag: 3 / 6."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [todo("A"), todo("B"), todo("C"), todo("D"), todo("E")],
        [
            ("A", "B", "FS", 0),
            ("B", "C", "FS", 0),
            ("C", "D", "FS", ""),
            ("D", "E", "FS", 8),
            ("B", "E", "FS", -4),
            ("A", "E", "SS", 0),
        ],
    )
    plain = RULES["relationship_type"].function(AnalysisContext(s), type="FS", links="all")
    assert counts(plain) == (5, 6) and plain.value == pytest.approx(500 / 6)
    strict = RULES["relationship_type"].function(AnalysisContext(s), type="FS", links="all", zero_lag=True)
    assert counts(strict) == (3, 6) and strict.value == pytest.approx(50.0)
    assert links(strict) == [("A", "E"), ("B", "E"), ("D", "E")]  # the others, as before


@pytest.mark.oracle("standard")
def test_relationship_type_can_list_the_links_of_the_type():
    """For a forbidden type ("no Start-Finish"), the list to read is the links of that type, not
    the others: ``listed = "of_type"`` lists them; the counts do not change."""
    from xerscope.analysis.quality.rules import RULES

    s = snap([todo("A"), todo("B"), todo("C")], [("A", "B", "SF", 0), ("B", "C", "FS", 0)])
    of_type = RULES["relationship_type"].function(AnalysisContext(s), type="SF", links="all", listed="of_type")
    assert links(of_type) == [("A", "B")] and counts(of_type) == (1, 2)
    others = RULES["relationship_type"].function(AnalysisContext(s), type="SF", links="all")
    assert links(others) == [("B", "C")] and counts(others) == (1, 2)


@pytest.mark.oracle("standard")
def test_relationship_type_refuses_an_unknown_listed_value_on_load():
    from xerscope.analysis.quality.standards import loads_standard

    text = """
[standard]
id = "T"
name = "t"
[[metric]]
id = "T-1"
name = "FS share"
rule = "relationship_type"
target = ">= 90%"
params = { type = "FS", links = "all", zero_lag = true, listed = "both" }
"""
    with pytest.raises(ValueError, match=r"T-1.*listed.*'both'"):
        loads_standard(text, "t.toml")


# --- rules for a company standard: resource loaded = budgeted labour units


@pytest.mark.oracle("standard")
def test_no_resource_can_require_budgeted_labour_units():
    """Requirement "over 90 % of activities have resource labour units (excluding milestones)":
    ``kind = "labour_units"`` reads the budgeted labour units (TASK target_work_qty, else the sum
    of the labour and role assignments' target_qty, as P6 shows them), not the presence of an
    assignment. Hand count on 4 tasks: L labour 80 h, M material only (5 units), Z labour
    assignment of 0 h, N nothing; milestone MS excluded. Any assignment: N without -> 1 / 4.
    Labour units: M, N, Z without -> 3 / 4. An expense does not count as labour."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [todo("L"), todo("M"), todo("Z"), todo("N"), todo("MS", task_type="TT_FinMile", target_drtn_hr_cnt="0")],
        assign=[
            {"task_code": "L", "rsrc_id": "R1", "rsrc_type": "RT_Labor", "target_qty": "80"},
            {"task_code": "M", "rsrc_id": "R2", "rsrc_type": "RT_Mat", "target_qty": "5"},
            {"task_code": "Z", "rsrc_id": "R1", "rsrc_type": "RT_Labor", "target_qty": "0"},
        ],
        costs=["N"],
    )
    any_kind = RULES["no_resource"].function(AnalysisContext(s), exclude=["milestones"], expenses_count=False)
    assert (codes(any_kind), counts(any_kind)) == (["N"], (1, 4))
    labour = RULES["no_resource"].function(
        AnalysisContext(s), exclude=["milestones"], expenses_count=False, kind="labour_units"
    )
    assert (codes(labour), counts(labour)) == (["M", "N", "Z"], (3, 4))
    with_expenses = RULES["no_resource"].function(AnalysisContext(s), exclude=["milestones"], kind="labour_units")
    assert codes(with_expenses) == ["M", "Z"]  # N has an expense and expenses_count defaults to true


# --- rules for a company standard: activities starting or finishing on the data date


@pytest.mark.oracle("standard")
def test_on_data_date_flags_a_start_or_finish_on_the_status_date_day():
    """Requirement "less than 10 % of activities start or finish on the data date": the activity's
    start (actual, else forecast) or finish (actual, else forecast) falls on the data date, read by
    calendar day by default. Data date 2026-03-02 08:00. Hand count on 5 tasks: S forecast start
    02/03 08:00; F forecast finish 02/03 17:00; A actual finish 02/03 12:00 (complete); O starts
    03/03; B started 23/02, finishes 13/03. By day: S, F, A -> 3 / 5; completed excluded: S, F -> 2 / 4.
    By timestamp (08:00 exactly): S alone."""
    from xerscope.analysis.quality.rules import RULES

    s = snap(
        [
            todo("S", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00"),
            todo("F", early_start_date="2026-02-23 08:00", early_end_date="2026-03-02 17:00"),
            done("A", act_start_date="2026-02-23 08:00", act_end_date="2026-03-02 12:00"),
            todo("O", early_start_date="2026-03-03 08:00", early_end_date="2026-03-06 17:00"),
            active("B", early_start_date="2026-02-23 08:00", early_end_date="2026-03-13 17:00"),
        ]
    )
    by_day = RULES["on_data_date"].function(AnalysisContext(s), exclude=[])
    assert (codes(by_day), counts(by_day)) == (["A", "F", "S"], (3, 5))
    assert dict(zip(by_day.flagged["task_code"], by_day.flagged["reason"], strict=True)) == {
        "S": "starts on the data date",
        "F": "finishes on the data date",
        "A": "finishes on the data date",
    }
    open_only = RULES["on_data_date"].function(AnalysisContext(s), exclude=["complete"])
    assert (codes(open_only), counts(open_only)) == (["F", "S"], (2, 4))
    exact = RULES["on_data_date"].function(AnalysisContext(s), exclude=[], date_grain="timestamp")
    assert codes(exact) == ["S"]


@pytest.mark.oracle("standard")
def test_on_data_date_without_a_status_date_is_not_applicable():
    from xerscope.analysis.quality.rules import RULES

    s = snap([todo("A")], data_date="")
    r = RULES["on_data_date"].function(AnalysisContext(s))
    assert r.value is None and r.numerator is None and "no status date" in r.note


# --- rules for a company standard: a lag limit relative to the project's working hours


@pytest.mark.oracle("standard")
def test_lag_limit_as_a_share_of_the_project_working_hours():
    """Requirement "less than 5 % of relationships have a lag that exceeds 10 % of the project's
    total duration": the limit is a share of the project's working hours, from its planned start
    to its forecast finish on its default calendar (maintainer's decision, 2026-11-19), and the lag
    is compared in hours as stored, whatever the lag calendar.
    Hand count: project 2026-03-02 08:00 to 2026-03-13 17:00 on the 8 h Monday-Friday calendar =
    10 days x 8 h = 80 h; 10 % = 8 h. Links: A->B lag 9 h flagged, A->C lag 8 h not (op >),
    A->D lead -5 h not. 1 / 3. Lag 8.5 h on A->C instead: 2 / 3 (boundary just above).
    The data date is a week after the planned start: the hours run from the planned start, not
    from the data date (which would give 40 h)."""
    from xerscope.analysis.quality.rules import RULES

    tasks = [todo("A"), todo("B"), todo("C"), todo("D")]
    a_week_in = {"data_date": "2026-03-09 08:00", "project": {"plan_start_date": "2026-03-02 08:00"}}
    s = snap(tasks, [("A", "B", "FS", 9), ("A", "C", "FS", 8), ("A", "D", "FS", -5)], **a_week_in)
    assert s.planned_start != s.data_date and s.project_work_hours() == 80
    r = RULES["lag"].function(AnalysisContext(s), op=">", value=10, unit="project_pct", links="all")
    assert (links(r), counts(r)) == ([("A", "B")], (1, 3))
    edge = snap(tasks, [("A", "B", "FS", 9), ("A", "C", "FS", 8.5), ("A", "D", "FS", -5)], **a_week_in)
    assert links(RULES["lag"].function(AnalysisContext(edge), op=">", value=10, unit="project_pct", links="all")) == [
        ("A", "B"),
        ("A", "C"),
    ]


@pytest.mark.oracle("standard")
def test_lag_share_of_the_project_without_dates_is_not_applicable():
    """No planned start (no PROJECT dates at all): the project has no working hours, the metric is
    n/a with a note, never a comparison against NaN."""
    from xerscope.analysis.quality.rules import RULES

    s = snap([todo("A"), todo("B")], [("A", "B", "FS", 9)], data_date="")
    assert s.project_work_hours() != s.project_work_hours()  # NaN
    r = RULES["lag"].function(AnalysisContext(s), op=">", value=10, unit="project_pct", links="all")
    assert r.value is None and r.numerator is None and "planned start" in r.note


def test_cpli_names_the_baseline_its_margin_was_taken_from():
    """Without a Must Finish By the margin is read in the baseline: the result says which one, like every
    check the baseline changes (``checks.uses_baseline``), so the pages and the downloads can name it."""
    r = _cpli([A160, _end()], [("A", "Z", "FS", 0)], {"Z": "2026-03-31 17:00"})
    assert r.baseline.startswith("BL ")
    assert run(DCMA, "DCMA-13", snap([A160, _end()], [("A", "Z", "FS", 0)])).baseline == "none"


@pytest.mark.oracle("characterization")
def test_custom_duration_rule_on_baseline_durations_names_the_baseline_it_reads():
    """The generic ``duration`` rule with field="baseline" reads the baseline's durations without being
    ``needs_baseline`` nor one of ``BASELINE_READERS``: ``checks.uses_baseline`` must still say so, or the
    result carries no baseline in its note and no "against" name. field="original" does not read it."""
    import dataclasses

    from xerscope.analysis.quality.checks import uses_baseline

    on_baseline = dataclasses.replace(DCMA["DCMA-08"], rule="duration", params={"field": "baseline"})
    on_original = dataclasses.replace(on_baseline, params={"field": "original"})
    assert uses_baseline(on_baseline) is True
    assert uses_baseline(on_original) is False

    current = snap([todo("A")])
    without = run_metric(on_baseline, AnalysisContext(current))
    assert (without.baseline, without.against) == ("none", "none")

    with_baseline = run_metric(
        on_baseline, AnalysisContext(current, baseline=Baseline.from_snapshot(snap([todo("A")])))
    )
    assert with_baseline.baseline.startswith("BL ")
    assert with_baseline.against != ""
    assert "baseline: BL " in with_baseline.note_with_baseline


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("blank", [0, 1, 2])
def test_the_float_rule_says_how_many_tasks_have_no_total_float(blank):
    """docs/standards.md: "A missing total float (DCMA-06, 07, 13, DECM 06A211a) is never read as 0: the task
    stays in the population with a note". Three open tasks, ``blank`` of them without a float, the others at
    0 h: none is over 44 days, and the three stay counted."""
    from xerscope.analysis.quality.rules import RULES

    floats = [""] * blank + ["0"] * (3 - blank)
    tasks = [todo(f"T{i}", total_float_hr_cnt=value) for i, value in enumerate(floats)]
    out = RULES["float"].function(AnalysisContext(snap(tasks)))
    assert counts(out) == (0, 3)
    assert out.note == ("" if not blank else f"{blank} task(s) without total float: not judged, still counted")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("started", "expected"), [(0, (1, 0)), (1, (1, 1))])
def test_06a506a_says_when_a_flagged_task_has_no_actual_start(started, expected):
    """DECM v8.0, sheet 06A506a: X = "actual start or actual finish after status date", Y = "with an actual
    start". F has an actual finish after the status date and no actual start: in X, not in Y, and said so.
    With no other started task the result is n/a and the note stands where "nothing to check" would."""
    finished = todo("F", status_code="TK_Complete", act_end_date="2026-03-05 17:00")
    tasks = [finished] + [active(f"S{i}", act_start_date="2026-02-20 08:00") for i in range(started)]
    result = run(STANDARDS["DECM"], "06A506a", snap(tasks, data_date="2026-03-02 08:00"))
    assert (result.numerator, result.denominator) == expected
    assert result.note == "1 flagged task(s) without an actual start: in the count, not in the base"


@pytest.mark.oracle("standard")
def test_06a506a_has_no_note_when_every_flagged_task_has_started():
    tasks = [active("S", act_start_date="2026-03-05 08:00")]
    assert run(STANDARDS["DECM"], "06A506a", snap(tasks, data_date="2026-03-02 08:00")).note == ""


@pytest.mark.oracle("property")
def test_a_file_of_wbs_summaries_alone_has_no_relationship_to_judge():
    """No activity is left once the WBS summaries are out: INT-08 reads 0 of 0 relationships, without an error."""
    s = snap([todo("A", task_type="TT_WBS"), todo("B", task_type="TT_WBS")], [("A", "B", "FS", 0)])
    r = run(INTEGRITY, "INT-08", s)
    assert counts(r) == (0, 0) and r.status == "info", r.note


@pytest.mark.oracle("standard")
def test_a_file_of_wbs_summaries_alone_has_no_open_end():
    """DECM 06A204b, X / Y = "incomplete tasks with dangling logic" / "incomplete tasks": summaries are no tasks, so
    X = Y = 0, without an error."""
    s = snap([todo("A", task_type="TT_WBS"), todo("B", task_type="TT_WBS")], [("A", "B", "FS", 0)])
    assert counts(run(DECM, "06A204b", s)) == (0, 0)


@pytest.mark.oracle("property")
def test_the_reasons_of_int_07_and_int_08_write_dates_to_the_minute():
    """B must start Mon 2026-03-02 08:00 (mandatory) and follows A (8 h, FS), which finishes Mon 17:00: the link
    is broken. C (Start on or before Mon 08:00, after A) starts Tue 08:00."""
    s = snap(
        [
            todo("A", **hours(8)),
            todo("B", cstr_type="CS_MANDSTART", cstr_date="2026-03-02 08:00", **hours(8)),
            todo("C", cstr_type="CS_MSOB", cstr_date="2026-03-02 08:00", **hours(8)),
        ],
        [("A", "B", "FS", 0), ("A", "C", "FS", 0)],
    )
    constraints = run(INTEGRITY, "INT-07", s).flagged
    assert list(constraints["unsatisfied"]) == ["Start on or before 2026-03-02 08:00: early start 2026-03-03 08:00"]
    relationships = run(INTEGRITY, "INT-08", s).flagged
    assert list(relationships["reason"]) == [
        "successor start 2026-03-02 08:00 before predecessor finish 2026-03-02 17:00"
    ]
