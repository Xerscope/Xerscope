"""Finishes to come, by part of the work: which part the plan asks to go faster than it ever went.

Sources. Gabai et al. (2026), IGLC 34, doi 10.24928/2026/0149: "The demonstrated capability of each phase was
estimated from the average production rates observed in the portfolio over the analysed period": a pace is read part by
part. The comparison itself is the one of ``test_pace``, whose clock is used here (status date Monday 2026-06-29 08:00,
Monday to Friday, 8 h; working day -1 is Friday 26 June, 1 is Monday 29 June; the next 4 weeks are 20 working days).
How a part is named and in which order the parts come are definitions of the project. Every expected value is counted by
hand in its docstring.
"""

from __future__ import annotations

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from test_pace import (
    CLOSED_FOR_FOUR_WEEKS,
    STATUS_DATE,
    STEADY_DAYS,
    asked_tasks,
    finished_on,
    open_until,
    update_of,
    working_day,
)
from xerkit import FM, ROOT_WBS, snap, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.completion_rate import pace
from xerscope.analysis.against_baseline.variance_by_group import WBS_LEVEL_1
from xerscope.analysis.readings import PACE_LIMITS
from xerscope.anonymize import Anonymizer
from xerscope.app.base.session import GANTT_ORIGIN, PAGE_SHOWN

NO_CODE = "(no value)"
PLAN_DATE = "2026-03-30 08:00"
COLUMNS = ["work_part", "asked", "already_due", "asked_not_in_baseline", "last_window", "average", "best",
           "baseline_most", "asked_ratio", "pace_reading", "finished", "open_tasks", "history_wd"]  # fmt: skip
SUMMED = ["asked", "already_due", "asked_not_in_baseline", "last_window", "finished", "open_tasks"]

Trades = dict[str, list[dict]]  # the tasks of each value of the task code "Trade"; NO_CODE: tasks without one


def trade_codes(tasks_of: Trades) -> list[tuple[str, str, str]]:
    """The assignments of the task code "Trade", as ``snap(codes=...)`` takes them."""
    return [
        (task["task_code"], "Trade", trade) for trade, tasks in tasks_of.items() for task in tasks if trade != NO_CODE
    ]


def every_task(tasks_of: Trades) -> list[dict]:
    return [task for tasks in tasks_of.values() for task in tasks]


def update_by_trade(tasks_of: Trades, **fields):
    return update_of(every_task(tasks_of), codes=trade_codes(tasks_of), **fields)


def baseline_by_trade(tasks_of: Trades) -> Baseline:
    return Baseline.from_snapshot(snap(every_task(tasks_of), codes=trade_codes(tasks_of), data_date=PLAN_DATE))


def by_trade(tasks_of: Trades, planned: Trades | None = None, weeks: int = 4, **fields) -> pd.DataFrame:
    """The pace of each trade of ``tasks_of``, against the baseline ``planned``."""
    baseline = None if planned is None else baseline_by_trade(planned)
    return pace.pace_by_part(update_by_trade(tasks_of, **fields), baseline, "Trade", weeks)


def due_on(days: range, prefix: str) -> list[dict]:
    """One open task due on each working day of ``days``."""
    return [task for day in days for task in open_until(f"{working_day(day)} 17:00", prefix=f"{prefix}{day}-")]


def due_together(count: int, prefix: str) -> list[dict]:
    """``count`` open tasks due on working day 5, inside the next 4 weeks."""
    return open_until(f"{working_day(5)} 17:00", count, prefix=prefix)


def three_parts() -> Trades:
    """A site that finished one task on each of the last 60 working days: ELE, then CIV, then tasks without a trade;
    12 open tasks, one due on each of the working days 1 to 12."""
    return {
        "ELE": finished_on(range(-60, -30), "E") + due_on(range(1, 9), "EO"),
        "CIV": finished_on(range(-30, -5), "C") + due_on(range(9, 11), "CO"),
        NO_CODE: finished_on(range(-5, 0), "N") + due_on(range(11, 13), "NO"),
    }


