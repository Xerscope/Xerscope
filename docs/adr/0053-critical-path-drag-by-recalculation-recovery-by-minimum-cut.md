# ADR-0053: Critical path drag by recalculation, recovery by minimum cut

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-25 |
| Scope | `src/xerscope/analysis/schedule/recovery/`, `src/xerscope/cli.py` (`recovery`) |
| Sources | J. van den Berg, "Drag and Drag Cost: What Your Schedule Isn't Telling You" (Substack, 2026); Wikipedia, "Critical path drag"; A. Lyaschenko, PM World Journal XIII-X (2024); M. Anholcer and H. Gaspars-Wieloch (2013) on the Kaufmann and Desbazeille algorithm; Luo, Jin, Ye, AAMAS 2024, arXiv 2404.10514 |

## Context

The longest path names the tasks that lead to the finish, not what each is worth. On the demonstration series, last
update, its longest task has 61 days left and is worth 3: another chain is 3 days behind it. The planner finds this out
by editing each task in P6 and scheduling again. "Primavera P6 shows total float and free float. It has no drag field"
(van den Berg). Two questions follow: what does each task, lag or date hold by itself, and which few tasks are to be
shortened to win a number of days.

## Options considered

| Option | Limit |
|---|---|
| The arithmetic of the published examples: the least of a task's duration and of the least total float in parallel | one calendar, finish-to-start links, no constraint |
| Recalculate every driving task at 0 | the same days, one recalculation per task: 33 to 40 s of processor time instead of 0.7 s on a public file of 4,217 tasks, 129 of them driving |
| **Recalculate only what every driving chain passes by (chosen)** | needs the network the forward pass really followed |
| For a list of tasks: the longest task of the path first | promises more than it gives as soon as two chains are close |
| For a list of tasks: a linear program | a solver, a new dependency; one time axis for all calendars, no rule of P6 on constraints or resources, so its answer is recalculated anyway |
| **For a list of tasks: a minimum cut, a day at a time, each step recalculated (chosen)** | "This does not guarantee the minimum total cost for k > 1" (Luo, Jin, Ye) |

## Decision

- The days a task holds are its critical path drag by the definition itself: "Set the activity's remaining duration to
  zero, reschedule, and see how far the Project finish moves." The units left of its assignments go with it, and its
  expected finish. The same is done with a lag (set to 0) and with a dated constraint (removed). The recalculation is the project's engine (ADR-0007), its options those of the file.
- Only what every driving chain passes by is recalculated. A change that another driving chain avoids cannot bring the
  finish forward: along that chain no date, duration or lag has changed. It is counted, not listed. Two exceptions
  are known: an expected finish that a finish link puts aside applies again without that link (Consequences), and a task
  at 0 loses its expected finish, so that its Mandatory Finish, if it has one, applies again.
- The network is read on the bounds the forward pass used, not on the driving links of P6: those leave out work done
  out of sequence and the finish links of work under way under Progress Override.
- A short list of tasks to shorten will be found by a minimum cut of that network, one day at a time, and each step
  recalculated. It is not built yet: `src/xerscope/analysis/schedule/recovery/` holds the first question only.
- That list shortens one task by 30 % of its remaining duration at most, unless the reader changes the value. No source
  gives a limit: it is a choice of xerscope, kept by the maintainer on 2026-12-26, and shown to the reader as one.

## Verification

`tests/test_finish_levers.py`: the two published examples (Wikipedia, van den Berg), hand calculations for the lags,
the constraints, expected and mandatory finishes, resource-dependent work and work done out of sequence; on seeded
networks, each task or lag listed wins the days of the network typed again with it at 0, and none left out wins one; the
forward passes are counted.

Once, outside the suite: on the 361 files of the held-out P6 corpus, every remaining duration, lag above 0 and constraint
was taken away in turn in the tables of the file, the file recalculated by the engine, and the days compared with the
table, lags from or to a complete task included. In the 172 files whose driving network holds no resource-dependent
work, all are the same: 552 durations, 246 lags (20 with a complete task at one end) and 25 constraints win days, none
is missing. In the 189 others, 9 of 806 are missing and the rest are the same.

## Consequences

- The figure is a recalculation, not an indicator with a formula of its own: ADR-0041 does not apply. Nothing is written
  to a schedule.
- The days of two rows do not add up: "Drag is not cumulative" (Lyaschenko).
- P6 shows no drag, so no P6 output can confirm a row; the same edit followed by F9 can.
- Work placed by the calendars of its resources can start later than what holds it. A task before it can win days that
  the table does not list; the command says so when there is such work.
- An expected finish that a finish link puts aside applies again when what comes before that link is shortened, and the
  task then has another duration: that change can win days that the table does not list. The command says so.
- The finish of a task that is As Late As Possible is set by what comes after it: it is refused as the milestone.

## References

- https://janvandenberg.substack.com/p/drag-and-drag-cost-what-your-schedule
- https://en.wikipedia.org/wiki/Critical_path_drag
- Lyaschenko, A. (2024). Project delivery plan optimisation metrics: Critical Path Drag and Activity Spread. PM World
  Journal, Vol. XIII, Issue X.
- https://arxiv.org/abs/2404.10514
- Anholcer, M. and Gaspars-Wieloch, H. (2013). Accuracy of the Kaufmann and Desbazeille algorithm for time-cost
  trade-off project problems. Przegląd Statystyczny, LX, 3.
- docs/formulas.md 5.7.
