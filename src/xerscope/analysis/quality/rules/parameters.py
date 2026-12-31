"""What a standard may write as parameters of a rule, and what is refused when it is loaded.

A refusal is a ValueError that names the rule and the parameter. The point is that a typo must
never give a silent pass: ``value = nan`` would flag nothing, and so would reversed bounds or
``constraints`` with no type to look for.
"""

from __future__ import annotations

import math
import typing
from collections.abc import Sequence
from typing import Literal

import pandas as pd

from ....xer.model import CONSTRAINT
from ...schedule.populations import EXCLUSIONS

Names = Sequence[str]  # TOML gives lists, defaults are tuples
Op = Literal["<", "<=", ">", ">="]  # how a standard compares a measure with its ``value``

# Each closed vocabulary is declared once: key -> label for explain (exclusions: populations.EXCLUSIONS).
EXEMPT: dict[str, str] = {
    "started": "started tasks",
    "start_milestone": "start milestones",
    "finish_milestone": "finish milestones",
    "project_start": "the project's first task",
    "project_finish": "the project's last task",
    "single_project_start": "the project's first task, when it is the only one on the earliest start",
    "single_project_finish": "the project's last task, when it is the only one on the latest finish",
}
ALLOWED: dict[str, set[str]] = {
    "exclude": set(EXCLUSIONS),
    "pred_exempt": set(EXEMPT),
    "succ_exempt": set(EXEMPT),
    "types": set(CONSTRAINT),
}

# Parameters a rule reads with some of its settings only: when, as the refusal says it (``is_read``).
READ_ONLY_WHEN = {"value_max": "with op 'between'", "missing_baseline": "with due_from 'snapshot'"}

# Settings in days or hours. A slip of 0 or less delays nothing; a status period of 0 or less compares an update
# with itself or a later one; a limit, window or tolerance below 0 has no meaning.
ABOVE_ZERO = ("slip_days", "status_period_days")
NOT_NEGATIVE = ("limit_days", "limit_hours", "riding_window_wd", "remaining_tolerance_wd", "tolerance_hours")


def is_read(name: str, params: dict) -> bool:
    """Whether a rule reads its parameter ``name`` with these ``params``.

    ``value_max`` bounds a band and nothing else (``_within``); ``missing_baseline`` says how the
    update's own due tasks count, and ``due_from = "baseline"`` counts them in the baseline (``bei``).
    """
    if name == "value_max":
        return params.get("op") == "between"
    if name == "missing_baseline":
        return params.get("due_from") != "baseline"
    return True


def check_names(rule_name: str, defaults: dict, params: dict) -> None:
    """Refuse a parameter the rule does not have."""
    unknown = set(params) - set(defaults)
    if unknown:
        raise ValueError(f"rule {rule_name!r} has no parameter(s) {sorted(unknown)}; allowed: {sorted(defaults)}")


def check_types(rule_name: str, hints: dict, params: dict) -> None:
    """Refuse a value of the wrong kind for its annotation: choice, flag, number or list of names."""
    for name, value in params.items():
        _check_value(f"{rule_name}.{name}", hints.get(name), value)


def _check_value(where: str, hint, value) -> None:
    if typing.get_origin(hint) is Literal:
        _check_choice(where, typing.get_args(hint), value)
    elif hint is bool:
        _check_flag(where, value)
    elif hint in (float, int):
        _check_number(where, value)
    elif hint == Names:
        _check_list_of_names(where, value)


def _check_choice(where: str, choices: tuple, value) -> None:
    if value not in choices:
        raise ValueError(f"{where}: {value!r} is not one of {list(choices)}")


def _check_flag(where: str, value) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"{where}: expected true or false, got {value!r}")


def _check_number(where: str, value) -> None:
    """Refuse what is not a finite number: nan or inf would make every comparison False, a silent pass."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    # TOML 1.0.0 asks for 64-bit integers; beyond the float range math.isfinite raises OverflowError
    if isinstance(value, int) and not -(2**63) <= value < 2**63:
        raise ValueError(f"{where}: expected a number that fits in 64 bits")
    if not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number, got {value!r}")


def _check_list_of_names(where: str, value) -> None:
    """Refuse what is not a TOML array of strings: a lone string, a table, a number or a boolean."""
    is_list_of_names = isinstance(value, (list, tuple)) and all(isinstance(name, str) for name in value)
    if not is_list_of_names:
        raise ValueError(f"{where}: expected a list of names, got {value!r}")


def check_vocabulary(rule_name: str, params: dict) -> None:
    """Refuse a name outside the closed list of its parameter (``ALLOWED``)."""
    for name in sorted(set(params) & set(ALLOWED)):
        _check_known_names(f"{rule_name}.{name}", name, params[name])


def _check_known_names(where: str, name: str, values: Names) -> None:
    unknown = set(values) - ALLOWED[name]
    if unknown:
        what = "unknown" if name == "types" else "unknown value(s)"
        raise ValueError(f"{where}: {what} {sorted(unknown)}; allowed {sorted(ALLOWED[name])}")


def check_unread(rule_name: str, params: dict) -> None:
    """Refuse a setting written in the standard that the rule would ignore."""
    for name, when_read in READ_ONLY_WHEN.items():
        if name in params and not is_read(name, params):
            raise ValueError(f"{rule_name}.{name}: read {when_read} only")


def check_band(rule_name: str, settings: dict) -> None:
    """Refuse ``op = "between"`` with ``value_max`` below ``value``.

    Reversed bounds flag nothing and would pass silently.
    """
    if settings.get("op") == "between" and settings["value_max"] < settings["value"]:
        low, high = settings["value"], settings["value_max"]
        raise ValueError(f"{rule_name}: op 'between' needs value_max ({high}) >= value ({low})")


def check_spans(rule_name: str, params: dict) -> None:
    """Refuse a number of days or hours that would make a check answer on nothing, or fail to run."""
    for name in ABOVE_ZERO:
        if params.get(name, 1) <= 0:
            raise ValueError(f"{rule_name}.{name}: expected a number above 0, got {params[name]:g}")
    for name in NOT_NEGATIVE:
        if params.get(name, 0) < 0:
            raise ValueError(f"{rule_name}.{name}: expected 0 or more, got {params[name]:g}")
    if params.get("status_period_days", 1) > pd.Timedelta.max.days:
        raise ValueError(f"{rule_name}.status_period_days: expected at most {pd.Timedelta.max.days} days")


def check_constraint_types(rule_name: str, settings: dict) -> None:
    """Refuse ``constraints`` with no type: it looks for none and would pass on any schedule."""
    if rule_name == "constraints" and not settings["types"]:
        raise ValueError(f"{rule_name}.types: name at least one constraint type; allowed {sorted(ALLOWED['types'])}")
