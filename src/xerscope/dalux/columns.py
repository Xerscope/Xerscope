"""The column file: the titles of a Dalux export, its open statuses, and what its names are in P6.

Dalux exports the columns shown in its list, so the titles depend on the language and on the user's
view. They are data (``columns.toml`` is the built-in file, a copy of it is yours to edit), checked
when loaded: a wrong key fails with its name instead of reading another column.
"""

from __future__ import annotations

import datetime as dt
import re
import tomllib
import unicodedata
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

REQUIRED = ("room", "subject", "status")
OPTIONAL = ("lot", "number", "created")
# The description of an item is not read: nothing uses it and it can name people. Its key is accepted,
# column files made from an earlier built-in one hold it.
NOT_READ = "description"
TABLES = {
    "columns": {*REQUIRED, *OPTIONAL, NOT_READ},
    "status": {"open", "closed"},
    "dates": {"formats"},
    "p6": {"room_code", "lot_code"},
}
NAME_TABLES = ("lots", "rooms")  # their keys are names of the user's Dalux project
MAX_DATE_FORMATS = 20
MAX_DATE_FORMAT_CHARS = 100
A_DATE = dt.datetime(2026, 1, 2, 3, 4, 5)
BUILTIN = resources.files("xerscope") / "dalux" / "columns.toml"


class DaluxError(ValueError):
    """Raised when an export or a column file cannot be used; the message names the file and why."""


@dataclass(frozen=True)
class P6Names:
    """Where rooms and lots are in P6: two activity codes, and the names that differ there.

    ``room_code`` and ``lot_code`` are P6 names of activity codes, "" when not given. ``lots`` and
    ``rooms`` map a Dalux name to the P6 values it stands for, as the file writes them.
    """

    room_code: str
    lot_code: str
    lots: dict[str, tuple[str, ...]]
    rooms: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class DaluxColumns:
    """A checked column file; the statuses are kept as ``matching_text`` gives them."""

    titles: dict[str, str]
    open_statuses: frozenset[str]
    closed_statuses: frozenset[str]
    date_formats: tuple[str, ...]
    links: P6Names


def matching_text(text: str) -> str:
    """Return a title, a status or a name as it is compared: no case, accents or extra spaces.

    Punctuation is kept: the room "-1.04" is not "1.04".
    """
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(char for char in decomposed if not unicodedata.combining(char)).split())


def template_text() -> str:
    """Return the built-in column file, comments included, to copy and edit."""
    return BUILTIN.read_text(encoding="utf-8")


def load_columns(source: str | Path | bytes | None = None, name: str = "") -> DaluxColumns:
    """Return a column file: a path, or its contents plus the file ``name``; the built-in one without a source.

    ``DaluxError`` if it is wrong.
    """
    if source is None:
        return loads_columns(template_text(), BUILTIN.name)
    if isinstance(source, bytes):
        content = source
    else:
        content, name = Path(source).read_bytes(), Path(source).name
    try:
        return loads_columns(content.decode("utf-8-sig"), name)
    except UnicodeDecodeError:
        raise DaluxError(f"{name}: not a UTF-8 text file") from None


