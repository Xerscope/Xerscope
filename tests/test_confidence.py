"""How far an SPI is trusted when tasks changed between the two schedules: hand-counted hours.

P6 reads a task at the hours of the plan compared against (Oracle P6 help, Earned Value Labor Units: BL labor units x
Performance %). A changed task is counted the other ways too, and the SPI said between the lowest and the highest.
"""

from __future__ import annotations

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from test_evm_weekly import FRIDAYS, PLAN_1, PROGRESS, tasks_at
from xerkit import snap, xer_text

from xerscope.analysis.against_baseline.confidence import (
    changed_tasks,
    confidence_pct,
    confidence_reading,
    spi_range,
    tasks_since_baseline,
)
from xerscope.analysis.against_baseline.week_by_week import (
    tasks_of_the_week,
    tasks_of_the_weeks,
    weeks_on_their_schedule,
)
from xerscope.analysis.schedule.baseline import Baseline
from xerscope.analysis.schedule.task_filters import CodeFilter
from xerscope.store import SnapshotStore

pytestmark = pytest.mark.oracle("standard")

OPENING, CLOSING = FRIDAYS[2], FRIDAYS[3]  # 2026-03-06 and 2026-03-13, 17:00


def _task(code: str, budget_hr: int, percent: int, guid: str = "") -> dict:
    """A started task of 2026-03-02 to 2026-03-13, on the default calendar."""
    dates = {f"{kind}_start_date": "2026-03-02 08:00" for kind in ("target", "early", "act")}
    finishes = {f"{kind}_end_date": "2026-03-13 17:00" for kind in ("target", "early")}
    return {
        "task_code": code, "guid": guid or code, "status_code": "TK_Active", "complete_pct_type": "CP_Phys",
        "phys_complete_pct": str(percent), "target_work_qty": str(budget_hr),
        "remain_work_qty": str(budget_hr * (100 - percent) / 100), **dates, **finishes,
    }  # fmt: skip


SAME = [_task("A", 100, 50)], [_task("A", 100, 80)]
CHANGED = (
    [_task("A", 100, 50), _task("B", 100, 50), _task("C", 100, 50)],
    [_task("A", 100, 80), _task("B", 200, 30), _task("D", 40, 50)],
)


def _week(tasks) -> pd.DataFrame:
    return tasks_of_the_week(snap(tasks[0], data_date=OPENING), snap(tasks[1], data_date=CLOSING))


def test_a_week_nothing_changed_in_is_trusted_whole():
    """A: 50 h left, all due by 03-13; 30 h earned. SPI 0.60, whatever way it is counted."""
    tasks = _week(SAME)
    assert confidence_pct(tasks) == 100
    assert spi_range(tasks) == (pytest.approx(0.6), pytest.approx(0.6))
    assert confidence_reading(tasks) == "Confidence in the SPI: 100 %. Same tasks and budgets in both schedules."


def test_the_week_says_what_share_of_its_hours_changed_and_how_far_the_spi_moves():
    """Asked and earned at the opening budget: A 50 / 30, B 50 / -20 (100 h x (30 - 50) %). At its new budget B went
    from 50 to 60 h done: +10. C, 50 h asked, is deleted; D, added, did 20. Weights 50, 50, 50 and 20: A is 50 / 170.
    Lowest: B as P6 reads it, C not done: 10 / 150. Highest: B left out, D earned: 50 / 50."""
    tasks = _week(CHANGED)
    assert tasks["change"].to_dict() == {"A": "same", "B": "budget changed", "C": "deleted", "D": "added"}
    assert tasks.loc["B", ["pv_hr", "ev_hr", "ev_now_hr"]].tolist() == [50, pytest.approx(-20), pytest.approx(10)]
    assert confidence_pct(tasks) == pytest.approx(100 * 50 / 170)
    assert spi_range(tasks) == (pytest.approx(10 / 150), pytest.approx(1.0))
    assert confidence_reading(tasks) == (
        "Confidence in the SPI: 29 %. Tasks: 1 added, 1 deleted, 1 with another budget. Counted another way, it would "
        "be between 0.07 and 1.00."
    )
    assert changed_tasks(tasks).index.tolist() == ["B", "C", "D"]


