"""The explanation of one result: every text shown under a check."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..checks import CheckResult
from ..rules import RULES, Rule
from ..standards import Metric
from .arithmetic import counting_words, formula_text, verdict_text
from .settings import population_lines


@dataclass
class Explanation:
    """What the panel of a check shows: the arithmetic, the verdict, the method and what was counted."""

    measured: str
    formula: str
    verdict: str
    method: str
    population: list[str] = field(default_factory=list)
    parameters: list[tuple[str, str, str]] = field(default_factory=list)  # (name, value, origin)
    flagged_label: str = "Flagged items"
    subject: str = "activities"  # what the check counts
    listed: str = "activities"  # what one row of the flagged list is
    baseline: str = ""  # the baseline the result was computed on, when the check depends on one


def explain(result: CheckResult) -> Explanation:
    """Return the account of one result, read from the result and the settings its rule ran with."""
    metric = result.metric
    rule = RULES[metric.rule]
    effective = {**rule.params, **metric.params}
    parameters = _parameter_rows(metric, effective)
    # the rule says it judges relationships, or what it lists shows it
    links = rule.links or "pred_code" in result.flagged.columns
    subject = "relationships" if links else "activities"
    words = counting_words(rule, links)
    return Explanation(
        measured=metric.description,
        formula=formula_text(result, subject, words),
        verdict=verdict_text(result),
        method=rule.doc,
        population=population_lines(rule, effective),
        parameters=parameters,
        flagged_label=_flagged_label(rule, effective),
        subject=subject,
        listed=_listed_noun(result.flagged.columns),
        baseline=result.baseline,
    )


def _parameter_rows(metric: Metric, effective: dict) -> list[tuple[str, str, str]]:
    """Return (name, value, origin) of every parameter: the origin says whether the standard set it."""
    return [
        (name, _value_text(value), "standard" if name in metric.params else "default")
        for name, value in effective.items()
    ]


def _value_text(value) -> str:
    """Return the value of a parameter as written: a list by commas, a flag as yes or no."""
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) if value else "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _flagged_label(rule: Rule, params: dict) -> str:
    """Return the title of the flagged list: the rule's own.

    For a relationship type it is written from the settings: they choose which links are listed.
    """
    if rule.name != "relationship_type":
        return rule.title or "Flagged items"
    wanted = f"of type {params['type']}" + (" with a zero lag" if params["zero_lag"] else "")
    return f"Relationships {wanted}" if params["listed"] == "of_type" else f"Relationships not {wanted}"


def _listed_noun(columns: pd.Index) -> str:
    """Return what one row of a flagged list is, read on its columns.

    An assignment (INT-03), a relationship, a task and predecessor pair (P6-15), else an activity.
    """
    for column, rows in (("taskrsrc_id", "assignments"), ("pred_code", "relationships"), ("predecessor", "pairs")):
        if column in columns:
            return rows
    return "activities"
