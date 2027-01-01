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
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace

import pandas as pd

from ...xer import Snapshot
from ..schedule.baseline import Baseline
from ..schedule.populations import Funnel, as_flag
from .funnel import Context, mask
from .grammar import ANCHORS, FACETS, PHRASES_OF_SIZE, TABLE, UNKNOWN, And, Atom, Expr, Not, Or
from .labels import say_label
from .lexer import Item, clause_items
from .names import Names, Reading
from .parser import MAX_CHARS, parsed
from .text import MAX_FUZZY, STOP, closest, is_cut_off, is_lone_letter, is_written, tokens
from .vocab import Vocabulary

LIKELY = 4  # readings of one word tried when looking for the choices that give a task together
TRIES = 64  # choices of one reading per word tried at most with the same periods: all those of three words
LET_GO = 16  # sets of periods tried without at most, before trying without any period
LONGEST_NAME = 6  # words of a name looked up as one
# "all zones" asks for every zone, not for a branch called "All Zones": no name begins with these
QUANTIFIERS = frozenset(["all", "every", "any", "tout", "toute", "tous", "toutes"])
NUMBERED = frozenset(["phase", "lot", "partie"])  # "lot 3" is a name; "a 5" and "de 10" only as the file writes them
# the verbs of "has not started", "doesn't have" ("is" and "are" are stop words): a file may spell a code like one
AUXILIARIES = frozenset(["has", "have", "had", "does", "do", "did"])
# what a planner writes around the names: it filters nothing
FILLER = AUXILIARIES | frozenset(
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
    is_negated: bool = False  # the sentence says NOT of the word: its filter is the complement of the reading
    is_negated_with_others: bool = False  # the NOT is of several words at once: "not (civil and rebar)"


@dataclass(frozen=True)
class Asked:
    """A sentence read: its slots, the words nothing holds, and the grammar between the slots."""

    slots: tuple[Slot, ...]
    unread: tuple[str, ...]
    items: tuple[Item, ...]  # the operators, the place of each slot, and the unread words


@dataclass(frozen=True)
class Population:
    """The tasks a sentence filters, and what its filters read beside them."""

    tasks: pd.DataFrame
    snapshot: Snapshot
    nodes: pd.DataFrame  # analysis.schedule.wbs.tree
    baseline: Baseline | None
    vocab: Vocabulary
    # the tasks of each part of a sentence already read on these rows: the lists of one page run share them
    flags: dict[Expr, pd.Series] = field(default_factory=dict, compare=False, repr=False)
    cut_words: dict = field(default_factory=dict, compare=False, repr=False)  # Context.cut, for these tasks


def propose(text: str, vocab: Vocabulary, nodes: pd.DataFrame) -> Asked:
    """Return what each word of ``text`` may mean in the schedule of ``vocab``."""
    text = text[:MAX_CHARS]
    said = tokens(text, vocab.whole_words)
    items, used = clause_items(said, text, vocab)
    dates = _dates_offered(said, items)
    slots = {at: _grammar_slot(at, value, dates, vocab) for at, kind, value in items if kind == "x"}
    operators = [item for item in items if item[1] != "x"]
    if any(is_period(slot) for slot in slots.values()):  # "the starts of ... in May": said by the dates' list
        used = used | {at for at, word in enumerate(said) if _names_a_date(word)}
    named, unread = _names_read(said, text.casefold(), used, operators, Names(vocab, nodes))
    slots |= {slot.at: slot for slot in named}
    joined = _sentence_items(operators, slots, unread)
    for at, is_with_others in _negated(joined).items():
        slots[at] = replace(slots[at], is_negated=True, is_negated_with_others=is_with_others)
    return Asked(tuple(slots[at] for at in sorted(slots)), tuple(slot.word for slot in unread), joined)


def _sentence_items(operators: list[Item], slots: Iterable[int], unread: list[Slot]) -> tuple[Item, ...]:
    """Return the operators, the places of the slots and the unread words, in the order of the sentence.

    A letter alone joins nothing, named or not: "grid line B or slab" keeps its "or".
    """
    left_out = [(slot.at, "u", slot.word) for slot in unread if not is_lone_letter(slot.word)]
    places: list[Item] = [(at, "x", at) for at in slots]
    return tuple(sorted(operators + places + left_out, key=lambda item: item[0]))


def said_in_list(slot: Slot, label: str, vocab: Vocabulary) -> str:
    """Return the reading ``label`` of ``slot`` as its list writes it: what picking it filters."""
    if not slot.is_negated:
        return label
    if slot.is_negated_with_others:
        return f"Not together: {label}"
    expr = next(reading.expr for reading in slot.readings if reading.label == label)
    return say_label(Not(expr), vocab) if label == say_label(expr, vocab) else f"Not: {label}"


def likeliest(asked: Asked, population: Population) -> dict[int, str | None]:
    """Return the first readings that give a task together.

    When none does, periods are let go: as few as can be, the last said first. The choices tried are bounded: a
    sentence of many ambiguous words has millions.
    """
    masks = _Masks(population)
    sure = [slot for slot in asked.slots if not slot.is_guess]
    undecided: dict[int, str | None] = {slot.at: None for slot in asked.slots}
    for picks in _choices_tried(sure):
        if picks and _kept(asked, picks, masks).any():
            return undecided | picks
    return undecided | {slot.at: slot.readings[0].label for slot in sure}


def _choices_tried(sure: list[Slot]) -> Iterator[dict[int, str | None]]:
    """Yield the readings to try together, those of every slot first, then with periods let go."""
    for let_go in _periods_let_go(sure):
        yield from _combinations([slot for slot in sure if slot not in let_go])


def funnel_of(asked: Asked, picks: Picks, population: Population) -> Funnel:
    """Return the funnel of the readings picked, a step per filter; a slot without a pick filters nothing."""
    masks = _Masks(population)
    funnel = Funnel(population.tasks, population.snapshot.data_date)
    chosen = _chosen(asked, picks)
    labels = {reading.expr: reading.label for reading in chosen.values()}
    for expr in _filters(asked, chosen, masks):
        label = labels.get(expr) or _label(expr, labels, population.vocab)
        flags = masks.of(expr)
        funnel.keep(label, "ask", lambda rows, flags=flags: flags.loc[rows.index])  # type: ignore[misc]
    return funnel


def counts(asked: Asked, slot: Slot, picks: Picks, population: Population) -> dict[str | None, int]:
    """Return how many tasks each reading of ``slot`` gives with the other picks, None for the slot left out.

    The rows ``funnel_of`` would keep, counted without building a funnel per reading: a name may have hundreds.
    """
    masks = _Masks(population)

    labels = [None, *(reading.label for reading in slot.readings)]
    return {label: int(_kept(asked, {**picks, slot.at: label}, masks).sum()) for label in labels}


def names_level_of_effort(text: str, vocab: Vocabulary) -> bool:
    """Return whether ``text`` asks for level-of-effort tasks, which a page may hide by default."""
    text = text[:MAX_CHARS]
    items, _ = clause_items(tokens(text, vocab.whole_words), text, vocab)
    return any(isinstance(value, Atom) and value.kind == "loe" for _, _, value in items)


# --- the words of the sentence -------------------------------------------------------------------


def _grammar_slot(at: int, value: object, dates: list[str], vocab: Vocabulary) -> Slot:
    """Return the slot of a phrase the grammar reads: a period on each date it may bound, else one reading."""
    exprs = _periods(value, dates) if isinstance(value, Atom) and value.kind == "date" else [value]
    readings = tuple(Reading(say_label(expr, vocab), expr) for expr in exprs)  # type: ignore[arg-type]
    return Slot(at, "Dates" if isinstance(value, Atom) and value.kind == "date" else "Condition", readings)


def _periods(period: Atom, dates: list[str]) -> list[Expr]:
    """Return ``period`` on each of ``dates`` it may bound; one that names its date keeps it."""
    bounds = period.value
    if not isinstance(bounds, tuple) or bounds[0] != "active":
        return [period]
    return [Atom("date", (each, *bounds[1:])) for each in dates]


def _dates_offered(said: list[str], items: list[Item]) -> list[str]:
    """Return the dates a period may bound, in the order offered.

    The one the sentence names away from the period ("les starts du commissioning en mai"); else, after a word that
    says complete, the finish first ("terminées en mars", as "terminé en mars"); else the start first, as a planner
    reads "in May".
    """
    for column, languages in ANCHORS.items():
        if any(word in phrases for phrases in languages.values() for word in said):
            return [column]
    if any(value == Atom("status", "Complete") for _, _, value in items):
        return ["finish", "start", "active"]
    return ["start", "active", "finish"]


def _negated(items: tuple[Item, ...]) -> dict[int, bool]:
    """Return the slots under an odd number of NOTs, each with whether the NOT is of several words at once.

    "not (civil or rebar)" is not civil and not rebar, word by word; "not (civil and rebar)" is not.
    """
    marked = [(at, kind, Atom("slot", at) if kind == "x" else value) for at, kind, value in items]
    found: dict[int, bool] = {}
    todo = [(expr, False, False) for expr in map(_without_unread, parsed(marked)) if expr is not None]
    while todo:
        expr, is_negated, is_with_others = todo.pop()
        if isinstance(expr, Not):
            todo.append((expr.item, not is_negated, is_with_others))
        elif isinstance(expr, And | Or):
            is_joined = is_with_others or (is_negated and isinstance(expr, And))
            todo += [(item, is_negated, is_joined) for item in expr.items]
        elif is_negated:
            found[expr.value] = is_with_others  # type: ignore[index]
    return found


def _names_a_date(word: str) -> bool:
    return any(word in phrases for languages in ANCHORS.values() for phrases in languages.values())


def _misspelt_phrase(slot: Slot, said: list[str], operators: list[Item], vocab: Vocabulary) -> Slot | None:
    """Return what the grammar reads one letter from ``slot``: "critque", "not strated"; None when nothing is.

    The NOT of "not strated" is taken out of ``operators``: it belongs to the phrase "not started".
    """
    negation = next((item for item in operators if item[0] == slot.at - 1 and item[1] == "not"), None)
    tried = [f"{said[slot.at - 1]} {slot.word}"] if negation else []
    for phrase in [*tried, slot.word]:
        close = closest(phrase, PHRASES_OF_SIZE[len(phrase.split())])
        kind, value = TABLE[tuple(close.split())] if close else (None, None)
        if kind == "x":
            if phrase in tried and negation:
                operators.remove(negation)
            return Slot(slot.at, phrase, (Reading(say_label(value, vocab), value),), is_guess=True)  # type: ignore[arg-type]
    return None


def _names_read(
    said: list[str], typed: str, used: set[int], operators: list[Item], names: Names
) -> tuple[list[Slot], list[Slot]]:
    """Return the names the grammar does not read: those the file holds or nearly, and those it does not."""
    named: list[Slot] = []
    unread: list[Slot] = []
    for slot in _name_slots(said, typed, used, names):
        found = slot if slot.readings else None
        if found is None and len(unread) < MAX_FUZZY:
            found = _misspelt_phrase(slot, said, operators, names.vocab) or _misspelt_name(slot, names)
        if found is None:
            unread.append(slot)
        else:
            named.append(found)
    return named, unread


def _name_slots(said: list[str], typed: str, used: set[int], names: Names) -> list[Slot]:
    """Return a slot for each name the grammar does not read, without a reading when the file does not hold it."""
    slots = []
    at = 0
    while at < len(said):
        size = 1 if at in used else _longest_name(said, typed, at, used, names)
        name = " ".join(said[at : at + size])
        if at not in used and is_lone_letter(name):
            slots += _letter_slot(said, at, typed, names)
        elif at not in used and not _says_nothing(name, names):
            slots.append(Slot(at, name, _readings(said[at : at + size], names)))
        at += size
    return slots


def _letter_slot(said: list[str], at: int, typed: str, names: Names) -> list[Slot]:
    """Return the slot of a letter alone, or none when it says nothing.

    It is looked up as a WBS code right after "wbs", or when it is the whole sentence. Anywhere else it filters
    nothing, and is named as left out unless it is a small word or a piece of one.
    """
    letter = said[at]
    is_code_asked = len(said) == 1 or (at > 0 and said[at - 1] == "wbs")
    readings = names.code_readings(letter) if is_code_asked else []
    if not readings and (letter in STOP or is_cut_off(letter, typed)):
        return []
    return [Slot(at, letter, tuple(readings))]


def _readings(words: list[str], names: Names) -> tuple[Reading, ...]:
    """Return what ``words`` may mean; after a small word, also what the words mean without it ("the design").

    Not after "phase", "lot" or "partie": the number alone is another thing ("lot 12" is not the valve 12).
    """
    if _is_lone_digit(" ".join(words)):
        return ()  # in too many names to stand for one: it is named as left out
    found = names.readings(" ".join(words))
    rest = " ".join(words[1:])
    is_prefixed = words[0] in STOP and words[0] not in NUMBERED and tuple(words) not in names.vocab.ids
    if is_prefixed and not _says_nothing(rest, names) and not _is_lone_digit(rest):
        known = {reading.label for reading in found}
        found += [reading for reading in names.readings(rest) if reading.label not in known]
    return tuple(found)


def _misspelt_name(slot: Slot, names: Names) -> Slot | None:
    """Return the readings of the word of the file one letter from ``slot``; None when nothing is."""
    close = names.close_to(slot.word)
    readings = names.readings(close) if close else []
    return Slot(slot.at, slot.word, tuple(readings), is_guess=True) if readings else None


def _longest_name(said: list[str], typed: str, at: int, used: set[int], names: Names) -> int:
    """How many words from ``at`` the file holds as one name, 1 when it holds none.

    A name that begins with a small word gives way to one as long that starts a word later: "the design review" is
    "design review", not the branch "The Design". An Activity ID never gives way.
    """
    sizes = [
        size
        for size in range(min(LONGEST_NAME, len(said) - at), 1, -1)
        if not used & set(range(at, at + size)) and _is_one_name(said[at : at + size], typed, names)
    ]
    if not sizes or said[at] not in STOP:
        return max(sizes, default=1)
    later = _longest_name(said, typed, at + 1, used, names)  # once: a run of small words stays quick to read
    return next((size for size in sizes if size > later or tuple(said[at : at + size]) in names.vocab.ids), 1)


def _is_one_name(words: list[str], typed: str, names: Names) -> bool:
    """Return whether ``words`` are looked up together. ``typed``: the sentence in lower case, accents kept."""
    if words[0] in STOP:
        return _is_one_name_after_a_small_word(words, typed, names)
    if tuple(words) in names.vocab.ids:
        return True
    if names.holds_an_activity_id(words):
        return False
    return bool(names.readings(" ".join(words)))


def _is_one_name_after_a_small_word(words: list[str], typed: str, names: Names) -> bool:
    """Return whether ``words``, the first a small word, are an Activity ID or a whole name of the file.

    Else the small word is passed over ("the design" is the word "design"). An ID is written as the file writes
    it ("à 1000" is not "A-1000"), and so is a name followed by a number, but for "phase 2", "lot 3".
    """
    if words[0] in QUANTIFIERS:
        return False
    code = names.vocab.ids.get(tuple(words))
    if code is not None and is_written(code, typed):
        return True
    whole = names.whole_names(" ".join(words))
    if words[0] not in NUMBERED and words[1][0].isdigit():
        whole = [name for name in whole if is_written(name, typed)]
    return bool(whole) and not names.holds_an_activity_id(words)


def _says_nothing(word: str, names: Names) -> bool:
    """Return whether ``word`` is no name to look up: a letter alone, a small word, a filler or a sign.

    An auxiliary verb is looked up when the file holds a WBS node, a code value or a resource of that spelling ("DO").
    """
    if word in AUXILIARIES and names.has_whole_name(word):
        return False
    return is_lone_letter(word) or word in STOP or word in FILLER or not any(sign.isalnum() for sign in word)


def _is_lone_digit(name: str) -> bool:
    return len(name) == 1 and name.isdigit()


# --- the filters picked --------------------------------------------------------------------------


class _Masks:
    """The tasks of a population each expression names, each part of it read once."""

    def __init__(self, population: Population):
        self.population = population
        self.context = Context(population.snapshot, population.nodes, population.baseline, population.cut_words)

    def of(self, expr: Expr) -> pd.Series:
        """Return the rows in the set ``expr`` names: NOT the complement, OR the union, AND the intersection."""
        flags = self.population.flags
        if expr not in flags:
            flags[expr] = self._read(expr)
        return flags[expr]

    def _read(self, expr: Expr) -> pd.Series:
        if isinstance(expr, Not):
            return ~self.of(expr.item)
        if isinstance(expr, And | Or):
            joined = self.of(expr.items[0])
            for part in expr.items[1:]:
                joined = joined & self.of(part) if isinstance(expr, And) else joined | self.of(part)
            return joined
        return as_flag(mask(expr, self.population.tasks, self.context))


def _chosen(asked: Asked, picks: Picks) -> dict[int, Reading]:
    """Return the reading picked of each slot that has one."""
    return {
        slot.at: reading for slot in asked.slots for reading in slot.readings if reading.label == picks.get(slot.at)
    }


def _filters(asked: Asked, chosen: dict[int, Reading], masks: _Masks) -> list[Expr]:
    """Return the filters of the readings picked, joined as the sentence joins them."""
    items: list[Item] = [
        (at, "x", chosen[at].expr) if at in chosen else (at, "u" if kind == "x" else kind, value)
        for at, kind, value in asked.items
    ]
    known = [expr for expr in map(_without_unread, parsed(items)) if expr is not None]
    return _added_when_apart(known, masks)


def _kept(asked: Asked, picks: Picks, masks: _Masks) -> pd.Series:
    """Return whether each task passes the filters of the readings picked."""
    kept = pd.Series(True, index=masks.population.tasks.index)
    for expr in _filters(asked, _chosen(asked, picks), masks):
        kept &= masks.of(expr)
    return kept


def _periods_let_go(slots: list[Slot]) -> Iterator[tuple[Slot, ...]]:
    """Return the sets of periods to try without: none, then one, then more, the last said first; then all."""
    periods = [slot for slot in reversed(slots) if is_period(slot)]
    fewest_first = (itertools.combinations(periods, size) for size in range(len(periods)))
    yield from itertools.islice(itertools.chain.from_iterable(fewest_first), LET_GO)
    yield tuple(periods)


def _combinations(slots: list[Slot]) -> Iterator[dict[int, str | None]]:
    """Return one reading of each slot, the likeliest first, ``TRIES`` at most."""
    sizes = [min(LIKELY, len(slot.readings)) for slot in slots]
    ranks = range(sum(sizes) - len(sizes) + 1)
    likeliest_first = itertools.chain.from_iterable(_places(sizes, rank) for rank in ranks)
    for places in itertools.islice(likeliest_first, TRIES):
        yield {slot.at: slot.readings[place].label for slot, place in zip(slots, places, strict=True)}


def _places(sizes: list[int], rank: int) -> Iterator[tuple[int, ...]]:
    """Return the places, one below each of ``sizes``, whose sum is ``rank``, in order."""
    if not sizes:
        yield ()
        return
    left = sum(sizes[1:]) - len(sizes[1:])  # the most the other places can add
    for place in range(max(0, rank - left), min(sizes[0] - 1, rank) + 1):
        for others in _places(sizes[1:], rank - place):
            yield place, *others


def is_period(slot: Slot) -> bool:
    """Return whether ``slot`` is a period of dates, which ``likeliest`` lets go when it leaves no task."""
    return any(isinstance(reading.expr, Atom) and reading.expr.kind == "date" for reading in slot.readings[:1])


def _label(expr: Expr, labels: Mapping[Expr, str], vocab: Vocabulary) -> str:
    if isinstance(expr, Or) and all(item in labels for item in expr.items):
        return " or ".join(labels[item] for item in expr.items)
    return say_label(expr, vocab)


def _without_unread(expr: Expr) -> Expr | None:
    """Return ``expr`` without the words that filter nothing, and without what is said of them ("not xyzzy")."""
    if isinstance(expr, Not):
        item = _without_unread(expr.item)
        return None if item is None else Not(item)
    if isinstance(expr, And | Or):
        items = tuple(item for item in map(_without_unread, expr.items) if item is not None)
        return type(expr)(items) if len(items) > 1 else next(iter(items), None)
    return None if expr.kind == UNKNOWN else expr


def _added_when_apart(filters: list[Expr], masks: _Masks) -> list[Expr]:
    """Two filters on one field with no task in common add up ("in progress and complete"); else each narrows."""
    fields: dict[object, list[Expr]] = {}
    for expr in filters:
        fields.setdefault(_field(expr, masks.population.vocab) or expr, []).append(expr)
    added: list[Expr] = []
    for together in fields.values():
        apart = len(together) > 1 and not masks.of(And(tuple(together))).any()
        added += [Or(tuple(together))] if apart else together
    return added


def _field(expr: Expr, vocab: Vocabulary) -> object:
    """Return the field an atom, or an OR of atoms, filters (WBS, status, one activity code); None for several."""
    atoms = expr.items if isinstance(expr, Or) else (expr,)
    fields = {  # milestone and LOE are one field, the activity type (grammar.FACETS)
        ("milestone" if atom.kind == "loe" else atom.kind, vocab.codes[atom.value][0] if atom.kind == "code" else "")  # type: ignore[index]
        if isinstance(atom, Atom) and atom.kind in FACETS
        else None
        for atom in atoms
    }
    return fields.pop() if len(fields) == 1 else None
