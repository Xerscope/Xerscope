"""The calendars of the file, each with the holidays of its base calendar, and their hours per day.

Example: calendar 2 has calendar 1 as its base, and calendar 1 takes Friday 3 April 2026 off: calendar 2 takes it
off too, and a warning says "1 holiday or exception inherited from base calendar 1".
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

from ....config import Settings
from ... import validate
from ...calendar import LIMIT_MARK, WorkCalendar
from ...load_warnings import CALENDARS, LIMITS, LoadWarning
from ...parser import RawXer
from ..cells import ensure_columns, require_columns, require_unique, to_number


@dataclass(frozen=True)
class FileCalendars:
    """The CALENDAR table and what is read from it, by calendar id."""

    table: pd.DataFrame  # without clndr_data: parsed, and the blob is large
    hours_per_day: pd.Series
    work_calendars: dict[str, WorkCalendar]


def read_calendars(raw: RawXer, settings: Settings, warnings: list[LoadWarning]) -> FileCalendars:
    """Return the calendars of the file.

    What ``WorkCalendar.from_row`` had to infer or repair in a row (a work week the blob does not
    give, a day under a minute) is one warning per calendar, under LIMITS when xerscope reads it apart
    from P6 (``calendar.LIMIT_MARK``).
    """
    table = raw.table("CALENDAR")
    if table.empty:
        return FileCalendars(table, pd.Series(dtype=float), {})
    table = _typed_table(raw, table, settings, warnings)
    work_calendars = {
        str(row["clndr_id"]): WorkCalendar.from_row(row, settings.default_hours_per_day) for _, row in table.iterrows()
    }
    _warn_of_notes(work_calendars, raw.source, warnings)
    # one reading of "hours per day": the calendar's own (a missing or zero count is the default)
    hours_per_day = pd.Series(
        {clndr_id: calendar.hours_per_day for clndr_id, calendar in work_calendars.items()}, dtype=float
    )
    work_calendars = _inherit_base_exceptions(table, work_calendars, raw.source, warnings)
    validate.refuse_closed_calendars(work_calendars, raw.source)  # after the bases: one of them can close it
    return FileCalendars(table.drop(columns=["clndr_data"]), hours_per_day, work_calendars)


def _typed_table(raw: RawXer, table: pd.DataFrame, settings: Settings, warnings: list[LoadWarning]) -> pd.DataFrame:
    """CALENDAR with its key checked and day_hr_cnt as a number."""
    require_columns(table, raw.source, "CALENDAR", ["clndr_id"])
    require_unique(table, raw.source, "CALENDAR", "clndr_id")
    table = ensure_columns(table.copy(), ["clndr_name", "day_hr_cnt", "week_hr_cnt", "clndr_data"])
    written_hours = table["day_hr_cnt"]
    table["day_hr_cnt"] = to_number(written_hours)
    validate.unreadable_cells(
        written_hours,
        table["day_hr_cnt"],
        "CALENDAR.day_hr_cnt",
        table["clndr_id"],
        raw.source,
        warnings,
        used_instead=f"{settings.default_hours_per_day:g} h/day",
    )
    return table


def _warn_of_notes(work_calendars: dict[str, WorkCalendar], source: str, warnings: list[LoadWarning]) -> None:
    for calendar in work_calendars.values():
        if calendar.notes:
            notes = "; ".join(calendar.notes)
            category = LIMITS if LIMIT_MARK in notes else CALENDARS
            message = f"calendar {calendar.clndr_id} ({calendar.name}): {notes}"
            warnings.append(LoadWarning(category, message, source))


def _inherit_base_exceptions(
    table: pd.DataFrame, work_calendars: dict[str, WorkCalendar], source: str, warnings: list[LoadWarning]
) -> dict[str, WorkCalendar]:
    """Each calendar with the holidays and exceptions of its base (``CALENDAR.base_clndr_id``) added.

    Those of the base's base too; on a date two carry, the calendar's own exception wins. The work week
    stays the calendar's own. Each calendar that gains exceptions is named in ``warnings``. Sources:
    docs/architecture.md, "2. `xer/model/`: what P6 means".
    """
    if "base_clndr_id" not in table.columns:
        return work_calendars
    base_of = {
        str(clndr_id): str(base)
        for clndr_id, base in zip(table["clndr_id"], table["base_clndr_id"], strict=True)
        if isinstance(base, str) and base.strip()
    }
    inheriting = dict(work_calendars)
    for clndr_id, calendar in work_calendars.items():
        chain = _base_chain(clndr_id, base_of, work_calendars, source, warnings)
        exceptions = _exceptions_along(chain, work_calendars)
        inherited = len(exceptions) - len(calendar.exceptions)
        if inherited:
            inheriting[clndr_id] = replace(calendar, exceptions=exceptions)
            warnings.append(_inherited_warning(clndr_id, inherited, chain[1], source))
    return inheriting


def _base_chain(
    clndr_id: str,
    base_of: dict[str, str],
    work_calendars: dict[str, WorkCalendar],
    source: str,
    warnings: list[LoadWarning],
) -> list[str]:
    """Return a calendar, its base, the base's base and so on.

    The chain stops, with a warning, on a base that is already in it or that is not in the file.
    """
    chain = [clndr_id]
    base = base_of.get(clndr_id)
    while base is not None:
        if base in chain:
            message = f"calendar {clndr_id}: loop of base calendars {[*chain, base]}"
            warnings.append(LoadWarning(CALENDARS, message, source))
            break
        if base not in work_calendars:
            message = f"calendar {chain[-1]}: base calendar {base} is not in the file"
            warnings.append(LoadWarning(CALENDARS, message, source))
            break
        chain.append(base)
        base = base_of.get(base)
    return chain


def _exceptions_along(chain: list[str], work_calendars: dict[str, WorkCalendar]) -> dict:
    """Return the exceptions by date of ``chain``: the farthest base first, the calendar's own last."""
    exceptions: dict = {}
    for clndr_id in reversed(chain):
        exceptions.update(work_calendars[clndr_id].exceptions)
    return exceptions


def _inherited_warning(clndr_id: str, inherited: int, base: str, source: str) -> LoadWarning:
    counted = "1 holiday or exception" if inherited == 1 else f"{inherited} holidays or exceptions"
    return LoadWarning(CALENDARS, f"calendar {clndr_id}: {counted} inherited from base calendar {base}", source)
