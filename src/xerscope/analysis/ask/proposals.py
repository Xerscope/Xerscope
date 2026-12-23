"""A sentence as a set of filters the reader sets: one choice per word, none applied for them.

    asked = propose("tout le commissioning du mois de mai", vocabulary, nodes)
    asked.slots[0].word      # "commissioning"
    asked.slots[0].readings  # WBS: Commissioning (2 branches), Phase: Commissioning, Name contains…, each branch alone
    picks = likeliest(asked, population)          # {slot: label}, the first choices that give a task together
    funnel_of(asked, picks, population).rows      # the tasks; a filter is a step

A word merely close to one of the file has readings, but none is picked for the reader (``Slot.is_guess``).
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from ...xer import Snapshot
from ..baseline import Baseline
from ..populations import Funnel, as_flag
from .filters import say_label
from .funnel import Context, mask
from .grammar import ANCHORS, GRAMMAR_WORDS, And, Atom, Expr, Or
from .lexer import Item, clause_items
from .names import Names, Reading
from .parser import MAX_CHARS, parsed
from .text import STOP, tokens
from .vocab import Vocabulary

LIKELY = 4  # readings of one word tried when looking for the choices that give a task together
LONGEST_NAME = 6  # words of a name looked up as one
# what a planner writes around the names: it filters nothing
FILLER = frozenset(
    [
        "je",
        "veux",
        "voudrais",
        "tout",
        "toutes",
        "everything",
        "what",
        "which",
        "when",
        "want",
        "see",
        "give",
        "need",
        "travaux",
        "works",
        "work",
        "i",
    ]
)


Picks = Mapping[int, str | None]  # {Slot.at: the label of the reading picked, None for "any"}


@dataclass(frozen=True)
class Slot:
    """One word of the sentence that filters, and what it may mean, the likeliest first."""

    at: int  # its place in the sentence
    word: str
    readings: tuple[Reading, ...]
    is_guess: bool = False  # the file holds no such word: the readings are those of a close one


@dataclass(frozen=True)
class Asked:
    """A sentence read: its slots, the words nothing holds, and the grammar between the slots."""

    slots: tuple[Slot, ...]
    unread: tuple[str, ...]
    items: tuple[Item, ...]  # the operators and, for each slot, its place


@dataclass(frozen=True)
class Population:
    """The tasks a sentence filters, and what its filters read beside them."""

    tasks: pd.DataFrame
    snapshot: Snapshot
    nodes: pd.DataFrame  # analysis.wbs.tree
    baseline: Baseline | None
    vocab: Vocabulary


def propose(text: str, vocab: Vocabulary, nodes: pd.DataFrame) -> Asked:
    """Return what each word of ``text`` may mean in the schedule of ``vocab``."""
    said = tokens(text[:MAX_CHARS])
    items, used = clause_items(said, vocab)
    date_said = _date_said(said)
    slots = {at: _grammar_slot(at, value, date_said, vocab) for at, kind, value in items if kind == "x"}
    unread = []
    for slot in _name_slots(said, used, Names(vocab, nodes)):
        if slot.readings:
            slots[slot.at] = slot
        else:
            unread.append(slot.word)
    operators = [item for item in items if item[1] != "x"]
    places: list[Item] = [(at, "x", at) for at in slots]
    return Asked(
        tuple(slots[at] for at in sorted(slots)),
        tuple(unread),
        tuple(sorted(operators + places, key=lambda item: item[0])),
    )


def likeliest(asked: Asked, population: Population) -> dict[int, str | None]:
    """Return the first readings that give a task together; the period is let go when none does."""
    sure = [slot for slot in asked.slots if not slot.is_guess]
    undecided: dict[int, str | None] = {slot.at: None for slot in asked.slots}
    for slots in (sure, [slot for slot in sure if not _is_period(slot)]):
        for picks in _combinations(slots):
            if picks and not funnel_of(asked, picks, population).rows.empty:
                return undecided | picks
    return undecided | {slot.at: slot.readings[0].label for slot in sure}


def funnel_of(asked: Asked, picks: Picks, population: Population) -> Funnel:
    """Return the funnel of the readings picked, a step per filter; a slot without a pick filters nothing."""
    masks = _Masks(population)
    funnel = Funnel(population.tasks, population.snapshot.data_date)
    for label, expr in _filters(asked, picks, masks):
        flags = masks.of(expr)
        funnel.keep(label, "ask", lambda rows, flags=flags: flags.loc[rows.index])  # type: ignore[misc]
    return funnel


def counts(asked: Asked, slot: Slot, picks: Picks, population: Population) -> dict[str | None, int]:
    """Return how many tasks each reading of ``slot`` gives with the other picks, None for the slot left out.

    The rows ``funnel_of`` would keep, counted without building a funnel per reading: a name may have hundreds.
    """
    masks = _Masks(population)

    def count(label: str | None) -> int:
        kept = pd.Series(True, index=population.tasks.index)
        for _, expr in _filters(asked, {**picks, slot.at: label}, masks):
            kept &= masks.of(expr)
        return int(kept.sum())

    return {label: count(label) for label in [None, *(reading.label for reading in slot.readings)]}


def names_level_of_effort(text: str, vocab: Vocabulary) -> bool:
    """Return whether ``text`` asks for level-of-effort tasks, which a page may hide by default."""
    items, _ = clause_items(tokens(text[:MAX_CHARS]), vocab)
    return any(isinstance(value, Atom) and value.kind == "loe" for _, _, value in items)


# --- the words of the sentence -------------------------------------------------------------------


def _grammar_slot(at: int, value: object, date_said: str | None, vocab: Vocabulary) -> Slot:
    """Return the slot of a phrase the grammar reads: a period on each date it may bound, else one reading."""
    exprs = _dates(value, date_said) if isinstance(value, Atom) and value.kind == "date" else [value]
    readings = tuple(Reading(say_label(expr, vocab), expr) for expr in exprs)  # type: ignore[arg-type]
    return Slot(at, "Dates" if isinstance(value, Atom) and value.kind == "date" else "Condition", readings)


def _dates(period: Atom, date_said: str | None) -> list[Expr]:
    """Return the dates ``period`` may bound; none named: the start first, as a planner reads "in May"."""
    bounds = period.value
    if not isinstance(bounds, tuple) or bounds[0] != "active":
        return [period]
    columns = [date_said] if date_said else ["start", "active", "finish"]
    return [Atom("date", (each, *bounds[1:])) for each in columns]


def _date_said(said: list[str]) -> str | None:
    """Return the date the sentence names away from the period: "les starts du commissioning en mai"."""
    for column, languages in ANCHORS.items():
        if any(word in phrases for phrases in languages.values() for word in said):
            return column
    return None


def _name_slots(said: list[str], used: set[int], names: Names) -> list[Slot]:
    """Return a slot for each name the grammar does not read, without a reading when nothing is close to it."""
    slots = []
    at = 0
    while at < len(said):
        size = 1 if at in used else _longest_name(said, at, used, names)
        name = " ".join(said[at : at + size])
        if at not in used and not _says_nothing(name):
            slots.append(_name_slot(at, name, names))
        at += size
    return slots


def _name_slot(at: int, name: str, names: Names) -> Slot:
    readings = names.readings(name)
    close = [] if readings else [reading for word in names.close_to(name) for reading in names.readings(word)]
    return Slot(at, name, tuple(readings or close), is_guess=bool(close))


def _longest_name(said: list[str], at: int, used: set[int], names: Names) -> int:
    """How many words from ``at`` the file holds as one name, 1 when it holds none."""
    for size in range(min(LONGEST_NAME, len(said) - at), 1, -1):
        free = not used & set(range(at, at + size))
        if free and said[at] not in STOP and names.readings(" ".join(said[at : at + size])):
            return size
    return 1


def _says_nothing(word: str) -> bool:
    return word in STOP or word in FILLER or word in GRAMMAR_WORDS or len(word) < 2


# --- the filters picked --------------------------------------------------------------------------


class _Masks:
    """The tasks of a population each expression names, computed once."""

    def __init__(self, population: Population):
        self.population = population
        self.context = Context(population.snapshot, population.nodes, population.baseline)
        self.known: dict[Expr, pd.Series] = {}

    def of(self, expr: Expr) -> pd.Series:
        if expr not in self.known:
            self.known[expr] = as_flag(mask(expr, self.population.tasks, self.context))
        return self.known[expr]


def _filters(asked: Asked, picks: Picks, masks: _Masks) -> list[tuple[str, Expr]]:
    """Return the filters of the readings picked, each with its label, joined as the sentence joins them."""
    chosen = {
        slot.at: reading for slot in asked.slots for reading in slot.readings if reading.label == picks.get(slot.at)
    }
    items = [
        (at, kind, chosen[at].expr if kind == "x" else value)
        for at, kind, value in asked.items
        if kind != "x" or at in chosen
    ]
    labels = {reading.expr: reading.label for reading in chosen.values()}
    vocab = masks.population.vocab
    return [
        (labels.get(expr) or _label(expr, labels, vocab), expr) for expr in _branches_apart_added(parsed(items), masks)
    ]


def _combinations(slots: list[Slot]) -> list[dict[int, str | None]]:
    """Return one reading of each slot, the likeliest first."""
    ranked = itertools.product(*(range(min(LIKELY, len(slot.readings))) for slot in slots))
    return [
        {slot.at: slot.readings[place].label for slot, place in zip(slots, places, strict=True)}
        for places in sorted(ranked, key=sum)
    ]


def _is_period(slot: Slot) -> bool:
    expr = slot.readings[0].expr
    return isinstance(expr, Atom) and expr.kind == "date"


def _label(expr: Expr, labels: Mapping[Expr, str], vocab: Vocabulary) -> str:
    if isinstance(expr, Or) and all(item in labels for item in expr.items):
        return " or ".join(labels[item] for item in expr.items)
    return say_label(expr, vocab)


def _branches_apart_added(filters: list[Expr], masks: _Masks) -> list[Expr]:
    """Two WBS filters with no task in common name two places: they add up; else each narrows the other."""
    branches = [expr for expr in filters if _is_wbs(expr)]
    if len(branches) < 2 or masks.of(And(tuple(branches))).any():
        return filters
    return [Or(tuple(branches)), *(expr for expr in filters if expr not in branches)]


def _is_wbs(expr: Expr) -> bool:
    atoms = expr.items if isinstance(expr, Or) else (expr,)
    return all(isinstance(atom, Atom) and atom.kind == "wbs" for atom in atoms)
