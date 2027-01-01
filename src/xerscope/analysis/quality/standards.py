"""Standards as data.

A standard is a TOML file: a header plus a list of metrics, each one a rule from
``rules/`` with its parameters and a target. The built-in ones (P6 Check Schedule,
DCMA 14-Point, DECM, Integrity) live in ``xerscope/standards/`` and name one explicit check
each; yours can live anywhere and use the same format (see ``custom-template.toml``)::

    [standard]
    id = "ACME"
    name = "ACME scheduling standard"

    [[metric]]
    id = "ACME-01"
    name = "Open ends"
    rule = "missing_logic"
    target = "<= 2%"
    params = { exclude = ["complete", "loe"], succ_exempt = ["project_finish"] }

A file is validated on load (unknown rule, parameter or value -> error naming it), so a
typo fails loudly instead of silently changing a result.
"""

from __future__ import annotations

import functools
import operator
import re
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal
from importlib import resources
from pathlib import Path
from typing import Literal

from .rules import COMPARE, RULES, Rule, Unit

# Read on a stripped text: two runs of blanks around an optional "%" would be tried in every split of a long one
_TARGET = re.compile(r"(<=|>=|==|<|>)\s*(-?\d+(?:\.\d+)?)\s*(%?)")
# A metric id names memo keys, CSV columns and the `--flagged` files (<file>_<id>.csv): no separator
_ID = re.compile(r"^[A-Za-z0-9._-]+$")
UNITS = {"%", "ratio", "count", "days", "pass/fail"}


def number_text(value: float) -> str:
    """A number of a standard as it is written: every digit, no exponent (the form ``parse_target``
    reads), and a whole number without a decimal point."""
    return format(Decimal(str(value)), "f").removesuffix(".0")


@dataclass(frozen=True)
class Metric:
    id: str
    name: str
    standard: str
    rule: str
    description: str = ""
    params: dict = field(default_factory=dict, hash=False, compare=False)
    unit: Unit = "%"
    comparator: str | None = None  # None = informational
    threshold: float | None = None
    source: str = ""
    group: str = ""  # section of the report (P6: Inflexibility and Inefficiency, ...)
    item: str = ""  # the criterion of the source this metric belongs to; "" = its own (standard_score)

    @property
    def needs_baseline(self) -> bool:
        return RULES[self.rule].needs_baseline

    @property
    def threshold_label(self) -> str:
        if self.unit == "pass/fail" and self.comparator:
            return "pass"
        if self.comparator is None or self.threshold is None:
            return "info"
        return f"{self.comparator} {number_text(self.threshold)}{'%' if self.unit == '%' else ''}"

    def evaluate(self, value: float | None) -> Literal["pass", "fail", "info", "n/a"]:
        if value is None:
            return "n/a"
        if self.comparator is None or self.threshold is None:
            return "info"
        return "pass" if COMPARE[self.comparator](round(value, 6), self.threshold) else "fail"


@dataclass(frozen=True)
class Standard:
    id: str
    name: str
    metrics: tuple[Metric, ...]
    description: str = ""
    source: str = ""
    path: str = ""

    def __getitem__(self, metric_id: str) -> Metric:
        for metric in self.metrics:
            if metric.id == metric_id:
                return metric
        raise KeyError(f"{self.id} has no metric {metric_id!r}")


def parse_target(text: str | None, unit: str) -> tuple[str | None, float | None]:
    """``target`` as (comparator, threshold): None for an informational metric. 'pass' is the only
    target of a pass/fail rule (the rule's 1 or 0 against 1), and a number never is."""
    if text is None or str(text).strip().lower() in ("", "info"):
        return None, None
    if str(text).strip().lower() == "pass":
        if unit != "pass/fail":
            raise ValueError(f"target 'pass' needs unit 'pass/fail', the metric unit is {unit!r}")
        return "==", 1.0
    match = _TARGET.fullmatch(str(text).strip())
    if not match:
        raise ValueError(f"target {text!r}: write e.g. '<= 5%', '>= 0.95', '== 0' or 'pass'")
    if unit == "pass/fail":
        raise ValueError(f"target {text!r}: a pass/fail metric takes 'pass' or 'info'")
    comparator, threshold, percent_sign = match.groups()
    if percent_sign and unit != "%":
        raise ValueError(f"target {text!r} is a percentage but the metric unit is {unit!r}")
    return comparator, float(threshold)


