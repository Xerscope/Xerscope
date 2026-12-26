"""An expression in words: the label of a filter ("Not critical", "Start 01/05/2026–31/05/2026")."""

from __future__ import annotations

import pandas as pd

from ...xer.pmxml import CONSTRAINT_TYPE
from ..quality.p6.check_schedule import P6_HARD_CONSTRAINTS
from .grammar import And, Atom, Expr, Not, Or
from .vocab import Vocabulary


def resource_name(rsrc_id: str, vocab: Vocabulary) -> str:
    """Return the short name and the name of a resource, as the page writes it."""
    short, name = vocab.resources.get(rsrc_id, ("", rsrc_id))
    return short or name


# --- written forms ----------------------------------------------------------------------------


# P6 Professional's hard set (Check Schedule, 101248) in P6's constraint names: "hard" differs
# between P6, P6 EPPM and DCMA (docs/standards.md), so the filter says which one it reads
_P6_NAME = {code: name for name, code in CONSTRAINT_TYPE.items()}
_P6_HARD = ", ".join(_P6_NAME[code] for code in P6_HARD_CONSTRAINTS)

SAY: dict = {
    "status": {"Not started": "not started", "In progress": "in progress", "Complete": "complete"},
    "float": {
        "Critical": "critical",
        "Near critical": "near critical",
        "Normal": "with float",
        "Complete": "complete",
    },
    "word": 'named "{}"',
    "milestone": "milestones",
    "loe": "level of effort",
    "late": "late (finish after baseline finish)",
    "id": "Activity ID {}",
    "constraint": {
        "any": "with a constraint",
        "hard": f"with a hard constraint (P6: {_P6_HARD})",
        "soft": "with a soft constraint",
    },
    "pred": "with a predecessor",
    "succ": "with a successor",
    "longest": "driving (P6 longest path)",
    "without": {"constraint": "without constraint", "pred": "without predecessor", "succ": "without successor"},
    "measure": {"tf": "total float", "od": "original duration", "rd": "remaining duration", "pct": "% complete"},
    "unit": {"d": " d", "h": " h", "%": " %"},
}


def say_label(expr: Expr, vocab: Vocabulary) -> str:
    """Return the label of a filter: the expression in words, capitalised ("Not critical")."""
    text = _said(expr, vocab)
    return text[:1].upper() + text[1:]


def _said(expr: Expr, vocab: Vocabulary) -> str:
    if _is_without(expr):
        return SAY["without"][expr.item.kind]
    if isinstance(expr, Not):
        inner = _said(expr.item, vocab)
        return f"not ({inner})" if isinstance(expr.item, And | Or) else f"not {inner}"
    if isinstance(expr, And | Or):
        parts = [f"({_said(item, vocab)})" if isinstance(item, And | Or) else _said(item, vocab) for item in expr.items]
        return (" and " if isinstance(expr, And) else " or ").join(parts)
    return _say_atom(expr, vocab)


def _is_without(expr: Expr) -> bool:
    """Return whether NOT is on a predecessor, a successor or any constraint: it reads "without ..."."""
    item = expr.item if isinstance(expr, Not) else None
    return isinstance(item, Atom) and item.kind in SAY["without"] and item.value in (None, "any")


def _say_atom(atom: Atom, vocab: Vocabulary) -> str:
    kind, value = atom.kind, atom.value
    if kind in ("status", "float"):
        return SAY[kind].get(value, value)
    if kind == "wbs":
        return f"in {vocab.wbs.get(value, value)}"
    if kind == "code":
        code_type, code_value, _ = vocab.codes.get(value, ("", value, ""))
        return f"{code_type} {code_value}".strip()
    if kind == "resource":
        return f"with {resource_name(value, vocab)}"
    if kind in ("word", "id"):
        return SAY[kind].format(value)
    if kind == "constraint":
        return SAY["constraint"][value]
    if kind == "cmp":
        measure, op, number, unit = value
        return f"{SAY['measure'][measure]} {op} {number:g}{SAY['unit'][unit]}"
    if kind == "date":
        return _say_dates(*value)
    return SAY.get(kind, kind)


def _say_dates(column: str, low: pd.Timestamp | None, high: pd.Timestamp | None) -> str:
    """Return "start 26/10/2026–01/11/2026", "finish before 01/01/2027" or "start from 16/11/2026"."""
    if low is None:
        return f"{column} before {high:%d/%m/%Y}"
    if high is None:
        return f"{column} from {low:%d/%m/%Y}"
    return f"{column} {low:%d/%m/%Y}–{high - pd.Timedelta(days=1):%d/%m/%Y}"
