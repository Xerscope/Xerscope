"""The Ask field read in a test as a reader who changes nothing would: the first reading of each word."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from xerscope.analysis import query
from xerscope.analysis.ask.grammar import Expr
from xerscope.analysis.schedule.wbs import tree


@dataclass(frozen=True)
class Read:
    clauses: tuple[tuple[str, Expr], ...]  # (label, expression) of each word's first reading
    unread: tuple[str, ...]
    guessed: tuple[str, ...]  # words the file does not hold, whose readings are those of a close one

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(label for label, _ in self.clauses)


def read(text: str, vocab: query.Vocabulary, nodes: pd.DataFrame | None = None) -> Read:
    """``text`` read on a vocabulary alone; ``nodes``: its WBS tree, a flat one when not given."""
    flat = pd.DataFrame({"wbs_id": list(vocab.wbs), "parent": [None] * len(vocab.wbs)})
    asked = query.propose(text, vocab, flat if nodes is None else nodes)
    first = [slot.readings[0] for slot in asked.slots if not slot.is_guess]
    guessed = tuple(slot.word for slot in asked.slots if slot.is_guess)
    return Read(tuple((reading.label, reading.expr) for reading in first), asked.unread, guessed)


def funnel(text: str, snapshot, tasks=None, nodes=None, vocab=None, baseline=None):
    """The funnel of the likeliest readings of ``text`` over ``tasks`` (every task of the update when not given)."""
    nodes = tree(snapshot) if nodes is None else nodes
    vocab = query.vocabulary(snapshot, nodes) if vocab is None else vocab
    rows = snapshot.activities if tasks is None else tasks
    population = query.Population(rows, snapshot, nodes, baseline, vocab)
    asked = query.propose(text, vocab, nodes)
    return query.funnel_of(asked, query.likeliest(asked, population), population)


def kept(text: str, snapshot, **population) -> set[str]:
    """The Activity IDs of ``funnel``."""
    return set(funnel(text, snapshot, **population).rows["task_code"])
