"""The baselines a P6 XML baseline file holds, as the Debug page lists them.

They are held against the baseline each update names (PROJECT.sum_base_proj_id is the ObjectId of a
BaselineProject of the export), and the baseline each update would be measured against is looked for
among them (``analysis.schedule.baseline_resolution``).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable

import pandas as pd

from xerscope.analysis.schedule.baseline import KIND_NONE, Baseline, content_digest, last_updated, named_with_id
from xerscope.analysis.schedule.baseline_resolution import (
    IN_EXPORT,
    IN_FILE,
    LOADED_UPDATE,
    NOT_FOUND,
    SAME_GENERATION,
    UNDECIDED,
    Export,
    Resolution,
    Version,
    resolutions,
    versions_of_the_same_date,
)
from xerscope.app.base import ui
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot, load_snapshot
from xerscope.xer.model import FileBaseline
from xerscope.xer.parser import XerError
from xerscope.xer.pmxml import DiskFile, PmxmlIndex, XmlBaseline


def xml_baselines_table(index: PmxmlIndex, named_baseline_ids: Iterable[str]) -> pd.DataFrame:
    """Return one row per baseline of the file, in the order of the file.

    Under the names of ``XmlBaseline``: its ObjectId, code, name and data date, the project it was
    taken from and its activities. ``project_baseline``: that project names it as its Project
    Baseline. ``updates_naming_it`` counts it in ``named_baseline_ids``, the sum_base_proj_id of
    each update of the series (0: a baseline no update names).
    """
    named = list(named_baseline_ids)
    project_baselines = {project.current_baseline_id for project in index.projects}
    table = pd.DataFrame(index.baselines, columns=[field.name for field in dataclasses.fields(XmlBaseline)])
    return table.assign(
        project_baseline=[object_id in project_baselines for object_id in table["object_id"]],
        updates_naming_it=[named.count(object_id) for object_id in table["object_id"]],
    )


PROJECT_COLUMNS = [
    "object_id", "data_date", "date_added", "current_baseline_id", "baseline_in_export", "updates_from_it",
    "updates_same_status_date",
]  # fmt: skip


def xml_projects_table(index: PmxmlIndex, updates: Iterable[Snapshot]) -> pd.DataFrame:
    """Return the projects of a P6 XML baseline file, in the order of the file, held against the updates.

    ``object_id``: the id an XER exported from that project carries (PROJECT.proj_id). ``data_date`` and
    ``date_added``: its status date and the date it was added to the database. ``current_baseline_id``: the
    Project Baseline it names; ``baseline_in_export``: the file holds that baseline. ``updates_from_it``
    counts the updates read from that project; ``updates_same_status_date`` those whose status date falls
    on the same day, whatever project they were read from.
    """
    updates = list(updates)
    status_days = [ui.stamp(update.data_date) for update in updates if update.data_date is not None]
    project_ids = [update.project_id for update in updates]
    rows = [
        {
            "object_id": project.object_id,
            "data_date": project.data_date,
            "date_added": project.date_added,
            "current_baseline_id": project.current_baseline_id,
            "baseline_in_export": project.current_baseline_id in index.baseline_spans,
            "updates_from_it": project_ids.count(project.object_id),
            "updates_same_status_date": status_days.count(project.data_date[:10]) if project.data_date else 0,
        }
        for project in index.projects
    ]
    return pd.DataFrame(rows, columns=PROJECT_COLUMNS)


class BaselineContents:
    """Whether two baselines of an export are copies of one baseline, each digested once at most.

    Two baselines listed with different status dates or counts of activities are not copies: the
    index says so and neither is read. Otherwise each is read and their ``content_digest`` compared.
    """

    def __init__(self, index: PmxmlIndex, read: Callable[[str], Snapshot]) -> None:
        """Keep what the index lists of each baseline and how one is read, by ObjectId; nothing is read yet."""
        self.read = read
        self.listed = {baseline.object_id: (baseline.data_date, baseline.activities) for baseline in index.baselines}
        self.digests: dict[str, str] = {}

    def digest(self, object_id: str) -> str:
        """Return the content digest of one baseline, reading it the first time."""
        if object_id not in self.digests:
            self.digests[object_id] = content_digest(self.read(object_id))
        return self.digests[object_id]

    def same(self, one: str, other: str) -> bool:
        """Tell whether two baselines have the same content; one that cannot be read proves no copy."""
        if self.listed[one] != self.listed[other]:
            return False
        try:
            return self.digest(one) == self.digest(other)
        except XerError:
            return False


def export_of(
    name: str, data: bytes | DiskFile, index: PmxmlIndex, read: Callable[[str], Snapshot] | None = None
) -> Export:
    """Return what the resolution reads of an export.

    Its baselines and, for each project that names one of them as its Project Baseline, that baseline.
    ``read``: how the caller reads one baseline, by ObjectId, when it keeps what it reads: a baseline
    compared here and measured against afterwards is then read once. Read from ``data`` otherwise.
    """
    project_baselines = {
        project.object_id: project.current_baseline_id
        for project in index.projects
        if project.current_baseline_id in index.baseline_spans
    }
    contents = BaselineContents(
        index, read or (lambda object_id: load_snapshot(data, name=name, project_id=object_id, pmxml_index=index))
    )
    return Export(frozenset(index.baseline_spans), project_baselines, contents.same)


CANDIDATE_COLUMNS = ["baseline", "baseline_date", "tasks", "version", "evidence"]


def _evidence(object_id: str, suggested: str, baseline_day: str, update: Snapshot) -> str:
    """Return what speaks for or against one candidate of an undecided update, blank for nothing."""
    remarks = []
    if object_id == suggested:
        remarks.append("suggested: held by a likely copy of the project, of this status date")
    if baseline_day and update.data_date is not None and baseline_day > ui.stamp(update.data_date):
        remarks.append("its status date is after the update's")
    return "; ".join(remarks)


def candidates_table(update: Snapshot, held_by: dict[str, str], suggested: str, index: PmxmlIndex) -> pd.DataFrame:
    """Return one row per baseline an undecided update may have, from the index: none is read.

    Its id, status date and number of tasks, the version of the export holding it, and the ``evidence``.
    """
    listed = {baseline.object_id: baseline for baseline in index.baselines}
    rows = [
        {
            "baseline": object_id,
            "baseline_date": listed[object_id].data_date[:10],
            "tasks": listed[object_id].activities,
            "version": version,
            "evidence": _evidence(object_id, suggested, listed[object_id].data_date[:10], update),
        }
        for object_id, version in held_by.items()
    ]
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)


RESOLUTION_COLUMNS = [
    "file", "data_date", "proj_id", "sum_base_proj_id", "found_by", "baseline", "version_before", "version_after",
    "note", "version_same_date", "its_baseline", "listed_as_applied",
]  # fmt: skip


def _date_added(update: Snapshot) -> str:
    """Return the date the project of an update was added to the database (PROJECT.add_date), blank when unknown."""
    added = update.file_projects.set_index("proj_id").loc[update.project_id]["add_date"]
    return added if isinstance(added, str) else ""


def same_date_versions(update: Snapshot, index: PmxmlIndex) -> list[Version]:
    """Return the versions of the export that can be copies of ``update``'s project made at its status date."""
    if update.data_date is None:
        return []
    versions = [
        Version(
            project.object_id,
            project.data_date,
            project.date_added,
            project.current_baseline_id if project.current_baseline_id in index.baseline_spans else "",
        )
        for project in index.projects
    ]
    return versions_of_the_same_date(f"{update.data_date:%Y-%m-%d %H:%M}", _date_added(update), versions)


