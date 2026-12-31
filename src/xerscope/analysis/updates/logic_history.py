"""One task and its neighbours from update to update: what Trace Logic shows under History.

Every value is read from the series as loaded (``SnapshotStore.history``, ``relationship_history``):
nothing is recalculated here. A finish variance is counted on the task's own calendar, a later finish
reading negative, as in the changelog.
"""

from __future__ import annotations

import pandas as pd

from ...store import SnapshotStore
from .changelog import PairedLinks, PairLinks, links_by_pair, pairs_compared

ABSENT, FIRST, SAME, CHANGED = "absent", "first", "same", "changed"
# what a planner follows on a task from one update to the next: its dates, the work left, its float and
# whether it is critical or on the longest path
WATCHED = ["start", "finish", "remaining_d", "total_float_d", "is_critical", "on_longest_path"]
TASK_BY_UPDATE_COLS = [
    "snapshot_idx",
    "data_date",
    "start",
    "finish",
    "finish_variance_wd",
    "remaining_d",
    "total_float_d",
    "is_critical",
    "on_longest_path",
    "links_added",
    "links_deleted",
    "links_changed",
    "link_changes",
]


def _links_by_update(store: SnapshotStore, task_code: str) -> dict[int, PairedLinks]:
    """Return, per update, the relationships with ``task_code`` at one end."""
    links = store.relationship_history
    links = links[(links["pred_code"] == task_code) | (links["succ_code"] == task_code)]
    return {int(update): links_by_pair(rows) for update, rows in links.groupby("snapshot_idx")}


def _link_changes(links: dict[int, PairedLinks], before: int, after: int) -> list[PairLinks]:
    """Return the pairs whose relationships changed between two updates, as the changelog counts them."""
    pairs = pairs_compared(links.get(before, {}), links.get(after, {}))
    return [pair for pair in pairs if pair.change]


def _link_counts(changes: list[PairLinks]) -> dict[str, int]:
    """Return how many pairs were linked, unlinked, and kept with another type or lag."""
    words = [pair.change for pair in changes]
    added, deleted = words.count("added"), words.count("deleted")
    return {"links_added": added, "links_deleted": deleted, "links_changed": len(words) - added - deleted}


def _is_other(before: pd.Series, after: pd.Series) -> bool:
    """Return whether any watched value differs between two rows of the same task (two blanks are the same)."""
    for column in WATCHED:
        old, new = before[column], after[column]
        if pd.isna(old) and pd.isna(new):
            continue
        if pd.isna(old) or pd.isna(new) or old != new:
            return True
    return False


def _finish_variance_wd(store: SnapshotStore, before: dict | None, row: dict) -> float | None:
    """Return the working days from the finish of ``before`` to the finish of ``row``, negative when later.

    Counted on the task's calendar in the update of ``row``; None without a row before or without one of
    the finishes.
    """
    if before is None or pd.isna(before["finish"]) or pd.isna(row["finish"]):
        return None
    clndr_id = row["clndr_id"] if isinstance(row["clndr_id"], str) else None
    update = store[int(row["snapshot_idx"])]
    return 0.0 - update.activity_working_days(clndr_id, before["finish"], row["finish"])


def task_by_update(store: SnapshotStore, task_code: str) -> pd.DataFrame:
    """Return one row per update holding ``task_code`` (TASK_BY_UPDATE_COLS), oldest first.

    ``finish_variance_wd``: working days between the finish of the update before and this one, on the
    task's calendar in this update; negative when the finish went later; blank on the first row and
    where a finish is missing. ``link_changes``: the task's relationships that changed since the update
    before, one per pair of activities; the link counts are theirs, blank on the first row.
    """
    history = store.history[store.history["task_code"] == task_code].sort_values("snapshot_idx")
    history = history.drop_duplicates("snapshot_idx")  # a file that repeats the Task ID: its first row
    links = _links_by_update(store, task_code)
    rows = []
    before = None
    for row in history.to_dict("records"):
        update = int(row["snapshot_idx"])
        changes = [] if before is None else _link_changes(links, int(before["snapshot_idx"]), update)
        rows.append(
            {column: row[column] for column in TASK_BY_UPDATE_COLS if column in row}
            | {"finish_variance_wd": _finish_variance_wd(store, before, row), "link_changes": changes}
            | ({} if before is None else _link_counts(changes))
        )
        before = row
    return pd.DataFrame(rows, columns=TASK_BY_UPDATE_COLS)


def change_by_update(store: SnapshotStore, task_codes: list[str]) -> dict[str, list[str]]:
    """Return, for each task, one state per update of the series: ABSENT, FIRST, SAME or CHANGED.

    CHANGED: against the update before, a watched value differs (WATCHED) or a relationship of the task
    was added, deleted or given another type or lag. FIRST: the task is there and was not in the update before.
    """
    wanted = store.history[store.history["task_code"].isin(task_codes)].drop_duplicates(["snapshot_idx", "task_code"])
    by_task = {code: rows.set_index("snapshot_idx") for code, rows in wanted.groupby("task_code")}
    states: dict[str, list[str]] = {}
    for code in task_codes:
        rows = by_task.get(code)
        links = _links_by_update(store, code)
        states[code] = [_state(rows, links, update) for update in range(len(store))]
    return states


def _state(rows: pd.DataFrame | None, links: dict[int, PairedLinks], update: int) -> str:
    if rows is None or update not in rows.index:
        return ABSENT
    if update - 1 not in rows.index:
        return FIRST
    if _is_other(rows.loc[update - 1], rows.loc[update]):
        return CHANGED
    return CHANGED if _link_changes(links, update - 1, update) else SAME
