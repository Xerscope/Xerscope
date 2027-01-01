"""The finishes past updates forecast, by lead time: how many were made by their date, and in the weeks after it.

The dates are P6's. The lead times, the four weeks each forecast is given and the least number of tasks are xerscope's
(docs/formulas.md 4). The shares are not BEI (DCMA 14-Point, check 14), which reads the baseline's dates.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.finish_windows import discrete_tasks
from .asked_finishes import WorkPart
from .pace import counted
from .past_promises import has_part_code, past_updates

# First and last calendar day from the status date to the finish forecast.
LEAD_TIMES_D = {"Up to 2 weeks": (0, 14), "2 to 4 weeks": (15, 28), "4 to 8 weeks": (29, 56)}
LONGEST_LEAD_D = LEAD_TIMES_D["4 to 8 weeks"][1]
# The most calendar days from the finish forecast to the actual one.
DAYS_LATE = {"by_the_date_pct": 0, "one_week_later_pct": 7, "two_weeks_later_pct": 14, "four_weeks_later_pct": 28}
FOLLOWED_D = 28  # every forecast read had the same four weeks to be made after its date
FEWEST_TASKS = 10

FORECAST_COLUMNS = ["task_code", "lead_d", "days_late", "is_deleted", "is_undated"]
LEAD_TIME_COLUMNS = ["lead_time", "forecasts", "different_tasks", *DAYS_LATE]


def past_forecasts(store: SnapshotStore, snapshot: Snapshot, part: WorkPart | None = None) -> pd.DataFrame:
    """Return one row per update dated before ``snapshot`` and open task it forecast to finish after its status date.

    Up to 56 calendar days ahead and at least 28 before the status date of ``snapshot``, milestones and level of effort
    left out, a task in the ``part`` its update gives it. ``days_late``: calendar days from that finish to the actual
    one, infinite while the task is open. ``is_deleted``: no longer in ``snapshot``; ``is_undated``: complete there
    without an actual finish.
    """
    forecasts = [
        _forecasts_of(update, snapshot, part) for update in past_updates(store, snapshot) if has_part_code(update, part)
    ]
    if not forecasts:
        return pd.DataFrame(columns=FORECAST_COLUMNS).astype({"is_deleted": bool, "is_undated": bool})
    return pd.concat(forecasts, ignore_index=True)


def _forecasts_of(update: Snapshot, snapshot: Snapshot, part: WorkPart | None) -> pd.DataFrame:
    """Return the rows of ``update``."""
    tasks = discrete_tasks(update.by_code)
    if part is not None:
        tasks = tasks[tasks.index.isin(part.tasks(update))]
    finishes = tasks.loc[~tasks["is_complete"] & (tasks["finish"] > update.data_date), "finish"].dt.normalize()
    lead_d = (finishes - update.data_date.normalize()).dt.days
    followed = finishes + pd.Timedelta(days=FOLLOWED_D) <= snapshot.data_date.normalize()
    return _with_outcome(finishes[followed & (lead_d <= LONGEST_LEAD_D)], lead_d, snapshot)


def _with_outcome(finishes: pd.Series, lead_d: pd.Series, snapshot: Snapshot) -> pd.DataFrame:
    """Return what ``snapshot`` says came of ``finishes``, the days forecast by Activity ID.

    An actual finish after the status date is not made yet, as in ``pace.finishes_made``.
    """
    now = snapshot.by_code.reindex(finishes.index)
    is_complete = now["is_complete"].eq(True)
    is_made = is_complete & (now["act_end_date"] <= snapshot.data_date)
    days_late = (now["act_end_date"].dt.normalize() - finishes).dt.days
    return pd.DataFrame(
        {
            "task_code": finishes.index,
            "lead_d": lead_d[finishes.index].to_numpy(),
            "days_late": days_late.where(is_made, np.inf).to_numpy(),
            "is_deleted": ~finishes.index.isin(snapshot.by_code.index),
            "is_undated": (is_complete & now["act_end_date"].isna()).to_numpy(),
        }
    )


def finishes_by_lead_time(forecasts: pd.DataFrame) -> pd.DataFrame:
    """Return one row per lead time ``forecasts`` (``past_forecasts``) holds, the shortest first.

    ``forecasts``: the rows whose outcome is known; ``different_tasks``: a task forecast by several updates counts once.
    The shares add up from left to right, in % of ``forecasts``; blank under ten different tasks.
    """
    known = forecasts[~forecasts["is_deleted"] & ~forecasts["is_undated"]]
    rows = [
        _lead_time_row(lead_time, known[known["lead_d"].between(first, last)])
        for lead_time, (first, last) in LEAD_TIMES_D.items()
    ]
    table = pd.DataFrame(rows, columns=LEAD_TIME_COLUMNS)
    return table[table["forecasts"] > 0].reset_index(drop=True)


def _lead_time_row(lead_time: str, forecasts: pd.DataFrame) -> dict:
    different_tasks = forecasts["task_code"].nunique()
    shares = dict.fromkeys(DAYS_LATE, math.nan)
    if different_tasks >= FEWEST_TASKS:
        shares = {column: 100 * (forecasts["days_late"] <= days).mean() for column, days in DAYS_LATE.items()}
    return {"lead_time": lead_time, "forecasts": len(forecasts), "different_tasks": different_tasks, **shares}


def lead_time_sentence(table: pd.DataFrame) -> str:
    """Say the shares of the furthest lead time of ``table`` (``finishes_by_lead_time``) that has any, "" for none."""
    with_shares = table[table["by_the_date_pct"].notna()]
    if with_shares.empty:
        return ""
    furthest = with_shares.iloc[-1]
    return (
        f"Of the finishes forecast {furthest['lead_time'].lower()} ahead, {furthest['by_the_date_pct']:.0f} % were "
        f"made by the date, {furthest['one_week_later_pct']:.0f} % a week later, "
        f"{furthest['two_weeks_later_pct']:.0f} % two weeks later."
    )


def left_out_note(forecasts: pd.DataFrame) -> str:
    """Say how many different tasks of ``forecasts`` (``past_forecasts``) have no outcome to count, "" for none."""
    deleted = forecasts.loc[forecasts["is_deleted"], "task_code"].nunique()
    undated = forecasts.loc[forecasts["is_undated"], "task_code"].nunique()
    parts = []
    if deleted:
        parts.append(f"{counted(deleted, 'task', 'tasks')} no longer in this update")
    if undated:
        parts.append(f"{counted(undated, 'complete task', 'complete tasks')} without an actual finish")
    return f"Left out of the counts: {'; '.join(parts)}." if parts else ""
