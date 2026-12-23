"""The sets of filters a sentence may mean, each counted by a funnel; none is applied for the reader.

    asked = propose("tout le commissioning du mois de mai", vocabulary, tasks, snapshot, nodes)
    asked.offers[0].labels   # ("WBS: Commissioning (2 branches)", "Start 01/05/2026–31/05/2026")
    asked.offers[0].funnel   # its steps, and the tasks it gives
    asked.question           # what to ask back when a word has several meanings, None otherwise

A name is looked up in the WBS, the activity codes, the resources and the task names, in this order; every
place that holds it is one reading. A name merely close to a word of the file is asked about, never applied.
"""

from __future__ import annotations

import itertools
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass

import pandas as pd

from ...xer import Snapshot
from ..baseline import Baseline
from ..populations import Funnel
from .filters import resource_name, say_label
from .funnel import Context, mask
from .glossary import GLOSSARY
from .grammar import ANCHORS, GRAMMAR_WORDS, And, Atom, Expr, Or
from .lexer import Item, clause_items
from .parser import MAX_CHARS, parsed
from .text import STOP, closest, plain, tokens
from .vocab import Vocabulary

MAX_OFFERS = 6  # sets of filters shown at once
MAX_READINGS = 4  # of one word
MAX_OPTIONS = 6  # answers a question may offer: past it, a second name in the sentence says more than a list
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


@dataclass(frozen=True)
class Reading:
    """One meaning of a word: its label as a filter, and the set of tasks it names."""

    label: str
    expr: Expr


@dataclass(frozen=True)
class Offer:
    """One set of filters, (label, expression) each, and the funnel that applies them: a step each."""

    filters: tuple[tuple[str, Expr], ...]
    funnel: Funnel

    @property
    def labels(self) -> tuple[str, ...]:
        """The filters in words, in the order applied."""
        return tuple(label for label, _ in self.filters)


@dataclass(frozen=True)
class Question:
    """What to ask the reader: which of ``options`` the ``word`` meant."""

    word: str
    options: tuple[str, ...]


@dataclass(frozen=True)
class Proposals:
    """What a sentence gives: sets of filters to pick from, or a question to answer first."""

    offers: tuple[Offer, ...] = ()
    question: Question | None = None
    unread: tuple[str, ...] = ()  # words neither the grammar nor the file holds


def propose(
    text: str,
    vocab: Vocabulary,
    tasks: pd.DataFrame,
    snapshot: Snapshot,
    nodes: pd.DataFrame,
    baseline: Baseline | None = None,
    answers: Mapping[str, str] | None = None,
) -> Proposals:
    """Return the sets of filters ``text`` may mean over ``tasks``; ``answers``: {word: option} of earlier questions."""
    said = tokens(text[:MAX_CHARS])
    names = Names(vocab, nodes)
    items, words = _items_and_names(said, vocab, names, answers or {})
    unread = tuple(word for word, readings in words.items() if not readings)
    question = _question(words, names, answers or {})
    if unread or not items:
        return Proposals((), question, unread)
    context = Context(snapshot, nodes, baseline)

    def offers(some: list[Item]) -> list[Offer]:
        choices = _combinations(some, words, _date_said(said))
        return [_offer(choice, tasks, snapshot, context, vocab) for choice in choices]

    found = _giving_tasks(offers(items))
    if not found and (undated := [item for item in items if not _is_period(item)]):
        found = _giving_tasks(offers(undated))  # nothing in that period: the same names, whenever they run
    return Proposals(found, question)


def kept(
    offer: Offer,
    dropped: Collection[str],
    tasks: pd.DataFrame,
    snapshot: Snapshot,
    nodes: pd.DataFrame,
    baseline: Baseline | None = None,
) -> Funnel:
    """Return the funnel of ``offer`` over ``tasks`` without the filters whose labels are ``dropped``."""
    filters = [(label, expr) for label, expr in offer.filters if label not in dropped]
    return _applied(filters, tasks, snapshot, Context(snapshot, nodes, baseline))


