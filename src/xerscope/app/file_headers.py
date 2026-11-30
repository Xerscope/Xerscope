"""What a file of the windows says before it is read: its header, and why it cannot be ticked as an update."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pandas as pd
import streamlit as st

from xerscope.app import ui
from xerscope.xer import FileHeader, XerError, load_header
from xerscope.xer.model import HEADER_TABLES, INCOMPLETE, read_header
from xerscope.xer.parser import parse_bytes

DOUBLE_OF = "same date as "  # the reason of a file that shares its status date with an earlier one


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


def header_of(path: Path) -> FileHeader | str:
    """Return the header (PROJECT and TASK only) of a file of the folder, or why it cannot be read."""
    try:
        stat = path.stat()
    except OSError:  # removed since the folder was listed
        return "no longer in the folder"
    return _cached_header((str(path), stat.st_size, stat.st_mtime_ns), lambda: load_header(path))


def upload_header(name: str, digest: str, data: bytes) -> FileHeader | str:
    """Return the header of an uploaded file (its ``digest`` known), or why it cannot be read."""
    return _cached_header(
        ("upload", name, digest), lambda: read_header(parse_bytes(data, source=name, keep=HEADER_TABLES))
    )


def refusal_reasons(names: list[str], headers: list[FileHeader | str]) -> list[str | None]:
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
        reasons.append(None if earlier == index else f"{DOUBLE_OF}{ui.label_text(names[earlier])}")
    return reasons


def date_doubles(files: list[Path]) -> list[str]:
    """Return the names of the files that share their status date with an earlier one of ``files``.

    Refused as updates (``refusal_reasons``), not as a baseline: one can be the separate baseline file.
    """
    names = [path.name for path in files]
    reasons = refusal_reasons(names, [header_of(path) for path in files])
    return [name for name, reason in zip(names, reasons, strict=True) if reason and reason.startswith(DOUBLE_OF)]
