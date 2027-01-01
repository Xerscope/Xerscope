"""Reading the series into the session: background jobs, the lexicon and the sidebar loader."""

from __future__ import annotations

import functools
import hashlib
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from xerscope.analysis import query
from xerscope.app.access import sign_in
from xerscope.app.base import ui
from xerscope.app.base.file_headers import listed_files
from xerscope.app.base.reading import read_update, read_updates, store_of
from xerscope.app.base.session import (
    BASELINE_ASKED,
    BASELINE_SET,
    REFUSED_LINK,
    SNAP_CHOICE,
    WINDOW_BASELINE,
    LinkOutsideRoot,
    content_sha256,
    counted,
    data_date_period,
    disk_file_sha256,
    folder_under_root,
    forget_downloads,
    open_in_root,
    parsed_snapshot,
    picked_project_by_file,
)
from xerscope.app.baseline.baseline_warnings import apply_baseline_choice
from xerscope.app.baseline.kept_baselines import keep_only_loaded
from xerscope.app.baseline.window_draft import open_window
from xerscope.app.files.files_window import draw_window, most_recent_first
from xerscope.store import DuplicateDataDate, SnapshotStore
from xerscope.xer import Snapshot, xer_files


def _parse_cached(data: bytes, name: str, project_id: str | None = None) -> Snapshot:
    """Run ``parsed_snapshot`` with ``load_snapshot``'s signature, for ``reading.read_update``."""
    return parsed_snapshot(name, data, project_id)


def _read(name: str, data: bytes) -> Snapshot:
    """Return the snapshot of one file.

    The project picked for it in the window, else the file's default project (``_default_project`` in the
    model).
    """
    snapshot = parsed_snapshot(name, data)
    chosen = picked_project_by_file().get(name)
    if chosen in set(snapshot.file_projects["proj_id"]):
        return snapshot if chosen == snapshot.project_id else parsed_snapshot(name, data, project_id=chosen)
    return snapshot


def _build(
    items: list[tuple[str, bytes]], on_file: Callable[[int, str], None] | None = None
) -> tuple[SnapshotStore | None, list[str]]:
    """Read each file for the project picked for it, else its default project.

    So a project renamed between updates still loads. ``on_file(index, name)`` is called before each file
    is read (the sidebar's progress line). The file is read and its error worded as on a worker process
    (``reading.read_update``), the series built as there (``reading.store_of``).
    """
    choices, results = picked_project_by_file(), []
    for index, (name, data) in enumerate(items):
        if on_file is not None:
            on_file(index, name)
        _, result, _ = read_update(name, data, choices.get(name), parse=_parse_cached)
        results.append((name, result))
    return store_of(results)


def background_jobs() -> bool:
    """Return whether the files after the first and the Overview scores are read in a thread while the pages draw.

    XERSCOPE_SYNC_LOAD=1 (the tests: AppTest returns when the script ends) does everything in the script
    run.
    """
    return os.environ.get("XERSCOPE_SYNC_LOAD", "").lower() not in ("1", "true", "yes")


def _lexicon_dirs(name: str) -> list[Path]:
    """Return the folder ``name`` (generated, curated) of XERSCOPE_LEXICON; none when unset."""
    root = os.environ.get("XERSCOPE_LEXICON", "")
    return [Path(root) / name] if root else []


@functools.cache
def lexicon_and_errors() -> tuple[query.Lexicon, tuple[str, ...]]:
    """Return the Ask field's trade words.

    The *.toml of XERSCOPE_LEXICON's curated/ folder (a company's own words, kept outside the repository;
    none ships with the app), and the files and refusals skipped with why. Read once for the process: it
    holds no session's data. The errors show on the Debug page, never to a visitor of another page.
    """
    found, errors = query.load_lexicon(*_lexicon_dirs(query.CURATED))
    return found, tuple(errors + query.load_refusals(*_lexicon_dirs(query.CURATED))[1])


def lexicon() -> query.Lexicon:
    """Return the Ask field's trade words, without the errors met reading them."""
    return lexicon_and_errors()[0]


