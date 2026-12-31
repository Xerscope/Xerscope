# Standards in xerscope

Built in: **P6 Check Schedule** (P6 Professional 24), **DCMA DECM v8.0** (its schedule
metrics, 21 Aug 2025), **DCMA 14-Point** (legacy, still the common screen),
**Integrity** (does the file match a P6-exact recalculation) and **your own standard**.
All are TOML files (`src/xerscope/standards/`). The four built-in ones name one explicit
function per check (`analysis/quality/p6/`, `dcma/`, `decm/`, `integrity.py`) and the TOML gives each
its target and the parameters its function reads ([ADR-0009](adr/0009-standards-as-toml-one-function-per-check.md)); your own standard picks parameterised rules from `analysis/quality/rules/` and sets
their parameters, population and target.

GAO-16-89G and NDIA PASEG v6.1 are out of scope for now (notes at the end).

## Same check, several definitions

| Check | P6 Check Schedule | DCMA 14-Point | DECM v8.0 |
|---|---|---|---|
| Units | hours (limit `x` in `p6.toml`) | working days of each activity's calendar | working days |
| Activities checked | WBS summary never an activity; completed removed for logic, constraints, durations, float, late activities; LOE removed everywhere but logic, the relationship checks (P6-05, P6-07 to P6-09) and P6-15 to P6-17; completed stay in for resource / cost and BEI, and only those completed before the data date leave invalid progress dates | incomplete activities, but completed ones stay in for missed tasks (11) and BEI (14); LOE and milestones excluded (PAM 200.1 §4.0) | incomplete (no actual finish) tasks and milestones; LOE per metric |
| Relationships checked | all except links between two finished activities; a link from another project counted only when that project is in the file (UNRESOLVED, below) | links into incomplete, non-LOE, non-milestone tasks, a predecessor in another project of the file included | 06A212a: links from an incomplete predecessor; 06A205a counts activities, not links |
| Logic | open ends; an actual start passes the predecessor check, start and finish milestones are counted (101248 exempts start milestones, P6 Professional 26.8 and r22.12 reports do not), external links pass | open ends of incomplete non-milestone tasks (PAM 200.1 §4.1); no exemption, no dangling | 06A204b: open start = only FF/SF predecessors or none; open finish = only SS/SF successors or none; a milestone needs a link of any type on each side; started tasks count; earliest baseline start / latest baseline finish of the whole IMS (LOE included, every task of that date shares it) exempt |
| Hard constraints | Mandatory Start, Start On, Mandatory Finish, Finish On (P6 Professional; EPPM counts the two Mandatory only) | MSO, MFO, SNLT, FNLT and mandatory | Mandatory Start, Mandatory Finish (Primavera), target 0 % |
| Lags | links with a positive lag | links with a positive lag | activities with ≥ 1 lagged predecessor, ≤ 10 % |
| Long durations | remaining > `x` hours, milestones out | baseline duration > 44 wd (n/a without a baseline) | n/a |
| Out of sequence | P6-15: started activities with an FS predecessor not completed or an SS predecessor not started at the data date, counted once per activity over all activities | n/a | 06A212a: relationships from an incomplete predecessor, actual else forecast dates, X = 0 |
| BEI | completed / every baseline activity, whatever its baseline finish (P6 Professional report; 101248 says those due only) | an activity without a baseline finish counts as due (PAM 200.1 §3.1.2.4, "Tasks missing baseline finish dates are included in the denominator", read as "with no baseline finish"; `UNRESOLVED`: "missing" could mean "missed") | n/a (EVMS cost metrics) |

These differences change results on real files: see `tests/test_rules.py` for one
hand-made schedule per difference.

## P6 Check Schedule (P6 Professional 24: 17 checks, 18 report lines)

Order and groups of the P6 Professional 24 User Guide (Check Schedule, page 101393).

