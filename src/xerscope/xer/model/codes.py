"""The codes P6 writes in an XER, the P6 name of each, and how a code in another spelling is read."""

from __future__ import annotations

from collections.abc import Collection, Mapping

import pandas as pd

from ..load_warnings import CODES, LoadWarning
from .inputs import BuildInputs

STATUS = {"TK_NotStart": "Not started", "TK_Active": "In progress", "TK_Complete": "Complete"}
TASK_TYPE = {
    "TT_Task": "Task dependent",
    "TT_Rsrc": "Resource dependent",
    "TT_LOE": "Level of effort",
    "TT_Mile": "Start milestone",
    "TT_StartMile": "Start milestone",  # non-standard alias seen in third-party exports
    "TT_FinMile": "Finish milestone",
    "TT_WBS": "WBS summary",
}
START_MILESTONES = frozenset({"TT_Mile", "TT_StartMile"})
# TASK.complete_pct_type, P6's "% Complete Type"
PCT_COMPLETE_TYPE = {"CP_Phys": "Physical", "CP_Drtn": "Duration", "CP_Units": "Units"}
# TASKRSRC / RSRC rsrc_type, P6's "Resource Type"; "role" and "" are role assignments (content/resources.py)
RSRC_TYPE = {"RT_Labor": "Labor", "RT_Equip": "Nonlabor", "RT_Mat": "Material", "role": "Role", "": "Role"}
LAG_CALENDARS = {"rcal_Predecessor", "rcal_Successor", "rcal_24Hour", "rcal_ProjDefault"}
# SCHEDOPTIONS.sched_float_type; which float each one reports is FLOAT_TYPE of analysis/schedule/cpm/options.py
FLOAT_TYPES = ("FT_FF", "FT_SS", "FT_Min", "FT_Start", "FT_Total")
CRITICAL_PATH_TYPES = ("CT_TotFloat", "CT_DrivPath")
# SCHEDOPTIONS column -> (the codes P6 writes, how an unknown one reads). No reading: any other
# value keeps its own meaning (analysis/schedule/cpm/), so only the case is rewritten.
SCHEDOPTIONS_CODES = {
    "sched_calendar_on_relationship_lag": (LAG_CALENDARS, "successor activity calendar used"),
    "sched_float_type": (FLOAT_TYPES, "read as finish float"),
    "sched_retained_logic": (("Y", "N"), "read as not set"),
    "sched_progress_override": (("Y", "N"), "read as not set"),
    "sched_open_critical_flag": (("Y", "N"), "read as no"),
    "sched_lag_early_start_flag": (("Y", "N"), "read as no"),
    "sched_use_expect_end_flag": (("Y", "N"), "read as no"),
    "enable_multiple_longest_path_calc": (("Y", "N"), "read as no"),
    "sched_outer_depend_type": (("SD_Both", "SD_None"), None),
}
REL_TYPE = {"PR_FS": "FS", "PR_SS": "SS", "PR_FF": "FF", "PR_SF": "SF"}
# DCMA "hard" constraints = they can stop the network from moving (MSO, MFO, SNLT, FNLT).
HARD_CONSTRAINTS = frozenset({"CS_MSO", "CS_MSOB", "CS_MEO", "CS_MEOB", "CS_MANDSTART", "CS_MANDFIN"})
START_CONSTRAINTS = frozenset({"CS_MSO", "CS_MSOA", "CS_MSOB", "CS_MANDSTART"})
CONSTRAINT = {
    "CS_MSO": "Start on",
    "CS_MSOA": "Start on or after",
    "CS_MSOB": "Start on or before",
    "CS_MEO": "Finish on",
    "CS_MEOA": "Finish on or after",
    "CS_MEOB": "Finish on or before",
    "CS_MANDSTART": "Mandatory start",
    "CS_MANDFIN": "Mandatory finish",
    "CS_ALAP": "As late as possible",
}


def constraints_label(task: Mapping) -> str:
    """Return the primary and secondary constraint of ``task`` by their P6 names, "A + B"; "" without any."""
    codes = [task.get(column) for column in ("cstr_type", "cstr_type2")]
    return " + ".join(CONSTRAINT.get(code, code) for code in codes if isinstance(code, str) and code)


def codes_as_p6_writes(
    codes: pd.Series, known: Collection[str], column: str, reading: str, inputs: BuildInputs
) -> pd.Series:
    """Return ``codes`` with each code of ``known`` written in another case spelled as P6 writes it.

    'TT_TASK' reads as TT_Task, so that every flag derived from the code reads it. Each value rewritten,
    and each value that is no P6 code at all (kept, read as ``reading`` says), is one warning with its
    row count. ``column`` is "TABLE.column".
    """
    unknown = codes[~codes.isin(known)]
    p6_spelling = {str(code).casefold(): code for code in known}
    rewritten = unknown.astype(str).str.casefold().map(p6_spelling)
    _warn_of_codes(unknown, rewritten, column, reading, inputs)
    as_p6 = codes.copy()
    found = rewritten.dropna()
    as_p6.loc[found.index] = found
    return as_p6


def _warn_of_codes(written: pd.Series, rewritten: pd.Series, column: str, reading: str, inputs: BuildInputs) -> None:
    """One warning per value P6 does not write, in the order of the values.

    ``rewritten`` holds, row by row, the P6 code the value reads as, or NaN.
    """
    pairs = pd.DataFrame({"written": written, "p6_code": rewritten})
    rows_by_pair = pairs.value_counts(dropna=False, sort=False).sort_index()
    for (value, p6_code), count in rows_by_pair.items():
        message = _code_message(column, value, p6_code, reading)
        inputs.warnings.append(LoadWarning(CODES, message, inputs.source, int(count)))


def _code_message(column: str, value: object, p6_code: object, reading: str) -> str:
    if pd.isna(p6_code):
        name = repr(value) if value else "blank"
        return f"{column} {name} is not a P6 code: {reading}"
    return f"{column} {value!r} read as {p6_code}: P6 writes {p6_code!r}"


def option_as_p6_writes(
    written: str, known: Collection[str], column: str, reading: str | None, inputs: BuildInputs
) -> str:
    """Return one option code as ``codes_as_p6_writes`` reads it.

    A blank is silent, and without a ``reading`` so is a value that is no P6 code.
    """
    codes = {*known, ""}
    if reading is None and written.casefold() not in {code.casefold() for code in codes}:
        return written
    return codes_as_p6_writes(pd.Series([written]), codes, column, reading, inputs).iloc[0]
