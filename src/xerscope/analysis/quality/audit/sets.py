"""The three sets of one result: counted, checked but not counted, excluded.

An item is an activity (matched on its Activity ID), a relationship (both Activity IDs and the type) or a
resource assignment (``taskrsrc_id``).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot
from ...schedule.populations import ACTIVITY_COLS, LINK_COLS
from ..checks import CheckResult

LINK_KEY = ["pred_code", "succ_code", "type"]


@dataclass
class AuditSets:
    """The rows behind one result, split for the Audit page."""

    counted: pd.DataFrame  # rows of the numerator
    not_counted: pd.DataFrame  # checked rows outside the numerator
    excluded: pd.DataFrame | None  # rows of the file outside the checked set; None when not comparable
    counted_outside: int = 0  # numerator rows outside the checked set (BEI: early completions)
    subject: str = "activities"


def split(result: CheckResult, snapshot: Snapshot) -> AuditSets | None:
    """Return counted, checked but not counted, and excluded rows of one result; None without a checked set."""
    if result.checked is None:
        return None
    checked = result.checked
    counted = result.counted if result.counted is not None else result.flagged
    # an empty set may come without a column: the subject is read on the other one, and it has no key
    subject = _subject(checked) if not checked.empty else _subject(counted)
    checked_keys = item_keys(checked, subject) if not checked.empty else pd.Series(dtype=str)
    counted_keys = set(item_keys(counted, subject)) if not counted.empty else set()
    not_counted = checked[~checked_keys.isin(counted_keys)] if not checked.empty else checked
    excluded = _excluded_rows(snapshot, set(checked_keys), subject)
    # the flagged list keeps the columns the rule wrote; a counted set returned apart is cut to the standard ones
    return AuditSets(
        counted=_shown_columns(counted, subject) if result.counted is not None else counted.copy(),
        not_counted=_shown_columns(not_counted, subject),
        excluded=excluded,
        counted_outside=len(counted_keys - set(checked_keys)),
        subject=subject,
    )


def item_keys(rows: pd.DataFrame, subject: str) -> pd.Series:
    """Return what identifies each row: the Activity ID, both ends and type of a link, or the assignment."""
    if subject == "relationships":
        return rows[LINK_KEY].astype(str).agg("|".join, axis=1)
    if subject == "assignments":
        return rows["taskrsrc_id"].astype(str)
    return rows["task_code"].astype(str)


def _subject(rows: pd.DataFrame) -> str:
    """Return what the rows are, read on their columns."""
    if "taskrsrc_id" in rows.columns:
        return "assignments"
    return "relationships" if "pred_code" in rows.columns else "activities"


def _excluded_rows(snapshot: Snapshot, checked_keys: set[str], subject: str) -> pd.DataFrame | None:
    """Return the rows of the file the check left out; None for assignments, which the file is not compared on."""
    if subject == "relationships":
        file_rows = _relationships_with_names(snapshot)
    elif subject == "activities":
        file_rows = snapshot.activities
    else:
        return None
    left_out = file_rows[~item_keys(file_rows, subject).isin(checked_keys)]
    return _shown_columns(left_out, subject)


def _relationships_with_names(snapshot: Snapshot) -> pd.DataFrame:
    """Return the relationships of the file, each with the names of its two activities."""
    names = snapshot.activities.drop_duplicates("task_code").set_index("task_code")["task_name"]
    links = snapshot.relationships
    return links.assign(pred_name=links["pred_code"].map(names), succ_name=links["succ_code"].map(names))


def _shown_columns(rows: pd.DataFrame, subject: str) -> pd.DataFrame:
    """Return a set in the standard columns, as the flagged lists show it."""
    if subject == "assignments":
        return rows.copy()
    columns = LINK_COLS if subject == "relationships" else ACTIVITY_COLS
    return rows[[column for column in columns if column in rows.columns]].copy()


def counted_count(result: CheckResult, sets: AuditSets) -> int:
    """Return how many items the check counts: its numerator.

    For a check without one, the rows of the counted set.
    """
    return result.numerator if result.numerator is not None else len(sets.counted)
