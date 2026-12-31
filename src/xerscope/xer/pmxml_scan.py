"""Where the elements of a P6 XML export lie, found by searching its bytes instead of parsing every tag.

The elements are its projects, its baselines, its calendars and its resources. ``scan_export`` gives where each
starts and ends, counted in bytes from the start of the file, so that the caller can read one baseline later
without going through the others.

Worked example. This export is 91 bytes long, written on one line::

    <APIBusinessObjects xmlns="u"><Project><Id>P</Id><Activity/></Project></APIBusinessObjects>

The scan gives the namespace "{u}", ``head_end`` 30 (where the first child of the root element starts),
``tail_start`` 70 (where the end tag of the root starts) and one project: span (30, 70), fields {"Id": "P"},
1 activity. Only the two children of the project were looked at, not what they hold.

P6 writes an export as plain elements: UTF-8, one namespace declared on the root element, no comment, no
processing instruction. It writes some texts as CDATA sections (the Id and Name of a project, P6 Professional
20.12). Outside a section every ``<`` opens a start tag or an end tag, so an element ends at the first end tag
of its name after its start tag that lies outside a section (``_end_tag``), and what lies between need not be
read. ``scan_export`` reads the children of the root element and, inside a project or a baseline, its own
children. It gives up (``NotPlain``) on anything else it meets: ``pmxml.index_pmxml`` then parses the whole
file. A section is read as the text of a field; one that holds what looks like a calendar, or lies between two
elements, makes it give up too.

A wrong end is always met again: the tag that really ends the element comes later, where the search expects a
child or the end of the parent, and it gives up there. An end tag written with a blank, which the search would
pass over without meeting it again, makes it give up at once (``_end_tag``). What the search does not do is
check what it does not read: the elements it skips, the XML declaration, the attributes of the root element
other than its namespace. A file damaged there is indexed all the same. Every element a table is read from is
parsed in full, after the head of the file, when it is read (``pmxml.document``), and refused there, or cleaned
of the characters XML does not allow.

Read in this order: ``scan_export``, the head of the file, the children of the root, a project, its calendars,
then how one element is found (``_next_element``, ``_end_tag``) and how the bytes are read (``_FileBytes``).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET  # nosec B405 - reads the text of one field, no DOCTYPE reaches it
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NamedTuple, Protocol

CHUNK_BYTES = 1 << 24
# a start tag: its name (no prefix), its attributes (a value may hold ">"), "/" when the element closes itself
START_TAG = re.compile(rb"<([^\s<>/!?=\"':]+)((?:\s+[^\s<>/=\"']+\s*=\s*(?:\"[^\"<]*\"|'[^'<]*'))*)\s*(/?)>")
DECLARATION = re.compile(rb"(?:\xef\xbb\xbf)?(?:<\?xml\s[^>]*\?>)?")  # a UTF-8 byte order mark, the XML declaration
ENCODING = re.compile(rb"encoding\s*=\s*[\"']([^\"']*)[\"']")
NAMESPACES_DECLARED = re.compile(rb"\s(xmlns(?::[^\s=]+)?)\s*=")
DEFAULT_NAMESPACE = re.compile(rb"\sxmlns\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
CDATA_START, CDATA_END = b"<![CDATA[", b"]]>"
# what the search does not read: a processing instruction; a namespace declared below the root element;
# and a comment or a DOCTYPE, the "<!" that do not open a CDATA section
NOT_READ = (b"<?", b"xmlns")
NOT_A_SECTION = re.compile(rb"<!(?!\[CDATA\[)")
MARK_BYTES = len(CDATA_START)  # the longest mark the end of a chunk can cut
ROOT = b"APIBusinessObjects"
PROJECT_TAGS = (b"Project", b"BaselineProject")
CALENDAR = b"<Calendar"
AFTER_A_NAME = b" \t\r\n/>"  # the byte after the name in a start tag


class NotPlain(Exception):
    """The file holds something the search does not read: the whole file is to be parsed."""


class FileContents(Protocol):
    """What a file is read through: ``data[first:end]`` gives those bytes (bytes, or ``pmxml.DiskFile``)."""

    def __getitem__(self, span: slice) -> bytes:
        """Return the bytes of a span of the file."""


class Element(NamedTuple):
    """One element the search met; a position is a byte of the file."""

    name: bytes  # blank for the end tag of the element being read
    start: int  # first byte of its start tag
    content: int  # byte after its start tag
    close: int  # first byte of its end tag (``content`` when it closes itself)
    end: int  # byte after its end tag


@dataclass
class ScannedProject:
    """A project or a baseline of the file."""

    tag: str  # Project or BaselineProject
    span: tuple[int, int]
    fields: dict[str, str]  # the first of each listed field among its children
    activities: int


@dataclass
class Scan:
    """What ``scan_export`` found; a span is (first byte of an element, first byte of the tag after it)."""

    namespace: str  # "{uri}", blank without one
    head_end: int = -1  # first byte of the first child of the root element
    tail_start: int = -1  # first byte of the end tag of the root element
    projects: list[ScannedProject] = field(default_factory=list)  # projects and baselines, in the order of the file
    shared_spans: list[tuple[int, int]] = field(default_factory=list)  # each calendar, each resource of the file


def scan_export(data: FileContents, listed_fields: tuple[str, ...]) -> Scan:
    """Find the projects, baselines, calendars and resources of a P6 XML export.

    ``listed_fields``: the fields to read of each project and baseline. Raises ``NotPlain`` when the
    file is not written as P6 writes one.
    """
    file_bytes, root, namespace = _read_head(data)
    scan = Scan(namespace)
    root_end_tag = _scan_root_children(file_bytes, root, listed_fields, scan)
    scan.tail_start = root_end_tag.start
    _refuse_text_after(file_bytes, root_end_tag.end)
    # in the order the elements end: a calendar comes before the resource that holds it
    scan.shared_spans.sort(key=lambda span: span[1])
    return scan


def _read_head(data: FileContents) -> tuple[_FileBytes, Element, str]:
    """Read the declaration and the start tag of the root element: the bytes after it, the root, its namespace."""
    head = bytes(data[:4096])
    declaration = DECLARATION.match(head)
    declared = declaration.group(0) if declaration else b""
    _refuse_other_encoding(declared)
    root_start = head.find(b"<", len(declared))
    root_tag = START_TAG.match(head, root_start) if root_start >= 0 else None
    if root_tag is None or root_tag.group(1) != ROOT or root_tag.group(3):
        raise NotPlain
    if set(NAMESPACES_DECLARED.findall(root_tag.group(2))) - {b"xmlns", b"xmlns:xsi"}:
        raise NotPlain  # a prefix an element of the file may carry
    root = Element(ROOT, root_start, root_tag.end(), -1, -1)
    return _FileBytes(data, root_tag.end()), root, _namespace_of(root_tag.group(2))


def _refuse_other_encoding(declaration: bytes) -> None:
    """Raise ``NotPlain`` when the XML declaration names an encoding other than UTF-8."""
    encoding = ENCODING.search(declaration)
    if encoding and encoding.group(1).lower() not in (b"utf-8", b"utf8"):
        raise NotPlain


def _namespace_of(attributes: bytes) -> str:
    """Return the namespace the root element declares, as a parser writes it before a tag; blank without one.

    A parser reads the entities of the value, turns its tabs and line ends into spaces and refuses bytes
    that are not UTF-8. A value of printable ASCII characters without ``&`` is the one it gives; any other
    is left to it.
    """
    declared = DEFAULT_NAMESPACE.search(attributes)
    if declared is None:
        return ""
    uri = declared.group(1) or declared.group(2) or b""
    if b"&" in uri or not all(0x20 <= byte <= 0x7E for byte in uri):
        raise NotPlain
    return "{" + uri.decode("ascii") + "}" if uri else ""


def _scan_root_children(file_bytes: _FileBytes, root: Element, listed_fields: tuple[str, ...], scan: Scan) -> Element:
    """Record in ``scan`` what each child of the root element holds; return the end tag of the root."""
    position = root.content
    while True:
        child = _next_element(file_bytes, position, ROOT)
        if scan.head_end < 0:
            scan.head_end = child.start
        if not child.name:
            return child
        _record_child(file_bytes, child, listed_fields, scan)
        position = child.end
        file_bytes.forget(child.start)


def _record_child(file_bytes: _FileBytes, child: Element, listed_fields: tuple[str, ...], scan: Scan) -> None:
    """Add to ``scan`` one child of the root element: a project or baseline, a resource, their calendars.

    A span ends where the next tag starts.
    """
    project = _scan_project(file_bytes, child, listed_fields) if child.name in PROJECT_TAGS else None
    scan.shared_spans += _calendar_spans(file_bytes, child.start, child.end)
    next_tag = file_bytes.find(b"<", child.end)
    if project is not None:
        project.span = (child.start, next_tag)
        scan.projects.append(project)
    elif child.name == b"Resource":
        scan.shared_spans.append((child.start, next_tag))


def _scan_project(file_bytes: _FileBytes, project: Element, listed_fields: tuple[str, ...]) -> ScannedProject:
    """Read the children of a project or baseline: the first of each listed field, how many activities."""
    listed = {name.encode(): name for name in listed_fields}
    fields: dict[str, str] = {}
    activities = 0
    for child in _children(file_bytes, project):
        if child.name == b"Activity":
            activities += 1
        elif child.name in listed and listed[child.name] not in fields:
            fields[listed[child.name]] = _text_of(file_bytes, child)
    return ScannedProject(project.name.decode(), (project.start, project.end), fields, activities)


def _text_of(file_bytes: _FileBytes, element: Element) -> str:
    """Return the text of a field as a parser gives it: entities read, the blanks around it dropped."""
    if element.close == element.content:
        return ""
    fragment = b"<field>" + file_bytes.between(element.content, element.close) + b"</field>"
    try:
        parsed = ET.fromstring(fragment)  # nosec B314 - no DOCTYPE reaches here (NOT_A_SECTION): no entity to expand
    except ET.ParseError as error:
        raise NotPlain from error
    return "".join(parsed.itertext()).strip()


def _calendar_spans(file_bytes: _FileBytes, first: int, end: int) -> list[tuple[int, int]]:
    """Find the span of each calendar between two positions already read."""
    spans: list[tuple[int, int]] = []
    previous = first  # the calendar before, known to lie in no section: one that covers the next opens after it
    for start in _starts_of_calendars(file_bytes, first, end):
        if _is_in_section(file_bytes, previous, start):
            raise NotPlain  # the text of a section that reads as a calendar
        previous = start
        calendar = _next_element(file_bytes, start, b"")
        if _starts_of_calendars(file_bytes, calendar.content, calendar.close):
            raise NotPlain  # a calendar inside a calendar
        spans.append((start, file_bytes.find(b"<", calendar.end)))
    return spans


def _starts_of_calendars(file_bytes: _FileBytes, first: int, end: int) -> list[int]:
    """Find where a start tag of a calendar lies between two positions already read."""
    starts, position = [], first
    while (found := file_bytes.find_before(CALENDAR, position, end)) >= 0:
        position = found + len(CALENDAR)
        if file_bytes.byte_at(position) in AFTER_A_NAME:  # not CalendarObjectId and the like
            starts.append(found)
    return starts


def _is_in_section(file_bytes: _FileBytes, first: int, position: int) -> bool:
    """Tell whether ``position`` lies in a CDATA section opened from ``first``, the start of an element."""
    if not file_bytes.has_sections:
        return False
    opened = file_bytes.last_before(CDATA_START, first, position)
    return opened >= 0 and file_bytes.find_before(CDATA_END, opened, position) < 0


def _children(file_bytes: _FileBytes, parent: Element) -> Iterator[Element]:
    """Yield each child of an element read whole, up to the end tag found for it (``parent.close``)."""
    position = parent.content
    while position < parent.close:
        child = _next_element(file_bytes, position, parent.name)
        if not child.name:
            return
        yield child
        position = child.end


def _next_element(file_bytes: _FileBytes, position: int, parent: bytes) -> Element:
    """Read the next child of ``parent`` from ``position``, or the end tag of ``parent`` (blank name)."""
    start = file_bytes.find(b"<", position)
    if start < 0:
        raise NotPlain
    if file_bytes.is_at(b"</", start):
        return _parent_end_tag(file_bytes, start, parent)
    name, closes_itself, content = file_bytes.start_tag(start)
    if closes_itself:
        return Element(name, start, content, content, content)
    close = _end_tag(file_bytes, name, content)
    if close < 0:
        raise NotPlain
    return Element(name, start, content, close, close + len(name) + len(b"</>"))


def _parent_end_tag(file_bytes: _FileBytes, start: int, parent: bytes) -> Element:
    """Return the end tag at ``start`` as an element with a blank name; it must be that of ``parent``."""
    if not file_bytes.is_at(b"</" + parent + b">", start):
        raise NotPlain
    return Element(b"", start, start, start, start + len(parent) + len(b"</>"))


def _end_tag(file_bytes: _FileBytes, name: bytes, content: int) -> int:
    """Find the end tag of ``name`` from ``content``, outside the CDATA sections on the way; -1 without one.

    XML allows a blank before the ">": an end tag of ``name`` written so would be passed over, so it
    stops the search.
    """
    end_tag = b"</" + name + b">"
    close = _find_outside_sections(file_bytes, end_tag, content)
    if close >= 0 and file_bytes.has_match(re.escape(end_tag[:-1]) + rb"[ \t\r\n]", content, close):
        raise NotPlain
    return close


def _find_outside_sections(file_bytes: _FileBytes, pattern: bytes, start: int) -> int:
    """Return the first ``pattern`` from ``start`` that lies in no CDATA section; -1 when there is none.

    A section may hold the pattern as text: the search goes on after the section.
    """
    found = file_bytes.find(pattern, start)
    position = start
    while found >= 0 and file_bytes.has_sections:
        section = file_bytes.find_before(CDATA_START, position, found)
        if section < 0:
            break
        position = _after_section(file_bytes, section)
        if position > found:  # what was found lay inside the section
            found = file_bytes.find(pattern, position)
    return found


def _after_section(file_bytes: _FileBytes, section: int) -> int:
    """Return the byte after the CDATA section that starts at ``section``."""
    end = file_bytes.find(CDATA_END, section + len(CDATA_START))
    if end < 0:
        raise NotPlain
    return end + len(CDATA_END)


def _refuse_text_after(file_bytes: _FileBytes, root_end: int) -> None:
    """Read the file to its end; raise ``NotPlain`` when something but blanks follows the root element."""
    while file_bytes.read_more():
        pass
    if file_bytes.between(root_end, file_bytes.end_of_read()).strip():
        raise NotPlain


class _FileBytes:
    """The bytes of the file from ``first``, read forward a chunk at a time and searched where they lie.

    A position is a byte of the file. What was read stays until ``forget`` drops it.
    """

    def __init__(self, data: FileContents, first: int) -> None:
        """Start at ``first``; nothing is read yet."""
        self.data, self.first = data, first
        self.buffer = bytearray()
        self.has_sections = False  # a CDATA section was read: the tags it may hold are not tags

    def read_more(self) -> bool:
        """Read the next chunk; False at the end of the file. A chunk the search cannot read stops it."""
        position = self.first + len(self.buffer)
        chunk = self.data[position : position + CHUNK_BYTES]
        if not chunk:
            return False
        cut = bytes(self.buffer[-(MARK_BYTES - 1) :])  # where the end of the buffer cut a mark in two
        joint = cut + chunk[: MARK_BYTES - 1]
        if _has_unread_mark(chunk, joint, len(cut)):
            raise NotPlain
        self.has_sections = self.has_sections or CDATA_START in chunk or CDATA_START in joint
        self.buffer += chunk
        return True

    def find(self, pattern: bytes, position: int) -> int:
        """Return the first ``pattern`` from ``position``, reading on until it is met; -1 when there is none."""
        while True:
            found = self.buffer.find(pattern, position - self.first)
            if found >= 0:
                return self.first + found
            position = max(position, self.first + len(self.buffer) - len(pattern) + 1)
            if not self.read_more():
                return -1

    def find_before(self, pattern: bytes, position: int, end: int) -> int:
        """Return the first ``pattern`` between two positions already read; -1 when there is none."""
        found = self.buffer.find(pattern, position - self.first, end - self.first)
        return self.first + found if found >= 0 else -1

    def has_match(self, pattern: bytes, position: int, end: int) -> bool:
        """Tell whether the regular expression ``pattern`` is met between two positions already read."""
        return re.compile(pattern).search(self.buffer, position - self.first, end - self.first) is not None

    def last_before(self, pattern: bytes, first: int, position: int) -> int:
        """Return the last ``pattern`` between two positions already read; -1 when there is none."""
        found = self.buffer.rfind(pattern, first - self.first, position - self.first)
        return self.first + found if found >= 0 else -1

    def is_at(self, pattern: bytes, position: int) -> bool:
        """Tell whether the tag at ``position`` starts with ``pattern``."""
        self.find(b">", position)  # the tag is read to its end
        return self.buffer.startswith(pattern, position - self.first)

    def start_tag(self, position: int) -> tuple[bytes, bool, int]:
        """Read the start tag at ``position``: its name, whether it closes itself, the byte after."""
        self.find(b">", position)
        found = START_TAG.match(self.buffer, position - self.first)
        if found is None:
            raise NotPlain
        return found.group(1), bool(found.group(3)), self.first + found.end()

    def between(self, first: int, end: int) -> bytes:
        """Return the bytes between two positions already read."""
        return bytes(self.buffer[first - self.first : end - self.first])

    def byte_at(self, position: int) -> int:
        """Return one byte already read."""
        return self.buffer[position - self.first]

    def end_of_read(self) -> int:
        """Return the position after the last byte read."""
        return self.first + len(self.buffer)

    def forget(self, position: int) -> None:
        """Drop what lies before ``position``, once that is a chunk or more."""
        if position - self.first >= CHUNK_BYTES:
            del self.buffer[: position - self.first]
            self.first = position


def _has_unread_mark(chunk: bytes, joint: bytes, cut_length: int) -> bool:
    """Tell whether a chunk, or its joint with the chunk before, holds what the search does not read.

    ``joint``: the last ``cut_length`` bytes read before the chunk, then its first ones.
    """
    if any(pattern in chunk or pattern in joint for pattern in NOT_READ):
        return True
    return _has_other_opening(joint, decided_before=cut_length) or _has_other_opening(chunk, len(chunk))


def _has_other_opening(data: bytes, decided_before: int) -> bool:
    """Tell whether a ``<!`` of ``data`` opens something other than a CDATA section.

    Only those that start before ``decided_before`` are judged. One cut by the end of ``data`` is left
    to the next chunk, which meets it again.
    """
    for found in NOT_A_SECTION.finditer(data):
        if found.start() >= decided_before:
            return False
        if found.start() + MARK_BYTES <= len(data):
            return True
    return False
