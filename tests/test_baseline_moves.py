"""What a change of baseline does to the dates and the figures, and what the baseline says of the finish.

A plan made again starts near zero: the days the project is late against the plan before are no longer in any
figure read on the new one. These readings put them back beside it.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest
from pmxmlkit import activity, baseline, pmxml_bytes
from streamlit.testing.v1 import AppTest
from test_baseline_choice import _done, _read, _started
from test_evm_weekly import FRIDAYS, PLAN_1, PLAN_2, PROGRESS, plan, series, tasks_at, two_plans
from xerkit import FM, SM, snap, todo, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.ev_since_baseline import pace_held
from xerscope.analysis.against_baseline.evm import baseline_changes, earned_schedule, plan_before
from xerscope.analysis.readings import baseline_change_text, p6_finish_reading
from xerscope.analysis.schedule.task_filters import CodeFilter
from xerscope.analysis.updates.progress import (
    baseline_date_and_gap,
    milestone_slips,
    milestone_trend,
    milestones_against_baseline,
)
from xerscope.app.base.session import BL_EACH, BL_PLANNED
from xerscope.store import SnapshotStore
from xerscope.viz.charts import build_index_trend

pytestmark = pytest.mark.oracle("standard")


def _milestone(code: str, date: str, kind: str = "TT_FinMile") -> dict:
    dates = dict.fromkeys(["target_start_date", "target_end_date", "early_start_date", "early_end_date"], date)
    return todo(code, task_type=kind, target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0", **dates)


def _on(date: str, kind: str = "TT_FinMile", data_date: str = "2026-03-02 08:00"):
    """A project whose milestone M is forecast, and planned, on ``date``."""
    return snap([_milestone("M", date, kind)], data_date=data_date)


def _slips(update) -> pd.DataFrame:
    store = SnapshotStore([update])
    return milestone_slips(milestone_trend(store), store)


def test_a_milestone_is_read_against_its_baseline_and_the_plan_before():
    """Forecast Wednesday 18 March, 17:00. Baseline Friday 13: 16, 17, 18 = 3 working days late. The plan before,
    Monday 9: 10 to 13, then 16 to 18 = 7. The new plan took 4 of the 7 out."""
    read = milestones_against_baseline(
        _slips(_on("2026-03-18 17:00")),
        _on("2026-03-18 17:00"),
        Baseline.from_snapshot(_on("2026-03-13 17:00")),
        Baseline.from_snapshot(_on("2026-03-09 17:00")),
    )
    row = read.set_index("task_code").loc["M"]
    assert row["bl_date"] == pd.Timestamp("2026-03-13 17:00")
    assert (row["baseline_wd"], row["plan_before_wd"]) == (-3.0, -7.0)


def test_a_start_milestone_is_read_on_its_start_and_an_early_one_reads_positive():
    """Forecast Monday 9 March 08:00 for a baseline of Wednesday 11, 08:00: two working days early."""
    read = milestones_against_baseline(
        _slips(_on("2026-03-09 08:00", "TT_Mile")),
        _on("2026-03-09 08:00", "TT_Mile"),
        Baseline.from_snapshot(_on("2026-03-11 08:00", "TT_Mile")),
        None,
    )
    assert read["baseline_wd"].tolist() == [2.0]
    assert "plan_before_wd" not in read  # no plan before: no empty column


def test_a_milestone_the_baseline_does_not_hold_has_no_date_and_no_gap():
    other = Baseline.from_snapshot(snap([_milestone("N", "2026-03-13 17:00")], data_date="2026-03-02 08:00"))
    read = milestones_against_baseline(_slips(_on("2026-03-18 17:00")), _on("2026-03-18 17:00"), other, None)
    assert read["bl_date"].isna().all() and read["baseline_wd"].isna().all()


def test_the_plan_before_is_the_last_one_that_differs():
    store, baseline_for = two_plans()
    assert plan_before(store, baseline_for) is baseline_for(store[2])


def test_there_is_no_plan_before_without_a_change_or_without_a_baseline():
    """One plan throughout, copied from week to week; and updates left blank but the latest."""
    store, baseline_for = series([PLAN_1] * 6)
    assert plan_before(store, baseline_for) is None
    store, baseline_for = two_plans()
    assert plan_before(store, lambda update: baseline_for(update) if update is store.latest else None) is None


def test_a_change_of_baseline_is_told_with_what_it_absorbed():
    """U3, Friday 13 March: 80 h earned. On plan 1 the work done reaches Monday 9, 4.375 days before; on plan 2 it
    is on time (the hand values of ``test_evm_weekly``). 160 h and four tasks in both."""
    store, baseline_for = two_plans()
    changes = baseline_changes(store, baseline_for)
    assert len(changes) == 1
    text = baseline_change_text(changes.iloc[0])
    assert text.startswith("13 Mar 2026: new baseline.")
    assert "BAC 160 h in both" in text
    assert text.endswith("The update is 4 calendar days behind on the plan before and on time on the new one.")


def test_the_lag_is_told_on_each_side_when_the_new_plan_puts_the_update_ahead():
    """2.2 days behind on the old plan, 4.8 ahead on the new: 7 days between them, of which 2 were lag."""
    columns = ["data_date", "bac_old_hr", "bac_new_hr", "added", "removed", "gap_old_d", "gap_new_d"]
    change = pd.Series([pd.Timestamp("2026-03-06 17:00"), 160.0, 160.0, 0, 0, -2.2, 4.8], index=columns)
    text = baseline_change_text(change)
    assert "2 calendar days behind on the plan before and 5 calendar days ahead on the new one" in text


def _changes_and_plan_before(updates, baselines, code_filter=None):
    """What both readings of a change of baseline say of ``updates``, each read on the baseline beside it."""
    of_update = {id(update): baseline for update, baseline in zip(updates, baselines, strict=True)}
    store = SnapshotStore(updates)
    changes = baseline_changes(store, lambda update: of_update[id(update)], code_filter=code_filter)
    return changes, plan_before(store, lambda update: of_update[id(update)])


def _updates(*weeks: int):
    return [snap(tasks_at(PLAN_1, PROGRESS[week]), data_date=FRIDAYS[week]) for week in weeks]


@pytest.mark.parametrize("column", ["bl_name", "bl_clndr_id", "bl_duration_hr"])
def test_the_same_dates_and_hours_are_the_same_plan(column):
    """A task renamed, a calendar copied under another id, a duration held otherwise: no figure moves."""
    old = plan(PLAN_1)
    new = replace(old, frame=old.frame.assign(**{column: "other" if column != "bl_duration_hr" else 1.0}))
    changes, before = _changes_and_plan_before(_updates(1, 2), [old, new])
    assert changes.empty and before is None


@pytest.mark.parametrize("column", ["bl_labor_hr", "ev_labor_hr", "bl_cost"])
def test_other_hours_or_costs_are_another_plan(column):
    old = plan(PLAN_1)
    new = replace(old, frame=old.frame.assign(**{column: old.frame[column] + 8.0}))
    changes, before = _changes_and_plan_before(_updates(1, 2), [old, new])
    assert len(changes) == 1 and before is old


def test_whole_hours_and_decimal_hours_are_the_same_plan():
    """40 in one export and 40.0 in the next, or a rounding of the last digit: the same 40 hours."""
    old = plan(PLAN_1)
    whole = replace(old, frame=old.frame.astype({"bl_labor_hr": int, "ev_labor_hr": int}))
    rounded = replace(old, frame=old.frame.assign(bl_labor_hr=old.frame["bl_labor_hr"] + 1e-7))
    for new in (whole, rounded):
        changes, before = _changes_and_plan_before(_updates(1, 2), [old, new])
        assert changes.empty and before is None


def test_a_missing_date_or_task_is_another_plan():
    old = plan(PLAN_1)
    undated = old.frame.assign(bl_finish=old.frame["bl_finish"].where(old.frame.index != "D"))
    for frame in (undated, old.frame.drop(index="D")):
        changes, _ = _changes_and_plan_before(_updates(1, 2), [old, replace(old, frame=frame)])
        assert len(changes) == 1


def test_planned_dates_are_no_plan_to_change_from_or_to():
    """They move with each update: neither side of a change of baseline."""
    first, second, third = _updates(1, 2, 3)
    planned_dates = [Baseline.planned(update) for update in (first, second, third)]
    changes, before = _changes_and_plan_before([first, second], [planned_dates[0], plan(PLAN_2)])
    assert changes.empty and before is None
    changes, before = _changes_and_plan_before([first, second], [plan(PLAN_2), planned_dates[1]])
    assert changes.empty and before is None
    changes, before = _changes_and_plan_before([first, second, third], [plan(PLAN_1), planned_dates[1], plan(PLAN_2)])
    assert len(changes) == 1 and before is not None and not before.is_planned


def test_an_update_without_a_baseline_does_not_hide_the_change():
    """Plan 1, blank, plan 2: told at the third update, as the milestones' plan before."""
    changes, before = _changes_and_plan_before(_updates(1, 2, 3), [plan(PLAN_1), None, plan(PLAN_2)])
    assert changes["data_date"].tolist() == [pd.Timestamp(FRIDAYS[3])]
    assert before is not None


