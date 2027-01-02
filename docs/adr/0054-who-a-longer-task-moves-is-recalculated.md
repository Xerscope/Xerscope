# ADR-0054: Who a longer task moves is recalculated, one task at a time

| | |
|---|---|
| Status | Accepted |
| Date | 2027-01-02 |
| Scope | `src/xerscope/analysis/schedule/what_if/longer_task.py`, `src/xerscope/app/page/longer_task_section.py`, `docs/formulas.md` 5.6 |
| Sources | Oracle P6 Professional 24 help: Free Float, Total Float, Remaining Duration, Schedule Project (F9); CPM |

## Context

A planner looks at one task and asks which tasks move, by how much, if it lasts N working days longer. Total float says
how far the project finish is, free float whether an immediate successor moves. Neither says who moves beyond it. P6
answers by a longer Remaining Duration in a copy of the project, scheduled again.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| **One recalculation of the whole schedule (chosen)** | one run of the engine | one task at a time |
| Count the tasks downstream | instant | says who could move, not who does: float on the way stops a delay |
| Free float alone | none | says nothing beyond the immediate successor |
| Recalculate only what is downstream | smaller | a second engine, to be kept equal to the first to the minute |

## Decision

- `recalculate_longer` calls `cpm.schedule` once, that task alone made longer, and compares with the plan. No date the
  engine calculates is changed, nor is the file.
- A task is listed when its early finish is later by 1 working day or more of its own calendar. No source sets this
  threshold: it is xerscope's, and part of the definition, not a setting.
- A mandatory date is named only where the logic, lag included, goes past it and further than in the plan. The engine
  gives the hours past each such date (`Schedule.past_mandatory_hr`), read from the bounds of its forward pass. The
  total float of the work on the way was tried first: one date reached made every other one downstream look reached.
  The critical path test names every open task with a mandatory date, as dates that may absorb the delay; the sentence
  on the page states that the delay stops there.
- The question is refused, with its reason, for a task that has no duration to lengthen, and for an As Late As Possible
  task, which would start earlier. As Late As Possible tasks are listed when another task moves them.
- An expected finish in force on the task made longer is put aside, and the page says so: P6 would set the Remaining
  Duration back to it and no task would move, which answers nothing.
- The free float is given as the reason why no task moves only when it covers the days asked.
- Nothing is calculated before the reader asks.

## Consequences

- Lags, calendars, constraints and scheduling options are read as in any other recalculation.
- A task whose finish is held by a link or a date starts earlier, and the project can finish earlier with the work linked
  to its start. Both are shown as calculated.
- Resources are not levelled, which the page says each time.

## Verification

`tests/test_longer_task.py`, networks dated by hand, and `tests/test_longer_task_page.py`, the section on the two pages.

## References

- [docs/formulas.md](../formulas.md) 5.6.
- Related: ADR-0004 (working days of the activity's own calendar), ADR-0007 (the CPM engine), ADR-0049 (the folders of
  `analysis/`).
