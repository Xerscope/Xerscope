"""Read an XER file: which tables it holds, with which columns and rows, every value still text.

An XER export is a text file, tab separated, usually with CRLF line ends. The first field of a line says what
the line is (its tag)::

    ERMHDR  <version>  <export date>  ...   header line
    %T      TABLE_NAME                       table start
    %F      col1  col2  ...                  field names
    %R      v1    v2    ...                  one row
    %E                                       end of file

Worked example. These lines, tabs between the fields::

    ERMHDR  23.12  2026-03-02
    %T      TASK
    %F      task_id  task_code  task_name
    %R      1        A1000      Excavate
    %R      2        A1010
    %R      3        A1020      Pour slab   extra
    %E

give version "23.12", export date "2026-03-02" and one table, TASK, of 3 rows and 3 columns. Row 2 is shorter
than the %F line: its task_name is "". Row 3 has a fourth field: it is dropped, and a warning says "1 row(s)
with more fields than its %F line, the first being row 3".

Typing and business rules live in model/, so this layer never has to change when the analysis does.

Read in this order: ``parse_text`` (what comes out), then ``_Reader`` (one line at a time, by its tag), then
``_Table`` (what one table does with its %F and %R lines) and ``_Rows`` (where its cells are kept).

The file is read in one pass and never split into a list of lines. Each row goes straight into its table's
array of cells, and the table's DataFrame is built over that array at the end. Equal cell values of one table
share one string object, so the many repeated codes, ids and dates of an export cost their text once. Peak
memory stays a small multiple of the file size (tests/test_audit_edges_xer.py measures it).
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
    """The tables of one file as it writes them, all text, and what was said while reading it."""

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


def read_xer(path: str | Path, keep: Mapping[str, Columns] | None = None) -> RawXer:
    """Return the tables of the XER file at ``path``; ``keep`` as in ``parse_text``."""
    path = Path(path)
    return parse_bytes(path.read_bytes(), source=path.name, keep=keep)


def parse_bytes(data: bytes, source: str = "", keep: Mapping[str, Columns] | None = None) -> RawXer:
    """Return the tables of an XER file from its bytes; ``source`` is the file name the messages give."""
    text, encoding = decode_xer(data)
    return parse_text(text, source=source, encoding=encoding, keep=keep)


def decode_xer(data: bytes) -> tuple[str, str]:
    """Return the text of an XER file and the encoding that read it.

    A UTF-16 or UTF-32 byte order mark is honoured (``XerError`` names the encoding when the
    bytes do not decode as it); a UTF-8 one too, the bytes that do not decode replaced. Without a
    mark: UTF-8, then cp1252, and as a last resort cp1252 with the bytes it does not know replaced.
    """
    for mark, encoding in WIDE_BOMS:
        if data.startswith(mark):
            return _decode_wide(data, encoding)
    if data.startswith(codecs.BOM_UTF8):
        return _decode_marked_utf8(data)
    return _decode_unmarked(data)


def _decode_wide(data: bytes, encoding: str) -> tuple[str, str]:
    """Return the text of a file that starts with a UTF-16 or UTF-32 byte order mark, or refuse it."""
    try:
        return data.decode(encoding), encoding
    except UnicodeDecodeError as error:
        raise XerError(f"file starts with a {encoding.upper()} byte order mark but does not decode as it") from error


def _decode_marked_utf8(data: bytes) -> tuple[str, str]:
    """Return the text of a file that starts with a UTF-8 byte order mark, which says what it is."""
    try:
        return data.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:  # cp1252 would garble every accent and hide the ERMHDR tag
        return data.decode("utf-8-sig", errors="replace"), "utf-8 (lossy)"


def _decode_unmarked(data: bytes) -> tuple[str, str]:
    """Return the text of a file without a byte order mark, by the first of ``ENCODINGS`` that reads it."""
    for encoding in ENCODINGS:
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", errors="replace"), "cp1252 (lossy)"


def parse_text(text: str, source: str = "", encoding: str = "", keep: Mapping[str, Columns] | None = None) -> RawXer:
    """Return every table of the file, or only the tables named in ``keep``.

    ``keep`` gives for each table the columns to keep (``None``: all of them). The rows of the
    other tables are not split.
    """
    reader = _Reader(text, keep, source)
    reader.read_lines()
    return reader.result(source, encoding)


class _Reader:
    """Reads the lines of one file in order: which table is open, which is left out, the header."""

    def __init__(self, text: str, keep: Mapping[str, Columns] | None, source: str = ""):
        self.text = text
        self.keep = keep
        self.where = source or "input"
        self.ended = False  # the %E line was read
        self.tables: dict[str, _Table] = {}  # in order of first appearance
        self.current: _Table | None = None
        self.skipping = False  # inside a table left out by ``keep``
        self.header: list[str] | None = None
        self.orphan_rows = 0  # %R rows outside any named %T table
        self.stray_lines = 0  # lines with no tag outside any named %T table
        self.padded_cells = 0  # cells of the tables beyond the ones their text holds

    def read_lines(self) -> None:
        r"""Read the file line by line, up to the %E line.

        Lines are split on "\n" only: task names may contain characters that splitlines() treats
        as line breaks (\x0b, \x1c, ...), and calendar blobs contain lone "\r".
        """
        text, length = self.text, len(self.text)
        start = 0
        while start < length:
            end = text.find("\n", start)
            if end < 0:
                end = length
            line = text[start:end].rstrip("\r")
            start = end + 1
            if line.rstrip(" \t") == "%E":  # an editor may leave a tab or a space after the end tag
                self.ended = True
                break
            if line:
                self.read_line(line, start)

    def read_line(self, line: str, next_start: int) -> None:
        """Act on one line by its tag, the text before the first tab.

        A line with another tag is passed over, and counted. ``next_start``: where the next line
        starts in the text.
        """
        if self.skipping and line.startswith("%R"):
            return  # the rows of a table left out by ``keep`` are not split
        parts = line.split("\t")
        tag = parts[0]
        if tag == "%R":
            self.read_row(parts)
        elif tag == "%T":
            self.open_table(parts)
        elif tag == "%F":
            self.read_column_line(parts, next_start)
        elif tag == "ERMHDR":
            self.header = parts[1:]
        elif line.strip():
            self.count_passed_over()

    def read_row(self, parts: list[str]) -> None:
        """Give a %R line to the open table."""
        if self.current is None:
            self.orphan_rows += 1
        else:
            self.current.add_row(parts)

    def open_table(self, parts: list[str]) -> None:
        """Open the table a %T line names; no table is open after one without a name or left out."""
        name = parts[1].strip() if len(parts) > 1 else None
        self.skipping = bool(name) and self.keep is not None and name not in self.keep
        if self.skipping or not name:
            self.current = None
            return
        if name in self.tables:  # P6 writes each table once; a second block would join the first's rows (#133)
            raise XerError(f"{self.where}: table {name} appears twice")
        wanted_columns = self.keep.get(name) if self.keep is not None else None
        self.current = self.tables[name] = _Table(name, wanted_columns, self.where)

    def read_column_line(self, parts: list[str], next_start: int) -> None:
        """Give a %F line to the open table, with room for its rows when it is the first one."""
        if self.current is None:
            return
        capacity = 0
        if self.current.declared_columns is None:  # counted once a table: each count reads the rest of its block
            capacity = self.rows_ahead(next_start)
            self.refuse_excess_padding(len(parts) - 1, capacity, next_start)
        self.current.read_column_names(parts[1:], capacity)

    def rows_ahead(self, start: int) -> int:
        """Return an upper bound of the %R lines between ``start`` and the next %T line (sizes the cells)."""
        return self.text.count("\n%R", start - 1, self.block_end(start))

    def block_end(self, start: int) -> int:
        """Return where the block read at ``start`` ends: the next %T line, or the end of the file."""
        next_table = self.text.find("\n%T", start)
        return len(self.text) if next_table < 0 else next_table

    def refuse_excess_padding(self, column_count: int, row_count: int, start: int) -> None:
        """Raise ``XerError`` when padding the short rows would take more than ``MAX_PADDED_CELLS`` cells."""
        written = self.block_end(start) - start  # a cell is a tab at least: never more cells than characters
        self.padded_cells += max(0, column_count * row_count - written)
        if self.padded_cells > MAX_PADDED_CELLS:
            raise XerError(
                f"{self.where}: table {self.current.name} names {column_count} columns over {row_count} rows "
                "that hold few"
            )

    def count_passed_over(self) -> None:
        """Count a line without a known tag: what is left of a row cut by a line break inside a value.

        A rest that itself starts with a tag reads as that tag's line and is not seen.
        """
        if self.current is not None:
            self.current.passed_over += 1
        elif not self.skipping:
            self.stray_lines += 1

    def result(self, source: str, encoding: str) -> RawXer:
        """Return the file read: its tables, its header and the warnings; refuse what is no XER."""
        if self.header is None and not self.tables:
            raise XerError(f"{source or 'input'}: not an XER file (no ERMHDR header, no tables)")
        warnings = self._outside_table_warnings()
        if encoding in LOSSY:
            warnings.append(f"{LOSSY[encoding]}: undecodable bytes replaced, names may be garbled")
        tables = self._frames(warnings)
        header = self.header or []
        version = header[0] if len(header) > 0 else None
        export_date = header[1] if len(header) > 1 else None
        return RawXer(tables, source, version, export_date, encoding, warnings, header, self.ended)

    def _outside_table_warnings(self) -> list[str]:
        """Return what was skipped outside any named table."""
        warnings = []
        if self.orphan_rows:
            warnings.append(f"{self.orphan_rows} %R row(s) outside any named %T table; skipped")
        if self.stray_lines:
            warnings.append(f"{self.stray_lines} line(s) outside any named %T table passed over")
        return warnings

    def _frames(self, warnings: list[str]) -> dict[str, pd.DataFrame]:
        """Return the DataFrame of each table that has columns, adding each table's warnings."""
        frames = {}
        for name, table in self.tables.items():
            frame = table.finish(warnings)
            if frame is not None:
                frames[name] = frame
        return frames


