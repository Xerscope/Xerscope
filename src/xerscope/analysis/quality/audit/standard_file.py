"""A check written as the ``[[metric]]`` table of a standard file."""

from __future__ import annotations

import json

from ..rules import RULES
from ..standards import Metric, number_text


def toml_block(metric: Metric) -> str:
    """Return the [[metric]] table of ``metric``, ready to paste into a standard file."""
    lines = ["[[metric]]", f"id = {_toml_value(metric.id)}"]
    lines += _optional_lines(item=metric.item, group=metric.group)
    lines += [f"name = {_toml_value(metric.name)}", f"rule = {_toml_value(metric.rule)}"]
    lines += _optional_lines(description=metric.description)
    if metric.unit != RULES[metric.rule].unit:
        lines.append(f"unit = {_toml_value(metric.unit)}")
    lines.append(f"target = {_toml_value(metric.threshold_label)}")
    if metric.params:
        lines.append(_params_line(metric.params))
    lines += _optional_lines(source=metric.source)
    return "\n".join(lines)


def _optional_lines(**keys: str) -> list[str]:
    """Return a ``key = value`` line for each key that has a value."""
    return [f"{key} = {_toml_value(value)}" for key, value in keys.items() if value]


def _params_line(params: dict) -> str:
    """Return the parameters as one inline table."""
    inner = ", ".join(f"{name} = {_toml_value(value)}" for name, value in params.items())
    return f"params = {{ {inner} }}"


def _toml_value(value) -> str:
    """Return a value as TOML writes it: flag, number, list or string."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        # past 64 bits a whole number is refused on load: kept a float, with its exponent
        return repr(float(value)) if abs(value) >= 2**63 else number_text(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    # a JSON string is a TOML basic string (the file is UTF-8), but for U+007F, which TOML wants escaped
    return json.dumps(str(value), ensure_ascii=False).replace("\x7f", "\\u007F")