@functools.cache
def refusals() -> list[tuple[str, frozenset[str]]]:
    """Return the generated groups curated/ refuses.

    They win over generated/ and over the variants derived in memory.
    """
    return query.load_refusals(*_lexicon_dirs(query.CURATED))[0]


@functools.cache
def file_variants() -> dict[str, list[list[str]]]:
    """Return the variant groups that name their source column.

    Generated/ (``xerscope lexicon build``) less the curated refusals, and curated/'s own; merged with
    those derived in memory.
    """
    generated = query.refuse(query.load_variants(*_lexicon_dirs(query.GENERATED)), refusals())
    curated = query.load_variants(*_lexicon_dirs(query.CURATED))
    return {column: generated.get(column, []) + curated.get(column, []) for column in sorted({*generated, *curated})}


# One series read at a time in the whole process: an export takes about a gigabyte while it is parsed, and two
# readers' loads side by side would pass the memory cap, which ends every session (docs/deploy.md §7).
_ONE_LOAD = threading.Lock()


@dataclass
class LoadJob:
    """Hold the files being read in a thread, which hands them to worker processes (``reading``).

    ``results`` starts with the files the session parsed already and fills as each other file is read
    (name -> Snapshot, or the error text), ``done`` once every file was tried. Nothing of a partial series
    is shown: the pages wait for ``done``.
    """

    items: list[tuple[str, bytes]]
    choices: dict[str, str]
    results: dict[str, Snapshot | str] = field(default_factory=dict)
    cache: dict[tuple, Snapshot] = field(default_factory=dict)  # parsed_snapshot's keys, merged once collected
    done: bool = False
    cancelled: bool = False  # set when another choice of files replaces this one: stop reading
    thread: threading.Thread | None = None

    def run(self) -> None:
        """Read each file not yet in ``results`` in turn into it, once no other load runs, then set ``done``."""
        waiting = [(name, data) for name, data in self.items if name not in self.results]
        try:
            with _ONE_LOAD:
                self._read(waiting)
        finally:
            self.done = True

    def _read(self, waiting: list[tuple[str, bytes]]) -> None:
        """Read the ``waiting`` files; none when the job was replaced while it waited for its turn."""
        if self.cancelled:
            return
        for name, result, cache in read_updates(waiting, self.choices, lambda: self.cancelled):
            self.cache.update(cache)
            self.results[name] = result


def _parsed_snapshots(items: list[tuple[str, bytes]], choices: dict[str, str]) -> dict[str, Snapshot]:
    """Return, by file name, the snapshot of each file the session parsed already for the project picked for it.

    The files a series change leaves as they were are not read again, as on the synchronous path.
    """
    cache = st.session_state.get("_parsed", {})
    found = {}
    for name, data in items:
        digest = content_sha256(data)
        snapshot = cache.get((name, digest, None))
        chosen = choices.get(name)
        if snapshot is not None and chosen in set(snapshot.file_projects["proj_id"]) and chosen != snapshot.project_id:
            snapshot = cache.get((name, digest, chosen))
        if snapshot is not None:
            found[name] = snapshot
    return found


def _has_a_file_to_parse(items: list[tuple[str, bytes]]) -> bool:
    """Return whether a file of the choice is not parsed by the session, for the project picked for it."""
    return len(_parsed_snapshots(items, picked_project_by_file())) < len(items)


def _start_load(items: list[tuple[str, bytes]]) -> LoadJob:
    """Read every chosen file in a daemon thread (the session's choice of project per file taken as it stands).

    The pages show the progress and draw once the series is complete.
    """
    choices = dict(picked_project_by_file())
    job = LoadJob(most_recent_first(items), choices, results=_parsed_snapshots(items, choices))
    job.thread = threading.Thread(target=job.run, name="xerscope-load", daemon=True)
    job.thread.start()
    return job


def _collect(job: LoadJob) -> tuple[SnapshotStore | None, list[str]]:
    """Return the store of the files read, in the order of the series, and the errors met.

    A file the thread never reached (it died before) is named among them: a series short of an update would
    pass for the complete one. Done on the same files reads nothing, so the message says to untick the file first.
    """
    st.session_state.setdefault("_parsed", {}).update(job.cache)
    unread = "not read; untick it and press Done, then tick it and press Done again"
    return store_of((name, job.results.get(name, f"{name}: {unread}")) for name, _ in job.items)


