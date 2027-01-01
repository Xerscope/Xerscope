"""What the baseline asks for in the next four weeks, against the dates of the current schedule.

The update is of Friday 13 March 2026 17:00: the four weeks end on Friday 10 April 17:00. Tasks of five days, 8 h a day,
Monday to Friday.
"""

from __future__ import annotations

import pandas as pd
import pytest
from conftest import baseline_box, read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from xerkit import FM, snap, todo, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.baseline_lookahead import dates_asked_funnel, given_count, lookahead_reading
from xerscope.app.base.session import BL_NONE

pytestmark = pytest.mark.oracle("standard")

DATA_DATE = "2026-03-13 17:00"


def task(code: str, start: str, finish: str, **fields) -> dict:
    """A task not started, planned and forecast from ``start`` 08:00 to ``finish`` 17:00 (month-day of 2026)."""
    start, finish = f"2026-{start} 08:00", f"2026-{finish} 17:00"
    return todo(code, target_start_date=start, target_end_date=finish, early_start_date=start, early_end_date=finish,
                restart_date=start, reend_date=finish, **fields)  # fmt: skip


def finished(code: str, start: str, finish: str) -> dict:
    row = task(code, start, finish, status_code="TK_Complete", remain_drtn_hr_cnt="0")
    return row | {"act_start_date": f"2026-{start} 08:00", "act_end_date": f"2026-{finish} 17:00"}


def _asked(plan: list[dict], update: list[dict]) -> pd.DataFrame:
    baseline = Baseline.from_snapshot(snap(plan, data_date="2026-02-27 17:00"))
    return dates_asked_funnel(snap(update, data_date=DATA_DATE), baseline).rows


def _outlooks(asked: pd.DataFrame, due: str = "Finish") -> dict[str, str]:
    rows = asked[asked["due"] == due]
    return dict(zip(rows["task_code"], rows["outlook"], strict=True))


PLAN = [task(code, "03-30", "04-03") for code in "ABCDE"]


def test_each_finish_asked_says_what_the_schedule_gives():
    """All are due on 3 April. A is done, B on its date, C a week late but by 10 April, D on the 17th, E deleted."""
    update = [
        finished("A", "03-02", "03-06"),
        task("B", "03-30", "04-03"),
        task("C", "04-06", "04-10"),
        task("D", "04-13", "04-17"),
    ]
    assert _outlooks(_asked(PLAN, update)) == {
        "A": "Done", "B": "On time", "C": "Late, within the four weeks", "D": "After the four weeks",
        "E": "Not in the update",
    }  # fmt: skip


def test_a_late_finish_still_within_the_four_weeks_is_given():
    """C is a week late but there by 10 April; D is not: 1 of 2."""
    asked = _asked(PLAN[2:4], [task("C", "04-06", "04-10"), task("D", "04-13", "04-17")])
    assert given_count(asked, "Finish") == (1, 2)


def test_a_task_the_update_does_not_date_is_not_said_to_be_late():
    undated = {"task_code": "B", "target_start_date": "", "target_end_date": "", "early_start_date": "",
               "early_end_date": "", "restart_date": "", "reend_date": ""}  # fmt: skip
    asked = _asked([PLAN[1]], [undated])
    assert _outlooks(asked) == {"B": "No date"}
    assert asked["baseline_wd"].isna().all()


def test_the_gap_is_in_working_days_late_negative():
    """C a week later: 5 working days lost. A done on 6 March instead of 3 April: four weeks less Friday 3 April,
    the holiday of the test calendar, 19 gained."""
    asked = _asked(PLAN, [finished("A", "03-02", "03-06"), task("C", "04-06", "04-10")])
    gaps = asked[asked["due"] == "Finish"].set_index("task_code")["baseline_wd"]
    assert gaps[["A", "C"]].tolist() == [19.0, -5.0]
    assert pd.isna(gaps["B"])


@pytest.mark.parametrize(
    ("finish", "is_asked"), [("2026-04-10 17:00", True), ("2026-04-10 17:01", False), ("2026-03-13 17:01", True)]
)
def test_the_window_is_the_28_days_after_the_status_date(finish, is_asked):
    plan = [task("A", "03-02", "04-10") | {"target_end_date": finish, "early_end_date": finish, "reend_date": finish}]
    asked = _asked(plan, [task("A", "05-04", "05-08")])
    assert ("A" in _outlooks(asked)) is is_asked


def test_an_open_date_already_passed_is_still_asked_for_and_marked():
    """Due on 6 March and open on the 13th: overdue. The one done since is nobody's work for the weeks to come."""
    plan = [task("A", "03-02", "03-06"), task("B", "03-02", "03-06")]
    asked = _asked(plan, [task("A", "03-16", "03-20"), finished("B", "03-02", "03-06")])
    assert asked["task_code"].tolist() == ["A", "A"]
    assert asked["due"].tolist() == ["Start", "Finish"]
    assert asked["overdue"].all()


def test_a_task_deleted_since_is_asked_for_in_the_four_weeks_only():
    """Whether a deleted task was still open on its past date cannot be told: only the one to come is listed."""
    plan = [task("A", "03-02", "03-06"), task("B", "03-30", "04-03")]
    assert _outlooks(_asked(plan, [task("Z", "05-04", "05-08")])) == {"B": "Not in the update"}


def test_a_date_on_the_status_date_is_overdue():
    asked = _asked([task("A", "03-09", "03-13")], [task("A", "03-16", "03-20")])
    assert asked["overdue"].all()


def test_milestones_and_level_of_effort_are_left_out_as_in_the_ppc():
    plan = [task("M", "04-03", "04-03", **FM), task("L", "03-30", "04-03", task_type="TT_LOE")]
    assert _asked(plan, plan).empty


