"""What a file would be read as, from PROJECT and TASK alone: the folder picker lists files with it."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ...load_warnings import LoadWarning
from ...parser import RawXer, XerError
from .selection import data_date, select_project
from .tables import project_table, task_table

# What read_header needs from a file: PROJECT (a few rows) whole, the identity columns of TASK.
HEADER_TABLES = {"PROJECT": None, "TASK": ("task_id", "task_code", "proj_id")}

INCOMPLETE = "incomplete file, no %E end line (still being copied, or cut short)"


@dataclass(frozen=True)
class FileHeader:
    """What build_snapshot would take from a file, read from PROJECT and TASK only."""

    source: str
    project_code: str  # the project build_snapshot takes by default
    selected_by: str
    project_task_counts: dict[str, int]  # TASK rows by proj_id
    data_date: pd.Timestamp | None
    data_date_source: str
    project_codes: dict[str, str] = field(default_factory=dict)  # proj_id -> project code


def read_header(raw: RawXer, project_id: str | None = None) -> FileHeader:
    """Return the project ``project_id`` of the file, else its default one, and its data date.

    The rules of build_snapshot, from PROJECT and TASK alone (a RawXer parsed with
    ``keep=HEADER_TABLES`` is enough). A file cut short (no %E end line) is refused, as
    build_snapshot refuses it.
    """
    require_ended(raw)
    warnings: list[LoadWarning] = []
    projects = project_table(raw, warnings)
    all_tasks = task_table(raw, projects, warnings)
    project_id = project_id if project_id in set(projects["proj_id"]) else None
    choice = select_project(raw.source, projects, all_tasks, warnings, project_id=project_id)
    date, date_column = data_date(choice.row)
    return FileHeader(
        raw.source,
        choice.row["proj_short_name"],
        choice.selected_by,
        choice.task_counts,
        date,
        date_column,
        choice.codes,
    )


def require_ended(raw: RawXer) -> None:
    """Refuse a file cut short.

    The last row read may be cut and the tables after it lost, so no number of it can be trusted.
    """
    if not raw.ended:
        raise XerError(f"{raw.source}: {INCOMPLETE}")
