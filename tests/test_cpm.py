"""The CPM engine against P6: real exports to the minute, then each rule by hand.

Sources of the expected values, strongest first:
- P6 itself: the dates P6 stored in Hotel and Terminal (both unstarted, task dependent);
- xerlock's sample: synthetic, its dates come from xerlock's own engine (another tool,
  the only one here using Progress Override);
- the hand cases: worked out from Oracle's documentation. Every one that MPXJ's
  scheduler models is run through it in tests/test_crosscheck_mpxj.py; the others
  (Actual Dates, Progress Override, SS lag from actual start, open ends critical) have
  no independent check and say so.

Hand cases use xerkit's calendars: C8 = Mon-Fri 08-12 / 13-17 with Good Friday
(2026-04-03) off, C7D = 7 days 08-16. Data date Monday 2026-03-02 08:00.
"""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from conftest import REFERENCE_HINT, missing
from xerkit import FM, SECONDARY_CONSTRAINTS, SM, active, done, hours, snap, todo

from xerscope.analysis.schedule.cpm import (
    FIELDS,
    CycleError,
    _cmp_row,
    compare_assignments,
    compare_with_stored,
    critical_path_test,
    schedule,
)
from xerscope.xer import load_snapshot
from xerscope.xer.calendar import TimeAxis, WorkCalendar

T = pd.Timestamp
REF = Path(__file__).parent / "reference" / "data"


def dates(s, code):
    r = schedule(s).frame.loc[code]
    return r["remaining_start"], r["ef"], r["ls"], r["lf"], r["tf_hr"], r["ff_hr"]


# --- real P6 exports: every stored early/late date and float, exactly --------------------------

REFERENCE = {  # file -> minimum number of stored values compared
    "p6viewer/Hotel Project.xer": 25_000,  # P6 6.0
    "p6viewer/TERMINAL BUILDING-AIRPORT.xer": 390,  # P6 5.0
    "pv/20-kW-residential-pv-p6.xer": 150,  # P6 25.12
    "xereditor/sample.xer": 250,  # P6 20.12 (plus 10 LOE, below)
    "xerlock/sample-schedule.xer": 120,  # not P6: synthetic, xerlock's engine (Progress Override)
}

# Stored values another engine wrote and P6 23.12 contradicts (tests/test_p6_heldout.py):
# xerscope follows P6, so these, and only these, may differ. xerlock binds the late dates of
# EW-030 (under way) to its started FS successor; P6 does not (register R9b, H5-06 A1030).
NOT_P6 = {
    "xerlock/sample-schedule.xer": {
        ("EW-030", "late_start_date"),
        ("EW-030", "late_end_date"),
        ("EW-030", "total_float_hr_cnt"),
    }
}


@pytest.mark.parametrize("name", REFERENCE)
def test_recalculation_reproduces_the_stored_dates_to_the_minute(name):
    if not (REF / name).exists():
        missing("reference", REFERENCE_HINT)
    s = load_snapshot(REF / name)
    cmp = compare_with_stored(s)
    cmp = cmp[cmp["stored"].notna()]
    bad = cmp[~cmp["agree"]]
    assert len(cmp) >= REFERENCE[name]
    assert set(zip(bad["task_code"], bad["field"], strict=True)) == NOT_P6.get(name, set()), bad.head(20).to_string()


@pytest.mark.parametrize("name", REFERENCE)
def test_longest_path_matches_p6s_flag(name):
    """Every open activity's computed longest-path membership = P6's driving_path_flag,
    level-of-effort activities included (P6 20.12 flags the ten LOEs of the xereditor
    sample, each spanning two activities of the path)."""
    if not (REF / name).exists():
        missing("reference", REFERENCE_HINT)
    s = load_snapshot(REF / name)
    t = s.activities.set_index("task_code")
    open_ = t[~t["is_complete"]]
    mine = schedule(s).frame.loc[open_.index, "longest_path"]
    assert open_["on_longest_path"].sum() > 0
    assert (mine == open_["on_longest_path"]).all()


def test_level_of_effort_dates_reproduce_p6(require_reference):
    """P6 20.12 stored the dates of 10 LOE activities (SS from a task, FF into the next):
    start, finish, late dates and float all reproduced, the only P6 output with LOE at hand."""
    s = load_snapshot(require_reference("xereditor/sample.xer"))
    t = s.activities.set_index("task_code")
    loe = t[t["is_loe"]]
    assert len(loe) == 10
    f = schedule(s).frame.loc[loe.index]
    for mine, theirs in FIELDS:
        got = f.get(mine)
        assert (got.to_numpy() == loe[theirs].to_numpy()).all(), (mine, got.head(3), loe[theirs].head(3))


ASSIGNMENTS = {"p6viewer/Hotel Project.xer": 2278, "p6viewer/TERMINAL BUILDING-AIRPORT.xer": 62}


@pytest.mark.parametrize("name", ASSIGNMENTS)
def test_assignment_dates_reproduce_p6(name):
    """TASKRSRC remaining early/late start and finish of every assignment, to the minute:
    activity dates + assignment lag, duration = remaining units / units per hour."""
    if not (REF / name).exists():
        missing("reference", REFERENCE_HINT)
    cmp = compare_assignments(load_snapshot(REF / name))
    assert cmp["taskrsrc_id"].nunique() == ASSIGNMENTS[name]
    bad = cmp[~cmp["agree"]]
    assert bad.empty, bad.head(20).to_string()


# --- relationships and lags -------------------------------------------------------------------


@pytest.mark.oracle("hand")
def test_fs_chain_starts_next_morning():
    s = snap([todo("A", **hours(16)), todo("B", **hours(8))], [("A", "B", "FS", 0)])
    assert dates(s, "A")[:2] == (T("2026-03-02 08:00"), T("2026-03-03 17:00"))
    assert dates(s, "B") == (
        T("2026-03-04 08:00"),
        T("2026-03-04 17:00"),
        T("2026-03-04 08:00"),
        T("2026-03-04 17:00"),
        0,
        0,
    )
    assert dates(s, "A")[2:4] == (T("2026-03-02 08:00"), T("2026-03-03 17:00"))  # LF = previous evening


@pytest.mark.oracle("hand")
@pytest.mark.parametrize(
    "option,start",
    [
        ("rcal_Predecessor", "2026-03-11 08:00"),  # Fri 17:00 + 16 h on C8 = Tue 17:00 -> Wed
        ("rcal_ProjDefault", "2026-03-11 08:00"),  # project calendar is C8 too
        ("rcal_Successor", "2026-03-09 08:00"),  # + 16 h on C7D = Sat + Sun -> Monday
        ("rcal_24Hour", "2026-03-07 09:00"),  # + 16 elapsed hours = Saturday 09:00, a C7D working hour
    ],
)
def test_lag_counted_on_the_calendar_the_project_names(option, start):
    s = snap(
        [
            todo("A", cstr_type="CS_MSOA", cstr_date="2026-03-06 08:00", **hours(8)),
            todo("B", clndr_id="C7D", **hours(8)),
        ],
        [("A", "B", "FS", 16)],
        sched={"sched_calendar_on_relationship_lag": option},
    )
    assert dates(s, "A")[1] == T("2026-03-06 17:00")
    assert dates(s, "B")[0] == T(start)


@pytest.mark.oracle("hand")
def test_ss_ff_sf():
    s = snap(
        [todo("A", **hours(40)), todo("B", **hours(16)), todo("C", **hours(8)), todo("D", **hours(8))],
        [("A", "B", "SS", 8), ("A", "C", "FF", 0), ("A", "D", "SF", 16)],
    )
    assert dates(s, "B")[:2] == (T("2026-03-03 08:00"), T("2026-03-04 17:00"))  # Mon 17:00 -> Tue
    assert dates(s, "C")[:2] == (T("2026-03-06 08:00"), T("2026-03-06 17:00"))  # finishes with A
    assert dates(s, "D")[:2] == (T("2026-03-03 08:00"), T("2026-03-03 17:00"))  # finish >= A start + 16 h


