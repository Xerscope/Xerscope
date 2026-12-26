"""Where a schedule holds a name said in a sentence: each place is one reading, offered to the reader.

The Activity IDs, the WBS, the activity codes, the resources, then the words of the task names, in this order.
A name is read as the file spells it, or as the other language does (``glossary``, the server's lexicon).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

import pandas as pd

from .glossary import GLOSSARY
from .grammar import And, Atom, Expr, Or
from .labels import resource_name, say_label
from .text import closest, plain
from .vocab import CODE_COLUMNS, NAME_COLUMN, RESOURCE_COLUMNS, WBS_COLUMNS, Vocabulary

DRIVING = "driving"  # on the longest path, but also a trade word ("pile driving"): the names of the file come first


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
        self.lexicon = {_stem(word): others for word, others in {**GLOSSARY, **vocab.lexicon}.items()}
        self.parents = dict(zip(nodes["wbs_id"], nodes["parent"], strict=True))
        self.branches = {wbs_id: _code_and_name(label) for wbs_id, label in vocab.wbs.items() if wbs_id in self.parents}
        # the shorter of a word and its plural comes last and stays: the search inside the names finds both with it
        self.words = {_stem(word): word for word in sorted(vocab.words, reverse=True)}
        # stem -> what it names, drawn once: a sentence looks its words up, it never reads every label
        self.nodes_called = _index((i, called) for i, (code, name) in self.branches.items() for called in (code, name))
        self.nodes_holding = _index((i, word) for i, (_, name) in self.branches.items() for word in _words(name))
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
        self.places: list[tuple[tuple[str, ...], Callable[[str], Iterator[Reading]]]] = [
            ((), self._activity_ids),
            (WBS_COLUMNS, self._wbs),
            (CODE_COLUMNS, self._codes),
            (RESOURCE_COLUMNS, self._resources),
            ((NAME_COLUMN,), self._task_names),
        ]

    def readings(self, name: str) -> list[Reading]:
        """Every meaning of ``name`` as the file spells it, or as the other language does."""
        found: dict[str, Reading] = {}
        for is_translated in (False, True):  # as said first, in every place; then as another word says it
            for columns, read in self.places:
                spellings = self._spellings(name, columns) if is_translated else [plain(name)]
                for reading in (reading for spelling in spellings for reading in read(spelling)):
                    found.setdefault(reading.label, reading)
        for reading in self._single_branches(name):
            found.setdefault(reading.label, reading)
        if name == DRIVING:
            drives = Atom("longest")
            found.setdefault(DRIVING, Reading(say_label(drives, self.vocab), drives))
        return list(found.values())

    def path(self, wbs_id: str) -> str:
        """Return the name of a node after the one above it: "Data Hall 2 › Commissioning"."""
        above = self.branches.get(self.parents[wbs_id])
        name = self.branches[wbs_id][1]
        return f"{above[1]} › {name}" if above else f"{name} (top level)"

    def whole_names(self, name: str) -> list[str]:
        """Return the WBS codes and names, code values and resources ``name`` says whole, as the file writes them."""
        return self.written.get(_stem(name), [])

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
            for wbs_id in named:
                yield Reading(f"WBS: {self.path(wbs_id)}", Atom("wbs", wbs_id))

    def _wbs(self, spelling: str) -> Iterator[Reading]:
        """Return the nodes of that name or code; none: the nodes whose name holds it."""
        wanted = _stem(spelling)
        named = self.nodes_called.get(wanted, [])
        if named:
            yield Reading(f"WBS: {self.branches[named[0]][1]}{_how_many(named)}", _any("wbs", named))
            return
        near = self.nodes_holding.get(wanted.split(" ")[0], []) if len(wanted) > 2 else []
        holding = [i for i in near if f" {wanted} " in f" {_stem(self.branches[i][1])} "]
        if holding:
            yield Reading(f'WBS name contains "{spelling}"{_how_many(holding)}', _any("wbs", holding))

    def _codes(self, spelling: str) -> Iterator[Reading]:
        """Return the values of that name, one reading per activity code: each code says something else."""
        values: dict[str, list[str]] = {}
        for code_id in self.codes_called.get(_stem(spelling), ()):
            values.setdefault(self.vocab.codes[code_id][0], []).append(code_id)
        for code_type, code_ids in values.items():
            yield Reading(f"{code_type}: {self.vocab.codes[code_ids[0]][1]}", _any("code", code_ids))

    def _resources(self, spelling: str) -> Iterator[Reading]:
        for rsrc_id in self.resources_called.get(_stem(spelling), ()):
            yield Reading(f"Resource: {resource_name(rsrc_id, self.vocab)}", Atom("resource", rsrc_id))

    def _task_names(self, spelling: str) -> Iterator[Reading]:
        words = [self.words.get(_stem(word)) for word in spelling.split()]
        if words and all(words):
            atoms = tuple(Atom("word", word) for word in words)
            yield Reading(f'Name contains "{spelling}"', atoms[0] if len(atoms) == 1 else And(atoms))


def _whole_names(branches: dict[str, tuple[str, str]], vocab: Vocabulary) -> Iterator[str]:
    """Return every WBS code and name, code value and resource name of the file."""
    for code, name in branches.values():
        yield from (code, name)
    for code_type, value, name in vocab.codes.values():
        yield from (value, name, f"{code_type} {value}")
    for names in vocab.resources.values():
        yield from names


def _code_and_name(label: str) -> tuple[str, str]:
    """Return the code and the name of a WBS label ("CIV · Civil works"); without a name, its code is its name."""
    code, _, name = label.partition(" · ")
    return code, name or code


def _stem(name: str) -> str:
    """Return the name folded, each word without its plural ending: "électriques" and "électrique" are one."""
    return " ".join(word.removesuffix("s") if len(word) > 3 else word for word in plain(name).split())


def _words(name: str) -> list[str]:
    return _stem(name).split()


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
