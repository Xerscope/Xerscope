"""The separate baseline file: picked in the folder, uploaded in the window, or named by XERSCOPE_BASELINE.

In the folder: the P6 XML exports next to the updates, and every .xer and P6 XML file of its ``baselines``
subfolder (``BASELINES_FOLDER``), which the updates are never read from. A baseline exported as its own
XER can sit there under the name of an update.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, MutableMapping
from pathlib import Path
from typing import BinaryIO

import streamlit as st

from xerscope.app.base.file_headers import date_doubles, is_openable, listed_files
from xerscope.app.base.session import (
    BL_FILE,
    BL_PLANNED,
    content_sha256,
    data_locked,
    is_outside_root,
    open_in_root,
)
from xerscope.app.baseline.kept_baselines import KeptBaseline, kept_in_use
from xerscope.xer import RawXer, is_pmxml, pmxml_files, xer_files
from xerscope.xer.pmxml import DiskFile, open_read_only

# Session key: the ``baseline_files_tag`` of the run, taken once by the sidebar (``baseline_warnings``): every figure
# kept asks for it, and taking it lists the folder.
BASELINE_FILES = "baseline_files"
BASELINES_FOLDER = "baselines"  # the subfolder of the updates' folder that holds baseline files only


def folder_baseline_names(session: MutableMapping | None = None) -> list[str]:
    """Return the baseline files of the folder the updates were read from; none when the updates were uploaded.

    The P6 XML exports next to the updates, by name (a P6 XML export holds a project's baselines, which its
    XER does not), the .xer files of the folder that share a status date and are not ticked as updates (one
    file of a date is read, the others can be the baseline), then the .xer and P6 XML files of the
    ``baselines`` subfolder, as "baselines/<name>". A folder that cannot be listed gives none of its files,
    and a file that cannot be opened is not offered.
    """
    session = st.session_state if session is None else session
    source: tuple = session.get("files_source") or ("none",)
    root = Path(source[1]).expanduser() if source[0] == "folder" else None
    if root is None or not os.path.isdir(root):
        return []
    ticked = set(source[2]) if source[0] == "folder" else set()  # read as updates: not offered as the baseline
    return _names_beside_updates(root, ticked) + _names_in_baselines_folder(root / BASELINES_FOLDER)


def _names_beside_updates(folder: Path, ticked: set[str]) -> list[str]:
    """Return the baseline files next to the updates: the P6 XML exports, then the unticked files of a shared date."""
    exports = listed_files(folder, pmxml_files) or []
    names = [path.name for path in exports if is_openable(path, open_in_root)]
    return names + date_doubles(listed_files(folder, xer_files) or [], ticked)  # an unopenable one has no date


def _names_in_baselines_folder(folder: Path) -> list[str]:
    """Return the files of the ``baselines`` subfolder that can be opened, as "baselines/<name>"."""
    if not os.path.isdir(folder) or is_outside_root(folder):
        return []
    return [
        f"{BASELINES_FOLDER}/{path.name}" for path in _baseline_folder_files(folder) if is_openable(path, open_in_root)
    ]


def _baseline_folder_files(folder: Path) -> list[Path]:
    """Return the .xer and P6 XML files of the ``baselines`` subfolder."""
    return sorted([*(listed_files(folder, xer_files) or []), *(listed_files(folder, pmxml_files) or [])])


def refused_baseline_links(session: MutableMapping | None = None) -> list[str]:
    """Return what ``folder_baseline_names`` leaves out as a link outside the folder root, to say it.

    The files, or "baselines" when the subfolder itself leads outside, whose files are then not listed.

    The .xer files next to the updates are not here: the Files window refuses them and says so.
    """
    session = st.session_state if session is None else session
    source: tuple = session.get("files_source") or ("none",)
    if source[0] != "folder":
        return []
    root = Path(source[1]).expanduser()
    subfolder = root / BASELINES_FOLDER
    refused = [path.name for path in listed_files(root, pmxml_files) or [] if is_outside_root(path)]
    if not os.path.isdir(subfolder):
        return refused
    if is_outside_root(subfolder):
        return [*refused, BASELINES_FOLDER]
    inside = _baseline_folder_files(subfolder)
    return [*refused, *(f"{BASELINES_FOLDER}/{path.name}" for path in inside if is_outside_root(path))]


def is_xml_name(name: str) -> bool:
    """Tell whether a name of ``folder_baseline_names`` is a P6 XML file: one the updates can be looked for in."""
    return name.lower().endswith(".xml")


def picked_folder_baseline(session: MutableMapping | None = None, exports: list[str] | None = None) -> Path | None:
    """Return the folder's P6 XML export picked in the window as the separate baseline file; None when none is picked.

    Only a name of the folder's own list (``exports``, listed here when not given) is taken: the name never
    builds a path elsewhere.
    """
    session = st.session_state if session is None else session
    name = session.get("bl_folder_file")
    if not name:
        return None  # the folder is not listed for nothing: each figure kept asks which file is in use
    exports = folder_baseline_names(session) if exports is None else exports
    if name not in exports:
        return None
    return Path(session["files_source"][1]).expanduser() / name


def is_server_file(env_path: str) -> bool:
    """Tell whether XERSCOPE_BASELINE names a file.

    One in a folder the app may not search counts: it cannot be opened, which the sidebar says.
    ``Path.is_file`` raises on it up to Python 3.13 and answers False from 3.14.
    """
    try:
        return stat.S_ISREG(os.stat(env_path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True


def is_baseline_file_offered(env_path: str, exports: list[str]) -> bool:
    """Return whether a separate baseline file can be had.

    Uploaded, picked in the folder, or named by XERSCOPE_BASELINE (a locked server takes no upload).
    """
    return not data_locked() or is_server_file(env_path) or bool(exports)


def _disk_baseline_file(
    path: Path, name: str = "", opener: Callable[[Path], BinaryIO] = open_read_only
) -> tuple[str, DiskFile]:
    """Return a baseline file of the disk as (name, contents).

    ``name``: the one it is listed under in the folder ("baselines/<name>" in the subfolder, so that it never
    takes the name of an update), else the file's own. The file is handed out to be read where asked, its digest
    kept while it does not change: a rerun reads none of it once its baseline is built, though every figure kept
    asks which file is in use. A P6 XML export runs to gigabytes and is never read whole.
    """
    return name or path.name, DiskFile(path, opener)


def _server_file(env_path: str) -> tuple[str, DiskFile] | None:
    """Return XERSCOPE_BASELINE's file as (name, contents).

    None when it names no file, or one that cannot be opened, which the sidebar says (``server_file_error``).
    """
    if not is_server_file(env_path) or not is_openable(Path(env_path)):
        return None
    return _disk_baseline_file(Path(env_path))


def server_file_error() -> str:
    """Return why XERSCOPE_BASELINE's file cannot be opened, by its name and never its path; "" otherwise."""
    named = os.environ.get("XERSCOPE_BASELINE", "")
    if not named:
        return ""
    if not is_server_file(named):
        return f"{Path(named).name}: no such file."
    try:
        with Path(named).open("rb"):
            return ""
    except OSError as error:
        return f"{Path(named).name}: cannot be read ({error.strerror})."


