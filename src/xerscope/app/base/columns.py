"""The table of columns: the label, the kind and the help of every column a page shows, written once.

``COLUMNS`` maps a field name to ``(label, kind, help)``; ``app/base/ui.py`` draws every table from it, so that a column
reads the same on every page. The kind sets the format (the comment above the table lists them); an empty kind is
read from the values. The help is the sentence of the tooltip, "" for none; one that several columns share is a
``HELP_*`` constant. A new column goes here, never in a page.
"""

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

HELP_TOTAL_FLOAT_D = (
    "How long the task can be delayed without delaying the project's finish (P6 Total Float, "
    "TASK.total_float_hr_cnt), in days of its own calendar, in the update the table reads (W on PPC & progress). "
    "Blank, not 0, when the task is complete or deleted, or when the file holds no float."
)

HELP_CONSTRAINT = (
    "P6 primary / secondary constraint (TASK.cstr_type, cstr_type2) with its date. Hard: Mandatory "
    "Start/Finish (DCMA adds Start/Finish On and On or Before); soft: On or After, As Late As Possible "
    "(`standards/p6.toml:47, 56`, `dcma.toml:61`)."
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
    "total_float_d": ("Total float (wd)", "d1", HELP_TOTAL_FLOAT_D),
    "free_float_d": ("Free float (wd)", "d1", ""),
    "remaining_d": ("Remaining duration (wd)", "d1", ""),
    "original_d": ("Original duration (wd)", "d1", ""),
    "finish_variance_wd": ("Finish variance (wd)", "signed", ""),
    "constraint": ("Constraint", "text", HELP_CONSTRAINT),
    "constraint2": ("Secondary constraint", "text", HELP_CONSTRAINT),
    "reason": ("Reason", "wide", "Why the check lists this row, as the rule writes it."),
    "alert": ("Alert", "text", "DX-01: open item, finished task. DX-02: old open item on the longest path."),
    "link": ("Link", "text", "Tasks with the item's room and lot: one (linked), several (to confirm) or none."),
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
            "later forecast reads negative."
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
            "Start or Finish: a start W−1 forecast before W's status date, or a finish on or before it "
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
    "commitment_slip_wd": (
        "Slip (wd)",
        "signed",
        "Working days of the task's calendar from the date W−1 forecast to the forecast now, or to the actual date "
        "when it happened after the status date; negative = later.",
    ),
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
        "Lowest total float among the tasks behind: at zero or below, the hours missing threaten the finish.",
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
    # the tasks that finish later when one task lasts longer (analysis/schedule/what_if/longer_task.py)
    "start_before": ("Start before", "date", "Start of the work still to do, in the plan recalculated as it is."),
    "start_after": ("Start after", "date", "The same, with the task made longer."),
    "finish_before": ("Finish before", "date", "Early finish in the plan recalculated as it is."),
    "finish_after": ("Finish after", "date", "Early finish with the task made longer."),
    "finish_later_d": ("Finish later by (wd)", "d1", "Working days of its own calendar between the two finishes."),
    "immediate_successor": (
        "Immediate successor",
        "bool",
        "A relationship goes straight from the task made longer to this one.",
    ),
    # the tasks whose remaining duration was shortened before the start (analysis/updates/duration_cuts.py)
    "first_d": (
        "Remaining duration, first update (wd)",
        "d1",
        "Remaining duration in the first update loaded that shows the task not started, in days of the task's calendar "
        "in the update read.",
    ),
    "cut_d": ("Shortened by (wd)", "d1", "First remaining duration less the one of the update read."),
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
    # the finishes forecast in the next weeks (analysis/against_baseline/completion_rate/pace.py)
    "weeks": ("Weeks", "int", "Calendar weeks from the status date."),
    "until": ("Until", "date", "The status date plus these weeks, at the same hour, that instant included."),
    "weeks_wd": ("Working days (wd)", "d1", "Working days of the project calendar in these weeks."),
    "forecast_finishes": (
        "Forecast finishes",
        "int",
        "Open tasks the update forecasts to finish by the end of these weeks, those already due included.",
    ),
    "no_float_left": (
        "Total float ≤ 0",
        "int",
        "Of the forecast finishes, those of tasks whose total float in the file is 0 or less: a delay on one may move "
        "the project's finish.",
    ),
    "lowest_total_float_d": (
        "Lowest total float (wd)",
        "d1",
        "The lowest total float of the forecast finishes, in working days of each task's own calendar.",
    ),
    "forecast_not_in_baseline": (
        "Not in the baseline",
        "int",
        "Of the forecast finishes, those of tasks the baseline does not hold: added, split or renumbered since.",
    ),
    "actual_last_weeks": (
        "Actual finishes, last N weeks",
        "int",
        "Finishes made up to the status date in as much working time as the weeks to come have. N is the number of "
        "weeks of the row.",
    ),
    # the same count in the table by part, whose rows are all over the weeks picked: the header can name them
    **{
        f"actual_last_{weeks}_weeks": (
            f"Actual finishes, last {weeks} weeks",
            "int",
            f"Finishes made up to the status date in as much working time as the next {weeks} weeks have.",
        )
        for weeks in (4, 8, 13)
    },
    "average_actual_rate": (
        "Average actual rate",
        "d1",
        "Finishes made x working time of these weeks / working time since the first actual start. Blank when the "
        "history is under twice these weeks.",
    ),
    "highest_actual_rate": (
        "Highest actual rate",
        "int",
        "The most finishes made in any past period of as much working time.",
    ),
    "highest_baseline_rate": (
        "Highest rate planned in the baseline",
        "int",
        "The most finishes the baseline plans in any period of as much working time, over the whole plan.",
    ),
    "pace_reading": (
        "Compared with the past",
        "text",
        "The forecast finishes against the highest actual rate, then against the highest rate planned in "
        "the baseline. The words are xerscope's.",
    ),
    "finished": ("Finished", "int", "Tasks complete with an actual finish on or before the status date."),
    "open_tasks": ("Open tasks", "int", "Tasks not complete, whatever their forecast finish."),
    "history_wd": ("History (wd)", "d1", "Working days of the project calendar since the first actual start."),
    "due_before": ("Already due", "bool", "The finish is dated on or before the status date, and the task is open."),
    # what each past update forecast, and what was finished (analysis/against_baseline/completion_rate/past_promises.py)
    "finished_then": (
        "Total finished at that date",
        "int",
        "Tasks finished on or before that update's status date, as it said.",
    ),
    "actual_finishes": (
        "Actual finishes",
        "int",
        "Tasks the update shown says finished after that status date and by the end of its weeks, forecast or not. "
        "Blank while these weeks are not over.",
    ),
    "actual_forecast_pct": (
        "Actual / forecast",
        "pct",
        "100 x actual finishes / forecast finishes. Over 100 % when tasks nobody had forecast were finished too. Not "
        "the BEI of the DCMA 14-Point, which counts against the baseline.",
    ),
    # how late the past forecasts were made (analysis/against_baseline/completion_rate/forecast_lead_times.py)
    "lead_time": (
        "How far ahead",
        "text",
        "Calendar days from the status date of the past update to the finish it forecast: 0 to 14, 15 to 28, 29 to 56.",
    ),
    "forecasts": (
        "Forecast finishes",
        "int",
        "Finishes the past updates forecast that far ahead. A task forecast by several updates counts in each.",
    ),
    "different_tasks": ("Tasks", "int", "Different tasks among these finishes. Under 10, the percentages are blank."),
    "by_the_date_pct": (
        "Finished by the date",
        "pct",
        "100 x finishes made on or before the day forecast / forecast finishes.",
    ),
    "one_week_later_pct": ("1 week later", "pct", "The same, made at most 7 calendar days after the day forecast."),
    "two_weeks_later_pct": ("2 weeks later", "pct", "The same, made at most 14 calendar days after the day forecast."),
    "four_weeks_later_pct": ("4 weeks later", "pct", "The same, made at most 28 calendar days after the day forecast."),
}
