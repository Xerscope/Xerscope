"""Baseline resolution, the parse and result memos, and the exports built from them."""

from __future__ import annotations

import os
from dataclasses import replace

import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.schedule.baseline import (
    DEFAULT_EV_BASIS,
    EV_BASES,
    KIND_CHOSEN,
    KIND_EXACT,
    KIND_FALLBACK,
    KIND_IN_FILE,
    KIND_NONE,
    KIND_PICKED,
    KIND_PLANNED,
    KIND_PROBABLE,
    baseline_in_file,
    named_with_id,
    relinked,
)
from xerscope.analysis.schedule.baseline_resolution import (
    IN_EXPORT,
    IN_FILE,
    LOADED_UPDATE,
    SAME_GENERATION,
    UNDECIDED,
)
from xerscope.app.base import ui
from xerscope.app.base.session import (
    BL_EACH,
    BL_FILE,
    BL_NONE,
    BL_PLANNED,
    content_sha256,
    data_locked,
    parsed_snapshot,
    session_cache,
)
from xerscope.app.baseline.baseline_export import (
    baseline_export,
    candidates,
    export_baseline_or_none,
    held_baseline_id,
    is_undecided,
    resolution_of,
)
from xerscope.app.baseline.baseline_file import BASELINE_FILES, separate_baseline_file
from xerscope.app.baseline.kept_baselines import kept_baseline, kept_in_use
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot, XerError, is_pmxml
from xerscope.xer.pmxml import DiskFile


def baseline_from_choice(sidebar, store: SnapshotStore, choice: str, basis: str, env_path: str, exports: list[str]):
    """Return the Baseline (or marker) the window's choice stands for; None when nothing usable.

    ``exports``: the names of the folder's P6 XML exports (``folder_baseline_names``), listed once per run.
    """
    if choice in (BL_PLANNED, BL_EACH):
        return choice  # resolved per snapshot
    if choice == BL_NONE:
        return None
    if choice != BL_FILE:
        return _picked(_update_baseline(store, choice, basis), choice)
    source = separate_baseline_file(env_path, exports)
    if source is not None:
        st.session_state["baseline_digest"] = content_sha256(source[1])
    if source is None:
        how = "Pick a P6 XML file of the folder" if data_locked() else "Upload the baseline XER (or P6 XML)"
        sidebar.caption(f"{how}, or pick one of the loaded snapshots.")
        return None
    try:
        # what the window picked in the file; else, in a P6 XML export, the baseline the latest update names
        pointer = file_project(source) or held_baseline_id(source, store.latest.file_baseline.proj_id)
        snapshot = parsed_snapshot(*source, project_id=pointer)
    except XerError as exc:
        ui.notices(
            [ui.Notice("The baseline file cannot be read: no figure against it.", ui.md_text(exc), "error")], sidebar
        )
        return None
    if is_pmxml(source[1]):
        sidebar.caption(f"P6 XML baseline {ui.md_text(snapshot.project_code)}")
    return _picked(Baseline.from_snapshot(snapshot, basis), choice)


def file_project(source: tuple[str, bytes | DiskFile]) -> str | None:
    """Return what the window picked in a separate baseline file, None for its default.

    A project of an XER, a baseline of a P6 XML export; one the file does not hold is not taken.
    """
    chosen = st.session_state.get("bl_file_project")
    if not chosen or is_pmxml(source[1]):
        return held_baseline_id(source, chosen)
    return chosen if chosen in set(parsed_snapshot(*source).file_projects["proj_id"]) else None


def _picked(baseline: Baseline, choice: str) -> Baseline:
    """Return ``baseline`` as picked for the latest update: ``choice`` is BL_FILE or an update's label."""
    return replace(baseline, kind=KIND_PICKED, found_by=choice, source=baseline.label)


