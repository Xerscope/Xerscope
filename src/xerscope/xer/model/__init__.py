"""What does each P6 column of an XER mean, for one project of one file? The answer is the ``Snapshot``.

The parser gives tables of text. ``build_snapshot`` picks a project and returns it typed, with the columns
every page and check reads, and with one warning per thing it had to repair or could not read.

Example. A file holds one project, data date Monday 12 January 2026 08:00, and one activity under way, on a
calendar of 8 hours a day, "% Complete Type" Duration, started on 5 January 08:00, remaining early finish
16 January 17:00, original duration 80 h, remaining 40 h, total float 16 h. The snapshot gives:
``start`` 5 January (the actual), ``finish`` 16 January (the remaining early date), ``original_d`` 10,
``remaining_d`` 5, ``total_float_d`` 2 (days of that calendar), ``pct_complete`` 50, and ``is_critical``
False where the project calls critical a total float of 0 h or less.

Read in this order:

1. ``build``: ``build_snapshot``, the steps from the parsed file to the snapshot.
2. ``projects/``: which project of the file is read (``selection``), its baseline, the folder picker's
   ``read_header``.
3. ``content/activities``: the columns of each activity; ``activity_readings``: the forecast dates and %
   complete it takes from them.
4. The rest of ``content/``: ``relationships`` and ``external`` (logic), ``resources`` and ``amounts`` (units,
   costs), ``calendars``, ``options``, ``wbs``, ``activity_codes``, ``user_fields``.
5. ``snapshot``: the ``Snapshot`` class, and the columns each of its tables must have.

``codes`` names the P6 codes; ``cells`` and ``inputs`` type the text; ``hierarchy`` climbs a tree of the file.

The rules in brief:

- Activities are identified by ``task_code`` (the P6 Activity ID). ``task_id`` is an internal database key
  that can change when a project is re-imported, so it only resolves relationships inside one file.
- The data date is ``PROJECT.last_recalc_date``; if it is blank, the planned start.
- Durations and float are converted from hours to working days with the activity's own calendar
  (``CALENDAR.day_hr_cnt``), which is what every standard threshold is expressed in (DCMA's 44 working days).
- P6's own scheduling options are honoured where the file has them: the critical definition
  (``PROJECT.critical_path_type`` / ``critical_drtn_hr_cnt``) and the calendar of relationship lags
  (``SCHEDOPTIONS.sched_calendar_on_relationship_lag``).
- % complete follows the activity's percent-complete type (duration, physical or units), as P6 displays it.
- The forecast finish is the latest activity finish. ``PROJECT.scd_end_date`` is kept as
  ``scheduled_finish`` only: real P6 exports can carry a stale value there.
- Values P6 would never write (a repeated key, a time-zoned date, an infinite or negative remaining
  duration) are repaired by ``validate.py``, one rule and one warning line each, so the file still loads
  and says what was done to it.
"""

from ..parser import XerError
from .activity_readings import forecast_dates, leveled, percent_complete, remaining_starts
from .build import build_snapshot
from .cells import EARLIEST_DATE, LATEST_DATE, YEAR_MONTH_DAY, filled_cells, to_datetime, to_number
from .codes import (
    CONSTRAINT,
    CRITICAL_PATH_TYPES,
    FLOAT_TYPES,
    HARD_CONSTRAINTS,
    LAG_CALENDARS,
    PCT_COMPLETE_TYPE,
    REL_TYPE,
    RSRC_TYPE,
    SCHEDOPTIONS_CODES,
    START_CONSTRAINTS,
    START_MILESTONES,
    STATUS,
    TASK_TYPE,
    constraints_label,
)
from .content.activities import TASK_DATE_COLS, TASK_NUM_COLS
from .content.activity_codes import CODE_TYPE_SCOPES, CODE_VALUE_COLUMNS, TASK_CODE_COLUMNS
from .content.amounts import AMOUNT_COLS, LABOR_COLS
from .content.options import SCHEDULE_OPTIONS, YES_NO, ScheduleOption
from .content.relationships import REL_COLS_MODEL
from .content.resources import ASSIGNMENT_COLS_MODEL, ASSIGNMENT_DATE_COLS, ASSIGNMENT_NUM_COLS
from .content.user_fields import UDF_FIELD_COLUMNS, UDF_TYPE_COLUMNS, UDF_VALUE_COLUMNS
from .content.wbs import MAX_WBS_DEPTH, WBS_COLUMNS_OF_A_FILE_WITHOUT_WBS
from .projects.baselines import FileBaseline, file_baseline
from .projects.header import HEADER_TABLES, INCOMPLETE, FileHeader, read_header
from .projects.listing import (
    FILE_PROJECT_COLUMNS,
    PCT_TYPE_COUNT_COLUMNS,
    PROJECT_SETTING_COLUMNS,
    project_counts_text,
)
from .projects.selection import baseline_copies
from .snapshot import TASK_COLS, Snapshot, axis_date_range, projects_text

__all__ = [
    "AMOUNT_COLS",
    "ASSIGNMENT_COLS_MODEL",
    "ASSIGNMENT_DATE_COLS",
    "ASSIGNMENT_NUM_COLS",
    "CODE_TYPE_SCOPES",
    "CODE_VALUE_COLUMNS",
    "CONSTRAINT",
    "CRITICAL_PATH_TYPES",
    "EARLIEST_DATE",
    "FILE_PROJECT_COLUMNS",
    "FLOAT_TYPES",
    "HARD_CONSTRAINTS",
    "HEADER_TABLES",
    "INCOMPLETE",
    "LABOR_COLS",
    "LAG_CALENDARS",
    "LATEST_DATE",
    "MAX_WBS_DEPTH",
    "PCT_COMPLETE_TYPE",
    "PCT_TYPE_COUNT_COLUMNS",
    "PROJECT_SETTING_COLUMNS",
    "REL_COLS_MODEL",
    "REL_TYPE",
    "RSRC_TYPE",
    "SCHEDOPTIONS_CODES",
    "SCHEDULE_OPTIONS",
    "START_CONSTRAINTS",
    "START_MILESTONES",
    "STATUS",
    "TASK_CODE_COLUMNS",
    "TASK_COLS",
    "TASK_DATE_COLS",
    "TASK_NUM_COLS",
    "TASK_TYPE",
    "UDF_FIELD_COLUMNS",
    "UDF_TYPE_COLUMNS",
    "UDF_VALUE_COLUMNS",
    "WBS_COLUMNS_OF_A_FILE_WITHOUT_WBS",
    "YEAR_MONTH_DAY",
    "YES_NO",
    "FileBaseline",
    "FileHeader",
    "ScheduleOption",
    "Snapshot",
    "XerError",
    "axis_date_range",
    "baseline_copies",
    "build_snapshot",
    "constraints_label",
    "file_baseline",
    "filled_cells",
    "forecast_dates",
    "leveled",
    "percent_complete",
    "project_counts_text",
    "projects_text",
    "read_header",
    "remaining_starts",
    "to_datetime",
    "to_number",
]