def test_a_change_outside_the_code_shown_is_no_change_of_that_part():
    """The new plan drops C and D, of MEC: CIV (A, B) keeps its plan, MEC loses two tasks."""
    codes = [(task, "Discipline", value) for task, value in zip("ABCD", ["CIV", "CIV", "MEC", "MEC"], strict=True)]
    updates = [snap(tasks_at(PLAN_1, PROGRESS[week]), data_date=FRIDAYS[week], codes=codes) for week in (1, 2)]
    old = plan(PLAN_1)
    baselines = [old, replace(old, frame=old.frame.loc[["A", "B"]])]
    civ, _ = _changes_and_plan_before(updates, baselines, CodeFilter("Discipline", ("CIV",)))
    mec, _ = _changes_and_plan_before(updates, baselines, CodeFilter("Discipline", ("MEC",)))
    assert civ.empty
    assert mec["removed"].tolist() == [2]


@pytest.mark.parametrize(
    ("p6", "at_pace", "said"),
    [
        ("2027-03-23", "2027-05-02", "40 calendar days later than P6's forecast"),
        ("2027-03-23", "2027-03-03", "20 calendar days earlier than P6's forecast"),
        ("2027-03-23", "2027-03-23", "the date P6 forecasts"),
    ],
)
def test_p6s_finish_is_set_against_the_pace_so_far(p6, at_pace, said):
    text = p6_finish_reading(pd.Timestamp(p6), pd.Timestamp(at_pace), 0.78, 49)
    assert "0.78" in text and said in text


