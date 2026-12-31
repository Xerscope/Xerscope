"""The syntax of ``CALENDAR.clndr_data``: a tree of nodes ``(0||name(attributes)(children))``.

Example: ``(0||2()((0||0(s|08:00|f|12:00)())))`` is the node ``2`` with no attribute and one child, the node ``0``
whose attributes are ``s`` = 08:00 and ``f`` = 12:00.

What the nodes mean is in ``clndr_data``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAX_TREE_DEPTH = 32  # a clndr_data tree is 5 levels deep; deeper is not a calendar
IGNORED_CHARACTERS = " \t\r\n\x7f"  # exporters separate nodes with whitespace or DEL characters


def clndr_data_node(name: str | int, attributes: str = "", children: str = "") -> str:
    """Return one node of a ``clndr_data`` blob as P6 writes it: ``(0||name(attributes)(children))``.

    ``children`` is the text of its nodes, one after the other; ``attributes`` are pairs separated by ``|``
    (``s|08:00|f|16:00`` a working period, ``d|46115`` the Excel serial date of an exception). Nothing is escaped:
    callers pass a fixed name or a number, and a bracket taken from a file gives a blob the reader refuses.
    """
    return f"(0||{name}({attributes})({children}))"


@dataclass
class Node:
    """One node of the tree, its attributes still as text."""

    name: str
    attributes: str
    children: list[Node] = field(default_factory=list)

    def find(self, name: str) -> Node | None:
        """Return the first node called ``name``: this one or one below it, depth first."""
        if self.name == name:
            return self
        for child in self.children:
            found = child.find(name)
            if found is not None:
                return found
        return None


def read_attributes(text: str) -> dict[str, str]:
    """Return the attributes ``key|value|key|value`` by key; an odd trailing key is ignored."""
    parts = text.split("|")
    return dict(zip(parts[0::2], parts[1::2], strict=False))


def parse_nodes(text: str) -> list[Node]:
    """Return the nodes written one after the other in a blob; ``ValueError`` on text that is not a node."""
    compact = "".join(character for character in text if character not in IGNORED_CHARACTERS)
    nodes = []
    position = 0
    while position < len(compact) and compact[position] == "(":
        node, position = _read_node(compact, position, depth=0)
        nodes.append(node)
    if position != len(compact):
        raise ValueError(f"unexpected text at {position}: {compact[position : position + 20]!r}")
    return nodes


def _read_node(compact: str, start: int, depth: int) -> tuple[Node, int]:
    """Return the node that starts at ``start``, with its children, and the position after it."""
    if depth > MAX_TREE_DEPTH:
        raise ValueError(f"nested deeper than {MAX_TREE_DEPTH} levels at {start}")
    if compact[start] != "(":
        raise ValueError(f"expected '(' at {start}")
    name_start = compact.index("||", start) + 2
    name_end = compact.index("(", name_start)
    attributes_end = compact.index(")", name_end)
    node = Node(compact[name_start:name_end], compact[name_end + 1 : attributes_end])
    position = _read_children(compact, attributes_end + 1, depth, node)
    return node, _after_closing_bracket(compact, position)


def _read_children(compact: str, position: int, depth: int, node: Node) -> int:
    """Fill ``node.children`` from the bracketed list at ``position``; return the position after the list."""
    if compact[position] != "(":
        raise ValueError(f"expected children at {position}")
    position += 1
    while compact[position] == "(":
        child, position = _read_node(compact, position, depth + 1)
        node.children.append(child)
    return _after_closing_bracket(compact, position)


def _after_closing_bracket(compact: str, position: int) -> int:
    """Return the position after the ``)`` expected at ``position``."""
    if compact[position] != ")":
        raise ValueError(f"expected ')' at {position}")
    return position + 1
