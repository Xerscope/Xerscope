"""Completion rate, the tasks forecast to finish: which tasks make the number, and what each step left out.

Sources. The population leaves out milestones and level of effort, as BEI does (DCMA 14-Point, check 14). ADR-0047 for
the set of tasks that travels from a page to the Gantt and back. The number the tasks make is the one of ``test_pace``
and ``test_pace_by_part``, whose clock is used here: Monday to Friday, 8 h, status date Monday 2026-06-29 08:00;
working day -1 is Friday 26 June, 1 is Monday 29 June; 4, 8 and 13 weeks are 20, 40 and 65 working days, and the first
end on Monday 2026-07-27 08:00. The steps, their order and the order of the tasks are definitions of the project. Every
expected value is counted by hand in its docstring.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from test_pace import STATUS_DATE, finished_on, open_until, update_of, working_day
from test_pace_by_part import NO_CODE, PLAN_DATE, due_together, every_task, three_parts, trade_codes
from xerkit import FM, ROOT_WBS, todo, xer_text

from xerscope.analysis.against_baseline.completion_rate import asked_finishes, pace
from xerscope.analysis.against_baseline.variance_by_group import WBS_LEVEL_1
from xerscope.anonymize import Anonymizer
from xerscope.app.base import ui

COLUMNS = ["task_code", "task_name", "start", "finish", "due_before", "pct_complete", "total_float_d", "wbs_code"]
WHOLE_PROJECT = "The whole project"
UNDATED = {"early_start_date": "", "early_end_date": ""}  # xerkit leaves the other dates of an open task empty


def removed_by_step(funnel) -> list[tuple[str, ...]]:
    """The Activity IDs each step took out, step after step."""
    return [tuple(sorted(step.removed["task_code"])) for step in funnel.steps]


def one_task_per_step() -> list[dict]:
    """Eight tasks: one for each of the five steps to take out, then three to keep, the last due first."""
    return [
        *finished_on([-1], "FINISHED"),
        *open_until("2026-07-01 17:00", prefix="MILESTONE", **FM),
        *open_until("2026-07-01 17:00", prefix="LOE", task_type="TT_LOE"),
        todo("UNDATED", **UNDATED),
        *open_until("2026-07-27 08:01", prefix="AFTER"),
        *open_until("2026-07-27 08:00", prefix="END"),
        *open_until("2026-07-01 17:00", prefix="JULY"),
        *open_until("2026-06-26 17:00", prefix="LATE"),
    ]


# --- The steps -------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_each_step_takes_out_its_own_task():
    """Equivalence class, by hand: 8 tasks. Milestones -1, level of effort -1, complete -1, no finish -1, due after 27
    July 08:00 -1 (AFTER1, one minute later): 7, 6, 5, 4 and 3 left."""
    update = update_of(one_task_per_step())
    assert pd.isna(update.by_code.loc["UNDATED", "finish"])  # no other date of the file stands in for it
    funnel = asked_finishes.finishes_asked_funnel(update, 4)
    assert funnel.start == 8
    assert removed_by_step(funnel) == [("MILESTONE1",), ("LOE1",), ("FINISHED0",), ("UNDATED",), ("AFTER1",)]
    assert [step.left for step in funnel.steps] == [7, 6, 5, 4, 3]


@pytest.mark.oracle("standard")
def test_each_step_says_what_it_keeps():
    """Contract: the three exclusions under the names every page gives them, then the two dates. The last step names the
    end of the window, 27 July. None is a rule of a published standard."""
    steps = asked_finishes.finishes_asked_funnel(update_of(one_task_per_step()), 4).steps
    labels = [step.label for step in steps]
    assert labels[:4] == ["not milestone", "not level of effort", "not complete", "with a finish date"]
    assert labels[4].startswith("due by ") and "27" in labels[4]
    assert {step.source for step in steps} == {"xerscope"}


@pytest.mark.oracle("standard")
def test_a_part_of_the_work_is_a_first_step():
    """Equivalence class, by hand: of 4 tasks due on 3 July, 1 of CIV and 1 without a trade leave at the first step; the
    2 of ELE pass the five others."""
    tasks = {"ELE": due_together(2, "E"), "CIV": due_together(1, "C"), NO_CODE: due_together(1, "N")}
    update = update_of(every_task(tasks), codes=trade_codes(tasks))
    funnel = asked_finishes.finishes_asked_funnel(update, 4, asked_finishes.WorkPart("Trade", "ELE"))
    assert funnel.start == 4
    assert removed_by_step(funnel) == [("C1", "N1"), (), (), (), (), ()]
    assert funnel.steps[0].label == "Trade: ELE"
    assert funnel.rows["task_code"].tolist() == ["E1", "E2"]


# --- The tasks -------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_tasks_come_with_their_dates_their_progress_and_their_float():
    """Contract, by hand: one task from 1 to 3 July, not started; 40 hours of float on a day of 8 hours are 5 days."""
    task = todo(
        "O1", task_name="Pull cables", early_start_date="2026-07-01 08:00", early_end_date="2026-07-03 17:00",
        total_float_hr_cnt="40",
    )  # fmt: skip
    rows = asked_finishes.finishes_asked_funnel(update_of([task]), 4).rows
    assert rows.columns.tolist() == COLUMNS
    assert rows.iloc[0][COLUMNS[:-1]].tolist() == [
        "O1", "Pull cables", pd.Timestamp("2026-07-01 08:00"), pd.Timestamp("2026-07-03 17:00"), False, 0, 5.0,
    ]  # fmt: skip


@pytest.mark.oracle("standard")
def test_the_tasks_already_due_come_first():
    """Equivalence class, by hand: 26 June, 1 July, 27 July, the reverse of the file. Only the first is before the
    status date, 29 June."""
    rows = asked_finishes.finishes_asked_funnel(update_of(one_task_per_step()), 4).rows
    assert rows["task_code"].tolist() == ["LATE1", "JULY1", "END1"]
    assert rows["due_before"].tolist() == [True, False, False]


@pytest.mark.oracle("standard")
def test_tasks_due_together_come_by_activity_id():
    """Decision table, by hand: Z1 is due on day 2, before B1 and A1, due together on day 3."""
    day_3 = f"{working_day(3)} 17:00"
    tasks = (
        open_until(day_3, prefix="B") + open_until(day_3, prefix="A") + open_until(f"{working_day(2)} 17:00", 1, "Z")
    )
    assert asked_finishes.finishes_asked_funnel(update_of(tasks), 4).rows["task_code"].tolist() == ["Z1", "A1", "B1"]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("finish", "due_before"), [("2026-06-29 08:00", True), ("2026-06-29 08:01", False)])
def test_a_finish_at_the_status_date_is_already_due(finish, due_before):
    """Boundary: "Already due" of the table above counts the finishes on or before the status date, 29 June 08:00."""
    rows = asked_finishes.finishes_asked_funnel(update_of(open_until(finish)), 4).rows
    assert rows["due_before"].tolist() == [due_before]


@pytest.mark.oracle("standard")
def test_a_site_with_nothing_open_has_no_task_to_list():
    """Equivalence class: the only task is complete."""
    rows = asked_finishes.finishes_asked_funnel(update_of(finished_on([-1])), 4).rows
    assert rows.empty and rows.columns.tolist() == COLUMNS


# --- A part of the work ----------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_each_task_of_the_file_is_in_one_trade():
    """Decision table, by hand: 2 tasks of ELE, one of them a milestone, 1 finished task of CIV, 2 without a trade, one
    of them a level of effort. The part says whose a task is, not whether it counts."""
    day = f"{working_day(5)} 17:00"
    tasks = {
        "ELE": due_together(1, "E") + open_until(day, prefix="EM", **FM),
        "CIV": finished_on([-1], "C"),
        NO_CODE: due_together(1, "N") + open_until(day, prefix="NL", task_type="TT_LOE"),
    }
    update = update_of(every_task(tasks), codes=trade_codes(tasks))
    assert {trade: asked_finishes.WorkPart("Trade", trade).tasks(update) for trade in tasks} == {
        "ELE": {"E1", "EM1"}, "CIV": {"C0"}, NO_CODE: {"N1", "NL1"},
    }  # fmt: skip


@pytest.mark.oracle("standard")
def test_a_task_with_two_trades_is_in_the_part_that_names_both():
    """Equivalence class: O1 has the values CIV and ELE; the table above counts it under "CIV + ELE" alone."""
    codes = [("O1", "Trade", "ELE"), ("O1", "Trade", "CIV"), ("O2", "Trade", "ELE")]
    update = update_of(due_together(2, "O"), codes=codes)
    assert asked_finishes.WorkPart("Trade", "CIV + ELE").tasks(update) == {"O1"}
    assert asked_finishes.WorkPart("Trade", "ELE").tasks(update) == {"O2"}


# --- Relations with the number asked ---------------------------------------------------------------------------------


def mixed_site():
    """An update whose trades and WBS cut it differently, with a task of every kind the count leaves out.

    ``three_parts`` has 12 tasks due on the working days 1 to 12. Added: LATE1 due since 26 June and BOTH1, of two
    trades, on day 2; one task on each of the days 25 and 30 (weeks 5 to 8), 45 and 64 (weeks 9 to 13) and 70 (after
    them); a milestone, a level of effort and an undated task."""
    tasks = three_parts()
    late, both = (open_until(f"{working_day(day)} 17:00", prefix=name) for day, name in ((-1, "LATE"), (2, "BOTH")))
    in_july = f"{working_day(3)} 17:00"
    tasks["ELE"] += late + [
        due for day in (64, 70) for due in open_until(f"{working_day(day)} 17:00", prefix=f"E{day}-")
    ]
    tasks["CIV"] += [due for day in (25, 45) for due in open_until(f"{working_day(day)} 17:00", prefix=f"C{day}-")]
    tasks["ELE"] += open_until(in_july, prefix="MILESTONE", **FM) + [todo("UNDATED", **UNDATED)]
    tasks["CIV"] += open_until(in_july, prefix="LOE", task_type="TT_LOE")
    tasks[NO_CODE] += open_until(f"{working_day(30)} 17:00", prefix="N30-")
    codes = [*trade_codes(tasks), ("BOTH1", "Trade", "ELE"), ("BOTH1", "Trade", "CIV")]
    node = {"wbs_id": "11", "proj_id": "1", "wbs_short_name": "Z1", "wbs_name": "Zone 1", "proj_node_flag": "N",
            "parent_wbs_id": "10"}  # fmt: skip
    in_two_branches = [
        task | {"wbs_id": "11" if number % 2 else "10"} for number, task in enumerate(every_task(tasks) + both)
    ]
    return update_of(in_two_branches, codes=codes, wbs=[*ROOT_WBS, node])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("weeks", "asked"), [(4, 14), (8, 16), (13, 18)])
def test_the_tasks_are_as_many_as_the_project_is_asked(weeks, asked):
    """Metamorphic relation, and by hand on ``mixed_site``: 12 + LATE1 + BOTH1 = 14 in 4 weeks, two more in 8, two more
    in 13."""
    site = mixed_site()
    whole = pace.pace_of_project(site, None, windows=(weeks,)).iloc[0]
    rows = asked_finishes.finishes_asked_funnel(site, weeks).rows
    assert (len(rows), whole["forecast_finishes"]) == (asked, asked)
    assert rows["due_before"].sum() == whole["already_due"] == 1


@pytest.mark.oracle("property")
@pytest.mark.parametrize("weeks", [4, 8, 13])
@pytest.mark.parametrize(("grouping", "part_count"), [("Trade", 4), (WBS_LEVEL_1, 2)])
def test_the_tasks_of_a_part_are_as_many_as_its_row_says(grouping, part_count, weeks):
    """Metamorphic relation, on each row of the table by part: ELE, CIV, both and none; the project node and Zone 1."""
    site = mixed_site()
    parts = pace.pace_by_part(site, None, grouping, weeks).set_index("work_part")
    assert len(parts) == part_count
    listed = {
        part: asked_finishes.finishes_asked_funnel(site, weeks, asked_finishes.WorkPart(grouping, part)).rows
        for part in parts.index
    }
    assert {part: len(rows) for part, rows in listed.items()} == parts["forecast_finishes"].to_dict()
    assert {part: rows["due_before"].sum() for part, rows in listed.items()} == parts["already_due"].to_dict()


@pytest.mark.oracle("property")
def test_a_longer_window_holds_the_tasks_of_a_shorter_one():
    """Metamorphic relation; strict here, as ``mixed_site`` has tasks due in weeks 5 to 8 and 9 to 13."""
    site = mixed_site()
    in_4, in_8, in_13 = (
        set(asked_finishes.finishes_asked_funnel(site, weeks).rows["task_code"]) for weeks in (4, 8, 13)
    )
    assert in_4 < in_8 < in_13


@pytest.mark.oracle("property")
def test_an_anonymised_export_names_no_task_and_keeps_the_dates():
    """The Activity IDs and the names go; what is already due stays."""
    task = todo("SECRET-1", task_name="Secret works", early_end_date=f"{working_day(-1)} 17:00")
    rows = asked_finishes.finishes_asked_funnel(update_of([task]), 4).rows
    anonymous = Anonymizer().frame(rows)
    assert "secret" not in anonymous.to_csv().lower()
    assert anonymous["due_before"].tolist() == [True]
    assert anonymous["finish"].tolist() == [pd.Timestamp("2026-06-26 17:00")]


# --- The page --------------------------------------------------------------------------------------------------------


def _page(folder, monkeypatch) -> AppTest:
    """Completion rate on the latest file of ``folder``, against its first one."""
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/progress/pace.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _asked(at: AppTest) -> list[str]:
    """The Activity IDs of the table of the tasks asked for, in the order shown; none when it is not drawn."""
    assert not at.exception, [error.value for error in at.exception]
    shown = [frame.value for frame in at.dataframe if "due_before" in frame.value]
    assert len(shown) <= 1
    return shown[0]["task_code"].tolist() if shown else []


def _steps_grid_id(at: AppTest) -> str:
    """The identity of the table of the steps, under which Streamlit keeps the number of the row selected."""
    return next(frame.proto.id for frame in at.dataframe if {"step", "removed"} <= set(frame.value.columns))


def _captions(at: AppTest) -> list[str]:
    return [caption.value for caption in at.caption]


def _part_starting_with(at: AppTest, code: str) -> str:
    """The option of "Part of the work" whose WBS code is ``code``."""
    return next(option for option in at.selectbox(key="pace_part").options if option.startswith(code))


def _pick_part(at: AppTest, part: str) -> None:
    at.selectbox(key="pace_part").set_value(part).run()


def _pick_weeks(at: AppTest, weeks: int) -> None:
    """Pick a window, whether the options are texts or numbers written as texts."""
    window = at.segmented_control(key="pace_weeks")
    window.set_value(weeks if isinstance(window.value, int) else f"{weeks} weeks").run()


def _select_last_step(monkeypatch) -> None:
    """Select the last row of a funnel's table: AppTest cannot, the click itself is checked in a browser."""
    drawn = ui.st.dataframe

    def dataframe(data=None, **options):
        shown = drawn(data, **options)
        if list(getattr(data, "columns", [])) != ["step", "source", "removed", "left"]:
            return shown
        return SimpleNamespace(selection=SimpleNamespace(rows=[len(data) - 1]))

    monkeypatch.setattr(ui.st, "dataframe", dataframe)


