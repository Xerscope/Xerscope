"""Where a schedule holds a name said in a sentence: each place is one reading, offered to the reader.

The Activity IDs, the WBS, the activity codes, the resources, then the words of the task names, in this order.
A name is read as the file spells it, or as the other language does (``glossary``, the server's lexicon).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pandas as pd

from .filters import resource_name
from .glossary import GLOSSARY
from .grammar import And, Atom, Expr, Or
from .text import closest, plain
from .vocab import CODE_COLUMNS, NAME_COLUMN, RESOURCE_COLUMNS, WBS_COLUMNS, Vocabulary


@dataclass(frozen=True)
class Reading:
    """One meaning of a word: its label as a filter, and the set of tasks it names."""

    label: str
    expr: Expr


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
        return list(found.values())

    def path(self, wbs_id: str) -> str:
        """Return the name of a node after the one above it: "Data Hall 2 › Commissioning"."""
        above = self.branches.get(self.parents[wbs_id])
        name = self.branches[wbs_id][2]
        return f"{above[2]} › {name}" if above else f"{name} (top level)"

    def holds_an_activity_id(self, words: list[str]) -> bool:
        """Return whether some of ``words``, not all, are an Activity ID: they are then said apart."""
        spans = ((start, end) for start in range(len(words)) for end in range(start + 1, len(words) + 1))
        return any(tuple(words[start:end]) in self.vocab.ids for start, end in spans if end - start < len(words))

    def close_to(self, name: str) -> list[str]:
        """Return the words of the file ``name`` may misspell: offered to the reader, never applied."""
        labels = [label for _, _, label in self.branches.values()]
        labels += [part for _, value, label in self.vocab.codes.values() for part in (value, label)]
        words = {word for label in labels for word in plain(label).split()} | set(self.vocab.words or ()) | {*self.lexicon}
        found = closest([name], sorted(words))
        return [found[1]] if found else []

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
        named = [wbs_id for wbs_id, (_, _, label) in self.branches.items() if _stem(label) in spellings]
        if len(named) > 1:
            for wbs_id in named:
                yield Reading(f"WBS: {self.path(wbs_id)}", Atom("wbs", wbs_id))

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
