"""Longest path of each update and what entered or left it since the update before.

AACE RP 29R-03 (rev. April 25, 2011), MIP 3.3 and 3.4, minimum implementation protocols: "Use
both the longest path and the least float criteria to identify the controlling chain of
activities" (3.4.E.9) and "for each update, identify all changes made that extend, reduce, or
change the longest path" (SVP 2.3.B.6). The SCL Delay and Disruption Protocol, 2nd edition
(February 2017), 11.6(c), reads the same thing as the contemporaneous critical path of each time
slice.

The longest path of an update is the one P6 stored in the file (``TASK.driving_path_flag``, the
Longest Path column of P6), open work only: finished work is no longer driving anything. A file
without one flagged activity (never scheduled, or exported without the field) takes the
recalculated longest path (``analysis.schedule.cpm.schedule``), and ``source`` says which was read.

Between two updates an activity of the earlier path either stays, is finished (it left because it
was done), or is still open and no longer on the path: the path switched away from it, which is
what a reader of a delay looks for. An activity deleted since is counted apart.
"""

from __future__ import annotations

import pandas as pd

from ...store import SnapshotStore
from ...xer import Snapshot
from ..schedule.cpm import ScheduleError, schedule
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


def _path_flags(snapshot: Snapshot) -> tuple[pd.Series, str]:
    """Activity ID -> on the longest path, and where it was read (see the module docstring)."""
    stored = snapshot.by_code["on_longest_path"].astype(bool)
    if stored.any():
        return stored, P6_FLAG
    try:
        frame = schedule(snapshot).frame
    except ScheduleError:
        return stored, UNKNOWN
    return frame["longest_path"].astype(bool).reindex(stored.index, fill_value=False), RECALCULATED


def longest_path_funnel(snapshot: Snapshot) -> tuple[Funnel, str]:
    """Funnel of the longest path of ``snapshot``, step by step, and where the path was read.

    Every activity, less the completed ones, then those on the path: the steps and what each
    removed are the funnel's, as for the checks (``analysis.schedule.populations``).
    """
    flags, source = _path_flags(snapshot)
    funnel = activity_funnel(snapshot).exclude("complete", "AACE 29R-03")
    funnel.keep(f"on the longest path ({source})", "AACE 29R-03", lambda rows: rows["task_code"].map(flags))
    return funnel, source


def longest_path(snapshot: Snapshot) -> tuple[list[str], str]:
    """Open activities on the longest path of ``snapshot``, by Activity ID, and where they were read.

    ``P6_FLAG`` when the file flags at least one activity, else ``RECALCULATED``; ``UNKNOWN`` with
    no code when the file flags none and cannot be scheduled.
    """
    funnel, source = longest_path_funnel(snapshot)
    return sorted(set(funnel.rows["task_code"])), source


def driving_tasks(snapshot: Snapshot, is_p6_only: bool) -> tuple[list[str], str]:
    """Open activities that drive the project finish, by Activity ID, and where they were read.

    "Longest path defines the sequence of driving activities that determine the project end date" (Oracle, P6
    help, About Critical Path Activities); "the longest path is also referred to as the driving path"
    (GAO-16-89G, p. 78). ``is_p6_only``: those P6 flagged and no other, none (``UNKNOWN``) when it flagged
    none; otherwise ``longest_path``.
    """
    if is_p6_only and not snapshot.by_code["on_longest_path"].any():
        return [], UNKNOWN
    return longest_path(snapshot)


def is_on_longest_path(snapshot: Snapshot, task_codes: pd.Series) -> pd.Series:
    """Return, for each Activity ID of ``task_codes``, whether it is open and on the longest path of ``snapshot``."""
    return task_codes.isin(longest_path(snapshot)[0])


def due_soon(snapshot: Snapshot, days: int) -> pd.DataFrame:
    """Return starts and finishes forecast within ``days`` calendar days of the status date, overdue ones included.

    One row per start and per finish still open, by date: ``due_date``, ``due`` ("Start" or "Finish"), the
    task, ``on_longest_path``. Level of effort is left out: it follows other tasks.
    """
    columns = ["due_date", "due", "task_code", "task_name", "on_longest_path"]
    if snapshot.data_date is None:
        return pd.DataFrame(columns=columns)
    limit = snapshot.data_date + pd.Timedelta(days=days)
    work = snapshot.activities[~snapshot.activities["is_loe"].astype(bool)]
    starts = work[~work["is_started"].astype(bool) & (work["start"] <= limit)]
    finishes = work[~work["is_complete"].astype(bool) & (work["finish"] <= limit)]
    due = pd.concat(
        [
            starts.assign(due="Start", due_date=starts["start"]),
            finishes.assign(due="Finish", due_date=finishes["finish"]),
        ]
    )
    due["on_longest_path"] = is_on_longest_path(snapshot, due["task_code"])
    return due.sort_values(["due_date", "task_code"], kind="stable")[columns].reset_index(drop=True)


OPEN_TASK_COLUMNS = ["task_code", "task_name", "status", "start", "finish", "total_float_d"]


def open_path(snapshot: Snapshot) -> pd.DataFrame:
    """Return the open tasks of the longest path, by start."""
    work = snapshot.activities
    is_open = is_on_longest_path(snapshot, work["task_code"]) & ~work["is_complete"].astype(bool)
    return work[is_open].sort_values(["start", "finish", "task_code"], ignore_index=True)[OPEN_TASK_COLUMNS]


