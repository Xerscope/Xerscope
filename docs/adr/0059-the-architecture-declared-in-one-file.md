# ADR-0059: The architecture is declared in one file, and the code follows it

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-31 |
| Scope | `docs/architecture.toml`, `scripts/architecture.py`, `scripts/code_graph.py`, `tests/test_declared_architecture.py`, `LAYERS` of `tests/test_architecture.py` |
| Sources | The maintainer's decision of 2026-12-31: a graph of the app by level (architecture, features, code) that has a veto on the code and is its single source of truth; ADR-0001 (the layers) |

## Context

The layers were held exactly by a test (ADR-0001). Nothing said which calculations a page or a command uses, nor
which ones they share: it was read in the code, page by page. A calculation could lose its last user, or a page gain
one, without a line that a reviewer would notice.

## Options considered

| Option | Cost |
|---|---|
| A graph drawn from the code at each change, like `docs/codemap.md` | the code decides: the graph follows any change, and refuses none |
| **A file written by hand, compared with the graph read in the code (chosen)** | a page that uses one more calculation needs one more line in the file |
| The file read by the app too, for its menu and its commands | one more file to ship and to read at each start, for texts that the comparison already holds equal |

## Decision

`docs/architecture.toml` declares three levels:

1. `layers`: what each part of the package imports of the others. `LAYERS` is read from there.
2. `pages`, `commands`, `panels`: the features, the question each page answers, and the calculations each one names itself.
3. `unattached`: a public calculation that nothing uses, with the reason it stays.

What a calculation calls in turn is not declared: `scripts/code_graph.py` reads it in the code. Declaring it would
copy the code.

The test refuses a difference, whichever side it comes from. No command rewrites the file from the code: a declaration
that follows by itself would decide nothing. The message names the line to add or the call to remove.

## Consequences

- A pull request that changes what a page uses shows it in the diff of one file.
- Moving or renaming a calculation that a page names changes its line there.
- Not seen: a method called on a value (its type is not known by reading), a constant, a function found by its name
  while running. The rules are the one exception: a standard calls them by name, and `@rule` marks them.
- The import edges of `app/` and the order of the folders of `analysis/` stay in `tests/test_architecture.py`.
