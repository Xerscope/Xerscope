"""Changelog, earned value, PPC, progress delta, WBS roll-ups, MTA: hand-checked numbers."""

import pandas as pd
import pytest
from xerkit import FM, SM, active, done, snap, todo

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import (
    earned,
    etc_settings,
    etc_technique,
    etc_technique_counts,
    ev_point,
    evm_series,
    forecast_curve,
    pv_curve,
    pv_labor_check,
    schedule_pct,
    uses_pf,
)
from xerscope.analysis.schedule.ev_techniques import ev_technique
from xerscope.analysis.schedule.wbs import ROOT, rollup, subtree_ids
from xerscope.analysis.updates.changelog import changelog, summary
from xerscope.analysis.updates.progress import (
    VARIANCE_COLUMNS,
    committed,
    date_variances,
    kept_count,
    milestone_codes,
    milestone_slips,
    milestone_trend,
    moved_variances,
    plotted_trend,
    ppc_counts,
    ppc_of_week,
    ppc_series,
    progress_delta,
    progressed_tasks,
    project_progress,
    renumbered_by_guid_or_task_id,
    rollup_delta,
)
from xerscope.store import SnapshotStore

# --- changelog -------------------------------------------------------------------------------

OLD = snap(
    [
        todo("A", early_end_date="2026-03-13 17:00"),
        todo("B", target_drtn_hr_cnt="80"),
        active("C"),
        todo("D"),
        todo("GONE"),
    ],
    [("A", "B", "FS", 0), ("B", "D", "FS", 0), ("C", "D", "SS", 8), ("GONE", "D", "FS", 0)],
)
NEW = snap(
    [
        todo("A", early_end_date="2026-03-16 17:00", task_name="A renamed"),
        todo("B", target_drtn_hr_cnt="120"),
        active("C", act_start_date="2026-02-24 08:00", cstr_type="CS_MSOA", cstr_date="2026-03-02 08:00"),
        todo("D"),
        todo("NEW"),
    ],
    [("A", "B", "FS", 0), ("B", "D", "SS", 0), ("C", "D", "SS", 16), ("NEW", "D", "FS", 0)],
    data_date="2026-03-09 08:00",
)


def by(log, change, category=None):
    hit = log["change"] == change
    return log[hit & (log["category"] == category)] if category else log[hit]


def test_changelog_finds_each_kind_of_change():
    log = changelog(OLD, NEW)
    assert by(log, "added", "Scope")["task_code"].tolist() == ["NEW"]
    assert by(log, "deleted", "Scope")["task_code"].tolist() == ["GONE"]
    assert by(log, "renamed").iloc[0][["before", "after"]].tolist() == ["A", "A renamed"]
    dur = by(log, "original duration changed").iloc[0]
    assert (dur["task_code"], dur["delta"]) == ("B", 5)  # 80 h -> 120 h on 8 h days
    fin = log[(log["change"] == "finish moved") & (log["task_code"] == "A")].iloc[0]
    assert fin["delta"] == -1  # Fri 13 -> Mon 16 = one working day later (lost), not three calendar days
    retro = by(log, "actual start changed (retroactive)").iloc[0]
    assert (retro["task_code"], retro["before"], retro["after"]) == ("C", "2026-02-23 08:00", "2026-02-24 08:00")
    assert by(log, "primary constraint added").iloc[0]["after"] == "CS_MSOA 2026-03-02 08:00"
    # B goes from 0 % in OLD to 33.33 % in NEW (hand-checked on the fixtures): gain = 33.33 - 0 = +33.33 points
    pct = by(log, "% complete").iloc[0]
    assert (pct["task_code"], pct["unit"]) == ("B", "pts")
    assert float(pct["before"]) == pytest.approx(0)
    assert float(pct["after"]) == pytest.approx(33.33)
    assert pct["delta"] == pytest.approx(33.33)


@pytest.mark.oracle("property")
def test_changelog_reads_the_tables_as_often_for_one_change_as_for_twenty(monkeypatch):
    """A table lookup per change was most of the time of a changelog (PERF-07, docs/quality-plan.md)."""

    def lookups(count: int) -> int:
        codes = [f"A{number:02d}" for number in range(count)]
        before = snap([todo(code, target_drtn_hr_cnt="40", remain_drtn_hr_cnt="40") for code in codes])
        after = snap([todo(code, target_drtn_hr_cnt="80", remain_drtn_hr_cnt="80") for code in codes])
        assert before.by_code.index.equals(after.by_code.index)  # both tables are built before the count
        reads = []
        original = pd.DataFrame.loc
        with monkeypatch.context() as patch:
            patch.setattr(pd.DataFrame, "loc", property(lambda table: reads.append(1) or original.__get__(table)))
            log = changelog(before, after)
        assert (log["change"] == "original duration changed").sum() == count
        return len(reads)

    assert lookups(1) == lookups(20)


def test_changelog_relationships():
    log = changelog(OLD, NEW)
    rel = log[log["category"] == "Relationships"].set_index("field")["change"].to_dict()
    assert rel == {"NEW → D": "added", "GONE → D": "deleted", "B → D": "type changed", "C → D": "lag changed"}


def test_changelog_project_rows_and_summary():
    log = changelog(OLD, NEW)
    proj = log[log["category"] == "Project"].set_index("change")
    assert proj.loc["status date", "delta"] == 5
    s = summary(log)
    assert "Project" not in set(s["category"])
    assert s["count"].sum() == len(log) - 4
    assert proj.loc["forecast finish", "delta"] == -1  # Fri 13 -> Mon 16 March: one working day lost
    # OLD and NEW both hold 5 activities and 4 links: before, after and a zero delta
    assert proj.loc["activities", ["before", "after", "delta"]].tolist() == ["5", "5", 0]
    assert proj.loc["relationships", ["before", "after", "delta"]].tolist() == ["4", "4", 0]


@pytest.mark.oracle("characterization")
def test_changelog_project_counts_read_new_minus_old_when_they_differ():
    # Hand calculation: OLD has 5 activities and 4 links; GROWN adds one activity and one link, so 6 and 5.
    # delta = after - before: 6 - 5 = +1 activities, 5 - 4 = +1 relationships (a sign error would read -1).
    grown = snap(
        [
            todo("A", early_end_date="2026-03-16 17:00", task_name="A renamed"),
            todo("B", target_drtn_hr_cnt="120"),
            active("C"),
            todo("D"),
            todo("GONE"),
            todo("EXTRA"),
        ],
        [
            ("A", "B", "FS", 0),
            ("B", "D", "FS", 0),
            ("C", "D", "SS", 8),
            ("GONE", "D", "FS", 0),
            ("EXTRA", "D", "FS", 0),
        ],
        data_date="2026-03-09 08:00",
    )
    log = changelog(OLD, grown)
    proj = log[log["category"] == "Project"].set_index("change")
    assert proj.loc["activities", ["before", "after", "delta"]].tolist() == ["5", "6", 1]
    assert proj.loc["relationships", ["before", "after", "delta"]].tolist() == ["4", "5", 1]


def test_identical_files_have_no_changes():
    assert summary(changelog(OLD, OLD)).empty


# --- earned value --------------------------------------------------------------------------------


def _bl(**a):
    return Baseline.from_snapshot(snap([todo("A", target_work_qty="80", **a)]))


def _pv_at(baseline, when):
    """Cumulative PV at an instant, read off an update whose data date is that instant."""
    return ev_point(snap([todo("A")], data_date=when), baseline).pv_hr


def test_pv_spreads_over_working_days():
    bl = _bl(early_start_date="2026-03-02 08:00", early_end_date="2026-03-13 17:00")  # 10 working days
    curve = pv_curve(bl)
    assert curve["pv_cum_hr"].iloc[-1] == pytest.approx(80)
    assert curve.set_index("date").loc["2026-03-08", "pv_hr"] == 0  # Saturday (a row holds the day before it)
    assert _pv_at(bl, "2026-03-04 08:00") == pytest.approx(16)  # Mon + Tue
    assert _pv_at(bl, "2026-03-04 12:00") == pytest.approx(20)  # + half of Wed
    assert _pv_at(bl, "2026-03-04 12:30") == pytest.approx(20)  # lunch is not working time


def test_pv_is_schedule_pct_complete_in_working_time():
    """Oracle: PV labour units = BL labour units x Schedule % Complete; an activity starting
    at 13:00 has done 4 of its 12 working hours by the evening, not a third of a day."""
    bl = _bl(early_start_date="2026-03-02 13:00", early_end_date="2026-03-03 17:00", target_drtn_hr_cnt="12")
    assert _pv_at(bl, "2026-03-02 17:00") == pytest.approx(80 * 4 / 12)
    assert schedule_pct(bl, pd.Timestamp("2026-03-03 08:00")).loc["A"] == pytest.approx(100 / 3)
    assert pv_curve(bl).set_index("date").loc["2026-03-03", "pv_hr"] == pytest.approx(80 / 3)  # 03-02 by midnight


def test_per_activity_pv_sums_to_the_headline_pv():
    """A third of 80 h: a Schedule % rounded to 33.33 would give 26.664 h, not 26.667 h."""
    bl = _bl(early_start_date="2026-03-02 13:00", early_end_date="2026-03-03 17:00", target_drtn_hr_cnt="12")
    now = snap([todo("A")], data_date="2026-03-02 17:00")
    assert earned(now, bl)["pv_hr"].sum() == pytest.approx(ev_point(now, bl).pv_hr, abs=1e-9)


@pytest.mark.oracle("characterization")
def test_ev_point_gives_the_variance_at_completion_and_the_actual_hours_of_baselined_work():
    """BAC 100, EV 40, AC 60 of which 10 on a task the baseline does not have, ETC 70.
    EAC = 60 + 70 = 130; VAC = 100 - 130 = -30 (overrun); actual hours of baselined work =
    60 - 10 = 50; EV per hour of baselined work = 40 / 50 = 0.8. The row of the series carries
    the same two values."""
    from xerscope.analysis.against_baseline.evm import EvPoint

    point = EvPoint(pd.Timestamp("2026-03-04 08:00"), 100.0, 50.0, 40.0, 60.0, 70.0, ["X"], ac_unbaselined_hr=10.0)
    assert (point.eac_hr, point.vac_hr, point.ac_baselined_hr) == (130.0, -30.0, 50.0)
    assert point.productivity == pytest.approx(0.8)
    row = point.as_row()
    assert (row["vac_hr"], row["ac_baselined_hr"]) == (-30.0, 50.0)
    all_unbaselined = EvPoint(point.data_date, 100.0, 50.0, 40.0, 60.0, 70.0, ["X"], ac_unbaselined_hr=60.0)
    assert all_unbaselined.ac_baselined_hr == 0.0 and all_unbaselined.productivity is None


@pytest.mark.oracle("characterization")
def test_update_and_previous_rows_and_the_change_between_them():
    """A series of four rows: 03-02, then two updates on 03-09, then 03-16.
    03-02: no update before it, so no change.
    03-09: the row is the last of that date (ev_pct 12, spi 0.8); the one before is 03-02, never
    the other row of 03-09: ev_pct 12 - 0 = 12; spi has no change, 03-02 has none.
    03-16: the one before is the last row of 03-09: ev_pct 30 - 12 = 18, spi 1.1 - 0.8 = 0.3.
    A value missing in the update itself gives no change."""
    from xerscope.analysis.against_baseline.evm import change_since_previous, update_and_previous

    dates = pd.to_datetime(["2026-03-02", "2026-03-09", "2026-03-09", "2026-03-16"])
    series = pd.DataFrame({"data_date": dates, "ev_pct": [0.0, 10.0, 12.0, 30.0], "spi": [None, 0.5, 0.8, 1.1]})

    first, before_first = update_and_previous(series, dates[0])
    assert before_first is None and change_since_previous(first, before_first, "ev_pct") is None

    second, before_second = update_and_previous(series, dates[1])
    assert (second["ev_pct"], second["spi"]) == (12.0, 0.8) and before_second["data_date"] == dates[0]
    assert change_since_previous(second, before_second, "ev_pct") == 12.0
    assert change_since_previous(second, before_second, "spi") is None

    third, before_third = update_and_previous(series, dates[3])
    assert before_third["ev_pct"] == 12.0
    assert change_since_previous(third, before_third, "ev_pct") == 18.0
    assert change_since_previous(third, before_third, "spi") == pytest.approx(0.3)
    assert change_since_previous(first, before_third, "spi") is None


