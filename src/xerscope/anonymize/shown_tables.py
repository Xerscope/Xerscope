"""The tables the app shows, with new codes and names.

Example: a row with task_code "C3010", task_name "Site mobilisation" and a note "driven by C3010" comes
out as task_code "XA…", task_name "Activity XA…" and the note "driven by XA…".
"""

from __future__ import annotations

import re
from collections.abc import Callable

import pandas as pd

from ..export import csv_bytes
from ..own_words import P6_NAMES, own_cells, p6_names
from .columns import CODE_VALUE_COLUMNS, MONEY_COLUMNS, PROJECT_ID_IN_NOTE, is_project_id_column, zeroed
from .leak_check import LeakCheck
from .new_codes import NewCodes


def _has_text(values: pd.Series) -> bool:
    """Whether a column holds at least one text."""
    is_text = values.dtype == object or pd.api.types.is_string_dtype(values)
    return is_text and bool(values.map(lambda value: isinstance(value, str)).any())


class ShownTables(NewCodes, LeakCheck):
    """A table of activities or relationships, anonymised."""

    CODE_COLUMNS = {"task_code": "task_code", "pred_code": "pred_code", "succ_code": "succ_code"}
    NAME_COLUMNS = {
        "task_name": "task_code",
        "pred_name": "pred_code",
        "succ_name": "succ_code",
        "bl_name": "task_code",
    }
    WBS_CODE_COLUMNS = frozenset({"wbs_code", "pred_wbs_code", "succ_wbs_code"})
    # lists of Activity IDs a rule writes: "B2, C3" (drives, lagged_from) or "B2 (FS), C3 (SS)" (ahead_of)
    CODE_LIST_COLUMNS = frozenset({"drives", "lagged_from", "ahead_of", "furthest_behind"})
    # sentences and labels of the rules and the checks, which copy no text of the schedule: written as they are, and
    # searched. Every other word xerscope or P6 writes is kept by value (own_words.py)
    SAFE_TEXT = frozenset(
        {"reason", "check_id", "check", "check_status",
         "differences", "previous", "now", "set",
         "id", "group", "result", "count", "target",
         "alert", "link", "due", "outlook"}
    )  # fmt: skip

    def csv(self, frame: pd.DataFrame) -> bytes:
        """Return the anonymised table as CSV."""
        return csv_bytes(self.frame(frame))

    def frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Return a table of activities or relationships with new codes and names.

        The words, dates and numbers xerscope writes stay, by value (``own_words``); other text is
        emptied. A column left with nothing but those words is not searched for the originals: an
        activity code value "Critical" would refuse every Gantt. Its name still is. The P6
        enumerations are searched as the file writes them, before a text that is none of P6's is
        emptied.
        """
        own = self._only_words(frame, lambda column: own_cells(column, frame))
        out = self._renamed_frame(frame, own)
        self._zero_amounts(out)
        self._name_activities(out)
        self._refuse_frame_leaks(self._without_own_words(out), "table", own_columns=own.keys())
        return out.assign(**self._only_words(out, lambda column: p6_names(column, out[column])))

    def _renamed_frame(self, frame: pd.DataFrame, own: dict[str, list]) -> pd.DataFrame:
        """Return a copy of ``frame`` with each column as it is written; ``own``: the columns already read."""
        out = frame.copy()
        for column in frame.columns:
            new_values = own[column] if column in own else self._frame_column(column, frame[column])
            if new_values is not None:
                out[column] = new_values
        return out

    def _zero_amounts(self, out: pd.DataFrame) -> None:
        """Write 0 in the amounts computed from the costs."""
        for column in MONEY_COLUMNS & set(out.columns):
            out[column] = [zeroed(value) for value in out[column]]

    def _only_words(self, frame: pd.DataFrame, read: Callable[[str], list | None]) -> dict[str, list]:
        """Return the text columns of ``frame`` that ``read`` knows, as it writes them; report one that lost a value."""
        words = {column: read(column) for column in frame.columns if _has_text(frame[column])}
        known = {column: cells for column, cells in words.items() if cells is not None}
        for column, cells in known.items():
            if any(new == "" and old != "" for new, old in zip(cells, frame[column], strict=True)):
                self.report.emptied_columns.add(f"table.{column}")
        return known

    def _frame_column(self, column: str, values: pd.Series) -> list | str | None:
        """Return the new values of one column of a table shown by the app; None when it is written as it is."""
        if column in self.CODE_COLUMNS:
            return [self._new_code("A", value) for value in values]
        if column in self.NAME_COLUMNS:
            return None  # written by ``_name_activities`` once every code column is renamed
        renamed = self._renamed(column, values)
        if renamed is not None:
            return renamed
        if column in self.WBS_CODE_COLUMNS:
            return [self._new_wbs_path(value) for value in values]
        if column in self.CODE_LIST_COLUMNS:
            return [self._code_list(value) for value in values]
        if column in self.SAFE_TEXT or column in P6_NAMES or not _has_text(values):
            return None  # P6_NAMES: read by ``frame`` once searched
        self.report.emptied_columns.add(f"table.{column}")
        return ""

    def _renamed(self, column: str, values: pd.Series) -> list | None:
        """Return the notes, project ids, code values, resource and WBS level 1 columns renamed; None for any other."""
        if column == "note":
            return self._notes(values)
        if column in CODE_VALUE_COLUMNS:
            return [self._value_codes(value) for value in values]
        if is_project_id_column(column):
            return [self._project_ids(value) for value in values]
        if column == "rsrc_short_name":
            return [self._new_code("R", value) for value in values]
        if column == "wbs_l1":  # "CODE · Name" (model): the new code alone, the first part of the new WBS path
            return [self._new_code("W", str(value).split(" · ")[0]) for value in values]
        return None

    def _code_list(self, text: object) -> str:
        """Return a list of Activity IDs, each renamed, its link type kept; an unknown ID is left blank."""
        if not isinstance(text, str) or not text:
            return ""
        items = []
        for item in text.split(", "):
            code, bracket, rest = item.partition(" (")
            new = self._new_code("A", code)
            items.append(f"{new}{bracket}{rest}" if new else "")
        return ", ".join(items)

    def _notes(self, notes: pd.Series) -> list[str]:
        """Return the notes of the rules, with what they name renamed.

        They name an activity by its Activity ID, a file by its name (``Baseline.label``) and a
        project by its id ("proj_id 370", ``Baseline.source``). A note can also copy an error
        message (``checks.run_metric``): any other value of the originals in it is hidden.
        """
        texts = [self._note_with_new_project_ids(note) for note in notes]
        texts = self._with_new_names(texts, self._names_of_notes())
        longest = self._longest_secret()
        return [self._hide(note, longest) for note in texts]

    def _note_with_new_project_ids(self, note: object) -> str:
        """Return a note with its "proj_id 370" renewed; "" for a blank."""
        if not isinstance(note, str):
            return ""
        return PROJECT_ID_IN_NOTE.sub(lambda match: f"proj_id {self.project_id(match.group(1))}", note)

    def _names_of_notes(self) -> dict[str, str]:
        """Return what a note may name -> what stands for it: each Activity ID, and "file" for a file's name."""
        names = dict(self.codes.get("A", {}))
        names.update({stem: "file" for stem, origin in self.secrets_.items() if origin == "file name"})
        # a generic stem is no secret, yet the leak check looks for its whole name ("export.xml")
        names.update({name: "file" for name in self.file_names if name.rsplit(".", 1)[0] not in names})
        return names

    @staticmethod
    def _with_new_names(texts: list[str], names: dict[str, str]) -> list[str]:
        """Each of ``names`` replaced where it stands whole, the longest tried first."""
        if not names:
            return texts
        found = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
        pattern = re.compile(rf"(?<![\w.-])(?:{found})(?![\w-])")
        return [pattern.sub(lambda match: names[match.group(0)], note) for note in texts]

    def _name_activities(self, out: pd.DataFrame) -> None:
        """Each name column of ``out`` written from its code column, already renamed: "Activity <new code>"."""
        for column, code_column in self.NAME_COLUMNS.items():
            if column in out.columns:
                new_codes = out[code_column] if code_column in out.columns else pd.Series("", index=out.index)
                out[column] = [f"Activity {code}" if code else "" for code in new_codes]

    def _without_own_words(self, out: pd.DataFrame) -> pd.DataFrame:
        """``out`` as the leak check reads it.

        A name column is read without the "Activity " this class wrote before the code, and a column
        of P6 names without the cells that are P6's words.
        """
        searched = out.copy()
        for column in set(self.NAME_COLUMNS) & set(out.columns):
            searched[column] = [name.removeprefix("Activity ") for name in out[column]]
        for column in filter(lambda column: _has_text(out[column]), out.columns):
            words = p6_names(column, out[column])
            if words is not None:
                searched[column] = [
                    "" if word == value else value for value, word in zip(out[column], words, strict=True)
                ]
        return searched
