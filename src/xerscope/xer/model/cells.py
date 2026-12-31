"""Cells of an XER table, which are all text, read as dates and numbers, and the columns a table must have."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .. import validate
from ..parser import XerError

# Dates outside this range read as blank: P6 exports span years, not centuries (the reference
# exports: 2000-2027), and pandas timestamps end in 2262, where calendar arithmetic overflows.
EARLIEST_DATE, LATEST_DATE = pd.Timestamp("1900-01-01"), pd.Timestamp("2200-01-01")

# A date names its year, month and day: ISO 8601 also reads "2080" (a number shifted into a date
# column) or "2026-03" as a date.
YEAR_MONTH_DAY = r"\s*\d{4}(?:-\d{2}-\d{2}|\d{4})"


def to_datetime(values: pd.Series) -> pd.Series:
    """Return the dates of an XER column; blank, unreadable, time-zoned or out-of-range cells are NaT.

    XER dates are "YYYY-MM-DD HH:MM"; ISO 8601 also tolerates an exporter adding seconds.
    """
    written_as_a_date = values.astype(str).str.match(YEAR_MONTH_DAY)
    values = values.where(written_as_a_date, None)
    dates = _parse_iso_8601(values)
    in_range = (dates >= EARLIEST_DATE) & (dates < LATEST_DATE)
    return dates.where(in_range)


def _parse_iso_8601(values: pd.Series) -> pd.Series:
    try:
        return pd.to_datetime(values, format="ISO8601", errors="coerce")
    except ValueError:
        # One cell with a time-zone offset among naive ones: pandas refuses the column even with
        # errors="coerce" ("Mixed timezones"). Such a cell reads as NaT (validate.blank_timezones
        # does the same on the model's tables, with a warning).
        naive = values.mask(validate.timezone_cells(values))
        return pd.to_datetime(naive, format="ISO8601", errors="coerce")


def parse_date(value: object) -> pd.Timestamp | None:
    """Return the date of one cell as ``to_datetime`` reads it, None for NaT."""
    timestamp = to_datetime(pd.Series([value])).iloc[0]
    return None if pd.isna(timestamp) else timestamp


def to_number(values: pd.Series) -> pd.Series:
    """Return the numbers of an XER column; blank, unreadable or infinite ("1e400") cells are NaN."""
    is_filled = values.astype(str).str.strip() != ""
    numbers = pd.to_numeric(values.where(is_filled, None), errors="coerce")
    return numbers.mask(np.isinf(numbers))


def ensure_columns(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Add to ``frame``, in place, the ``columns`` it lacks, blank, and return it."""
    for column in columns:
        if column not in frame.columns:
            frame[column] = ""
    return frame


def require_columns(frame: pd.DataFrame, source: str, table: str, columns: list[str]) -> None:
    """Raise a XerError for the first of ``columns`` that ``table`` lacks (identity columns: no default)."""
    for column in columns:
        if column not in frame.columns:
            raise XerError(f"{source}: table {table} has no column {column}")


def require_unique(frame: pd.DataFrame, source: str, table: str, column: str) -> None:
    """Raise a XerError when the key ``column`` repeats: P6 writes each key once.

    Every other table points at it, so a lookup would fail or pick one of the rows.
    """
    repeated = frame[column][frame[column].duplicated()].unique()
    if len(repeated):
        raise XerError(f"{source}: table {table} has duplicate {column} {sorted(map(str, repeated))[:3]}")


def filled_cells(table: pd.DataFrame) -> dict[str, int]:
    """Return, per column of a table as read (strings), the rows whose cell is not blank."""
    # a loop over the values: several pandas operations a column cost more than the cells of a small file
    return {column: _filled_count(table[column].tolist()) for column in table}


def _filled_count(cells: list) -> int:
    return sum(1 for cell in cells if isinstance(cell, str) and cell.strip())
