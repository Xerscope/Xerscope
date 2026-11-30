# Persisted archive and assigned baselines: proposal

Status: proposed, not applied. Decision pending with the maintainer; once agreed, each decision is recorded as an ADR in docs/adr/ and the records it replaces name their successor.

Checked against `cafef04`. Scope: where the parsed updates live between two sessions, how a series of many projects is read, and where the baseline of an update is decided. No change to the parser, the model, the CPM engine, a check or a formula: no computed value moves.

## Problem

1. **Memory grows with sessions x updates.** Every session parses its files and holds them. Measured on a synthetic 43 MB export (97,121 activities): 0.95 GB at the peak of parsing, about 0.75 GB held per further file (docs/deploy.md §7), plus the raw bytes kept in session state (docs/backlog.md). Six updates and two workers need 6.7 GB for one visitor; the memo is per session, never process-wide (ADR-0017), so a second visitor on the same files pays again.
2. **Every session parses again.** Nothing parsed is kept: the same export is read on every visit, by every visitor.
3. **One project per series.** `SnapshotStore` holds one snapshot per data date and reads one project per file (ADR-0006). The expected use is updates x projects, with a view across projects.
4. **The baseline is a session's choice.** The window's choice, the fallback and the answer to an undecided update (`bl_undecided`) live in the session state (ADR-0018). They are lost when the session ends, and two visitors can read two values of one check on one update.
5. **No identity per visitor.** The remote stack authenticates one shared login (ADR-0025). Out of scope here, but the archive must not prevent rights per project later: every stored row is keyed by project.

What is not a problem: the engine. The parser's load contract (ADR-0002), the CPM (ADR-0007) and the checks (ADR-0009) are the validated part and stay as they are.

## Options

| Option | What it does | Cost | Limit |
|---|---|---|---|
| **A. Lighter sessions** | Drop the raw bytes once parsed (backlog item), compact column types, a process-wide cache of parsed files | A few pull requests, no record superseded | Problems 2 (after a restart), 3 and 4 remain; a process-wide cache of schedules needs its own eviction rule |
| **B. An archive written once, read by the same app (recommended)** | `xerscope ingest` parses each export once and writes it under one root outside the repository and the image; a catalogue lists projects and updates; the baseline of each update is an assignment kept in the catalogue; the app reads the archive, one update in memory at a time | Supersedes ADR-0006, ADR-0017 (in part) and ADR-0018 (in part); rewrites one sentence of ADR-0024 and SECURITY.md; no new dependency | Streamlit stays the ceiling for many concurrent visitors (one process, state per session) |
| **C. B, then three processes** | Back office, read-only portal and calculation worker apart, on the same archive | A web dependency to justify, supersedes ADR-0016, a second service to deploy and scan | More parts for the maintainer to read and run; nothing measured yet says B is not enough |

## Proposed choice: option B

B answers problems 1 to 4 with the dependencies already declared (`pyarrow` for Parquet, `sqlite3` from the standard library). C is not refused: B is cut so that C would change how the archive is reached, not what it holds. CONTRIBUTING.md, "Simple over clever": no second service before a measurement asks for one.

Not used, and why: an ORM, an async server and a task queue library are refused by the project's rules; DuckDB would be a new dependency and `pyarrow` already reads a Parquet file by column and by row filter. It can be proposed later with a measurement.

### What is written

One root, `XERSCOPE_ARCHIVE`, outside the repository and the image, as the Ask lexicon is (ADR-0021):

```
<root>/catalogue.sqlite
<root>/raw/<sha256>.xer                            the export as received, never modified
<root>/updates/<project_key>/<data_date>/<frame>.parquet
<root>/updates/<project_key>/<data_date>/snapshot.json
```