def test_no_pace_or_no_finish_says_nothing():
    assert p6_finish_reading(pd.Timestamp("2027-03-23"), None, None, 49) == ""
    assert p6_finish_reading(None, pd.Timestamp("2027-03-23"), 1.0, 49) == ""


@pytest.mark.parametrize(("days", "is_short"), [(27, True), (28, False)])
def test_a_pace_of_less_than_four_weeks_is_not_set_against_p6s_date(days, is_short):
    """A baseline made two weeks ago: 0.50 is the pace of two weeks, not of the project."""
    finishes = pd.Timestamp("2027-03-23"), pd.Timestamp("2027-08-20")
    text = p6_finish_reading(*finishes, 0.5, days, pd.Timestamp("2026-10-05"))
    assert f"since the baseline of 05 Oct 2026 (0.50 over {days} days)" in text
    assert ("150 calendar days later" in text) is not is_short
    assert ("read it again after four weeks" in text) is is_short


def test_the_plans_pace_is_given_beside_a_pace_too_short_to_compare():
    finishes = pd.Timestamp("2027-03-23"), pd.Timestamp("2027-08-20")
    text = p6_finish_reading(*finishes, 0.5, 21, at_plan_pace=pd.Timestamp("2027-04-09"))
    assert "read it again after four weeks. At the plan's pace it ends on 09 Apr 2027." in text