@pytest.mark.oracle("characterization")
def test_priced_assignments_and_wbs_on_a_performance_factor():
    """Three assignments: a cost of 5000, a cost of 0, no cost written: one carries a cost.
    Five WBS elements: remaining units, PF = 1, PF = 1/CPI, nothing stored, a PF code with a
    leading blank: the three PF ones use a performance factor."""
    from xerscope.analysis.against_baseline.evm import priced_assignment_count, settings_using_pf

    assign = [
        dict(task_code="A", rsrc_id="R1", rsrc_type="RT_Labor", target_qty="40", target_cost="5000"),
        dict(task_code="A", rsrc_id="R2", rsrc_type="RT_Labor", target_qty="10", target_cost="0"),
        dict(task_code="A", rsrc_id="R3", rsrc_type="RT_Labor", target_qty="10", target_cost=""),
    ]
    update = snap([todo("A")], assign=assign)
    assert len(update.assignments) == 3 and priced_assignment_count(update) == 1

    codes = ["EE_Rem_hr", "EE_PF_1", "EE_PF_cpi", None, " EE_PF_user"]
    settings = pd.DataFrame({"wbs_code": ["W1", "W2", "W3", "W4", "W5"], "ev_etc_compute_type": codes})
    assert settings_using_pf(settings)["wbs_code"].tolist() == ["W2", "W3", "W5"]


def test_pv_skips_calendar_holiday():
    bl = _bl(early_start_date="2026-03-30 08:00", early_end_date="2026-04-03 17:00")  # Mon-Fri, Fri = Good Friday
    curve = pv_curve(bl).set_index("date")
    assert curve.loc["2026-04-04", "pv_hr"] == 0  # the hours of 04-03, at its midnight
    assert curve.loc["2026-03-31", "pv_hr"] == pytest.approx(20)  # 80 h over 4 working days


def test_ev_spi_and_unbaselined():
    bl = _bl(early_start_date="2026-03-02 08:00", early_end_date="2026-03-13 17:00")
    now = snap(
        [
            active(
                "A",
                phys_complete_pct="25",
                complete_pct_type="CP_Phys",
                target_work_qty="80",
                act_work_qty="30",
                remain_work_qty="60",
            ),
            active("X", target_work_qty="40", act_work_qty="10", remain_work_qty="40"),  # not in the baseline
        ],
        data_date="2026-03-04 08:00",
    )
    p = ev_point(now, bl)
    assert (p.pv_hr, p.ev_hr, p.ac_hr, p.etc_hr) == (16, 20, 40, 100)  # AC and ETC cover the whole scope
    assert p.eac_hr == 140
    assert p.spi == pytest.approx(1.25)
    assert p.productivity == pytest.approx(20 / 30)  # EV per hour spent on baselined work: X's 10 h left out
    assert p.ac_unbaselined_hr == 10
    assert p.unbaselined == ["X"]


def test_activities_deleted_since_the_baseline_are_left_out_of_bac_pv_and_ev():
    """P6 totals its earned value fields over the activities of the current project ("adding the
    values for each activity in the summary", P6 Professional 25, How data is summarized): a baseline
    activity deleted from the update has no row there, so no BAC, PV or EV.
    Baseline: A and GONE, 80 h and an expense of 300 each, 2026-03-02 08:00 -> 03-13 17:00 (10 working
    days). Update at 2026-03-04 08:00 (2 working days elapsed) holds A only: BAC 80 h, PV 80 x 2/10 = 16 h,
    BAC cost 300, PV cost 300 x 2/10 = 60; the 16 h GONE would add are reported apart."""
    dates = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-13 17:00", "target_work_qty": "80"}
    bl = Baseline.from_snapshot(
        snap(
            [todo("A", **dates), todo("GONE", **dates)],
            costs=[{"task_code": "A", "target_cost": "300"}, {"task_code": "GONE", "target_cost": "300"}],
        )
    )
    now = snap([todo("A")], data_date="2026-03-04 08:00")
    p = ev_point(now, bl)
    assert (p.bac_hr, p.pv_hr, p.ev_hr) == pytest.approx((80, 16, 0))
    assert (p.bac_cost, p.pv_cost) == pytest.approx((300, 60))
    assert p.deleted == ["GONE"] and p.pv_deleted_hr == pytest.approx(16)
    table = earned(now, bl)
    assert not table.loc["GONE", "in_snapshot"] and table.loc["GONE", "pv_hr"] == pytest.approx(16)  # listed
    totals, _ = pv_labor_check(now, bl)
    assert (totals.loc[0, "bac_activity_hr"], totals.loc[0, "pv_activity_hr"]) == pytest.approx((80, 16))


def test_ev_uses_the_unrounded_percent_complete():
    """Oracle, Earned Value Columns of the Activity Table: EV labour units = BL labour units x
    Performance % Complete; Percent Complete Columns: Duration % Complete = (planned - remaining)
    / planned x 100. Neither rounds. 30 h planned, 20 h remaining is 1/3: on 30,000 BL hours EV is
    10,000 h, where 33.33 % gave 9,999 h."""
    bl = Baseline.from_snapshot(snap([todo("A", target_work_qty="30000")]))
    now = snap(
        [active("A", target_drtn_hr_cnt="30", remain_drtn_hr_cnt="20", target_work_qty="30000")],
        data_date="2026-03-04 08:00",
    )
    assert ev_point(now, bl).ev_hr == pytest.approx(10000, rel=1e-12)


def test_cpi_divides_by_all_actual_hours_and_ev_per_ac_by_the_baselined_ones():
    """A (in the baseline) earns 20 h for 30 h spent; X (not in the baseline) spent 10 h more.
    P6's Cost Performance Index - Labor Units uses every actual hour: 20 / 40; EV / AC on
    baselined work leaves X out: 20 / 30. The denominators differ by exactly X's 10 h."""
    bl = _bl(early_start_date="2026-03-02 08:00", early_end_date="2026-03-13 17:00")
    now = snap(
        [
            active(
                "A",
                phys_complete_pct="25",
                complete_pct_type="CP_Phys",
                target_work_qty="80",
                act_work_qty="30",
                remain_work_qty="60",
            ),
            active("X", target_work_qty="40", act_work_qty="10", remain_work_qty="40"),
        ],
        data_date="2026-03-04 08:00",
    )
    p = ev_point(now, bl)
    assert (p.ev_hr, p.ac_hr, p.ac_unbaselined_hr) == (20, 40, 10)
    assert p.cpi == pytest.approx(20 / 40) and p.productivity == pytest.approx(20 / 30)
    assert 20 / p.cpi - 20 / p.productivity == pytest.approx(10)
    row = evm_series(SnapshotStore([now]), bl).iloc[0]
    assert row["cpi"] == pytest.approx(0.5) and row["productivity"] == pytest.approx(20 / 30)
    assert list(row.index[:14]) == [
        "data_date", "bac_hr", "pv_hr", "ev_hr", "ac_hr", "etc_hr", "eac_hr", "pv_pct", "ev_pct", "sv_hr",
        "spi", "productivity", "cpi", "unbaselined",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "code,state,pct",
    [
        ("EC_Cmp_pct", "active", 25),
        ("", "active", 25),  # activity % complete (P6 default)
        ("EC_0_100", "active", 0),
        ("EC_0_100", "done", 100),  # 0 / 100
        ("EC_50_50", "active", 50),
        ("EC_50_50", "todo", 0),  # 50 / 50
        ("EC_User_pct", "active", 30),  # custom % once started
    ],
)
def test_performance_pct_follows_the_wbs_ev_technique(code, state, pct):
    wbs = [
        {
            "wbs_id": "W1",
            "proj_id": "1",
            "wbs_short_name": "W1",
            "wbs_name": "W1",
            "proj_node_flag": "N",
            "parent_wbs_id": "",
            "seq_num": "1",
            "ev_compute_type": code,
            "ev_user_pct": "30",
        }
    ]
    a = {"active": active, "done": done, "todo": todo}[state](
        "A", wbs_id="W1", target_work_qty="80", phys_complete_pct="25", complete_pct_type="CP_Phys"
    )
    bl = _bl(early_start_date="2026-03-02 08:00", early_end_date="2026-03-13 17:00")
    e = earned(snap([a], wbs=wbs), bl).loc["A"]
    assert e["perf_pct"] == pct and e["ev_hr"] == pytest.approx(80 * pct / 100)


def _wbs(code, etc, user_value="0.88"):
    return {
        "wbs_id": code,
        "proj_id": "1",
        "wbs_short_name": code,
        "wbs_name": code,
        "proj_node_flag": "N",
        "parent_wbs_id": "",
        "seq_num": "1",
        "ev_compute_type": "EC_Cmp_pct",
        "ev_etc_compute_type": etc,
        "ev_etc_user_value": user_value,
    }


def test_etc_settings_count_the_wbs_by_etc_technique():
    """W1 on remaining units with two activities, W2 on PF = 1 with one: one WBS of each, W2 alone uses a PF,
    and the ETC, EAC and EV do not move with the technique."""
    wbs = [_wbs("W1", "EE_Rem_hr"), _wbs("W2", "EE_PF_1", "1"), _wbs("W3", "EE_Rem_hr")]
    tasks = [
        todo("A", wbs_id="W1", target_work_qty="80", remain_work_qty="80"),
        todo("B", wbs_id="W1", target_work_qty="40", remain_work_qty="40"),
        active("C", wbs_id="W2", target_work_qty="60", remain_work_qty="30", act_work_qty="30"),
    ]
    s = snap(tasks, wbs=wbs)
    settings = etc_settings(s).set_index("wbs_code")
    assert settings["activities"].to_dict() == {"W1": 2, "W2": 1, "W3": 0}
    assert settings.loc["W2", "etc_technique"] == "PF = 1" and settings.loc["W2", "ev_etc_user_value"] == "1"
    counts = etc_technique_counts(etc_settings(s)).set_index("etc_technique")
    assert counts["wbs"].to_dict() == {"remaining units": 2, "PF = 1": 1}
    assert counts["activities"].to_dict() == {"remaining units": 2, "PF = 1": 1}
    assert settings.index[settings["ev_etc_compute_type"].map(uses_pf)].tolist() == ["W2"]
    plain = snap(tasks, wbs=[_wbs("W1", "EE_Rem_hr"), _wbs("W2", "EE_Rem_hr"), _wbs("W3", "EE_Rem_hr")])
    bl = _bl(early_start_date="2026-03-02 08:00", early_end_date="2026-03-13 17:00")
    for field in ("etc_hr", "eac_hr", "ev_hr", "pv_hr"):
        assert getattr(ev_point(s, bl), field) == getattr(ev_point(plain, bl), field)


def test_etc_technique_labels_known_codes_and_shows_the_others_as_stored():
    assert [etc_technique(c) for c in ["EE_Rem_hr", "EE_PF_1", "EE_PF_cpi", "EE_PF_cpi_spi", "", None]] == [
        "remaining units",
        "PF = 1",
        "PF = 1/CPI",
        "EE_PF_cpi_spi",
        "(blank)",
        "(blank)",
    ]
    assert [uses_pf(c) for c in ["EE_Rem_hr", "EE_PF_1", "EE_PF_cpi_spi", ""]] == [False, True, True, False]


def test_ev_technique_codes():
    assert [ev_technique(c) for c in ["EC_Cmp_pct", "EC_0_100", "EC_50_50", "EC_User_pct", "EC_WBS_pct", None]] == [
        "activity",
        "0/100",
        "50/50",
        "custom",
        "wbs_milestones",
        "activity",
    ]


