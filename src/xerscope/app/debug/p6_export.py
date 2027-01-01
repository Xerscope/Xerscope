"""Block 10 of the Debug page and ``pv-compare``: PV labour units against a P6 Activities export.

The user saves the P6 view as CSV; the columns are found by their header and the cells read as P6 writes
them: "1.234,5 h" is 1234.5, and a date "02-Nov-26 A" loses its actual mark. Rows without an Activity ID
(totals, band rows) are counted and set aside.

In order: reading the file, choosing its columns, reading its cells, then the comparison.
"""

from __future__ import annotations

import codecs
import csv
import io
import math
import re
import warnings

import pandas as pd

from xerscope.analysis.against_baseline.evm import (
    PV_P6_OPTIONAL,
    PV_P6_REQUIRED,
    PV_P6_TOLERANCE_HR,
    PvComparison,
    pv_p6_comparison,
)
from xerscope.analysis.schedule.baseline import Baseline
from xerscope.app.base.table_filters import THOUSANDS_COMMA
from xerscope.xer.model import Snapshot

# Block 10: PV labour units against a P6 Activities export. Field -> header names accepted (matched
# without case or extra spaces), required. The page offers a choice of column for a field not found.
P6_EXPORT_FIELDS = {
    "task_code": (("Activity ID",), True),
    "pv_hr": (("Planned Value Labor Units",), True),
    "ev_hr": (("Earned Value Labor Units",), True),
    "schedule_pct": (("Schedule % Complete",), True),
    "bl_hr": (("BL Project Labor Units", "Budgeted Labor Units"), False),
    "status": (("Activity Status",), False),
    "bl_start": (("BL Project Start",), False),
    "bl_finish": (("BL Project Finish",), False),
    "start": (("Planned Start",), False),
    "finish": (("Planned Finish",), False),
}

assert set(PV_P6_OPTIONAL) | {"task_code", *PV_P6_REQUIRED} == set(P6_EXPORT_FIELDS)

P6_NUMBER_FIELDS = ["pv_hr", "ev_hr", "schedule_pct", "bl_hr"]

P6_EXPORT_SUFFIXES = ["csv"]

# P6 marks actual dates "A" and constraint dates "*". The look-behind tries each run of blanks once.
_P6_DATE_FLAG = re.compile(r"(?<!\s)\s*[A*]$")


def read_p6_export(name: str, content: bytes) -> pd.DataFrame:
    """Return the text cells of a P6 Activities export saved as CSV, headers with single spaces.

    Comma, semicolon or tab. XLSX is not read: no Excel reader is among the dependencies.
    Raises ValueError for any file that is not a CSV table: nothing of the content is in the message.
    """
    if not name.lower().endswith(".csv"):
        raise ValueError("Only .csv exports are read: save the P6 view as CSV.")
    try:
        return _export_table(_csv_cells(_decoded(content)))
    except (UnicodeDecodeError, ValueError, csv.Error, pd.errors.ParserError, pd.errors.ParserWarning) as error:
        raise ValueError("The file cannot be read as a CSV table.") from error


def _decoded(content: bytes) -> str:
    """Return the text of the file: UTF-16 with its byte order mark, else UTF-8, else Windows-1252."""
    if content[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):  # Excel's "Unicode Text"
        return content.decode("utf-16")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _csv_cells(text: str) -> list[list[str]]:
    """Return the rows of cells, the header first, the separator guessed."""
    with warnings.catch_warnings():
        # a row longer than the header: refused, never read with its first fields as the index
        warnings.simplefilter("error", pd.errors.ParserWarning)
        raw = pd.read_csv(
            io.StringIO(text), sep=None, engine="python", dtype=str, keep_default_na=False, index_col=False
        )
    # a row shorter than the header: its missing cells blank
    return [list(raw.columns)] + raw.fillna("").to_numpy().tolist()


def _export_table(rows: list[list[str]]) -> pd.DataFrame:
    """Return the rows as a table.

    Blank rows are left out, and of the columns the first of each non-blank header is kept.
    """
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise ValueError("The export has no header row and data row.")
    frame = pd.DataFrame(rows[1:], columns=[_header(name) for name in rows[0]], dtype=str)
    return frame.loc[:, ~frame.columns.duplicated() & (frame.columns != "")]


def _header(name: object) -> str:
    """Return a header with single spaces."""
    return " ".join(str(name).split())


def p6_export_header(raw: pd.DataFrame, header: str) -> str | None:
    """Return the column of ``raw`` that ``header`` names, None when it holds none.

    The exact one, else one that differs by letter case and spaces only.
    """
    if header in raw.columns:
        return header
    return {_header(column).casefold(): column for column in raw.columns}.get(_header(header).casefold())


