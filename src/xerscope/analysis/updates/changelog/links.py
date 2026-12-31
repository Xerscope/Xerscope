"""Relationships added, deleted or changed, read pair of activities by pair.

Two activities may be tied more than once (SS and FF), so what is compared is the set of relationships of each
(predecessor, successor) pair, each known by its type and its lag in hours, which is what P6 stores. The lag in days
is for display only, since it depends on the predecessor's calendar.

Example. A to B is "FS" in W-1 and "FS+2d" in W: "lag changed". C to D goes from "FS" to "FF, SS": "type changed".
"""

from __future__ import annotations

from typing import NamedTuple

import pandas as pd

from ....xer import Snapshot
from .rows import Change


class Link(NamedTuple):
    """One relationship of a pair of activities."""

    relationship_type: str
    lag_hr: float
    lag_d: float


PairedLinks = dict[tuple[str, str], set[Link]]  # (predecessor, successor) -> its links


class PairLinks(NamedTuple):
    """The links of a (predecessor, successor) pair in two updates, as the changelog writes them.

    ``before`` and ``after``: "FS, SS+2d", "" when the update has none. ``change``: the changelog's word
    (added, deleted, type changed, lag changed), or "".
    """

    pred_code: str
    succ_code: str
    before: str
    after: str
    change: str


def link_rows(old: Snapshot, new: Snapshot) -> list[Change]:
    """Return one Relationships row per pair whose links changed, listed under the successor."""
    pairs = pairs_compared(links_by_pair(old.relationships), links_by_pair(new.relationships))
    return [
        Change(
            "Relationships",
            pair.change,
            pair.succ_code,
            f"{pair.pred_code} → {pair.succ_code}",
            pair.before,
            pair.after,
        )
        for pair in pairs
        if pair.change
    ]


def links_compared(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return one row (``PairLinks``) per pair of activities linked in either update."""
    pairs = pairs_compared(links_by_pair(old.relationships), links_by_pair(new.relationships))
    return pd.DataFrame(pairs, columns=list(PairLinks._fields))


def pairs_compared(old_links: PairedLinks, new_links: PairedLinks) -> list[PairLinks]:
    """Return every pair linked before or after, in order, with what changed in its links."""
    rows = []
    for pair in sorted(old_links.keys() | new_links.keys()):
        before, after = old_links.get(pair, set()), new_links.get(pair, set())
        change = _what_changed(before, after)
        rows.append(PairLinks(*pair, _links_label(before), _links_label(after), change))
    return rows


def links_by_pair(relationships: pd.DataFrame) -> PairedLinks:
    """Return the links of each (predecessor, successor) pair of a relationship table."""
    pairs: PairedLinks = {}
    # by column, not itertuples: Trace Logic calls this per task and per update, on a few rows each time
    columns = [relationships[column] for column in ("pred_code", "succ_code", "type", "lag_hr", "lag_d")]
    for predecessor, successor, link_type, lag_hr, lag_d in zip(*columns, strict=True):
        link = Link(link_type, round(float(lag_hr or 0), 2), round(float(lag_d or 0), 2))
        pairs.setdefault((predecessor, successor), set()).add(link)
    return pairs


def _links_label(links: set[Link]) -> str:
    """Return the links of a pair as the log writes them: "FS, SS+2d"."""
    return ", ".join(_link_label(link) for link in sorted(links))


def _link_label(link: Link) -> str:
    """Return the type of a link, followed by its lag in days when it has one."""
    return f"{link.relationship_type}{link.lag_d:+g}d" if link.lag_hr else link.relationship_type


def _what_changed(before: set[Link], after: set[Link]) -> str:
    """Return the changelog's word for a pair's links: added, deleted, type changed, lag changed, or ""."""
    if not after:
        return "deleted"
    if not before:
        return "added"
    if _types_and_lags(before) == _types_and_lags(after):
        return ""
    has_same_types = {link.relationship_type for link in before} == {link.relationship_type for link in after}
    return "lag changed" if has_same_types else "type changed"


def _types_and_lags(links: set[Link]) -> set[tuple[str, float]]:
    """Return what identifies the links of a pair: each one's type and lag in hours, not in days."""
    return {(link.relationship_type, link.lag_hr) for link in links}