def test_labour_hours_fall_back_to_assignments():
    s = snap([todo("A"), todo("B")], rsrc=["A"])  # TASK has no work quantities
    assert s.options["labor_source"] == "TASKRSRC"
    assert s.activities.set_index("task_code")["labor_budget_hr"].to_dict() == {"A": 80, "B": 0}


# --- PPC and progress --------------------------------------------------------------------------

W1 = snap(
    [
        todo("A", early_end_date="2026-03-05 17:00", target_work_qty="100"),
        todo("B", early_end_date="2026-03-06 17:00", target_work_qty="300"),
        todo("C", early_end_date="2026-03-20 17:00"),
        todo("DEL", early_end_date="2026-03-04 17:00"),
    ]
)
W2 = snap(
    [
        done(
            "A",
            act_end_date="2026-03-05 17:00",
            target_work_qty="100",
            phys_complete_pct="100",
            complete_pct_type="CP_Phys",
        ),
        active("B", target_work_qty="300", phys_complete_pct="50", complete_pct_type="CP_Phys"),
        todo("C"),
    ],
    data_date="2026-03-09 08:00",
)


def _commitments(c: pd.DataFrame) -> list[tuple[str, str]]:
    return sorted(zip(c["task_code"], c["commitment"], strict=True))


def test_ppc_counts_only_commitments_still_in_the_update():
    c = committed(W1, W2)
    # all four were not started and forecast to start on W1's data date; C finishes after W2's
    assert _commitments(c) == [
        ("A", "Finish"), ("A", "Start"), ("B", "Finish"), ("B", "Start"),
        ("C", "Start"), ("DEL", "Finish"), ("DEL", "Start"),
    ]  # fmt: skip
    finishes = c[c["in_update"] & (c["commitment"] == "Finish")]
    assert finishes["kept"].sum() / len(finishes) == 0.5


@pytest.mark.oracle("standard")
def test_ppc_counts_are_the_kept_commitments_over_those_still_in_the_update():
    """Last Planner PPC: commitments kept / commitments made. Finishes: one kept of two; starts: two kept of
    three; together 3 of 5. The two rows of a task deleted since count nowhere, kept or not."""
    rows = [("Finish", True, True), ("Finish", False, True), ("Finish", True, False),
            ("Start", True, True), ("Start", True, True), ("Start", False, True), ("Start", False, False)]  # fmt: skip
    counts = ppc_counts(pd.DataFrame(rows, columns=["commitment", "kept", "in_update"]))
    assert counts == {
        "finishes_committed": 2,
        "finishes_kept": 1,
        "starts_committed": 3,
        "starts_kept": 2,
        "committed": 5,
        "kept": 3,
        "ppc_start": pytest.approx(200 / 3),
        "ppc_finish": 50.0,
        "ppc_week": 60.0,
    }


@pytest.mark.oracle("standard")
def test_ppc_has_no_percentage_where_nothing_was_committed():
    counts = ppc_counts(pd.DataFrame([("Finish", True, True)], columns=["commitment", "kept", "in_update"]))
    assert (counts["ppc_start"], counts["ppc_finish"], counts["ppc_week"]) == (None, 100.0, 100.0)


def test_ppc_commits_started_and_not_started_work():
    """W-1 in progress (E) and not started (N), both forecast to finish before W's data date:
    both finishes are committed, and N's start. E finished in W, N only started."""
    w1 = snap(
        [
            active("E", act_start_date="2026-03-02 08:00", early_end_date="2026-03-05 17:00"),
            todo("N", early_end_date="2026-03-06 17:00"),
        ]
    )
    w2 = snap(
        [done("E", act_end_date="2026-03-05 17:00"), active("N", act_start_date="2026-03-04 08:00")],
        data_date="2026-03-09 08:00",
    )
    c = committed(w1, w2).set_index(["task_code", "commitment"])
    assert sorted(c.index) == [("E", "Finish"), ("N", "Finish"), ("N", "Start")]
    assert (c.loc[("E", "Finish"), "kept"], c.loc[("N", "Finish"), "kept"]) == (True, False)
    assert c.loc[("N", "Start"), "kept"]
    assert c.loc[("N", "Start"), "actual_date"] == pd.Timestamp("2026-03-04 08:00")
    assert c.loc[("N", "Finish"), "status_now"] == "In progress"


def test_ppc_counts_starts_and_finishes_and_leaves_milestones_out():
    """Week 2026-03-02 -> 2026-03-09. W-1 commits:
    S1, S2 start only (finish after W); SF starts and finishes within the week (two commitments);
    E in progress, finish only; DEL start and finish, then deleted (scope change, not counted);
    LATE nothing (both dates after W). FM and SM are milestones: a milestone repeats its
    predecessor's date, so counting it would add a commitment the week the predecessor ends.
    W: S1 started, S2 slipped, SF started not finished, E finished, both milestones done.
    Finishes kept 1 / 2 (E, not SF): PPC 50 %; starts kept 2 / 3 (S1, SF, not S2): PPC Start
    66.7 %; all commitments 3 / 5 = 60 %."""
    w1 = snap(
        [
            todo("S1", early_start_date="2026-03-03 08:00", early_end_date="2026-03-20 17:00"),
            todo("S2", early_start_date="2026-03-04 08:00", early_end_date="2026-03-20 17:00"),
            todo("SF", early_start_date="2026-03-04 08:00", early_end_date="2026-03-06 17:00"),
            active("E", early_end_date="2026-03-05 17:00"),
            todo("DEL", early_start_date="2026-03-03 08:00", early_end_date="2026-03-05 17:00"),
            todo("LATE", early_start_date="2026-03-10 08:00", early_end_date="2026-03-12 17:00"),
            todo("FM", **FM, early_start_date="2026-03-05 17:00", early_end_date="2026-03-05 17:00"),
            todo("SM", **SM, early_start_date="2026-03-03 08:00", early_end_date="2026-03-03 08:00"),
        ]
    )
    w2 = snap(
        [
            active("S1", act_start_date="2026-03-03 08:00"),
            todo("S2", early_start_date="2026-03-10 08:00", early_end_date="2026-03-24 17:00"),
            active("SF", act_start_date="2026-03-04 08:00"),
            done("E", act_end_date="2026-03-05 17:00"),
            todo("LATE", early_start_date="2026-03-10 08:00", early_end_date="2026-03-12 17:00"),
            done("FM", **FM, act_start_date="2026-03-05 17:00", act_end_date="2026-03-05 17:00"),
            done("SM", **SM, act_start_date="2026-03-03 08:00", act_end_date="2026-03-03 08:00"),
        ],
        data_date="2026-03-09 08:00",
    )
    c = committed(w1, w2)
    assert _commitments(c) == [
        ("DEL", "Finish"), ("DEL", "Start"), ("E", "Finish"), ("S1", "Start"),
        ("S2", "Start"), ("SF", "Finish"), ("SF", "Start"),
    ]  # fmt: skip
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["finishes_kept"], row["finishes_committed"]) == (1, 2)
    assert (row["starts_kept"], row["starts_committed"]) == (2, 3)
    assert (row["kept"], row["committed"], row["ppc_week"]) == (3, 5, 60.0)
    assert (row["ppc_finish"], row["ppc_start"]) == (50.0, pytest.approx(200 / 3))


def test_ppc_series_one_row_per_week():
    s = ppc_series(SnapshotStore([W1, W2]))
    assert len(s) == 1
    row = s.iloc[0]
    # W1 forecast A, B, DEL to finish and A, B, C, DEL to start before W2's data date; DEL is
    # gone (scope change, not a miss). Finishes: A done, B not: 1 / 2, PPC 50 %. Starts: A, B
    # started, C not: 2 / 3, PPC Start 66.7 %. All commitments (1 + 2) / (2 + 3) = 60 %
    assert (row["finishes_kept"], row["finishes_committed"], row["starts_kept"], row["starts_committed"]) == (
        1, 2, 2, 3,
    )  # fmt: skip
    assert (row["committed"], row["kept"], row["ppc_week"]) == (5, 3, 60.0)
    assert (row["ppc_finish"], row["ppc_start"]) == (50.0, pytest.approx(200 / 3))
    assert row["week_start"] == W1.data_date and row["data_date"] == W2.data_date


def test_ppc_notes_a_point_that_spans_a_missing_update():
    """Updates on 03-02, 03-09 and 03-23 (the 03-16 one missing): the second point holds two weeks
    of commitments and says so; the first, seven days, has no note. The counts are unchanged."""
    w1 = snap([todo("A", early_end_date="2026-03-20 17:00")], data_date="2026-03-02 08:00")
    w2 = snap([todo("A", early_end_date="2026-03-20 17:00")], data_date="2026-03-09 08:00")
    w4 = snap([done("A", act_end_date="2026-03-20 17:00")], data_date="2026-03-23 08:00")
    s = ppc_series(SnapshotStore([w1, w2, w4]))
    assert pd.isna(s["note"].iloc[0])
    assert s["note"].iloc[1] == "14 days since the previous update: this point covers more than one week"
    assert (s["finishes_kept"].iloc[1], s["finishes_committed"].iloc[1]) == (1, 1)


def test_ppc_point_without_a_status_date_commits_nothing_and_says_why():
    """The newer file has no data date (no last_recalc_date, no plan_start_date): nothing can
    be due before it, so the point has no commitment and a note instead of a TypeError."""
    w1 = snap([todo("A", early_end_date="2026-03-05 17:00")], data_date="2026-03-02 08:00")
    w2 = snap([todo("A", early_end_date="2026-03-05 17:00")], data_date="", project={"plan_start_date": ""})
    assert w2.data_date is None
    assert committed(w1, w2).empty
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["finishes_committed"], row["starts_committed"], row["committed"]) == (0, 0, 0)
    assert row["ppc_finish"] is None and row["ppc_start"] is None and row["ppc_week"] is None
    assert row["note"] == "no status date in this update: its commitments cannot be read"


def test_ppc_notes_a_previous_update_without_any_planned_date():
    """xerscope definition (docs/formulas.md section 4, 08/11 case 8): an empty planned date falls
    back as the model does (actual, forecast, planned); when no open task of W-1 has any date, the
    point says so. A and B open in W-1 with no start nor finish: 0 committed and the note. With C
    dated beside them, C commits its start and finish and there is no note."""
    undated = dict(early_start_date="", early_end_date="")
    w2 = snap([todo("A"), todo("B"), todo("C")], data_date="2026-03-09 08:00")
    w1 = snap([todo("A", **undated), todo("B", **undated)], data_date="2026-03-02 08:00")
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert row["committed"] == 0
    assert row["note"] == "no start or finish date on any open task of the previous update: nothing could be committed"
    w1_mixed = snap([todo("A", **undated), todo("C", early_end_date="2026-03-06 17:00")], data_date="2026-03-02 08:00")
    row = ppc_series(SnapshotStore([w1_mixed, w2])).iloc[0]
    assert row["committed"] == 2 and pd.isna(row["note"])


def test_ppc_renumbering_found_by_guid_as_by_task_id():
    """08/11 case 3: a renumbered Activity ID counts as deleted + new, with a warning. A (task_id
    10) becomes A2 (task_id 20) with the same GUID: found by GUID, the link the baseline uses
    (task_id alone would miss it). X is new with its own GUID and task_id: not a renumbering."""
    w1 = snap([todo("A", task_id="10", guid="{G1}")], data_date="2026-03-02 08:00")
    w2 = snap(
        [todo("X", task_id="30", guid="{G3}"), todo("A2", task_id="20", guid="{G1}")], data_date="2026-03-09 08:00"
    )
    assert renumbered_by_guid_or_task_id(w1, w2).values.tolist() == [["A", "A2"]]
    note = ppc_series(SnapshotStore([w1, w2])).iloc[0]["note"]
    assert note == "1 Activity ID(s) changed since W-1, counted as deleted + new: A → A2"


