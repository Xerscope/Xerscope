"""The P6 XML export of baselines in use: its index, what the resolution reads of it, the baselines read from it."""

from __future__ import annotations

import functools

import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.schedule.baseline import DEFAULT_EV_BASIS
from xerscope.analysis.schedule.baseline_resolution import (
    UNDECIDED,
    Export,
    Resolution,
    resolutions,
    suggested_candidate,
    undecided_candidates,
)
from xerscope.app.base.session import cached_pmxml_index, content_sha256, parsed_snapshot
from xerscope.app.baseline.baseline_file import separate_items
from xerscope.app.baseline.xml_baselines import export_of, same_date_versions
from xerscope.xer import Snapshot, XerError, is_pmxml
from xerscope.xer.pmxml import DiskFile, PmxmlIndex


def held_baseline_id(source: tuple[str, bytes | DiskFile], pointer: str | None) -> str | None:
    """Return ``pointer`` (an update's sum_base_proj_id) when the P6 XML baseline file holds that baseline, else None.

    The file's Project Baseline is read. None for an XER file.
    """
    name, data = source
    if not pointer or not is_pmxml(data):
        return None
    return pointer if pointer in cached_pmxml_index(name, data).baseline_spans else None


def is_undecided(snapshot: Snapshot) -> bool:
    """Tell whether the resolution left ``snapshot`` undecided: the versions around it hold different baselines."""
    found = resolution_of(snapshot)
    return found is not None and found.found_by == UNDECIDED


def undecided_updates_alike(snapshot: Snapshot) -> list[Snapshot]:
    """Return the undecided updates of the series that name the same Project Baseline as ``snapshot``, itself included.

    An id names one baseline of the P6 database: these updates have the same one, so one choice serves them all.
    """
    pointer = snapshot.file_baseline.proj_id
    return [
        update
        for update in st.session_state.get("store") or ()
        if update.file_baseline.proj_id == pointer and is_undecided(update)
    ]


def candidates(snapshot: Snapshot) -> dict[str, str]:
    """Return the baselines an undecided update can be measured against: baseline id -> the version holding it.

    Those of every update naming the same baseline (``undecided_updates_alike``).
    """
    export, in_use = export_contents(), baseline_export()
    if export is None or in_use is None:
        return {}
    held_by: dict[str, str] = {}
    for update in undecided_updates_alike(snapshot):
        found = resolution_of(update)
        if found is not None:
            held_by = {**undecided_candidates(found, export, same_date_versions(update, in_use[2])), **held_by}
    return held_by


def suggestion(snapshot: Snapshot) -> str:
    """Return the candidate the copies made at the status dates of these updates point to, blank for none.

    ``baseline_resolution.suggested_candidate``, over every update naming the same baseline.
    """
    export, in_use = export_contents(), baseline_export()
    if export is None or in_use is None:
        return ""
    copies = [
        version for update in undecided_updates_alike(snapshot) for version in same_date_versions(update, in_use[2])
    ]
    return suggested_candidate(candidates(snapshot), export, copies)


def is_named_in_export(source: tuple[str, bytes | DiskFile] | None, pointer: str) -> bool:
    """Return whether the separate baseline file is a P6 XML export that holds the baseline ``pointer`` names.

    An export that cannot be read holds none (the sidebar says so where it is used).
    """
    try:
        return source is not None and held_baseline_id(source, pointer) is not None
    except XerError:
        return False


def resolution_of(snapshot: Snapshot) -> Resolution | None:
    """Return what ``analysis.schedule.baseline_resolution`` finds for an update of the series read; None outside it.

    Found once for the series, its projects and the export in use.
    """
    store = st.session_state.get("store")
    if store is None:
        return None
    export = baseline_export()
    projects = tuple((update.source, update.project_id, update.file_baseline.proj_id) for update in store)
    key = (st.session_state.get("signature"), projects, None if export is None else content_sha256(export[1]))
    kept = st.session_state.get("_resolutions")
    if kept is None or kept[0] != key:
        found = resolutions(store, export_contents())
        kept = (key, {update.source: one for update, one in zip(store, found, strict=True)})
        st.session_state["_resolutions"] = kept
        st.session_state["_export_read_errors"] = {}  # the baselines of another export, or another series
    return kept[1].get(snapshot.source)


def _export_baseline(export: tuple[str, bytes | DiskFile, PmxmlIndex], object_id: str) -> Baseline:
    """Return one baseline of the export in use, by ObjectId, on the EV basis of the window.

    Built once per file content, baseline and basis (``baseline_for`` asks for it on every page and
    rerun).
    """
    name, data, _ = export
    basis = st.session_state.get("ev_basis", DEFAULT_EV_BASIS)
    cache = st.session_state.setdefault("_xml_baselines", {})
    key = (name, content_sha256(data), object_id, basis)
    if key not in cache:
        if len(cache) > 64:
            cache.clear()
        cache[key] = Baseline.from_snapshot(parsed_snapshot(name, data, project_id=object_id), basis)
    return cache[key]


def export_baseline_or_none(export: tuple[str, bytes | DiskFile, PmxmlIndex], baseline_id: str) -> Baseline | None:
    """Return one baseline of the export (``_export_baseline``); None, recorded for the sidebar, if unreadable."""
    try:
        return _export_baseline(export, baseline_id)
    except XerError as exc:  # this update has none, the sidebar says why
        st.session_state.setdefault("_export_read_errors", {})[baseline_id] = str(exc)
        return None


def baseline_export() -> tuple[str, bytes | DiskFile, PmxmlIndex] | None:
    """Return the separate baseline file in use when it is a P6 XML export that can be read.

    Its name, its contents and the session's index of it. None for an XER, for no file, and for an export
    that cannot be read (the sidebar says so).
    """
    return baseline_export_or_error()[0]


def export_contents() -> Export | None:
    """Return what the resolution reads of the export in use (``xml_baselines.export_of``); None without one.

    Kept for the session with the content digests found so far, and read through the session's own reader:
    the pages and the Debug page compare and apply the baselines of the export from one read of each.
    """
    export = baseline_export()
    if export is None:
        return None
    name, data, index = export
    key = (name, content_sha256(data))
    kept = st.session_state.get("_export_contents")
    if kept is None or kept[0] != key:
        kept = (key, export_of(name, data, index, functools.partial(parsed_snapshot, name, data)))
        st.session_state["_export_contents"] = kept
    return kept[1]


def baseline_export_or_error() -> tuple[tuple[str, bytes | DiskFile, PmxmlIndex] | None, str]:
    """Return ``baseline_export`` and, when the export in use cannot be read, why (blank otherwise)."""
    for name, data in separate_items(st.session_state):
        if is_pmxml(data):
            try:
                return (name, data, cached_pmxml_index(name, data)), ""
            except XerError as exc:
                return None, str(exc)
    return None, ""