# What a standard may hold: each check is computed on every page that lists it, each text is shown.
MAX_CHECKS = 64  # P6 Check Schedule, the longest built-in, holds 18
MAX_SHORT_TEXT = 200  # characters: an id, a name, a group
MAX_LONG_TEXT = 4000  # a description, a source


def _check_lengths(table: dict) -> None:
    """Raise ValueError naming the first text of a [standard] or [[metric]] table that is too long."""
    for key, value in table.items():
        limit = MAX_LONG_TEXT if key in ("description", "source") else MAX_SHORT_TEXT
        if isinstance(value, str) and len(value) > limit:
            raise ValueError(f"{key} has {len(value)} characters; at most {limit}")


_TEXT_KEYS = ("id", "name", "rule", "description", "unit", "target", "source", "group", "item")


def _check_names(entry: dict, seen_ids: set[str]) -> None:
    """Raise ValueError when a text key is missing or not a text, or the id is malformed or already taken."""
    for key in ("id", "name", "rule"):
        if key not in entry:
            raise ValueError(f"missing {key!r}")
    for key in _TEXT_KEYS:
        if key in entry and not isinstance(entry[key], str):
            raise ValueError(f"{key} must be a string, got {entry[key]!r}")
    _check_lengths(entry)
    if not _ID.match(entry["id"]):
        raise ValueError(f"id {entry['id']!r}: letters, digits, '.', '_' and '-' only")
    if entry["id"] in seen_ids:
        raise ValueError("duplicate id")


def _checked_unit(entry: dict, rule: Rule) -> Unit:
    """The unit of a metric, its rule's by default; raises ValueError when the rule cannot give it."""
    unit = entry.get("unit", rule.unit)
    if unit not in UNITS:
        raise ValueError(f"unit {unit!r} not in {sorted(UNITS)}")
    if unit != rule.unit and {unit, rule.unit} != {"%", "count"}:
        raise ValueError(
            f"metric {entry.get('id')!r}: unit {unit!r} does not fit rule {rule.name!r} ({rule.unit}); "
            "only % and count are interchangeable"
        )
    return unit


def _parse_metric(entry: dict, standard_name: str, seen_ids: set[str]) -> Metric:
    """One [[metric]] table checked and turned into a Metric; raises ValueError with the reason."""
    _check_names(entry, seen_ids)
    seen_ids.add(entry["id"])
    if entry["rule"] not in RULES:
        raise ValueError(f"unknown rule {entry['rule']!r}; available: {sorted(RULES)}")
    rule = RULES[entry["rule"]]
    if not isinstance(entry.get("params", {}), dict):
        raise ValueError(f'params must be a table, e.g. params = {{ exclude = ["complete"] }}, got {entry["params"]!r}')
    params = dict(entry.get("params", {}))
    rule.validate(params)
    unit = _checked_unit(entry, rule)
    comparator, threshold = parse_target(entry.get("target"), unit)
    extra = set(entry) - {*_TEXT_KEYS, "params"}
    if extra:
        raise ValueError(f"unknown key(s) {sorted(extra)}")
    return Metric(
        id=entry["id"],
        name=entry["name"],
        standard=standard_name,
        rule=entry["rule"],
        description=entry.get("description", rule.doc.splitlines()[0] if rule.doc else ""),
        params=params,
        unit=unit,
        comparator=comparator,
        threshold=threshold,
        source=entry.get("source", ""),
        group=entry.get("group", ""),
        item=entry.get("item", ""),
    )


