"""The Baseline window asks for the baseline: it proposes none, waits for the choice, and asks again.

A baseline confirmed because it was already ticked is no decision, and the one in force changes in the life of a
project. The window therefore starts empty at each choice of files, and says what the latest update names in P6.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import file_boxes, open_baseline, open_files, widget_named
from file_projects import two_projects
from streamlit.testing.v1 import AppTest
from test_pmxml import TWO
from xerkit import xer_text

import xerscope
from xerscope.analysis.schedule.baseline_resolution import Export
from xerscope.app.base import ui
from xerscope.app.base.session import BL_FILE, BL_NONE, BL_PLANNED
from xerscope.app.baseline.baseline_window import named_baseline_text
from xerscope.app.baseline.window_draft import TO_CHOOSE
from xerscope.store import SnapshotStore
from xerscope.xer import load_snapshot

pytestmark = pytest.mark.oracle("standard")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
DATES = ["2026-03-02 08:00", "2026-03-09 08:00", "2026-03-16 08:00"]


def _update(data_date: str, names: str = "") -> str:
    """An update of 40 h that names baseline ``names`` without holding it."""
    tasks = [{"task_code": "A1", "target_work_qty": "40"}]
    return xer_text(tasks, data_date=data_date, project={"sum_base_proj_id": names})


def _started(folder: Path, monkeypatch) -> AppTest:
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return AppTest.from_file(APP, default_timeout=120).run()


def _read(at: AppTest, count: int) -> AppTest:
    """Tick the first ``count`` files and press Done once: the Baseline window opens by itself."""
    open_files(at)
    for box in file_boxes(at)[:count]:
        box.check()
    at.run()
    return _done(at)


def _done(at: AppTest) -> AppTest:
    at.button(key="files_done").click()
    at.run()
    assert not at.exception, [error.value for error in at.exception]
    return at


@pytest.fixture
def app(tmp_path, monkeypatch) -> AppTest:
    for number, data_date in enumerate(DATES):
        (tmp_path / f"w{number}.xer").write_text(_update(data_date))
    return _started(tmp_path, monkeypatch)


def _is_waiting(at: AppTest) -> bool:
    return at.button(key="files_done").disabled and any(TO_CHOOSE in caption.value for caption in at.caption)


def test_nothing_is_chosen_and_done_waits_for_the_choice(app):
    at = _read(app, 2)
    assert widget_named(at, "bl_choice").value is None
    assert "09 Mar 2026" in widget_named(at, "bl_choice").label  # asked for the latest update
    assert at.button(key="baseline_button").label == "Baseline · to choose"
    assert _is_waiting(at)
    assert not at.metric  # no page computes anything before the choice


@pytest.mark.parametrize("choice", [BL_NONE, BL_PLANNED])
def test_a_choice_lets_done_through_none_included(app, choice):
    at = _read(app, 2)
    widget_named(at, "bl_choice").set_value(choice).run()
    assert not at.button(key="files_done").disabled
    assert _done(at).session_state["baseline_set"]


def test_another_update_asks_again(app):
    """The latest update is another one: the baseline chosen for the last is not taken over in silence."""
    at = _read(app, 2)
    widget_named(at, "bl_choice").set_value(at.session_state["store"].labels[0]).run()
    _done(at)
    at = _read(at, 3)
    assert len(at.session_state["store"]) == 3
    assert widget_named(at, "bl_choice").value is None and "16 Mar 2026" in widget_named(at, "bl_choice").label
    assert _is_waiting(at)


def test_the_same_files_do_not_ask_again(app):
    at = _read(app, 2)
    widget_named(at, "bl_choice").set_value(BL_PLANNED).run()
    _done(at)
    open_files(at)
    _done(at)
    assert at.session_state["baseline_set"] and at.session_state["bl_choice"] == BL_PLANNED


@pytest.mark.parametrize(("pointer", "starts_on"), [("380", "380"), ("999", None)])
def test_a_baseline_of_the_export_is_picked_for_the_latest_update(tmp_path, monkeypatch, pointer, starts_on):
    """The export holds baselines 370 (A1, 40 h) and 380 (A1 and A2, 80 h). The one the update names starts
    picked; when it names neither, Done waits. Picking 370 measures the update on 40 h."""
    (tmp_path / "a.xer").write_text(two_projects(pointer=pointer, with_baseline=False, data_date=DATES[1]))
    (tmp_path / "export.xml").write_bytes(TWO)
    at = _read(_started(tmp_path, monkeypatch), 1)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    box = widget_named(at, "bl_file_project")
    assert len(box.options) == 2 and box.value == starts_on
    assert at.button(key="files_done").disabled == (starts_on is None)
    box.set_value("370").run()
    _done(at)
    assert at.session_state["baseline"].bac_hours == 40.0


def _store(*names: str) -> SnapshotStore:
    updates = zip(DATES, names, strict=False)
    return SnapshotStore([load_snapshot(_update(date, name).encode(), name=f"{date}.xer") for date, name in updates])


def _export(is_copy: bool) -> Export:
    return Export(frozenset({"70", "80"}), {}, lambda one, other: is_copy)


@pytest.mark.parametrize(
    ("names", "export", "said"),
    [
        (("", ""), None, "names no baseline"),
        (("70", "70"), None, "names baseline 70 in P6, as the update before it"),
        (("70", "80"), None, "another baseline, or a copy of the same"),
        (("70", "80"), _export(is_copy=True), "a copy of baseline 70"),
        (("70", "80"), _export(is_copy=False), "another plan than baseline 70"),
        (("70", "90"), _export(is_copy=False), "another baseline, or a copy of the same"),  # 90 is not in the export
        (("70",), None, "names baseline 70 in P6."),
    ],
)
def test_the_window_says_whether_the_baseline_named_has_changed(names, export, said):
    """An id that changes is no proof of another plan, a copy of the project gives one: only the contents are."""
    assert said in named_baseline_text(_store(*names), export)


def test_the_window_shows_what_the_latest_update_names(tmp_path, monkeypatch):
    for number, (data_date, name) in enumerate(zip(DATES, ("70", "80"), strict=False)):
        (tmp_path / f"w{number}.xer").write_text(_update(data_date, name))
    at = _read(_started(tmp_path, monkeypatch), 2)
    assert any("names baseline 80 in P6, the one before it 70" in caption.value for caption in at.caption)
    widget_named(at, "bl_choice").set_value(BL_NONE).run()
    open_baseline(_done(at))
    assert any("names baseline 80 in P6, the one before it 70" in caption.value for caption in at.caption)


def test_a_baseline_id_of_the_file_is_shown_as_text():
    """PROJECT.sum_base_proj_id is free text of the file, drawn by ``st.caption``: no link comes of it."""
    named = "[sign in](x)"
    assert f"names baseline {ui.md_text(named)} in P6." in named_baseline_text(_store(named), None)