# --- One row per part ------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_each_trade_is_compared_with_its_own_past():
    """Equivalence class, by hand; a window is 20 working days.

    ELE finished 30, on days -60 to -31: none in the last 20 days, 20 at best, 60 days of history, average
    30 x 20 / 60 = 10, 8 asked, ratio 0.8. CIV finished 25, on days -30 to -6: 15 of them since day -20, 20 at best,
    30 days of history for the 40 needed: no average. No trade: 5, on days -5 to -1."""
    rows = by_trade(three_parts()).set_index("work_part")
    counts = ["finished", "asked", "open_tasks", "last_window", "best"]
    assert rows.loc["ELE", counts].tolist() == [30, 8, 8, 0, 20]
    assert rows.loc["CIV", counts].tolist() == [25, 2, 2, 15, 20]
    assert rows.loc[NO_CODE, counts].tolist() == [5, 2, 2, 5, 5]
    assert rows.loc[["ELE", "CIV", NO_CODE], "history_wd"].tolist() == pytest.approx([60, 30, 5])
    assert rows.loc["ELE", ["average", "asked_ratio"]].tolist() == pytest.approx([10, 0.8])
    assert rows.loc[["CIV", NO_CODE], ["average", "asked_ratio"]].isna().all(axis=None)
    assert rows["pace_reading"].tolist() == ["Held before"] * 3


@pytest.mark.oracle("standard")
def test_the_columns_are_those_of_the_project_after_the_part():
    """Contract: the window, the same for every part, is not repeated on each row."""
    assert by_trade(three_parts()).columns.tolist() == COLUMNS


@pytest.mark.oracle("standard")
def test_the_parts_may_be_the_wbs_level_1():
    """Equivalence class, by hand: CIV 2 finished and 1 asked, ELE 1 asked, 1 finished on the project node."""
    branches = [("11", "CIV", "Civil works"), ("12", "ELE", "Electrical")]
    wbs = [*ROOT_WBS] + [
        {"wbs_id": wbs_id, "proj_id": "1", "wbs_short_name": code, "wbs_name": name, "proj_node_flag": "N",
         "parent_wbs_id": "10"}
        for wbs_id, code, name in branches
    ]  # fmt: skip
    held_by = {"11": finished_on([-2, -1], "C") + due_together(1, "CO"), "12": due_together(1, "EO"),
               "10": finished_on([-3], "P")}  # fmt: skip
    tasks = [task | {"wbs_id": wbs_id} for wbs_id, held in held_by.items() for task in held]
    rows = pace.pace_by_part(update_of(tasks, wbs=wbs), None, WBS_LEVEL_1, 4).set_index("work_part")
    assert rows[["finished", "asked"]].T.to_dict("list") == {
        "CIV · Civil works": [2, 1], "ELE · Electrical": [0, 1], "(project level)": [1, 0],
    }  # fmt: skip


@pytest.mark.oracle("standard")
def test_a_task_with_two_trades_is_counted_once_under_both_names():
    """Equivalence class, by hand: O1 to O3 are asked. O1 has the values CIV and ELE, O2 CIV alone, O3 ELE alone."""
    codes = [("O1", "Trade", "ELE"), ("O1", "Trade", "CIV"), ("O2", "Trade", "CIV"), ("O3", "Trade", "ELE")]
    rows = pace.pace_by_part(update_of(asked_tasks(3), codes=codes), None, "Trade", 4)
    assert dict(zip(rows["work_part"], rows["asked"], strict=True)) == {"CIV": 1, "CIV + ELE": 1, "ELE": 1}


@pytest.mark.oracle("standard")
def test_a_part_without_a_counted_task_of_the_update_has_no_row():
    """Equivalence class: PMO holds a milestone, which is not counted; OLD is only in the baseline. DONE has finished
    everything and NEW nothing: both are read."""
    day = f"{working_day(5)} 17:00"
    tasks = {"PMO": open_until(day, prefix="M", **FM), "DONE": finished_on([-1], "D"), "NEW": due_together(1, "O")}
    rows = by_trade(tasks, {"OLD": due_together(3, "DELETED"), "NEW": due_together(1, "O")})
    assert sorted(rows["work_part"]) == ["DONE", "NEW"]


