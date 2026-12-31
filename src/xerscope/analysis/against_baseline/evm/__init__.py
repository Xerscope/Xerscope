"""Earned value in labour hours and cost: whether the project has earned what its baseline planned by now.

The hours are those P6 computes in its labour unit earned value fields. PV (planned value) is what
the baseline asked for by the status date (the data date), EV (earned value) what the work done is
worth in baseline hours, AC the actual hours spent, ETC the remaining hours, EAC = AC + ETC.

Example. A baseline task of 80 h runs from Monday 2 March 08:00 to Friday 13 March 17:00, ten days of
8 h. The update is dated Monday 9 March 08:00, five working days in, and gives the task 30 % complete,
32 h actual and 56 h remaining.

- PV = 80 h x 5 of 10 days = 40 h; EV = 80 h x 30 % = 24 h; SV = EV - PV = -16 h; SPI = EV / PV = 0.60.
- AC = 32 h; EAC = 32 + 56 = 88 h; VAC = BAC - EAC = 80 - 88 = -8 h; CPI = EV / AC = 0.75.
- Earned Schedule: the plan had 24 h after its third day, so ES = 3 days against AT = 5 days elapsed:
  SV(t) = -2 days, SPI(t) = 0.60. The plan reached is Thursday 5 March 08:00, 4 calendar days back.

Read in this order:

1. ``spread``: hours laid evenly over working time, the one arithmetic under PV and the curves.
2. ``activity_values``: per baseline task, Schedule % Complete, Performance %, PV and EV, hours and cost.
3. ``point``: those summed for one update, with AC, ETC and the indices.
4. ``series``: one point per update of a project, against one baseline or each update's own; the BEI.
5. ``curves``: the PV curve of the plan and the forecast curve of the hours left.
6. ``plan_reached``: Earned Schedule, the date of the plan at which its PV equals the EV.
7. ``weekly``: what each week gained, windows of four weeks, and what a new baseline absorbed.
8. ``etc_techniques``: the ETC technique set on each WBS element, read and shown.
9. ``p6_checks``: two diagnostics that set PV and EV against P6's own figures. No KPI uses them.

The rules these figures follow:

- The baseline's labour units are those of the EV basis chosen (P6 Admin Preferences, Earned Value):
  budgeted units by default, actual + remaining under "at completion".
- BAC, PV and EV are summed over the tasks of the update. A task outside the baseline earns nothing;
  a baseline task deleted since counts in none of the three, and its PV is reported apart.
- AC and ETC are summed over every task of the update, in the baseline or not.
- "WBS milestones" and "resource curves" are not modelled: the tasks concerned are listed
  (``EvPoint.not_modelled``, ``not_modelled_cost``).
- The ETC is the remaining units; a WBS set to a performance factor is reported, not applied.

Sources and caveats: docs/formulas.md, "3. Earned value".
"""

from ...schedule.task_filters import CodeFilter
from .activity_values import earned, planned_value_cost, schedule_pct
from .curves import forecast_curve, pv_curve
from .etc_techniques import (
    ETC_TECHNIQUES,
    etc_settings,
    etc_technique,
    etc_technique_counts,
    settings_using_pf,
    uses_pf,
)
from .p6_checks import (
    PCT_BANDS,
    PV_LABOR_COLUMNS,
    PV_LABOR_STATUS_COLUMNS,
    PV_P6_OPTIONAL,
    PV_P6_PCT_TOLERANCE,
    PV_P6_REQUIRED,
    PV_P6_TOLERANCE_HR,
    SCHEDULE_STATUSES,
    PvComparison,
    pv_labor_check,
    pv_p6_comparison,
)
from .plan_reached import (
    BEFORE_THE_PLAN,
    MINUTE_NS,
    NO_STATUS_DATE,
    PLANNED_DATES_BASELINE,
    EarnedSchedule,
    copied_lag,
    date_after,
    earned_schedule,
    schedule_gap_by_status,
)
from .point import EvPoint, ev_point, priced_assignment_count
from .series import (
    BaselineOf,
    bei_series,
    change_since_previous,
    evm_series,
    evm_series_on_own_baselines,
    plan_before,
    update_and_baseline_of_code,
    update_and_previous,
)
from .spread import elapsed_share
from .weekly import (
    GAIN_COLUMNS,
    baseline_changes,
    gain_ratio,
    gains_since_first,
    moving_window,
    spi_by_window,
    spi_of_weeks,
    time_gains,
    weekly_gains,
    weeks_in_window,
    window_weeks,
)

__all__ = [
    "BEFORE_THE_PLAN",
    "ETC_TECHNIQUES",
    "GAIN_COLUMNS",
    "MINUTE_NS",
    "NO_STATUS_DATE",
    "PCT_BANDS",
    "PLANNED_DATES_BASELINE",
    "PV_LABOR_COLUMNS",
    "PV_LABOR_STATUS_COLUMNS",
    "PV_P6_OPTIONAL",
    "PV_P6_PCT_TOLERANCE",
    "PV_P6_REQUIRED",
    "PV_P6_TOLERANCE_HR",
    "SCHEDULE_STATUSES",
    "BaselineOf",
    "CodeFilter",
    "EarnedSchedule",
    "EvPoint",
    "PvComparison",
    "baseline_changes",
    "bei_series",
    "change_since_previous",
    "copied_lag",
    "date_after",
    "earned",
    "earned_schedule",
    "elapsed_share",
    "etc_settings",
    "etc_technique",
    "etc_technique_counts",
    "ev_point",
    "evm_series",
    "evm_series_on_own_baselines",
    "forecast_curve",
    "gain_ratio",
    "gains_since_first",
    "moving_window",
    "plan_before",
    "planned_value_cost",
    "priced_assignment_count",
    "pv_curve",
    "pv_labor_check",
    "pv_p6_comparison",
    "schedule_gap_by_status",
    "schedule_pct",
    "settings_using_pf",
    "spi_by_window",
    "spi_of_weeks",
    "time_gains",
    "update_and_baseline_of_code",
    "update_and_previous",
    "uses_pf",
    "weekly_gains",
    "weeks_in_window",
    "window_weeks",
]
