"""The relationships of the Gantt: the links ``gantt_logic.js`` draws over the bars.

Encoding, P6's where P6 has one (Trace Logic: solid = driving, dashed = not driving):
- Amber: a link of the longest path. Grey: any other.
- Green: added since the update compared with. Violet: type or lag changed. Pink with a cross: deleted.
"""

from __future__ import annotations

import re

import pandas as pd

from .charts import SERIES

DRIVING, ON_PATH, P6_DRIVING = 1, 2, 4  # bits of a link's flags
# added is the theme's green and the longest path its amber; a type or lag changed is violet, per theme
LINK_COLOURS = {"deleted": SERIES[4], "changed": "light-dark(#7a4bc2, #c3a3ff)"}
_LINK = re.compile(r"(FS|SS|FF|SF)(?:([+-][\d.e+-]+)d)?")


def drawn_links(rows: list[dict], links: pd.DataFrame) -> list[list]:
    """Return the links between two activities of ``rows``, for the component.

    Each is ``[predecessor row id, successor row id, type, label, change, flags, notes]``. A pair tied twice
    (SS and FF) gives one line each. ``links``: ``analysis.updates.relationship_changes.RelationshipChanges.links``.
    """
    row_ids = {row["id"] for row in rows}
    drawn = []
    for link in links.itertuples():
        ends = [f"a:{link.pred_code}", f"a:{link.succ_code}"]
        if row_ids.issuperset(ends):
            drawn += [ends + line for line in _lines(link)]
    return drawn


def _flags(link, link_type: str) -> int:
    """Return the bits of one relationship of a pair.

    A deleted one drove in the update before, whose P6 dates are not read here. A relationship is of the
    longest path when its pair is and it drives.
    """
    driving_before, driving, p6_driving = link.by_type[link_type]
    if link.kind == "deleted":
        return DRIVING * bool(driving_before) + ON_PATH * bool(link.on_path)
    on_path = bool(link.on_path) and bool(driving)
    return DRIVING * bool(driving) + ON_PATH * on_path + P6_DRIVING * bool(p6_driving)


def _lines(link) -> list[list]:
    """Return ``[type, label, change, flags, notes]`` for each relationship of one pair."""
    change = link.kind
    labels = (link.after or link.before).split(", ")
    if change == "changed":  # the pair changed as a whole: said once, on its first line
        said = [f"{link.before} → {link.after}"] + [""] * (len(labels) - 1)
    else:
        said = labels
    lines = []
    for label, text in zip(labels, said, strict=True):
        notes = [] if change in ("", "deleted") else dcma_notes(label)
        lines.append([label[:2], text, change, _flags(link, label[:2]), notes])
    return lines


def dcma_notes(label: str) -> list[str]:
    """Return the DCMA 14-Point checks that look at the relationships of ``label`` ("FF+7d, SS").

    Leads (2), lags (3), relationship types other than FS (4).
    """
    notes = []
    for link_type, lag_d in _LINK.findall(label):
        if lag_d:
            notes.append("lead (DCMA-02)" if lag_d.startswith("-") else "lag (DCMA-03)")
        if link_type != "FS":
            notes.append(f"{link_type}, not FS (DCMA-04)")
    return list(dict.fromkeys(notes))


def mark_path(rows: list[dict], path: dict[str, str]) -> None:
    """Write on each activity row its place on the longest path.

    ``path`` (``RelationshipChanges.path``) gives each row ``path``, whether it is on it, and ``path_change``,
    "entered" or "left" since the update compared with, or "".
    """
    for row in rows:
        if row["kind"] != "task":
            continue
        place = path.get(row["code"], "")
        row["path"] = place in ("stayed", "entered")
        row["path_change"] = place if place in ("entered", "left") else ""
