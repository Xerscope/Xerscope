"""Shared presentation: KPI readout, labelled tables, status colours (the page header and its
context banner are state.page_header: they read the session's choices).

Every page goes through these helpers so the app reads as one product: same readout style,
the same column names and number formats everywhere.

    ui.kpis([("Pass", 3), ("Fail", 11, None, "Checks above target")])
    ui.table(flagged)                     # labelled, formatted, technical columns hidden
"""

from __future__ import annotations

import hashlib
import os
import re
import zlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import streamlit as st

from xerscope.analysis.readings import KPI_HELP, READINGS, SECTION_CAPTIONS
from xerscope.app.base.glossary import GLOSSARY, spelled_out
from xerscope.app.base.table_filters import FILTER_HINT, FILTER_RULE, as_dates, keep_mask
from xerscope.app.base.theme import STYLE, theme_loaded
from xerscope.config import DEFAULT_SETTINGS
from xerscope.viz import gantt_assets, logic_graph_assets
from xerscope.viz.charts import STATUS, TEXT


class StatusStyle(NamedTuple):
    label: str
    tone: str  # key of the label's background in STATUS
    mark: str  # Markdown, coloured by the theme


# Check status -> style. Red / amber / green are reserved for status.
FILTER_CHARS = 200  # the longest text a filter field takes: as long as a name
STATUS_STYLE = {
    "pass": StatusStyle("Pass", "good", ":green[**PASS**]"),
    "fail": StatusStyle("Fail", "critical", ":red[**FAIL**]"),
    "info": StatusStyle("Info", "info", ":blue[**INFO**]"),
    "n/a": StatusStyle("N/A", "muted", ":gray[**N/A**]"),
    "error": StatusStyle("Error", "warning", ":orange[**ERROR**]"),
}


# The WBS Gantt (viz/gantt.js), registered once: this module is imported once per process. A
# component, not an iframe, so its colours follow the theme's --st-* variables in the browser.
# gantt_assets() holds only the html, css and js strings; mypy reads its dict[str, str] as also feeding the bool option
GANTT = st.components.v2.component("xerscope_gantt", **gantt_assets())  # type: ignore[arg-type]
# the Gantt's Trace Logic (viz/logic_graph.js), registered the same way
LOGIC_GRAPH = st.components.v2.component("xerscope_logic_graph", **logic_graph_assets())  # type: ignore[arg-type]
# what shuts the menu on a phone: a component, as deploy/Caddyfile refuses the inline script of st.html
MENU_CLOSER = st.components.v2.component(
    "xerscope_page_menu", js=Path(__file__).with_name("page_menu.js").read_text(encoding="utf-8")
)


STRICT_READINGS = "XERSCOPE_STRICT_READINGS"  # set by the tests: a figure without a reading raises


def runtime_table() -> pd.DataFrame:
    """Debug block 12: where the app runs and what Streamlit read, one row per setting."""
    import platform

    import streamlit as st_module

    fonts = ", ".join(f"{face.get('family')} ({face.get('url')})" for face in st.get_option("theme.fontFaces") or [])
    rows = [
        ("Config read", "yes" if theme_loaded() else "no — start with `xerscope app`"),
        ("Working directory (config is read here)", str(Path.cwd())),
        ("theme.font", str(st.get_option("theme.font"))),
        ("theme.fontFaces", fonts or "none"),
        ("server.enableStaticServing (fonts folder)", str(st.get_option("server.enableStaticServing"))),
        ("Fonts inlined as fallback", "no" if theme_loaded() else "yes"),
        ("Style sheet", f"{STYLE} ({STYLE.stat().st_size} bytes)"),
        ("Package", str(Path(__file__).resolve().parents[2])),
        ("Streamlit", st_module.__version__),
        ("Python", platform.python_version()),
    ]
    return pd.DataFrame(rows, columns=["setting", "value"])


ROW_HEIGHT = 33  # pixels per dataframe row, header included in HEADER_HEIGHT
HEADER_HEIGHT = 38
# Tallest a table grows before it scrolls: a table of parameters or a summary, and a list of items.
TABLE_SHORT = 420
TABLE_LONG = 640

# The sentences that several columns share (the help of each column is the third field of COLUMNS).
HELP_TYPE = (
    "P6 task type: Task dependent, Resource dependent, Start or Finish milestone, Level of effort, WBS "
    "summary (TASK.task_type). Milestones and LOE are left out of most checks."
)

HELP_START = (
    "The task's current dates: actual when there is one, else remaining early dates "
    '(docs/architecture.md: "actual > remaining > early"). Date and time of the file.'
)

HELP_ACT_START_DATE = (
    "Dates reported as done (TASK.act_start_date, act_end_date). An actual after the status date is "
    "flagged by P6-10b, DCMA-09, 06A506a."
)

HELP_TARGET_START_DATE = (
    "P6 Planned dates (TASK.target_start_date, target_end_date): the baseline when no baseline file is "
    "set (Baseline: planned dates)."
)

HELP_EARLY_START_DATE = "Earliest dates the CPM forward pass gives (TASK.early_start_date, early_end_date)."

HELP_LATE_START_DATE = (
    "Latest dates without delaying the project (or its Must Finish By), from the backward pass "
    "(TASK.late_start_date, late_end_date)."
)

HELP_CONSTRAINT = (
    "P6 primary / secondary constraint (TASK.cstr_type, cstr_type2) with its date. Hard in P6 Check "
    "Schedule: Mandatory Start, Start On, Mandatory Finish, Finish On (DCMA also counts Start On or Before "
    "and Finish On or Before); soft: On or Before, On or After, As Late As Possible."
)

HELP_PRED_CODE = "Task ID (task_code) of the relationship's predecessor / successor."

HELP_PRED_NAME = "Their names in the update."

HELP_PRED_START = "Current dates of the two ends of the relationship, as Start / Finish above."

HELP_LABOR_BUDGET_HR = (
    "Labor hours: TASK.target_work_qty / act_work_qty / remain_work_qty, else the sums of the task's "
    "labor assignments (docs/formulas.md)."
)

HELP_ACTIVITIES = "Counts of tasks in the update; in progress = started and not complete (`store.py`)."

HELP_CATEGORY = (
    "Changelog: the family of the change (Scope, Dates, Logic, Durations, Resources…), its kind, and the "
    "XER field that changed (docs/formulas.md §5)."
)

HELP_BEFORE = "The field's value in From and in To."

HELP_PCT_PREV = "Task % complete in W−1 / W; 0 when the task is absent (docs/formulas.md)."

HELP_STARTS_KEPT = "The week's counts behind PPC Start and PPC Finish; milestones and LOE left out (docs/formulas.md)."

HELP_NEW = "Task absent from W−1 / absent from W (docs/formulas.md)."

HELP_EARNED_HR_WEEK = (
    "Labor hours earned (budget × Δ% complete, or EV(W) − EV(W−1) with a baseline) / actual hours added "
    "between the two updates (docs/formulas.md)."
)


