"""The target and the parameters of a check that a reviewer can change, and what each accepts."""

from __future__ import annotations

import dataclasses
import typing

import pandas as pd

from ..rules import ALLOWED, READ_ONLY_WHEN, RULES, Names
from ..standards import Metric, parse_target

TARGET_FORMS = "< x%, <= x%, > x%, >= x% (unit %), <= n (count), >= r (ratio), == n, pass, info"
COMPARISON = ("op", "value", "value_max", "unit")  # what a rule compares its measure with, in reading order


def with_settings(metric: Metric, target: str | None = None, params: dict | None = None) -> Metric:
    """Return the metric with another target and/or parameters, checked as a standard file would be."""
    rule = RULES[metric.rule]
    params = dict(metric.params if params is None else params)
    rule.validate(params)
    comparator, threshold = metric.comparator, metric.threshold
    if target is not None:
        comparator, threshold = parse_target(target, metric.unit)
    return dataclasses.replace(metric, params=params, comparator=comparator, threshold=threshold)


def kept_params(metric: Metric, values: dict) -> dict:
    """Return the parameters an audited metric holds, of the ``values`` picked for those its rule reads.

    Kept are those that differ from the rule's default and those the standard already sets, as a
    standard file would hold them. A tuple is held as a list, as TOML reads it.
    """
    defaults = RULES[metric.rule].params
    kept = {}
    for name, picked in values.items():
        value = _as_toml_reads(picked)
        if value != _as_toml_reads(defaults[name]) or name in metric.params:
            kept[name] = value
    return kept


def _as_toml_reads(value):
    """Return several names as the list a standard file gives; any other value as it is."""
    return list(value) if isinstance(value, (list, tuple)) else value


def has_same_settings(audited: Metric, metric: Metric) -> bool:
    """Return whether ``audited`` asks what ``metric`` asks: same parameters, same target.

    Its result is then the standard's own.
    """
    audited_settings = (audited.params, audited.comparator, audited.threshold)
    return audited_settings == (metric.params, metric.comparator, metric.threshold)


def settings_table(metric: Metric, standard_metric: Metric) -> pd.DataFrame:
    """Return one row for the target and one for every parameter of the rule.

    Each gives its value in ``metric`` (``now``), in the standard for the target and in the rule for a
    parameter (``default``), and what it accepts.
    """
    rows = [_target_row(metric, standard_metric)]
    for name, default in RULES[metric.rule].params.items():
        rows.append(_parameter_row(metric, name, default))
    return pd.DataFrame(rows)


def _target_row(metric: Metric, standard_metric: Metric) -> dict:
    """Return the row of the target."""
    return {
        "setting": "target",
        "now": metric.threshold_label,
        "default": standard_metric.threshold_label,
        "accepts": TARGET_FORMS,
    }


def _parameter_row(metric: Metric, name: str, default) -> dict:
    """Return the row of one parameter of the rule."""
    allowed = ", ".join(map(str, choices(metric.rule, name) or []))
    any_value = "true / false" if isinstance(default, bool) else "a number"
    return {
        "setting": name,
        "now": str(metric.params.get(name, default)),
        "default": str(default),
        "accepts": allowed or any_value,
    }


def form_rows(rule_name: str) -> list[tuple[str, ...]]:
    """Return the parameters of a rule as the rows of a form, in the rule's order.

    ``COMPARISON`` is on one row where the rule has an operator, every other parameter on a row of its own.
    A row read with some settings only (``READ_ONLY_WHEN``) is last: what decides it is picked before it.
    """
    names = list(RULES[rule_name].params)
    compared = tuple(name for name in COMPARISON if name in names) if "op" in names else ()
    rows = []
    for name in names:
        if name == "op":
            rows.append(compared)
        elif name not in compared:
            rows.append((name,))
    return sorted(rows, key=_is_read_with_some_settings_only)


def _is_read_with_some_settings_only(row: tuple[str, ...]) -> bool:
    """Whether a row holds one parameter that other settings decide. ``value_max`` follows ``op`` on its row."""
    return len(row) == 1 and row[0] in READ_ONLY_WHEN


def choices(rule_name: str, parameter: str) -> list | None:
    """Return the values a parameter accepts when it is a closed list (Literal or vocabulary), else None."""
    rule = RULES[rule_name]
    if parameter in ALLOWED:
        return sorted(ALLOWED[parameter])
    hint = typing.get_type_hints(rule.function).get(parameter)
    if typing.get_origin(hint) is typing.Literal:
        return list(typing.get_args(hint))
    return None


def is_list(rule_name: str, parameter: str) -> bool:
    """Return whether a parameter takes several names."""
    return typing.get_type_hints(RULES[rule_name].function).get(parameter) == Names
