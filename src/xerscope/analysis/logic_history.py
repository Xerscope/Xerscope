"""One task and its neighbours from update to update: what the Trace Logic drawer shows under its graph.

Every value is read from the series as loaded (``SnapshotStore.history``, ``relationship_history``):
nothing is recalculated here. A finish variance is counted on the task's own calendar, a later finish
reading negative, as in the changelog.
"""

from __future__ import annotations

import pandas as pd

from ..store import SnapshotStore

ABSENT, FIRST, SAME, CHANGED = "absent", "first", "same", "changed"
# what a planner follows on a task from one update to the next: its dates, the work left, its float and
# whether it is critical or on the longest path
WATCHED = ["start", "finish", "remaining_d", "total_float_d", "is_critical", "on_longest_path"]
LINK_KEY = ["pred_code", "succ_code", "type"]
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
]


def _links_by_update(store: SnapshotStore, task_code: str) -> dict[int, dict[tuple, float]]:
    """Return, per update, the relationships with ``task_code`` at one end: (predecessor, successor, type) -> lag."""
    links = store.relationship_history
    links = links[(links["pred_code"] == task_code) | (links["succ_code"] == task_code)]
    by_update: dict[int, dict[tuple, float]] = {}
    for update, rows in links.groupby("snapshot_idx"):
        keys = zip(rows["pred_code"], rows["succ_code"], rows["type"], strict=True)
        by_update[int(update)] = dict(zip(keys, rows["lag_hr"].fillna(0.0), strict=True))
    return by_update


def _link_changes(before: dict[tuple, float], after: dict[tuple, float]) -> tuple[int, int, int]:
    """Return how many relationships were added, deleted, and kept with another lag between two updates."""
    added = len(after.keys() - before.keys())
    deleted = len(before.keys() - after.keys())
    changed = sum(1 for key in after.keys() & before.keys() if after[key] != before[key])
    return added, deleted, changed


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
    where a finish is missing. The link counts compare the task's relationships with the update before.
    """
    history = store.history[store.history["task_code"] == task_code].sort_values("snapshot_idx")
    history = history.drop_duplicates("snapshot_idx")  # a file that repeats the Task ID: its first row
    links = _links_by_update(store, task_code)
    rows = []
    before = None
    for row in history.to_dict("records"):
        update = int(row["snapshot_idx"])
        counts: tuple[int | None, int | None, int | None] = (None, None, None)
        if before is not None:
            counts = _link_changes(links.get(int(before["snapshot_idx"]), {}), links.get(update, {}))
        rows.append(
            {column: row[column] for column in TASK_BY_UPDATE_COLS if column in row}
            | {"finish_variance_wd": _finish_variance_wd(store, before, row)}
            | dict(zip(["links_added", "links_deleted", "links_changed"], counts, strict=True))
        )
        before = row
    return pd.DataFrame(rows, columns=TASK_BY_UPDATE_COLS)


def change_by_update(store: SnapshotStore, task_codes: list[str]) -> dict[str, list[str]]:
    """Return, for each task, one state per update of the series: ABSENT, FIRST, SAME or CHANGED.

    CHANGED: against the update before, a watched value differs (WATCHED) or a relationship of the task
    was added, deleted or given another lag. FIRST: the task is there and was not in the update before.
    """
    wanted = store.history[store.history["task_code"].isin(task_codes)].drop_duplicates(["snapshot_idx", "task_code"])
    by_task = {code: rows.set_index("snapshot_idx") for code, rows in wanted.groupby("task_code")}
    states: dict[str, list[str]] = {}
    for code in task_codes:
        rows = by_task.get(code)
        links = _links_by_update(store, code)
        states[code] = [_state(rows, links, update) for update in range(len(store))]
    return states


def _state(rows: pd.DataFrame | None, links: dict[int, dict[tuple, float]], update: int) -> str:
    if rows is None or update not in rows.index:
        return ABSENT
    if update - 1 not in rows.index:
        return FIRST
    if _is_other(rows.loc[update - 1], rows.loc[update]):
        return CHANGED
    return CHANGED if any(_link_changes(links.get(update - 1, {}), links.get(update, {}))) else SAME
