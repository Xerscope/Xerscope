"""The tasks an expression names, as a mask over the page's rows; a funnel of them in one line."""

from __future__ import annotations

import operator
from dataclasses import dataclass, field

import pandas as pd

from ...xer import Snapshot
from ..schedule.baseline import Baseline
from ..schedule.populations import Funnel
from .grammar import Atom
from .text import number_forms, parts_of, words_of


@dataclass(frozen=True)
class Context:
    """What an atom may read besides the rows: the file (codes, assignments, links, calendars),
    the WBS tree and the page's baseline (for late).

    ``cut``: the words of the rows' IDs and names, filled by the first word read; it serves these rows only.
    """

    snapshot: Snapshot
    nodes: pd.DataFrame | None = None
    baseline: Baseline | None = None
    cut: dict[str, list[tuple[list[str], list[str]]]] = field(default_factory=dict, compare=False, repr=False)


def funnel_line(funnel: Funnel) -> str:
    """ "212 → WBS CIV · Civil works 48 → status Not started 30 → float Critical 3": the population
    step by step, in one line, for the page's caption."""
    return " → ".join([str(funnel.start), *(f"{step.label} {step.left}" for step in funnel.steps)])


def mask(atom: Atom, rows: pd.DataFrame, context: Context) -> pd.Series:
    """The rows in the set ``atom`` names, as ``ATOMS`` reads it (docs/architecture.md, Ask); NOT, OR and AND
    of those sets are ``proposals``'."""
    return ATOMS[atom.kind](rows, atom.value, context).fillna(False).astype(bool)


def whole_words(rows: pd.DataFrame, phrase: str, context: Context) -> pd.Series:
    """Rows whose Activity ID or name writes ``phrase`` in whole words, in a row, each singular or plural
    (``text.number_forms``); a word alone may also be the part of one alphabet of a mixed one ("泵P101")."""
    wanted = [frozenset(number_forms(word)) for word in words_of(phrase)]
    return _column_holds(rows, "task_code", wanted, context) | _column_holds(rows, "task_name", wanted, context)


def _column_holds(rows: pd.DataFrame, column: str, wanted: list[frozenset[str]], context: Context) -> pd.Series:
    held = [_is_written_in(words, parts, wanted) for words, parts in _cut_words(rows, column, context)]
    return pd.Series(held, index=rows.index, dtype=bool)


def _cut_words(rows: pd.DataFrame, column: str, context: Context) -> list[tuple[list[str], list[str]]]:
    """Return, for each row, the words of ``column`` and their parts of one alphabet, cut once into ``context``."""
    if column not in context.cut:
        context.cut[column] = [_words_and_parts(written) for written in rows[column]]
    return context.cut[column]


def _words_and_parts(written: str) -> tuple[list[str], list[str]]:
    words = words_of(written)
    return words, [part for word in words for part in parts_of(word)]


def _is_written_in(words: list[str], parts: list[str], wanted: list[frozenset[str]]) -> bool:
    """Return whether a text of ``words`` holds the words ``wanted``, each given in the forms it may take."""
    if len(wanted) == 1:
        return not (wanted[0].isdisjoint(words) and wanted[0].isdisjoint(parts))
    starts = range(len(words) - len(wanted) + 1)
    return any(all(map(operator.contains, wanted, words[start : start + len(wanted)])) for start in starts)


