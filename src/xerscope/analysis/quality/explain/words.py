"""The words the sentences of an explanation share: what is counted, and the comparisons."""

from __future__ import annotations

LINKS_TEXT = {
    "all": "all relationships",
    "not_both_complete": "relationships where predecessor and successor are not both complete",
    "succ_incomplete": "relationships into an incomplete successor",
}
# what ``op`` / ``value`` compare, per rule (default "value")
MEASURE_TEXT = {"lag": "lag", "float": "total float", "duration": "{field} duration"}
OP_TEXT = {"<=": "≤", ">=": "≥", "==": "=", "<": "<", ">": ">"}

_SINGULAR = {
    "activities": "activity",
    "relationships": "relationship",
    "assignments": "assignment",
    "pairs": "pair",
}


def noun(subject: str, number: int) -> str:
    """Return 'activities' / 'relationships' / 'assignments' / 'pairs', singular when ``number`` is 1."""
    return subject if number != 1 else _SINGULAR.get(subject, subject)