@pytest.mark.oracle("hand")
def test_holiday_is_skipped():
    s = snap([todo("A", cstr_type="CS_MSOA", cstr_date="2026-04-02 08:00", **hours(16))])
    assert dates(s, "A")[:2] == (T("2026-04-02 08:00"), T("2026-04-06 17:00"))  # Thu, (Good Fri), Mon


@pytest.mark.oracle("hand")
def test_milestone_conventions():
    s = snap([todo("A", **hours(8)), todo("FM", **FM), todo("SM", **SM)], [("A", "FM", "FS", 0), ("A", "SM", "FS", 0)])
    assert dates(s, "FM")[:2] == (T("2026-03-02 17:00"),) * 2  # finish milestone: the same evening
    assert dates(s, "SM")[:2] == (T("2026-03-03 08:00"),) * 2  # start milestone: the next morning


def test_zero_duration_task_late_dates_end_the_previous_period():
    # A task-dependent activity with no remaining duration: early dates like a start
    # milestone (next morning), late dates like a finish milestone (the evening before the
    # successor's late start). P6 Professional 24 export, FS successor.
    s = snap(
        [todo("Z", **hours(0)), todo("S", cstr_type="CS_MSOA", cstr_date="2026-03-10 08:00", **hours(8))],
        [("Z", "S", "FS", 0)],
    )
    z = dates(s, "Z")
    assert z[:2] == (T("2026-03-02 08:00"),) * 2
    assert z[2:4] == (T("2026-03-09 17:00"),) * 2


def test_zero_duration_task_assignment_late_dates_follow_the_task():
    # P6 26.8 export: the assignment of a task with no remaining work keeps the task's late
    # dates at the previous period end (17:00), not the next morning.
    s = snap(
        [todo("Z", **hours(0)), todo("S", cstr_type="CS_MSOA", cstr_date="2026-03-10 08:00", **hours(8))],
        [("Z", "S", "FS", 0)],
        resources=RSRCS,
        assign=[_asg("Z", "R8", 0)],
    )
    a = schedule(s).assignments.iloc[0]
    assert (a["rem_late_start"], a["rem_late_end"]) == (T("2026-03-09 17:00"),) * 2


# --- constraints ----------------------------------------------------------------------------


@pytest.mark.oracle("hand")
def test_start_no_earlier_than():
    s = snap([todo("A", cstr_type="CS_MSOA", cstr_date="2026-03-04 08:00", **hours(8))])
    assert dates(s, "A")[:2] == (T("2026-03-04 08:00"), T("2026-03-04 17:00"))


@pytest.mark.oracle("hand")
def test_start_no_later_than_gives_negative_float_to_the_path():
    s = snap(
        [todo("P", **hours(16)), todo("A", cstr_type="CS_MSOB", cstr_date="2026-03-02 08:00", **hours(8))],
        [("P", "A", "FS", 0)],
    )
    a = dates(s, "A")
    assert a[2:5] == (T("2026-03-02 08:00"), T("2026-03-02 17:00"), -16)
    assert dates(s, "P")[3:5] == (T("2026-02-27 17:00"), -16)  # the Friday before the data date


@pytest.mark.oracle("hand")
def test_finish_no_later_than():
    s = snap(
        [todo("A", **hours(16)), todo("Z", cstr_type="CS_MEOB", cstr_date="2026-03-02 17:00", **FM)],
        [("A", "Z", "FS", 0)],
    )
    assert dates(s, "Z")[4] == -8 and dates(s, "A")[4] == -8


@pytest.mark.oracle("hand")
def test_start_on_is_both_bounds():
    s = snap([todo("A", cstr_type="CS_MSO", cstr_date="2026-03-05 08:00", **hours(8)), todo("B", **hours(40))])
    a = dates(s, "A")
    assert a[0] == T("2026-03-05 08:00") and a[2] == T("2026-03-05 08:00") and a[4] == 0


@pytest.mark.oracle("hand")
def test_mandatory_dates_override_logic():
    s = snap(
        [
            todo("P", **hours(16)),
            todo("A", cstr_type="CS_MANDSTART", cstr_date="2026-03-02 08:00", **hours(8)),
            todo("Z", cstr_type="CS_MANDFIN", cstr_date="2026-03-02 17:00", **FM),
        ],
        [("P", "A", "FS", 0), ("P", "Z", "FS", 0)],
    )
    assert dates(s, "A")[:2] == (T("2026-03-02 08:00"), T("2026-03-02 17:00"))  # before P finishes
    assert dates(s, "Z")[1] == T("2026-03-02 17:00")


def test_finish_on_and_finish_on_or_after_delay_the_early_finish():
    for typ in ("CS_MEO", "CS_MEOA"):
        s = snap([todo("A", cstr_type=typ, cstr_date="2026-03-04 17:00", **hours(8)), todo("B", **hours(40))])
        assert dates(s, "A")[:2] == (T("2026-03-04 08:00"), T("2026-03-04 17:00")), typ
    # Finish On also caps the late finish; Finish On or After does not
    assert dates(
        snap([todo("A", cstr_type="CS_MEO", cstr_date="2026-03-04 17:00", **hours(8)), todo("B", **hours(40))]), "A"
    )[3:5] == (T("2026-03-04 17:00"), 0)
    assert dates(
        snap([todo("A", cstr_type="CS_MEOA", cstr_date="2026-03-04 17:00", **hours(8)), todo("B", **hours(40))]), "A"
    )[3:5] == (T("2026-03-06 17:00"), 16)


# --- external dates (relationships to projects not in the database) ---------------------------


def test_external_early_start_bounds_the_start():
    tasks = [todo("A", external_early_start_date="2026-03-04 08:00", **hours(8))]
    s = snap(tasks)
    assert dates(s, "A")[:2] == (T("2026-03-04 08:00"), T("2026-03-04 17:00"))
    assert any("external early start" in w for w in schedule(s).warnings)
    ignored = snap(tasks, sched={"sched_outer_depend_type": "SD_None"})  # "Ignore relationships…"
    assert dates(ignored, "A")[0] == T("2026-03-02 08:00")


def test_external_early_start_binds_work_under_way_under_progress_override():
    # The external date is not a link of this project: Progress Override, which frees work under
    # way from its predecessors, does not release it (corpus H8-08 A1020, H10-12 A1130, H15-09 A1110).
    tasks = [active("A", external_early_start_date="2026-03-04 08:00", **hours(8))]
    override = snap(tasks, sched={"sched_retained_logic": "N", "sched_progress_override": "Y"})
    assert dates(override, "A")[:2] == (T("2026-03-04 08:00"), T("2026-03-04 17:00"))
    ignored = snap(
        tasks,
        sched={"sched_retained_logic": "N", "sched_progress_override": "Y", "sched_outer_depend_type": "SD_None"},
    )
    assert dates(ignored, "A")[0] == T("2026-03-02 08:00")


@pytest.mark.oracle("hand")
def test_external_late_finish_bounds_the_late_dates():
    s = snap([todo("A", external_late_end_date="2026-03-02 17:00", **hours(8)), todo("B", **hours(40))])
    assert dates(s, "A")[3:5] == (T("2026-03-02 17:00"), 0)  # not the project finish (Fri 17:00)


