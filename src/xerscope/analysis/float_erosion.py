"""Total float lost by open activities between two updates of a series.

xerscope's reading of GAO-16-89G, Schedule Assessment Guide (December 2015), Best Practice 9: "Total
float should be examined and compared to the last period's schedule to identify trends". The guide
reads float by path and gives no formula for the float consumed: the list by activity, its population
and the change are xerscope's. Completed work is left out (Best Practice 7 sorts the "remaining
activities" by total float), and level of effort: it "cannot drive any successor" (Best Practice 6).

The floats are the ones P6 stored in each file (``TASK.total_float_hr_cnt``): nothing is recalculated,
and nothing says what consumed the float (the half-step reading of ``analysis.forensics`` does, for
the project finish). The change follows the changelog's rule (``changelog.total_float_change_wd``).
"""

from __future__ import annotations

import pandas as pd

from ..store import SnapshotStore
from ..xer import Snapshot
from .changelog import total_float_change_wd
from .longest_path import is_on_longest_path
from .populations import ACTIVITY_COLS, Funnel, flagged_activities

GAO = "GAO-16-89G"
OWN_READING = "xerscope"
LEADING_COLUMNS = [
    "task_code",
    "task_name",
    "wbs_code",
    "float_before_d",
    "total_float_d",
    "float_change_wd",
    "updates_with_loss",
]
EROSION_COLUMNS = [
    *LEADING_COLUMNS,
    *[column for column in ACTIVITY_COLS if column not in LEADING_COLUMNS],
    "is_critical",
    "on_longest_path",
]
FLOAT_COLUMNS = ["total_float_hr_cnt", "total_float_d", "hours_per_day"]


def _float_changes_wd(earlier: Snapshot, later: Snapshot) -> pd.Series:
    """Return the total float change of each activity of ``later`` since ``earlier``, by Activity ID.

    Working days, negative when float was lost; blank for an activity that ``earlier`` does not hold
    or that has no total float in one of the two updates.
    """
    current = later.by_code[FLOAT_COLUMNS]
    previous = earlier.by_code[FLOAT_COLUMNS].reindex(current.index)
    return total_float_change_wd(previous, current)


def erosion_funnel(store: SnapshotStore, first_index: int, last_index: int) -> Funnel:
    """Return the funnel of the activities that lost total float between two updates of ``store``.

    Every activity of update ``last_index``, less the completed ones and level of effort, then those with a
    total float in update ``first_index`` too, then those whose float went down. Its rows carry
    ``float_change_wd``; the steps and what each removed are the funnel's (``analysis.populations``).
    """
    later = store[last_index]
    change_wd = _float_changes_wd(store[first_index], later)
    activities = later.activities.assign(float_change_wd=later.activities["task_code"].map(change_wd))
    funnel = Funnel(activities, later.data_date).exclude("complete", GAO).exclude("loe", GAO)
    funnel.keep("with a total float in both updates", OWN_READING, lambda rows: rows["float_change_wd"].notna())
    funnel.keep("total float went down", OWN_READING, lambda rows: rows["float_change_wd"] < 0)
    return funnel


def _updates_with_loss(store: SnapshotStore, first_index: int, last_index: int, task_codes: pd.Series) -> pd.Series:
    """Return, for each of ``task_codes``, in how many updates after ``first_index`` its float went down.

    Each update up to ``last_index`` is read against the one before it; an update where the activity has no
    total float on one side is not counted.
    """
    loss_count = pd.Series(0, index=pd.Index(task_codes))
    for index in range(first_index + 1, last_index + 1):
        change_wd = _float_changes_wd(store[index - 1], store[index]).reindex(loss_count.index)
        loss_count += change_wd < 0
    return loss_count


def float_erosion(store: SnapshotStore, first_index: int, last_index: int) -> pd.DataFrame:
    """Return one row per open activity that lost total float between two updates of ``store``.

    ``float_before_d`` and ``total_float_d``: P6's total float in update ``first_index`` and in update
    ``last_index``, in working days of the activity's calendar in each; ``float_change_wd``: the float
    lost, negative, in days of the later calendar; ``updates_with_loss``: in how many of the updates
    after the earlier one, the later included, the float went down against the update before. Then the
    standard activity columns of the later update, its Critical flag and its longest path
    (``EROSION_COLUMNS``). The largest loss first, then the least float left; a loss that rounds to
    0.00 wd is not listed.
    """
    earlier, later = store[first_index], store[last_index]
    rows = erosion_funnel(store, first_index, last_index).rows
    task_codes = rows["task_code"]
    eroded_activities = flagged_activities(
        rows,
        float_before_d=task_codes.map(earlier.by_code["total_float_d"]),
        float_change_wd=rows["float_change_wd"],
        updates_with_loss=task_codes.map(_updates_with_loss(store, first_index, last_index, task_codes)).astype(int),
        is_critical=rows["is_critical"],
        on_longest_path=is_on_longest_path(later, task_codes),
    )
    order = ["float_change_wd", "total_float_d", "task_code"]
    return eroded_activities[EROSION_COLUMNS].sort_values(order).reset_index(drop=True)
