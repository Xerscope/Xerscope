"""The column file: which title of a Dalux export holds which field, and which statuses are open.

Dalux exports the columns shown in its list, so the titles depend on the language and on the user's
view. They are data (``columns.toml`` is the built-in file, a copy of it is yours to edit), checked
when loaded: a wrong key fails with its name instead of reading another column.
"""

from __future__ import annotations

import tomllib
import unicodedata
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

REQUIRED = ("room", "subject", "status")
OPTIONAL = ("lot", "description", "number", "created", "deadline")
TABLES = {"columns": {*REQUIRED, *OPTIONAL}, "status": {"open", "closed"}, "dates": {"formats"}}
BUILTIN = resources.files("xerscope") / "dalux" / "columns.toml"


class DaluxError(ValueError):
    """Raised when an export or a column file cannot be used; the message names the file and why."""


@dataclass(frozen=True)
class DaluxColumns:
    """A checked column file; the statuses are kept as ``matching_text`` gives them."""

    titles: dict[str, str]
    open_statuses: frozenset[str]
    closed_statuses: frozenset[str]
    date_formats: tuple[str, ...]


def matching_text(text: str) -> str:
    """Return ``text`` as titles and statuses are compared: no case, single spaces, accents kept."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def template_text() -> str:
    """Return the built-in column file, comments included, to copy and edit."""
    return BUILTIN.read_text(encoding="utf-8")


def load_columns(path: str | Path | None = None) -> DaluxColumns:
    """Return the column file at ``path``, the built-in one without a path; ``DaluxError`` if it is wrong."""
    if path is None:
        return loads_columns(template_text(), BUILTIN.name)
    file = Path(path)
    try:
        return loads_columns(file.read_text(encoding="utf-8-sig"), file.name)
    except UnicodeDecodeError:
        raise DaluxError(f"{file.name}: not a UTF-8 text file") from None


def loads_columns(text: str, name: str = "columns.toml") -> DaluxColumns:
    """Return the column file written in ``text``; ``DaluxError`` names ``name`` and the wrong key."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise DaluxError(f"{name}: invalid TOML: {error}") from None
    _check_keys(data, name)
    status = data.get("status", {})
    open_statuses = _matching_texts(status, "open", name)
    closed_statuses = _matching_texts(status, "closed", name)
    both = [text for text in status.get("closed", []) if matching_text(text) in open_statuses]
    if both:
        raise DaluxError(f"{name}: status {both} is both open and closed")
    formats = tuple(_texts(data.get("dates", {}), "formats", name))
    return DaluxColumns(_titles(data.get("columns", {}), name), open_statuses, closed_statuses, formats)


def _check_keys(data: dict, name: str) -> None:
    """Refuse a table or a key the file format does not have: a typing error would be passed over."""
    for table, content in data.items():
        if table not in TABLES or not isinstance(content, dict):
            raise DaluxError(f"{name}: {table!r} is not one of the tables {sorted(TABLES)}")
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
    return dict(columns)


def _texts(table: dict, key: str, name: str) -> list[str]:
    values = table.get(key, [])
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise DaluxError(f"{name}: {key} must be a list of texts, got {values!r}")
    return values


def _matching_texts(table: dict, key: str, name: str) -> frozenset[str]:
    return frozenset(matching_text(value) for value in _texts(table, key, name))