def loads_columns(text: str, name: str = "columns.toml") -> DaluxColumns:
    """Return the column file written in ``text``; ``DaluxError`` names ``name`` and the wrong key."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise DaluxError(f"{name}: invalid TOML: {error}") from None
    except RecursionError:  # thousands of nested inline tables: tomllib recurses once per level
        raise DaluxError(f"{name}: TOML too deeply nested") from None
    _check_keys(data, name)
    status = data.get("status", {})
    open_statuses = _matching_texts(status, "open", name)
    closed_statuses = _matching_texts(status, "closed", name)
    both = [text for text in status.get("closed", []) if matching_text(text) in open_statuses]
    if both:
        raise DaluxError(f"{name}: status {both} is both open and closed")
    formats = _date_formats(data.get("dates", {}), name)
    titles = _titles(data.get("columns", {}), name)
    return DaluxColumns(titles, open_statuses, closed_statuses, formats, _p6_names(data, name))


def _date_formats(dates: dict, name: str) -> tuple[str, ...]:
    """Return the date formats: every date is tried against each, so their number and length are bounded."""
    formats = tuple(_texts(dates, "formats", name))
    if len(formats) > MAX_DATE_FORMATS:
        raise DaluxError(f"{name}: {len(formats)} date formats, {MAX_DATE_FORMATS} at most")
    for date_format in formats:
        _check_date_format(date_format, name)
    return formats


def _check_date_format(date_format: str, name: str) -> None:
    """Refuse a format that reads no date, not even the one it writes (a code twice, a stray %), or not a full one.

    ``strptime`` fills what a format lacks with 1900-01-01: "%d/%m" would date every item 1900.
    """
    if len(date_format) > MAX_DATE_FORMAT_CHARS:
        raise DaluxError(f"{name}: a date format has more than {MAX_DATE_FORMAT_CHARS} characters")
    try:
        read_back = dt.datetime.strptime(A_DATE.strftime(date_format), date_format)
    except (ValueError, re.error) as error:
        raise DaluxError(f"{name}: date format {date_format!r} cannot be read: {error}") from None
    if read_back.date() != A_DATE.date():
        raise DaluxError(f"{name}: date format {date_format!r} gives no full date (day, month and year)")


def _check_keys(data: dict, name: str) -> None:
    """Refuse a table or a key the file format does not have: a typing error would be passed over."""
    for table, content in data.items():
        if table not in (*TABLES, *NAME_TABLES) or not isinstance(content, dict):
            raise DaluxError(f"{name}: {table!r} is not one of the tables {sorted((*TABLES, *NAME_TABLES))}")
        if table in NAME_TABLES:
            continue
        unknown = sorted(set(content) - TABLES[table])
        if unknown:
            raise DaluxError(f"{name}: [{table}] has no key {unknown}; it takes {sorted(TABLES[table])}")


def _titles(columns: dict, name: str) -> dict[str, str]:
    """Return field -> title, every required field present and no title used twice."""
    missing = [field for field in REQUIRED if field not in columns]
    if missing:
        raise DaluxError(f"{name}: [columns] needs {missing}")
    fields_by_title: dict[str, str] = {}
    for field, title in columns.items():
        if not isinstance(title, str) or not title.strip():
            raise DaluxError(f"{name}: [columns] {field} must be a column title, got {title!r}")
        other = fields_by_title.setdefault(matching_text(title), field)
        if other != field:
            raise DaluxError(f"{name}: [columns] {other} and {field} both name the column {title!r}")
    titles = dict(columns)
    titles.pop(NOT_READ, None)
    return titles


def _p6_names(data: dict, name: str) -> P6Names:
    codes = {"room_code": "", "lot_code": "", **data.get("p6", {})}
    for key, code in codes.items():
        if not isinstance(code, str):
            raise DaluxError(f"{name}: [p6] {key} must be the name of an activity code, got {code!r}")
    lots, rooms = (_values_by_name(data.get(table, {}), table, name) for table in NAME_TABLES)
    if lots and not codes["lot_code"]:
        raise DaluxError(f"{name}: [lots] is read with [p6] lot_code, which is missing")
    return P6Names(codes["room_code"], codes["lot_code"], lots, rooms)


def _values_by_name(names: dict, table: str, name: str) -> dict[str, tuple[str, ...]]:
    """Return Dalux name -> P6 values; a name written twice, but for its case, accents and spaces, is refused."""
    seen: set[str] = set()
    for dalux_name in names:
        if not _texts(names, dalux_name, name):
            raise DaluxError(f"{name}: [{table}] {dalux_name!r} names no P6 value")
        if matching_text(dalux_name) in seen:
            raise DaluxError(f"{name}: [{table}] {dalux_name!r} is there twice")
        seen.add(matching_text(dalux_name))
    return {dalux_name: tuple(values) for dalux_name, values in names.items()}


def _texts(table: dict, key: str, name: str) -> list[str]:
    values = table.get(key, [])
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise DaluxError(f"{name}: {key} must be a list of texts, got {values!r}")
    return values


def _matching_texts(table: dict, key: str, name: str) -> frozenset[str]:
    return frozenset(matching_text(value) for value in _texts(table, key, name))
