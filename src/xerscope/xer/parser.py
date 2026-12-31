"""Low-level XER reader: bytes -> {TABLE: DataFrame of strings}.

XER layout (P6 export, tab separated, usually CRLF):

    ERMHDR  <version>  <export date>  ...   header line
    %T      TABLE_NAME                       table start
    %F      col1  col2  ...                  field names
    %R      v1    v2    ...                  one row
    %E                                       end of file

Everything stays a string here. Typing and business rules live in model.py,
so this layer never has to change when the analysis does.

The text is read line by line, in one pass, as a state machine on the line tag: the file is
never split into a list of lines, each row goes straight into its table's cell array (padded
or cut to the %F width as it is appended) and a table's DataFrame is built as soon as its
block ends. Equal cell values of one table share one string object, so the many repeated
codes, ids and dates of an export cost their text once. Peak memory stays a small multiple
of the file size (tests/test_audit_edges_xer.py measures it).
"""

from __future__ import annotations

import codecs
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

# P6 writes the Windows ANSI code page; newer exports may be UTF-8.
ENCODINGS = ("utf-8-sig", "cp1252")
# Byte order marks of the wide encodings: P6 never writes them, an editor may (longest first).
WIDE_BOMS = (
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)
# Cells the tables of a file may take beyond the ones their text holds: rows shorter than the %F line are
# padded, so a long %F line over many short rows would ask for gigabytes from a small file.
MAX_PADDED_CELLS = 20_000_000
INTERNED_PER_TABLE = 1 << 16  # distinct cell values shared per table before interning stops adding


# what each lossy encoding of ``decode_xer`` says of the file
LOSSY = {
    "utf-8 (lossy)": "not valid UTF-8 after its byte order mark",
    "cp1252 (lossy)": "neither UTF-8 nor Windows-1252",
}

Columns = Collection[str] | None  # columns to keep from a table, None for all


class XerError(ValueError):
    """Raised when a file is not a usable XER export."""


@dataclass
class RawXer:
    tables: dict[str, pd.DataFrame]
    source: str = ""
    version: str | None = None
    export_date: str | None = None
    encoding: str = ""
    warnings: list[str] = field(default_factory=list)
    header: list[str] = field(default_factory=list)  # ERMHDR fields after the tag
    ended: bool = True  # the %E line was read; False for a file cut short (build_snapshot refuses it)
    from_xml: bool = False  # tables read from a P6 XML export, which has no SCHEDOPTIONS

    def table(self, name: str) -> pd.DataFrame:
        """Return a table, or an empty frame if the export does not contain it."""
        return self.tables.get(name, pd.DataFrame())


def decode_xer(data: bytes) -> tuple[str, str]:
    """The text of an XER file and the encoding that read it.

    A UTF-16 or UTF-32 byte order mark is honoured (``XerError`` names the encoding when the
    bytes do not decode as it); a UTF-8 one too, the bytes that do not decode replaced. Without a
    mark: UTF-8, then cp1252, which decodes any byte sequence.
    """
    for bom, encoding in WIDE_BOMS:
        if data.startswith(bom):
            try:
                return data.decode(encoding), encoding
            except UnicodeDecodeError as exc:
                raise XerError(
                    f"file starts with a {encoding.upper()} byte order mark but does not decode as it"
                ) from exc
    if data.startswith(codecs.BOM_UTF8):
        return _decode_marked_utf8(data)
    for encoding in ENCODINGS:
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", errors="replace"), "cp1252 (lossy)"


def _decode_marked_utf8(data: bytes) -> tuple[str, str]:
    """The text of a file that starts with a UTF-8 byte order mark, which says what it is."""
    try:
        return data.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:  # cp1252 would garble every accent and hide the ERMHDR tag
        return data.decode("utf-8-sig", errors="replace"), "utf-8 (lossy)"