def test_predecessor_in_another_project_of_the_file_is_not_the_local_namesake():
    # Project 2's A1000 (task_id 1, finished) drives B; this project also has an A1000, 200 h.
    tasks = [done("A1000", proj_id="2"), todo("A1000", **hours(200)), todo("B", **hours(8))]
    s = snap(tasks, [("1", "B", "FS", 0, "2")])
    assert list(s.relationships["pred_code"]) == ["[ext]1"]
    assert dates(s, "B")[:2] == (T("2026-03-02 08:00"), T("2026-03-02 17:00"))  # not after the local A1000


def test_multiple_float_paths_are_reported_not_computed():
    s = snap([todo("A", **hours(8))], sched={"enable_multiple_longest_path_calc": "Y"})
    warning = next(w for w in schedule(s).warnings if "multiple float paths" in w)
    assert "are not calculated; dates and float are" in warning
    assert not any("multiple float paths" in w for w in schedule(snap([todo("A", **hours(8))])).warnings)


def test_constraint_on_an_in_progress_activity_is_reported():
    s = snap([active("A", cstr_type="CS_MEOA", cstr_date="2026-03-20 17:00", remain_drtn_hr_cnt="8")])
    assert dates(s, "A")[1] == T("2026-03-02 17:00")  # actual start kept, remaining from the data date
    assert any("in-progress tasks carry a constraint" in w for w in schedule(s).warnings)


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    "constraints, late_finish",
    [
        # no mandatory date bounds work under way (corpus H3-02 A1050): the project end, Fri 13 17:00
        ({"cstr_type": "CS_MANDFIN", "cstr_date": "2026-03-03 17:00"}, "2026-03-13 17:00"),
        ({"cstr_type": "CS_MEOB", "cstr_date": "2026-03-03 17:00"}, "2026-03-03 17:00"),
        # a Start On or Before beside it drops both (probes h1-situations P7, K10)
        (
            {"cstr_type": "CS_MEOB", "cstr_date": "2026-03-03 17:00",
             "cstr_type2": "CS_MSOB", "cstr_date2": "2026-03-10 08:00"},
            "2026-03-13 17:00",
        ),
    ],
)  # fmt: skip
def test_the_warning_on_constrained_work_under_way_says_what_is_applied(constraints, late_finish):
    s = snap([active("A", remain_drtn_hr_cnt="8", **constraints), todo("L", **hours(80))])
    assert dates(s, "A")[3] == T(late_finish)
    warning = next(w for w in schedule(s).warnings if "carry a constraint" in w)
    assert "only Finish On and Finish On or Before hold" in warning
    assert "mandatory constraints" not in warning


@pytest.mark.oracle("hand")
def test_secondary_constraint_counts():
    s = snap([todo("A", **SECONDARY_CONSTRAINTS)])
    # finishes Tue 17:00 but must finish by Tue 12:00: 13:00-17:00 = 4 working hours late
    assert dates(s, "A")[3:5] == (T("2026-03-03 12:00"), -4)


# --- as late as possible, project finish, open ends -----------------------------------------------


def test_alap_uses_its_free_float():
    links = [("A", "Z", "FS", 0), ("B", "Z", "FS", 0)]
    base = [todo("A", **hours(8)), todo("B", **hours(40)), todo("Z", **FM)]
    s = snap(base, links)
    assert dates(s, "A")[4:] == (32, 32)
    s = snap([dict(base[0], cstr_type="CS_ALAP")] + base[1:], links)
    assert dates(s, "A") == (
        T("2026-03-06 08:00"),
        T("2026-03-06 17:00"),
        T("2026-03-06 08:00"),
        T("2026-03-06 17:00"),
        0,
        0,
    )


@pytest.mark.oracle("hand")
def test_must_finish_by_sets_the_late_dates():
    s = snap([todo("A", **hours(16))], project={"plan_end_date": "2026-03-06 00:00"})
    a = dates(s, "A")
    assert a[3] == T("2026-03-05 17:00") and a[4] == 16  # Thu evening: 2 days of float
    assert a[5] == 0  # free float runs to the project's own finish


@pytest.mark.parametrize("flag,tf", [("N", 32), ("Y", 0)])
def test_open_ends_critical_option(flag, tf):
    s = snap([todo("A", **hours(8)), todo("B", **hours(40))], sched={"sched_open_critical_flag": flag})
    assert dates(s, "A")[4] == tf


# --- progress ---------------------------------------------------------------------------------

OOS = [todo("A", **hours(16)), active("B", remain_drtn_hr_cnt="8")]  # B started before A


@pytest.mark.parametrize(
    "retained,override,start",
    [
        ("Y", "N", "2026-03-04 08:00"),  # retained logic: remaining work waits for A
        ("N", "Y", "2026-03-02 08:00"),  # progress override: runs from the data date
    ],
)
def test_out_of_sequence_progress(retained, override, start):
    s = snap(OOS, [("A", "B", "FS", 0)], sched={"sched_retained_logic": retained, "sched_progress_override": override})
    assert dates(s, "B")[0] == T(start)


def _ss(flag, lag, links=()):
    # A started Mon 23 Feb 08:00: one working week (40 h) before the data date
    tasks = [todo("P", **hours(16)), active("A", remain_drtn_hr_cnt="40"), todo("B", **hours(8))]
    return dates(snap(tasks, [("A", "B", "SS", lag), *links], sched={"sched_lag_early_start_flag": flag}), "B")[0]


def test_ss_lag_early_start_subtracts_the_expired_lag():
    """Oracle, Schedule Options > "Calculate start-to-start lag from" > Early Start: "The
    expired lag is calculated as the number of workperiods between the actual start and the
    data date. The successor's start date is the predecessor's internal early start plus
    any remaining lag." 80 h lag - 40 h expired = 40 h after the data date."""
    assert _ss("Y", 8) == T("2026-03-02 08:00")  # lag fully expired
    assert _ss("Y", 80) == T("2026-03-09 08:00")  # Mon 2 + 40 h


def test_ss_lag_options_differ_when_the_predecessor_is_held_back():
    """A started out of sequence and waits for P (retained logic): its internal early start
    is Wed 4 08:00. Early Start: + 40 h remaining lag; Actual Start: actual start + 80 h."""
    held = [("P", "A", "FS", 0)]
    assert _ss("Y", 80, held) == T("2026-03-11 08:00")  # Wed 4 08:00 + 40 h = Tue 10 17:00
    assert _ss("N", 80, held) == T("2026-03-09 08:00")  # Mon 23 Feb 08:00 + 80 h = Fri 6 17:00


def test_expected_finish_sets_remaining_work():
    t = [active("A", remain_drtn_hr_cnt="40", expect_end_date="2026-03-04 17:00")]
    assert dates(snap(t, sched={"sched_use_expect_end_flag": "Y"}), "A")[1] == T("2026-03-04 17:00")
    assert dates(snap(t, sched={"sched_use_expect_end_flag": "N"}), "A")[1] == T("2026-03-06 17:00")


def test_expected_finish_reports_the_remaining_it_set():
    """``rem_override_hr``: the remaining hours the expected finish stands in for (data date
    Mon 2 08:00 to Wed 4 17:00 = 24 h on C8); 0 when it falls before the early start; NaN when
    the option is off or there is no expected finish (the file's remaining duration applies)."""
    t = [active("A", remain_drtn_hr_cnt="40", expect_end_date="2026-03-04 17:00"), todo("B", **hours(8))]
    frame = schedule(snap(t)).frame
    assert frame.at["A", "rem_override_hr"] == 24.0
    assert pd.isna(frame.at["B", "rem_override_hr"])
    frame = schedule(snap(t, sched={"sched_use_expect_end_flag": "N"})).frame
    assert pd.isna(frame.at["A", "rem_override_hr"])
    early = [active("A", remain_drtn_hr_cnt="40", expect_end_date="2026-02-27 17:00")]
    row = schedule(snap(early)).frame.loc["A"]
    assert row["rem_override_hr"] == 0.0 and row["ef"] == row["remaining_start"]


