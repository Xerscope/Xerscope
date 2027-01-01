"""WBS tree with roll-ups: every node summarises all activities below it.

% complete is weighted by budgeted labour hours, falling back to original duration for
nodes without hours (``weight`` column says which was used). It is xerscope's measure, not
a P6 field: each activity contributes its own % complete whatever its % complete type
(duration, physical, units), so the roll-up mixes those types.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ...xer import Snapshot
from ...xer.model.hierarchy import chain_to_top
from .baseline import Baseline


def tree(snapshot: Snapshot) -> pd.DataFrame:
    """WBS nodes (project node excluded) with depth and the list of ancestor ids."""
    nodes = snapshot.wbs
    if nodes.empty:
        return pd.DataFrame(columns=["wbs_id", "wbs_code", "wbs_name", "wbs_sort", "depth", "parent", "ancestors"])
    nodes = nodes[nodes["proj_node_flag"] != "Y"].copy()
    by_id = nodes.set_index("wbs_id")
    parent = by_id["parent_wbs_id"].where(by_id["parent_wbs_id"].isin(by_id.index))
    parents = parent.to_dict()
    nodes["ancestors"] = [chain_to_top(wbs_id, parents) for wbs_id in nodes["wbs_id"]]  # self first
    nodes["depth"] = nodes["ancestors"].map(len)
    nodes["parent"] = nodes["wbs_id"].map(parent)
    return (
        nodes[["wbs_id", "wbs_code", "wbs_name", "wbs_sort", "depth", "parent", "ancestors"]]
        .sort_values("wbs_sort")
        .reset_index(drop=True)
    )


ROOT = "__project__"


def rollup(snapshot: Snapshot, baseline: Baseline | None = None) -> pd.DataFrame:
    """One row per WBS node plus a project row (``wbs_id == ROOT``, depth 0), in P6 order."""
    nodes = _with_project_row(snapshot, tree(snapshot))
    totals = _node_totals(_activities_under_nodes(snapshot, nodes, baseline))
    # on the project calendar: a WBS node has no calendar of its own
    no_calendar = pd.Series("", index=totals.index)
    late_wd = snapshot.working_days(no_calendar, totals["bl_finish"], totals.pop("finish_in_bl")).round(1)
    totals["finish_variance_wd"] = 0.0 - late_wd  # later reads negative; 0.0 - x: a node that did not move never -0.0
    table = nodes.join(totals, on="wbs_id", how="left")
    counts = ["activities", "complete", "critical", "outside_bl"]
    table[counts] = table[counts].fillna(0).astype(int)
    table["label"] = [
        name if depth == 0 else f"{code.split('.')[-1]} · {name}"
        for depth, code, name in zip(table["depth"], table["wbs_code"], table["wbs_name"], strict=True)
    ]
    return table


def _with_project_row(snapshot: Snapshot, nodes: pd.DataFrame) -> pd.DataFrame:
    """Return ``nodes`` under a row of the project, which is the last ancestor of each."""
    project = {
        "wbs_id": ROOT,
        "wbs_code": snapshot.project_code,
        "wbs_name": snapshot.project_name,
        "wbs_sort": "",
        "depth": 0,
        "parent": None,
        "ancestors": [ROOT],
    }
    under_project = nodes.assign(ancestors=[[*ancestors, ROOT] for ancestors in nodes["ancestors"]])
    return pd.concat([pd.DataFrame([project]), under_project], ignore_index=True)


def _activities_under_nodes(snapshot: Snapshot, nodes: pd.DataFrame, baseline: Baseline | None) -> pd.DataFrame:
    """Return one row per activity and ``node`` above it, with what ``_node_totals`` sums."""
    activities = snapshot.activities.copy()
    ancestors_of = nodes.set_index("wbs_id")["ancestors"]
    activities["node"] = [ancestors_of.get(wbs_id, [ROOT]) for wbs_id in activities["wbs_id"]]
    activities = activities.explode("node")
    if baseline is not None:
        activities = activities.join(baseline.frame[["bl_finish"]], on="task_code")
    else:
        activities["bl_finish"] = pd.NaT
    activities["weight_hr"] = activities["labor_budget_hr"].fillna(0)
    activities["weight_d"] = activities["original_d"].fillna(0)
    # the finish compared with the baseline: over the activities the baseline holds, so an
    # activity added since does not show as a slip of the node
    activities["finish_in_bl"] = activities["finish"].where(activities["bl_finish"].notna())
    activities["outside_bl"] = activities["bl_finish"].isna()
    activities["open_critical"] = activities["is_critical"] & ~activities["is_complete"]
    activities["weighted_pct_hr"] = activities["weight_hr"] * activities["pct_complete"]
    activities["weighted_pct_d"] = activities["weight_d"] * activities["pct_complete"]
    return activities


def _node_totals(activities: pd.DataFrame) -> pd.DataFrame:
    """Return the sums of each node; its % complete weighs the budgeted hours, the durations without any."""
    by_node = activities.groupby("node")
    totals = pd.DataFrame(
        {
            "activities": by_node.size(),
            "complete": by_node["is_complete"].sum(),
            "critical": by_node["open_critical"].sum(),
            "min_float_d": by_node["total_float_d"].min(),
            "start": by_node["start"].min(),
            "finish": by_node["finish"].max(),
            "bl_finish": by_node["bl_finish"].max(),
            "finish_in_bl": by_node["finish_in_bl"].max(),
            "outside_bl": by_node["outside_bl"].sum(),
            "budget_hr": by_node["weight_hr"].sum(),
            "actual_hr": by_node["labor_actual_hr"].sum(),
            "remaining_hr": by_node["labor_remaining_hr"].sum(),
        }
    )
    weights = by_node[["weight_hr", "weight_d", "weighted_pct_hr", "weighted_pct_d"]].sum()
    use_hours = weights["weight_hr"] > 0
    by_hours = weights["weighted_pct_hr"] / weights["weight_hr"].where(use_hours)
    by_duration = weights["weighted_pct_d"] / weights["weight_d"].where(weights["weight_d"] > 0)
    totals["pct_complete"] = np.where(use_hours, by_hours, by_duration)
    totals["weight"] = np.where(use_hours, "hours", "duration")
    return totals


def path_to(nodes: pd.DataFrame, wbs_id: str) -> list[str]:
    """Nodes from the top of ``nodes`` (`rollup`) down to ``wbs_id``, itself last."""
    ancestors = nodes.loc[nodes["wbs_id"] == wbs_id, "ancestors"].iloc[0]  # itself first, then up
    return [*(ancestor for ancestor in reversed(ancestors) if ancestor != wbs_id), wbs_id]


def subtree_ids(nodes: pd.DataFrame, wbs_id: str) -> set[str]:
    """``wbs_id`` and every node below it."""
    return {
        node_id for node_id, ancestors in zip(nodes["wbs_id"], nodes["ancestors"], strict=True) if wbs_id in ancestors
    }