# --- The baseline of a part ------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("trade_now", "trade_planned", "counted_in"),
    [
        (None, "ELE", "ELE"),  # deleted since: its trade in the baseline's file
        (None, NO_CODE, NO_CODE),  # deleted since, and without a trade there
        ("ELE", "CIV", "ELE"),  # recoded: the trade of the update
        (NO_CODE, "CIV", NO_CODE),  # its trade taken away: none in the update either
        ("ELE", NO_CODE, "ELE"),  # coded since
    ],
)
def test_a_baseline_task_counts_in_its_part_of_today(trade_now, trade_planned, counted_in):
    """Decision table, by hand: the baseline holds 4 tasks due on one day, of ``trade_planned``; the update gives them
    ``trade_now``, or holds them no longer (None). One more task per trade, in the update alone, gives each a row. The 4
    are the baseline's most of one part, 0 in the others."""
    moved = due_together(4, "T")
    tasks = {trade: finished_on([-1], f"F{trade}") for trade in ("CIV", "ELE", NO_CODE)}
    if trade_now is not None:
        tasks[trade_now] = tasks[trade_now] + moved
    rows = by_trade(tasks, {trade_planned: moved}).set_index("work_part")
    assert rows["baseline_most"].to_dict() == {"CIV": 0, "ELE": 0, NO_CODE: 0} | {counted_in: 4}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("name_planned", "baseline_most", "word"),
    [("Civil", 21, "Planned, never held"), ("Civil works", 0, "Never held, nor planned")],
)
def test_the_deleted_tasks_of_a_renamed_wbs_count_in_no_part_shown(name_planned, baseline_most, word):
    """Equivalence class, by hand: the stated limit of the rule above. The WBS "Civil" is asked 21 finishes for 20 at
    best; the baseline holds 21 others on one day, all deleted since, under the same name, then under "Civil works"."""

    def civil(tasks: list[dict], name: str) -> dict:
        node = {"wbs_id": "11", "proj_id": "1", "wbs_short_name": "CIV", "wbs_name": name, "proj_node_flag": "N",
                "parent_wbs_id": "10"}  # fmt: skip
        return {"tasks": [task | {"wbs_id": "11"} for task in tasks], "wbs": [*ROOT_WBS, node]}

    update = update_of(**civil(finished_on(STEADY_DAYS, "F") + due_together(21, "O"), "Civil"))
    planned = snap(**civil(due_together(21, "DELETED"), name_planned), data_date=PLAN_DATE)
    rows = pace.pace_by_part(update, Baseline.from_snapshot(planned), WBS_LEVEL_1, 4)
    assert rows["work_part"].tolist() == ["CIV · Civil"]
    assert rows.loc[0, ["asked", "best", "baseline_most", "pace_reading"]].tolist() == [21, 20, baseline_most, word]
    assert any("renamed since the baseline" in limit for limit in PACE_LIMITS)


@pytest.mark.oracle("standard")
def test_a_trade_the_baseline_does_not_hold_was_never_planned():
    """Equivalence class, by hand: ELE finished 1 on day -60 and 9 on day -1, more than 20 days apart: 9 at best. Its 12
    tasks asked are not in the baseline, which holds one task of CIV: 0 at most, 12 missing."""
    tasks = {"ELE": finished_on([-60] + [-1] * 9, "E") + due_together(12, "EO"), "CIV": due_together(1, "CO")}
    row = by_trade(tasks, {"CIV": tasks["CIV"]}).set_index("work_part").loc["ELE"]
    assert (row["best"], row["baseline_most"], row["asked_not_in_baseline"]) == (9, 0, 12)
    assert row["pace_reading"] == "Never held, nor planned"


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("has_planned_dates", [False, True])
def test_without_a_baseline_no_part_says_what_was_planned(has_planned_dates):
    """Decision table: no baseline, then the planned dates of the update, which are none. 21 asked, best 20."""
    update = update_by_trade({"ELE": finished_on(STEADY_DAYS, "E") + due_together(21, "EO")})
    baseline = Baseline.planned(update) if has_planned_dates else None
    row = pace.pace_by_part(update, baseline, "Trade", 4).iloc[0]
    assert pd.isna(row["baseline_most"]) and pd.isna(row["asked_not_in_baseline"])
    assert (row["work_part"], row["pace_reading"]) == ("ELE", "Never held")