@pytest.mark.oracle("property")
def test_ppc_renumbering_reads_the_task_id_only_where_the_guid_does_not_answer():
    """task_ids swapped between two tasks the GUIDs link: two pairs, not four. Two tasks of one task_id with
    different GUIDs are not one task. With a GUID on one side or none, the task_id still links them."""
    day, week = "2026-03-02 08:00", "2026-03-09 08:00"
    w1 = snap([todo("A", task_id="10", guid="{G1}"), todo("B", task_id="20", guid="{G2}")], data_date=day)
    w2 = snap([todo("A2", task_id="20", guid="{G1}"), todo("B2", task_id="10", guid="{G2}")], data_date=week)
    assert renumbered_by_guid_or_task_id(w1, w2).values.tolist() == [["A", "A2"], ["B", "B2"]]
    old, new = todo("OLD", task_id="5", guid="{G1}"), todo("NEW", task_id="5", guid="{G2}")
    assert renumbered_by_guid_or_task_id(snap([old], data_date=day), snap([new], data_date=week)).empty
    for before, after in (("", ""), ("{G1}", ""), ("", "{G2}")):
        pair = renumbered_by_guid_or_task_id(
            snap([{**old, "guid": before}], data_date=day), snap([{**new, "guid": after}], data_date=week)
        )
        assert pair.values.tolist() == [["OLD", "NEW"]], (before, after)


def test_ppc_regular_weekly_series_has_no_note():
    dates = ["2026-03-02 08:00", "2026-03-09 08:00", "2026-03-16 08:00"]
    s = ppc_series(SnapshotStore([snap([todo("A")], data_date=d) for d in dates]))
    assert s["note"].isna().all()


def test_ppc_week_at_another_hour_has_no_note():
    """Monday 08:00 to the next Monday 17:00: seven calendar days, one week."""
    dates = ["2026-03-02 08:00", "2026-03-09 17:00"]
    s = ppc_series(SnapshotStore([snap([todo("A")], data_date=d) for d in dates]))
    assert s["note"].isna().all()


def _kept(c: pd.DataFrame) -> dict[tuple[str, str], bool]:
    rows = zip(c["task_code"], c["commitment"], c["kept"], strict=True)
    return {(code, kind): bool(kept) for code, kind, kept in rows}


def test_ppc_start_actual_on_the_status_date_is_kept_and_a_minute_after_is_missed():
    """docs/formulas.md section 4. W-1 (Mon 2 Mar 08:00) plans AT and MIN to start Fri 6 Mar and ON to start
    Mon 9 Mar 08:00, W's data date: ON had no working time in the week, so AT and MIN alone are committed. W:
    AT actual start 09 Mar 08:00, on the data date: kept; MIN 08:01, a minute after: missed. Finishes (Fri 13)
    are after W. PPC Start 1 / 2 = 50 %; PPC Finish n/a; PPC W/W-1 (1 + 0) / (2 + 0) = 50 %."""
    plan = dict(early_start_date="2026-03-06 08:00", early_end_date="2026-03-13 17:00")
    on = todo("ON", early_start_date="2026-03-09 08:00", early_end_date="2026-03-13 17:00")
    w1 = snap([todo("AT", **plan), todo("MIN", **plan), on])
    w2 = snap(
        [active("AT", act_start_date="2026-03-09 08:00"), active("MIN", act_start_date="2026-03-09 08:01"), on],
        data_date="2026-03-09 08:00",
    )
    assert _kept(committed(w1, w2)) == {("AT", "Start"): True, ("MIN", "Start"): False}
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["starts_kept"], row["starts_committed"], row["ppc_start"]) == (1, 2, 50.0)
    assert (row["finishes_committed"], row["ppc_finish"]) == (0, None)
    assert row["ppc_week"] == 50.0


def test_ppc_finish_on_the_status_date_is_committed_and_an_actual_a_minute_after_is_missed():
    """xerscope definition (docs/formulas.md section 4): "PPC Finish = same for finishes (planned
    finish on or before W's data date in W-1, not finished in W-1; kept = finished at W's data
    date)." Status dates Fri 27 Feb 17:00 and Fri 6 Mar 17:00. In progress at W-1: F0 and F1
    planned to finish Fri 6 Mar 17:00, W's data date: committed; F2 Mon 9 Mar: not. W: F0
    actual finish 17:00: kept; F1 17:01, a minute after: missed. No start is due (all three
    started). PPC Finish 1 / 2 = 50 %; PPC Start n/a; PPC W/W-1 1 / 2 = 50 %."""
    started = "2026-02-23 08:00"
    w1 = snap(
        [
            active("F0", act_start_date=started, early_end_date="2026-03-06 17:00"),
            active("F1", act_start_date=started, early_end_date="2026-03-06 17:00"),
            active("F2", act_start_date=started, early_end_date="2026-03-09 17:00"),
        ],
        data_date="2026-02-27 17:00",
    )
    w2 = snap(
        [
            done("F0", act_start_date=started, act_end_date="2026-03-06 17:00"),
            done("F1", act_start_date=started, act_end_date="2026-03-06 17:01"),
            active("F2", act_start_date=started, early_end_date="2026-03-09 17:00"),
        ],
        data_date="2026-03-06 17:00",
    )
    assert _kept(committed(w1, w2)) == {("F0", "Finish"): True, ("F1", "Finish"): False}
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["finishes_kept"], row["finishes_committed"], row["ppc_finish"]) == (1, 2, 50.0)
    assert (row["starts_committed"], row["ppc_start"]) == (0, None)
    assert row["ppc_week"] == 50.0


def test_ppc_commitment_deleted_in_w_is_a_scope_change_not_a_miss():
    """xerscope definition (docs/formulas.md section 4): "An activity committed in W-1 and deleted
    in W: report as scope change, not missed." W-1 commits GO and K to start and finish within the
    week; W: K complete, GO deleted. GO is listed (status "deleted", not in the update) and left
    out of every count: PPC Start 1 / 1, PPC Finish 1 / 1, PPC W/W-1 2 / 2 = 100 % (50 % if GO
    counted as missed)."""
    plan = dict(early_start_date="2026-03-03 08:00", early_end_date="2026-03-05 17:00")
    w1 = snap([todo("GO", **plan), todo("K", **plan)])
    w2 = snap(
        [done("K", act_start_date="2026-03-03 08:00", act_end_date="2026-03-05 17:00")],
        data_date="2026-03-09 08:00",
    )
    gone = committed(w1, w2).set_index(["task_code", "commitment"]).loc["GO"]
    assert sorted(gone.index) == ["Finish", "Start"]
    assert (gone["status_now"] == "deleted").all() and not gone["in_update"].any()
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["starts_kept"], row["starts_committed"], row["finishes_kept"], row["finishes_committed"]) == (
        1, 1, 1, 1,
    )  # fmt: skip
    assert (row["ppc_start"], row["ppc_finish"], row["ppc_week"]) == (100.0, 100.0, 100.0)


def test_ppc_week_without_commitment_is_none_not_zero():
    """xerscope definition (docs/formulas.md section 4): "A week with no commitment: n/a, not 0."
    W-1 plans LATER to start Mon 16 Mar, after W's data date (Mon 9 Mar): nothing is committed,
    so the three PPC are none, not 0 %."""
    later = dict(early_start_date="2026-03-16 08:00", early_end_date="2026-03-20 17:00")
    w1 = snap([todo("LATER", **later)])
    w2 = snap([todo("LATER", **later)], data_date="2026-03-09 08:00")
    assert committed(w1, w2).empty
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["committed"], row["kept"]) == (0, 0)
    assert row["ppc_start"] is None and row["ppc_finish"] is None and row["ppc_week"] is None


def test_ppc_leaves_milestones_out_of_starts_and_finishes():
    """xerscope definition (docs/formulas.md section 4): population as before the three-indicator
    definition, milestones and LOE left out. W-1 plans T (task), SM (start milestone, Tue 08:00)
    and FM (finish milestone, Thu 17:00) within the week; W: all three done. Only T commits: PPC
    Start 1 / 1, PPC Finish 1 / 1 (3 / 3 for each if the milestones counted)."""
    w1 = snap(
        [
            todo("T", early_start_date="2026-03-03 08:00", early_end_date="2026-03-05 17:00"),
            todo("SM", **SM, early_start_date="2026-03-03 08:00", early_end_date="2026-03-03 08:00"),
            todo("FM", **FM, early_start_date="2026-03-05 17:00", early_end_date="2026-03-05 17:00"),
        ]
    )
    w2 = snap(
        [
            done("T", act_start_date="2026-03-03 08:00", act_end_date="2026-03-05 17:00"),
            done("SM", **SM, act_start_date="2026-03-03 08:00", act_end_date="2026-03-03 08:00"),
            done("FM", **FM, act_start_date="2026-03-05 17:00", act_end_date="2026-03-05 17:00"),
        ],
        data_date="2026-03-09 08:00",
    )
    assert _kept(committed(w1, w2)) == {("T", "Start"): True, ("T", "Finish"): True}
    row = ppc_series(SnapshotStore([w1, w2])).iloc[0]
    assert (row["starts_committed"], row["finishes_committed"], row["committed"]) == (1, 1, 2)


# --- start and finish variances vs W-1 and W-2 ---------------------------------------------------


def _dates(start: str, finish: str, **kw) -> dict:
    return dict(early_start_date=start, early_end_date=finish, **kw)


# Three updates, a week apart. Fri 3 Apr 2026 is a holiday on C8 (Mon-Fri 8 h), not on C7D
# (7 days, 08:00-16:00). H (C8) and S7 (C7D) slip the same way; E is new in W-1 and moves earlier
# in W; SMS / FMS are start / finish milestones; N is new in W.
VAR_W2 = snap(
    [
        todo("H", **_dates("2026-03-30 08:00", "2026-04-01 17:00")),
        todo("S7", clndr_id="C7D", **_dates("2026-03-30 08:00", "2026-04-01 16:00")),
        todo("SMS", **SM, **_dates("2026-03-31 08:00", "2026-03-31 08:00")),
        todo("FMS", **FM, **_dates("2026-04-02 17:00", "2026-04-02 17:00")),
    ],
    data_date="2026-03-16 08:00",
)
VAR_W1 = snap(
    [
        todo("H", **_dates("2026-03-31 08:00", "2026-04-02 17:00")),
        todo("S7", clndr_id="C7D", **_dates("2026-03-31 08:00", "2026-04-02 16:00")),
        todo("E", **_dates("2026-04-06 08:00", "2026-04-08 17:00")),
        todo("SMS", **SM, **_dates("2026-03-31 08:00", "2026-03-31 08:00")),
        todo("FMS", **FM, **_dates("2026-04-02 17:00", "2026-04-02 17:00")),
    ],
    data_date="2026-03-23 08:00",
)
VAR_W = snap(
    [
        todo("H", **_dates("2026-04-02 08:00", "2026-04-06 17:00")),
        todo("S7", clndr_id="C7D", **_dates("2026-04-02 08:00", "2026-04-06 16:00")),
        todo("E", **_dates("2026-04-06 08:00", "2026-04-07 17:00")),
        todo("SMS", **SM, **_dates("2026-04-02 08:00", "2026-04-02 08:00")),
        todo("FMS", **FM, **_dates("2026-04-06 17:00", "2026-04-06 17:00")),
        todo("N", **_dates("2026-04-06 08:00", "2026-04-10 17:00")),
    ],
    data_date="2026-03-30 08:00",
)


def _variances(index: int) -> pd.DataFrame:
    return date_variances(SnapshotStore([VAR_W2, VAR_W1, VAR_W]), index).set_index("task_code")[VARIANCE_COLUMNS]


