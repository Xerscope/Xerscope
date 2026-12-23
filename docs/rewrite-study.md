# Rewrite study: a view across projects and a kept journal of movements

Status: **proposed, awaiting maintainer decision.** A study only: no code changes until the
maintainer decides. The decision it asks for is written as
[ADR-0032](adr/0032-archive-with-project-key-and-movement-journal.md) (Proposed).

Date: 2026-12-14. Checked against `origin/main` at `43d5c06`. It starts from the storage proposal
of December 2026 (a Parquet archive and a SQLite catalogue, its option B, not merged into `docs/`)
and adds two needs to it: reading several projects side by side, and keeping the movements between
weekly files. Every example below is synthetic (`P-0001`, `A1000`). None comes from a real schedule
(ADR-0014).

## 1. Problem

What the app cannot do today, with the code that sets the limit:

1. **One project per series, one series per session.** `SnapshotStore.__init__` (`store.py`)
   keeps a series whose project codes differ and only warns `project code differs across snapshots
   (renamed or other project)`. Nothing in it is keyed by project. Each file is read for one
   project: `xer/model.py:_select_project` and `_default_project` choose it, and
   `app/reading.py:read_update` reads the file again for a project picked in the window.
   `app/loading.py:load_series` puts the one store in `st.session_state["store"]`. A view of
   several projects across their updates (updates × projects) has no place to live: ADR-0006
   defines the series as "a series of weekly P6 updates of one project".
2. **Nothing is kept between sessions.** `app/session.py:_parse` keeps parsed files in the
   session state "never in a process-wide cache". `app/loading.py:_forget_previous_series` drops
   the memo and the baselines when the user picks other files, and `_keep_parsed` prunes the parse
   cache. ADR-0017 records the reason: "Each session's data and results stay in that session and
   go with it". The decisions of 2026-11-24 (caches and sessions) go further: a per-session LRU
   bounded in bytes, deselected files purged, the session removed 15 s after a disconnection, and
   an idle purge after 30 min (ASVS 5.0 14.2.2). So every visit parses every export again, and
   every visitor does it separately.
3. **The changelog is computed on demand between two files.**
   `analysis/changelog.py:changelog(old, new)` matches activities by `task_code` through
   `Snapshot.by_code` (`xer/model.py`, first row wins) and returns one row per change.
   `weekly_change_counts(store)` runs it again for each pair of consecutive updates.
   `app/views/changelog.py` caches it per session under `memo(("changelog", old_label,
   new_label), ..., baseline=False)`, and `cli.py:_cmd_changelog` compares two paths. Once a
   session ends, the movements are gone. An activity's history over twenty weeks means twenty
   files parsed and nineteen comparisons. An activity renumbered between two updates reads as
   deleted plus added (`analysis/progress.py:renumbered` docstring).
4. **P6 does not keep this history either.** The plan of 2026-12-09 says P6 keeps only the
   performance periods it stores ("Store Period Performance": past-period actuals per financial
   period). It keeps no field-level record of what moved between two updates. xerscope reads no
   period table: a search of `src/` for `TASKFIN` or `TRSRCFIN` finds nothing. This study did not
   read the Oracle help page behind that statement, so it stays an open question (§9, Q9).

What is not a problem: the engine. The parser and its load contract (ADR-0002), the model, the CPM
(ADR-0007) and the rules (ADR-0009) are the validated part. No option below needs to change a
computed value.

## 2. Requirements

**R1. A project key owned by the archive.** `proj_id` is P6's internal key. It is unique within one
P6 database only and changes when a project is re-imported. `project_code` can be renamed, which is
why the store warns. The archive therefore assigns its own `project_key` (`P-0001`) when it first
ingests a project. It keeps every P6 identity it has seen as an alias row:
(database fingerprint, `proj_id`, `project_code`, first and last data date). Joining two aliases into
one project, or splitting them apart, is a recorded human decision and is never inferred. One file
holding several projects gives one update per project read, each with its `selected_by` (ADR-0006),
so a baseline copy set aside today stays set aside.

**R2. Reading updates × projects.** The catalogue answers "which updates of which projects" without
opening a frame: one row per (project_key, data_date) with the columns of `SnapshotStore.summary`.
A view across projects reads only those rows. A page about one project builds today's
`SnapshotStore` from that project's updates, so every analysis keeps its input type, and at most one
update's frames are in memory at a time. Two exports of one project with one data date are still
refused (`DuplicateDataDate`), but at ingest instead of at load.

