"""The window's draft: the decision table of ``problems``, and ``apply`` against the code it replaced.

Moving the window's drafts into one object (``window_draft``) changes nothing on screen and nothing in
what Done writes. The proof is a comparison: the same window scenarios run in the app twice, once as it
is and once with the functions of PR #376 put back (``OLD_*`` below, copied from ``session.py`` and
``files_window.py`` of ``origin/main``, kept here and nowhere else), and the whole session state, key by
key, is compared after each step. The one key the new code adds, ``window_draft``, is left out.
"""

import hashlib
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
    open_files,
    pick_project,
    read_folder,
)
from streamlit.testing.v1 import AppTest
from xerkit import with_second_project, xer_text

import xerscope
from xerscope.app import baseline_warnings, files_window, loading, session, state
from xerscope.app.session import BASELINE_ASKED, BASELINE_SET, BL_FILE, BL_PLANNED
from xerscope.app.window_draft import UNLOADS, WindowDraft, problems

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")

# ---- the code of origin/main, as it was ----------------------------------------------------------

OLD_DRAFTS = {
    "bl_choice": "draft_bl_choice",
    "ev_basis": "draft_ev_basis",
    "bl_fallback": "draft_bl_fallback",
    "bl_folder_file": "draft_bl_folder_file",
    "bl_file_project": "draft_bl_file_project",
    "guid_link": "draft_guid_link",
}
OLD_UNDECIDED = "draft_bl_undecided:"


def old_open_window(section):
    from xerscope.app import ui
    from xerscope.app.session import WINDOW_SCOPES

    st.session_state.update(files_open=True, window_section=section)
    st.session_state["window_draft"] = WindowDraft(has_series=False)  # only the window's footer reads it now
    for scope in WINDOW_SCOPES:
        ui.start_afresh(scope)
    source = st.session_state.get("files_source") or ("none",)
    st.session_state["files_folder"] = source[1] if source[0] == "folder" else os.environ.get("XERSCOPE_DATA", "")
    for key, draft in OLD_DRAFTS.items():
        if key in st.session_state:
            st.session_state[draft] = st.session_state[key]
    for name, choice in st.session_state.get("bl_undecided", {}).items():
        st.session_state[OLD_UNDECIDED + name] = choice
    for snapshot in st.session_state.get("store") or ():
        st.session_state[f"draft_file_project:{snapshot.source}"] = snapshot.project_id


def old_apply_drafts():
    from xerscope.app.session import _baseline_upload_key, _file_choices

    for key, draft in OLD_DRAFTS.items():
        if draft in st.session_state:
            st.session_state[key] = st.session_state[draft]
    drafts = {str(key): value for key, value in st.session_state.items() if str(key).startswith(OLD_UNDECIDED)}
    st.session_state["bl_undecided"] = {key[len(OLD_UNDECIDED) :]: value for key, value in drafts.items()}
    for snapshot in st.session_state.get("store") or ():
        chosen = st.session_state.get(f"draft_file_project:{snapshot.source}")
        if chosen is not None and chosen != snapshot.project_id:
            _file_choices()[snapshot.source] = chosen
    upload = st.session_state.get(_baseline_upload_key())
    if upload is not None:
        contents = upload.getvalue()
        st.session_state["bl_file"] = (upload.name, contents)
        st.session_state["bl_file_digest"] = (contents, hashlib.sha256(contents).hexdigest())


def old_on_done(draft):
    choice, store = draft.files, st.session_state.get("store")
    old_apply_drafts()
    if choice != st.session_state.get("files_source"):
        st.session_state.update({BASELINE_ASKED: False, BASELINE_SET: False})
    elif store is not None:
        st.session_state[BASELINE_SET] = True
    st.session_state.update(files_source=choice, files_open=False)
    st.rerun()


# ---- the comparison ------------------------------------------------------------------------------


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


def written(at) -> dict:
    """The whole session state, but the draft object itself."""
    held = at.session_state.to_dict()
    return {key: _plain(value) for key, value in held.items() if key != "window_draft"}


def run_scenario(scenario, data, monkeypatch, old):
    """Run ``scenario`` on a fresh app; return the states it recorded. ``old``: with the code of main."""
    with monkeypatch.context() as patch:  # undone at the end of the run: the next one starts from the new code
        patch.setenv("XERSCOPE_DATA", str(data))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        if old:
            patch.setattr(files_window, "_on_done", old_on_done)
            for module in (state, loading, baseline_warnings):
                patch.setattr(module, "_open_window", old_open_window)
        at = AppTest.from_file(APP, default_timeout=120).run()
        states = []
        scenario(at, lambda: states.append(written(at)))
        assert not at.exception, [e.value for e in at.exception]
    return states


# ---- the scenarios: what a user does with the window -----------------------------------------------


