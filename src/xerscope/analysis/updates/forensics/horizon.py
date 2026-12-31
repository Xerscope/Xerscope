"""Where the replanning of a week falls: in the weeks the team is preparing, or further out.

Example: the status date is Monday 9 March and the lookahead 6 weeks, so the limit is Monday 20 April. A revised
duration of an activity starting in March is "within the lookahead"; one of an activity starting in June is
"beyond the lookahead". The table counts changelog rows: with 1 row of the first and 3 of the second,
``beyond_pct`` is 75.

The lookahead is where a Last Planner team makes work ready; revisions mostly beyond it reshape the far plan
(docs/formulas.md, "Half-step reading of a week", "Where the revisions fall": the source, and what is xerscope's
reading).
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ..changelog import changelog
from .steps import STEPS

WITHIN_LOOKAHEAD = "within the lookahead"
BEYOND_LOOKAHEAD = "beyond the lookahead"
HORIZON_COLUMNS = ["step", WITHIN_LOOKAHEAD, BEYOND_LOOKAHEAD, "beyond_pct"]


def revisions_by_horizon(old: Snapshot, new: Snapshot, lookahead_weeks: float) -> pd.DataFrame:
    """Non-progress revisions of the week by step, split by where the revised activity sits in time.

    One row per step after progress, then ``all``: the changelog rows the step carries that name
    an activity, ``within the lookahead`` when the activity starts on or before the later status
    date plus ``lookahead_weeks`` (work under way included), ``beyond the lookahead`` otherwise;
    ``beyond_pct`` the share beyond. A row without an activity or a start is left out.
    """
    log = changelog(old, new)
    starts = _start_of_each_row(log, old, new)
    limit = _lookahead_end(new, lookahead_weeks)
    # both False for a row without a start, or without a status date
    is_within = starts <= limit
    is_beyond = starts > limit
    rows = []
    for step in STEPS[1:]:
        is_revision = step.is_carried(log)
        within = int((is_revision & is_within).sum())
        beyond = int((is_revision & is_beyond).sum())
        rows.append(_horizon_row(step.name, within, beyond))
    rows.append(_total_row(rows))
    return pd.DataFrame(rows, columns=HORIZON_COLUMNS)


def _start_of_each_row(log: pd.DataFrame, old: Snapshot, new: Snapshot) -> pd.Series:
    """Start of the activity each changelog row names: the later update's, the earlier one's when deleted since."""
    starts = new.by_code["start"].combine_first(old.by_code["start"])
    return log["task_code"].map(starts)


def _lookahead_end(new: Snapshot, lookahead_weeks: float) -> pd.Timestamp:
    """Return the later status date plus the lookahead, NaT without a status date."""
    if new.data_date is None:
        return pd.NaT
    return new.data_date + pd.Timedelta(weeks=lookahead_weeks)


def _total_row(rows: list[dict]) -> dict:
    """Return the ``all`` row: the counts of the steps, summed."""
    within = sum(row[WITHIN_LOOKAHEAD] for row in rows)
    beyond = sum(row[BEYOND_LOOKAHEAD] for row in rows)
    return _horizon_row("all", within, beyond)


def _horizon_row(step: str, within: int, beyond: int) -> dict:
    """One row of the table; ``beyond_pct`` is missing when nothing was revised."""
    total = within + beyond
    return {
        "step": step,
        WITHIN_LOOKAHEAD: within,
        BEYOND_LOOKAHEAD: beyond,
        "beyond_pct": 100 * beyond / total if total else None,
    }