@pytest.fixture
def two_updates(tmp_path):
    """A folder of two updates coded by trade: CIV alone on 30 March, CIV and ELE at the status date, where CIV is asked
    1 task and ELE 2."""
    first = {"CIV": due_together(1, "C")}
    second = first | {"ELE": due_together(2, "E")}
    for name, tasks, date in (("w0", first, PLAN_DATE), ("w1", second, STATUS_DATE)):
        text = xer_text(every_task(tasks), codes=trade_codes(tasks), data_date=date)
        (tmp_path / f"{name}.xer").write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.oracle("standard")
def test_the_page_lists_the_tasks_asked_of_the_whole_project(sample_dir, monkeypatch):
    """Equivalence class, counted in the text of the demo's last file (status date Monday 2026-10-19 08:00). Milestones
    and level of effort apart, open and due by 16 November 08:00: E1030 on 21 October, E1050 on the 26th, C3020 on the
    30th, C3040 on 3 November, C3045 on the 13th; the next, C3030, is due on the 19th."""
    at = _page(sample_dir, monkeypatch)
    assert "Tasks forecast to finish" in [heading.value for heading in at.subheader]
    picker = at.selectbox(key="pace_part")
    assert (picker.label, picker.value) == ("Part of the work", WHOLE_PROJECT)
    assert _asked(at) == ["E1030", "E1050", "C3020", "C3040", "C3045"]


