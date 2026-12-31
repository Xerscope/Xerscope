"""What the open items of a site export say against one update: finished work still open, old items on the path.

``DX-01``: the item is open and its activity is finished in P6. The creation date tells the item that
was there when the activity was declared finished (its actual finish is to check) from the one raised
later (rather a finishing or handover item).
``DX-02``: the item was created more than ``max_open_days`` calendar days before the data date, its activity is not
finished and is on the longest path.

An item with several candidate activities raises an alert when each of them would; when only some
would, no alert is raised and ``note`` says so. These readings are the maintainer's (docs/adr/0037):
no standard defines them, they enter no score, and an open item does not prove an activity unfinished.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ...dalux import P6Names
from ...store import SnapshotStore
from ...xer import Snapshot
from ..updates.longest_path import UNKNOWN, longest_path
from .site_links import NOT_LINKED, SHARED_ROOM_NAME, site_links

FINISHED_STILL_OPEN, OPEN_ON_PATH = "DX-01", "DX-02"
RAISED_BEFORE = "raised on or before the actual finish: check the actual date"
RAISED_AFTER = "raised after the actual finish: finishing or handover item?"
FINISHED = "the activity is finished: check the actual date"


@dataclass
class SiteAlerts:
    """``rows``: the rows of ``SiteLinks``, one per item, with ``is_open``, ``created``, ``alert``, ``note``.

    ``alert`` is ``DX-01``, ``DX-02`` or empty. ``note`` explains the alert or, without one, why the
    item could not be judged; it is empty for an item judged without alert.
    """

    rows: pd.DataFrame
    path_source: str
    warnings: list[str]

    @property
    def not_judged(self) -> pd.DataFrame:
        """The items without alert because something is missing: ``note`` says what."""
        return self.rows[(self.rows["alert"] == "") & (self.rows["note"] != "")]

    @property
    def names_not_linked(self) -> pd.DataFrame:
        """The ``reason``, ``room`` and ``lot`` of the items not linked, with their number ``items``, most first."""
        not_linked = self.rows[self.rows["link"] == NOT_LINKED]
        return not_linked.value_counts(["reason", "room", "lot"]).reset_index(name="items")


def site_alerts(
    snapshot: Snapshot, items: pd.DataFrame, names: P6Names, max_open_days: int, export_date: pd.Timestamp | None = None
) -> SiteAlerts:
    """Return the links of ``items`` (``DaluxExport.items``) to ``snapshot`` and the alert of each.

    ``ValueError`` as ``site_links``, and for a negative ``max_open_days``.
    """
    if max_open_days < 0:
        raise ValueError(f"the days an item may stay open cannot be negative, got {max_open_days}")
    links = site_links(snapshot, items, names)
    path, path_source = longest_path(snapshot)
    judge = _Judge(snapshot, set(path), path_source == UNKNOWN, max_open_days)
    rows = links.rows.assign(is_open=items["is_open"].to_numpy(), created=items["created"].to_numpy())
    found = [judge.judged(item) for item in rows.itertuples(index=False)]
    for position, column in enumerate(("alert", "note")):
        rows[column] = pd.Series([judged[position] for judged in found], index=rows.index, dtype=object)
    return SiteAlerts(rows, path_source, links.warnings + _limits(snapshot, path_source, export_date))


def latest_update(store: SnapshotStore) -> Snapshot:
    """Return the update of latest status date; ``ValueError`` when a file without one makes it unknown."""
    undated = [snapshot.source for snapshot in store if snapshot.data_date is None]
    if undated and len(store) > 1:
        raise ValueError(f"no status date in {', '.join(undated)}: the latest update is not known")
    return store.latest


def by_activity(rows: pd.DataFrame, snapshot: Snapshot) -> pd.DataFrame:
    """Return ``SiteAlerts.rows`` with one row per item and candidate: ``task_code`` and ``task_name``, "" without one.

    The two columns take the place of ``activities``.
    """
    candidates = rows.explode("activities").rename(columns={"activities": "task_code"})
    candidates["task_code"] = candidates["task_code"].fillna("").astype(object)
    names = candidates["task_code"].map(snapshot.by_code["task_name"]).fillna("").astype(object)
    candidates.insert(candidates.columns.get_loc("task_code") + 1, "task_name", names)
    return candidates.reset_index(drop=True)


def _limits(snapshot: Snapshot, path_source: str, export_date: pd.Timestamp | None) -> list[str]:
    """Return what keeps an alert from being read, or makes the two files two different days."""
    limits = []
    if snapshot.data_date is None:
        limits.append(f"{snapshot.source}: no status date, {OPEN_ON_PATH} is not read")
    elif export_date is not None and export_date.normalize() != snapshot.data_date.normalize():
        days = (export_date.normalize() - snapshot.data_date.normalize()).days
        side = "after" if days > 0 else "before"
        limits.append(f"the export is {abs(days)} day(s) {side} the status date of {snapshot.source}")
    if path_source == UNKNOWN:
        limits.append(f"{snapshot.source}: no longest path, {OPEN_ON_PATH} is not read")
    return limits


class _Judge:
    """Reads one item against its candidate activities."""

    def __init__(self, snapshot: Snapshot, path: set[str], is_path_unknown: bool, max_open_days: int):
        tasks = snapshot.by_code
        complete = tasks[tasks["is_complete"].astype(bool)]
        self.finishes = complete["act_end_date"].to_dict()
        self.path = path
        self.is_path_unknown = is_path_unknown
        self.data_date = snapshot.data_date
        self.max_open_days = max_open_days

    def judged(self, item) -> tuple[str, str]:
        """Return the alert of an item (a row of ``SiteLinks``, with ``is_open`` and ``created``) and its note."""
        if pd.isna(item.is_open):
            return "", "unknown status"
        if not item.is_open:
            return "", ""
        if not item.activities:
            return "", "not linked"
        alert, note = self._open_item(item.activities, item.created)
        if alert and SHARED_ROOM_NAME in item.reason:
            return "", f"{SHARED_ROOM_NAME}: confirm the room"
        return alert, note

    def _open_item(self, activities: tuple[str, ...], created: pd.Timestamp) -> tuple[str, str]:
        finished = [code in self.finishes for code in activities]
        if all(finished):
            return FINISHED_STILL_OPEN, self._finish_note(activities, created)
        on_path = [code in self.path for code in activities]
        if any(on_path) and pd.isna(created):
            return "", "no creation date"
        age_d = self._age_d(created)
        is_old = age_d is not None and age_d > self.max_open_days
        if is_old and all(on_path):
            return OPEN_ON_PATH, f"open for {age_d} days on the longest path"
        if any(finished) or (is_old and any(on_path)):
            return "", "an alert for some of its activities only: choose the activity"
        return "", self._unread_path(on_path, age_d)

    def _unread_path(self, on_path: list[bool], age_d: int | None) -> str:
        """Return why the path alert cannot be read for an item it could be raised on; "" for any other.

        No path raises it on an item created within the limit.
        """
        is_recent = age_d is not None and age_d <= self.max_open_days
        if self.is_path_unknown and not is_recent:
            return "no longest path"
        if self.data_date is None and any(on_path):
            return "no status date"
        return ""

    def _age_d(self, created: pd.Timestamp) -> int | None:
        """Return the calendar days from the creation to the data date; None when either is missing."""
        if self.data_date is None or pd.isna(created):
            return None
        return (self.data_date.normalize() - created.normalize()).days

    def _finish_note(self, activities: tuple[str, ...], created: pd.Timestamp) -> str:
        """Compare by day: P6 often stores a finish at the end of the shift, an item is raised at any hour."""
        finishes = [self.finishes[code] for code in activities]
        if pd.isna(created) or any(pd.isna(finish) for finish in finishes):
            return FINISHED
        days = [finish.normalize() for finish in finishes]
        if created.normalize() <= min(days):
            return RAISED_BEFORE
        return RAISED_AFTER if created.normalize() > max(days) else FINISHED