def _update_baseline(store: SnapshotStore, choice: str, basis: str) -> Baseline:
    """Return the loaded update ``choice`` as a Baseline on ``basis``, built once per series.

    The sidebar asks for it on every run, whichever page is open.
    """
    cache = session_cache("_update_baselines", (*data_identity(baseline=False), basis))
    if choice not in cache:
        cache[choice] = Baseline.from_snapshot(store.by_label(choice), basis)
    return cache[choice]


def apply_fallback_choice(sidebar, store: SnapshotStore, basis: str, exports: list[str]) -> None:
    """Show what an update whose file has no usable baseline is measured against: chosen, never imposed."""
    choice = st.session_state["bl_fallback"]
    # the separate file: uploaded, else named by XERSCOPE_BASELINE (a locked server has only that one)
    env_path = os.environ.get("XERSCOPE_BASELINE", "")
    st.session_state["fallback"] = baseline_from_choice(sidebar, store, choice, basis, env_path, exports)


PROBABLE = (
    "probable: "  # opens the ``source`` of a baseline that is not the one the update names (``_resolved_baseline``)
)


UNDECIDED_NONE = "none"  # the window's choice for an undecided update: not measured (the default)
UNDECIDED_FALLBACK = "fallback"  # the window's choice for an undecided update: the fallback
CHOSEN_IN_THE_WINDOW = "chosen in the window"


def kind_of(baseline: Baseline | None) -> str:
    """Return how ``baseline`` relates to its update (``analysis.schedule.baseline.KIND_*``), "none" without one."""
    return KIND_NONE if baseline is None else baseline.kind


def baseline_note(baseline: Baseline) -> str:
    """Return the ``note`` column of a downloaded file: the baseline it was read on and the earned value basis."""
    return f"{baseline.source} · EV basis: {EV_BASES[baseline.ev_basis]}"


def _is_latest_update(snapshot: Snapshot) -> bool:
    """Tell whether ``snapshot`` is the latest update of the series, the one a picked baseline applies to."""
    store = st.session_state.get("store")
    return store is None or snapshot.source == store.latest.source


def _fallback_baseline(snapshot: Snapshot) -> Baseline | None:
    """Return the fallback chosen in the window, as it applies to ``snapshot`` (a file with no usable baseline).

    Planned dates are each update's own; a separate file or a loaded update serves the latest update alone,
    and an undecided one it was chosen for by name.
    """
    fallback, choice = st.session_state.get("fallback"), st.session_state.get("bl_fallback", BL_NONE)
    if fallback == BL_PLANNED:
        built = _planned(snapshot)
        return replace(built, kind=KIND_FALLBACK, found_by=choice, source=f"fallback ({BL_PLANNED})")
    is_asked_for = st.session_state.get("bl_undecided", {}).get(snapshot.source) == UNDECIDED_FALLBACK
    if isinstance(fallback, Baseline) and (is_asked_for or _is_latest_update(snapshot)):
        what = "separate baseline file" if choice == BL_FILE else "loaded update"
        return replace(fallback, kind=KIND_FALLBACK, found_by=choice, source=f"fallback ({what}): {fallback.label}")
    return None


def _planned(snapshot: Snapshot) -> Baseline:
    """Return the planned dates (target_*) of ``snapshot`` as its baseline, on the EV basis of the window."""
    built = Baseline.planned(snapshot, st.session_state.get("ev_basis", DEFAULT_EV_BASIS))
    return replace(built, kind=KIND_PLANNED, found_by=BL_PLANNED, source=built.label)


def _loaded_update_baseline(snapshot: Snapshot, project_id: str) -> Baseline:
    """Return the last update read from ``project_id``, the project ``snapshot`` names as its baseline.

    As a probable baseline: the same P6 object, in the state it was exported in, not the one it was made a
    baseline in.
    """
    update = [other for other in st.session_state["store"] if other.project_id == project_id][-1]
    built = Baseline.from_snapshot(update, st.session_state.get("ev_basis", DEFAULT_EV_BASIS))
    source = (
        f"{PROBABLE}the project of {update.source}, as exported on {ui.stamp(update.data_date)}, "
        f"which the update names as its baseline ({snapshot.file_baseline.proj_id})"
    )
    return replace(built, kind=KIND_PROBABLE, found_by=LOADED_UPDATE, source=source)


