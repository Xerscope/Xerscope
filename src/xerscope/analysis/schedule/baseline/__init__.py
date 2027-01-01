"""The baseline: the reference plan each weekly update is measured against, one row per activity.

It answers: for the activity that carries this Activity ID, when was it planned to start and to finish, with
how many labour hours and at what cost? It is read from a baseline project (an XER or P6 XML export: the
contract baseline, say), or, for a file that is its own baseline, from the planned dates of the update itself
(``Baseline.planned``).

Example. The baseline plans A1000 from Monday 2 to Friday 6 March with 40 labour hours; its assignment is
budgeted at 2000 and it has an expense of 500. The baseline row of A1000 is then ``bl_start`` 2 March,
``bl_finish`` 6 March, ``bl_labor_hr`` 40, ``bl_cost`` 2500. An update that finishes A1000 on 11 March is
measured against 6 March. An activity of the update with no row, B2000 added since, has no baseline date
and earns nothing.

Two sets of dates, as in P6. ``bl_start`` / ``bl_finish`` are its "BL Project Start / Finish", which variances
and schedule checks compare against. ``ev_start`` / ``ev_finish`` / ``ev_labor_hr`` are what earned value
spreads. Which dates of the baseline activity each takes is the admin setting "Earned value from a baseline
use" (``EV_BASES``). Sources in docs/formulas.md, "3. Earned value".

Read in this order:

1. ``plan``: ``Baseline``, and how one is built.
2. ``activity_rows``: the dates and hours of each activity.
3. ``costs``: the budgeted cost, and the assignments with their dates.
4. ``from_file``: the P6 Project Baseline held by the update's file; how a baseline is named and dated.
5. ``pointers``: which updates name which Project Baseline.
6. ``same_plan``: whether two baselines ask for the same thing.
7. ``renumbering``: activities whose Activity ID changed since the baseline or an earlier update.
8. ``parts``: a baseline cut down to some of its activities.
9. ``kinds``: how the baseline of an update relates to it, as the app shows it.

Which baseline an update is measured against when its file does not hold one is the question of
``analysis.schedule.baseline_resolution``.
"""

from .activity_rows import DEFAULT_EV_BASIS, EV_BASES, EV_COLS
from .costs import ASSIGNMENT_COST_COLS
from .from_file import baseline_in_file, baseline_name, last_updated, measured_against, named_with_id
from .kinds import (
    KIND_CHOSEN,
    KIND_EXACT,
    KIND_FALLBACK,
    KIND_IN_FILE,
    KIND_NONE,
    KIND_PICKED,
    KIND_PLANNED,
    KIND_PROBABLE,
    KIND_TEXT,
)
from .parts import held_by_both, restricted
from .plan import Baseline
from .pointers import absent_project_baselines, other_project_baselines, project_codes, uses_project_baseline
from .renumbering import RENUMBERED_COLUMNS, relinked, renumbered_by_guid, under_earlier_ids
from .same_plan import COPY_COLUMNS, FIELD_SEPARATOR, PLAN_AMOUNTS, PLAN_DATES, content_digest, is_same_plan

__all__ = [
    "ASSIGNMENT_COST_COLS",
    "COPY_COLUMNS",
    "DEFAULT_EV_BASIS",
    "EV_BASES",
    "EV_COLS",
    "FIELD_SEPARATOR",
    "KIND_CHOSEN",
    "KIND_EXACT",
    "KIND_FALLBACK",
    "KIND_IN_FILE",
    "KIND_NONE",
    "KIND_PICKED",
    "KIND_PLANNED",
    "KIND_PROBABLE",
    "KIND_TEXT",
    "PLAN_AMOUNTS",
    "PLAN_DATES",
    "RENUMBERED_COLUMNS",
    "Baseline",
    "absent_project_baselines",
    "baseline_in_file",
    "baseline_name",
    "content_digest",
    "held_by_both",
    "is_same_plan",
    "last_updated",
    "measured_against",
    "named_with_id",
    "other_project_baselines",
    "project_codes",
    "relinked",
    "renumbered_by_guid",
    "restricted",
    "under_earlier_ids",
    "uses_project_baseline",
]
