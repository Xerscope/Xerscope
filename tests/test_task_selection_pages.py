"""The round trip of a set of tasks: a check or a funnel step opens it in the Gantt, its sequence is highlighted, and
the Gantt leads back to the page it came from."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import todo, xer_text

import xerscope
from xerscope.analysis.quality.audit import funnel_table, step_rows
from xerscope.analysis.quality.task_selection import TaskSelection
from xerscope.analysis.schedule.populations import Funnel
from xerscope.app.base import ui
from xerscope.app.page import sets

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")

pytestmark = pytest.mark.oracle("property")


@pytest.fixture
def app(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def _drawn(app) -> tuple[set[str], set[str]]:
    """The tasks the Gantt draws, and those it highlights as a sequence, by row id."""
    data = json.loads(app.get("bidi_component")[0].proto.json)
    return {row["id"] for row in data["rows"] if row["kind"] == "task"}, set(data["sequence"])


def test_a_check_goes_to_the_gantt_gets_its_sequence_and_comes_back(app):
    app.switch_page("views/health.py").run()
    app.segmented_control(key="health_std").set_value("DCMA").run()  # not the default: found again on the way back
    app.toggle(key="health_expand").set_value(True).run()
    next(button for button in app.button if (button.key or "").startswith("gantt_DCMA-")).click().run()
    app.switch_page("views/gantt.py").run()
    checked, highlighted = _drawn(app)
    assert checked and not highlighted

    app.button(key="selection_chain_show").click().run()
    assert not app.exception
    drawn, highlighted = _drawn(app)
    assert highlighted and drawn == checked | highlighted and not checked & highlighted
    said = next(text.value for text in app.markdown if text.value.startswith("Showing the"))
    assert f"**{len(checked)}** task" in said and f"**{len(highlighted)}** of their sequence" in said

    app.button(key="gantt_back").click().run()
    assert not app.exception
    assert app.title[0].value == "Schedule health"
    assert app.segmented_control(key="health_std").value == "DCMA"


def test_the_gantt_opened_from_the_menu_has_nowhere_to_go_back_to(app):
    app.switch_page("views/gantt.py").run()
    assert "gantt_back" not in {button.key for button in app.button}


@pytest.mark.parametrize(("row", "tasks"), [(0, ("A", "B", "C")), (1, ("A", "C")), (2, ("C",))])
def test_a_step_picked_offers_the_tasks_it_left(monkeypatch, row, tasks):
    """Row 0 is the start, then one row per step. AppTest cannot select a row: the click is checked in a browser."""
    funnel = Funnel(pd.DataFrame({"task_code": ["A", "B", "C"]}))
    funnel.keep("not B", "xerscope", lambda rows: rows["task_code"] != "B")
    funnel.keep("only C", "xerscope", lambda rows: rows["task_code"] == "C")
    opened, labels = [], []
    monkeypatch.setattr(sets.st, "button", lambda label, **_options: not labels.append(label))
    picked = pd.DataFrame(step_rows(funnel)).iloc[[row]]
    sets.offer_step(picked, funnel, "a check", opened.append, key="demo")
    assert [selection.tasks for selection in opened] == [tasks]
    assert opened[0].label.startswith("a check")
    assert labels == [f"Show the {len(tasks)} {'task' if len(tasks) == 1 else 'tasks'} in the Gantt"]


def test_the_row_of_what_a_check_counted_is_no_step(monkeypatch):
    """The Audit page adds it under the steps: start, "not B", then the count."""
    funnel = Funnel(pd.DataFrame({"task_code": ["A", "B"]}))
    funnel.keep("not B", "xerscope", lambda rows: rows["task_code"] != "B")
    buttons = []
    monkeypatch.setattr(sets.st, "button", lambda label, **_options: buttons.append(label))
    sets.offer_step(funnel_table(funnel, 1).iloc[[2]], funnel, "a check", print, key="demo")
    assert not buttons


def test_a_table_that_is_only_read_has_no_row_selected():
    assert ui.table(pd.DataFrame({"task_code": ["A", "B"]}), key="read").empty


TWELVE_TASKS_LEFT_ONE_BY_ONE = """
import pandas as pd
import streamlit as st
from xerscope.analysis.schedule.populations import Funnel
from xerscope.analysis.quality.task_selection import TaskSelection
from xerscope.app.page import sets

