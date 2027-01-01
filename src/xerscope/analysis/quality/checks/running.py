"""Run the checks of a standard on an update: the rule reads the file, the target of the metric judges it.

A failing rule never takes the others down: its result has status "error" and the exception text as note.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ...schedule.baseline import Baseline, measured_against
from ..rules import RULES, AnalysisContext, RuleOutput
from ..standards import Metric, Standard
from .result import CheckResult

# Rules that read the baseline without declaring ``needs_baseline``, by name: 06A204b falls back on the
# planned dates, DCMA-08 has no value without one, DCMA-13 takes its margin from it without a Must Finish By
BASELINE_READERS = {"decm_06a204b_dangling_logic", "dcma_08_high_duration", "dcma_13_cpli"}


@dataclass(frozen=True)
class _BaselineName:
    """The baseline a result is computed on: both "" for a check that reads none, both "none" without one."""

    in_full: str  # for the note of the result
    short: str  # for the results table


def run_standard(
    standard: Standard, context: AnalysisContext, stopped: Callable[[], bool] = lambda: False
) -> list[CheckResult]:
    """Return every check of ``standard``, in its order; once ``stopped()``, the checks left are not run."""
    results = []
    for metric in standard.metrics:
        if stopped():
            break
        results.append(run_metric(metric, context))
    return results


def run_metric(metric: Metric, context: AnalysisContext) -> CheckResult:
    """Run one check of a standard on a file and judge the rule's output against the metric's target.

    A rule that needs a baseline and has none is "n/a"; a rule that raises is "error", its message
    in the note; a rule with nothing to check (no value, a denominator of 0) is "n/a".
    """
    name = _baseline_name(metric, context.baseline)
    if metric.needs_baseline and context.baseline is None:
        return CheckResult(metric, "n/a", note="needs a baseline", baseline=name.in_full, against=name.short)
    try:
        output = RULES[metric.rule].function(context, **metric.params)
    except Exception as error:  # noqa: BLE001 - reported in the result
        note = f"{type(error).__name__}: {error}"
        return CheckResult(metric, "error", note=note, baseline=name.in_full, against=name.short)
    return _judged_result(metric, output, name)


def uses_baseline(metric: Metric) -> bool:
    """Return whether the baseline changes this metric's result."""
    effective = {**RULES[metric.rule].params, **metric.params}
    return metric.needs_baseline or metric.rule in BASELINE_READERS or effective.get("field") == "baseline"


def _baseline_name(metric: Metric, baseline: Baseline | None) -> _BaselineName:
    """Return the name of the baseline the metric is computed on."""
    if not uses_baseline(metric):
        return _BaselineName("", "")
    if baseline is None:
        return _BaselineName("none", "none")
    return _BaselineName(baseline.source or baseline.label, measured_against(baseline))


def _judged_result(metric: Metric, output: RuleOutput, name: _BaselineName) -> CheckResult:
    """Return the result of a rule that ran: its value, the status the target gives it, its rows."""
    value = _judged_value(metric, output)
    status, note = output.status or metric.evaluate(value), output.note
    if _is_nothing_to_check(value, output):
        status, note = "n/a", output.note or "nothing to check"
    return CheckResult(
        metric,
        status,
        value,
        output.numerator,
        output.denominator,
        output.flagged,
        note,
        output.checked,
        output.counted,
        output.funnel,
        name.in_full,
        name.short,
        output.trace_task,
    )


def _judged_value(metric: Metric, output: RuleOutput) -> float | None:
    """Return the value judged against the target.

    The count found (unit "count"), else the rule's own value, else, for a "%", the share its numerator
    is of its denominator.
    """
    if metric.unit == "count":
        return None if output.numerator is None else float(output.numerator)
    if _is_share_to_compute(metric, output):
        return 100.0 * output.numerator / output.denominator if output.denominator else None
    return output.value


def _is_share_to_compute(metric: Metric, output: RuleOutput) -> bool:
    """Return whether the rule counted items and left the percentage to be computed."""
    return output.value is None and metric.unit == "%" and output.numerator is not None


def _is_nothing_to_check(value: float | None, output: RuleOutput) -> bool:
    """Return whether the check found no item to judge: no value and a denominator of 0."""
    return value is None and output.denominator == 0
