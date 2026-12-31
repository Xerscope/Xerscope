# ADR-0033: The slip due to progress read by activity code: own delays replayed alone and together

| | |
|---|---|
| Status | Proposed (implemented on its branch; Accepted when the maintainer merges it) |
| Date | 2026-12-21 |
| Scope | `src/xerscope/analysis/delay_by_code.py`, `src/xerscope/analysis/forensics.py` (`progressed`, `finish_move_wd`), `src/xerscope/app/views/forensics.py`, `tests/test_delay_by_code.py`, `docs/formulas.md` 5.4 |
| Sources | AACE RP 29R-03 (rev. April 25, 2011) MIP 3.4, for the half-step only; no source settles the split by code, which is xerscope's reading |

## Context

The half-step (docs/formulas.md 5.1) says how many days progress cost in a week, not whose activities cost
them. On a schedule that holds every trade, a planner preparing or answering a claim needs that slip
by discipline or contractor. Three traps:

- a late activity pushes its successors: they must not be charged for it;
- two late activities on parallel paths move the finish once: adding them up counts it twice;
- a start-to-start successor follows the start of an activity, not its duration.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Apply the progress of one value after another, as the half-step does with the kinds of revision | small | the result depends on the order of the values, so it can be disputed; a pushed successor is charged |
| Own delay as extra duration only | small | wrong value behind a start-to-start link: found on a hand case, and on random networks with known delays |
| **Own delay in two parts, start and duration, each value replayed alone then all together (chosen)** | one module; a few recalculations per week and one per value | a reading of xerscope, with no P6 output to compare |
| Share the overlap between the values | small | a matter of contract and of expert opinion: no rule to code |

## Decision

- `own_delays` compares the earlier plan with the half-step from the start of the network and keeps, per
  activity, what it lost beyond what its predecessors allowed.
- Each value is replayed alone on the earlier plan, then every delay together. The page shows both, the
  overlap and the part not attributed. Nothing is shared out.
- The CPM engine is not changed: a wait is an inserted activity, before the start or before a finish that an FF or
  SF link holds, a lead a shorter lag, a duration `extra_hours`.
- Under Retained Logic, the finish of work complete in the half-step behind an open predecessor is not moved: it
  passes that predecessor's lag on to what follows.
- The code type is picked on the page, and nothing is computed before.
- Kept out of xerscope: events, evidence, contracts and notices. They are entered and confidential records,
  and xerscope reads files and stores nothing.

## Consequences

- The result does not depend on the order of the values.
- A value names who carries an activity, not who answers for the delay. The page says so.
- A replay computes early dates only (`cpm.early_dates`); the passes behind them run when an activity is As Late
  As Possible.
- The cost grows with the longest chain of delays in the period, about one recalculation per own delay along it,
  and with the number of values.
- To change the reading: what counts as an own delay is in `_OwnDelayReading`, how it is replayed in `_with_waits`
  and `_with_leads`; the two are independent.

## Verification

`tests/test_delay_by_code.py`: hand cases, and random networks whose injected delays are found again
against a forward pass written in the test, independent of the engine.

## References

- [docs/formulas.md](../formulas.md) 5.1 and 5.4.
- Related: ADR-0003 (identity by `task_code`), ADR-0007 (the CPM engine), ADR-0010 (traced numbers).
