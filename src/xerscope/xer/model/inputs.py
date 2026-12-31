"""What the build steps share once the project is chosen, and the typing of its columns with their warnings."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ...config import Settings
from .. import validate
from ..load_warnings import DATES, LoadWarning
from ..parser import RawXer
from .cells import to_datetime, to_number


@dataclass(frozen=True)
class BuildInputs:
    """The file's tables, the chosen project and the warning list, which every build step reads."""

    raw: RawXer
    all_tasks: pd.DataFrame  # TASK of every project in the file
    all_relationships: pd.DataFrame  # TASKPRED of every project in the file
    project_row: pd.Series
    hours_per_day: pd.Series  # by calendar id
    settings: Settings
    warnings: list[LoadWarning]  # appended to in run order: that order is observable
    # task_id of the TASK rows left out because their Activity ID repeats an earlier row of the project
    left_out_task_ids: set[str] = field(default_factory=set)
    # TASKRSRC or PROJCOST when its rows carry no quantity nor cost column
    tables_without_amounts: list[str] = field(default_factory=list)

    @property
    def source(self) -> str:
        """Return the name of the file."""
        return self.raw.source

    @property
    def project_id(self) -> str:
        """Return PROJECT.proj_id of the chosen project."""
        return self.project_row["proj_id"]

    @property
    def fallback_hours_per_day(self) -> float:
        """Return the hours per day of an activity whose calendar is not in the file.

        The chain of ``Snapshot.calendar``: the project's calendar, then the file's first calendar, then
        the standard one. MPXJ resolves it the same way (16.10: Task.getEffectiveCalendar ->
        ProjectFile.getDefaultCalendar -> ProjectCalendarContainer.findOrCreateDefaultCalendar); no
        Oracle page states it.
        """
        project_clndr_id = str(self.project_row.get("clndr_id") or "")
        if project_clndr_id in self.hours_per_day.index:
            return float(self.hours_per_day[project_clndr_id])
        if not self.hours_per_day.empty:
            return float(self.hours_per_day.iloc[0])
        return self.settings.default_hours_per_day


def type_dates(frame: pd.DataFrame, columns: list[str], table: str, inputs: BuildInputs) -> None:
    """Type the date ``columns`` of ``frame`` in place; a time-zoned cell reads as NaT, with a warning."""
    validate.blank_timezones(frame, columns, table, inputs.source, inputs.warnings)
    for column in columns:
        written = frame[column]
        frame[column] = to_datetime(written)
        validate.unreadable_cells(
            written, frame[column], f"{table}.{column}", _row_names(frame), inputs.source, inputs.warnings, DATES
        )


def type_numbers(frame: pd.DataFrame, columns: list[str], table: str, inputs: BuildInputs) -> None:
    """Type the number ``columns`` of ``frame`` in place; a filled cell read as blank is warned of."""
    for column in columns:
        written = frame[column]
        frame[column] = to_number(written)
        validate.unreadable_cells(
            written, frame[column], f"{table}.{column}", _row_names(frame), inputs.source, inputs.warnings
        )


def _row_names(frame: pd.DataFrame) -> pd.Series:
    """Return what names each row in a warning: its Activity ID, else its task_id, else its position."""
    for column in ("task_code", "task_id"):
        if column in frame.columns:
            return frame[column]
    return pd.Series(frame.index, index=frame.index)