def names_level_of_effort(text: str, vocab: Vocabulary) -> bool:
    """Return whether ``text`` asks for level-of-effort tasks, which a page may hide by default."""
    items, _ = clause_items(tokens(text[:MAX_CHARS]), vocab)
    return any(isinstance(value, Atom) and value.kind == "loe" for _, _, value in items)


# --- the names of the sentence ------------------------------------------------------------------


class Names:
    """Where the file holds a name: the WBS, the activity codes, the resources, the task names."""

    def __init__(self, vocab: Vocabulary, nodes: pd.DataFrame):
        """Index the labels of ``vocab``; ``nodes`` is the WBS tree of the update shown (``analysis.wbs.tree``)."""
        self.vocab = vocab
        self.lexicon = {_stem(word): others for word, others in {**GLOSSARY, **vocab.lexicon}.items()}
        self.parents = dict(zip(nodes["wbs_id"], nodes["parent"], strict=True))
        self.branches = {
            wbs_id: label.partition(" · ") for wbs_id, label in vocab.wbs.items() if wbs_id in self.parents
        }
        self.words = {_stem(word): word for word in vocab.words or ()}

    def readings(self, name: str) -> list[Reading]:
        """Every meaning of ``name`` as the file spells it, or as the other language does."""
        found: dict[str, Reading] = {}
        for spelling in self._spellings(name):
            for reading in (*self._wbs(spelling), *self._codes(spelling), *self._resources(spelling)):
                found.setdefault(reading.label, reading)
        for spelling in self._spellings(name):
            for reading in self._task_names(spelling):
                found.setdefault(reading.label, reading)
        return list(found.values())[:MAX_READINGS]

    def branches_named(self, name: str) -> list[str]:
        """Return the WBS nodes called ``name``, each with the node above it."""
        spellings = {_stem(spelling) for spelling in self._spellings(name)}
        return [self.path(wbs_id) for wbs_id, (_, _, label) in self.branches.items() if _stem(label) in spellings]

    def branch(self, path: str) -> Reading | None:
        """Return the one WBS node at ``path``."""
        wbs_id = next((wbs_id for wbs_id in self.branches if self.path(wbs_id) == path), None)
        return None if wbs_id is None else Reading(f"WBS: {path}", Atom("wbs", wbs_id))

    def path(self, wbs_id: str) -> str:
        """Return the name of a node after the one above it: "Data Hall 2 › Commissioning"."""
        above = self.branches.get(self.parents[wbs_id])
        name = self.branches[wbs_id][2]
        return f"{above[2]} › {name}" if above else name

    def close_to(self, name: str) -> list[str]:
        """Return the words of the file ``name`` may misspell: offered to the reader, never applied."""
        labels = [label for _, _, label in self.branches.values()]
        labels += [part for _, value, label in self.vocab.codes.values() for part in (value, label)]
        words = {word for label in labels for word in plain(label).split()} | set(self.vocab.words or ())
        found = closest([name], sorted(words))
        return [found[1]] if found else []

    def _spellings(self, name: str) -> list[str]:
        """``name`` and the words read as it, a singular and its plural once."""
        others = self.lexicon.get(_stem(name), ())
        return list({_stem(spelling): plain(spelling) for spelling in reversed([name, *others])}.values())[::-1]

    def _wbs(self, spelling: str) -> Iterator[Reading]:
        """Return the nodes of that name or code; none: the nodes whose name holds it."""
        wanted = _stem(spelling)
        named = [i for i, (code, _, label) in self.branches.items() if wanted in (_stem(code), _stem(label))]
        if named:
            yield Reading(f"WBS: {self.branches[named[0]][2]}{_how_many(named)}", _any("wbs", named))
            return
        holding = [i for i, (_, _, label) in self.branches.items() if f" {wanted} " in f" {_stem(label)} "]
        if holding and len(wanted) > 2:
            yield Reading(f'WBS name contains "{spelling}"{_how_many(holding)}', _any("wbs", holding))

    def _codes(self, spelling: str) -> Iterator[Reading]:
        """Return the values of that name, one reading per activity code: each code says something else."""
        wanted = _stem(spelling)
        values: dict[str, list[str]] = {}
        for code_id, (code_type, value, label) in self.vocab.codes.items():
            if wanted in (_stem(value), _stem(label)):
                values.setdefault(code_type, []).append(code_id)
        for code_type, code_ids in values.items():
            yield Reading(f"{code_type}: {self.vocab.codes[code_ids[0]][1]}", _any("code", code_ids))

    def _resources(self, spelling: str) -> Iterator[Reading]:
        wanted = _stem(spelling)
        for rsrc_id, called in self.vocab.resources.items():
            if wanted in map(_stem, called):
                yield Reading(f"Resource: {resource_name(rsrc_id, self.vocab)}", Atom("resource", rsrc_id))

    def _task_names(self, spelling: str) -> Iterator[Reading]:
        words = [self.words.get(_stem(word)) for word in spelling.split()]
        if words and all(words):
            atoms = tuple(Atom("word", word) for word in words)
            yield Reading(f'Name contains "{spelling}"', atoms[0] if len(atoms) == 1 else And(atoms))


