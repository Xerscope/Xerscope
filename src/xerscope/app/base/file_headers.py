"""What a file of the windows says before it is read: its header, and why it cannot be ticked as an update."""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pandas as pd
import streamlit as st

from xerscope.app.base import ui
from xerscope.app.base.session import REFUSED_LINK, file_stamp, is_outside_root, open_in_root
from xerscope.xer import FileHeader, XerError, load_header
from xerscope.xer.model import HEADER_TABLES, INCOMPLETE, read_header
from xerscope.xer.parser import parse_bytes
from xerscope.xer.pmxml import open_read_only

HEADERS_KEPT = 4096  # per session, about 1.5 kB each: 78 years of weekly exports
DOUBLE_OF = "same date as "  # the reason of a file that shares its status date with an earlier one


def _cached_header(key: tuple, load: Callable[[], FileHeader]) -> FileHeader | str:
    """Return what ``load`` reads of a file's header, or why it cannot be read.

    Kept in the session's state like the parsed files, under ``key``: a folder file's path and stamp
    (``file_stamp``), or an upload's name and digest.
    """
    cache = st.session_state.setdefault("_headers", {})
    if key not in cache:
        if len(cache) >= HEADERS_KEPT:
            del cache[next(iter(cache))]  # the oldest: emptied whole, a longer folder would be read again on every run
        try:
            cache[key] = load()
        except XerError as error:
            cache[key] = str(error)
        except OSError:  # no right to open it, or held by another program: not kept, it can be released
            return "cannot be opened"
    return cache[key]


def header_of(path: Path) -> FileHeader | str:
    """Return the header (PROJECT and TASK only) of a file of the folder, or why it cannot be read."""
    if is_outside_root(path):  # before the cache: a link may have moved without the stamp
        return REFUSED_LINK
    try:
        stat = path.stat()
    except OSError:  # removed since the folder was listed
        return "no longer in the folder"
    return _cached_header((str(path), *file_stamp(stat)), lambda: load_header(path, open_in_root))


def upload_header(name: str, digest: str, data: bytes) -> FileHeader | str:
    """Return the header of an uploaded file (its ``digest`` known), or why it cannot be read."""
    return _cached_header(
        ("upload", name, digest), lambda: read_header(parse_bytes(data, source=name, keep=HEADER_TABLES))
    )


def _date_of(header: FileHeader | str) -> pd.Timestamp | None:
    """Return the status date of a header, None for a file unreadable or without one."""
    return None if isinstance(header, str) else header.data_date


def _date_groups(headers: list[FileHeader | str]) -> dict[pd.Timestamp, list[int]]:
    """Return the positions of the files sharing each status date."""
    groups: dict[pd.Timestamp, list[int]] = {}
    for index, header in enumerate(headers):
        if _date_of(header) is not None:
            groups.setdefault(_date_of(header), []).append(index)
    return groups


def _unreadable(header: str) -> str:
    """Return the refusal of a file whose header could not be read: ``header`` says why."""
    if header == REFUSED_LINK:
        return header
    return "truncated (no %E end line)" if INCOMPLETE in header else "unreadable"


def _own_refusal(header: FileHeader | str) -> str | None:
    """Return why a file cannot be ticked whatever the others are: unreadable, or without a status date."""
    if isinstance(header, str):
        return _unreadable(header)
    return "no status date" if header.data_date is None else None  # the read skips it (``reading.store_of``)


def refusal_reasons(names: list[str], headers: list[FileHeader | str], ticked: list[bool]) -> list[str | None]:
    """Return, for each file, why it cannot be ticked, None when it can.

    Unreadable, cut short (no %E end line) or without a status date; or another file of its status date is
    ticked, which the user picks: the series holds one update per status date. Two ticked of one date (a draft carried
    over): the first by listing stays, the later one is refused. ``ticked``: the state of each box. The
    reasons are Markdown-safe text.
    """
    groups = _date_groups(headers)
    reasons: list[str | None] = []
    for index, header in enumerate(headers):
        own = _own_refusal(header)
        if own:
            reasons.append(own)
            continue
        twins = [other for other in groups.get(_date_of(header), []) if other != index and ticked[other]]
        holders = [other for other in twins if other < index or not ticked[index]]
        reasons.append(f"{DOUBLE_OF}{ui.label_text(names[holders[0]])}" if holders else None)
    return reasons


def settle_ticks(names: list[str], headers: list[FileHeader | str], states: list[bool | None]) -> list[bool]:
    """Return the state of each box: ``states`` as known, a new file (None) ticked when nothing refuses it.

    The new files are settled in listing order, each against the ticks before it.
    """
    ticked = [state is True for state in states]
    for index, state in enumerate(states):
        if state is None:
            ticked[index] = refusal_reasons(names, headers, ticked)[index] is None
    return ticked


def first_of_each_date(names: list[str], headers: list[FileHeader | str]) -> list[str]:
    """Return the readable files that come first with their status date: what Select all ticks."""
    seen: set[pd.Timestamp] = set()
    firsts = []
    for name, header in zip(names, headers, strict=True):
        date = _date_of(header)
        if date is None or date in seen:
            continue
        seen.add(date)
        firsts.append(name)
    return firsts


def date_doubles(files: list[Path], ticked: set[str]) -> list[str]:
    """Return the files that share their status date with another one of ``files`` and are not in ``ticked``.

    Not ticked as updates, each can be the separate baseline file.
    """
    dates = [_date_of(header_of(path)) for path in files]
    shared = {date for date, count in Counter(dates).items() if date is not None and count > 1}
    return [path.name for path, date in zip(files, dates, strict=True) if date in shared and path.name not in ticked]


def listed_files(folder: Path, listing: Callable[[Path], list[Path]]) -> list[Path] | None:
    """Return what ``listing`` (``xer_files``, ``pmxml_files``) finds in ``folder``.

    None when the folder cannot be listed or searched: no right to it, or a share that stopped answering.
    """
    try:
        # a folder readable but not searchable lists its names, and Python 3.14's Path.is_file hides the refusal
        os.stat(os.path.join(folder, "."))
        return listing(folder)
    except OSError:
        return None


def is_openable(path: Path, opener: Callable[[Path], BinaryIO] = open_read_only) -> bool:
    """Return whether the app may open ``path``; nothing of it is read."""
    try:
        with opener(path):
            return True
    except OSError:
        return False