def _picked_folder_file(session: MutableMapping | None = None, exports: list[str] | None = None):
    """Return the baseline file picked in the folder as (name, contents), None when none is picked."""
    picked = picked_folder_baseline(session, exports)
    if picked is None:
        return None
    session = st.session_state if session is None else session
    return _disk_baseline_file(picked, session.get("bl_folder_file") or "", open_in_root)


def separate_baseline_file(env_path: str | None, exports: list[str]) -> tuple[str, bytes | DiskFile] | None:
    """Return the separate baseline file.

    The one picked in the folder (among ``exports``), else the one uploaded in the window, else
    XERSCOPE_BASELINE's.
    """
    picked = _picked_folder_file(exports=exports)
    if picked is not None:
        return picked
    source = None if data_locked() else st.session_state.get("bl_file")
    env_path = os.environ.get("XERSCOPE_BASELINE", "") if env_path is None else env_path
    return _server_file(env_path) if source is None else source


def separate_items(session: MutableMapping) -> list[tuple[str, bytes | DiskFile]]:
    """Return the separate baseline file as (name, contents), when one is in use.

    Picked in the folder, uploaded or XERSCOPE_BASELINE: the baseline or the fallback of the window, else the
    P6 XML export the updates are looked for in (an XER is no such export), whatever is picked for the latest.
    None while nothing is chosen, nor on planned dates, which each file holds.
    """
    is_the_baseline = session.get("bl_choice") == BL_FILE or session.get("bl_fallback") == BL_FILE
    if not is_the_baseline and session.get("bl_choice") in (None, BL_PLANNED):
        return []
    held = _picked_folder_file(session)
    if held is None and not data_locked():
        held = session.get("bl_file")
    if held is None:
        held = _server_file(os.environ.get("XERSCOPE_BASELINE", ""))
    if held is None or not (is_the_baseline or is_pmxml(held[1])):
        return []
    return [held]


