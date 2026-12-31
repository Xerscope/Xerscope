"""Each week read on the schedule that opens it: a chain of weekly updates, no baseline.

The rule is the maintainer's: every update is true from its status date to the next one's. What the week was asked
is the work left in the update that opens it, at that update's dates; what it earned is the rise of the % complete in
the next. The four tasks, plans and Fridays are those of ``test_evm_weekly``: 40 h each, a week each, 8 h a day.
"""

from __future__ import annotations

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from test_evm_weekly import FRIDAYS, PLAN_1, PROGRESS, tasks_at, two_plans
from xerkit import snap, xer_text

from xerscope.analysis.against_baseline.evm import spi_by_window
from xerscope.analysis.against_baseline.week_by_week import weeks_on_their_schedule, work_of_the_week
from xerscope.store import SnapshotStore

pytestmark = pytest.mark.oracle("standard")


def test_each_week_is_asked_what_the_update_that_opens_it_had_left():
    """W1, opened on plan 1: A, 40 h; 20 earned. W2: the 20 h left of A, late, and B: 60; A and B earn 20 each. W3:
    the 20 left of B and C: 60; B earns 20. W4 opens on plan 2, C in the week: 40; C earns 20. W5: the 20 left of C
    and D: 60; 20 each. Over four weeks: 100 / 200 at U4, 120 / 220 at U5."""
    store, _ = two_plans()
    weeks = weeks_on_their_schedule(store)
    assert weeks["pv_gain_hr"].tolist() == [40, 60, 60, 40, 60]
    assert weeks["ev_gain_hr"].tolist() == [20, 40, 20, 20, 40]
    assert weeks["week_start"].tolist() == [pd.Timestamp(friday) for friday in FRIDAYS[:5]]
    moving = spi_by_window(weeks)["spi_4w"]
    assert moving.isna().tolist() == [True, True, True, False, False]
    assert moving.iloc[3:].tolist() == [0.5, pytest.approx(120 / 220)]


def _update(friday: str, percent: int, finish: str, **fields) -> object:
    task = {
        "task_code": "A", "target_work_qty": "80", "clndr_id": "C8", "target_drtn_hr_cnt": "80",
        "target_start_date": "2026-03-02 08:00", "target_end_date": "2026-03-13 17:00",
        "early_start_date": "2026-03-02 08:00", "early_end_date": finish,
        "phys_complete_pct": str(percent), "complete_pct_type": "CP_Phys", **fields,
    }  # fmt: skip
    return snap([task], data_date=friday)


def test_the_work_left_starts_where_p6_restarts_it():
    """80 h, half done, 40 h left from Wednesday 03-11 to Tuesday 03-17 (P6's Remaining Early Start and Finish): five
    working days, three of them before Friday evening: 24 h asked. From the status date it would be 40 x 5 / 7."""
    started = {"status_code": "TK_Active", "act_start_date": "2026-03-02 08:00"}
    dates = {"restart_date": "2026-03-11 08:00", "reend_date": "2026-03-17 17:00"}
    opening = _update("2026-03-06 17:00", 50, "2026-03-17 17:00", **started, **dates)
    closing = _update("2026-03-13 17:00", 80, "2026-03-17 17:00", **started, **dates)
    work = work_of_the_week(opening, closing).loc["A"]
    assert (work["pv_gain_hr"], work["ev_gain_hr"]) == (pytest.approx(24), pytest.approx(24))


def test_a_delay_put_into_the_next_schedule_is_asked_once():
    """A planned over 03-02 to 03-13 is put off a week by the update of 03-06. The week of 03-06 to 03-13 is asked the
    first five of its ten days, 40 h, as that update says, not the 80 h of the plan before."""
    opening = _update("2026-03-06 17:00", 0, "2026-03-20 17:00", early_start_date="2026-03-09 08:00")
    closing = _update("2026-03-13 17:00", 0, "2026-03-27 17:00", early_start_date="2026-03-16 08:00")
    assert work_of_the_week(opening, closing).loc["A"].tolist() == [pytest.approx(40), 0]


def test_a_task_added_or_deleted_in_the_week_is_left_out():
    tasks = tasks_at(PLAN_1, {})
    opening, closing = snap(tasks[:3], data_date=FRIDAYS[0]), snap(tasks[1:], data_date=FRIDAYS[1])
    assert work_of_the_week(opening, closing).index.tolist() == ["B", "C"]


def test_a_single_update_has_no_week():
    assert weeks_on_their_schedule(SnapshotStore([snap(tasks_at(PLAN_1, {}), data_date=FRIDAYS[0])])).empty


def _card(at: AppTest, label: str) -> str | None:
    return next((metric.value for metric in at.metric if metric.label == label), None)


def test_the_page_gives_it_without_any_baseline(tmp_path, monkeypatch):
    """The six updates keep plan 1 and name no baseline. Weeks opened at U1 to U4: 60, 60, then C late and D, 80, then
    the 20 left of C and D late, 60: 260 h asked. Earned: 40, 20, 20, 40 = 120. SPI 0.46."""
    for index, (friday, percents) in enumerate(zip(FRIDAYS, PROGRESS, strict=True)):
        (tmp_path / f"w{index}.xer").write_text(xer_text(tasks_at(PLAN_1, percents), data_date=friday), "utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run()).switch_page("views/earned_value.py").run()
    assert _card(at, "SPI (4 weeks)") == "0.46"
    picker = at.selectbox(key="ev_snap")
    picker.select(next(option for option in picker.options if option.startswith("2026-03-20"))).run()
    assert not at.exception, [error.value for error in at.exception]
    assert _card(at, "SPI (labor units)") is None  # that update has no baseline
    assert _card(at, "SPI (4 weeks)") == "0.42"  # 100 / 240: 40, 60, 60 and 80 h asked


def test_on_the_demo_the_last_week_adds_up_task_by_task(sample_dir):
    """12 to 19 October, by hand on the dates of the file of 12 October (seven days a week): E1020 the 12 % left of
    320 h, all due: 38.4; E1030 26 % of 400, all due: 104; P2030 480 h over 66 days, 7 of them: 50.9; C3020 480 h
    over 15 days from the 15th, 4 of them: 128."""
    store = SnapshotStore.from_folder(sample_dir)
    asked = work_of_the_week(store[-2], store[-1])["pv_gain_hr"]
    expected = {"E1020": 38.4, "E1030": 104.0, "P2030": 480 * 7 / 66, "C3020": 480 * 4 / 15}
    assert asked[asked > 0].to_dict() == {code: pytest.approx(hours, abs=0.05) for code, hours in expected.items()}
