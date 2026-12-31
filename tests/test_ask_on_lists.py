"""Ask on the pages that list tasks: the changelog, the milestone trend and the checks' lists.

Two updates of one plan. CIV: A, B ("Rebar"), M1 (finish milestone); MEC: C, M2 (finish milestone); X (CIV) is only
in the first. Between them B, C and M1 finish later, X is deleted, and the link B to C is added.
"""

from __future__ import annotations

import gc
from pathlib import Path

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import FM, todo, xer_text

import xerscope
from xerscope.analysis import query
from xerscope.analysis.schedule.task_filters import rows_of_tasks
from xerscope.analysis.updates.progress import codes_to_follow

pytestmark = pytest.mark.oracle("property")
APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
CODES = [("A", "CIV"), ("B", "CIV"), ("M1", "CIV"), ("C", "MEC"), ("M2", "MEC")]


def _plan(finish_day: int, late: int) -> list[dict]:
    def dates(day: int) -> dict:
        return {"early_start_date": "2026-03-10 08:00", "early_end_date": f"2026-03-{day} 17:00"}

    float_hr = {"total_float_hr_cnt": "80"}
    return [
        todo("A", **float_hr, **dates(finish_day)),
        todo("B", task_name="Rebar", total_float_hr_cnt="-8", **dates(finish_day + late)),
        todo("C", **float_hr, **dates(finish_day + late)),
        todo("M1", **FM, **float_hr, early_end_date=f"2026-03-{finish_day + late} 17:00"),
        todo("M2", **FM, **float_hr, early_end_date=f"2026-03-{finish_day} 17:00"),
    ]


