"""Week-over-week progress: milestone trend (MTA), PPC and the progress delta.

MTA: for each milestone, its forecast date in every update. Plotted against the update
date, a flat line is a stable forecast, a rising one a slipping milestone; a completed
milestone drops out of the updates whose data date is after its actual date: there it only
repeats that date below the diagonal (`plotted_trend`).

PPC (Percent Plan Complete): the commitments the W-1 update made for the week, kept in the
W update. A start commitment is an activity not started in W-1 whose W-1 start is before W's
data date, kept when W gives it an actual start on or before that data date; a finish
commitment is an activity not complete in W-1 whose W-1 finish is on or before W's data
date, kept when its actual finish is too. A start planned at W's data date belongs to the
next week. PPC Start = starts kept / starts committed; PPC Finish = finishes kept /
finishes committed (Last Planner's PPC counts these only); PPC W/W-1 = (starts + finishes
kept) / (starts + finishes committed). No commitment: none, not 0. In a file P6 has
recalculated no forecast falls before its own data date, so these are the dates of the
week [W-1, W]; an unscheduled file with stale forecasts also counts its overdue work,
which was due and is not done.

Progress delta ("actual W - actual W-1"): per activity, % complete and earned hours
gained during the week (budget hours of week W x change in % complete), rolled up by WBS.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ...store import SnapshotStore
from ...xer import Snapshot
from ..schedule.baseline import RENUMBERED_COLUMNS, Baseline
from ..schedule.baseline import renumbered as renumbered_by_guid
from ..schedule.ev_techniques import performance_pct
from ..schedule.task_filters import CodeFilter

# --- milestone trend -----------------------------------------------------------------------


def codes_to_follow(tasks: pd.DataFrame, at_most: int) -> list[str]:
    """Return the Task IDs of ``tasks`` whose trend is worth a line: the milestones first, then the latest finishes."""
    rows = tasks.sort_values(["is_milestone", "finish"], ascending=[False, False], kind="stable")
    return rows["task_code"].head(at_most).tolist()


def milestone_codes(store: SnapshotStore, open_only: bool = False) -> list[str]:
    """Milestones present in any update, ordered by their latest forecast.

    `open_only` keeps those in the latest update and not complete there (a deleted milestone
    is not open).
    """
    history = store.history
    milestones = history[history["is_milestone"]].sort_values("snapshot_idx").groupby("task_code").last()
    if open_only:
        in_latest = milestones.index.isin(store.latest.by_code.index)
        milestones = milestones[in_latest & ~milestones["is_complete"].astype(bool)]
    return milestones.sort_values("finish").index.tolist()


def milestone_trend(store: SnapshotStore, codes: list[str] | None = None) -> pd.DataFrame:
    history = store.history
    codes = milestone_codes(store) if codes is None else codes
    milestones = history[history["task_code"].isin(codes)].copy()
    # a start milestone's date is its start; anything else is tracked on its finish
    milestones["forecast"] = np.where(milestones["is_start_milestone"], milestones["start"], milestones["finish"])
    milestones["forecast"] = pd.to_datetime(milestones["forecast"])
    columns = ["snapshot_idx", "data_date", "task_code", "task_name", "forecast", "is_complete", "is_milestone"]
    return milestones[columns].sort_values(["task_code", "snapshot_idx"]).reset_index(drop=True)


def baseline_date_and_gap(
    snapshot: Snapshot, task_code: str, forecast: pd.Timestamp, baseline: Baseline
) -> tuple[pd.Timestamp | None, float | None]:
    """Return the date ``baseline`` gives a milestone and the working days ``forecast`` is from it, late negative.

    On the milestone's own calendar in ``snapshot``; a start milestone is read on its start. None for a
    milestone the baseline does not hold or dates nowhere, and no gap without a forecast.
    """
    task = snapshot.by_code.loc[task_code]
    end = "start" if task["is_start_milestone"] else "finish"
    planned = baseline.frame[f"bl_{end}"].get(task_code)
    if pd.isna(planned):
        return None, None
    if pd.isna(forecast):
        return planned, None
    late_wd = snapshot.activity_working_days(task["clndr_id"], planned, forecast)
    return planned, round(0.0 - late_wd, 1)  # 0.0 - x: a milestone on its date never reads -0.0


def milestones_against_baseline(
    slips: pd.DataFrame, snapshot: Snapshot, baseline: Baseline | None, before: Baseline | None
) -> pd.DataFrame:
    """Return ``slips`` (``milestone_slips``) with each milestone's date in the baseline of ``snapshot``.

    ``bl_date`` and ``baseline_wd``: that date and the working days the latest forecast is from it, late
    negative. ``plan_before_wd``: the same against ``before``, the plan in force before (``evm.plan_before``):
    what a plan made again took out of the first is the difference of the two. Columns without a plan to read
    are not added; a milestone deleted since has no gap.
    """
    read = slips.copy()
    if baseline is not None:
        in_force = _dates_and_gaps(slips, snapshot, baseline)
        read["bl_date"], read["baseline_wd"] = in_force["planned"], in_force["gap_wd"]
    if before is not None:
        read["plan_before_wd"] = _dates_and_gaps(slips, snapshot, before)["gap_wd"]
    return read


def _dates_and_gaps(slips: pd.DataFrame, snapshot: Snapshot, plan: Baseline) -> pd.DataFrame:
    """Return ``baseline_date_and_gap`` of each milestone of ``slips`` on ``plan``; blank for one deleted since."""
    found = [
        baseline_date_and_gap(snapshot, code, forecast, plan) if code in snapshot.by_code.index else (None, None)
        for code, forecast in zip(slips["task_code"], slips["latest_forecast"], strict=True)
    ]
    table = pd.DataFrame(found, columns=["planned", "gap_wd"], index=slips.index)
    return table.assign(planned=pd.to_datetime(table["planned"]), gap_wd=table["gap_wd"].astype(float))


def plotted_trend(trend: pd.DataFrame) -> pd.DataFrame:
    """MTA chart rows: an update hides a milestone complete before its data date.

    Such a point only repeats the actual date below the diagonal: its forecast is blanked
    (NaT), the row kept, so the line breaks there instead of joining across the update.
    Every other update keeps the milestone: open, reopened, or complete on a date not
    before the data date (P6 would flag that actual as invalid; shown so it can be seen).
    Slippage (`milestone_slips`) still reads the full trend.
    """
    gone = trend["is_complete"].astype(bool) & (trend["forecast"] < trend["data_date"])
    return trend.assign(forecast=trend["forecast"].mask(gone))


def milestone_slips(trend: pd.DataFrame, store: SnapshotStore) -> pd.DataFrame:
    """First vs latest forecast per milestone, in working days of its own calendar (latest update):
    first forecast minus latest, so a milestone that went later reads negative (``slip_wd``, and
    ``last_week_wd`` for the move in the last update).

    ``deleted``: not in the latest update (the changelog's Scope / deleted); its last move is
    blank, the latest update having none for it."""
    latest = store.latest
    calendar_ids = latest.by_code["clndr_id"]
    by_milestone = trend.groupby("task_code")
    slips = pd.DataFrame(
        {
            "task_name": by_milestone["task_name"].last(),
            "first_forecast": by_milestone["forecast"].first(),
            # the latest update's own forecast, missing included: not an earlier one carried over
            "latest_forecast": by_milestone["forecast"].last(skipna=False),
            "complete": by_milestone["is_complete"].last(),
            "updates": by_milestone.size(),
        }
    )
    slips["deleted"] = ~slips.index.isin(latest.by_code.index)
    # 0.0 - x, not -x: a milestone that did not move stays 0.0 and never reads -0.0
    slips["slip_wd"] = [
        0.0 - round(latest.activity_working_days(calendar_ids.get(code), first, latest_forecast), 1)
        for code, first, latest_forecast in zip(
            slips.index, slips["first_forecast"], slips["latest_forecast"], strict=True
        )
    ]
    # the forecast one update before the latest (the first of each milestone's last two)
    last_two = trend.sort_values("snapshot_idx").groupby("task_code").tail(2).groupby("task_code")["forecast"]
    previous_forecast = last_two.first(skipna=False)
    slips["last_week_wd"] = [
        0.0
        - round(
            latest.activity_working_days(
                calendar_ids.get(code), previous_forecast[code], slips.loc[code, "latest_forecast"]
            ),
            1,
        )
        if code in previous_forecast.index
        else 0.0
        for code in slips.index
    ]
    slips["last_week_wd"] = slips["last_week_wd"].mask(slips["deleted"])
    return slips.reset_index().sort_values("latest_forecast")


# --- PPC --------------------------------------------------------------------------------------


def committed(previous: Snapshot, current: Snapshot, include_overdue: bool = True) -> pd.DataFrame:
    """W-1's commitments for the week to W's data date, one row each, with their outcome in W.

    Committed: not started in W-1 and its start before W's data date, or not complete and its
    finish on or before it (`_due`). Kept: W's actual start (finish) on or before W's data date; an
    actual after it (P6 flags it as invalid progress) is a miss, and so is a started /
    complete status without the actual date. An actual entered late (before W-1's data date
    although W-1 showed the activity not started) still keeps it. An activity due to start
    and finish within the week is two commitments. Milestones (`committed_milestones`) and
    level of effort are left out: a milestone repeats its predecessor's date, so it would add
    a commitment the week the predecessor ends. ``include_overdue=False`` leaves out the
    work already late at W-1's data date: it is not this week's commitment.
    Without a W data date nothing is due: no commitment (`ppc_series` notes it)."""
    return _committed_from(previous, None if include_overdue else previous.data_date, current)


def _committed_from(plan: Snapshot, opens: pd.Timestamp | None, current: Snapshot) -> pd.DataFrame:
    """Return the commitments ``plan`` holds for the week from ``opens`` (None: the late ones too) to W's data date."""
    work = plan.activities
    work = work[~work["is_milestone"] & ~work["is_loe"]]
    finishes, starts = _due(work, opens, current.data_date)
    return _commitments(finishes, starts, current)


def is_missed(commitments: pd.DataFrame) -> pd.Series:
    """Say which rows of `committed` were missed: a task deleted since is a scope change, not a miss."""
    return commitments["in_update"].astype(bool) & ~commitments["kept"].astype(bool)


def missed_first(commitments: pd.DataFrame, current: Snapshot) -> pd.DataFrame:
    """Return the rows of `committed` with the total float of their task in ``current``, the missed ones first.

    ``total_float_d``: P6's Total Float in W, the update that judges the commitment, in days of the task's own
    calendar; blank when the task is complete or deleted, or when the file holds none. After the missed come the
    deleted, then the kept; within each the lowest float first, blank last, then the Activity ID.
    """
    rows = commitments.assign(
        total_float_d=commitments["task_code"].map(current.by_code["total_float_d"]),
        is_missed=is_missed(commitments),
    )
    order = ["is_missed", "kept", "total_float_d", "task_code"]
    return rows.sort_values(order, ascending=[False, True, True, True], kind="stable").drop(columns="is_missed")


def not_completed(commitments: pd.DataFrame, current: Snapshot) -> pd.DataFrame:
    """Return the missed rows of `missed_first`, in their order, with their slip and their % complete in ``current``.

    ``commitment_slip_wd``: working days of the task's own calendar between the date W-1 forecast and
    ``forecast_now``, negative when later. ``forecast_now`` is the actual date once W reports one: for a
    miss, a date after W's data date.
    """
    missed = commitments[is_missed(commitments)]
    calendars = missed["task_code"].map(current.by_code["clndr_id"])
    return missed.assign(
        commitment_slip_wd=current.working_days(calendars, missed["forecast_now"], missed["planned_date"]),
        pct_complete=missed["task_code"].map(current.by_code["pct_complete"]),
    )


def missed_float_reading(commitments: pd.DataFrame) -> str:
    """Say how many finishes and starts were missed, and name the tasks of those with a total float of 0 or less.

    ``commitments``: rows of `missed_first`, whose order the names keep; none when W-1 forecast no task for the week,
    milestones and level of effort apart.
    """
    if commitments.empty:
        return "No task was forecast to start or finish this week, milestones and level of effort apart."
    missed = commitments[is_missed(commitments)]
    if missed.empty:
        return "No commitment missed."
    counted = "1 commitment missed" if len(missed) == 1 else f"{len(missed)} commitments missed"
    return f"{counted} ({_finishes_and_starts(missed)}); {_without_float_left(missed)}."


def _finishes_and_starts(missed: pd.DataFrame) -> str:
    """Say how many of the ``missed`` are finishes and how many are starts; a kind without any is left out."""
    finishes = int((missed["commitment"] == "Finish").sum())
    starts = len(missed) - finishes
    counts = []
    if finishes:
        counts.append("1 finish" if finishes == 1 else f"{finishes} finishes")
    if starts:
        counts.append("1 start" if starts == 1 else f"{starts} starts")
    return ", ".join(counts)


def _without_float_left(missed: pd.DataFrame) -> str:
    """Say how many of the ``missed`` have a total float of 0 or less, and their tasks; a blank float is not 0."""
    if missed["total_float_d"].isna().all():
        return "none has a total float to read"
    late = missed[missed["total_float_d"] <= 0]
    if late.empty:
        return "none has a total float of 0 or less"
    have = "has" if len(late) == 1 else "have"
    return f"{len(late)} {have} a total float of 0 or less: {_tasks_with_float(late)}"


TASKS_NAMED = 5  # in the sentence; the table under it holds them all


def _tasks_with_float(commitments: pd.DataFrame) -> str:
    """Name each task once with its total float, the first ``TASKS_NAMED``, then how many tasks are left."""
    tasks = commitments.drop_duplicates("task_code")
    # + 0.0: a float just under 0 rounds to -0.0, which would read "-0 wd"
    named = [
        f"{task.task_code} ({round(task.total_float_d, 1) + 0.0:g} wd)" for task in tasks.head(TASKS_NAMED).itertuples()
    ]
    left = len(tasks) - len(named)
    if left == 0:
        return ", ".join(named)
    return f"{', '.join(named)} and {left} more {'task' if left == 1 else 'tasks'}"


def missed_commitments(store: SnapshotStore) -> pd.DataFrame:
    """Return the commitments missed over the updates of ``store``, one row per task and end.

    ``times_missed``: weeks it was announced and did not take place; ``first_planned``: the date first
    announced; ``forecast_now``: its date in the last update. A task since deleted is left out.
    """
    weeks = [committed(store[index - 1], store[index]) for index in range(1, len(store))]
    rows = pd.concat(weeks, ignore_index=True)
    missed = rows[~rows["kept"].astype(bool) & rows["task_code"].isin(store.latest.by_code.index)]
    by_end = missed.groupby(["task_code", "commitment"], sort=False)
    found = by_end.agg(
        task_name=("task_name", "last"), times_missed=("kept", "size"), first_planned=("planned_date", "first")
    ).reset_index()
    now = store.latest.by_code
    dates = {"Start": now["start"], "Finish": now["finish"]}
    found["forecast_now"] = [
        dates[end].get(code) for code, end in zip(found["task_code"], found["commitment"], strict=True)
    ]
    found = found.sort_values(["times_missed", "first_planned"], ascending=[False, True], ignore_index=True)
    return found[["task_code", "task_name", "commitment", "times_missed", "first_planned", "forecast_now"]]


def past_late_dates(old: Snapshot, new: Snapshot) -> pd.DataFrame:
    """Return the starts and finishes the plan of ``old`` could not let pass ``new``'s status date, still open.

    ``late_date``: P6's stored late start or late finish in ``old``, on or before the status date of ``new``.
    ``due``: "Start" or "Finish"; ``forecast_now``: its date in ``new``. Level of effort is left out.
    """
    rows = []
    work = old.activities[~old.activities["is_loe"].astype(bool) & old.activities["task_code"].isin(new.by_code.index)]
    ends = (("Start", "late_start_date", "is_started", "start"), ("Finish", "late_end_date", "is_complete", "finish"))
    for due, late, done, date in ends:
        now = new.by_code.loc[work["task_code"]]
        is_open = ~work[done].astype(bool).to_numpy() & ~now[done].astype(bool).to_numpy()
        passed = work[is_open & (work[late] <= new.data_date).to_numpy()]
        forecast = passed["task_code"].map(new.by_code[date])
        rows.append(passed[["task_code", "task_name"]].assign(due=due, late_date=passed[late], forecast_now=forecast))
    return pd.concat(rows).sort_values(["late_date", "task_code"], kind="stable", ignore_index=True)


def committed_milestones(previous: Snapshot, current: Snapshot, include_overdue: bool = True) -> pd.DataFrame:
    """Milestone commitments, read as `committed` reads tasks, listed apart and out of the PPC
    counts: a start milestone commits its start, a finish milestone its finish."""
    work = previous.activities
    work = work[work["is_milestone"]]
    finishes, starts = _due(work, None if include_overdue else previous.data_date, current.data_date)
    return _commitments(finishes[~finishes["is_start_milestone"]], starts[starts["is_start_milestone"]], current)


def _due(
    work: pd.DataFrame, opens: pd.Timestamp | None, closes: pd.Timestamp | None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the rows of ``work`` due to finish, and due to start, in the week between two data dates.

    A date equal to a data date is in one week only: a finish in the week that data date closes
    (opens < finish <= closes), a start in the week it opens (opens <= start < closes).
    ``opens`` None: no lower limit, the work already late is due too. ``closes`` None: nothing is due.
    """
    if closes is None:
        return work.iloc[0:0], work.iloc[0:0]
    finishes = work[~work["is_complete"] & (work["finish"] <= closes)]
    starts = work[~work["is_started"] & (work["start"] < closes)]
    if opens is not None:
        finishes = finishes[finishes["finish"] > opens]
        starts = starts[starts["start"] >= opens]
    return finishes, starts


def _commitments(finishes: pd.DataFrame, starts: pd.DataFrame, current: Snapshot) -> pd.DataFrame:
    due, now = current.data_date, current.by_code
    return pd.concat(
        [
            _outcome(finishes, now, due, "Finish", date="finish", actual="act_end_date", done="is_complete"),
            _outcome(starts, now, due, "Start", date="start", actual="act_start_date", done="is_started"),
        ],
        ignore_index=True,
    )


def _outcome(
    plan: pd.DataFrame, now: pd.DataFrame, due: pd.Timestamp | None, commitment: str, date: str, actual: str, done: str
) -> pd.DataFrame:
    codes = plan["task_code"]
    actual_now = codes.map(now[actual])
    on_time = actual_now.notna() & (actual_now <= due) if due is not None else False
    return pd.DataFrame(
        {
            "task_code": codes,
            "task_name": plan["task_name"],
            "wbs_code": plan["wbs_code"],
            "commitment": commitment,
            "planned_date": plan[date],
            "in_update": codes.isin(now.index),
            "kept": codes.map(now[done]).fillna(False).astype(bool) & on_time,
            "actual_date": actual_now,
            "forecast_now": codes.map(now[date]),
            "status_now": codes.map(now["status"]).fillna("deleted"),
        }
    )


def unplanned_work(previous: Snapshot, current: Snapshot) -> pd.DataFrame:
    """Tasks new in W (Activity ID absent from W-1) with an actual start on or before W's data
    date: work done that W-1 did not plan, out of the PPC counts. Milestones and level of effort
    left out, as in `committed`; a started status without the actual date is not evidence of
    work, as for a commitment."""
    work = current.activities
    work = work[~work["is_milestone"] & ~work["is_loe"] & ~work["task_code"].isin(previous.by_code.index)]
    columns = ["task_code", "task_name", "wbs_code", "status", "act_start_date", "act_end_date"]
    if current.data_date is None:
        return work.loc[[], columns]
    return work.loc[work["act_start_date"] <= current.data_date, columns].reset_index(drop=True)


def renumbered(previous: Snapshot, current: Snapshot) -> pd.DataFrame:
    """Activities whose Activity ID changed between W-1 and W (``old_code``, ``new_code``): the
    old ID gone from W, the new one absent from W-1, and the two linked by their GUID
    (`baseline.renumbered`, the link the baseline uses) or by P6's ``task_id``. xerscope's
    identity is the Activity ID, so PPC reads such an activity as deleted (its commitments
    leave the counts) and created (new in W); this list lets the page warn about it.
    ``task_id`` is P6's internal key: it links exports of one database only."""
    before = previous.activities[["task_id", "task_code"]].drop_duplicates("task_id")
    after = current.activities[["task_id", "task_code"]].drop_duplicates("task_id")
    pairs = before.merge(after, on="task_id", suffixes=("_before", "_now"))
    by_task_id = pairs[
        (pairs["task_code_before"] != pairs["task_code_now"])
        & ~pairs["task_code_before"].isin(after["task_code"])
        & ~pairs["task_code_now"].isin(before["task_code"])
    ].rename(columns={"task_code_before": "old_code", "task_code_now": "new_code"})
    by_guid = renumbered_by_guid(previous, current)
    found = pd.concat([by_guid, by_task_id[RENUMBERED_COLUMNS]], ignore_index=True)
    return found.drop_duplicates().sort_values("old_code").reset_index(drop=True)


RENUMBERED_SHOWN = 5


def _renumbered_note(previous: Snapshot, current: Snapshot) -> str | None:
    pairs = renumbered(previous, current)
    if pairs.empty:
        return None
    shown = ", ".join(f"{a} → {b}" for a, b in pairs.head(RENUMBERED_SHOWN).itertuples(index=False))
    more = f" and {len(pairs) - RENUMBERED_SHOWN} more" if len(pairs) > RENUMBERED_SHOWN else ""
    return f"{len(pairs)} Activity ID(s) changed since W-1, counted as deleted + new: {shown}{more}"


PPC_WEEK_DAYS = 7


def _gap_note(previous: Snapshot, current: Snapshot) -> str | None:
    """Note for a pair more than a week apart: an update is missing, so the point holds the
    commitments of every week between the two data dates. Calendar days: Monday 08:00 to the
    next Monday 17:00 is one week. A W without a data date has no commitment: noted too."""
    if current.data_date is None:
        return "no status date in this update: its commitments cannot be read"
    if previous.data_date is None:
        return None
    days = (current.data_date.normalize() - previous.data_date.normalize()).days
    if days <= PPC_WEEK_DAYS:
        return None
    return f"{days} days since the previous update: this point covers more than one week"


def _undated_note(previous: Snapshot) -> str | None:
    """Note for a W-1 whose open tasks have no start nor finish at all (actual, forecast, then
    planned: the model's fallback), so no commitment can be read. A few undated tasks among
    dated ones only drop out, unnoted."""
    work = previous.activities
    open_work = work[~work["is_milestone"] & ~work["is_loe"] & ~work["is_complete"]]
    if open_work.empty or open_work[["start", "finish"]].notna().any().any():
        return None
    return "no start or finish date on any open task of the previous update: nothing could be committed"


def _notes(previous: Snapshot, current: Snapshot) -> str | None:
    notes = [
        n for n in (_gap_note(previous, current), _undated_note(previous), _renumbered_note(previous, current)) if n
    ]
    return "; ".join(notes) or None


def ppc_counts(commitments: pd.DataFrame) -> dict:
    """Return the counts and the three PPC of the rows of `committed`, all of a week's or those of some tasks.

    A commitment of a task deleted since is a scope change, not a miss: it is left out.
    """
    held = commitments[commitments["in_update"]]
    finishes, starts = held[held["commitment"] == "Finish"], held[held["commitment"] == "Start"]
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


def ppc_series(
    store: SnapshotStore, include_overdue: bool = True, code_filter: CodeFilter | None = None
) -> pd.DataFrame:
    """One row per week W (update 1 onward): the counts and the three PPC of `committed`.

    ``code_filter``: only the commitments of the tasks it holds in W-1's file, which made them."""
    rows = []
    for index in range(1, len(store)):
        commitments = committed(store[index - 1], store[index], include_overdue)
        if code_filter is not None:
            commitments = code_filter.keep(commitments, store[index - 1])
        rows.append(
            {
                "snapshot_idx": index,
                "week_start": store[index - 1].data_date,
                "data_date": store[index].data_date,
                **ppc_counts(commitments),
                "note": _notes(store[index - 1], store[index]),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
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
        ],
    )


LOOKAHEAD_HORIZONS = (
    1,
    2,
    4,
    8,
)  # updates before the plan of the week: Hamzeh et al. 2012 measure 2, Ballard & Tommelein 2016 1


def planned_for_week(store: SnapshotStore, index: int, horizon: int, include_overdue: bool) -> pd.DataFrame:
    """Return the plan of the update ``horizon`` updates before W-1 for the week to W (``store[index]``):
    its commitments due by W's data date, read as `committed` reads W-1's, with their outcome in W.
    With ``include_overdue`` False, only those of the week that W-1's data date opens. At horizon
    0 this is `committed` (W-1, W)."""
    opens = None if include_overdue else store[index - 1].data_date
    return _committed_from(store[index - 1 - horizon], opens, store[index])


def _lookahead_row(store: SnapshotStore, index: int, horizon: int, include_overdue: bool, code_filter) -> dict:
    """TA and TMR of the week to ``store[index]`` against the plan ``horizon`` updates before W-1
    (Hamzeh, Ballard & Tommelein 2012, figure 5): TA = commitments of the weekly work plan the earlier
    plan held / commitments of the weekly work plan; TMR = commitments of the earlier plan kept in W
    / commitments of the earlier plan. Deleted activities are left out of both, as `ppc_series` does."""
    week_plan = planned_for_week(store, index, 0, include_overdue)
    lookahead = planned_for_week(store, index, horizon, include_overdue)
    if code_filter is not None:
        week_plan = code_filter.keep(week_plan, store[index - 1])
        lookahead = code_filter.keep(lookahead, store[index - 1 - horizon])
    week_plan, lookahead = week_plan[week_plan["in_update"]], lookahead[lookahead["in_update"]]
    keys = ["task_code", "commitment"]
    anticipated = week_plan.merge(lookahead[keys], on=keys, how="inner")
    return {
        "snapshot_idx": index,
        "week_start": store[index - 1].data_date,
        "data_date": store[index].data_date,
        "horizon": horizon,
        "lookahead_date": store[index - 1 - horizon].data_date,
        "wwp": len(week_plan),
        "anticipated": len(anticipated),
        "ta_pct": percent_kept(len(anticipated), len(week_plan)),
        "lookahead": len(lookahead),
        "lookahead_kept": kept_count(lookahead),
        "tmr_pct": percent_kept(kept_count(lookahead), len(lookahead)),
        "ppc_week": percent_kept(kept_count(week_plan), len(week_plan)),
    }


LOOKAHEAD_COLUMNS = [
    "snapshot_idx", "week_start", "data_date", "horizon", "lookahead_date", "wwp", "anticipated", "ta_pct",
    "lookahead", "lookahead_kept", "tmr_pct", "ppc_week",
]  # fmt: skip


def lookahead_series(
    store: SnapshotStore,
    horizons: tuple[int, ...] = LOOKAHEAD_HORIZONS,
    include_overdue: bool = True,
    code_filter: CodeFilter | None = None,
) -> pd.DataFrame:
    """One row per week W (update 1 onward) and per horizon the series reaches: Tasks Anticipated and
    Tasks Made Ready (Hamzeh, Ballard & Tommelein 2012, "Rethinking Lookahead Planning to Optimize
    Construction Workflow", Lean Construction Journal, figure 5; first proposed by Ballard 1997).

    A horizon is a number of updates before the plan of the week (W-1): weeks when the updates are
    weekly, ``lookahead_date`` says which plan was read. The sources measure one week (Ballard &
    Tommelein 2016) and two (Hamzeh et al. 2012); beyond, the reading is this project's. A commitment
    (Start or Finish of a task) is the unit, as in `ppc_series`; the sources count tasks.
    ``include_overdue``, ``code_filter``: as `ppc_series`."""
    rows = [
        _lookahead_row(store, index, horizon, include_overdue, code_filter)
        for index in range(1, len(store))
        for horizon in horizons
        if index - 1 - horizon >= 0
    ]
    return pd.DataFrame(rows, columns=LOOKAHEAD_COLUMNS)


def lookahead_of_week(series: pd.DataFrame, index: int) -> pd.DataFrame:
    """Rows of `lookahead_series` for the week that ends at update ``index``, one per horizon."""
    return series[series["snapshot_idx"] == index].reset_index(drop=True)


def ppc_of_week(ppc: pd.DataFrame, index: int) -> pd.Series:
    """Row of `ppc_series` for the week that ends at update ``index``."""
    return ppc.set_index("snapshot_idx").loc[index]


def kept_count(commitments: pd.DataFrame) -> int:
    """How many rows of `committed` or `committed_milestones` were kept."""
    return int(commitments["kept"].sum())


def percent_kept(kept: int, committed: int) -> float | None:
    """Percent kept, None when nothing was committed."""
    return 100 * kept / committed if committed else None


# --- start and finish variances against earlier updates ----------------------------------------

VARIANCE_COLUMNS = ["start_var_w1", "finish_var_w1", "start_var_w2", "finish_var_w2"]


def date_variances(store: SnapshotStore, index: int) -> pd.DataFrame:
    """Per activity of update ``index`` (W): its start and finish against update W-1 and W-2.

    ``<end>_var_w<k> = working_days(date in W, date in W-k)``, i.e. reference − current, on the
    activity's calendar in W: negative = later than the reference (late), positive = earlier.
    Dates are P6's Start / Finish (actual, else forecast). Blank, not 0, when either date is
    missing: no such update, the activity not in it, or no date. A start milestone has only
    the start columns, a finish milestone only the finish ones. Level of effort has no row: its
    dates follow the activities it spans, so its variance repeats theirs.
    """
    current = store[index]
    now = current.by_code
    now = now[~now["is_loe"]]
    out = now[["task_name", "wbs_code", "status", "start", "finish"]].copy()
    for back in (1, 2):
        reference = store[index - back].by_code if index >= back else None
        for end in ("start", "finish"):
            column = f"{end}_var_w{back}"
            if reference is None:
                out[column] = np.nan
            else:
                then = reference[end].reindex(now.index)
                out[column] = current.working_days(now["clndr_id"], now[end], then)
    finish_milestone = now["is_milestone"] & ~now["is_start_milestone"]
    out.loc[now["is_start_milestone"], ["finish_var_w1", "finish_var_w2"]] = np.nan
    out.loc[finish_milestone, ["start_var_w1", "start_var_w2"]] = np.nan
    return out.reset_index()


def moved_variances(variances: pd.DataFrame) -> pd.DataFrame:
    """Rows of `date_variances` with a date that moved: one of the four variances is not 0. A
    blank variance (no reference date) is not a move."""
    moved = (variances[VARIANCE_COLUMNS].fillna(0) != 0).any(axis=1)
    return variances[moved]


# --- progress delta --------------------------------------------------------------------------


def progress_delta(previous: Snapshot, current: Snapshot, baseline=None) -> pd.DataFrame:
    """Per activity: % complete W-1, W, change; earned labour hours this week.

    With a ``baseline``, earned hours are the week's EV gain, as on the Earned value page:
    BL hours x change in Performance % Complete (WBS EV technique), so the weekly figures
    add up to EV. Without, budget hours of W (of W-1 for an activity deleted in W) x change
    in % complete. A baseline without labour hours (``bac_hours`` 0) weighs nothing: read as no
    baseline.
    """
    before = previous.by_code
    after = current.by_code
    columns = ["task_name", "wbs_code", "wbs_l1", "status", "labor_budget_hr", "labor_actual_hr"]
    # every activity of either update: one deleted since W-1 gives its earned hours back,
    # so the week's figures still add up to the change in EV
    codes = after.index.union(before.index, sort=False)
    delta = after[columns].reindex(codes)
    deleted = ~codes.isin(after.index)
    if deleted.any():
        delta.loc[deleted, columns] = before.loc[codes[deleted], columns].to_numpy()
        delta.loc[deleted, "status"] = "deleted"
    delta["pct_prev"] = before["pct_complete"].reindex(codes).fillna(0.0)
    delta["pct_now"] = after["pct_complete"].reindex(codes).fillna(0.0)
    delta["pct_delta"] = (delta["pct_now"] - delta["pct_prev"]).round(2)
    if baseline is None or baseline.bac_hours <= 0:
        delta["earned_hr_week"] = delta["labor_budget_hr"] * delta["pct_delta"] / 100
    else:
        baseline_hours = baseline.frame["ev_labor_hr"].reindex(codes).fillna(0.0)
        performance_now = performance_pct(current)["perf_pct"].reindex(codes).fillna(0.0)
        performance_before = performance_pct(previous)["perf_pct"].reindex(codes).fillna(0.0)
        delta["labor_budget_hr"] = baseline_hours  # the weights EV uses
        delta["earned_hr_week"] = baseline_hours * (performance_now - performance_before) / 100
    actual_now = after["labor_actual_hr"].reindex(codes).fillna(0.0)
    delta["actual_hr_week"] = actual_now - before["labor_actual_hr"].reindex(codes).fillna(0.0)
    delta["new"] = ~codes.isin(before.index)
    delta["deleted"] = deleted
    return delta.reset_index()


def progress_of_code(
    delta: pd.DataFrame, code_filter: CodeFilter, previous: Snapshot, current: Snapshot
) -> pd.DataFrame:
    """Rows of `progress_delta` of the tasks ``code_filter`` holds: in W's file, in W-1's for a task
    deleted since (it has no code in W)."""
    held_before = delta["task_code"].isin(code_filter.tasks(previous))
    held_now = delta["task_code"].isin(code_filter.tasks(current))
    return delta[delta["deleted"] & held_before | ~delta["deleted"] & held_now]


def progressed_tasks(delta: pd.DataFrame) -> pd.DataFrame:
    """Rows of `progress_delta` that moved this week: % complete, earned hours or actual hours
    changed."""
    moved = (delta["pct_delta"] != 0) | (delta["earned_hr_week"] != 0) | (delta["actual_hr_week"] != 0)
    return delta[moved]


def rollup_delta(delta: pd.DataFrame, by: str = "wbs_l1") -> pd.DataFrame:
    """Earned hours and %-points gained per group, weighted by budget hours."""
    groups = delta.groupby(by, sort=False)
    progressed = (delta["pct_delta"] > 0).groupby(delta[by], sort=False).sum()
    out = pd.DataFrame(
        {
            "budget_hr": groups["labor_budget_hr"].sum(),
            "earned_hr_week": groups["earned_hr_week"].sum(),
            "actual_hr_week": groups["actual_hr_week"].sum(),
            "activities_progressed": progressed,
        }
    )
    out["progress_pts"] = np.where(out["budget_hr"] > 0, 100 * out["earned_hr_week"] / out["budget_hr"], np.nan)
    total = out.sum(numeric_only=True)
    total["progress_pts"] = 100 * total["earned_hr_week"] / total["budget_hr"] if total["budget_hr"] else np.nan
    out.loc["Project"] = total
    return out.reset_index().rename(columns={"index": by})


def project_progress(rollup: pd.DataFrame) -> pd.Series:
    """Project row of `rollup_delta` by level-1 WBS: the total of every group."""
    return rollup[rollup["wbs_l1"] == "Project"].iloc[0]


def finish_shift_since_first(store: SnapshotStore) -> float | None:
    """Working days (project calendar) gained (+) or lost (-) on the forecast finish since the first
    update: a finish that went later reads negative. None if unknown."""
    first, latest = store.first.finish_date, store.latest.finish_date
    if len(store) < 2 or first is None or latest is None:
        return None
    return 0.0 - store.latest.project_working_days(first, latest)


def activity_finish_shift(store: SnapshotStore, history: pd.DataFrame) -> float | None:
    """Working days gained (+) or lost (-) between an activity's first and last forecast finish (a
    finish that went later reads negative), on its calendar in the last row of ``history``, as the
    update of that row defines it (the latest update for an activity still in it; for one deleted
    since, the last update that holds it, where its calendar exists); None with one update or a
    missing finish."""
    if len(history) < 2 or history["finish"].isna().any():
        return None
    clndr_id = history["clndr_id"].iloc[-1]
    last_update = store[int(history["snapshot_idx"].iloc[-1])]
    return 0.0 - last_update.activity_working_days(
        clndr_id if isinstance(clndr_id, str) else None, history["finish"].iloc[0], history["finish"].iloc[-1]
    )
