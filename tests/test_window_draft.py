"""The windows' draft: the decision table of ``problems``, and ``apply`` against what main wrote.

Moving the windows' drafts into one object (``window_draft``) changes nothing in what Done writes. The
proof is the state the session holds after each step of the window scenarios below: it was recorded
from ``origin/main`` (the code with one window and its ``draft_*`` widget keys) and is compared here key
by key (``tests/golden/window_states.json``; the folder's path is written ``<folder>``). The old code
cannot be run beside the new one any more (the widgets of the two windows are other keys), so the
comparison is of states, not of two runs. The recorded keys are the ones Done writes.
"""

import hashlib
import json
import os
from pathlib import Path

import pytest
import streamlit as st
from conftest import (
    baseline_upload,
    close_window,
    file_boxes,
    files_done,
    files_upload,
    open_baseline,
    open_files,
    pick_project,
    read_folder,
    widget_named,
)
from streamlit.testing.v1 import AppTest
from xerkit import with_second_project, xer_text

import xerscope
from xerscope.app.base import session, ui
from xerscope.app.base.session import BL_FILE, BL_PLANNED
from xerscope.app.baseline.window_draft import UNLOADS, WindowDraft, problems

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
GOLDEN = Path(__file__).parent / "golden" / "window_states.json"
RECORDED = [
    "files_source", "bl_choice", "ev_basis", "guid_link", "bl_fallback", "baseline_set", "baseline_asked",
    "bl_undecided", "file_projects", "bl_file", "files_open", "bl_folder_file", "bl_file_project",
]  # fmt: skip


