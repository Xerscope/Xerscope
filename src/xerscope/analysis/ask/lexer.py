"""A sentence's tokens as items the parser reads: (token index, kind, payload).

Kinds: not, or, and, lp, rp (operators), x (an expression), u (a word nothing reads). The grammar's phrases only,
longest first: the names of the file are read by ``names``.
"""

from __future__ import annotations

from .clauses import Composer, raw
from .grammar import LONGEST, TABLE
from .vocab import Vocabulary

Item = tuple[int, str, object]


def _grammar_items(tokens: list[str]) -> tuple[list[tuple[int, int, str, object]], set[int]]:
    """The grammar's phrases, longest first, left to right: (index, size, kind, value)."""
    found: list[tuple[int, int, str, object]] = []
    used: set[int] = set()
    i = 0
    while i < len(tokens):
        size = next((n for n in range(min(LONGEST, len(tokens) - i), 0, -1) if tuple(tokens[i : i + n]) in TABLE), 0)
        if size:
            kind, value, _ = TABLE[tuple(tokens[i : i + size])]
            found.append((i, size, kind, value))
            used.update(range(i, i + size))
        i += max(size, 1)
    return found, used


def clause_items(tokens: list[str], vocab: Vocabulary) -> tuple[list[Item], set[int]]:
    """The grammar's phrases, with the clause parts (measures, comparisons, dates) composed."""
    found, used = _grammar_items(tokens)
    numbers = [(i, 1, *r) for i, token in enumerate(tokens) if i not in used and (r := raw(token))]
    composed, taken, freed = Composer(tokens, sorted(found + numbers), vocab.data_date).run()
    return composed, (used | taken) - freed


# --- WBS nodes ------------------------------------------------------------------------------


# --- activity codes, resources, words -------------------------------------------------------