def _stem(name: str) -> str:
    """Return the name folded, each word without its plural ending: "électriques" and "électrique" are one."""
    return " ".join(word.removesuffix("s") if len(word) > 3 else word for word in plain(name).split())


def _any(kind: str, values: list[str]) -> Expr:
    atoms = tuple(Atom(kind, value) for value in values)
    return atoms[0] if len(atoms) == 1 else Or(atoms)


def _how_many(branches: list[str]) -> str:
    return f" ({len(branches)} branches)" if len(branches) > 1 else ""


# --- the sentence -------------------------------------------------------------------------------


def _items_and_names(
    said: list[str], vocab: Vocabulary, names: Names, answers: Mapping[str, str]
) -> tuple[list[Item], dict[str, list[Reading]]]:
    """Return what the grammar reads, a ``name`` item where the file's names go, and the readings of each name."""
    items, used = clause_items(said, vocab)
    words: dict[str, list[Reading]] = {}
    at = 0
    while at < len(said):
        size = 1 if at in used else _longest_name(said, at, used, names)
        name = " ".join(said[at : at + size])
        if at not in used and not _says_nothing(name):
            words[name] = _readings(name, names, answers.get(name))
            items.append((at, "name", name))
        at += size
    return sorted(items, key=lambda item: item[0]), words


def _longest_name(said: list[str], at: int, used: set[int], names: Names) -> int:
    """How many words from ``at`` the file holds as one name, 1 when it holds none."""
    for size in range(min(LONGEST_NAME, len(said) - at), 1, -1):
        free = not used & set(range(at, at + size))
        if free and said[at] not in STOP and names.readings(" ".join(said[at : at + size])):
            return size
    return 1


def _says_nothing(word: str) -> bool:
    return word in STOP or word in FILLER or word in GRAMMAR_WORDS or len(word) < 2


def _readings(name: str, names: Names, answer: str | None) -> list[Reading]:
    """Return the readings of ``name``, the reader's ``answer`` alone once given."""
    if answer is None:
        return names.readings(name)
    branch = names.branch(answer)
    return [branch] if branch else names.readings(answer)


def _question(words: Mapping[str, list[Reading]], names: Names, answers: Mapping[str, str]) -> Question | None:
    """Return the first thing to ask: what a misspelt word stands for, else which of several branches is meant."""
    for word in words:
        if not words[word] and (close := names.close_to(word)):
            return Question(word, tuple(close))
    for word in words:
        if word not in answers and 1 < len(branches := names.branches_named(word)) <= MAX_OPTIONS:
            return Question(word, tuple(branches))
    return None


