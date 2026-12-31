"""Where a schedule holds a name said in a sentence: each place is one reading, offered to the reader.

The Activity IDs, the WBS, the activity codes, the resources, then the words of the task names, in this order.
A name is read as the file spells it, or as the other language does (``glossary``, the server's lexicon).
"""

from __future__ import annotations

import itertools
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

import pandas as pd

from ..schedule.task_filters import fold
from .glossary import GLOSSARY
from .grammar import And, Atom, Expr, Or
from .labels import resource_name, say_label
from .lexicon import Lexicon
from .text import closest, number_forms, parts_of, plain
from .vocab import CODE_COLUMNS, NAME_COLUMN, RESOURCE_COLUMNS, WBS_COLUMNS, Vocabulary

DRIVING = "driving"  # on the longest path, but also a trade word ("pile driving"): the names of the file come first
LONGEST_PATH = 10  # names a branch label writes at most: a deeper tree of one name would be compared without end


@dataclass(frozen=True)
class Reading:
    """One meaning of a word: its label as a filter, and the set of tasks it names."""

    label: str
    expr: Expr


class Names:
    """Where the file holds a name: the WBS, the activity codes, the resources, the task names."""

    def __init__(self, vocab: Vocabulary, nodes: pd.DataFrame):
        """Index the labels of ``vocab``; ``nodes`` is the WBS tree of the update (``analysis.schedule.wbs.tree``)."""
        self.vocab = vocab
        self.lexicon = _words_read_as_one(vocab.lexicon, GLOSSARY)
        self.parents = dict(zip(nodes["wbs_id"], nodes["parent"], strict=True))
        self.branches = {wbs_id: _code_and_name(label) for wbs_id, label in vocab.wbs.items() if wbs_id in self.parents}
        # the shorter of a word and its plural comes last and stays: the filter keeps the tasks of both with it
        self.words = {_stem(word): word for word in sorted(vocab.words, reverse=True)}
        # stem -> what it names, drawn once: a sentence looks its words up, it never reads every label
        self.nodes_called = _index((i, called) for i, (code, name) in self.branches.items() for called in (code, name))
        self.own_codes = _own_codes(vocab.wbs_codes, self.branches)
        self.nodes_holding = _index(
            (i, word) for i, (_, name) in self.branches.items() for word in _words_and_parts(name)
        )
        self.codes_called = _index(
            (code_id, called)
            for code_id, (code_type, value, name) in vocab.codes.items()
            for called in (value, name, f"{code_type} {value}")  # "zone B2"
        )
        self.resources_called = _index((i, called) for i, names in vocab.resources.items() for called in names)
        # stem -> the whole names said so, as the file writes them
        self.written = _index((called, called) for called in _whole_names(self.branches, vocab))
        self.spelt: list[str] | None = None  # every word of the file and of the lexicon (close_to)
        # the columns whose variants ("mec." for "mechanical") are read in each place
        # None: the word as said only, a code has no translation
        self.places: list[tuple[tuple[str, ...] | None, Callable[[str], Iterator[Reading]]]] = [
            ((), self._activity_ids),
            (WBS_COLUMNS, self._wbs),
            (None, self._wbs_of_own_code),
            (CODE_COLUMNS, self._codes),
            (RESOURCE_COLUMNS, self._resources),
            ((NAME_COLUMN,), self._task_names),
        ]

    def readings(self, name: str) -> list[Reading]:
        """Every meaning of ``name`` as the file spells it, or as the other language does."""
        found: dict[str, Reading] = {}
        for reading in itertools.chain(self._readings_of_places(name), self._single_branches(name)):
            found.setdefault(reading.label, reading)
        if name == DRIVING:
            drives = Atom("longest")
            found.setdefault(DRIVING, Reading(say_label(drives, self.vocab), drives))
        return list(found.values())

    def code_readings(self, letter: str) -> list[Reading]:
        """Return the WBS nodes of the code ``letter``: all that a letter alone may name."""
        found = itertools.chain(self._wbs(letter), self._wbs_of_own_code(letter))
        return list({reading.label: reading for reading in found}.values())

    def _readings_of_places(self, name: str) -> Iterator[Reading]:
        """Return the readings of each place: as said first, in every place; then as another word says it."""
        for is_translated in (False, True):
            for columns, read in self.places:
                if is_translated and columns is None:
                    continue
                spellings = self._spellings(name, columns) if is_translated else [plain(name)]
                for spelling in spellings:
                    yield from read(spelling)

    def paths(self, wbs_ids: list[str]) -> dict[str, str]:
        """Return the label of each node, no two alike: "Data Hall 2 › Commissioning".

        The name after the one above it; labels alike take one more name above, ``LONGEST_PATH`` at most, then their
        WBS code.
        """
        names = {wbs_id: self._names_up(wbs_id) for wbs_id in wbs_ids}
        said = dict.fromkeys(wbs_ids, 2)  # how many names of the path a label writes
        labels = {wbs_id: _path_label(names[wbs_id][:2]) for wbs_id in wbs_ids}
        alike = _alike(labels)
        while longer := [wbs_id for wbs_id in alike if said[wbs_id] < len(names[wbs_id])]:
            for wbs_id in longer:
                said[wbs_id] += 1
                labels[wbs_id] = _path_label(names[wbs_id][: said[wbs_id]])
            alike = _alike(labels)
        return labels | {wbs_id: f"{labels[wbs_id]} ({self.branches[wbs_id][0]})" for wbs_id in alike}

    def _names_up(self, wbs_id: str) -> list[str]:
        """Return the name of a node, then of those above it, each node once, ``LONGEST_PATH`` names at most."""
        names: list[str] = []
        met: set[str] = set()
        while wbs_id in self.branches and wbs_id not in met and len(names) < LONGEST_PATH:
            met.add(wbs_id)
            names.append(self.branches[wbs_id][1])
            wbs_id = self.parents[wbs_id]
        return names

    def whole_names(self, name: str) -> list[str]:
        """Return the WBS codes and names, code values and resources ``name`` says whole, as the file writes them."""
        return self.written.get(_stem(name), [])

    def has_whole_name(self, name: str) -> bool:
        """Return whether ``name`` says whole a WBS code or name, a code value or a resource of the file."""
        return bool(self.whole_names(name)) or plain(name) in self.own_codes

    def holds_an_activity_id(self, words: list[str]) -> bool:
        """Return whether some of ``words``, not all, are an Activity ID: they are then said apart."""
        spans = ((start, end) for start in range(len(words)) for end in range(start + 1, len(words) + 1))
        return any(tuple(words[start:end]) in self.vocab.ids for start, end in spans if end - start < len(words))

    def close_to(self, name: str) -> str | None:
        """Return the word of the file ``name`` may misspell: offered to the reader, never applied."""
        if self.spelt is None:  # drawn at the first word left out only
            labels = [part for code, label in self.branches.values() for part in (code, label)]
            labels += [part for _, value, label in self.vocab.codes.values() for part in (value, label)]
            labels += [called for names in self.vocab.resources.values() for called in names]
            words = {word for label in labels for word in plain(label).split()}
            self.spelt = sorted(words | self.vocab.words | {*self.lexicon})
        return closest(name, self.spelt)

    def _spellings(self, name: str, columns: tuple[str, ...] = ()) -> list[str]:
        """``name`` and the words read as it in ``columns``, a singular and its plural once."""
        others = [*self.lexicon.get(_stem(name), ())]
        for column in columns:
            others += self.vocab.variants.get(column, {}).get(plain(name), ())
        return list({_stem(spelling): plain(spelling) for spelling in reversed([name, *others])}.values())[::-1]

    def _activity_ids(self, spelling: str) -> Iterator[Reading]:
        code = self.vocab.ids.get(tuple(spelling.split()))
        if code is not None:
            yield Reading(f"Activity ID: {code}", Atom("id", code))

    def _single_branches(self, name: str) -> Iterator[Reading]:
        """Return each of the WBS nodes called ``name`` alone, when several are."""
        spellings = {_stem(spelling) for spelling in self._spellings(name)}
        called = {wbs_id for spelling in spellings for wbs_id in self.nodes_called.get(spelling, ())}
        named = [i for i, (_, label) in self.branches.items() if i in called and _stem(label) in spellings]
        if len(named) > 1:
            for wbs_id, label in self.paths(named).items():
                yield Reading(f"WBS: {label}", Atom("wbs", wbs_id))

    def _wbs(self, spelling: str) -> Iterator[Reading]:
        """Return the nodes of that name or code, else those whose name holds it.

        By name or code: one reading per name, the name the word says first.
        """
        wanted = _stem(spelling)
        named = self.nodes_called.get(wanted, [])
        if named:
            by_name: dict[str, list[str]] = {}
            for wbs_id in named:
                by_name.setdefault(_stem(self.branches[wbs_id][1]), []).append(wbs_id)
            for name in sorted(by_name, key=lambda name: name != wanted):
                nodes = by_name[name]
                yield Reading(f"WBS: {self.branches[nodes[0]][1]}{_how_many(nodes)}", _any("wbs", nodes))
            return
        near = self.nodes_holding.get(wanted.split(" ")[0], []) if len(wanted) > 2 else []
        holding = [i for i in near if _is_held(wanted, self.branches[i][1])]
        if holding:
            yield Reading(f'WBS name contains "{spelling}"{_how_many(holding)}', _any("wbs", holding))

    def _wbs_of_own_code(self, spelling: str) -> Iterator[Reading]:
        """Return the branches whose own code is the word, unless its name or full code names each already."""
        coded = self.own_codes.get(spelling, [])
        if set(coded) <= set(self.nodes_called.get(_stem(spelling), ())):
            return
        if len(coded) > 1:
            yield Reading(f'WBS code "{spelling}"{_how_many(coded)}', _any("wbs", coded))
        for wbs_id, label in self.paths(coded).items():
            yield Reading(f"WBS: {label}", Atom("wbs", wbs_id))

    def _codes(self, spelling: str) -> Iterator[Reading]:
        """Return the values of that name, one reading per activity code: each code says something else.

        The values whose short code is the word are read apart from those only described by it.
        """
        wanted = _stem(spelling)
        values: dict[tuple[str, bool], list[str]] = {}
        for code_id in self.codes_called.get(wanted, ()):
            code_type, value = self.vocab.codes[code_id][:2]
            values.setdefault((code_type, _stem(value) == wanted), []).append(code_id)
        for (code_type, _), code_ids in sorted(values.items(), key=lambda item: not item[0][1]):
            yield Reading(f"{code_type}: {self.vocab.codes[code_ids[0]][1]}", _any("code", code_ids))

    def _resources(self, spelling: str) -> Iterator[Reading]:
        for rsrc_id in self.resources_called.get(_stem(spelling), ()):
            yield Reading(f"Resource: {resource_name(rsrc_id, self.vocab)}", Atom("resource", rsrc_id))

    def _words_held(self, said: str) -> list[str | None]:
        """Return the word of the task names ``said`` is; else that of each of its parts, None when not held."""
        held = self._word_held(said)
        return [held] if held else [self._word_held(part) for part in parts_of(said)]

    def _word_held(self, said: str) -> str | None:
        """Return the word of the task names that is ``said``, else its singular or plural; None when none is."""
        forms = [said, *number_forms(plain(said))]
        return next((self.words[_stem(form)] for form in forms if _stem(form) in self.words), None)

    def _task_names(self, spelling: str) -> Iterator[Reading]:
        words = [word for said in spelling.split() for word in self._words_held(said)]
        if words and all(words):
            atoms = tuple(Atom("word", word) for word in words)
            yield Reading(f'Name contains "{spelling}"', atoms[0] if len(atoms) == 1 else And(atoms))


