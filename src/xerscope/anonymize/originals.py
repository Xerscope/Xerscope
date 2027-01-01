"""What of the originals must not come out: every text of their header, their name and their tables.

A value of a kept column is written as it is, so it is no secret.
"""

from __future__ import annotations

import re

from ..xer.parser import RawXer
from .columns import GENERIC_FILE_STEMS, GENERIC_HEADER, KEEP, NOT_SEARCHED
from .session import Session


def is_searchable_text(value: str) -> bool:
    """Tell whether a value is worth looking for in an output: three characters or more, at least one letter."""
    return len(value) >= 3 and any(character.isalpha() for character in value)


class Originals(Session):
    """The texts to keep out, read file by file."""

    def _collect_secrets(self, raw: RawXer) -> None:
        """Every text of one file that must not come out: of its header, its name and its tables."""
        self._collect_header_secrets(raw)
        self._collect_file_name(raw)
        self._collect_table_secrets(raw)

    def _collect_header_secrets(self, raw: RawXer) -> None:
        """Note the user, his full name and the database name, among the ERMHDR fields."""
        for position in (3, 4, 5):  # ERMHDR fields: version, date, "Project", login, full name, database
            if len(raw.header) > position and raw.header[position] not in GENERIC_HEADER:
                self.secrets_.setdefault(raw.header[position], "ERMHDR")

    def _collect_file_name(self, raw: RawXer) -> None:
        """Note the name of the source file and its stem, which carry the project code."""
        if not raw.source:
            return
        name = re.split(r"[/\\]", raw.source)[-1]
        stem = name.rsplit(".", 1)[0]
        # a stem that is a word of xerscope's own output ("Baseline.xml") names no project and would
        # be found in every table: the full name is still searched, the bare word is not
        is_generic = stem.lower() in GENERIC_FILE_STEMS
        parts = (name,) if is_generic else (name, stem)
        if not is_generic:
            self.secrets_.setdefault(stem, "file name")
        self.file_names.update(part for part in parts if is_searchable_text(part))

    def _collect_table_secrets(self, raw: RawXer) -> None:
        """Note the texts of every column that is not kept."""
        kept_values: set[str] = set()
        for table, frame in raw.tables.items():
            kept_columns = KEEP.get(table, frozenset())
            for column in frame.columns:
                texts = {value.strip() for value in frame[column] if is_searchable_text(value.strip())}
                if column in kept_columns:
                    kept_values |= texts
                elif (table, column) not in NOT_SEARCHED:
                    self._remember(texts, f"{table}.{column}")
        self._forget_kept(kept_values)

    def _forget_kept(self, kept_values: set[str]) -> None:
        """Drop from the secrets the values also written in a kept column (an enumeration, a unit)."""
        self.kept |= kept_values
        for value in kept_values:
            self.secrets_.pop(value, None)

    def _remember(self, texts: set[str], origin: str) -> None:
        """``texts`` become values that must not come out; one already known keeps its first origin."""
        self.values |= texts
        for text in texts:
            self.secrets_.setdefault(text, origin)
