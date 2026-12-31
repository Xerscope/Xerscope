"""The sentences written from the settings of a check: what is left out, what is flagged.

Example: ``exclude = ["complete"], op = ">", value = 44, unit = "days"`` on a duration rule gives
"Excludes: completed tasks." and "Flagged when remaining duration > 44 days." (with ``field = "remaining"``).
"""

from __future__ import annotations

from ....xer.model import CONSTRAINT
from ...schedule.populations import EXCLUSIONS
from ..rules import EXEMPT, RULES, Rule
from ..standards import Metric, number_text
from .arithmetic import passing_line
from .rule_notes import rule_notes
from .words import LINKS_TEXT, MEASURE_TEXT, OP_TEXT


def settings_lines(metric: Metric) -> list[str]:
    """Return what the settings of a metric ask, before any result.

    The sentences written from its parameters, then the result that passes.
    """
    rule = RULES[metric.rule]
    return [*_parameter_lines(rule, {**rule.params, **metric.params}), passing_line(metric)]


def population_lines(rule: Rule, params: dict) -> list[str]:
    """Return the rule docstring's population lines, then the sentences written from the parameters."""
    return [*rule.population, *_parameter_lines(rule, params)]


def _parameter_lines(rule: Rule, params: dict) -> list[str]:
    """Return the sentences written from the parameters: what is left out, what is flagged, the rule's notes."""
    return [*_scope_lines(rule, params), *_flag_lines(rule, params), *rule_notes(rule.name, params)]


def _scope_lines(rule: Rule, params: dict) -> list[str]:
    """Return the sentences about what the check looks at."""
    lines = []
    if params.get("exclude"):
        lines.append(_exclude_line(rule.links, params["exclude"]))
    if params.get("pred_exempt"):
        lines.append(f"No predecessor required for: {_exempt_text(params['pred_exempt'])}.")
    if params.get("succ_exempt"):
        lines.append(f"No successor required for: {_exempt_text(params['succ_exempt'])}.")
    if "links" in params:
        lines.append("Relationships counted: " + LINKS_TEXT.get(params["links"], params["links"]) + ".")
    if params.get("exclude_loe"):
        lines.append("Relationships to or from level-of-effort tasks are left out.")
    if params.get("types"):
        constraint_types = ", ".join(CONSTRAINT.get(code, code) for code in params["types"])
        lines.append(f"Constraint types: {constraint_types}.")
    return lines


def _exclude_line(links: bool, exclude: list[str]) -> str:
    """Return the exclusions; on relationships they apply to the successor."""
    excluded_text = ", ".join(EXCLUSIONS[key].text for key in exclude)
    return f"Relationships whose successor is excluded: {excluded_text}." if links else f"Excludes: {excluded_text}."


def _exempt_text(exempt: list[str]) -> str:
    """Return the kinds of activity excused from having a predecessor or a successor."""
    return ", ".join(EXEMPT.get(key, key) for key in exempt)


def _flag_lines(rule: Rule, params: dict) -> list[str]:
    """Return 'Flagged when <what> <op> <value> <unit>.' for the rules that compare a value."""
    if "op" not in params or "value" not in params:
        return []
    what = MEASURE_TEXT.get(rule.name, "value").format(**params)
    if params["op"] == "between":
        return [_band_line(what, params)]
    return [_comparison_line(what, params)]


def _band_line(what: str, params: dict) -> str:
    """Return the sentence for a value flagged inside a band."""
    low, high = number_text(params["value"]), number_text(params["value_max"])
    band = f"Flagged when {what} is from {low} to {high} {params.get('unit', '')}".rstrip()
    return band + " (both included)."


def _comparison_line(what: str, params: dict) -> str:
    """Return the sentence for a value flagged on one side of a limit."""
    comparison = OP_TEXT.get(params["op"], params["op"])
    unit = params.get("unit", "")
    if unit == "project_pct":
        return f"Flagged when {what} {comparison} {number_text(params['value'])} % of the project's working hours."
    return f"Flagged when {what} {comparison} {number_text(params['value'])} {unit}".rstrip() + "."