@pytest.mark.parametrize("rate", ["0.3333333333333333", "0.33333333", "0.333333"])
def test_an_expected_finish_on_the_natural_finish_applies_to_resource_dependent_work(rate):
    """A: 8 units at 1/3 unit per hour = 24 h of work, Mon 2 08:00 -> Wed 4 17:00 on C8, and its
    expected finish is that same date. As on task-dependent work (docs/cpm.md, 707 of 707), the
    expected finish applies: no free float (C holds B to Fri 6 17:00, 16 h after A), and the
    remaining it stands in for is reported. P6 23.12: free float 0 on H26-03 A1300, H29-02
    A1300, H29-10 A1410, H30-06 A1260, H30-12 A1600. It used to apply only when it changed the
    work, compared to the float minutes of units / rate: a rate stored with 8 decimals (as in
    Terminal Building) gave 1440.000014 min and 0 free float, an exact one 1440 min and 16 h."""
    resources = [{"rsrc_id": "R8", "rsrc_short_name": "FITTER", "rsrc_type": "RT_Labor", "clndr_id": "C8"}]
    assignment = {
        "task_code": "A", "rsrc_id": "R8", "target_qty": "8", "remain_qty": "8", "act_reg_qty": "0",
        "act_ot_qty": "0", "target_qty_per_hr": rate, "remain_qty_per_hr": rate,
        "target_lag_drtn_hr_cnt": "0", "relag_drtn_hr_cnt": "0", "rollup_dates_flag": "Y",
    }  # fmt: skip
    s = snap(
        [
            todo("A", task_type="TT_Rsrc", expect_end_date="2026-03-04 17:00", **hours(24)),
            todo("C", **hours(40)),
            todo("B", **hours(8)),
        ],
        [("A", "B", "FS", 0), ("C", "B", "FS", 0)],
        resources=resources,
        assign=[assignment],
        sched={"sched_use_expect_end_flag": "Y"},
    )
    row = schedule(s).frame.loc["A"]
    assert row["ef"] == T("2026-03-04 17:00")
    assert (row["ff_hr"], row["tf_hr"], row["rem_override_hr"]) == (0.0, 16.0, 24.0)


def test_expected_finish_off_the_calendar_ends_the_previous_working_period():
    """Expected finish on Saturday 7: the finish is Friday 6 17:00 (P6 26.8 export, Christmas break case)."""
    t = [active("A", remain_drtn_hr_cnt="40", expect_end_date="2026-03-07 17:00")]
    assert dates(snap(t), "A")[1] == T("2026-03-06 17:00")


def test_expected_finish_on_a_period_start_ends_the_previous_period():
    """Expected finish Wed 4 08:00: the finish is Tue 3 17:00 (P6 26.8 exports, 12 of 12 cases)."""
    t = [active("A", remain_drtn_hr_cnt="40", expect_end_date="2026-03-04 08:00")]
    assert dates(snap(t), "A")[1] == T("2026-03-03 17:00")


def test_expected_finish_equal_in_working_time_to_an_ff_bound_wins():
    """FF from a milestone at Wed 4 08:00, expected finish Wed 4 08:00: same working instant,
    the expected finish holds, Tue 3 17:00 (P6 26.8 export, XA001418)."""
    t = [
        todo("M", task_type="TT_Mile", cstr_type="CS_MSOA", cstr_date="2026-03-04 08:00", **hours(0)),
        active("A", remain_drtn_hr_cnt="40", expect_end_date="2026-03-04 08:00"),
    ]
    assert dates(snap(t, [("M", "A", "FF", 0)]), "A")[1] == T("2026-03-03 17:00")


# The rule of an expected finish behind FF / SF logic, changelog v2.9.52 of cpp-cpm-engine (P6 23.12.1
# as its author reports it; the rows are not published, so no P6 value here): the remaining duration stays
# without an FS / SS predecessor, or when the start placed back from the bound already passes the early
# start; otherwise the work is sized from the expected finish and the bound then moves it. Data date Mon
# 2 Mar 08:00, C8 (8 h days). Q (40 h) ends Fri 6 17:00 and A follows it FF.
@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    "tasks, links, restart, finish",
    [
        # no FS / SS predecessor, expected finish before the data date: A keeps its 8 h
        (
            [done("F"), todo("A", **hours(8), expect_end_date="2026-02-27 17:00")],
            [("F", "A", "FF", 0)],
            "2026-03-02 08:00",
            "2026-03-02 17:00",
        ),
        # P (8 h) FS: A starts Tue 3, 40 h - 16 h would not pass it, so 24 h (Tue to Thu 5) then moved to Fri 6
        (
            [todo("P", **hours(8)), todo("Q", **hours(40)), todo("A", **hours(40), expect_end_date="2026-03-05 17:00")],
            [("P", "A", "FS", 0), ("Q", "A", "FF", 0)],
            "2026-03-04 08:00",
            "2026-03-06 17:00",
        ),
        # 16 h placed back from Fri 6 17:00 start Thu 5, past the early start Tue 3: 16 h kept
        (
            [todo("P", **hours(8)), todo("Q", **hours(40)), todo("A", **hours(16), expect_end_date="2026-03-03 17:00")],
            [("P", "A", "FS", 0), ("Q", "A", "FF", 0)],
            "2026-03-05 08:00",
            "2026-03-06 17:00",
        ),
    ],
)
def test_expected_finish_behind_an_ff_bound(tasks, links, restart, finish):
    assert dates(snap(tasks, links), "A")[:2] == (T(restart), T(finish))


def _early_expected_finish(header):
    """P (40 h) pushes A's early start to Mon 9 08:00, past A's expected finish (Wed 4)."""
    t = [todo("P", **hours(40)), todo("A", **hours(16), expect_end_date="2026-03-04 17:00")]
    kw = {} if header is None else {"header": header}
    return dates(snap(t, [("P", "A", "FS", 0)], **kw), "A")


@pytest.mark.parametrize(
    "header,finish",
    [
        # P6 23.12 corpus (H1-02 A1170): remaining brought to 0, EF = ES
        ("23.12\t2026-03-02", "2026-03-09 08:00"),
        # P6 26.x project exports: expected finish ignored, EF = ES + remaining (16 h)
        (
            "26.8\t2026-03-02\tProject\tadmin\tPlanner\tdbxDatabaseNoName\tProject Management Cloud\tEUR",
            "2026-03-10 17:00",
        ),
        ("", "2026-03-09 08:00"),  # no version in the header: the corpus rule
    ],
)
def test_expected_finish_before_the_early_start_follows_the_export_version(header, finish):
    assert _early_expected_finish(header)[1] == T(finish)


def test_export_version_and_product_are_kept_on_the_options():
    s = snap(
        [todo("A", **hours(8))],
        header="26.8\t2026-03-02\tProject\tadmin\tPlanner\tdbxDatabaseNoName\tProject Management Cloud\tEUR",
    )
    assert s.options["export"] == {"version": "26.8", "product": "Project Management Cloud"}
    assert snap([todo("A", **hours(8))], header="").options["export"] == {"version": "", "product": ""}


@pytest.mark.parametrize(
    "version,collapses", [("23.12", True), ("25.12", True), ("26.5", False), ("", True), ("x", True)]
)
def test_collapse_threshold(version, collapses):
    from xerscope.analysis.schedule.cpm import collapses_early_expected_finish

    assert collapses_early_expected_finish(version) is collapses


