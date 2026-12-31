"""The activities and relationships the checks list, together: the audit trail behind the scores."""

from __future__ import annotations

import pandas as pd

from .result import CheckResult

TRAIL_FRONT = ["check_id", "check", "check_status"]


def flagged_trail(results: list[CheckResult]) -> pd.DataFrame:
    """Return every item listed by every check, one after the other in the order of ``results``.

    Each row names its check (``TRAIL_FRONT``, first) and, last, the baseline it was read on
    (``note``). Empty, without columns, when no check lists anything.
    """
    lists = [_trail_rows(result) for result in results if not result.flagged.empty]
    if not lists:
        return pd.DataFrame()
    trail = pd.concat(lists, ignore_index=True)
    between = [column for column in trail.columns if column not in (*TRAIL_FRONT, "note")]
    last = [column for column in ("note",) if column in trail.columns]
    return trail[TRAIL_FRONT + between + last]


def _trail_rows(result: CheckResult) -> pd.DataFrame:
    """Return the list of one check, each row naming the check."""
    items = with_baseline_note(result.flagged, result)
    return items.assign(check_id=result.metric.id, check=result.metric.name, check_status=result.status)


def with_baseline_note(items: pd.DataFrame, result: CheckResult) -> pd.DataFrame:
    """Return ``items``, a list of ``result``, with a ``note`` naming the baseline it was computed on.

    As ``note_with_baseline`` words it, after a note the list already has; unchanged for a check that reads none.
    """
    if not result.baseline:
        return items
    named = f"baseline: {result.baseline}"
    if "note" not in items.columns:
        return items.assign(note=named)
    notes = [f"{note} · {named}" if note else named for note in items["note"].fillna("")]
    return items.assign(note=notes)


def flagged_codes(flagged: pd.DataFrame) -> list[str]:
    """Return the Activity IDs a check's list names, once each: its tasks, or both ends of its links.

    An end outside the file ("[ext]…") is not an activity of this schedule.
    """
    codes: list[str] = []
    for column in ("task_code", "pred_code", "succ_code"):
        if column in flagged.columns:
            codes += _codes_in_file(flagged[column])
    return list(dict.fromkeys(codes))


def _codes_in_file(column: pd.Series) -> list[str]:
    """Return the Activity IDs of a column of a list, ends outside the file left out."""
    return [str(code) for code in column.dropna() if not str(code).startswith("[ext]")]
