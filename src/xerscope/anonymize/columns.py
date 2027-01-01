"""What a copy does with each column of the originals: the allowlist, table by table.

Column meanings: Oracle "XER Import/Export Data Map Guide (Project)", P6 23.

- ``KEEP``: copied as is. Keys, dates, durations, units, flags and P6 enumerations only; a value that is
  none of these (``P6_VALUE``, ``READ_IN_ANY_CASE``, ``TEXT_COLUMNS``), as in a row a tab shifted, is emptied
  and reported.
- ``CODES``: identifiers renamed X<kind><hex>, the hex being an HMAC-SHA256 of the original
  under a key drawn for the session: the same original value gets the same new code in every
  file and every download of the session (task_code, WBS, project, resource, role, OBS codes).
  The values of a task code shown in a table are coded the same way (kind V, ``CODE_VALUE_COLUMNS``).
  Without the key the original cannot be found back. Hex digits can spell an original value
  ("XA69C305070C59" holds the Activity ID "C3050"): such a code is drawn again (HMAC of
  "<kind>:<original>:<n>"), so it then depends on the files read.
- ``LABELS``: names rebuilt from the row's new code ("Activity XA1F09C3B2D471"); a unit of measure,
  typed by the administrator, is numbered ("Unit 1"), and its own name is not looked for (``NOT_SEARCHED``).
- Project ids: ``proj_id`` and every column naming a project by its id (``sum_base_proj_id``,
  ``orig_proj_id``, ``pred_proj_id``…, ``PROJECT_ID_COLUMN``) get a new 9-digit id drawn as the
  codes are (HMAC under the session key, drawn again when it equals an original id), in the XER
  extract and in the tables: a pointer still names the same project, the database's own id is gone.
- ``MONEY``: costs and prices set to 0 (P6 counts an assignment or an expense, not its cost;
  DCMA-10 does read the cost).
- ``GUIDS``: replaced by new random GUIDs, the same original GUID getting the same new one,
  none holding an original value.

Any other column is emptied and any other table left out; both are reported by name. The
ERMHDR line loses the exporting user, his full name and the database name.
"""

from __future__ import annotations

import re
from itertools import chain

import pandas as pd

from ..xer.model import (
    CONSTRAINT,
    CRITICAL_PATH_TYPES,
    PCT_COMPLETE_TYPE,
    REL_TYPE,
    RSRC_TYPE,
    SCHEDOPTIONS_CODES,
    STATUS,
    TASK_TYPE,
)

