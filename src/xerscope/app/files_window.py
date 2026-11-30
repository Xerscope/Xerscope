"""The Files window of the sidebar: file listing, uploads and the project fields; the draw of either window."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import streamlit as st

from xerscope.app import ui
from xerscope.app.baseline_window import baseline_dialog
from xerscope.app.session import (
    DRAFT_KEY,
    FILES_SCOPE,
    FILES_UPLOAD_SCOPE,
    KEPT_UPLOADS_SCOPE,
    NBSP,
    UPLOAD_TYPES,
    WINDOW_BASELINE,
    _close_window,
    _data_locked,
    _digest,
    _folder_key,
    _project_draft,
    folder_root,
    folder_under_root,
)
from xerscope.app.window_draft import WindowDraft, _same_names, collect_widgets, draw_foot
from xerscope.store import SnapshotStore
from xerscope.xer import FileHeader, Snapshot, XerError, baseline_copies, load_header, xer_files
from xerscope.xer.model import HEADER_TABLES, INCOMPLETE, project_counts_text, read_header
from xerscope.xer.parser import parse_bytes


def _header_date(name: str, data: bytes) -> pd.Timestamp | None:
    """Return the file's status date from its PROJECT rows only, for the reading order; None when unreadable."""
    try:
        return read_header(parse_bytes(data, source=name, keep=HEADER_TABLES)).data_date
    except XerError:
        return None


