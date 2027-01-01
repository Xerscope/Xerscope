"""Blocks 1b, 4 and 5 of the Debug page: the file's projects and the baseline compared.

The user asks which projects the file holds, which baseline each update names, which one is in use and
whether its activities are the same ones. They get one row per PROJECT with its role, then counts: by
Activity ID, and by GUID for the activities renamed since. Two files holding A and B, B renamed C under
the same GUID: ids_in_both 1, ids_gone 1, ids_new 1, renumbered 1.

In order: the projects of one file, the baseline pointers of the series, the baseline in use, then the
match of activities (renumbered tasks, then counts).
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from xerscope.analysis.schedule.baseline import KIND_FALLBACK, RENUMBERED_COLUMNS, Baseline, renumbered_by_guid
from xerscope.xer.model import FILE_PROJECT_COLUMNS, Snapshot
from xerscope.xer.pmxml import XmlBaseline

ANALYSED, BASELINE_OF_ANALYSED = "analysed project", "baseline of the analysed project"

BASELINE_POINTER_COLUMNS = [
    "file", "data_date", "proj_id", "add_date", "sum_base_proj_id", "baseline_in_file", "baseline_in_xml_file",
    "use_project_baseline_flag",
]  # fmt: skip

GUID_MATCH_COLUMNS = [
    "against", "tasks", "tasks_against", "guids_blank", "guids_repeated", "guids_shared",
    "ids_in_both", "ids_gone", "ids_new", "renumbered", "gone_guid_in_update", "gone_guid_absent",
]  # fmt: skip


def projects_table(snapshot: Snapshot) -> pd.DataFrame:
    """Return every PROJECT row of the file: TASK rows, the baseline pointers, and the role in this analysis.

    The baseline of the analysed project is the project its ``sum_base_proj_id`` names (P6's
    "Project Baseline"); ``orig_proj_id`` ("Original Project") of a baseline copy names the project
    it was copied from.
    """
    projects = snapshot.file_projects[FILE_PROJECT_COLUMNS].copy()
    analysed = projects["proj_id"] == snapshot.project_id
    pointer = projects.loc[analysed, "sum_base_proj_id"]
    pointed = pointer.iloc[0] if len(pointer) else ""
    projects["role"] = ""
    projects.loc[(projects["proj_id"] == pointed) & (pointed != "") & ~analysed, "role"] = BASELINE_OF_ANALYSED
    projects.loc[analysed, "role"] = ANALYSED
    return projects


def baseline_pointers(snapshots: Iterable[Snapshot], xml_baselines: list[XmlBaseline] | None = None) -> pd.DataFrame:
    """Return one row per update, in the order given (a SnapshotStore: data date order).

    Each row: the analysed project's proj_id, add_date and use_project_baseline_flag as stored, the
    Project Baseline it names (sum_base_proj_id), whether the same file holds that project and whether
    the P6 XML baseline file does (``xml_baselines``, its baselines; blank without such a file).
    """
    xml_baseline_ids = None if xml_baselines is None else {baseline.object_id for baseline in xml_baselines}
    rows = []
    for snapshot in snapshots:
        projects = snapshot.file_projects.set_index("proj_id")
        project = projects.loc[snapshot.project_id]
        pointer = str(project["sum_base_proj_id"])
        rows.append(
            {
                "file": snapshot.source,
                "data_date": snapshot.data_date,
                "proj_id": snapshot.project_id,
                "add_date": project["add_date"],
                "sum_base_proj_id": pointer,
                "baseline_in_file": bool(pointer) and pointer in projects.index,
                "baseline_in_xml_file": None if xml_baseline_ids is None else pointer in xml_baseline_ids,
                "use_project_baseline_flag": project["use_project_baseline_flag"],
            }
        )
    return pd.DataFrame(rows, columns=BASELINE_POINTER_COLUMNS)


def baseline_table(
    snapshot: Snapshot,
    baseline: Baseline | None,
    anonymous: bool = False,
    updates: Iterable[str] = (),
    guid_link: bool = False,
) -> pd.DataFrame:
    """Return the baseline in use, one row.

    Label, kind, source, EV basis, GUID link option, activities of the update it covers.
    ``updates``: the files of the loaded updates (a baseline read from one is a loaded update).
    ``anonymous``: the label and source name no file (a file name carries the project code).
    """
    if baseline is None:
        return _no_baseline_table(snapshot, guid_link)
    codes = snapshot.by_code.index
    kind = _baseline_kind(snapshot, baseline, updates)
    row = {
        "baseline": kind if anonymous else baseline.label,
        "kind": kind,
        "source": "" if anonymous else baseline.source,
        "ev_basis": baseline.ev_basis,
        "guid_link": guid_link,
        "matched": len(codes) - len(baseline.unbaselined(snapshot)),
        "activities": len(codes),
    }
    return pd.DataFrame([row])


def _no_baseline_table(snapshot: Snapshot, guid_link: bool) -> pd.DataFrame:
    """Return the row of block 5 when no baseline is set."""
    row = {
        "baseline": "none",
        "kind": "",
        "source": "",
        "ev_basis": "",
        "guid_link": guid_link,
        "matched": 0,
        "activities": len(snapshot.by_code),
    }
    return pd.DataFrame([row])


def _baseline_kind(snapshot: Snapshot, baseline: Baseline, updates: Iterable[str]) -> str:
    """Return where the baseline was read from, in words that name no file."""
    kind = _origin_kind(snapshot, baseline, updates)
    return f"fallback, {kind}" if baseline.kind == KIND_FALLBACK else kind


def _origin_kind(snapshot: Snapshot, baseline: Baseline, updates: Iterable[str]) -> str:
    """Return the same, without saying whether it stands in for the baseline asked for."""
    origin = baseline.snapshot.source
    if baseline.is_planned or baseline.snapshot is snapshot:
        return "planned dates (target_*)"
    if origin == snapshot.source:
        return "project baseline in the file"
    if Path(origin).suffix.lower() == ".xml":
        return "P6 XML baseline file"
    if origin in set(updates):
        return "loaded update"
    return "separate file"


def renumbered_table(snapshot: Snapshot, baseline: Baseline | None, previous: Snapshot | None) -> pd.DataFrame:
    """Return the tasks that carry another file's GUID under a new Activity ID (``baseline.renumbered_by_guid``).

    The other file is the baseline file or the previous update. ``baseline`` as chosen, not linked.
    """
    frames = [
        renumbered_by_guid(other, snapshot).assign(against=against)
        for against, other in _files_compared(snapshot, baseline, previous)
    ]
    columns = ["against", *RENUMBERED_COLUMNS]
    return pd.concat(frames)[columns].reset_index(drop=True) if frames else pd.DataFrame(columns=columns)


def _files_compared(
    snapshot: Snapshot, baseline: Baseline | None, previous: Snapshot | None
) -> list[tuple[str, Snapshot]]:
    """Return the files ``snapshot`` is matched against, each with its name in the tables.

    The baseline file and the previous update, those that are there and are not ``snapshot`` itself.
    """
    candidates = (("baseline", baseline.snapshot if baseline else None), ("previous update", previous))
    return [(against, other) for against, other in candidates if other is not None and other is not snapshot]


def guid_match_table(snapshot: Snapshot, baseline: Baseline | None, previous: Snapshot | None) -> pd.DataFrame:
    """Return how the tasks match those of the baseline file and of the previous update.

    Counts only (no code, no GUID), by Activity ID and by GUID (TASK.guid). ``renumbered`` is what the
    option "Link renumbered tasks by GUID" links. Of the other tasks gone, ``gone_guid_absent`` counts
    those whose GUID the update does not carry at all (deleted, or a copy of the project with new GUIDs)
    and ``gone_guid_in_update`` those whose GUID it carries under an ID the option cannot take (an ID the
    other file holds too); gone tasks without a usable GUID are in neither.
    """
    rows = [
        {"against": against, **_match_counts(snapshot, other)}
        for against, other in _files_compared(snapshot, baseline, previous)
    ]
    return pd.DataFrame(rows, columns=GUID_MATCH_COLUMNS)


def _match_counts(snapshot: Snapshot, other: Snapshot) -> dict[str, int]:
    """Return the counts of ``guid_match_table`` for one of the files compared."""
    mine, theirs = _usable_guids(snapshot), _usable_guids(other)
    codes, other_codes = set(snapshot.activities["task_code"]), set(other.activities["task_code"])
    guid_texts = snapshot.activities.get("guid", pd.Series(dtype=str)).fillna("").astype(str).str.strip()
    pairs = renumbered_by_guid(other, snapshot)
    gone = other_codes - codes - set(pairs["old_code"])
    gone_guids = theirs[theirs.index.isin(gone)]
    is_in_update = gone_guids.isin(set(mine))
    return {
        "tasks": len(codes),
        "tasks_against": len(other_codes),
        "guids_blank": int((guid_texts == "").sum()),
        "guids_repeated": int(guid_texts[guid_texts != ""].duplicated(keep=False).sum()),
        "guids_shared": len(set(mine) & set(theirs)),
        "ids_in_both": len(codes & other_codes),
        "ids_gone": len(other_codes - codes),
        "ids_new": len(codes - other_codes),
        "renumbered": len(pairs),
        "gone_guid_in_update": int(is_in_update.sum()),
        "gone_guid_absent": int((~is_in_update).sum()),
    }


def _usable_guids(snapshot: Snapshot) -> pd.Series:
    """Return task_code -> GUID, blank and repeated GUIDs left out (as ``renumbered_by_guid`` reads them)."""
    tasks = snapshot.activities
    if "guid" not in tasks:
        return pd.Series(dtype=str)
    guids = pd.Series(tasks["guid"].fillna("").astype(str).str.strip().to_numpy(), index=tasks["task_code"])
    guids = guids[guids != ""]
    return guids[~guids.duplicated(keep=False)]
