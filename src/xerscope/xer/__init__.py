from __future__ import annotations

from collections.abc import Callable, Collection
from pathlib import Path
from typing import BinaryIO

from .model import (
    HEADER_TABLES,
    FileHeader,
    Snapshot,
    baseline_copies,
    build_snapshot,
    percent_complete,
    read_header,
)
from .parser import RawXer, XerError, parse_bytes, parse_text, read_xer
from .pmxml import DiskFile, PmxmlIndex, is_pmxml, open_read_only, read_pmxml_baseline

XER_SUFFIXES = (".xer",)  # compared case-insensitively: P6 writes .XER on some setups


def load_snapshot(
    source: str | Path | bytes | DiskFile,
    project_code=None,
    name: str | None = None,
    project_id: str | None = None,
    pmxml_index: PmxmlIndex | None = None,
) -> Snapshot:
    """Parse an XER file (a path, or its contents plus the file ``name``) and build the snapshot.

    A P6 XML export is read for one of its baselines (``pmxml``): ``project_id`` then names the
    baseline (an update's PROJECT.sum_base_proj_id), else the file's Project Baseline is read.
    ``pmxml_index``: the index of that export when the caller holds it (``index_pmxml``)."""
    if isinstance(source, bytes | DiskFile):
        if not name:
            # The name becomes Snapshot.source, which keys caches and orders the series.
            raise ValueError("load_snapshot(bytes) needs the file name")
        data, source_name = source, name
    else:
        data, source_name = Path(source).read_bytes(), Path(source).name
    if is_pmxml(data):
        raw = read_pmxml_baseline(data, source_name, project_id, pmxml_index)
        return build_snapshot(raw, project_code=project_code)
    raw = parse_bytes(data[:], source=source_name)  # an XER is read whole
    return build_snapshot(raw, project_code=project_code, project_id=project_id)


def load_header(path: str | Path, opener: Callable[[Path], BinaryIO] = open_read_only) -> FileHeader:
    """Default project and data date of an XER file, without building the snapshot: only the
    PROJECT rows and the TASK identity columns are kept while reading. ``opener`` opens the file."""
    with opener(Path(path)) as file:
        data = file.read()
    return read_header(parse_bytes(data, source=Path(path).name, keep=HEADER_TABLES))


def xer_files(folder: str | Path) -> list[Path]:
    """The .xer files of a folder, sorted by name: the same order on every system (Windows compares two
    paths without their case)."""
    return _files_by_name(folder, XER_SUFFIXES)


def pmxml_files(folder: str | Path) -> list[Path]:
    """The .xml files of a folder, sorted by name: P6 XML exports, which hold a project's baselines
    (an XER holds none). Never read as updates."""
    return _files_by_name(folder, {".xml"})


def _files_by_name(folder: str | Path, suffixes: Collection[str]) -> list[Path]:
    """Return the files of ``folder`` whose suffix, in lower case, is one of ``suffixes``, sorted by name."""
    files = (path for path in Path(folder).iterdir() if path.is_file() and path.suffix.lower() in suffixes)
    return sorted(files, key=lambda path: path.name)


__all__ = [
    "is_pmxml",
    "XER_SUFFIXES",
    "FileHeader",
    "RawXer",
    "Snapshot",
    "XerError",
    "baseline_copies",
    "build_snapshot",
    "load_header",
    "load_snapshot",
    "parse_bytes",
    "parse_text",
    "percent_complete",
    "pmxml_files",
    "read_xer",
    "xer_files",
]
