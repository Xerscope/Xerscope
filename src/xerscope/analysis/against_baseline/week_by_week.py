"""Each week read on the schedule that opens it: what that update asked of the week, what the next one earned.

Between two status dates the schedule in force is the update that opens the week. What it asks is its own remaining
work, at P6's own dates; what is earned is the rise of P6's Performance % Complete. No baseline is read: the ratio
says whether each week's schedule was held, not how late the project is on its contract plan.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd

from xerscope.analysis.against_baseline.confidence import ADDED, REBUDGETED, compared_tasks
from xerscope.analysis.against_baseline.evm import CodeFilter, elapsed_share
from xerscope.analysis.schedule.baseline import renumbered
from xerscope.analysis.schedule.ev_techniques import performance_pct
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot

WEEK_COLUMNS = ["data_date", "week_start", "pv_gain_hr", "ev_gain_hr"]


def weeks_on_their_schedule(
    store: SnapshotStore, code_filter: CodeFilter | None = None, link_by_guid: bool = False
) -> pd.DataFrame:
    """Return one row per update after the first: the hours the week before it was asked, and those it earned.

    ``code_filter``: only the tasks it holds in the update that opens the week. ``link_by_guid``: a task renumbered in
    the week is followed under its new Activity ID.
    """
    rows = []
    for index in range(1, len(store)):
        opening, closing = store[index - 1], store[index]
        if link_by_guid:
            closing = _under_the_old_ids(opening, closing)
        work = work_of_the_week(opening, closing)
        if code_filter is not None:
            work = work[work.index.isin(code_filter.tasks(opening))]
        rows.append({"data_date": closing.data_date, "week_start": opening.data_date, **work.sum()})
    return pd.DataFrame(rows, columns=WEEK_COLUMNS)


def work_of_the_week(opening: Snapshot, closing: Snapshot) -> pd.DataFrame:
    """Return, per task both updates hold (index: task_code), the hours the week was asked and those it earned.

    ``pv_gain_hr``: the budgeted hours left in ``opening``, spread in working time from its remaining start to its
    finish, that fall before the status date of ``closing``. Work whose finish has gone by is asked at once.
    ``ev_gain_hr``: the rise of Performance % x the budgeted hours of ``opening``; negative when it was lowered.
    A task added or deleted in the week is left out, as P6 leaves out what a baseline or a project does not hold.
    """
    work = _work_of_every_task(opening, closing)
    return work[work.index.isin(closing.by_code.index)]


def tasks_of_the_weeks(
    store: SnapshotStore, weeks: pd.DataFrame, code_filter: CodeFilter | None = None, link_by_guid: bool = False
) -> pd.DataFrame:
    """Return ``tasks_of_the_week`` of each of ``weeks`` (rows of ``weeks_on_their_schedule``), one after another.

    ``week_start`` says which. The filter is read on the update that opens the week, so a task moved out of the
    code during the week counts and one moved into it does not; a task added during the week is read on the closing
    update, so that it is seen.
    """
    found = []
    for index in range(1, len(store)):
        opening, closing = store[index - 1], store[index]
        if closing.data_date not in set(weeks["data_date"]):
            continue
        linked = _under_the_old_ids(opening, closing) if link_by_guid else closing
        tasks = tasks_of_the_week(opening, linked)
        if code_filter is not None:
            added = code_filter.tasks(linked) - set(opening.by_code.index)
            tasks = tasks[tasks.index.isin(code_filter.tasks(opening) | added)]
        found.append(tasks.assign(week_start=opening.data_date))
    return pd.concat(found) if found else pd.DataFrame()


def tasks_of_the_week(opening: Snapshot, closing: Snapshot) -> pd.DataFrame:
    """Return ``confidence.compared_tasks`` of two consecutive updates, planned and earned in the week between them.

    At the budget each update has: what the closing one reports done less what the opening one did. The hours asked
    stay those of the opening update, which was in force that week.
    """
    work = _work_of_every_task(opening, closing)
    tasks = compared_tasks(opening, closing, work.rename(columns={"pv_gain_hr": "pv_hr", "ev_gain_hr": "ev_hr"}))
    done_before_hr = (tasks["budget_before_hr"] * tasks["pct_prev"] / 100).fillna(0.0)
    done_now_hr = tasks["budget_now_hr"] * tasks["pct_now"] / 100
    counted_again = tasks["change"].isin([REBUDGETED, ADDED])
    return tasks.assign(ev_now_hr=tasks["ev_now_hr"].mask(counted_again, done_now_hr - done_before_hr))


def _under_the_old_ids(opening: Snapshot, closing: Snapshot) -> Snapshot:
    """Return ``closing`` with each task renumbered since ``opening`` under the Activity ID it had there."""
    pairs = renumbered(opening, closing)
    if pairs.empty:
        return closing
    old_ids = dict(zip(pairs["new_code"], pairs["old_code"], strict=True))
    return replace(closing, tasks=closing.tasks.assign(task_code=closing.tasks["task_code"].replace(old_ids)))


def _work_of_every_task(opening: Snapshot, closing: Snapshot) -> pd.DataFrame:
    """Return the columns of ``work_of_the_week`` for every task of ``opening``; one deleted earned an unknown."""
    tasks = opening.by_code
    done_before = performance_pct(opening)["perf_pct"].reindex(tasks.index)
    done_after = performance_pct(closing)["perf_pct"].reindex(tasks.index)
    budget_hr = tasks["labor_budget_hr"].astype(float)
    left = pd.DataFrame(
        {
            "start": _not_before(_remaining_start(tasks), opening.data_date),
            "finish": _not_before(tasks["finish"], opening.data_date),
            "clndr_id": tasks["clndr_id"],
        }
    )
    due = elapsed_share(opening, left, "start", "finish", "clndr_id", closing.data_date).fillna(0.0)
    return pd.DataFrame(
        {
            "pv_gain_hr": budget_hr * (100 - done_before) / 100 * due,
            "ev_gain_hr": budget_hr * (done_after - done_before) / 100,
        }
    )


def _remaining_start(tasks: pd.DataFrame) -> pd.Series:
    """Return where the remaining work of each task starts: P6's Remaining Early Start, else its Start."""
    if "restart_date" not in tasks:
        return tasks["start"]
    return tasks["restart_date"].combine_first(tasks["start"])


def _not_before(dates: pd.Series, data_date: pd.Timestamp) -> pd.Series:
    """Return ``dates``, those gone by moved to ``data_date``: no work is left before the status date."""
    return dates.mask(dates < data_date, data_date)