# column -> (label, kind, help). kind: text | wide | wider | date | datetime | d0 | d1 | d2 | h0 | pct | signed |
# int | bool. help is the sentence of the tooltip; the glossary adds the acronyms of the label.
COLUMNS: dict[str, tuple[str, str, str]] = {
    "task_code": ("Task ID", "text", ""),
    "task_name": (
        "Task name",
        "wide",
        (
            "The task's name as the file writes it (TASK.task_name). Anonymized in downloads when the sidebar "
            "switch is on."
        ),
    ),
    "bl_name": (
        "Task name",
        "wide",
        "The name the baseline gives the task (baseline TASK.task_name), matched on task_code.",
    ),
    "wbs_code": ("WBS", "text", ""),
    "wbs_l1": ("WBS level 1", "text", ""),
    "wbs_name": ("WBS name", "text", ""),
    "type": ("Type", "text", HELP_TYPE),
    "task_type": ("Type code", "text", HELP_TYPE),
    "wbs_sort": ("WBS sort order", "", ""),
    "clndr_id": ("Calendar ID", "", ""),
    "es_gain_plan_d": ("Plan days gained", "", ""),
    "at_gain_plan_d": ("Plan days elapsed", "", ""),
    "status": ("Status", "text", "P6 status: Not started, In progress, Complete (TASK.status_code)."),
    "start": ("Start", "datetime", HELP_START),
    "finish": ("Finish", "datetime", HELP_START),
    "bl_start": ("BL start", "datetime", ""),
    "bl_finish": ("BL finish", "datetime", ""),
    "earned_date": (
        "Earned date",
        "datetime",
        "BL start moved by % complete × BL duration on the task's baseline calendar.",
    ),
    "late_earned_date": ("Late earned date", "datetime", "Earned date moved by the task's baseline total float."),
    "es_wd": ("Earned position (wd)", "d1", "Project calendar days from the plan start to the earned date."),
    "late_es_wd": ("Late position (wd)", "d1", "Project calendar days from the plan start to the late earned date."),
    "bl_duration_d": (
        "BL duration (wd)",
        "d1",
        "Original duration in the baseline's file, days of the task's calendar.",
    ),
    "bl_total_float_d": ("BL total float (wd)", "d1", "Total float stored in the baseline's file."),
    "ev_start": ("EV start", "datetime", ""),  # the EV basis dates (analysis/schedule/baseline.py EV_BASES)
    "ev_finish": ("EV finish", "datetime", ""),
    "act_start_date": ("Actual start", "datetime", HELP_ACT_START_DATE),
    "act_end_date": ("Actual finish", "datetime", HELP_ACT_START_DATE),
    "target_start_date": ("Planned start", "datetime", HELP_TARGET_START_DATE),
    "target_end_date": ("Planned finish", "datetime", HELP_TARGET_START_DATE),
    "early_start_date": ("Early start", "datetime", HELP_EARLY_START_DATE),
    "early_end_date": ("Early finish", "datetime", HELP_EARLY_START_DATE),
    "late_start_date": ("Late start", "datetime", HELP_LATE_START_DATE),
    "late_end_date": ("Late finish", "datetime", HELP_LATE_START_DATE),
    "total_float_d": ("Total float (wd)", "d1", ""),
    "free_float_d": ("Free float (wd)", "d1", ""),
    "remaining_d": ("Remaining duration (wd)", "d1", ""),
    "original_d": ("Original duration (wd)", "d1", ""),
    "finish_variance_wd": ("Finish variance (wd)", "signed", ""),
    "constraint": ("Constraint", "text", HELP_CONSTRAINT),
    "constraint2": ("Secondary constraint", "text", HELP_CONSTRAINT),
    "reason": ("Reason", "wide", "Why the check lists this row, as the rule writes it."),
    "alert": ("Alert", "text", "DX-01: open item, finished task. DX-02: old open item on the longest path."),
    "link": ("Link", "text", "One task of the room and lot (linked); several, or a shared room name (to confirm)."),
    "row": ("Row", "int", "The row of the item in the Excel file."),
    "number": ("Item", "text", "The item's number in Dalux."),
    "subject": ("Subject", "wide", "The item's subject, as the export writes it. Not in the CSV."),
    "room": ("Room", "text", "The room cell of the export, as written."),
    "lot": ("Lot", "text", "The Dalux workflow of the item."),
    "created": ("Created", "datetime", "When the item was created in Dalux, local time."),
    "lagged_from": ("Lag from", "text", "The predecessor the listed lag comes from (a relationship check)."),
    "drives": ("Drives", "text", "The successor this task drives (critical path or dangling checks)."),
    "previous": (
        "Previous update",
        "datetime",
        ("The value in the update one status period earlier (28 days, 06A504a/b): an actual date that changed since."),
    ),
    "now": ("This update", "datetime", "The same field in the update shown."),
    "pred_code": ("Predecessor", "text", HELP_PRED_CODE),
    "pred_name": ("Predecessor name", "wide", HELP_PRED_NAME),
    "succ_code": ("Successor", "text", HELP_PRED_CODE),
    "succ_name": ("Successor name", "wide", HELP_PRED_NAME),
    "lag_hr": ("Lag (h)", "d1", "Relationship lag in hours as P6 stores it (TASKPRED lag). Negative = lead."),
    "lag_d": ("Lag (wd)", "d1", ""),
    "pred_start": ("Pred. start", "datetime", HELP_PRED_START),
    "pred_finish": ("Pred. finish", "datetime", HELP_PRED_START),
    "succ_start": ("Succ. start", "datetime", HELP_PRED_START),
    "succ_finish": ("Succ. finish", "datetime", HELP_PRED_START),
    "pct_complete": (
        "% complete",
        "pct",
        (
            "P6 task % Complete following the task's percent complete type: duration, physical or units "
            "(docs/formulas.md §1.3)."
        ),
    ),
    "on_longest_path": (
        "On longest path",
        "bool",
        "P6's Longest Path column (TASK.driving_path_flag), as P6 stored it when it scheduled the update.",
    ),
    "driving_link": (
        "Driving",
        "bool",
        (
            "P6's Driving checkbox of the Relationships tab: the link sets its successor's early date. P6 does "
            "not export it in the XER (TASKPRED has no such field), so it is recalculated by xerscope's CPM "
            "(`cpm.Schedule.links`); blank when the update cannot be scheduled and on a level-of-effort's "
            "links, which place the LOE. Checked against P6's own relationship date (TASKPRED.aref) on "
            "every reference export (docs/cpm.md)."
        ),
    ),
    "primary": ("Primary constraint", "text", "TASK.cstr_type and cstr_date, under P6's name."),
    "level": (
        "Level",
        "",
        "How many links away from the task shown: 1 for its direct predecessors and successors, 2 for theirs, "
        "and so on (the nearest in any update). Blank on a task opened.",
    ),
    "secondary": ("Secondary constraint", "text", "TASK.cstr_type2 and cstr_date2, under P6's name."),
    "is_critical": (
        "Critical",
        "bool",
        (
            "P6 critical flag: total float ≤ the project's critical threshold, or on the longest path when the "
            "project's critical path type says so (`explain.critical_definition`, `explain.py`)."
        ),
    ),
    "in_snapshot": (
        "In update",
        "bool",
        ("Baseline task still present in the update shown (BAC, PV and EV sum over these; docs/formulas.md §3)."),
    ),
    "labor_budget_hr": ("Budget (h)", "h0", HELP_LABOR_BUDGET_HR),
    "labor_actual_hr": ("Actual (h)", "h0", HELP_LABOR_BUDGET_HR),
    "labor_remaining_hr": ("Remaining (h)", "h0", HELP_LABOR_BUDGET_HR),
    "bl_labor_hr": ("BL budget (h)", "h0", ""),
    "ev_labor_hr": ("EV budget (h)", "h0", ""),
    "schedule_pct": (
        "Schedule %",
        "pct",
        (
            "P6 Schedule % Complete: share of the baseline duration elapsed at the status date, in working time "
            "of the baseline calendar (docs/formulas.md §3)."
        ),
    ),
    "perf_pct": (
        "Performance %",
        "pct",
        "P6 Performance % Complete by the WBS's earned value technique (task %, 0/100, 50/50, custom).",
    ),
    "pv_hr": ("PV (h)", "h0", ""),
    "ev_hr": ("EV (h)", "h0", ""),
    "ac_hr": ("AC (h)", "h0", ""),
    "etc_hr": ("ETC (h)", "h0", ""),
    "eac_hr": ("EAC (h)", "h0", ""),
    "sv_hr": ("SV (h)", "h0", ""),
    "bac_hr": ("BAC (h)", "h0", ""),
    "ev_gain_hr": ("EV gained (h)", "signed", "Hours earned since the previous update."),
    "pv_gain_hr": ("PV gained (h)", "signed", "Hours planned since the previous update."),
    "spi_week": ("SPI of the week", "d2", "Hours earned in the week over the hours its opening update asked of it."),
    "ac_gain_hr": ("AC gained (h)", "signed", "Actual hours added since the previous update."),
    "anomaly": ("What does not add up", "text", ""),
    "named_in_p6": ("Named in P6 by", "text", "The update whose P6 Project Baseline it is (PROJECT.sum_base_proj_id)."),
    "tasks_held": ("Tasks held", "int", "Tasks of the update this baseline holds, matched by Task ID."),
    "bac_cost": ("BAC (cost)", "h0", ""),
    "pv_cost": ("PV (cost)", "h0", ""),
    "ev_cost": ("EV (cost)", "h0", ""),
    "spi_cost": ("SPI", "d2", ""),
    "pv_pct": ("Percent scheduled", "pct", "PV / BAC in %, labor hours (P6 Planned Value / Budget At Completion)."),
    "ev_pct": ("Percent complete", "pct", "EV / BAC in %, labor hours (P6 Earned Value / Budget At Completion)."),
    "spi": ("SPI (labor units)", "d2", ""),
    "spi_4w": ("SPI (4 weeks)", "d2", ""),
    "productivity": ("EV / AC (baselined work)", "d2", ""),
    "cpi": ("CPI (labor units)", "d2", ""),
    "ac_unbaselined_hr": ("AC outside BL (h)", "h0", ""),
    "deleted_since_bl": ("Deleted since BL", "int", ""),
    "pv_deleted_hr": ("PV of deleted (h)", "h0", ""),
    "bei_p6": ("BEI (P6)", "d2", ""),
    "bei_dcma": ("BEI (DCMA)", "d2", ""),
    "ev_technique": ("EV technique", "text", ""),
    "data_date": (
        "Status date",
        "date",
        (
            "The project's status date (PROJECT.last_recalc_date; the model falls back to plan_start_date, "
            '`xer/model.py`). Every "before / after the status date" check counts from it.'
        ),
    ),  # the PPC tables label it "Week ending" on purpose: one row per week
    "source": ("File", "text", "The XER file the update was read from."),
    "forecast_finish": (
        "Forecast finish",
        "datetime",
        (
            "Latest finish of the project's tasks in this update (actual, else remaining, else early finish; "
            '`KPI_FORMULAS` "Forecast finish").'
        ),
    ),
    "first_forecast": ("First forecast", "date", "The milestone's forecast date in the first update loaded."),
    "latest_forecast": ("Latest forecast", "date", "The milestone's forecast date in the latest update."),
    "last_week_wd": (
        "Last update (wd)",
        "signed",
        (
            "Move of the milestone's forecast between the last two updates, in working days of its calendar; a "
            "later forecast reads negative. Blank when an earlier update holds the milestone and one of the "
            "last two does not; 0 for a milestone new in the latest."
        ),
    ),
    "finish_shift_wd": ("Finish shift (wd)", "signed", ""),
    "activities": ("Tasks", "int", HELP_ACTIVITIES),
    "complete": ("Complete", "int", HELP_ACTIVITIES),
    "in_progress": ("In progress", "int", HELP_ACTIVITIES),
    "not_started": ("Not started", "int", HELP_ACTIVITIES),
    "critical": ("Critical", "int", "Count of tasks flagged critical (`store.py`)."),
    "relationships": ("Relationships", "int", "Count of TASKPRED rows of the update (`store.py`)."),
    "pct_complete_count": ("% complete (count)", "pct", "100 × complete / tasks, a count, not hours (`store.py`)."),
    "category": ("Category", "text", HELP_CATEGORY),
    # the Messages page: what reading the files said (store.Message)
    "message": (
        "Message",
        "wider",
        "What reading the file said, without the file name: the same words from several files are one row.",
    ),
    "file_count": ("Files", "int", "How many files of the series said it."),
    "file_names": ("File names", "wide", "The files that said it, in the order of the series."),
    "rows": (
        "Rows",
        "int",
        "Rows of the file the message counts; summed over the files when the row is a message of several. "
        "Blank when it counts none.",
    ),
    "change": ("Change", "text", HELP_CATEGORY),
    "field": ("Field", "text", HELP_CATEGORY),
    "total": ("Changes", "int", "Number of changes in the category."),
    "kinds": ("Kinds of change", "wider", "The kinds of change seen in the category, sorted."),
    "before": ("Before", "text", HELP_BEFORE),
    "after": ("After", "text", HELP_BEFORE),
    "delta": (
        "Δ",
        "signed",
        (
            "After − before; for a start or finish, working days gained (+) or lost (−) on the task's calendar, a"
            " later date reads negative (`changelog.py`)."
        ),
    ),
    "pct_prev": ("% previous", "pct", HELP_PCT_PREV),
    "pct_now": ("% now", "pct", HELP_PCT_PREV),
    "pct_delta": ("Δ % complete", "signed", "pct_now − pct_prev, points (docs/formulas.md)."),
    "commitment": (
        "Commitment",
        "text",
        (
            "Start or Finish: what W−1 forecast to start before W's status date or to finish by it "
            "(Last Planner System (PPC); docs/formulas.md)."
        ),
    ),
    "kept": ("Kept", "bool", "The commitment was met in W: started / complete on or before the status date."),
    "in_update": (
        "In update",
        "bool",
        "The committed task is still in W; a deleted task is listed and left out of the counts.",
    ),
    "status_now": ("Status now", "text", "The task's status in W (deleted when absent)."),
    "planned_date": ("Forecast at W−1", "datetime", "The start or finish W−1 forecast for the committed end."),
    "starts_kept": ("Starts kept", "int", HELP_STARTS_KEPT),
    "starts_committed": ("Starts committed", "int", HELP_STARTS_KEPT),
    "finishes_kept": ("Finishes kept", "int", HELP_STARTS_KEPT),
    "finishes_committed": ("Finishes committed", "int", HELP_STARTS_KEPT),
    "ppc_start": ("PPC Start", "pct", ""),
    "ppc_finish": ("PPC Finish", "pct", ""),
    "ppc_week": ("PPC W/W−1", "pct", ""),
    "start_var_w1": ("Start var. vs W−1 (wd)", "signed", ""),
    "finish_var_w1": ("Finish var. vs W−1 (wd)", "signed", ""),
    "start_var_w2": ("Start var. vs W−2 (wd)", "signed", ""),
    "finish_var_w2": ("Finish var. vs W−2 (wd)", "signed", ""),
    "actual_date": ("Actual", "datetime", "The actual start or finish W reports, when kept."),
    "forecast_now": ("Forecast now", "datetime", "W's forecast for the committed end when it was not kept."),
    "new": ("New", "bool", HELP_NEW),
    "deleted": ("Deleted", "bool", HELP_NEW),
    "earned_hr_week": ("Earned this week (h)", "h0", HELP_EARNED_HR_WEEK),
    "actual_hr_week": ("Actual this week (h)", "h0", HELP_EARNED_HR_WEEK),
    "budget_before_hr": ("Budget before (h)", "h0", "Budgeted labor hours in the schedule compared against."),
    "budget_now_hr": ("Budget now (h)", "h0", "Budgeted labor hours in the update."),
    "ev_now_hr": ("EV, new budget (h)", "h0", "Hours earned if the update's own budget were used."),
    "budget_hr": ("Budget (h)", "h0", "Σ labor budget hours of the WBS node's tasks (docs/formulas.md)."),
    "activities_progressed": (
        "Tasks progressed",
        "int",
        "Tasks of the node whose % complete rose this week (docs/formulas.md).",
    ),
    "progress_pts": (
        "Progress (pts)",
        "signed",
        ("100 × earned hours this week / budget hours of the node, points of % complete (docs/formulas.md)."),
    ),
    "id": ("ID", "text", ""),
    "group": ("Group", "text", "The standard's grouping of the check (the TOML's group)."),
    "check": ("Check", "wide", "The check's name in the standard."),
    "target": ("Target", "text", "The threshold the standard sets, in the check's unit (%, count, ratio, pass/fail)."),
    "result": (
        "Result",
        "text",
        ("The value found, in the check's unit; n/a when the population is empty or an input (baseline) is missing."),
    ),
    "count": ("Found / checked", "text", "Numerator / denominator behind the result (`checks.py`)."),
    "note": (
        "Note",
        "wide",
        "What the check could not count or read, and the baseline it was computed on (`checks.py`).",
    ),
    "flagged": ("Items listed", "int", "Number of tasks or links the check lists."),
    "found_exp": ("Found (report)", "int", "The found count typed from the P6 Check Schedule report."),
    "total_exp": ("Total (report)", "int", "The total count typed from the P6 Check Schedule report."),
    "match": ("Match", "bool", "Ticked when xerscope's counts equal the report's."),
    "table": ("Table", "text", "The name of an export table."),
    "columns": ("Columns", "int", "Number of columns of the table."),
    "formula": ("Formula", "wider", "How the measure is computed."),
    "horizon": ("Updates ahead", "int", "How many updates before the week the plan read is."),
    "wwp": ("Weekly plan", "int", "Commitments of the weekly work plan of the week."),
    "ta_pct": ("TA (%)", "d0", "Tasks Anticipated: the share of the week's commitments the earlier plan already held."),
    "tmr_pct": (
        "TMR (%)",
        "d0",
        "Tasks Made Ready: the share of what the earlier plan held for the week that was kept.",
    ),
    # Delay analysis (analysis/updates/forensics.py, analysis/updates/longest_path.py)
    # the Report page's own columns
    "alert_subject": ("Subject", "text", "What the alert is about."),
    "alert_message": ("What the figures say", "wider", "The figure that crossed a threshold, and what it means."),
    "due_date": ("Due date", "datetime", "Forecast start or finish; before the status date, it is overdue."),
    "due": ("Due", "text", "What is due on that date: the start or the finish of the task."),
    "since_first_wd": (
        "Since first update (wd)",
        "signed",
        "Move of the milestone's forecast since the first update, in working days of its calendar; days lost negative.",
    ),
    "week_to": ("Week to", "text", "Status date that closes the week; the last row is the whole month."),
    "kept_of": ("Kept", "text", "Commitments kept out of those made for the week, starts and finishes together."),
    "month_start": ("Start of month", "date", "Date of the milestone in the update that opens the month."),
    "month_wd": (
        "This month (wd)",
        "signed",
        "Move of the milestone in the month, in working days of its calendar; days lost negative.",
    ),
    "bl_date": ("BL date", "datetime", "Its date in the baseline: the start of a start milestone, else the finish."),
    "baseline_wd": (
        "Against baseline (wd)",
        "signed",
        "Its date now against the baseline's, in working days of its calendar; days lost negative.",
    ),
    "plan_before_wd": (
        "Against the plan before (wd)",
        "signed",
        "Its date now against the baseline in force before, in working days of its calendar; days lost negative.",
    ),
    "times_missed": ("Times missed", "int", "Weeks of the month it was announced and did not take place."),
    "first_planned": ("First announced for", "datetime", "The date the month's first plan to announce it gave."),
    "late_date": ("Late date", "datetime", "Latest date the plan allowed, as P6 stored it at the start of the month."),
    "planner_reason": ("Reason", "wider", "Why the change was made: yours to write, printed in the report."),
    "standard": ("Standard", "text", "The set of checks run on the schedule."),
    "passed_now": ("Criteria passed", "text", "Criteria that pass / criteria evaluated, on this update."),
    "passed_before": ("Passed before", "text", "The same on the previous update."),
    "newly_failing": ("Newly failing", "wide", "Criteria that fail on this update and did not on the previous one."),
    "fixed": ("Fixed", "wide", "Criteria that failed on the previous update and no longer do."),
    "step": (
        "Step",
        "text",
        "The label of the step: a kind of change in the half-step reading, a population step in a funnel.",
    ),
    "removed": ("Removed", "int", "Rows the step took out of the population."),
    "left": ("Left", "int", "Rows left after the step; the last step's left is the denominator."),
    "shift_wd": ("Shift (wd)", "signed", ""),
    "changes": ("Changes applied", "int", ""),
    # what the baseline asks for in the next four weeks (analysis/against_baseline/baseline_lookahead.py)
    "outlook": ("What the schedule gives", "text", "Where the update's date falls: on the baseline's, or after it."),
    "overdue": ("Overdue", "bool", "The baseline dates it on or before the status date and it is still open."),
    # who carries the variance (analysis/against_baseline/variance_by_group.py)
    "work_part": ("Part of the work", "text", "WBS level 1, or value of the task code picked above the table."),
    "furthest_behind": ("Furthest behind", "text", "The task with the most hours missing."),
    "lowest_float_d": (
        "Lowest float (wd)",
        "d1",
        "Lowest total float among the tasks behind: at zero or below, no slack before a date to hold (finish, "
        "Must Finish By or constraint).",
    ),
    "tasks_behind": ("Tasks behind", "int", "Those that earned fewer hours than planned at the status date."),
    # Delay analysis by activity code (analysis/updates/delay_by_code.py)
    "code_value": ("Code value", "text", "Value of the task code picked, as the earlier update assigns it."),
    "delayed_tasks": ("Tasks off plan", "int", "Tasks of this value that lost or gained time by themselves."),
    "alone_wd": (
        "Finish shift, alone (wd)",
        "signed",
        "Shift of the finish if only the tasks of this value had left the plan; days lost negative. "
        "The values do not add up when delays run in parallel.",
    ),
    "start_move_d": (
        "Own start move (wd)",
        "signed",
        "Days of the task's calendar between the start its predecessors allowed and its start; late is negative.",
    ),
    "duration_move_d": (
        "Own duration move (wd)",
        "signed",
        "Days of the task's calendar lost (negative) or gained once started.",
    ),
    "finish_case": ("Finish held by", "text", ""),
    "held_by": ("Date that holds it", "datetime", ""),
    "finish_before_replanning": ("Finish before replanning", "datetime", ""),
    "slip_wd": (
        "Slip (wd)",
        "signed",
        (
            "Shift of the finish due to progress, in working days of the project calendar; a later finish reads "
            "negative (AACE RP 29R-03 3.4.K.4.d)."
        ),
    ),
    "replanning_wd": ("Replanning (wd)", "signed", ""),
    "residual_wd": ("Residual (wd)", "signed", ""),
    "period_wd": ("Period (wd)", "d1", ""),
    "engine_gap_wd": ("Recalculated vs file (wd)", "signed", ""),
    "longest_path_float_d": ("Longest path float (wd)", "d1", ""),
    "tasks_matched": ("Tasks matched", "int", ""),
    "tasks_added": ("Tasks added", "int", ""),
    "tasks_deleted": ("Tasks deleted", "int", ""),
    "matched": ("Matched", "int", "Tasks found in both updates, matched by Task ID."),
    "added": ("Added", "int", "Tasks the update holds and the previous one did not."),
    "float_before_d": ("Total float before (wd)", "d1", ""),
    "path_source": ("Path read from", "text", ""),
    "on_path": ("On the path", "int", ""),
    "stayed": ("Stayed", "int", ""),
    "entered": ("Entered", "int", ""),
    "left_finished": ("Left: finished", "int", ""),
    "left_open": ("Left: still open", "int", ""),
    "left_deleted": ("Left: deleted", "int", ""),
    "stability": ("Stability", "d2", ""),
    "path_committed": ("Commitments on the path", "int", ""),
    "path_kept": ("Kept on the path", "int", ""),
    "ppc_path": ("PPC on the path", "pct", ""),
    "within the lookahead": ("Within the lookahead", "int", ""),
    "beyond the lookahead": ("Beyond the lookahead", "int", ""),
    "beyond_pct": ("Share beyond", "pct", ""),
}
HIDDEN = {"total_float_hr_cnt"}  # stored P6 units, kept in exports but not shown
MISSING = "–"  # written for a value that is not there: a date, a number, a cell of a table
SHIFT_WD_FORMAT = "{:+.1f} wd"  # a move of a finish, in working days, the same on every page
SHIFT_WD_SENTENCE = "Working days gained (+) or lost (−); a later finish reads negative."


