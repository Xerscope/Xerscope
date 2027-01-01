"""The index of a P6 XML export made by parsing every tag: for a file the byte search does not read."""

from __future__ import annotations

from xml.parsers import expat

from ..parser import XerError
from .disk import DiskFile, unreadable_file_error
from .listing import LISTED_FIELDS, PmxmlIndex, XmlBaseline, XmlProject, listed_baseline, listed_project

PARSE_CHUNK_BYTES = 1 << 24  # the file goes to the parser 16 MB at a time: what it holds besides the file


def index_by_parsing(data: bytes | DiskFile, source: str) -> PmxmlIndex:
    """Return the index of a P6 XML export, from one pass through every tag of the file."""
    parser = expat.ParserCreate(namespace_separator="}")
    index_pass = _IndexPass(parser, source)
    parser.StartElementHandler = index_pass.start_element
    parser.EndElementHandler = index_pass.end_element
    parser.StartDoctypeDeclHandler = index_pass.refuse_doctype
    try:
        _feed(parser, data)
    except XerError:  # a refusal of the handlers, a ValueError itself: kept as it reads
        raise
    except (expat.ExpatError, LookupError, ValueError) as error:  # the last two: an encoding Python cannot read
        raise XerError(f"{source}: not a readable P6 XML file ({error})") from error
    except OSError as error:
        raise unreadable_file_error(source, error) from error
    return index_pass.index()


def _feed(parser: expat.XMLParserType, data: bytes | DiskFile) -> None:
    """Give the whole file to the parser, ``PARSE_CHUNK_BYTES`` at a time, and end it."""
    for first_byte in range(0, len(data), PARSE_CHUNK_BYTES):
        parser.Parse(data[first_byte : first_byte + PARSE_CHUNK_BYTES], False)
    parser.Parse(b"", True)


