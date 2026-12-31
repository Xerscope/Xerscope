"""The arithmetic of a result and its judgement, in words.

Example: "3 open-ended / 4 checked = 75.0 %" then "75.0 % misses the target < 5 %."
"""

from __future__ import annotations

from dataclasses import dataclass

from ..checks import CheckResult, fmt_value
from ..rules import RULES, Rule
from ..standards import Metric, number_text
from .words import OP_TEXT, noun


@dataclass(frozen=True)
class CountingWords:
    """How a rule names what it counts, in the formula."""

    numerator: str  # "open-ended", "late"
    denominator: str  # "checked", "due"


def counting_words(rule: Rule, links: bool) -> CountingWords:
    """Return the words of the numerator and of the denominator; relationships are named when checked."""
    if links and rule.denominator_word == "checked":
        return CountingWords(rule.numerator_word, "relationships checked")
    return CountingWords(rule.numerator_word, rule.denominator_word)


def formula_text(result: CheckResult, subject: str, words: CountingWords) -> str:
    """Return the arithmetic of the result: "3 open-ended / 4 checked = 75.0 %", or a number found."""
    metric = result.metric
    if result.status in ("n/a", "error"):
        return result.note or "not computed"
    if _is_fraction(result):
        fraction = f"{result.numerator} {words.numerator} / {result.denominator} {words.denominator}"
        return f"{fraction} = {fmt_value(result.value, metric.unit, metric)}"
    if metric.unit == "count":
        found = result.numerator if result.numerator is not None else 0
        return f"{found} {noun(subject, found)} {words.numerator}"
    return result.note or fmt_value(result.value, metric.unit, metric)


def _is_fraction(result: CheckResult) -> bool:
    """Return whether the value is one count over another: a % or a ratio with both counts."""
    has_counts = result.numerator is not None and bool(result.denominator)
    return result.metric.unit in ("%", "ratio") and has_counts


def verdict_text(result: CheckResult) -> str:
    """Return the sentence that says whether the value meets the target, or why it is not judged."""
    metric = result.metric
    target = target_text(metric)
    shown = fmt_value(result.value, metric.unit, metric)
    if metric.unit == "pass/fail" and result.status in ("pass", "fail"):
        return "Passed." if result.status == "pass" else "Failed."
    if result.status == "pass":
        return f"{shown} meets the target {target}."
    if result.status == "fail":
        return f"{shown} misses the target {target}."
    if result.status == "info":
        return "Reported for review: " + (result.note or "this standard sets no pass/fail target") + "."
    if result.status == "n/a":
        return "Not applicable: " + (result.note or "nothing to check") + "."
    return "The rule raised an error: " + result.note


def target_text(metric: Metric) -> str:
    """Return the target as written in a sentence ("< 5 %"), "" for a metric without one."""
    if metric.comparator is None or metric.threshold is None:
        return ""
    if metric.unit == "pass/fail":
        return "pass"
    percent = " %" if metric.unit == "%" else ""
    return f"{OP_TEXT[metric.comparator]} {number_text(metric.threshold)}{percent}"


def passing_line(metric: Metric) -> str:
    """Return what passes, in the words of the formula ('Passes when flagged / checked is < 5 %.')."""
    rule = RULES[metric.rule]
    words = counting_words(rule, rule.links)
    if not target_text(metric):
        return "No target: the result is reported for review."
    if metric.unit == "pass/fail":
        return "Passes when the test passes."
    if metric.unit == "count":
        judged = f"the number {words.numerator}"
    else:
        judged = f"{words.numerator} / {words.denominator}"
    return f"Passes when {judged} is {target_text(metric)}."