def _plain(value):
    """A value as a comparison can hold it: simple values as they are, bytes by digest, objects by type."""
    if isinstance(value, str | int | float | bool | type(None)):
        return value
    if isinstance(value, bytes):
        return ("bytes", len(value), hashlib.sha256(value).hexdigest())
    if isinstance(value, tuple | list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {repr(_plain(key)): _plain(item) for key, item in value.items()}
    return type(value).__name__


def written(at, folder) -> dict:
    """The recorded keys of the session state, as the golden file spells them."""
    held = {key: _plain(value) for key, value in at.session_state.to_dict().items() if key in RECORDED}
    source = held.get("files_source")
    if source and source[0] == "folder":
        source[1] = "<folder>" if source[1] == str(folder) else source[1]
    return json.loads(json.dumps(held))


def run_scenario(scenario, data, monkeypatch):
    """Run ``scenario`` on a fresh app; return the states it recorded."""
    with monkeypatch.context() as patch:  # undone at the end of the run: the next one starts clean
        patch.setenv("XERSCOPE_DATA", str(data))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        at = AppTest.from_file(APP, default_timeout=120).run()
        states = []
        scenario(at, lambda: states.append(written(at, data)))
        assert not at.exception, [e.value for e in at.exception]
    return states


# ---- the scenarios: what a user does with the window -----------------------------------------------


def three_files_then_a_new_baseline(at, mark):
    read_folder(at, 3)
    mark()
    open_baseline(at)
    mark()
    widget_named(at, "bl_choice").set_value(BL_PLANNED).run()
    widget_named(at, "ev_basis").set_value("at_completion_current").run()
    widget_named(at, "guid_link").check().run()
    at.button(key="files_done").click()
    at.run()
    mark()


def a_fourth_file_after_esc_and_a_changed_choice(at, mark):
    read_folder(at, 3)
    open_files(at)
    file_boxes(at)[3].check()
    at.run()
    close_window(at)
    mark()
    open_files(at)
    file_boxes(at)[4].check()
    at.run()
    files_done(at)
    mark()


def the_same_files_again(at, mark):
    read_folder(at, 2)
    open_files(at)
    at.button(key="files_done").click()
    at.run()
    mark()


def a_project_picked(at, mark):
    read_folder(at)
    mark()
    pick_project(at, "w1.xer", "2")
    mark()
    pick_project(at, "w1.xer", "1")
    mark()


def a_baseline_file_uploaded(at, mark):
    read_folder(at, 2)
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    data = sorted(Path(at.session_state["files_source"][1]).glob("*.xer"))[0].read_bytes()
    baseline_upload(at).set_value([("bl.xer", data, "text/plain")]).run()
    mark()
    at.button(key="files_done").click()
    at.run()
    mark()
    open_baseline(at)
    at.button(key="files_done").click()  # the held file stays held at the next Done
    at.run()
    mark()


def files_uploaded_with_a_name_twice(at, mark):
    folder = Path(os.environ["XERSCOPE_DATA"])
    first, second = (path.read_bytes() for path in sorted(folder.glob("*.xer"))[:2])  # two status dates
    open_files(at)
    files_upload(at).set_value([("same.xer", first, "text/plain"), ("same.xer", second, "text/plain")]).run()
    mark()
    assert at.button(key="files_done").disabled
    next(box for box in at.checkbox if box.key.startswith("keep:")).uncheck()
    at.run()
    files_done(at)
    mark()


def undecided_choices_in_force_and_drafted(at, mark):
    read_folder(at, 2)
    at.session_state["bl_undecided"] = {"a.xer": "None: not measured"}
    open_baseline(at)
    mark()
    at.session_state["window_draft"].undecided["b.xer"] = "The fallback above"
    at.button(key="files_done").click()
    at.run()
    mark()


def done_with_nothing_ticked_and_nothing_loaded(at, mark):
    open_files(at)
    mark()
    at.button(key="files_done").click()
    at.run()
    mark()


def done_on_files_that_cannot_be_read(at, mark):
    """files_source names a file that cannot be read, the store stays empty: Done is blocked, nothing is set."""
    at.session_state["files_source"] = ("folder", os.environ["XERSCOPE_DATA"], ("bad.xer",))
    at.run()
    assert at.session_state["store"] is None
    open_files(at)
    mark()
    assert at.button(key="files_done").disabled  # the box is disabled and ticked: the foot says why
    mark()


@pytest.fixture
def renamed_project(tmp_path):
    """Week 1 holds project NEW plus a second project OLD; week 2 holds NEW only."""
    tasks = [{"task_code": code} for code in ("A1", "A2", "A3")]
    week1 = xer_text(tasks, data_date="2026-03-02 08:00", project={"proj_short_name": "NEW"})
    (tmp_path / "w1.xer").write_text(with_second_project(week1, "OLD", ["A1", "A2"], "2026-03-02 08:00"))
    (tmp_path / "w2.xer").write_text(xer_text(tasks, data_date="2026-03-09 08:00", project={"proj_short_name": "NEW"}))
    return tmp_path


SCENARIOS = [
    three_files_then_a_new_baseline,
    a_fourth_file_after_esc_and_a_changed_choice,
    the_same_files_again,
    a_baseline_file_uploaded,
    files_uploaded_with_a_name_twice,
    undecided_choices_in_force_and_drafted,
]


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.__name__)
def test_apply_writes_what_the_drafts_of_main_wrote(scenario, sample_dir, monkeypatch):
    recorded = json.loads(GOLDEN.read_text(encoding="utf-8"))[scenario.__name__]
    after = run_scenario(scenario, sample_dir, monkeypatch)
    assert len(after) == len(recorded) > 0
    for step, (was, now) in enumerate(zip(recorded, after, strict=True)):
        assert now == was, (scenario.__name__, step, {k for k in was.keys() | now.keys() if was.get(k) != now.get(k)})


@pytest.mark.oracle("characterization")
def test_done_with_no_series_loaded_does_not_set_the_baseline(tmp_path, monkeypatch):
    """Nothing ticked and nothing loaded, then a file that cannot be read (Done waits): no baseline is set."""
    (tmp_path / "bad.xer").write_text("not an xer")
    readable = tmp_path / "good.xer"  # listed, not ticked: Done can be pressed
    readable.write_text(xer_text([{"task_code": "A1"}]))
    assert not run_scenario(done_with_nothing_ticked_and_nothing_loaded, tmp_path, monkeypatch)[-1].get("baseline_set")
    readable.unlink()
    assert not run_scenario(done_on_files_that_cannot_be_read, tmp_path, monkeypatch)[-1].get("baseline_set")