@pytest.mark.parametrize(
    "sched,start",
    [
        # Retained Logic: a finished activity passes on only what open work still imposes, so
        # an actual finish after the data date (invalid progress) drives nothing. Same as
        # MPXJ's PrimaveraScheduler (tests/test_crosscheck_mpxj.py).
        ({}, "2026-03-02 08:00"),
        # Actual Dates: the actual dates themselves drive. No independent engine models
        # this option: xerscope's reading of Oracle's description, unconfirmed.
        ({"sched_retained_logic": "N", "sched_progress_override": "N"}, "2026-03-04 08:00"),
    ],
)
def test_actual_finish_after_the_data_date(sched, start):
    s = snap([done("A", act_end_date="2026-03-03 17:00"), todo("B", **hours(8))], [("A", "B", "FS", 0)], sched=sched)
    assert dates(s, "B")[0] == T(start)


def test_a_link_between_two_level_of_effort_activities_is_named():
    t = [todo("A", **hours(16)), todo("L1", task_type="TT_LOE"), todo("L2", task_type="TT_LOE"), todo("B")]
    links = [("A", "L1", "SS", 0), ("L1", "B", "FF", 0), ("L1", "L2", "FS", 0)]
    warnings = schedule(snap(t, links)).warnings
    assert "1 relationship(s) between two level-of-effort activities, ignored: [('L1', 'L2')]" in warnings


def test_level_of_effort_spans_its_drivers():
    s = snap(
        [todo("A", **hours(16)), todo("B", **hours(24)), todo("L", task_type="TT_LOE", **hours(8))],
        [("A", "B", "FS", 0), ("A", "L", "SS", 0), ("L", "B", "FF", 0)],
    )
    r = schedule(s).frame.loc["L"]
    assert (r["es"], r["ef"]) == (T("2026-03-02 08:00"), T("2026-03-06 17:00"))


# --- errors and the critical path test -----------------------------------------------------------


def test_logic_loop_is_reported():
    s = snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("B", "A", "FS", 0)])
    with pytest.raises(CycleError, match="A"):
        schedule(s)


def test_critical_path_test_shift_in_working_days():
    s = snap(
        [todo("A", **hours(8)), todo("B", **hours(8)), todo("Z", **FM)], [("A", "B", "FS", 0), ("B", "Z", "FS", 0)]
    )
    r = critical_path_test(s, 10)
    assert r.passed and r.shift_h == 80
    assert "2026-03-03 -> 2026-03-17" in r.note  # Tue + 10 working days, weekends skipped


def test_critical_path_test_delay_moves_an_activity_held_by_its_expected_finish():
    """B is under way with 24 h left (data date Mon 2 08:00 to its expected finish Wed 4 17:00); its
    delay replaces that expected finish: B ends 24 h + 600 wd later and C, B's successor, follows.
    Finish Thu 5 17:00 -> 600 wd (4800 h on C8) later; the delay used to be absorbed (+0)."""
    s = snap(
        [done("A"), active("B", remain_drtn_hr_cnt="40", expect_end_date="2026-03-04 17:00"), todo("C", **hours(8))],
        [("A", "B", "FS", 0), ("B", "C", "FS", 0)],
        sched={"sched_use_expect_end_flag": "Y"},
    )
    r = critical_path_test(s, 600)
    assert r.delayed == "B"
    assert r.shift_h == 4800 and r.passed


def test_critical_path_test_delay_moves_a_resource_dependent_activity_held_by_its_expected_finish():
    """Same chain, A resource dependent (one 40 h assignment on C8) with the expected finish Wed 4 17:00:
    24 h in the base run; the delay replaces it, the finish moves by exactly 600 wd."""
    resources = [{"rsrc_id": "R8", "rsrc_short_name": "FITTER", "rsrc_type": "RT_Labor", "clndr_id": "C8"}]
    s = snap(
        [
            todo("A", task_type="TT_Rsrc", expect_end_date="2026-03-04 17:00", **hours(40)),
            todo("B", **hours(8)),
        ],
        [("A", "B", "FS", 0)],
        resources=resources,
        assign=[_asg("A", "R8", 40)],
        sched={"sched_use_expect_end_flag": "Y"},
    )
    assert dates(s, "B")[1] == T("2026-03-05 17:00")  # base: A ends Wed 4, B Thu 5
    r = critical_path_test(s, 600)
    assert r.delayed == "A" and r.shift_h == 4800 and r.passed


WBS_SUMMARY = dict(task_type="TT_WBS")


@pytest.mark.oracle("property")
def test_critical_path_test_reads_the_finish_on_work_followed_only_by_a_wbs_summary():
    """Error guessing, the set of end points left empty: A (8 h) FS B (8 h) FS W, a WBS summary.

    xerscope schedules no WBS summary (docs/cpm.md), so W follows nothing and B ends the network. By hand, on
    Mon-Fri 8 h with the holiday of Fri 3 April 2026: A works Mon 2 March, B ends Tue 3 March. 600 working days
    are 120 weeks of 5 days: Tue 3 March 2026 + 840 calendar days = Tue 20 June 2028, one more working day for
    the holiday = Wed 21 June 2028. One calendar, no constraint: all of the delay arrives, 600 x 8 h = 4800 h,
    "in direct proportion [...] to the amount of intentional slip applied" (DCMA PAM 200.1, 4.12)."""
    s = snap(
        [todo("A", **hours(8)), todo("B", **hours(8)), todo("W", **WBS_SUMMARY)],
        [("A", "B", "FS", 0), ("B", "W", "FS", 0)],
    )
    r = critical_path_test(s, 600)
    assert (r.delayed, r.passed, r.shift_h) == ("A", True, 4800)
    assert "2026-03-03 -> 2028-06-21" in r.note


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "successor, link_type, finish_before",
    [
        pytest.param(None, None, "2026-03-03", id="no successor"),
        pytest.param(WBS_SUMMARY, "FS", "2026-03-03", id="WBS summary"),
        pytest.param(dict(task_type="TT_LOE"), "SS", "2026-03-03", id="level of effort"),
        pytest.param(hours(8), "FS", "2026-03-04", id="ordinary task"),
    ],
)
def test_critical_path_test_finish_by_kind_of_successor_of_the_last_work(successor, link_type, finish_before):
    """Equivalence classes of what follows B in A (8 h) FS B (8 h), A on Mon 2 March 2026, B on Tue 3 March.

    Nothing, a WBS summary (not scheduled) and a level of effort (its dates come from the work it is linked to)
    leave B the end point: Tue 3 March. An ordinary task of 8 h after B is the end itself: Wed 4 March."""
    tasks = [todo("A", **hours(8)), todo("B", **hours(8))]
    links = [("A", "B", "FS", 0)]
    if successor is not None:
        tasks.append(todo("S", **successor))
        links.append(("B", "S", link_type, 0))
    assert f"{finish_before} -> " in critical_path_test(snap(tasks, links), 600).note


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "hours_of_c, finish_before",
    [
        pytest.param(4, "2026-03-03", id="the work before the WBS summary finishes last"),
        pytest.param(24, "2026-03-04", id="the work without successor finishes last"),
    ],
)
def test_critical_path_test_reads_the_later_of_two_ends(hours_of_c, finish_before):
    """Decision table, which of two ends finishes last: B, followed only by the WBS summary W, or C, alone.

    A (8 h) FS B (8 h): B ends Tue 3 March 2026. C starts Mon 2 March with no link: 4 h end that Monday at 12:00,
    before B; 24 h end Wed 4 March, after B. The finish before the delay is the later one."""
    s = snap(
        [todo("A", **hours(8)), todo("B", **hours(8)), todo("C", **hours(hours_of_c)), todo("W", **WBS_SUMMARY)],
        [("A", "B", "FS", 0), ("B", "W", "FS", 0)],
    )
    assert f"{finish_before} -> " in critical_path_test(s, 600).note


# --- conventions no reference file settles (documented in docs/cpm.md) ----------------------------