def _listing_applied(store: SnapshotStore, found: Resolution, listings: dict) -> tuple[str, int] | None:
    """Return the status day and the number of activities of the baseline found for an update.

    None when none is applied, or when it is the baseline of the update's own file.
    """
    if found.found_by in (IN_EXPORT, SAME_GENERATION):
        return listings[found.baseline_id]
    if found.found_by == LOADED_UPDATE:
        baseline = [update for update in store if update.project_id == found.baseline_id][-1]
        if baseline.data_date is not None:
            return ui.stamp(baseline.data_date), len(baseline.activities)
    return None


def _same_date_columns(store: SnapshotStore, update: Snapshot, found: Resolution, index: PmxmlIndex | None) -> dict:
    """Return what the export holds of an update's own status date (``versions_of_the_same_date``).

    The versions, the baseline each names, and whether those baselines are listed as the one applied
    (status day and number of activities; nothing is read to tell).
    """
    if index is None or update.data_date is None:
        return {"version_same_date": "", "its_baseline": "", "listed_as_applied": ""}
    kept = same_date_versions(update, index)
    listings = {baseline.object_id: (baseline.data_date[:10], baseline.activities) for baseline in index.baselines}
    applied = _listing_applied(store, found, listings)
    listed_as_applied = ""
    if kept and applied is not None:
        listed_as_applied = "yes" if all(listings[version.baseline_id] == applied for version in kept) else "no"
    return {
        "version_same_date": ", ".join(version.object_id for version in kept),
        "its_baseline": ", ".join(version.baseline_id for version in kept),
        "listed_as_applied": listed_as_applied,
    }