def _path_label(names: list[str]) -> str:
    """Return the names of a node and of those above it as one label, the highest first."""
    return " › ".join(reversed(names)) if len(names) > 1 else f"{names[0]} (top level)"


def _alike(labels: dict[str, str]) -> list[str]:
    """Return the nodes whose label, accents and case ignored, is another's too."""
    folded = {wbs_id: fold(label) for wbs_id, label in labels.items()}
    times = Counter(folded.values())
    return [wbs_id for wbs_id, label in folded.items() if times[label] > 1]


def _whole_names(branches: dict[str, tuple[str, str]], vocab: Vocabulary) -> Iterator[str]:
    """Return every WBS code and name, code value and resource name of the file."""
    for code, name in branches.values():
        yield from (code, name)
    for code_type, value, name in vocab.codes.values():
        yield from (value, name, f"{code_type} {value}")
    for names in vocab.resources.values():
        yield from names


def _own_codes(codes: dict[str, str], branches: dict[str, tuple[str, str]]) -> dict[str, list[str]]:
    """Return the nodes of each own code, matched whole: no plural taken off."""
    found: dict[str, list[str]] = {}
    for wbs_id, code in codes.items():
        if wbs_id in branches and plain(code):
            found.setdefault(plain(code), []).append(wbs_id)
    return found


