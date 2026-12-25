# ADR-0057: An event is typed to calculate its effect, and not kept

| | |
|---|---|
| Status | Proposed (a question to the maintainer is open, see Decision) |
| Date | 2026-12-25 |
| Scope | `src/xerscope/analysis/schedule/event_fragnet.py`, `tests/test_event_fragnet_blind.py`; the page to come that takes the event |
| Sources | UFGS 01 32 01.00 10 (August 2026), 3.8.3 and 3.8.5; NJDOT Construction Scheduling Manual 2013, 8.2; Oracle P6 Professional 24 help, "Start on or after constraint"; ADR-0033, which kept events out |

## Context

"What does this event do to the finish?" is asked in every claim and in most site meetings. UFGS 3.8.5 answers it with
"a sequence of new activities that are proposed to be added to the project schedule", on which the dates are calculated
again. The event is in no P6 export: somebody has to type it.

ADR-0033 keeps "events, evidence, contracts and notices" out, because they are "entered and confidential records, and
xerscope reads files and stores nothing". The reason is about records that are kept. An event typed for one
calculation need not be one.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Stay out | none | the planner redoes it in P6 for each question: a copy of the project, the activities, the links, F9 |
| A file of events, read and written by xerscope | a format, its checks, its place on the disk | a store of confidential records, which ADR-0033 refuses |
| **An event typed, not kept (chosen)** | one small module on the tables of the model | typed again in another session, unless the planner kept what was downloaded |

## Decision

- An event may be typed to calculate its effect. It lives in the session. The app writes it to no file and to no log;
  it leaves only in what the planner downloads.
- Evidence, notices and contract clauses stay out, as ADR-0033 decided.
- The event is inserted in a copy of the plan as new activities in sequence. No task, link, constraint or option of the
  plan changes: UFGS 3.8.3, "no other changes may be incorporated into the schedule being used to justify the time
  impact"; NJDOT 8.2, "Existing relationships and activities should be left intact wherever passable".
- Its links are finish to start without lag. No source settles this: it is xerscope's choice, the simplest that ties
  the event to all its predecessors and successors.

**Question to the maintainer.** Does "typed, not kept" stand beside ADR-0033, or do events stay out of xerscope
altogether? Accepted, this record replaces the word "events" in the last line of ADR-0033's Decision, and nothing else in it.

## Consequences

- `with_event` returns a new snapshot and keeps nothing: holding the event, and forgetting it, is its caller's part.
- No page takes an event yet. The one that will must hold it in the session only, and say so to the planner.
- The engine is not changed: it schedules the plan with the event as any other plan.
- An event that cannot be read on the plan is refused with a reason (`EventError`), never corrected in silence.

## Verification

`tests/test_event_fragnet_blind.py`: the activities and links added, the dates calculated by hand, the plan given left as
it was, one message per refusal. That the app writes and logs nothing of an event is to be held by a test with the page.

## References

- Related: ADR-0003 (identity by `task_code`), ADR-0007 (the CPM engine), ADR-0033 (the slip by activity code),
  ADR-0049 (the folders of `analysis/`).
