"""The Files and Baseline window's draft: everything Done would apply, in one object.

``draft_from_session`` makes it when the window opens, replacing the last one; ``collect_widgets`` copies
the widgets' values into it at Done; ``apply`` is the only function that writes the validated state;
``problems`` says why Done is blocked. The draft lives while the window is open: Done and closing it
(Esc, ✕, a click outside) drop it (``session._close_window``), so no upload outlives the window in it.

Nothing new is held: the typed folder was already in ``files_folder``, and the uploaded baseline stays in
its UploadedFile until Done holds it in ``bl_file``, as before. Other code still writes some of the same
keys outside Done (the sidebar repairing an invalid choice, a read resetting the flags).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import streamlit as st

from xerscope.app import ui
from xerscope.app.session import (
    BASELINE_ASKED,
    BASELINE_SET,
    DRAFT_KEY,
    WINDOW_SCOPES,
    _baseline_upload_key,
    _close_window,
    _file_choices,
    _project_draft,
)
from xerscope.store import SnapshotStore

UNLOADS = "Tick a file: Done with none would unload the series"

# The widgets of the Baseline section, by the key the app reads. Their keys are the window's own, so they
# are named apart from the choices in force: Done copies each into the draft's ``baseline``.
DRAFTS = {
    "bl_choice": "draft_bl_choice",
    "ev_basis": "draft_ev_basis",
    "bl_fallback": "draft_bl_fallback",
    "bl_folder_file": "draft_bl_folder_file",
    "bl_file_project": "draft_bl_file_project",  # the project read from a separate baseline XER of several
    "guid_link": "draft_guid_link",
}
UNDECIDED_DRAFT = "draft_bl_undecided:"  # + file name: the widget of an undecided update (``bl_undecided``)


@dataclass
class WindowDraft:
    """What the window holds before Done.

    ``baseline``: the drafted value of each key of ``DRAFTS`` that exists; ``undecided``: the choice of
    each undecided update by file name; ``projects``: the project picked for each file read, by file name,
    against ``read_projects``, the one read; ``upload``: the baseline file uploaded in the window;
    ``files``: the choice of files Done would validate; ``has_series``: a series is loaded.
    """

    has_series: bool
    baseline: dict[str, Any] = field(default_factory=dict)
    undecided: dict[str, str] = field(default_factory=dict)
    projects: dict[str, str] = field(default_factory=dict)
    read_projects: dict[str, str] = field(default_factory=dict)
    upload: Any = None
    files: tuple | None = None


def draft_from_session() -> WindowDraft:
    """Return a draft holding the choices in force, with the files of the last validated choice."""
    state = st.session_state
    read = {snapshot.source: snapshot.project_id for snapshot in state.get("store") or ()}
    return WindowDraft(
        has_series=state.get("store") is not None,
        baseline={key: state[key] for key in DRAFTS if key in state},
        undecided=dict(state.get("bl_undecided", {})),
        projects=dict(read),
        read_projects=read,
    )


def _open_window(section: str) -> None:
    """Open the window on ``section`` with a new draft, and every widget of it starting afresh."""
    st.session_state.update(files_open=True, window_section=section)
    for scope in WINDOW_SCOPES:
        ui.start_afresh(scope)
    # The folder field shows the folder of the last validated choice, else XERSCOPE_DATA. Set here,
    # not as a default of the widget: when the window closes without Done, the browser leaves the
    # field's key in the session state with an empty value, which a default would not fill.
    source = st.session_state.get("files_source") or ("none",)
    st.session_state["files_folder"] = source[1] if source[0] == "folder" else os.environ.get("XERSCOPE_DATA", "")
    draft = draft_from_session()
    st.session_state[DRAFT_KEY] = draft
    _show_in_widgets(draft)


def _show_in_widgets(draft: WindowDraft) -> None:
    """Assign the draft's values to the window's widgets (an assignment always reaches the browser)."""
    for key, value in draft.baseline.items():
        st.session_state[DRAFTS[key]] = value
    for name, choice in draft.undecided.items():
        st.session_state[UNDECIDED_DRAFT + name] = choice
    for source, proj_id in draft.projects.items():
        st.session_state[_project_draft(source)] = proj_id


def collect_widgets(draft: WindowDraft) -> None:
    """Copy what the window's widgets hold into ``draft``, as Done is pressed."""
    state = st.session_state
    draft.baseline = {key: state[widget] for key, widget in DRAFTS.items() if widget in state}
    undecided = {str(key): value for key, value in state.items() if str(key).startswith(UNDECIDED_DRAFT)}
    draft.undecided = {key[len(UNDECIDED_DRAFT) :]: value for key, value in undecided.items()}
    picked = {source: state.get(_project_draft(source)) for source in draft.read_projects}
    draft.projects = {source: proj_id for source, proj_id in picked.items() if proj_id is not None}
    draft.upload = state.get(_baseline_upload_key())


def _same_names(files: Iterable[tuple[str, bytes]]) -> dict[str, int]:
    """Return the names held by more than one file, with their count.

    The series is read by file name, so two files of one name would overwrite each other's results.
    """
    names = [name for name, _ in files]
    return {name: names.count(name) for name in sorted(set(names)) if names.count(name) > 1}


def problems(draft: WindowDraft, store: SnapshotStore | None) -> list[str]:
    """Return why Done is blocked, none when it can be pressed.

    Two uploads of one name (the series is read by name), and no file ticked while a series is loaded
    (Done would unload it).
    """
    reasons = []
    if draft.files is None and store is not None:
        reasons.append(UNLOADS)
    if draft.files is not None and draft.files[0] == "upload":
        reasons += [f"{count} files named {name}" for name, count in _same_names(draft.files[1]).items()]
    return reasons


def _apply_projects(draft: WindowDraft) -> None:
    """Record the project picked for each file other than the one read; the next run reads it again."""
    for source, chosen in draft.projects.items():
        if chosen != draft.read_projects[source]:
            _file_choices()[source] = chosen


def _hold_upload(draft: WindowDraft) -> None:
    """Hold the baseline file uploaded in the window, with its digest (``session._digest`` asks for it)."""
    if draft.upload is None:
        return
    contents = draft.upload.getvalue()
    st.session_state["bl_file"] = (draft.upload.name, contents)
    st.session_state["bl_file_digest"] = (contents, hashlib.sha256(contents).hexdigest())


def apply(draft: WindowDraft) -> None:
    """On Done, make the draft the choice in force, close the window and drop the draft.

    The one place Done writes the validated state from.

    Other files than the ones read: their baseline is asked once they are read. The same files in a window
    that held a series: the baseline just chosen is set.
    """
    state = st.session_state
    state.update(draft.baseline)
    state["bl_undecided"] = dict(draft.undecided)
    _apply_projects(draft)
    _hold_upload(draft)
    if draft.files != state.get("files_source"):
        state.update({BASELINE_ASKED: False, BASELINE_SET: False})
    elif draft.has_series:
        state[BASELINE_SET] = True
    state["files_source"] = draft.files
    _close_window()