@st.fragment(run_every=1.0)
@sign_in.polled
def _poll_load() -> None:
    """Show the reading progress, redrawn alone every second (the page is not).

    One rerun of the app once every file is read, which draws the pages on the complete series.
    """
    job: LoadJob | None = st.session_state.get("_load_job")
    if job is None:
        return
    if job.done:
        st.rerun(scope="app")
    read, total = len(job.results), len(job.items)
    st.progress(read / total, text=f"Reading the updates · {read}/{total}")


def _listed_updates(root: Path) -> list[Path] | None:
    """Return the .xer files of ``root``; None when the folder does not answer or cannot be listed."""
    return listed_files(root, xer_files) if os.path.isdir(root) else None


def _chosen_items() -> tuple[tuple, list[tuple[str, bytes]] | None, list[str]]:
    """Return the signature of the files validated in the window.

    Their contents when they changed since the last run (None: unchanged, or nothing chosen when the
    signature is empty), and a message per file ticked that is no longer in the folder (moved or replaced
    on the share between two runs) or cannot be opened, one for them all when the folder itself does not
    answer or cannot be listed.
    """
    source = st.session_state.get("files_source")
    if source is None:
        return (), None, []
    if source[0] == "upload":
        # keyed on content, so a corrected file of the same name and size is read again
        signature = ("upload",) + tuple(sorted((name, content_sha256(data)) for name, data in source[1]))
        if signature == st.session_state.get("signature"):
            return signature, None, []
        return signature, list(source[1]), []
    _, folder, names = source
    root = folder_under_root(folder)
    if root is None:
        return (), None, []
    files = _listed_updates(root)
    if files is None:
        unread = counted(len(names), "file")
        return ("folder", str(root)), [], [f"The folder of the updates cannot be reached: {unread} not read"]
    listed = {path.name: path for path in files}
    previous = st.session_state.get("signature") or ()
    # the bytes of a file whose digest did not change are those already held: not read again
    held = dict(st.session_state.get("items") or []) if previous[:2] == ("folder", str(root)) else {}
    digests, items, gone = _read_ticked(names, listed, held, previous[2:])
    if not digests and not gone:
        return (), None, []
    signature = ("folder", str(root), *digests)
    if signature == previous:
        return signature, None, gone
    return signature, items, gone


def _read_ticked(
    names, listed: dict[str, Path], held: dict[str, bytes], previous: tuple
) -> tuple[list[tuple[str, str]], list[tuple[str, bytes]], list[str]]:
    """Return the digest and contents of each ticked file, in name order.

    And a message per file no longer in the folder, or that cannot be opened. A file whose digest is in
    ``previous`` keeps the bytes already held.
    """
    digests, items, gone = [], [], []
    for name in sorted(names):
        try:
            path = listed[name]
            digest = disk_file_sha256(path, open_in_root)
            data = held[name] if name in held and (name, digest) in previous else _read_bytes(path)
        except (KeyError, FileNotFoundError):
            gone.append(f"{name}: no longer in the folder; the file is skipped")
            continue
        except LinkOutsideRoot:
            gone.append(f"{name}: {REFUSED_LINK}; the file is skipped")
            continue
        except OSError:  # no right to it, or held by another program
            gone.append(f"{name}: cannot be opened; the file is skipped")
            continue
        digests.append((name, digest))
        items.append((name, data))
    return digests, items, gone


def _read_bytes(path: Path) -> bytes:
    """Return the contents of a file of the folder, read through ``open_in_root``."""
    with open_in_root(path) as file:
        return file.read()