_MD_SPECIAL = str.maketrans({character: "\\" + character for character in "\\`*_{}[]()#+-.!|<>~$"})


# A date in a KPI or a caption is read inside a sentence, so its month is a word ("02 Nov 2026");
# a date in a table or a chart hover is a column to compare and sort, so it stays ISO
# (2026-11-02), the order P6 shows in its own grids.
def fmt_date(timestamp, missing: str = MISSING) -> str:
    """A date for display ("02 Nov 2026"); ``missing`` stands for NaT / None."""
    return missing if pd.isna(timestamp) else f"{timestamp:%d %b %Y}"


def stamp(timestamp) -> str:
    """A date for file names and titles (2026-11-02)."""
    return f"{timestamp:%Y-%m-%d}"


def fmt_number(value, template: str = "{:.1f}", missing: str = MISSING) -> str:
    """A number for display; ``missing`` stands for NaN / None."""
    return missing if value is None or pd.isna(value) else template.format(value)


def blank_missing(frame: pd.DataFrame, missing: str = MISSING) -> pd.DataFrame:
    """None / NaN in the text columns written as ``missing``: st.dataframe would write "None"."""
    out = None
    for column in frame.columns:
        values = frame[column]
        if (pd.api.types.is_object_dtype(values) or pd.api.types.is_string_dtype(values)) and values.isna().any():
            out = frame.copy() if out is None else out
            out[column] = values.astype(object).where(values.notna(), missing)
    return frame if out is None else out


