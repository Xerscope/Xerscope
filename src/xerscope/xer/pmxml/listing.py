"""What a P6 XML export lists: its projects, its baselines, where they lie, and which baseline is read."""

from __future__ import annotations

from dataclasses import dataclass

from ..parser import XerError
from .fields import xer_date

# the fields of a project or baseline that are read to list it
LISTED_FIELDS = (
    "ObjectId", "Id", "Name", "DataDate", "DateAdded", "OriginalProjectObjectId", "CurrentBaselineProjectObjectId",
)  # fmt: skip


@dataclass(frozen=True)
class XmlBaseline:
    """One ``BaselineProject`` of the file, as listed to the user before it is read."""

    object_id: str
    code: str
    name: str
    data_date: str
    original_project_id: str
    activities: int


@dataclass(frozen=True)
class XmlProject:
    """One ``Project`` of the file.

    The baseline it names as its Project Baseline, its status date and the date it was added to the
    database (DateAdded), each blank when the file does not give it.
    """

    object_id: str
    current_baseline_id: str
    data_date: str = ""  # as the XER writes a date: 2026-03-02 08:00
    date_added: str = ""


@dataclass(frozen=True)
class PmxmlIndex:
    """What one pass through a P6 XML export keeps of it.

    A span is (first byte, byte after the last) of an element, with the blanks or comments that
    follow it.
    """

    namespace: str  # "{uri}" before each tag as ElementTree writes it, blank without a namespace
    head_end: int  # the bytes before it: the XML declaration and the opening tag of the root element
    tail_start: int  # the bytes from it: the closing tag of the root element
    baselines: list[XmlBaseline]
    baseline_spans: dict[str, tuple[int, int]]  # by baseline ObjectId
    shared_spans: list[tuple[int, int]]  # each Calendar, wherever it is, and each Resource of the file
    projects: list[XmlProject]  # in the order of the file

    @property
    def current_baseline_id(self) -> str:
        """The Project Baseline the file's first project names, blank when none."""
        return self.projects[0].current_baseline_id if self.projects else ""


def listed_baseline(fields: dict[str, str], activity_count: int) -> XmlBaseline:
    """Return the listing of a ``BaselineProject`` from those of its ``LISTED_FIELDS`` the file gives."""
    return XmlBaseline(
        object_id=fields.get("ObjectId", ""),
        code=fields.get("Id", ""),
        name=fields.get("Name", ""),
        data_date=xer_date(fields.get("DataDate", "")),
        original_project_id=fields.get("OriginalProjectObjectId", ""),
        activities=activity_count,
    )


def listed_project(fields: dict[str, str]) -> XmlProject:
    """Return the listing of a ``Project`` from those of its ``LISTED_FIELDS`` the file gives."""
    return XmlProject(
        object_id=fields.get("ObjectId", ""),
        current_baseline_id=fields.get("CurrentBaselineProjectObjectId", ""),
        data_date=xer_date(fields.get("DataDate", "")),
        date_added=xer_date(fields.get("DateAdded", "")),
    )


def choose_baseline(baselines: list[XmlBaseline], current: str, wanted: str | None, source: str) -> XmlBaseline:
    """Return the baseline to read.

    ``wanted`` (an update's sum_base_proj_id), else ``current``, the Project Baseline the file's
    project names, else the only one; several and none named is refused, with the list.
    """
    by_id = {baseline.object_id: baseline for baseline in baselines}
    if not baselines:
        raise XerError(f"{source}: no baseline in this P6 XML export (tick them under Baselines to Export)")
    listed = ", ".join(f"{baseline.object_id} ({baseline.code})" for baseline in baselines)
    if wanted:  # asked for by name: that one or a refusal, never another baseline in its place
        if wanted not in by_id:
            raise XerError(f"{source}: baseline {wanted} is not in this file; it holds {listed}")
        return by_id[wanted]
    if current in by_id:
        return by_id[current]
    if len(baselines) == 1:
        return baselines[0]
    raise XerError(f"{source}: {len(baselines)} baselines and none named as the Project Baseline: {listed}")