def _apply_file_choices(store: SnapshotStore) -> SnapshotStore:
    """Read again, for the project picked in the window, the files read for another one.

    The other files keep their snapshot.
    """
    data = dict(st.session_state.get("items") or [])
    snapshots = list(store)
    for i, snapshot in enumerate(snapshots):
        chosen = picked_project_by_file().get(snapshot.source)
        if chosen and chosen != snapshot.project_id and snapshot.source in data:
            snapshots[i] = _read(snapshot.source, data[snapshot.source])
    if all(new is old for new, old in zip(snapshots, store, strict=True)):
        return store
    undated = [snapshot.source for snapshot in snapshots if snapshot.data_date is None]
    if undated:
        return _refuse_picks(snapshots, store, f"{undated[0]}: the project picked has no status date")
    try:
        picked = SnapshotStore(snapshots)
    except DuplicateDataDate as error:
        return _refuse_picks(snapshots, store, str(error))
    st.session_state.pop("pick_error", None)
    st.session_state["store"] = picked
    return picked


def _refuse_picks(snapshots: list[Snapshot], store: SnapshotStore, reason: str) -> SnapshotStore:
    """Return the series as it was: drop the picks that changed a file, and say why in the sidebar."""
    for new, old in zip(snapshots, store, strict=True):
        if new is not old:
            picked_project_by_file().pop(new.source, None)
    st.session_state["pick_error"] = f"{reason}. Pick another project."
    return store


def _forget_previous_series() -> None:
    """Stop the reading and the score computation still running for the previous choice of files.

    Another choice of files was validated: drop what was cached for it (analysis results, baselines read
    from the files), and the choices made on the pages. The parsed files are pruned once the new series is
    read (``_keep_parsed``): an unchanged file is not read twice.
    """
    for slot in ("_load_job", "_score_job"):
        job = st.session_state.get(slot)
        if job is not None and not job.done:
            job.cancelled = True
    st.session_state.update(_load_job=None, _score_job=None)
    for cache in ("_memo", "_file_baselines", "_baselines_for", "_linked_baselines", "_update_baselines"):
        st.session_state.pop(cache, None)
    st.session_state.pop("_anonymizers", None)  # the text values of the files read before
    st.session_state.pop("pick_error", None)
    forget_downloads(st.session_state)
    ui.forget_choices()
    st.session_state.pop(SNAP_CHOICE, None)


def _keep_parsed(items: list[tuple[str, bytes]]) -> None:
    """Keep in the parse cache only the files of the series just read.

    A snapshot of a 4 000-activity export holds about 30 MB, and the files of earlier choices are not read
    back.
    """
    current = {(name, hashlib.sha256(data).hexdigest()) for name, data in items}
    cache = st.session_state.get("_parsed", {})
    for key in [key for key in cache if key[:2] not in current]:
        del cache[key]


def _empty_the_series() -> None:
    """Leave the session with no series, as nothing is ticked.

    That is another choice too: a series held or being read is stopped and dropped, with its parsed files.
    """
    if st.session_state.get("signature") or st.session_state.get("_load_job") is not None:
        _forget_previous_series()
        _keep_parsed([])
    st.session_state.update(store=None, signature=(), errors=[], items=None, _load_job=None)


def load_series(on_file: Callable[[int, int, str | None], None]) -> SnapshotStore | None:
    """Return the store of the files chosen in the window, read now if the choice changed.

    ``on_file(index, count, name)`` is called once with ``name`` None before the first file of an in-run
    read, then before each file. A choice with a file to parse is read in a thread, one file or more, so that
    it waits its turn (``_ONE_LOAD``), and is not returned until it is done; one whose files are all parsed
    already is built in the run. Nothing is drawn: the caller shows the progress and the sidebar.
    """
    signature, items, gone = _chosen_items()
    if items is not None:
        _forget_previous_series()
    if items is not None and background_jobs() and _has_a_file_to_parse(items):
        # read in a thread, on worker processes when there are several; the pages wait and draw once, on
        # the complete series (a partial one redrew every page and moved the default baseline per file)
        job = _start_load(items)
        st.session_state.update(store=None, signature=signature, items=items, errors=gone, _load_job=job)
    elif items is not None:
        count = len(items)
        if count:
            on_file(0, count, None)
        store, errors = _build(items, on_file=lambda index, name: on_file(index, count, name))
        st.session_state.update(store=store, signature=signature, errors=[*gone, *errors], items=items, _load_job=None)
        _keep_parsed(items)
    elif not signature:
        _empty_the_series()
    job: LoadJob | None = st.session_state.get("_load_job")
    if job is not None and job.done:
        store, errors = _collect(job)
        st.session_state.update(store=store, errors=[*st.session_state.get("errors", []), *errors], _load_job=None)
        _keep_parsed(job.items)
    store: SnapshotStore | None = st.session_state.get("store")
    if store is not None:
        store = _apply_file_choices(store)
    if store or not signature:  # no update read of the files chosen: still being read, or the folder is out of reach
        keep_only_loaded(store)
    return store