def three_files_then_a_new_baseline(at, mark):
    read_folder(at, 3)
    mark()
    at.button(key="baseline_button").click()
    at.run()
    mark()
    at.selectbox(key="draft_bl_choice").set_value(BL_PLANNED).run()
    at.selectbox(key="draft_ev_basis").set_value("at_completion_current").run()
    at.checkbox(key="draft_guid_link").check().run()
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
    at.button(key="baseline_button").click()
    at.run()
    at.selectbox(key="draft_bl_choice").set_value(BL_FILE).run()
    data = sorted(Path(at.session_state["files_source"][1]).glob("*.xer"))[0].read_bytes()
    baseline_upload(at).set_value([("bl.xer", data, "text/plain")]).run()
    mark()
    at.button(key="files_done").click()
    at.run()
    mark()
    at.button(key="baseline_button").click()
    at.run()
    at.button(key="files_done").click()  # the held file stays held at the next Done
    at.run()
    mark()


def files_uploaded_with_a_name_twice(at, mark):
    folder = Path(os.environ["XERSCOPE_DATA"])
    data = sorted(folder.glob("*.xer"))[0].read_bytes()
    open_files(at)
    files_upload(at).set_value([("same.xer", data, "text/plain"), ("same.xer", data + b" ", "text/plain")]).run()
    mark()
    assert at.button(key="files_done").disabled
    next(box for box in at.checkbox if box.key.startswith("keep:")).uncheck()
    at.run()
    files_done(at)
    mark()


def undecided_choices_in_force_and_drafted(at, mark):
    read_folder(at, 2)
    at.session_state["bl_undecided"] = {"a.xer": "None: not measured"}
    at.button(key="baseline_button").click()
    at.run()
    mark()
    at.session_state["draft_bl_undecided:b.xer"] = "The fallback above"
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
    """files_source names a file, the store stays empty (a read error): Done on the same choice sets nothing."""
    at.session_state["files_source"] = ("folder", os.environ["XERSCOPE_DATA"], ("bad.xer",))
    at.run()
    assert at.session_state["store"] is None
    open_files(at)
    mark()
    at.button(key="files_done").click()
    at.run()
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
    before = run_scenario(scenario, sample_dir, monkeypatch, old=True)
    after = run_scenario(scenario, sample_dir, monkeypatch, old=False)
    assert len(after) == len(before) > 0
    for step, (was, now) in enumerate(zip(before, after, strict=True)):
        assert now == was, (scenario.__name__, step, {k for k in was.keys() | now.keys() if was.get(k) != now.get(k)})


@pytest.mark.oracle("characterization")
def test_done_with_no_series_loaded_does_not_set_the_baseline(tmp_path, monkeypatch):
    """Nothing ticked and nothing loaded, then a file that cannot be read: as main, no baseline is set."""
    for scenario in (done_with_nothing_ticked_and_nothing_loaded, done_on_files_that_cannot_be_read):
        (tmp_path / "bad.xer").write_text("not an xer")
        before = run_scenario(scenario, tmp_path, monkeypatch, old=True)
        after = run_scenario(scenario, tmp_path, monkeypatch, old=False)
        assert before == after
        assert not after[-1].get("baseline_set")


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
    session._close_window()  # what Esc, ✕ and a click outside call
    assert session_state == {"files_open": False}


@pytest.mark.oracle("characterization")
def test_a_project_picked_is_applied_as_main_applied_it(renamed_project, monkeypatch):
    before = run_scenario(a_project_picked, renamed_project, monkeypatch, old=True)
    after = run_scenario(a_project_picked, renamed_project, monkeypatch, old=False)
    assert before == after
    assert before[1]["file_projects"] == {"'w1.xer'": "2"}  # the scenario did pick it: not an empty comparison


# ---- problems: the decision table ----------------------------------------------------------------

LOADED = object()  # a store: only whether there is one counts


def _draft(files):
    return WindowDraft(has_series=True, files=files)


@pytest.mark.oracle("standard")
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
    *_, applied = run_scenario(three_files_then_a_new_baseline, sample_dir, monkeypatch, old=False)
    assert (applied["bl_choice"], applied["ev_basis"], applied["guid_link"]) == (
        BL_PLANNED,
        "at_completion_current",
        True,
    )
    *_, uploaded = run_scenario(a_baseline_file_uploaded, sample_dir, monkeypatch, old=False)
    assert uploaded["bl_file"][0] == "bl.xer" and uploaded["bl_file_digest"]
    *_, undecided = run_scenario(undecided_choices_in_force_and_drafted, sample_dir, monkeypatch, old=False)
    assert undecided["bl_undecided"] == {"'a.xer'": "None: not measured", "'b.xer'": "The fallback above"}