def _kept_items(session: MutableMapping) -> list[KeptBaseline]:
    """Return the baselines kept for the earlier updates whose file is neither an update read nor the one in use.

    Once each: a P6 XML export is kept baseline by baseline, so two of one file are two.
    """
    updates = {part for part in session.get("signature") or () if isinstance(part, tuple)}
    known = updates | set(_separate_tag(session))
    found: dict[tuple, KeptBaseline] = {}
    for kept in kept_in_use(session):
        file = (kept.file_name, kept.file_digest)
        if file not in known:
            part = kept.baseline.snapshot.project_id if isinstance(kept.contents, RawXer) else ""
            found.setdefault((*file, part), kept)
    return list(found.values())


def baseline_items(session: MutableMapping) -> list[tuple[str, bytes | DiskFile | RawXer]]:
    """Return every baseline file a figure can come from: ``separate_items``, then those the earlier updates keep.

    Their names are secrets as the updates' are: what anonymizes a download reads them all.
    """
    return [(name, contents) for name, contents, _project_id in baseline_items_read(session)]


def baseline_items_read(session: MutableMapping) -> list[tuple[str, bytes | DiskFile | RawXer, str | None]]:
    """Return each ``baseline_items`` file with the id of the project read from it, None for its default one.

    The separate file: the one picked in the window. A kept baseline: the one it was kept with.
    """
    picked = session.get("bl_file_project")
    separate = [(name, contents, picked) for name, contents in separate_items(session)]
    kept = [(held.file_name, held.contents, str(held.baseline.snapshot.project_id)) for held in _kept_items(session)]
    return separate + kept


def _separate_tag(session: MutableMapping) -> tuple[tuple[str, str], ...]:
    return tuple((name, content_sha256(data)) for name, data in separate_items(session))


def baseline_files_tag(session: MutableMapping) -> tuple[tuple[str, str], ...]:
    """Return the (name, digest) of each ``baseline_items`` file.

    With the signature, which files an anonymizer or an extract was built from.
    """
    return _separate_tag(session) + tuple((kept.file_name, kept.file_digest) for kept in _kept_items(session))


def separate_file_tag() -> tuple[tuple[str, str], ...]:
    """Return ``baseline_files_tag`` as if the separate file were the choice: the file it would be read from now."""
    asked = ("bl_file", "bl_folder_file", "files_source")
    return _separate_tag({**{key: st.session_state.get(key) for key in asked}, "bl_choice": BL_FILE})


def drafted_baseline_file(folder_file: str, upload, exports: list[str]) -> tuple[str, bytes | DiskFile] | None:
    """Return the separate baseline file the window's draft points at, before Done applies it.

    ``folder_file``: the one drafted in the folder's list; ``upload``: the one uploaded now (an UploadedFile
    or None); else the one in force (held or named by XERSCOPE_BASELINE).
    """
    if folder_file and folder_file in exports:  # "" is the window's "(none)"
        session = {"files_source": st.session_state.get("files_source"), "bl_folder_file": folder_file}
        return _picked_folder_file(session, exports)
    if upload is not None and not data_locked():
        return upload.name, upload.getvalue()
    return separate_baseline_file(None, [])