def _show_reading(lines: list[DeltaGenerator], index: int, count: int, name: str | None) -> None:
    """Write the progress of the in-run read into the sidebar line opened by the first call, kept in ``lines``."""
    if name is None:
        lines.append(st.sidebar.empty())
        text = f"Reading {counted(count, 'file')}…"
    else:
        text = f"Reading {ui.md_text(name)} · {index + 1}/{count}"
    lines[0].progress(index / count, text=text)


def draw_sidebar(store: SnapshotStore | None, files_line: DeltaGenerator) -> None:
    """Draw the Files line in its reserved slot, the errors, the pickers and the switches of the series read."""
    sidebar = st.sidebar
    # written once the projects are read: the count and dates are theirs
    files_line.button(
        f"Files · {files_and_projects_label(store)}" if store is not None else "Files · none read",
        key="files_button",
        help=f"Projects read: {', '.join(sorted({ui.md_text(snapshot.project_code) for snapshot in store}))}; "
        f"{counted(len(store), 'update')}, {data_date_period(store)}. "
        "Open to change the files or the project read from each."
        if store is not None
        else "Open to upload files or read a folder.",
        type="tertiary",
        width="stretch",
        shortcut="F",
        on_click=open_window,
        args=("files",),
    )
    if store is not None and store.messages:
        sidebar.page_link(
            "views/messages.py",
            label=f"Messages · {len(store.messages)}",
            icon=":material/info:",
            help="What reading the files said, one row per message with the files it comes from.",
        )
    ui.show_read_errors(sidebar)
    if store is not None:
        apply_baseline_choice(store)
        _ask_for_the_baseline()
    if st.session_state.get("files_open"):
        draw_window(store)
    if store is not None:
        sidebar.toggle(
            "Anonymous exports",
            value=True,
            key="anon_exports",
            help="Downloads (CSV, Power BI, Debug) carry the new Task IDs and names of the anonymized XER extract. "
            "They keep xerscope's own words, P6's, dates and quantities; any other text is emptied. "
            "The pages always show the files' own data.",
        )
        sidebar.checkbox(
            "Costs",
            value=False,
            key="costs",
            help="The costs in the file come from the resource prices. On: the cost SPI is the main SPI "
            "on Earned value, as P6's Schedule Performance Index.",
        )


def sidebar_loader() -> None:
    """Read the files chosen in the window and show their lines in the sidebar."""
    sidebar = st.sidebar
    # the Files line keeps the top slot whatever the read does; its label is written once the files are read
    files_line = sidebar.container()
    reading_lines: list[DeltaGenerator] = []
    store = load_series(functools.partial(_show_reading, reading_lines))
    for line in reading_lines:
        line.empty()
    if st.session_state.get("_load_job") is not None:
        with sidebar:
            _poll_load()
    draw_sidebar(store, files_line)
    # auto: beside the page on a desktop, behind its button on a phone, unless there is something to say there
    is_settled = store is not None and not st.session_state.get("errors") and not st.session_state.get("pick_error")
    st.set_page_config(initial_sidebar_state="auto" if is_settled else "expanded")


def _ask_for_the_baseline() -> None:
    """Open the Baseline window once per choice of files, until Done sets the baseline."""
    if not st.session_state.get(BASELINE_SET) and not st.session_state.get(BASELINE_ASKED):
        st.session_state[BASELINE_ASKED] = True
        open_window(WINDOW_BASELINE)


def files_and_projects_label(store: SnapshotStore) -> str:
    """Return ``N files · K projects``: K is the projects read, in the alert colour when the series mixes several."""
    count = len({snapshot.project_code for snapshot in store})
    projects = counted(count, "project")
    if count > 1:
        projects = f":orange[{projects}]"
    return f"{counted(len(store), 'file')} · {projects}"
