"""The levels above an element: WBS elements and activity code values both name their parent in the file.

Example: with the parents {"L1": "B1", "B1": "Site"}, ``chain_to_top("L1", parents)`` is ["L1", "B1"]; "Site" is
not an element of the table, so the chain stops below it.
"""

from __future__ import annotations

from collections.abc import Mapping


def chain_to_top(element: str, parents: Mapping[str, str]) -> list[str]:
    """Return ``element`` then its parents, up to the top; a cycle in a broken file ends the chain."""
    chain: list[str] = []
    while element in parents and element not in chain:
        chain.append(element)
        element = parents[element]
    return chain
