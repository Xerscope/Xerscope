"""The Files and Baseline windows' draft: everything Done would apply, in one object, and their shared foot.

``draft_from_session`` makes it when a window opens, replacing the last one; ``collect_widgets`` copies the
widgets' values into it at the top of every run of either window; ``apply`` is the only function that
writes the validated state; ``problems`` says why Done is blocked. Both windows draw from it under widget
keys new to each opening, so switching from one to the other (``switch_window``) keeps the draft. It
lives while a window is open: Done and closing (Esc, ✕, a click outside) drop it (``session.close_window``),
so no upload outlives the windows in it.

Nothing new is held: the uploaded baseline stays in its UploadedFile until Done holds it in ``bl_file``, as
before. Other code still writes some of the same keys outside Done (the sidebar repairing an invalid
choice, a read resetting the flags).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import streamlit as st

from xerscope.app.base import ui
from xerscope.app.base.session import (
    BASELINE_ASKED,
    BASELINE_SET,
    BL_FILE,
    DRAFT_KEY,
    WINDOW_FILES,
    WINDOW_SCOPES,
    baseline_choice_key,
    baseline_upload_key,
    close_window,
    content_sha256,
    counted,
    folder_field_key,
    picked_project_by_file,
    project_list_key,
    undecided_baseline_key,
)
from xerscope.app.baseline.baseline_file import separate_file_tag
from xerscope.app.baseline.kept_baselines import choose_again, forget_chosen
from xerscope.store import SnapshotStore

TO_CHOOSE = "Choose the baseline of the latest update, or None to measure without one"

UNLOADS = "Tick a file: Done with none would unload the series"

NOTHING_READABLE = "No listed file can be read"

# The choices of the Baseline window, by the key the app reads (``session.baseline_choice_key`` names each one's
# widget): Done copies each into the draft's ``baseline``.
DRAFTS = ("bl_choice", "ev_basis", "bl_fallback", "bl_folder_file", "bl_file_project", "guid_link")


LAST_CHOICE = "bl_last_choice"  # the LastChoice of the series read before this one
CHOSEN_FILE = "bl_chosen_file"  # the tag of the separate file when it was chosen: the folder's can change after


@dataclass(frozen=True)
class LastChoice:
    """The baseline chosen for the files read before these.

    ``baseline``: the choice of the window; ``file_project``: the project or baseline read from the separate
    file, None for its default; ``file``: the name and digest of that file, empty for another choice;
    ``data_date``: the status date of the update it was chosen for.
    """

    baseline: str
    file_project: str | None
    file: tuple[tuple[str, str], ...]
    data_date: datetime | None


@dataclass
class WindowDraft:
    """What the windows hold before Done.

    ``baseline``: the drafted value of each key of ``DRAFTS`` that exists; ``undecided``: the choice of
    each undecided update by file name; ``projects``: the project picked for each file read, by file name,
    against ``read_projects``, the one read; ``upload``: the baseline file uploaded in the window;
    ``uploads``: every file uploaded and listed, ticked or not; ``refused``: why each file listed cannot
    be read or ticked, by (name, digest), and ``listed``: how many are listed (the Files window sets both);
    ``baseline_error``: the reason Done is blocked
    when the separate baseline file in use cannot be read, blank when it can (the Baseline window sets it);
    ``folder``: the folder typed; ``files``: the choice of files Done would validate; ``start``: the
    choice the Files window lists when it draws afresh (what was validated, or ``files`` once the Baseline
    window was visited); ``has_series``: a series is loaded.
    """

    has_series: bool
    baseline: dict[str, Any] = field(default_factory=dict)
    undecided: dict[str, str] = field(default_factory=dict)
    projects: dict[str, str] = field(default_factory=dict)
    read_projects: dict[str, str] = field(default_factory=dict)
    upload: Any = None
    uploads: tuple = ()
    refused: dict[tuple[str, str], str] = field(default_factory=dict)
    listed: int = 0
    baseline_error: str = ""
    folder: str = ""
    files: tuple | None = None
    start: tuple | None = None


def draft_from_session() -> WindowDraft:
    """Return a draft holding the choices in force, with the files of the last validated choice.

    The folder field shows the folder of that choice, else XERSCOPE_DATA.
    """
    state = st.session_state
    read = {snapshot.source: snapshot.project_id for snapshot in state.get("store") or ()}
    source = state.get("files_source")
    return WindowDraft(
        has_series=state.get("store") is not None,
        baseline={key: state[key] for key in DRAFTS if key in state},
        undecided=dict(state.get("bl_undecided", {})),
        projects=dict(read),
        read_projects=read,
        folder=source[1] if source and source[0] == "folder" else os.environ.get("XERSCOPE_DATA", ""),
        files=source,
        start=source,
        uploads=source[1] if source and source[0] == "upload" else (),
    )


def _start_afresh() -> None:
    """Give every widget of the windows new keys: the next draw shows what the draft holds."""
    for scope in WINDOW_SCOPES:
        ui.start_afresh(scope)


def open_window(section: str) -> None:
    """Open the window ``section`` (``WINDOW_FILES`` or ``WINDOW_BASELINE``) with a new draft."""
    st.session_state.update(files_open=True, window_section=section)
    _start_afresh()
    st.session_state[DRAFT_KEY] = draft_from_session()


def switch_window(draft: WindowDraft, section: str) -> None:
    """Show the other window on the same draft, then rerun the page: its widgets start from the draft."""
    draft.start = draft.files
    st.session_state["window_section"] = section
    _start_afresh()
    st.rerun()


def collect_widgets(draft: WindowDraft) -> None:
    """Copy what the widgets of the window hold into ``draft``; a widget not drawn leaves its value alone.

    Run at the top of each run of a window, when the session already holds what the user just did.
    """
    state = st.session_state
    draft.baseline.update({key: state[baseline_choice_key(key)] for key in DRAFTS if baseline_choice_key(key) in state})
    for source in draft.read_projects:
        if undecided_baseline_key(source) in state:
            draft.undecided[source] = state[undecided_baseline_key(source)]
        if project_list_key(source) in state:
            draft.projects[source] = state[project_list_key(source)]
    if baseline_upload_key() in state:
        draft.upload = state[baseline_upload_key()]
    if folder_field_key() in state:
        draft.folder = state[folder_field_key()]


def repeated_names(files: Iterable[tuple[str, bytes]]) -> dict[str, int]:
    """Return the names held by more than one file, with their count.

    The series is read by file name, so two files of one name would overwrite each other's results.
    """
    names = [name for name, _ in files]
    return {name: names.count(name) for name in sorted(set(names)) if names.count(name) > 1}


def _ticked_names(files: tuple | None) -> list[str]:
    """Return the file names a choice of files (``WindowDraft.files``) holds, in order."""
    if files is None:
        return []
    return [name for name, _ in files[1]] if files[0] == "upload" else list(files[2])


def _refused_ticked(draft: WindowDraft) -> list[str]:
    """Return a reason for each file of the choice that cannot be read or doubles another's status date.

    ``draft.refused`` is by (name, digest); a file of a folder has digest "".
    """
    if draft.files is None or not draft.refused:
        return []
    if draft.files[0] == "upload":
        ticked = [(name, content_sha256(data)) for name, data in draft.files[1]]
    else:
        ticked = [(name, "") for name in draft.files[2]]
    return [f"{ui.label_text(file[0])}: {draft.refused[file]}" for file in ticked if file in draft.refused]


def _nothing_chosen(draft: WindowDraft, store: SnapshotStore | None) -> list[str]:
    """Return why Done waits when no file is chosen, none when files are chosen or Done has nothing to lose."""
    if draft.files is not None:
        return []
    if store is not None:
        return [UNLOADS]
    return [NOTHING_READABLE] if draft.listed and draft.listed == len(draft.refused) else []


def problems(draft: WindowDraft, store: SnapshotStore | None) -> list[str]:
    """Return why Done is blocked, none when it can be pressed.

    Two uploads of one name (the series is read by name), no file ticked while a series is loaded (Done
    would unload it), no listed file that can be read, a file ticked that cannot be read or doubles the status
    date of another, a separate baseline file in use that cannot be read, and the baseline of the series read
    not chosen yet (that of other files is asked once they are read).
    """
    reasons = _nothing_chosen(draft, store)
    if draft.files is not None and draft.files[0] == "upload":
        reasons += [
            f"{count} files named {ui.label_text(name)}" for name, count in repeated_names(draft.files[1]).items()
        ]
    reasons += _refused_ticked(draft)
    return reasons if store is None else reasons + _baseline_problems(draft)


def _is_the_series_read(draft: WindowDraft) -> bool:
    """Tell whether the draft keeps the files read; the baseline of other files is asked once they are."""
    return draft.files is not None and draft.files == st.session_state.get("files_source")


def _baseline_problems(draft: WindowDraft) -> list[str]:
    """Return why the baseline drafted for the files read keeps Done waiting; nothing for other files."""
    if not _is_the_series_read(draft):
        return []
    if draft.baseline.get("bl_choice") is None:
        return [TO_CHOOSE]
    return [draft.baseline_error] if draft.baseline_error else []


def _apply_projects(draft: WindowDraft) -> None:
    """Record the project picked for each file other than the one read; the next run reads it again."""
    for source, chosen in draft.projects.items():
        if chosen != draft.read_projects[source]:
            picked_project_by_file()[source] = chosen


def _hold_upload(draft: WindowDraft) -> None:
    """Hold the baseline file uploaded in the window, with its digest (``session.content_sha256`` asks for it)."""
    if draft.upload is None:
        return
    contents = draft.upload.getvalue()
    st.session_state["bl_file"] = (draft.upload.name, contents)
    st.session_state["bl_file_digest"] = (contents, hashlib.sha256(contents).hexdigest())


def _is_baseline_changed(draft: WindowDraft) -> bool:
    """Tell whether the draft holds another choice of baseline than the one in force."""
    kept = {key: st.session_state.get(key) for key in draft.baseline}
    return draft.upload is not None or kept != draft.baseline


def _keep_last_choice() -> None:
    """Keep the baseline chosen for the series read, for the window to propose it on the next one."""
    state = st.session_state
    choice = state.get("bl_choice")
    if state.get("store") is None or choice is None:
        return
    file = state.get(CHOSEN_FILE, ())
    state[LAST_CHOICE] = LastChoice(choice, state.get("bl_file_project"), file, state["store"].latest.data_date)


def apply(draft: WindowDraft) -> None:
    """On Done, make the draft the choice in force, close the window and drop the draft.

    The one place Done writes the validated state from.

    Other files than the ones read: their baseline is asked once they are read, with nothing chosen, as the
    window asked for the latest update of the files before; the choice made for it is kept to be proposed.
    The same files in a window that held a series: the baseline just chosen is set.
    """
    state = st.session_state
    is_chosen_now = _is_the_series_read(draft) or _is_baseline_changed(draft)
    state.update(draft.baseline)
    before = state.get("bl_undecided", {})
    forget_chosen({source for source, chosen in draft.undecided.items() if chosen != before.get(source)})
    state["bl_undecided"] = dict(draft.undecided)
    _apply_projects(draft)
    _hold_upload(draft)
    if is_chosen_now:
        state[CHOSEN_FILE] = separate_file_tag() if state.get("bl_choice") == BL_FILE else ()
    if draft.files != state.get("files_source"):
        _keep_last_choice()
        state.update({BASELINE_ASKED: False, BASELINE_SET: False, "bl_choice": None})
        state.pop("bl_file_project", None)
    elif draft.has_series:
        state[BASELINE_SET] = True
        choose_again()
    state["files_source"] = draft.files
    close_window()


def _files_note(files: tuple | None) -> str:
    """Return how many files ``files`` (a choice of files) names, as the Baseline window's link says it."""
    return counted(len(_ticked_names(files)), "file") if files is not None else "none"


