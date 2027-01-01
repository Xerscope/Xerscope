"""One anonymizer per set of files: it reads them all first, then writes the copies."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

import pandas as pd

from ..xer.parser import RawXer
from .columns import CODES, WIDTH, is_project_id_column
from .debug_tables import DebugTables
from .originals import Originals
from .shown_tables import ShownTables
from .xer_copy import XerCopy


class Anonymizer(Originals, XerCopy, ShownTables, DebugTables):
    """New codes and the text values to keep out, for one set of XER files (one session)."""

    @classmethod
    def from_raws(cls, raws: Iterable[RawXer], key: bytes | None = None) -> Anonymizer:
        """Read the files given, once, and draw their codes.

        With the session's ``key``, a code is the same whichever files were read (an anonymizer of
        one update and one of the whole series agree), unless it is drawn again for holding an
        original value of the files read.
        """
        anonymizer = cls() if key is None else cls(key=key)
        raws = list(raws)
        codes_found: dict[str, set[str]] = {kind: set() for kind in WIDTH}
        wbs_tables = [anonymizer._read_file(raw, codes_found) for raw in raws]
        anonymizer._draw_codes(codes_found)
        for wbs in wbs_tables:
            anonymizer._map_wbs_paths(wbs)
        anonymizer._number_units(raws)
        return anonymizer

    def _read_file(self, raw: RawXer, codes_found: dict[str, set[str]]) -> pd.DataFrame:
        """Note the texts, project ids and codes of one file; return its PROJWBS table."""
        self._collect_secrets(raw)
        self.original_project_ids.update(_project_ids_in(raw))
        for kind, values in _codes_in(raw).items():
            codes_found[kind] |= values
        return raw.table("PROJWBS")


def _project_ids_in(raw: RawXer) -> Iterator[str]:
    """Every non-blank value of a project id column, in every table of ``raw``."""
    for frame in raw.tables.values():
        for column in filter(is_project_id_column, frame.columns):
            yield from (value for value in frame[column] if value)


def _codes_in(raw: RawXer) -> dict[str, set[str]]:
    """Return the codes of one file (the CODES columns), by kind."""
    found: dict[str, set[str]] = {kind: set() for kind in WIDTH}
    for (table, column), kind in CODES.items():
        frame = raw.table(table)
        if column in frame.columns:
            found[kind].update(value for value in frame[column] if value)
    return found
