# ADR-0032: An archive written by an ingest command, keyed by its own project key, with a journal of movements rebuilt from the raw exports

| | |
|---|---|
| Status | Proposed (no code yet; Accepted when the maintainer agrees and the first pull request of the plan merges) |
| Date | 2026-12-14 (proposed in [docs/rewrite-study.md](../rewrite-study.md)) |
| Scope | New layer `src/xerscope/archive/`; `src/xerscope/cli.py` (`ingest`, `journal --rebuild`, `project link` / `split`, purge); `src/xerscope/app/loading.py`, `app/reading.py`, `app/views/changelog.py` (read from the archive when `XERSCOPE_ARCHIVE` is set); `tests/test_architecture.py` (`LAYERS`); `deploy/compose.yaml`; `SECURITY.md`; `docs/architecture.md`, `docs/deploy.md` |
| Sources | [docs/rewrite-study.md](../rewrite-study.md) (Problem, Options, Choice, Verification); `src/xerscope/store.py`; `src/xerscope/analysis/changelog.py`; `src/xerscope/app/session.py:parsed_snapshot`; `src/xerscope/app/loading.py:load_series`; OWASP ASVS 5.0.0 14.1.1, 14.1.2, 14.2.2, 14.2.4, 8.1.1, 13.2.1 (as read in the security audit of 2026-12-10); the cache and session decisions of 2026-11-24 |

Would supersede, once accepted: ADR-0006 in part (the series as the only, in-memory holder of one
project's updates), ADR-0017 in part (every session parses its own files; the memo stays for what a
session departs from), and ADR-0018 in part (only if the assigned baselines of the storage proposal
are accepted too). It revises one sentence of ADR-0024 for deployments that set `XERSCOPE_ARCHIVE`.
Those records are not edited until then.

## Context

Today a session reads one series of one project and keeps nothing once it ends.
`SnapshotStore` (`store.py`) holds one snapshot per data date, keyed by nothing that names a
project. A series that mixes project codes is only warned about. `app/session.py:parsed_snapshot` keeps
parsed files in the session state, never process-wide, and `app/loading.py:_forget_previous_series`
drops the results when the choice of files changes (ADR-0017, decisions of 2026-11-24).
`analysis/changelog.py:changelog(old, new)` computes the movements between two updates on demand.
`weekly_change_counts` runs it again for every consecutive pair, and the result lives in the
session's memo.

Two needs follow: a view of several projects across their updates, and a kept history of what moved
from one weekly file to the next. P6 does not provide that history: per the plan of 2026-12-09 it
stores period performance values, not field-level changes (open question 9 of the study). Neither
need fits a store that lives in one session's memory.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Lighter sessions, no persistence | 2 to 3 PRs, no record superseded | no journal, no cross-project view, every visit parses again |
| **An archive written by `xerscope ingest`, read by the same app; the journal derived from the raw exports (chosen)** | 11 PRs of 400 lines or fewer; no new dependency (`pyarrow` declared, `sqlite3` standard) | one Streamlit process serves every visitor |
| The archive and three processes (importer, store service, app) | the above plus a web dependency, a second service to deploy, scan and authenticate (ASVS 13.2.1) | more parts for one maintainer; nothing measured asks for it |
| Rewrite the front only | about 12,000 lines of `app/` rewritten; ADR-0016, 0017, 0018 superseded, 0030 proven again | does nothing for persistence |
| Rewrite including the core | the whole package | reopens every number the CPM and the goldens prove |

## Decision

**One root, written by one command.** `XERSCOPE_ARCHIVE` names a root outside the repository and
the image. `xerscope ingest` is the only writer:

```
<root>/catalogue.sqlite                                   projects, aliases, updates, pairs, decisions
<root>/raw/<sha256>.xer                                   the export as received, never modified
<root>/updates/<project_key>/<data_date>/<frame>.parquet  the frames of one Snapshot
<root>/updates/<project_key>/<data_date>/snapshot.json    its scalar fields, options, warnings
<root>/journal/<project_key>/<from_date>_<to_date>.parquet
```

**The archive owns the project key.** `project_key` is assigned at first ingest. Each P6 identity
seen (database fingerprint, `proj_id`, `project_code`) is an alias row. Linking or splitting aliases
is a recorded decision, never inferred. Activities stay identified by `task_code` (ADR-0003).