**R3. A persistent journal of movements.**

| Rule | Statement |
|---|---|
| Data model | One `movement` row per row of `changelog(old, new)`, with the same columns (`COLS`: `category, change, task_code, task_name, wbs_code, field, before, after, delta, unit`) and four more: `project_key`, `from_date`, `to_date` (the data dates of the pair) and `reader_version`. One Parquet file per pair, `journal/<project_key>/<from_date>_<to_date>.parquet`. One catalogue row per pair holds both export digests, the row count and the reader version. |
| Pairs | Consecutive updates of one project in data-date order, the pairs `weekly_change_counts` reads. A pair of non-adjacent updates ("4 back", any From/To in the Changelog page) is still computed on demand: the `before` and `after` of a span cannot be derived from the weekly rows. |
| Identity | `task_code`, as everywhere (ADR-0003). `task_id` is never stored as a key. |
| Source of truth | The raw export (`raw/<sha256>.xer`, never modified). The journal is derived data: it can be deleted and rebuilt from `raw/` by the reader version in force, and the rebuild must give the same rows. |
| Idempotent re-import | An update is identified by (project_key, sha256 of the export). Ingesting the same digest again changes nothing. A different export for an existing (project_key, data_date) is refused unless an operator records a replacement. The pairs on each side of it (W-1 to W, W to W+1) are then rebuilt, and no other pair is touched. |
| Late update | Inserting an update B between A and C replaces pair (A, C) with (A, B) and (B, C). |
| Deletions | An activity gone from W is already a `Scope / deleted` row. Removing an update removes its two pairs and builds the bridging pair. Purging a project removes its `raw/`, `updates/`, `journal/` and catalogue rows, and the command lists what it removed. |
| Renamed codes | Rows keep the `task_code` each file had. A renumbering is recorded beside the journal, in a `renumbering` table (`old_code`, `new_code`, the pair, found by GUID through `analysis/baseline.py:renumbered`, or by `task_id` within one database through `analysis/progress.py:renumbered`). History is never rewritten. A query may follow the chain. |
| Equality | The journal rows of a pair equal `changelog(old, new)` for that pair, row for row, ordering included. |

Out of scope: a new metric, or any change to what `changelog` reports.

## 3. Options

| | Option | Cost (PRs, rough lines) | Limit | ADRs superseded | Intact |
|---|---|---|---|---|---|
| a | Lighter sessions, no persistence | 2 to 3 PRs, about 600 lines | Problems 1 to 3 remain. No journal, no cross-project view, every visit parses again | none | everything |
| b | Archive written by an ingest command, read by the same app | 11 PRs, about 3,400 lines (§7) | One Streamlit process: many simultaneous visitors share one interpreter | 0006, 0017 and 0018 in part; one sentence of 0024 revised | parser, model, CPM, rules, analyses, pages, exports |
| c | Archive and three processes: importer, store service, app | (b) plus 4 to 5 PRs, about 1,800 lines, one web dependency | Two more parts to run, scan and authenticate (ASVS 13.2.1); nothing measured says (b) is not enough | (b), plus 0024 and 0016 in part | as (b) |
| d | Rewrite the front only | the app and its pages: 12,041 lines today (`app/` 7,880, `app/views/` 4,161), about 30 PRs | Persistence is still to build (it is (b) or (c) underneath). 0030 (accessibility) and the sign-in gate (0031) must be proven again | 0016, 0017, 0018; 0030 re-verified | parser, model, CPM, rules |
| e | Rewrite including the core | the whole package, 36,387 lines, 90+ PRs | Throws away the P6-exact CPM, the FLOORS and the goldens (ADR-0007, 0008, 0011). Every number must be proven again | nearly all | nothing |

**(a) Lighter sessions.** This drops the raw bytes once parsed (backlog item), compacts the column
types and bounds the parse cache in bytes (decision of 2026-11-24). It lowers memory and changes no
decision. It answers neither need of this study, so it stays a separate item for the queue and is
not an alternative to the archive.

