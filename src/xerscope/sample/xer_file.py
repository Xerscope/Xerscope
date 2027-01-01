"""How one weekly file is written, and where its dates and floats come from.

The day-based forward pass (``early_dates``) drives the week-by-week progress; what the files carry
(early and late dates, float, remaining dates) is recalculated with ``analysis.schedule.cpm``, so the
demo passes the same integrity check a real P6 export does. So the file is written, read, recalculated
and written again.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from ..config import DATE_FMT
from .date_texts import stamp
from .tables import XER_TASKRSRC_FIELDS, Table
from .task_rows import XER_TASK_FIELDS

ASSIGNMENT_DATES = {  # column of the recalculated assignments -> TASKRSRC column P6 stores it in
    "restart": "restart_date",
    "reend": "reend_date",
    "rem_late_start": "rem_late_start_date",
    "rem_late_end": "rem_late_end_date",
}


def write_xer(path: Path, tables: dict[str, Table], export_date: date) -> None:
    """Write the tables as an XER file, in cp1252 with CRLF line ends."""
    header = f"ERMHDR\t23.12\t{export_date:{DATE_FMT}}\tProject\tadmin\tPlanner\tdbxDatabaseNoName"
    lines = [f"{header}\tProject Management\tEUR"]
    for name, table in tables.items():
        lines.append(f"%T\t{name}")
        lines.append("%F\t" + "\t".join(table.columns))
        lines.extend(_row_line(row) for row in table.rows)
    lines.append("%E")
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))


def _row_line(row: list) -> str:
    """One %R line; None is written blank."""
    return "%R\t" + "\t".join("" if value is None else str(value) for value in row)


def store_p6_dates(path: Path, tables: dict[str, Table], export_date: date) -> None:
    """Replace the simulation's dates by the validated P6-style CPM, as P6 would store them.

    ``path`` holds the file just written from ``tables``; it is written again.
    """
    from ..analysis.schedule.cpm import schedule
    from ..xer import load_snapshot

    recomputed = schedule(load_snapshot(path))
    _store_task_dates(tables["TASK"].rows, recomputed.frame)
    _store_assignment_dates(tables["TASKRSRC"].rows, recomputed.assignments.set_index("taskrsrc_id"))
    project = tables["PROJECT"]
    project.rows[0][project.columns.index("scd_end_date")] = stamp(recomputed.frame["ef"].max())
    write_xer(path, tables, export_date)


def _store_task_dates(task_rows: list[list], recomputed: pd.DataFrame) -> None:
    """Dates, floats and Longest Path flag of every open activity, written in its TASK row."""
    position = {column: index for index, column in enumerate(XER_TASK_FIELDS)}
    for row in task_rows:
        code, status = row[position["task_code"]], row[position["status_code"]]
        if code not in recomputed.index or status == "TK_Complete":
            continue
        dates = recomputed.loc[code]
        for column, text in _task_dates(dates, status).items():
            row[position[column]] = text


def _task_dates(dates: pd.Series, status: str) -> dict[str, str]:
    """Return the TASK columns the recalculation gives for one open activity, as text."""
    texts = {
        "early_start_date": stamp(dates["remaining_start"]),  # P6 stores the remaining start
        "early_end_date": stamp(dates["ef"]),
        "late_start_date": stamp(dates["ls"]),
        "late_end_date": stamp(dates["lf"]),
        "total_float_hr_cnt": f"{dates['tf_hr']:g}",
        "free_float_hr_cnt": f"{dates['ff_hr']:g}",
        "driving_path_flag": "Y" if dates["longest_path"] else "N",
    }
    if status == "TK_Active":
        texts["restart_date"] = stamp(dates["remaining_start"])
        texts["reend_date"] = stamp(dates["ef"])
    return texts


def _store_assignment_dates(assignment_rows: list[list], recomputed: pd.DataFrame) -> None:
    """Remaining dates of every assignment recalculated, written in its TASKRSRC row."""
    position = {column: index for index, column in enumerate(XER_TASKRSRC_FIELDS)}
    for row in assignment_rows:
        taskrsrc_id = str(row[position["taskrsrc_id"]])
        if taskrsrc_id not in recomputed.index:
            continue
        dates = recomputed.loc[taskrsrc_id]
        for computed_column, stored_column in ASSIGNMENT_DATES.items():
            row[position[stored_column]] = stamp(dates[computed_column])