def p6_export_columns(raw: pd.DataFrame, chosen: dict[str, str] | None = None) -> dict[str, str | None]:
    """Return the column of ``raw`` for each field of ``P6_EXPORT_FIELDS``.

    The one ``chosen``, else the first accepted header present, else None.
    """
    present = {_header(column).casefold(): column for column in raw.columns}
    columns: dict[str, str | None] = {}
    for field, (names, _required) in P6_EXPORT_FIELDS.items():
        picked = (chosen or {}).get(field)
        found = [present[name.casefold()] for name in names if name.casefold() in present]
        if picked in raw.columns:
            columns[field] = picked
        else:
            columns[field] = found[0] if found else None
    return columns


def p6_export_frame(raw: pd.DataFrame, columns: dict[str, str | None]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the export as ``pv_p6_comparison`` reads it, indexed by Activity ID, and what was set aside.

    ``rows_without_id`` (totals, band rows), ``duplicate_ids`` (the first row is kept) and
    ``unreadable_values`` (cells that are not blank and not a number). ValueError if a required column
    is missing.
    """
    _refuse_missing_columns(columns)
    used = {field: column for field, column in columns.items() if column}
    frame = raw[list(used.values())].set_axis(list(used), axis=1)
    frame = frame.assign(task_code=frame["task_code"].str.strip())
    with_id = frame[frame["task_code"] != ""]
    unique = with_id[~with_id["task_code"].duplicated()]
    unique, unreadable = _numbers_read(unique)
    unique = _date_flags_removed(unique)
    notes = {
        "rows_without_id": len(frame) - len(with_id),
        "duplicate_ids": len(with_id) - len(unique),
        "unreadable_values": unreadable,
    }
    return unique.set_index("task_code"), notes


def _refuse_missing_columns(columns: dict[str, str | None]) -> None:
    """Raise ValueError naming the required fields that have no column."""
    missing = [field for field, (_names, required) in P6_EXPORT_FIELDS.items() if required and not columns.get(field)]
    if missing:
        raise ValueError(f"Column to choose: {', '.join(missing)}.")


def _numbers_read(activities: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Return the number columns as numbers, and how many cells that are not blank could not be read."""
    unreadable = 0
    for field in P6_NUMBER_FIELDS:
        if field in activities:
            text = activities[field].str.strip()
            number = text.map(p6_number)
            unreadable += int((number.isna() & (text != "")).sum())
            activities = activities.assign(**{field: number})
    return activities, unreadable


def _date_flags_removed(activities: pd.DataFrame) -> pd.DataFrame:
    """Return the date columns without P6's actual and constraint marks."""
    for field in ["bl_start", "bl_finish", "start", "finish"]:
        if field in activities:
            activities = activities.assign(**{field: activities[field].str.replace(_P6_DATE_FLAG, "", regex=True)})
    return activities


def p6_number(text: object) -> float:
    """Return a P6 number as displayed, NaN where blank or unreadable.

    Thousands separator (1,234.5 or 1.234,5), decimal comma (12,5), "%" and "h" suffix, spaces.
    """
    cleaned = re.sub(r"[\s\u00a0\u202f%]", "", str(text)).removesuffix("h").removesuffix("H")
    try:
        number = float(_with_decimal_point(cleaned))
    except ValueError:
        return float("nan")
    return number if math.isfinite(number) else float("nan")


def _with_decimal_point(digits: str) -> str:
    """Return the number without thousands separators, its decimal sign a point.

    With both signs, the last one is the decimal sign.
    """
    if "," in digits and "." in digits:
        decimal = "," if digits.rfind(",") > digits.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        return digits.replace(thousands, "").replace(decimal, ".")
    if "," in digits and THOUSANDS_COMMA.fullmatch(digits):
        return digits.replace(",", "")
    return digits.replace(",", ".")


def compare_p6_export(
    snapshot: Snapshot,
    baseline: Baseline,
    raw: pd.DataFrame,
    columns: dict[str, str | None],
    tolerance_hr: float = PV_P6_TOLERANCE_HR,
    p6_total_pv_hr: float | None = None,
) -> tuple[PvComparison, dict[str, int]]:
    """Return the comparison of ``pv_p6_comparison`` on the export ``raw``, and what was set aside reading it."""
    p6, notes = p6_export_frame(raw, columns)
    return pv_p6_comparison(snapshot, baseline, p6, tolerance_hr, p6_total_pv_hr), notes


def pv_p6_frames(comparison: PvComparison) -> dict[str, pd.DataFrame]:
    """Return block 10 as the files of the diagnostic zip: counts and hours, no activity code or name."""
    return {
        "10_pv_p6_totals": comparison.totals,
        "10_pv_p6_by_schedule_pct": comparison.cross,
        "10_pv_p6_gap_causes": comparison.causes,
        "10_pv_p6_by_calendar": comparison.by_calendar,
    }