def _head(data: dict, where: str) -> dict:
    """Return the [standard] table once its id, name and texts are checked."""
    head = data.get("standard")
    if not isinstance(head, dict) or "id" not in head or "name" not in head:
        raise ValueError(f"{where}: needs a [standard] table with id and name")
    for key in ("id", "name", "description", "source"):
        if key in head and not isinstance(head[key], str):
            raise ValueError(f"{where}: [standard] {key} must be a string, got {head[key]!r}")
    try:
        _check_lengths(head)
    except ValueError as error:
        raise ValueError(f"{where}: [standard] {error}") from None
    if not _ID.match(head["id"]):
        raise ValueError(f"{where}: [standard] id {head['id']!r}: letters, digits, '.', '_' and '-' only")
    return head


def _entries(data: dict, where: str) -> list:
    """Return the [[metric]] tables, at most ``MAX_CHECKS``."""
    entries = data.get("metric", [])
    if not isinstance(entries, list):
        raise ValueError(f"{where}: 'metric' must be an array of tables ([[metric]]), got {entries!r}")
    if len(entries) > MAX_CHECKS:
        raise ValueError(f"{where}: {len(entries)} checks; a standard holds at most {MAX_CHECKS}")
    return entries


def parse_standard(data: dict, path: str = "") -> Standard:
    """The TOML document checked, shape first (every error is a ValueError naming the file and
    the key, so a wrong file is reported by the app and the CLI instead of crashing them)."""
    where = path or "standard"
    head, entries = _head(data, where), _entries(data, where)
    metrics = []
    seen_ids: set[str] = set()
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"{where}: metric #{number}: expected a [[metric]] table, got {entry!r}")
        try:
            metrics.append(_parse_metric(entry, head["name"], seen_ids))
        except ValueError as error:
            raise ValueError(f"{where}: metric #{number} ({entry.get('id', '?')}): {error}") from None
    if not metrics:
        raise ValueError(f"{where}: no [[metric]] defined")
    return Standard(head["id"], head["name"], tuple(metrics), head.get("description", ""), head.get("source", ""), path)


def decode(data: bytes) -> str:
    """UTF-8 (with or without BOM), or UTF-16 as Windows PowerShell 5 writes with '>'."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def load_standard(path: str | Path) -> Standard:
    file = Path(path)
    return loads_standard(file.read_bytes(), file.name)


def loads_standard(text: str | bytes, name: str = "uploaded.toml") -> Standard:
    try:
        if isinstance(text, bytes):
            text = decode(text)
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{name}: invalid TOML: {error}") from None
    except RecursionError:  # thousands of nested inline tables: tomllib recurses once per level
        raise ValueError(f"{name}: TOML too deeply nested") from None
    except ValueError as error:  # bytes that are not UTF-8 nor UTF-16, an integer of more than 4300 digits
        raise ValueError(f"{name}: {error}") from None
    return parse_standard(data, name)


BUILTIN_DIR = resources.files("xerscope") / "standards"


def builtin_standards() -> dict[str, Standard]:
    """The standards xerscope ships, by id: a new dict each call, its Standard objects shared."""
    return dict(_packaged_standards())


@functools.cache
def _packaged_standards() -> dict[str, Standard]:
    """The packaged files, parsed once per process: they do not change while it runs."""
    standards = {}
    for entry in sorted(BUILTIN_DIR.iterdir(), key=operator.attrgetter("name")):
        if entry.name.endswith(".toml") and not entry.name.startswith("custom-template"):
            standard = parse_standard(tomllib.loads(entry.read_text(encoding="utf-8")), entry.name)
            standards[standard.id] = standard
    return standards


def template_text() -> str:
    return (BUILTIN_DIR / "custom-template.toml").read_text(encoding="utf-8")


def discover_standards(*dirs: str | Path) -> tuple[dict[str, Standard], list[str]]:
    """Built-ins plus every ``*.toml`` in ``dirs``; returns (standards, load errors)."""
    found = builtin_standards()
    errors = []
    # a folder that does not exist holds no file
    files = [file for folder in dirs for file in sorted(Path(folder).expanduser().glob("*.toml"))]
    for file in files:
        try:
            standard = load_standard(file)
        except (ValueError, OSError) as error:
            errors.append(str(error))
            continue
        replaced = found.get(standard.id)
        if replaced:
            errors.append(f"{file.name}: id {standard.id!r} replaces the standard of that id ({replaced.name})")
        found[standard.id] = standard
    return found, errors
