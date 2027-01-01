"""Week-over-week progress: what was done between two updates, set against what the earlier one announced.

W is an update of the schedule and W-1 the one before it. The week is the time between their data dates.

Example. W-1 is dated Monday 5 January 08:00, W Monday 12 January 08:00. W-1 announces for that week:
activity A starts on the 6th and finishes on the 8th; activity B, under way, finishes on the 9th. It also dates the
start of activity C on the 12th at 08:00, which opens the next week. So three commitments are made: the start of A,
the finish of A, the finish of B. In W, A has started but is not complete, and B is complete. PPC (Percent Plan
Complete) is 1 start kept of 1 (100 %), 1 finish kept of 2 (50 %), 2 commitments kept of 3 (66.7 %).

Read in this order:

1. ``commitments``: what W-1 announced for the week, and which of it W shows done.
2. ``ppc``: those commitments counted, one point per week, with the notes that qualify a point.
3. ``lookahead``: whether the plans made 1, 2, 4 and 8 updates earlier had already announced that week's work.
4. ``missed``: what was announced and not done, over all the updates.
5. ``milestones``: the forecast date of each milestone, update after update (milestone trend analysis, MTA).
6. ``variances``: how far the dates moved since the earlier updates.
7. ``delta``: the % complete and the hours each activity gained in the week.

``renumbering`` finds the activities whose Activity ID changed, which the week reads as deleted and new.

docs/formulas.md, "4. Progress", gives every formula and the tests that hold it.
"""

from .commitments import committed, committed_milestones, unplanned_work
from .delta import (
    linked_progress_delta,
    progress_delta,
    progress_of_code,
    progressed_tasks,
    project_progress,
    rollup_delta,
)
from .lookahead import LOOKAHEAD_COLUMNS, LOOKAHEAD_HORIZONS, lookahead_of_week, lookahead_series, planned_for_week
from .milestones import (
    baseline_date_and_gap,
    codes_to_follow,
    milestone_codes,
    milestone_slips,
    milestone_trend,
    milestones_against_baseline,
    plotted_trend,
)
from .missed import missed_commitments, past_late_dates
from .ppc import PPC_WEEK_DAYS, RENUMBERED_SHOWN, kept_count, percent_kept, ppc_counts, ppc_of_week, ppc_series
from .renumbering import renumbered_by_guid_or_task_id
from .variances import (
    VARIANCE_COLUMNS,
    activity_finish_shift,
    date_variances,
    finish_shift_since_first,
    moved_variances,
)

__all__ = [
    "LOOKAHEAD_COLUMNS",
    "LOOKAHEAD_HORIZONS",
    "PPC_WEEK_DAYS",
    "RENUMBERED_SHOWN",
    "VARIANCE_COLUMNS",
    "activity_finish_shift",
    "baseline_date_and_gap",
    "codes_to_follow",
    "committed",
    "committed_milestones",
    "date_variances",
    "finish_shift_since_first",
    "kept_count",
    "linked_progress_delta",
    "lookahead_of_week",
    "lookahead_series",
    "milestone_codes",
    "milestone_slips",
    "milestone_trend",
    "milestones_against_baseline",
    "missed_commitments",
    "moved_variances",
    "past_late_dates",
    "percent_kept",
    "planned_for_week",
    "plotted_trend",
    "ppc_counts",
    "ppc_of_week",
    "ppc_series",
    "progress_delta",
    "progress_of_code",
    "progressed_tasks",
    "project_progress",
    "renumbered_by_guid_or_task_id",
    "rollup_delta",
    "unplanned_work",
]
