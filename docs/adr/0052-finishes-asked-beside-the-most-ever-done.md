# ADR-0052: The finishes a plan asks for are read beside the most the site ever finished, and beside the baseline's busiest window

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-25 |
| Scope | `src/xerscope/analysis/against_baseline/completion_rate/pace.py`, `src/xerscope/analysis/schedule/finish_windows.py`, `src/xerscope/app/views/progress/pace.py` |
| Sources | GAO-16-89G, Schedule Assessment Guide (2015), p. 144; NDIA, Planning & Scheduling Excellence Guide (PASEG) v6.1 (2026), 10.4.8; Gabai, Haronian, Sacks, Miera and Cloyd, IGLC 34 (2026), doi:10.24928/2026/0149; the maintainer's decision of 2026-12-26 (a measure of xerscope's own may enter as a description of the file's past) |

**Amended 2026-12-31.** A usefulness test on the page changed how it is read; no count changed. The page is named
Completion rate and uses the terms of PASEG v6.1, 10.4.8: forecast finishes, highest and average actual rate, highest
baseline rate. In the code `asked` is now `forecast_finishes`, `best` `highest_actual_rate` and `baseline_most`
`highest_baseline_rate`; "Held before" reads "Within the highest actual rate", "Planned, never held" "Above the highest
actual rate", "Never held, nor planned" "Above the highest actual and baseline rates". The parts are ordered by total
float, those with the most forecast finishes at 0 or less first, then by the lowest float: the former order, by word
then by the finishes above the best so far, put first parts whose delay does not move the finish. One sentence gives the
rates of the weeks picked and what came of the last forecast that is over. The ratio to the average and the finishes
already due are in the CSV only. The rest of this record keeps the words of its date.

## Context

A recovery update keeps the finish by moving late work into the next weeks. Every bar looks possible alone, and no page
said that those weeks ask for more finishes than the site ever made. PPC judges last week, Earned value the whole past.

Two public guides ask for the comparison. GAO: "if on average 15 detail activities have been accomplished per 2-week
period yet forecasts imply that 30 detail activities need to be completed every 2 weeks to finish on time, the schedule
is most likely unrealistic." PASEG: "Programs should identify potential bow waves by comparing historical monthly
completion rates to forecasted monthly completion rates." Gabai et al. publish the same ratio on work in progress, "the
ratio between the peak planned WIP and the demonstrated capability", 116 / 35 = 331 %. None gives a threshold, says
which past window to read, or tells a ramp that was planned from a wave of late work.

## Options considered

| Option | For | Limit |
|---|---|---|
| The ratio to the average alone | published | needs a threshold nobody gives; an ordinary ramp doubles the average |
| What is asked against the best window so far, alone | "never done" is a fact anyone can check | true on 105 of 180 simulated dates (58 %) of plans kept to the day, where nothing is wrong |
| **Both, with the baseline's busiest window beside them (chosen)** | tells a planned ramp from a wave: "nor planned" was never read on those 180 dates | needs a baseline for its strongest word, and two guards |
| A probability from the past weekly finishes | one figure | assumes that the past pace repeats; no calibration on site schedules |

| Question | Choice | Limit of the others |
|---|---|---|
| Length of a past window | the working minutes of the window to come, on the project calendar | the same calendar days call a holiday fortnight a bad pace |
| Where a past window ends | on any finish | calendar months hide a peak across two of them |
| Tasks counted | all but milestones and level of effort, in the update and in the baseline | PASEG: level of effort and summary tasks "may mask the performance of the discrete tasking" |

## Decision

For each window of 4, 8 and 13 weeks from the status date the page gives the finishes asked, those already due, those of
tasks the baseline lacks (PASEG: "Every task in the schedule has to be baselined for the chart to be useful"), the last
window, the average, the best so far, the baseline's busiest window and the ratio to the average. One word sums them up;
its table is in docs/formulas.md 4.

The best window, the baseline's busiest window, the words and the two guards are xerscope's, and the page says so. The
guards silence a comparison and never raise one: two windows of history, because the best of a single one would be
compared with itself, and ten finishes on each side. They are constants of `pace.py`, not settings of `config.py`: they
define the words, and the page, its limits and the guides explain the words with these numbers. A setting would let the
code and those texts disagree.

ADR-0041 lets an indicator in when one published, peer-reviewed source defines it: here the comparison and the ratio
are published, the best window and the words are not. The maintainer decided on 2026-12-26 that such a measure may enter
as a description of the file's past, the words "Never held, nor planned" included, on these conditions:

- the counts come first: in the table the three counts compared stand before the word;
- the limits are written: on the page, under "What this page does not say";
- no score and no verdict: no pass or fail, no colour, no threshold on the ratio;
- nothing of it in the monthly report nor in the Power BI export.

By part of the work, over one window, the same comparison is made on the tasks of each WBS level 1 or of each value of a
task code. A baseline task counts in the part the update gives it, so that a task recoded since is planned and asked in
the same part; one deleted since counts in the part the baseline's file gives it, so that a deletion does not lower what
was planned. The parts asked for more than they ever did come first, the unplanned ones before the planned ramps. Gabai
et al. read a capability phase by phase; these parts, the place of a baseline task and the order are xerscope's
(docs/formulas.md 4).

## Consequences

- "Held before" is no green light: the best window may be other work, a crew that has left, or finishes typed on one date.
- "Nor planned" can come from work added, split or renumbered since the baseline: the column beside it counts them.
- A baseline made again after the delay already holds the wave, and reads "Planned".
- Parts are matched by name. After a WBS or a code value is renamed, the baseline's tasks deleted since count in no part
  shown, and the new name can read "nor planned" where the whole project reads "Planned". The page says it.
- `asked` goes by date, as a P6 filter does, the windows by working time. A finish in the time off right after the status
  date (a Saturday, after a Friday evening) is asked, but no window that starts there holds it: with such finishes, a
  plan kept to the day can read "nor planned". The page says it.
- The average runs from the first actual start: one early task lowers it.
- On a site on time on average but not to the day the last word still appears: 1 to 3 % of simulated readings.
- Nothing published shows that using the reading shortens a project. Gabai et al. leave the effect on performance to
  "future research".

## Verification

`tests/test_pace.py`: GAO's 30 against 15 and Gabai's 116 against 35 on hand-built schedules; the bounds of the windows,
of the guards and of each word; a shutdown; relations (every task twice, every date a week later, a plan kept to the
day never reads "nor planned" when nothing finishes on a day off); the finishes of a day off right after the status
date, which break that relation; the page with and without a baseline. `tests/test_pace_by_part.py`: each part against
its own past, the part of a baseline task deleted, recoded or renamed with its WBS since, the order of the parts, the
counts that add up to the project's, the page. No P6 report computes these figures: no comparison with P6 exists.

## References

- United States Government Accountability Office (2015). Schedule Assessment Guide: Best Practices for Project
  Schedules, GAO-16-89G, p. 144.
- NDIA Integrated Program Management Division (2026). Planning & Scheduling Excellence Guide, version 6.1, 10.4.8.
- Gabai, Haronian, Sacks, Miera, Cloyd (2026). Proc. 34th Annual Conference of the International Group for Lean
  Construction. doi:10.24928/2026/0149.
- docs/formulas.md 4, "Completion rate".
- Related: ADR-0041 (an indicator from one published source), ADR-0049 (the folders of `analysis/` and `app/views/`).