def resolution_table(store: SnapshotStore, export: Export | None, index: PmxmlIndex | None = None) -> pd.DataFrame:
    """Return one row per update, by status date: the baseline it would be measured against.

    ``found_by``: what finds it (``analysis.schedule.baseline_resolution``). ``baseline``: its id in the file
    or in the export, or the project of a loaded update. ``version_before`` / ``version_after``: the
    projects of the export created around the update's, when they were looked at. With the ``index``
    of the export, the versions of the update's own status date (``_same_date_columns``).
    """
    rows = [
        {
            "file": update.source,
            "data_date": update.data_date,
            "proj_id": update.project_id,
            "sum_base_proj_id": update.file_baseline.proj_id,
            "found_by": found.found_by,
            "baseline": found.baseline_id,
            "version_before": found.version_before,
            "version_after": found.version_after,
            "note": found.note,
            **_same_date_columns(store, update, found, index),
        }
        for update, found in zip(store, resolutions(store, export), strict=True)
    ]
    return pd.DataFrame(rows, columns=RESOLUTION_COLUMNS)


BASELINE_PER_FILE_COLUMNS = ["file", "data_date", "names", "measured_against", "found_by"]
THE_FALLBACK = "the fallback"


def _baseline_row(
    snapshot: Snapshot, found: Resolution | None, fallback_label: str, unreadable: frozenset, chosen: str = ""
) -> dict:
    """Return one row of ``baseline_per_file``: what the update names and what it is measured against.

    ``chosen``: for an undecided update, the baseline id or the fallback picked in the window, blank for none.
    """
    pointer = snapshot.file_baseline
    names = f"{pointer.code} ({pointer.proj_id})" if pointer.code else pointer.proj_id
    against, found_by = _measured_against(pointer, found, fallback_label, unreadable, chosen)
    return {
        "file": snapshot.source,
        "data_date": snapshot.data_date,
        "names": names,
        "measured_against": against,
        "found_by": found_by,
    }


def _measured_against(
    pointer: FileBaseline, found: Resolution | None, fallback_label: str, unreadable: frozenset, chosen: str
) -> tuple[str, str]:
    """Return what an update is measured against and what found it, as the window's table words them."""
    if pointer.usable:
        return f"{pointer.code}, in its file", IN_FILE
    if found is None:
        return _nothing(pointer.note), NOT_FOUND
    read_id = _baseline_read(found, chosen)
    if read_id in unreadable:
        return _unreadable(found, read_id, fallback_label)
    if found.found_by in (IN_EXPORT, SAME_GENERATION, LOADED_UPDATE):
        return _found_baseline(found), found.found_by
    undecided = found.found_by == UNDECIDED
    if undecided and read_id:
        return f"chosen: baseline {read_id} of the export", "chosen in the window"
    if fallback_label and (not undecided or chosen == "fallback"):
        return f"fallback: {fallback_label}", THE_FALLBACK
    return _nothing(found.note or pointer.note), NOT_FOUND


def _unreadable(found: Resolution, baseline_id: str, fallback_label: str) -> tuple[str, str]:
    """Return what an update is measured against when the baseline ``baseline_id`` cannot be read.

    The fallback, which an undecided update whose candidate cannot be read does not take, else nothing.
    """
    if fallback_label and found.found_by != UNDECIDED:
        return f"fallback: {fallback_label}", THE_FALLBACK
    return _nothing(f"baseline {baseline_id} of the export cannot be read"), NOT_FOUND


def _baseline_read(found: Resolution, chosen: str) -> str:
    """Return the id of the baseline an update is read on.

    The candidate picked for an undecided one ("" without one), else the one found.
    """
    if found.found_by != UNDECIDED:
        return found.baseline_id
    return "" if chosen == "fallback" else chosen


def _found_baseline(found: Resolution) -> str:
    """Return the baseline the resolution found, exact from the export or probable, as the table words it."""
    where = "a loaded update" if found.found_by == LOADED_UPDATE else "the export"
    probable = "" if found.found_by == IN_EXPORT else "probable: "
    return f"{probable}baseline {found.baseline_id} of {where}"


