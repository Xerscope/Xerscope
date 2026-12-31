"""Which activities drive the project finish in each update, and what entered or left that path since the last one.

Example: the path of last week's update is A, B, C. This week A is still on it, B is finished, C is still open but no
longer on the path, and N is on it. So A stayed, B left because it was done, the path switched away from C (what a
reader of a delay looks for) and picked up N. Stability is stayed / (stayed + switched) = 1 / (1 + 1) = 0.5: B is left
out, finished work could not stay. An activity deleted since is counted apart.

The longest path of an update is the one P6 stored in the file (``TASK.driving_path_flag``, the Longest Path column of
P6), open work only: finished work is no longer driving anything. A file without one flagged activity (never
scheduled, or exported without the field) takes the recalculated longest path (``cpm.schedule``), and ``source`` says
which was read.

Read in this order: the path of one update (``longest_path``), the changes between two (``path_changes``), the weeks
of a series (``path_churn``, ``path_commitments``), then the lists read off one update (``open_path`` and after).
The method is AACE RP 29R-03's, "identify all changes made that extend, reduce, or change the longest path"; sources
and definitions are in docs/formulas.md, "5.2 Longest path of each update".
"""

from __future__ import annotations

import pandas as pd

from ...store import SnapshotStore
from ...xer import Snapshot
from ..schedule.cpm import LATE_CONSTRAINTS, MANDATORY, ScheduleError, schedule
from ..schedule.populations import Funnel, activity_funnel, flagged_activities
from .progress import committed, kept_count, percent_kept

P6_FLAG = "P6 longest path"
RECALCULATED = "recalculated"
UNKNOWN = "none"

STAYED = "stayed"
ENTERED = "entered"
FINISHED = "left: finished"
SWITCHED = "left: still open"
DELETED = "left: deleted"
# the order a reader wants: what the path switched away from and what it picked up come first
CHANGES = [SWITCHED, ENTERED, FINISHED, DELETED, STAYED]
MOVE_COLUMNS = ["stayed", "entered", "left_finished", "left_open", "left_deleted"]
CHURN_COLUMNS = [
    "data_date",
    "path_source",
    "on_path",
    "stayed",
    "entered",
    "left_finished",
    "left_open",
    "left_deleted",
    "stability",
    "ppc_week",
    "path_committed",
    "path_kept",
    "ppc_path",
]


OPEN_TASK_COLUMNS = ["task_code", "task_name", "status", "start", "finish", "total_float_d"]


# --- the longest path of one update -----------------------------------------------------------------------


def longest_path(snapshot: Snapshot) -> tuple[list[str], str]:
    """Open activities on the longest path of ``snapshot``, by Activity ID, and where they were read.

    ``P6_FLAG`` when the file flags at least one activity, else ``RECALCULATED``; ``UNKNOWN`` with
    no code when the file flags none and cannot be scheduled.
    """
    funnel, source = longest_path_funnel(snapshot)
    return sorted(set(funnel.rows["task_code"])), source


def longest_path_funnel(snapshot: Snapshot) -> tuple[Funnel, str]:
    """Funnel of the longest path of ``snapshot``, step by step, and where the path was read.

    Every activity, less the completed ones, then those on the path: the steps and what each
    removed are the funnel's, as for the checks (``analysis.schedule.populations``).
    """
    flags, source = _path_flags(snapshot)
    funnel = activity_funnel(snapshot).exclude("complete", "AACE 29R-03")
    funnel.keep(f"on the longest path ({source})", "AACE 29R-03", lambda rows: rows["task_code"].map(flags))
    return funnel, source


def _path_flags(snapshot: Snapshot) -> tuple[pd.Series, str]:
    """Activity ID -> on the longest path, and where it was read (see the module docstring)."""
    stored = snapshot.by_code["on_longest_path"].astype(bool)
    if stored.any():
        return stored, P6_FLAG
    try:
        recalculated = schedule(snapshot).frame
    except ScheduleError:
        return stored, UNKNOWN
    flags = recalculated["longest_path"].astype(bool)
    return flags.reindex(stored.index, fill_value=False), RECALCULATED


