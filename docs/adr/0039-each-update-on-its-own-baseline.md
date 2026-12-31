# ADR-0039: Each update is read against its own baseline, and the user chooses the latest update's

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-22 |
| Scope | `src/xerscope/analysis/evm.py` (`evm_series_on_own_baselines`, `update_and_previous`), `analysis/ev_anomalies.py`, `analysis/baseline.py` (`KIND_PICKED`); `app/baselines.py` (`baseline_for`), `app/baseline_window.py`, `app/window_draft.py`, `app/baseline_warnings.py`, `app/state.py`, `app/views/earned_value.py`, `gantt.py`, `report.py`; `report/figures.py`, `report/month.py` |
| Sources | The maintainer's decision of 2026-12-22: the baseline is asked for, the choice serves the latest update alone, and each file is true at its status date; Oracle P6 Professional help, "Copy Project Options dialog box" (a copy of the project carries its baselines); Lipke, MetSIG webinar 2007 ("information is always lost with a new baseline") |

Supersedes in part ADR-0018: the origin of the series read by Earned value, its "P6 view" switch, and the
default choice of the Baseline window. The kinds, the sources and the rule of the checks stay.

## Context

A baseline is reworked until it is frozen and may be made again after. The P6 project id does not tell which
one is in force: a weekly copy of the project carries the same baseline under a new id, and a pointer can name
a draft. Two behaviours did not fit:

- Earned value measured the whole series against the baseline of the first update, a draft in many series. On
  the demo, on the current-dates basis, the latest update reads SPI 0.68 against the first version of the plan
  and 0.93 against the last one before it: the same hours earned, another plan.
- The window opened with a choice already made, which Done confirmed without a decision.

## Options considered

| Option | Cost | Limit |
|---|---|---|
| Keep the origin of the series, let the user pick it | small | still gives the earlier updates a plan they did not have |
| A baseline and the update it applies from, one period after another | a period to enter for each baseline | the user has to date every baseline again at each session |
| **Each update on its own baseline; the one picked serves the latest update (chosen)** | the origin and the switch removed | an earlier update whose baseline is not at hand has no figure |

## Decision

- **An update is read against its own baseline** (`baseline_for`): the one its file holds, or the one it names
  read from the P6 XML export. "Planned dates in each file" are each update's own too.
- **A baseline picked in the window** (a separate file, a loaded update, also as the fallback) applies to the
  latest update alone, kind `picked`. So does "None": it is said of the latest update. Whatever is picked, the
  earlier updates are looked for in their own file and in the export at hand; one without its baseline there is
  left blank.
- **The baseline of an update stays with it** (the maintainer's decision of 2026-12-23: the baseline selection follows
  the chain, its file included). The one each update is measured against, picked in the window or found in the export,
  is kept with its contents as soon as it is chosen (`app/kept_baselines.py`), by project code and status date. An
  export of the next week written under the same name, or deleted, changes no closed week. An update keeps at most one picked (a pick, or a fallback) and at most one
  found, so that a visit to the per-file mode loses neither. Outside that mode the one picked is read, else the one
  the file names (held, or found and kept); in it the one the file names, else the one picked. A probable one gives
  way to the exact one an export brings later. "None" and planned dates are not kept. What anonymizes a download reads the baselines kept too.
  An update taken out of the series (unticked, or its file gone) takes its kept baseline out of the session's memory, as
  its own file: ticked again, it is measured on its baseline only if its file names one at hand. A folder that cannot be
  read at all loses none: the reader removed nothing.
- **The window asks.** Nothing is chosen beforehand, save the file a server names (`XERSCOPE_BASELINE`), and
  Done waits for the choice; "None" is one, a separate file not given yet is not. Another choice of files asks
  again, and proposes the last choice beside its date without ticking it. In a P6 XML export the baseline
  is picked among those it holds, starting on the one the latest update names.
- **A change is told, never applied**: the window says when the latest update names another baseline than the
  update before it, and with the export whether it is a copy or another plan.
- **No difference is read across two plans**: `baseline_changed` empties the change since the previous update
  and the weekly anomalies.

## Consequences

- Earned value of an update equals P6's for that update, whichever update is shown after.
- A cumulative index over several baselines is not one trend. The series says so, and the points are each true
  at their own date.
- SPI (4 weeks) reads no baseline (the maintainer's decision of 2026-12-23: the updates are a chain, each one in
  force from its status date to the next one's): a week is asked the work its opening update had left, at its own
  dates, and earned what the next update reports (`analysis/week_by_week.py`). A new update never changes a week
  already closed. It says whether each schedule was held; a delay put into the next schedule does not show in it.
- With a baseline picked for the latest update only, the pace of the last four weeks is empty: it needs
  the baselines of the updates that open these weeks (the P6 XML export). SPI since the baseline
  (`gains_since_baseline`) needs the latest update alone.
- One separate file is held at a time: an XER picked as the baseline takes the place of the export the earlier
  updates are looked for in, and they are blank.
- The choice lives in the session. `xerscope report --baseline` still reads every update against the file named.

## Verification

`tests/test_own_baselines.py` (hand values), `tests/test_baseline_per_page.py`, `tests/test_baseline_choice.py`,
`tests/test_baseline_of_earlier_updates.py`, `tests/test_kept_baselines.py`, `tests/test_week_by_week.py` (hand values).
