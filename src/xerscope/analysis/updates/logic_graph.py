"""The logic around one activity as a graph, and what changed in it between two updates.

The nodes are the activities linked to one activity in either update, the edges their relationships,
so a deleted link or activity is still drawn. Every change is a row of the changelog
(``analysis.updates.changelog``): nothing is measured here. The Gantt's Trace Logic draws the result
(``viz.logic_graph``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from ...xer.model import Snapshot
from .activity_trail import driving_flags, driving_flags_on_p6_dates
from .changelog import links_compared

CHANGED, UNCHANGED, ADDED, DELETED, EXTERNAL = "changed", "unchanged", "added", "deleted", "external"
NOT_ON_A_TASK = ["Project", "Relationships", "Calendars", "Options"]  # changelog categories a node does not list
NODE_COLS = [
    "task_code",
    "level",
    "state",
    "task_name",
    "status",
    "start",
    "finish",
    "remaining_d",
    "pct_complete",
    "wbs_l1",
    "total_float_d",
    "is_critical",
    "is_complete",
    "on_longest_path",
]


@dataclass(frozen=True)
class LogicGraph:
    """The activities around one activity, their links and their changes.

    ``nodes``: NODE_COLS, ``level`` 0 for the activity, negative for predecessors, positive for successors.
    ``links``: every link between two nodes (``links_with_driving``). ``changes``: the changelog's rows of the nodes.
    """

    nodes: pd.DataFrame
    links: pd.DataFrame
    changes: pd.DataFrame


def links_with_driving(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return the links of both updates compared (``links_compared``), with whether each drives in each update.

    ``driving`` and ``driving_before`` are recalculated (P6 does not export its flag); ``driving_on_p6_dates``
    is the same rule on the dates P6 stored in ``new``. None where the update has no such link, cannot be
    scheduled, or holds no such date. These three are true when any link of the pair drives: two activities may be
    tied twice. ``by_type`` gives each relationship its own, type -> (before, now, on P6's dates).
    """
    links = links_compared(old, new)
    pairs = list(zip(links["pred_code"], links["succ_code"], strict=True))
    flags_by_link = driving_flags(old), driving_flags(new), driving_flags_on_p6_dates(new)
    for column, by_link in zip(("driving_before", "driving", "driving_on_p6_dates"), flags_by_link, strict=True):
        flags = _driving_by_pair(by_link)
        links[column] = pd.Series([flags.get(pair) for pair in pairs], index=links.index, dtype=object)
    types_by_pair = _types_by_pair(old.relationships, new.relationships)
    by_type = [_flags_by_type(pair, types_by_pair[pair], flags_by_link) for pair in pairs]
    links["by_type"] = pd.Series(by_type, index=links.index, dtype=object)
    return links


def _types_by_pair(*relationship_tables: pd.DataFrame) -> dict[tuple[str, str], set[str]]:
    """Return the relationship types of each (predecessor, successor) pair over the tables."""
    types: dict[tuple[str, str], set[str]] = {}
    for table in relationship_tables:
        for predecessor, successor, link_type in zip(
            table["pred_code"], table["succ_code"], table["type"], strict=True
        ):
            types.setdefault((predecessor, successor), set()).add(link_type)
    return types


def _flags_by_type(pair: tuple[str, str], types: set[str], flags_by_link: tuple[dict, ...]) -> dict[str, tuple]:
    """Return type -> its flag in each of ``flags_by_link``, None where that reading has none."""
    before, now, on_p6_dates = flags_by_link
    links = {link_type: (*pair, link_type) for link_type in sorted(types)}
    return {link_type: (before.get(link), now.get(link), on_p6_dates.get(link)) for link_type, link in links.items()}


def _driving_by_pair(by_link: dict[tuple[str, str, str], bool]) -> dict[tuple[str, str], bool]:
    """Return whether any link of each (predecessor, successor) pair drives: two activities may be tied twice."""
    by_pair: dict[tuple[str, str], bool] = {}
    for (predecessor, successor, _), drives in by_link.items():
        pair = (predecessor, successor)
        by_pair[pair] = by_pair.get(pair, False) or bool(drives)
    return by_pair


def logic_graph(
    old: Snapshot,
    new: Snapshot,
    links: pd.DataFrame,
    log: pd.DataFrame,
    task_code: str,
    depth: int = 1,
    driving_only: bool = False,
    depth_after: int | None = None,
) -> LogicGraph:
    """Return the activities within ``depth`` links of ``task_code`` in either update, and their changes.

    ``depth_after``: the links followed towards the successors, when it is not ``depth`` (0: none).

    ``links``: ``links_with_driving(old, new)``; ``log``: ``changelog(old, new)``. ``driving_only`` keeps
    the links that drive in either update. An activity is at the level it is first reached, predecessors
    first; within a level the changed ones come first, then those with the lowest total float. No activity
    is left out, however many a level holds: a logic drawn in part would be read as the whole.
    """
    if driving_only:
        links = links[(links["driving"] == True) | (links["driving_before"] == True)]  # noqa: E712 (None is not True)
    log = log[~log["category"].isin(NOT_ON_A_TASK)]
    changed = set(log["task_code"]) | _ends_of(links[links["change"] != ""])
    levels = {task_code: 0}
    depth_after = depth if depth_after is None else depth_after
    for sign, near, far, side_depth in (
        (-1, "succ_code", "pred_code", depth),
        (1, "pred_code", "succ_code", depth_after),
    ):
        neighbours = links.groupby(near)[far].agg(list).to_dict()
        for level, codes in _levels(neighbours, task_code, side_depth, set(levels), changed, new):
            levels |= dict.fromkeys(codes, sign * level)
    nodes = pd.DataFrame(
        [_node(old, new, code, level, set(log["task_code"])) for code, level in levels.items()], columns=NODE_COLS
    )
    drawn = links["pred_code"].isin(levels.keys()) & links["succ_code"].isin(levels.keys())
    return LogicGraph(nodes, links[drawn], log[log["task_code"].isin(levels.keys())])


def _ends_of(links: pd.DataFrame) -> set[str]:
    return set(links["pred_code"]) | set(links["succ_code"])


def _levels(
    neighbours: dict[str, list[str]], task_code: str, depth: int, seen: set[str], changed: set[str], new: Snapshot
) -> Iterator[tuple[int, list[str]]]:
    """Yield (level, activities first reached there, the ones to draw first)."""
    floats = new.by_code["total_float_d"]

    def rank(code: str) -> tuple[bool, float, str]:
        total_float_d = floats.get(code)
        return code not in changed, float("inf") if pd.isna(total_float_d) else total_float_d, code

    frontier = [task_code]
    for level in range(1, depth + 1):
        reached = {code for near in frontier for code in neighbours.get(near, [])} - seen
        if not reached:
            return
        seen |= reached
        frontier = sorted(reached, key=rank)
        yield level, frontier


def _node(old: Snapshot, new: Snapshot, code: str, level: int, changed: set[str]) -> dict:
    """Return one activity as the new update holds it, a deleted one as the old update did."""
    is_new, is_old = code in new.by_code.index, code in old.by_code.index
    if not is_new and not is_old:  # an activity of another project
        return {"task_code": code, "level": level, "state": EXTERNAL, "is_critical": False, "is_complete": False}
    if is_new and is_old:
        state = CHANGED if code in changed else UNCHANGED
    else:
        state = ADDED if is_new else DELETED
    task = (new if is_new else old).by_code.loc[code]
    return {"task_code": code, "level": level, "state": state} | {column: task[column] for column in NODE_COLS[3:]}
