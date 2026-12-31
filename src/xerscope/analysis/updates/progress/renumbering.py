"""The activities whose Activity ID changed between W-1 and W.

xerscope knows an activity by its Activity ID, so the week reads a renumbered one as deleted (its commitments leave
the PPC counts) and created (new in W). The list lets the reader be warned.

Example: A100 of W-1 is gone from W, A105 of W was not in W-1, and both carry the same GUID: (A100, A105).
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import RENUMBERED_COLUMNS
from ...schedule.baseline import renumbered as renumbered_by_guid


def renumbered(previous: Snapshot, current: Snapshot) -> pd.DataFrame:
    """Return the pairs (``old_code``, ``new_code``): the old ID gone from W, the new one absent from W-1.

    The two are linked by their GUID (``baseline.renumbered``, the link the baseline uses) or, where the GUID does
    not answer, by P6's ``task_id``.
    """
    by_guid = renumbered_by_guid(previous, current)
    by_task_id = _renumbered_by_task_id(previous, current, by_guid)
    found = pd.concat([by_guid, by_task_id], ignore_index=True)
    return found.sort_values("old_code").reset_index(drop=True)


def _renumbered_by_task_id(previous: Snapshot, current: Snapshot, by_guid: pd.DataFrame) -> pd.DataFrame:
    """Return the pairs of ``renumbered`` that P6's ``task_id`` links, its internal key in one database.

    Not a task the GUID already pairs, nor two tasks whose GUIDs, both filled, differ.
    """
    before, after = _guids_by_task_id(previous), _guids_by_task_id(current)
    pairs = before.merge(after, on="task_id", suffixes=("_before", "_now"))
    old_code, new_code = pairs["task_code_before"], pairs["task_code_now"]
    is_changed = (old_code != new_code) & ~old_code.isin(after["task_code"]) & ~new_code.isin(before["task_code"])
    is_paired_by_guid = old_code.isin(by_guid["old_code"]) | new_code.isin(by_guid["new_code"])
    found = pairs[is_changed & ~is_paired_by_guid & ~_has_other_guid(pairs)]
    found = found.rename(columns={"task_code_before": "old_code", "task_code_now": "new_code"})
    return found[RENUMBERED_COLUMNS]


def _has_other_guid(pairs: pd.DataFrame) -> pd.Series:
    """Tell which pairs carry two GUIDs, both filled, that differ: two different activities."""
    before, after = pairs["guid_before"], pairs["guid_now"]
    return (before != "") & (after != "") & (before != after)


def _guids_by_task_id(snapshot: Snapshot) -> pd.DataFrame:
    """Return ``task_id``, ``task_code`` and ``guid`` ("" where the file has none) of each activity."""
    tasks = snapshot.activities.reindex(columns=["task_id", "task_code", "guid"]).drop_duplicates("task_id")
    return tasks.assign(guid=tasks["guid"].fillna("").astype(str).str.strip())