def _wbs(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    from ..schedule.wbs import subtree_ids

    if context.nodes is None or value not in set(context.nodes["wbs_id"]):
        return rows["wbs_id"] == value
    return rows["wbs_id"].isin(subtree_ids(context.nodes, value))


def _code(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    values = context.snapshot.code_values
    code_type = values.loc[values["code_id"] == value, "code_type"]
    if code_type.empty:
        return pd.Series(False, index=rows.index)
    return rows["task_code"].isin(context.snapshot.tasks_with_codes(code_type.iloc[0], {value}))


def _resource(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    assigned = context.snapshot.assignments
    return rows["task_code"].isin(set(assigned.loc[assigned["rsrc_id"] == value, "task_code"]))


def _category(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    return rows["category"] == value


def _compare(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    """measure op number unit: hours against hours (a number of days times the activity's own
    hours per day), % complete against its percentage; total float only on open work."""
    measure, op, number, unit = value
    column = rows[MEASURE_COLUMNS[measure]]
    if measure == "tf":
        column = column.where(~rows["is_complete"].astype(bool))
    limit = number * rows["hours_per_day"] if unit == "d" else number
    return OPERATORS[op](column, limit)


def _dated(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    """start or finish in [low, high); active: the activity overlaps [low, high)."""
    column, low, high = value
    first = rows["start"] if column == "active" else rows[column]
    last = rows["finish"] if column == "active" else rows[column]
    kept = pd.Series(True, index=rows.index)
    if high is not None:
        kept &= first < high
    if low is not None:
        kept &= last >= low
    return kept


def _constrained(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    """Any primary or secondary constraint, or P6 Professional's hard / soft set (101248) with a
    start constraint ignored once started, as P6-02 and P6-03 count."""
    from ..quality.p6.check_schedule import P6_HARD_CONSTRAINTS, SOFT_CONSTRAINTS
    from ..schedule.populations import constrained_by

    if value == "any":
        return rows["cstr_type"].fillna("").astype(str).ne("") | rows["cstr_type2"].fillna("").astype(str).ne("")
    kinds = P6_HARD_CONSTRAINTS if value == "hard" else SOFT_CONSTRAINTS
    return constrained_by(rows, kinds, ignore_started_starts=True)


def _late(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    """P6 Check Schedule Late Activities (P6-12, 101248; finish variance in working time, 46278):
    open activities forecast to finish later than their baseline finish, the planned finish
    when the baseline has none (or no baseline is given). The set only: P6-12's population
    (milestones and LOE out) is the check's, so "jalons en retard" keeps its milestones."""
    finish = pd.Series(pd.NaT, index=rows.index, dtype="datetime64[ns]")
    if context.baseline is not None:
        finish = rows[["task_code"]].join(context.baseline.frame[["bl_finish"]], on="task_code")["bl_finish"]
    finish = finish.combine_first(rows["target_end_date"])
    variance = context.snapshot.work_hours(rows["clndr_id"], finish, rows["finish"])
    return ~rows["is_complete"].astype(bool) & (variance > 0)


def _linked(rows: pd.DataFrame, value, context: Context) -> pd.Series:
    """A predecessor (pred) or successor (succ) in the project, or in another project (as P6-01)."""
    from ..schedule.populations import has_predecessor_in_project, has_successor_in_project

    if value == "pred":
        return has_predecessor_in_project(context.snapshot, rows) | rows["has_external_pred"].astype(bool)
    return has_successor_in_project(context.snapshot, rows) | rows["has_external_succ"].astype(bool)


MEASURE_COLUMNS = {
    "tf": "total_float_hr_cnt",
    "od": "target_drtn_hr_cnt",
    "rd": "remain_drtn_hr_cnt",
    "pct": "pct_complete",
}
OPERATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq, ">=": operator.ge, ">": operator.gt}

ATOMS = {  # atom kind -> the rows it names
    "status": lambda rows, value, context: rows["status"] == value,
    "float": _category,  # viz.gantt.categorise: Critical follows the project's critical path definition
    "wbs": _wbs,  # the node's branch
    "code": _code,
    "resource": _resource,
    "milestone": lambda rows, value, context: rows["is_milestone"],
    "loe": lambda rows, value, context: rows["is_loe"],
    "word": whole_words,
    "late": _late,  # finish later than the baseline finish (P6-12); "negative float" is a tf comparison
    "id": lambda rows, value, context: rows["task_code"] == value,
    "cmp": _compare,
    "date": _dated,
    "constraint": _constrained,
    "pred": lambda rows, value, context: _linked(rows, "pred", context),
    "succ": lambda rows, value, context: _linked(rows, "succ", context),
    "longest": lambda rows, value, context: rows["on_longest_path"] & ~rows["is_complete"],  # driving, as P6 flags it
}