def test_the_pace_held_says_what_it_covers():
    """U5, Friday 27 March, on plan 1 from Monday 23 February: 32 days, 17.5 plan days in 25, 0.70. Since a
    baseline of 6 March, 21 days before: 7.5 plan days gained in 15, 0.50."""
    update = snap(tasks_at(PLAN_1, PROGRESS[5]), data_date=FRIDAYS[5])
    held = pace_held(earned_schedule(update, plan(PLAN_1)), None)
    assert (held.ratio, held.days, held.baseline_date) == (pytest.approx(0.70), 32, None)
    made_on = pd.Timestamp(FRIDAYS[2])
    since = pd.Series({"baseline_date": made_on, "es_gain_min": 7.5 * 480, "at_gain_min": 15 * 480})
    held = pace_held(earned_schedule(update, plan(PLAN_1)), since)
    assert (held.ratio, held.days, held.baseline_date) == (0.5, 21, made_on)


def test_the_index_chart_marks_the_change_of_baseline():
    table = pd.DataFrame({"data_date": pd.to_datetime(FRIDAYS), "spi": [1.0, 0.5, 0.75, 1.0, 0.8, 0.9]})
    unmarked = build_index_trend(table, {"spi": "SPI"})
    marked = build_index_trend(table, {"spi": "SPI"}, [pd.Timestamp(FRIDAYS[3])])
    assert len(marked.layout.shapes) == len(unmarked.layout.shapes) + 1
    assert "New baseline" in [note.text for note in marked.layout.annotations]


def _export(plans: dict[str, dict]) -> bytes:
    """A P6 XML export of one baseline per plan, by id."""
    held = []
    for number, (baseline_id, dates) in enumerate(plans.items()):
        activities = [
            activity(code, f"{number}{index}", *(f"{date.replace(' ', 'T')}:00" for date in dates[code]), 40)
            for index, code in enumerate("ABCD")
        ]
        held.append(baseline(baseline_id, f"BL-{number + 1}", activities))
    return pmxml_bytes(held, current_baseline=next(iter(plans)))


