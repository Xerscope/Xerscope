"""Who carries the schedule variance: EV - PV of an update shared out by task code value or by WBS level 1.

The total SV of a project says how many hours it is behind, not where: a discipline ahead hides another behind. The
groups here share the tasks BAC, PV and EV total (``evm.ev_point``), so their variances add up to the page's.
"""

from __future__ import annotations

import pandas as pd

from ...xer import Snapshot
from ..updates.delay_by_code import NO_VALUE, value_of_tasks

WBS_LEVEL_1 = "WBS level 1"
PROJECT_LEVEL = "(project level)"  # the activities on the project node or on no WBS
VARIANCE_COLUMNS = [
    "work_part", "tasks_held", "tasks_behind", "bac_hr", "pv_hr", "ev_hr", "sv_hr", "spi", "lowest_float_d",
    "furthest_behind", "task_name",
]  # fmt: skip


def group_of_tasks(snapshot: Snapshot, group: str) -> pd.Series:
    """Return the group of each Activity ID of ``snapshot``: its WBS level 1, or its value of the code type ``group``.

    ``group`` is ``WBS_LEVEL_1`` or the file's label of a P6 activity code type; a task without a value of it is
    left out.
    """
    if group == WBS_LEVEL_1:
        return snapshot.by_code["wbs_l1"].replace("", PROJECT_LEVEL)
    return pd.Series(value_of_tasks(snapshot, group), dtype=object)


def variance_by_group(earned_values: pd.DataFrame, group_of_task: pd.Series, total_float_d: pd.Series) -> pd.DataFrame:
    """Return one row per group with hours to earn, the furthest behind first: its BAC, PV, EV, SV and SPI in hours.

    ``earned_values``: ``evm.earned``, of which the tasks the update holds count. No SPI where nothing was planned
    yet. ``tasks_behind``: the tasks that earned less than planned; ``lowest_float_d``: the lowest of their total
    floats (``total_float_d``, by Activity ID), as hours missing on tasks with float do not move the finish yet;
    ``furthest_behind`` and ``task_name``: the one with the most hours missing. The group is ``work_part``, a column the
    anonymised exports code: it can name a company.
    """
    held = earned_values[earned_values["in_snapshot"]]
    tasks = held.rename(columns={"bl_labor_hr": "bac_hr"})[["task_name", "bac_hr", "pv_hr", "ev_hr"]].assign(
        work_part=held.index.map(group_of_task).fillna(NO_VALUE),
        sv_hr=held["ev_hr"] - held["pv_hr"],
        lowest_float_d=total_float_d.reindex(held.index),
    )
    groups = tasks.groupby("work_part")[["bac_hr", "pv_hr", "ev_hr", "sv_hr"]].sum()
    groups["tasks_held"] = tasks.groupby("work_part").size()
    groups["spi"] = groups["ev_hr"] / groups["pv_hr"].where(groups["pv_hr"] > 0)
    groups = groups.join(_tasks_behind(tasks[tasks["sv_hr"].round(2) < 0]))
    groups["tasks_behind"] = groups["tasks_behind"].fillna(0).astype(int)
    groups[["furthest_behind", "task_name"]] = groups[["furthest_behind", "task_name"]].fillna("")
    with_hours = groups[groups["bac_hr"] > 0].reset_index()
    return with_hours.sort_values(["sv_hr", "work_part"], ignore_index=True)[VARIANCE_COLUMNS]


def _tasks_behind(behind: pd.DataFrame) -> pd.DataFrame:
    """Return, per group, how many tasks are ``behind``, their lowest float and the one with the most hours missing."""
    furthest = (
        behind.sort_values("sv_hr", kind="stable").drop_duplicates("work_part").reset_index(names="furthest_behind")
    )
    by_group = behind.groupby("work_part")
    counts = pd.DataFrame({"tasks_behind": by_group.size(), "lowest_float_d": by_group["lowest_float_d"].min()})
    return counts.join(furthest.set_index("work_part")[["furthest_behind", "task_name"]])


def variance_reading(groups: pd.DataFrame) -> str:
    """Who carries the hours behind plan, and what the total SV hides (``variance_by_group``, most behind first).

    Empty without a group: nothing was compared.
    """
    if groups.empty:
        return ""
    behind = groups[groups["sv_hr"].round() < 0]
    if behind.empty:
        return "No group is behind plan."
    first, first_hr, behind_hr = behind["work_part"].iloc[0], -behind["sv_hr"].iloc[0], -behind["sv_hr"].sum()
    share_pct = 100 * first_hr / behind_hr
    carried = f"{behind_hr:,.0f} h behind plan: {first} carries {first_hr:,.0f} h of them ({share_pct:.0f} %)."
    if len(behind) == 1:
        carried = f"{first} is {first_hr:,.0f} h behind plan."
    ahead_hr = groups["sv_hr"].clip(lower=0).sum()
    if round(ahead_hr) == 0:
        return carried
    return (
        f"{carried} Others are {ahead_hr:,.0f} h ahead, so the SV of the whole reads {ahead_hr - behind_hr:+,.0f} h: "
        "it hides part of what is behind."
    )
