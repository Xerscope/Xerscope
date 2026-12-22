"""A Dalux list export (XLSX) read into one row per item.

Columns are found by title, never by position: Dalux exports the columns its list shows, in the order
it shows them. Nothing is guessed. A required column missing refuses the file; a status the column
file does not list, a date no format reads and a row that is no item are each said in ``warnings``.
Only the mapped columns are kept, so the names of people in the others never leave this module.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import pandas as pd
from python_calamine import CalamineError, CalamineSheet, CalamineWorkbook

from .columns import OPTIONAL, REQUIRED, DaluxColumns, DaluxError, matching_text

MAX_UNPACKED_BYTES = 500_000_000  # an XLSX is a zip: what it unpacks to is bounded before it is read
MAX_CELLS = 5_000_000  # 100,000 items of 50 columns
HEADER_SEARCH_ROWS = 20  # a title block may stand above the header
LISTED = 5  # how many rows or statuses a warning names
ITEM_COLUMNS = ["row", "number", "subject", "description", "room", "lot", "status", "is_open", "created"]
_ISO_DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")


@dataclass
class DaluxExport:
    """The items of one export: a picture of the list on ``export_date``, None when no name gives it.

    ``items`` has the columns ``ITEM_COLUMNS``. ``row`` is the row number of the spreadsheet, ``lot``
    the Dalux workflow, ``is_open`` is missing for a status the column file does not list,
    ``created`` is a local time. ``room`` is the cell as written, even when it names several rooms.
    """

    items: pd.DataFrame
    source: str
    export_date: pd.Timestamp | None
    warnings: list[str] = field(default_factory=list)


def read_dalux_export(source: str | Path | bytes, columns: DaluxColumns, name: str = "") -> DaluxExport:
    """Return the items of an XLSX file: a path, or its contents plus the file ``name``.

    ``DaluxError`` when it is not a usable export.
    """
    file = BytesIO(source) if isinstance(source, bytes) else Path(source)
    dated_names = [name]
    if isinstance(file, Path):
        name = file.name
        dated_names = [name, file.absolute().parent.name]
    warnings: list[str] = []
    try:
        _check_archive(file)
        sheets = _sheet_rows(file)
        rows, header_row, positions = _list_found(sheets, columns)
    except DaluxError as error:
        raise DaluxError(f"{name}: {error}") from None
    for field_name, title in columns.titles.items():
        if field_name not in positions:
            warnings.append(f"{name}: no column {title!r}; {field_name} is empty")
    cells = _mapped_cells(rows, header_row, positions)
    cells = _without_other_rows(cells, name, warnings)
    items = _typed_items(cells, columns, name, warnings)
    export_date = _date_in_names(dated_names)
    if export_date is None:
        warnings.append(f"{name}: no date YYYY-MM-DD in the name of the file or of its folder")
    return DaluxExport(items, name, export_date, warnings)


def _check_archive(file: Path | BytesIO) -> None:
    """Refuse what is not a whole zip archive, or unpacks past ``MAX_UNPACKED_BYTES``."""
    try:
        with zipfile.ZipFile(file) as archive:
            _check_unpacked_size(archive)
            # reads every entry up to its stated size: an entry that lies about it fails its checksum
            damaged = archive.testzip()
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError) as error:
        raise DaluxError(f"not a readable XLSX file ({error})") from None
    if damaged:
        raise DaluxError(f"damaged XLSX file ({damaged})")


def _check_unpacked_size(archive: zipfile.ZipFile) -> None:
    """Refuse an archive whose entries say they unpack past ``MAX_UNPACKED_BYTES``."""
    unpacked = sum(entry.file_size for entry in archive.infolist())
    if unpacked > MAX_UNPACKED_BYTES:
        raise DaluxError(f"unpacks to {unpacked:,} bytes, more than {MAX_UNPACKED_BYTES:,}")


def _sheet_rows(file: Path | BytesIO) -> list[list[list]]:
    """Return the cells of every sheet, from the first row and column of the spreadsheet."""
    if isinstance(file, BytesIO):
        file.seek(0)  # calamine reads from where the archive check stopped
    try:
        with CalamineWorkbook.from_object(file) as workbook:
            sheets = [workbook.get_sheet_by_name(name) for name in workbook.sheet_names]
            _check_cell_counts(sheets)
            return [sheet.to_python(skip_empty_area=False) for sheet in sheets]
    except CalamineError as error:
        raise DaluxError(f"not a readable XLSX file ({error})") from None


def _check_cell_counts(sheets: list[CalamineSheet]) -> None:
    """Refuse a sheet of more than ``MAX_CELLS`` cells, before any of them is read."""
    for sheet in sheets:
        last_row, last_column = sheet.end or (-1, -1)  # counted from 0; an empty sheet has none
        if (last_row + 1) * (last_column + 1) > MAX_CELLS:
            raise DaluxError(f"sheet {sheet.name!r} has more than {MAX_CELLS:,} cells")


def _list_found(sheets: list[list[list]], columns: DaluxColumns) -> tuple[list[list], int, dict[str, int]]:
    """Return the first sheet that holds the list, the index of its header row and each field's position."""
    closest: dict[str, int] = {}
    candidates = ((rows, index) for rows in sheets for index in range(min(len(rows), HEADER_SEARCH_ROWS)))
    for rows, index in candidates:
        positions = _positions(rows[index], columns)
        if all(name in positions for name in REQUIRED):
            return rows, index, positions
        closest = max(closest, positions, key=len)
    missing = [columns.titles[name] for name in REQUIRED if name not in closest]
    raise DaluxError(f"no row has the column titles {missing}; show them in the Dalux list, or correct the column file")