def chart(figure, reading: str | None = None, **kwargs) -> None:
    """A Plotly figure in the house style: no mode bar (it stays on screen on a touch screen), the
    hover text in the theme's text colour (Streamlit's Plotly theme fades it to 3.5:1).

    A "How to read" popover goes above it: the READINGS key given as ``reading``, else the one the
    builder set in the figure's layout. Under XERSCOPE_STRICT_READINGS=1 a figure with neither raises."""
    key = reading
    if key is None and figure.layout.meta:
        key = figure.layout.meta.get("reading")
    if key is None and os.environ.get(STRICT_READINGS) == "1":
        raise ValueError("A figure without a reading key: its builder sets layout.meta['reading'].")
    reading_popover(key)
    theme = getattr(st.context.theme, "type", None) or "light"
    figure.update_layout(hoverlabel=dict(font=dict(color=TEXT.get(theme, TEXT["light"]))))
    kwargs.setdefault("width", "stretch")
    st.plotly_chart(figure, config={"displayModeBar": False}, **kwargs)


def reading_popover(key: str | None) -> None:
    """A "How to read" popover with the paragraphs of ``READINGS[key]``, the empty ones left out;
    nothing when ``key`` is None. The source is shown without web addresses, as ``show_method``
    shows a check's."""
    if key is None:
        return
    reading = READINGS[key]
    paragraphs = {
        "How to read": reading.how,
        "What it means": reading.meaning,
        "What to conclude": reading.conclude,
        "Source": without_addresses(reading.source),
    }
    with st.popover("How to read", icon=":material/help:"):
        st.markdown("\n\n".join(f"**{title}.** {text}" for title, text in paragraphs.items() if text))


