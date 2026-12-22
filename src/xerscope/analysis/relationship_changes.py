"""The relationships of an update as the Gantt draws them, and what each update changed in them.

Nothing is measured here: the changes are the changelog's (``changelog.links_compared``), the driving
flags the CPM's (``logic_graph.links_with_driving``), the longest path the one P6 stored in the file, else
the recalculated one (``longest_path.longest_path``).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..store import SnapshotStore
from ..xer import Snapshot
from .changelog import links_compared
from .logic_graph import links_with_driving
from .longest_path import longest_path

ADDED, DELETED, CHANGED = "added", "deleted", "changed"
UPDATE_COLS = ["label", "data_date", "finish_shift_wd", ADDED, DELETED, CHANGED]


@dataclass(frozen=True)
class RelationshipChanges:
    """The relationships of two updates compared.

    ``links``: ``logic_graph.LINK_COLS``; ``kind``: ``change`` as added, deleted, changed or ""; ``on_path``:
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
    path = dict.fromkeys(before & after, "stayed") | dict.fromkeys(after - before, "entered")
    return RelationshipChanges(links, path | dict.fromkeys(before - after, "left"))


def relationships_awaited() -> RelationshipChanges:
    """Return no relationship and no path: what a chart draws while ``relationship_changes`` is not computed.

    Comparing two updates' links and reading their driving flags takes a CPM pass per update; a page that
    must open at once draws this first.
    """
    columns = ["pred_code", "succ_code", "change", "kind", "driving_before", "driving", "on_path"]
    return RelationshipChanges(pd.DataFrame(columns=columns), {})


def changes_by_update(store: SnapshotStore) -> pd.DataFrame:
    """Return one row per update (UPDATE_COLS): what changed since the update before.

    Relationships added, deleted and changed (type or lag), 0 on the first update; the move of the
    forecast finish, missing on it.
    """
    rows = []
    for index, label in enumerate(store.labels):
        counts = _change_counts(store[index - 1], store[index]) if index else {}
        shift_wd = store.summary["finish_shift_wd"].iloc[index]
        tallies = [counts.get(kind, 0) for kind in (ADDED, DELETED, CHANGED)]
        rows.append((label, store[index].data_date, shift_wd, *tallies))
    return pd.DataFrame(rows, columns=UPDATE_COLS)


def updates_listed(store: SnapshotStore) -> pd.DataFrame:
    """Return one row per update (UPDATE_COLS) without comparing them: the tallies of relationships are missing."""
    updates = pd.DataFrame({"label": store.labels, "data_date": [update.data_date for update in store]})
    updates["finish_shift_wd"] = store.summary["finish_shift_wd"].to_numpy()
    return updates.reindex(columns=UPDATE_COLS)


def _change_counts(old: Snapshot, new: Snapshot) -> dict[str, int]:
    change = links_compared(old, new)["change"]
    return change[change != ""].map(_change_kind).value_counts().to_dict()


def _change_kind(change: str) -> str:
    """Return the kind of a changelog word: added, deleted, changed (its type or its lag), or ""."""
    return change if change in ("", ADDED, DELETED) else CHANGED