- **The export stays the source.** Everything under `updates/` can be rebuilt from `raw/` by a later version of the reader; the catalogue records the version that wrote each update.
- **The frames of a `Snapshot`, as they are.** `tasks`, `relationships`, `wbs`, `calendars`, `assignments`, `expenses`, `external_tasks`, `external_links`, `code_values`, `task_codes`, `udf_fields`, `file_projects`. The Power BI tables (ADR-0022) are not enough: `HISTORY_COLS` leaves out `task_id`, `wbs_id` and the raw P6 values the CPM reads.
- **The rest in `snapshot.json`:** the scalar fields (`source`, `project_id`, `project_code`, `data_date`, `selected_by`...), `options`, `warnings`, `xer_tables`, `xer_columns`.
- **Calendars need a decision.** `model.py` drops `clndr_data` once parsed and keeps `work_calendars`. Either the blob is kept in the archive and parsed again on read (one code path, the parser's), or `WorkCalendar` gets a written form. The first is proposed: no second representation of a calendar.
- **Identity.** `project_key` is the archive's own key: `proj_id` changes on re-import and is unique inside one P6 database only. Activities stay keyed by `task_code` (ADR-0003). One file holding several projects gives one update per project read, each with its `selected_by`.

### The catalogue

Plain SQL on `sqlite3`, three tables to start:

| Table | One row per | Holds |
|---|---|---|
| `project` | project | `project_key`, name, P6 codes seen, standard and EV basis in force |
| `update` | (project, data date) | `sha256` of the export, reader version, status (`received`, `ingested`, `to review`, `published`), the load warnings count |
| `baseline_assignment` | decision | the update, the baseline named, its `kind` and `found_by`, who, when, why; never updated in place: a new decision is a new row |

Two exports of one project with the same data date are refused as today (`DuplicateDataDate`), at ingest instead of at load.

### Baselines: assigned centrally, changeable in the session

- The planning team assigns the baseline of each update in the Files and baseline window; Done writes a `baseline_assignment` row instead of session keys.
- An update whose baseline is undecided stays `to review` and takes no baseline until someone decides, as today (ADR-0018), but the decision is kept.
- **Every session opens on the assigned baseline.** A visitor can still choose another one in the window, for that session only. The context banner then says the page departs from the assigned baseline and names both; downloads repeat it. Nothing a session chooses is written to the catalogue unless the visitor holds the right to assign.
- `Baseline.kind`, `found_by` and `source` are unchanged: a `probable` baseline stays alerted as probable wherever it is read, assigned or not.
- Open question, to record, not to guess: an update whose `use_project_baseline_flag` is N is measured in P6 against each user's primary baseline, which the file does not carry (docs/architecture.md §5). A central assignment decides in the user's place; the explanation of every result that reads it must say so.

### Reading

- A series reads the catalogue and one summary row per update; the frames of an update are read when a page shows that update, and released when another is picked.
- Results that depend only on the update and the assigned configuration (the built-in standards, the changelog against the previous update) may be written at ingest and read by the pages. A result read from the archive equals the one computed in the session: the golden files prove it.
- A session that departs from the assignment (another baseline, an uploaded standard) computes as today, in its own memo.
- Without `XERSCOPE_ARCHIVE` the app behaves as today: a workstation reads its folder, nothing is written (ADR-0024 stays true for that use).

### Layers

One new layer, `archive` (the name `store` is taken by the weekly series): it imports `xer` and `config`, and `app` and `cli` import it. `LAYERS` in `tests/test_architecture.py` and the "Layer rules" of docs/architecture.md change in the same pull request.

## Data privacy

The archive holds real schedules at rest: activity names, project codes, resources, costs. This replaces "an uploaded XER is kept in the session's memory only and never written to disk" (ADR-0024, SECURITY.md) for a deployment that sets `XERSCOPE_ARCHIVE`. The rewritten promise, to agree before the first byte is persisted:

- **Where.** One root named by the operator, never under the repository, never in the image, never in a test. ADR-0014 is unchanged: tests build their files with `tests/xerkit.py` and write archives in a temporary folder.
- **Who writes.** The ingest service only, run without network like `lexicon-init`; the app mounts the root read-only except the catalogue's decisions.
- **Encryption.** Of the volume (an encrypted shared folder or disk), not of each file: the app holds no key and manages none.
- **Retention.** A command removes a project or an update from `raw/`, `updates/` and the catalogue, and says what it removed; the catalogue keeps no schedule text.
- **Logs.** A project is logged by `project_key`, an export by its digest: no activity name, project code or file name (the deployment's log rules, ADR-0025).
- **Downloads.** Unchanged: anonymised by default (ADR-0015), CSV neutralised (ADR-0023). A Parquet file of the archive is never offered for download: it keeps the raw text.

## Verification

| Step | Proof |
|---|---|
| Round trip | every frame and field of a `Snapshot` read from the archive equals the one built from the export, on the demo series and the pinned reference files; `tests/test_characterization.py` gives the same golden files from the archive |
| CPM | the P6 reference files identical to the minute from an archived update; no `FLOORS` entry lowered |
| Results written at ingest | equal to the session's, metric by metric; a changed assignment marks them stale and they are computed again |
| Ingest | the same export ingested twice changes nothing; a damaged export gives a `XerError` and no partial update (the load contract) |
| Memory | measured on the synthetic 43 MB export, before and after, and written in docs/deploy.md §7 |
| Deployment | `tests/test_docker.py` extended: the ingest service has no network, the app's mount is read-only, no schedule text in a log |

Not measured yet, and needed before the choice is final: the size of an archived update, the time to read one, and the memory held with one update loaded. The first pull request measures them.

## Pull requests

Each aims at 400 lines and is reviewable alone.

| # | Content | Behaviour for the user |
|---|---|---|
| 0 | The ADRs (archive, assigned baselines) and the rewritten promise in SECURITY.md | none |
| 1 | `archive`: write and read one `Snapshot`; the round-trip tests and the three measurements | none |
| 2 | The catalogue and `xerscope ingest`; refusal of a repeated data date | a new command |
| 3 | A series read from the archive, one update in memory at a time | faster opening, bounded memory, when `XERSCOPE_ARCHIVE` is set |
| 4 | Several projects in one archive: the project picker, the summary across projects | multi-project |
| 5 | `baseline_assignment`: the window writes and reads it; the session's departure shown in the banner | one official baseline per update |
| 6 | Results written at ingest, read by Overview and Schedule health | scores without waiting |
| 7 | `deploy/`: the ingest service, the mounts, docs/deploy.md | the remote stack uses the archive |

## Open questions for the maintainer

1. Calendars: keep `clndr_data` in the archive and parse on read (proposed), or give `WorkCalendar` a written form?
2. Who may assign a baseline before identities exist per visitor (problem 5)? Proposed until then: assignment through the CLI or a workstation, the remote app read-only.
3. Is `raw/` kept for ever, or for a stated period per project?
4. Does a session's departure from the assigned baseline stay allowed on the remote app, or on a workstation only?