@pytest.mark.oracle("property")
def test_the_draft_is_dropped_after_done_and_after_esc(sample_dir, monkeypatch):
    """The draft holds the uploaded files' bytes: no key of it outlives the window."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    at = AppTest.from_file(APP, default_timeout=120).run()
    open_files(at)
    assert "window_draft" in at.session_state
    close_window(at)
    read_folder(at, 2)
    assert "window_draft" not in at.session_state
    open_files(at)
    assert "window_draft" in at.session_state
    session_state = {"files_open": True, "window_draft": object()}
    monkeypatch.setattr(st, "session_state", session_state)
    session.close_window()  # what Esc, ✕ and a click outside call
    assert session_state == {"files_open": False}


@pytest.mark.oracle("characterization")
def test_a_project_picked_is_applied_as_main_applied_it(renamed_project, monkeypatch):
    recorded = json.loads(GOLDEN.read_text(encoding="utf-8"))["a_project_picked"]
    after = run_scenario(a_project_picked, renamed_project, monkeypatch)
    assert after == recorded
    assert after[1]["file_projects"] == {"'w1.xer'": "2"}  # the scenario did pick it: not an empty comparison


# ---- problems: the decision table ----------------------------------------------------------------

LOADED = object()  # a store: only whether there is one counts


def _draft(files):
    return WindowDraft(has_series=True, files=files)


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(
    ("files", "store", "expected"),
    [
        (None, LOADED, [UNLOADS]),  # nothing ticked, a series loaded: Done would unload it
        (None, None, []),  # nothing ticked, nothing loaded: Done reads nothing, harms nothing
        (("folder", "/x", ("a.xer",)), LOADED, []),
        (("upload", (("a.xer", b"1"), ("b.xer", b"2"))), LOADED, []),
        (("upload", (("a.xer", b"1"), ("a.xer", b"2"))), None, ["2 files named a.xer"]),  # the series is read by name
        (
            ("upload", (("a.xer", b"1"),) * 3 + (("b.xer", b"1"),) * 2),
            LOADED,
            ["3 files named a.xer", "2 files named b.xer"],
        ),
    ],
    ids=["none-loaded", "none-empty", "folder", "uploads-distinct", "uploads-clash", "uploads-two-clashes"],
)
def test_done_is_blocked_for_the_reasons_it_was_blocked_before(files, store, expected):
    """Source: the Done button of ``files_window._window`` on origin/main, ``disabled=clash or unloads``."""
    assert problems(_draft(files), store) == expected


@pytest.mark.oracle("characterization")
def test_the_scenarios_write_what_the_comparison_looks_for(sample_dir, monkeypatch):
    """A comparison of two empty states would pass: each scenario must move the keys it is there to compare."""
    *_, applied = run_scenario(three_files_then_a_new_baseline, sample_dir, monkeypatch)
    assert (applied["bl_choice"], applied["ev_basis"], applied["guid_link"]) == (
        BL_PLANNED,
        "at_completion_current",
        True,
    )
    *_, uploaded = run_scenario(a_baseline_file_uploaded, sample_dir, monkeypatch)
    assert uploaded["bl_file"][0] == "bl.xer" and uploaded["bl_file"][1][1]  # the name, and bytes held
    *_, undecided = run_scenario(undecided_choices_in_force_and_drafted, sample_dir, monkeypatch)
    assert undecided["bl_undecided"] == {"'a.xer'": "None: not measured", "'b.xer'": "The fallback above"}


@pytest.mark.oracle("property")
def test_the_name_of_a_file_uploaded_twice_is_shown_as_written_not_as_markdown():
    """The reason is drawn by ``st.caption``: a name is file text, escaped as ``ui.label_text`` does."""
    name = "[open](x) *y*.xer"
    files = ("upload", ((name, b"1"), (name, b"2")))
    assert problems(_draft(files), None) == [f"2 files named {ui.label_text(name)}"]
