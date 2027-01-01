"""The new code, project id, GUID and WBS path that stand for an original value.

A code is "X", the letter of its kind and hex digits of HMAC-SHA256 under the session's key: the same
original gives the same code, and without the key the original is not found back.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Iterable

import pandas as pd

from ..xer.parser import RawXer
from .columns import DRAWS, NOT_AN_ID, PROJECT_ID_LOW, PROJECT_ID_SPAN, UNNAMED_VALUES, WIDTH
from .session import CodeClash, Session


class NewCodes(Session):
    """Draws the new values, and gives back the ones already drawn."""

    def _draw_codes(self, found: dict[str, set[str]]) -> None:
        """Draw a new code for every code read, then a new id for every project.

        In sorted order, so that the same files give the same codes whatever order they were read in.
        """
        every_code = {value for values in found.values() for value in values}
        self.original_codes = every_code & set(self.secrets_)
        for kind, values in found.items():
            for value in sorted(values):
                self.code(kind, value)
        for value in sorted(self.original_project_ids):
            self.project_id(value)

    def code(self, kind: str, original: str) -> str:
        """Return the new code of an original value, drawn on its first call; "" for "".

        X<kind> and the first hex digits of HMAC-SHA256(key, "<kind>:<original>"), or of
        "<kind>:<original>:<n>" for the first n whose code holds no original value.
        """
        if not original:
            return ""
        mapping = self.codes.setdefault(kind, {})
        if original not in mapping:
            new = self._draw_code(kind, original)
            self._take_code(kind, new)
            mapping[original] = new
        return mapping[original]

    def _draw_code(self, kind: str, original: str) -> str:
        """Return the first draw that holds no original value."""
        for draw in range(DRAWS):
            message = f"{kind}:{original}" if draw == 0 else f"{kind}:{original}:{draw}"
            digest = hmac.new(self.key, message.encode(), hashlib.sha256).hexdigest().upper()
            new = f"X{kind}{digest[: WIDTH[kind]]}"
            if not self._holds_original(new):
                return new
        raise CodeClash(f"no {kind} code holding no original value in {DRAWS} draws")

    def _take_code(self, kind: str, new: str) -> None:
        """Refuse a code another original already has."""
        taken = self.taken.setdefault(kind, set())
        if new in taken:
            raise CodeClash(f"two {kind} codes would both become {new}: reload the page for a new key")
        taken.add(new)

    def _holds_original(self, new: str) -> bool:
        """Whether ``new`` (a code or GUID drawn here) holds a text value of the originals."""
        return any(
            new[start:end] in self.secrets_ for start in range(len(new)) for end in range(start + 3, len(new) + 1)
        )

    def project_id(self, original: str) -> str:
        """Return the new proj_id of an original one, drawn on its first call; "" for "".

        9 digits from HMAC-SHA256(key, "proj_id:<original>"), or of "proj_id:<original>:<n>" for
        the first n whose id is no original proj_id of the files read.
        """
        if not original:
            return ""
        if original not in self.project_ids:
            new = self._draw_project_id(original)
            if new in self.project_ids.values():
                raise CodeClash(f"two project ids would both become {new}: reload the page for a new key")
            self.project_ids[original] = new
        return self.project_ids[original]

    def _draw_project_id(self, original: str) -> str:
        """Return the first draw that is no original id."""
        for draw in range(DRAWS):
            message = f"proj_id:{original}" if draw == 0 else f"proj_id:{original}:{draw}"
            digest = hmac.new(self.key, message.encode(), hashlib.sha256).digest()
            new = str(PROJECT_ID_LOW + int.from_bytes(digest[:8], "big") % PROJECT_ID_SPAN)
            if new not in self.original_project_ids:
                return new
        raise CodeClash(f"no project id other than the originals in {DRAWS} draws")

    def _project_ids(self, value: object) -> object:
        """Return a table cell of project ids (one, or comma-separated) with the new ids.

        Blanks and ``NOT_AN_ID`` are kept.
        """
        if not isinstance(value, str):
            return value if value is None or pd.isna(value) else self.project_id(str(value))
        if value.strip() in NOT_AN_ID:
            return value
        return ",".join(self.project_id(item.strip()) for item in value.split(","))

    def guid(self, original: str) -> str:
        """Return the new GUID of an original one, random, drawn on its first call; "" for ""."""
        if not original:
            return ""
        if original not in self.guids:
            self.guids[original] = self._draw_guid()
        return self.guids[original]

    def _draw_guid(self) -> str:
        """Return the first random GUID that holds no original value."""
        for _ in range(DRAWS):
            new = base64.b64encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")
            if not self._holds_original(new):
                return new
        raise CodeClash(f"no GUID holding no original value in {DRAWS} draws")

    def _map_wbs_paths(self, wbs: pd.DataFrame) -> None:
        """Original WBS path -> new: short names joined by ".", project node left out, as xerscope reads it."""
        if wbs.empty or "wbs_id" not in wbs.columns:
            return
        by_id = wbs.set_index("wbs_id")
        for wbs_id in by_id.index:
            short_names = self._short_names_from_the_top(by_id, wbs_id)
            new_path = ".".join(self.code("W", short_name) for short_name in short_names)
            self.wbs_paths[".".join(short_names)] = new_path

    @staticmethod
    def _short_names_from_the_top(by_id: pd.DataFrame, wbs_id: str) -> list[str]:
        """Return the short names from below the project node down to ``wbs_id``.

        The climb stops at a parent already seen (a loop in the file) or at an id written on two rows.
        """
        short_names, seen, current = [], set(), wbs_id
        while current in by_id.index and current not in seen:
            seen.add(current)
            row = by_id.loc[current]
            if isinstance(row, pd.DataFrame) or row.get("proj_node_flag") == "Y":
                break
            short_names.append(row.get("wbs_short_name", ""))
            current = row.get("parent_wbs_id", "")
        short_names.reverse()
        return short_names

    def _number_units(self, raws: Iterable[RawXer]) -> None:
        """Give each unit of measure of the files a number, in the order of their keys."""
        frames = [raw.table("UMEASURE") for raw in raws]
        unit_ids = {
            unit_id for frame in frames if "unit_id" in frame.columns for unit_id in frame["unit_id"] if unit_id
        }
        for unit_id in sorted(unit_ids, key=lambda unit_id: (len(unit_id), unit_id)):
            self.units[unit_id] = str(len(self.units) + 1)

    def _new_code(self, kind: str, original: object) -> str:
        """Return the new code of an original already read; "" for any other value: nothing is drawn here."""
        return self.codes.get(kind, {}).get(original, "") if isinstance(original, str) else ""

    def _new_wbs_path(self, original: object) -> str:
        """Return the new path of a WBS code already read; "" for any other value."""
        return self.wbs_paths.get(original, "") if isinstance(original, str) else ""

    def _value_codes(self, value: object) -> str:
        """Return the code of a task code value; "CIV + ELEC", the values of one task, is coded one by one."""
        if not isinstance(value, str):
            return ""
        if value in UNNAMED_VALUES:
            return value
        return " + ".join(self.code("V", part) for part in value.split(" + "))
