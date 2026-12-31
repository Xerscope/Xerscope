"""The activities each item of a site export is about: same room, same lot, as P6 activity codes.

An item carries no Activity ID. Its candidates are the activities whose room code is the item's room
and whose lot code is the item's lot. One candidate is a link; several are all shown and none is
chosen; without any, the reason is given. A name is the P6 value of the same name, or the values the
user's table gives (``dalux.P6Names``), never a likeness: "CEA" and "CSA" are one letter apart.

These rules are the maintainer's (docs/adr/0036), no standard defines them. Nothing here changes a
value read from P6.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from ...dalux import P6Names, matching_text
from ...xer import Snapshot
from ..schedule.populations import without

LINKED, TO_CONFIRM, NOT_LINKED = "linked", "to confirm", "not linked"
SHARED_ROOM_NAME = "several rooms have this name"
NO_WORK = ("milestones", "loe")  # an item is about work done in a room, which these do not hold


@dataclass
class SiteLinks:
    """``rows``: one per item, in the items' order; ``warnings``: the lines of the table P6 has no value for.

    Columns of ``rows``: ``row``, ``number``, ``room`` and ``lot`` of the item, ``link`` (``LINKED``,
    ``TO_CONFIRM`` or ``NOT_LINKED``), ``reason``, ``activities`` (the candidates' Activity IDs, sorted).
    """

    rows: pd.DataFrame
    warnings: list[str]


def site_links(snapshot: Snapshot, items: pd.DataFrame, names: P6Names) -> SiteLinks:
    """Return the link of each of ``items`` (``DaluxExport.items``) to the activities of ``snapshot``.

    Milestones and level of effort are no candidates; finished activities are. ``ValueError`` when
    ``names`` gives no room code, or a code the update does not have.
    """
    if not names.room_code:
        raise ValueError("the column file names no activity code for the rooms ([p6] room_code)")
    work = set(without(snapshot.activities, snapshot.data_date, NO_WORK)["task_code"])
    warnings: list[str] = []
    rooms = _CodeReader(snapshot, names.room_code, names.rooms, warnings)
    lots = _CodeReader(snapshot, names.lot_code, names.lots, warnings) if names.lot_code else None
    if lots is None and items["lot"].ne("").any():
        warnings.append("no activity code for the lots ([p6] lot_code): items are found by their room alone")
    pairs = items[["room", "lot"]].drop_duplicates()
    found = {(room, lot): _link(room, lot, rooms, lots, work) for room, lot in pairs.itertuples(index=False)}
    rows = items[["row", "number", "room", "lot"]].reset_index(drop=True)
    links = [found[pair] for pair in zip(rows["room"], rows["lot"], strict=True)]
    for position, column in enumerate(("link", "reason", "activities")):
        rows[column] = pd.Series([link[position] for link in links], index=rows.index, dtype=object)
    return SiteLinks(rows, warnings)


class _CodeReader:
    """The activities under each value of one P6 activity code, found by the name of the value."""

    def __init__(self, snapshot: Snapshot, code: str, table: Mapping[str, tuple[str, ...]], warnings: list[str]):
        values = snapshot.code_values
        values_of_code = values[values["type_name"] == code]  # two types of one name are both read, as CodeFilter
        if values_of_code.empty:
            raise ValueError(f"{snapshot.source}: no activity code {code!r}; it has {sorted(set(values['type_name']))}")
        assigned = snapshot.task_codes[snapshot.task_codes["code_id"].isin(values_of_code["code_id"])]
        self.tasks_by_value = assigned.groupby("code_id")["task_code"].agg(set).to_dict()
        self.ids_by_value, self.ids_by_description = (
            values_of_code.groupby(values_of_code[column].map(matching_text))["code_id"].agg(set).to_dict()
            for column in ("value", "name")
        )
        self.children = values_of_code.groupby("parent_id")["code_id"].agg(set).to_dict()
        self.table = {matching_text(name): targets for name, targets in table.items()}
        for name, targets in table.items():
            unknown = [target for target in targets if not self._value_ids(target)]
            if unknown:
                warnings.append(f"{snapshot.source}: {name!r} stands for {unknown}, no value of {code!r}")

    def tasks(self, name: str) -> set[str] | None:
        """Return the activities ``name`` stands for, children of its values included; None if P6 has no such value."""
        value_ids: set[str] = set()
        for target in self.table.get(matching_text(name), (name,)):
            value_ids |= self._value_ids(target)
        if not value_ids:
            return None
        return self._tasks_under(value_ids)

    def namesakes(self, name: str) -> list[set[str]]:
        """Return the activities of each value ``name`` alone stands for.

        A value below another of them is counted with it. None for a name of the user's table, which says what
        it means.
        """
        if matching_text(name) in self.table:
            return []
        value_ids = self._value_ids(name)
        below = set().union(*(self._with_children({value_id}) - {value_id} for value_id in value_ids))
        return [self._tasks_under({value_id}) for value_id in value_ids - below]

    def _tasks_under(self, value_ids: set[str]) -> set[str]:
        """Return the activities of these values and of every value below them."""
        return set().union(*(self.tasks_by_value.get(value_id, set()) for value_id in self._with_children(value_ids)))

    def _value_ids(self, name: str) -> set[str]:
        """Return the values called ``name``, else those described as ``name``."""
        key = matching_text(name)
        return self.ids_by_value.get(key) or self.ids_by_description.get(key, set())

    def _with_children(self, value_ids: set[str]) -> set[str]:
        """Return ``value_ids`` and every value below them, level by level."""
        reached, level = set(value_ids), set(value_ids)
        while level:
            children = set().union(*(self.children.get(value_id, set()) for value_id in level))
            level = children - reached  # a file whose values loop ends here too
            reached |= level
        return reached


def _link(
    room: str, lot: str, rooms: _CodeReader, lots: _CodeReader | None, work: set[str]
) -> tuple[str, str, tuple[str, ...]]:
    """Return the link, its reason and the candidates of the items of one room and one lot."""
    if not room:
        return NOT_LINKED, "no room", ()
    in_room = rooms.tasks(room)
    if in_room is None:
        return NOT_LINKED, "room matches no P6 value", ()
    is_lot_read = lots is not None and lot != ""
    in_lot = lots.tasks(lot) if lots is not None and lot else in_room
    if in_lot is None:
        return NOT_LINKED, "lot matches no P6 value", ()
    candidates = tuple(sorted(in_room & in_lot & work))
    if not candidates:
        return NOT_LINKED, "no activity of this lot in the room" if is_lot_read else "no activity in the room", ()
    return _candidate_link(candidates, is_lot_read, rooms.namesakes(room))


def _candidate_link(
    candidates: tuple[str, ...], is_lot_read: bool, namesakes: list[set[str]]
) -> tuple[str, str, tuple[str, ...]]:
    """Return the link, its reason and ``candidates``, at least one.

    ``namesakes``: the rooms of the item's room name (``_CodeReader.namesakes``).
    """
    # a room of that name holds no candidate: the item may be about it
    is_room_shared = any(tasks.isdisjoint(candidates) for tasks in namesakes)
    link = LINKED if len(candidates) == 1 and not is_room_shared else TO_CONFIRM
    return link, _reason(len(candidates), is_lot_read, is_room_shared), candidates


def _reason(candidate_count: int, is_lot_read: bool, is_room_shared: bool) -> str:
    """Return what is to be said of a link.

    Several rooms of the name, several activities to choose from, a room read without its lot.
    """
    said = [SHARED_ROOM_NAME] if is_room_shared else []
    said += [f"{candidate_count} activities"] if candidate_count > 1 else []
    if not is_lot_read:
        said.append("by the room alone")
    return ", ".join(said)
