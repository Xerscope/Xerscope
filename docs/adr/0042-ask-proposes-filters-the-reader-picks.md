# ADR-0042: Ask proposes the filters each word may mean, and the reader picks

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-23 |
| Scope | `src/xerscope/analysis/ask/` (`proposals.py`, `names.py`, `labels.py`), `analysis/query.py`, `app/ask_field.py`, `app/views/gantt.py`, `cli.py` (`ask-bench` removed), `deploy/compose.yaml` (the lexicon mount of the app is read-only) |
| Sources | The maintainer's decisions of 2026-12-23: propose combinations of filters rather than force a result, no local model, remove the word teaching and the replaced engine |

Supersedes in part ADR-0020 (all but the deterministic grammar over the file's own lexicon and the absence of a
model) and ADR-0021 (`suggested/` and the words taught in the app).

## Context

Ask read a sentence as one filter and answered with a set of tasks. On real schedules it often picked the wrong
one: a word such as "commissioning" is a WBS branch, an activity code and a part of many task names, and "in
May" says neither start nor finish. A wrong choice was seen only by reading the answer closely, and correcting it
meant typing another sentence.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Better rules to choose the one reading | none for the reader | the file does not say which one is meant; a wrong choice stays silent |
| Ask back when a word is ambiguous | one question at a time | most words of a real schedule are ambiguous; the questions follow one another |
| **A list of readings per word, the likeliest picked, each with its number of tasks (chosen)** | one click to apply | a long sentence draws several lists |

## Decision

Each word gives a list (`Slot`) of what it may mean in this schedule (`Reading`), each with the tasks it gives
if picked, the other picks kept. The likeliest are picked first, and nothing is applied to the page before the
reader clicks. The combination is a `populations.Funnel`, one named step per pick, as in every check. A word found nowhere
is named and left out; a close word is offered, never applied by itself.

The app writes nothing: a pick corrects the sentence at hand, so no word is taught and `suggested/` is gone.
A company's words stay in `curated/`, by hand.

## Consequences

- A reading the reader did not mean is one list away, and its count shows before it is applied.
- The app's lexicon mount is read-only: no text a visitor types reaches the host's disk.
- `ask-bench` and its sentence sets are removed with the engine they scored. The steps of 184 sentences on the
  demo are held in `tests/golden/ask.json`.
- An existing `suggested/` folder on a host is read and written by nothing; it can be deleted by hand.

## Verification

`tests/test_ask_proposals.py`, `tests/test_query.py`, `tests/test_fuzz_ask.py`, `tests/test_ask_limits.py`;
`tests/test_docker.py::test_the_app_reads_the_host_lexicon_and_writes_nothing_in_it`.
