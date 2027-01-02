"""Session-state keys and the window and lock helpers every other app module shares."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import streamlit as st

from xerscope.app.base import ui
from xerscope.store import SnapshotStore
from xerscope.xer import XER_SUFFIXES, Snapshot, is_pmxml, load_snapshot
from xerscope.xer.pmxml import DiskFile, PmxmlIndex, index_pmxml

# Streamlit wants extensions without the dot.
UPLOAD_TYPES = [suffix.lstrip(".") for suffix in XER_SUFFIXES]


PARSED_KEPT = 64  # parsed files kept per session, besides the one being read
NBSP = "\u00a0"  # thousands separator that does not break a label across lines


def picked_project_by_file() -> dict[str, str]:
    """Return the project picked for a file in the Files window: proj_id by file name."""
    return st.session_state.setdefault("file_projects", {})


def content_sha256(data: bytes | DiskFile) -> str:
    """Return the sha256 of a file's contents.

    Of a file read from the disk where asked, the one computed from the file itself and kept until the
    file changes (``disk_file_sha256``). Of the uploaded baseline, the one computed when it was held
    (``window_draft.apply``): the memo asks for it on every call.
    """
    if isinstance(data, DiskFile):
        return disk_file_sha256(data.path)
    held, held_digest = st.session_state.get("bl_file_digest", (None, ""))
    return held_digest if data is held else hashlib.sha256(data).hexdigest()


# Widget scopes (``ui.fresh_key``) that start afresh each time a window opens or the other one takes
# over: every widget of both windows, shown from the draft (``window_draft``) under keys new to this
# opening. A closed window leaves its widgets in the session (a page stopped by st.stop() skips
# Streamlit's cleanup) while the browser forgets them.
FILES_SCOPE = "read"
BASELINE_UPLOAD_SCOPE = "bl_upload"
FILES_UPLOAD_SCOPE = "files_upload"
KEPT_UPLOADS_SCOPE = "keep"
FOLDER_SCOPE = "files_folder"
PROJECT_SCOPE = "file_project"
BASELINE_SCOPE = "baseline"
WINDOW_SCOPES = (
    FILES_SCOPE,
    BASELINE_UPLOAD_SCOPE,
    FILES_UPLOAD_SCOPE,
    KEPT_UPLOADS_SCOPE,
    FOLDER_SCOPE,
    PROJECT_SCOPE,
    BASELINE_SCOPE,
)


def baseline_upload_key() -> str:
    """Return the key of this opening's baseline upload widget."""
    return ui.fresh_key(BASELINE_UPLOAD_SCOPE, "file")


def folder_field_key() -> str:
    """Return the key of this opening's folder field."""
    return ui.fresh_key(FOLDER_SCOPE, "path")


def project_list_key(source: str) -> str:
    """Return the key of this opening's list of the project picked for file ``source`` (its proj_id)."""
    return ui.fresh_key(PROJECT_SCOPE, source)


def baseline_choice_key(name: str) -> str:
    """Return the key of this opening's widget for the baseline choice ``name`` (a key of ``window_draft.DRAFTS``)."""
    return ui.fresh_key(BASELINE_SCOPE, name)


def undecided_baseline_key(source: str) -> str:
    """Return the key of this opening's selector of the baseline of the undecided update ``source``."""
    return ui.fresh_key(BASELINE_SCOPE, f"undecided:{source}")


DRAFT_KEY = "window_draft"  # the one session key that holds the window's draft (``window_draft``)


def close_window() -> None:
    """Close the window and drop its draft: Done and Esc alike leave no upload of it in the session."""
    st.session_state["files_open"] = False
    st.session_state.pop(DRAFT_KEY, None)


def disk_file_sha256(path: Path) -> str:
    """Return the sha256 of a folder's file, keyed on content as an upload.

    Read and digested again only when its inode, size, modification or change time moved: a file replaced
    under the same name and modification time (os.utime) still gets a new change time. Kept in the
    session's state.
    """
    cache = st.session_state.setdefault("_file_digests", {})
    stat = path.stat()
    stamp = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    kept = cache.get(str(path))
    if kept is None or kept[0] != stamp:
        with path.open("rb") as file:  # in pieces: a P6 XML export runs to gigabytes
            kept = (stamp, hashlib.file_digest(file, "sha256").hexdigest())
        cache[str(path)] = kept
    return kept[1]


def debug_page() -> bool:
    """Return whether the Debug page is in the navigation.

    Always on a workstation; on a deployed instance (``data_locked``) only with XERSCOPE_DEBUG_PAGE=1,
    since the page describes the server's reading of every file to whoever holds the URL.
    """
    asked = os.environ.get("XERSCOPE_DEBUG_PAGE", "").lower() in ("1", "true", "yes")
    return not data_locked() or asked


def data_locked() -> bool:
    """Return whether this is a remote deployment: the visitor reads the server's exports folder and nothing else.

    No path field (the app cannot be pointed elsewhere) and no upload (one parsed export of 40 MB takes
    about 1 GB, so a few uploads would push the app past its memory cap, docs/deploy.md §7). Pages show
    nothing about the server (Debug block 12).
    """
    return os.environ.get("XERSCOPE_DATA_LOCKED", "").lower() in ("1", "true", "yes")


def folder_root() -> Path:
    """Return the folder a typed folder must lie under.

    XERSCOPE_FOLDER_ROOT when set, else the folder of XERSCOPE_DATA, else the home directory. The
    field of the Files window reads nothing outside it, so a path typed in the page cannot walk the
    server's file system (CodeQL path injection).
    """
    root = os.environ.get("XERSCOPE_FOLDER_ROOT") or os.environ.get("XERSCOPE_DATA") or str(Path.home())
    return Path(os.path.realpath(os.path.expanduser(root)))