def _resolved_baseline(snapshot: Snapshot) -> Baseline | None:
    """Return the baseline found for an update whose file holds none (``analysis.schedule.baseline_resolution``).

    The one the export holds under the id the update names is what P6 measured against. The two others
    are not, and their ``source`` opens with ``PROBABLE`` so that every page, warning and download says
    it: the loaded update whose project the update names as its baseline, and the baseline the versions
    of the export hold before and after the update's project.
    """
    found = resolution_of(snapshot)
    if found is None:
        return None
    if found.found_by == LOADED_UPDATE:
        return _loaded_update_baseline(snapshot, found.baseline_id)
    if found.found_by == UNDECIDED:
        return _chosen_baseline(snapshot)
    export = baseline_export()
    if export is None or found.found_by not in (IN_EXPORT, SAME_GENERATION):
        return None
    built = export_baseline_or_none(export, found.baseline_id)
    if built is None:
        return None
    code = named_with_id(built.snapshot)
    if found.found_by == IN_EXPORT:
        source = f"P6 Project Baseline {code} from {export[0]}"
        return replace(built, kind=KIND_EXACT, found_by=IN_EXPORT, source=source)
    source = (
        f"{PROBABLE}baseline {code} of {export[0]}, held by the versions created before and after the "
        f"update's project ({found.version_before} and {found.version_after}); the one its file names "
        f"({snapshot.file_baseline.proj_id}) is not in the export"
    )
    return replace(built, kind=KIND_PROBABLE, found_by=SAME_GENERATION, source=source)


def _chosen_baseline(snapshot: Snapshot) -> Baseline | None:
    """Return the baseline the window chose for an undecided update: a candidate, the fallback, or None (the default).

    The versions created around the update's project hold different baselines, so nothing is applied
    until the user picks one of them, or the fallback, in the window's Baseline section.
    """
    choice = st.session_state.get("bl_undecided", {}).get(snapshot.source, UNDECIDED_NONE)
    if choice == UNDECIDED_FALLBACK:
        return _fallback_baseline(snapshot)
    held_by, export = candidates(snapshot), baseline_export()
    if choice not in held_by or export is None:
        return None
    built = export_baseline_or_none(export, choice)
    if built is None:
        return None
    source = (
        f"{CHOSEN_IN_THE_WINDOW}: baseline {named_with_id(built.snapshot)} of {export[0]}, held by version "
        f"{held_by[choice]}; the versions around the update's project hold different baselines and the one "
        f"its file names ({snapshot.file_baseline.proj_id}) is not in the export"
    )
    return replace(built, kind=KIND_CHOSEN, found_by=CHOSEN_IN_THE_WINDOW, source=source)


def baseline_held_by_file(snapshot: Snapshot) -> Baseline | None:
    """Return the Baseline built from the project ``snapshot``'s file names as its P6 Project Baseline.

    None when the file names none that can be used (``Snapshot.file_baseline``). Kept for the files and EV
    basis loaded.
    """
    pointer = snapshot.file_baseline
    data = dict(st.session_state.get("items") or []).get(snapshot.source)
    if not pointer.usable or data is None:
        return None
    basis = st.session_state.get("ev_basis", DEFAULT_EV_BASIS)
    signature = st.session_state.get("signature")
    held_for, cache = st.session_state.get("_file_baselines", (None, {}))
    if held_for != signature:
        cache = {}
    key = (snapshot.source, snapshot.project_id, pointer.proj_id, basis)
    if key not in cache:
        built = baseline_in_file(
            snapshot, data, basis, lambda data, name, project_id: parsed_snapshot(name, data, project_id)
        )
        if built is None:
            return None
        cache[key] = replace(built, kind=KIND_IN_FILE, found_by=IN_FILE)
    st.session_state["_file_baselines"] = (signature, cache)
    return cache[key]


