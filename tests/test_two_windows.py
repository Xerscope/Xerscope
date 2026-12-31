"""The Files and Baseline windows: two short dialogs on one draft, one Done.

F opens Files, B opens Baseline, never both; a link in the foot of each shows the other with the draft
kept; Esc drops the draft whichever window it is pressed in; a series just read asks for its baseline in
the Baseline window alone. AppTest draws one dialog at a time the way the browser does, so what it sees
is what a window shows.
"""

from pathlib import Path

import pytest
from conftest import (
    close_window,
    file_boxes,
    files_done,
    files_line,
    files_upload,
    folder_input,
    is_waiting_for_baseline,
    open_baseline,
    open_files,
    read_folder,
    widget_named,
)
from streamlit.testing.v1 import AppTest

import xerscope
from xerscope.app.base.session import BL_PLANNED

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
EV_BASIS = "at_completion_current"


@pytest.fixture
def at(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run(), 3)


def _ticked(at) -> int:
    return [box.value for box in file_boxes(at)].count(True)


@pytest.mark.oracle("property")
def test_the_baseline_line_opens_the_baseline_window_alone(at):
    open_baseline(at)
    assert widget_named(at, "bl_choice") is not None
    assert not file_boxes(at) and not at.get("file_uploader")


@pytest.mark.oracle("property")
def test_the_files_line_opens_the_files_window_alone(at):
    open_files(at)
    assert len(file_boxes(at)) == 8
    assert widget_named(at, "bl_choice") is None and widget_named(at, "ev_basis") is None


@pytest.mark.oracle("property")
def test_the_link_of_each_window_shows_the_other_and_keeps_the_draft(at):
    open_files(at)
    first_keys = {box.key for box in file_boxes(at)}
    file_boxes(at)[3].check()
    at.run()
    assert at.button(key="window_link").label == "Baseline ›"
    at.button(key="window_link").click().run()
    assert not file_boxes(at) and widget_named(at, "bl_choice") is not None
    assert at.button(key="window_link").label == "Files · 4 files ›"
    widget_named(at, "ev_basis").set_value(EV_BASIS).run()
    at.button(key="window_link").click().run()
    assert _ticked(at) == 4  # the tick made before the switch is still there
    assert not first_keys & {box.key for box in file_boxes(at)}  # under keys new to this showing
    assert len(at.session_state["files_source"][2]) == 3  # nothing applied meanwhile
    at.button(key="window_link").click().run()
    assert widget_named(at, "ev_basis").value == EV_BASIS  # and so is the choice made in the other window


@pytest.mark.oracle("property")
def test_done_in_the_baseline_window_applies_the_files_drafted_in_the_other(at):
    """The baseline chosen there was asked for the third update: it is proposed for the fourth, not applied."""
    open_files(at)
    file_boxes(at)[3].check()
    at.run()
    at.button(key="window_link").click().run()
    widget_named(at, "bl_choice").set_value(BL_PLANNED).run()
    at.button(key="files_done").click().run()  # reads the fourth file, then asks for its baseline
    assert is_waiting_for_baseline(at) and widget_named(at, "bl_choice").value is None
    at.button(key="bl_use_again").click().run()
    files_done(at)
    assert not is_waiting_for_baseline(at)
    assert files_line(at) == "Files · 4 files · 1 project"
    assert at.session_state["bl_choice"] == BL_PLANNED  # the Baseline window's own choice, taken again
    assert not at.session_state["files_open"]


@pytest.mark.oracle("property")
def test_a_series_just_read_asks_for_its_baseline_in_the_baseline_window_alone(at):
    open_files(at)
    file_boxes(at)[3].check()
    at.run()
    at.button(key="files_done").click().run()
    assert is_waiting_for_baseline(at) and at.session_state["files_open"]
    assert widget_named(at, "bl_choice") is not None and not file_boxes(at)
    assert at.button(key="window_link").label == "Files · 4 files ›"


@pytest.mark.oracle("property")
def test_esc_after_switching_drops_the_draft(at):
    open_files(at)
    file_boxes(at)[3].check()
    at.run()
    at.button(key="window_link").click().run()
    widget_named(at, "ev_basis").set_value(EV_BASIS).run()
    close_window(at)
    assert "window_draft" not in at.session_state
    assert files_line(at) == "Files · 3 files · 1 project" and at.session_state["ev_basis"] == "budgeted_planned"
    open_files(at)
    assert _ticked(at) == 3
    open_baseline(at)
    assert widget_named(at, "ev_basis").value == "budgeted_planned"


@pytest.mark.oracle("property")
def test_with_nothing_loaded_the_files_window_has_no_link(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    empty = open_files(AppTest.from_file(APP, default_timeout=120).run())
    assert not any(button.key == "window_link" for button in empty.button)
    assert files_upload(empty) is not None


@pytest.mark.oracle("property")
def test_an_unticked_upload_stays_listed_unticked_over_a_visit_to_the_other_window(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    files = sorted(sample_dir.glob("*.xer"))[:2]
    empty = open_files(AppTest.from_file(APP, default_timeout=120).run())
    files_upload(empty).set_value([(f.name, f.read_bytes(), "text/plain") for f in files]).run()
    next(box for box in empty.checkbox if box.key.startswith("keep:")).uncheck()
    empty.run()
    empty.button(key="files_done").click().run()  # read; the Baseline window opens by itself
    open_files(empty)
    boxes = [box for box in empty.checkbox if box.key.startswith("keep:")]
    assert [box.value for box in boxes] == [True]  # only the ticked one was validated
    boxes[0].check()
    files_upload(empty).set_value([(f.name, f.read_bytes(), "text/plain") for f in files]).run()
    next(box for box in empty.checkbox if box.key.startswith("keep:")).uncheck()
    empty.run()
    before = sorted(box.label for box in empty.checkbox if box.key.startswith("keep:"))
    empty.button(key="window_link").click().run()
    empty.button(key="window_link").click().run()
    after = [box for box in empty.checkbox if box.key.startswith("keep:")]
    assert sorted(box.label for box in after) == before and len(after) == 2
    assert sorted(box.value for box in after) == [False, True]


@pytest.mark.oracle("property")
def test_the_foot_names_every_reason_done_is_blocked_joined(at, sample_dir):
    open_files(at)
    first, second, third, fourth = (path.read_bytes() for path in sorted(Path(sample_dir).glob("*.xer"))[:4])
    uploads = [("a.xer", first, "text/plain"), ("a.xer", second, "text/plain")]  # four status dates: no double
    uploads += [("b.xer", third, "text/plain"), ("b.xer", fourth, "text/plain")]
    files_upload(at).set_value(uploads).run()
    assert at.button(key="files_done").disabled
    assert "2 files named a.xer; 2 files named b.xer" in [caption.value for caption in at.caption]


@pytest.mark.oracle("property")
def test_a_folder_typed_is_kept_over_a_visit_to_the_baseline_window(at, sample_dir):
    open_files(at)
    typed = str(sample_dir / "elsewhere")
    folder_input(at).input(typed).run()
    at.button(key="window_link").click().run()
    at.button(key="window_link").click().run()
    assert folder_input(at).value == typed