@pytest.fixture
def app(tmp_path, monkeypatch) -> AppTest:
    codes = [(task, "Discipline", value) for task, value in CODES]
    first = xer_text(
        [*_plan(20, 0), todo("X", total_float_hr_cnt="80")],
        codes=[*codes, ("X", "Discipline", "CIV")],
        data_date="2026-03-02 08:00",
    )
    second = xer_text(_plan(20, 4), [("B", "C", "FS", 0)], codes=codes, data_date="2026-03-09 08:00")
    (tmp_path / "a.xer").write_text(first, encoding="utf-8")
    (tmp_path / "b.xer").write_text(second, encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def _ask(at: AppTest, page: str, sentence: str) -> None:
    at.text_input(key=f"{page}_ask").set_value(sentence).run()
    at.button(key=f"{page}_ask_apply").click().run()
    assert not at.exception, [error.value for error in at.exception]


def _codes(at: AppTest, column: str) -> set[str]:
    """The Task IDs of the tables that have ``column``."""
    return {code for table in at.dataframe if column in table.value for code in table.value["task_code"].dropna()}


def test_a_row_is_about_a_task_by_its_own_id_or_either_end_of_a_relationship():
    links = pd.DataFrame({"pred_code": ["A", "B", "C"], "succ_code": ["B", "C", "D"]})
    assert rows_of_tasks(links, {"B"}).index.tolist() == [0, 1]
    tasks = pd.DataFrame({"task_code": ["A", None, "B"]})
    assert rows_of_tasks(tasks, {"B"}).index.tolist() == [2]
    assert rows_of_tasks(tasks, None) is tasks and rows_of_tasks(tasks, set()).empty


def _populations() -> list[query.Population]:
    gc.collect()
    return [kept for kept in gc.get_objects() if type(kept) is query.Population]


def test_the_session_keeps_no_population_once_the_page_has_run(app):
    """A population holds the tasks and the words of every name: its life is the page run."""
    before = _populations()
    app.switch_page("views/tasks.py").run()
    app.text_input(key="tasks_ask").set_value("rebar").run()
    assert not app.exception, [error.value for error in app.exception]
    assert app.selectbox(key="tasks_ask_slot:0").value  # the list was drawn from a population
    assert [kept for kept in _populations() if all(kept is not old for old in before)] == []


def test_the_changelog_lists_the_changes_of_the_tasks_asked_for(app):
    app.switch_page("views/changelog.py").run()
    assert {"B", "C", "M1", "X"} <= _codes(app, "field")
    log = next(table.value for table in app.dataframe if "field" in table.value)
    assert "Project" not in set(log["category"])  # the finish and its shift are the cards above
    _ask(app, "changelog", "civ")
    assert _codes(app, "field") == {"B", "M1"}  # not C, a MEC task; not X, which the newer update does not hold
    assert any("tasks deleted since" in caption.value for caption in app.caption)


def test_the_trend_follows_the_milestones_first_then_the_latest_finishes():
    tasks = pd.DataFrame(
        {
            "task_code": ["A", "M1", "B", "M2"],
            "is_milestone": [False, True, False, True],
            "finish": pd.to_datetime(["2026-03-20", "2026-03-02", "2026-03-27", "2026-03-09"]),
        }
    )
    assert codes_to_follow(tasks, 3) == ["M2", "M1", "B"]


def test_the_milestone_trend_follows_the_tasks_asked_for_milestones_first(app):
    app.switch_page("views/milestones.py").run()
    assert _codes(app, "slip_wd") == {"M1", "M2"}
    _ask(app, "mta", "civ")
    slips = next(table.value for table in app.dataframe if "slip_wd" in table.value)
    assert set(slips["task_code"]) == {"A", "B", "M1"}
    assert any(caption.value.startswith("3 of the 3 tasks asked for") for caption in app.caption)
    app.button(key="mta_ask_clear").click().run()
    assert _codes(app, "slip_wd") == {"M1", "M2"}  # the picks made before are back


@pytest.mark.parametrize(
    ("page", "field"),
    [("tasks", "tasks"), ("ppc", "ppc"), ("changelog", "changelog"), ("milestones", "mta"), ("health", "health")],
)
def test_critical_reads_the_same_tasks_on_every_page(app, page, field):
    """ "critical" read the Gantt's category column, which the other pages lacked: 0 task, silently. B has -8 h of
    total float, every other task 80 h: B alone is critical, in both updates."""
    app.switch_page(f"views/{page}.py").run()
    app.text_input(key=f"{field}_ask").set_value("critical").run()
    assert not app.exception, [error.value for error in app.exception]
    assert app.button(key=f"{field}_ask_apply").label == "Show 1 task"


@pytest.mark.parametrize(
    ("sentence", "shown"),
    [
        ("without successor", "Without successor · 4"),  # A, C, M1, M2: B to C is the only link
        ("no predecessor", "Without predecessor · 4"),
        ("not critical", "Not critical · 4"),  # B alone has a negative total float
        ("sans successeur", "Without successor · 4"),
        ("non critique", "Not critical · 4"),
        ("sauf rebar", 'Not: Name contains "rebar" · 4'),
        ("not (critical or milestones)", "Not critical · 2"),  # A and C
        ("not (civ and rebar)", "Not together: Discipline: CIV · 4"),  # all but the one CIV rebar task
    ],
)
def test_the_list_of_a_negated_word_says_what_it_filters(app, sentence, shown):
    app.switch_page("views/tasks.py").run()
    app.text_input(key="tasks_ask").set_value(sentence).run()
    assert not app.exception, [error.value for error in app.exception]
    lists = [box for box in app.selectbox if box.key.startswith("tasks_ask_slot:")]
    assert lists[0].options[0] == shown


def test_a_period_let_go_is_said(app):
    app.switch_page("views/tasks.py").run()
    app.text_input(key="tasks_ask").set_value("civ in May").run()  # every task is in March 2026
    assert not app.exception, [error.value for error in app.exception]
    assert app.button(key="tasks_ask_apply").label == "Show 3 tasks"  # A, B, M1: the period is let go
    said = "No task falls in these dates with the other filters: the dates are left out."
    assert said in [caption.value for caption in app.caption]
    app.text_input(key="tasks_ask").set_value("civ in March").run()
    assert said not in [caption.value for caption in app.caption]


NO_TASK = "No task falls in these dates with the other filters: the dates are left out."
NONE_LEFT = "With the other filters, excluding these dates leaves no task: the dates are left out."


def test_a_negated_period_let_go_is_not_said_to_hold_no_task(app):
    app.switch_page("views/tasks.py").run()
    app.text_input(key="tasks_ask").set_value("civ not in March").run()  # every CIV task falls in March
    assert not app.exception, [error.value for error in app.exception]
    captions = [caption.value for caption in app.caption]
    assert NONE_LEFT in captions and NO_TASK not in captions


@pytest.mark.parametrize(
    "sentence",
    [
        "civ starting in March finishing in May",
        "civ starting in May finishing in March",
        "starting in March finishing in May",
        "starting in May finishing in March",
    ],
)
def test_only_the_period_that_holds_no_task_is_let_go(app, sentence):
    app.switch_page("views/tasks.py").run()
    app.text_input(key="tasks_ask").set_value(sentence).run()
    assert not app.exception, [error.value for error in app.exception]
    boxes = [box for box in app.selectbox if box.key.startswith("tasks_ask_slot:") and box.label == "Dates"]
    picked = {"May" if "/05/2026" in box.options[0] else "March": box.value for box in boxes}
    assert picked["May"] == "(left out)" and picked["March"] != "(left out)"
    assert [caption.value for caption in app.caption].count(NO_TASK) == 1
    assert app.button(key="tasks_ask_apply").label != "Show 0 tasks"


def test_the_lists_of_the_checks_follow_the_sentence_and_their_results_do_not(app):
    app.switch_page("views/health.py").run()
    titles = [expander.label for expander in app.expander]
    whole = _flagged(app)
    _ask(app, "health", "rebar")
    assert [expander.label for expander in app.expander] == titles
    kept = _flagged(app)
    assert any(len(kept.get(key, ())) < len(rows) for key, rows in whole.items())
    for rows in kept.values():
        ends = rows[[column for column in ("task_code", "pred_code", "succ_code") if column in rows]]
        assert (ends == "B").any(axis=1).all()
    assert any("asked for, of " in text.value for text in app.markdown)


def _flagged(at: AppTest) -> dict[str, pd.DataFrame]:
    """The list of each check on the page, by its table's key."""
    return {
        table.key: table.value for table in at.dataframe if str(table.key).startswith("flag_") and not table.value.empty
    }


def test_the_trend_says_one_task_asked_for_in_the_singular(app):
    app.switch_page("views/milestones.py").run()
    _ask(app, "mta", "rebar")
    assert any(caption.value.startswith("1 of the 1 task asked for is followed") for caption in app.caption)
