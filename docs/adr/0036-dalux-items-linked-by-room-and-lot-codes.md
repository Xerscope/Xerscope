# ADR-0036: Dalux items linked to activities by the room and lot activity codes, never by likeness

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-21 |
| Scope | `src/xerscope/analysis/site_links.py`, `src/xerscope/dalux/columns.py`, `src/xerscope/cli.py` (`dalux --xer`) |
| Sources | the maintainer's decisions of 2026-12-21 (the room is a P6 activity code; the Dalux workflow is the lot; the two tools class lots at different levels, P6 the broader). No standard defines such a link |

## Context

A Dalux item names a room and a workflow, never an Activity ID (ADR-0035). To say that an activity
finished in P6 still has something open on site, the item has to be tied to activities first, and a wrong
tie would accuse the wrong activity.

## Options considered

| Option | Limit |
|---|---|
| Likeness of names | "CEA" and "CSA" are one letter apart and are two things |
| One activity chosen among several (the nearest in date) | a guess shown as a fact |
| **Same names, then the user's table; all candidates shown (chosen)** | the table is the user's to write |

## Decision

- **Two activity codes, named by the user** in the column file (`[p6]`): the room, required, and the lot.
- **Same name, or the table.** Names are compared without case, accents or extra spaces; punctuation
  counts ("-1.04" is not "1.04"). `[lots]` and `[rooms]` give the P6 values a Dalux name stands for; a line
  there replaces the same name. A P6 value is found by its code, else by its description.
- **A parent value stands for its children**, never the reverse.
- **Candidates**: the activities of the room and of the lot, finished ones included, without milestones
  and level of effort. One: linked. Several: to confirm, all listed, none chosen. None: not linked, with
  the reason. An item without a lot is read by its room alone, and says so. So does an item whose lot is
  not read, the column file naming no activity code for the lots, and a warning is given once.
- **Two rooms of one name** (values that share a name or a description, none below another): when one of them
  holds no candidate, the item is to confirm even with one candidate, says "several rooms have this name", and
  raises no alert. A `[rooms]` line that names the values settles it.
- The table of a project stays in the user's file: the repository holds none.

## Consequences

- A broad P6 lot gives several candidates per room: many items stay to confirm, by design.
- A cell that names several rooms is one unknown room: Dalux's separator is not known (docs/backlog.md).
- `analysis/` imports `P6Names` and `matching_text` from `dalux/`, and nothing else of it.
- Verified on schedules and exports built in code only (`tests/test_site_links.py`).