class _Table:
    """One %T table while the file is read: its columns, its rows, what was done to them."""

    def __init__(self, name: str, wanted_columns: Columns, where: str):
        self.name = name
        self.where = where  # the file, for error messages
        self.wanted_columns = wanted_columns  # columns to keep (keep=), None for all
        self.columns: list[str] | None = None  # the table's columns (the kept ones), from its first %F line
        self.declared_columns: list[str] | None = None  # every column of that %F line
        self.kept_positions: list[int] | None = None  # positions in a %R line of the kept columns
        self.rows: _Rows | None = None  # None until the first %F line
        self.cell_values: dict[str, str] = {}  # one object per distinct cell value
        self.notes: list[str] = []
        self.long_rows = 0  # rows with non-blank fields beyond the %F width
        self.first_long_row = 0  # the position of the first one among the table's rows, from 1
        self.unlabelled_rows = 0  # rows read before the table's %F line
        self.passed_over = 0  # lines of the table that start with no tag
        self.ignoring = False  # rows under a %F line that contradicts the table's columns

    def read_column_names(self, names: list[str], capacity: int) -> None:
        """Take a %F line: the table's columns when it has none yet, else it must repeat them.

        Blank names at the end of the line (tabs an editor left after the last column) name no column
        and are dropped. A name written twice is refused, a blank one included, as it would shadow or
        shift the columns; a single blank name before the last column is kept. ``capacity``: the rows
        to make room for, used by the first %F line only.
        """
        names = [name.strip() for name in names]
        while names and not names[-1]:
            names.pop()
        self._refuse_repeated_column(names)
        if self.declared_columns is None:
            self._declare_columns(names, capacity)
        elif names != self.declared_columns:
            self.ignoring = True
            self.notes.append(
                f"table {self.name}: a %F line with other columns than its first one; the rows under it are ignored"
            )

    def _refuse_repeated_column(self, names: list[str]) -> None:
        """Raise ``XerError``, naming the first in sorted order, when a column is written twice."""
        repeated = sorted(name for name, count in Counter(names).items() if count > 1)
        if repeated:  # P6 names each column once; a second one would shadow the first (#133)
            raise XerError(f"{self.where}: table {self.name} names column {repeated[0]} twice")

    def _declare_columns(self, names: list[str], capacity: int) -> None:
        """Set the table's columns, all of them or those ``keep`` asks for, and make room for the rows."""
        self.declared_columns = names
        if self.wanted_columns is None:
            self.columns = names
        else:
            # a %R line starts with its tag: the column at index i of the %F line is at i + 1 of the row
            self.kept_positions = [index + 1 for index, name in enumerate(names) if name in self.wanted_columns]
            self.columns = [names[position - 1] for position in self.kept_positions]
        self.rows = _Rows(len(self.columns), capacity)

    def add_row(self, parts: list[str]) -> None:
        """Store a %R line, split on tabs (``parts[0]`` is the tag)."""
        if self.ignoring:
            return
        if self.rows is None:
            self.unlabelled_rows += 1
            return
        values = self._values(parts, self.rows)
        seen = self.cell_values
        intern = seen.setdefault if len(seen) < INTERNED_PER_TABLE else seen.get
        self.rows.add([intern(value, value) for value in values])

    def _values(self, parts: list[str], rows: _Rows) -> list[str]:
        """Return the fields of a %R line for the table's columns.

        A short row is padded by ``rows``; a long one is cut to the table's width, and counted when
        what is cut is not blank.
        """
        if self.kept_positions is not None:
            return [parts[position] if position < len(parts) else "" for position in self.kept_positions]
        values = parts[1:]
        if len(values) <= rows.width:
            return values
        if any(value.strip() for value in values[rows.width :]):
            self._count_long_row(rows.count + 1)
        return values[: rows.width]

    def _count_long_row(self, row_number: int) -> None:
        """Count a %R line that is too long, and keep the number of the first one, from 1."""
        if not self.long_rows:
            self.first_long_row = row_number
        self.long_rows += 1

    def finish(self, warnings: list[str]) -> pd.DataFrame | None:
        """Return the table's frame, or None (and a warning) when it never had a usable %F line."""
        self.cell_values = {}  # no further row: the lookup is freed, the cells keep their strings
        if not self.columns:
            warnings.append(f"table {self.name} has rows but no %F field line; skipped")
            return None
        warnings.extend(self.notes)
        warnings.extend(self._line_warnings())
        return self.rows.frame(self.columns)

    def _line_warnings(self) -> list[str]:
        """Return what was done to lines of the table that are no whole row, one note per kind."""
        notes = []
        if self.unlabelled_rows:
            notes.append(f"table {self.name}: {self.unlabelled_rows} row(s) before its %F line; skipped")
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