codes = [f"T{number:02}" for number in range(1, 13)]
funnel = Funnel(pd.DataFrame({"task_code": codes}))
for code in codes[:-1]:
    funnel.keep(f"not {code}", "xerscope", lambda rows, code=code: rows["task_code"] != code)
sets.show_steps(funnel, "long", label="a check", open_tasks=lambda left: st.session_state.update(opened=left.tasks))
"""


def test_a_step_picked_in_a_filtered_table_is_the_step_shown(monkeypatch):
    """Twelve rows, so the table has column filters: the viewer keeps the step "not T11" and picks the one row shown.
    That step left T12 alone; the first row of the whole table, the start, has the twelve tasks."""
    first_row_shown = SimpleNamespace(selection=SimpleNamespace(rows=[0]))
    monkeypatch.setattr(ui.st, "dataframe", lambda *_shown, **_options: first_row_shown)
    page = AppTest.from_string(TWELVE_TASKS_LEFT_ONE_BY_ONE).run()
    page.text_input(key="filter:long:step").set_value("not T11").run()
    page.button(key="long:open").click().run()
    assert not page.exception
    assert page.session_state["opened"] == ("T12",)


TWELVE_TASKS_TO_OPEN = """
import pandas as pd
from xerscope.app.base import ui

ui.table(pd.DataFrame({"task_code": [f"T{number:02}" for number in range(1, 13)]}), key="tasks", open_task=print)
"""


def test_a_row_selected_then_filtered_out_is_no_longer_selected(monkeypatch):
    """The widget keeps the number of the row selected when a filter takes rows out: the second of one row is none."""
    second_row = SimpleNamespace(selection=SimpleNamespace(rows=[1]))
    monkeypatch.setattr(ui.st, "dataframe", lambda *_shown, **_options: second_row)
    page = AppTest.from_string(TWELVE_TASKS_TO_OPEN).run()
    assert [button.label for button in page.button] == ["Open T02 in the Gantt"]
    page.text_input(key="filter:tasks:task_code").set_value("T03").run()
    assert not page.exception
    assert not page.button


def _has_a_step_picked(app) -> bool:
    return any((button.key or "").startswith("funnel:") for button in app.button)


@pytest.mark.parametrize(("standard", "picked", "other"), [("P6", "P6-01", "P6-04"), ("DCMA", "DCMA-01", "DCMA-08")])
def test_a_step_picked_on_one_check_is_not_picked_on_another(app, standard, picked, other):
    """The population tables of DCMA-01 and DCMA-08 are equal on the demo series, those of P6-01 and P6-04 are not.
    AppTest has no browser: the selection of the second row is written in the session, where Streamlit keeps the one
    the browser sends."""
    app.switch_page("views/audit.py").run()
    app.segmented_control(key="audit_std").set_value(standard).run()
    app.selectbox(key=f"audit_check:{standard}").set_value(picked).run()
    grid = next(table for table in app.dataframe if (table.key or "").startswith("funnel:"))
    app.session_state[grid.key] = {"selection": {"rows": [1], "columns": [], "cells": []}}
    app.run()
    assert _has_a_step_picked(app)
    app.selectbox(key=f"audit_check:{standard}").set_value(other).run()
    assert not app.exception
    assert not _has_a_step_picked(app)


def test_level_of_effort_sent_to_the_gantt_is_drawn_although_hide_loe_is_on(tmp_path, monkeypatch):
    """L1 and L2, level of effort, sent as DECM 06A210a sends them: both drawn. Once "Show all" drops them,
    "Hide LOE" leaves them out again."""
    loe = [todo(code, task_type="TT_LOE") for code in ("L1", "L2")]
    links = [("L1", "T", "FS", 0), ("L2", "T", "FS", 0)]
    (tmp_path / "w1.xer").write_text(xer_text([*loe, todo("T")], links), encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.session_state["gantt_focus"] = TaskSelection("06A210a", ("L1", "L2"))
    at.switch_page("views/gantt.py").run()
    assert not at.exception
    assert _drawn(at)[0] == {"a:L1", "a:L2"}
    at.button(key="gantt_focus_clear").click().run()
    assert _drawn(at)[0] == {"a:T"}
