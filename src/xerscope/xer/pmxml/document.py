"""The XML of one baseline: its bytes, the calendars and the resources, parsed as one small export.

A file the parser refuses is cleaned of what XML does not allow and parsed again, or refused.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET  # nosec B405 - index_pmxml refuses a DOCTYPE: no entity is declared
from collections.abc import Iterable

from ..parser import XerError
from .disk import DiskFile, has_changed, unreadable_file_error
from .listing import PmxmlIndex

# What XML 1.0 (production Char) allows nowhere in a UTF-8 export: control characters but tab, LF and CR,
# U+FFFE and U+FFFF. P6 can write them (MPXJ 16.10, PrimaveraPMFileReader.configureInputSource).
FORBIDDEN_CHARACTER = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
NUL_AFTER_HTML = "&lt;/HTML&gt;&#0;"  # the one forbidden reference MPXJ removes; it refuses the others
REPLACEMENT = "\ufffd"


def read_document(
    data: bytes | DiskFile, source: str, index: PmxmlIndex, baseline_span: tuple[int, int]
) -> tuple[ET.Element, int]:
    """Return the root element of the file holding one baseline, and the count of characters cleaned.

    Beside the baseline it holds the calendars and the resources, in the order of the file: what the
    tables of that baseline are read from. The count is of the characters XML does not allow that were
    replaced or removed to read it.
    """
    spans = _document_spans(len(data), index, baseline_span)
    try:
        return _parse_spans(data, source, spans)
    except OSError as error:
        raise unreadable_file_error(source, error) from error


def _document_spans(length: int, index: PmxmlIndex, baseline_span: tuple[int, int]) -> list[tuple[int, int]]:
    """Return the spans to read: the head of the file, the shared elements and the baseline, the tail."""
    first_byte, end_byte = baseline_span
    # a calendar inside the baseline is read with it
    outside = [span for span in index.shared_spans if not first_byte <= span[0] < end_byte]
    return [(0, index.head_end), *sorted([*outside, baseline_span]), (index.tail_start, length)]


def _parse_spans(data: bytes | DiskFile, source: str, spans: list[tuple[int, int]]) -> tuple[ET.Element, int]:
    """Parse the ``spans`` of the file as written, else cleaned; a disk that fails raises OSError."""
    try:
        return _parse(data[first:end] for first, end in spans), 0
    except ET.ParseError as damage:
        return _parse_cleaned(data, source, spans, damage)


def _parse(pieces: Iterable[bytes]) -> ET.Element:
    """Return the root element of ``pieces`` fed one after the other to one parser; ET.ParseError if damaged."""
    parser = ET.XMLParser()  # nosec B314 - a file the user chose; Python's parser expands no external entity
    for piece in pieces:
        parser.feed(piece)
    return parser.close()


def _parse_cleaned(
    data: bytes | DiskFile, source: str, spans: list[tuple[int, int]], damage: ET.ParseError
) -> tuple[ET.Element, int]:
    """Parse, cleaned, the spans the parser refused as written (``damage``).

    ``XerError`` when the file changed, is not UTF-8, or cleaning does not make it readable.
    """
    if has_changed(data):  # the positions of the index are no longer those of the file
        raise XerError(f"{source}: the file changed since it was listed ({damage})") from damage
    unreadable = f"{source}: not a readable P6 XML file"
    if not _is_utf_8(data[:200]):  # the cleaning decodes the bytes as UTF-8
        raise XerError(f"{unreadable} ({damage})") from damage
    cleaned = [_cleaned(data[first:end]) for first, end in spans]
    try:
        root = _parse(piece for piece, _count in cleaned)
    except ET.ParseError as error:
        raise XerError(f"{unreadable} ({error})") from error
    return root, sum(count for _piece, count in cleaned)


def _is_utf_8(head: bytes) -> bool:
    """Tell whether the XML declaration of ``head`` names UTF-8, or no encoding in a file that is not UTF-16."""
    declared = re.match(rb"(?:\xef\xbb\xbf)?<\?xml[^>]*?encoding=[\"']([A-Za-z0-9._-]+)", head)
    if declared:
        return declared.group(1).lower() == b"utf-8"
    return b"\x00" not in head


def _cleaned(piece: bytes) -> tuple[bytes, int]:
    """Return a UTF-8 ``piece`` without what XML does not allow, and how many characters that was.

    Forbidden characters and bytes that do not decode become U+FFFD; ``NUL_AFTER_HTML`` loses its NUL.
    """
    text = piece.decode("utf-8", errors="replace")
    undecodable_count = text.count(REPLACEMENT) - piece.count(REPLACEMENT.encode())
    text, forbidden_count = FORBIDDEN_CHARACTER.subn(REPLACEMENT, text)
    removed_count = text.count(NUL_AFTER_HTML)
    text = text.replace(NUL_AFTER_HTML, NUL_AFTER_HTML.removesuffix("&#0;"))
    return text.encode(), undecodable_count + forbidden_count + removed_count
