"""What one set of files and its session remember: the new codes, and the texts to keep out."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field


@dataclass
class Report:
    """What was left out, by name only: never a value."""

    dropped_tables: set[str] = field(default_factory=set)
    emptied_columns: set[str] = field(default_factory=set)  # "TABLE.column"


class LeakError(ValueError):
    """An output still holds a text value of the originals."""


class CodeClash(LeakError):
    """Two original values of one kind would get the same new code."""


@dataclass
class Session:
    """New codes and the text values to keep out, for one set of XER files (one session)."""

    codes: dict[str, dict[str, str]] = field(default_factory=dict)  # kind -> original -> new
    guids: dict[str, str] = field(default_factory=dict)
    wbs_paths: dict[str, str] = field(default_factory=dict)  # original wbs_code -> new
    secrets_: dict[str, str] = field(default_factory=dict)  # text value -> "TABLE.column" it came from
    values: set[str] = field(default_factory=set)  # text values the tables hold, a file's stem among them or not
    file_names: set[str] = field(default_factory=set)  # source file names and their stems, found anywhere in a field
    original_codes: set[str] = field(default_factory=set)  # values of the CODES columns, found anywhere in a field
    project_ids: dict[str, str] = field(default_factory=dict)  # original proj_id -> new
    units: dict[str, str] = field(default_factory=dict)  # unit_id of a unit of measure -> the number of its label
    original_project_ids: set[str] = field(default_factory=set)  # never given as a new id
    kept: set[str] = field(default_factory=set)  # values of the kept columns: written as they are
    report: Report = field(default_factory=Report)
    key: bytes = field(default_factory=lambda: secrets.token_bytes(32), repr=False)  # HMAC key of the codes
    taken: dict[str, set[str]] = field(default_factory=dict, repr=False)  # kind -> new codes given
