# Code walkthrough

Data flows one way:

```
.xer bytes ─▶ parser ─▶ RawXer ─▶ model ─▶ Snapshot ─▶ SnapshotStore ─▶ analyses ─▶ pages / CLI / Power BI
             (format)            (P6 meaning)      (weekly series)
```

`xer/__init__.py` is the entry most callers use: `load_snapshot(source, project_code=, name=,
project_id=, pmxml_index=)` reads a path or the bytes of one file (an XER, or a P6 XML export read for
one of its baselines) into a `Snapshot`; `load_header(path)` reads only what the file picker shows;
`xer_files(folder)` and `pmxml_files(folder)` list a folder's `.xer` and `.xml` files.

## 1. `xer/parser.py`: the file format

The XER format is tab-separated:

- `ERMHDR` line: version and export date;
- `%T` starts a table, `%F` gives its fields, `%R` is a row, `%E` ends the file.

`parse_bytes` behaviour (`decode_xer`, then `parse_text`; `read_xer` for a path):

- **Encoding:** a UTF-16 or UTF-32 byte order mark is honoured (`XerError` when the bytes do not
  decode as it); otherwise UTF-8 (with or without BOM), then cp1252, which is what P6 writes on
  Windows. Bytes neither reads are replaced, with a warning.
- **Lines:** read in one pass, split on `\n` only, because calendar blobs can contain `\r` and task
  names characters `splitlines()` would break on.
- **Rows:** padded or cut to the field count of the `%F` line as they are appended; `%R` rows outside
  a named `%T` table are skipped, with a warning.
- **Values:** everything is kept as **strings**. The parser knows the format, not P6.
- **Structure P6 never writes:** a table written twice or a column named twice in a `%F` line
  raises `XerError`; so does a file with neither `ERMHDR` header nor table. Lines after `%E` are
  not read.
- **Tabs an editor leaves:** spaces or tabs after `%E` still end the file, and blank names after
  the last column of a `%F` line are dropped (`_Table.fields`); a blank or repeated name before
  the last column is still refused (XER-05/06).

Output: `RawXer(tables: {name: DataFrame[str]}, source, version, export_date, encoding, warnings, header, ended)`.
`ended` is False when the file has no `%E` line; the parse still succeeds (the file picker reads
the header of a file being copied) and `build_snapshot` refuses it.

**Load contract.** `build_snapshot` returns a `Snapshot` or raises `XerError`, nothing else,
whatever the file holds: cut short, keys repeated (`task_id`, `wbs_id`, `clndr_id`), identity
columns missing, values unreadable, dates outside 1900-2199 or numbers infinite (both read as
blank). `tests/test_load_contract.py` documents each case and checks the contract over every
table and column of a file built in code.
`keep=` keeps only the named tables, each with the listed columns (the rows of the others
are not split).

## 2. `xer/model.py`: what P6 means

`build_snapshot(raw)` picks one project (`project_id` or `project_code` when given) and builds
a typed `Snapshot`; `project_task_counts` and `selected_by` record that choice. By default
(`_default_project`) the baseline copies are set aside (a project another one names as its
Project Baseline, `sum_base_proj_id`, or copied from a project of the file, `orig_proj_id`),
then the most `TASK` rows win, then the latest data date, then the first in the file; when
every project is a baseline copy, the most `TASK` rows, then the first in the file. `read_header(raw)` applies the same project and data-date rules to
`PROJECT` and `TASK` alone (`HEADER_TABLES`): the folder picker describes each file with it
before the file is read, and a test checks it against `build_snapshot` on the sample and
reference files. Each P6 rule lives in one place:

| Concern | Rule |
|---|---|
| Identity | Activities keyed by `task_code` (Activity ID), not `task_id`, which changes on re-import |
| Data date | `PROJECT.last_recalc_date`, else the planned start (`plan_start_date`) |
| Units | durations and float stored in hours; `_d` columns are working days of the activity's calendar (`day_hr_cnt`) |
| Lag | `lag_hr` as stored; `lag_d` on the predecessor's calendar (Oracle's conversion rule) |
| Critical | project definition: total float ≤ `critical_drtn_hr_cnt`, or longest path (`critical_path_type`); `Settings.critical_float_days` when the file sets no threshold |
| % complete | by `complete_pct_type`: physical, duration, units (`percent_complete`) |
| Best dates | `start` / `finish` = actual > remaining early (`restart_date` / `reend_date`) > early > planned (`forecast_dates` for the remaining early dates) |
| Forecast finish | latest activity finish (`scd_end_date` can be stale: kept as `scheduled_finish`, with a warning) |
| Labour hours | TASK budgeted/actual/remaining labour units (nonlabor in `nonlabor_budget_qty`, `nonlabor_actual_qty`, `nonlabor_remaining_qty`), else assignments by resource type |
| Assignments | `assignments` = TASKRSRC typed: resource type (TASKRSRC, else RSRC; `role` for role-only), name, resource calendar, driving flag, units, rates, lags, dates |
| EV technique | `ev_compute_type` / `ev_user_pct` of each activity's WBS; `Snapshot.wbs` also holds `ev_etc_compute_type` / `ev_etc_user_value` (ETC technique, reported, not applied) |
| Links | `relationships`: codes and both lags (hours and days); `is_external` flags a predecessor in another project. A predecessor that is a `TASK` row of another project of the same file is named `[ext]<task_id>` in `pred_code`, as in `external_links`, never by its own Activity ID: that ID may also exist in this project and would read as a link from the local activity. Links whose other end has no `TASK` row in the file are dropped from `relationships` (counted in `external_links_dropped`). `external_links` keeps the links to and from other projects (same `[ext]` naming) |
| Calendars | `work_calendars` (parsed `clndr_data`), `calendar(id)` falls back to the project's |
| Task codes | `code_values`, `task_codes`: the P6 activity codes, then the text user defined fields of the tasks (`xer/user_field_values.py`; `is_user_field` tells them apart by `code_id`) |
| Options | `options["sched"]` = the raw SCHEDOPTIONS row, `options["project"]` = the raw PROJECT critical-path and plan-end fields, `options["export"]` = the P6 version and product of the `ERMHDR` line, `progressed` (retained logic / progress override / actual dates), `must_finish_by`, `lag_calendar` (successor when blank, per Oracle), `critical_path_type`, `critical_float_hr` |
| Projects of the file | `file_projects`: one row per `PROJECT` row (TASK rows, `sum_base_proj_id`, `orig_proj_id`, the project settings); `file_baseline` reads the Project Baseline pointer from it (section 5) |

`Snapshot.activities` excludes WBS summary rows: every count and chart uses it.

**Snapshot contract.** `model.py` declares the minimum columns of each frame: `TASK_COLS` plus
`LABOR_COLS` for `tasks`, `REL_COLS_MODEL` for `relationships`, `ASSIGNMENT_COLS_MODEL` for
`assignments`. `build_snapshot` raises `XerError` if one is missing, and the store's
`HISTORY_COLS`, `REL_COLS` and `ASSIGNMENT_COLS` must be subsets (checked in `tests/test_store.py`).
The frames may carry more (raw XER columns); the lists are a floor, not a filter.

**Value checks.** `xer/validate.py` holds one function per rule on a file's values (`unique_rows`,
`unreadable_cells`, `bounded_sequence`, `usable_hours`, `nonnegative_remaining`, `placeholder_clashes`…):
each repairs the frame the way the rule says (a duplicate key keeps its first row, an unusable number
reads as 0, an unknown link type is dropped) and adds one line to the snapshot's warnings, so the CPM,
the checks and the pages receive values that are unique, finite and bounded. Nothing there reads P6
semantics.

**Load warnings.** Each line is a `LoadWarning` (`xer/load_warnings.py`): a category of the fixed list
`CATEGORIES` (calendars, codes, dates, values, structure, limits), the message without the file name,
the file, and the rows it counts when it counts some. `Snapshot.load_warnings` holds them in the order
the build ran; `Snapshot.warnings` writes them as text ("file: message (N rows)"). `SnapshotStore.messages`
groups the series' lines by category and message (`store.Message`: the files, the rows summed, each
file's line). A coded column (`TASK.status_code`, `task_type`, `complete_pct_type`, `TASKPRED.pred_type`)
is read through `model._p6_codes` before any flag is derived from it: a value that is a P6 code but for
its case reads as that code, a value that is none keeps its reading; both are said with their rows.

## 3. `xer/calendar.py`: working time

- **`WorkCalendar`:** working periods per weekday plus dated exceptions, parsed from the
  `clndr_data` tree `(0||name(attrs)(children))` (`parse_clndr_data`).
- **`TimeAxis`:** the same periods laid out on an absolute minute axis with cumulative
  work, which makes every date computation exact (details in [cpm.md](cpm.md)).

The rest of `xer/` reads P6 XML exports, for their baselines only:

- **`pmxml.py`:** baselines from a P6 XML export (`APIBusinessObjects`): each `BaselineProject`
  converted to the XER tables `build_snapshot` reads (`read_pmxml_baseline`,
  `choose_baseline`; `index_pmxml` / `PmxmlIndex` for what the app lists).
- **`pmxml_scan.py`:** where the projects, baselines, calendars and resources of an export lie, found
  by searching its bytes instead of parsing every tag (`scan_export`); an export that is not plain
  elements (`NotPlain`) is parsed instead.

## 4. `store.py`: the weekly series

`SnapshotStore` (`from_paths`, `from_folder`) sorts snapshots by data date and holds one per data date: given two files
with the same data date (versions of one draft, an update and its baseline copy) it raises
`DuplicateDataDate` naming them, and the user keeps one. `selection()` lists the files of the
series and the project taken from each: the app's Files window
shows, for each file, the project read and the rule that picked it, with a list of its projects
when more than one is left once its baseline copies are set aside (otherwise "+ baseline copy") (by `proj_id`, each project named by code, data date, activities and
the project it is a baseline copy of), and the full table under "Selection details". A project
picked there applies on Done, like the rest of the window, and reads that file again and no other;
the files without a choice keep their default project. The sidebar's Files line counts the files
and the projects read, the latter in the alert colour when the series mixes projects. The session caches (`memo`, the file baselines) are keyed
on the `proj_id` read from each file. `SnapshotStore` exposes long-format frames:

- `history`: one row per (snapshot, activity);
- `relationship_history`;
- `assignment_history`: one row per (snapshot, resource assignment);
- `summary`: one row per snapshot.

Week-over-week analysis becomes a groupby; Plotly and Power BI read the same frames.

## 5. `analysis/`: everything computed