def test_late_start_bound_in_non_working_time_shows_the_previous_period_end():
    # Project must finish by Tue 10 00:00 -> B late Mon 09 08:00-17:00; A (SS+8 elapsed h)
    # must start by Mon 09 00:00, a Saturday-night-to-Monday gap: P6 writes the bound's own
    # instant, here the previous period end Fri 06 17:00, the same working minute as Mon
    # 08:00 (P6 23.12 held-out corpus, H3-02 A1240 and 93 other values; register R4).
    s = snap(
        [todo("A", **hours(8)), todo("B", **hours(8))],
        [("A", "B", "SS", 8)],
        project={"plan_end_date": "2026-03-10 00:00"},
        sched={"sched_calendar_on_relationship_lag": "rcal_24Hour"},
    )
    assert dates(s, "B")[2] == T("2026-03-09 08:00")
    a = dates(s, "A")
    assert a[2] == T("2026-03-06 17:00") and a[4] == 40  # one working week of float


@pytest.mark.parametrize("lag,start", [(40, "2026-03-09 08:00"), (8, "2026-03-03 08:00")])
def test_out_of_sequence_work_waits_for_the_unexpired_lag(lag, start):
    """B started before A finished + lag: under Retained Logic its remaining work waits for
    the lag still to run after A's actual finish (Fri 17:00 -> data date Mon 08:00: none
    expired). MPXJ's PrimaveraScheduler gives the same dates (case2 of the MPXJ crosscheck)."""
    s = snap([done("A", act_end_date="2026-02-27 17:00"), active("B", remain_drtn_hr_cnt="8")], [("A", "B", "FS", lag)])
    assert dates(s, "B")[0] == T(start)


# --- P6 Professional 24 options -------------------------------------------------------------------


def test_lag_calendar_defaults_to_the_successor_when_none_is_selected():
    """Oracle: "If you do not select a calendar, Successor Activity Calendar is used"."""
    s = snap(
        [
            todo("A", cstr_type="CS_MSOA", cstr_date="2026-03-06 08:00", **hours(8)),
            todo("B", clndr_id="C7D", **hours(8)),
        ],
        [("A", "B", "FS", 16)],
        sched={"sched_float_type": "FT_FF"},
    )
    assert s.options["lag_calendar"] == "rcal_Successor"
    assert dates(s, "B")[0] == T("2026-03-09 08:00")  # + 16 h on C7D (Sat, Sun)


def test_actual_dates_option_gives_negative_float_to_the_predecessor():
    """Ten Six's illustration of "Actual Dates": B started out of sequence, so the backward
    pass ties A's late finish to B's actual start (Mon 23 Feb): A's float goes negative
    and grows each period it stays open. Retained logic keeps it positive."""
    tasks = [todo("A", **hours(16)), active("B", remain_drtn_hr_cnt="8"), todo("Z", **hours(80))]
    links = [("A", "B", "FS", 0)]
    flags = {
        "actual": {"sched_retained_logic": "N", "sched_progress_override": "N"},
        "retained": {"sched_retained_logic": "Y", "sched_progress_override": "N"},
    }
    actual = snap(tasks, links, sched=flags["actual"])
    assert actual.options["progressed"] == "actual_dates"
    a = dates(actual, "A")
    assert a[3] == T("2026-02-20 17:00") and a[4] == -56  # LF = Fri before B's actual start
    assert dates(actual, "B")[0] == T("2026-03-04 08:00")  # forward pass as retained logic
    assert dates(snap(tasks, links, sched=flags["retained"]), "A")[4] == 56  # to B late start Fri 13


@pytest.mark.parametrize(
    "retained, override, tasks, is_warned",
    [
        ("N", "N", [todo("A", **hours(8)), active("B")], True),
        ("N", "N", [todo("A", **hours(8)), done("B")], True),
        ("N", "N", [todo("A", **hours(8)), todo("B")], False),  # no started work: the option changes nothing
        ("Y", "N", [todo("A", **hours(8)), active("B")], False),
        ("N", "Y", [todo("A", **hours(8)), active("B")], False),
    ],
)
@pytest.mark.oracle("property")
def test_actual_dates_on_started_work_is_reported_as_not_compared_with_p6(retained, override, tasks, is_warned):
    """No P6 output of the held-out corpus or its public probes uses Actual Dates (docs/cpm.md,
    Conventions no reference file settles): the user is told when the option is in force."""
    s = snap(tasks, sched={"sched_retained_logic": retained, "sched_progress_override": override})
    assert any("Actual Dates" in warning for warning in schedule(s).warnings) is is_warned


# --- resource-dependent activities -------------------------------------------------------------------

RSRCS = [
    {"rsrc_id": "R7", "rsrc_short_name": "CRANE", "rsrc_type": "RT_Equip", "clndr_id": "C7D"},
    {"rsrc_id": "R8", "rsrc_short_name": "FITTER", "rsrc_type": "RT_Labor", "clndr_id": "C8"},
]


def _asg(code, rsrc, qty, lag=0, driving="Y"):
    """An unstarted assignment with every field P6 exports for one (budgeted = remaining,
    1 unit per hour, lag both planned and remaining), so any reader sees the same thing."""
    return {
        "task_code": code,
        "rsrc_id": rsrc,
        "target_qty": str(qty),
        "remain_qty": str(qty),
        "act_reg_qty": "0",
        "act_ot_qty": "0",
        "target_qty_per_hr": "1",
        "remain_qty_per_hr": "1",
        "target_lag_drtn_hr_cnt": str(lag),
        "relag_drtn_hr_cnt": str(lag),
        "rollup_dates_flag": driving,
    }


@pytest.mark.parametrize("driving", ["Y", ""], ids=["flag_Y", "flag_blank"])
def test_resource_dependent_activity_runs_on_its_resources_calendars(driving):
    """Oracle: "Resource dependent activities are scheduled according to the calendars for
    the resources. If multiple resources are assigned [...], the latest finish date of all
    driving resources is used for the early finish date of the activity." The crane works
    7 days (C7D 08-16): 56 h end Sun 8 16:00. The fitter (C8) starts after an 8 h lag.
    A blank rollup_dates_flag (as in a TASKRSRC built from P6 XML) drives like "Y": only "N" does not."""
    tasks = [todo("A", task_type="TT_Rsrc", **hours(56)), todo("B", **hours(8))]
    s = snap(
        tasks,
        [("A", "B", "FS", 0)],
        resources=RSRCS,
        assign=[
            _asg("A", "R7", 56, driving=driving),
            _asg("A", "R8", 16, lag=8, driving=driving),
            _asg("A", "R8", 400, driving="N"),
        ],
    )
    sch = schedule(s)
    a = sch.frame.loc["A"]
    assert a["resource_dependent"]
    assert (a["es"], a["ef"]) == (T("2026-03-02 08:00"), T("2026-03-08 16:00"))  # not Tue 10 (C8)
    assert dates(s, "B")[0] == T("2026-03-09 08:00")
    fitter = sch.assignments[sch.assignments["rsrc"] == "FITTER"].iloc[0]
    assert (fitter["restart"], fitter["reend"]) == (T("2026-03-03 08:00"), T("2026-03-04 17:00"))


def test_task_dependent_activity_keeps_its_own_calendar():
    tasks = [todo("A", **hours(56))]
    s = snap(tasks, resources=RSRCS, assign=[_asg("A", "R7", 56)])
    assert dates(s, "A")[1] == T("2026-03-10 17:00")  # 7 days of C8
    assert not schedule(s).frame.loc["A", "resource_dependent"]


