"""The sets of every check in one table, one row per item: the export of the audit."""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ..checks import CheckResult
from .sets import AuditSets, split

SET_NAMES = ("counted", "checked", "excluded")  # the Counted / Checked, not counted / Excluded tabs
FRONT = ["check_id", "set", "note"]
PREFIXED_FIELDS = ["wbs_code", "status", "start", "finish", "total_float_d"]  # of a relationship's two activities


def sets_long(results: list[CheckResult], snapshot: Snapshot) -> pd.DataFrame:
    """Return the sets of every result as one table: ``check_id``, ``set``, ``note``, then the item's fields.

    The rows are those ``split`` returns, the ones the Audit page shows. A relationship also carries
    ``PREFIXED_FIELDS`` of its two activities as ``pred_*`` and ``succ_*``. A check with no row to list
    (a test, or nothing in any set) has one row with its note and an empty ``set``.
    """
    if not results:
        return pd.DataFrame(columns=FRONT)
    activities = snapshot.activities.drop_duplicates("task_code").set_index("task_code")
    parts = [_check_rows(result, snapshot, activities) for result in results]
    table = pd.concat(parts, ignore_index=True)
    return _front_columns_first(table)


def _check_rows(result: CheckResult, snapshot: Snapshot, activities: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of one check in ``sets_long``."""
    sets_rows = _listed_rows(split(result, snapshot), activities)
    rows = pd.concat(sets_rows, ignore_index=True) if sets_rows else pd.DataFrame({"set": [""]})
    return rows.assign(note=result.note_with_baseline, check_id=result.metric.id)


def _listed_rows(sets: AuditSets | None, activities: pd.DataFrame) -> list[pd.DataFrame]:
    """Return the sets of one result that hold a row, each with its name in ``set``."""
    if sets is None:
        return []
    named = zip(SET_NAMES, (sets.counted, sets.not_counted, sets.excluded), strict=True)
    filled = [(name, rows) for name, rows in named if rows is not None and not rows.empty]
    if sets.subject == "relationships":
        filled = [(name, _with_ends(links, activities)) for name, links in filled]
    return [rows.assign(set=name) for name, rows in filled]


def _with_ends(links: pd.DataFrame, activities: pd.DataFrame) -> pd.DataFrame:
    """Return ``links`` with the fields of the predecessor and the successor activity."""
    with_fields = links.copy()
    for end in ("pred", "succ"):
        for field in PREFIXED_FIELDS:
            with_fields[f"{end}_{field}"] = _field_of_end(with_fields[f"{end}_code"], activities, field)
    return with_fields


def _field_of_end(codes: pd.Series, activities: pd.DataFrame, field: str) -> pd.Series | None:
    """Return one field of the activities named by ``codes``, None when the file does not have it."""
    return codes.map(activities[field]) if field in activities.columns else None


def _front_columns_first(table: pd.DataFrame) -> pd.DataFrame:
    """Return the table with ``FRONT`` first, the item's fields after."""
    return table[FRONT + [column for column in table.columns if column not in FRONT]]


def by_check(table: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Return ``sets_long`` cut into one table per check, without the columns that check never fills."""
    groups = table.groupby("check_id", sort=False)
    filled = {check_id: rows.dropna(axis=1, how="all") for check_id, rows in groups}
    return {check_id: _front_columns_first(rows) for check_id, rows in filled.items()}
