"""A sentence's tokens as items the parser reads: (token index, kind, payload).

Kinds: not, or, and, lp, rp (operators), x (an expression), u (a word nothing reads). The grammar's phrases only,
longest first: the names of the file are read by ``names``.
"""

from __future__ import annotations

from ..schedule.task_filters import fold
from .clauses import Composer, raw
from .grammar import LONGEST, TABLE
from .vocab import Vocabulary

Item = tuple[int, str, object]


def _grammar_items(tokens: list[str]) -> tuple[list[tuple[int, int, str, object]], set[int]]:
    """The grammar's phrases, longest first, left to right: (index, size, kind, value)."""
    found: list[tuple[int, int, str, object]] = []
    used: set[int] = set()
    at = 0
    while at < len(tokens):
        size = _longest_phrase(tokens, at)
        if size:
            kind, value = TABLE[tuple(tokens[at : at + size])]
            found.append((at, size, kind, value))
            used.update(range(at, at + size))
        at += max(size, 1)
    return found, used


def _longest_phrase(tokens: list[str], at: int) -> int:
    """Return how many tokens from ``at`` make the grammar's longest phrase, 0 when none does."""
    sizes = range(min(LONGEST, len(tokens) - at), 0, -1)
    return next((size for size in sizes if tuple(tokens[at : at + size]) in TABLE), 0)


def clause_items(tokens: list[str], sentence: str, vocab: Vocabulary) -> tuple[list[Item], set[int]]:
    """The grammar's phrases, with the clause parts (measures, comparisons, dates) composed.

    ``sentence``: the text ``tokens`` were cut from.
    """
    found, used = _grammar_items(tokens)
    numbers = [(at, 1, *read) for at, token in enumerate(tokens) if at not in used and (read := raw(token))]
    composed, taken, freed = Composer(tokens, sorted(found + numbers), vocab.data_date, fold(sentence)).run()
    return composed, (used | taken) - freed