def test_an_update_against_its_baseline():
    """All due by 03-13. A 100 / 80. B, planned 100 h, now 200 h at 50 %: 100 / 50 as P6, 200 / 100 at its new budget.
    C, 100 h, deleted; D, added, did 20. Weights 100, 200, 100, 20: 100 / 420. Lowest: B left out, C not done:
    80 / 200. Highest: B left out, D earned: 100 / 100."""
    baseline = Baseline.from_snapshot(snap([_task(code, 100, 0) for code in "ABC"], data_date="2026-03-02 08:00"))
    update = snap([_task("A", 100, 80), _task("B", 200, 50), _task("D", 40, 50)], data_date=CLOSING)
    tasks = tasks_since_baseline(update, baseline)
    assert tasks.loc["B", ["pv_hr", "ev_hr", "pv_now_hr", "ev_now_hr"]].tolist() == [100, 50, 200, 100]
    assert confidence_pct(tasks) == pytest.approx(100 * 100 / 420)
    assert spi_range(tasks) == (pytest.approx(0.4), pytest.approx(1.0))


def test_on_the_at_completion_basis_the_confidence_compares_budgets():
    """B is 100 h in the baseline's budget and 300 h at completion, then 200 h budgeted at 50 %; A is at 80 %, D is
    added with 40 h at 50 %; all due by 03-13. On budgets: A 100 / 80, B 100 / 50, 200 / 100 at its new budget,
    D 0 / 20. Weights 100, 200 and 20: 100 / 320. Lowest: B at its new budget, D left out: 180 / 300. Highest: B
    left out: 100 / 100. No 600 h, which the at completion hours scaled by the budgets would give."""
    at_completion = {"act_work_qty": "150", "remain_work_qty": "150"}
    held = [_task("A", 100, 0), _task("B", 100, 0) | {"remain_work_qty": "300"}]
    baseline = Baseline.from_snapshot(snap(held, data_date=OPENING), "at_completion_current")
    now = [_task("A", 100, 80), _task("B", 200, 50) | at_completion, _task("D", 40, 50)]
    tasks = tasks_since_baseline(snap(now, data_date=CLOSING), baseline)
    assert tasks.loc["B", ["pv_hr", "ev_hr", "pv_now_hr", "ev_now_hr"]].tolist() == [100, 50, 200, 100]
    assert confidence_pct(tasks) == pytest.approx(100 * 100 / 320)
    assert spi_range(tasks) == (pytest.approx(0.6), pytest.approx(1.0))
    said = "The confidence is read on budgeted hours, the SPI on At Completion hours."
    assert confidence_reading(tasks, ev_basis=baseline.ev_basis).endswith(said)
    assert said not in confidence_reading(tasks, ev_basis="budgeted_planned")


def test_one_hour_changed_is_never_called_100_percent():
    """10,000 h unchanged and 1 h added, done: 99.99 %, said 99."""
    before, now = [_task("A", 10_000, 0)], [_task("A", 10_000, 100), _task("D", 1, 100)]
    assert confidence_reading(_week((before, now))).startswith("Confidence in the SPI: 99 %. Tasks: 1 added")


def test_no_hour_no_confidence():
    tasks = _week(([_task("A", 0, 0)], [_task("A", 0, 0)]))
    assert confidence_pct(tasks) is None and spi_range(tasks) is None and confidence_reading(tasks) == ""


def test_a_task_renumbered_in_the_week_is_followed_when_linked_by_guid():
    """A becomes A-1, 50 to 80 %: 50 h asked, 30 earned once linked; deleted and added, so left out, until then."""
    store = SnapshotStore(
        [snap([_task("A", 100, 50, "g")], data_date=OPENING), snap([_task("A-1", 100, 80, "g")], data_date=CLOSING)]
    )
    linked = weeks_on_their_schedule(store, link_by_guid=True)
    assert linked[["pv_gain_hr", "ev_gain_hr"]].iloc[0].tolist() == [50, pytest.approx(30)]
    assert confidence_pct(tasks_of_the_weeks(store, linked, link_by_guid=True)) == 100
    apart = weeks_on_their_schedule(store)
    assert apart[["pv_gain_hr", "ev_gain_hr"]].iloc[0].tolist() == [0, 0]
    assert confidence_pct(tasks_of_the_weeks(store, apart)) == 0