# --- The order -------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_a_wave_comes_before_a_planned_ramp_and_both_before_what_was_held():
    """Decision table, by hand: each trade finished one task a day for 60 days, 20 at best. A and B are asked 21; the
    baseline holds 21 of A on one day and 20 of B. C is asked 20."""
    asked = {"A": 21, "B": 21, "C": 20}
    planned = {"A": 21, "B": 20, "C": 20}
    tasks = {trade: finished_on(STEADY_DAYS, f"{trade}F") + due_together(asked[trade], trade) for trade in asked}
    rows = by_trade(tasks, {trade: due_together(count, trade) for trade, count in planned.items()})
    assert list(zip(rows["work_part"], rows["pace_reading"], strict=True)) == [
        ("B", "Never held, nor planned"), ("A", "Planned, never held"), ("C", "Held before"),
    ]  # fmt: skip


# One trade per word, the names in the reverse of the order expected: the days finished on, asked, in the baseline.
ONE_WORD_EACH = {
    "F": (STEADY_DAYS, 21, 20),  # best 20: neither held nor planned
    "E": (STEADY_DAYS, 21, 21),  # planned, not held
    "D": ([-60] + [-1] * 8, 11, 11),  # best 8 of 9 finishes: ten are needed
    "C": ([-39] * 10, 11, 11),  # best 10, 39 days of history: 40 are needed
    "B": ([-60], 1, 1),  # best 1
    "A": ([-60], 0, 0),
}


def one_word_each(name_of: dict[str, str]) -> tuple[Trades, Trades]:
    """The update and the baseline of ``ONE_WORD_EACH``, each trade under the name ``name_of`` gives it."""
    tasks, planned = {}, {}
    for trade, (days, asked, in_baseline) in ONE_WORD_EACH.items():
        tasks[name_of[trade]] = finished_on(days, f"{trade}F") + due_together(asked, trade)
        planned[name_of[trade]] = due_together(in_baseline, trade)
    return tasks, planned


SAME_NAMES = {trade: trade for trade in ONE_WORD_EACH}


@pytest.mark.oracle("standard")
def test_the_parts_come_by_word_with_a_baseline():
    """Decision table, the words a baseline allows, by hand in ``ONE_WORD_EACH``."""
    rows = by_trade(*one_word_each(SAME_NAMES))
    assert list(zip(rows["work_part"], rows["pace_reading"], strict=True)) == [
        ("F", "Never held, nor planned"),
        ("E", "Planned, never held"),
        ("D", "Too few to compare"),
        ("C", "Too early to compare"),
        ("B", "Held before"),
        ("A", "Nothing asked"),
    ]


@pytest.mark.oracle("standard")
def test_never_held_comes_first_without_a_baseline_and_equal_parts_by_name():
    """Decision table, by hand: E and F are both asked 21 for a best of 20, so their names order them."""
    tasks, _ = one_word_each(SAME_NAMES)
    rows = by_trade(tasks)
    assert rows["work_part"].tolist() == ["E", "F", "D", "C", "B", "A"]
    assert rows["pace_reading"].tolist()[:3] == ["Never held", "Never held", "Too few to compare"]


@pytest.mark.oracle("standard")
def test_no_working_day_comes_before_nothing_asked():
    """Decision table, by hand: the project calendar is closed for the 4 weeks, so no past window holds a finish and
    asked - best is what is asked: 21, 21, 11, 11, 1; equal parts by name."""
    tasks, _ = one_word_each(SAME_NAMES)
    rows = by_trade(tasks, **CLOSED_FOR_FOUR_WEEKS)
    assert rows["work_part"].tolist() == ["E", "F", "C", "D", "B", "A"]
    assert rows["pace_reading"].tolist() == ["No working day"] * 5 + ["Nothing asked"]


