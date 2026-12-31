"""What a check asks of relationships: which links count, which ones drive, lags, out-of-sequence progress."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

# A link drives the successor's start through FS / SS, and the predecessor's finish through FS / FF.
DRIVING_TYPES = {"succ_code": ("FS", "SS"), "pred_code": ("FS", "FF")}


def links_between(relationships: pd.DataFrame, successors: pd.DataFrame, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the relationships into one of ``successors`` whose predecessor is in ``tasks``.

    Both tables are indexed by Activity ID.
    """
    is_into_successors = relationships["succ_code"].isin(successors.index)
    is_from_tasks = relationships["pred_code"].isin(tasks.index)
    return relationships[is_into_successors & is_from_tasks]


def has_driving_predecessor(codes: pd.Series, relationships: pd.DataFrame) -> pd.Series:
    """Return True where the activity is the successor of an FS or SS relationship: something holds its start."""
    return codes.isin(_driving_at(relationships, "succ_code"))


def has_driving_successor(codes: pd.Series, relationships: pd.DataFrame) -> pd.Series:
    """Return True where the activity is the predecessor of an FS or FF relationship: its finish holds something."""
    return codes.isin(_driving_at(relationships, "pred_code"))


def _driving_at(relationships: pd.DataFrame, end: str) -> pd.Series:
    """Return the Activity IDs at one ``end`` of the relationships whose type drives that end."""
    is_driving = relationships["type"].isin(DRIVING_TYPES[end])
    return relationships.loc[is_driving, end]


def lag_flagged(relationships: pd.DataFrame, compare: Callable, limit: float, column: str = "lag_hr") -> pd.DataFrame:
    """Return the relationships whose lag (blank = 0) satisfies ``compare(lag, limit)``."""
    lags = relationships[column].fillna(0)
    return relationships[compare(lags, limit)]


def predecessors_ahead(links: pd.DataFrame, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return P6's out-of-sequence links: those whose predecessor is not where the link type asks it to be.

    ``links``: the relationships into started successors; the caller selects them. At the status date an
    FS predecessor must be complete and an SS predecessor started. Calibrated on a P6 Check Schedule
    report, which lists no FF or SF link, nor an SS link whose predecessor has started. ``tasks`` is
    indexed by Activity ID.
    """
    if links.empty:
        return links
    is_predecessor_complete = links["pred_code"].map(tasks["is_complete"]).astype(bool)
    is_predecessor_started = links["pred_code"].map(tasks["is_started"]).astype(bool)
    is_unfinished_before_finish_to_start = (links["type"] == "FS") & ~is_predecessor_complete
    is_unstarted_before_start_to_start = (links["type"] == "SS") & ~is_predecessor_started
    return links[is_unfinished_before_finish_to_start | is_unstarted_before_start_to_start]
