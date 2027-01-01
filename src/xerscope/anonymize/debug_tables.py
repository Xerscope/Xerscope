"""The tables of the Debug page: codes, WBS codes and project ids renamed, cost figures 0.

No other column changes, so a cell that still holds an original refuses the whole download.
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from ..export import zip_frames
from .columns import PROJECT_ID_LIST_COLUMNS, is_project_id_column, zeroed
from .leak_check import LeakCheck
from .new_codes import NewCodes
from .session import LeakError


class DebugTables(NewCodes, LeakCheck):
    """The diagnostic tables, anonymised and zipped."""

    DIAGNOSTIC_CODES = {
        "task_code": "A",
        "pred_code": "A",
        "succ_code": "A",
        "rsrc_short_name": "R",
        "proj_short_name": "P",
    }
    # Cost figures of the "Costs in the file" block: 0 as the anonymised XER holds them (MONEY),
    # "absent" and blanks kept.
    DIAGNOSTIC_MONEY = ("rows_with_cost", "target_cost_total", "cost_per_qty_min", "cost_per_qty_max")

    def zip_frames(
        self, frames: dict[str, pd.DataFrame], own_text: Mapping[str, frozenset[str]] | None = None
    ) -> bytes:
        """Return a CSV of each frame, zipped, renamed as the XER extract and its cost figures 0.

        The codes of ``DIAGNOSTIC_CODES``, the WBS codes and the project ids are renamed, the figures
        of ``DIAGNOSTIC_MONEY`` set to 0. No other column changes: the caller selects ids, dates,
        durations, flags and P6 enumerations only. Every cell of every table is still checked against
        the originals' text values; one match and nothing is written (``LeakError``, naming every
        table that holds one). ``own_text``: per table, the column names and cells the package writes
        for every file ("P6-12 · Late Activities"); a cell that is exactly one of them is written as
        it is, even when a file holds one of its words as a value.
        """
        outputs = {}
        refused = []
        for name, frame in frames.items():
            out = self._diagnostic_table(frame)
            error = self._refusal(out, name, (own_text or {}).get(name, frozenset()))
            if error:
                refused.append(error)
            outputs[name] = out
        if refused:
            raise LeakError("; ".join(refused))
        return zip_frames(outputs, "csv")

    def _refusal(self, out: pd.DataFrame, name: str, own_text: frozenset[str]) -> str | None:
        """Why table ``name`` may not be written; None when it may."""
        try:
            self._refuse_frame_leaks(out, f"table {name}", own_text)
            self._refuse_numeric_codes(out, f"table {name}")
        except LeakError as error:
            return str(error)
        return None

    def _diagnostic_table(self, frame: pd.DataFrame) -> pd.DataFrame:
        """One table of the Debug page with its codes and ids renamed and its cost figures set to 0."""
        out = frame.copy()
        for column, kind in self.DIAGNOSTIC_CODES.items():
            if column in out.columns:
                out[column] = [self._new_code(kind, value) for value in out[column]]
        if "wbs_code" in out.columns:
            out["wbs_code"] = [self._new_wbs_path(value) for value in out["wbs_code"]]
        self._renew_project_ids(out)
        self._zero_cost_figures(out)
        return out

    def _renew_project_ids(self, out: pd.DataFrame) -> None:
        """Renew, in ``out``, the project id columns and those listing ids (``PROJECT_ID_LIST_COLUMNS``)."""
        for column in out.columns:
            if is_project_id_column(column) or column in PROJECT_ID_LIST_COLUMNS:
                out[column] = [self._project_ids(value) for value in out[column]]

    def _zero_cost_figures(self, out: pd.DataFrame) -> None:
        """Write 0, in ``out``, for the figures of ``DIAGNOSTIC_MONEY``."""
        for column in self.DIAGNOSTIC_MONEY:
            if column in out.columns:
                out[column] = [zeroed(value) for value in out[column]]