def table_height(rows: int, max_height: int) -> int:
    """Pixel height of a dataframe with ``rows`` rows, capped at ``max_height``."""
    return min(ROW_HEIGHT * rows + HEADER_HEIGHT, max_height)


_ADDRESS_IN_BRACKETS = re.compile(r"\s*\((?:https?://|www\.)[^\s)]*\)")
_ADDRESS = re.compile(r"(?:https?://|www\.)\S+")


def without_addresses(text: str) -> str:
    """``text`` less its web addresses, an address in brackets going with its brackets: the app
    shows no external link, and Streamlit turns a bare address into one. The addresses of the
    sources are in docs/standards.md, Sources."""
    return " ".join(_ADDRESS.sub("", _ADDRESS_IN_BRACKETS.sub("", text)).split())


# Streamlit's Markdown links a bare web or mail address by itself, escaped or not. A word joiner
# (invisible, no line break) after "http", "https", "www" or "@" keeps it from reading one.
NO_LINK = "\u2060"
_LINKED_BY_ITSELF = re.compile(r"https?(?=://)|www(?=\.)|(?<=[\w.+-])@(?=[\w-])", re.IGNORECASE)
# Streamlit writes an arrow or a dash for one of these standing alone (<->, ->, <-, --, >=, <=, ~=): the
# word joiner goes after its first sign.
_REPLACED_BY_ITSELF = re.compile(r"(?<!\S)(?:<(?=->|-(?!\S)|=(?!\S))|-(?=[->](?!\S))|[>~](?==(?!\S)))")
_ENTITY_OPENING = re.compile(r"&(?=\\?#?\w+;)")  # Markdown reads "&amp;" as "&"


GENERATIONS = "widget_generations"  # scope -> how many times its widgets started afresh


KEPT_CHOICES = "kept_choices"  # the session keys ``forget_choices`` drops


def kept(key: str) -> dict:
    """Return the ``key`` and ``persist_state`` of a widget of a page: its value is kept while other pages are
    read (Streamlit, Widget behavior), until ``forget_choices``."""
    st.session_state.setdefault(KEPT_CHOICES, set()).add(key)
    return {"key": key, "persist_state": "session"}


def forget_choices() -> None:
    """Drop every choice ``kept`` named: they were made on the files read before."""
    for key in st.session_state.pop(KEPT_CHOICES, ()):
        st.session_state.pop(key, None)


def fresh_key(scope: str, name: str) -> str:
    """Key of a widget of ``scope``: ``scope:name``, then ``scope:name@n`` after the n-th ``start_afresh``.

    A widget whose key outlives a reset, or a window that closed, keeps its value in the browser or
    in the server (Streamlit drops stale widgets only after a run that was not stopped by st.stop()),
    and sends it back at the next rerun. A widget under a new key starts from its own default.
    """
    generation = st.session_state.get(GENERATIONS, {}).get(scope, 0)
    return f"{scope}:{name}" if generation == 0 else f"{scope}:{name}@{generation}"


def start_afresh(scope: str) -> None:
    """Give the widgets of ``scope`` new keys (``fresh_key``) and drop what the old ones hold."""
    generations = st.session_state.setdefault(GENERATIONS, {})
    generations[scope] = generations.get(scope, 0) + 1
    for key in [key for key in st.session_state if str(key).startswith(f"{scope}:")]:
        del st.session_state[key]


def show_read_errors(target) -> None:
    """Show the errors met reading the files, one box each, in ``target`` (the sidebar or the page).

    The one place their text is made, so the sidebar and the empty page say the same.
    """
    pick_error = st.session_state.get("pick_error")  # a project pick refused, until a pick is applied
    for error in [*st.session_state.get("errors", []), *([pick_error] if pick_error else [])]:
        target.error(md_text(error))  # the file's text: a table or column name


# A colon that opens a Streamlit shortcode: ":name:" an emoji, ":material/name:" an icon, ":red" a colour.
_SHORTCODE_COLON = re.compile(r":(?=[A-Za-z]|[\w+-]+:)")


def md_text(value: object) -> str:
    """Text from a schedule file, shown literally inside Markdown: no link, image, emphasis,
    LaTeX ($...$) or shortcode can come from an activity name or code, an address in it included."""
    unlinked = _LINKED_BY_ITSELF.sub(lambda found: found.group() + NO_LINK, str(value))
    unlinked = _SHORTCODE_COLON.sub(":" + NO_LINK, unlinked)
    unreplaced = _REPLACED_BY_ITSELF.sub(lambda found: found.group() + NO_LINK, unlinked)
    return _ENTITY_OPENING.sub(r"\\&", unreplaced.translate(_MD_SPECIAL))


