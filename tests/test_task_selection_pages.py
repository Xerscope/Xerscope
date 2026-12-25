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

import xerscope
from xerscope.analysis.populations import Funnel
from xerscope.app import sets, state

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


@pytest.mark.parametrize(
    ("page", "file"), [("pace", "progress/pace.py"), ("gantt", "gantt.py")], ids=["in a folder", "at the root"]
)
def test_a_page_is_opened_by_its_file_name_whichever_folder_holds_it(tmp_path, monkeypatch, page, file):
    """Equivalence partitions: a page in a folder of ``views/``, a page at its root."""
    (tmp_path / "progress").mkdir()
    for held in ("gantt.py", "progress/pace.py"):
        (tmp_path / held).touch()
    opened = []
    monkeypatch.setattr(state, "VIEWS", tmp_path)
    monkeypatch.setattr(state.st, "switch_page", opened.append)
    state.go_to(page)
    assert opened == [tmp_path / file]


def test_no_two_pages_have_the_same_file_name():
    """A page is opened by its file name (``state.go_to``), and Streamlit makes its address from it."""
    names = [path.stem for path in (Path(xerscope.__file__).parent / "app" / "views").rglob("*.py")]
    assert names and sorted(names) == sorted(set(names))


@pytest.mark.parametrize(("row", "tasks"), [(0, ("A", "B", "C")), (1, ("A", "C")), (2, ("C",))])
def test_a_step_picked_offers_the_tasks_it_left(monkeypatch, row, tasks):
    """Row 0 is the start, then one row per step. AppTest cannot select a row: the click is checked in a browser."""
    funnel = Funnel(pd.DataFrame({"task_code": ["A", "B", "C"]}))
    funnel.keep("not B", "xerscope", lambda rows: rows["task_code"] != "B")
    funnel.keep("only C", "xerscope", lambda rows: rows["task_code"] == "C")
    opened, labels = [], []
    monkeypatch.setattr(sets.st, "button", lambda label, **_options: not labels.append(label))
    event = SimpleNamespace(selection=SimpleNamespace(rows=[row]))
    sets.offer_step(event, funnel, "a check", opened.append, key="demo")
    assert [selection.tasks for selection in opened] == [tasks]
    assert opened[0].label.startswith("a check")
    assert labels == [f"Show the {len(tasks)} {'task' if len(tasks) == 1 else 'tasks'} in the Gantt"]
