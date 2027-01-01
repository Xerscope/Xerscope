"""The anonymised XER file: the same tables, columns, order and encoding as the original."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable

import pandas as pd

from ..xer.parser import RawXer
from .columns import (
    CALENDAR_WORDS,
    CODES,
    GENERIC_HEADER,
    GUIDS,
    KEEP,
    LABELS,
    MONEY,
    P6_VALUE,
    READ_IN_ANY_CASE,
    TEXT_COLUMNS,
    is_project_id_column,
)
from .leak_check import LeakCheck
from .new_codes import NewCodes
from .session import LeakError


def _is_as_p6_writes(table: str, column: str, value: str) -> bool:
    """Whether a kept column may copy ``value``."""
    written = value.strip()
    is_code = P6_VALUE.fullmatch(written) is not None or written.casefold() in READ_IN_ANY_CASE
    return is_code or column in TEXT_COLUMNS.get(table, ())


def _free_name(name: str, archive: zipfile.ZipFile) -> str:
    """``name``, numbered when ``archive`` holds it: two files of one project and date are both kept."""
    taken, stem, number = set(archive.namelist()), name.removesuffix(".xer"), 2
    if name not in taken:
        return name
    while f"{stem}_{number}.xer" in taken:
        number += 1
    return f"{stem}_{number}.xer"


class XerCopy(NewCodes, LeakCheck):
    """Writes the files back, anonymised."""

    def xer(self, raw: RawXer) -> bytes:
        """Return the anonymised file: same tables order, columns and encoding as the original."""
        header = self._anonymous_header(raw)
        lines = ["\t".join(["ERMHDR", *header])]
        # the fields just replaced (2 to 5) and P6's own words say nothing of the file
        kept_header = [*header[:2], *header[6:]]
        searched = [value for value in kept_header if value not in GENERIC_HEADER]
        for name, frame in raw.tables.items():
            self._add_table(name, frame, lines, searched)
        lines.append("%E")
        self._refuse_leaks(searched, "anonymized XER")
        encoding = "cp1252" if raw.encoding.startswith("cp1252") else "utf-8"
        return ("\r\n".join(lines) + "\r\n").encode(encoding, errors="strict")

    @staticmethod
    def _anonymous_header(raw: RawXer) -> list[str]:
        """Return the ERMHDR fields without the user, his full name and the database name."""
        header = list(raw.header) + [""] * max(0, 8 - len(raw.header))
        header[2:5] = ["Project", "ANON", "ANON"]
        header[5] = "dbxDatabaseNoName"
        return header

    def _add_table(self, name: str, frame: pd.DataFrame, lines: list[str], searched: list[str]) -> None:
        """One table's lines added to the file, its fields to those the leak check reads."""
        out = self.table(name, frame)
        if out is None:
            return
        lines += [f"%T\t{name}", "\t".join(["%F", *out.columns])]
        searched.extend(out.columns)
        lines += ["\t".join(["%R", *row]) for row in out.itertuples(index=False)]
        for row in self._labels_without_prefix(name, out).itertuples(index=False):
            searched.extend(row)

    @staticmethod
    def _labels_without_prefix(name: str, out: pd.DataFrame) -> pd.DataFrame:
        """Return the anonymised table as the leak check reads it: each label (LABELS) without its prefix."""
        searched = out.copy()
        for (table, column), (prefix, _) in LABELS.items():
            if table == name and column in out.columns:
                searched[column] = [label.removeprefix(f"{prefix} ") for label in out[column]]
        return searched

    def table(self, name: str, frame: pd.DataFrame) -> pd.DataFrame | None:
        """Return the anonymised table, or None when the table is left out.

        A column is, in this order: a code (replaced by a new code), a label (rebuilt from the
        row's code), or any other column (``_other_column``).
        """
        if name not in KEEP:
            self.report.dropped_tables.add(name)
            return None
        out = frame.copy()
        new_codes = self._code_columns(name, frame, out)  # the codes first: the labels are built from them
        for column in frame.columns:
            if (name, column) in CODES:
                continue
            if (name, column) in LABELS:
                out[column] = self._label_column(name, column, frame, new_codes)
            else:
                out[column] = self._other_column(name, column, frame[column])
        return out

    def _code_columns(self, name: str, frame: pd.DataFrame, out: pd.DataFrame) -> dict[str, list[str]]:
        """Write the code columns of ``out``; return what the labels are built from, per column."""
        new_codes = {}
        for column in frame.columns:
            if (name, column) in CODES:
                out[column] = new_codes[column] = self._code_column(name, column, frame)
        if name == "UMEASURE" and "unit_id" in frame.columns:  # the key is kept, its label is numbered
            new_codes["unit_id"] = [self.units.get(unit_id, "") for unit_id in frame["unit_id"]]
        return new_codes

    def _code_column(self, name: str, column: str, frame: pd.DataFrame) -> list[str]:
        """Return the new code of each row of a code column (CODES)."""
        kind = CODES[name, column]
        if name == "PROJWBS" and "proj_node_flag" in frame.columns:
            # the project node's short name is the project code
            kinds = ["P" if flag == "Y" else kind for flag in frame["proj_node_flag"]]
        else:
            kinds = [kind] * len(frame)
        return [self.code(row_kind, value) for row_kind, value in zip(kinds, frame[column], strict=True)]

    def _label_column(self, name: str, column: str, frame: pd.DataFrame, new_codes: dict) -> list[str] | str:
        """Return a label column (LABELS) rebuilt as "<prefix> <the row's code>".

        Blank where the row has no code, and for the whole column when the table has no column for
        that code.
        """
        prefix, source = LABELS[name, column]
        if source in new_codes:
            codes = new_codes[source]
        elif source in frame.columns:
            codes = frame[source]
        else:
            return ""
        return [f"{prefix} {code}" if code else "" for code in codes]

    def _other_column(self, name: str, column: str, values: pd.Series) -> pd.Series | list[str] | str:
        """Return what is written in a column that is neither a code nor a label.

        Kept as it is when KEEP lists it, an amount (MONEY) written 0, a GUID replaced; anything
        else is emptied, and reported when it held a value.
        """
        if column in KEEP[name]:
            return self._kept(name, column, values)
        if column in MONEY.get(name, ()):
            return ["0" if value.strip() else "" for value in values]
        if column in GUIDS:
            return [self.guid(value) for value in values]
        if (values != "").any():
            self.report.emptied_columns.add(f"{name}.{column}")
        return ""

    def _kept(self, table: str, column: str, values: pd.Series) -> pd.Series | list[str]:
        """Return a kept column as written: the calendar data checked, the project ids renewed.

        A value P6 does not write there is emptied and reported.
        """
        if column == "clndr_data":
            self._check_calendar(values)
        elif is_project_id_column(column):
            return [self.project_id(value) for value in values]
        is_copied = values.map(lambda value: _is_as_p6_writes(table, column, value)).astype(bool)
        if is_copied.all():
            return values
        self.report.emptied_columns.add(f"{table}.{column}")
        return values.where(is_copied, "")

    @staticmethod
    def _check_calendar(values: pd.Series) -> None:
        """Refuse calendar data holding a word CalendarData is not written with."""
        words = set()
        for value in values:
            words |= set(re.findall(r"[A-Za-z_]{2,}", value))
        if words - CALENDAR_WORDS:
            raise LeakError(f"CALENDAR.clndr_data holds {len(words - CALENDAR_WORDS)} unknown word(s): not written")

    def xer_name(self, raw: RawXer, data_date: pd.Timestamp | None, project_code: str | None = None) -> str:
        """Return "<new project code>_<date>.xer"; ``project_code``: the project read, else PROJECT's first."""
        project = raw.table("PROJECT")
        if project_code is None and "proj_short_name" in project.columns:
            project_code = project["proj_short_name"].iloc[0]
        code = self.code("P", project_code) if project_code else "XP"
        return f"{code}_{data_date:%Y-%m-%d}.xer" if data_date is not None else f"{code}.xer"

    def zip_xers(self, files: Iterable[tuple]) -> bytes:
        """Return the anonymised files, zipped; each of ``files`` is the arguments of ``xer_name``."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for raw, *named in files:
                archive.writestr(_free_name(self.xer_name(raw, *named), archive), self.xer(raw))
        return buffer.getvalue()
