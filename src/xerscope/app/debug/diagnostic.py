"""The tables of the Debug page: what xerscope read from the file and what it decided.

Reads only: ``Snapshot``, ``analysis.schedule.cpm.Options`` and ``schedule``, the integrity comparisons,
the P6 standard. Nothing here computes a date or a count of the schedule; the page shows these frames and
``Anonymizer.zip_frames`` hands them out.

The user asks for the diagnostic of one update; they get one table per file of the zip
(``diagnostic_frames``), "01_options" to "13_calendar_exceptions". A file with a logic loop has no
block 2 or 3, and one line, "02_03_not_recalculated", says so.

The tables are made in one module per subject, and named here again for the page and the commands:
``scheduling_tables`` (blocks 1 to 3, with ``expected_finish_forms`` and ``recalculation_departures``),
``standard_parameters`` (4), ``baseline_tables`` (1b, 5), ``calendar_tables`` (5, 13), ``file_tables``
(6, 7, 9), ``project_settings`` (11) and ``p6_export`` (10).
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from xerscope.analysis.against_baseline.evm import etc_settings, etc_technique_counts, pv_labor_check
from xerscope.analysis.quality.audit import step_rows
from xerscope.analysis.quality.standards import Standard, builtin_standards
from xerscope.analysis.schedule.baseline import Baseline
from xerscope.analysis.schedule.cpm import ScheduleError
from xerscope.app.base.xer_columns import (
    NOT_IN_DATA_MAP,
    TASK_DATE_LABELS,
    task_date_columns_table,
    xer_columns_table,
)
from xerscope.app.debug.baseline_tables import (
    ANALYSED,
    BASELINE_OF_ANALYSED,
    baseline_pointers,
    baseline_table,
    guid_match_table,
    projects_table,
    renumbered_table,
)
from xerscope.app.debug.calendar_tables import (
    calendar_detail_frames,
    calendar_exceptions_table,
    calendar_summary_table,
    calendar_week_table,
    calendars_table,
    exception_kind,
    working_hours_of,
    working_periods_text,
)
from xerscope.app.debug.expected_finish_forms import expected_finish_forms
from xerscope.app.debug.file_tables import (
    ABSENT,
    assignment_dates_table,
    costs_table,
    finish_table,
    leveling_table,
    udf_fields_table,
    xer_tables_table,
)
from xerscope.app.debug.p6_export import (
    P6_EXPORT_FIELDS,
    P6_EXPORT_SUFFIXES,
    PV_P6_TOLERANCE_HR,
    compare_p6_export,
    p6_export_columns,
    p6_export_frame,
    p6_export_header,
    p6_number,
    pv_p6_frames,
    read_p6_export,
)
from xerscope.app.debug.project_settings import (
    project_settings_meaning_table,
    project_settings_table,
)
from xerscope.app.debug.recalculation_departures import (
    departure_forms,
    departure_funnel,
    departures,
)
from xerscope.app.debug.scheduling_tables import (
    DEFAULTED,
    FROM_FILE,
    assignments_table,
    expected_finish_table,
    options_comparison,
    options_table,
    recalculation_table,
)
from xerscope.app.debug.standard_parameters import check_parameters
from xerscope.xer.model import Snapshot

__all__ = [
    "ABSENT",
    "ANALYSED",
    "BASELINE_OF_ANALYSED",
    "DEFAULTED",
    "FROM_FILE",
    "NOT_RECALCULATED",
    "P6_EXPORT_FIELDS",
    "P6_EXPORT_SUFFIXES",
    "PV_P6_TOLERANCE_HR",
    "assignment_dates_table",
    "assignments_table",
    "baseline_pointers",
    "baseline_table",
    "calendar_detail_frames",
    "calendar_exceptions_table",
    "calendar_summary_table",
    "calendar_week_table",
    "calendars_table",
    "check_parameters",
    "compare_p6_export",
    "costs_table",
    "diagnostic_frames",
    "exception_kind",
    "expected_finish_table",
    "finish_table",
    "guid_match_table",
    "leveling_table",
    "options_comparison",
    "options_table",
    "own_text",
    "p6_export_columns",
    "p6_export_frame",
    "p6_export_header",
    "p6_number",
    "project_settings_meaning_table",
    "project_settings_table",
    "projects_table",
    "pv_p6_frames",
    "read_p6_export",
    "recalculation_table",
    "renumbered_table",
    "udf_fields_table",
    "working_hours_of",
    "working_periods_text",
    "xer_tables_table",
]

NOT_RECALCULATED = "02_03_not_recalculated"  # in place of blocks 2 and 3, when the file cannot be scheduled


def diagnostic_frames(
    snapshot: Snapshot,
    baseline: Baseline | None,
    standard: Standard,
    anonymous: bool = False,
    updates: Iterable[str] = (),
    guid_link: bool = False,
) -> dict[str, pd.DataFrame]:
    """Blocks 1 to 9, 11 and 13, named as the files of the diagnostic zip (block 10 is ``pv_p6_frames``).
    ``anonymous``: no file name in them. ``updates``, ``guid_link``: block 5 (``baseline_table``)."""
    project_finish, latest_finishes = finish_table(snapshot)
    ev_settings = etc_settings(snapshot)
    pv_totals, pv_by_status = pv_labor_check(snapshot, baseline)
    return {
        "01_options": options_table(snapshot),
        "01b_projects": projects_table(snapshot),
        **_recalculation_or_why_not(snapshot, anonymous),
        "04_check_parameters": check_parameters(standard),
        "05_baseline": baseline_table(snapshot, baseline, anonymous, updates, guid_link),
        "05_calendars": calendars_table(snapshot),
        "06_leveling": leveling_table(snapshot),
        "06_project_finish": project_finish,
        "06_latest_finishes": latest_finishes,
        "07_costs": costs_table(snapshot),
        "08_ev_settings": ev_settings,
        "08_etc_techniques": etc_technique_counts(ev_settings),
        "09_xer_tables": xer_tables_table(snapshot),
        "09_xer_columns": xer_columns_table(snapshot),
        "09_task_dates": task_date_columns_table(snapshot),
        "09_udf_fields": udf_fields_table(snapshot, anonymous),
        "09_pv_labor_check": pv_totals,
        "09_pv_labor_by_status": pv_by_status,
        "09_assignment_dates": assignment_dates_table(snapshot),
        "11_project_settings": project_settings_table(snapshot),
        **calendar_detail_frames(snapshot, anonymous),
    }


def _recalculation_or_why_not(snapshot: Snapshot, anonymous: bool) -> dict[str, pd.DataFrame]:
    """Blocks 2 and 3; for a file that cannot be scheduled (a logic loop), one line that says so.

    ``anonymous``: the line leaves out the error, which names tasks.
    """
    try:
        return _recalculation_frames(snapshot)
    except ScheduleError as error:
        reason = "This file cannot be scheduled: blocks 2 and 3 have no file."
        return {NOT_RECALCULATED: pd.DataFrame([{"reason": reason, "error": "" if anonymous else str(error)}])}


def _recalculation_frames(snapshot: Snapshot) -> dict[str, pd.DataFrame]:
    """Blocks 2 and 3: the tables that need the scheduling pass."""
    return {
        "02_expected_finish": expected_finish_table(snapshot),
        "02b_expected_finish_forms": expected_finish_forms(snapshot),
        "03_int01_recalculation": recalculation_table(snapshot),
        "03a_departure_steps": pd.DataFrame(step_rows(departure_funnel(snapshot))).astype(
            {"removed": "Int64", "left": "Int64"}  # counts: whole numbers, blank on the start row
        ),
        "03b_departures": departures(snapshot),
        "03c_departure_forms": departure_forms(snapshot),
        "03_int03_assignments": assignments_table(snapshot),
    }


def own_text() -> dict[str, frozenset[str]]:
    """Per table of the Debug zip, the column names and cells that come from the package alone: the
    check parameters of the packaged P6 standard. ``Anonymizer.zip_frames`` writes them as they are;
    a cell a custom standard or a changed target writes differently is checked like any other."""
    packaged = check_parameters(builtin_standards()["P6"])
    cells = (str(value) for value in packaged.astype(str).to_numpy().ravel())
    labels = [*TASK_DATE_LABELS, *TASK_DATE_LABELS.values(), NOT_IN_DATA_MAP]
    return {"04_check_parameters": frozenset([*map(str, packaged.columns), *cells]), "09_task_dates": frozenset(labels)}