def _date_said(said: list[str]) -> str | None:
    """Return the date the sentence names away from the period: "les starts du commissioning en mai"."""
    for column, languages in ANCHORS.items():
        if any(word in phrases for phrases in languages.values() for word in said):
            return column
    return None


# --- the sets of filters ------------------------------------------------------------------------


def _combinations(items: list[Item], words: Mapping[str, list[Reading]], date_said: str | None) -> Iterator[list[Item]]:
    """Return the items with one reading of each name and one date for the period, the likeliest first."""
    slots = [
        [(at, "x", reading) for reading in words[str(value)]] if kind == "name" else _dates(at, kind, value, date_said)
        for at, kind, value in items
    ]
    ranked = sorted(itertools.product(*(list(enumerate(slot)) for slot in slots)), key=_rank)
    for choice in ranked[: MAX_OFFERS * MAX_READINGS]:
        yield [item for _, item in choice]


def _rank(choice: tuple[tuple[int, Item], ...]) -> int:
    return sum(position for position, _ in choice)


def _dates(at: int, kind: str, value: object, date_said: str | None) -> list[Item]:
    """Return the dates a period may bound; none named: the start first, as a planner reads "in May"."""
    period = value.value if isinstance(value, Atom) and value.kind == "date" else None
    if not isinstance(period, tuple) or period[0] != "active":
        return [(at, kind, value)]
    columns = [date_said] if date_said else ["start", "active", "finish"]
    return [(at, kind, Atom("date", (column, *period[1:]))) for column in columns]


def _offer(choice: list[Item], tasks: pd.DataFrame, snapshot: Snapshot, context: Context, vocab: Vocabulary) -> Offer:
    """Return the choice as a funnel over ``tasks``, one step per filter."""
    labels = {item[2].expr: item[2].label for item in choice if isinstance(item[2], Reading)}
    plain_items = [(at, kind, value.expr if isinstance(value, Reading) else value) for at, kind, value in choice]
    found = _branches_apart_added(parsed(plain_items), tasks, context)
    filters = tuple((labels.get(expr) or _label(expr, labels, vocab), expr) for expr in found)
    return Offer(filters, _applied(filters, tasks, snapshot, context))


def _applied(filters: Iterable[tuple[str, Expr]], tasks: pd.DataFrame, snapshot: Snapshot, context: Context) -> Funnel:
    funnel = Funnel(tasks, snapshot.data_date)
    for label, expr in filters:
        funnel.keep(label, "ask", lambda rows, expr=expr: mask(expr, rows, context))  # type: ignore[misc]
    return funnel


def _label(expr: Expr, labels: Mapping[Expr, str], vocab: Vocabulary) -> str:
    if isinstance(expr, Or) and all(item in labels for item in expr.items):
        return " or ".join(labels[item] for item in expr.items)
    return say_label(expr, vocab)


def _branches_apart_added(filters: list[Expr], tasks: pd.DataFrame, context: Context) -> list[Expr]:
    """Two WBS filters with no task in common name two places: they add up; else each narrows the other."""
    branches = [expr for expr in filters if _is_wbs(expr)]
    together = len(branches) < 2 or mask(And(tuple(branches)), tasks, context).any()
    if together:
        return filters
    joined: list[Expr] = [expr for expr in filters if expr not in branches]
    return [Or(tuple(branches)), *joined]


def _is_wbs(expr: Expr) -> bool:
    atoms = expr.items if isinstance(expr, Or) else (expr,)
    return all(isinstance(atom, Atom) and atom.kind == "wbs" for atom in atoms)


def _giving_tasks(offers: list[Offer]) -> tuple[Offer, ...]:
    """Return the offers that give a task, once each, the likeliest first."""
    once = {offer.labels: offer for offer in offers if offer.labels and not offer.funnel.rows.empty}
    return tuple(once.values())[:MAX_OFFERS]


def _is_period(item: Item) -> bool:
    return isinstance(item[2], Atom) and item[2].kind == "date"