def test_variances_count_working_days_of_the_activity_calendar_holiday_included():
    """xerscope definition (docs/formulas.md section 4): "for each activity, four columns (start W-1,
    finish W-1, start W-2, finish W-2) in working days of the activity's calendar, sign NEGATIVE = late
    (reference − current)." H on C8: start Tue 31 Mar (W-1) / Mon 30 Mar (W-2) -> Thu 2 Apr: -2 / -3
    wd. Finish Thu 2 Apr 17:00 (W-1) -> Mon 6 Apr 17:00: Fri 3 Apr is a holiday, so -1 wd (4
    calendar days); from Wed 1 Apr (W-2): Thu + Mon = -2 wd. S7 has the same moves on C7D, which
    works Fri to Sun: finish -4 wd vs W-1 and -5 wd vs W-2, starts -2 / -3 as on C8."""
    v = _variances(2)
    assert v.loc["H"].tolist() == [-2, -1, -3, -2]
    assert v.loc["S7"].tolist() == [-2, -4, -3, -5]


def test_variance_sign_is_reference_minus_current():
    """xerscope definition (docs/formulas.md section 4): "sign NEGATIVE = late (reference − current)".
    E finishes Wed 8 Apr in W-1 and Tue 7 Apr in W: one working day earlier, +1; its start does not
    move: 0, not blank. H is later in W than in W-1: negative (test above)."""
    e = _variances(2).loc["E"]
    assert (e["start_var_w1"], e["finish_var_w1"]) == (0, 1)


def test_variance_missing_reference_is_blank_not_zero():
    """xerscope definition (docs/formulas.md section 4): "Missing date → blank, not 0." E is not in
    W-2: its two W-2 columns are blank; N is only in W: all four blank. Read at W-1 (index 1) there
    is no W-2: every W-2 column blank, and H moved Mon 30 -> Tue 31 Mar (start) and Wed 1 -> Thu 2
    Apr (finish): -1 wd each. The first update has nothing to compare with: all blank."""
    v = _variances(2)
    assert v.loc["E", ["start_var_w2", "finish_var_w2"]].isna().all()
    assert v.loc["N"].isna().all()
    at_w1 = _variances(1)
    assert at_w1[["start_var_w2", "finish_var_w2"]].isna().all().all()
    assert (at_w1.loc["H", "start_var_w1"], at_w1.loc["H", "finish_var_w1"]) == (-1, -1)
    assert _variances(0).isna().all().all()


def test_variance_of_a_milestone_has_only_its_own_end():
    """xerscope definition (docs/formulas.md section 4): "A milestone has only the relevant end."
    SMS (start milestone) Tue 31 Mar -> Thu 2 Apr: start -2 wd vs W-1 and W-2, finish blank. FMS
    (finish milestone) Thu 2 Apr 17:00 -> Mon 6 Apr 17:00 across the C8 holiday: finish -1 wd vs W-1
    and W-2, start blank."""
    v = _variances(2)
    assert v.loc["SMS", ["start_var_w1", "start_var_w2"]].tolist() == [-2, -2]
    assert v.loc["SMS", ["finish_var_w1", "finish_var_w2"]].isna().all()
    assert v.loc["FMS", ["finish_var_w1", "finish_var_w2"]].tolist() == [-1, -1]
    assert v.loc["FMS", ["start_var_w1", "start_var_w2"]].isna().all()


def test_evm_series_one_point_per_update_against_one_baseline():
    from xerscope.store import SnapshotStore

    bl = Baseline.from_snapshot(W1)
    s = evm_series(SnapshotStore([W1, W2]), bl)
    assert list(s["data_date"]) == [W1.data_date, W2.data_date]
    assert s["bac_hr"].nunique() == 1  # the baseline does not move
    assert s["ev_hr"].iloc[0] == 0 and s["ev_hr"].iloc[1] == 100 + 150  # A done (100 h), B half (300 h)


def test_forecast_curve_starts_at_ac_and_ends_at_eac():
    # 80 h remaining on A over 2026-03-02 08:00 -> 03-13 17:00 (10 working days), 20 h spent:
    # AC at the data date, then one row per midnight, 8 h per working day on top of AC, ending at AC + 80
    s = snap(
        [
            active(
                "A",
                early_start_date="2026-03-02 08:00",
                early_end_date="2026-03-13 17:00",
                target_work_qty="100",
                act_work_qty="20",
                remain_work_qty="80",
            )
        ],
        data_date="2026-03-02 08:00",
    )
    c = forecast_curve(s)
    assert c["date"].is_monotonic_increasing and c["date"].iloc[0] == s.data_date
    assert c["fc_cum_hr"].iloc[0] == pytest.approx(20)
    assert c["fc_cum_hr"].iloc[-1] == pytest.approx(100)
    by_day = c.set_index("date")["fc_cum_hr"].rename(index=str)
    assert by_day["2026-03-03 00:00:00"] == pytest.approx(28)  # end of the first working day
    assert by_day["2026-03-08 00:00:00"] == by_day["2026-03-07 00:00:00"]  # Saturday: nothing spread


@pytest.mark.oracle("p6")
def test_the_forecast_curve_spreads_started_work_from_its_remaining_early_start():
    """P6 dates the remaining work from the Remaining Early Start (TASK.restart_date). A started task has
    40 h left from Mon 16 to Fri 20 March, 8 h a day, after 40 h spent; status Mon 2 March. The curve holds
    40 h until the restart, then 64 h at Thursday 19 March 00:00 (three days) and 80 h at the end."""
    task = active(
        "A",
        restart_date="2026-03-16 08:00",
        reend_date="2026-03-20 17:00",
        target_work_qty="80",
        act_work_qty="40",
        remain_work_qty="40",
    )
    curve = forecast_curve(snap([task], data_date="2026-03-02 08:00")).set_index("date")["fc_cum_hr"]
    days = [pd.Timestamp(day) for day in ("2026-03-07", "2026-03-14", "2026-03-19", "2026-03-21")]
    assert curve[days].tolist() == pytest.approx([40, 40, 64, 80])


def _zones(short_names: dict, parents: dict) -> list[dict]:
    """PROJWBS rows: the project node W0, then the elements of ``short_names`` under ``parents``."""
    node = dict(proj_id="1", wbs_name="Zone", seq_num="0", proj_node_flag="N")
    project = node | dict(wbs_id="W0", parent_wbs_id="", wbs_short_name="T", proj_node_flag="Y")
    rows = [
        node | dict(wbs_id=key, parent_wbs_id=parents[key], wbs_short_name=name) for key, name in short_names.items()
    ]
    return [project, *rows]


@pytest.mark.oracle("property")
def test_a_wbs_element_given_a_new_code_is_one_change_and_moves_no_activity():
    """Z1 holds B (element Z11) and C, its own; A moves from Z2 to Z1. Z1 is re-coded ZONE1: one row for the
    element, none for its descendant or their activities, and A is still listed as moved."""
    parents = {"1": "W0", "11": "1", "2": "W0"}
    tasks = [todo("A", wbs_id="2"), todo("B", wbs_id="11"), todo("C", wbs_id="1")]
    old = snap(tasks, wbs=_zones({"1": "Z1", "11": "L1", "2": "Z2"}, parents))
    new = snap([todo("A", wbs_id="1"), *tasks[1:]], wbs=_zones({"1": "ZONE1", "11": "L1", "2": "Z2"}, parents))
    log = changelog(old, new)
    rows = log[log["category"] == "Tasks"][["change", "task_code", "before", "after"]].to_numpy().tolist()
    assert rows == [["WBS code changed", "", "Z1", "ZONE1"], ["moved to another WBS", "A", "Z2", "ZONE1"]]


@pytest.mark.oracle("property")
def test_a_wbs_element_put_under_another_parent_still_moves_its_activities():
    names = {"1": "Z1", "11": "L1", "2": "Z2"}
    old = snap([todo("B", wbs_id="11")], wbs=_zones(names, {"1": "W0", "11": "1", "2": "W0"}))
    new = snap([todo("B", wbs_id="11")], wbs=_zones(names, {"1": "W0", "11": "2", "2": "W0"}))
    log = changelog(old, new)
    rows = log[log["category"] == "Tasks"][["change", "task_code", "before", "after"]].to_numpy().tolist()
    assert rows == [["moved to another WBS", "B", "Z1.L1", "Z2.L1"]]


def test_progress_delta_weighted_by_hours():
    d = progress_delta(W1, W2).set_index("task_code")
    assert d.loc["A", "pct_delta"] == 100 and d.loc["B", "pct_delta"] == 50
    assert d.loc["B", "earned_hr_week"] == 150
    total = rollup_delta(progress_delta(W1, W2)).set_index("wbs_l1").loc["Project"]
    assert total["progress_pts"] == pytest.approx(100 * 250 / 400)  # not the plain average 75


# --- WBS -------------------------------------------------------------------------------------------

WBS = [
    {
        "wbs_id": "W0",
        "proj_id": "1",
        "parent_wbs_id": "",
        "proj_node_flag": "Y",
        "wbs_short_name": "T",
        "wbs_name": "Project",
        "seq_num": "0",
    },
    {
        "wbs_id": "W1",
        "proj_id": "1",
        "parent_wbs_id": "W0",
        "proj_node_flag": "N",
        "wbs_short_name": "E",
        "wbs_name": "Eng",
        "seq_num": "1",
    },
    {
        "wbs_id": "W11",
        "proj_id": "1",
        "parent_wbs_id": "W1",
        "proj_node_flag": "N",
        "wbs_short_name": "D",
        "wbs_name": "Design",
        "seq_num": "1",
    },
    {
        "wbs_id": "W2",
        "proj_id": "1",
        "parent_wbs_id": "W0",
        "proj_node_flag": "N",
        "wbs_short_name": "C",
        "wbs_name": "Civil",
        "seq_num": "2",
    },
]


def test_wbs_rollup_hours_weighting_and_tree():
    s = snap(
        [
            done("A", wbs_id="W11", target_work_qty="100", phys_complete_pct="100", complete_pct_type="CP_Phys"),
            todo("B", wbs_id="W1", target_work_qty="300"),
            todo("C", wbs_id="W2", target_drtn_hr_cnt="80"),
            active("D", wbs_id="W2", target_drtn_hr_cnt="240", remain_drtn_hr_cnt="120"),
        ],
        wbs=WBS,
    )
    r = rollup(s).set_index("wbs_id")
    assert r.loc["W11", "wbs_code"] == "E.D" and r.loc["W11", "depth"] == 2
    assert r.loc["W1", "activities"] == 2  # B plus A from the child node
    assert r.loc["W1", "pct_complete"] == pytest.approx(25)  # 100 h done of 400 h
    assert r.loc["W2", "weight"] == "duration"  # no hours: (0 x 10 + 50 x 30) / 40
    assert r.loc["W2", "pct_complete"] == pytest.approx(37.5)
    assert r.loc[ROOT, "activities"] == 4
    assert subtree_ids(rollup(s), "W1") == {"W1", "W11"}
    # label: the node's name at the top, else the last segment of its WBS code, a dot, then its name
    assert r.loc[ROOT, "label"] == "Project"
    assert r.loc["W1", "label"] == "E · Eng"
    assert r.loc["W2", "label"] == "C · Civil"
    assert r.loc["W11", "label"] == "D · Design"  # "E.D" shows as "D", not the whole code


@pytest.mark.oracle("characterization")
def test_wbs_rollup_counts_open_critical_activities_and_takes_the_lowest_float():
    """critical = open activities whose total float is within the critical threshold (0 days by default);
    min_float_d = lowest total float of the node, in working days. By hand, 8 h days:
    W1: X 0 h float (0 d, critical), Y 16 h (2 d); W2: Z 40 h (5 d), K complete (no float, never critical).
    W1 -> critical 1, min float 0; W2 -> critical 0, min float 5; project -> critical 1, min float 0."""
    s = snap(
        [
            todo("X", wbs_id="W1", total_float_hr_cnt="0"),
            todo("Y", wbs_id="W1", total_float_hr_cnt="16"),
            todo("Z", wbs_id="W2", total_float_hr_cnt="40"),
            done("K", wbs_id="W2"),
        ],
        wbs=WBS,
    )
    r = rollup(s).set_index("wbs_id")
    assert r.loc["W1", ["critical", "min_float_d"]].tolist() == [1, 0]
    assert r.loc["W2", ["critical", "min_float_d"]].tolist() == [0, 5]
    assert r.loc[ROOT, ["critical", "min_float_d"]].tolist() == [1, 0]