@pytest.mark.oracle("standard")
def test_the_page_offers_the_parts_of_the_table_above(sample_dir, monkeypatch):
    """Contract: the whole project, then the parts in the order of the table by part. CIV, whose history is too short
    for a row, keeps its place, second by its float: its tasks can still be listed."""
    at = _page(sample_dir, monkeypatch)
    by_part = next(frame.value for frame in at.dataframe if "work_part" in frame.value)
    whole, first, without_a_row, *others = at.selectbox(key="pace_part").options
    assert (whole, without_a_row.split(" · ")[0]) == (WHOLE_PROJECT, "CIV")
    assert [first, *others] == by_part["work_part"].tolist()


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("code", "asked"), [("CIV", ["C3020", "C3040", "C3045"]), ("ENG", ["E1030", "E1050"]), ("COM", [])]
)
def test_a_part_picked_gives_its_own_tasks(sample_dir, monkeypatch, code, asked):
    """State transition, whole project then a part: the five tasks above by the WBS of the file, C under CIV and E under
    ENG; none of COM is due before 2027."""
    at = _page(sample_dir, monkeypatch)
    _pick_part(at, _part_starting_with(at, code))
    assert _asked(at) == asked


@pytest.mark.oracle("standard")
def test_an_empty_list_says_whose_tasks_were_looked_for_and_what_was_left_out(tmp_path, monkeypatch):
    """State transition, project, part, longer window: CIV* has a milestone due on 1 July, which the count leaves out,
    and a task due on 30 September, 13 weeks and 2 days after the status date. The star is shown as a star."""
    tasks = {"CIV*": open_until("2026-07-01 17:00", prefix="M", **FM) + open_until("2026-09-30 17:00", prefix="O")}
    text = xer_text(every_task(tasks), codes=trade_codes(tasks), data_date=STATUS_DATE)
    (tmp_path / "w0.xer").write_text(text, encoding="utf-8")
    at = _page(tmp_path, monkeypatch)
    said = "{}: no open task is forecast to finish in the next {} weeks, milestones and level of effort left out."
    assert _asked(at) == [] and said.format(WHOLE_PROJECT, 4) in _captions(at)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    _pick_part(at, "CIV*")
    assert _asked(at) == [] and said.format(r"CIV\*", 4) in _captions(at)
    _pick_weeks(at, 8)
    assert _asked(at) == [] and said.format(r"CIV\*", 8) in _captions(at)