def _nothing(why: str) -> str:
    """Return "none", with ``why`` in brackets when there is one."""
    return "none" + (f" ({why})" if why else "")


def baseline_per_file(
    store: SnapshotStore,
    found: dict[str, Resolution | None],
    fallback_label: str = "",
    unreadable: frozenset = frozenset(),
    chosen: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Return one row per update: what its file names, what it is measured against and what found it.

    By status date. ``found``: the resolution of each update by file name (``resolutions``), None for an
    update outside the series. ``fallback_label``: what applies when nothing is found, blank for none.
    ``unreadable``: the baselines of the export that could not be read; an update that names one has none.
    ``chosen``: by file name, what the window picked for an undecided update (a baseline id, or "fallback").
    """
    picked = chosen or {}
    rows = [
        _baseline_row(snapshot, found.get(snapshot.source), fallback_label, unreadable, picked.get(snapshot.source, ""))
        for snapshot in store
    ]
    return pd.DataFrame(rows, columns=BASELINE_PER_FILE_COLUMNS)


BASELINE_USED_COLUMNS = ["file", "data_date", "kind", "found_by", "baseline", "last_update", "source"]


def _baseline_named(baseline: Baseline) -> str:
    """Return the baseline as P6's Maintain Baselines names it, "name (Project ID)"; the label of planned dates."""
    if baseline.is_planned:
        return baseline.label
    return named_with_id(baseline.snapshot)


def _baseline_used(baseline: Baseline | None) -> dict:
    """Return the columns of ``baseline_used_table`` after the update's file and status date."""
    if baseline is None:
        return {"kind": KIND_NONE, "found_by": "", "baseline": "none", "last_update": None, "source": ""}
    return {
        "kind": baseline.kind,
        "found_by": baseline.found_by,
        "baseline": _baseline_named(baseline),
        "last_update": None if baseline.is_planned else last_updated(baseline),
        "source": baseline.source,
    }


def baseline_used_table(
    updates: Iterable[Snapshot], baselines: Iterable[Baseline | None], anonymous: bool = False
) -> pd.DataFrame:
    """Return one row per update: the baseline its pages are measured against, by its P6 name and Project ID.

    ``baselines``: the baseline of each update, in the same order. ``kind``: ``analysis.schedule.baseline.KIND_*``;
    ``found_by``: what found it; ``last_update``: P6's Last Update Date of the baseline project, when the
    file gives one (``last_updated``). ``anonymous``: no file name, baseline name or source.
    """
    rows = [
        {"file": update.source, "data_date": update.data_date, **_baseline_used(baseline)}
        for update, baseline in zip(updates, baselines, strict=True)
    ]
    frame = pd.DataFrame(rows, columns=BASELINE_USED_COLUMNS)
    return frame.drop(columns=["file", "baseline", "source"]) if anonymous else frame


def with_names(pointers: pd.DataFrame, store: SnapshotStore, xml_baselines: list[XmlBaseline] | None) -> pd.DataFrame:
    """Return ``diagnostic.baseline_pointers`` with the names to look for in P6, "name (Project ID)".

    ``project``: the update's own project, as P6's Projects window shows it. ``baseline_name``: the
    project its Project Baseline pointer names, when the P6 XML export or a loaded file holds it (an export's
    baseline by its name and code, a loaded update's project by its name, another project of a file by its
    code); blank when none does: only P6 then shows it (Project > Assign Baselines of the update's project).
    """
    known: dict[str, str] = {}
    for snapshot in store:
        for proj_id, code in zip(
            snapshot.file_projects["proj_id"], snapshot.file_projects["proj_short_name"], strict=True
        ):
            known.setdefault(str(proj_id), str(code))
    known |= {snapshot.project_id: named_with_id(snapshot) for snapshot in store}
    known |= {baseline.object_id: _name_and_code(baseline) for baseline in xml_baselines or ()}
    table = pointers.copy()
    table.insert(table.columns.get_loc("proj_id") + 1, "project", [named_with_id(snapshot) for snapshot in store])
    baseline_names = [known.get(str(pointer), "") for pointer in table["sum_base_proj_id"]]
    table.insert(table.columns.get_loc("sum_base_proj_id") + 1, "baseline_name", baseline_names)
    return table


def _name_and_code(baseline: XmlBaseline) -> str:
    """Return a baseline of the export as P6 shows it, "name (Project ID)"; its code alone when it has no other name."""
    if not baseline.name or baseline.name == baseline.code:
        return baseline.code
    return f"{baseline.name} ({baseline.code})"
