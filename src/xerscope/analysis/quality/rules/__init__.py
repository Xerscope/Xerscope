"""Which tasks or relationships of a schedule break a rule, and out of how many were checked.

Two kinds of rule are registered in ``RULES``. The built-in standards (P6, DCMA, DECM, INTEGRITY)
have one function per check (``p6/``, ``dcma/``, ``decm/``, ``integrity.py``); the TOML gives each
its target and the parameters its function reads (docs/adr/0009). The rules of this package take
parameters instead, so a company standard (``standards/custom-template.toml``) picks a rule, sets
its parameters and a target.

Worked example. A company writes::

    rule = "float"
    target = "<= 10%"
    params = { op = ">", value = 30, unit = "days", exclude = ["complete", "loe"] }

A schedule has 200 tasks: 40 are completed and 10 more are levels of effort, so 150 are checked.
12 of them have more than 30 working days of total float. The rule returns a ``RuleOutput`` with
numerator 12 and denominator 150 (the rows, and each exclusion step, come with it). The unit is
"%", so the result is 12 / 150 = 8 %, which passes the target.

A rule only counts: the target turns the count into pass or fail (``checks``). Populations
never include WBS-summary rows.

Reading order:

1. ``registry`` -- what a rule takes and returns, and how ``@rule`` reads its docstring;
2. ``parameters`` -- what a standard may write, and what is refused before anything runs;
3. ``funnels`` -- the tasks or relationships checked, one exclusion at a time;
4. the rules: ``logic``, ``task_values`` (constraints, float, duration), ``status_dates``,
   ``resources``, ``against_baseline`` (late finishes, BEI), ``critical_path``.

Some of their functions (``share_of_type``, ``late_output``, ...) are shared with the explicit
checks.
"""

from ...schedule.populations import ACTIVITY_COLS, LINK_COLS
from .funnels import activities_funnel, link_funnel
from .parameters import ALLOWED, EXEMPT, READ_ONLY_WHEN, Names, is_read
from .registry import COMPARE, RULES, AnalysisContext, Rule, RuleOutput, Unit, read_docstring, rule

# A rule is registered when its module is imported: this order is the one ``xerscope standards
# --rules`` lists them in, so it is not sorted by name.
# isort: off
from .logic import dangling, lag, missing_logic, relationship_type, share_of_type
from .task_values import constraints, duration, total_float
from .status_dates import invalid_dates, on_data_date
from .resources import no_resource
from .against_baseline import bei, bei_from_baseline, bei_from_snapshot, late_output, late_vs_baseline
from .critical_path import critical_path_output

# isort: on

__all__ = [
    "ACTIVITY_COLS",
    "ALLOWED",
    "COMPARE",
    "EXEMPT",
    "READ_ONLY_WHEN",
    "LINK_COLS",
    "RULES",
    "AnalysisContext",
    "Names",
    "Rule",
    "RuleOutput",
    "Unit",
    "activities_funnel",
    "bei",
    "bei_from_baseline",
    "bei_from_snapshot",
    "constraints",
    "critical_path_output",
    "dangling",
    "duration",
    "invalid_dates",
    "is_read",
    "lag",
    "late_output",
    "late_vs_baseline",
    "link_funnel",
    "missing_logic",
    "no_resource",
    "on_data_date",
    "read_docstring",
    "relationship_type",
    "rule",
    "share_of_type",
    "total_float",
]
