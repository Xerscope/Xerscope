# ADR-0041: Earned Schedule min-max read on P6 data, each activity on its own calendar, counted on the project calendar

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-23 |
| Scope | `src/xerscope/analysis/earned_schedule_min_max.py`, `src/xerscope/app/views/earned_value.py` (`show_earned_schedule_min_max`), `src/xerscope/analysis/evm.py` (`date_after`) |
| Sources | Ballesteros-Pérez et al., "Earned Schedule min-max: Two new EVM metrics for monitoring and controlling projects", Automation in Construction 103 (2019) 279-290, equations (1) to (5); the maintainer's decisions of 2026-12-23 (one published source applied alone; P6's Activity % Complete; calendars with weather days and holidays respected; the project figures on the project calendar; WBS summaries out; level of effort optional) |

## Context

An indicator enters xerscope only when one published, peer-reviewed source defines it, applied alone, so
that the number stands before a client who challenges it. The article defines ESmin, ESmax and their two
forecasts on a network of activities counted "in working days", with a planned start, a planned duration, a
percentage of completion and a baseline slack per activity. A P6 export holds more than that: several
calendars, three kinds of percentage, level of effort and milestones, a Total Float that follows
constraints and progress. The article settles none of these.

## Options considered

| Question | Options | Limit of the ones not chosen |
|---|---|---|
| Calendars, placing an activity | **on its own baseline calendar (chosen)**; on the project calendar; no figure with more than one calendar | the project calendar misplaces an activity planned on a weather calendar or across a shutdown; refusing several calendars leaves most real schedules without a figure |
| Calendars, counting the project figures | **on the update's project calendar (chosen by the maintainer)**; in plan time, the clock of the Earned Schedule of the same page | in plan time, next to a calendar that works the lunch break or the weekend, five days of a Monday-to-Friday activity read more than five days, and a predecessor finished on Friday evening stands two days before its successor due on Monday morning |
| Percentage of completion | **Activity % Complete (chosen)**; Performance % of the earned value | the Performance % follows an earned value technique (0/100, 50/50), which is not the progress of the activity's duration |
| Slack | **the Total Float the baseline's file stores (chosen)**; late start − early start recomputed without constraints | a recomputed float is a number P6 does not show |
| Level of effort | **left out, a switch brings it back (chosen)**; always in; always out | one spanning the project sets ESmin by itself; the article takes all activities |
| Milestones | **measured as activities of no duration (chosen)**; left out | the article takes all activities and nothing in it excludes a zero duration |

## Decision

The equations are the article's, unchanged. The inputs are read as follows.

- SD_i and d_i: P6's BL Project Start and the baseline's original duration. PC_i: the update's Activity %
  Complete, 100 % once the activity is complete. s_i: the Total Float stored in the baseline's file.
- ES_i is a date: the baseline start moved by PC_i × d_i on the activity's baseline calendar; ES_i + s_i is
  that date moved by the float on the same calendar. Both are then counted in working days of the update's
  project calendar from the plan start, as PD and AT; the finishes are moved on the same calendar.
- Measured: the baseline activities the update holds, with a baseline start and duration; milestones in,
  WBS summaries out, level of effort (in either file) out unless asked.
- No finish is forecast from an ES at or past PD: nothing of the plan is left on that path, and a late
  position past the plan finish comes from a float counted to a later date.
- A position on a boundary between two working periods is the end of the earlier one, except the late
  position of an activity with no progress, a late start. A tie goes to the first Activity ID in text order.
- The article's combined ESmin-max forecast is not computed: its weight has no published value.
- A baseline exported under way does not hold the article's slack for its started activities: the page
  counts them and warns.

## Verification

`tests/test_earned_schedule_min_max_blind.py`: the article's Figure 1 (ES_i = 3, 6, 5, 7, 8; ESmin = 5,
ESmax = 7; forecasts at 11 and 9 days), each equation on hand cases, the calendars (weather days, a
holiday, a shutdown, a weekend crew), the population and the boundary rule.

## Consequences

- With one calendar, a baseline made before the start and no level of effort, the figures are the
  article's. Elsewhere they are the article's equations on the readings above, each written in
  docs/formulas.md 3.1.
- The project calendar is not every activity's own: a crew that works when it does not (a weekend) gains
  no position until it opens again, and on a project calendar that works the weekend a week of a
  Monday-to-Friday activity spans seven days.
- The page counts on two clocks: the Earned Schedule in plan time, this reading on the project calendar.
  Their AT and PD can differ on a schedule with several calendars.
- AT is counted from the plan start, the earliest baseline start, as the Earned Schedule's; the article
  counts it from the start of the project. The forecast finishes do not depend on it.
- The Total Float of P6 follows the constraints and the Must Finish By of the baseline: a negative float
  moves an activity earlier than its planned position.
- The task-code filter of the page narrows the activities measured; the floats stay those of the whole
  network.

## References

- Ballesteros-Pérez, P., Sanz-Ablanedo, E., Mora-Melià, D., González-Cruz, M.C., Fuentes-Bargues, J.L.,
  Pellicer, E. (2019). Automation in Construction 103, 279-290. doi:10.1016/j.autcon.2019.03.016.
- docs/formulas.md 3.1; docs/formula-sheet.md, "Earned Schedule min and max".