class _Rows:
    """The rows of one table block in a 2-D cell array, padded with "" to the table's width.

    ``capacity`` is the count of %R lines ahead in the block (an upper bound, counted on the
    text), so the array is allocated once; it doubles if the count was short.
    """

    def __init__(self, width: int, capacity: int):
        self.width = width
        self.count = 0
        self.cells = self._blank(max(capacity, 1))

    def _blank(self, rows: int) -> np.ndarray:
        cells = np.empty((rows, self.width), dtype=object)
        cells.fill("")
        return cells

    def add(self, values: list[str]) -> None:
        if self.count == len(self.cells):
            bigger = self._blank(2 * len(self.cells))
            bigger[: self.count] = self.cells
            self.cells = bigger
        if values:
            self.cells[self.count, : len(values)] = values
        self.count += 1

    def frame(self, names: list[str]) -> pd.DataFrame:
        return pd.DataFrame(self.cells[: self.count], columns=names, dtype=object, copy=False)


class _Table:
    """One %T table while the file is read: its columns, the block being read, the blocks done."""

    def __init__(self, name: str, wanted: Columns, where: str):
        self.name = name
        self.where = where  # the file, for error messages
        self.wanted = wanted  # columns to keep (keep=), None for all
        self.names: list[str] | None = None  # the table's columns (the kept ones), from its first %F line
        self.declared: list[str] | None = None  # every column of that %F line
        self.picked: list[int] | None = None  # positions in a %R line of the kept columns
        self.rows: _Rows | None = None  # the block being read
        self.frames: list[pd.DataFrame] = []  # the blocks read before it
        self.seen: dict[str, str] = {}  # one object per distinct cell value
        self.notes: list[str] = []
        self.long_rows = 0  # rows with non-blank fields beyond the %F width
        self.first_long_row = 0  # the position of the first one among the table's rows, from 1
        self.unlabelled = 0  # rows read before the table's %F line
        self.passed_over = 0  # lines of the block that start with no tag
        self.ignoring = False  # rows under a %F line that contradicts the table's columns

    def fields(self, names: list[str], capacity: int) -> None:
        """A %F line: the table's columns when it has none yet, else it must repeat them.

        Blank names at the end of the line (tabs an editor left after the last column) name no column and
        are dropped; a blank or repeated name before the last column is refused, as it would shift them.
        ``capacity`` sizes the block the first %F line opens; a later line does not use it.
        """
        names = [name.strip() for name in names]
        while names and not names[-1]:
            names.pop()
        twice = sorted(name for name, count in Counter(names).items() if count > 1)
        if twice:  # P6 names each column once; a second one would shadow the first (#133)
            raise XerError(f"{self.where}: table {self.name} names column {twice[0]} twice")
        if self.declared is None:
            self._declare(names)
            self.open(capacity)
        elif names != self.declared:
            self.ignoring = True
            self.notes.append(
                f"table {self.name}: a %F line with other columns than its first one; the rows under it are ignored"
            )

    def _declare(self, names: list[str]) -> None:
        """The table's columns, from its first %F line: all of them, or those ``keep`` asks for."""
        self.declared = names
        if self.wanted is None:
            self.picked, self.names = None, names
            return
        # a %R line starts with its tag: the column at index i of the %F line is at i + 1 of the row
        self.picked = [index + 1 for index, name in enumerate(names) if name in self.wanted]
        self.names = [names[position - 1] for position in self.picked]

    def open(self, capacity: int) -> None:
        """Start a block: the rows read so far go to ``frames``."""
        self.close()
        self.ignoring = False
        if self.names is not None:
            self.rows = _Rows(len(self.names), capacity)

    def close(self) -> None:
        """End the block being read: its frame joins ``frames`` (an empty block only as the first)."""
        if self.rows is not None:
            if self.rows.count or not self.frames:
                self.frames.append(self.rows.frame(self.names or []))
            self.rows = None

    def add(self, parts: list[str]) -> None:
        """A %R line, split on tabs (``parts[0]`` is the tag)."""
        if self.ignoring:
            return
        if self.rows is None:
            self.unlabelled += 1
            return
        values = self._values(parts, self.rows)
        seen = self.seen
        intern = seen.setdefault if len(seen) < INTERNED_PER_TABLE else seen.get
        self.rows.add([intern(value, value) for value in values])

    def _values(self, parts: list[str], rows: _Rows) -> list[str]:
        """The fields of a %R line for the table's columns: a short row is padded by the block, a long
        one cut to the width of ``rows`` and counted when what is cut is not blank."""
        if self.picked is not None:
            return [parts[position] if position < len(parts) else "" for position in self.picked]
        values = parts[1:]
        if len(values) <= rows.width:
            return values
        if any(value.strip() for value in values[rows.width :]):
            self._count_long_row(rows.count)
        return values[: rows.width]

    def _count_long_row(self, rows_before: int) -> None:
        """Count the %R line being read as too long, and note where the first one is, ``rows_before`` in its block."""
        if not self.long_rows:
            self.first_long_row = sum(len(frame) for frame in self.frames) + rows_before + 1
        self.long_rows += 1

    def _line_warnings(self) -> list[str]:
        """What was done to lines of the table that are no whole row, one note per kind."""
        notes = []
        if self.unlabelled:
            notes.append(f"table {self.name}: {self.unlabelled} row(s) before its %F line; skipped")
        if self.long_rows:
            # Trailing empty fields are sometimes dropped by exporters: pad, never shift.
            # Extra non-empty fields mean a broken row (a tab inside a value): keep the
            # declared columns, but say so.
            notes.append(
                f"table {self.name}: {self.long_rows} row(s) with more fields than its %F line, the first being "
                f"row {self.first_long_row}; extra fields dropped, and the values of such a row may be one column late"
            )
        if self.passed_over:
            notes.append(
                f"table {self.name}: {self.passed_over} line(s) without a %R tag passed over; "
                "a line break inside a value cuts its row"
            )
        return notes

    def finish(self, warnings: list[str]) -> pd.DataFrame | None:
        """The table's frame, or None (and a warning) when it never had a usable %F line."""
        self.close()
        self.seen = {}
        if not self.names:
            warnings.append(f"table {self.name} has rows but no %F field line; skipped")
            return None
        warnings.extend(self.notes)
        warnings.extend(self._line_warnings())
        if len(self.frames) == 1:
            return self.frames[0]
        return pd.concat(self.frames, ignore_index=True)