def draw_foot(draft: WindowDraft, store: SnapshotStore | None, other: str | None) -> None:
    """Show the foot both windows share: why Done is blocked, a link to the ``other`` window, Done.

    ``other``: the window the link goes to (``WINDOW_FILES`` or ``WINDOW_BASELINE``), None for no link.
    Done applies the draft, whichever window it is pressed in, and reruns the page.
    """
    reasons = problems(draft, store)
    with st.container(key="xd_foot"):
        st.caption("; ".join(reasons) if reasons else "Done applies · Esc cancels")
        with st.container(key="xd_foot_row", horizontal=True, vertical_alignment="center"):
            label = f"Files · {_files_note(draft.files)} ›" if other == WINDOW_FILES else "Baseline ›"
            is_linked = other is not None and st.button(
                label,
                key="window_link",
                type="tertiary",
                help="Shows the other window; what you changed here stays in the draft until Done.",
            )
            is_done = st.button(
                "Done",
                type="primary",
                key="files_done",
                shortcut="Ctrl+Enter",
                disabled=bool(reasons),
                help="Reads the ticked files, then the pages draw once the whole series is loaded; another choice "
                "of files asks for its baseline once. Use Ctrl+Enter; Esc cancels. Disabled while two uploads "
                "share a name, while a baseline file is both picked in the folder and uploaded, while no file is "
                "ticked and a series is loaded, or while a file cannot be read.",
            )
    if is_linked:
        switch_window(draft, other)
    if is_done:
        apply(draft)
        st.rerun()