| Module | Input → output | Notes |
|---|---|---|
| `quality/p6/check_schedule.py`, `quality/dcma/fourteen_point.py`, `quality/decm/schedule_metrics.py`, `quality/integrity.py` | context → `RuleOutput(flagged, numerator, denominator, value)` | the built-in standards: one explicit function per check (`p6_01_logic`, `dcma_06_high_float`, `decm_06a211a_high_float`, `int_01_recalculated`…), its docstring quoting the source |
| `schedule/populations.py` | snapshot → named, sourced population steps (`EXCLUSIONS`, `Funnel`) and the other building blocks (with a predecessor, into open work…) | the one vocabulary of exclusions (complete, LOE, milestones…) that every standard's checks and the parameterised rules use |
| `quality/rules.py` | the `@rule` registry (`RULES`); `AnalysisContext` + parameters → `RuleOutput` | parameterised rules (`exclude`, `links`, `op`, `value`, `unit`…) for your own standard, and helpers shared with the explicit checks |
| `quality/standards.py` | TOML → `Standard(metrics)` (`load_standard`, `builtin_standards`, `discover_standards`, `template_text`) | validated on load (rule, parameter names, population keywords, target syntax) |
| `quality/checks.py` | standard + `AnalysisContext` (defined in `quality/rules.py`) → `CheckResult` per metric (`run_metric`, `run_standard`); `standard_score`; `health_history` over the series; `compare_counts` against a P6 summary | a failing rule returns status "error", never crashes the page |
| `quality/audit.py` | `CheckResult` → the three sets behind its count (`split`, `sets_long`); a metric → the same metric with other settings (`with_settings`) and its `[[metric]]` table (`toml_block`) | cuts what the rule returned, recomputes nothing; read by the Audit and Schedule health pages |
| `schedule/baseline.py` | BL snapshot (or planned dates) → frame `bl_start, bl_finish, bl_labor_hr…` | shared by BEI, missed, late, PV |
| `against_baseline/ev_since_baseline.py` | an update + its baseline → the hours and plan time gained since the baseline was made; an update + several baselines → what each gives | SPI and SPI(t) since the baseline, the comparison of an undecided update's candidates |
| `against_baseline/baseline_lookahead.py` | an update + its baseline → the starts and finishes the plan asks for in the next four weeks, with the update's dates | the delay to come, on PPC & progress |
| `against_baseline/completion_rate/pace.py`, `schedule/finish_windows.py` | an update + its baseline → the finishes forecast in the next 4, 8 and 13 weeks, beside the highest and the average actual rate over as much working time and the highest baseline rate (`pace_of_project`), with a word and a sentence (`rates_sentence`); the same by WBS level 1 or task code over the weeks picked, the parts with the least total float first (`pace_by_part`) | Completion rate; the second module counts finishes over windows of equal working time on one update alone ([formulas.md](formulas.md) 4, [ADR-0052](adr/0052-finishes-asked-beside-the-most-ever-done.md)) |
| `against_baseline/completion_rate/asked_finishes.py` | an update, the weeks picked and a part of the work → the tasks the number of forecast finishes counts, step by step (`finishes_asked_funnel`, `WorkPart`) | the list, its steps and its way to the Gantt on Completion rate |
| `against_baseline/completion_rate/past_promises.py` | the series, an update, the weeks picked and a part of the work → what each earlier update forecast for its next weeks and what the update shown says was finished in them (`past_promises`), the cumulative curves (`promise_curves`) and two sentences | Forecast against actual finishes, on Completion rate; it reads several updates and forecasts nothing |
| `against_baseline/completion_rate/forecast_lead_times.py` | the series, an update and a part of the work → the finishes the earlier updates forecast and the days each was late (`past_forecasts`), the share made by the date and 1, 2 and 4 weeks later, by lead time (`finishes_by_lead_time`), a sentence and a line | the second table of Forecast against actual finishes, on Completion rate; it describes past updates and forecasts nothing |
| `against_baseline/variance_by_group.py` | `earned` + the group of each activity (WBS level 1 or a P6 activity code) → BAC, PV, EV, SV and SPI per group | who carries the SV of the page; the groups add up to it |
| `against_baseline/week_by_week.py` | two consecutive updates → per task, the hours the week was asked by the first and those the second reports (`work_of_the_week`), summed per week | SPI (4 weeks): the chain of the updates, no baseline |
| `against_baseline/confidence.py` | two schedules + the hours planned and earned between them → per task, what changed; the share of hours no change touches, the range of the SPI | the confidence line of the two SPIs, the tasks that changed |
| `against_baseline/ev_anomalies.py` | `evm_series` → one row per anomaly | the hours that do not add up (GAO-20-195G ch. 19) |
| `schedule/baseline_resolution.py` | an update's Project Baseline pointer + the P6 XML export + the loaded updates → `Resolution` (`resolution`, `resolutions`) | which baseline an update is measured against when its file does not hold the one it names (below) |