def folder_under_root(folder: str) -> Path | None:
    """Return the resolved ``folder`` when it lies under ``folder_root()``, else None."""
    root = str(folder_root())
    resolved = os.path.realpath(os.path.expanduser(folder))
    if resolved == root:
        return Path(root)
    if resolved.startswith(root + os.sep):
        return Path(resolved)
    return None


def data_date_period(store: SnapshotStore) -> str:
    """Return the first and last data dates, the year written once when both share it: one sidebar row."""
    first, last = store.first.data_date, store.latest.data_date
    start = ui.fmt_date(first)
    if first is not None and last is not None and first.year == last.year:
        start = start.rsplit(" ", 1)[0]
    return f"{start} → {ui.fmt_date(last)}"


# A series just read waits for its baseline: the Baseline window opens once
# (BASELINE_ASKED), and nothing is computed against a baseline before Done there (BASELINE_SET).
BASELINE_ASKED = "baseline_asked"


BASELINE_SET = "baseline_set"


WINDOW_FILES = "files"  # ``window_section``: the window open, the Files one or the Baseline one
WINDOW_BASELINE = "baseline"


BL_NONE = "None"


BL_EACH = "Baseline in each file (P6 Project Baseline)"


BL_PLANNED = "Planned dates in each file (target_*)"


BL_FILE = "Separate baseline file"


EV_BASIS_LABEL = {
    "budgeted_planned": "Budgeted · planned dates",
    "budgeted_current": "Budgeted · current dates",
    "at_completion_current": "At completion · current dates",
}


def counted(number: int, word: str, plural: str | None = None) -> str:
    """Return ``3 files`` or ``1 file``: the number and its word, in the plural unless the number is 1.

    ``plural`` gives the irregular plural of a word (``copy``, ``copies``).
    """
    if number == 1:
        return f"{number} {word}"
    if plural is None:
        plural = f"{word}s"
    return f"{number} {plural}"


PAGE_SHOWN = "page_shown"  # {"page", "title", "keys"}: the page drawn, the widgets state.keep_picks names
GANTT_ORIGIN = "gantt_origin"  # {"page", "title", "picks"}: the page that opened the Gantt, set as it was; or None
# the task code, values and tick picked on the Gantt, PPC or Earned value, in force on the three (``code_picker``); also
# the scope (``ui.fresh_key``) of their widgets
CODE_FILTER = "code_filter"
# the same, put aside while the Gantt shows what another page opened (``code_picker.put_filter_aside``); else absent
FILTER_ASIDE = "code_filter_aside"
SNAP_CHOICE = "snap_choice"  # the update picked on any page: every page's picker follows it


COMPARE_NONE = "None"


COMPARE_PREV = "Previous update"


COMPARE_BL = "Baseline (BL)"


COMPARE_FIRST = "First snapshot"


ANONYMISED = " · anonymized"  # suffix of an anonymized download's label


PREPARE_LABEL = "Prepare anonymized downloads"


def _set_filter_again(page: str) -> None:
    """Put back in force, on any ``page`` but the Gantt, the task code filter put aside there."""
    if page != "gantt" and FILTER_ASIDE in st.session_state:
        st.session_state[CODE_FILTER] = st.session_state.pop(FILTER_ASIDE)


def set_page_shown(page: str, title: str) -> None:
    """Record the page drawn in this run, before it is; its picks are named again by ``state.keep_picks``.

    On another page than the last run's, the widgets of the task code start afresh: a page left before the end of its
    run leaves their values here, and the browser none.
    """
    _set_filter_again(page)
    if st.session_state.get(PAGE_SHOWN, {}).get("page") != (page or "overview"):
        ui.start_afresh(CODE_FILTER)
    st.session_state[PAGE_SHOWN] = {
        "page": page or "overview",
        "title": title,
        "keys": (),
    }  # the default page has no path


def session_cache(slot: str, identity: tuple) -> dict:
    """Return the session's cache ``slot`` for ``identity``, emptied when the identity moved since the last call."""
    held_for, cache = st.session_state.get(slot, (None, {}))
    if held_for != identity:
        cache = {}
    st.session_state[slot] = (identity, cache)
    return cache


def parsed_snapshot(name: str, data: bytes | DiskFile, project_id: str | None = None) -> Snapshot:
    """Parse once per session, keyed on content.

    The cache lives in the session's state, never in a process-wide cache: when the session ends
    (server.disconnectedSessionTTL after the tab closes), nothing of the files it read stays in the
    server. Past PARSED_KEPT files, one read adds one file and drops the least recently used.
    """
    cache = st.session_state.setdefault("_parsed", {})
    key = (name, content_sha256(data), project_id)
    if key not in cache:
        if len(cache) > PARSED_KEPT:
            del cache[next(iter(cache))]
        index = cached_pmxml_index(name, data) if is_pmxml(data) else None
        cache[key] = load_snapshot(data, name=name, project_id=project_id, pmxml_index=index)
    cache[key] = cache.pop(key)  # most recently used last
    return cache[key]


def cached_pmxml_index(name: str, data: bytes | DiskFile) -> PmxmlIndex:
    """Return the index of a P6 XML file, made once per content.

    The sidebar asks which baselines the file holds on every rerun, and each baseline read from it starts
    from the index. Keyed on the bytes it was made from, since its positions are theirs alone.
    """
    cache = st.session_state.setdefault("_pmxml_index", {})
    key = (name, content_sha256(data))
    if key not in cache:
        cache.clear()  # one baseline file at a time
        cache[key] = index_pmxml(data, name)
    return cache[key]