# What md_text escapes only to keep a line from reading as a list, heading, link target or table cell:
# harmless inside a label, past its first characters (a line starts at the label's start, "1." included).
_INERT_IN_LABEL = re.compile(r"\\(?=[-.()+!#{}|])|(?<=[A-Za-z0-9])\\(?=_[A-Za-z0-9])")


def label_text(value: object) -> str:
    """Text from a schedule file for a widget's label: ``md_text`` without the escapes that only matter elsewhere.

    The label is also the widget's accessible name (Streamlit 1.67 has no separate one), and it reads
    the escapes out: a file name keeps its hyphens, dots, brackets and inner underscores plain.
    """
    text = md_text(value)
    leading_digits = sum(1 for _ in takewhile(str.isdigit, text))

    def unescape(found: re.Match) -> str:
        """Keep the escape on the label's first characters, where a list or heading could start."""
        return found.group() if found.start() <= leading_digits else ""

    return _INERT_IN_LABEL.sub(unescape, text)


_ZERO = re.compile(r"^[+\-\u2212]?0(\.0+)?(?![\d.])")


def delta_colour(delta, colour: str) -> str:
    """st.metric's delta_color, with a change of zero ("+0 since the previous update", "+0.0 wd") drawn neutral:
    st.metric colours it by its sign, red or green, as if something had moved."""
    return "off" if delta is not None and _ZERO.match(str(delta).strip()) else colour