@pytest.mark.oracle("standard")
def test_the_part_picked_stays_when_the_window_changes(sample_dir, monkeypatch):
    """State transition, 4 weeks then 8, where the parts come in another order. Of PRC, nothing is due by 16 November;
    by 14 December, P2050 on 25 November, and P2030 only on 18 December."""
    at = _page(sample_dir, monkeypatch)
    part = _part_starting_with(at, "PRC")
    _pick_part(at, part)
    assert _asked(at) == []
    _pick_weeks(at, 8)
    assert at.selectbox(key="pace_part").value == part
    assert _asked(at) == ["P2050"]


@pytest.mark.oracle("standard")
def test_a_part_another_grouping_lacks_gives_way_to_the_whole_project(two_updates, monkeypatch):
    """State transition: ELE picked in the trades, 2 tasks; then WBS level 1, which has no ELE: the 3 tasks."""
    at = _page(two_updates, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    _pick_part(at, "ELE")
    assert _asked(at) == ["E1", "E2"]
    at.selectbox(key="pace_grouping").set_value(WBS_LEVEL_1).run()
    assert at.selectbox(key="pace_part").value == WHOLE_PROJECT
    assert _asked(at) == ["C1", "E1", "E2"]


@pytest.mark.oracle("standard")
def test_a_part_another_update_lacks_gives_way_to_the_whole_project(two_updates, monkeypatch):
    """State transition: ELE picked on the last update, then the first one, coded by trade too, without ELE. On 30 March
    its one task, due on 3 July, is 13 weeks and 4 days away: none is asked in 4 weeks."""
    at = _page(two_updates, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    _pick_part(at, "ELE")
    at.selectbox(key="pace_snap").select_index(0).run()
    assert at.selectbox(key="pace_grouping").value == "Trade"
    assert at.selectbox(key="pace_part").value == WHOLE_PROJECT
    assert _asked(at) == []


@pytest.mark.oracle("standard")
def test_the_csv_holds_the_tasks_of_the_part_picked(two_updates, monkeypatch):
    """Contract: the file handed over is the table shown, here the 2 tasks of ELE."""
    handed_over = []
    monkeypatch.setattr(
        "xerscope.app.page.downloads.csv_download", lambda frame, *args, **options: handed_over.append(frame)
    )
    at = _page(two_updates, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    handed_over.clear()
    _pick_part(at, "ELE")
    assert [frame["task_code"].tolist() for frame in handed_over if "due_before" in frame] == [["E1", "E2"]]


@pytest.mark.oracle("standard")
def test_a_step_selected_for_the_project_is_not_kept_for_a_part(sample_dir, monkeypatch):
    """State transition, project, part, project. A part puts its own step first, so row 5, "due by" of the project, is
    "with a finish date" of a part. Streamlit keeps the number of the row under the table's identity
    (``elements/arrow.py``: "selections can become orphaned when the data changes"): the two have one each."""
    at = _page(sample_dir, monkeypatch)
    of_the_project = _steps_grid_id(at)
    _pick_part(at, _part_starting_with(at, "CIV"))
    assert _steps_grid_id(at) != of_the_project
    _pick_part(at, WHOLE_PROJECT)
    assert _steps_grid_id(at) == of_the_project


@pytest.mark.oracle("standard")
def test_the_last_step_opens_its_tasks_in_the_gantt_which_leads_back_to_the_same_part(sample_dir, monkeypatch):
    """State transition, page, Gantt, page: the 3 tasks of CIV are drawn alone, then the part is picked again."""
    at = _page(sample_dir, monkeypatch)
    part = _part_starting_with(at, "CIV")
    _pick_part(at, part)
    assert "Population, step by step" in [expander.label for expander in at.expander]
    _select_last_step(monkeypatch)
    at.run()
    next(button for button in at.button if button.label == "Show the 3 tasks in the Gantt").click().run()
    at.switch_page("views/gantt.py").run()
    assert not at.exception, [error.value for error in at.exception]
    drawn = json.loads(at.get("bidi_component")[0].proto.json)["rows"]
    assert {row["id"] for row in drawn if row["kind"] == "task"} == {"a:C3020", "a:C3040", "a:C3045"}
    said = next(text.value for text in at.markdown if text.value.startswith("Showing the "))
    assert said.startswith(f"Showing the **3** tasks of **Forecast finishes, {ui.md_text(part)} · due by ")
    back = at.button(key="gantt_back")
    assert back.label == "Back to Completion rate"
    back.click().run()
    assert at.title[0].value == "Completion rate"
    assert at.selectbox(key="pace_part").value == part
    assert _asked(at) == ["C3020", "C3040", "C3045"]