**Baseline sources.** A baseline is one of: a separate XER, a loaded update, the planned dates of each update
(`Baseline.planned`), or the project the file itself names as the P6 Project Baseline. For the last,
`Snapshot.file_baseline` reads `PROJECT.sum_base_proj_id` of the analysed project (Oracle P6 EPPM XER
Import/Export Data Map, table PROJECT, v23: "Project Baseline"; `orig_proj_id` = "Original Project"; v26 map
not found, same XER format, unverified on 26). It is usable when that project is another PROJECT row of the
same file that owns activities and, when its `orig_proj_id` is filled, names the analysed project; otherwise
`note` says why not and the sidebar's choice applies. The app builds that project as a snapshot
(`load_snapshot(..., project_id=)`, exact because a baseline copy may carry the code of the project it was
copied from) and `Baseline.from_snapshot` gives its dates (BL Project Start / Finish: its planned
dates on the earned value basis "planned dates", else its current dates, actual > remaining > early). It is named as P6's Maintain Baselines names it: the baseline project's name (the
`wbs_name` of its project node, P6's default "<project name> - B1"), then its Project ID; the Project ID
alone when the file holds no project node (`analysis.schedule.baseline.baseline_name`; Oracle P6 help, Create a
baseline and Maintain Baselines dialog box). An update whose `use_project_baseline_flag` is N measures
earned value against each user's primary baseline in P6 (Project Details > Settings), which the file does
not carry: the sidebar says so in one line and xerscope reads the project baseline. The sidebar choice "Baseline in each file" is the default when a ticked file has one; a file
without one has no baseline for that update (checks that need one are n/a), stated in the window's Selection details.
The memo key holds the project each file names and the fallback. In that mode a second selector, "When a file
has no baseline" (a separate baseline file, a loaded update, the planned dates, None; None by default, never
chosen for the user), gives the baseline of the updates whose file has no usable one, update by update.
A separate baseline file may be a P6 XML export (`xer/pmxml.py`: its `BaselineProject` elements, converted
to the XER tables `build_snapshot` reads; durations and units in hours, percentages x 100, calendar periods
ending a minute later than the XML's last working minute). `load_snapshot(..., project_id=)` names the
baseline. In the per-file mode the export is read for every update whose file holds none
(`analysis/schedule/baseline_resolution.py`, applied by `app/baseline/baselines.py` `_resolved_baseline`): the baseline the update names when
the export holds it (exact), else the loaded update whose project the update names, else the baseline the
versions of the export created just before and after the update's project both hold (`content_digest`); the
last two are "probable", their `source` says so and every page, warning and download repeats it. An undecided
update (the versions around it hold different baselines) takes nothing, not even the fallback, until the
window's Baseline section gets a choice for it (`bl_undecided`: one of the candidate baselines, applied as
"chosen" and alerted like a probable one, or the fallback). One choice serves every undecided update naming the same
baseline. The candidates are those of the versions around the project and of the versions of the update's own status
date added after it (`undecided_candidates`); the one all of these last hold is suggested, never applied without the
user (`suggested_candidate`), and the window gives on demand the SPI of the update on each (`measures_by_baseline`). `Baseline.kind` says how the baseline relates to
its update (`analysis.schedule.baseline.KIND_*`: in file, exact, probable, chosen, fallback, planned, series) and
`found_by` what found it; every path that builds a Baseline in the app sets both, and `baselines.kind_of` is the
one classifier the banner, the sidebar and the Debug page read. A baseline of the export that cannot be read leaves its
update without one and is named in the sidebar (`_export_read_errors`). The Baseline section of the window
lists, once the files are read, what each file names and what it is measured against, or would be in the
per-file mode (`xml_baselines.baseline_per_file`), with the hint that P6 writes no baseline in an XER.
`Baseline.source` says where the baseline of an update comes from; `run_metric` copies it to
`CheckResult.baseline` for every check the baseline changes (`needs_baseline`, the readers that do not declare
it: the dangling logic, DCMA-08 and the CPLI margin, `checks.BASELINE_READERS`; the `duration` rule on the
baseline), `"none"` when it needs one and has none. "Link renumbered tasks by GUID" (`baseline.relinked`) renames
the baseline's frame, its assignment costs and the tasks of its own file alike, so the checks that count the
baseline's tasks (P6-13, the BEI due in the baseline) agree with the earned value. `explain` carries it, the
Health and Audit panels print it under the check, and the exported notes (summary CSV, all sets) end with
`baseline: <source>`. Every page opens with a one-line context banner (`state.page_header`): the projects
read, the data date of the update shown, where the baseline the page reads comes from (in file,
fallback, planned dates, a loaded update, a separate file, none) and the rule that picked it, the EV basis, costs on or off, and the count of files and projects; its
help reads "Baseline used for <update>: <source>" and why the rule applies, and pressing it opens the Files window. The baseline is
read per page (`app/baseline/baselines.py`): Health, Audit and the Gantt read the one assigned in the update's file when
it holds one, else the window's choice (`baseline_for_checks`: P6 Check Schedule and the DCMA items are defined
on it); Earned value reads the update's own (`baseline_for`), P6's Planned Value of the week, and its series
each update against its own (`evm.evm_series_on_own_baselines`), blank without one. A baseline picked in the
window (a separate file, a loaded update, none) applies to the latest update alone (ADR-0039). Health,
Audit and Earned value add the baseline's warnings under it (`state.baseline_warnings`). Warnings name the files: in the sidebar, updates without a usable
baseline and what applies instead, a pointer that is not used and why (absent project, `orig_proj_id` of
another project, no activities), a series that mixes sources; on the pages, a baseline whose data date is after
the update's, a baseline P6's Update Baseline changed after the update's status date (`last_updated`: the
baseline project's `last_baseline_update_date`, from the XER or from `LastBaselineUpdateDate` in the P6 XML)
and a baseline that finds fewer than 90 % of the update's activities (`MATCH_WARN_BELOW`; the 06A501a / DCMA-11
"N of M matched" count). P6-12 and P6-13 read `context.baseline` like every rule that
needs one: they get the baseline of the sidebar choice (the file's, a separate XER, the planned dates) and
carry no pointer logic of their own.

| Module | Input → output | Notes |
|---|---|---|
| `schedule/cpm.py` | snapshot → `Schedule` (`schedule`): early/late dates, floats, longest path, `rem_override_hr` (remaining set by an expected finish), assignment dates; `compare_with_stored`, `compare_assignments`; `critical_path_test` | see [cpm.md](cpm.md) |
| `schedule/resource_placement.py` | the driving assignments of one activity, its time axis and bounds → dates (`place_forward`, `place_backward`, `assignment_late_dates`) | pure functions the CPM engine calls for resource-dependent work; the rules and their corpus sources are given where `schedule/cpm.py` calls them |
| `updates/changelog.py` | two snapshots → one row per change (`changelog`); the changes made to the plan over a series (`plan_changes`: dates and floats the calculation moves left out); `summary`, `category_totals`, `weekly_change_matrix` over the series | dates and durations in working days |
| `updates/forensics.py` | two snapshots → `HalfStep` (`half_step`: the finish of the earlier one rescheduled with the later one's changes applied one `Step` at a time), `finish_case`, `longest_path_float_d`, `engine_gap_wd`, `revisions_by_horizon` (`Settings.lookahead_weeks`); `half_step_series` over the series | AACE RP 29R-03 MIP 3.4 (half-stepped update analysis); reads `changelog` for the kinds of change and `cpm.schedule` on derived snapshots (`dataclasses.replace`); the baseline is not read ([formulas.md](formulas.md) 5.1) |
| `updates/delay_by_code.py` | two snapshots and a P6 activity code type → `DelayByCode` (`delay_by_code`: the slip due to progress by code value, alone and together, the overlap, the part not attributed, the activities off plan); `own_delays` | xerscope's reading of the half-step; replays each delay with `cpm.schedule` on a derived snapshot ([formulas.md](formulas.md) 5.4, [ADR-0033](adr/0033-slip-by-activity-code.md)) |
| `updates/duration_cuts.py` | the updates, the last one read → one row per task not started whose remaining duration is shorter than at first (`duration_cuts`); the finish with the first durations put back (`finish_without_cuts`) | the sentence under the cards of Delay analysis and the list of these tasks, the count on Overview; xerscope's own reading, no ratio and no score ([formulas.md](formulas.md) 5.11) |
| `updates/longest_path.py` | a snapshot → the open activities on its longest path (`longest_path`: P6's flag, else recalculated; `driving_tasks`: the same, or P6's flag alone) and where it was read; two snapshots → `path_changes` (stayed, entered, left finished / still open / deleted), `path_commitments`; `path_churn` over the series; `open_path`, `next_lowest_float` | AACE RP 29R-03 3.4.E.9, SVP 2.3.B.6 ([formulas.md](formulas.md) 5.2) |
| `schedule/ev_techniques.py` | snapshot → the earned value technique of each WBS node (`ev_technique`) and the Performance % Complete of each activity (`performance_pct`) | one update alone: `evm.py` earns with it, `progress.py` reads the week's earned hours from it; 0/100, 50/50 and custom are modelled, the other techniques earn on the activity % complete and are listed (`NOT_MODELLED_TECHNIQUES`) |
| `schedule/event_fragnet.py` | snapshot + an `Event` typed by the planner → the plan with the event inserted as new activities (`with_event`), or `EventError` with the reason | FS links without lag, the first step on or after the event's first day; the plan given and the engine are unchanged; nothing is kept ([ADR-0057](adr/0057-an-event-is-typed-and-not-kept.md)) |
| `schedule/what_if/longer_task.py` | snapshot + one task + working days → the open tasks that finish later by 1 working day or more when that task lasts longer, the project finish before and after, and what limits the answer (`recalculate_longer`); or the sentence that says why the question is not offered (`why_not_offered`) | One recalculation beyond the plan, the file unchanged ([formulas.md](formulas.md) 5.6, [ADR-0054](adr/0054-who-a-longer-task-moves-is-recalculated.md)) |
| `schedule/recovery/replay.py` | snapshot → the forward pass, as the update stands or with no work left on a task (`plain_run`, `without_work`, `finish_of`, `days_won`) | one update alone; `cpm.Recalculation` without the backward pass, which does not move the project finish |
| `schedule/recovery/driving_network.py` | a forward pass → `DrivingNetwork` (`driving_network`: the ends of the tasks that lead to the finish, and what gives each its date); `is_only_way` | read on the bounds of the forward pass, not on `is_driving_link`: work done out of sequence passes a date on ([ADR-0053](adr/0053-critical-path-drag-by-recalculation-recovery-by-minimum-cut.md)) |
| `schedule/recovery/finish_levers.py` | snapshot → `FinishLevers` (`finish_levers`: the working days each driving task, lag or constraint holds the finish) | critical path drag by recalculation ([formulas.md](formulas.md) 5.7); printed by `xerscope recovery` |
| `against_baseline/evm.py` | baseline + series → PV curve (`pv_curve`), EV/AC/SPI per update (`evm_series`), Earned Schedule (`earned_schedule`), four weeks' window (`moving_window`, `spi_by_window`), BEI series (`bei_series`), forecast curve | labour units as P6: PV = BL × Schedule % Complete (exact working time), EV = BL × Performance % Complete (WBS EV technique); cost: BAC from `target_cost`, PV per assignment, EV = BAC × Performance %, SPI = EV cost / PV cost; `pv_p6_comparison` holds PV against a P6 Activities export |
| `against_baseline/earned_schedule_min_max.py` | an update and its baseline → `EarnedScheduleMinMax` (`earned_schedule_min_max`: ESmin, ESmax, the activity that sets each, the two forecast finishes, the activities behind them) | Ballesteros-Pérez et al. 2019, equations (1) to (5); each activity on its own baseline calendar, the project figures on the update's project calendar (`evm.date_after`); ADR-0041 |
| `updates/progress.py` | series → MTA trend (`milestone_trend`), PPC (`ppc_series`), look-ahead (`lookahead_series`: tasks anticipated and made ready), a week's commitments with their total float (`missed_first`) and the slip of the missed (`not_completed`), `missed_commitments` over the series, `past_late_dates` between two updates, date variances, progress delta | PPC = W-1 finish and start commitments, W outcome |
| `schedule/wbs.py` | snapshot → WBS tree with roll-ups (`tree`, `rollup`; `ROOT`) | % complete weighted by hours, else duration |
| `updates/activity_trail.py` | one activity and the activities around it, for the Gantt's task panel: `linked_chain` (the Activity IDs reached through its relationships, upstream, downstream or both, N links deep, every link or the driving ones), `logic_by_update` (in each update, the activity and the activities linked to it up to N links, with level, link, driving flag, P6's floats and constraints), `trail_by_update` (floats and constraints of a list of activities by update), `constraint_history` (the changelog's constraint rows by update), `driving_flags` | driving = `cpm.Schedule.links`, recalculated: P6 does not export its Driving flag ([cpm.md](cpm.md), Driving relationships) |
| `quality/task_selection.py` | rows → `TaskSelection(label, tasks, linked)`, the one form in which tasks go from a page to another (`selection_of`, `left_after` a funnel's step, `with_sequence`) | ADR-0047 |
| `updates/logic_graph.py` | Trace Logic's graph: `logic_graph` (the activities linked to one activity in either of two updates, by level, with their changelog rows and links; every one of them, however many), `links_with_driving` (each link of the two updates, its change and whether it drives in each) | changes = the rows of `updates/changelog.py` and its `links_compared`; nothing measured here |
| `updates/logic_history.py` | the series seen from one task: `task_by_update` (finish, finish variance in wd on its calendar, remaining duration, total float, path, relationships added, deleted or changed against the update before, counted and listed by pair of activities with `changelog.pairs_compared`) and `change_by_update` (per task, the updates where a watched value or a relationship changed) | Trace Logic |
| `updates/relationship_changes.py` | two snapshots → `relationship_changes`: their links with the kind of change, the driving flags (recalculated, and on the dates P6 stored) and whether each runs on the longest path, and the activities that stayed on it, entered or left it | composes `changelog.links_compared`, `logic_graph.links_with_driving`, `longest_path.longest_path`; measures nothing |
| `schedule/task_filters.py` | snapshot + filters → the tasks kept (`branch_tasks`, `filtered_tasks`, `CodeFilter`) | the Gantt page's filters (WBS branch, status, float category, text, activity code) and the activity code filter of the PPC and Earned value pages |
| `site/site_links.py` | snapshot + Dalux items + `P6Names` → one row per item: linked, to confirm or not linked, with the candidate activities (`site_links`) | same room and same lot, read as P6 activity codes; no likeness, nothing chosen among several ([ADR-0036](adr/0036-dalux-items-linked-by-room-and-lot-codes.md)) |
| `site/site_alerts.py` | latest update + Dalux items → the rows of `site_links` with `alert` and `note` (`site_alerts`) | DX-01: open item, finished activity; DX-02: item open for more than 14 days, activity on the longest path; xerscope's readings, in no score ([ADR-0037](adr/0037-dalux-alerts-on-the-latest-update-only.md)) |
| `quality/explain.py` | `CheckResult` → formula, verdict, population, effective parameters, source (`explain`); what `is_critical` counts in an update (`critical_definition`) | read-only account of a result, shown under every check in the app |
| `readings.py` | `KPI_FORMULAS`: how the figure of each card is computed, by standard; `KPI_HELP`: what a card says, by its label; `SECTION_CAPTIONS`: the line under a section heading, by its title; `READINGS`: the "How to read" text of each chart and table; the figures of a section put into one paragraph: `schedule_reading` and `p6_finish_reading` (Earned Schedule), `es_min_max_reading` (Earned Schedule min-max), `baseline_change_text` (a new baseline) | texts only, nothing computed, no import from the package; the formulas and the help of `ui.kpis`, the captions of `ui.section`, the popover of `ui.chart` and `ui.table`, the Earned value page |
| `query.py` + `ask/` | a sentence ("critical not started in civil works") → `Asked`: for each word, the filters it may mean in this schedule (`propose`), the likeliest ones (`likeliest`), and the funnel of those the reader picks (`funnel_of`) | proposes filters and lets the reader pick, computes nothing; `query.py` is the one entry point the rest of xerscope imports, the grammar lives in `ask/` (below, "The Gantt "Ask" field") |

`analysis/ask/`, one module per step: `text` (words, tokens, typo distance), `lexicon` (a company's trade
words: `load_lexicon`), `generated` (the files' own variants: `variants`, `near_spellings_from`), `glossary`
(generic trade words in both languages), `grammar` (the phrase table and the expression tree `Atom` / `Not` /
`And` / `Or`), `clauses` (comparisons and dates), `vocab` (the file's own labels: `Vocabulary`, `vocabulary`),
`lexer` (tokens to items), `parser` (items to an expression, `MAX_CHARS`), `names` (where the file holds a
word), `labels` (an expression in words), `funnel` (the tasks an expression names) and `proposals` (`propose`,
`likeliest`, `counts`, `funnel_of`).

Standards are data in `standards/*.toml`:

- `p6.toml`: P6 Professional 24 Check Schedule (17 checks: the 14 of the help plus out of sequence and dangling start/finish from a P6 Professional report; Oracle's groups; Invalid Progress Dates on two lines, P6-10a / P6-10b, as the report prints it);
- `decm.toml`: DCMA DECM v8.0, Guideline 6 schedule tests (16 metrics);
- `dcma.toml`: DCMA 14-Point (legacy);
- `integrity.toml`: recalculation of activities and assignments, and the warnings, errors and exceptions of the P6 scheduling log (loops, open ends, out-of-sequence progress, actual dates after the data date, unsatisfied constraints and relationships; INT-01 to INT-08);
- `custom-template.toml`: the commented starting point for your own.

Why explicit functions plus TOML: P6's "Large Float" (`p6_06_large_float`) and DCMA-06
look alike but differ in unit and population. Each built-in check is one function that
reads like its source text, so a reviewer can hold it against the Oracle page or the DCMA
sheet; the TOML holds only the target and the source. Your own standard picks the
parameterised rules of `rules.py` (`float` among them; `xerscope standards --rules` lists them) and
sets units, exclusions and targets as data.

Layer rules (imports, as the code has them; `tests/test_architecture.py` holds the same list in `LAYERS`
and checks the code against it, both ways, so a change here must be made there too):

- `analysis/` is foldered by what a calculation compares (ADR-0049): `schedule`, `updates`, `quality`,
  `against_baseline`, `site`, `ask`, each importing only those before it. A new module goes in its folder: `updates/`
  takes what compares an update with another, called with `(old, new)` or the `store`.
- `app/` is to be foldered too (ADR-0049): `access`, `base`, `baseline`, `files`, `page`, `debug`, each importing
  only those before it; the pages (`views/`) and the two scripts Streamlit runs read them all.
- `analysis/against_baseline/` takes what compares an update with its baseline, called with `(snapshot, baseline)`.
- `xer/` imports only `config.py`; it knows nothing of the layers above.
- `dalux/` imports nothing of xerscope: it reads a file format of its own and no schedule.
- `store.py` imports `xer/` and `config.py`; `export.py` imports `store.py`, `config.py` and
  `csv_safe.py`; `own_words.py` imports `xer/`; `anonymize.py` imports `xer/`, `export.py` and `own_words.py`.
  `csv_safe.py` imports nothing of xerscope.
- `analysis/` imports `xer/`, `store.py` and, from `dalux/`, `P6Names` and `matching_text` only; never `viz/`, `app/` or `verify/`.
- `viz/` imports `config.py` and, from `analysis/schedule/wbs.py`, the constant `ROOT` only: it draws
  frames, it does not compute schedule results.
- `report/` imports `store.py`, `xer/`, `analysis/` and `viz/`: it gathers their results into one file and calculates
  no schedule result ([report.md](report.md)).
- `verify/` imports `xer/`, `analysis/schedule/cpm.py` and `config.py`; `crosscheck.py` imports `verify/` only
  and re-exports its MPXJ and P6-corpus entry points. Nothing in the app depends on it.
- `sample.py` imports `xer/`, `analysis/schedule/cpm.py`, `config.py` and `sample_units.py`, which imports nothing.
- `app/` imports `xer/`, `store.py`, `analysis/`, `viz/`, `export.py`, `anonymize.py`, `report/`, `dalux/` and `config.py`, and is imported
  by nothing but Streamlit and `cli.py`. Pages
  compose analyses and figures (some computation still sits in the views: see
  [backlog.md](backlog.md), Structure).
- `cli.py` is the entry point: it imports `xer/`, `store.py`, `analysis/`, `export.py`, `report/`, `sample.py`,
  `verify/` (`recalc --report`), `crosscheck.py`, `dalux/`, `config.py`
  and, of `app/`, `app/debug/diagnostic.py` only (`pv-compare` reads the same frames as the Debug page). It
  does not import `viz/`.

Outside `analysis/`:

- `config.py`: `Settings` (`DEFAULT_SETTINGS`), the few tunable defaults no standard owns:
  `default_hours_per_day` (8, when a calendar is missing; read by `xer/calendar.py` and `xer/model.py`),
  `critical_float_days` (0, the critical threshold when the file sets none; `xer/model.py`),
  `near_critical_float_days` (10, Gantt colours only; `viz/gantt.py`), `table_filter_min_rows` (10, app
  tables with more rows get column filters; `app/base/ui.py`) and `lookahead_weeks` (6, the Delay analysis
  page). Also `DATE_FMT` and `DATETIME_FMT`. The analyses read the derived columns.
- `export.py`: the Power BI star schema (`export_tables`: `dim_snapshot`, `fact_activity`,
  `fact_relationship`, `fact_assignment`; written as Parquet or CSV by `write_tables`, also zipped by
  `zip_tables` / `zip_frames`).
- `csv_safe.py`: `csv_safe` neutralises a cell a spreadsheet would run as a formula (CWE-1236) in every
  CSV xerscope writes: the Power BI tables, the CLI CSVs, the page downloads, the anonymised tables.
- `dalux/`: a Dalux list export (XLSX) read into one row per item, from a file on disk
  ([ADR-0035](adr/0035-dalux-exports-read-from-files-with-calamine.md)). `columns.py`: the column file
  (`columns.toml`, or a copy of it): which title holds which field, which statuses are open, the date
  formats; a wrong key is refused by name (`DaluxError`). `reader.py`: `read_dalux_export` finds the header
  row by its titles, keeps the mapped columns only, and says in `DaluxExport.warnings` what it left out or
  could not read. `analysis/site/site_links.py` ties the items to activities; the `dalux` command prints counts.
- `sample.py`: the demo series generator (`generate`), with the findings it plants week by week;
  `sample_units.py` repeats the project by process unit (`--units 120`: over 3,000 activities).
- `anonymize.py`: anonymised copies of the loaded XER files and of every table the app hands
  out while the sidebar switch "Anonymous exports" is on (the default, per session): page CSVs,
  Schedule health lists, the Power BI zip (`Anonymizer.frame` on each table, no project code in
  the file name), the Debug diagnostic. Off, the same downloads carry the files' own codes and
  names; the XER extract stays anonymised. The pages always show the files' own data. An allowlist
  per table keeps keys, dates, durations, units, flags and P6 enumerations; codes get new
  values, `X<kind>` and the first hex digits of an HMAC-SHA256 of the original under a key
  drawn for the session (12 for activities, 8 for the other kinds; a code that would spell an
  original value is drawn again; two originals on one code are refused, `CodeClash`), project ids
  get new 9-digit ids drawn the same way, GUIDs new random GUIDs, names are rebuilt
  from the new codes, costs set to 0, user, database and free text removed, unknown tables and columns
  left out and named. The `note` column (the rules' notes) is kept with each Activity ID and
  file name in it renamed; the rules write nothing else of the file into a note. A download reads only its own files (the update shown, W-1 and W for the
  changelog and PPC, the baseline's file when it lists baseline fields, every file for Power BI
  and the XER extract), and an activity keeps one code in every download of the session. Every
  output field is compared with the text values of the files read before it is handed out
  (`Anonymizer.leaks`; a match is refused, `LeakError`). The
  key and the mappings live in the session only.
- `own_words.py`: the closed list of the words xerscope and P6 write in a table, which an anonymised table keeps.
  A cell is read by value, in the changelog by the category and the field of its row too: a date or a number stays
  where xerscope knows it is one, and a name of the schedule that reads like a word, a number or a date is emptied.

### `verify/`: independent checks, strongest source first

| Module | Source | Role |
|---|---|---|
| `p6_corpus.py` | P6 Professional 23.12.1's own output on the held-out corpus (`p6_heldout_score`) | the oracle for the CPM: every rule the engine takes from it is pinned by a corpus activity in `tests/test_p6_heldout.py` |
| `mpxj_cpm.py` | MPXJ's PrimaveraScheduler (`mpxj_schedule`, `cpm_crosscheck`) | a second engine, a hint only: `P6_SETTLED` lists the shapes P6 settled against it, `UNRESOLVED` the open ones, `mpxj_inconsistent` its self-contradictions |
| `mpxj_reader.py` | MPXJ as a reader (`compare_file`, `compare_paths`) | the XER tables read two ways |
| `shapes.py` | the file's own stored dates (`difference_report`) | `xerscope recalc --report`: differences grouped by activity shape (status · type · constraint · links · option), so one week's differences point at one rule |

`crosscheck.py` re-exports `mpxj_cpm`, `mpxj_reader` and `p6_corpus` (not `shapes`); the CLI imports
from there, except `verify.shapes`, which it imports directly. The tests import from `crosscheck.py`
or from the `verify/` modules themselves (`shapes`, `p6_corpus`, `mpxj_reader`).

## 6. `viz/`: figures

- **`gantt.py`, `gantt.js`, `gantt.css`:** the Gantt grouped by WBS, laid out like P6's
  Activities view: a tree grid (Task / WBS, float, finish) on the left and the
  timeline on the right, one row each. `gantt_rows` builds the rows in P6 order (each
  WBS node, its own activities, then its child nodes) with float categories
  (`categorise`: critical, near critical within `Settings.near_critical_float_days`, normal, complete),
  comparison dates and finish shifts; `gantt_data` hands them, with the options and, when asked, the
  relationships between the activities drawn, to a
  Streamlit component (`app/base/ui.py: GANTT`, `st.components.v2`) mounted in the page; `gantt_assets`
  joins `gantt.js` and `gantt.css` with the parts both components share (`component_assets`, below). Three options serve the Tasks page with the same
  component: `columns` (the grid's columns after the name, `GRID_COLUMNS` by default,
  `ACTIVITIES_COLUMNS` there), `timeline=False` (the grid alone, the page's width) and
  `level_bands` (each WBS row shaded by its level, as P6 colours its WBS bands).
  A click on a WBS row opens or closes it; a click on an activity row or bar sends its row
  id (`"a:<Activity ID>"`) and nothing else.
  WBS rows open and close in the browser, without a rerun; only the rows in view are
  in the page, so a schedule of 15,000 activities scrolls like a small one. The viewer picks
  the scale in the chart itself, so in full screen too (`TIMESCALES`: Project, Quarter, Month, Week); the
  density of each, in px per day, and the units of its header are one table of `gantt_time.js`
  (`SCALES`). The timeline scrolls sideways with its header, under the grid, which stays; the date
  under its middle is kept across a change of scale. Project fits the window in the width, and
  "Whole project" is that scale with every branch open. Schedule text reaches the browser only as the
  component's data and is never parsed as HTML (`textContent` only; the scripts hold no
  network call, checked by a test). Page colours and font come from the theme's `--st-*`
  variables (`gantt.css`), so the Gantt follows a theme switch without a rerun.
- **`gantt_logic.py`, `gantt_logic.js`:** the relationships over the bars.
  `drawn_links` writes each link's ends, label, change, driving and longest path flags and the DCMA
  14-Point checks that look at it; `mark_path` what entered or left the longest path. Lines as in P6's Trace Logic: solid = driving, dashed = not, amber = longest path;
  green, violet and pink dashed with a cross = added, changed, deleted; blue = the sequence of the task picked. `gantt_logic.js` holds pure helpers
  (routes, driving path, joined spans), put before `gantt.js` in the same module by `gantt_assets` and
  run by node in `tests/test_gantt_logic.py`. The page draws the chart without its links first
  (`relationships_awaited`: no CPM pass); once on screen the
  chart sends the trigger `logic` and the run it causes computes them (`views/gantt.py: logic_options`). The rows
  and the links are sent once per drawing: a pick sends the sheet and the row picked alone (`app/page/gantt_drawing.py`, for the Gantt and Tasks pages), and a
  browser that has not got the drawing asks for it (trigger `missing`). What the viewer picks (rows shown, families hidden, list of
  changes, scale) stays in the browser; only a row id or a WBS id comes back.
  The animations are the browser's own (Web Animations API), none under `prefers-reduced-motion`.
- **Parts shared by the Gantt and Trace Logic** (ADR-0038), each one file, joined before the component's own
  script by `component_assets`: `theme.css` (the colours of all of them), `dom.js` (elements, buttons, places, animations; text only as `textContent`), `page_cover.js` (the full
  page: a native modal `<dialog>`), `pan_zoom.js`, `long_press.js`, `trace_request.js` (the chart asks Trace
  Logic for a task). The Gantt's own parts: `gantt_time.js` (dates and scales), `gantt_bars.js`,
  `gantt_overview.js`, `gantt_splitter.js` (a separator that sets a width), `gantt_columns.js` (the columns' widths), `gantt_side.js` (the task's sheet, the list of changes), `gantt_bar.js` (the lists and the search),
  `gantt_tip.js` (the tooltip of a row), `gantt_links.js` (the relationships drawn). Trace
  Logic's: `logic_graph_words.js` (every help text), `logic_graph_cards.js` (cards, links, tooltips).
- **`task_sheet.py`, `dates.py`:** the sheet of the task picked, all its predecessors and successors, and the
  dates as both components write them.
- **`charts.py`:** S-curve, indices, MTA, PPC, metric trend, an activity's dates and float across
  updates, the finish trend, the half-step and slip charts of the Delay analysis, the finishes forecast by the past
  updates (faint on purpose: a table under the chart holds their figures) (`build_*`), and the
  app's colours (`STATUS`, `SERIES`, `NEUTRAL`), one set for both themes, each mark >= 3:1 on
  the light and the dark background: the Gantt bars and the check-status labels in
  `app/base/ui.py` derive from them. `ACCENT` (decoration in `style.css`) is the one colour set
  per theme, the theme's link colour, applied through CSS `light-dark()` (`app/base/theme.py`). Text, grid and axes
  are left to Streamlit's Plotly theme (`style.css` only fades the grid), so the charts
  follow a theme switch without a rerun. The series palette is a fixed
  categorical order, validated for colour-blind separation; status hues never decorate.
  There is one y-axis per chart. The labels at the end of the lines stand in the right margin, stacked so that
  none covers another (`_add_end_labels`); Plotly does neither, and the browser alone knows the plot's height:
  the least it can be, on a phone, is a constant per chart.

## 7. `app/`: Streamlit

- **`streamlit_app.py`:** declares the pages in six sections (`st.navigation`, ADR-0040): Overview, Schedule,
  Changes, Progress, Quality, Reports. `ui.page_menu` draws them in the sidebar and `ui.section_tabs` the pages
  of the section shown, above the page. On a phone the menu covers the page: `base/page_menu.js`, a component of its
  own (the CSP refuses an inline script), shuts it once an entry is picked. The Debug page is left out on a
  locked deployment (`XERSCOPE_DATA_LOCKED`) unless `XERSCOPE_DEBUG_PAGE=1` (`session.debug_page`). It
  keeps the app out of the file-reading worker processes (`__mp_main__`).
- **`remote_server.py`:** what `xerscope app` serves when `XERSCOPE_SIGN_IN` is set: the same app, every HTTP request
  checked. Without it, Streamlit runs `streamlit_app.py` alone and this file is never read.
- **Import edges** (`APP_EDGES` in `tests/test_architecture.py`: one entry per module of `app/`, its edges
  compared exactly, every import form read). Each module reads exactly these modules of `app/`:
  `__init__`, `debug.expected_finish_forms`, `page.gantt_drawing`, `base.glossary`,
  `base.reading`, `debug.recalculation_departures`, `access.id_token`, `base.table_filters` and `base.theme` read no
  app module;
  `access.sign_in` reads `access.id_token`;
  `remote_server` reads `access.sign_in`;
  `base.columns` reads no app module;
  `base.ui` reads `base.columns`, `base.glossary`, `base.table_filters` and `base.theme`;
  `page.explanation_panel`, `page.task_panel`, `baseline.xml_baselines`, `base.session` and `base.file_headers` read
  `base.ui`; `base.code_picker` reads `base.session` and `base.ui`;
  `page.activity_details` reads `base.ui` and `page.longer_task_section`;
  `page.longer_task_section` reads `baseline.baselines`, `base.session`, `base.ui`, `page.cache` and `page.downloads`;
  `baseline.kept_baselines` reads `base.session`;
  `baseline.baseline_file` reads `base.file_headers`, `baseline.kept_baselines` and `base.session`;
  `baseline.baseline_export` reads `baseline.baseline_file`, `base.session` and `baseline.xml_baselines`;
  `baseline.baselines` reads `baseline.baseline_export`, `baseline.baseline_file`, `baseline.kept_baselines`,
  `base.session` and `base.ui`;
  `page.cache` reads `baseline.baselines`;
  `page.ask_field` reads `page.cache`, `files.loading` and `base.ui`;
  `baseline.window_draft` reads `baseline.baseline_file`, `baseline.kept_baselines`, `base.session` and `base.ui`;
  `baseline.baseline_comparison` reads `baseline.baseline_file`, `baseline.baselines`, `baseline.kept_baselines`,
  `base.session`, `base.ui` and `baseline.window_draft`;
  `baseline.baseline_window` reads `baseline.baseline_comparison`, `baseline.baseline_export`,
  `baseline.baseline_file`, `baseline.baselines`, `base.session`, `access.sign_in`, `base.ui`, `baseline.window_draft`
  and `baseline.xml_baselines`;
  `baseline.baseline_warnings` reads `baseline.baseline_export`, `baseline.baseline_file`, `baseline.baseline_window`,
  `baseline.baselines`, `baseline.kept_baselines`, `base.session`, `base.ui` and `baseline.window_draft`;
  `files.files_window` reads `baseline.baseline_window`, `base.file_headers`, `base.session`, `access.sign_in`,
  `base.ui` and `baseline.window_draft`;
  `files.loading` reads `baseline.baseline_warnings`, `files.files_window`, `baseline.kept_baselines`, `base.reading`,
  `base.session`, `access.sign_in`, `base.ui` and `baseline.window_draft`;
  `page.downloads` reads `baseline.baseline_file` and `base.session`;
  `page.sets` reads `page.downloads`, `base.session` and `base.ui`;
  `base.xer_columns` reads `base.table_filters`;
  `debug.diagnostic` reads `debug.expected_finish_forms`, `debug.recalculation_departures`, `base.table_filters` and
  `base.xer_columns`;
  `page.state` reads `baseline.baseline_export`, `baseline.baseline_warnings`, `baseline.baseline_window`,
  `baseline.baselines`, `page.downloads`, `files.loading`, `base.code_picker`, `base.session`,
  `base.ui` and `baseline.window_draft`;
  `streamlit_app` reads `files.loading`, `base.session`, `access.sign_in`, `base.theme` and `base.ui`.
  `tests/test_architecture.py` compares that sentence with `APP_EDGES`, module by module. `base.ui` is the shared look
  any module may read. The baseline domain (`baseline.baseline_file`, `baseline.baseline_export`,
  `baseline.baselines`, `baseline.baseline_comparison`, `baseline.baseline_window`, `baseline.baseline_warnings`)
  never reads the pages' machinery: `page.state`, `files.loading`, `page.downloads` or `page.cache`. What it keeps
  between two runs it holds with `session.session_cache`, keyed on `data_identity`, as the baselines are.
  `base.xer_columns` reads `base.table_filters` for `as_dates`, so `pv-compare` loads no Streamlit. `page.state` is
  read by the pages only. No module reads a page and no page reads another. A new module or a new edge is written here
  and in `APP_EDGES` in the same change. A module of a sub-package of `app/` (a folder with an `__init__.py`; `views/`
  has none) is named with its package, `baseline.baselines`; the test reads every form of import, relative included.
- **`.streamlit/config.toml`:** the light and dark themes (warm neutrals, petrol accent) and server settings
  (localhost only). `xerscope app` runs Streamlit from the app folder, so it applies
  wherever the command is started.
- **`static/`:** the fonts the theme loads (Hanken Grotesk for titles and figures, IBM Plex Sans
  for text, IBM Plex Mono for codes and labels; woff2, latin subset, SIL OFL 1.1 with their licences), served by the app itself
  (`enableStaticServing`).

### `app/access/`: who may read the remote app

- **`access/sign_in.py`:** who reads, and whether they still may, checked again at every rerun: a page lives on one
  WebSocket, which outlives the check the proxy made when it opened
  ([ADR-0031](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md)). `access/id_token.py` verifies the token the
  proxy hands over before anything reads it.

### `app/base/`: what every page is built from

- **`base/session.py`:** read by the baseline domain, the windows and the pages; it reads `ui` only (for
  `fmt_date`, in the sidebar's data-date period `data_date_period`): the session-state keys, the window's modes (`BL_*`) and drafts, the parse cache (`parsed_snapshot`, `cached_pmxml_index`),
  the digests, `session_cache`, the locked deployment (`data_locked`, `debug_page`) and the folder root
  (`folder_root`, `folder_under_root`: a folder typed in the window is read only under
  `XERSCOPE_FOLDER_ROOT`, else the folder of `XERSCOPE_DATA`, else the home directory).
- **`base/reading.py`:** reading the chosen files on worker processes (`read_updates`, `read_update`,
  `worker_count`, `store_of`); imports no Streamlit.
- **`base/ui.py`:** the shared look (the page header and its context banner are in `page/state.py`): the KPI
  readout (`kpis`; one line per figure, a change of zero drawn neutral), `table` with column filters on long tables
  (`Settings.table_filter_min_rows`, read by `table`; `base/table_filters.py` reads the typed filter text), `chart` and its "How to read" popover, status colours (red / amber / green reserved for status), the Gantt
  component (`GANTT`).
- **`base/columns.py`:** `COLUMNS`, the one table of the columns the pages show: field name → label, kind (the format:
  dates and units read the same everywhere) and help (`task_code` → "Task ID"). `base/ui.py` draws every table from it; a
  new column goes there.
- **`base/theme.py`:** `apply_style`, which sends `style.css` with the chart and status colours of
  `viz/charts.py` as CSS variables, and the font fallback.
- **`base/glossary.py`:** the acronyms shown on the pages (full name, definition, source): the help of each
  column or card whose label holds one, and the Glossary expander under each page.
- **`base/table_filters.py`:** reads the text typed in a column filter, for a text, a number or a date
  column (`keep_mask`); no Streamlit.
- **`base/code_picker.py`:** the widgets that pick a task code (a P6 activity code or a text user defined
  field), then its values or the tasks without one, with the number of tasks of each, and the task codes a page may group by.
  What is picked is held in the session (`CODE_FILTER`), one filter for the Gantt, PPC & progress and Earned value, which
  `say_code_filter` says in view with the button that clears it; the widgets show it, and no page copies it. A page that opens a task in the
  Gantt puts it aside (`put_filter_aside`); the next page shown sets it again (`session.set_page_shown`).
- **`base/style.css`:** what the theme cannot set (the KPI readout, the activity card under the Gantt, the milestone picker's tags in
  their line colour), sent by `theme.apply_style()` with the colours of `viz/charts.py`.

### `app/files/`: the files the reader opens

- **`files/files_window.py`:** the Files window (`st.dialog` "Files", shortcut F): the file listing, uploads and the
  project read from each file; `draw_window` shows it or the Baseline window, whichever `window_section` names.
  `most_recent_first` orders the files to read, latest status date first.
- **`files/loading.py`:** reading the series into the session: the sidebar loader (`sidebar_loader`,
  `draw_sidebar`: the Files line, shortcut F, the errors, the pickers and the switches), `load_series`,
  the background jobs and the Ask field's lexicon (`lexicon`, `file_variants`).
  Two threads (`background_jobs`, off
  with `XERSCOPE_SYNC_LOAD=1`, which the tests set): on Done `LoadJob` hands every file to
  `app/base/reading.py`, which reads them on worker processes, two unless set (`DEFAULT_WORKERS`; `spawn`, no Streamlit imported;
  `XERSCOPE_LOAD_WORKERS`, 1 reads in the thread; a pool that fails, or a file a worker cannot hand back,
  falls back to that; a file never read is named among the errors). The pages
  wait and draw once on the complete series: `_poll_load`, a fragment, redraws only the progress bar
  each second and reruns the app once when the reading is done. A new choice of files then waits for
  its baseline: the Baseline window opens once (`_ask_for_the_baseline`; with a
  single P6 XML export in the folder and no `XERSCOPE_BASELINE`, that export is picked), nothing is
  read for the baseline and the pages stop (`require_store`) until Done there (`BASELINE_SET`).
  Once the baseline is set the Overview computes the built-in standards on the latest update in `ScoreJob` and writes the results
  where `metric_result` reads them. Neither thread touches the session state: the script run
  collects what they produced. A new choice of files cancels both jobs (files not started are not
  read, checks not started are not computed), drops the memo and the baselines read from the
  files, and keeps in the parse cache only the files of the new series.

### `app/baseline/`: the baseline the reader chooses

- **`baseline/baselines.py`:** which baseline each update is measured against, as the session chose it:
  `baseline_for` (cached per data set), `baseline_for_checks`, the paths that build the `Baseline` of one update (its file's,
  the one resolved from the export, `_resolved_baseline`, the one chosen for an undecided update, the fallback, the planned
  dates, the one picked for the latest update), each setting `kind` and `found_by`; `kind_of`, the one
  classifier; `data_identity` and `_baseline_identity` for the cache keys. Draws nothing.
- **`baseline/baseline_file.py`:** the separate baseline file: picked in the folder (the P6 XML exports next to the
  updates, and every file of its `baselines` subfolder), uploaded, or named by
  `XERSCOPE_BASELINE`; `baseline_items` and `baseline_files_tag` for the downloads and the cache keys.
- **`baseline/baseline_export.py`:** the P6 XML export in use: its index, what the resolution reads of it
  (`export_contents`), the resolution of each update (`resolution_of`, cached for the series), the
  baselines read from it (`_export_baseline`, one read per baseline and basis) and the candidates of an
  undecided update (`is_undecided`, `candidates`, `suggestion`).
- **`baseline/baseline_comparison.py`:** the latest update measured on each baseline at hand, in the Baseline window, before
  one is chosen; on demand
- **`baseline/baseline_window.py`:** the Baseline window (`baseline_dialog`, shortcut B): the choices it offers and their names
  (`baseline_options`, `baseline_short_name`, `banner_kind`), the fallback and the choice of each undecided
  update, the per-file table, the option "Link renumbered tasks by GUID".
- **`baseline/baseline_warnings.py`:** the sidebar's Baseline line (`apply_baseline_choice`; shortcut B) and what the sidebar says
  about the baseline in use: probable or chosen baselines, undecided updates, pointers not used, a series
  that mixes sources, the Project Baselines the files name but do not hold, the renumbered tasks.
- **`baseline/xml_baselines.py`:** the baselines a P6 XML export holds, held against the baseline each update names
  (`xml_baselines_table`, `resolution_table`, `baseline_per_file`), for the window and the Debug page.
- **`baseline/kept_baselines.py`:** the baseline picked for each update and its file, kept when a newer update is read; the
  anonymised downloads cover these files (`baseline_file.baseline_items`).
- **`baseline/window_draft.py`:** the one draft both windows draw from and the one `apply`: nothing applies before Done
  (Ctrl+Enter), which reads the files and sets the baseline choice; Esc cancels and drops the draft. Each
  window's foot (`draw_foot`) holds the reasons Done is blocked (`problems`), a link to the other window
  (`switch_window`: the draft is kept, every widget takes a key new to the opening) and Done. One window is
  open at a time.

### `app/page/`: what the pages share

- **`page/cache.py`:** the session's caches of what the pages compute: `memo` (keyed on `data_identity`,
  at most `MEMO_SIZE` entries), `metric_result` and the standard results, `ScoreJob` (`score_job`).
- **`page/state.py`:** the page-level pieces only: the context banner and page header (`context_banner`,
  `page_header`, `checks_rule` and the `BASELINE_RULES` it names), `baseline_warnings`, the pickers
  (`snapshot_picker`, `compare_picker`), `require_store`, `standards` (built-in, `XERSCOPE_STANDARDS`,
  uploaded), `go_to` / `open_in_gantt`. Every other name a page reads comes from its defining module, which
  `tests/test_architecture.py` guards (the app's import edges, written in the test and under Import edges above; the baseline domain
  reads none of the pages' machinery; `page/state.py` is imported by the pages only; no cycle). One update for
  the session: `snapshot_picker` writes the choice to `snap_choice`, every page's picker starts
  from it; `go_to` / `open_in_gantt` write the session then switch page (a check's tasks to the
  Gantt, a table row to the Gantt, a check to the Audit). The cache (`memo`) keys every entry on the files, the
  project read from each and the baseline in use with the EV basis, then on what the analysis reads; it
  keeps the `MEMO_SIZE` most recently used entries. An analysis that reads no baseline (change log, PPC,
  milestones, exports, forecast) leaves the baseline and the EV basis out of its key (`baseline=False`).
  `metric_result` holds one result per (metric, update, baseline, EV basis): Schedule health,
  Audit and the BEI of Earned value read the same entry. A change of EV basis runs the checks again: the
  basis sets the dates of a separate baseline (`Baseline.from_snapshot`;
  `tests/test_app_cache.py::test_metric_result_is_run_again_for_another_ev_basis`). Series over every update (the health trend, computed on request,
  and the BEI series) reuse the entries there and keep only their numbers. A built download
  (Schedule health's sets, the Debug zip) is offered again only for the same `data_identity`.
- **`page/downloads.py`:** the anonymised downloads: the anonymisers of the session (`anonymizer`), the
  held bytes (`hold`, `held`, `build_and_hold`), the download buttons (`download`, `csv_download`,
  `show_download`) and the sidebar switches they read (`anonymous_exports`, `costs_shown`).
- **`page/gantt_drawing.py`:** what the browser holds of a Gantt, so that its rows and links are sent once per drawing.
- **`page/explanation_panel.py`:** the explanation of a check as Health and Audit show it
  (`metric_panel`, `show_calculation`, `show_method`).
- **`page/sets.py`:** the sets behind a check and the population step by step (`show_sets`, `show_steps`),
  shared by Schedule health, Audit and the Gantt's Ask field.
- **`page/activity_details.py`:** one task in one update, as P6's Activity Details shows it: its card
  (P6 properties), resource assignments, and relationships (predecessors on the left, successors
  on the right, the driving flag of each link recalculated by the CPM); as one block under the
  Gantt (`show_card`) or as P6's tabs General, Status, Resources, Relationships, Constraints on
  the Tasks page (`show_activity_details`), which adds the tab of `longer_task_section`.
- **`page/longer_task_section.py`:** the tab **If this task lasts longer** of a task's details, on the Gantt and on the
  Tasks page (`show_longer_task`): the working days asked, then the finish of the task and the tasks that finish later
  (`analysis/schedule/what_if/longer_task.py`). Nothing is calculated before **Recalculate** is pressed.
- **`page/task_panel.py`:** the Gantt's panel around one task (its card from `activity_details`) and its
  history across updates. Opened under the Gantt for the activity picked there
  (`task_from_row_id` accepts an `a:` row id only, and the page only an activity the chart
  draws), or from a row of the panel. Trace Logic takes the page over
  the chart: the task between the levels of its predecessors and successors (all of them; a crowded level is
  folded into columns by `viz/logic_graph.py: _layout`), what changed on each task and link since the
  earlier update picked (`analysis/updates/logic_graph.py`), a strip of the updates that changed each task and the
  task from update to update (`analysis/updates/logic_history.py`), drawn by `viz/logic_graph.py`; a click on a card
  traces that task, and the Gantt follows. Under the chart, in tabs,
  their floats and constraints by update. Below, one chart of its forecast dates and total
  float on a shared status date axis (one hover per status date for both plots), the chain
  shown alone in the Gantt on request, and its constraint changes. Every value is read from
  the snapshot or the store, card text is escaped.

### `app/debug/`: what the Debug page computes for itself

- **`debug/diagnostic.py`:** the tables of the Debug page (below), built from the existing results; with
  **`debug/expected_finish_forms.py`** and **`debug/recalculation_departures.py`** (the expected finishes by form,
  and where the recalculation first departs from the dates P6 stored, [formulas.md](formulas.md) 5.3),
  split out to keep it readable; **`base/xer_columns.py`** lists the columns the file carries (block 9) and,
  for block 15, every field of one file held in the session read by the parser alone (`file_fields_of`).

### `app/views/`: the pages

- **Pages:** one file per page in `views/` (`overview`, `gantt`, `tasks`, `health`, `audit`, `changelog`,
  `forensics` for Delay analysis, `earned_value`, `milestones`, `ppc`, `progress/pace` for Completion rate,
  `site_items`, `report`, `export`, `messages`, `debug`). A new page goes in the folder of its menu section,
  `views/progress/` for one of Progress; it is opened by its file name (`state.go_to`), which no other page has. Pages
  compose analyses and figures; the Plotly figures are built in `viz/`. `messages` lists `SnapshotStore.messages`; Overview
  counts them in one line linked to it, and the sidebar (`loading.draw_sidebar`) shows the count from every page.
  What several pages read of one update is in `page/cache.py`: `project_point` (Overview, Gantt), `ppc_by_week`
  (Overview, PPC). Overview's "To look at" says the PPC and the SPI in the report's words (`report/sections.py`,
  `performance_alerts`), and recalculates nothing: what moved the finish is left to Delay analysis.
  `ask_field.asked_of_update` puts the Ask field on the pages that list tasks without redrawing them (`changelog`,
  `milestones`, `health`); `task_filters.rows_of_tasks` keeps their rows, a relationship by either end.
- **Schedule health:** a summary row per check, then one panel per check: what it measures,
  the calculation with its numbers (`analysis/quality/explain.py`), the population (exclusions),
  the effective parameters (standard or default), the source, and the flagged items.
  All flagged items of all checks export as one CSV, the audit trail behind the scores; the
  summary export adds each check's note. Under the results, "Show the sets of" (a fragment,
  nothing listed until a check is picked) shows that check's Counted / Checked, not counted /
  Excluded tables, or its note when it has no rows; "Prepare all sets" builds, on click,
  `audit.sets_long` (one row per item of every check: `check_id`, `set`, `note`, the item's
  fields, `pred_*` / `succ_*` fields of a relationship's two activities) as one CSV and as one
  CSV per check in a zip. Both read the sets `audit.split` cuts; `app/page/sets.py` is the display
  shared with the Audit page.
- **Audit:** one check at a time: the standard's result beside the same check re-run with
  the target and parameters set on the page (`analysis/quality/audit.py` `with_settings`, validated
  as a standard file is), the three sets behind the count (counted, checked but not counted,
  excluded from the file; `audit.split` cuts them from `CheckResult.checked` / `counted`,
  nothing is recomputed), and the population step by step for every check with a row population (`populations.Funnel`: each
  filter named, with the text it follows and the rows it removed) and the `[[metric]]` table to paste into a standard file to make a
  change permanent. Settings stay on the page and in the session; Schedule health keeps the
  loaded standards.
- **`sheets/<standard>/<id>.md`:** one calculation sheet per check (P6 for now, `sheets/P6/`), shown on the
  Audit page: population and counted items with their XER fields, the Oracle text it follows,
  a worked example, the key to change. `tests/test_sheets.py` keeps each sheet on the TOML's
  target and parameters, on fields and codes the model reads, on tests that exist.
- **Debug:** what xerscope read and decided for one update, to hold against P6 without the
  file, in numbered blocks: the scheduling options (block 1: raw XER value, value applied, blank-in-file defaults), the
  projects of the file (`Snapshot.file_projects`: TASK rows, `sum_base_proj_id`, `orig_proj_id`,
  `last_baseline_update_date`, `add_date`, `use_project_baseline_flag`, and which one is the analysed
  project or its P6 Project Baseline), the activities with an expected finish and the remaining
  duration it set (`rem_override_hr`), the INT-01 / INT-03 differences with the inputs the CPM read,
  the P6 Check Schedule targets on the tabs of the P6 dialog, the baseline and the calendars, the
  Project Baseline every update of the series names (`diagnostic.baseline_pointers`, page only, not in
  the zip), the tasks renumbered since the baseline or the previous update by GUID
  (`diagnostic.renumbered_table`, page only), and the activities
  behind the load warnings (leveled activities, `scd_end_date` against the activities that
  end last), and the costs the file carries (TASKRSRC and PROJCOST `target_cost`,
  `cost_per_qty`; the cost SPI of the Earned value page is computed from them, beside the labour units SPI),
  the Earned Value settings of the WBS (block 8), the XER tables and the planned value labour units (block 9;
  with every column of every table and the rows holding a value in it, `Snapshot.xer_columns`, and the TASK
  date columns and those named `base_*` / `bl_*` with their XER data map v26 label and date range,
  `app/base/xer_columns.py`),
  the planned value against a P6 Activities export (block 10, as `xerscope pv-compare`),
  and block 11, the project settings of every project of the file (`PROJECT_SETTING_COLUMNS`, carried by
  the same `Snapshot.file_projects` rows, `absent` for a column the file lacks; of
  `baseline_names_to_export` only the number of names) with its tasks by `complete_pct_type`, and what
  each setting is in the XER data map and the P6 help (`SETTINGS_MEANING`). No KPI reads it.
  Block 12, the app runtime (where the theme and fonts come from), is not shown on a locked deployment.
  Block 13, the calendar detail (`diagnostic.calendar_detail_frames`, also its own zip): each calendar's
  hours per time period as stored (`day_hr_cnt` .. `year_hr_cnt`) beside the working time its
  `clndr_data` periods add up to, the periods of each weekday, and each dated exception with what it does
  to the weekday it replaces (non-working day, working day on a non-working weekday, other hours).
  Block 14 lists the Ask field's variants generated per source column.
  `app/debug/diagnostic.py` builds the tables from the existing results; with anonymous exports on,
  `Anonymizer.zip_frames` hands them out with the codes of the anonymised extract (dates
  unchanged, cost figures 0 as in the extract).
- **Site items:** a Dalux export and the column file, uploaded, against the latest update only: the alerts, the
  items not judged, the rooms and lots no task carries. The same functions as `xerscope dalux --xer`
  (`dalux/`, `analysis/site/site_alerts.py`). The two files and the limit in days stay in the session while other
  pages are visited. The CSV holds no subject; anonymous, it loses the rooms, the lots and the numbers too.
- **`views/tasks.py`:** P6's Activities view: the WBS tree and its tasks in P6 order, drawn by the
  Gantt's component without its timeline (`viz.gantt_data`: `ACTIVITIES_COLUMNS`, level bands); a
  click on a task details it below with `activity_details`, and buttons step to the task before and
  after it in the tree. `ask_field` filters the tree, as on the Gantt. A pick runs the tree and the details alone (a fragment), and sends no row again.

### The Gantt "Ask" field: talking to the schedule without a model reading it

A planner types "critiques non démarrés en génie civil" and the Gantt filters itself. The
sentence is read by a grammar over the file's own labels; no model reads the schedule, and the
answer is a template over values the page computed:

```
sentence ─▶ keyword grammar + the file's labels ─▶ a list per word ─▶ picks ─▶ funnel over the rows
            exact phrases, the company's words,     each reading with   the       ▼
            the files' variants, typos (difflib)    the tasks it gives  reader's  Gantt, table, CSV
```

- **The lexicon is the file's own** (`analysis/ask/vocab.py: Vocabulary`, built once per update from
  the snapshot's frames: WBS nodes with their code and name, activity-code values, resources, the
  Activity IDs, the words of the activity names, whether the file has milestones and LOE, the data
  date). Every layer matches the sentence against these labels and nothing else; an id outside them
  is dropped.
- **The trade words are data, not code, and none ships with the package.** A company keeps them in
  the folder `XERSCOPE_LEXICON` names, outside the repository, as `[[group]] words = [...]` tables
  (every word of a group read as every other: "mécanique" finds "Mechanical & electrical"). That
  folder holds `curated/` (edited by hand, read by the app) and `generated/` (the files' own variants,
  written by `xerscope lexicon build` only). `xerscope lexicon FOLDER` checks a folder. The tests use a small
  generic lexicon built in code (`tests/asklex.py`).
- **The files' own variants** (`ask/generated.py`): words of one source column read as one by
  written rules only (case and accents, French or English plurals, an abbreviation with its dot and
  the one longer word it begins), never across columns; derived in memory per session, and written
  to `generated/` by `xerscope lexicon build` (the compose `lexicon-init` service). Near spellings are
  listed for review, never grouped.
- **The grammar** (`ask/grammar.py`, `ask/parser.py`): juxtaposition is AND, OR binds tighter than
  AND, NOT is the complement in the page's population, parentheses group; comparisons ("float < 10 d",
  "durée supérieure à 20 jours") and dates counted from the data date ("finissent avant fin
  décembre", "starting next week") are clauses (`ask/clauses.py`). A sentence is read up to
  `MAX_CHARS` (300) characters, the rest named as left out.
- **Filters are proposed, never forced** ([ADR-0042](adr/0042-ask-proposes-filters-the-reader-picks.md)). A
  word the file holds in several places ("commissioning": a WBS branch, an activity code, task names) is one
  list (`Slot`) of readings (`Reading`), whole names before parts of names. Values of one name under two
  activity codes are two readings. A period without its end ("in May") offers Start, Active and Finish.
- **Each reading carries its count**: the tasks shown if it is picked, the other picks kept (`counts`). The
  first picks (`likeliest`) keep the most specific reading that leaves tasks; a period that would leave none
  is let go, and its list says 0.
- **A word nothing holds is never silent.** It is named and left out, a NOT before it included; a close word of the
  file or of the grammar is offered as a guess ("Not found: “commisioning”. Did you mean"), never applied by itself.
- **The output is a `populations.Funnel`** (`funnel_of`): one named step per pick, source `ask`, so the caption
  (`funnel_line`) reads "30 → Critical 18 → Not started 14" and the "Population, step by step" table is the one every
  check shows (`app/page/sets.py`). `app/page/ask_field.py` draws the lists; the page applies the funnel once the
  reader clicks **Show n tasks**.
- **No model is deployed.** Nothing in `src/` reaches the network (`tests/test_docker.py`).

**Why no language model.** A small generative model (Qwen3.5-2B, quantised) was measured on the
held-out sentences and not kept; its measurement client has since been removed, and the figures are
in [deploy.md](deploy.md) §10.

1. *Cost.* A real schedule has hundreds of WBS nodes and resources: a model would read that lexicon
   on every question, at a few tokens per second on the deployment's CPU. The grammar answers in
   milliseconds, on the whole lexicon, every time.
2. *Truth.* The project's rule is that every number traces to a formula and a population.
   A model that reads activities and answers "3 milestones are late" cannot be traced, and
   small models invent ids and figures. Kept to routing over labels, a model could at worst pick the
   wrong label; it could not be pinned like the grammar.
3. *Measurability.* The grammar gives the same steps on the same sentences, held in the suite
   (`tests/golden/ask.json`). A model's answers vary with the quantisation, the build and the prompt.

## 8. `cli.py`

| Command | Does |
|---|---|
| `app` | launches the UI on localhost (`--data`, `--baseline` XER or P6 XML, `--standards`, `--port`, `--host`) |
| `info` | one line per snapshot (`--project`) |
| `check` | runs a standard (`--standard P6`, `DCMA`, `DECM` or `INTEGRITY`, any case, or a `.toml`) on files and prints the P6-style summary (`--baseline` XER or P6 XML, or `--planned-baseline`; `--baseline-in-file` for the P6 Project Baseline each file holds; `--project`; `--out` CSV; `--flagged DIR` for the items behind each count; `--expect CSV` to diff against a P6 Check Schedule summary; `--fail-on none\|fail\|error` for CI) |
| `standards` | lists standards (`--rules` the rules and their parameters), or writes the template (`--template [FILE]`) |
| `recalc` | reschedules and compares with stored dates (`--project`, `--out` CSV, `--report` groups the differences by activity shape, `--show N`) |
| `recovery` | the working days each driving task, lag or date holds the finish of one update (`--milestone ID`, `--project`, `--out` CSV) |
| `changelog` | changes between two files (`--project`, `--out` CSV) |
| `report` | writes the weekly or monthly report as one HTML file (`--layout`, `--month`, `--code`, `--baseline`, `--project`, `--out`) |
| `export` | Power BI tables (`--out`, `--format parquet\|csv`, `--project`) |
| `crosscheck` | compares the reading with MPXJ (Java); `--cpm` the recalculation with MPXJ's scheduler and the stored dates; `--p6` with P6's held-out corpus (`--out`, `--show`) |
| `pv-compare` | PV and EV labour units of one update against a P6 Activities view saved as CSV (`--p6 CSV`, `--baseline` or `--planned-baseline`, `--column FIELD=HEADER`, `--tolerance`, `--p6-total`, `--project`, `--out` folder); the frames of Debug block 10 |
| `dalux` | reads a Dalux list export (XLSX) and prints its counts by status and by lot, never an item's text (`--columns TOML`; `--template FILE` writes the column file to edit); `--xer PATH` sets the items against one update (of a folder, the latest): links and alerts; `--max-open-days N`; `--out CSV` writes one row per item and candidate task |
| `sample` | generates the demo series (`--out`, `--weeks`, `--units`) |
| `lexicon` | checks a lexicon folder (`--word` prints the words read as one); `lexicon build SOURCE --out LEXICON_FOLDER` writes the files' variants to `generated/` |

## 9. Tests (`tests/`)

A test can carry `@pytest.mark.oracle(kind)`, where its expected values come from: `p6`, `mpxj`,
`standard`, `property` or `characterization` (marker declared in `pyproject.toml`; `tests/conftest.py`
stops the run on any other kind; `scripts/oracle_report.py` counts them, a test without the marker
under `(none)`). `conftest.py` also sets
`XERSCOPE_SYNC_LOAD=1` and `XERSCOPE_STRICT_READINGS=1`, provides the demo series (`sample_dir`,
`store`: `generate(..., weeks=8)`), and skips a test whose evidence is missing (reference files,
P6 corpus, MPXJ) unless `XERSCOPE_REQUIRE` names it.

| File | What it pins |
|---|---|
| `xerkit.py` | builds tiny XERs in code (numeric ids, full calendars, as P6 writes them), so each expected number is countable by hand and any reader sees the same file |
| `rulekit.py` | shared helpers of the rule tests: the built-in standards loaded once (`STANDARDS`), `run(std, metric_id, snapshot, baseline)`, `run_on_store(store, index, metric_id)` (the first update as baseline), `codes(result)` (flagged Activity IDs), `counts(result)` (numerator, denominator), `links(result)` (flagged relationships as sorted (pred_code, succ_code) pairs) |
| `pmxmlkit.py` | builds tiny P6 XML exports (a project, its `BaselineProject` elements, a calendar), as `xerkit` builds XER files |
| `file_projects.py` | XER text with two projects in one file, for the tests of the P6 Project Baseline pointer |
| `asklex.py` | a small lexicon of generic trade words for the Ask tests, built in the test (no lexicon ships with the package) |
| `ask/` | the Ask field's sentences with known filters: `dev.toml` (tuned on), `heldout.toml` (written blind), `cases.toml` |
| `test_characterization.py` + `golden/standards.json` | characterization (golden) test: status, numerator, denominator, value and flagged identifiers (Activity IDs or `pred->succ`, never names; a note only for an error) of every metric of every built-in standard, in four sections: `demo` (the demo series, no baseline), `demo-planned` (planned-dates baseline), `demo-first-as-baseline` (first update as baseline) and `reference` (the pinned third-party XERs, the large Hotel file excluded). A refactor must change no number. After an intended change, run with `XERSCOPE_UPDATE_GOLDEN=1`: that run rewrites the section and always fails by design, so a rewrite is never green; review the diff of `golden/standards.json`, then rerun without the variable |
| `test_page_golden.py` + `golden/pages.json` | characterization of what every page shows on the demo series, page by page in menu order (texts, metrics, widgets, table shapes, chart trace types); regenerated the same way with `XERSCOPE_UPDATE_GOLDEN=1` |
| `test_p6_check_schedule.py` | the P6 Check Schedule rules written from Oracle's help (P6 Professional 24 101248; EPPM 25 91574 for the default targets): one quoted sentence of the help per test (target strictness, the `x` boundary, exclusions, the started exemption, the soft constraint set), with the DCMA reading as contrast where they differ |
| `test_p6_checksched.py` | xerscope against a P6 Professional 26.8 Check Schedule report and F9 log on a synthetic project rebuilt in code |
| `test_p6_witness.py` | the P6 Check Schedule against P6 Professional 24 reports on real schedules: anonymised `.xer` and the report's counts in a local folder under `tests/reference/data/witness/`, never committed; skipped without it, so CI never runs it: run before merging a change to the checks or the CPM |
| `test_cpm.py` and `test_cpm_*.py` | real P6 files to the minute (dates, floats, longest path, assignments); each rule of the engine by hand, including a predecessor in another project of the file that shares a local Activity ID; one file per constraint, expected-finish or resource-placement case |
| `test_p6_heldout.py` | the CPM against P6 23.12's held-out corpus: a floor per set that never drops, one pinned witness activity per rule, the float-type codes read on P6's own dates |
| `test_crosscheck_mpxj.py` | the CPM against MPXJ's independent scheduler: P6 files three ways, random networks of every kind, the hand cases, the demo; open questions named in `crosscheck.UNRESOLVED`, P6-settled shapes in `P6_SETTLED` |
| `test_cpm_properties.py` | invariants on seeded random networks |
| `test_rules.py` | each check, especially where P6 and DCMA differ (helpers from `rulekit.py`) |
| `test_reference.py` | third-party stated results (MPXJ, xerlock), MPXJ as an independent reader |
| `test_weekly.py` | changelog, EV/PV, PPC, delta, WBS, MTA |
| `test_longest_path.py` | the longest path of each update and its churn: the P6 flag, the recalculated fallback, one change per activity |
| `test_driving.py` | the driving flag of each relationship: hand cases on calendar C8, the rule on P6's stored dates against the recalculated ones (reference files, held-out corpus), and against P6's own relationship date `TASKPRED.aref` |
| `test_logic_graph.py` | Trace Logic on hand-made networks: both updates' links and tasks, levels, driving in either update, every neighbour drawn, the wording and sign of a change, no HTML from the file |
| `test_activity_trail.py` | the task panel's analyses on hand-made networks: chain depth and direction, driving only, loops, levels, floats and constraints by update, constraint history |
| `test_task_selection.py`, `test_task_selection_pages.py` | the invariants of a selection on any funnel and network; from a check to the Gantt, its sequence, and back |
| `test_report.py` | the report: layout file read back, a hand-counted week, the figures of the pages, escaping, anonymization, the page's edits, the command |
| `test_report_month.py` | the monthly report: a hand-counted month read week by week, its bounds, the reasons of the changes, anonymization, the page's two drafts, `--month` |
| `test_dalux_reader.py` | a Dalux export built in code (`xlsxkit.py`): columns by title, statuses, dates, rows left out, files refused |
| `test_site_links.py` | Dalux items and the activities of their room and lot: one, several, none and why; the table, parent values, names one letter apart |
| `test_site_items_page.py` | the Site items page: uploads, the latest update, the limit typed, files kept between pages, files refused |
| `test_site_alerts.py` | DX-01 and DX-02 by hand cases: one or several activities, day before and after the finish, 14 and 15 days, latest update of a folder |
| `test_forensics.py` | the half-step reading: one hand case per step, the invariants, the finish cases, the two changelog categories it needs |
| `test_duration_cuts.py` | the remaining durations shortened before the start: what is listed, in which days, the finish with the first durations put back |
| `test_longer_task.py`, `test_longer_task_page.py` | one task made longer, on networks dated by hand: who is listed and from when, the dates that stop the delay, the scheduling options; on the page, each sentence only when it applies, and the download |
| `test_shortened_durations_page.py` | the same on the Delay analysis page: the sentence under the cards and the list of the tasks, dates counted by hand |
| `test_delay_by_code.py` | the slip by activity code: one hand case per kind of delay, random networks with known delays, the page |
| `test_baseline_lookahead.py` | what the baseline asks for in the next four weeks: hand-dated tasks, the bounds of the 28 days, the page with and without a baseline |
| `test_pace.py` | the completion rate: the ratios of two hand cases, 30 / 15 and 116 / 35, the bounds of the windows and of the guards, each word, relations that hold on any schedule, the page with and without a baseline |
| `test_pace_by_part.py` | the same by part of the work: each trade against its own past, the part of a baseline task deleted, recoded or renamed with its WBS since, the order of the parts, the counts that add up to the project's, the two controls and the CSV of the page |
| `test_asked_finishes.py` | the tasks behind the forecast finishes: what each step leaves out, the order and those already due, the part of each task, as many tasks as the number of every row and every choice of weeks, the page to the Gantt and back |
| `test_past_promises.py` | the past forecasts: sites that finish all, half or more than what is forecast, the two ends of the weeks to the minute, a finish reported late, a part, a file without its code and a part renamed since, the curves, the chart, the page |
| `test_forecast_lead_times.py` | the past forecasts by lead time: the bounds of 14, 28 and 56 days and of the 28 days to be made, the hour of the day, tasks open, deleted or undated, nine and ten tasks, a part, the sentence, shares that never go down |
| `test_forecast_lead_times_page.py` | the same on the page: its place in the section, the part picked, the weeks picked that change nothing, the line in its place, the CSV and its sources, the reading |
| `test_completion_rate.py` | the page as its reader meets it: the parts by total float on hand-made floats, the sentence of the weeks picked, the chart of a part, the terms of the page, of the CSV and of the two guides, the limits in view, the button above the tasks |
| `test_variance_by_group.py` | the SV by code value and by WBS level 1: a hand-counted week, the sums, the anonymised export, the page |
| `test_week_by_week.py` | the weeks of the chain: hand-counted plans, a remaining start, a delay, the demo's last week, the page without a baseline |
| `test_confidence.py` | the confidence in an SPI and its range: hand-counted weeks and baseline, a renumbered task, the page |
| `test_messages.py` | the length and words of the messages |
| `test_calendar_and_standards.py` | calendar parsing, TOML validation |
| `test_analysis_and_viz.py` | the demo's planted findings are found, figures build |
| `test_architecture.py` | the layer rules (`LAYERS`) and the app's import edges (`APP_EDGES`) of section 7, against every import of `src/xerscope` |
| `test_load_contract.py`, `test_fuzz_parser.py` | the file boundary: a crafted `.xer` loads or raises `XerError`, never crashes or escapes |
| `test_query.py`, `test_ask_proposals.py`, `test_fuzz_ask.py` | the Ask field: what each word may mean, the likeliest readings and the tasks they give; the steps of 184 sentences on the demo (`golden/ask.json`); any sentence is read without a crash |
| `test_sheets.py` | the calculation sheets against the TOML, the model and the tests |
| `test_app.py` | every page renders headless, key options work, downloads leave anonymised by default and plain with the switch off |
| `test_anonymize.py` | anonymised files give the same results (demo series, P6 exports) and hold no text of the originals |
| `test_parser.py`, `test_model.py`, `test_store.py`, `test_shapes.py` | format edge cases, P6 meaning of each column, the weekly series, the shape of the frames |
| `test_explain.py`, `test_cli.py`, `test_docker.py` | explanations match results; every command; compose / Dockerfile / Caddyfiles keep loopback-only (8501 on 127.0.0.1 in `compose.yaml`, no port in `deploy/`), non-root, nothing in `src/` reaching the network |
| `test_codemap.py` | [codemap.md](codemap.md) as `scripts/codemap.py` writes it: one row per module of `src/xerscope`, the hand-written "Where to go to fix what" citing files that exist |
| `test_doc_links.py` | every relative link and anchor of the tracked Markdown leads to a file and a heading that exist, every path under `docs/` cited in code and configuration exists, each translated page has the heading levels of its English page |
| `test_fitness.py`, `test_duplication.py`, `test_same_code.py`, `test_mutation.py` | the scripts of the refactoring proof (`scripts/fitness.py`, `duplication.py`, `same_code.py`, `mutation.py`) |
| `reference/` | pinned third-party files (`sources.py`: commit + SHA-256, downloaded into `reference/data/` by `fetch.py`, never vendored; the held-out corpus by `fetch_p6_heldout.py`), their stated results (`expected.py`); MPXJ's scheduler built from a pinned commit by `mpxj_cpm.py` |

The other `test_*.py` files each pin one behaviour named in their first docstring line (one per
baseline rule, page contract, check boundary or earned value case).

## 10. Decisions

The architecture decisions behind this layout (one function per check plus TOML, the layer rules,
P6 as the CPM oracle, no language model in the Ask field, the deployment's security defaults…) are
recorded one per file in [docs/adr/](adr/), each with its context, the options weighed, the choice
and its source.