_KEEP_COLUMNS = {
    "PROJECT": """acct_id act_pct_link_flag act_this_per_link_flag add_act_remain_flag add_date allow_complete_flag
        allow_neg_act_flag apply_actuals_date base_proj_id base_proj_id1 base_proj_id2 base_type_id batch_sum_flag
        close_period_flag loaded_scope_level new_fin_dates_id sum_refresh_date sumtask_loaded trsrcsum_loaded
        checkout_flag chng_eff_cmp_pct_flag clndr_id
        cost_qty_recalc_flag critical_drtn_hr_cnt critical_path_type def_complete_pct_type def_duration_type
        def_qty_type def_rate_type def_rollup_dates_flag def_task_type export_flag fcst_start_date fintmpl_id
        fy_start_month_num hist_interval hist_level intg_proj_type last_baseline_update_date last_fin_dates_id
        last_level_date last_recalc_date last_schedule_date last_tasksum_date name_sep_char next_data_date
        orig_proj_id plan_end_date plan_start_date priority_num proj_id project_flag rem_target_link_flag
        reset_planned_flag risk_level rsrc_multi_assign_flag rsrc_self_add_flag scd_end_date source_proj_id
        step_complete_flag strgy_priority_num sum_assign_level sum_base_proj_id sum_data_date sum_only_flag
        task_code_base task_code_prefix_flag task_code_step ts_rsrc_mark_act_finish_flag ts_rsrc_vw_inact_actv_flag
        use_project_baseline_flag wbs_max_sum_level""",
    "PROJWBS": """anticip_end_date anticip_start_date dscnt_period_type est_wt ev_compute_type ev_etc_compute_type
        ev_etc_user_value ev_user_pct indep_remain_work_qty obs_id parent_wbs_id phase_id proj_id proj_node_flag
        seq_num status_code sum_data_flag wbs_id""",
    "CALENDAR": """base_clndr_id clndr_data clndr_id clndr_type day_hr_cnt default_flag last_chng_date month_hr_cnt
        proj_id rsrc_private week_hr_cnt year_hr_cnt""",
    "TASK": """act_end_date act_equip_qty act_start_date act_this_per_equip_qty act_this_per_work_qty act_work_qty
        auto_compute_act_flag clndr_id complete_pct_type create_date cstr_date cstr_date2 cstr_type cstr_type2
        driving_path_flag duration_type early_end_date early_start_date est_wt expect_end_date
        external_early_start_date external_late_end_date float_path float_path_order free_float_hr_cnt late_end_date
        late_start_date lock_plan_flag phys_complete_pct priority_type proj_id reend_date rem_late_end_date
        rem_late_start_date remain_drtn_hr_cnt remain_equip_qty remain_work_qty restart_date resume_date rev_fdbk_flag
        review_end_date review_type rsrc_id status_code suspend_date target_drtn_hr_cnt target_end_date
        target_equip_qty target_start_date target_work_qty task_id task_type total_float_hr_cnt update_date wbs_id""",
    "TASKPRED": "aref arls lag_hr_cnt pred_proj_id pred_task_id pred_type proj_id task_id task_pred_id",
    "TASKRSRC": """acct_id act_end_date act_ot_qty act_reg_qty act_start_date act_this_per_qty cost_per_qty_source_type
        cost_qty_link_flag create_date curv_id ot_factor pend_act_ot_qty pend_act_reg_qty pend_complete_pct
        pend_remain_qty prior_ts_act_of_qty prior_ts_act_reg_qty proj_id rate_type reend_date relag_drtn_hr_cnt
        rem_late_end_date rem_late_start_date remain_qty remain_qty_per_hr restart_date role_id rollup_dates_flag
        rsrc_id rsrc_type skill_level target_end_date target_lag_drtn_hr_cnt target_qty target_qty_per_hr
        target_start_date task_id taskrsrc_id ts_pend_act_end_flag""",
    "RSRC": """active_flag auto_compute_act_flag clndr_id cost_qty_type curr_id def_cost_qty_link_flag def_qty_per_hr
        ot_factor ot_flag parent_rsrc_id role_id rsrc_id rsrc_seq_num rsrc_type shift_id timesheet_flag unit_id
        xfer_complete_day_cnt xfer_notstart_day_cnt""",
    "ROLES": "cost_qty_type def_cost_qty_link_flag parent_role_id role_id seq_num",
    "PROJCOST": "acct_id auto_compute_act_flag cost_item_id cost_load_type cost_type_id proj_id target_qty task_id",
    "SCHEDOPTIONS": """LevelPriorityList enable_multiple_longest_path_calc key_activity_for_multiple_longest_paths
        level_all_rsrc_flag level_float_thrs_cnt level_keep_sched_date_flag level_outer_assign_flag
        level_outer_assign_priority level_over_alloc_pct level_within_float_flag limit_multiple_longest_path_calc
        max_multiple_longest_path proj_id sched_calendar_on_relationship_lag sched_float_type
        sched_lag_early_start_flag sched_open_critical_flag sched_outer_depend_type sched_progress_override
        sched_retained_logic sched_setplantoforecast sched_use_expect_end_flag sched_use_project_end_date_for_float
        schedoptions_id use_total_float_multiple_longest_paths""",
    "CURRTYPE": """base_exch_rate curr_id curr_short_name curr_symbol curr_type decimal_digit_cnt decimal_symbol
        digit_group_symbol group_digit_cnt neg_curr_fmt_type pos_curr_fmt_type""",
    "UMEASURE": "seq_num unit_id",
    "OBS": "obs_id parent_obs_id seq_num",
    # table_name is a P6 table name ("TASK"), the words block 09 of the diagnostic lists; the field's
    # name and label stay secrets
    "UDFTYPE": "udf_type_id table_name logical_data_type super_flag export_flag",
}
KEEP = {table: frozenset(columns.split()) for table, columns in _KEEP_COLUMNS.items()}
CODES = {  # (table, column) -> kind of code; the kind's letter follows "X" in the new code
    ("TASK", "task_code"): "A",
    ("PROJWBS", "wbs_short_name"): "W",
    ("PROJECT", "proj_short_name"): "P",
    ("RSRC", "rsrc_short_name"): "R",
    ("ROLES", "role_short_name"): "L",
    ("OBS", "obs_name"): "O",
}
LABELS = {  # (table, column) -> (prefix, column holding the row's code)
    ("TASK", "task_name"): ("Activity", "task_code"),
    ("PROJWBS", "wbs_name"): ("WBS", "wbs_short_name"),
    ("RSRC", "rsrc_name"): ("Resource", "rsrc_short_name"),
    ("ROLES", "role_name"): ("Role", "role_short_name"),
    ("CALENDAR", "clndr_name"): ("Calendar", "clndr_id"),
    # units of measure are typed by the administrator: "Unit 1", numbered in the order of unit_id
    ("UMEASURE", "unit_name"): ("Unit", "unit_id"),
    ("UMEASURE", "unit_abbrev"): ("Unit", "unit_id"),
}
MONEY = {
    "PROJECT": {"def_cost_per_qty"},
    "PROJWBS": {"indep_remain_total_cost", "orig_cost"},
    "TASKRSRC": {"act_ot_cost", "act_reg_cost", "act_this_per_cost", "cost_per_qty", "remain_cost", "target_cost"},
    "PROJCOST": {"act_cost", "cost_per_qty", "remain_cost", "target_cost"},
}
# Amounts xerscope computes from the costs (EV series, baseline cost per activity): 0 in the tables
# it anonymises, as MONEY sets them in the XER. The ratio spi_cost reveals no amount and stays.
MONEY_COLUMNS = frozenset({"bl_cost", "bac_cost", "pv_cost", "ev_cost"})
GUIDS = {"guid"}


