"""Where the projects, baselines, calendars and resources of an export lie, and what lists them."""

from __future__ import annotations

from ..pmxml_scan import NotPlain, Scan, scan_export
from .disk import DiskFile, unreadable_file_error
from .full_pass import index_by_parsing
from .listing import LISTED_FIELDS, PmxmlIndex, XmlBaseline, XmlProject, listed_baseline, listed_project


def index_pmxml(data: bytes | DiskFile, source: str) -> PmxmlIndex:
    """Return the index of a P6 XML export, keeping none of its activities.

    A file written as P6 writes one is searched, not parsed (``pmxml_scan``): its elements are found
    without reading what they hold. Any other file is parsed whole, and gives the same index.
    """
    try:
        return _index_of(scan_export(data, LISTED_FIELDS))
    except NotPlain:
        return index_by_parsing(data, source)
    except OSError as error:
        raise unreadable_file_error(source, error) from error


def _index_of(scan: Scan) -> PmxmlIndex:
    """Return the index of a file whose elements were found by searching its bytes."""
    baselines: list[XmlBaseline] = []
    baseline_spans: dict[str, tuple[int, int]] = {}
    projects: list[XmlProject] = []
    for found in scan.projects:
        if found.tag == "BaselineProject":
            baseline = listed_baseline(found.fields, found.activities)
            baselines.append(baseline)
            baseline_spans.setdefault(baseline.object_id, found.span)  # two baselines of one id: the first is read
        else:
            projects.append(listed_project(found.fields))
    return PmxmlIndex(
        namespace=scan.namespace,
        head_end=scan.head_end,
        tail_start=scan.tail_start,
        baselines=baselines,
        baseline_spans=baseline_spans,
        shared_spans=scan.shared_spans,
        projects=projects,
    )