def test_resource_dependent_late_dates_bound_on_the_activity_calendar_first():
    """The project ends Sunday 16:00 (B, on the 7-day calendar). The crane works Sundays,
    but A's late finish is first taken on A's own calendar (C8, Mon-Fri): Friday 17:00,
    which on the crane's calendar is Friday 16:00; the crane then runs back 52 h from
    there. P6 23.12 corpus H8-11 A1040 (open end against the project finish, Thursday
    23:00 on a Mon-Thu activity: late finish Thursday 17:30, the resource back from it)."""
    s = snap(
        [todo("A", task_type="TT_Rsrc", **hours(52)), todo("B", clndr_id="C7D", **hours(112))],
        resources=RSRCS,
        assign=[_asg("A", "R7", 52)],
    )
    assert dates(s, "B")[1] == T("2026-03-15 16:00")  # Sunday: the project finish
    a = dates(s, "A")
    assert (a[2], a[3]) == (T("2026-03-07 12:00"), T("2026-03-13 16:00"))


def test_task_dependent_assignment_lag_and_own_duration():
    """Assignment lag (relag) after the activity's start; its duration = units / units per hour."""
    s = snap([todo("A", **hours(24))], resources=RSRCS, assign=[_asg("A", "R8", 8, lag=8)])
    a = schedule(s).assignments.iloc[0]
    assert (a["restart"], a["reend"]) == (T("2026-03-03 08:00"), T("2026-03-03 17:00"))
    assert (a["rem_late_start"], a["rem_late_end"]) == (T("2026-03-03 08:00"), T("2026-03-03 17:00"))


@pytest.mark.parametrize("finish_link", ["pred", "succ"])
def test_loe_spans_from_its_start_driver_to_its_finish_driver(finish_link):
    """LOE tied SS to A and FF to C (as a predecessor or a successor): it runs from A's
    start to C's finish, not to the project finish (D runs a week longer)."""
    tasks = [
        todo("A"),
        todo("C"),
        todo("D", target_drtn_hr_cnt="120", remain_drtn_hr_cnt="120"),
        todo("L", task_type="TT_LOE", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0"),
    ]
    links = [("A", "C", "FS", 0), ("A", "D", "FS", 0), ("A", "L", "SS", 0)]
    links.append(("C", "L", "FF", 0) if finish_link == "pred" else ("L", "C", "FF", 0))
    f = schedule(snap(tasks, links)).frame
    assert f.at["L", "es"] == f.at["A", "es"] == pd.Timestamp("2026-03-02 08:00")
    assert f.at["L", "ef"] == f.at["C", "ef"] == pd.Timestamp("2026-03-27 17:00")
    assert schedule(snap(tasks, links)).finish == f.at["D", "ef"] > f.at["L", "ef"]


def test_loe_late_start_follows_the_actual_finish_of_a_finished_fs_predecessor():
    """FS from a finished task: the LOE's late start is the predecessor's actual finish plus the
    lag, written at the next working start (P6 23.12 corpus: H14-07 A1170, H18-09 A1340,
    H25-01 A1380). It is not the late finish, which a finished predecessor would leave."""
    tasks = [done("P", act_end_date="2026-02-13 17:00"), todo("C"), todo("L", task_type="TT_LOE")]
    f = schedule(snap(tasks, [("P", "C", "FS", 0), ("P", "L", "FS", 0), ("L", "C", "FF", 0)])).frame
    assert f.at["L", "ls"] == pd.Timestamp("2026-02-16 08:00")  # Friday 17:00 -> Monday morning
    assert f.at["L", "lf"] == f.at["C", "lf"] == pd.Timestamp("2026-03-13 17:00")


def test_loe_late_start_follows_the_late_date_a_finished_predecessor_passes_back():
    """SS from a finished task: the LOE's late start is the late date the finished task passes
    back, i.e. its other successor's late start (P6 23.12 corpus: H8-07 A1230 takes the late
    start of A1020, FS successor of its predecessor). Q, 8 h, ends the project on 13 March:
    late start Friday 08:00."""
    tasks = [done("P"), todo("Q", **hours(8)), todo("C"), todo("L", task_type="TT_LOE")]
    f = schedule(snap(tasks, [("P", "Q", "FS", 0), ("P", "L", "SS", 0), ("L", "C", "FF", 0)])).frame
    assert f.at["Q", "ls"] == pd.Timestamp("2026-03-13 08:00")
    assert f.at["L", "ls"] == pd.Timestamp("2026-03-13 08:00")
    assert f.at["L", "lf"] == f.at["C", "lf"] == pd.Timestamp("2026-03-13 17:00")


# --- the comparison with the stored dates, cached on the snapshot -----------------------------------


@pytest.fixture
def comparisons(monkeypatch):
    """How many times the comparison table is built."""
    from xerscope.analysis.schedule import cpm

    calls = []
    original = cpm._comparison

    def counting(snapshot, recomputed):
        calls.append(snapshot)
        return original(snapshot, recomputed)

    monkeypatch.setattr(cpm, "_comparison", counting)
    return calls


def _stored_snapshot():
    return snap([todo("A", **hours(16)), todo("B", **hours(8))], [("A", "B", "FS", 0)])


@pytest.mark.oracle("property")
def test_comparison_reads_whole_columns_never_one_cell_at_a_time(monkeypatch):
    """One ``.at`` per value was 6.4 s of the 8.6 s of INT-01 on 30 000 activities (PERF-04, docs/quality-plan.md)."""
    from xerscope.analysis.schedule import cpm

    snapshot = _stored_snapshot()
    recomputed = schedule(snapshot)

    def refused(frame):
        raise AssertionError("a cell read with .at")

    monkeypatch.setattr(pd.DataFrame, "at", property(refused))
    table = cpm._comparison(snapshot, recomputed)
    assert table["task_code"].tolist() == ["A"] * 6 + ["B"] * 6  # two open activities, the six FIELDS of each


def test_comparison_is_built_once_per_snapshot_for_int01_and_debug(comparisons):
    from xerscope.analysis.quality.integrity import int_01_recalculated
    from xerscope.analysis.quality.rules import AnalysisContext
    from xerscope.app.debug.diagnostic import recalculation_table

    s = _stored_snapshot()
    first = compare_with_stored(s)
    assert len(comparisons) == 1
    int_01_recalculated(AnalysisContext(s))
    recalculation_table(s)
    pd.testing.assert_frame_equal(compare_with_stored(s, schedule(s)), first)
    assert len(comparisons) == 1


def test_comparison_of_another_snapshot_is_its_own(comparisons):
    import dataclasses

    s = _stored_snapshot()
    compare_with_stored(s)
    other = dataclasses.replace(s, tasks=s.tasks.assign(remain_drtn_hr_cnt=24.0))
    assert not compare_with_stored(other).equals(compare_with_stored(s))
    assert len(comparisons) == 2


def test_comparison_against_another_recalculation_is_not_cached(comparisons):
    from xerscope.analysis.schedule.cpm import Options

    s = _stored_snapshot()
    compare_with_stored(s)
    other = schedule(s, options=Options.from_snapshot(s))
    compare_with_stored(s, other)
    compare_with_stored(s, other)
    assert len(comparisons) == 3
    compare_with_stored(s)
    assert len(comparisons) == 3


def test_a_caller_changing_its_comparison_leaves_the_next_one_intact():
    s = _stored_snapshot()
    first = compare_with_stored(s)
    expected = first.copy()
    first["agree"] = False
    first.iloc[0, 0] = "ZZ"
    pd.testing.assert_frame_equal(compare_with_stored(s), expected)


# --- the comparison rule, the Progress Override trace and the finished LOE, each by hand -------


@pytest.mark.oracle("property")
def test_the_same_working_instant_at_a_different_clock_time_is_a_disagreement():
    """Wednesday 17:00 and Thursday 08:00 are 0 working minutes apart on a Mon-Fri 08-12 / 13-17
    calendar, but P6 shows two different times: ``agree`` needs the exact clock time."""
    day = ((480, 720), (780, 1020))
    calendar = WorkCalendar("W", "Mon-Fri 08-12 13-17", 8.0, (day, day, day, day, day, (), ()), {}, from_data=True)
    axis = TimeAxis(calendar, date(2026, 3, 2), date(2026, 3, 13))
    shown_differently = _cmp_row(axis, "A", "early_end_date", T("2026-03-04 17:00"), T("2026-03-05 08:00"), hours=False)
    assert shown_differently["gap_hr"] == 0
    assert shown_differently["agree"] is False
    identical = _cmp_row(axis, "A", "early_end_date", T("2026-03-04 17:00"), T("2026-03-04 17:00"), hours=False)
    assert identical["agree"] is True


@pytest.mark.oracle("standard")
def test_progress_override_drops_the_links_into_work_under_way_from_the_longest_path():
    """A (8 h, not started) SS-linked to B (under way, 40 h). Data date Monday 2026-03-02 08:00:
    A starts at 08:00 and B's remaining work starts at 08:00 whatever the link, so the SS link
    ties with B's start. Retained Logic keeps the link as driving (A and B on the path); Progress
    Override ignores the logic of work under way (Oracle), so only B is on the path."""
    tasks = [todo("A", **hours(8)), active("B", **hours(40))]
    links = [("A", "B", "SS", 0)]
    retained = snap(tasks, links, sched={"sched_retained_logic": "Y", "sched_progress_override": "N"})
    override = snap(tasks, links, sched={"sched_retained_logic": "N", "sched_progress_override": "Y"})
    assert schedule(retained).frame["longest_path"].to_dict() == {"A": True, "B": True}
    assert schedule(override).frame["longest_path"].to_dict() == {"A": False, "B": True}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("actual_finish", "lag_hr"),
    [("2026-03-02 08:00", 0), ("2026-02-13 17:00", 80)],
    ids=["finished_at_the_data_date", "finished_earlier_with_a_lag"],
)
def test_a_finished_level_of_effort_is_not_on_the_longest_path(actual_finish, lag_hr):
    """The longest path holds unfinished activities. L (LOE, finished) feeds C (40 h, the only
    open activity, so on the path) with an FS link whose bound equals C's start: Monday
    2026-03-02 08:00 (actual finish 03-02 08:00 with lag 0; 02-13 17:00 plus 80 working hours is
    the same Monday morning). Only its finished status keeps L off the path."""
    tasks = [
        done("L", task_type="TT_LOE", act_start_date="2026-02-02 08:00", act_end_date=actual_finish),
        todo("C", **hours(40)),
    ]
    frame = schedule(snap(tasks, [("L", "C", "FS", lag_hr)])).frame
    assert bool(frame.at["C", "longest_path"]) is True
    assert bool(frame.at["L", "longest_path"]) is False


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("lag_calendar", "start_of_b"),
    # A finishes Friday 2026-03-13 17:00, 16 h lag to B. On 24 hours it ends Saturday 09:00, so B
    # starts Monday 16 March; on the successor's calendar 16 h are Monday and Tuesday.
    [("RCAL_24HOUR", "2026-03-16 08:00"), ("rcal_24Hour", "2026-03-16 08:00"), ("", "2026-03-18 08:00")],
)
def test_the_lag_calendar_is_applied_whatever_its_case(lag_calendar, start_of_b):
    tasks = [todo("A", **hours(80)), todo("B", **hours(8))]
    sched = {"sched_calendar_on_relationship_lag": lag_calendar}
    frame = schedule(snap(tasks, [("A", "B", "FS", 16)], sched=sched)).frame
    assert frame.loc["A", "ef"] == pd.Timestamp("2026-03-13 17:00")
    assert frame.loc["B", "es"] == pd.Timestamp(start_of_b)