**Reading.** The catalogue lists updates × projects from one summary row per update (the columns of
`SnapshotStore.summary`). A page about one project builds a `SnapshotStore` from that project's
updates, with one update's frames in memory at a time. `DuplicateDataDate` is raised at ingest.
Without `XERSCOPE_ARCHIVE`, the app behaves as today.

**The journal.**

- It holds one row per row of `changelog(old, new)`, plus `project_key`, `from_date`, `to_date` and
  `reader_version`, for each pair of consecutive updates.
- Non-adjacent pairs are still computed on demand.
- The raw export is the source. The journal can be deleted and rebuilt (`xerscope journal
  --rebuild`) and gives the same rows.
- Re-ingesting the same digest changes nothing.
- A replacement or a late update rebuilds only the pairs on each side of it.
- A renumbering is recorded in a `renumbering` table (GUID or `task_id` link) and never rewrites
  past rows.

**Layers.** `archive` imports `xer` and `config` only and computes nothing. `cli` calls
`analysis.changelog` and hands the rows to `archive`. `app` and `cli` import `archive`.

**Privacy.**

- Ingest runs as its own account without network. The app mounts `raw/`, `updates/` and `journal/`
  read-only.
- The volume is encrypted. The app holds no key.
- Logs name a project by `project_key` and an export by its digest.
- Downloads stay anonymised by default (ADR-0015), with the session's key, and anonymised codes are
  never stored.
- Session caches keep the 2026-11-24 purge rules.
- Access per project, retention, RTO and RPO are open values for the maintainer (study §9).

## Consequences

Positive:

- A view across projects, and an activity's history over the whole series, without parsing every
  export at each visit.
- The journal cannot disagree with the code: a fix to `changelog` reaches the history through a
  rebuild, never through a migration of stored rows.
- The parser, the model, the CPM, the rules and every analysis are unchanged. `SnapshotStore` keeps
  its contract.
- A later split into three processes changes how the archive is reached, not what it holds.

Negative:

- Real schedules are at rest on the host. This needs a data inventory, per-level rules (ASVS
  14.1.1, 14.1.2), a backup set (`raw/` and the catalogue) and a restore drill.
- A second class of data, with its own retention, beside the session caches.
- One more layer in `LAYERS`, and two read paths (archive, files) that must give the same results.

## Verification

Planned; none of it exists yet (study §6):

- `tests/test_characterization.py` gives the same golden files from the archive as from the files.
  The P6 reference files stay identical to the minute, and no `FLOORS` entry is lowered.
- `scripts/same_code.py origin/main`: `xer/`, `analysis/` and `store.py` are unchanged.
- The journal rows of each consecutive pair of the demo series equal `changelog(old, new)`. A
  rebuild from `raw/` gives byte-identical files.
- Ingesting the same export twice changes no file. A damaged export leaves no partial update.
- A `xerkit` series A, C, then B gives pairs (A, B) and (B, C). A renumbered `A1000` → `A1005` is
  recorded in `renumbering`.
- `tests/test_architecture.py` (`LAYERS`) holds the `archive` layer.
- `tests/test_docker.py` pins: ingest without network, read-only archive mounts.
- A restore drill rebuilds `updates/` and `journal/` from the backup with identical digests. Its
  date and duration are written in `docs/deploy.md`.

## References

- [docs/rewrite-study.md](../rewrite-study.md).
- `src/xerscope/store.py`: `SnapshotStore`, `DuplicateDataDate`, `summary`.
- `src/xerscope/analysis/changelog.py`: `changelog`, `COLS`, `weekly_change_counts`.
- `src/xerscope/analysis/baseline.py:renumbered`, `src/xerscope/analysis/progress.py:renumbered`.
- `src/xerscope/app/session.py:parsed_snapshot`; `src/xerscope/app/loading.py`: `load_series`,
  `_forget_previous_series`, `_keep_parsed`; `src/xerscope/app/reading.py:read_update`.
- Related: ADR-0003 (identity by `task_code`), ADR-0006, ADR-0014, ADR-0015, ADR-0017, ADR-0018,
  ADR-0021 (data outside the repository and the image), ADR-0024, ADR-0029 (one root), ADR-0031
  (per-reader identity).