def test_a_task_changed_in_two_weeks_is_listed_twice_and_counted_once():
    """A goes from 40 to 50 h, then to 60 h: two rows of the list, one task with another budget."""
    updates = [snap([_task("A", 40 + 10 * week, 10 * week)], data_date=FRIDAYS[week + 1]) for week in range(3)]
    store = SnapshotStore(updates)
    tasks = tasks_of_the_weeks(store, weeks_on_their_schedule(store))
    assert changed_tasks(tasks)["budget_now_hr"].tolist() in ([50, 60], [60, 50])
    assert "1 with another budget" in confidence_reading(tasks)


def test_a_deleted_task_counts_under_the_code_it_had_in_the_baseline():
    """CIV holds A and B in the baseline, A alone in the update: B is deleted, C (MEC) is not looked at."""
    codes = [("A", "Lot", "CIV"), ("B", "Lot", "CIV"), ("C", "Lot", "MEC")]
    plan = Baseline.from_snapshot(snap([_task(code, 100, 0) for code in "ABC"], data_date=OPENING, codes=codes))
    update = snap([_task("A", 100, 80), _task("C", 100, 50)], data_date=CLOSING, codes=[codes[0], codes[2]])
    tasks = tasks_since_baseline(update, plan, CodeFilter("Lot", ("CIV",)))
    assert sorted(tasks.index) == ["A", "B"]
    assert "1 deleted" in confidence_reading(tasks)


def test_a_budget_that_was_0_is_planned_at_its_new_hours():
    """All due by 03-13. A 100 h, 80 done; B 0 h then 80 h, half done. P6: 80 / 100. New hours: 120 / 180."""
    plan = Baseline.from_snapshot(snap([_task("A", 100, 0), _task("B", 0, 0)], data_date=OPENING))
    update = snap([_task("A", 100, 80), _task("B", 80, 50)], data_date=CLOSING)
    assert spi_range(tasks_since_baseline(update, plan)) == pytest.approx((120 / 180, 80 / 100))


def test_the_hours_compared_are_those_of_the_spi():
    """The unchanged and re-budgeted tasks give the week's own hours: 100 asked, 10 earned."""
    store = SnapshotStore([snap(CHANGED[0], data_date=OPENING), snap(CHANGED[1], data_date=CLOSING)])
    weeks = weeks_on_their_schedule(store)
    tasks = tasks_of_the_weeks(store, weeks)
    held = tasks[tasks["change"].isin(["same", "budget changed"])]
    assert weeks[["pv_gain_hr", "ev_gain_hr"]].iloc[0].tolist() == pytest.approx(
        held[["pv_hr", "ev_hr"]].sum().tolist()
    )


def test_the_page_says_the_confidence_and_lists_the_tasks_that_changed(tmp_path, monkeypatch):
    """Six updates of four tasks of 40 h, all on plan 1; the last one gives D 80 h instead of 40, at 50 %.
    The four weeks asked 60, 60, 80 and 60 h (``test_week_by_week``). Hours at stake, week by week, all tasks of the
    same budget but D in the last: W2 A 20, B 40; W3 B 20, C 40; W4 C 40, D 40; W5 C 20 unchanged, D 40 (40 asked, 20
    earned; 40 at 80 h). 220 of 260 h: 84 %, under 90, so a warning. SPI 120 / 260 as P6; D left out: 100 / 220 = 0.45;
    D at 80 h: 140 / 260 = 0.54. Against the first update, the baseline: 120 h of A to C done, D 40 planned and 20
    earned, 80 and 40 at its new budget: 120 / 200 = 60 %; SPI 120 / 120 without D, 160 / 200 at its new budget."""
    for index, (friday, percents) in enumerate(zip(FRIDAYS, PROGRESS, strict=True)):
        tasks = tasks_at(PLAN_1, percents)
        if index == len(FRIDAYS) - 1:
            tasks[3] = {**tasks[3], "target_work_qty": "80"}
        (tmp_path / f"w{index}.xer").write_text(xer_text(tasks, data_date=friday), "utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run()).switch_page("views/earned_value.py").run()
    assert not at.exception
    changed = "Tasks: 1 with another budget. Counted another way, it would be between"
    assert [said.value for said in at.main.warning if "Confidence" in said.value] == [
        f"Confidence in the SPI: 60 %. {changed} 0.80 and 1.00.",
        f"Confidence in the SPI (4 weeks): 84 %. {changed} 0.45 and 0.54.",
    ]
    assert [box.label for box in at.expander].count("The tasks that changed (1)") == 2