class _Reader:
    """The state machine over the lines of one file: current table, skipped table, header."""

    def __init__(self, text: str, keep: Mapping[str, Columns] | None, source: str = ""):
        self.text = text
        self.keep = keep
        self.where = source or "input"
        self.ended = False  # the %E line was read
        self.tables: dict[str, _Table] = {}  # in order of first appearance
        self.current: _Table | None = None
        self.skipping = False  # inside a table left out by ``keep``
        self.header: list[str] | None = None
        self.orphans = 0  # %R rows outside any named %T table
        self.stray = 0  # lines with no tag outside any named %T table
        self.padded = 0  # cells of the tables beyond the ones their text holds

    def run(self) -> None:
        text, length = self.text, len(self.text)
        pos = 0
        # split on "\n" only: task names may contain characters that splitlines() treats
        # as line breaks (\x0b, \x1c, ...), and calendar blobs contain lone "\r".
        while pos < length:
            end = text.find("\n", pos)
            if end < 0:
                end = length
            line = text[pos:end].rstrip("\r")
            pos = end + 1
            if line.rstrip(" \t") == "%E":  # an editor may leave a tab or a space after the end tag
                self.ended = True
                break
            if line:
                self.line(line, pos)

    def line(self, line: str, next_line: int) -> None:
        """One line by its tag (the text before the first tab); a line with another tag is passed over,
        and counted when its table is read."""
        if self.skipping and line.startswith("%R"):
            return  # the rows of a table left out by ``keep`` are not split
        parts = line.split("\t")
        tag = parts[0]
        if tag == "%R":
            self.row(parts)
        elif tag == "%T":
            self.table(parts, next_line)
        elif tag == "%F" and self.current is not None:
            self.field_line(parts, next_line)
        elif tag == "ERMHDR":
            self.header = parts[1:]
        elif tag != "%F" and line.strip():
            self.count_passed_over()

    def field_line(self, parts: list[str], next_line: int) -> None:
        """A %F line of the current table, its block sized when it is the table's first one."""
        capacity = 0
        if self.current.declared is None:  # counted once a table: each count reads the rest of its block
            capacity = self.rows_ahead(next_line)
            self.check_padding(len(parts) - 1, capacity, next_line)
        self.current.fields(parts[1:], capacity)

    def count_passed_over(self) -> None:
        """What is left of a row cut by a line break inside a value; a rest that itself starts with a
        tag reads as that tag's line and is not seen."""
        if self.current is not None:
            self.current.passed_over += 1
        elif not self.skipping:
            self.stray += 1

    def row(self, parts: list[str]) -> None:
        if self.current is None:
            self.orphans += 1
        else:
            self.current.add(parts)

    def table(self, parts: list[str], pos: int) -> None:
        name = parts[1].strip() if len(parts) > 1 else None
        self.skipping = bool(name) and self.keep is not None and name not in self.keep
        if self.skipping or not name:
            self.current = None
            return
        if name in self.tables:  # P6 writes each table once; a second block would join the first's rows (#133)
            raise XerError(f"{self.where}: table {name} appears twice")
        table = self.tables[name] = _Table(name, self.keep.get(name) if self.keep is not None else None, self.where)
        self.current = table

    def rows_ahead(self, pos: int) -> int:
        """Upper bound of the %R lines between ``pos`` and the next %T line (sizes a block's array)."""
        return self.text.count("\n%R", pos - 1, self.block_end(pos))

    def block_end(self, pos: int) -> int:
        """Where the block read at ``pos`` ends: the next %T line, or the end of the file."""
        stop = self.text.find("\n%T", pos)
        return len(self.text) if stop < 0 else stop

    def check_padding(self, width: int, capacity: int, pos: int) -> None:
        """Refuse the file when its short rows would be padded with more than ``MAX_PADDED_CELLS`` cells."""
        written = self.block_end(pos) - pos  # a cell is a tab at least: never more cells than characters
        self.padded += max(0, width * capacity - written)
        if self.padded > MAX_PADDED_CELLS:
            name = self.current.name if self.current else ""
            raise XerError(f"{self.where}: table {name} names {width} columns over {capacity} rows that hold few")

    def _outside_table_warnings(self) -> list[str]:
        """What was skipped outside any named table."""
        warnings = []
        if self.orphans:
            warnings.append(f"{self.orphans} %R row(s) outside any named %T table; skipped")
        if self.stray:
            warnings.append(f"{self.stray} line(s) outside any named %T table passed over")
        return warnings

    def result(self, source: str, encoding: str) -> RawXer:
        if self.header is None and not self.tables:
            raise XerError(f"{source or 'input'}: not an XER file (no ERMHDR header, no tables)")
        warnings = self._outside_table_warnings()
        if encoding in LOSSY:
            warnings.append(f"{LOSSY[encoding]}: undecodable bytes replaced, names may be garbled")
        tables: dict[str, pd.DataFrame] = {}
        for name, table in self.tables.items():
            frame = table.finish(warnings)
            if frame is not None:
                tables[name] = frame
        header = self.header or []
        version = header[0] if len(header) > 0 else None
        export_date = header[1] if len(header) > 1 else None
        return RawXer(tables, source, version, export_date, encoding, warnings, header, self.ended)


def parse_text(text: str, source: str = "", encoding: str = "", keep: Mapping[str, Columns] | None = None) -> RawXer:
    """Every table of the file, or only the tables named in ``keep``, each with the listed
    columns (``None``: all of them). Rows of the other tables are not split."""
    reader = _Reader(text, keep, source)
    reader.run()
    return reader.result(source, encoding)


def parse_bytes(data: bytes, source: str = "", keep: Mapping[str, Columns] | None = None) -> RawXer:
    text, encoding = decode_xer(data)
    return parse_text(text, source=source, encoding=encoding, keep=keep)


def read_xer(path: str | Path, keep: Mapping[str, Columns] | None = None) -> RawXer:
    path = Path(path)
    return parse_bytes(path.read_bytes(), source=path.name, keep=keep)