def test_each_step_says_what_it_left_out():
    """Five tasks, ten dates. The milestone and the LOE take two each; June takes two more; the finished one, two."""
    plan = [
        task("A", "03-30", "04-03"),
        task("M", "04-03", "04-03", **FM),
        task("L", "03-30", "04-03", task_type="TT_LOE"),
        task("J", "06-01", "06-05"),
        task("D", "03-02", "03-06"),
    ]
    baseline = Baseline.from_snapshot(snap(plan, data_date="2026-02-27 17:00"))
    funnel = dates_asked_funnel(snap([*plan[:4], finished("D", "03-02", "03-06")], data_date=DATA_DATE), baseline)
    assert (funnel.start, [step.left for step in funnel.steps]) == (10, [8, 6, 4, 2])
    assert [sorted(set(step.removed["task_code"])) for step in funnel.steps] == [["M"], ["L"], ["J"], ["D"]]


def test_the_reading_counts_the_finishes_and_names_the_late_one_with_the_lowest_float():
    """Four due: A done and B on time are given; D and E come 10 and 15 working days late, past 10 April: 2 of 4.
    E has 2 days of float left and D has 10: E first."""
    update = [
        finished("A", "03-02", "03-06"),
        task("B", "03-30", "04-03"),
        task("D", "04-13", "04-17", total_float_hr_cnt="80"),
        task("E", "04-20", "04-24", total_float_hr_cnt="16"),
    ]
    asked = _asked([row for row in PLAN if row["task_code"] != "C"], update)
    assert lookahead_reading(asked, pd.Timestamp("2026-04-10")) == (
        "By 10 Apr 2026 the baseline asks for 4 finishes: the current schedule gives 2 of them. "
        "Of the finishes late against the baseline, E has the lowest total float: 2 days, 15 working days late."
    )


def test_the_finish_named_has_the_lowest_float_not_the_longest_delay():
    """D is 10 days late with -1 day of float, E 15 days late with 40: D threatens the finish, E does not."""
    update = [
        task("D", "04-13", "04-17", total_float_hr_cnt="-8"),
        task("E", "04-20", "04-24", total_float_hr_cnt="320"),
    ]
    asked = _asked(PLAN[3:], update)
    assert lookahead_reading(asked, pd.Timestamp("2026-04-10")).endswith(
        "gives 0 of them. Of the finishes late against the baseline, D has the lowest total float: -1 day, "
        "10 working days late."
    )


@pytest.mark.parametrize(("held", "said"), [((), "1 finish: {} it."), (("D",), "2 finishes: {} them all.")])
def test_a_finish_late_within_the_four_weeks_is_named_when_all_are_given(held, said):
    """C, due on 3 April, is there on the 10th: given within the four weeks, but 5 working days late."""
    late = task("C", "04-06", "04-10", total_float_hr_cnt="-80")
    asked = _asked([row for row in PLAN if row["task_code"] in ("C", *held)], [late, task("D", "03-30", "04-03")])
    assert lookahead_reading(asked, pd.Timestamp("2026-04-10")) == (
        f"By 10 Apr 2026 the baseline asks for {said.format('the current schedule gives')} "
        "Of the finishes late against the baseline, C has the lowest total float: -10 days, 5 working days late."
    )


def test_the_reading_says_when_the_plan_is_held():
    asked = _asked([task("B", "03-30", "04-03")], [task("B", "03-30", "04-03")])
    assert lookahead_reading(asked, pd.Timestamp("2026-04-10")) == (
        "By 10 Apr 2026 the baseline asks for 1 finish: the current schedule gives it."
    )


def test_the_reading_says_when_nothing_is_asked():
    asked = _asked([task("B", "06-01", "06-05")], [task("B", "06-01", "06-05")])
    assert lookahead_reading(asked, pd.Timestamp("2026-04-10")) == ("The baseline asks for no finish by 10 Apr 2026.")


def test_an_update_without_a_status_date_has_no_four_weeks():
    baseline = Baseline.from_snapshot(snap(PLAN, data_date="2026-02-27 17:00"))
    assert dates_asked_funnel(snap(PLAN, data_date=""), baseline).rows.empty


def _ppc_page(folder, monkeypatch, chosen: int | None) -> AppTest:
    """PPC & progress, measured on the update of rank ``chosen``, or on no baseline."""
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    baseline_box(at).set_value(BL_NONE if chosen is None else at.session_state["store"].labels[chosen]).run()
    at.switch_page("views/ppc.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


@pytest.fixture
def two_updates(tmp_path):
    late = [task("A", "03-30", "04-03"), task("B", "04-20", "04-24")]
    for name, tasks, date in (("w0", PLAN[:2], "2026-03-06 17:00"), ("w1", late, DATA_DATE)):
        (tmp_path / f"{name}.xer").write_text(xer_text(tasks, data_date=date), encoding="utf-8")
    return tmp_path


def test_the_page_reads_the_four_weeks_on_the_baseline_chosen(two_updates, monkeypatch):
    at = _ppc_page(two_updates, monkeypatch, 0)
    table = next(frame.value for frame in at.dataframe if "outlook" in frame.value)
    assert _outlooks(table) == {"B": "After the four weeks"}  # A, on its date, is in the download only
    assert any("asks for 2 finishes: the current schedule gives 1 of them" in said.value for said in at.info)


def test_the_page_asks_for_a_baseline_when_there_is_none(two_updates, monkeypatch):
    at = _ppc_page(two_updates, monkeypatch, None)
    assert not [frame for frame in at.dataframe if "outlook" in frame.value]
    assert any("No baseline for this update" in said.value for said in at.info)