def zeroed(value: object) -> object:
    """Return 0 for an amount of a table; a text or a blank is kept."""
    return value if isinstance(value, str) or pd.isna(value) else value * 0


# What P6 writes under a kept column: a date, a number, a Y/N flag or one of its codes (TK_Complete,
# rcal_Predecessor), with these columns of free text apart. A date may also be written with "/", a "T" or
# fractions of a second, forms xerscope reads too. Anything else is not copied: it is what is left of a broken
# row (a tab inside a name puts its end under the next columns).
P6_VALUE = re.compile(
    r"|[YN]|(?:[A-Z]{1,4}|rcal)_[A-Za-z0-9_]+"
    r"|\d{4}(?P<separator>[-/])\d\d(?P=separator)\d\d(?:[ T]\d\d:\d\d(?::\d\d(?:\.\d+)?)?)?"
    r"|-?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?"
)
# The codes the reader takes in any letter case ("tt_task" for TT_Task): the copy keeps them, or it would
# compute other dates.
_OPTION_CODES = chain.from_iterable(known for known, _ in SCHEDOPTIONS_CODES.values())
READ_IN_ANY_CASE = frozenset(
    map(
        str.casefold,
        chain(
            STATUS, TASK_TYPE, PCT_COMPLETE_TYPE, RSRC_TYPE, REL_TYPE, CONSTRAINT, CRITICAL_PATH_TYPES, _OPTION_CODES
        ),
    )
)
TEXT_COLUMNS = {
    "PROJECT": {"name_sep_char"},
    "CALENDAR": {"clndr_data"},  # checked word by word (_check_calendar)
    "SCHEDOPTIONS": {"LevelPriorityList"},
    "CURRTYPE": {"curr_short_name", "curr_symbol", "curr_type", "decimal_symbol", "digit_group_symbol",
                 "neg_curr_fmt_type", "pos_curr_fmt_type"},
    "UDFTYPE": {"table_name"},
}  # fmt: skip
# Columns holding a P6 project id (PROJECT.proj_id, sum_base_proj_id, orig_proj_id, source_proj_id,
# base_proj_id1, TASKPRED.pred_proj_id…), and the Debug column that lists them comma-separated.
PROJECT_ID_COLUMN = re.compile(r"(?:\w+_)?proj_id\d*")
PROJECT_ID_LIST_COLUMNS = frozenset({"baselines_to_export"})
NOT_AN_ID = frozenset({"absent"})  # app/debug/diagnostic.ABSENT: the file has no such column
# Debug columns of settings and quantities written as text: a "100" there is a threshold or a duration, not a code
VALUE_COLUMNS = frozenset({"raw", "applied", "ev_etc_user_value", "day_lengths_from_periods"})
# New project ids: 9 digits, an integer key as P6's own (int32 holds it)
PROJECT_ID_LOW, PROJECT_ID_SPAN = 100_000_000, 900_000_000
# Hex digits of each kind of new code. Birthday bound: n values among 16^w codes clash with
# probability ~ n^2 / (2 * 16^w). 12 for activities: 100,000 IDs clash with p ~ 1.8e-5 (8 digits
# gave p ~ 0.7 at 100,000 and ~0.25 at 50,000). 8 for WBS, projects, resources, roles, OBS:
# 10,000 of them clash with p ~ 1.2e-2. A clash is still refused (CodeClash), never written.
WIDTH = {"A": 12, "W": 8, "P": 8, "R": 8, "L": 8, "O": 8, "V": 8}
DRAWS = 1000  # draws of one code or GUID before giving up (CodeClash): 3-character originals made of hex digits
# What CalendarData is written with (P6 5.0 to 25.12, every reference file): nothing else may pass.
CALENDAR_WORDS = frozenset({"CalendarData", "DaysOfWeek", "Exceptions", "ShowTotal", "VIEW"})
# File stems that are words of xerscope's own tables and labels: as a whole word they say nothing of a
# project, and searching them would refuse every download ("baseline file", "use_project_baseline_flag").
GENERIC_FILE_STEMS = frozenset(
    {"baseline", "baselines", "bl", "export", "exports", "schedule", "project", "projects", "update", "updates",
     "file", "files", "planned", "current", "target", "programme", "program", "planning", "xer", "p6"}
)  # fmt: skip
GENERIC_HEADER = frozenset({"Project", "Project Management", "dbxDatabaseNoName"})
# Words the anonymiser writes itself (label prefixes, header): a file value equal to one (a financial
# period template named "Calendar") is still refused whole, not searched inside "Calendar 638".
OWN_WORDS = frozenset({prefix for prefix, _ in LABELS.values()} | {"Project", "ANON", "file"})
# Columns written anew from a key (LABELS) and read by nothing else: their values are not looked for, since a
# unit "day" or "count" is also a part of a column name P6 or xerscope writes.
NOT_SEARCHED = frozenset({("UMEASURE", "unit_name"), ("UMEASURE", "unit_abbrev")})
HIDDEN = "[hidden]"  # what replaces a value of the originals found inside a note


PROJECT_ID_IN_NOTE = re.compile(r"(?<!\w)proj_id (\d+)")  # Baseline.source: "(proj_id 370, last update …)"


def is_project_id_column(column: object) -> bool:
    """Tell whether a column names a project by its id."""
    return isinstance(column, str) and PROJECT_ID_COLUMN.fullmatch(column) is not None


# A value of a P6 activity code can name a company: coded, so that the rows are still told apart and one value
# reads the same in every table. NO_VALUE and PROJECT_LEVEL of analysis/ are xerscope's words for no value.
CODE_VALUE_COLUMNS = frozenset({"code_value", "work_part"})
UNNAMED_VALUES = frozenset({"(no value)", "(project level)"})
