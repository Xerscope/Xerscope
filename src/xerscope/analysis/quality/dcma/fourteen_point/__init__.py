"""DCMA 14-Point Schedule Assessment: the tasks and links of a schedule that break one of the fourteen points.

The text followed is DCMA-EA PAM 200.1 (Oct 2012), section 4, with CPLI from 3.1.2.3 and BEI from 3.1.2.4.
There is one function per point, ``dcma_01_logic`` to ``dcma_14_bei``. A function only decides what is flagged and
what it is counted against; the target and pass/fail come from ``standards/dcma.toml``.

Example. A file has 40 tasks: 10 complete, 2 level of effort and 3 milestones not complete, and 25 other tasks not
complete. Section 4.0 keeps those 25. Two of them have no successor and no other end is open: DCMA-01 (logic) is
2 / 25 = 8 %, above its target of 5 %. For DCMA-13, a critical path of 100 working days with -5 days of total
float gives a CPLI of (100 - 5) / 100 = 0.95.

Read in this order:

1. ``population``: the tasks and links section 4.0 keeps, from which most points start.
2. ``logic``: points 1 to 4 (open ends, leads, lags, relationship types).
3. ``limits``: points 5 to 8 (hard constraints, high float, negative float, high duration).
4. ``invalid_dates``, ``resources``, ``missed_tasks``: points 9, 10 and 11.
5. ``critical_path``, ``cpli``, ``bei``: points 12, 13 and 14.

docs/standards.md, "DCMA 14-Point (legacy)", gives the sources and the readings; docs/formulas.md, "2.3", the
formulas and the tests.
"""

# isort: off
# The order of these imports is the order `xerscope standards --rules` lists the checks in.
from .logic import dcma_01_logic, dcma_02_leads, dcma_03_lags, dcma_04_relationship_types
from .limits import (
    DCMA_HARD_CONSTRAINTS,
    DCMA_HIGH_DAYS,
    dcma_05_hard_constraints,
    dcma_06_high_float,
    dcma_07_negative_float,
    dcma_08_high_duration,
)
from .invalid_dates import dcma_09_invalid_dates
from .resources import dcma_10_resources
from .missed_tasks import dcma_11_missed_tasks
from .critical_path import DCMA_SLIP_DAYS, dcma_12_critical_path_test
from .cpli import dcma_13_cpli
from .bei import dcma_14_bei
# isort: on

__all__ = [
    "DCMA_HARD_CONSTRAINTS",
    "DCMA_HIGH_DAYS",
    "DCMA_SLIP_DAYS",
    "dcma_01_logic",
    "dcma_02_leads",
    "dcma_03_lags",
    "dcma_04_relationship_types",
    "dcma_05_hard_constraints",
    "dcma_06_high_float",
    "dcma_07_negative_float",
    "dcma_08_high_duration",
    "dcma_09_invalid_dates",
    "dcma_10_resources",
    "dcma_11_missed_tasks",
    "dcma_12_critical_path_test",
    "dcma_13_cpli",
    "dcma_14_bei",
]
