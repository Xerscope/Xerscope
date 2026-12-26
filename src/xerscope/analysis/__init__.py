"""Schedule analysis: rules, standards (TOML profiles) and the analyses built on them."""

from .quality import dcma, decm, integrity, p6  # noqa: F401 - registers the one-function-per-check rules
from .quality.checks import (
    AnalysisContext,
    CheckResult,
    compare_counts,
    health_history,
    results_frame,
    run_metric,
    run_standard,
    standard_score,
)
from .quality.rules import RULES
from .quality.standards import (
    Metric,
    Standard,
    builtin_standards,
    discover_standards,
    load_standard,
    loads_standard,
    template_text,
)
from .schedule.baseline import Baseline

__all__ = [
    "RULES",
    "AnalysisContext",
    "Baseline",
    "CheckResult",
    "Metric",
    "Standard",
    "builtin_standards",
    "compare_counts",
    "discover_standards",
    "health_history",
    "load_standard",
    "loads_standard",
    "results_frame",
    "run_metric",
    "run_standard",
    "standard_score",
    "template_text",
]
