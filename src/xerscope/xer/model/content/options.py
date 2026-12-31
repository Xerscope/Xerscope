"""P6's scheduling options: what the file holds, and the names P6 gives them.

Example: sched_retained_logic "N" and sched_progress_override "N" read as ``progressed`` "actual_dates"; a blank
lag calendar reads as "rcal_Successor".
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

from ... import validate
from ...load_warnings import DATES, STRUCTURE, LoadWarning
from ..cells import parse_date, to_number
from ..codes import CRITICAL_PATH_TYPES, LAG_CALENDARS, SCHEDOPTIONS_CODES, option_as_p6_writes
from ..inputs import BuildInputs


@dataclass(frozen=True)
class ScheduleOption:
    """One scheduling option as P6 names it.

    Where it sits in ``Snapshot.options``, its name in the Schedule Options dialog, and the names of
    the values the file codes. Oracle P6 Professional 24 help, Schedule Options dialog box, General
    tab. A code the help does not name is shown as the file writes it.
    """

    keys: tuple[str, ...]
    name: str
    values: Mapping[str, str] = field(default_factory=dict)

    def value_name(self, value: object) -> object:
        """Return the P6 name of a coded value, else the value itself."""
        return self.values.get(value, value) if isinstance(value, str) else value


YES_NO = {"Y": "Yes", "N": "No"}
SCHEDULE_OPTIONS = [
    ScheduleOption(
        ("progressed",),
        "When scheduling progressed activities use",
        {"retained_logic": "Retained Logic", "progress_override": "Progress Override", "actual_dates": "Actual Dates"},
    ),
    ScheduleOption(
        ("lag_calendar",),
        "Calendar for scheduling Relationship Lag",
        {
            "rcal_Successor": "Successor Activity Calendar",
            "rcal_Predecessor": "Predecessor Activity Calendar",
            "rcal_24Hour": "24 Hour Calendar",
            "rcal_ProjDefault": "Project Default Calendar",
        },
    ),
    ScheduleOption(
        ("sched", "sched_float_type"),
        "Compute Total Float as",
        {"FT_SS": "Start Float", "FT_FF": "Finish Float", "FT_Min": "Smallest of Start Float and Finish Float"},
    ),
    ScheduleOption(("sched", "sched_open_critical_flag"), "Make open-ended activities critical", YES_NO),
    ScheduleOption(
        ("sched", "sched_lag_early_start_flag"),
        "Calculate start-to-start lag from",
        {"Y": "Early Start", "N": "Actual Start"},
    ),
    ScheduleOption(("sched", "sched_use_expect_end_flag"), "Use Expected Finish Dates", YES_NO),
    ScheduleOption(("sched", "sched_outer_depend_type"), "Relationships to and from other projects"),
    ScheduleOption(
        ("critical_path_type",),
        "Define critical activities as",
        {"CT_TotFloat": "Total Float less than or equal to", "CT_DrivPath": "Longest Path"},
    ),
    ScheduleOption(("critical_float_hr",), "Total Float less than or equal to (h)"),
    ScheduleOption(("must_finish_by",), "Must Finish By"),
]


@dataclass(frozen=True)
class _ProjectOptions:
    """The scheduling options P6 keeps on PROJECT."""

    critical_path_type: str
    critical_float_hr: float | None
    must_finish_by: pd.Timestamp | None


def scheduling_options(inputs: BuildInputs) -> dict:
    """Return ``Snapshot.options``: the P6 scheduling options that change how stored numbers must be read."""
    schedule_row = _schedule_options_row(inputs)
    _write_codes_as_p6(schedule_row, inputs)
    lag_calendar = _lag_calendar(schedule_row)
    progressed = _progressed_mode(schedule_row)
    project = _project_options(inputs)
    header = inputs.raw.header
    project_row = inputs.project_row
    return {
        "lag_calendar": lag_calendar,
        "progressed": progressed,
        "critical_path_type": project.critical_path_type,
        "critical_float_hr": project.critical_float_hr,
        "sched": schedule_row,  # the SCHEDOPTIONS row, its codes in P6's spelling: read by analysis.schedule.cpm
        # ERMHDR: P6 version and product that wrote the file ("" when the header leaves them out)
        "export": {"version": _header_field(header, 0), "product": _header_field(header, 6)},
        # the raw PROJECT fields the critical path values and Must Finish By come from: "" when blank
        "project": {key: project_row[key] for key in ("critical_path_type", "critical_drtn_hr_cnt", "plan_end_date")},
        "must_finish_by": project.must_finish_by,
    }


def _schedule_options_row(inputs: BuildInputs) -> dict[str, str]:
    """Return the SCHEDOPTIONS row of the project, as written; {} without one, with a warning for an XER."""
    table = inputs.raw.table("SCHEDOPTIONS")
    rows = table
    if "proj_id" in table.columns:
        rows = table[table["proj_id"] == inputs.project_id]
    if not rows.empty:
        return rows.iloc[0].to_dict()
    if not inputs.raw.from_xml:  # a P6 XML export never holds the table
        message = (
            f"SCHEDOPTIONS has no row for project {inputs.project_row['proj_short_name']}: "
            "P6's default scheduling options used"
        )
        inputs.warnings.append(LoadWarning(STRUCTURE, message, inputs.source))
    return {}


def _write_codes_as_p6(schedule_row: dict[str, str], inputs: BuildInputs) -> None:
    """Write the codes of the SCHEDOPTIONS row in P6's spelling, in place (``SCHEDOPTIONS_CODES``)."""
    for column, (known, reading) in SCHEDOPTIONS_CODES.items():
        if column in schedule_row:
            written = str(schedule_row[column])
            schedule_row[column] = option_as_p6_writes(written, known, f"SCHEDOPTIONS.{column}", reading, inputs)


