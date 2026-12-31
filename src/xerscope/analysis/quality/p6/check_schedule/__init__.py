"""P6 Professional 24 Check Schedule: the activities and links that P6's own check would list.

There is one function per line of the P6 report, ``p6_01_logic`` to ``p6_17_dangling_finish``, written to read
like the Oracle help; each docstring cites its page. A function only decides what is flagged and what it is
counted against; the target and pass/fail come from ``standards/p6.toml``.

Example. A file has 50 activities: 8 complete, 2 level of effort and 40 others. P6-06 (large float) checks those
40. With the dialog's x = 352 h, an activity with 360 h of total float is listed and one with 352 h is not. One
listed out of 40 is 2.5 %, above the target of less than 1 %.

Read in this order:

1. ``population``: the activities and links the checks start from, and the notes they share.
2. ``logic``: P6-01. ``constraints``: P6-02 and P6-03.
3. ``large_values``: P6-04, P6-05, P6-06 (the three with a limit "x").
4. ``relationships``: P6-07, P6-08, P6-09. ``progress_dates``: P6-10a, P6-10b.
5. ``performance``: P6-11, P6-12, P6-13 (resources, late activities, BEI).
6. ``sequence``: P6-15, P6-16, P6-17. ``negative_float``: P6-14.

docs/standards.md, "P6 Check Schedule", gives the Oracle pages, the P6 reports and the readings; docs/formulas.md,
"2.1", the formulas and the tests.
"""

# isort: off
# The order of these imports is the order `xerscope standards --rules` lists the checks in.
from .logic import p6_01_logic
from .constraints import P6_HARD_CONSTRAINTS, SOFT_CONSTRAINTS, p6_02_hard_constraints, p6_03_soft_constraints
from .large_values import LARGE_HOURS, p6_04_large_durations, p6_05_long_lags, p6_06_large_float
from .relationships import p6_07_relationship_types, p6_08_lags, p6_09_negative_lags
from .progress_dates import p6_10a_invalid_progress_before, p6_10b_invalid_progress_after
from .performance import p6_11_resource_cost, p6_12_late_activities, p6_13_bei
from .sequence import (
    DANGLING_HARD_CONSTRAINTS,
    DANGLING_SOFT_CONSTRAINTS,
    p6_15_out_of_sequence,
    p6_16_dangling_start,
    p6_17_dangling_finish,
)
from .negative_float import p6_14_negative_float
# isort: on

__all__ = [
    "DANGLING_HARD_CONSTRAINTS",
    "DANGLING_SOFT_CONSTRAINTS",
    "LARGE_HOURS",
    "P6_HARD_CONSTRAINTS",
    "SOFT_CONSTRAINTS",
    "p6_01_logic",
    "p6_02_hard_constraints",
    "p6_03_soft_constraints",
    "p6_04_large_durations",
    "p6_05_long_lags",
    "p6_06_large_float",
    "p6_07_relationship_types",
    "p6_08_lags",
    "p6_09_negative_lags",
    "p6_10a_invalid_progress_before",
    "p6_10b_invalid_progress_after",
    "p6_11_resource_cost",
    "p6_12_late_activities",
    "p6_13_bei",
    "p6_14_negative_float",
    "p6_15_out_of_sequence",
    "p6_16_dangling_start",
    "p6_17_dangling_finish",
]
