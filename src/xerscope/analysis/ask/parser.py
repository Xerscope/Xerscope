"""A sentence's items as expressions: a recursive-descent parser of NOT, AND, OR and parentheses (grammar.py)."""

from __future__ import annotations

from .grammar import UNKNOWN, And, Atom, Expr, Not, Or
from .lexer import Item

MAX_CHARS = 300  # a sentence is read up to here
MAX_DEPTH = 30  # parentheses one inside another: past it a RecursionError, whatever the interpreter's own limit


def parsed(found: list[Item]) -> list[Expr]:
    """The expressions of the items, each name already given its meaning: joined by AND, left as they are."""
    return [expr for _, expr in _Parser(found).top()]


class _Parser:
    """conjunction = disjunction {[AND] disjunction}; disjunction = unary {OR unary}; unary = NOT unary | primary;
    primary = "(" conjunction [")"] | atom. Each method returns (position, expression) or None."""

    def __init__(self, found: list[Item]):
        self.items = found
        self.at = 0
        self.depth = 0

    def peek(self) -> str | None:
        return self.items[self.at][1] if self.at < len(self.items) else None

    def top(self) -> list[tuple[int, Expr]]:
        found: list[tuple[int, Expr]] = []
        while self.at < len(self.items):
            found += self.conjunction()
            if self.peek() == "rp":  # a stray ")" at the top
                self.at += 1
        return found

    def conjunction(self) -> list[tuple[int, Expr]]:
        found = []
        while self.peek() not in (None, "rp"):
            if self.peek() in ("and", "or"):  # "and" joins; an "or" with nothing before it is let go
                self.at += 1
                continue
            part = self.disjunction()
            if part is not None:
                found.append(part)
        return found

    def disjunction(self) -> tuple[int, Expr] | None:
        first = self.unary()
        parts = [first] if first else []
        while self.peek() == "or":
            self.at += 1
            following = self.unary()
            parts += [following] if following else []
        if not parts:
            return None
        return parts[0][0], parts[0][1] if len(parts) == 1 else Or(tuple(expr for _, expr in parts))

    def unary(self) -> tuple[int, Expr] | None:
        if self.peek() != "not":
            return self.primary()
        position = self.items[self.at][0]
        self.at += 1
        inner = self.unary()
        if inner is None:
            return None
        return position, Not(inner[1])

    def primary(self) -> tuple[int, Expr] | None:
        if self.peek() not in ("lp", "x", "u"):
            self.at += self.peek() == "rp"  # a stray ")" inside: skipped
            return None
        position, kind, payload = self.items[self.at]
        self.at += 1
        if kind == "x":
            return position, payload
        if kind == "u":
            return position, Atom(UNKNOWN, (payload,))
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise RecursionError
        inside = self.conjunction()
        self.depth -= 1
        self.at += self.peek() == "rp"
        return (inside[0][0], And(tuple(expr for _, expr in inside))) if inside else None
