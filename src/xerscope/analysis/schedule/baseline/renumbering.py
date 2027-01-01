"""Activities whose Activity ID changed since the baseline or an earlier update, paired by GUID."""

from __future__ import annotations

from dataclasses import replace

import pandas as pd

from ....xer import Snapshot
from .plan import Baseline

RENUMBERED_COLUMNS = ["old_code", "new_code"]


def renumbered_by_guid(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return the activities of ``new`` that carry the GUID of one of ``old`` under another Activity ID.

    The old ID must be gone from ``new`` and the new one absent from ``old``. P6 links an activity to its
    baseline by Activity ID: unless it renumbers the baseline too, a renumbered activity is treated as
    new. A GUID that is blank, or held by several activities of one file, is left out (docs/formulas.md,
    "3. Earned value").
    """
    pairs = _by_guid(old).merge(_by_guid(new), on="guid", suffixes=("_old", "_new"))
    has_new_id = pairs["task_code_old"] != pairs["task_code_new"]
    is_old_id_gone = ~pairs["task_code_old"].isin(new.activities["task_code"])
    is_new_id_new = ~pairs["task_code_new"].isin(old.activities["task_code"])
    pairs = pairs[has_new_id & is_old_id_gone & is_new_id_new]
    pairs = pairs.rename(columns={"task_code_old": "old_code", "task_code_new": "new_code"})
    return pairs[RENUMBERED_COLUMNS].sort_values("old_code").reset_index(drop=True)


def relinked(baseline: Baseline, snapshot: Snapshot) -> Baseline:
    """Return ``baseline`` with each activity ``snapshot`` renumbered under its new Activity ID.

    As P6 has it when the renumbering was carried to the baseline: its frame, its assignment costs and the
    tasks of its own file, which the checks that count the baseline's activities read (P6-13, the BEI due
    in the baseline). ``baseline`` itself when none is renumbered.
    """
    pairs = renumbered_by_guid(baseline.snapshot, snapshot)
    if pairs.empty:
        return baseline
    new_codes = dict(zip(pairs["old_code"], pairs["new_code"], strict=True))
    costs = baseline.assignment_costs
    tasks = baseline.snapshot.tasks
    renamed_tasks = tasks.assign(task_code=tasks["task_code"].replace(new_codes))
    return replace(
        baseline,
        frame=baseline.frame.rename(index=new_codes),
        assignment_costs=costs.assign(task_code=costs["task_code"].replace(new_codes)),
        snapshot=replace(baseline.snapshot, tasks=renamed_tasks),
    )


def under_earlier_ids(earlier: Snapshot, later: Snapshot) -> Snapshot:
    """Return ``later`` with each activity renumbered since ``earlier`` under the Activity ID it had there.

    The week between two updates then reads one activity, not one deleted and one added. Its activities and
    their activity codes are renamed, the other tables stay as read. ``later`` itself when none is renumbered.
    """
    pairs = renumbered_by_guid(earlier, later)
    if pairs.empty:
        return later
    earlier_codes = dict(zip(pairs["new_code"], pairs["old_code"], strict=True))
    tasks = later.tasks.assign(task_code=later.tasks["task_code"].replace(earlier_codes))
    task_codes = later.task_codes.assign(task_code=later.task_codes["task_code"].replace(earlier_codes))
    return replace(later, tasks=tasks, task_codes=task_codes)


def _by_guid(snapshot: Snapshot) -> pd.DataFrame:
    """Return ``task_code`` and ``guid`` of the activities whose GUID names one activity of the file."""
    tasks = snapshot.activities
    if "guid" not in tasks:
        return pd.DataFrame(columns=["task_code", "guid"])
    has_guid = tasks["guid"].fillna("").astype(str).str.strip() != ""
    tasks = tasks.loc[has_guid, ["task_code", "guid"]]
    return tasks[~tasks["guid"].duplicated(keep=False)]
