"""PPC, Percent Plan Complete: the commitments of each week counted, one point per update.

Three percentages, each none (not 0) when nothing of its kind was committed:

- PPC Start = starts kept / starts committed;
- PPC Finish = finishes kept / finishes committed (Last Planner's PPC counts these only);
- PPC W/W-1 = (starts + finishes kept) / (starts + finishes committed).

Example: 1 start committed and kept, 2 finishes committed and 1 kept: 100 %, 50 % and 66.7 %.

A commitment of an activity deleted since is a change of scope, not a miss: it is left out.
"""

from __future__ import annotations

import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.task_filters import CodeFilter
from .commitments import committed
from .renumbering import renumbered_by_guid_or_task_id

RENUMBERED_SHOWN = 5
PPC_WEEK_DAYS = 7
PPC_COLUMNS = [
    "snapshot_idx",
    "week_start",
    "data_date",
    "finishes_committed",
    "finishes_kept",
    "starts_committed",
    "starts_kept",
    "committed",
    "kept",
    "ppc_start",
    "ppc_finish",
    "ppc_week",
    "note",
]


def ppc_series(
    store: SnapshotStore, include_overdue: bool = True, code_filter: CodeFilter | None = None
) -> pd.DataFrame:
    """Return one row per week W (update 1 onward): the counts and the three PPC of ``committed``.

    ``code_filter``: only the commitments of the tasks it holds in W-1's file, which made them.
    """
    rows = [_ppc_row(store, index, include_overdue, code_filter) for index in range(1, len(store))]
    return pd.DataFrame(rows, columns=PPC_COLUMNS)


def _ppc_row(store: SnapshotStore, index: int, include_overdue: bool, code_filter: CodeFilter | None) -> dict:
    """Return the point of the week that ends at update ``index``."""
    previous, current = store[index - 1], store[index]
    commitments = committed(previous, current, include_overdue)
    if code_filter is not None:
        commitments = code_filter.keep(commitments, previous)
    return {
        "snapshot_idx": index,
        "week_start": previous.data_date,
        "data_date": current.data_date,
        **ppc_counts(commitments),
        "note": _notes(previous, current),
    }


def ppc_counts(commitments: pd.DataFrame) -> dict:
    """Return the counts and the three PPC of rows of ``committed``, all of a week's or those of some tasks.

    A commitment of a task deleted since is a scope change, not a miss: it is left out.
    """
    held = commitments[commitments["in_update"]]
    finishes = held[held["commitment"] == "Finish"]
    starts = held[held["commitment"] == "Start"]
    finishes_kept, starts_kept, kept = kept_count(finishes), kept_count(starts), kept_count(held)
    return {
        "finishes_committed": len(finishes),
        "finishes_kept": finishes_kept,
        "starts_committed": len(starts),
        "starts_kept": starts_kept,
        "committed": len(held),
        "kept": kept,
        "ppc_start": percent_kept(starts_kept, len(starts)),
        "ppc_finish": percent_kept(finishes_kept, len(finishes)),
        "ppc_week": percent_kept(kept, len(held)),
    }


def ppc_of_week(ppc: pd.DataFrame, index: int) -> pd.Series:
    """Return the row of ``ppc_series`` for the week that ends at update ``index``."""
    return ppc.set_index("snapshot_idx").loc[index]


def kept_count(commitments: pd.DataFrame) -> int:
    """Return how many rows of ``committed`` or ``committed_milestones`` were kept."""
    return int(commitments["kept"].sum())


def percent_kept(kept: int, committed: int) -> float | None:
    """Return the percentage kept, None when nothing was committed."""
    return 100 * kept / committed if committed else None


# --- the notes of a point -----------------------------------------------------------------------------


def _notes(previous: Snapshot, current: Snapshot) -> str | None:
    """Return what the reader of a week's point must know, in one line; None when there is nothing."""
    found = [_gap_note(previous, current), _undated_note(previous), _renumbered_note(previous, current)]
    return "; ".join(note for note in found if note) or None


def _gap_note(previous: Snapshot, current: Snapshot) -> str | None:
    """Return the note of a week W without a data date, or of a pair more than a week apart.

    Further apart, an update is missing and the point holds the commitments of every week between the two data
    dates. Calendar days: Monday 08:00 to the next Monday 17:00 is one week.
    """
    if current.data_date is None:
        return "no status date in this update: its commitments cannot be read"
    if previous.data_date is None:
        return None
    days = (current.data_date.normalize() - previous.data_date.normalize()).days
    if days <= PPC_WEEK_DAYS:
        return None
    return f"{days} days since the previous update: this point covers more than one week"


def _undated_note(previous: Snapshot) -> str | None:
    """Return the note of a W-1 whose open tasks have no start nor finish at all, so nothing can be committed.

    No date means no actual, forecast nor planned one (the model's fallback). A few undated tasks among dated
    ones only drop out, unnoted.
    """
    work = previous.activities
    open_work = work[~work["is_milestone"] & ~work["is_loe"] & ~work["is_complete"]]
    if open_work.empty or open_work[["start", "finish"]].notna().any().any():
        return None
    return "no start or finish date on any open task of the previous update: nothing could be committed"


def _renumbered_note(previous: Snapshot, current: Snapshot) -> str | None:
    """Return the note that names the first Activity IDs changed since W-1, which the PPC reads as deleted."""
    pairs = renumbered_by_guid_or_task_id(previous, current)
    if pairs.empty:
        return None
    first_pairs = pairs.head(RENUMBERED_SHOWN).itertuples(index=False)
    shown = ", ".join(f"{old_code} → {new_code}" for old_code, new_code in first_pairs)
    more = f" and {len(pairs) - RENUMBERED_SHOWN} more" if len(pairs) > RENUMBERED_SHOWN else ""
    return f"{len(pairs)} Activity ID(s) changed since W-1, counted as deleted + new: {shown}{more}"
