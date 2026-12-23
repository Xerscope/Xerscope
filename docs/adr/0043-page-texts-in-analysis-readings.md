# ADR-0043: The texts of the pages live in `analysis/readings.py`, apart from the account of a check

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-23 |
| Scope | `src/xerscope/analysis/readings.py` (new), `src/xerscope/analysis/explain.py`; their importers in `src/xerscope/app/` and `tests/` |
| Sources | [docs/structure-proposal.md](../structure-proposal.md), problem 5 and phase 3 (pull requests 11a to 13); the maintainer's decision of 2026-12-23 to apply that part |

## Context

`analysis/explain.py` held two subjects in 1 362 lines: the account of a `CheckResult` (formula, verdict,
population, parameters) and a catalogue of texts the pages show (`KPI_FORMULAS`, `READINGS`, the paragraphs
of the Earned value page). Neither used the other. A page that needs the formula of a card imported the
module that explains a check, and a reader looking for a "How to read" text opened a file that starts with
rule parameters.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Leave the file as it is | none | two subjects in one file, the larger one growing with every page |
| **Move the catalogue to `analysis/readings.py`, bottom up, moves only (chosen)** | four commits, one of about 700 lines moved | the texts written in the pages themselves (card help, section captions) and the column help of `app/ui.py` stay where they are |
| Also gather the card help and the section captions of every page | one change per page, each moving `tests/golden/pages.json` | not a move: needs a registry of texts by page, close to the generic engine CONTRIBUTING.md refuses |

## Decision

- `analysis/readings.py` holds what a page shows next to a figure, a chart or a table: the names of the
  sources, `KPI_FORMULAS`, `Reading`, `READINGS` and its shared paragraphs, `schedule_reading`,
  `p6_finish_reading`, `es_min_max_reading`, `baseline_change_text`. It imports nothing from the package.
- `analysis/explain.py` keeps the account of a check: `explain`, `Explanation`, `settings_lines`,
  `critical_definition`.
- No name is re-exported from `explain`: each importer names the module that holds what it uses.
- A text added for a page goes to `readings.py`; a page does not write a reading of its own.

## Verification

- `uv run python scripts/same_code.py <commit before> --ignore-docstrings` prints `same code` at each of
  the four commits: every definition is as it was, wherever it lives. Two docstrings name the new file.
- `tests/golden/pages.json` is unchanged: the pages show the same texts.
- `tests/test_readings.py`, `tests/test_explain.py`, `tests/test_schedule_reading.py`,
  `tests/test_es_min_max_reading.py` pass with their imports redirected and nothing else changed.

## Consequences

- `explain.py` is 308 lines; `readings.py` is 1 152, of which `READINGS` alone is about 720: a single
  assignment that cannot be cut at a definition boundary.
- The file that grows with each page is now the one whose name says so.
- The other splits of docs/structure-proposal.md are not decided by this record.

## References

- `src/xerscope/analysis/readings.py`, `src/xerscope/analysis/explain.py`.
- `scripts/same_code.py`.
- [ADR-0010](0010-traced-numbers-named-populations-and-explanations.md): the explanations and the formulas
  this module now holds.