# X (16 h) leads Y, SS -4 h; Y must finish by Tue 24 Mar 12:00, so that link lets X start Tue 12:00 at
# the latest, and end Thu 26 12:00 from there. A late finish of that same Thursday 12:00 gives the start
# Tue 13:00, the same working time. Probes h3-situations of cpp-cpm-engine, P6 23.12.1 (26.8 not
# measured): T1-T20 and TF for a successor, TC C1 for the activity's own constraint, TP for the project
# finish; a successor bound at the next opening keeps the close (their README, 4899 P21170).
@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    "successor, own, project, late_start",
    [
        ({"cstr_date": "2026-03-26 12:00"}, {}, {}, "2026-03-24 13:00"),  # FF Z ends at that instant
        # Z on C7D (08-16, no lunch break) ends Thu 13:00: the same working time for X, a later instant
        ({"cstr_date": "2026-03-26 13:00", "clndr_id": "C7D"}, {}, {}, "2026-03-24 12:00"),
        (None, {"cstr_type": "CS_MEOB", "cstr_date": "2026-03-26 12:00"}, {}, "2026-03-24 12:00"),
        (None, {}, {"plan_end_date": "2026-03-26 12:00"}, "2026-03-24 12:00"),
    ],
)
def test_late_start_of_a_lead_tied_with_the_late_finish(successor, own, project, late_start):
    tasks = [todo("X", **hours(16), **own), todo("Y", **hours(4), cstr_type="CS_MEOB", cstr_date="2026-03-24 12:00")]
    links = [("X", "Y", "SS", -4)]
    if successor:
        tasks.append(todo("Z", **hours(4), cstr_type="CS_MEOB", **successor))
        tasks.append(todo("D", **hours(200)))  # the project ends far later
        links.append(("X", "Z", "FF", 0))
    elif not project:
        tasks.append(todo("D", **hours(200)))
    ls, lf = dates(snap(tasks, links, project=project), "X")[2:4]
    assert (ls, lf) == (T(late_start), T("2026-03-26 12:00"))


# As Late As Possible moves A onto the bound its SF successor S gives; a task starts on an opening, not on
# the close the late placement writes. P6 23.12.1: H6-07 A1010 of the held-out corpus (pinned in
# tests/test_p6_heldout.py) and public probes of cpp-cpm-engine (h4-situations, h6-situations); the dates
# below are hand calculations. 26.8 not measured.
@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    "duration_of_a, duration_of_s, start, finish",
    [
        (4, 20, "2026-03-04 13:00", "2026-03-04 17:00"),  # S ends Wed 12:00: lunch
        (4, 24, "2026-03-05 08:00", "2026-03-05 12:00"),  # S ends Wed 17:00: end of the day
    ],
)
def test_as_late_as_possible_task_starts_on_an_opening(duration_of_a, duration_of_s, start, finish):
    tasks = [
        todo("A", cstr_type="CS_ALAP", **hours(duration_of_a)),
        todo("S", **hours(duration_of_s)),
        todo("L", **hours(120)),
    ]
    assert dates(snap(tasks, [("A", "S", "SF", 0)]), "A")[:2] == (T(start), T(finish))


@pytest.mark.oracle("property")
def test_as_late_as_possible_task_with_no_work_left_does_not_pass_the_project_end():
    """A (no duration, As Late As Possible) and P (40 h) both precede the finish milestone M. P ends Friday 6
    March 17:00, and so does the project: A slides to that close and stays there. An early date on Monday
    would be after A's own late finish and after the start of its successor."""
    milestone = {"task_code": "M", "task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}
    tasks = [todo("P", **hours(40)), todo("A", cstr_type="CS_ALAP", **hours(0)), milestone]
    result = schedule(snap(tasks, [("A", "M", "FS", 0), ("P", "M", "FS", 0)]))
    close = T("2026-03-06 17:00")
    assert (result.frame.at["A", "es"], result.frame.at["A", "ef"], result.finish) == (close, close, close)
