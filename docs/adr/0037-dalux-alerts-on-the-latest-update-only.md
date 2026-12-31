# ADR-0037: Dalux alerts read against the latest update only, from the creation date

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-22 |
| Scope | `src/xerscope/analysis/site_alerts.py`, `src/xerscope/config.py` (`site_item_max_open_days`), `src/xerscope/cli.py` (`dalux --xer`), `src/xerscope/app/views/site_items.py` |
| Sources | the maintainer's decisions of 2026-12-21 and 2026-12-22 (creation date and not deadline; 14 days, adjustable; the latest XER only). No standard defines these alerts |

## Context

Items are linked to activities (ADR-0036). An export is a picture of one day: the status an item had at an
earlier update is not in it, so setting today's items against an old update would date them wrongly.

## Decision

- **One update, the latest.** `--xer` takes a file, or a folder of which only the update of latest data
  date is read against the items. A folder with an undated file is refused: its latest is not known.
- **DX-01**: open item, activity finished in P6. Compared by day, an item created up to the actual finish asks
  to check that finish; one created later reads as a finishing or handover item.
- **DX-02**: open item created more than 14 calendar days before the data date (`--max-open-days`), activity
  not finished and on the longest path (`analysis/longest_path.py`: P6's, else recalculated).
- **Several candidates**: an alert only when each of them would raise it; else the item says the activity is
  to choose. An item of unknown status, not linked, or without the creation date it needs is counted as not
  judged, never as clean. So is one DX-02 could not be read on: without a longest path, unless it was created
  within the limit; without a status date, when an activity of it is on the path.
- These alerts enter no P6, DCMA or DECM score.

## Options considered

| Option | Limit |
|---|---|
| Every update of the series | needs one export per update; refused by the maintainer |
| The item's deadline | refused by the maintainer |
| **The latest update and the creation date (chosen)** | no trend from one week to the next |

## Consequences

- An open item does not prove the activity unfinished: the message asks for a check.
- An export of another day than the data date is read, and the gap in days is said.
- Verified on schedules and exports built in code only (`tests/test_site_alerts.py`).
