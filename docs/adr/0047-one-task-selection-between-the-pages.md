# ADR-0047: One task selection travels between the pages

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-23 |
| Scope | `src/xerscope/analysis/task_selection.py`; `app/state.py` (`show_in_gantt`, `keep_picks`), `app/sets.py` (`show_steps`, `offer_step`), `app/views/gantt.py`, `viz/gantt.py`, `viz/gantt.js` |
| Sources | The maintainer's request of 2026-12-23: tables that lead to the Gantt and its sequences and back, built on the funnel, with one signature; ADR-0010 (the funnel); CONTRIBUTING.md, Rule 5 |

## Context

A funnel knows which tasks each step left, and the Gantt draws a set of tasks. Between the two, each page wrote its
own dictionary in the session, the chain of a task was built in the Gantt page, and nothing led back.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Each page writes the session keys the Gantt reads | none | one more private format per page; a key misspelt fails silently |
| A table component of our own, every cell clickable | a component to write and keep | a second table engine beside `ui.table`; its arrow keys and its accessibility to redo |
| **A typed selection made from any rows, and one function that opens it (chosen)** | one small module | a page left is set again only for the widgets it names |

## Decision

`TaskSelection(label, tasks, linked)` is the only form in which a set of tasks goes from one page to another.
`selection_of(label, rows)` makes it from the rows behind a number, `left_after(funnel, position)` gives those of a
funnel's step, `with_sequence(selection, links, …)` adds the tasks linked to it. One task is a selection of one.

A table never knows the Gantt: it is handed the action, `open_task(task_code)` or `open_tasks(selection)`, as
`ui.table` already was. `ui.table` returns the rows selected, never their numbers: a filtered table numbers its rows
again, and only it knows which ones it shows. `state.show_in_gantt` is that action. It records the page left and the
widgets it named with `keep_picks`; the Gantt's Back button sets them again.

## Verification

- `tests/test_task_selection.py`: on any funnel and any network, a step neither loses nor repeats a row, a sequence
  never changes the tasks selected, and a second sequence replaces the first.
- `tests/test_task_selection_pages.py`: check, Gantt, sequence, and back on the same standard; in a filtered table, the
  step picked is the step shown, and a row filtered out is no longer selected.
- `tests/test_architecture.py`: `app/sets.py` does not import `app/state.py`.

## Consequences

- No number changes. Any page that shows a funnel opens its steps with one argument.
- The step picked and the scroll are not restored on the way back, only the widgets named.
- Not opened yet: the Ask field's funnel (already on the Gantt), the longest path's.

## References

- `src/xerscope/analysis/populations.py`: `Funnel`; `src/xerscope/analysis/activity_trail.py`: `linked_chain`;
  `src/xerscope/analysis/checks.py`: `flagged_codes`.
