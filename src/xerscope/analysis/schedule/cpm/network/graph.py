"""The network of a schedule, on Activity IDs alone: which links count, in which order to compute, any loop.

A schedule is a directed graph. Activities are its nodes, relationships its arrows, from predecessor to
successor. Nothing here reads a date or a duration.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from typing import NamedTuple

import pandas as pd

from .....xer import Snapshot
from ..errors import MAX_HOURS, CycleError, ScheduleError, is_bounded

LINK_TYPES = ("FS", "SS", "FF", "SF")
LINK_COLUMNS = ["pred_code", "succ_code", "type", "lag_hr"]  # the only columns of a link the engine reads

Successors = dict[str, list[str]]  # Activity ID -> the activities that follow it


class LinkRow(NamedTuple):
    """One relationship of the file, its lag in minutes."""

    predecessor: str
    successor: str
    link_type: str
    lag_minutes: float


# --- the links of the file ---------------------------------------------------------------------


def read_links(snapshot: Snapshot, is_loe: dict[str, bool], warnings: list[str]) -> list[LinkRow]:
    """Return the links the passes read: between two activities of the file, one level of effort at most.

    A link of an unknown type or between two levels of effort is left out with a warning; a lag the engine
    cannot place is refused.
    """
    links = _of_known_type(snapshot.relationships[LINK_COLUMNS], warnings)
    _refuse_unbounded_lags(links)
    _warn_of_loe_to_loe(links, is_loe, warnings)
    return [
        LinkRow(predecessor, successor, link_type, float(lag_hr or 0) * 60)
        for predecessor, successor, link_type, lag_hr in links.itertuples(index=False)
        if predecessor in is_loe and successor in is_loe and not (is_loe[predecessor] and is_loe[successor])
    ]


def _of_known_type(links: pd.DataFrame, warnings: list[str]) -> pd.DataFrame:
    is_known = links["type"].isin(LINK_TYPES)
    unknown = links[~is_known]
    if unknown.empty:
        return links
    shown = unknown[["pred_code", "succ_code", "type"]].head(5).itertuples(index=False)
    warnings.append(
        f"{len(unknown)} relationships of a type not in {LINK_TYPES} ignored: "
        f"{[f'{predecessor}->{successor} {link_type}' for predecessor, successor, link_type in shown]}"
    )
    return links[is_known]


def _refuse_unbounded_lags(links: pd.DataFrame) -> None:
    lags = pd.to_numeric(links["lag_hr"], errors="coerce").fillna(0.0)
    unbounded = links[~lags.map(is_bounded).astype(bool)]
    if unbounded.empty:
        return
    shown = unbounded[["pred_code", "succ_code"]].head(8).itertuples(index=False)
    raise ScheduleError(
        f"{len(unbounded)} relationships carry a lag that is not finite or beyond {MAX_HOURS:g} h: "
        f"{[f'{predecessor}->{successor}' for predecessor, successor in shown]}",
        tuple(sorted(set(unbounded["pred_code"]) | set(unbounded["succ_code"]))),
    )


def _warn_of_loe_to_loe(links: pd.DataFrame, is_loe: dict[str, bool], warnings: list[str]) -> None:
    """Count the links between two levels of effort, which give neither a date.

    A level of effort takes its dates from the work it spans. Whether P6 schedules one from another is not
    documented.
    """
    loe_to_loe = [
        (predecessor, successor)
        for predecessor, successor in zip(links["pred_code"], links["succ_code"], strict=True)
        if is_loe.get(predecessor, False) and is_loe.get(successor, False)
    ]
    if loe_to_loe:
        warnings.append(
            f"{len(loe_to_loe)} relationship(s) between two level-of-effort activities, ignored: {loe_to_loe[:5]}"
        )


# --- the order to compute in ---------------------------------------------------------------------


def topological_order(codes: list[str], links: list[LinkRow]) -> list[str]:
    """Return the activities, each one after all its predecessors; refuse a logic loop.

    The forward pass walks this order, so it computes an activity from predecessors already computed; the
    backward pass walks it reversed. Kahn's algorithm: count for each activity the predecessors not placed yet,
    and place those that wait for none.

    Example, A -> B -> D and A -> C -> D::

        waiting for  A:0 B:1 C:1 D:2  -> place A
                         B:0 C:0 D:2  -> place B, then C
                                 D:0  -> place D
    """
    waiting_for = dict.fromkeys(codes, 0)
    successors: Successors = defaultdict(list)
    for link in links:
        successors[link.predecessor].append(link.successor)
        waiting_for[link.successor] += 1
    ready = deque(code for code in codes if waiting_for[code] == 0)
    order: list[str] = []
    while ready:
        code = ready.popleft()
        order.append(code)
        for successor in successors[code]:
            waiting_for[successor] -= 1
            if waiting_for[successor] == 0:
                ready.append(successor)
    if len(order) < len(codes):  # the activities left wait for each other
        loop = _members_of_loops(set(codes) - set(order), successors)
        raise CycleError(f"logic loop among {loop[:8]}{'…' if len(loop) > 8 else ''}", tuple(loop))
    return order


# --- loops -----------------------------------------------------------------------------------------


def loop_members(snapshot: Snapshot) -> list[str]:
    """Return the activities on a logic loop, read from the links alone: no date, duration or lag is needed.

    They are the ones the engine names when it refuses a loop (``CycleError.members``).
    """
    scheduled = {code for code, is_loe in snapshot.by_code["is_loe"].items() if not is_loe}
    links = snapshot.relationships
    is_read = links["type"].isin(LINK_TYPES) & links["pred_code"].isin(scheduled) & links["succ_code"].isin(scheduled)
    successors: Successors = defaultdict(list)
    for predecessor, successor in zip(links.loc[is_read, "pred_code"], links.loc[is_read, "succ_code"], strict=True):
        successors[predecessor].append(successor)
    return _members_of_loops(scheduled, successors)


def _members_of_loops(candidates: set[str], successors: Successors) -> list[str]:
    """Return the activities that reach themselves: in a group of several, or linked to themselves."""
    members: list[str] = []
    for group in _GroupsThatReachEachOther(candidates, successors).groups:
        if len(group) > 1 or group[0] in successors[group[0]]:
            members.extend(group)
    return sorted(members)


class _GroupsThatReachEachOther:
    """The strongly connected components of a graph: the groups of activities that all reach each other.

    Tarjan's algorithm, with its own stack in place of recursion, so that a long chain does not exhaust Python's.
    Each activity gets a number when first met (``met``) and the smallest number it reaches back to
    (``reaches``). Where the two are equal, the walk came back to where the group began: the activities met since,
    still on ``open``, are the group.
    """

    def __init__(self, candidates: set[str], successors: Successors):
        self.candidates, self.successors = candidates, successors
        self.met: dict[str, int] = {}
        self.reaches: dict[str, int] = {}
        self.open: list[str] = []
        self.is_open: set[str] = set()
        self.groups: list[list[str]] = []
        for start in sorted(candidates):
            if start not in self.met:
                self._walk_from(start)

    def _walk_from(self, start: str) -> None:
        """Follow the links depth first, closing each group when its first activity is left."""
        path = [self._meet(start)]
        while path:
            code, links_left = path[-1]
            successor = self._next_not_met(code, links_left)
            if successor is not None:
                path.append(self._meet(successor))
                continue
            path.pop()
            if path:
                parent = path[-1][0]
                self.reaches[parent] = min(self.reaches[parent], self.reaches[code])
            if self.reaches[code] == self.met[code]:
                self.groups.append(self._close_group(code))

    def _meet(self, code: str) -> tuple[str, Iterator[str]]:
        """Give the activity its number and return it with its links left to follow."""
        self.met[code] = self.reaches[code] = len(self.met)
        self.open.append(code)
        self.is_open.add(code)
        return code, iter(self.successors[code])

    def _next_not_met(self, code: str, links_left: Iterable[str]) -> str | None:
        """Return the first successor not met yet; one met and still open is a way back, noted in ``reaches``."""
        for successor in links_left:
            if successor not in self.candidates:
                continue
            if successor not in self.met:
                return successor
            if successor in self.is_open:
                self.reaches[code] = min(self.reaches[code], self.met[successor])
        return None

    def _close_group(self, first: str) -> list[str]:
        """Take the activities met since ``first`` off the open ones: one group."""
        group: list[str] = []
        while first in self.is_open:
            member = self.open.pop()
            self.is_open.discard(member)
            group.append(member)
        return group