@pytest.mark.oracle("characterization")
def test_rollup_delta_counts_only_activities_whose_percent_went_up():
    """activities_progressed counts a positive % delta only. A goes 0 -> 100 % (progressed), B goes from
    50 % physical to 30 % (-20 points, not progress). By hand: 1 progressed, not 2."""
    w1 = snap(
        [
            todo("A", target_work_qty="100"),
            active("B", target_work_qty="100", phys_complete_pct="50", complete_pct_type="CP_Phys"),
        ]
    )
    w2 = snap(
        [
            done("A", target_work_qty="100", phys_complete_pct="100", complete_pct_type="CP_Phys"),
            active("B", target_work_qty="100", phys_complete_pct="30", complete_pct_type="CP_Phys"),
        ],
        data_date="2026-03-09 08:00",
    )
    total = rollup_delta(progress_delta(w1, w2)).set_index("wbs_l1").loc["Project"]
    assert total["activities_progressed"] == 1


CIVIL = [
    {
        "wbs_id": "10",
        "proj_id": "1",
        "parent_wbs_id": "",
        "wbs_short_name": "T",
        "wbs_name": "P",
        "proj_node_flag": "Y",
        "seq_num": "0",
    },
    {
        "wbs_id": "11",
        "proj_id": "1",
        "parent_wbs_id": "10",
        "wbs_short_name": "CIV",
        "wbs_name": "Civil",
        "seq_num": "1",
    },
]


@pytest.mark.parametrize("a_now, variance", [("2026-03-13 17:00", 0.0), ("2026-03-16 17:00", -1.0)])
def test_wbs_finish_variance_compares_the_baselined_activities_only(a_now, variance):
    """A is in the baseline (finish Fri 13 March), NEW was added after it (finish Fri 10 April).
    The node's finish against its baseline finish is read on A only: 0 wd while A holds, -1 wd
    when A moves to Mon 16 March (baseline finish minus finish: one working day lost reads -1,
    and no move reads 0.0, never -0.0). Reading the node's finish over every activity gave
    13 March -> 10 April = 20 weekdays less Good Friday (3 April, a C8 holiday) = 19 wd."""
    baseline = snap([todo("A", wbs_id="11", early_end_date="2026-03-13 17:00")], wbs=CIVIL)
    now = snap(
        [todo("A", wbs_id="11", early_end_date=a_now), todo("NEW", wbs_id="11", early_end_date="2026-04-10 17:00")],
        wbs=CIVIL,
    )
    node = rollup(now, Baseline.from_snapshot(baseline)).set_index("wbs_id").loc["11"]
    assert node["finish"] == pd.Timestamp("2026-04-10 17:00")  # the bar still ends with NEW
    assert node["finish_variance_wd"] == variance and str(node["finish_variance_wd"]) == str(variance)
    assert node["outside_bl"] == 1


# --- milestone trend -----------------------------------------------------------------------------


