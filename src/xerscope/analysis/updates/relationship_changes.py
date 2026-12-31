"""The relationships of an update as the Gantt draws them, and what changed in them since another.

Nothing is measured here: the changes are the changelog's (``changelog.links_compared``), the driving
flags the CPM's (``logic_graph.links_with_driving``), the longest path the one P6 stored in the file, else
the recalculated one (``longest_path.longest_path``).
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
    before, after = set(longest_path(old)[0]), set(longest_path(new)[0])
    links = links_with_driving(old, new)
    both_ends = links["pred_code"].isin(after) & links["succ_code"].isin(after)
    links["kind"] = links["change"].map(_change_kind)
    links["on_path"] = both_ends & links["driving"].eq(True) & links["after"].ne("")
    if unknown_path_words(old, new):
        return RelationshipChanges(links, {})
    path = dict.fromkeys(before & after, "stayed") | dict.fromkeys(after - before, "entered")
    return RelationshipChanges(links, path | dict.fromkeys(before - after, "left"))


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
