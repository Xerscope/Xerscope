"""The Project Baseline of the project read, when the same file holds it."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class FileBaseline:
    """The P6 Project Baseline of the analysed project (``sum_base_proj_id``) as the same file holds it.

    ``usable``: the pointer names another project of the file that owns activities and, when it
    records its ``orig_proj_id``, was copied from the analysed project. Otherwise ``note`` says why not.
    """

    proj_id: str
    code: str
    usable: bool
    note: str
    updated: str = ""  # last_baseline_update_date of the baseline project, as stored

    @property
    def text(self) -> str:
        """Return the line the pages show for this baseline."""
        if self.usable:
            return f"Baseline: {self.code} (from the file)"
        return f"Baseline: none in file ({self.note})" if self.note else "Baseline: none in file"


def file_baseline(file_projects: pd.DataFrame, project_id: str) -> FileBaseline:
    """Return the baseline ``sum_base_proj_id`` of ``project_id`` names among the PROJECT rows of the file.

    The notes name projects by their code (P6's Project ID), never by proj_id: they are shown on the pages.
    """
    rows = file_projects.set_index("proj_id")
    pointer = str(rows.loc[project_id, "sum_base_proj_id"]) if project_id in rows.index else ""
    if not pointer:
        return FileBaseline("", "", False, "")
    if pointer == project_id:
        return FileBaseline(pointer, "", False, "the pointer names the analysed project itself")
    if pointer not in rows.index:
        return FileBaseline(pointer, "", False, "the project it names is not in the file")
    return _named_baseline(rows, pointer, project_id)


def _named_baseline(rows: pd.DataFrame, pointer: str, project_id: str) -> FileBaseline:
    """Return the baseline for a pointer that names another project of the file."""
    target = rows.loc[pointer]
    code = target["proj_short_name"]
    if target["tasks"] == 0:
        return FileBaseline(pointer, code, False, f"project {code} has no tasks")
    origin = str(target["orig_proj_id"])
    if origin and origin != project_id:
        source = rows.loc[origin, "proj_short_name"] if origin in rows.index else "a project not in the file"
        note = f"project {code} was copied from {source}, not from the analysed project"
        return FileBaseline(pointer, code, False, note)
    return FileBaseline(pointer, code, True, "", str(target["last_baseline_update_date"]))
