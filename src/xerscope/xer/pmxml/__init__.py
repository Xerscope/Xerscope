"""Baselines from a P6 XML export (Primavera PM XML, ``APIBusinessObjects``): which ones it holds, and their tables.

P6 Professional does not export a project's baselines in XER; its XML export does ("Baselines to Export", one
tick per baseline). Each baseline is a ``BaselineProject`` element: a complete project whose
``OriginalProjectObjectId`` names the project it was taken from. The project's own
``CurrentBaselineProjectObjectId`` names its Project Baseline ("the project's baseline to use for computing
summaries", P6 EPPM Web Services reference, Project Fields) - the field the XER writes as
PROJECT.sum_base_proj_id. Object ids are the P6 database's, the same in both formats.

``read_pmxml_baseline`` turns one baseline into the XER tables ``build_snapshot`` reads (PROJECT, PROJWBS, TASK,
TASKPRED, TASKRSRC, PROJCOST, CALENDAR, RSRC), so a baseline read from XML is analysed exactly as one read from
XER. Conversions, as MPXJ's P6 XML reader makes them: durations and units in hours, percentages as fractions
(x 100), names of types and statuses spelled out ("Task Dependent"). Calendar work periods end on their last
working minute in XML ("11:59") and on the next minute in XER ("12:00").

Worked example. A baseline 101 holds one activity A1000 of type "Task Dependent", with PlannedDuration 40,
PhysicalPercentComplete 0.25 and PlannedStartDate 2026-03-02T08:00:00; the calendar works 13:00:00 to 16:59:00.
The TASK row reads proj_id "101", task_type "TT_Task", target_drtn_hr_cnt "40", phys_complete_pct "25" and
target_start_date "2026-03-02 08:00"; the calendar's period is written 13:00 to 17:00.

An export of several projects with all their baselines runs to gigabytes, so the file is never held as one tree.
``index_pmxml`` goes through it once and keeps, for each baseline, what lists it and where its bytes are;
``read_pmxml_baseline`` then reads those bytes alone, with the calendars and the resources of the file. Both take
the bytes of the export or, for one too large to hold, a ``DiskFile``: the file is then read from the disk piece
by piece.

Read in this order:

1. ``read_pmxml_baseline``, below: the steps of a reading.
2. ``listing``: what a file lists, and which baseline is read.
3. ``index``: where each element lies, by searching the bytes (``pmxml_scan``) or, failing that, ``full_pass``.
4. ``document``: the bytes of one baseline parsed, and cleaned of the characters XML does not allow.
5. ``tables``: the XER tables, row by row, with ``calendars`` and ``fields``.
6. ``disk``: the file read where asked.
"""

from __future__ import annotations

import pandas as pd

from ..parser import RawXer
from .disk import DiskFile, is_pmxml, open_read_only
from .document import read_document
from .index import index_pmxml
from .listing import LISTED_FIELDS, PmxmlIndex, XmlBaseline, XmlProject, choose_baseline
from .tables import CONSTRAINT_TYPE, baseline_tables

__all__ = [
    "CONSTRAINT_TYPE",
    "LISTED_FIELDS",
    "DiskFile",
    "PmxmlIndex",
    "XmlBaseline",
    "XmlProject",
    "choose_baseline",
    "index_pmxml",
    "is_pmxml",
    "open_read_only",
    "read_pmxml_baseline",
]


def read_pmxml_baseline(
    data: bytes | DiskFile, source: str, baseline_id: str | None = None, index: PmxmlIndex | None = None
) -> RawXer:
    """Return the XER tables of one baseline of a P6 XML export (``choose_baseline`` decides which).

    ``index``: the index of these same bytes when the caller already holds it, so that reading
    several baselines of one file goes through it once; made here otherwise.
    """
    index = index or index_pmxml(data, source)
    chosen = choose_baseline(index.baselines, index.current_baseline_id, baseline_id, source)
    baseline_span = index.baseline_spans[chosen.object_id]
    root, replaced_count = read_document(data, source, index, baseline_span)
    tables = baseline_tables(root, index.namespace, chosen.object_id, source)
    notes = _reading_notes(chosen, replaced_count, tables["TASKPRED"])
    frames = {name: pd.DataFrame(rows).astype(str) for name, rows in tables.items() if rows}
    return RawXer(tables=frames, source=source, warnings=notes, from_xml=True)


def _reading_notes(chosen: XmlBaseline, replaced_count: int, links: list[dict]) -> list[str]:
    """Return what the reading of a baseline says.

    Where it comes from (build_snapshot names the file), the characters replaced to parse it, the
    links left out.
    """
    notes = [f"baseline {chosen.object_id} ({chosen.code}) read from P6 XML"]
    if replaced_count:
        notes.append(f"{replaced_count} character(s) XML does not allow, replaced or removed; a name may be garbled")
    # build_snapshot keeps the links whose successor project is the one read; which id P6 writes
    # in SuccessorProjectObjectId inside a BaselineProject is not documented, so a link naming
    # another project is counted, not silently lost.
    other_project_count = sum(link["proj_id"] != chosen.object_id for link in links)
    if other_project_count:
        notes.append(
            f"{other_project_count} relationship(s) of baseline {chosen.object_id} name another project "
            "as successor project; left out of its logic"
        )
    return notes