def _positions(row: list, columns: DaluxColumns) -> dict[str, int]:
    """Return field -> position in ``row`` for the titles it holds; a title there twice is refused."""
    titles = [matching_text(_text(value)) for value in row]
    positions = {}
    for name, title in columns.titles.items():
        wanted = matching_text(title)
        if titles.count(wanted) > 1:
            raise DaluxError(f"two columns are titled {title!r}")
        if wanted in titles:
            positions[name] = titles.index(wanted)
    return positions


def _mapped_cells(rows: list[list], header_row: int, positions: dict[str, int]) -> pd.DataFrame:
    """Return the raw cells of the mapped columns under the header, blank rows left out."""
    body = rows[header_row + 1 :]
    cells = pd.DataFrame({"row": range(header_row + 2, header_row + 2 + len(body))})
    for name in (*REQUIRED, *OPTIONAL):
        values = [row[positions[name]] for row in body] if name in positions else [""] * len(body)
        cells[name] = pd.Series(values, dtype=object)
    is_filled = pd.Series([any(map(_text, row)) for row in body], dtype=bool)
    return cells[is_filled].reset_index(drop=True)


def _without_other_rows(cells: pd.DataFrame, source: str, warnings: list[str]) -> pd.DataFrame:
    """Return the rows with a room or a status; the others are no item (Dalux 2025.7 adds a total row)."""
    is_item = (cells["room"].map(_text) != "") | (cells["status"].map(_text) != "")
    others = cells.loc[~is_item, "row"].tolist()
    if others:
        listed = ", ".join(str(row) for row in others[:LISTED])
        warnings.append(f"{source}: {len(others)} row(s) without room or status left out: row(s) {listed}")
    return cells[is_item].reset_index(drop=True)


def _typed_items(cells: pd.DataFrame, columns: DaluxColumns, source: str, warnings: list[str]) -> pd.DataFrame:
    """Return ``cells`` as the columns ``ITEM_COLUMNS``: texts, dates and ``is_open``."""
    items = cells.copy()
    for name in set(REQUIRED + OPTIONAL) - {"created"}:
        items[name] = cells[name].map(_text).astype(str)
    items["created"] = _creation_dates(cells["created"], columns, source, warnings)
    items["is_open"] = _is_open(items["status"], columns, source, warnings)
    return items[ITEM_COLUMNS]


def _is_open(statuses: pd.Series, columns: DaluxColumns, source: str, warnings: list[str]) -> pd.Series:
    """Return True for an open status, False for a closed one, missing (and said) for any other."""
    matched = statuses.map(matching_text)
    is_open = pd.Series(pd.NA, index=statuses.index, dtype="boolean")
    is_open[matched.isin(columns.open_statuses)] = True
    is_open[matched.isin(columns.closed_statuses)] = False
    unknown = statuses[is_open.isna()]
    if not unknown.empty:
        listed = list(unknown.unique()[:LISTED])
        warnings.append(f"{source}: {len(unknown)} row(s) with a status neither open nor closed: {listed}")
    return is_open


def _creation_dates(values: pd.Series, columns: DaluxColumns, source: str, warnings: list[str]) -> pd.Series:
    """Return the creation dates, missing (and said) where a filled cell reads as none."""
    dates = pd.Series(
        [_date(value, columns.date_formats) for value in values], index=values.index, dtype="datetime64[us]"
    )
    unread = int((dates.isna() & (values.map(_text) != "")).sum())
    if unread:
        warnings.append(f"{source}: {unread} date(s) of {columns.titles['created']!r} not read; they are empty")
    return dates


def _date(value: object, formats: tuple[str, ...]) -> dt.datetime | None:
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime(value.year, value.month, value.day)
    for date_format in formats:
        try:
            return dt.datetime.strptime(_text(value), date_format)
        except ValueError:
            continue
    return None


def _text(value: object) -> str:
    """Return a cell as its reader sees it: 104, which a spreadsheet stores as 104.0, is "104"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _date_in_names(names: list[str]) -> pd.Timestamp | None:
    """Return the first valid YYYY-MM-DD in ``names``: the file's, then its folder's."""
    for text in (text for name in names for text in _ISO_DATE.findall(name)):
        try:
            return pd.Timestamp(dt.date.fromisoformat(text))
        except ValueError:  # 2026-02-30
            continue
    return None