class _IndexPass:
    """The handlers of the pass ``index_by_parsing`` makes.

    ``depth`` counts the elements open around a tag: 0 for the root element, 1 for a project, a
    baseline, a calendar or a resource of the file, 2 for a field or an activity of a project.

    The parser gives the byte where a tag starts, not where it ends: a span is closed by the next
    tag that opens or closes after its element.
    """

    def __init__(self, parser: expat.XMLParserType, source: str) -> None:
        """Start before the root element; ``parser`` is asked where each tag lies."""
        self.parser = parser
        self.source = source
        self.depth = 0
        self.namespace = ""  # "uri}", as the parser writes it before a tag
        self.head_end = -1
        self.tail_start = -1
        self.baselines: list[XmlBaseline] = []
        self.baseline_spans: dict[str, tuple[int, int]] = {}
        self.shared_spans: list[tuple[int, int]] = []
        self.projects: list[XmlProject] = []
        self.calendar_depth = 0  # depth of the calendar being read, 0 outside any
        self.span_starts: dict[int, int] = {}  # by depth: first byte of the element whose span is kept
        self.closing_spans: list[tuple[str, int]] = []  # (what it is, first byte) of spans the next tag ends
        self.project_tag = ""  # Project or BaselineProject while one is read, blank outside
        self.fields: dict[str, str] = {}  # of the project or baseline being read
        self.activities = 0
        self.field = ""  # the listed field being read, blank outside any
        self.text_pieces: list[str] = []  # its text, as the parser hands it over

    def index(self) -> PmxmlIndex:
        """Return what the pass kept of the file."""
        return PmxmlIndex(
            namespace="{" + self.namespace if self.namespace else "",
            head_end=self.head_end,
            tail_start=self.tail_start,
            baselines=self.baselines,
            baseline_spans=self.baseline_spans,
            shared_spans=self.shared_spans,
            projects=self.projects,
        )

    def local_name(self, name: str) -> str:
        """Return a tag without the namespace of the root element."""
        return name.removeprefix(self.namespace)

    def start_element(self, name: str, attributes: dict) -> None:
        """Take a start tag; deep in an activity only a calendar, or the end of a span, matters."""
        if self.depth == 0:  # the root element: its namespace is the one every tag is read in
            self.namespace = name.split("}")[0] + "}" if "}" in name else ""
        matters = self.depth < 3 or self.closing_spans or self.local_name(name) == "Calendar"
        if matters:
            self._open(self.local_name(name), self.parser.CurrentByteIndex)
        self.depth += 1

    def end_element(self, name: str) -> None:
        """Take an end tag."""
        self.depth -= 1
        matters = self.depth < 3 or self.closing_spans or self.depth == self.calendar_depth
        if matters:
            self._close(self.local_name(name), self.parser.CurrentByteIndex)

    def refuse_doctype(self, *_declaration: object) -> None:
        """Refuse a DOCTYPE: without one the file declares no entity, whatever Expat would expand.

        P6 writes none.
        """
        raise XerError(f"{self.source}: not a P6 XML export (it declares a DOCTYPE)")

    def _open(self, tag: str, position: int) -> None:
        """Act on a tag that opens at ``position``, ``self.depth`` elements around it."""
        self._end_closing_spans(position)
        if self.depth == 0:
            self._check_root(tag)
        elif self.depth == 1 and self.head_end < 0:
            self.head_end = position
        self._keep_span_start(tag, position)
        if self.depth == 1 and tag in ("Project", "BaselineProject"):
            self.project_tag = tag
        elif self.depth == 2 and self.project_tag:
            self._open_project_child(tag)

    def _check_root(self, tag: str) -> None:
        """Raise ``XerError`` when the root element is not that of a P6 XML export."""
        if tag != "APIBusinessObjects":
            raise XerError(f"{self.source}: not a P6 XML export (root element {tag})")

    def _keep_span_start(self, tag: str, position: int) -> None:
        """Note where a calendar not inside another, a baseline or a resource of the file starts."""
        is_outer_calendar = tag == "Calendar" and not self.calendar_depth
        if is_outer_calendar:
            self.calendar_depth = self.depth
        if is_outer_calendar or (self.depth == 1 and tag in ("BaselineProject", "Resource")):
            self.span_starts[self.depth] = position

    def _open_project_child(self, tag: str) -> None:
        """Count an activity of a project or baseline, or start reading a listed field, its first only."""
        if tag == "Activity":
            self.activities += 1
        elif tag in LISTED_FIELDS and tag not in self.fields:
            self.field = tag
            self.parser.CharacterDataHandler = self.text_pieces.append

    def _close(self, tag: str, position: int) -> None:
        """Act on the tag at ``position`` that closes an element, ``self.depth`` elements around it."""
        self._end_closing_spans(position)
        if self.depth == 0:
            self._close_root(position)
        elif self.depth == 2 and self.field:
            self._close_field()
        elif self.depth == 1 and self.project_tag:
            self._close_project()
        if self.depth == self.calendar_depth:
            self.calendar_depth = 0
        if self.depth in self.span_starts:
            self.closing_spans.append((tag, self.span_starts.pop(self.depth)))

    def _close_root(self, position: int) -> None:
        """Note where the end tag of the root element starts."""
        self.tail_start = position
        if self.head_end < 0:  # a root element without a child
            self.head_end = position

    def _close_field(self) -> None:
        """Keep the text of the listed field just read."""
        self.parser.CharacterDataHandler = None
        self.fields[self.field] = "".join(self.text_pieces).strip()
        self.field = ""
        self.text_pieces.clear()

    def _close_project(self) -> None:
        """List the project or baseline just read, and forget its fields."""
        if self.project_tag == "BaselineProject":
            self.baselines.append(listed_baseline(self.fields, self.activities))
        else:
            self.projects.append(listed_project(self.fields))
        self.project_tag = ""
        self.fields = {}
        self.activities = 0

    def _end_closing_spans(self, position: int) -> None:
        """End at ``position`` the spans of the elements closed just before it."""
        for tag, first_byte in self.closing_spans:
            if tag == "BaselineProject":  # two baselines of one id: the first is the one read, as it was listed
                self.baseline_spans.setdefault(self.baselines[-1].object_id, (first_byte, position))
            else:
                self.shared_spans.append((first_byte, position))
        self.closing_spans.clear()
