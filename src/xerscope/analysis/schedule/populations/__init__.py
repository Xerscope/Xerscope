"""Which activities and relationships a schedule check counts, and which of them it flags.

Every check is a ratio: the flagged rows over a population. The checks of ``p6/``, ``dcma/``, ``decm/`` and
Integrity build both from the pieces here, so that "not complete" or "has a predecessor" means one thing
everywhere. A piece answers in one of two ways: a True / False per row, which a check combines with ``&``,
``|`` and ``~``, or the rows themselves.

Example. A file has 10 activities: 3 completed, 1 level of effort, 2 milestones, one of which is completed.
A check of missing predecessors starts from all 10. Leaving out the completed ones leaves 7, leaving out the
level of effort leaves 6, leaving out the milestones leaves 5 (one of the two had already left). These 5 are
the population. If 1 of them is the successor of no relationship, the check flags it: 1 of 5, 20 %. The funnel
keeps each step with the rows it removed, so the reader of a result can see why the population is 5 and not 10.

Read in this order:

1. ``exclusions``: the named ways to leave activities out ("completed", "level of effort", ...).
2. ``funnel``: a population built one step at a time, each step with the text it follows.
3. ``activities``: what a check asks of an activity (predecessor, successor, constraint, the finish driver).
4. ``relationships``: the same for links (driving links, lags, out-of-sequence progress).
5. ``progress_dates``: forecast and actual dates against the status date.
6. ``flagged_rows``: the columns and the reason shown for a flagged row.
7. ``notes``: what a check says about the activities it cannot judge.
"""

from .activities import (
    constrained_by,
    finish_driver,
    has_predecessor_in_project,
    has_successor_in_project,
    joined_sorted,
    values_of,
    with_baseline,
)
from .exclusions import EXCLUSIONS, Exclusion, as_flag, without
from .flagged_rows import ACTIVITY_COLS, LINK_COLS, flagged_activities, flagged_relationships, open_end_reason
from .funnel import STEP_SOURCES, Funnel, Step, activity_funnel
from .notes import no_float_note, not_judged_note, successors_elsewhere_note
from .progress_dates import DATE_GRAINS, actual_after, at_grain, forecast_before, forecast_blank, invalid_date_reason
from .relationships import (
    has_driving_predecessor,
    has_driving_successor,
    lag_flagged,
    links_between,
    predecessors_ahead,
)

__all__ = [
    "ACTIVITY_COLS",
    "DATE_GRAINS",
    "EXCLUSIONS",
    "LINK_COLS",
    "STEP_SOURCES",
    "Exclusion",
    "Funnel",
    "Step",
    "activity_funnel",
    "actual_after",
    "as_flag",
    "at_grain",
    "constrained_by",
    "finish_driver",
    "flagged_activities",
    "flagged_relationships",
    "forecast_before",
    "forecast_blank",
    "has_driving_predecessor",
    "has_driving_successor",
    "has_predecessor_in_project",
    "has_successor_in_project",
    "invalid_date_reason",
    "joined_sorted",
    "lag_flagged",
    "links_between",
    "no_float_note",
    "not_judged_note",
    "open_end_reason",
    "predecessors_ahead",
    "successors_elsewhere_note",
    "values_of",
    "with_baseline",
    "without",
]
