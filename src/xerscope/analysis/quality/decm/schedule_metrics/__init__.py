"""DCMA DECM v8.0, Guideline 6: the tasks and links that fail a schedule metric of the EVMS compliance sheets.

The text followed is the DCMA EVMS Compliance Metrics v8.0 (21 Aug 2025). There is one function per metric,
``decm_06a204b_dangling_logic`` to ``decm_06a506c_riding_status_date``, and its docstring quotes the sheet. A
function only decides what is flagged (the sheet's X) and what it is counted against (Y); the target and
pass/fail come from ``standards/decm.toml``.

In P6 terms: the status date is the data date; incomplete means no actual finish and un-started no actual start,
both read from the status (which agrees with the actual dates in P6's own exports); a summary task is a WBS
summary. Each sheet's comparison with the status date is applied as written: "on or before" (06A506b) counts a
forecast on the status date itself, which P6's own check does not (P6-10a).

Example. Last month's update showed an actual start on 200 tasks. In this one 4 of those dates are another day
and 2 are blank: 06A504a flags X = 6 of Y = 200, 3 %, under its target of 10 %.

Read in this order:

1. ``logic``: 06A204b, 06A205a, 06A208a (open ends, lags, logic on summaries).
2. ``constraints_loe_float``: 06A209a, 06A210a, 06A211a.
3. ``out_of_sequence``: 06A212a. ``critical_path``: 06A401a.
4. ``earlier_update``: the update the metrics about change compare with.
5. ``baseline_dates``: 06A501a, 06A504a, 06A504b.
6. ``status_date``: 06A505a, 06A505b, 06A506a, 06A506b. ``riding``: 06A506c.

docs/standards.md, "DCMA DECM v8.0, Guideline 6 (schedule)", gives the sources and the readings; docs/formulas.md,
"2.2", the formulas and the tests.
"""

# isort: off
# The order of these imports is the order `xerscope standards --rules` lists the checks in.
from .logic import decm_06a204b_dangling_logic, decm_06a205a_lags, decm_06a208a_summary_logic
from .constraints_loe_float import (
    DECM_HARD_CONSTRAINTS,
    HIGH_FLOAT_DAYS,
    decm_06a209a_hard_constraints,
    decm_06a210a_loe_successors,
    decm_06a211a_high_float,
)
from .out_of_sequence import decm_06a212a_out_of_sequence
from .critical_path import SLIP_DAYS, decm_06a401a_critical_path_test
from .baseline_dates import (
    decm_06a501a_missing_baseline,
    decm_06a504a_actual_starts_changed,
    decm_06a504b_actual_finishes_changed,
)
from .earlier_update import STATUS_PERIOD_DAYS
from .status_date import (
    decm_06a505a_in_progress_without_actual_start,
    decm_06a505b_complete_without_actual_finish,
    decm_06a506a_actual_dates_after_status_date,
    decm_06a506b_forecast_dates_before_status_date,
)
from .riding import RIDING_REMAINING_TOLERANCE_WD, RIDING_WINDOW_WD, decm_06a506c_riding_status_date
# isort: on

__all__ = [
    "DECM_HARD_CONSTRAINTS",
    "HIGH_FLOAT_DAYS",
    "RIDING_REMAINING_TOLERANCE_WD",
    "RIDING_WINDOW_WD",
    "SLIP_DAYS",
    "STATUS_PERIOD_DAYS",
    "decm_06a204b_dangling_logic",
    "decm_06a205a_lags",
    "decm_06a208a_summary_logic",
    "decm_06a209a_hard_constraints",
    "decm_06a210a_loe_successors",
    "decm_06a211a_high_float",
    "decm_06a212a_out_of_sequence",
    "decm_06a401a_critical_path_test",
    "decm_06a501a_missing_baseline",
    "decm_06a504a_actual_starts_changed",
    "decm_06a504b_actual_finishes_changed",
    "decm_06a505a_in_progress_without_actual_start",
    "decm_06a505b_complete_without_actual_finish",
    "decm_06a506a_actual_dates_after_status_date",
    "decm_06a506b_forecast_dates_before_status_date",
    "decm_06a506c_riding_status_date",
]