def _app(folder, monkeypatch, plans: dict[str, dict], named: list[str]):
    """The six updates of ``test_evm_weekly``, each naming a baseline of the export, read on their own."""
    monkeypatch.setattr("pmxmlkit.EXCEPTIONS", [])  # Monday to Friday, without the half Saturday of the kit
    (folder / "export.xml").write_bytes(_export(plans))
    for index, (friday, percents, name) in enumerate(zip(FRIDAYS, PROGRESS, named, strict=True)):
        update = xer_text(tasks_at(plans[name], percents), data_date=friday, project={"sum_base_proj_id": name})
        (folder / f"w{index}.xer").write_text(update, encoding="utf-8")
    at = _read(_started(folder, monkeypatch), 6)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:bl_choice"))
    box.set_value(BL_EACH).run()
    at = _done(at).switch_page("views/earned_value.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _told(at) -> list[str]:
    return [said.value for said in [*at.info, *at.caption, *at.warning] if "new baseline" in said.value]


def test_earned_value_tells_the_change_of_baseline(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, {"370": PLAN_1, "380": PLAN_2}, ["370"] * 3 + ["380"] * 3)
    assert len(_told(at)) == 1 and "13 Mar 2026: new baseline" in _told(at)[0]


def test_a_copy_of_the_baseline_is_no_change(tmp_path, monkeypatch):
    """The weekly copy of the project carries the same baseline under another id."""
    at = _app(tmp_path, monkeypatch, {"370": PLAN_1, "380": PLAN_1}, ["370"] * 3 + ["380"] * 3)
    assert not _told(at)


def test_earned_value_sets_p6s_finish_beside_the_pace_so_far(tmp_path, monkeypatch):
    """Friday 27 March, on plan 1 (20 days, over since the 20th): 140 h earned, 17.5 days of plan in 25: SPI(t)
    0.70. The 2.5 days left take 3.57 at that pace: Thursday 2 April. At the plan's pace they take 2.5 days from
    Friday 17:00: Wednesday 1 April. P6's finish is the plan's, 20 March: the updates carry no forecast of their
    own."""
    at = _app(tmp_path, monkeypatch, {"370": PLAN_1}, ["370"] * 6)
    cards = {metric.label: metric.value for metric in at.metric}
    assert (cards["SPI(t)"], cards["Forecast finish (P6)"]) == ("0.700", "20 Mar 2026")
    assert cards["Forecast finish (pace so far)"] == "02 Apr 2026"
    assert cards["Forecast finish (plan's pace)"] == "01 Apr 2026"
    told = [said.value for said in at.info if "13 calendar days later than P6's forecast" in said.value]
    assert len(told) == 1
    assert "At the plan's pace it ends on 01 Apr 2026." in told[0]
    assert told[0].count("ends on") == 2 and "The plan ends" not in told[0]  # two finishes at a pace in the text


def _two_tasks(folder, monkeypatch, b_hours: int, b_in_baseline: bool) -> AppTest:
    """A (320 h, 2 Feb to 27 Mar) then B (30 Mar to 8 May), read on 16 March: A on plan at 75 %."""
    dates = {"A": ("2026-02-02 08:00", "2026-03-27 17:00"), "B": ("2026-03-30 08:00", "2026-05-08 17:00")}
    hours = {"A": 320, "B": b_hours}
    held = [
        activity(code, f"9{code}", *(date.replace(" ", "T") + ":00" for date in dates[code]), hours[code])
        for code in ("AB" if b_in_baseline else "A")
    ]
    monkeypatch.setattr("pmxmlkit.EXCEPTIONS", [])
    export = pmxml_bytes([baseline("370", "BL", held, "2026-02-02T08:00:00")], current_baseline="370")
    (folder / "export.xml").write_bytes(export)
    tasks = [
        todo(
            code,
            target_work_qty=str(hours[code]),
            target_start_date=dates[code][0],
            target_end_date=dates[code][1],
            early_end_date=dates[code][1],
        )
        for code in "AB"
    ]
    tasks[0] |= {
        "status_code": "TK_Active",
        "act_start_date": dates["A"][0],
        "phys_complete_pct": "75",
        "complete_pct_type": "CP_Phys",
    }
    update = xer_text(tasks, data_date="2026-03-16 08:00", project={"sum_base_proj_id": "370"})
    (folder / "w0.xer").write_text(update, encoding="utf-8")
    at = _read(_started(folder, monkeypatch), 1)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:bl_choice"))
    box.set_value(BL_EACH).run()
    at = _done(at).switch_page("views/earned_value.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


@pytest.mark.parametrize(
    ("b_hours", "b_in_baseline", "same_tasks_end", "other_work_ends"),
    [
        (0, True, "27 Mar 2026", "08 May 2026"),  # work without hours
        (40, False, "27 Mar 2026", "08 May 2026"),  # work added since the baseline
        (40, True, "08 May 2026", ""),
    ],
)
def test_p6s_finish_is_read_on_the_tasks_the_pace_measures(
    tmp_path, monkeypatch, b_hours, b_in_baseline, same_tasks_end, other_work_ends
):
    """A is 30 of its 40 working days through at 75 %: SPI(t) 1.00, on plan, so the tasks measured end at the
    pace held where P6 ends them, whatever B, which no pace measures, ends after them."""
    at = _two_tasks(tmp_path, monkeypatch, b_hours, b_in_baseline)
    told = next(said.value for said in at.info if "P6 forecasts" in said.value)
    assert f"P6 forecasts the finish of the tasks with baseline hours on {same_tasks_end}." in told
    assert f"the plan ends on {same_tasks_end}, the date P6 forecasts." in told
    assert "calendar days after it" not in told  # the TSPI's comparison with P6: the same tasks too
    other = "not measured by these paces (no baseline hours, or not in the baseline) runs to"
    assert (f"{other} {other_work_ends} in P6." in told) is bool(other_work_ends)
    assert (other in told) is bool(other_work_ends)


def test_the_milestone_page_has_no_plan_before_with_planned_dates(tmp_path, monkeypatch):
    for number, (day, date) in enumerate((("02", "2026-03-13 17:00"), ("09", "2026-03-18 17:00"))):
        text = xer_text([_milestone("M", date)], data_date=f"2026-03-{day} 08:00")
        (tmp_path / f"w{number}.xer").write_text(text, encoding="utf-8")
    at = _read(_started(tmp_path, monkeypatch), 2)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:bl_choice"))
    box.set_value(BL_PLANNED).run()
    at = _done(at).switch_page("views/milestones.py").run()
    assert not at.exception, [error.value for error in at.exception]
    assert not [frame for frame in at.dataframe if "plan_before_wd" in frame.value.columns]
    assert not [said for said in at.caption if "The plan before" in said.value]


def test_the_milestone_page_shows_the_baseline(tmp_path, monkeypatch):
    """M is planned on Friday 13 March in the first update, picked as the baseline, and forecast on the 18th."""
    for number, (day, date) in enumerate((("02", "2026-03-13 17:00"), ("09", "2026-03-18 17:00"))):
        text = xer_text([_milestone("M", date)], data_date=f"2026-03-{day} 08:00")
        (tmp_path / f"w{number}.xer").write_text(text, encoding="utf-8")
    at = _read(_started(tmp_path, monkeypatch), 2)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:bl_choice"))
    box.set_value(at.session_state["store"].labels[0]).run()
    at = _done(at).switch_page("views/milestones.py").run()
    assert not at.exception, [error.value for error in at.exception]
    slips = next(frame.value for frame in at.dataframe if "baseline_wd" in frame.value.columns)
    assert slips["baseline_wd"].tolist() == [-3.0]


def _milestones(clndr_id: str = "C8"):
    """A finish milestone M planned on Friday 6 March 17:00 (16:00 on the seven-day calendar) and a start
    milestone S whose plan starts on Monday 9 March 08:00; its other date is Friday 13, read by nothing."""
    end = "2026-03-06 16:00" if clndr_id == "C7D" else "2026-03-06 17:00"
    finish = todo("M", **FM, clndr_id=clndr_id, early_start_date=end, early_end_date=end)
    start = todo("S", **SM, early_start_date="2026-03-09 08:00", early_end_date="2026-03-13 17:00")
    update = snap([finish, start], data_date="2026-03-02 08:00")
    return update, Baseline.from_snapshot(update)


@pytest.mark.parametrize(
    ("forecast", "gap_wd"),
    [("2026-03-10 17:00", -2.0), ("2026-03-04 17:00", 2.0), ("2026-03-09 12:00", -0.5), ("2026-03-06 17:00", 0.0)],
    ids=["two days late, over a weekend", "two days early", "half a day late", "on its date"],
)
def test_a_milestone_is_read_against_its_baseline_date_in_working_days_late_negative(forecast, gap_wd):
    """8-hour days, Monday to Friday: from Friday 17:00 to Tuesday 17:00 are Monday and Tuesday."""
    update, plan_read = _milestones()
    planned, gap = baseline_date_and_gap(update, "M", pd.Timestamp(forecast), plan_read)
    assert planned == pd.Timestamp("2026-03-06 17:00")
    assert gap == gap_wd and str(gap) == str(gap_wd)  # 0.0, never -0.0


def test_the_gap_is_counted_on_the_calendar_of_the_milestone():
    """Seven days of 8 hours: Saturday, Sunday, Monday and Tuesday are all worked."""
    update, plan_read = _milestones("C7D")
    assert baseline_date_and_gap(update, "M", pd.Timestamp("2026-03-10 16:00"), plan_read)[1] == -4.0


def test_a_start_milestone_is_read_on_its_start():
    """From Monday 9 March 08:00 to Tuesday 10 March 08:00 is one working day."""
    update, plan_read = _milestones()
    read = baseline_date_and_gap(update, "S", pd.Timestamp("2026-03-10 08:00"), plan_read)
    assert read == (pd.Timestamp("2026-03-09 08:00"), -1.0)


def test_no_date_without_one_in_the_baseline_and_no_gap_without_a_forecast():
    update, plan_read = _milestones()
    assert baseline_date_and_gap(update, "M", pd.NaT, plan_read) == (pd.Timestamp("2026-03-06 17:00"), None)
    without = Baseline.from_snapshot(snap([todo("OTHER")]))
    assert baseline_date_and_gap(update, "M", pd.Timestamp("2026-03-10 17:00"), without) == (None, None)