**(b) Archive read by the same app.** `xerscope ingest` parses each export once and writes the
`Snapshot` frames and `snapshot.json` under one root (`XERSCOPE_ARCHIVE`, outside the repository and
the image, as the Ask lexicon is in ADR-0021), keeping the raw export beside them. It then writes
the journal pairs the new update creates. The app opens the catalogue, offers a project picker, and
reads one update at a time. The memo of ADR-0017 stays for what a session departs from (another
baseline, an uploaded standard). Without `XERSCOPE_ARCHIVE` the app behaves as today. It needs no
new dependency: `pyarrow` is declared (`pyproject.toml`) and `sqlite3` is in the standard library.

**(c) Three processes.** The importer, a store service answering reads, and the read-only app.
This separates who writes from who reads at process level, and the app would then hold no file
handle on `raw/`. The cost is an HTTP or socket interface to justify, a second service to pin in
`tests/test_docker.py` and to authenticate (13.2.1: "individual service accounts, short-term tokens,
or certificate-based authentication"), and more code for one maintainer to read. Option (b) is cut
so that (c) changes how the archive is reached, not what it holds: the `archive` layer becomes the
store service's library.

**(d) Rewrite the front only.** This replaces Streamlit (ADR-0016) to escape its rerun model, which
is behind the fragment sign-in gap (sec-REPORT RC1) and the per-session memo. It is the largest
cost here, it does nothing for persistence or the journal, and the 13 pages would have to be
proven page by page against `tests/golden/pages.json`. It is worth reopening only if (b) measures a
ceiling that Streamlit causes.

**(e) Rewrite including the core.** The engine is the validated part (P6 reference files identical
to the minute, the held-out corpus, `FLOORS`). Rewriting it reopens every number without any
requirement that asks for it. Refused.

## 4. Security and privacy

Persisting schedules reverses a promise the project has kept so far. The following must be agreed
before the first byte is written.

**What is revised.**

- ADR-0024: "an uploaded XER is kept in the session's memory only and never written to disk".
  This stays true for uploads in a session. On a deployment that sets `XERSCOPE_ARCHIVE`, only the
  ingest command writes, and SECURITY.md says so.
- ADR-0014 is unchanged for the repository: tests build archives with `tests/xerkit.py` in a
  temporary folder, and the CI guard `! git ls-files | grep -iE '\.(xer|parquet|xlsx?|csv)$'`
  already refuses a tracked Parquet file.
- ADR-0015 is unchanged. The journal stores the files' own codes, and a download of it goes
  through `Anonymizer.frame` with the session's key. Anonymised codes are never stored: the key
  is per session, so the codes would not match from one session to the next.
- The decisions of 2026-11-24 still govern the session caches (purge on change of series, 15 s
  after disconnection, idle purge). They no longer describe the only copy of the data. The archive
  is a second class of data with its own retention (Q4). sec-REPORT §6.3 notes that
  `disconnectedSessionTTL` and `XERSCOPE_IDLE_MINUTES` were not yet set at `aa0db22`. The archive
  does not depend on them.

**ASVS 5.0.0 (ids as read in sec-REPORT, Level 2).**

| Id | What the archive needs |
|---|---|
| 14.1.1 | A data inventory with a level per item (sec-REPORT: partial for the app and the deployment). It now includes `raw/`, `updates/`, `journal/` and the catalogue, all at the level of schedule content. |
| 14.1.2 | Rules per level for encryption, integrity and retention, written before ingest exists (sec-REPORT: "absent"). |
| 14.2.2 | The session caches stay purged as decided. The archive is a deliberate store, not a cache, and its existence is the documented exception. |
| 14.2.4 | Each archive control checked against that per-level documentation. |
| 8.1.1, 8.2.2 | Authorization rules: today "every reader reads every export" (sec-REPORT 8.1.1). With several projects this has to become a rule per project (below). |

**Access rights per project.** ADR-0031 (Proposed) gives each reader an identity. A reader's
projects would be listed beside the reader in the readers file (`email -> project_keys`), and the
app would filter the catalogue before showing a project, a journal row or a download. Until the
maintainer decides, the default stays as today: every reader reads every project, written down as
such (Q6).

**Encryption at rest.** Encrypt the volume (an encrypted shared folder or disk), not each file. The
app holds no key and manages none. Whether the volume unlocks at boot or by hand is an operator
choice that trades availability against exposure if the disk is stolen (Q7).

**Least privilege for the archive volume.** These follow lp-REPORT §1.5 and §1.6:

- The volume holds the archive and nothing else.
- Ingest is the only writer. It runs as its own account, without network, like `lexicon-init`
  (ADR-0021).
- The app mounts `raw/`, `updates/` and `journal/` read-only. It writes only the catalogue's
  decision rows, if the maintainer allows that remotely (Q6).
- The drop folder that ingest reads follows ADR-0029 (one root). The weekly drop must not use an
  administrator account (LP-04, rated high).
- Logs name a project by `project_key` and an export by its digest, never by an activity name,
  project code or file name.

**Backup and restore.** sec-REPORT §5 finds one backup instruction (the identity database) and no
restore test, against NIS 2 Implementing Regulation annex 4.2.6 ("regular testing of the recovery of
backup copies"). lp-REPORT §1.6 cannot tell what the backups hold (H35). The minimum backup set is
`raw/` and the catalogue: `updates/` and `journal/` can be rebuilt from them. **RTO and RPO are open
values for the maintainer** (Q5): for example, a weekly drop could set the RPO to one drop and the
RTO to the time of a full rebuild, which the first PR measures. A restore drill is part of §6.

## 5. Choice

**Option (b), with the journal as derived data rebuilt from the raw exports. Proposed, awaiting
maintainer decision.**

Reason: it is the smallest option that meets R1 to R3. It adds no dependency, leaves the parser,
the model, the CPM and the rules untouched, and supersedes only the parts of ADR-0006, 0017 and 0018
that describe where data lives and who chooses a baseline. Keeping the journal as a derived table
means a fix to `changelog` reaches the history by a rebuild, never by migrating old rows. The
journal can never disagree with what the code computes now. Option (c) stays open: the `archive`
layer is written as the library a store service would call. CONTRIBUTING.md, "Simple first": no
second service before a measurement asks for one.

**Layers.** A new layer `archive` imports `xer` and `config`, and nothing above. It writes and reads
frames, the catalogue and journal files, but computes nothing. The ingest command in `cli` calls
`analysis.changelog.changelog` and hands the rows to `archive`, so `archive` stays below
`analysis`. `app` and `cli` import `archive`. `LAYERS` in `tests/test_architecture.py` and the
"Layer rules" of `docs/architecture.md` change in the same pull request.

## 6. Verification

| Step | Proof |
|---|---|
| No value moves | `uv run pytest tests/test_characterization.py`: `tests/golden/standards.json` and `pages.json` unchanged, computed once from files and once from the archive |
| Code moved, not changed | `uv run python scripts/same_code.py origin/main` reports every definition of `xer/`, `analysis/` and `store.py` identical. `scripts/duplication.py` gives the same report as `main` |
| Round trip | Every frame and field of a `Snapshot` read back from the archive equals the one built from the export. Checked on the demo series (`xerscope sample`), the pinned reference files and a `xerkit` file holding two projects |
| CPM | The P6 reference files are identical to the minute when read from the archive, and no `FLOORS` entry is lowered |
| Journal equals on-demand | For every consecutive pair of the demo series, the journal rows equal `changelog(old, new)` (`pandas.testing.assert_frame_equal`, order included). The rebuild of an emptied `journal/` from `raw/` gives byte-identical Parquet files |
| Idempotence | Ingesting the same export twice changes no file or row (digests of the tree before and after). A damaged export raises `XerError` and leaves no partial update |
| Late update, replacement, deletion | `xerkit` series A, C, then B: the pairs are (A, B) and (B, C), and (A, C) is gone. Replacing B rebuilds only those two pairs. A purge lists and removes every file of the project |
| Renumbering | A `xerkit` pair where `A1000` becomes `A1005` with the same GUID: the journal shows `deleted` and `added` exactly as `changelog` does, and the `renumbering` table holds (`A1000`, `A1005`) |
| Rights | An AppTest with two readers and two projects: each sees only their own projects in the picker, the journal and the downloads |
| Deployment | `tests/test_docker.py` pins: ingest without network, the app's archive mounts read-only, no schedule text in a log |
| Restore drill | Restore `raw/` and the catalogue from the backup into an empty root, rebuild, then compare the digests of `updates/` and `journal/` with the originals. Record the elapsed time (against the RTO) and the date in `docs/deploy.md` |
| Memory | Measured on the synthetic 43 MB export before and after, and written in `docs/deploy.md` §7 |

## 7. Pull requests

Each PR aims at 400 lines or fewer and is reviewable alone. The test is written first and fails
before the change.

| # | Content | Test first | Lines |
|---|---|---|---|
| 0 | ADR-0032 accepted, SECURITY.md's rewritten promise, data inventory and per-level rules (14.1.1, 14.1.2) | none (documents) | 200 |
| 1 | `archive`: write and read one `Snapshot` (frames, `snapshot.json`, raw kept); `LAYERS`; the three measurements | round-trip equality on the demo series and a two-project `xerkit` file | 350 |
| 2 | Catalogue (`project`, `alias`, `update`), `xerscope ingest`, refusal of a repeated data date at ingest | same export twice changes nothing; damaged export leaves no row | 380 |
| 3 | Project identity: key assignment, alias rows, `xerscope project link` / `split` recorded as decisions | two databases sharing a `proj_id` give two keys; a renamed code keeps its key once linked | 300 |
| 4 | Journal written at ingest for the new consecutive pairs | journal rows equal `changelog(old, new)` for every pair of the demo series | 300 |
| 5 | Late update, replacement, update removal: the affected pairs rebuilt | series A, C then B; replacement of B | 280 |
| 6 | `xerscope journal --rebuild`, `renumbering` table | rebuild byte-identical; renumbered pair recorded, history unchanged | 300 |
| 7 | App reads a series from the archive behind `XERSCOPE_ARCHIVE`, one update in memory | goldens and `tests/test_app.py` from the archive equal those from files | 400 |
| 8 | Project picker and the cross-project summary page | summary rows equal each project's `SnapshotStore.summary` | 380 |
| 9 | Changelog page and an activity's history read from the journal; non-adjacent pairs still on demand | page from the journal equals the on-demand page; a "4 back" pair is computed | 350 |
| 10 | Per-project rights from the readers file | AppTest with two readers, two projects | 300 |
| 11 | Purge command, `deploy/` ingest service and mounts, backup set and restore drill in `docs/deploy.md` | `tests/test_docker.py` pins; purge lists and removes every file of a project | 350 |

The assigned baselines of the storage proposal (`baseline_assignment`, the ADR-0018 part) come after
PR 7. They are a separate decision and outside this study's PR count.

## 8. What stays intact

`xer/parser.py`, `xer/model.py` (including `_select_project`, `clndr_data` parsed as today: the raw
export is kept, so no second written form of a calendar is needed), `xer/calendar.py`,
`analysis/cpm.py`, `analysis/rules.py`, the standards TOML, `analysis/changelog.py` (called, not
changed), `export.py`, `anonymize.py`, every page's computation. `SnapshotStore` keeps its contract;
only where its snapshots come from changes.

## 9. Open questions for the maintainer (2026-12-14)

1. Option (b) now, with (c) left open, or (c) from the start?
2. Project identity: who may link or split two P6 identities into one `project_key`, and from where
   (CLI on the host only)?
3. Journal pairs: consecutive updates only (proposed), or also monthly pairs ("4 back") kept?
4. Retention: is `raw/` kept for the life of the project or for a stated period? Does purging a
   project erase its journal too (proposed: yes, nothing derived outlives its source)?
5. Backup: what are the RTO and RPO, where does the copy go (another volume, off site), and how
   often is the restore drill run?
6. Access: until per-project rights exist, does every reader read every project (as today,
   written down)? May the remote app write decision rows, or only the CLI on the host?
7. Encryption at rest: is an encrypted volume unlocked by hand after a restart acceptable, given
   that the app is unavailable until then?
8. Does the 2026-11-24 purge policy apply unchanged to sessions on an archive deployment
   (proposed: yes)?
9. P6 period performance: confirm, from the Oracle help, that P6 keeps only stored period values
   and no field-level history. Should the journal ever read `TASKFIN` / `TRSRCFIN`?
10. ADR number: 0032 is the next free number on `main`. An unmerged branch may claim it first.
    Renumber on merge if so.
11. (2026-12-23) Should ingestion also store computed values (the checks, the earned value, one row per
    update, metric and baseline), and does that need a service of its own or only `xerscope ingest`?
    Undecided. The archive above holds the frames and the journal, not the results. To compare on one
    series before choosing: reading the `.xer` files and computing at each session, as today, against
    reading stored values (opening time, memory, code to maintain). A stored value is stale once its
    export, its baseline, the metric's definition or the code that computed it changes, and some checks
    read other updates too: its key has to name all of them. The choice of an earlier update stays on
    every page either way.