def _lag_calendar(schedule_row: dict[str, str]) -> str:
    """Return the calendar relationship lags are counted on.

    Oracle (P6 Professional 24, Schedule Options > General): "If you do not select a calendar,
    Successor Activity Calendar is used to calculate lag."
    """
    chosen = schedule_row.get("sched_calendar_on_relationship_lag")
    return chosen if chosen in LAG_CALENDARS else "rcal_Successor"


def _progressed_mode(schedule_row: dict[str, str]) -> str:
    """Retained logic, progress override or actual dates, from the two flags SCHEDOPTIONS stores.

    Both "N" is Actual Dates (read the same way by MPXJ's TableProjectReader).
    """
    retained_logic = schedule_row.get("sched_retained_logic", "")
    progress_override = schedule_row.get("sched_progress_override", "")
    if progress_override == "Y" and retained_logic != "Y":
        return "progress_override"
    if retained_logic == "N" and progress_override == "N":
        return "actual_dates"
    return "retained_logic"


def _project_options(inputs: BuildInputs) -> _ProjectOptions:
    """PROJECT's critical path type, critical float threshold in hours and Must Finish By.

    A value filled but not read is said in a warning.
    """
    project_row = inputs.project_row
    critical_path_type = option_as_p6_writes(
        str(project_row["critical_path_type"] or ""),
        CRITICAL_PATH_TYPES,
        "PROJECT.critical_path_type",
        "read as total float",
        inputs,
    )
    critical_hours = to_number(pd.Series([project_row["critical_drtn_hr_cnt"]])).iloc[0]
    critical_hours = None if pd.isna(critical_hours) else float(critical_hours)
    must_finish_by = parse_date(project_row["plan_end_date"])
    validate.unreadable_project_value(
        project_row,
        "critical_drtn_hr_cnt",
        critical_hours,
        "the threshold of the settings applies",
        inputs.source,
        inputs.warnings,
    )
    validate.unreadable_project_value(
        project_row, "plan_end_date", must_finish_by, "no Must Finish By", inputs.source, inputs.warnings, DATES
    )
    return _ProjectOptions(critical_path_type or "CT_TotFloat", critical_hours, must_finish_by)


def _header_field(header: list[str], index: int) -> str:
    return header[index].strip() if index < len(header) else ""