def baseline_for(snapshot: Snapshot, link: bool | None = None) -> Baseline | None:
    """Return the baseline ``snapshot`` is measured against, its own.

    An update is true at its status date, and a baseline is made again in the life of a project: the one
    picked in the window (a separate file, a loaded update, none) applies to the latest update alone. The
    earlier ones keep the one picked when they were the latest (``kept_baselines``), else the baseline their file
    names, when it is held, and have none otherwise.

    ``link`` (default: the window's option "Link renumbered tasks by GUID"): with the tasks ``snapshot``
    renumbered under their new IDs. Built once per data set: the banner, the page and each check ask
    for it on every run.
    """
    link = st.session_state.get("guid_link", False) if link is None else link
    cache = session_cache("_baselines_for", data_identity())
    key = (snapshot.source, link)
    if key not in cache:
        cache[key] = _built_baseline(snapshot, link)
    return cache[key]


def what_gives_a_baseline(snapshot: Snapshot, store: SnapshotStore) -> str:
    """Return what gives the update shown a baseline: the choice of the window serves the latest one alone."""
    if snapshot.source == store.latest.source:
        return "Choose a baseline from the sidebar's Baseline line"
    return "An update before the latest is read on the one its file names: put the P6 XML export next to the files"


def _built_baseline(snapshot: Snapshot, link: bool) -> Baseline | None:
    """Return the baseline of ``snapshot`` (``baseline_for``), with its renumbered tasks relinked when ``link``."""
    choice = st.session_state.get("baseline")
    if choice == BL_EACH:
        baseline = _per_file_baseline(snapshot)
    elif choice == BL_PLANNED:
        baseline = _planned(snapshot)
    elif _is_latest_update(snapshot):
        baseline = choice  # the one picked, or None
    else:
        picked = _kept_baseline(snapshot, is_picked=True)
        baseline = picked if picked is not None else _named_baseline(snapshot)
    return relinked(baseline, snapshot) if link and baseline is not None else baseline


def _kept_baseline(snapshot: Snapshot, is_picked: bool) -> Baseline | None:
    """Return the baseline kept for ``snapshot``, picked or found (``kept_baselines``), on the EV basis in force."""
    return kept_baseline(snapshot, st.session_state.get("ev_basis", DEFAULT_EV_BASIS), is_picked)


def has_picked_baseline(snapshot: Snapshot) -> bool:
    """Tell whether ``snapshot`` keeps a baseline picked when it was the latest.

    Outside the per-file mode an earlier update is read on it, before any candidate chosen for it (``baseline_for``).
    """
    return _kept_baseline(snapshot, is_picked=True) is not None


def baseline_for_checks(snapshot: Snapshot, link: bool | None = None) -> Baseline | None:
    """Return the baseline the schedule checks read for ``snapshot``.

    Its file's own P6 Project Baseline when the file holds one, else the sidebar's (``baseline_for``):
    P6 Check Schedule and the DCMA 14-Point Assessment define their items on the baseline assigned in
    the update, whatever the window picked. ``link``: as ``baseline_for``.
    """
    in_file = baseline_held_by_file(snapshot)
    if in_file is None:
        return baseline_for(snapshot, link)
    return _linked_file_baseline(in_file, snapshot, link)


def _linked_file_baseline(baseline: Baseline, snapshot: Snapshot, link: bool | None) -> Baseline:
    """Return ``baseline``, the one the file of ``snapshot`` holds, relinked once per data set.

    With the tasks ``snapshot`` renumbered under their new IDs when ``link`` (None: the window's option
    "Link renumbered tasks by GUID"); ``baseline`` itself otherwise.
    """
    if link is None:
        link = st.session_state.get("guid_link", False)
    if not link:
        return baseline
    cache = session_cache("_linked_baselines", data_identity())
    linked = cache.get(snapshot.source)
    if linked is None:
        linked = relinked(baseline, snapshot)
        cache[snapshot.source] = linked
    return linked