@pytest.mark.oracle("standard")
def test_under_one_word_the_part_furthest_above_its_best_comes_first():
    """Decision table, by hand: all held before. Asked - best: no trade 2 - 5 = -3, ELE 8 - 20 = -12, CIV
    2 - 20 = -18."""
    assert by_trade(three_parts())["work_part"].tolist() == [NO_CODE, "ELE", "CIV"]


# --- Relations that hold on any schedule -----------------------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize("weeks", [4, 8, 13])
def test_the_parts_add_up_to_the_project(weeks):
    """Metamorphic relation: each task is in one part, so the counts add up; the best window of the project is at most
    the sum of theirs, which need not be the same weeks. The three parts, one more task of ELE due since 26 June,
    and a baseline that holds 8 tasks of ELE and one of CIV."""
    tasks = three_parts()
    planned = {"ELE": due_on(range(1, 9), "EO"), "CIV": due_on(range(9, 10), "CO")}
    tasks["ELE"] = tasks["ELE"] + open_until(f"{working_day(-1)} 17:00", prefix="LATE")
    rows = by_trade(tasks, planned, weeks)
    whole = pace.pace_of_project(update_by_trade(tasks), baseline_by_trade(planned), windows=(weeks,)).iloc[0]
    assert rows[SUMMED].sum().tolist() == whole[SUMMED].tolist()
    assert (whole["asked"], whole["already_due"], whole["asked_not_in_baseline"]) == (
        13,
        1,
        4,
    )  # LATE, CO10, NO11, NO12
    assert whole["best"] <= rows["best"].sum()
    assert whole["baseline_most"] <= rows["baseline_most"].sum()


@pytest.mark.oracle("property")
def test_other_names_change_no_number_and_no_word():
    """Metamorphic relation: every value of the code renamed, in the update and in the baseline; the names sort the
    other way round."""
    other_names = dict(zip(ONE_WORD_EACH, ["CIV", "ELE", "HVAC", "MEC", "PIPE", "ROOF"], strict=True))
    rows = by_trade(*one_word_each(SAME_NAMES)).set_index("work_part").rename(index=other_names)
    renamed = by_trade(*one_word_each(other_names)).set_index("work_part")
    pd.testing.assert_frame_equal(renamed, rows)


@pytest.mark.oracle("property")
def test_the_calendar_of_the_tasks_changes_nothing():
    """Metamorphic relation: the window is measured on the calendar of the project. The same dates on tasks that work 7
    days a week give the same table."""
    seven_days = {trade: [task | {"clndr_id": "C7D"} for task in tasks] for trade, tasks in three_parts().items()}
    pd.testing.assert_frame_equal(by_trade(seven_days), by_trade(three_parts()))


@pytest.mark.oracle("property")
def test_an_anonymised_export_numbers_the_parts_and_names_none():
    """A trade can name a company: its rows are told apart by a number, and what they are split by is left out."""
    rows = by_trade(three_parts())
    rows.insert(0, "split_by", "Trade")
    anonymous = Anonymizer().frame(rows)
    assert anonymous["work_part"].tolist() == ["Value 1", "Value 2", "Value 3"]
    assert set(anonymous["split_by"]) == {""}


@pytest.mark.oracle("property")
def test_an_anonymised_export_keeps_every_word_of_the_comparison():
    """The eight words are xerscope's own, not names of the schedule: with a baseline, without one, and over four weeks
    without a working day."""
    tasks, planned = one_word_each(SAME_NAMES)
    tables = [by_trade(tasks, planned), by_trade(tasks), by_trade(tasks, **CLOSED_FOR_FOUR_WEEKS)]
    words = pd.concat(tables, ignore_index=True)["pace_reading"]
    assert set(words) == set(pace.PARTS_ORDER)
    assert Anonymizer().frame(words.to_frame())["pace_reading"].tolist() == words.tolist()


# --- The page --------------------------------------------------------------------------------------------------------


def _page(folder, monkeypatch) -> AppTest:
    """Finishes to come on the latest file of ``folder``, against its first one."""
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/progress/pace.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _parts(at: AppTest) -> pd.DataFrame:
    """The table by part of the work, as shown."""
    assert not at.exception, [error.value for error in at.exception]
    shown = [frame.value for frame in at.dataframe if "work_part" in frame.value]
    assert len(shown) == 1, "no table by part of the work"
    return shown[0]


