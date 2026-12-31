"""What an XLSX file would take in memory, counted before a spreadsheet reader opens it.

The reader fills every cell between the corners a sheet names, and copies a shared text into each cell that
points to it: a file of a few kB can ask for gigabytes, and an allocation that fails ends the whole process.
So the XML parts are read here first, as a stream, and only the parts counted are handed on.
"""

from __future__ import annotations

import itertools
import lzma
import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from xml.parsers import expat  # nosec B407 - a DOCTYPE is refused (_refuse_doctype): no entity to expand

from .columns import DaluxError

# what a damaged archive raises, by its compression, and what expat raises on an encoding it does not read
UNREADABLE = (
    zipfile.BadZipFile,
    zlib.error,
    lzma.LZMAError,
    OSError,
    EOFError,
    RuntimeError,  # an encrypted part; NotImplementedError, a compression zipfile does not have, is one too
    LookupError,
    ValueError,
)
MAX_UNPACKED_BYTES = 500_000_000  # an XLSX is a zip: what it unpacks to is bounded before it is read
MAX_CELLS = 5_000_000  # every sheet together: 100,000 items of 50 columns
# Every XML element of every part together: each costs a call while it is counted. An ordinary cell is three or
# four (c, is, t; c, v and its shared si, t), so this leaves the cell bound the one that is met.
MAX_ELEMENTS = 4 * MAX_CELLS
# Characters of text in the parts, and shown by the cells through shared texts. A character costs up to 8 bytes
# while the file is read (measured), so 50 million are about 0.5 GB of the app's 2 GB. The digits of numbers
# count; the blanks that indent the XML, outside every value, do not.
MAX_TEXT_CHARS = 50_000_000
_REFERENCE = re.compile(r"([A-Z]{1,3})([0-9]{1,7})")  # XFD1048576 is the last cell of a sheet
_NUMBER = re.compile(r"[0-9]{1,7}")
_XML_BLANKS = " \t\r\n"
_VALUE_TAGS = ("t", "v")  # the elements whose blanks are text of a cell


class _Part:
    """The cells and the texts of one XML part, counted while expat reads it.

    A row or a cell without a reference stands after the ones before it: each is counted one further, so
    ``cells`` is never below what the reader fills.
    """

    def __init__(self, elements: Iterator[int]) -> None:
        self.elements = elements  # the elements opened before, in this part and the parts before it
        self.last_row = self.unnumbered_rows = 0
        self.last_column = self.unnumbered_cells = self.widest_unnumbered = 0
        self.characters = 0  # every character of text in the part, indentation apart
        self.open_values = 0  # how many of the _VALUE_TAGS are open
        self.text_lengths: list[int] = []  # of the shared texts, in their order
        self.text_uses: Counter[int] = Counter()  # index of a shared text -> cells that show it
        self.is_shared_text = False
        self.value: list[str] | None = None  # the pieces of the value being read

    @property
    def cells(self) -> int:
        """The cells between A1 and the furthest corner."""
        return (self.last_row + self.unnumbered_rows) * (self.last_column + self.widest_unnumbered)

    def start(self, tag: str, attributes: dict[str, str]) -> None:
        """Count an element, and a row, a cell or a shared text that opens."""
        self._count_element()
        name = tag.rpartition(":")[2]
        self.open_values += name in _VALUE_TAGS  # True counts as one
        if name == "row":
            self._row(attributes.get("r"))
        elif name == "c":
            self._cell(attributes.get("r"))
            self.is_shared_text = attributes.get("t") == "s"
        elif name == "si":
            self.text_lengths.append(0)
        elif name == "v" and self.is_shared_text:
            self.value = []

    def _count_element(self) -> None:
        """Refuse the element past ``MAX_ELEMENTS``."""
        if next(self.elements) >= MAX_ELEMENTS:
            raise DaluxError(f"the file has more than {MAX_ELEMENTS:,} XML elements")

    def _row(self, number: str | None) -> None:
        self.unnumbered_cells = 0
        if number is None:
            self.unnumbered_rows += 1
        elif _NUMBER.fullmatch(number):
            self.last_row = max(self.last_row, int(number))
        else:
            raise DaluxError(f"not a readable XLSX file (row {number[:20]!r})")

    def _cell(self, reference: str | None) -> None:
        if reference is None:
            self.unnumbered_cells += 1
            self.widest_unnumbered = max(self.widest_unnumbered, self.unnumbered_cells)
            return
        found = _REFERENCE.fullmatch(reference)
        if found is None:
            raise DaluxError(f"not a readable XLSX file (cell {reference[:20]!r})")
        self.last_row = max(self.last_row, int(found[2]))
        self.last_column = max(self.last_column, _column_number(found[1]))

    def end(self, tag: str) -> None:
        """Close a value, and count the use of a shared text once its index is read."""
        name = tag.rpartition(":")[2]
        self.open_values -= name in _VALUE_TAGS
        if name == "v" and self.value is not None:
            index = "".join(self.value).strip()
            self.value = None
            if not _NUMBER.fullmatch(index):
                raise DaluxError(f"not a readable XLSX file (shared text {index[:20]!r})")
            self.text_uses[int(index)] += 1

    def text(self, characters: str) -> None:
        """Take a piece of text: of an index, of a shared text, or of a cell that holds its own."""
        if not self.open_values and not characters.strip(_XML_BLANKS):
            return  # indentation between two elements
        self.characters += len(characters)
        if self.value is not None:
            self.value.append(characters)
        elif self.text_lengths:
            self.text_lengths[-1] += len(characters)


