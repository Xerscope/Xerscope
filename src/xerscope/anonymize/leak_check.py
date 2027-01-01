"""Does an output still hold a text of the originals? One match and it is refused.

Before a file or a table is handed out, every one of its fields and column names is compared
with every text value of the originals that was not kept, searched for those values inside it
(between a letter or digit and anything else: "calendar 'Night Shift' has no working time")
and for every original code anywhere (``Anonymizer.leaks``). What
the anonymiser and P6 write themselves is not searched: the header fields replaced, the prefix of
a label it builds, a P6 word in the column that names it. The
notes of the rules are the one free text copied out: a value of the originals found inside one
(an error message naming a calendar) is replaced by ``HIDDEN``.
The names of the source files (``PROJ-01.xer``) and their stems (``PROJ-01``) are refused the same
way, but anywhere in a field: they carry the project code and are written into labels
("planned dates of <date> · <file>"). A column of xerscope's own tables is not taken for a file named after it
("new.xer"): its name is the same whatever the files are called.

Worked example: the originals hold the calendar name "Night Shift" (CALENDAR.clndr_name). The field
"calendar 'Night Shift' has no working time" counts as one leak of CALENDAR.clndr_name; "Night Shifts" none.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Set

import pandas as pd

from ..own_words import OWN_HEADERS
from .columns import CODES, HIDDEN, OWN_WORDS, VALUE_COLUMNS, is_project_id_column
from .originals import is_searchable_text
from .session import LeakError, Session


class LeakCheck(Session):
    """Searches what is about to be written for the texts of the originals."""

    def leaks(self, fields: Iterable[str]) -> dict[str, int]:
        """Return the original text values found among ``fields``, counted by the column they came from."""
        values = list(fields)
        found = self._count_by_origin(values)
        naming_a_file = self._fields_naming_a_file(values)
        if naming_a_file:
            found["file name"] = max(found.get("file name", 0), naming_a_file)
        return found

    def _count_by_origin(self, values: list[str]) -> dict[str, int]:
        """How many of ``values`` hold a value or a code of each column."""
        found: dict[str, int] = {}
        origins_inside: dict[str, str | None] = {}  # one search per distinct field: tables repeat their values
        longest = self._longest_secret()
        for value in values:
            origin = self._origin(value, origins_inside, longest)
            if origin is not None:
                found[origin] = found.get(origin, 0) + 1
        return found

    def _longest_secret(self) -> int:
        """Return the length past which no part of a field is looked up."""
        return max(map(len, self.secrets_), default=0)

    def _origin(self, value: str, origins_inside: dict[str, str | None], longest: int) -> str | None:
        """Return the column an original text value in ``value`` came from; None when it holds none.

        ``value`` itself, or else a code or a value inside it.
        """
        origin = self.secrets_.get(value.strip())
        if origin is not None or value in self.kept or not is_searchable_text(value):
            return origin
        if value not in origins_inside:
            secret = next(self._secrets_inside(value, longest), None)
            origins_inside[value] = self._code_inside(value) or (self.secrets_[secret] if secret else None)
        return origins_inside[value]

    def _fields_naming_a_file(self, values: list[str]) -> int:
        """How many fields hold the name of a file read.

        A name is not a word of the output: it is found whole, whatever surrounds it, in any case.
        """
        if not self.file_names:
            return 0
        names = "|".join(re.escape(name) for name in sorted(self.file_names, key=len, reverse=True))
        pattern = re.compile(rf"(?<![A-Za-z0-9])(?:{names})(?![A-Za-z0-9])", re.IGNORECASE)
        return sum(1 for value in values if pattern.search(value))

    def _secrets_inside(self, value: str, longest: int) -> Iterator[str]:
        """Text values of the originals inside ``value`` (not ``value`` itself).

        Each starts and ends where a run of letters and digits does: "Night Shift" in "calendar
        'Night Shift' has no working time", not "Shift" in "Shifts".
        """
        bounds = self._word_bounds(value)
        for i, start in enumerate(bounds):
            for end in bounds[i + 1 :]:
                if end - start > longest:
                    break
                part = value[start:end]
                if end - start >= 3 and part != value and self._is_secret_word(part):
                    yield part

    @staticmethod
    def _word_bounds(value: str) -> list[int]:
        """Return the positions where a run of letters and digits starts or ends, and both ends of ``value``."""
        return [
            position
            for position in range(len(value) + 1)
            if position in (0, len(value)) or not value[position - 1 : position + 1].isalnum()
        ]

    def _is_secret_word(self, part: str) -> bool:
        """Whether a part of a field is a value of the originals and no word the anonymiser writes."""
        return part in self.secrets_ and part not in OWN_WORDS

    def _code_inside(self, value: str) -> str | None:
        """Where the original code found inside ``value`` came from ("Activity C3050", "XA69C305070C59")."""
        for start in range(len(value)):
            for end in range(start + 3, len(value) + 1):
                if value[start:end] in self.original_codes:
                    return self.secrets_[value[start:end]]
        return None

    def names_in(self, texts: Iterable[str]) -> list[list[str]]:
        """Return, for each of the hand-typed ``texts``, its words that name something of the files, as typed.

        In any case: an Activity ID holding a digit, digits alone included, and a value of several
        words. ``leaks`` compares them in their exact case and passes over an ID without a letter.
        """
        activity_ids = (code for code in self.codes.get("A", {}) if len(code) >= 3 and re.search(r"\d", code))
        phrases = (value for value in self.secrets_ if len(value.split()) > 1 and value not in OWN_WORDS)
        names = [*activity_ids, *phrases]
        return [list(dict.fromkeys(self._whole_words(text, names))) for text in texts]

    @staticmethod
    def _whole_words(text: str, names: list[str]) -> Iterator[str]:
        """Each of ``names`` found whole in ``text``, in any letter case, as ``text`` writes it."""
        folded = text.casefold()
        for name in (name for name in names if name.casefold() in folded):
            whole = rf"(?<![^\W_]){re.escape(name)}(?![^\W_])"
            yield from (match.group() for match in re.finditer(whole, text, re.IGNORECASE))

    def _hide(self, note: str, longest: int) -> str:
        """``note`` with every text value of the originals found in it replaced by ``HIDDEN``, longest first.

        An error message copied into a note names what it failed on.
        """
        if not is_searchable_text(note):
            return note
        if note in self.secrets_ and note not in OWN_WORDS:
            return HIDDEN
        for secret in sorted(set(self._secrets_inside(note, longest)), key=len, reverse=True):
            note = note.replace(secret, HIDDEN)
        return note

    def _refuse_leaks(self, fields: Iterable[str], what: str) -> None:
        """Raise ``LeakError``, naming the columns and never a value, when ``fields`` hold an original."""
        found = self.leaks(fields)
        if found:
            where = ", ".join(f"{origin} ({count})" for origin, count in sorted(found.items()))
            raise LeakError(f"{what} not written: it still holds values of {where}")

    def _refuse_frame_leaks(
        self,
        out: pd.DataFrame,
        where: str,
        own_text: frozenset[str] = frozenset(),
        own_columns: Set[str] = frozenset(),
    ) -> None:
        """``_refuse_leaks`` on the column names and every cell of ``out``.

        A column name or a cell that is one of ``own_text`` is not searched: xerscope writes it the
        same whatever the files hold. Nor are the cells of ``own_columns``, already read one by one
        against the words of ``own_words``, and a column of xerscope that a file happens to be named
        after.
        """
        cells = (str(value) for value in out.drop(columns=list(own_columns)).astype(str).to_numpy().ravel())
        stems = {name.casefold() for name in self.file_names}
        headers = (header for header in map(str, out.columns) if not self._is_own_header(header, stems))
        texts = [text for text in (*headers, *cells) if text not in own_text]
        self._refuse_leaks(texts, where)

    def _is_own_header(self, header: str, file_names: Set[str]) -> bool:
        """Whether ``header`` is found like a file's name only because a file is called as one of xerscope's columns.

        With a file "new.xer", the header "new" is the same whatever the files are called. One the
        files also hold as a value is searched.
        """
        return header in OWN_HEADERS and header.casefold() in file_names and header not in self.values

    def _refuse_numeric_codes(self, out: pd.DataFrame, where: str) -> None:
        """Refuse a cell that is an original code without a letter, which ``leaks`` does not look for.

        The whole cell only: a number inside a longer text is taken for no code, nor is a number held as
        one (a count, an amount), a database key (``*_id``) or the ``VALUE_COLUMNS``. Not for the XER
        copy nor for ``frame``, whose kept columns hold P6 keys and quantities that can equal a code.
        """
        origins = self._codes_without_a_letter()
        cells = (value for column in out.columns if not self._is_key_or_quantity(column) for value in out[column])
        found = Counter(origins[value] for value in cells if isinstance(value, str) and value in origins)
        if found:
            held = ", ".join(f"{origin} ({count})" for origin, count in sorted(found.items()))
            raise LeakError(f"{where} not written: it still holds values of {held}")

    @staticmethod
    def _is_key_or_quantity(column: object) -> bool:
        """Whether a column holds database keys or settings, where "100" is no code."""
        return str(column).endswith("_id") or is_project_id_column(column) or column in VALUE_COLUMNS

    def _codes_without_a_letter(self) -> dict[str, str]:
        """Original codes of three characters or more that are not searchable text -> "TABLE.column"."""
        return {
            code: f"{table}.{column}"
            for (table, column), kind in CODES.items()
            for code in self.codes.get(kind, {})
            if len(code) >= 3 and not is_searchable_text(code)
        }