def driving_tasks(snapshot: Snapshot, is_p6_only: bool) -> tuple[list[str], str]:
    """Open activities that drive the project finish, by Activity ID, and where they were read.

    The longest path is the driving path (docs/formulas.md, "5.2 Longest path of each update"). ``is_p6_only``:
    those P6 flagged and no other, none (``UNKNOWN``) when it flagged none; otherwise ``longest_path``.
    """
    if is_p6_only and not snapshot.by_code["on_longest_path"].any():
        return [], UNKNOWN
    return longest_path(snapshot)


def is_on_longest_path(snapshot: Snapshot, task_codes: pd.Series) -> pd.Series:
    """Return, for each Activity ID of ``task_codes``, whether it is open and on the longest path of ``snapshot``."""
    return task_codes.isin(longest_path(snapshot)[0])


# --- what changed between two updates ---------------------------------------------------------------------


def path_changes(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """One row per activity on the longest path of ``old`` or of ``new``: what happened to it.

    ``change`` (one of ``CHANGES``, the rows in that order), ``float_before_d`` (P6's total float in
    the earlier update), then the standard activity columns (``populations.ACTIVITY_COLS``) as the
    later update has them; a deleted activity shows the earlier update's, without a float after.
    No row when either path is unknown: an unknown path is not an empty one.
    """
    (before_codes, before_source), (after_codes, after_source) = longest_path(old), longest_path(new)
    before, after = set(before_codes), set(after_codes)
    on_either = set() if UNKNOWN in (before_source, after_source) else before | after
    rows = _activity_rows(old, new, on_either)
    change = rows["task_code"].map(lambda code: _change_of(code, before, after, new))
    float_before_d = rows["task_code"].map(old.by_code["total_float_d"])
    changes = flagged_activities(rows, change=change, float_before_d=float_before_d)
    return _in_reading_order(changes)


def _activity_rows(old: Snapshot, new: Snapshot, task_codes: set[str]) -> pd.DataFrame:
    """Return one row per Activity ID, as ``new`` has it; from ``old``, without a float, when deleted since."""
    in_new = new.activities[new.activities["task_code"].isin(task_codes)]
    deleted_codes = task_codes - set(in_new["task_code"])
    deleted = old.activities[old.activities["task_code"].isin(deleted_codes)]
    deleted = deleted.assign(total_float_d=float("nan"))
    rows = pd.concat([in_new, deleted])
    return rows.drop_duplicates("task_code")


def _change_of(code: str, before: set[str], after: set[str], new: Snapshot) -> str:
    """Change of ``code``, on the path of one update at least, between the two updates."""
    if code in after:
        return STAYED if code in before else ENTERED
    if code not in new.by_code.index:
        return DELETED
    return FINISHED if bool(new.by_code.loc[code, "is_complete"]) else SWITCHED


def _in_reading_order(changes: pd.DataFrame) -> pd.DataFrame:
    """Return the rows by change then Activity ID, the columns a reader compares first."""
    changes["change"] = pd.Categorical(changes["change"], CHANGES, ordered=True)
    leading = ["change", "task_code", "task_name", "wbs_code", "float_before_d", "total_float_d"]
    others = [column for column in changes.columns if column not in leading]
    ordered = changes[leading + others].sort_values(["change", "task_code"], kind="stable")
    return ordered.reset_index(drop=True)


def change_counts(changes: pd.DataFrame) -> dict[str, int]:
    """Rows of ``path_changes`` counted per kind of change, every kind present (0 when none)."""
    counted = changes["change"].value_counts()
    return {change: int(counted.get(change, 0)) for change in CHANGES}


def unknown_path_words(old: Snapshot, new: Snapshot) -> str:
    """Return why the longest paths of the two updates cannot be compared, "" when both are known."""
    unknown = [name for name, snapshot in (("earlier", old), ("later", new)) if longest_path(snapshot)[1] == UNKNOWN]
    if not unknown:
        return ""
    return (
        f"The longest path of the {' and the '.join(unknown)} update is unknown: its file flags no activity "
        "and cannot be scheduled. No change of the path is read."
    )


# --- week by week over a series ---------------------------------------------------------------------------


def path_churn(store: SnapshotStore) -> pd.DataFrame:
    """One row per update after the first: its longest path against the one before, and the week's PPC.

    The moves of the path and its ``stability``, then PPC over every commitment and over those made on the earlier
    path. A week between a P6 path and a recalculated one compares two definitions, and ``path_source`` names
    both. Where a path is unknown, what cannot be read without it is blank. Each column is defined in
    docs/formulas.md, "5.2 Longest path of each update".
    """
    rows = [_churn_row(store[index - 1], store[index]) for index in range(1, len(store))]
    churn = pd.DataFrame(rows, columns=CHURN_COLUMNS)
    count_columns = ["on_path", *MOVE_COLUMNS, "path_committed", "path_kept"]
    return churn.astype(dict.fromkeys(count_columns, "Int64"))


def _churn_row(old: Snapshot, new: Snapshot) -> dict:
    """Return the row of ``path_churn`` for the week between two updates."""
    counts = change_counts(path_changes(old, new))
    old_source, new_source = longest_path(old)[1], longest_path(new)[1]
    return {
        "data_date": new.data_date,
        "path_source": new_source if old_source == new_source else f"{old_source} / {new_source}",
        "on_path": counts[STAYED] + counts[ENTERED],
        "stayed": counts[STAYED],
        "entered": counts[ENTERED],
        "left_finished": counts[FINISHED],
        "left_open": counts[SWITCHED],
        "left_deleted": counts[DELETED],
        "stability": _stability(counts),
        **_commitment_counts(old, new),
        **_unread_counts(old, new),
    }


def _stability(counts: dict[str, int]) -> float | None:
    """Share of the earlier path's still-open activities that stayed on the path.

    ``stayed / (stayed + switched)``: finished and deleted work is left out, it could not stay.
    None when the earlier path had no activity still open.
    """
    could_stay = counts[STAYED] + counts[SWITCHED]
    return counts[STAYED] / could_stay if could_stay else None


def _commitment_counts(old: Snapshot, new: Snapshot) -> dict:
    """PPC of the week over every commitment and over those on the longest path of ``old``."""
    commitments = committed(old, new)
    commitments = commitments[commitments["in_update"]]
    on_path = path_commitments(old, new)
    return {
        "ppc_week": percent_kept(kept_count(commitments), len(commitments)),
        "path_committed": len(on_path),
        "path_kept": kept_count(on_path),
        "ppc_path": percent_kept(kept_count(on_path), len(on_path)),
    }


def path_commitments(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Rows of ``progress.committed`` for the week, made on the longest path of ``old`` and still in ``new``.

    A deleted activity is a scope change, not a miss, as on the PPC page. PPC counts every commitment alike; these
    are the ones a miss of which can move the finish. Restricting PPC to the longest path is xerscope's reading
    (docs/formulas.md, "5.2 Longest path of each update").
    """
    commitments = committed(old, new)
    on_path = is_on_longest_path(old, commitments["task_code"])
    return commitments[on_path & commitments["in_update"]].reset_index(drop=True)


def _unread_counts(old: Snapshot, new: Snapshot) -> dict:
    """Return the columns of ``path_churn`` to leave blank because a path of the two updates is unknown."""
    (_, old_source), (codes, new_source) = longest_path(old), longest_path(new)
    if UNKNOWN not in (old_source, new_source):
        return {}
    blank = dict.fromkeys([*MOVE_COLUMNS, "stability"])
    blank["on_path"] = None if new_source == UNKNOWN else len(codes)
    if old_source == UNKNOWN:
        blank |= dict.fromkeys(["path_committed", "path_kept", "ppc_path"])
    return blank


# --- lists read off one update ----------------------------------------------------------------------------


def open_path(snapshot: Snapshot) -> pd.DataFrame:
    """Return the open tasks of the longest path, by start."""
    work = snapshot.activities
    is_open = is_on_longest_path(snapshot, work["task_code"]) & ~work["is_complete"].astype(bool)
    return work[is_open].sort_values(["start", "finish", "task_code"], ignore_index=True)[OPEN_TASK_COLUMNS]


def next_lowest_float(snapshot: Snapshot, count: int) -> pd.DataFrame:
    """Return the ``count`` open tasks outside the longest path with the least total float.

    Total float runs to the nearest date to hold (the finish or a constraint), so these are not by themselves
    the next to drive the finish, and no float path is followed. Level of effort is left out, and a task without
    a float.
    """
    work = snapshot.activities
    is_off_path = ~is_on_longest_path(snapshot, work["task_code"]) & ~work["is_loe"].astype(bool)
    rows = work[is_off_path & ~work["is_complete"].astype(bool) & work["total_float_d"].notna()]
    least_float_first = rows.sort_values(["total_float_d", "start", "task_code"], ignore_index=True)
    return least_float_first[OPEN_TASK_COLUMNS].head(count)


def due_soon(snapshot: Snapshot, days: int) -> pd.DataFrame:
    """Return starts and finishes forecast within ``days`` calendar days of the status date, overdue ones included.

    One row per start and per finish still open, by date: ``due_date``, ``due`` ("Start" or "Finish"), the
    task, ``on_longest_path``. Level of effort is left out: it follows other tasks.
    """
    columns = ["due_date", "due", "task_code", "task_name", "on_longest_path"]
    if snapshot.data_date is None:
        return pd.DataFrame(columns=columns)
    due = _open_dates_up_to(snapshot, snapshot.data_date + pd.Timedelta(days=days))
    due["on_longest_path"] = is_on_longest_path(snapshot, due["task_code"])
    by_date = due.sort_values(["due_date", "task_code"], kind="stable")
    return by_date[columns].reset_index(drop=True)


def _open_dates_up_to(snapshot: Snapshot, limit: pd.Timestamp) -> pd.DataFrame:
    """Return one row per start not yet made and per finish not yet reached that falls on or before ``limit``."""
    work = snapshot.activities[~snapshot.activities["is_loe"].astype(bool)]
    starts = work[~work["is_started"].astype(bool) & (work["start"] <= limit)]
    finishes = work[~work["is_complete"].astype(bool) & (work["finish"] <= limit)]
    due_starts = starts.assign(due="Start", due_date=starts["start"])
    due_finishes = finishes.assign(due="Finish", due_date=finishes["finish"])
    return pd.concat([due_starts, due_finishes])


def dates_missed_off_path(snapshot: Snapshot) -> pd.DataFrame:
    """Return the open tasks outside the longest path that miss an imposed date, least float first.

    A task misses one when its total float is negative and its own start or finish, as P6 stored it, is after
    the date of its own constraint (On, On or Before, Mandatory; primary or secondary): negative float alone
    may come from a date set further on. The start of a started task is history. Level of effort is left out.
    No row when the longest path is unknown.
    """
    path_codes, source = longest_path(snapshot)
    work = snapshot.activities
    is_past_first = _is_past_own_constraint(work, "cstr_type", "cstr_date")
    is_past_second = _is_past_own_constraint(work, "cstr_type2", "cstr_date2")
    is_open = ~work["is_complete"].astype(bool) & ~work["is_loe"].astype(bool)
    is_off_path = is_open & ~work["task_code"].isin(path_codes)
    is_missed = (is_past_first | is_past_second) & (work["total_float_d"] < 0)
    rows = work[is_missed & is_off_path & (source != UNKNOWN)]
    return rows.sort_values(["total_float_d", "task_code"])[["task_code", "task_name", "total_float_d"]]


def _is_past_own_constraint(work: pd.DataFrame, type_column: str, date_column: str) -> pd.Series:
    """Tell, task by task, whether it is later than the date one of its constraints says to be done by."""
    held_end = work[type_column].map(LATE_CONSTRAINTS | MANDATORY)  # "start" or "finish", blank for the others
    is_start_late = (held_end == "start") & ~work["is_started"].astype(bool) & (work["start"] > work[date_column])
    is_finish_late = (held_end == "finish") & (work["finish"] > work[date_column])
    return is_start_late | is_finish_late