def _named_baseline(snapshot: Snapshot) -> Baseline | None:
    """Return the baseline the file of ``snapshot`` names: held by the file, else found in the export.

    For an earlier update, the one found when it was chosen comes before the one the export holds now, which may
    have been exported again since; a probable one gives way to the exact one an export brings later.
    """
    in_file = baseline_held_by_file(snapshot)
    if in_file is not None:
        return in_file
    kept = None if _is_latest_update(snapshot) else _kept_baseline(snapshot, is_picked=False)
    if kept is None:
        return _resolved_baseline(snapshot)
    if kept.kind != KIND_PROBABLE:
        return kept
    found = _resolved_baseline(snapshot)
    return found if found is not None and found.kind == KIND_EXACT else kept


def _per_file_baseline(snapshot: Snapshot) -> Baseline | None:
    """Return the baseline of ``snapshot`` in the per-file mode: its file's, the one found, the one kept, the fallback.

    An undecided update takes no fallback: it is measured once its baseline is chosen in the window. The one kept is
    an earlier update's, picked when it was the latest.
    """
    baseline = _named_baseline(snapshot)
    if baseline is None and not _is_latest_update(snapshot):
        baseline = _kept_baseline(snapshot, is_picked=True)
    if baseline is not None or is_undecided(snapshot):
        return baseline
    return _fallback_baseline(snapshot)


def _baseline_identity() -> tuple:
    """Return what the baselines of the updates depend on.

    The choice; the EV basis with the GUID link option (always: ``baseline_for`` relinks the baseline whatever
    the analysis reads); the separate file's bytes and the project read from it. Then what gives the updates
    their own, whatever is picked for the latest: the project each file names, the fallback, the choice of the
    undecided ones, the export they are looked for in and the baselines kept for them. Planned dates need none of these.
    """
    baseline = st.session_state.get("baseline")
    project = st.session_state.get("bl_file_project")
    basis = (st.session_state.get("ev_basis"), st.session_state.get("guid_link", False))
    if baseline == BL_PLANNED:
        return baseline, basis
    picked = baseline.label if isinstance(baseline, Baseline) else baseline
    separate_file = (st.session_state.get("baseline_digest"), project)
    pointers = tuple(
        (snapshot.source, snapshot.file_baseline.proj_id, snapshot.file_baseline.usable)
        for snapshot in st.session_state.get("store") or ()
    )
    fallback = st.session_state.get("bl_fallback")
    undecided = tuple(sorted(st.session_state.get("bl_undecided", {}).items()))
    export = st.session_state.get(BASELINE_FILES, ())
    kept = tuple(held.tag() for held in kept_in_use(st.session_state))
    return picked, basis, pointers, separate_file, fallback, undecided, export, kept


def data_identity(baseline: bool = True) -> tuple:
    """Return what a result computed now was computed from.

    The files (``signature``: names and content digests), the project read from each and, unless
    ``baseline`` is False, the baseline in use with the EV basis. The
    memo's key and the tag of a built download start with it.
    """
    # the project pickers re-read the same files for another project: same signature, other data
    store = st.session_state.get("store")
    projects = tuple((snapshot.source, snapshot.project_id) for snapshot in store) if store is not None else ()
    identity = _baseline_identity() if baseline else ()
    return st.session_state.get("signature"), projects, identity


def snapshot_identity(snapshot: Snapshot) -> tuple[str, str]:
    """Return the file and the data date that tell one update from another.

    As the memo keys and the tags of built downloads hold them.
    """
    return snapshot.source, str(snapshot.data_date)