class _Rows:
    """The rows of one table in a 2-D array of cells, padded with "" to the table's width.

    ``capacity`` is the count of %R lines ahead in the table's block (an upper bound, counted on
    the text), so the array is allocated once; it doubles if the count was short.
    """

    def __init__(self, width: int, capacity: int):
        self.width = width
        self.count = 0
        self.cells = self._blank_cells(max(capacity, 1))

    def add(self, values: list[str]) -> None:
        """Write one row, no wider than the table; the cells it does not reach stay ""."""
        if self.count == len(self.cells):
            self._double_capacity()
        if values:
            self.cells[self.count, : len(values)] = values
        self.count += 1

    def frame(self, names: list[str]) -> pd.DataFrame:
        """Return the rows written, as a DataFrame over the array itself, not a copy."""
        return pd.DataFrame(self.cells[: self.count], columns=names, dtype=object, copy=False)

    def _double_capacity(self) -> None:
        """Move the rows to an array of twice as many rows."""
        bigger = self._blank_cells(2 * len(self.cells))
        bigger[: self.count] = self.cells
        self.cells = bigger

    def _blank_cells(self, row_count: int) -> np.ndarray:
        """Return an array of ``row_count`` rows of the table's width, every cell ""."""
        cells = np.empty((row_count, self.width), dtype=object)
        cells.fill("")
        return cells