def next_lowest_float(snapshot: Snapshot, count: int) -> pd.DataFrame:
    """Return the ``count`` open tasks outside the longest path with the least total float.

    The next to drive the finish. Level of effort is left out, and a task without a float.
    """
    work = snapshot.activities
    is_out = ~is_on_longest_path(snapshot, work["task_code"]) & ~work["is_loe"].astype(bool)
    rows = work[is_out & ~work["is_complete"].astype(bool) & work["total_float_d"].notna()]
    return rows.sort_values(["total_float_d", "start", "task_code"], ignore_index=True)[OPEN_TASK_COLUMNS].head(count)


def _change_of(code: str, before: set[str], after: set[str], new: Snapshot) -> str:
    """Change of ``code``, on the path of one update at least, between the two updates."""
    if code in after:
        return STAYED if code in before else ENTERED
    if code not in new.by_code.index:
        return DELETED
    return FINISHED if bool(new.by_code.loc[code, "is_complete"]) else SWITCHED


def path_changes(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """One row per activity on the longest path of ``old`` or of ``new``: what happened to it.

    ``change`` (one of ``CHANGES``, the rows in that order), ``float_before_d`` (P6's total float in
    the earlier update), then the standard activity columns (``populations.ACTIVITY_COLS``) as the
    later update has them; a deleted activity shows the earlier update's, without a float after.
    """
    before, after = set(longest_path(old)[0]), set(longest_path(new)[0])
    on_either = before | after
    in_new = new.activities[new.activities["task_code"].isin(on_either)]
    deleted = old.activities[old.activities["task_code"].isin(on_either - set(in_new["task_code"]))]
    rows = pd.concat([in_new, deleted.assign(total_float_d=float("nan"))]).drop_duplicates("task_code")
    change = rows["task_code"].map(lambda code: _change_of(code, before, after, new))
    float_before_d = rows["task_code"].map(old.by_code["total_float_d"])
    changes = flagged_activities(rows, change=change, float_before_d=float_before_d)
    changes["change"] = pd.Categorical(changes["change"], CHANGES, ordered=True)
    leading = ["change", "task_code", "task_name", "wbs_code", "float_before_d", "total_float_d"]
    others = [column for column in changes.columns if column not in leading]
    return changes[leading + others].sort_values(["change", "task_code"], kind="stable").reset_index(drop=True)


def change_counts(changes: pd.DataFrame) -> dict[str, int]:
    """Rows of ``path_changes`` counted per kind of change, every kind present (0 when none)."""
    counted = changes["change"].value_counts()
    return {change: int(counted.get(change, 0)) for change in CHANGES}


def with_drags(changes: pd.DataFrame, drags_wd: dict[str, float]) -> pd.DataFrame:
    """Return the rows of ``path_changes`` with ``drag_wd``, the critical path drag of each task, largest first.

    ``drags_wd``: Activity ID -> working days (``finish_levers.critical_path_drags_wd``). A task it does not hold is
    blank, not 0, and comes last. Equal rows keep their order.
    """
    drags = changes["task_code"].map(drags_wd).astype(float)
    rows = changes.copy()
    rows.insert(rows.columns.get_loc("wbs_code"), "drag_wd", drags)
    return rows.sort_values("drag_wd", ascending=False, na_position="last", kind="stable", ignore_index=True)


def _stability(counts: dict[str, int]) -> float | None:
    """Share of the earlier path's still-open activities that stayed on the path.

    ``stayed / (stayed + switched)``: finished and deleted work is left out, it could not stay.
    None when the earlier path had no activity still open.
    """
    could_stay = counts[STAYED] + counts[SWITCHED]
    return counts[STAYED] / could_stay if could_stay else None


def path_commitments(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Rows of ``progress.committed`` for the week, made on the longest path of ``old``.

    The rows and columns of ``committed``, for the activities on the path of the update that made
    the commitment and still in ``new`` (a deleted activity is a scope change, not a miss, as on
    the PPC page). PPC counts every commitment alike; these are the ones a miss of which moves the
    finish. Hamzeh and Emdanat ("Last Planner System: the need for new metrics", IGLC) note that
    PPC does not account for the criticality of a task; restricting it to the longest path is
    xerscope's reading, not a published metric.
    """
    commitments = committed(old, new)
    on_path = is_on_longest_path(old, commitments["task_code"])
    return commitments[on_path & commitments["in_update"]].reset_index(drop=True)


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


def path_churn(store: SnapshotStore) -> pd.DataFrame:
    """One row per update after the first: its longest path against the one before.

    ``on_path`` the open activities on the path, then how many stayed, entered, were finished,
    are still open but left the path (``left_open``) or were deleted, and ``stability``; then
    the week's PPC over every commitment (``ppc_week``, as the PPC page) and over the commitments
    made on the earlier update's path (``path_committed``, ``path_kept``, ``ppc_path``).
    ``path_source`` is where the later update's path was read; a week between a P6 path and a recalculated one
    compares two definitions and says so (``P6 longest path / recalculated``).
    """
    rows = []
    for index in range(1, len(store)):
        old, new = store[index - 1], store[index]
        counts = change_counts(path_changes(old, new))
        old_source, new_source = longest_path(old)[1], longest_path(new)[1]
        rows.append(
            {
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
            }
        )
    return pd.DataFrame(rows, columns=CHURN_COLUMNS)
