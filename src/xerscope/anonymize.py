"""Anonymised copies of XER exports and of the tables the app lets you download.

Built for sharing: a copy carries no name, code, user or free text of the original, and P6
(and xerscope) compute the same dates, floats and checks on it, save one: costs are written 0, so DCMA-10
reads a task loaded by cost alone as not loaded.

Allowlist, table by table (column meanings: Oracle "XER Import/Export Data Map Guide
(Project)", P6 23):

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

Before a file or a table is handed out, every one of its fields and column names is compared
with every text value of the originals that was not kept, searched for those values inside it
(between a letter or digit and anything else: "calendar 'Night Shift' has no working time")
and for every original code anywhere (``Anonymizer.leaks``): one match and it is refused. What
the anonymiser and P6 write themselves is not searched: the header fields replaced, the prefix of
a label it builds, a P6 word in the column that names it. The
notes of the rules are the one free text copied out: a value of the originals found inside one
(an error message naming a calendar) is replaced by ``HIDDEN``.
The names of the source files (``PROJ-01.xer``) and their stems (``PROJ-01``) are refused the same
way, but anywhere in a field: they carry the project code and are written into labels
("planned dates of <date> · <file>"). A column of xerscope's own tables is not taken for a file named after it
("new.xer"): its name is the same whatever the files are called.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import re
import secrets
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Set
from dataclasses import dataclass, field
from itertools import chain

import pandas as pd

from .export import csv_bytes, zip_frames
from .own_words import OWN_HEADERS, P6_NAMES, own_cells, p6_names
from .xer.model import (
    CONSTRAINT,
    CRITICAL_PATH_TYPES,
    PCT_COMPLETE_TYPE,
    REL_TYPE,
    RSRC_TYPE,
    SCHEDOPTIONS_CODES,
    STATUS,
    TASK_TYPE,
)
from .xer.parser import RawXer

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
    return isinstance(column, str) and PROJECT_ID_COLUMN.fullmatch(column) is not None


def _project_ids_in(raw: RawXer) -> Iterator[str]:
    """Every non-blank value of a project id column, in every table of ``raw``."""
    for frame in raw.tables.values():
        for column in filter(is_project_id_column, frame.columns):
            yield from (value for value in frame[column] if value)


def _is_as_p6_writes(table: str, column: str, value: str) -> bool:
    """Whether a kept column may copy ``value``."""
    written = value.strip()
    is_code = P6_VALUE.fullmatch(written) is not None or written.casefold() in READ_IN_ANY_CASE
    return is_code or column in TEXT_COLUMNS.get(table, ())


def _codes_in(raw: RawXer) -> dict[str, set[str]]:
    """The codes of one file (the CODES columns), by kind."""
    found: dict[str, set[str]] = {kind: set() for kind in WIDTH}
    for (table, column), kind in CODES.items():
        frame = raw.table(table)
        if column in frame.columns:
            found[kind].update(value for value in frame[column] if value)
    return found


def _is_text(value: str) -> bool:
    """Worth looking for in an output: three characters or more, at least one letter."""
    return len(value) >= 3 and any(character.isalpha() for character in value)


@dataclass
class Report:
    """What was left out, by name only: never a value."""

    dropped_tables: set[str] = field(default_factory=set)
    emptied_columns: set[str] = field(default_factory=set)  # "TABLE.column"


class LeakError(ValueError):
    """An output still holds a text value of the originals."""


class CodeClash(LeakError):
    """Two original values of one kind would get the same new code."""


# A value of a P6 activity code can name a company: coded, so that the rows are still told apart and one value
# reads the same in every table. NO_VALUE and PROJECT_LEVEL of analysis/ are xerscope's words for no value.
CODE_VALUE_COLUMNS = frozenset({"code_value", "work_part"})
UNNAMED_VALUES = frozenset({"(no value)", "(project level)"})


def _has_text(values: pd.Series) -> bool:
    is_text = values.dtype == object or pd.api.types.is_string_dtype(values)
    return is_text and bool(values.map(lambda value: isinstance(value, str)).any())


def _free_name(name: str, archive: zipfile.ZipFile) -> str:
    """Return ``name``, numbered when ``archive`` holds it: two files of one project and date are both kept."""
    taken, stem, number = set(archive.namelist()), name.removesuffix(".xer"), 2
    if name not in taken:
        return name
    while f"{stem}_{number}.xer" in taken:
        number += 1
    return f"{stem}_{number}.xer"


@dataclass
class Anonymizer:
    """New codes and the text values to keep out, for one set of XER files (one session)."""

    codes: dict[str, dict[str, str]] = field(default_factory=dict)  # kind -> original -> new
    guids: dict[str, str] = field(default_factory=dict)
    wbs_paths: dict[str, str] = field(default_factory=dict)  # original wbs_code -> new
    secrets_: dict[str, str] = field(default_factory=dict)  # text value -> "TABLE.column" it came from
    values: set[str] = field(default_factory=set)  # text values the tables hold, a file's stem among them or not
    file_names: set[str] = field(default_factory=set)  # source file names and their stems, found anywhere in a field
    original_codes: set[str] = field(default_factory=set)  # values of the CODES columns, found anywhere in a field
    project_ids: dict[str, str] = field(default_factory=dict)  # original proj_id -> new
    units: dict[str, str] = field(default_factory=dict)  # unit_id of a unit of measure -> the number of its label
    original_project_ids: set[str] = field(default_factory=set)  # never given as a new id
    kept: set[str] = field(default_factory=set)  # values of the kept columns: written as they are
    report: Report = field(default_factory=Report)
    key: bytes = field(default_factory=lambda: secrets.token_bytes(32), repr=False)  # HMAC key of the codes
    taken: dict[str, set[str]] = field(default_factory=dict, repr=False)  # kind -> new codes given

    @classmethod
    def from_raws(cls, raws: Iterable[RawXer], key: bytes | None = None) -> Anonymizer:
        """One pass over the files given. With the session's ``key``, a code is the same whichever
        files were read (an anonymizer of one update and one of the whole series agree), unless
        it is drawn again for holding an original value of the files read."""
        anonymizer = cls() if key is None else cls(key=key)
        found: dict[str, set[str]] = {kind: set() for kind in WIDTH}
        wbs_tables: list[pd.DataFrame] = []
        raws = list(raws)
        for raw in raws:
            anonymizer._collect_secrets(raw)
            anonymizer.original_project_ids.update(_project_ids_in(raw))
            for kind, values in _codes_in(raw).items():
                found[kind] |= values
            wbs_tables.append(raw.table("PROJWBS"))
        anonymizer._draw_codes(found)
        for wbs in wbs_tables:
            anonymizer._map_wbs_paths(wbs)
        anonymizer._number_units(raws)
        return anonymizer

    def _number_units(self, raws: Iterable[RawXer]) -> None:
        """Number the units of measure of the files, in the order of their keys."""
        frames = [raw.table("UMEASURE") for raw in raws]
        keys = {key for frame in frames if "unit_id" in frame.columns for key in frame["unit_id"] if key}
        for key in sorted(keys, key=lambda key: (len(key), key)):
            self.units[key] = str(len(self.units) + 1)

    def _draw_codes(self, found: dict[str, set[str]]) -> None:
        """A new code for every code read, then a new id for every project: in sorted order, so that
        the same files give the same codes whatever order they were read in."""
        every_code = {value for values in found.values() for value in values}
        self.original_codes = every_code & set(self.secrets_)
        for kind, values in found.items():
            for value in sorted(values):
                self.code(kind, value)
        for value in sorted(self.original_project_ids):
            self.project_id(value)

    # --- what must not come out ------------------------------------------------------------

    def _collect_secrets(self, raw: RawXer) -> None:
        """Every text of one file that must not come out: of its header, its name and its tables."""
        self._collect_header_secrets(raw)
        self._collect_file_name(raw)
        self._collect_table_secrets(raw)

    def _collect_header_secrets(self, raw: RawXer) -> None:
        for position in (3, 4, 5):  # ERMHDR fields: version, date, "Project", login, full name, database
            if len(raw.header) > position and raw.header[position] not in GENERIC_HEADER:
                self.secrets_.setdefault(raw.header[position], "ERMHDR")

    def _collect_file_name(self, raw: RawXer) -> None:
        if not raw.source:
            return
        name = re.split(r"[/\\]", raw.source)[-1]
        stem = name.rsplit(".", 1)[0]
        # a stem that is a word of xerscope's own output ("Baseline.xml") names no project and would
        # be found in every table: the full name is still searched, the bare word is not
        parts = (name,) if stem.lower() in GENERIC_FILE_STEMS else (name, stem)
        if stem.lower() not in GENERIC_FILE_STEMS:
            self.secrets_.setdefault(stem, "file name")
        self.file_names.update(part for part in parts if _is_text(part))

    def _collect_table_secrets(self, raw: RawXer) -> None:
        kept_values: set[str] = set()
        for table, frame in raw.tables.items():
            kept_columns = KEEP.get(table, frozenset())
            for column in frame.columns:
                texts = {value.strip() for value in frame[column] if _is_text(value.strip())}
                if column in kept_columns:
                    kept_values |= texts
                elif (table, column) not in NOT_SEARCHED:
                    self._remember(texts, f"{table}.{column}")
        # a value also written in a kept column (an enumeration, a unit) is not a secret of the file
        self.kept |= kept_values
        for value in kept_values:
            self.secrets_.pop(value, None)

    def _remember(self, texts: set[str], origin: str) -> None:
        """``texts`` become values that must not come out; one already known keeps its first origin."""
        self.values |= texts
        for text in texts:
            self.secrets_.setdefault(text, origin)

    def _holds_original(self, new: str) -> bool:
        """Whether ``new`` (a code or GUID drawn here) holds a text value of the originals."""
        return any(
            new[start:end] in self.secrets_ for start in range(len(new)) for end in range(start + 3, len(new) + 1)
        )

    def leaks(self, fields: Iterable[str]) -> dict[str, int]:
        """Original text values found among ``fields``, counted by the column they came from."""
        found: dict[str, int] = {}
        values = list(fields)
        origins_inside: dict[str, str | None] = {}  # one search per distinct field: tables repeat their values
        longest = max(map(len, self.secrets_), default=0)
        for value in values:
            origin = self._origin(value, origins_inside, longest)
            if origin is not None:
                found[origin] = found.get(origin, 0) + 1
        naming_a_file = self._fields_naming_a_file(values)
        if naming_a_file:
            found["file name"] = max(found.get("file name", 0), naming_a_file)
        return found

    def names_in(self, texts: Iterable[str]) -> list[list[str]]:
        """For each of the hand-typed ``texts``, its words that name something of the files, as typed, in any case:
        an Activity ID holding a digit, digits alone included, and a value of several words. ``leaks``
        compares them in their exact case and passes over an ID without a letter."""
        activity_ids = (code for code in self.codes.get("A", {}) if len(code) >= 3 and re.search(r"\d", code))
        phrases = (value for value in self.secrets_ if len(value.split()) > 1 and value not in OWN_WORDS)
        names = [*activity_ids, *phrases]
        return [list(dict.fromkeys(self._whole_words(text, names))) for text in texts]

    @staticmethod
    def _whole_words(text: str, names: list[str]) -> Iterator[str]:
        """Each of ``names`` found whole in ``text``, in any letter case, as ``text`` writes it."""
        folded = text.casefold()
        for name in (name for name in names if name.casefold() in folded):
            whole = rf"(?<![^\W_]){re.escape(name)}(?![^\W_])"
            yield from (match.group() for match in re.finditer(whole, text, re.IGNORECASE))

    def _origin(self, value: str, origins_inside: dict[str, str | None], longest: int) -> str | None:
        """The column an original text value in ``value`` came from: ``value`` itself, or a value or a
        code inside it. None when it holds none."""
        origin = self.secrets_.get(value.strip())
        if origin is not None or value in self.kept or not _is_text(value):
            return origin
        if value not in origins_inside:
            secret = next(self._secrets_inside(value, longest), None)
            origins_inside[value] = self._code_inside(value) or (self.secrets_[secret] if secret else None)
        return origins_inside[value]

    def _fields_naming_a_file(self, values: list[str]) -> int:
        """How many fields hold the name of a file read. A name is not a word of the output: it is
        found whole, whatever surrounds it, in any case."""
        if not self.file_names:
            return 0
        names = "|".join(re.escape(name) for name in sorted(self.file_names, key=len, reverse=True))
        pattern = re.compile(rf"(?<![A-Za-z0-9])(?:{names})(?![A-Za-z0-9])", re.IGNORECASE)
        return sum(1 for value in values if pattern.search(value))

    def _secrets_inside(self, value: str, longest: int) -> Iterator[str]:
        """Text values of the originals inside ``value`` (not ``value`` itself), each starting and
        ending where a run of letters and digits does: "Night Shift" in "calendar 'Night Shift' has
        no working time", not "Shift" in "Shifts"."""
        bounds = [
            position
            for position in range(len(value) + 1)
            if position in (0, len(value)) or not value[position - 1 : position + 1].isalnum()
        ]
        for i, start in enumerate(bounds):
            for end in bounds[i + 1 :]:
                if end - start > longest:
                    break
                part = value[start:end]
                if end - start >= 3 and part != value and part in self.secrets_ and part not in OWN_WORDS:
                    yield part

    def _code_inside(self, value: str) -> str | None:
        """Where the original code found inside ``value`` came from ("Activity C3050", "XA69C305070C59")."""
        for start in range(len(value)):
            for end in range(start + 3, len(value) + 1):
                if value[start:end] in self.original_codes:
                    return self.secrets_[value[start:end]]
        return None

    def _refuse_leaks(self, fields: Iterable[str], what: str) -> None:
        found = self.leaks(fields)
        if found:
            where = ", ".join(f"{origin} ({count})" for origin, count in sorted(found.items()))
            raise LeakError(f"{what} not written: it still holds values of {where}")

    # --- codes -----------------------------------------------------------------------------

    def code(self, kind: str, original: str) -> str:
        """The new code: X<kind> and the first hex digits of HMAC-SHA256(key, "<kind>:<original>"),
        or of "<kind>:<original>:<n>" for the first n whose code holds no original value."""
        if not original:
            return ""
        mapping = self.codes.setdefault(kind, {})
        if original not in mapping:
            for draw in range(DRAWS):
                message = f"{kind}:{original}" if draw == 0 else f"{kind}:{original}:{draw}"
                digest = hmac.new(self.key, message.encode(), hashlib.sha256).hexdigest().upper()
                new = f"X{kind}{digest[: WIDTH[kind]]}"
                if not self._holds_original(new):
                    break
            else:
                raise CodeClash(f"no {kind} code holding no original value in {DRAWS} draws")
            taken = self.taken.setdefault(kind, set())
            if new in taken:
                raise CodeClash(f"two {kind} codes would both become {new}: reload the page for a new key")
            taken.add(new)
            mapping[original] = new
        return mapping[original]

    def project_id(self, original: str) -> str:
        """The new proj_id: 9 digits from HMAC-SHA256(key, "proj_id:<original>"), or of
        "proj_id:<original>:<n>" for the first n whose id is no original proj_id of the files read."""
        if not original:
            return ""
        if original not in self.project_ids:
            for draw in range(DRAWS):
                message = f"proj_id:{original}" if draw == 0 else f"proj_id:{original}:{draw}"
                digest = hmac.new(self.key, message.encode(), hashlib.sha256).digest()
                new = str(PROJECT_ID_LOW + int.from_bytes(digest[:8], "big") % PROJECT_ID_SPAN)
                if new not in self.original_project_ids:
                    break
            else:
                raise CodeClash(f"no project id other than the originals in {DRAWS} draws")
            if new in self.project_ids.values():
                raise CodeClash(f"two project ids would both become {new}: reload the page for a new key")
            self.project_ids[original] = new
        return self.project_ids[original]

    def _project_ids(self, value: object) -> object:
        """A table cell of project ids (one, or comma-separated) with the new ids; blanks and
        ``NOT_AN_ID`` kept."""
        if not isinstance(value, str):
            return value if value is None or pd.isna(value) else self.project_id(str(value))
        if value.strip() in NOT_AN_ID:
            return value
        return ",".join(self.project_id(item.strip()) for item in value.split(","))

    def guid(self, original: str) -> str:
        if not original:
            return ""
        if original not in self.guids:
            for _ in range(DRAWS):
                new = base64.b64encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")
                if not self._holds_original(new):
                    break
            else:
                raise CodeClash(f"no GUID holding no original value in {DRAWS} draws")
            self.guids[original] = new
        return self.guids[original]

    def _map_wbs_paths(self, wbs: pd.DataFrame) -> None:
        """Original WBS path (short names joined by ".", project node left out, as xerscope reads it) -> new."""
        if wbs.empty or "wbs_id" not in wbs.columns:
            return
        by_id = wbs.set_index("wbs_id")
        for wbs_id in by_id.index:
            chain, seen, current = [], set(), wbs_id
            while current in by_id.index and current not in seen:
                seen.add(current)
                row = by_id.loc[current]
                if isinstance(row, pd.DataFrame) or row.get("proj_node_flag") == "Y":
                    break
                chain.append(row.get("wbs_short_name", ""))
                current = row.get("parent_wbs_id", "")
            chain.reverse()
            self.wbs_paths[".".join(chain)] = ".".join(self.code("W", short) for short in chain)

    # --- XER -------------------------------------------------------------------------------

    def table(self, name: str, frame: pd.DataFrame) -> pd.DataFrame | None:
        """The anonymised table, or None when the table is left out.

        A column is, in this order: a code (replaced by a new code), a label (rebuilt from the
        row's code), or any other column (``_other_column``)."""
        if name not in KEEP:
            self.report.dropped_tables.add(name)
            return None
        out = frame.copy()
        new_codes = {}
        for column in frame.columns:  # the codes first: the labels below are built from them
            if (name, column) in CODES:
                out[column] = new_codes[column] = self._code_column(name, column, frame)
        if name == "UMEASURE" and "unit_id" in frame.columns:  # the key is kept, its label is numbered
            new_codes["unit_id"] = [self.units.get(key, "") for key in frame["unit_id"]]
        for column in frame.columns:
            if (name, column) in CODES:
                continue
            if (name, column) in LABELS:
                out[column] = self._label_column(name, column, frame, new_codes)
            else:
                out[column] = self._other_column(name, column, frame[column])
        return out

    def _code_column(self, name: str, column: str, frame: pd.DataFrame) -> list[str]:
        """The new code of each row of a code column (CODES)."""
        kind = CODES[name, column]
        if name == "PROJWBS" and "proj_node_flag" in frame.columns:
            # the project node's short name is the project code
            kinds = ["P" if flag == "Y" else kind for flag in frame["proj_node_flag"]]
        else:
            kinds = [kind] * len(frame)
        return [self.code(row_kind, value) for row_kind, value in zip(kinds, frame[column], strict=True)]

    def _label_column(self, name: str, column: str, frame: pd.DataFrame, new_codes: dict) -> list[str] | str:
        """A label column (LABELS) rebuilt as "<prefix> <the row's code>"; blank where the row has no
        code, and for the whole column when the table has no column for that code."""
        prefix, source = LABELS[name, column]
        if source in new_codes:
            codes = new_codes[source]
        elif source in frame.columns:
            codes = frame[source]
        else:
            return ""
        return [f"{prefix} {code}" if code else "" for code in codes]

    def _other_column(self, name: str, column: str, values: pd.Series) -> pd.Series | list[str] | str:
        """A column that is neither a code nor a label: kept as it is when KEEP lists it, an amount
        (MONEY) written 0, a GUID replaced; anything else is emptied, and reported when it held a value."""
        if column in KEEP[name]:
            return self._kept(name, column, values)
        if column in MONEY.get(name, ()):
            return ["0" if value.strip() else "" for value in values]
        if column in GUIDS:
            return [self.guid(value) for value in values]
        if (values != "").any():
            self.report.emptied_columns.add(f"{name}.{column}")
        return ""

    def _kept(self, table: str, column: str, values: pd.Series) -> pd.Series | list[str]:
        """A kept column as written: the calendar data checked, the project ids renewed, a value P6
        does not write there emptied and reported."""
        if column == "clndr_data":
            self._check_calendar(values)
        elif is_project_id_column(column):
            return [self.project_id(value) for value in values]
        copied = values.map(lambda value: _is_as_p6_writes(table, column, value)).astype(bool)
        if copied.all():
            return values
        self.report.emptied_columns.add(f"{table}.{column}")
        return values.where(copied, "")

    @staticmethod
    def _check_calendar(values: pd.Series) -> None:
        words = set()
        for value in values:
            words |= set(re.findall(r"[A-Za-z_]{2,}", value))
        if words - CALENDAR_WORDS:
            raise LeakError(f"CALENDAR.clndr_data holds {len(words - CALENDAR_WORDS)} unknown word(s): not written")

    def xer(self, raw: RawXer) -> bytes:
        """The anonymised file: same tables order, columns and encoding as the original."""
        header = list(raw.header) + [""] * max(0, 8 - len(raw.header))
        header[2:5] = ["Project", "ANON", "ANON"]
        header[5] = "dbxDatabaseNoName"
        lines = ["\t".join(["ERMHDR", *header])]
        # the fields just replaced (2 to 5) and P6's own words say nothing of the file
        kept_header = [*header[:2], *header[6:]]
        fields: list[str] = [value for value in kept_header if value not in GENERIC_HEADER]
        for name, frame in raw.tables.items():
            out = self.table(name, frame)
            if out is None:
                continue
            lines += [f"%T\t{name}", "\t".join(["%F", *out.columns])]
            fields.extend(out.columns)
            lines += ["\t".join(["%R", *row]) for row in out.itertuples(index=False)]
            for row in self._labels_without_prefix(name, out).itertuples(index=False):
                fields.extend(row)
        lines.append("%E")
        self._refuse_leaks(fields, "anonymized XER")
        encoding = "cp1252" if raw.encoding.startswith("cp1252") else "utf-8"
        return ("\r\n".join(lines) + "\r\n").encode(encoding, errors="strict")

    @staticmethod
    def _labels_without_prefix(name: str, out: pd.DataFrame) -> pd.DataFrame:
        """The anonymised table as the leak check reads it: each label (LABELS) without its prefix."""
        searched = out.copy()
        for (table, column), (prefix, _) in LABELS.items():
            if table == name and column in out.columns:
                searched[column] = [label.removeprefix(f"{prefix} ") for label in out[column]]
        return searched

    def xer_name(self, raw: RawXer, data_date: pd.Timestamp | None, project_code: str | None = None) -> str:
        """Return "<new project code>_<date>.xer"; ``project_code``: the project read, else PROJECT's first."""
        project = raw.table("PROJECT")
        if project_code is None and "proj_short_name" in project.columns:
            project_code = project["proj_short_name"].iloc[0]
        code = self.code("P", project_code) if project_code else "XP"
        return f"{code}_{data_date:%Y-%m-%d}.xer" if data_date is not None else f"{code}.xer"

    # --- tables shown by the app ---------------------------------------------------------------

    CODE_COLUMNS = {"task_code": "task_code", "pred_code": "pred_code", "succ_code": "succ_code"}
    NAME_COLUMNS = {
        "task_name": "task_code",
        "pred_name": "pred_code",
        "succ_name": "succ_code",
        "bl_name": "task_code",
    }
    WBS_CODE_COLUMNS = frozenset({"wbs_code", "pred_wbs_code", "succ_wbs_code"})
    # lists of Activity IDs a rule writes: "B2, C3" (drives, lagged_from) or "B2 (FS), C3 (SS)" (ahead_of)
    CODE_LIST_COLUMNS = frozenset({"drives", "lagged_from", "ahead_of", "furthest_behind"})
    # sentences and labels of the rules and the checks, which copy no text of the schedule: written as they are, and
    # searched. Every other word xerscope or P6 writes is kept by value (own_words.py)
    SAFE_TEXT = frozenset(
        {"reason", "check_id", "check", "check_status",
         "differences", "previous", "now", "set",
         "id", "group", "result", "count", "target",
         "alert", "link", "due", "outlook"}
    )  # fmt: skip

    def _notes(self, notes: pd.Series) -> list[str]:
        """The notes of the rules: they name an activity by its Activity ID, a file by its name
        (``Baseline.label``) and a project by its id ("proj_id 370", ``Baseline.source``); all three
        are renamed. A note can also copy an error message (``checks.run_metric``): any other value
        of the originals in it is hidden."""
        names = dict(self.codes.get("A", {}))
        names.update({stem: "file" for stem, origin in self.secrets_.items() if origin == "file name"})
        # a generic stem is no secret, yet the leak check looks for its whole name ("export.xml")
        names.update({name: "file" for name in self.file_names if name.rsplit(".", 1)[0] not in names})
        texts = [
            PROJECT_ID_IN_NOTE.sub(lambda match: f"proj_id {self.project_id(match.group(1))}", note)
            if isinstance(note, str)
            else ""
            for note in notes
        ]
        if names:
            found = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
            pattern = re.compile(rf"(?<![\w.-])(?:{found})(?![\w-])")
            texts = [pattern.sub(lambda match: names[match.group(0)], note) for note in texts]
        longest = max(map(len, self.secrets_), default=0)
        return [self._hide(note, longest) for note in texts]

    def _hide(self, note: str, longest: int) -> str:
        """``note`` with every text value of the originals found in it replaced by ``HIDDEN``, longest
        first: an error message copied into a note names what it failed on."""
        if not _is_text(note):
            return note
        if note in self.secrets_ and note not in OWN_WORDS:
            return HIDDEN
        for secret in sorted(set(self._secrets_inside(note, longest)), key=len, reverse=True):
            note = note.replace(secret, HIDDEN)
        return note

    def _code_list(self, text: object) -> str:
        if not isinstance(text, str) or not text:
            return ""
        items = []
        for item in text.split(", "):
            code, bracket, rest = item.partition(" (")
            new = self._new_code("A", code)
            items.append(f"{new}{bracket}{rest}" if new else "")
        return ", ".join(items)

    def _renamed(self, column: str, values: pd.Series) -> list | None:
        """The notes, project ids, code values, resource and WBS level 1 columns of ``frame`` renamed; None for any
        other column."""
        if column == "note":
            return self._notes(values)
        if column in CODE_VALUE_COLUMNS:
            return [self._value_codes(value) for value in values]
        if is_project_id_column(column):
            return [self._project_ids(value) for value in values]
        if column == "rsrc_short_name":
            return [self._new_code("R", value) for value in values]
        if column == "wbs_l1":  # "CODE · Name" (model): the new code alone, the first part of the new WBS path
            return [self._new_code("W", str(value).split(" · ")[0]) for value in values]
        return None

    def frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """A table of activities or relationships with new codes and names. The words, dates and numbers xerscope
        writes stay, by value (``own_words``); other text is emptied.

        A column left with nothing but those words is not searched for the originals: an activity code value
        "Critical" would refuse every Gantt. Its name still is. The P6 enumerations are searched as the file
        writes them, before a text that is none of P6's is emptied."""
        out = frame.copy()
        own = self._only_words(frame, lambda column: own_cells(column, frame))
        for column in frame.columns:
            new_values = own[column] if column in own else self._frame_column(column, frame[column])
            if new_values is not None:
                out[column] = new_values
        for column in MONEY_COLUMNS & set(out.columns):
            out[column] = [self._zeroed(value) for value in out[column]]
        self._name_activities(out)
        self._refuse_frame_leaks(self._without_own_words(out), "table", own_columns=own.keys())
        return out.assign(**self._only_words(out, lambda column: p6_names(column, out[column])))

    def _only_words(self, frame: pd.DataFrame, read: Callable[[str], list | None]) -> dict[str, list]:
        """The text columns of ``frame`` that ``read`` knows, as it writes them; one that lost a value is reported."""
        words = {column: read(column) for column in frame.columns if _has_text(frame[column])}
        known = {column: cells for column, cells in words.items() if cells is not None}
        for column, cells in known.items():
            if any(new == "" and old != "" for new, old in zip(cells, frame[column], strict=True)):
                self.report.emptied_columns.add(f"table.{column}")
        return known

    def _without_own_words(self, out: pd.DataFrame) -> pd.DataFrame:
        """``out`` as the leak check reads it: a name column without the "Activity " this class wrote before the
        code, and a column of P6 names without the cells that are P6's words."""
        searched = out.copy()
        for column in set(self.NAME_COLUMNS) & set(out.columns):
            searched[column] = [name.removeprefix("Activity ") for name in out[column]]
        for column in filter(lambda column: _has_text(out[column]), out.columns):
            words = p6_names(column, out[column])
            if words is not None:
                searched[column] = [
                    "" if word == value else value for value, word in zip(out[column], words, strict=True)
                ]
        return searched

    def _name_activities(self, out: pd.DataFrame) -> None:
        """Each name column of ``out`` written from its code column, already renamed: "Activity <new code>"."""
        for column, code_column in self.NAME_COLUMNS.items():
            if column in out.columns:
                new_codes = out[code_column] if code_column in out.columns else pd.Series("", index=out.index)
                out[column] = [f"Activity {code}" if code else "" for code in new_codes]

    def _frame_column(self, column: str, values: pd.Series) -> list | str | None:
        """The new values of one column of a table shown by the app; None when it is written as it is."""
        if column in self.CODE_COLUMNS:
            return [self._new_code("A", value) for value in values]
        if column in self.NAME_COLUMNS:
            return None  # written by ``_name_activities`` once every code column is renamed
        renamed = self._renamed(column, values)
        if renamed is not None:
            return renamed
        if column in self.WBS_CODE_COLUMNS:
            return [self._new_wbs_path(value) for value in values]
        if column in self.CODE_LIST_COLUMNS:
            return [self._code_list(value) for value in values]
        if column in self.SAFE_TEXT or column in P6_NAMES or not _has_text(values):
            return None  # P6_NAMES: read by ``frame`` once searched
        self.report.emptied_columns.add(f"table.{column}")
        return ""

    def _value_codes(self, value: object) -> str:
        """The code of a task code value; "CIV + ELEC", the values of one task, is coded one by one."""
        if not isinstance(value, str):
            return ""
        if value in UNNAMED_VALUES:
            return value
        return " + ".join(self.code("V", part) for part in value.split(" + "))

    def _new_code(self, kind: str, original: object) -> str:
        """The new code of an original already read; "" for any other value: nothing is drawn here."""
        return self.codes.get(kind, {}).get(original, "") if isinstance(original, str) else ""

    def _new_wbs_path(self, original: object) -> str:
        """The new path of a WBS code already read; "" for any other value."""
        return self.wbs_paths.get(original, "") if isinstance(original, str) else ""

    def csv(self, frame: pd.DataFrame) -> bytes:
        return csv_bytes(self.frame(frame))

    def zip_xers(self, files: Iterable[tuple]) -> bytes:
        """The anonymised files, zipped; each of ``files`` is the arguments of ``xer_name``."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for raw, *named in files:
                archive.writestr(_free_name(self.xer_name(raw, *named), archive), self.xer(raw))
        return buffer.getvalue()

    # --- diagnostic tables (Debug page) -------------------------------------------------------

    DIAGNOSTIC_CODES = {
        "task_code": "A",
        "pred_code": "A",
        "succ_code": "A",
        "rsrc_short_name": "R",
        "proj_short_name": "P",
    }
    # Cost figures of the "Costs in the file" block: 0 as the anonymised XER holds them (MONEY),
    # "absent" and blanks kept.
    DIAGNOSTIC_MONEY = ("rows_with_cost", "target_cost_total", "cost_per_qty_min", "cost_per_qty_max")

    @staticmethod
    def _zeroed(value: object) -> object:
        return value if isinstance(value, str) or pd.isna(value) else value * 0

    def _renew_project_ids(self, out: pd.DataFrame) -> None:
        """The project id columns of ``out``, and those listing ids (``PROJECT_ID_LIST_COLUMNS``), renewed."""
        for column in out.columns:
            if is_project_id_column(column) or column in PROJECT_ID_LIST_COLUMNS:
                out[column] = [self._project_ids(value) for value in out[column]]

    def _refuse_frame_leaks(
        self,
        out: pd.DataFrame,
        where: str,
        own_text: frozenset[str] = frozenset(),
        own_columns: Set[str] = frozenset(),
    ) -> None:
        """``_refuse_leaks`` on the column names and every cell of ``out``. A column name or a cell that
        is one of ``own_text`` is not searched: xerscope writes it the same whatever the files hold. Nor are the
        cells of ``own_columns``, already read one by one against the words of ``own_words``, and a column of xerscope
        that a file happens to be named after."""
        cells = (str(value) for value in out.drop(columns=list(own_columns)).astype(str).to_numpy().ravel())
        stems = {name.casefold() for name in self.file_names}
        headers = (header for header in map(str, out.columns) if not self._is_own_header(header, stems))
        texts = [text for text in (*headers, *cells) if text not in own_text]
        self._refuse_leaks(texts, where)

    def _is_own_header(self, header: str, file_names: Set[str]) -> bool:
        """Whether ``header`` is found like a file's name only because a file is called as one of xerscope's columns
        ("new.xer"): the header is the same whatever the files are called. One the files also hold as a value is
        searched."""
        return header in OWN_HEADERS and header.casefold() in file_names and header not in self.values

    def zip_frames(
        self, frames: dict[str, pd.DataFrame], own_text: Mapping[str, frozenset[str]] | None = None
    ) -> bytes:
        """CSV of each frame, with the codes of ``DIAGNOSTIC_CODES``, the WBS codes and the project ids
        renamed as in the XER extract and the figures of ``DIAGNOSTIC_MONEY`` set to 0.

        No other column changes: the caller selects ids, dates, durations, flags and P6
        enumerations only. Every cell of every table is still checked against the originals'
        text values; one match and nothing is written (``LeakError``, naming every table that
        holds one). ``own_text``: per table, the column names and cells the package writes for
        every file ("P6-12 · Late Activities"); a cell that is exactly one of them is written as
        it is, even when a file holds one of its words as a value.
        """
        outputs = {}
        refused = []
        for name, frame in frames.items():
            out = self._diagnostic_table(frame)
            try:
                self._refuse_frame_leaks(out, f"table {name}", (own_text or {}).get(name, frozenset()))
                self._refuse_numeric_codes(out, f"table {name}")
            except LeakError as error:
                refused.append(str(error))
            outputs[name] = out
        if refused:
            raise LeakError("; ".join(refused))
        return zip_frames(outputs, "csv")

    def _refuse_numeric_codes(self, out: pd.DataFrame, where: str) -> None:
        """Refuse a cell that is an original code without a letter, which ``leaks`` does not look for.

        The whole cell only: a number inside a longer text is taken for no code, nor is a number held as one (a
        count, an amount), a database key (``*_id``) or the ``VALUE_COLUMNS``. Not for the XER copy nor for ``frame``,
        whose kept columns hold P6 keys and quantities that can equal a code.
        """
        origins = self._codes_without_a_letter()
        cells = (
            value
            for column in out.columns
            if not str(column).endswith("_id") and not is_project_id_column(column) and column not in VALUE_COLUMNS
            for value in out[column]
        )
        found = Counter(origins[value] for value in cells if isinstance(value, str) and value in origins)
        if found:
            held = ", ".join(f"{origin} ({count})" for origin, count in sorted(found.items()))
            raise LeakError(f"{where} not written: it still holds values of {held}")

    def _codes_without_a_letter(self) -> dict[str, str]:
        """Return the original codes of three characters or more that ``_is_text`` passes over -> "TABLE.column"."""
        return {
            code: f"{table}.{column}"
            for (table, column), kind in CODES.items()
            for code in self.codes.get(kind, {})
            if len(code) >= 3 and not _is_text(code)
        }

    def _diagnostic_table(self, frame: pd.DataFrame) -> pd.DataFrame:
        """One table of the Debug page with its codes, WBS codes and project ids renamed and its cost
        figures set to 0."""
        out = frame.copy()
        for column, kind in self.DIAGNOSTIC_CODES.items():
            if column in out.columns:
                out[column] = [self._new_code(kind, value) for value in out[column]]
        if "wbs_code" in out.columns:
            out["wbs_code"] = [self._new_wbs_path(value) for value in out["wbs_code"]]
        self._renew_project_ids(out)
        for column in self.DIAGNOSTIC_MONEY:
            if column in out.columns:
                out[column] = [self._zeroed(value) for value in out[column]]
        return out
