"""What changed between two updates of one project: one row per change.

An update is one XER file of the series. Activities are matched by Activity ID, calendars by name. A row says what
changed (``category``, ``change``), on which activity (``task_code``, ``task_name``, ``wbs_code``) and field, the
value ``before`` and ``after`` as text, and ``delta``, the size of the change, with its ``unit``: working days (wd)
of the activity's calendar for dates, durations and float (of the project calendar for the two dates of the project),
points (pts) for % complete, hours (h) or units for resources.

Sign of ``delta``. A start, a finish or the forecast finish of the project: working days gained (+) or lost (-), so
a date that goes later reads negative, as the finish variances do. The status date: the working days elapsed between
the two updates. Every other row: after minus before.

Example, on a Monday to Friday calendar. W-1 (status date Monday 2 March) plans A, Excavate, from 2 to 6 March,
then B, Pour slab, 5 days, from 9 to 13 March. In W (status date Monday 9 March) A is complete as planned, and B
has been given 7 days, so it finishes on Tuesday 17 March. Among the rows of ``changelog(W-1, W)`` (the times left
out of the dates):

=========  ============================  =========  ===========  ========  =====
category   change                        task_code  before       after     delta
=========  ============================  =========  ===========  ========  =====
Project    status date                              2 March      9 March   +5
Project    forecast finish                          13 March     17 March  -2
Durations  original duration changed     B          5            7         +2
Durations  remaining duration increased  B          5            7         +2
Progress   finished                      A          Not started  Complete
Dates      finish moved                  B          13 March     17 March  -2
=========  ============================  =========  ===========  ========  =====

Read in this order:

1. ``comparison``: ``changelog``, the list of everything that is compared.
2. ``rows``: what one change holds, and the table the changes make.
3. ``calendar_ids``: the calendars of W written under the numbers of W-1, before anything is compared.
4. What is compared: ``project`` (the project's totals, calendars and scheduling options), ``tasks`` (added,
   deleted, renamed, moved), ``work`` (durations and progress), ``dates`` (dates, float and constraints),
   ``resources`` and ``links`` (relationships).
5. ``counts``: the rows counted, for one pair of updates or for every week of the series.

docs/formulas.md, "5. Changelog", gives the condition of every row and the tests that hold it.
"""

from .calendar_ids import with_earlier_calendar_ids
from .comparison import changelog, constraint_changes
from .counts import (
    CALCULATED,
    RETROACTIVE_ACTUALS,
    category_totals,
    count_changes,
    forecast_finish,
    headline_counts,
    plan_changes,
    summary,
    weekly_change_counts,
    weekly_change_matrix,
)
from .dates import DATE_INPUTS, total_float_change_wd
from .links import Link, PairedLinks, PairLinks, links_by_pair, links_compared, pairs_compared
from .rows import CATEGORIES, COLS
from .work import is_without_physical_progress

__all__ = [
    "CALCULATED",
    "CATEGORIES",
    "COLS",
    "DATE_INPUTS",
    "RETROACTIVE_ACTUALS",
    "Link",
    "PairLinks",
    "PairedLinks",
    "category_totals",
    "changelog",
    "constraint_changes",
    "count_changes",
    "forecast_finish",
    "headline_counts",
    "is_without_physical_progress",
    "links_by_pair",
    "links_compared",
    "pairs_compared",
    "plan_changes",
    "summary",
    "total_float_change_wd",
    "weekly_change_counts",
    "weekly_change_matrix",
    "with_earlier_calendar_ids",
]