def _pick_eight_weeks(at: AppTest) -> None:
    """Pick "8 weeks", whether the options are texts or numbers written as texts."""
    window = at.segmented_control(key="pace_weeks")
    window.set_value(8 if isinstance(window.value, int) else "8 weeks").run()


@pytest.fixture
def site_by_trade(tmp_path):
    """A folder of two files, their tasks coded by trade: the plan of the 12 open tasks, then ``three_parts``."""
    tasks = three_parts()
    planned = {trade: [task for task in held if "act_end_date" not in task] for trade, held in tasks.items()}
    for name, held, date in (("w0", planned, PLAN_DATE), ("w1", tasks, STATUS_DATE)):
        text = xer_text(every_task(held), codes=trade_codes(held), data_date=date)
        (tmp_path / f"{name}.xer").write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.oracle("standard")
def test_the_page_reads_the_demo_by_wbs_level_1(sample_dir, monkeypatch):
    """Equivalence class, a file without a task code. Counted in the text of the demo's last file (status date Monday
    2026-10-19 08:00, 7-day week, first start 31 August: 49 days of history for the 56 needed), milestones and LOE
    apart. Due by 16 November: 3 tasks of CIV, 2 of ENG. Finished: none of CIV; ENG on 15 and 28 September and 14
    October, 2 at best in 28 days; PRC on 25 September and 6 October. Under "Nothing asked", asked - best is 0 for COM
    and MEC, -2 for PRC."""
    at = _page(sample_dir, monkeypatch)
    assert "By part of the work" in [heading.value for heading in at.subheader]
    assert at.selectbox(key="pace_grouping").label == "Read by"
    assert at.selectbox(key="pace_grouping").options == ["WBS level 1"]
    assert at.segmented_control(key="pace_weeks").options == ["4 weeks", "8 weeks", "13 weeks"]
    rows = _parts(at)
    assert [part.split(" · ")[0] for part in rows["work_part"]] == ["CIV", "ENG", "COM", "MEC", "PRC"]
    assert rows["asked"].tolist() == [3, 2, 0, 0, 0]
    assert rows["best"].tolist() == [0, 2, 0, 0, 2]
    assert rows["pace_reading"].tolist() == ["Too early to compare", "Held before"] + ["Nothing asked"] * 3


@pytest.mark.oracle("standard")
def test_the_page_follows_the_window_picked(sample_dir, monkeypatch):
    """State transition: 4 weeks, 8 weeks, then none picked, which is 4 again. Counted in the same file, by 14
    December: 5 tasks of CIV, 2 of ENG, 1 of PRC. In 56 days, ENG finished 3 and PRC 2: asked - best is -1 for both."""
    at = _page(sample_dir, monkeypatch)
    _pick_eight_weeks(at)
    rows = _parts(at)
    assert [part.split(" · ")[0] for part in rows["work_part"]] == ["CIV", "ENG", "PRC", "COM", "MEC"]
    assert rows["asked"].tolist() == [5, 2, 1, 0, 0]
    assert rows["best"].tolist() == [0, 3, 2, 0, 0]
    at.segmented_control(key="pace_weeks").set_value(None).run()
    assert _parts(at)["asked"].tolist() == [3, 2, 0, 0, 0]


@pytest.mark.oracle("standard")
def test_the_page_reads_by_the_task_code_picked(site_by_trade, monkeypatch):
    """State transition, WBS level 1 then the trade: the values of the first test of this file. By hand, the baseline is
    the first file: it holds the 12 open tasks, due on the working days 1 to 12, inside one window of 20 days, 2 without
    a trade, 8 of ELE and 2 of CIV. None of those asked is missing from it."""
    at = _page(site_by_trade, monkeypatch)
    assert at.selectbox(key="pace_grouping").options == ["WBS level 1", "Trade"]
    assert _parts(at)["work_part"].tolist() == ["(project level)"]
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    rows = _parts(at)
    assert rows["work_part"].tolist() == [NO_CODE, "ELE", "CIV"]
    assert rows["last_window"].tolist() == [5, 0, 15]
    assert rows["baseline_most"].tolist() == [2, 8, 2]
    assert rows["asked_not_in_baseline"].tolist() == [0, 0, 0]