**Baseline for P6-12 and P6-13: the Project Baseline assigned in the update** (Project > Assign
Baselines, `PROJECT.sum_base_proj_id`): "Baseline in each file", with the P6 XML export of the baselines
when the XER does not hold them. Choose "Planned dates in each file (target_*)" only for an update that
is its own baseline. P6's "BL Project Start / Finish" are dates of the activity in the project
baseline: its Planned Start / Finish with the admin setting "Budgeted values with planned dates" (P6's
default), its current Start / Finish with the two "current dates" options (Nasui and Winter, "When is a
Baseline Not a Baseline?", 2020, on P6 Professional 17.12; P. Harris, "Oracle Primavera P6 Planned Date
Issues", 2022; Oracle P6 EPPM help 88388 "Updating Baselines", which refers to Doc ID 893342.1, not read;
no reading on P6 26.8 yet). The window's "Earned value basis" sets it. When the project is its own
baseline they are the file's own planned dates. P6 moves the planned dates of a not-started
activity with the schedule and freezes them when the activity starts, so only activities in progress
(or finished) can drift from them. Checked against report R1 (see Sources): with this choice Late
Activities lists the same activities with the same finish variance (to the hour) and BEI gives the
same ratio; with the project's own current dates or another baseline file it does not. Against a
separate Project Baseline, planned dates measure the update against itself: a not-started activity
moved later is never late. The Schedule health page names, on each check that reads a baseline, the one it was
measured against (name (Project ID) · kind); only kind exact or in file is the one P6 used.
Populations from the P6 Professional 24 help of the Check Schedule dialog
([101248](https://docs.oracle.com/cd/F88968_01/client_help/en_US/101248.htm)); where it is
silent, from the P6 EPPM help of each report section (pages 46277–46291), which differs in
four places: EPPM lets finish milestones pass the logic successor check, removes completed
activities from late activities, counts an activity with no baseline finish as due in BEI,
and reads the remaining finish of in-progress work for invalid dates. Where 101248 is
silent and a P6 Professional r22.12 report analysed by Ten Six shows the behaviour
(finish milestones counted in logic, milestones out of large durations), the report is
followed. Where report R1 contradicts 101248, the report is followed:
P6-12 leaves completed activities out, P6-13 divides by every baseline activity.
A P6 Professional 26.8 report on the synthetic project of `tests/test_p6_checksched.py`, which
anyone can rebuild, shows the same three populations. P6-04: 1 / 11, its 14 activities less 2
milestones and 1 completed. P6-12: 2 / 11, the completed activity out. P6-13: BEI 1 / 12, every
non-milestone activity, where 3 were due by the data date.
Unresolved: both reports measure a project that is its own baseline. Ten Six reads an r22.12 report
with a separate baseline at 6 / 6 where 11 were due (https://tensix.com/using-the-p6-check-schedule-tool/),
which fits neither the help text nor these reports. The P6 26.8 report of a project with a separate
baseline assigned, holding a baseline activity that finishes after the data date and one finished early,
settles whether every baseline activity is counted there too.
An activity completed in the file checked counts as completed, also when the baseline does not hold it (the
maintainer's decision of 2027-01-01: what is complete is closed, and the latest file prevails; PAM 200.1
§3.1.2.4 takes every completed task, "Total # of Tasks Complete"; no P6 source says). So P6-13, and `bei` with
`due_from = "baseline"`, can read above 1 until the baseline is updated to hold the added activities
(ADR-0039: each update is read on its own baseline). Without a data date P6-13 stays n/a: the
help defines it against the data date and no report exists for that case.
Invalid Progress Dates is one check of the dialog but two lines of the report (before / after the data
date, each with its own target, P6 Professional 26.8): P6-10a and P6-10b.
P6-15 to P6-17 (out of sequence, dangling start, dangling finish) are not in 101248; they
are written from R1 alone, and their open points are marked `UNRESOLVED` in the
rule docstrings (`analysis/quality/p6/check_schedule/`). Among them: P6-16 and P6-17 read the
relationships the project holds (`Snapshot.relationships`), not the external-link flags P6-01 reads
(46291). A predecessor in a project that is not in the file is dropped by the model, so it neither
makes a task dangling nor drives it; a successor in another project belongs to that project's
relationships, so P6-17 never reads it; a predecessor in another project of the file (`[ext]<task_id>`)
is read by P6-16 like any other, by its type. The Dangling help (113174, 101496, 101497) does not say
how P6 treats external links; the current reading is pinned by
`test_p6_16_and_17_do_not_read_links_to_other_projects` (dropped predecessor, external successor)
until a P6 report on a schedule with external FS / FF links settles it. Both checks also leave completed tasks out of the numerator: no Oracle
text says so (113174 names in-progress tasks only, for Dangling Start), and the 26.8 report's one
completed task has FS logic on both sides, so it does not tell. Pinned by
`test_p6_16_and_17_never_count_a_completed_task`; settled by a P6 report on a completed task with
FF-only predecessors and one with SS-only successors.
P6-01 reads 46291 ("Activities with external predecessors or successors pass the check") link by
link: an external predecessor satisfies the predecessor test only, an external successor the successor
test only. The sentence could also mean that any external link passes the whole check; no report in
hand shows it. Pinned by `test_p6_01_external_link_passes_only_its_own_end`.
P6-16 / P6-17 leave milestones out because R1 shows 0 for milestones with FF / SS logic only; those
milestones carried Start on or after constraints, which "Ignore activities with soft constraints"
(113174) would also leave out of P6-17, and R1 does not record the options. The exclusion is a
reading until a report with the options unchecked shows it (`test_p6_16_and_17_leave_milestones_out`).
P6-15 reads FS and SS links between activities of the project; FF, SF and links to other projects
are not read, even a predecessor in another project of the file
(`test_p6_15_reads_fs_and_ss_links_inside_the_project_only`).
The relationship checks (P6-05, P6-07, P6-08, P6-09) count the links into the project's activities.
A link from an activity of another project is counted when that project's activities are in the
file (the predecessor reads `[ext]<task_id>`), and dropped when they are not
(`Snapshot.external_links_dropped`): the same project gives two denominators depending on what the
export holds. The P6 EPPM help of the four report sections
(46287–46290) says "Only a subset of all the internal and external links in the open projects are checked";
the P6 Professional help (101248, 113174) does not say, and its report lists "Projects Checked Have Links to the
Following Closed Projects" without saying whether those links are counted. A link to a successor in another
project is not read here. `UNRESOLVED` for P6 Professional: which direction of link is counted, and links
with a closed project. Until a P6 report settles it, each check's note gives the links counted and left out
(`test_relationship_checks_say_which_external_links_they_hold`,
`test_relationship_checks_say_which_activities_have_a_successor_in_another_project`).
The subset column is the dialog help (101248) or, where that is silent, the EPPM help of
the report section (pages 46277–46291). Every percentage = items found / items in the
checked subset.

| ID | Group | Check | Subset (Oracle) | Default target (P6 dialog) |
|---|---|---|---|---|
| P6-01 | Inflexibility and Inefficiency | Logic | WBS summary, actual finish removed; start exemptions above; finish milestones counted (101248; Ten Six report) | < 5 % |
| P6-02 | | Hard constraints (Mandatory Start/Finish, Start On, Finish On) | WBS, actual finish, LOE removed; start constraints ignored once started | < 1 % |
| P6-03 | | Soft constraints (On or Before/After, As Late As Possible) | idem | < 5 % |
| P6-04 | | Large durations (remaining > `x` hours) | WBS, actual finish, LOE, milestones removed (26.8 report) | < 5 % |
| P6-05 | | Long lags (> `x` hours) | links, both-finished removed | < 5 % |
| P6-06 | | Large float (> `x` hours) | WBS, actual finish, LOE removed | < 1 % |
| P6-07 | | Relationship types (FS share) | links, both-finished removed | > 90 % |
| P6-08 | | Lags | idem | < 5 % |
| P6-09 | Inaccuracy | Negative lags | idem | < 1 % |
| P6-10a | | Invalid progress before data date (start, or remaining early start once started, before the data date) | WBS, LOE, finished-before-data-date removed | < 1 % |
| P6-10b | | Invalid progress after data date (actual start or finish after the data date) | idem | < 1 % |
| P6-11 | | Resource / cost | WBS, milestones, LOE removed (completed stay in); a role assignment counts | < 1 % |
| P6-12 | Lateness | Late activities (finish variance < 0, working time; no baseline: finish later than planned finish) | WBS, milestones, LOE, completed removed (R1; 26.8 report) | < 5 % |
| P6-13 | | BEI: completed / every baseline activity (R1; 26.8 report); listed: due by the data date and not completed | WBS, milestones, LOE removed on both sides | > 0.95 (report R1; EPPM help: 0.95 or greater) |
| P6-14 | | Negative float | WBS, actual finish, LOE removed | < 1 % |
| P6-15 | Inaccuracy | Out of sequence (started; an FS predecessor not completed at the data date, or an SS predecessor not started) | all activities; one row per activity and predecessor, counted once per activity | `p6.toml` |
| P6-16 | | Dangling start (predecessors exist, none FS or SS) | all activities; completed and milestones not counted, in progress not counted while `ignore_in_progress` is on (R1) | `p6.toml` |
| P6-17 | | Dangling finish (successors exist, none FS or FF) | all activities; completed and milestones not counted, nor the constrained tasks `ignore_soft_constraints` / `ignore_hard_constraints` leave out | `p6.toml` |

**Targets** are those of the Check Schedule dialog as the P6 EPPM 25 help prints them
([91574](https://docs.oracle.com/cd/G18294_01/p6help/en/91574.htm): "should be less than 5 %",
"less than 1 %", "greater than 90 %", BEI "0.95 or greater"); the P6 Professional help does not
print them. BEI follows report R1 instead (`> 0.95`), so exactly 0.95 fails as it does in that
report. The duration limit `x` of P6-04 to P6-06 is a setting of the dialog; 91574 gives 352 h
(44 days at 8 hours per day) as its default for all three, the value `p6.toml` sets
(`limit_hours = 352`). P6-15 to P6-17 have no documented default target: `p6.toml` sets `< 2%`
for P6-15 and `<= 0%` for P6-16 and P6-17. Edit
`p6.toml` (or a copy) to match your dialog, so pass/fail lines up with P6.

**Dangling options.** The Relationships and Assignments tab of the dialog
([113174](https://docs.oracle.com/en/industries/construction-engineering/primavera-p6-professional/26/pro-help/p6-professional-help.pdf), P6 Professional 26
help PDF, "Relationships and Assignments tab - Check Schedule dialog box") has three options, read from
`p6.toml` as rule parameters:

> **Ignore in-progress activities for dangling start activities**: Mark to disregard activities that
> are in progress when checking for activities with start dates not driven by their predecessors.

> **Ignore activities with soft constraints**: Mark to disregard activities with soft constraints when
> checking for activities with finish dates that do not drive successors. Soft constraints are Start On,
> Start On or After, Start On or Before, Finish On, Finish On or After, Finish On or Before, and As Late
> As Possible

> **Ignore activities with hard constraints**: Mark to disregard activities with hard constraints when
> checking for activities with finish dates that do not drive successors. Hard constraints are:
> Mandatory Start and Mandatory Finish.

| Option | Check | Parameter | `p6.toml` |
|---|---|---|---|
| Ignore in-progress activities | P6-16 | `ignore_in_progress` | `true` (checked in R1) |
| Ignore activities with soft constraints | P6-17 | `ignore_soft_constraints` | `false` |
| Ignore activities with hard constraints | P6-17 | `ignore_hard_constraints` | `false` |

These constraint sets are the options' own, not those of P6-02 / P6-03: Start On and Finish On
are soft here and hard on the Constraints tab
([113176](https://docs.oracle.com/en/industries/construction-engineering/primavera-p6-professional/26/pro-help/p6-professional-help.pdf)). Oracle documents no
default for the three options, nor whether "disregard" also removes the task from the
denominator: xerscope keeps it in the denominator and out of the numerator, as for every other
task P6-16 / P6-17 do not count. A constraint counts whether it is primary or secondary, as in
P6-02 / P6-03. The Debug page (block 04) shows the values in use. The XER data map lists no
column for Check Schedule settings, so they are not read from the file.

### Comparing with a P6 Check Schedule report

`xerscope check file.xer --standard P6 --baseline BL.xer --flagged out/` writes one CSV per file
and check (`<file>_<id>.csv`) with the items to correct: the activities (or relationships) found, or, for
a check with a minimum target, those that miss it (relationship types: those not FS; BEI: due and not
completed), to diff against the report's lists. A check of the run that lists nothing removes the file of
that name an earlier run left. `--out results.csv` writes every result of every file.
`--expect report.csv` compares the counts: a CSV with columns `id,found,total` (plus `file`
when several files are checked) typed from the report's summary; every line is printed as
expected / got and the command exits 1 on any difference. The separator is a comma, a semicolon or a tab;
a file that holds no count is refused (exit code 2). Exit codes of `check`: 0, 1 when
`--expect` finds a difference or a result has a status `--fail-on` names (`fail`: a failed check or one
whose rule raised, status `error`; `error`: the latter only; default `none`; `n/a` never), 2 for a usage or input
error (no such file, unreadable XER or CSV, invalid standard), reported as one
`xerscope: <message>` line on stderr.

`--baseline-in-file` measures each file against the P6 Project Baseline it holds
(`PROJECT.sum_base_proj_id`, `Snapshot.file_baseline`), the project baseline Check Schedule reads for
Late Activities and BEI (101248, P6 Professional 25 help). A file without a usable one falls back on
`--baseline` or `--planned-baseline`, else none. It is the app's "Baseline in each file"
(`analysis.schedule.baseline.baseline_in_file`, shared by both).

On the Schedule health page, "Compare with a P6 Check Schedule report" does the same on the
update and baseline picked there: type the report's counts or upload that CSV, whose ids are read in
any letter case; a line whose id is no check of the standard is named as not compared; lines left empty are
not compared (`compare_counts` in `analysis/quality/checks/typed_report.py`, shared with `check --expect`). Nothing typed
or uploaded is kept on the server.

The Schedule health page shows the same results as `xerscope check` when both read the same
series with the same baseline (`tests/test_app_parity.py`). Two defaults differ: the app takes
the P6 Project Baseline in each file when a file holds one, a file without one getting the
fallback picked in the Files window (none by default), or the file named by `XERSCOPE_BASELINE`
on a locked server; `check` takes none unless `--baseline`, `--planned-baseline` or
`--baseline-in-file` is given. And the checks against an update one status period older (DECM
06A504a/b, 06A506c) depend on which files are read, so `check` must get the whole folder, not a
single week. To compare on real exports, download "Summary (CSV)" from the page and run `check`
on the same folder and baseline file.

## DCMA DECM v8.0, Guideline 6 (schedule)

EVMS Test Metric Specification v8.0 (21 Aug 2025). Only the tests an XER can
answer, 06A401a and 06A211a being "Manual" on their sheets; DECM's status date is P6's data date. Complete
and started are read from the status, not from the presence of the actual dates.

| ID | Test | X / Y | Target |
|---|---|---|---|
| 06A204b | Dangling logic | open start or finish / incomplete non-LOE tasks and milestones | 0 % |
| 06A205a | Lags | with ≥ 1 lagged predecessor / incomplete tasks and milestones | ≤ 10 % |
| 06A208a | Summary tasks with logic | WBS summary activities with a link | X = 0 |
| 06A209a | Hard constraints | Mandatory Start / Finish / incomplete | 0 % |
| 06A210a | LOE with discrete successors | incomplete LOE driving non-LOE work / incomplete LOE | 0 % |
| 06A211a | High total float | > 44 wd / incomplete non-LOE (DECM samples these for rationale) | info |
| 06A212a | Out of sequence | FS (S.AS\|S.FS) < P.FF, SS (S.AS\|S.FS) < P.FS, FF (S.AF\|S.FF) < P.FF, SF (S.AF\|S.FF) < P.FS; dates compared on the clock, links with no working time between them counted in the note | X = 0 |
| 06A401a | Critical path test | longest path, +600 wd moves the finish | pass |
| 06A501a | Missing baseline dates | without baseline start or finish / all (summaries excluded) | ≤ 5 % |
| 06A504a | Actual start changed | differs, by calendar day, from the latest update at least 28 days older (`status_period_days`) / with an actual start in that earlier update | ≤ 10 % |
| 06A504b | Actual finish changed | the same on the actual finish / with an actual finish in that earlier update | ≤ 10 % |
| 06A505a | In progress, wrong actual dates | without an actual start, or with an actual finish / % complete above 0 and below 100 | ≤ 5 % |
| 06A505b | Complete without actual finish | 100 % or status complete, no actual finish / with that completion | ≤ 5 % |
| 06A506a | Actual dates after the status date | actual start or finish after the data date / with an actual start | ≤ 5 % |
| 06A506b | Forecast on or before the status date | incomplete with a forecast start (not started) or finish on or before the data date | X = 0 |
| 06A506c | Riding the status date | not started: forecast start within 3 wd of the data date in both this update and the latest one at least 28 days older; started in both, actual start on or before the earlier data date: remaining duration within ± 2 wd; a forecast before its data date is not counted / incomplete tasks and milestones of this update | ≤ 1 % |

Not included: 06A301a (vertical traceability), 06I101b (schedule margin), 06I201a
(schedule visibility tasks): they need a summary schedule or your coding convention.

**Status date vs data date.** The DECM status date is P6's data date (IPMR DID
DI-MGMT-81861 §3.7.1.3.5.13: "The progress line is the date on which the schedule is statused,
also known as "time-now," "data date," or "status date.""; 06A506c assumption 2: "If the Status
Date does not match the Period End Date, use the IMS Status Date"). Each sheet's comparator applies
to it as written: 06A506a flags an actual "after status date" (> data date, an actual on the data
date is valid); 06A506b flags a forecast "on or before the status date" (<= data date, block 6 and
"v8.0 Updated to include on or before status date 5, 6, 10"), so a not-started activity whose
remaining start is the data date, as P6 schedules it, is flagged. P6's own check keeps "earlier
than the data date" (101248); the `invalid_dates` rule of your own standard exposes the choice as
`include_data_date`.
`UNRESOLVED`: in v8.0, 06A506b block 10 step 2 reads "on or before" for the start and step 3 still
reads "forecast finish dates before the status date" and 06A506c (no change in v8.0) treats invalid
forecasts as "(i.e., < Status Date)", as do PAM 200.1 §4.9 ("the forecast date should be on or
after 8/1/09") and the IPMR DID ("shall not be earlier than the status date"). Block 6 is applied;
a DCMA text (the DECM v8.0 workbook or the 08/21/2025 change note) would settle it.

## DCMA 14-Point (legacy)

Authority: DCMA-EA PAM 200.1, *DCMA Earned Value Management System Program Analysis
Pamphlet* (Oct 2012), section 4 (points 1-14, populations in 4.0), CPLI in 3.1.2.3 and BEI in
3.1.2.4. Copy read: [DCMA-PAM-200-1.pdf](https://mail.mosaicprojects.com.au/PDF-Gen/DCMA-PAM-200-1.pdf).
Each metric's `source` in `dcma.toml` cites its section. Sources in order of authority: PAM 200.1
([DCMA-PAM-200-1.pdf](https://www.dcma.mil/Portals/31/Documents/Policy/DCMA-PAM-200-1.pdf)), then
GAO-16-89G ([gao-16-89g.pdf](https://www.gao.gov/assets/gao-16-89g.pdf)), then Deltek Acumen
([metric descriptions](https://help.deltek.com/product/acumen/8.7/ga/DCMA%2014%20Point%20Assessment%20Metric%20Descriptions.html));
Ten Six, ScheduleReader and Mosaic only illustrate. Inputs are weekly XERs, so there is
no detail planning period (DCMA-08: every baseline start qualifies).

| # | Metric | Counts | Target |
|---|---|---|---|
| 1 | Logic | open ends of incomplete non-milestone tasks | ≤ 5 % |
| 2 | Leads | negative lags | 0 |
| 3 | Lags | positive lags | ≤ 5 % |
| 4 | Relationship types | FS share | ≥ 90 % |
| 5 | Hard constraints | MSO, MFO, SNLT, FNLT, mandatory | ≤ 5 % |
| 6 | High float | > 44 wd; a task without a float stays in the base, counted in the note | ≤ 5 % |
| 7 | Negative float | < 0; a task without a float stays in the base, counted in the note | 0 |
| 8 | High duration | baseline duration > 44 wd; a task without one stays in the base, counted in the note; n/a without a baseline or when no open task has one | ≤ 5 % |
| 9 | Invalid dates | incomplete tasks (§4.0, §4.9): forecast before / actual after the data date, by calendar day (`date_grain = "day"`; P6 compares timestamps); a blank forecast date is not judged, counted in the note | 0 |
| 10 | Resources | duration but no hours, units or cost; n/a when the project has no assignment and no budgeted labour hours | 0 % |
| 11 | Missed tasks | due by the data date (baseline finish, by calendar day); missed when finished, or forecast to finish, on a later calendar date or with a Finish Variance > 0 in working time (PAM's two criteria, "or"); a due task without a finish date is not judged, counted in the note | ≤ 5 % |
| 12 | Critical path test | +600 wd on the first open activity of the longest path moves the finish as much | pass |
| 13 | CPLI | (CPL + TF) / CPL, in working days of the project calendar; with a Must Finish By, CPL to the last open task and TF its late finish minus its finish; without one, CPL and TF both on the open finish milestone ending last, TF being its margin to its baseline finish, its constraints named in the note and not read (with a Must Finish By, n/a when the driver has no float; without one, n/a without a baseline, an open finish milestone or its baseline finish) | ≥ 0.95 |
| 14 | BEI | completed (actual finish ≤ data date) / due (baseline finish ≤ data date), both by calendar day (PAM steps 2 and 5 use the same bound); tasks with no original duration out (PAM step 1) | ≥ 0.95 |

**Milestones and zero durations.** UNRESOLVED: a milestone is the P6 activity type; an activity of another
type with no original duration stays in the population of §4.0. Only §3.1.2.4 step 1 ("zero duration tasks
(milestones)", DCMA-14) and §4.10 ("tasks with durations greater than zero", DCMA-10) name the duration, and
those two checks leave such an activity out. Step 1 equates the two, and in MS Project, which the pamphlet
describes, a milestone is a zero duration task: read that way, §4.0 would remove it from every check.

**Logic and level of effort.** UNRESOLVED: §4.1 does not say whether a link to or from a level of effort is
the logic of a task. DCMA-01 counts it, as predecessor and as successor.

**Hit Task Percentage.** §3.1.2.4 compares the BEI with the Hit Task Percentage (tasks finished on or before
their baseline date). xerscope does not compute it: it is not one of the 14 points of section 4, and DCMA-11
(missed tasks) is the nearest figure.

**Dates.** The pamphlet reasons in dates ("on or before 8/1/09, not after 8/1/09", §4.9): DCMA-09 and
DCMA-11 compare the status date by calendar day, and DCMA-14 reads both its due and its completed
tasks so (`date_grain = "day"` in `dcma.toml`). P6 keeps the timestamp (an actual at 12:00 is after a
data date at 08:00), which is the rule default and what
`p6.toml` uses. A missing total float (DCMA-06, 07, 13, DECM 06A211a) is never read as 0: the task stays in the
population with a note, and the CPLI is n/a.

**DCMA-10.** PAM §4.10 applies "If the contractor does resource load their schedule": a project with no
`TASKRSRC` row (for its `proj_id`) and no budgeted labour hours on its tasks (`target_work_qty`) is
n/a; expenses alone do not load it. Hours on tasks without any assignment still fail, with a note
to check the export. A task is loaded when an assignment or an expense carries units or a cost, or the task
holds units of its own beside such a row: a row at 0 does not count, where P6-11 counts it ("regardless of whether
any costs have been assigned", Oracle). A table without any quantity or cost column counts its rows, with a note.
Unresolved: a material quantity without cost counts, and so does any of planned, actual or remaining amounts.
An anonymised copy has its costs set to 0, so a task loaded by cost alone reads as not loaded in it. The PAM asks that all tasks with a duration carry dollars or hours and states no percentage:
0 %. Population as PAM.

**DCMA-12.** n/a, as 06A401a, when the only open activities are milestones and level of effort: PAM
§4.12 fails a slip that was introduced and did not arrive, and none can be introduced. Method: the first open activity of the longest path is lengthened by 600 wd, and the
finish must move by as much (PAM §4.12 names no task, its slip is "introduced into the schedule"; the first open task and the lengthening are xerscope's choice). The
delayed activity ignores its expected finish, which would otherwise fix its early finish and absorb the
slip. The move is read in working days of the delayed activity's calendar and, because the downstream path
may run on calendars with other non-working days, also in calendar days against the delayed activity's own
finish: the test passes when either reading reaches the delay, the calendar-day one only when the delayed
activity's own finish moved (a date that holds it in place leaves both moves at zero) and no expected finish
cut remaining duration on the longest path (a weekend would make up for the cut in calendar days). It also passes when only
part of the slip arrives and nothing stopped the rest: the end points that finish the plain schedule moved and no
expected finish downstream gave up remaining duration. That second way is xerscope's reading of the PAM's
"assuming zero float"; the code asks for no minimum part. The note
gives both readings. When a Finish On, Finish On or After or Mandatory Finish date sets the delayed activity's
own finish, the note says how many of the 600 wd that date absorbed, in place of a calendar reading, and Schedule
health leads to the activity in Trace Logic; the verdict is read as above (hand case:
a week off in the delayed activity's calendar between its finish and the project's reads +595 wd for a
+600 delay that fully reached the finish). The other activities keep their expected finishes, so an expected finish downstream absorbs the slip (its activity's
remaining duration is cut; once pushed past that date it is 0 on work without assignment in a file exported
before P6 26, and the stored remaining otherwise, assigned work included; a later FF / SF bound that takes
over from the date also leaves the stored remaining; a shortening of resource-dependent work, which lasts what
its assignments give, is not measured): the test
fails and names it with the working days absorbed, as it names a mandatory date. The pamphlet's second criterion, "completion date shows
negative total float", adds no pass: with a Must Finish By the float of the end is `MFB - EF_end`,
which falls by exactly what the finish moves (+16 h to -64 h for a +80 h slip), and a Mandatory Finish
on the end keeps its float at 0 and fails both readings.

**DCMA-13.** CPL and TF are in working days of the project calendar (PAM and Acumen say days without
naming a calendar). With a Must Finish By, TF is "late finish minus early finish" (§3.1.2.3) read from the stored
dates, so it may differ from the float P6 shows when P6 computes total float as start float or the smaller of the
two; without a stored late finish, the stored float over the project's hours per day. Without a Must Finish By, the open finish milestone ending last is the measured milestone
(PAM §3.1.2.3, "until the next program milestone that is being measured"): CPL runs to its forecast finish and
TF is its margin to its baseline finish (project calendar, negative when late); a task
finishing after that milestone does not lengthen the CPL; n/a without a baseline, without an open finish
milestone, or when that milestone has no baseline finish. With a Must Finish By, n/a when the finish driver
has no float (a missing float is not 0). Both branches read the stored finish, the date P6 shows and the one
the milestone is chosen on; a stored finish the CPM would move is INT-01's finding.
Reported for review (status info, value 1.00, note "by construction") when the baseline is the planned dates of the file (`Baseline.is_planned`, target_* dates): P6 Professional 26
help, Dates columns (Oracle 47222) says the Planned Finish is calculated by the project scheduler and not changed
by it once the activity has started, so the planned finish of a not-started milestone follows its early finish
after scheduling and the margin is 0 by construction. A baseline file (or update) keeps the margin.

Differences with xerlock's published result on its sample schedule (the pamphlet wins;
`tests/reference/expected.py`, `tests/test_reference.py`): DCMA-01 0 (xerlock 2: SS-only
dangling finishes, finish milestone exempted), DCMA-04 23/25 (xerlock 25/27: links into
milestones counted), DCMA-05 1 (xerlock 2: a milestone counted), DCMA-11 3 (xerlock 4: a
milestone counted), DCMA-13 1.00 reported for review, not judged (xerlock 1.0 as a result: the file
has no Must Finish By date and is measured against its planned dates, so the margin is 0 by
construction). The other stated values, the critical path test (MEP-020, +600 wd; the
600 is xerscope's choice; the pamphlet and DECM 06A401a give none) and CPL (1080 h) reproduce.

## Integrity

Integrity answers one question before any other standard is read: are the dates in this file the ones
P6 would produce from its own logic? INT-01 and INT-03 recalculate the schedule and compare; INT-02 and
INT-04..08 reproduce the warnings, errors and exceptions of the P6 scheduling log (P6 EPPM 26 help,
[Schedule Project Log](https://docs.oracle.com/cd/G48897_01/p6help/en/99374.htm), written at each F9 with
"Log to file"). A failure means: reschedule in P6 (F9) and read its log, or a P6 rule xerscope does not
reproduce yet. The Schedule health page prints this text above the results.

| ID | Check | Log section | Source | Target |
|---|---|---|---|---|
| INT-01 | stored early/late dates and total float = a P6-exact recalculation; the note gives the latest early finish stored and recalculated, and the activities with external dates | Scheduling Results: "Latest Early Finish Date"; Exceptions: "Activities with external dates" | [99351](https://docs.oracle.com/cd/G48897_01/p6help/en/99351.htm), [99352](https://docs.oracle.com/cd/G48897_01/p6help/en/99352.htm) | <= 0% |
| INT-02 | started activities whose FS predecessor is not complete or SS predecessor not started at the data date (same reading as P6-15; FF and SF not listed) | Warnings: "Out of sequence activities" | [99350](https://docs.oracle.com/cd/G48897_01/p6help/en/99350.htm); link types calibrated on a P6 Check Schedule report | info |
| INT-03 | stored resource-assignment remaining dates = the recalculation | none (xerscope) | `analysis/schedule/cpm/` | <= 0% |
| INT-04 | activities on a relationship loop (not those downstream of it) | Errors: "Activities that have invalid relationship loops" | [99374](https://docs.oracle.com/cd/G48897_01/p6help/en/99374.htm) | <= 0 |
| INT-05 | activities with no predecessor or no successor, unfiltered (P6-01 applies the Check Schedule exclusions) | Warnings: "Activities without predecessors", "Activities without successors" | [99350](https://docs.oracle.com/cd/G48897_01/p6help/en/99350.htm) | info |
| INT-06 | activities with an actual start or finish after the data date, unfiltered (P6-10b / 06A506a apply exclusions) | Warnings: "Activities with actual date later than data date" | [99350](https://docs.oracle.com/cd/G48897_01/p6help/en/99350.htm) | <= 0 |
| INT-07 | open, non-LOE activities whose recalculated early start or finish is on the wrong side of a constraint date. Unconfirmed against a P6 log | Exceptions: "Activities with unsatisfied constraints" | [99352](https://docs.oracle.com/cd/G48897_01/p6help/en/99352.htm) | info |
| INT-08 | relationships whose successor starts (FS, SS) or finishes (FF, SF) before the predecessor finishes (FS, FF) or starts (SS, SF); the successor end is a recalculated date (an actual one is out-of-sequence progress, listed by the log under its own warning, P6 Professional 26.8 log), the predecessor at its actual date else its recalculated early date; lag not applied, leads not evaluated | Exceptions: "Activities with unsatisfied relationships" | [99352](https://docs.oracle.com/cd/G48897_01/p6help/en/99352.htm) | info |

INT-07 and INT-08 stay at info until more P6 logs confirm the reading: the 26.8 log of the synthetic project CHECKSCHED (`tests/test_p6_checksched.py`) lists none of either, as xerscope does.

## Your own standard

```bash
uv run xerscope standards --template my-standard.toml   # the template: every parameterised rule, with an example
uv run xerscope standards --rules                        # every rule: unit, defaults, docstring
uv run xerscope check exports/ --standard my-standard.toml --baseline BL.xer
uv run xerscope app --data exports/ --standards folder-with-my-toml/
```

A wrong rule, parameter name or value (choice, number, flag, list of names), population
keyword, unit or target, a `constraints` metric that names no constraint type, an unknown key in a `[[metric]]` table or a duplicate `id` is rejected on load with the exact
name, so a typo cannot silently change a result. A unit other than the rule's is accepted only
between `%` and `count`. The shape of the file is checked first, with the same kind of message
(`my-standard.toml: metric #3 (ACME-03): ...`): `[[metric]]` must be an array of tables,
`params` a table, `[standard]` a table with an `id` and a `name`, `id`, `name`, `rule` and the
optional text keys (`description`, `unit`, `target`, `source`, `group`, `item`) strings; an `id` holds letters, digits, `.`, `_` and `-` only
(it names the `--flagged` files); a numeric parameter is finite (`nan` and `inf` would turn
every comparison into a silent pass); a `slip_days` or `status_period_days` of 0 or less, a status period too long to
subtract from a date, a negative `limit_days`, `limit_hours`, `riding_window_wd`, `remaining_tolerance_wd` or
`tolerance_hours`, and a `value_max` without `op = "between"` are refused too (the Audit page says so as well);
`target = "pass"` goes with a `pass/fail` rule and only
there, which takes no numeric target (`"info"` reports without judging); a TOML nested thousands of levels deep is refused as
"too deeply nested", and a file without any `[[metric]]` as "no [[metric]] defined". Other keys of
`[standard]` and of the top level are not checked. Every load error is a `ValueError` naming the file: the Schedule health page
shows it in its "Use your own standard" box, the CLI prints `xerscope: <message>` and exits 2. `group`
(optional) gives a section title; `item` (optional) ties several metrics to one criterion of
your source, scored as one ([formulas.md](formulas.md) §1.6). The formula behind every metric is in
[formulas.md](formulas.md).

Some rules and parameters exist for a company standard alone, no built-in standard uses them:
`on_data_date` (start or finish on the data date), `float` with `op = "between"`, `missing_logic`
with `single_project_start` / `single_project_finish`, `relationship_type` with `zero_lag` and
`listed`, `lag` with `unit = "project_pct"` (a share of the project's working hours), `no_resource` with `kind = "labour_units"`. Their formulas and the test of each are in
[formulas.md](formulas.md) §2.5; the source is the maintainer's reading of the requirement, named in
each docstring.

A standard read from the `--standards` folder (`XERSCOPE_STANDARDS`) or uploaded on the Schedule
health page is listed on the Schedule health and Audit pages and gets its score card on the Overview,
like the built-in ones. An upload whose `id` is a built-in one (`P6`, `DCMA`, `DECM`, `INTEGRITY`) is
refused; a file of the folder with such an `id` replaces the built-in standard, and the page says so.
A standard holds 64 checks at most, 200 characters a name and 4000 a description or a source; one uploaded
standard is kept at a time, the next one takes its place.

To try a target or a threshold before writing it down, open the check on the Audit page:
it re-runs the check with the values set there, shows the sets behind the count, and gives
the `[[metric]]` table to paste here.

## Out of scope for now (research notes, Oct 2026)

| Standard | Current version | Note |
|---|---|---|
| DCMA DECM, other guidelines | v8.0 | EVMS cost data an XER does not carry |
| GAO Schedule Assessment Guide | GAO-16-89G, Dec 2015 | ten qualitative best practices. Best Practice 9 ("Total float should be examined and compared to the last period's schedule to identify trends") and Best Practice 7 (the float consumed in a period) were read and are not implemented: the guide gives no formula for the float lost between two updates, and a search of peer-reviewed journals (December 2026) found none; a formula of xerscope's own would not stand before a client who challenges it |
| GAO Cost Estimating and Assessment Guide | GAO-20-195G, Mar 2020 | the data anomalies of chapter 19 are listed on the Earned value page (docs/formulas.md §3), not a check |
| NDIA PASEG | v6.1, 3 Sep 2026 | guidance and GASP principles. Its Total Float Consumption Index (10.4.6, pp. 180-182, the same text since v5.0: (project actual duration + critical path total float) / project actual duration, then carried over the planned duration to a predicted finish) was read and is not implemented: it sets the float against the time elapsed, where the index xerscope computes, DCMA's CPLI (DCMA-13, [formulas.md](formulas.md) 2.6), sets it against the critical path length left; neither the DCMA 14-Point nor the DECM metrics of `standards/decm.toml` hold it. Its v5.0 10.4.9 to 10.4.11 describe Earned Schedule ([formulas.md](formulas.md) 3) |

## Forensic reading (not a check)

| Source | Version | Used for |
|---|---|---|
| AACE RP 29R-03, Forensic Schedule Analysis | rev. April 25, 2011 (the current revision in AACE's catalog, Nov 2026; a draft update was posted for member comment in 2023 and is not published) | MIP 3.4 "Observational / Dynamic / Contemporaneous Split", 3.4.K.4 (bifurcation, the progress-only half-step update): the reading of each week, `analysis/updates/forensics/`, Delay analysis page ([formulas.md](formulas.md) 5.1). 3.4.K.4.b defines the progress data, 3.4.K.4 the non-progress revisions, 3.4.K.4.f and 3.4.E.13/E.16 the sums, 3.4.K.4.g the period check. Source validation SVP 2.1 (baseline) and 2.3 (updates) are the analyst's; the checks of the other standards serve them. 3.4.E.9 and SVP 2.3.B.6: the longest path of each update and what entered or left it, `analysis/updates/longest_path.py` ([formulas.md](formulas.md) 5.2). Not implemented: 3.4.E.5 interim milestones, 3.4.G near-critical set, 4.2 concurrency, 4.3 float ownership, 4.4 mitigation; MIP 3.7 (TIA) |
| AACE RP 52R-06, Prospective Time Impact Analysis | May 4, 2017 | not implemented; the source for a TIA later |
| Ballard and Tommelein, "2020 Current Process Benchmark for the Last Planner System of Project Planning and Control", Lean Construction Journal, 2021, pp. 53-155 | — | lookahead planning as where work is made ready: the split of a week's revisions within and beyond the lookahead ([formulas.md](formulas.md) 5.1). The split and its 6-week default are xerscope's; the benchmark's text was not read beyond its summary |
| El Samad, Hamzeh and Emdanat, "Last Planner System: the need for new metrics", IGLC 25, 2017, doi 10.24928/2017/0218 | pp. 637-644 | PPC assumes all activities are of equal importance: the commitments on the longest path ([formulas.md](formulas.md) 5.2). Its review gives PRCO (Emdanat and Azambuja 2016, not read), a kin measure over critical activities. A conference paper |
| SCL Delay and Disruption Protocol | 2nd ed., February 2017 (supersedes the 1st ed. and Rider 1) | 11.5 table of the six methods; 11.6(c) time slice windows analysis: the contemporaneous critical path and the critical delay of each time slice, read after the fact; it does not split progress from revisions, the half-step does. Core Principles 15 (mitigation) and 16 (acceleration) are why the slip and the replanning are shown apart; 8 (float) and 10 (concurrent delay, 10.3 true concurrency) are not modelled |

## Sources

- [Oracle P6 Professional 24 User Guide: Check Schedule](https://docs.oracle.com/cd/F88968_01/English/User_Guides/p6_pro_user/101393.htm)
- [Oracle P6 Professional 24 client help 101248: Check Schedule dialog box](https://docs.oracle.com/cd/F88968_01/client_help/en_US/101248.htm)
  (the source of the P6 populations)
- [Oracle P6 Professional 24: Schedule Options, General tab](https://docs.oracle.com/cd/F88968_01/client_help/en_US/general_tab_-_schedule_options_dialog_box.htm)
- [Oracle P6 help: Report tab of the Check Schedule dialog (section index)](https://docs.oracle.com/cd/G18294_01/p6help/en/101231.htm)
- [Oracle P6 help: Logic section](https://docs.oracle.com/cd/G18294_01/p6help/en/46291.htm),
  [Long lags](https://docs.oracle.com/cd/G18294_01/p6help/en/46288.htm),
  [Hard constraints](https://docs.oracle.com/cd/G18294_01/p6help/en/46286.htm),
  [Large durations](https://docs.oracle.com/cd/G18294_01/p6help/en/46282.htm),
  [BEI](https://docs.oracle.com/cd/G18294_01/p6help/en/46277.htm)
- [Oracle P6 help: About activity types](https://docs.oracle.com/cd/G18294_01/p6help/en/43407.htm)
- [Oracle P6 EPPM user guide: early and late dates, resource-dependent activities](https://docs.oracle.com/cd/F37125_01/English/User_Guides/p6_eppm_user/98346.htm)
- [Oracle P6 Professional: Earned Value admin preferences](https://docs.oracle.com/cd/F37128_01/client_help/en_US/earned_value_tab_-_admin_preferences_dialog_box.htm)
- [DECM v8.0 sheets index (SSI): schedule test specifications](https://ssitools.com/helpandsuport/DECM/help/ssi_decm_schedule_tests.htm):
  [06A204b](https://ssitools.com/helpandsuport/DECM/06A204b.pdf),
  [06A205a](https://ssitools.com/helpandsuport/DECM/06A205a.pdf),
  [06A209a](https://ssitools.com/helpandsuport/DECM/06A209a.pdf),
  [06A211a](https://ssitools.com/helpandsuport/DECM/06A211a.pdf),
  [06A212a](https://ssitools.com/helpandsuport/DECM/06A212a.pdf),
  [06A504a](https://ssitools.com/helpandsuport/DECM/06A504a.pdf),
  [06A506b](https://ssitools.com/helpandsuport/DECM/06A506b.pdf),
  [06A506c](https://ssitools.com/helpandsuport/DECM/06A506c.pdf)
- [DCMA EVMS Center](https://www.dcma.mil/HQ/EVMS/)
- [DCMA-EA PAM 200.1 (Oct 2012)](https://mail.mosaicprojects.com.au/PDF-Gen/DCMA-PAM-200-1.pdf)
- [Ten Six: options for scheduling progressed activities in P6](https://tensix.com/options-for-scheduling-progressed-activities-in-p6/)
- [Ten Six: using the P6 Check Schedule tool](https://tensix.com/using-the-p6-check-schedule-tool/)
- [Deltek Acumen: DCMA 14-Point Assessment metric descriptions](https://help.deltek.com/Product/Acumen/8.11/GA/DCMA%2014%20Point%20Assessment%20Metric%20Descriptions.html)
- [GAO-16-89G Schedule Assessment Guide](https://www.gao.gov/products/gao-16-89g)
- [Ballesteros-Pérez et al., "Earned Schedule min-max: Two new EVM metrics for monitoring and controlling projects", Automation in Construction 103 (2019) 279-290](https://doi.org/10.1016/j.autcon.2019.03.016)
  (the Earned Schedule min and max of the Earned value page, [formulas.md](formulas.md) 3.1; not a check)
- [NDIA PASEG v6.1](https://www.humphreys-assoc.com/?p=13023)
- [Lipke, "Earned Schedule - Ten Years After", PM World Journal, January 2014](https://www.earnedschedule.com/Docs/Lipke%20Earned%20Schedule%20-%20Ten%20Years%20After.pdf)
  and ["Examination of the Threshold for the To Complete Indexes", The Measurable News 2016.01](https://www.earnedschedule.com/Docs/MN-Examination%20of%20Threshold%20for%20To%20Complete%20Indexes.pdf)
  (the TSPI band of the Earned value page; not a check)
- [xerlock (reference results)](https://github.com/joaompfp/xerlock)
- **R1**: a P6 Professional Check Schedule report on a real schedule, with the matching XER.
  Confidential: kept by the maintainer outside the repository; the repository cites it by
  this label only, never its figures, dates or names. The tests rebuild each behaviour it
  settled by hand (`tests/test_p6_check_schedule.py`).
