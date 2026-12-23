"""Who carries the schedule variance: EV - PV of an update shared out by task code value or by WBS level 1.

The total SV of a project says how many hours it is behind, not where: a discipline ahead hides another behind. The
groups here share the tasks BAC, PV and EV total (``evm.ev_point``), so their variances add up to the page's.
"""

from __future__ import annotations

import pandas as pd

from ..xer import Snapshot
from .delay_by_code import NO_VALUE, value_of_tasks

WBS_LEVEL_1 = "WBS level 1"
VARIANCE_COLUMNS = [
    "code_value", "tasks_held", "tasks_behind", "bac_hr", "pv_hr", "ev_hr", "sv_hr", "spi", "task_code", "task_name",
]  # fmt: skip


def group_of_tasks(snapshot: Snapshot, group: str) -> pd.Series:
    """Return the group of each Activity ID of ``snapshot``: its WBS level 1, or its value of the code type ``group``.

    ``group`` is ``WBS_LEVEL_1`` or the file's label of a P6 activity code type. A task without one is left out.
    """
    if group == WBS_LEVEL_1:
        return snapshot.by_code["wbs_l1"]
    return pd.Series(value_of_tasks(snapshot, group), dtype=object)


def variance_by_group(earned_values: pd.DataFrame, group_of_task: pd.Series) -> pd.DataFrame:
    """Return one row per group with hours to earn, the furthest behind first: its BAC, PV, EV, SV and SPI in hours.

    ``earned_values``: ``evm.earned``, of which the tasks the update holds count. ``tasks_behind``: those that
    earned less than planned; ``task_code`` and ``task_name``: the one with the most hours missing, empty without
    any. No SPI where nothing was planned yet. The group is ``code_value``, a column the anonymised exports empty: it
    can name a company.
    """
    held = earned_values[earned_values["in_snapshot"]]
    gap_hr = held["ev_hr"] - held["pv_hr"]
    tasks = pd.DataFrame(
        {
            "code_value": held.index.map(group_of_task).fillna(NO_VALUE),
            "tasks_held": 1,
            "tasks_behind": (gap_hr.round(2) < 0).astype(int),
            "bac_hr": held["bl_labor_hr"],
            "pv_hr": held["pv_hr"],
            "ev_hr": held["ev_hr"],
            "sv_hr": gap_hr,
        },
        index=held.index,
    )
    groups = tasks.groupby("code_value").sum()
    groups["spi"] = groups["ev_hr"] / groups["pv_hr"].where(groups["pv_hr"] > 0)
    behind = tasks[tasks["tasks_behind"] == 1].sort_values("sv_hr", kind="stable")
    furthest = behind.reset_index(names="task_code").groupby("code_value")["task_code"].first()
    groups["task_code"] = furthest.reindex(groups.index).fillna("")
    groups["task_name"] = groups["task_code"].map(held["task_name"]).fillna("")
    with_hours = groups[groups["bac_hr"] > 0].reset_index()
    return with_hours.sort_values(["sv_hr", "code_value"], ignore_index=True)[VARIANCE_COLUMNS]


def variance_reading(groups: pd.DataFrame) -> str:
    """Who carries the hours behind plan, and what the total SV hides (``variance_by_group``, most behind first)."""
    behind = groups[groups["sv_hr"].round() < 0]
    if behind.empty:
        return "No group is behind plan."
    first, first_hr, behind_hr = behind["code_value"].iloc[0], -behind["sv_hr"].iloc[0], -behind["sv_hr"].sum()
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