def _code_and_name(label: str) -> tuple[str, str]:
    """Return the code and the name of a WBS label ("CIV · Civil works"); without a name, its code is its name."""
    code, _, name = label.partition(" · ")
    return code, name or code


def _stem(name: str) -> str:
    """Return the name folded, each word without its plural ending: "électriques" and "électrique" are one."""
    return " ".join(word.removesuffix("s") if len(word) > 3 else word for word in plain(name).split())


def _words_read_as_one(*lexicons: Lexicon) -> Lexicon:
    """Return the words read as each stem: those of the first lexicon first, none twice."""
    found: dict[str, dict[str, None]] = {}
    for lexicon in lexicons:
        for word, others in lexicon.items():
            found.setdefault(_stem(word), {}).update(dict.fromkeys(others))
    return {stem: tuple(others) for stem, others in found.items()}


def _words_and_parts(name: str) -> list[str]:
    """Return the words of ``name``, then the parts of one alphabet of those that mix several."""
    words = _stem(name).split()
    return words + [part for word in words for part in parts_of(word) if part != word]


def _is_held(wanted: str, name: str) -> bool:
    """Return whether ``name`` holds ``wanted``: words in a row, or a part of one of its words."""
    return f" {wanted} " in f" {_stem(name)} " or wanted in _words_and_parts(name)


def _index(called: Iterable[tuple[str, str]]) -> dict[str, list[str]]:
    """Return the identifiers each name is said for, by its stem, in the order given; blank names left out."""
    found: dict[str, dict[str, None]] = {}
    for identifier, name in called:
        if stem := _stem(name):
            found.setdefault(stem, {})[identifier] = None
    return {stem: list(identifiers) for stem, identifiers in found.items()}


def _any(kind: str, values: list[str]) -> Expr:
    atoms = tuple(Atom(kind, value) for value in values)
    return atoms[0] if len(atoms) == 1 else Or(atoms)


def _how_many(branches: list[str]) -> str:
    return f" ({len(branches)} branches)" if len(branches) > 1 else ""
