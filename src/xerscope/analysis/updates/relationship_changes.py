"""The relationships of an update as the Gantt draws them, and what changed in them since another.

Nothing is measured here: the changes are the changelog's (``changelog.links_compared``), the driving
flags the CPM's (``logic_graph.links_with_driving``), the longest path the one P6 stored in the file, else
the recalculated one (``longest_path.longest_path``).

Example. In W-1 the longest path is A, B, D, and C, longer than B, precedes D too. In W the relationship A to C is
added and the path is A, C, D: that pair is "added" and on the path, A and D "stayed", C "entered" and B "left".
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ...xer import Snapshot
from .logic_graph import links_with_driving
from .longest_path import longest_path, unknown_path_words

ADDED, DELETED, CHANGED = "added", "deleted", "changed"


@dataclass(frozen=True)
class RelationshipChanges:
    """The relationships of two updates compared.

    ``links``: ``logic_graph.links_with_driving``; ``kind``: ``change`` as added, deleted, changed or ""; ``on_path``:
    whether the link drives between two open activities of the newer update's longest path. ``path``:
    Activity ID -> "stayed", "entered" or "left", for the open activities on either update's longest path.
    """

    links: pd.DataFrame
    path: dict[str, str]


def relationship_changes(old: Snapshot, new: Snapshot) -> RelationshipChanges:
    """Return the relationships of ``new``, and what changed in them since ``old`` (nothing when it is ``new``)."""
    path_before, path_after = set(longest_path(old)[0]), set(longest_path(new)[0])
    links = links_with_driving(old, new)
    links["kind"] = links["change"].map(_change_kind)
    links["on_path"] = _is_on_path(links, path_after)
    if unknown_path_words(old, new):
        return RelationshipChanges(links, {})
    return RelationshipChanges(links, _path_moves(path_before, path_after))


def _is_on_path(links: pd.DataFrame, path: set[str]) -> pd.Series:
    """Tell which links of the newer update drive between two activities of its longest path."""
    both_ends = links["pred_code"].isin(path) & links["succ_code"].isin(path)
    is_still_there = links["after"].ne("")  # a deleted pair is in the table too
    return both_ends & links["driving"].eq(True) & is_still_there


def _path_moves(before: set[str], after: set[str]) -> dict[str, str]:
    """Return, per activity of either longest path, whether it stayed on it, entered it or left it."""
    stayed = dict.fromkeys(before & after, "stayed")
    entered = dict.fromkeys(after - before, "entered")
    left = dict.fromkeys(before - after, "left")
    return dict(sorted((stayed | entered | left).items()))


def relationships_awaited() -> RelationshipChanges:
    """Return no relationship and no path: what a chart draws while ``relationship_changes`` is not computed.

    Comparing two updates' links and reading their driving flags takes a CPM pass per update; a page that
    must open at once draws this first.
    """
    columns = [
        "pred_code",
        "succ_code",
        "change",
        "kind",
        "driving_before",
        "driving",
        "driving_on_p6_dates",
        "by_type",
        "on_path",
    ]
    return RelationshipChanges(pd.DataFrame(columns=columns), {})


def _change_kind(change: str) -> str:
    """Return the kind of a changelog word: added, deleted, changed (its type or its lag), or ""."""
    return change if change in ("", ADDED, DELETED) else CHANGED
