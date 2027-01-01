"""The register of rules: what a rule takes, what it returns, and how ``@rule`` records it.

A rule is a function ``rule_name(context, parameter=default, ...) -> RuleOutput``. ``@rule``
files it in ``RULES`` under the name a standard's TOML writes.

Docstring convention. ``explain`` words a result from the rule's docstring:

    Constrained tasks.                    <- title (label of the flagged list)

    Counts: constrained / checked              <- numerator word / denominator word
    Excludes: completed tasks.            <- population lines, zero or more, shown as written
    Constraint types: A, B,
        continued on an indented line.         <- an indented line continues the one above

    Everything after the next blank line is the method text (what ``--rules`` prints).

The blank line above ``Counts:`` may be left out. A docstring without ``Counts:`` is all method
text. Rules whose population depends on their parameters (the generic ones) leave out the
population lines: ``explain`` writes those from the parameters.
"""

from __future__ import annotations

import inspect
import operator
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ...schedule.populations import Funnel
from .parameters import (
    check_band,
    check_constraint_types,
    check_names,
    check_spans,
    check_types,
    check_unread,
    check_vocabulary,
)

Unit = Literal["%", "ratio", "count", "days", "pass/fail"]

COMPARE = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge, "==": operator.eq}


@dataclass
class AnalysisContext:
    """What a rule reads: one update, its series and the baseline picked."""

    snapshot: Snapshot
    store: SnapshotStore | None = None
    baseline: Baseline | None = None


@dataclass
class RuleOutput:
    """What a rule found; the target of the standard decides afterwards whether it passes."""

    flagged: pd.DataFrame = field(default_factory=pd.DataFrame)
    numerator: int | None = None
    denominator: int | None = None
    value: float | None = None  # set by ratio / pass-fail rules; % and counts are derived
    note: str = ""
    checked: pd.DataFrame | None = None  # the rows behind the denominator
    funnel: Funnel | None = None  # how ``checked`` was cut from the file, step by step
    counted: pd.DataFrame | None = None  # the rows behind the numerator, when they are not ``flagged``
    status: Literal["info"] | None = None  # "info" when the rule reports a value for review, not against the target
    trace_task: str = ""  # the Activity ID whose logic explains the value: the page leads to it in Trace Logic


@dataclass(frozen=True)
class Rule:
    """One registered rule: its function, its unit and the words of its docstring."""

    name: str
    function: Callable[..., RuleOutput]
    unit: Unit
    doc: str  # the method text: the docstring without its header
    needs_baseline: bool = False
    links: bool = False  # True when the flagged rows are relationships, not activities
    title: str = ""  # label of the flagged list, from the docstring header
    numerator_word: str = "flagged"
    denominator_word: str = "checked"
    population: tuple[str, ...] = ()  # fixed population lines, from the docstring header

    @property
    def params(self) -> dict[str, object]:
        """The parameters and their defaults, in the order of the signature (``context`` left out)."""
        signature = inspect.signature(self.function)
        return {name: parameter.default for name, parameter in list(signature.parameters.items())[1:]}

    def validate(self, params: dict) -> None:
        """Raise ValueError for a parameter of a TOML metric that the rule cannot take.

        Checked on load against the rule's signature (name, choice, number, flag or list of
        names), so a bad standard is refused before any check runs.
        """
        check_names(self.name, self.params, params)
        check_types(self.name, typing.get_type_hints(self.function), params)
        check_vocabulary(self.name, params)
        check_unread(self.name, params)
        settings = {**self.params, **params}  # what the rule will run with
        check_band(self.name, settings)
        check_spans(self.name, params)
        check_constraint_types(self.name, settings)


RULES: dict[str, Rule] = {}


def rule(name: str, unit: Unit, needs_baseline: bool = False, links: bool = False):
    """Register the decorated function in ``RULES`` under ``name``."""

    def register(function):
        fields = read_docstring(inspect.getdoc(function) or "")
        RULES[name] = Rule(name, function, unit, needs_baseline=needs_baseline, links=links, **fields)
        return function

    return register


def read_docstring(doc: str) -> dict:
    """Split a docstring (convention at the top of this file) into Rule fields."""
    header, _, method = doc.partition("\n\n")
    if method.startswith("Counts:"):
        counts, _, method = method.partition("\n\n")
        header += "\n" + counts
    lines = _join_continued_lines(header)
    if len(lines) < 2 or not lines[1].startswith("Counts:"):
        return {"doc": doc}
    numerator, _, denominator = lines[1].removeprefix("Counts:").partition("/")
    return {
        "doc": method,
        "title": lines[0].rstrip("."),
        "numerator_word": numerator.strip(),
        "denominator_word": denominator.strip(),
        "population": tuple(lines[2:]),
    }


def _join_continued_lines(header: str) -> list[str]:
    """Return the lines of a docstring header, an indented line joined to the one above."""
    lines: list[str] = []
    for line in header.splitlines():
        if line.startswith(" ") and lines:
            lines[-1] += " " + line.strip()
        else:
            lines.append(line)
    return lines
