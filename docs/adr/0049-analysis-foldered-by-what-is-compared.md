# ADR-0049: The modules of analysis are foldered by what they compare

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-23 |
| Scope | `src/xerscope/analysis/`, `src/xerscope/app/`, `tests/test_architecture.py` |
| Sources | The maintainer's decision of 2026-12-23, between two trees checked against the imports; ADR-0001 (the layers, kept); ADR-0039 (each update is true at its status date); ADR-0043 (the texts of the pages, `readings.py`); [docs/structure-proposal.md](../structure-proposal.md), which left `analysis/` flat |

## Context

`analysis/` holds 35 modules at one level and `app/` 36. A reader looking for a number has to know the file already,
and nothing stops the next module from being added beside them.

## Options considered

| Option | Folders of `analysis/` | Limit |
|---|---|---|
| By subject: earned value, changes, logic, progress… | 9 | five folders of two modules; says nothing of how a function is called |
| By page: calculation, chart and page together | 6 | schedule and performance import each other; breaks the layers of ADR-0001 |
| **By what is compared (chosen)** | 6 | `week_by_week` compares two updates and reads modules of `against_baseline` |

## Decision

| Folder | Compares | Called with |
|---|---|---|
| `schedule/` | one update alone | `(snapshot)` |
| `updates/` | an update with another | `(old, new)`, or the `store` |
| `quality/` | an update with a standard | `(context)` |
| `against_baseline/` | an update with its baseline | `(snapshot, baseline)` |
| `site/` | an update with the site's items | `(snapshot, items)` |
| `ask/` | a sentence with an update | as today |

Each folder imports only those above it in this table. A folder holds ten modules at most. `app/views/` follows the
menu; `app/` gets `access/` (sign-in), `base/`, `baseline/`, `files/`, `page/` and `debug/`, each importing only
those before it. `streamlit_app.py` and `remote_server.py`, the two scripts Streamlit runs, stay at the root of
`app/`: the second opens the first by a path beside its own.

Two modules stay at the root, beside the facade:

- `readings.py` holds the texts of the pages (ADR-0043): it compares nothing and reads no folder.
- `query.py` is the entry point of `ask/`, the one module the rest of xerscope imports for the Ask field: it defines
  nothing and is placed with `ask/` in the order of imports. Inside `ask/` it would be a fourteenth module in a folder
  already over ten.

No module moves in this change. They move one folder at a time, once the branches in flight are merged, each move
proven by `scripts/same_code.py`. No shim is left at the old paths. The package's import paths change: this is done
before 1.0.0, which freezes them.

## Verification

`tests/test_architecture.py`: beside its facade, `analysis/` holds these six folders and the two modules named in
`AT_THE_ROOT` and `ENTRY_POINTS`, so a new module there fails; the first may read no folder, the second may hold
nothing but imports; no import may read a later folder (the two that did are turned:
`fold` is in `task_filters`, `performance_pct` in `schedule/ev_techniques`); `CROWDED` lists the folders over ten. Each
list is compared exactly, so it can only shrink. In `app/`, `baseline_warnings` read `cache`, the one import that
went the wrong way: it now keeps its count with `session_cache`, as the baselines are kept. `APP_STILL_FLAT` lists
each module of `app/` with the folder that waits for it, `APP_SCRIPTS` the two that stay; the order of the folders is
checked on `APP_EDGES`, which another test holds equal to the imports of the code.

## Consequences

- The folder says which arguments a function takes; one whose arguments disagree is in the wrong folder.
- A module that would read a later folder has to be placed in it, or the function it needs moved down.
- The records before this one keep the paths of their date: `analysis/evm.py` in one of them is
  `analysis/against_baseline/evm.py` today. No module changed its name, so its name finds it.
- `docs/structure-proposal.md` stands for the split of `xer/model.py`, `cli.py` and `explain.py`; its tree of
  `analysis/` and `app/` does not.

## References

- `tests/test_architecture.py`: `ANALYSIS_FOLDERS`, `AT_THE_ROOT`, `ENTRY_POINTS`, `CROWDED`;
  `APP_FOLDERS`, `APP_STILL_FLAT`, `APP_SCRIPTS`.
- Related: ADR-0001 (layers), ADR-0010 (the funnel), ADR-0047 (one task selection).