def _column_number(letters: str) -> int:
    """Return the number of a column named in letters: A is 1, XFD 16,384."""
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number


def _refuse_doctype(*_declaration: object) -> None:
    raise DaluxError("not a readable XLSX file (it declares a DOCTYPE)")


def _counted(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, elements: Iterator[int]) -> _Part | None:
    """Return the counts of one entry, None when it is no well-formed XML (a picture)."""
    part = _Part(elements)
    parser = expat.ParserCreate()
    parser.StartElementHandler, parser.EndElementHandler = part.start, part.end
    parser.CharacterDataHandler = part.text
    parser.StartDoctypeDeclHandler = _refuse_doctype
    try:
        with archive.open(entry) as content:
            parser.ParseFile(content)
    except expat.ExpatError:
        return None
    return part


def check_read(cells: int, characters: int) -> None:
    """Refuse more than ``MAX_CELLS`` cells or ``MAX_TEXT_CHARS`` characters of text."""
    if cells > MAX_CELLS:
        raise DaluxError(f"the sheets have more than {MAX_CELLS:,} cells")
    if characters > MAX_TEXT_CHARS:
        raise DaluxError(f"the sheets hold more than {MAX_TEXT_CHARS:,} characters")


def _check_size(parts: list[_Part]) -> None:
    """Refuse parts that would fill too many cells or hold too much text, shared or not."""
    check_read(sum(part.cells for part in parts), sum(part.characters for part in parts))
    uses = sum((part.text_uses for part in parts), Counter())
    lengths = [part.text_lengths for part in parts if part.text_lengths]
    shown = sum(uses[i] * length for texts in lengths for i, length in enumerate(texts))
    if shown > MAX_TEXT_CHARS:
        raise DaluxError(f"the cells show more than {MAX_TEXT_CHARS:,} characters")


def _check_entries(archive: zipfile.ZipFile) -> None:
    """Refuse an archive that unpacks past ``MAX_UNPACKED_BYTES``, or with an entry that fails its checksum."""
    unpacked = sum(entry.file_size for entry in archive.infolist())
    if unpacked > MAX_UNPACKED_BYTES:
        raise DaluxError(f"unpacks to {unpacked:,} bytes, more than {MAX_UNPACKED_BYTES:,}")
    # reads every entry up to its stated size: an entry that lies about it fails its checksum
    if damaged := archive.testzip():
        raise DaluxError(f"damaged XLSX file ({damaged})")


def _checked_copy(archive: zipfile.ZipFile) -> BytesIO:
    """Return a workbook that holds the XML parts of ``archive``, each counted, and nothing else."""
    elements = itertools.count()
    counted = [(entry, _counted(archive, entry, elements)) for entry in archive.infolist()]
    _check_size([part for _, part in counted if part is not None])
    copy = BytesIO()
    with zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as checked:
        for entry in (entry for entry, part in counted if part is not None):
            checked.writestr(entry.filename, archive.read(entry))
    copy.seek(0)
    return copy


def checked_workbook(file: Path | BytesIO) -> BytesIO:
    """Return the workbook of ``file`` once its size in memory is known to be bounded; ``DaluxError`` otherwise."""
    try:
        with zipfile.ZipFile(file) as archive:
            _check_entries(archive)
            return _checked_copy(archive)
    except DaluxError:  # a ValueError too, whose message already says why
        raise
    except UNREADABLE as error:
        raise DaluxError(f"not a readable XLSX file ({error})") from None