def kpis(
    items: Sequence[tuple],
    formulas: Mapping[str, Mapping[str, str]] | None = None,
    helps: Mapping[str, str] = KPI_HELP,
) -> None:
    """A readout, one line per figure: (label, value[, delta[, help[, delta_color]]]). Past four
    figures the lines run in two columns. The lines are st.metric, drawn as rows by style.css.
    ``formulas`` (label -> standard -> formula, analysis/readings.py KPI_FORMULAS) opens a
    "Formulas" popover under the readout for the labels it knows. A figure given no help takes the
    one ``helps`` holds for its label (analysis/readings.py KPI_HELP); a help that depends on the
    data is given with the figure."""
    labels = tuple(str(item[0]) for item in items)
    with st.container(key=f"kpis_{zlib.crc32('|'.join(labels).encode()):08x}"):
        columns = st.columns(2, gap="large") if len(items) > 4 else [st.container()]
        per_column = -(-len(items) // len(columns))  # read down the first column, then the second
        for index, item in enumerate(items):
            _figure(columns[index // per_column], index, item, helps)
    if formulas:
        formulas_popover(labels, formulas)


def _figure(box, index: int, item: tuple, helps: Mapping[str, str]) -> None:
    """One line of a readout, drawn in ``box``: (label, value[, delta[, help[, delta_color]]])."""
    label, value, *rest = item
    delta = rest[0] if len(rest) > 0 else None
    help_ = (rest[1] if len(rest) > 1 else None) or helps.get(label)
    colour = rest[2] if len(rest) > 2 else "normal"
    help_ = "\n\n".join(part for part in (help_, spelled_out(label)) if part) or None
    delta_color = delta_colour(delta, colour)
    if delta_color == "off":
        # marked for style.css: Streamlit's neutral chip is a fixed grey, too faint on the
        # light theme, and the page's text colour replaces it
        box = box.container(key=f"kpi_off_{index}_{zlib.crc32(label.encode()):08x}")
    # delta_color is "off" or the caller's colour name; st.metric checks it, its stub lists the names
    box.metric(label, value, delta=delta, help=help_, delta_color=delta_color)  # type: ignore[arg-type]


def formulas_popover(labels: Sequence[str], formulas: Mapping[str, Mapping[str, str]]) -> None:
    """A "Formulas" popover: how each figure of the readout is computed, by standard. Nothing when
    ``formulas`` knows none of the labels."""
    known = [label for label in labels if label in formulas]
    if not known:
        return
    with st.popover("Formulas", icon=":material/function:", help="How each figure is computed, by standard"):
        for label in known:
            lines = "\n".join(f"- *{standard}* · {formula}" for standard, formula in formulas[label].items())
            st.markdown(f"**{label}**\n{lines}")


SCORE_HELP = (
    "Criteria in pass / criteria evaluated (pass + fail); info and n/a checks are not evaluated; a criterion "
    "written as several metrics (the same item) fails when one of them fails. "
    "A xerscope convention: no source defines a global score, and a failed check is a flag to read, "
    "not a verdict on the schedule."
)


def score_cards(scores: dict) -> None:
    """One card per standard: ``"<name> score"``, the share of evaluated checks that pass, then the
    count evaluated and the failed ids. A standard whose score is None is not computed yet."""
    with st.container(key="score_cards"):
        cols = st.columns(len(scores))
    for col, (name, score) in zip(cols, scores.items(), strict=True):
        label = f"{label_text(name)} score"
        help_ = "\n\n".join(part for part in (SCORE_HELP, spelled_out(label)) if part)
        if score is None:
            # a short value: a long one is cut with an ellipsis in a card
            col.metric(
                label, MISSING, delta="not computed yet", delta_color="off", delta_arrow="off", help=help_, border=True
            )
        else:
            col.metric(
                label,
                score.value,
                delta=score.detail,
                delta_color="off",
                delta_arrow="off",
                # the card cuts a long list of failed checks: the help carries the whole of it
                help="\n\n".join((help_, md_text(score.detail))),
                border=True,
            )


def _shown_pages(section: list[st.Page]) -> list[st.Page]:
    return [page for page in section if page.visibility == "visible"]  # Report, set aside, is hidden


def _page_links(box, links: Mapping[str, st.Page], current: str) -> None:
    """Write one link per page in ``box``; ``current`` in bold, and in words for a screen reader (st.page_link
    sets no aria-current; style.css hides them from the eye)."""
    for label, page in links.items():
        box.page_link(page, label=f"**{label}** *(current)*" if label == current else label)


def page_menu(sections: Mapping[str, list[st.Page]], current: st.Page) -> None:
    """Write the menu in the sidebar, the same at every width: one entry per section, which opens its first page."""
    first_pages = {name: _shown_pages(pages)[0] for name, pages in sections.items()}
    shown = next(name for name, pages in sections.items() if current in pages)
    menu = st.sidebar.container(key="page_menu")
    _page_links(menu, first_pages, shown)
    with menu:
        MENU_CLOSER(key="page_menu_closer")


def section_tabs(sections: Mapping[str, list[st.Page]], current: st.Page) -> None:
    """Write the pages of the section ``current`` is in, side by side above it; nothing for a page alone."""
    section = next(pages for pages in sections.values() if current in pages)
    tabs = {page.title: page for page in _shown_pages(section)}
    if len(tabs) > 1:
        _page_links(st.container(key="section_tabs", horizontal=True), tabs, current.title)


def glossary() -> None:
    """Every acronym of the pages, spelled out with its definition and source, in the sidebar: it
    shows on every page, including those that stop early."""
    with st.sidebar.expander("Glossary", icon=":material/menu_book:"):
        st.markdown(
            "\n".join(
                f"- **{token}**: {name}. {definition} *({source})*"
                for token, (name, definition, source) in sorted(GLOSSARY.items(), key=lambda item: item[0].lower())
            )
        )


def section(title: str, caption: str = "") -> None:
    """Write a section heading and the line under it: ``caption``, else the one of its title.

    The fixed captions are analysis/readings.py SECTION_CAPTIONS; one that depends on the data is given.
    """
    st.subheader(title)
    caption = caption or SECTION_CAPTIONS.get(title, "")
    if caption:
        st.caption(caption)


# Message boxes, one rule for every page. info: a choice the user still has to make, or a page that does
# not apply (need). warning: a result is shown but is to be read with care (``notices``). error: nothing can
# be shown, and the page stops (st.error where it stops).
def need(text: str) -> None:
    """Show ``text`` as the choice still to make, or the reason the page does not apply."""
    st.info(text)


@dataclass(frozen=True)
class Notice:
    """A message: ``sentence``, one line on what is wrong and what to do; ``why``, its cause and figures."""

    sentence: str
    why: str = ""
    level: str = "warning"  # error: not read; warning: read the figures with care; info: a choice to make


NOTICE_ICONS = {"error": ":material/error:", "warning": ":material/warning:", "info": ":material/info:"}


def notices(messages: list[Notice], target=st) -> None:
    """Show the sentence of each message, then one button that opens the reasons of them all."""
    for message in messages:
        getattr(target, message.level)(message.sentence, icon=NOTICE_ICONS[message.level])
    explained = [message for message in messages if message.why]
    if not explained:
        return
    with target.popover("Why", icon=":material/help:", help="What each message comes from, and what it changes"):
        for message in explained:
            st.markdown(f"**{message.sentence}**  \n{message.why}")


def renumbering_listed(pairs: pd.DataFrame) -> str:
    """Return the pairs of ``analysis.schedule.baseline.renumbered`` as "A100 → X100, ...", shown literally."""
    return ", ".join(f"{md_text(old)} → {md_text(new)}" for old, new in pairs.itertuples(index=False))


def block(title: str, caption: str = "") -> None:
    """A titled part of a section: one question of a form among several."""
    st.markdown(f"##### {title}")
    if caption:
        st.caption(caption)


def _has_time(values: pd.Series) -> bool:
    timestamps = as_dates(values).dropna()
    return bool(len(timestamps)) and bool(((timestamps.dt.hour != 0) | (timestamps.dt.minute != 0)).any())


def _infer_kind(values: pd.Series) -> str:
    """Display kind of a column that is not in COLUMNS, from its dtype."""
    if pd.api.types.is_datetime64_any_dtype(values):
        return "datetime"
    if pd.api.types.is_bool_dtype(values):
        return "bool"
    if pd.api.types.is_float_dtype(values):
        return "d1"
    if pd.api.types.is_integer_dtype(values):
        return "int"
    return "text"


NUMBER_FORMATS = {
    "d0": "%.0f",
    "d1": "%.1f",
    "d2": "%.2f",
    "d3": "%.3f",
    "h0": "%,.0f",
    "thousands": "%,d",
    "pct": "%.1f %%",
    "signed": "%+.1f",
    "int": "%d",
}


def column_help(column: str, label: str) -> str | None:
    """The tooltip of a column: its sentence in COLUMNS, then the acronyms its label holds, spelled out."""
    sentence = COLUMNS.get(column, ("", "", ""))[2]
    return "\n\n".join(part for part in (sentence, spelled_out(label)) if part) or None


def _column_for(label: str, kind: str, values: pd.Series, help_: str | None):
    if kind in ("date", "datetime"):
        with_time = kind == "datetime" and _has_time(values)
        return st.column_config.DatetimeColumn(
            label, format="YYYY-MM-DD HH:mm" if with_time else "YYYY-MM-DD", help=help_
        )
    if kind in NUMBER_FORMATS:
        return st.column_config.NumberColumn(label, format=NUMBER_FORMATS[kind], help=help_)
    if kind == "bool":
        return st.column_config.CheckboxColumn(label, help=help_)
    if kind == "wide":
        return st.column_config.TextColumn(label, width="medium", help=help_)
    if kind == "wider":
        return st.column_config.TextColumn(label, width="large", help=help_)
    return st.column_config.TextColumn(label, help=help_)


def number_columns(kind: str, *names: str, **labels: str) -> dict:
    """Return the ``overrides`` of ``table`` that write columns in the ``kind`` format of NUMBER_FORMATS.

    A column of ``names`` is labelled with its field name; ``labels`` gives column=label for the others.
    """
    labelled = {**{name: name for name in names}, **labels}
    return {
        column: st.column_config.NumberColumn(label, format=NUMBER_FORMATS[kind]) for column, label in labelled.items()
    }


def count_columns(*names: str, **labels: str) -> dict:
    """Return the ``overrides`` of ``table`` that write whole-number columns as counts (see ``number_columns``)."""
    return number_columns("int", *names, **labels)


def column_config(frame: pd.DataFrame, overrides: dict | None = None, raw_labels: bool = False) -> dict:
    """Label, format and tooltip of each column. ``raw_labels`` keeps the field names as written (the XER
    field, the analysis column), for tables read beside P6: formats are unchanged and the tooltip is the
    glossary's acronyms only, since a field name can mean another thing there than in COLUMNS."""
    config: dict = {}
    for column in frame.columns:
        label, kind, _ = COLUMNS.get(column, (str(column).replace("_", " ").capitalize(), "", ""))
        if raw_labels:
            label = str(column)
            help_ = spelled_out(label) or None
        else:
            help_ = column_help(column, label)
        config[column] = _column_for(label, kind or _infer_kind(frame[column]), frame[column], help_)
    config.update(overrides or {})
    return config


# How a filter text is read is in table_filters; the kind of a column comes from COLUMNS, which is here.
def filter_kind(column: str, values: pd.Series) -> str:
    """text | number | date: how a column's filter text is read."""
    if pd.api.types.is_bool_dtype(values):  # a yes/no column, whatever its name says elsewhere: the words it holds
        return "text"
    kind = COLUMNS.get(column, ("", "", ""))[1] or _infer_kind(values)
    if kind in ("date", "datetime"):
        return "date"
    if kind in NUMBER_FORMATS and pd.api.types.is_numeric_dtype(values):
        return "number"
    return "text"


def filter_hint(column: str, values: pd.Series) -> str:
    """Return the placeholder of a column's filter; a yes/no column is filtered on the words it holds."""
    if pd.api.types.is_bool_dtype(values):
        return "true, false"
    return FILTER_HINT[filter_kind(column, values)]


def filter_rows(frame: pd.DataFrame, filters: Mapping[str, str]) -> tuple[pd.DataFrame, dict[str, str]]:
    """Rows of ``frame`` that every filter keeps, and the filters that could not be read
    (column -> message). A filter that cannot be read is skipped, not applied."""
    keep = pd.Series(True, index=frame.index)
    errors: dict[str, str] = {}
    for column, raw in filters.items():
        text = (raw or "").strip()
        if not text or column not in frame.columns:
            continue
        values = frame[column]
        kind = filter_kind(column, values)
        try:
            keep &= keep_mask(kind, text, values)
        except ValueError:
            errors[column] = f"Not read as a {kind} filter. Examples: {FILTER_HINT[kind]}"
    return frame[keep], errors


def _filtered(frame: pd.DataFrame, config: dict, key: str, status: str | None) -> pd.DataFrame:
    """A popover of column filters above the table; the rows they keep."""
    prefix = f"filter:{key}:"
    labels = {
        column: (spec.get("label") if isinstance(spec, dict) else spec) or str(column)
        for column, spec in config.items()
        if column in frame.columns
    }
    active = sum(bool(st.session_state.get(prefix + str(column))) for column in frame.columns)
    title = f"Filter columns · {active}" if active else "Filter columns"
    with st.popover(title, icon=":material/filter_list:"):
        filters, statuses_picked = _filter_inputs(frame, labels, prefix, status)
        rows, errors = filter_rows(frame, filters)
        for column, message in errors.items():
            st.caption(f":red[{md_text(labels[column])}: {md_text(message)}]")
    if status is not None and statuses_picked:
        rows = rows[rows[status].map(status_label).isin(statuses_picked)]
    if len(rows) != len(frame):
        st.caption(f"{len(rows):,} of {len(frame):,} rows")
    return rows


def _filter_help(label: str, *sentences: str) -> str:
    """The tooltip of a column filter: the column's help (the acronyms its label holds), then ``sentences``."""
    return "\n\n".join(part for part in (spelled_out(label), *sentences) if part)


def _filter_inputs(
    frame: pd.DataFrame, labels: dict, prefix: str, status: str | None
) -> tuple[dict[str, str], list[str]]:
    """One input per column: a text filter, or for the status column a choice among its labels.
    Returns the texts typed, by column, and the status labels picked."""
    filters: dict[str, str] = {}
    statuses_picked: list[str] = []
    for column in frame.columns:
        label, widget_key = labels[column], prefix + str(column)
        if column == status:
            options = sorted({status_label(value) for value in frame[column].dropna()})
            help_text = _filter_help(label, FILTER_RULE)
            statuses_picked = st.multiselect(label, options, **kept(widget_key), placeholder="any", help=help_text)
        else:
            hint = filter_hint(column, frame[column])
            help_text = _filter_help(label, f"Operators: {hint}", FILTER_RULE)
            filters[column] = st.text_input(
                label, **kept(widget_key), placeholder=hint, help=help_text, max_chars=FILTER_CHARS
            )
    return filters, statuses_picked


def table(
    frame: pd.DataFrame,
    *,
    key: str,
    columns: Iterable[str] | None = None,
    max_height: int = 560,
    overrides: dict | None = None,
    status: str | None = None,
    raw_labels: bool = False,
    open_task: Callable[[str], None] | None = None,
    pick_task: Callable[[str], None] | None = None,
    reading: str | None = None,
    empty: str | None = None,
    **kwargs,
) -> pd.DataFrame:
    """A labelled, formatted dataframe, height following the rows up to ``max_height``; returns the rows selected in it.

    ``status`` names a pass/fail column to show as coloured labels; ``raw_labels`` keeps the
    column names as headers (see ``column_config``). A table longer than
    ``Settings.table_filter_min_rows`` gets column filters, kept under ``key``, the table's own name on its page.
    ``open_task`` (state.open_in_gantt) makes the rows selectable: a selected row's Task ID gets a
    button that opens the Gantt on it. ``pick_task`` makes them selectable too: selecting a row hands its
    Task ID to ``pick_task`` at once, with no button (a page's own pick). When the rows change (a filter,
    another update), the selection goes. ``reading``, a READINGS key, puts a "How to read" popover above the table.
    ``empty``, the page's sentence on what was looked for and why nothing came out, is shown in place of the grid
    when ``frame`` has no row: an empty grid is only a header.
    """
    reading_popover(reading)
    if empty is not None and frame.empty:
        st.caption(empty)
        return frame
    frame = shown_columns(frame, columns)
    config = column_config(frame, overrides, raw_labels)
    if len(frame) > DEFAULT_SETTINGS.table_filter_min_rows:
        frame = _filtered(frame, config, key, status)
    kwargs.setdefault("hide_index", True)
    kwargs.setdefault("height", table_height(len(frame), max_height))
    kwargs.setdefault("width", "stretch")
    kwargs.setdefault("placeholder", MISSING)  # st.dataframe writes "None" for a missing number or date
    has_tasks = "task_code" in frame.columns and not frame.empty  # rows a selection can name by Task ID
    linked = open_task is not None and has_tasks
    if linked:
        kwargs.update(on_select="rerun", selection_mode="single-row")
    elif pick_task is not None and has_tasks:
        picked = _picked_row(frame, _grid_key(key, frame), pick_task)
        kwargs.update(on_select=picked, selection_mode="single-row")
    data = status_style(frame, status) if status else frame
    event = _drawn_grid(data, frame, key, column_config=config, **kwargs)
    if linked:
        _open_in_gantt_button(event, frame, key, open_task)
    return _rows_selected(event, frame)


def shown_columns(frame: pd.DataFrame, columns: Iterable[str] | None) -> pd.DataFrame:
    """``frame`` reduced to ``columns`` when they are given, less the technical columns, a missing text as MISSING."""
    if columns is not None:
        frame = frame[[column for column in columns if column in frame.columns]]
    return blank_missing(frame.drop(columns=[column for column in HIDDEN if column in frame.columns]))


def caption_why_empty(frame: pd.DataFrame, reason: str) -> None:
    """Under a grid kept although it has no row, because its header is the information: ``reason`` it is empty."""
    if frame.empty:
        st.caption(reason)


def _rows_selected(event, shown: pd.DataFrame) -> pd.DataFrame:
    """The rows of ``shown``, the table after its filters, that the viewer selected; none without an ``event``.

    The widget keeps the number of a row selected when a filter, or another update, leaves fewer rows: a number past
    the last row selects nothing, as on the screen.
    """
    numbers = event.selection.rows if event is not None else []
    return shown.iloc[[number for number in numbers if number < len(shown)]]


def _drawn_grid(data, frame: pd.DataFrame, table_key: str, **kwargs):
    """Draw the grid of ``frame`` and return its selection event, None for a table that is only read (what
    ``st.dataframe`` returns then holds no selection). A selectable grid has the key of ``_grid_key``."""
    if kwargs.get("on_select", "ignore") == "ignore":
        st.dataframe(data, key=table_key, **kwargs)
        return None
    return st.dataframe(data, key=_grid_key(table_key, frame), **kwargs)


def _grid_key(table_key: str, frame: pd.DataFrame) -> str:
    """Key of a grid with selectable rows: ``table_key``, then a digest of the Task IDs in the order shown, or of the
    whole table when it has none (the steps of a population).

    Streamlit 1.69 keeps the number of the selected row under the grid's key when the rows change
    (``elements/arrow.py``: "selections can become orphaned when the data changes"), and that number then names
    another row, or none. Under a key of their own, other rows start with no selection.
    """
    rows = frame["task_code"] if "task_code" in frame.columns else frame
    digest = hashlib.sha256(repr(rows.to_numpy().tolist()).encode()).hexdigest()
    return f"{table_key}:{digest[:12]}"


def _picked_row(frame: pd.DataFrame, grid_key: str, pick_task: Callable[[str], None]) -> Callable[[], None]:
    """The callback of a selectable table: hands the Task ID of the row just selected to ``pick_task``.

    It runs when the selection changes, before the page is drawn again; ``frame`` is the table as it was
    shown (its filters applied), so a row number names the row the viewer clicked.
    """

    def picked() -> None:
        rows = st.session_state[grid_key].selection.rows
        if rows:
            pick_task(str(frame.iloc[rows[0]]["task_code"]))

    return picked


def _open_in_gantt_button(event, frame: pd.DataFrame, table_key: str, open_task: Callable[[str], None]) -> None:
    """Under a table with selectable rows: a button opening the Gantt on the row selected, or the
    invitation to select one."""
    selected = _rows_selected(event, frame)
    if selected.empty:
        st.caption("Select a row: a button then opens its task in the Gantt.")
        return
    code = str(selected.iloc[0]["task_code"])
    if st.button(
        f"Open {md_text(code)} in the Gantt",
        icon=":material/view_timeline:",
        key=f"{table_key}:open",
        help="Switches to the Gantt on the selected row's task, in the update shown. "
        "Use it to see the task's bar, logic and card.",
    ):
        open_task(code)


def status_style(frame: pd.DataFrame, column: str = "status"):
    """Styler drawing the status column as labels (pass green, fail red…), capitalised."""
    out = frame.copy()
    out[column] = out[column].map(status_label)
    # white text on a STATUS colour (>= 4.5:1): a label carries its own background, so it reads the
    # same on the light and the dark theme without a redraw
    background_of_label = {style.label: STATUS[style.tone] for style in STATUS_STYLE.values()}

    def colour_cell(label: str) -> str:
        background = background_of_label.get(label)
        if background is None:
            return ""
        return f"background-color: {background}; color: #ffffff; font-weight: 600"

    return out.style.map(colour_cell, subset=[column])


def status_label(status: str) -> str:
    return STATUS_STYLE[status].label if status in STATUS_STYLE else status


def latest_names(store) -> pd.Series:
    """Latest task name of every Activity ID in any update, indexed by task_code."""
    return store.history.drop_duplicates("task_code", keep="last").set_index("task_code")["task_name"]


def code_label(names: pd.Series, task_code: str) -> str:
    """Selectbox label for an Activity ID: the code and its latest name."""
    return f"{task_code} · {names.get(task_code, '')}"