def test_milestone_slip_in_working_days(tmp_path):
    ms = dict(task_type="TT_FinMile", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0")
    for i, (dd, end) in enumerate([("2026-03-02 08:00", "2026-04-10 17:00"), ("2026-03-09 08:00", "2026-04-14 17:00")]):
        (tmp_path / f"w{i}.xer").write_text(
            __import__("xerkit").xer_text([todo("M1", early_end_date=end, **ms)], data_date=dd), encoding="utf-8"
        )
    store = SnapshotStore.from_folder(tmp_path)
    s = milestone_slips(milestone_trend(store), store).set_index("task_code").loc["M1"]
    assert s["slip_wd"] == -2  # Fri 10 -> Tue 14 April = Mon + Tue, later: negative


def test_mta_drops_a_milestone_complete_before_the_data_date(tmp_path):
    """An update hides a milestone only if it is complete and its date is before that update's
    data date; every other update keeps it, even after a completion."""
    ms = dict(task_type="TT_FinMile", target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0")
    weeks = {  # data date: tasks
        "2026-03-02 08:00": [todo("M1", early_end_date="2026-03-12 17:00", **ms), done("M0", **ms)],
        # M1 reached on 12 March; M3 marked complete on a date after this data date
        "2026-03-16 08:00": [
            done("M1", act_end_date="2026-03-12 17:00", **ms),
            done("M0", **ms),
            done("M3", act_end_date="2026-03-20 17:00", **ms),
        ],
        # M1 reopened: open again, kept
        "2026-03-23 08:00": [todo("M1", early_end_date="2026-03-27 17:00", **ms), done("M0", **ms)],
    }
    for i, (dd, tasks) in enumerate(weeks.items()):
        rows = [*tasks, todo("M2", early_end_date="2026-05-29 17:00", **ms)]
        (tmp_path / f"w{i}.xer").write_text(__import__("xerkit").xer_text(rows, data_date=dd), encoding="utf-8")
    store = SnapshotStore.from_folder(tmp_path)
    plotted = plotted_trend(milestone_trend(store))
    assert len(plotted) == len(milestone_trend(store))  # hidden updates are blanked, not dropped
    shown = plotted.dropna(subset=["forecast"])
    kept = shown.groupby("task_code")["data_date"].apply(lambda d: [x.strftime("%m-%d") for x in d]).to_dict()
    assert kept == {"M1": ["03-02", "03-23"], "M2": ["03-02", "03-16", "03-23"], "M3": ["03-16"]}  # M0 never
    assert milestone_codes(store, open_only=True) == ["M1", "M2"]
    s = milestone_slips(milestone_trend(store), store).set_index("task_code")
    assert s.loc["M1", "updates"] == 3  # the table keeps every update


@pytest.mark.oracle("characterization")
def test_plotted_trend_hides_a_completion_strictly_before_the_data_date_and_keeps_one_on_it():
    """Boundary of "complete before its data date" (plotted_trend docstring): data date 2026-03-16 08:00.
    A milestone completed at 07:59 is hidden, one completed at 08:00 is kept (08:00 is not before 08:00),
    one still open is kept."""
    data_date = pd.Timestamp("2026-03-16 08:00")
    trend = pd.DataFrame(
        {
            "task_code": ["BEFORE", "ON", "OPEN"],
            "is_complete": [True, True, False],
            "forecast": pd.to_datetime(["2026-03-16 07:59", "2026-03-16 08:00", "2026-03-10 08:00"]),
            "data_date": [data_date] * 3,
        }
    )
    plotted = plotted_trend(trend).set_index("task_code")["forecast"]
    assert plotted["BEFORE"] is pd.NaT
    assert plotted["ON"] == pd.Timestamp("2026-03-16 08:00")
    assert plotted["OPEN"] == pd.Timestamp("2026-03-10 08:00")


def test_mta_marks_a_deleted_milestone_and_leaves_it_out_of_the_open_ones():
    """M1 moves Fri 10 -> Fri 17 April in the second update and is deleted in the third. It
    is not open: it is deleted, as the changelog says. Its last move (-5 wd) dates from two
    updates back, not from the last one: the last update has no move for it. M2 holds."""
    weeks = {
        "2026-03-02 08:00": [todo("M1", early_end_date="2026-04-10 17:00", **FM)],
        "2026-03-09 08:00": [todo("M1", early_end_date="2026-04-17 17:00", **FM)],
        "2026-03-16 08:00": [],
    }
    updates = [
        snap([*tasks, todo("M2", early_end_date="2026-04-10 17:00", **FM)], data_date=dd) for dd, tasks in weeks.items()
    ]
    store = SnapshotStore(updates)
    s = milestone_slips(milestone_trend(store), store).set_index("task_code")
    assert s["deleted"].to_dict() == {"M1": True, "M2": False}
    assert s.loc["M1", "slip_wd"] == -5  # 10 -> 17 April while it existed, later: negative
    assert pd.isna(s.loc["M1", "last_week_wd"])
    assert s.loc["M2", "last_week_wd"] == 0 and str(s.loc["M2", "last_week_wd"]) == "0.0"  # never -0.0
    assert milestone_codes(store, open_only=True) == ["M2"]
    assert milestone_codes(store) == ["M2", "M1"]  # the trend still draws its history


@pytest.mark.oracle("property")
def test_a_milestone_absent_from_the_update_before_has_no_last_move():
    """M1 is forecast Fri 10 April, absent from the second update, forecast Wed 15 April in the third: 3 wd
    later than at first; the update before the last has no forecast to measure a last move from. N, new in
    the last update, has not moved."""
    m1 = [todo("M1", early_end_date=end, **FM) for end in ("2026-04-10 17:00", "2026-04-15 17:00")]
    new = todo("N", early_end_date="2026-04-10 17:00", **FM)
    updates = {"2026-03-02 08:00": [m1[0]], "2026-03-09 08:00": [], "2026-03-16 08:00": [m1[1], new]}
    store = SnapshotStore([snap([*tasks, todo("T")], data_date=date) for date, tasks in updates.items()])
    slips = milestone_slips(milestone_trend(store), store).set_index("task_code")
    assert slips.loc["M1", "slip_wd"] == -3 and pd.isna(slips.loc["M1", "last_week_wd"])
    assert slips.loc["N", "last_week_wd"] == 0


@pytest.mark.oracle("property")
def test_hours_earned_without_a_baseline_use_the_unrounded_percent_complete():
    """30,000 h a third done by duration (240 h, 160 h left) earn 10,000 h, not 30,000 x 33.33 % = 9,999 h:
    the figure a baseline of the same budgets gives."""
    task = dict(target_work_qty="30000", target_drtn_hr_cnt="240", complete_pct_type="CP_Drtn")
    before = snap([todo("A", remain_drtn_hr_cnt="240", **task)], data_date="2026-03-02 08:00")
    after = snap([active("A", remain_drtn_hr_cnt="160", **task)], data_date="2026-03-09 08:00")
    delta = progress_delta(before, after).set_index("task_code").loc["A"]
    assert delta["earned_hr_week"] == pytest.approx(10000, abs=1e-6)
    assert delta["pct_delta"] == 33.33
    with_baseline = progress_delta(before, after, Baseline.from_snapshot(before)).set_index("task_code").loc["A"]
    assert with_baseline["earned_hr_week"] == pytest.approx(delta["earned_hr_week"])


def test_changelog_lists_assignment_changes():
    res = [
        {"rsrc_id": "R1", "rsrc_short_name": "CRANE", "rsrc_type": "RT_Equip", "clndr_id": "C8"},
        {"rsrc_id": "R2", "rsrc_short_name": "FITTER", "rsrc_type": "RT_Labor", "clndr_id": "C8"},
    ]
    w1 = snap(
        [todo("A"), todo("B")],
        resources=res,
        assign=[
            {"task_code": "A", "rsrc_id": "R1", "target_qty": "40"},
            {"task_code": "B", "rsrc_id": "R2", "target_qty": "80"},
        ],
    )
    w2 = snap(
        [todo("A"), todo("B")],
        resources=res,
        assign=[
            {"task_code": "A", "rsrc_id": "R1", "target_qty": "60"},
            {"task_code": "A", "rsrc_id": "R2", "target_qty": "16"},
        ],
    )
    log = changelog(w1, w2)
    r = log[log["category"] == "Resources"].set_index(["task_code", "change"])
    assert r.loc[("A", "budgeted units changed"), "delta"] == 20
    assert r.loc[("A", "resource assigned"), "field"] == "assignment FITTER"
    assert r.loc[("B", "resource removed"), "field"] == "assignment FITTER"


@pytest.mark.oracle("characterization")
def test_changelog_labels_a_role_assignment_with_the_word_role():
    # A role assigned without a resource (rsrc_id empty, role_id set) is named after its role id here, and the
    # label carries the "role " prefix so a role and a resource of the same name stay apart (changelog/resources.py).
    w1 = snap([todo("A")], assign=[{"task_code": "A", "rsrc_id": "", "role_id": "RL1", "target_qty": "8"}])
    w2 = snap([todo("A")], assign=[])
    log = changelog(w1, w2)
    r = log[log["category"] == "Resources"].set_index(["task_code", "change"])
    assert r.loc[("A", "resource removed"), "field"] == "assignment role RL1"


def test_progress_delta_with_a_baseline_adds_up_to_ev():
    bl = Baseline.from_snapshot(W1)
    d = progress_delta(W1, W2, bl).set_index("task_code")
    assert d.loc["B", "earned_hr_week"] == 150  # BL 300 h x 50 points
    assert d["earned_hr_week"].sum() == ev_point(W2, bl).ev_hr - ev_point(W1, bl).ev_hr
    assert d.loc["DEL", "status"] == "deleted" and d.loc["DEL", "earned_hr_week"] == 0  # no progress to give back


def test_progress_delta_gives_back_the_hours_of_a_deleted_activity():
    # W1: D half done (50 of 100 h earned). W2: D is gone. The week's earned hours are -50,
    # the change in EV; a frame built from W2 alone would say 0.
    w1 = snap(
        [active("D", target_work_qty="100", phys_complete_pct="50", complete_pct_type="CP_Phys"), todo("K")],
        data_date="2026-03-02 08:00",
    )
    w2 = snap([todo("K")], data_date="2026-03-09 08:00")
    bl = Baseline.from_snapshot(w1)
    d = progress_delta(w1, w2, bl).set_index("task_code")
    assert d.loc["D", "deleted"] and d.loc["D", "earned_hr_week"] == -50
    assert d["earned_hr_week"].sum() == ev_point(w2, bl).ev_hr - ev_point(w1, bl).ev_hr == -50
    # without a baseline the same, on W1's budget hours
    assert progress_delta(w1, w2).set_index("task_code").loc["D", "earned_hr_week"] == -50


def test_progress_delta_reads_a_baseline_without_hours_as_no_baseline():
    """A is budgeted 100 h in both updates and gains 50 points of physical % complete. The
    baseline holds A with no labour hours (BAC 0 h): weighted by it, the week would earn
    0 h x 50 % = 0 h. Read as no baseline, it earns W's budget: 100 h x 50 % = 50 h."""
    w1 = snap([todo("A", target_work_qty="100")], data_date="2026-03-02 08:00")
    w2 = snap(
        [active("A", target_work_qty="100", phys_complete_pct="50", complete_pct_type="CP_Phys")],
        data_date="2026-03-09 08:00",
    )
    empty_baseline = Baseline.from_snapshot(snap([todo("A")]))
    assert empty_baseline.bac_hours == 0
    week = progress_delta(w1, w2, empty_baseline).set_index("task_code").loc["A"]
    assert (week["labor_budget_hr"], week["earned_hr_week"]) == (100, 50)


def test_progressed_tasks_are_those_with_a_change_of_percent_earned_or_actual_hours():
    """Five rows: P gained 10 points only, E earned 5 h only, H booked 8 actual hours only, N gave
    50 earned hours back (a deleted task), S moved nothing. Four moved: P, E, H, N."""
    week = pd.DataFrame(
        {
            "task_code": ["P", "E", "H", "N", "S"],
            "pct_delta": [10.0, 0.0, 0.0, 0.0, 0.0],
            "earned_hr_week": [0.0, 5.0, 0.0, -50.0, 0.0],
            "actual_hr_week": [0.0, 0.0, 8.0, 0.0, 0.0],
        }
    )
    assert progressed_tasks(week)["task_code"].tolist() == ["P", "E", "H", "N"]


def test_project_progress_is_the_total_row_of_the_rollup():
    """W1 to W2: A earns 100 h of 100, B 150 h of 300; 250 h earned of 400 h budgeted = 62.5 points."""
    project = project_progress(rollup_delta(progress_delta(W1, W2)))
    assert (project["earned_hr_week"], project["budget_hr"], project["progress_pts"]) == (250, 400, 62.5)


def test_moved_variances_leave_out_the_tasks_at_zero_and_those_without_a_reference():
    """Four tasks: X at 0 against W-1 with no W-2, Y finishing 2 days later than W-1 (its start
    blank: a finish milestone), Z with no reference date at all, T at 0 but for its finish
    against W-2 (1 day earlier). Y and T moved; a blank is not a move."""
    blank = float("nan")
    variances = pd.DataFrame(
        {
            "task_code": ["X", "Y", "Z", "T"],
            "start_var_w1": [0.0, blank, blank, 0.0],
            "finish_var_w1": [0.0, -2.0, blank, 0.0],
            "start_var_w2": [blank, blank, blank, 0.0],
            "finish_var_w2": [blank, blank, blank, 1.0],
        }
    )
    assert moved_variances(variances)["task_code"].tolist() == ["Y", "T"]


def test_ppc_of_week_is_the_row_of_the_update_that_ends_it():
    """Three weeks, ending at updates 1, 2 and 3 with a PPC of 50, none and 75: update 3 gives 75,
    update 2 the week without commitment."""
    ppc = pd.DataFrame({"snapshot_idx": [1, 2, 3], "committed": [4, 0, 8], "ppc_week": [50.0, None, 75.0]})
    assert ppc_of_week(ppc, 3)["ppc_week"] == 75
    assert ppc_of_week(ppc, 2)["committed"] == 0 and pd.isna(ppc_of_week(ppc, 2)["ppc_week"])


def test_kept_count_counts_the_commitments_kept():
    """Three commitments, the first and the last kept: 2. None committed: 0."""
    commitments = pd.DataFrame({"task_code": ["A", "B", "C"], "kept": [True, False, True]})
    assert kept_count(commitments) == 2
    assert kept_count(commitments.iloc[0:0]) == 0


@pytest.mark.parametrize(
    "basis,hours,first_day",
    [
        ("budgeted_planned", 80, "2026-03-09"),  # planned dates: the week of 9 March
        ("budgeted_current", 80, "2026-03-02"),  # the baseline's current Start / Finish
        ("at_completion_current", 96, "2026-03-02"),  # actual + remaining units
    ],
)
def test_ev_basis_follows_p6_admin_preference(basis, hours, first_day):
    """P6 Admin Preferences > Earned Value: "When calculating earned value from a baseline use". The
    baseline dates the variances read follow the same setting
    (tests/test_baseline_dates_follow_ev_setting.py)."""
    bl_snap = snap(
        [
            active(
                "A",
                target_work_qty="80",
                act_work_qty="40",
                remain_work_qty="56",
                act_start_date="2026-03-02 08:00",
                early_start_date="2026-03-02 08:00",
                early_end_date="2026-03-13 17:00",
                restart_date="2026-03-02 08:00",
                reend_date="2026-03-13 17:00",
                target_start_date="2026-03-09 08:00",
                target_end_date="2026-03-20 17:00",
            )
        ]
    )
    bl = Baseline.from_snapshot(bl_snap, ev_basis=basis)
    assert bl.bac_hours == hours
    curve = pv_curve(bl)
    assert curve.loc[curve["pv_hr"] > 0, "date"].min() == pd.Timestamp(first_day) + pd.Timedelta(days=1)
    assert bl.frame.at["A", "bl_start"] == pd.Timestamp(f"{first_day} 08:00")


@pytest.mark.parametrize(
    "basis,pct", [("budgeted_planned", 0), ("budgeted_current", 100), ("at_completion_current", 100)]
)
def test_planned_dates_baseline_spreads_on_the_current_dates_with_a_current_dates_basis(basis, pct):
    """P6 Pro 26, Admin Preferences > Earned Value: "The current dates options use the Start/Finish dates
    for an activity or resource assignment." A, done 02-02 → 02-13, planned (target_*) 03-09 → 03-20, data
    date 03-02: by hand, 0 % of its planned span is elapsed, 100 % of its current span."""
    dates = {
        "target_start_date": "2026-03-09 08:00",
        "target_end_date": "2026-03-20 17:00",
        "act_start_date": "2026-02-02 08:00",
        "act_end_date": "2026-02-13 17:00",
    }
    s = snap(
        [done("A", target_work_qty="80", **dates)],
        assign=[{"task_code": "A", "rsrc_id": "R1", "target_qty": "80", **dates}],
        data_date="2026-03-02 08:00",
    )
    bl = Baseline.planned(s, ev_basis=basis)
    assert schedule_pct(bl, s.data_date).loc["A"] == pct
    current = basis != "budgeted_planned"
    expected = ("2026-02-02 08:00", "2026-02-13 17:00") if current else ("2026-03-09 08:00", "2026-03-20 17:00")
    assert tuple(bl.assignment_costs.loc[0, ["start", "finish"]]) == tuple(map(pd.Timestamp, expected))
    # the planned dates stay the baseline dates whatever the basis
    assert (bl.frame.at["A", "bl_start"], bl.frame.at["A", "bl_finish"]) == (
        pd.Timestamp("2026-03-09 08:00"),
        pd.Timestamp("2026-03-20 17:00"),
    )


@pytest.mark.oracle("characterization")
def test_current_dates_basis_takes_actual_start_before_remaining_start_and_remaining_finish_without_actual():
    """The assignment dates on a current-dates basis are "actual, then remaining, then target" (docstring of
    _assignment_dates, baseline/costs.py). A started assignment: actual start 02-02, remaining start 02-09, no actual
    finish, remaining finish 02-20, target 03-09 -> 03-20. By hand: start 02-02 (not 02-09), finish 02-20."""
    s = snap(
        [active("A", target_work_qty="80")],
        assign=[
            {
                "task_code": "A",
                "rsrc_id": "R1",
                "target_qty": "80",
                "act_start_date": "2026-02-02 08:00",
                "restart_date": "2026-02-09 08:00",
                "reend_date": "2026-02-20 17:00",
                "target_start_date": "2026-03-09 08:00",
                "target_end_date": "2026-03-20 17:00",
            }
        ],
        data_date="2026-03-02 08:00",
    )
    costs = Baseline.planned(s, ev_basis="budgeted_current").assignment_costs
    assert (costs.loc[0, "start"], costs.loc[0, "finish"]) == (
        pd.Timestamp("2026-02-02 08:00"),
        pd.Timestamp("2026-02-20 17:00"),
    )


@pytest.mark.oracle("characterization")
def test_a_blank_resource_type_counts_as_labour_and_a_material_does_not():
    """baseline/costs.py assignment_cost_rows: "labour resource or role, as add_labor_units";
    a blank rsrc_type is a role assignment (xer.model RSRC_TYPE: "role" and "" are "Role").
    By hand: blank -> labour, RT_Mat -> not."""
    s = snap(
        [todo("A", target_work_qty="80")],
        assign=[
            {"task_code": "A", "rsrc_id": "R8", "rsrc_type": "", "target_qty": "40"},
            {"task_code": "A", "rsrc_id": "R9", "rsrc_type": "RT_Mat", "target_qty": "10"},
        ],
    )
    costs = Baseline.planned(s).assignment_costs
    assert dict(zip(costs["labor_hr"].tolist(), costs["labor"].tolist(), strict=True)) == {40.0: True, 10.0: False}


def test_current_dates_on_a_planned_dates_baseline_move_pv_only():
    """EV = BL labour units x Performance % (P6 Pro 26, Earned Value): the dates of the basis do not enter it.
    A done early, B 50 % physical, both planned after the data date: EV 80 + 40 h on both bases; PV 0 h on
    the planned dates, A's 80 h on its current (actual) dates."""
    planned = {"target_start_date": "2026-03-09 08:00", "target_end_date": "2026-03-20 17:00"}
    s = snap(
        [
            done("A", target_work_qty="80", **planned),
            active("B", target_work_qty="80", phys_complete_pct="50", complete_pct_type="CP_Phys", **planned),
        ],
        data_date="2026-03-02 08:00",
    )
    on_planned = earned(s, Baseline.planned(s, "budgeted_planned"))
    on_current = earned(s, Baseline.planned(s, "budgeted_current"))
    assert on_planned["ev_hr"].tolist() == on_current["ev_hr"].tolist() == [80, 40]
    assert on_planned["pv_hr"].tolist() == [0, 0]
    assert on_current.at["A", "pv_hr"] == 80


def test_ev_basis_rejects_unknown_values():
    with pytest.raises(ValueError):
        Baseline.from_snapshot(snap([todo("A")]), ev_basis="planned")


# --- pure computations formerly inside the Streamlit pages (pinned from the page output) -------------


def test_bei_series_one_row_per_update_p6_and_dcma(store):
    from xerscope.analysis import builtin_standards
    from xerscope.analysis.against_baseline.evm import bei_series

    std = builtin_standards()
    bei = {k: next(m for m in std[k].metrics if m.name == "BEI") for k in ("P6", "DCMA")}
    out = bei_series(store, bei, Baseline.planned)
    assert list(out.columns) == ["data_date", "bei_p6", "bei_dcma"]
    assert out["data_date"].tolist() == [s.data_date for s in store]
    assert out["bei_p6"].dtype == out["bei_dcma"].dtype == "float64"
    assert pd.isna(out["bei_dcma"].iloc[0])
    # Updates 6 and 7: one completed activity has its actual finish after the status date (the
    # planted invalid date). DCMA-EA PAM 200.1 §3.1.2.4 step 5 keeps "only dates up to the current
    # reporting period", so it is due and not completed: 4 / 7 and 5 / 9. Step 2 filters the baseline
    # finish with the same bound, by calendar day (dcma.toml date_grain): E1010 (update 2, 2026-09-14)
    # and C3020 (update 7, 2026-10-19) have their baseline finish at 16:00 on the data date's day
    # (data date 08:00) and are not complete: due, not completed, so 1 / 2 and 5 / 9.
    assert out["bei_dcma"].iloc[1:].tolist() == pytest.approx([1, 0.5, 1, 0.75, 2 / 3, 4 / 7, 5 / 9])
    # P6 Professional: completed / every baseline activity, milestones and LOE out (the planned
    # baseline is the snapshot itself)
    expected_p6 = []
    for snapshot in store:
        counted = snapshot.activities[~snapshot.activities["is_milestone"] & ~snapshot.activities["is_loe"]]
        expected_p6.append(counted["is_complete"].sum() / len(counted))
    assert out["bei_p6"].tolist() == pytest.approx(expected_p6)


def test_health_wide_has_one_row_per_check_and_one_column_per_update(store):
    from xerscope.analysis import builtin_standards, health_history
    from xerscope.analysis.quality.checks import health_wide

    std = builtin_standards()["P6"]
    wide = health_wide(health_history(store, std, Baseline.planned), std)
    assert list(wide.columns) == ["id", "check", *(f"{s.data_date:%Y-%m-%d}" for s in store)]
    assert wide["id"].tolist() == [m.id for m in std.metrics]
    assert wide["check"].iloc[:4].tolist() == ["Logic", "Hard Constraints", "Soft Constraints", "Large Durations"]
    # Logic: 3 / 29 (K5040, M9999 and the not-started start milestone M1000)
    assert wide.iloc[:4, 2].tolist() == pytest.approx([10.344828, 0, 7.142857, 4.166667])
    assert wide.shape == (18, 10)
    assert (wide.dtypes.iloc[2:] == "float64").all()


def test_category_totals_sums_counts_and_lists_kinds(store):
    from xerscope.analysis.updates.changelog import category_totals

    out = category_totals(summary(changelog(store[0], store[1])))
    assert out["category"].astype(str).tolist() == ["Progress", "Dates", "Float"]
    assert out["total"].tolist() == [9, 50, 1]
    assert out["total"].dtype == "int64"
    assert out["kinds"].tolist() == [
        "% complete, finished, started",
        "finish moved, start moved",
        "total float changed",
    ]


@pytest.mark.oracle("characterization")
def test_headline_counts_read_each_count_in_its_own_category_and_kinds():
    """A summary written by hand, with a neighbour beside each count that must stay out of it.
    added 2, deleted 3: tasks (Scope), not the relationships added (4) or deleted (1).
    logic 4 + 1 + 6 + 5 = 16: every kind of the Relationships category.
    durations 7 + 8 = 15: every kind of the Durations category.
    retroactive actuals 1 + 2 + 3 + 4 = 10: actual dates changed or removed, not the 9 tasks
    started nor the 11 changes of % complete.
    became critical 2: not the 12 changes of total float nor the 13 tasks no longer critical."""
    from xerscope.analysis.updates.changelog import headline_counts

    rows = [
        ("Scope", "added", 2),
        ("Scope", "deleted", 3),
        ("Relationships", "added", 4),
        ("Relationships", "deleted", 1),
        ("Relationships", "type changed", 6),
        ("Relationships", "lag changed", 5),
        ("Durations", "original duration changed", 7),
        ("Durations", "remaining duration increased", 8),
        ("Progress", "actual start changed (retroactive)", 1),
        ("Progress", "actual finish changed (retroactive)", 2),
        ("Progress", "actual start removed", 3),
        ("Progress", "actual finish removed", 4),
        ("Progress", "started", 9),
        ("Progress", "% complete", 11),
        ("Float", "became critical", 2),
        ("Float", "total float changed", 12),
        ("Float", "no longer critical", 13),
    ]
    counts = pd.DataFrame(rows, columns=["category", "change", "count"])
    assert headline_counts(counts) == {
        "added": 2,
        "deleted": 3,
        "logic": 16,
        "durations": 15,
        "retroactive_actuals": 10,
        "became_critical": 2,
    }
    nothing = headline_counts(counts.iloc[:0])
    assert set(nothing.values()) == {0} and all(type(value) is int for value in nothing.values())


@pytest.mark.oracle("characterization")
def test_forecast_finish_reads_the_project_row_of_the_log(store):
    """The finish and its shift come from the "forecast finish" project row: not from the status
    date row above it, not from a task whose finish moved. An empty finish (the newer update has
    none) reads None; a shift the log could not compute (no finish in the older update) reads None."""
    from xerscope.analysis.updates.changelog import COLS, forecast_finish

    def log_with(after, delta):
        rows = [
            (
                "Project",
                "status date",
                "",
                None,
                None,
                "status date",
                "2026-10-12 08:00",
                "2026-10-19 08:00",
                5.0,
                "wd",
            ),
            ("Project", "forecast finish", "", None, None, "forecast finish", "2027-03-19 17:00", after, delta, "wd"),
            (
                "Dates",
                "finish moved",
                "A",
                "Task A",
                "W1",
                "finish",
                "2026-11-02 17:00",
                "2026-11-06 17:00",
                -4.0,
                "wd",
            ),
        ]
        return pd.DataFrame(rows, columns=COLS)

    assert forecast_finish(log_with("2027-03-23 17:00", -2.0)) == (pd.Timestamp("2027-03-23 17:00"), -2.0)
    assert forecast_finish(log_with("", float("nan"))) == (None, None)
    assert forecast_finish(log_with("2027-03-23 17:00", float("nan"))) == (pd.Timestamp("2027-03-23 17:00"), None)
    # the log of two real updates always carries that row, with the newer update's finish to the minute
    finish, shift_wd = forecast_finish(changelog(store[0], store[1]))
    assert finish == store[1].finish_date.floor("min") and isinstance(shift_wd, float)


def test_weekly_change_matrix_counts_per_category_kind_and_week(store):
    from xerscope.analysis.updates.changelog import weekly_change_counts, weekly_change_matrix

    matrix = weekly_change_matrix(weekly_change_counts(store))
    assert list(matrix.columns) == ["category", "change", *(f"{s.data_date:%Y-%m-%d}" for s in list(store)[1:])]
    # 15th row: P2030 under way at Physical 0 %, its remaining duration cut in the weeks to 10-12 and 10-19
    assert matrix.shape == (15, 9)
    assert matrix.iloc[0][["category", "change"]].astype(str).tolist() == ["Scope", "added"]
    assert matrix.iloc[0, 2:].tolist() == [0, 0, 0, 1, 0, 0, 0]
    assert (matrix.dtypes.iloc[2:] == "int64").all()
    assert int(matrix.iloc[:, 2:].to_numpy().sum()) == 368  # one row for P2030's remaining units, 480 to 560, on 10-05


def test_forecast_finish_shift_since_first_update_in_working_days(store):
    from xerscope.analysis.updates.progress import finish_shift_since_first

    assert finish_shift_since_first(store) == -15.0  # the forecast finish went 15 working days later
    assert finish_shift_since_first(SnapshotStore([store.first])) is None


def test_inverted_ev_dates_are_one_step_at_the_finish_in_the_kpi_and_the_curve():
    """A, 40 h, EV start Fri 03-06 17:00 after its EV finish Mon 03-02 08:00 (an invalid import): the
    Schedule % convention (zero or negative span = 0 before the finish, 100 from it) applies to the
    curve too, so both give 40 h at Wed 03-04 08:00 and 0 h before Mon 08:00."""
    inverted = {"target_start_date": "2026-03-06 17:00", "target_end_date": "2026-03-02 08:00", "target_work_qty": "40"}
    baseline = Baseline.from_snapshot(snap([todo("A", **inverted)]))
    update = snap([todo("A")], data_date="2026-03-04 08:00")
    curve = pv_curve(baseline, update).set_index("date")["pv_cum_hr"]
    assert ev_point(update, baseline).pv_hr == pytest.approx(40) == curve[update.data_date]
    assert curve[pd.Timestamp("2026-03-02")] == 0 and curve.iloc[-1] == pytest.approx(40)


def test_a_negative_budget_counts_in_the_curve_as_in_the_kpi():
    """A 40 h and B -8 h (an invalid import) over Mon-Fri; Wed 08:00 is 2 of 5 days: by hand,
    PV = (40 - 8) x 0.4 = 12.8 h in the KPI and in the curve at the data date."""
    hours = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00"}
    baseline = Baseline.from_snapshot(
        snap([todo("A", target_work_qty="40", **hours), todo("B", target_work_qty="-8", **hours)])
    )
    update = snap([todo("A"), todo("B")], data_date="2026-03-04 08:00")
    curve = pv_curve(baseline, update).set_index("date")["pv_cum_hr"]
    assert ev_point(update, baseline).pv_hr == pytest.approx(12.8) == curve[update.data_date]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("values", [{"2026-01-01": 1.0, "2026-01-08": None}, {"2026-01-01": None, "2026-01-08": None}])
def test_health_wide_keeps_the_column_of_an_update_without_any_value(values):
    """health_wide: one column per update. An update on which every check is n/a shows empty cells."""
    from xerscope.analysis import builtin_standards
    from xerscope.analysis.quality.checks import health_wide

    standard = builtin_standards()["INTEGRITY"]
    history = pd.DataFrame(
        {"id": standard.metrics[0].id, "data_date": [pd.Timestamp(day) for day in values], "actual": values.values()}
    )
    table = health_wide(history, standard)
    assert list(table.columns[2:]) == list(values)
    assert (table.dtypes[2:] == "float64").all()


@pytest.mark.oracle("property")
def test_health_wide_orders_the_update_columns_by_status_date_beside_an_undated_file():
    """health_wide: one column per dated update, oldest first. A file with no status date has no column and
    does not move the others."""
    from xerscope.analysis import builtin_standards
    from xerscope.analysis.quality.checks import health_wide

    standard = builtin_standards()["INTEGRITY"]
    days = [pd.Timestamp("2026-01-05"), pd.Timestamp("2026-05-11"), pd.Timestamp("2027-02-01"), None]
    history = pd.DataFrame({"id": standard.metrics[0].id, "data_date": days, "actual": 1.0})
    table = health_wide(history, standard)
    assert list(table.columns[2:]) == ["2026-01-05", "2026-05-11", "2027-02-01"]