@pytest.mark.oracle("standard")
def test_the_page_follows_the_update_picked(site_by_trade, monkeypatch):
    """State transition, the last update then the first, by hand: on 30 March nothing is finished and the 12 open tasks
    are due from 29 June, 13 weeks later. The trade picked stays."""
    at = _page(site_by_trade, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    at.selectbox(key="pace_snap").select_index(0).run()
    rows = _parts(at).set_index("work_part")
    assert rows["open_tasks"].to_dict() == {"ELE": 8, "CIV": 2, NO_CODE: 2}
    assert rows["finished"].tolist() == rows["asked"].tolist() == [0, 0, 0]


@pytest.mark.oracle("standard")
def test_an_update_without_the_code_picked_is_read_by_wbs_level_1(tmp_path, monkeypatch):
    """State transition: the trade picked on the last update, then the first one, whose file has no task code."""
    tasks = asked_tasks(3)
    codes = [(task["task_code"], "Trade", "ELE") for task in tasks]
    for name, given, date in (("w0", [], PLAN_DATE), ("w1", codes, STATUS_DATE)):
        (tmp_path / f"{name}.xer").write_text(xer_text(tasks, codes=given, data_date=date), encoding="utf-8")
    at = _page(tmp_path, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    assert _parts(at)["work_part"].tolist() == ["ELE"]
    at.selectbox(key="pace_snap").select_index(0).run()
    assert at.selectbox(key="pace_grouping").value == "WBS level 1"
    assert _parts(at)["work_part"].tolist() == ["(project level)"]


@pytest.mark.oracle("standard")
def test_the_csv_says_over_how_many_weeks(site_by_trade, monkeypatch):
    """Contract: the window is not in the table of the parts, so the file alone would not say it."""
    handed_over = []
    monkeypatch.setattr(
        "xerscope.app.downloads.csv_download", lambda frame, *args, **options: handed_over.append(frame)
    )
    at = _page(site_by_trade, monkeypatch)
    handed_over.clear()
    _pick_eight_weeks(at)
    assert [set(frame["weeks"]) for frame in handed_over if "work_part" in frame] == [{8}]


@pytest.mark.oracle("standard")
def test_the_csv_says_what_the_parts_are(site_by_trade, monkeypatch):
    """Contract: a file of trades alone would not say which task code they come from."""
    handed_over = []
    monkeypatch.setattr(
        "xerscope.app.downloads.csv_download", lambda frame, *args, **options: handed_over.append(frame)
    )
    at = _page(site_by_trade, monkeypatch)
    handed_over.clear()
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    by_part = [frame for frame in handed_over if "work_part" in frame]
    assert [set(frame["split_by"]) for frame in by_part] == [{"Trade"}]
    assert by_part[0]["work_part"].tolist() == [NO_CODE, "ELE", "CIV"]


@pytest.mark.oracle("standard")
def test_the_picks_are_back_after_a_visit_to_the_gantt(site_by_trade, monkeypatch):
    """State transition: the trade and 8 weeks picked, the Gantt opened with the picks the page names, and back. In 8
    weeks, 40 working days, ELE finished 10, on days -40 to -31; CIV and the others are all in: 25 and 5."""
    at = _page(site_by_trade, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    _pick_eight_weeks(at)
    left = at.session_state[PAGE_SHOWN]
    picks = {key: at.session_state[key] for key in left["keys"]}  # as ``state.open_in_gantt`` hands them over
    at.session_state[GANTT_ORIGIN] = {"page": left["page"], "title": left["title"], "picks": picks}
    at.switch_page("views/gantt.py").run()
    at.button(key="gantt_back").click().run()
    assert at.title[0].value == "Finishes to come"
    assert at.selectbox(key="pace_grouping").value == "Trade"
    rows = _parts(at).set_index("work_part")
    assert rows["last_window"].to_dict() == {"ELE": 10, "CIV": 25, NO_CODE: 5}