def most_recent_first(items: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Return the files by status date, latest first (unreadable last).

    The pages open on the latest update, so it is read first and the others follow in the background.
    """
    dates = {name: _header_date(name, data) for name, data in items}
    return sorted(items, key=lambda item: (dates[item[0]] is None, -(dates[item[0]] or pd.Timestamp(0)).value))


def _cached_header(key: tuple, load: Callable[[], FileHeader]) -> FileHeader | str:
    """Return what ``load`` reads of a file's header, or why it cannot be read.

    Kept in the session's state like the parsed files, under ``key``: a folder file's name, size and
    modification time, or an upload's name and digest.
    """
    cache = st.session_state.setdefault("_headers", {})
    if key not in cache:
        if len(cache) > 256:
            cache.clear()
        try:
            cache[key] = load()
        except XerError as exc:
            cache[key] = str(exc)
    return cache[key]


def _header(path: Path) -> FileHeader | str:
    """Return the header (PROJECT and TASK only) of a file of the folder, or why it cannot be read."""
    try:
        stat = path.stat()
    except OSError:  # removed since the folder was listed
        return "no longer in the folder"
    return _cached_header((str(path), stat.st_size, stat.st_mtime_ns), lambda: load_header(path))


def _upload_header(name: str, digest: str, data: bytes) -> FileHeader | str:
    """Return the header of an uploaded file (its ``digest`` known), or why it cannot be read."""
    return _cached_header(
        ("upload", name, digest), lambda: read_header(parse_bytes(data, source=name, keep=HEADER_TABLES))
    )


def _refusals(names: list[str], headers: list[FileHeader | str]) -> list[str | None]:
    """Return, for each file, why it cannot be ticked, None when it can.

    Unreadable, cut short (no %E end line), or sharing its status date with an earlier file: the series
    holds one update per status date, so of the files sharing one only the first by listing is read.
    The reasons are Markdown-safe text.
    """
    first_by_date: dict[pd.Timestamp, int] = {}
    reasons: list[str | None] = []
    for index, header in enumerate(headers):
        if isinstance(header, str):
            reasons.append("truncated (no %E end line)" if INCOMPLETE in header else "unreadable")
            continue
        earlier = first_by_date.setdefault(header.data_date, index) if header.data_date is not None else index
        reasons.append(None if earlier == index else f"same date as {ui.label_text(names[earlier])}")
    return reasons


def _refused_by_file(files: list[tuple[str, str]], refusals: list[str | None]) -> dict[tuple[str, str], str]:
    """Return the files that cannot be ticked with why, by (name, digest): what ``problems`` checks the choice against.

    A file of a folder has no digest: ("name", "").
    """
    return {file: reason for file, reason in zip(files, refusals, strict=True) if reason}


def _describe_file(name: str, header: FileHeader | str, refusal: str | None) -> tuple[str, str]:
    """Return the tick box label and help for a file not read yet, from its header.

    What build_snapshot would take from it, the project, its status date and its number of tasks on the
    label itself. ``refusal``: why it cannot be ticked (``_refusals``), said last on the label.
    """
    # a widget label and its help are Markdown; the label is also the box's accessible name (ui.label_text)
    if isinstance(header, str):
        return f"{ui.label_text(name)} — {refusal}", ui.md_text(header)
    counts = header.project_task_counts  # keyed by proj_id
    ids = [proj_id for proj_id, code in header.project_codes.items() if code == header.project_code]
    tasks = counts.get(ids[0]) if len(ids) == 1 else None  # two projects with one code: no count
    label = f"{ui.label_text(name)} — {ui.label_text(header.project_code)} · {ui.fmt_date(header.data_date)}"
    if tasks is not None:
        label += f" · {int(tasks):,} tasks".replace(",", NBSP)
    if len(counts) > 1:
        label += f" · {len(counts)} projects"
    if refusal:
        label += f" — {refusal}"
    codes = {proj_id: ui.md_text(value) for proj_id, value in header.project_codes.items()}
    details = (
        f"Project: {ui.md_text(header.project_code)} ({header.selected_by})  \n"
        f"Projects in file (TASK rows): {project_counts_text(counts, codes)}  \n"
        f"Status date: {ui.fmt_date(header.data_date)} (from {header.data_date_source or 'nothing'})"
    )
    return label, details


def _select_all_line(keys: dict[str, str], readable: list[str], folder_id: str, chosen: tuple[str, ...]) -> None:
    """Show the count of ticked files with the Select all and Clear buttons.

    ``keys``: the widget key of each file's box, by file name; ``readable``: the names Select all ticks (not the
    files refused); ``chosen``: the names ticked before a box is drawn (its widget holds the value once drawn).
    """

    def tick_all(value: bool) -> None:
        """Select all ticks every file that can be ticked (``readable``); Clear unticks all."""
        names = readable if value else list(keys)
        st.session_state.update({keys[name]: value for name in names})

    ticked = sum(bool(st.session_state.get(key, name in chosen)) for name, key in keys.items())
    count, select, clear = st.columns([2, 1, 1], vertical_alignment="center")
    count.caption(f"{ticked} of {len(keys)} ticked")
    select.button(
        "Select all",
        key=f"all:{folder_id}",
        on_click=tick_all,
        args=(True,),
        width="stretch",
        help="Ticks every readable file of the folder except the doubles of one status date. "
        "Use it to load a whole folder in one go.",
    )
    clear.button(
        "Clear",
        key=f"none:{folder_id}",
        on_click=tick_all,
        args=(False,),
        width="stretch",
        help="Unticks every file of the folder. Use it to start the choice again.",
    )


def _folder_boxes(draft: WindowDraft, folder: str, chosen: tuple[str, ...]) -> tuple[str, ...]:
    """Show one tick box per XER file of ``folder`` and return the names ticked.

    A file that cannot be read has its box disabled (``_refusals``) and is noted in ``draft.refused``.

    ``chosen``: the names the draft starts from, ticked when the window draws afresh: the boxes start
    from it under keys new to this opening, so what the browser shows is what the server counts.
    """
    root = folder_under_root(folder)
    if root is None:
        st.error(f"Folder outside {folder_root()}: set XERSCOPE_FOLDER_ROOT to read another tree")
        return ()
    files = xer_files(root) if root.is_dir() else []
    if not files:
        st.error("Folder not found" if not root.is_dir() else "No .xer file in that folder")
        return ()
    # Widget keys name the folder by a hash: a key shows in the page as a CSS class, and the
    # folder path is the server's.
    folder_id = hashlib.sha256(str(root).encode()).hexdigest()[:12]
    # nothing ticked by default: a file is read (up to ~1 GB for a 40 MB export) only once asked for
    keys = {path.name: ui.fresh_key(FILES_SCOPE, f"{folder_id}:{path.name}") for path in files}

    names = [path.name for path in files]
    headers = [_header(path) for path in files]
    refusals = _refusals(names, headers)
    draft.refused.update(_refused_by_file([(name, "") for name in names], refusals))
    _select_all_line(
        keys, [name for name, reason in zip(names, refusals, strict=True) if not reason], folder_id, chosen
    )
    picked = []
    with st.container(key="files_list_folder"):
        for name, header, refusal in zip(names, headers, refusals, strict=True):
            label, details = _describe_file(name, header, refusal)
            if st.checkbox(label, value=name in chosen, key=keys[name], help=details, disabled=refusal is not None):
                picked.append(name)
    if not picked:
        st.info("Tick at least one file to read")
    return tuple(picked)


def _upload_files(draft: WindowDraft, uploads) -> tuple[dict[tuple[str, str], bytes], set[tuple[str, str]]]:
    """Return the files to list by (name, digest), and the keys of those uploaded since the draft listed them.

    The files the draft lists come first, an unticked one still unticked (an upload widget starts empty each
    time a window draws afresh); the draft then lists every file shown.
    """
    files = {(name, _digest(data)): data for name, data in draft.uploads}
    new = set()
    for upload in uploads or []:
        key = (upload.name, _digest(upload.getvalue()))
        if key not in files:
            files[key] = upload.getvalue()
            new.add(key)
    draft.uploads = tuple((name, data) for (name, _), data in files.items())
    return files, new


def _upload_boxes(draft: WindowDraft, uploads) -> tuple[tuple[str, bytes], ...]:
    """Show one tick box per uploaded file and return the files left ticked.

    Described like the files of a folder; ticked by default unless refused (``_refusals``), when the box
    is disabled.
    """
    start = draft.start or ("none",)
    ticked = {(name, _digest(data)) for name, data in start[1]} if start[0] == "upload" else set()
    files, new = _upload_files(draft, uploads)
    headers = [_upload_header(name, digest, data) for (name, digest), data in files.items()]
    refusals = _refusals([name for name, _ in files], headers)
    draft.refused.update(_refused_by_file(list(files), refusals))
    picked = []
    with st.container(key="files_list_upload"):
        for (key, data), header, refusal in zip(files.items(), headers, refusals, strict=True):
            name, digest = key
            label, details = _describe_file(name, header, refusal)
            if st.checkbox(
                label,
                value=key in ticked or (key in new and refusal is None),
                key=ui.fresh_key(KEPT_UPLOADS_SCOPE, f"{digest[:12]}:{name}"),
                help=f"{details}  \n{len(data) / 1e6:.1f} MB",
                disabled=refusal is not None,
            ):
                picked.append((name, data))
    for name, count in _same_names(picked).items():
        st.error(f"{count} files named {ui.md_text(name)}: untick all but one")
    return tuple(picked)


def _files_section(draft: WindowDraft, store: SnapshotStore | None) -> tuple | None:
    """Show the upload, folder and the list of files with a box to leave one out.

    Then the project read from each file of the series; the choice Done would validate.
    """
    start = draft.start or ("none",)
    if _data_locked():
        folder, uploads = draft.folder, None
        st.caption("Server folder")
    else:
        uploads = st.file_uploader(
            "Upload .xer files",
            type=UPLOAD_TYPES,
            accept_multiple_files=True,
            key=ui.fresh_key(FILES_UPLOAD_SCOPE, "files"),
            help="Reads P6 exports (.xer) kept in this session's memory only; nothing is written to disk. "
            "Use it for files on this computer; a folder path below reads from the server instead.",
        )
        folder = st.text_input(
            "…or read a folder",
            value=draft.folder,
            key=_folder_key(),
            placeholder="/path/to/exports",
            help="A folder of the server whose .xer files are listed below for ticking. "
            "Use it for a weekly series kept on the server; uploads above take precedence.",
        )
    draft.refused = {}
    kept = _upload_boxes(draft, uploads)
    picked = () if kept else _folder_boxes(draft, folder, start[2] if start[0] == "folder" else ()) if folder else ()
    if store is not None:
        _projects_fields(draft, store)
    if kept:
        return ("upload", kept)
    return ("folder", folder, picked) if picked else None


def _projects_fields(draft: WindowDraft, store: SnapshotStore) -> None:
    """Show one row per file of the series.

    The project read from it and the rule that picked it, and a list of its projects when more than one
    can be analysed once its baseline copies are set aside, on a draft that Done applies
    (``window_draft.apply``); otherwise the row says it holds a baseline copy.
    """
    st.caption("Project read from each file · why")
    with st.container(key="files_projects"):
        for snapshot in sorted(store, key=lambda snapshot: snapshot.source):
            labels = _project_labels(snapshot)
            copies = set(baseline_copies(snapshot.file_projects)) & set(labels)
            # the projects one could analyse: the baseline copies set aside, unless one is the project read
            choices = (set(labels) - copies) | {snapshot.project_id}
            row = f"{ui.md_text(snapshot.source)} — **{ui.md_text(snapshot.project_code)}** · " + ui.md_text(
                snapshot.selected_by
            )
            aside = len(copies - choices)
            if len(choices) < 2 and aside:
                row += " · + baseline copy" if aside == 1 else f" · + {aside} baseline copies"
            st.markdown(row)
            if len(choices) < 2:
                continue
            picked = draft.projects.get(snapshot.source)
            st.selectbox(
                f"Project of {snapshot.source}",
                list(labels),
                index=list(labels).index(picked if picked in labels else snapshot.project_id),
                format_func=labels.get,
                key=_project_draft(snapshot.source),
                label_visibility="collapsed",
                help="The project of this file the pages analyse, when the file holds several (its P6 Project "
                "Baselines are listed aside). Use it when the analysed project is not the one picked by default.",
            )
    with st.expander("Selection details"):
        st.caption(
            "One project per file: the one picked in its list, otherwise baseline copies (sum_base_proj_id, "
            "orig_proj_id) set aside, the most TASK rows, then the latest status date, then the first in the "
            "file. Picked by says which rule decided. "
            "Status date: PROJECT.last_recalc_date, else plan_start_date. "
            "One file per status date."
        )
        table = store.selection()
        st.dataframe(
            table.assign(data_date=table["data_date"].map(ui.fmt_date)),
            hide_index=True,
            key="files_selection",
            column_config={
                "file": "File",
                "project": "Project",
                "selected_by": "Picked by",
                "projects_in_file": "Projects in file (TASK rows)",
                "data_date": "Status date",
                "data_date_from": "Status date from",
                "baseline": "Baseline (P6 Project Baseline)",
                "activities": "Tasks",
            },
        )


@st.dialog("Files", width="large", on_dismiss=_close_window)
def _files_dialog(store: SnapshotStore | None) -> None:
    """Show the Files window of the sidebar's Files line.

    A widget inside it reruns this function only (st.dialog is a fragment): nothing applies before Done,
    which reads the files and sets the baseline choice; closing it otherwise changes nothing.
    """
    draft = st.session_state[DRAFT_KEY]
    collect_widgets(draft)
    with st.container(key="files_sheet"):
        draft.files = _files_section(draft, store)
        draw_foot(draft, store, WINDOW_BASELINE if store is not None else None)


def draw_window(store: SnapshotStore | None) -> None:
    """Show the window ``window_section`` names; the Baseline one only once a series is read."""
    if store is not None and st.session_state.get("window_section") == WINDOW_BASELINE:
        baseline_dialog(store)
    else:
        _files_dialog(store)


def _project_labels(snapshot: Snapshot) -> dict[str, str]:
    """Return the projects of ``snapshot``'s file that own activities, by proj_id, in file order.

    Code, data date, activities and, for a baseline copy, the project it is the baseline of.
    """
    table = snapshot.file_projects
    codes = dict(zip(table["proj_id"], table["proj_short_name"], strict=True))
    copies = baseline_copies(table)
    labels = {}
    for _, row in table[table["tasks"] > 0].iterrows():
        label = f"{row['proj_short_name']} · {ui.fmt_date(row['data_date'])} · {row['tasks']} tasks"
        if row["proj_id"] in copies:
            label += f" · baseline of {codes[copies[row['proj_id']]]}"
        labels[row["proj_id"]] = label
    return labels
