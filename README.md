# xerscope

[![tests](https://github.com/Xerscope/xerscope/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Xerscope/xerscope/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.13%20%7C%203.14-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)](LICENSE)

Weekly Primavera P6 schedule analysis, aligned on P6 Professional 24. Point it at a folder
of weekly `.xer` exports and a baseline XER, and get the numbers a planning engineer would
read in P6, each traced to a formula, a population and a source:

- **Schedule health:** P6 Check Schedule, DCMA DECM v8.0, DCMA 14-Point, Integrity, or
  your own standard written in TOML.
- **P6-exact recalculation:** early / late dates, floats, longest path and resource
  assignments, compared with the dates stored in the file.
- **Weekly series:** changelog between updates, delay analysis (half-stepped update
  analysis, longest path of each update), earned value in labour hours with S-curve and
  Earned Schedule, milestone trend, PPC (finish and start commitments), Gantt with WBS
  explorer and a sentence field that sets its filters ("Ask the schedule", no model).
- **Export:** Power BI star schema (Parquet or CSV), anonymised XER extract.

## Contents

- [Quick start](#quick-start)
- [Command line](#command-line)
- [Web app](#web-app)
- [Definitions that matter](#definitions-that-matter)
- [Validation](#validation)
- [Deployment](#deployment)
- [Documentation](#documentation)
- [Roadmap](#roadmap)
- [Contributing](#contributing) · [Security](#security) · [Licence](#licence)

## Quick start

Requires [uv](https://docs.astral.sh/uv/) (it installs Python ≥ 3.11 if needed).

```bash
git clone https://github.com/Xerscope/xerscope && cd xerscope
uv sync --locked
uv run xerscope sample --out data/sample      # 8 demo weekly updates with planted findings
uv run xerscope app --data data/sample        # http://localhost:8501
```

Your own files: `uv run xerscope app --data ~/exports/project --baseline ~/exports/BL.xer`,
or upload them in the window the sidebar's Files line opens (nothing is read before Done).
The baseline, chosen in the same window, is the P6 Project Baseline each file holds or
names, a separate baseline file, any loaded update, the planned dates of each file, or none
(default: the baseline in each file when one is usable and `--baseline` names none, the
`--baseline` file when given, else the first update). Schedules stay on your machine: the
app listens on localhost, and an uploaded file is held in the session's memory, never
written to disk.

If the page keeps an older look after an update (another font, a Files line or a Files window
in a monospaced face), the running copy is old: `uv sync` then `uv run xerscope app` for a
checkout, `docker compose up -d --build` for the local image, and on a deployed stack pull
the new image before the rebuild (docs/deploy.md §7). Then reload the page with the cache
bypassed (Ctrl+Shift+R). Debug, block 12, shows what the running app read and from where.

Windows (PowerShell) is identical with `\` paths. Install uv once:
`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`.

### Docker

```bash
mkdir -p exports && cp ~/exports/project/*.xer exports/   # read-only in the container
docker compose up -d --build                               # http://localhost:8501
```

| Property | Value |
|---|---|
| Build | uv from `uv.lock`, CPython 3.14 managed by uv |
| Runtime | distroless `cc-debian13:nonroot`: no shell, no package manager, non-root |
| Network | listens on all interfaces inside the container; `compose.yaml` publishes it on `127.0.0.1` only. Publishing it wider is a deliberate change: put authentication in front |
| Hardening | read-only root filesystem, exports mounted read-only, all capabilities dropped, `no-new-privileges`, health check on `/_stcore/health` |

Any CLI command runs in the image:
`docker run --rm -v "$PWD/exports:/data:ro" xerscope check /data --standard P6`.

## Command line

| Command | Does |
|---|---|
| `app` | launch the web app on localhost (`--data`, `--baseline`, `--standards`, `--port`, default 8501, `--host`, default `localhost`) |
| `info` | one line per snapshot |
| `check` | run a standard and print the P6-style summary (`--standard`, `--baseline` / `--planned-baseline` / `--baseline-in-file`, `--out`, `--flagged DIR`, `--expect CSV`, `--fail-on none\|fail\|error`) |
| `standards` | list standards and rules (`--rules`), or write a template (`--template [FILE]`) |
| `recalc` | reschedule like P6 and compare with the stored dates (`--out`, `--report`, `--show N`) |
| `changelog` | every change between two files (`--out`) |
| `export` | Power BI tables (`--out`, default `export`; `--format parquet\|csv`) |
| `crosscheck` | compare with MPXJ, needs Java (`--cpm`: MPXJ's scheduler, the pinned build named by `XERSCOPE_MPXJ_CPM_JAR`, a warning without it; `--p6`: the P6 held-out corpus) |
| `pv-compare` | PV and EV labour units against a P6 Activities view saved as CSV (below) |
| `sample` | generate the demo series (`--out`, default `data/sample`; `--weeks`, default 8) |
| `ask-bench` | score the Gantt "Ask the schedule" parsers on sentences with known filters (`--cases`, `--self`, `--anonymize`, `--lexicon`) |
| `lexicon` | list or check the trade words the Ask field reads as one; `lexicon build FOLDER --out LEXICON` writes the exports' own variants (docs/deploy.md §10) |

`info`, `check`, `recalc`, `changelog`, `export` and `pv-compare` take `--project` (the
project short name) for a file that holds several projects. `uv run xerscope <command>
--help` lists every option.

Exit codes: `0` done, `1` a finding (`check --fail-on`, `check --expect`, a `crosscheck`
difference, a `lexicon` file that does not load), `2` input that cannot be used (a missing
path, a file cut short or damaged, an unknown standard), with one line on stderr. Two
commands stop with `1` and their reason instead: `ask-bench` given neither `--cases` nor
`--self`, and `lexicon build` when `generated/` or `suggested/` is missing, no export passes
its check, or the suggestions file is not TOML (on stdout). `lexicon build` without FOLDER or
`--out` prints its usage on stdout and returns `2`.

### Recalculate like P6

```bash
uv run xerscope recalc week42.xer --out recalc.csv
```

Reschedules the file the way P6 Professional 24 does, then compares every stored early /
late date, total and free float, and every resource assignment's remaining dates. It
honours:

- every calendar: work periods, holidays and exceptions;
- the four relationship types, with lags on the calendar the project names (successor by
  default);
- SS lag of a started predecessor: Early Start (expired lag subtracted) or Actual Start;
- the nine constraint types, primary and secondary;
- Retained Logic, Progress Override or Actual Dates, and expected finish;
- resource-dependent activities on their resources' calendars, driving assignments,
  assignment lag, duration = units / units per hour;
- ALAP, LOE, open ends, "must finish by", and the longest path.

A gap on your file means it was edited after the last F9, or it uses something not
modelled (leveling). `--report` groups the differences by activity shape, so one week's
differences point at one rule. `INT-01` and `INT-03` of the Integrity standard run the
same comparison in the app. Details and evidence: [docs/cpm.md](docs/cpm.md).

### Compare with P6's Check Schedule

```bash
uv run xerscope check week42.xer --standard P6 --baseline BL.xer --out xerscope-p6.csv
```

Prints the table of P6's Check Summary (check, target, actual %, found, total). In P6:
Tools › Check Schedule on the same file and baseline, then compare line by line.

### Compare planned and earned value with P6

```bash
uv run xerscope pv-compare week42.xer --baseline BL.xer --p6 activities.csv --out pv_compare
```

`activities.csv` is P6's Activities view saved as CSV (Activity ID, Planned Value Labor Units,
Earned Value Labor Units, Schedule % Complete; BL Project Labor Units and dates optional), same
data date and baseline as the file. Writes the five tables of Debug block 10 (totals by group,
gap by Schedule % band, candidate causes, by calendar, activities in gap) and prints the totals.
`--column pv_hr="PV Labor Units"` names a column the export spells otherwise.

**Baselines from a P6 XML export.** P6 Professional does not export a project's baselines in
XER, only in XML (File > Export > Primavera P6 XML, then tick them under Baselines to Export).
`--baseline export.xml` reads such a file: the baseline the update's file names
(PROJECT.sum_base_proj_id), else the file's Project Baseline, else the only one. In the app, load
it as the separate baseline file; with "Baseline in each file", each update whose file names a
baseline it does not export takes that baseline from the XML, so a series whose Project Baseline
changed over time is measured update by update.

**Baseline files in the folder.** On a server that reads a folder (locked or not), the window offers as
the separate baseline file the P6 XML exports next to the updates and every .xer or P6 XML file of a
`baselines` subfolder, which is never read for updates. A baseline restored and exported as its own XER
goes there, under the name of an update if need be (`baselines/2026-06-12.xer`); it is listed and named
by that place. Only a name of that list is taken: no path is typed. Measured against, an XER and a P6 XML
of the same plan give the same baseline; only a P6 XML can be looked in update by update, an XER of a
baseline carrying a new project id.

- **Checks:** the 17 of `standards/p6.toml`, in Oracle's groups: the 14 of the P6
  Professional 24 dialog help, plus out of sequence and dangling start / finish as a P6
  Professional report prints them; Invalid Progress Dates takes two lines (P6-10a before,
  P6-10b after the data date), as P6 Professional 26.8 prints it, so the summary has 18.
- **Targets:** the dialog's documented defaults (< 5 %; < 1 % for hard constraints, large
  float, negative float and the inaccuracy checks; FS > 90 %; BEI > 0.95 as a P6
  Professional report prints it), with < 2 % for out of sequence and 0 % for dangling
  start / finish. Copy `src/xerscope/standards/p6.toml` and set them to yours.
- **Validation:** `--flagged out/` writes the items found per check; `--expect report.csv`
  diffs the counts against the ones typed from P6's summary (exit 1 on a difference; exit 2 and
  one `xerscope: ...` line on stderr for a bad file or option).
- **Definitions:** each check cites the Oracle page or report it comes from. Differences
  with DCMA and DECM: [docs/standards.md](docs/standards.md). Formula and pinning test of
  every number: [docs/formulas.md](docs/formulas.md).

`--standard DECM`, `--standard DCMA` or `--standard my.toml` work the same way. Given
several files, `check` runs them as one series, so DECM's checks against the previous
update (actuals changed, riding the status date) work too.
`xerscope standards --template my.toml` writes a commented template for your own standard.

## Web app

| Page | What it shows |
|---|---|
| Overview | forecast finish, shift since the first update, tasks complete, critical tasks; score by standard (computed on request); forecast finish by update; the updates loaded; limits (what the files hold that xerscope reads differently from P6) |
| Gantt & WBS | "Ask the schedule": a sentence in English or French turned into the page's filters from the file's own words (a keyword grammar, no model); Gantt grouped by WBS as in P6: tree grid with roll-ups (% complete by hours, float) beside the timeline, WBS rows fold open and closed; a WBS picked in the list sets the KPIs and opens the Gantt on it; comparison outline (previous update, baseline, any file), logic links, LOE hidden by default, month / week timescale; the picked task's card (P6 properties, assignments, logic) and its history across updates |
| Schedule health | standard picker (P6, DECM, DCMA, Integrity, uploaded TOML), Check Summary, flagged items with the rule's definition, metric trend, CSV of every flagged item; counts typed from a P6 Check Schedule report compared line by line; your own standard |
| Audit | one check: the sets behind its count (counted, checked not counted, excluded), its calculation sheet (population, fields, sources, worked example; `src/xerscope/sheets/`), the check re-run with another target or threshold (this page only), the `[[metric]]` table to make it permanent |
| Changelog | any two files: headline counts, every change (filterable, CSV), weekly counts |
| Delay analysis | each week read step by step (AACE 29R-03 MIP 3.4, half-stepped update analysis): the finish before replanning and the week's slip, then what scope, durations, logic, constraints, calendars and options did to it; how the finish is held (last task, Must Finish By, Mandatory Finish); the series over every update; the longest path of each update and what entered it, was finished or was left while still open; the slip due to progress by value of a P6 activity code (discipline, contractor), with the overlap between values; the week's commitments on that path and their PPC; where the week's revisions fall, within the lookahead or beyond |
| Report | build the report of an update: pick, order and rename the sections, comment on them, download one HTML file that prints to PDF; layouts are TOML files ([docs/report.md](docs/report.md)) |
| Earned value | Earned Schedule (plan reached, time gap, SPI(t), pace and forecast finish over 4 weeks and over all updates, TSPI); PV, EV, AC, forecast S-curve (hours or % BAC); SPI (labor units; the cost SPI, P6 column, and the other cost figures behind the sidebar checkbox Costs, off by default), BEI (P6 / DCMA), EV/AC per update; Schedule %, Performance % and EV technique per activity |
| Milestone trend | MTA chart of the milestones and tasks picked, slippage in working days on each one's calendar |
| PPC & progress | PPC per week with target, the week's commitments and outcome (milestones listed apart), progress and earned hours by WBS and activity |
| Export for Power BI | `dim_snapshot`, `fact_activity`, `fact_relationship`, `fact_assignment` (Parquet or CSV); an anonymised XER extract of every loaded file and of the separate baseline file |
| Debug | what the app read and decided, file by file, in numbered blocks (scheduling options, expected finish, INT-01 / INT-03 differences, Check Schedule parameters, baseline and calendars, load warnings, costs, EV settings, XER tables, PV against a P6 export, project settings, app runtime, calendar detail, Ask vocabulary), and a diagnostic zip |

The pages are grouped as Schedule (Overview, Gantt & WBS), Analysis (Schedule health to PPC
& progress) and Data (Export for Power BI, Debug). The sidebar's *Anonymous exports* toggle,
on by default, gives every download (CSV, Power BI, Debug) new Task IDs and names, other text
emptied; the pages always show the files' own data.

Configuration (environment variables; `app --data`, `--baseline` and `--standards` set the
first three):

| Variable | Effect |
|---|---|
| `XERSCOPE_DATA` | folder of weekly `.xer` files listed at start (tick them in Files to read) |
| `XERSCOPE_BASELINE` | baseline `.xer`, or a P6 XML export holding the baselines |
| `XERSCOPE_STANDARDS` | folder of your own standard `.toml` files |
| `XERSCOPE_FOLDER_ROOT` | the folder a path typed in the Files window must lie under; default: `XERSCOPE_DATA`, else your home directory |
| `XERSCOPE_DATA_LOCKED` | `true`, `1` or `yes`: the files window offers no folder field and no `.xer` upload, only the files of `XERSCOPE_DATA` (a separate baseline file only when `XERSCOPE_BASELINE` names one or the folder holds baseline files, below); no Debug page (remote deployment) |
| `XERSCOPE_DEBUG_PAGE` | `1`: the Debug page even when the data is locked. It describes the server's reading of every file: leave it off on an open URL |
| `XERSCOPE_LOAD_WORKERS` | files read at once, in separate processes; default one per core, at most 2; `1` reads in the calling thread |
| `XERSCOPE_LEXICON` | the Ask field's lexicon folder (`curated/`, `generated/`, `suggested/`); none ships with the app (docs/deploy.md §10) |
| `XERSCOPE_SYNC_LOAD` | `1`: every file read, and the Overview scores computed, in the page run instead of a background thread (the tests) |

## Definitions that matter

- **Activity matching:** by Activity ID (`task_code`), never by `task_id`, which changes
  on re-import. One opt-in exception: *Link renumbered tasks by GUID* (Files window,
  Baseline, off by default) measures an update task that carries a baseline task's
  `TASK.guid` under a new Activity ID against that baseline task.
- **Data date:** `PROJECT.last_recalc_date`.
- **Forecast finish:** the latest activity finish (`scd_end_date` is often stale).
- **P6 options honoured:** critical definition, lag calendar, progressed-activity option,
  SS lag option, float type, expected finish, and % complete type (physical, duration or
  units).
- **Working time:** from each calendar's `clndr_data`, work periods and exceptions
  included. Durations, float shifts and slips are in working days; P6 checks compare
  hours, as P6 does.
- **Day units:** "wd" is working days, on the activity's calendar for an activity and on
  the project calendar for the project finish; calendar days are labelled "cal. d".
- **Labour hours:** from TASK (budgeted, actual and remaining labour units), falling back
  to labour and role assignments in TASKRSRC. Nonlabor units are kept apart.
- **Start / Finish:** as P6's columns: actual date, else the remaining early date (they
  differ from early dates after leveling), else planned.
- **PV:** baseline labour units × Schedule % Complete, linear in working time of each
  activity's calendar between its baseline start and finish, to the minute. Which
  baseline values and dates follows P6's Admin Preference "When calculating earned value
  from a baseline use" (*Earned value basis*, in the Baseline section of the Files
  window); default budgeted values with planned dates, as P6.
- **EV:** baseline labour units × Performance % Complete, by the WBS's EV technique
  (activity % complete, 0/100, 50/50, custom %). Activities not in the baseline earn
  nothing and are listed. AC is the actual hours; EAC = AC + remaining.
- **PPC commitments:** the starts and the finishes that update W-1 plans on or before W's
  data date, of activities not started (not finished) in W-1, kept when W's actual date is
  on or before that data date. Work already late at W-1 is committed too, unless *Include
  commitments late at W−1* is unchecked on the page. PPC Start and PPC Finish (Last
  Planner's PPC) = kept / committed of each kind, PPC W/W-1 over both; n/a, not 0, when
  nothing was due.
  Milestones (listed apart) and level of effort are left out. An activity deleted in W
  counts as scope change, not as a miss.
- **Start and finish variance:** per activity, its date in W-1 and W-2 minus its date in W,
  in working days of its calendar: negative = late; blank when a date is missing.

## Validation

Expected values come from someone other than xerscope wherever possible. Details and open
questions: [docs/cpm.md](docs/cpm.md#validation), [docs/backlog.md](docs/backlog.md).

| What | Against | Result |
|---|---|---|
| CPM: early / late dates, floats | P6 Professional 23.12.1 held-out corpus (cpp-cpm-engine, MIT: 360 synthetic schedules scheduled by P6, results read from its database), `tests/test_p6_heldout.py` | 99.9 % identical on task-dependent work without LOE (sets H1–H7), 99.7 % on all task-dependent work, 99.3 % on resource-dependent work (99.6 % of all 54,726 values; every set at 98.2 % or more); a floor per set, one pinned witness per rule |
| CPM, assignments, longest path | public P6 exports with stored dates (Hotel 6.0, Terminal 5.0, PV 25.12, XER-editor 20.12), `tests/test_cpm.py` | every value identical to the minute: 26,100 activity values, 9,360 assignment dates, 4,360 longest-path flags |
| CPM | MPXJ's PrimaveraScheduler, a second engine, `tests/test_crosscheck_mpxj.py` | identical on random networks and the demo outside the named open cases |
| Reading of the XER tables | MPXJ as an independent reader, `xerscope crosscheck` | identical on every reference file |
| P6 Check Schedule | a P6 Professional 26.8 report and F9 log on a synthetic project, `tests/test_p6_checksched.py`; Oracle's help, one quoted sentence per test (`tests/test_p6_check_schedule.py`); report R1 (a P6 Professional report on a real schedule, outside the repository) for P6-12, P6-13 and P6-15 to P6-17 | every line and list of the 26.8 report identical; populations rebuilt by hand in the tests |
| DECM, DCMA 14-Point, EV, PPC, changelog | hand-built schedules (`tests/xerkit.py`), xerlock's sample file with the pamphlet's DCMA counts (`tests/reference/expected.py`) | counted by hand; **no DECM output confirms the populations yet** |
| Invariants | 260 seeded random networks, `tests/test_cpm_properties.py` | links hold in both passes, float = LF − EF, constraints |
| Demo series | its planted findings | found in the week they appear; its dates are xerscope's own, checked by MPXJ |

What is **not** established: no public export comes from P6 Professional 24 (23.12 and
25.12 bracket it), no public file comes with a Check Schedule report, and
resource-dependent work is the largest CPM gap. Run `xerscope recalc` and
`xerscope check` next to P6 on your own files: a match there is the proof for your
schedules, and any gap names a rule to fix.

## Deployment

- **Local:** `xerscope app` or `docker compose up` (above); nothing leaves the machine.
- **Remote, nothing installed on the client:** `deploy/compose.yaml` publishes the app at
  `https://xerscope.<tailnet>.ts.net/<random>/` through Tailscale Funnel. Each reader signs
  in with their own passkey: Pocket ID holds the accounts on a second Funnel node, oauth2-proxy
  the sessions (8 h at most, 30 min idle), and Caddy asks it on every request after limiting
  each visitor to 300 requests a minute (`deploy/caddy/Dockerfile`: Caddy with the
  `caddy-ratelimit` module); every hop inside the stack is TLS (ADR-0031). tailscaled runs in
  userspace (no TUN device, route or DNS change), no port is published, and the app's
  container has no route to the internet. Seven settings are required, as environment
  variables in `deploy/.env` (template: `deploy/.env.example`, which also lists the optional
  ones: the images, the account the app runs as, its memory cap, files read at once, the Ask
  lexicon folder, the Debug page). The host pulls the images `ghcr.io/xerscope/xerscope`,
  `ghcr.io/xerscope/xerscope-caddy` and `ghcr.io/xerscope/xerscope-tailscale` (public packages,
  docs/deploy.md §2) built by
  `.github/workflows/image.yml` (a Docker Hub copy of each when configured, docs/deploy.md §8),
  `:latest` by default; pin a release and its digest with `XERSCOPE_IMAGE` and
  `XERSCOPE_CADDY_IMAGE` in `deploy/.env` (docs/deploy.md §7). A release is a
  git tag `v0.1.0` on `main`: the tag publishes `:0.1.0`, with SLSA provenance, an SBOM and a
  GitHub build attestation; `CHANGELOG.md` lists what each release carries.
  `tests/test_docker.py` and the CI job `deploy` pin those properties. The Ask field's
  lexicon is built from the exports on demand (`docker compose run --rm lexicon-init`,
  `xerscope lexicon build`, docs/deploy.md §10).

```bash
cd deploy && cp .env.example .env    # the keys, the two names, the two secret paths, the OIDC client id, the exports
sudo sh pki.sh 65532                  # the internal CA; secrets/, readers/, pocket-id-data/: docs/deploy.md §3
docker compose up -d
docker compose exec tailscale tailscale funnel status
```

Allow Funnel for the tag in the tailnet ACL
(`"nodeAttrs": [{"target": ["tag:xerscope"], "attr": ["funnel"]}]`). No email server is
needed: the admin enrols each reader with a one-time code sent by hand (docs/deploy.md §3).

Step by step on a Synology NAS (DSM 7.4, Container Manager), checks and troubleshooting:
[docs/deploy.md](docs/deploy.md).

## Documentation

| Document | Read it for |
|---|---|
| [docs/architecture.md](docs/architecture.md) | module by module: data flow, layers, where each P6 concept lives, the test files |
| [docs/cpm.md](docs/cpm.md) | the CPM engine: time axis, options, algorithm, validation, conventions no reference settles |
| [docs/standards.md](docs/standards.md) | the built-in standards, their sources, and where P6, DCMA and DECM count differently |
| [docs/formulas.md](docs/formulas.md) | the formula, population and pinning test of every number |
| [docs/report.md](docs/report.md) | the report: its parts, its layout file, how to add a section |
| [docs/deploy.md](docs/deploy.md) | the remote deployment on a NAS, the Gantt "Ask" field's lexicon |
| [docs/backlog.md](docs/backlog.md) | what is known to be wrong, unproven or missing |
| [docs/adr/](docs/adr/README.md) | architecture decision records |
| [docs/structure-proposal.md](docs/structure-proposal.md) | proposed, not applied: sub-packages and file splits of `src/xerscope` and `tests/`, with the pull request plan |
| [docs/quality-plan.md](docs/quality-plan.md) | the global audit's findings and the work items it set, one pull request each |
| [docs/refactor-front-plan.md](docs/refactor-front-plan.md) | the plan of the front refactoring (`app/`, `viz/`), package by package |
| [docs/refactor-front/](docs/refactor-front/executor-brief.md) | its working files: the brief of an executor or reviewer, the review findings, the redesign and security notes |

Also: [CONTRIBUTING.md](CONTRIBUTING.md) (setup, verification gate, conventions),
[CHANGELOG.md](CHANGELOG.md) (what each release carries), [SECURITY.md](SECURITY.md).

Source layout:

```
src/xerscope/
├── xer/            parser.py (bytes → tables of strings), validate.py (value checks, one per rule),
│                   model.py (P6 meaning, units, labour hours), calendar.py (working time, exact to
│                   the minute), pmxml.py + pmxml_scan.py (baselines from a P6 XML export)
├── store.py        snapshots → weekly history frames
├── analysis/       p6/ dcma/ decm/ integrity.py (one function per check), populations.py,
│                   rules.py (registry, parameterised rules for your own standard), standards.py,
│                   checks.py, explain.py, audit.py, baseline.py, baseline_resolution.py,
│                   cpm.py + resource_placement.py, longest_path.py, forensics.py, changelog.py,
│                   evm.py, progress.py, wbs.py, task_filters.py, query.py + ask/ (the Ask field)
├── standards/      p6, decm, dcma, integrity, custom-template (.toml)
├── sheets/         calculation sheets shown by Audit, one per check (P6/<id>.md: the P6 standard)
├── viz/            Plotly figures (S-curve, indices, MTA, PPC) and the WBS Gantt (HTML/JS/CSS)
├── app/            Streamlit: streamlit_app.py (navigation), views/ (one file per page), the
│                   Files window, sidebar, background reading, downloads
├── verify/         independent checks: P6 corpus, MPXJ scheduler and reader, difference shapes
├── crosscheck.py   one import for verify/
├── anonymize.py    anonymised copies of XER files and of the tables downloaded
├── csv_safe.py     CSV cells a spreadsheet would run as a formula, neutralised
├── config.py       tunable defaults no standard owns
├── export.py       Power BI star schema
├── sample.py       demo generator with planted findings
└── cli.py          command line
```

## Roadmap

| # | Feature | Where | Status |
|---|---|---|---|
| 1 | Sanity check: P6 Check Schedule (Pro 24), DCMA DECM v8.0, DCMA 14-Point, Integrity (P6-exact recalculation), your own standard (TOML) | Schedule health · `check` · `recalc` | done |
| 2 | Compare two XER: activities, durations, relationships, progress, dates, float, constraints, budgets, resource assignments | Changelog · `changelog` | done |
| 3 | Baseline: PV (BL labour units × Schedule % Complete, working time of each calendar) | Earned value | done |
| 4 | Snapshot vs baseline: EV, EV %, SPI, BEI (P6 and DCMA), S-curve, EAC, Earned Schedule | Earned value | done |
| 5 | Milestone trend analysis (forecast over reporting date) | Milestone trend | done |
| 6 | PPC (W-1 finish and start commitments vs W actual) + progress delta, by WBS | PPC & progress | done |
| 7 | Gantt & WBS explorer (roll-ups, summary bars, focus a node, task history across updates) | Gantt & WBS | done |
| 8 | Delay analysis: half-stepped update analysis (AACE 29R-03 MIP 3.4), longest path of each update | Delay analysis | done |
| 9 | "Ask the schedule": a sentence turned into the Gantt's filters, English or French, no model | Gantt & WBS · `ask-bench` · `lexicon` | done |
| 10 | Time impact analysis (TIA) | | next |

Known gaps and open questions of the features above are tracked in
[docs/backlog.md](docs/backlog.md).

## Contributing

Setup, the verification gate, conventions and the pull request checklist:
[CONTRIBUTING.md](CONTRIBUTING.md). In short:

```bash
uv sync --locked
uv run python tests/reference/fetch.py            # pinned third-party XERs (checksum-verified)
uv run python tests/reference/fetch_p6_heldout.py # P6 23.12 held-out corpus (pinned commit)
uv run pytest -rs                                 # corpus and MPXJ tests skip when their data is missing
uvx ruff@0.17.4 check src tests scripts && uvx ruff@0.17.4 format --check src tests scripts
```

No real schedule enters the repository, its issues or its pull requests: tests build their
files in code (`tests/xerkit.py`) or download pinned public ones.

## Security

The app binds localhost by default; both images run on a read-only root
filesystem as non-root, with every capability dropped; GitHub Actions are pinned by commit SHA; Dependabot proposes updates, and
`pip-audit`, `bandit`, Trivy, CodeQL and OpenSSF Scorecard run in CI. Report a vulnerability privately: [SECURITY.md](SECURITY.md).

## Licence

All rights reserved, no licence granted: see [LICENSE](LICENSE). Third-party components:
[NOTICE](NOTICE).
