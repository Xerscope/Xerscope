"""Lookahead reliability: how much of the work of the week the plans made earlier had already announced.

The weekly work plan is what W-1 commits for the week to W (``committed``). The plan made ``horizon`` updates before
W-1 had also dated work in that week. Two percentages (Hamzeh, Ballard & Tommelein, 2012):

- TA, Tasks Anticipated: commitments of the weekly work plan the earlier plan held / those of the weekly work plan;
- TMR, Tasks Made Ready: commitments of the earlier plan kept in W / those of the earlier plan.

Example (their figure 5): the weekly work plan has 18 tasks, the earlier plan 20; 14 are in both, and 11 of the 20
were done. TA = 14 / 18 = 78 %, TMR = 11 / 20 = 55 %.

docs/formulas.md, "4. Progress", gives the sources and what is this project's own reading.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache

import numpy as np
import pandas as pd

from ....store import SnapshotStore
from ...schedule.task_filters import CodeFilter
from .commitments import committed, is_closed_by
from .ppc import kept_count, percent_kept

# updates before the plan of the week: Hamzeh et al. 2012 measure 2, Ballard & Tommelein 2016 measure 1
LOOKAHEAD_HORIZONS = (1, 2, 4, 8)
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
    """Return TA and TMR, one row per week W (update 1 onward) and per horizon the series reaches.

    A horizon is a number of updates before W-1: weeks when the updates are weekly; ``lookahead_date`` says which
    plan was read. The unit is a commitment, as in ``ppc_series``. ``include_overdue``, ``code_filter``: as there.
    """
    commitments_of = _commitments_reader(store)
    rows = [
        _lookahead_row(store, index, horizon, include_overdue, code_filter, commitments_of)
        for index in range(1, len(store))
        for horizon in horizons
        if index - 1 - horizon >= 0
    ]
    return pd.DataFrame(rows, columns=LOOKAHEAD_COLUMNS)


def lookahead_of_week(series: pd.DataFrame, index: int) -> pd.DataFrame:
    """Return the rows of ``lookahead_series`` for the week that ends at update ``index``, one per horizon."""
    return series[series["snapshot_idx"] == index].reset_index(drop=True)


def planned_for_week(
    store: SnapshotStore, index: int, horizon: int, include_overdue: bool, commitments_of: Callable | None = None
) -> pd.DataFrame:
    """Return what the plan ``horizon`` updates before W-1 dated in the week to ``store[index]``, with its outcome.

    Dated in the week: from W-1's data date to W's (``is_closed_by``). With ``include_overdue``, also what it dated
    earlier that W-1 itself holds late: work not late at W-1, done before the week or since re-dated, is not of
    this week. At horizon 0 this is ``committed(W-1, W)``. ``commitments_of``: ``_commitments_reader(store)``.
    """
    if index - 1 - horizon < 0:  # a negative position would read an update from the end of the series
        raise ValueError(f"no plan {horizon} updates before the week of update {index}: before the first update")
    commitments_of = commitments_of or _commitments_reader(store)
    commitments = commitments_of(index - 1 - horizon, index)
    week_start = store[index - 1].data_date
    if week_start is None:
        return commitments
    is_of_week = ~is_closed_by(commitments["planned_date"], commitments["commitment"], week_start)
    if include_overdue:
        weekly_plan = commitments_of(index - 1, index)
        is_of_week |= _is_late_at(commitments, weekly_plan, week_start)
    return commitments[is_of_week]


def _commitments_reader(store: SnapshotStore) -> Callable[[int, int], pd.DataFrame]:
    """Return ``committed`` between two updates of ``store``, given by position, each pair read once."""
    return cache(lambda earlier, later: committed(store[earlier], store[later]))


def _is_late_at(commitments: pd.DataFrame, weekly_plan: pd.DataFrame, week_start: pd.Timestamp) -> np.ndarray:
    """Tell which of ``commitments`` the ``weekly_plan`` of W-1 holds as late: dated before its week."""
    keys = ["task_code", "commitment"]
    is_late = is_closed_by(weekly_plan["planned_date"], weekly_plan["commitment"], week_start)
    late = weekly_plan[is_late]
    return pd.MultiIndex.from_frame(commitments[keys]).isin(pd.MultiIndex.from_frame(late[keys]))


def _lookahead_row(
    store: SnapshotStore,
    index: int,
    horizon: int,
    include_overdue: bool,
    code_filter: CodeFilter | None,
    commitments_of: Callable,
) -> dict:
    """Return TA and TMR of the week to ``store[index]`` against the plan ``horizon`` updates before W-1.

    Activities deleted in W are left out of both plans, as ``ppc_series`` does.
    """
    previous, earlier = store[index - 1], store[index - 1 - horizon]
    week_plan = planned_for_week(store, index, 0, include_overdue, commitments_of)
    lookahead = planned_for_week(store, index, horizon, include_overdue, commitments_of)
    if code_filter is not None:
        week_plan = code_filter.keep(week_plan, previous)
        lookahead = code_filter.keep(lookahead, earlier)
    week_plan = week_plan[week_plan["in_update"]]
    lookahead = lookahead[lookahead["in_update"]]
    return {
        "snapshot_idx": index,
        "week_start": previous.data_date,
        "data_date": store[index].data_date,
        "horizon": horizon,
        "lookahead_date": earlier.data_date,
        **_ta_and_tmr(week_plan, lookahead),
    }


def _ta_and_tmr(week_plan: pd.DataFrame, lookahead: pd.DataFrame) -> dict:
    """Return the counts and percentages of the weekly work plan against the earlier plan of the same week."""
    keys = ["task_code", "commitment"]
    anticipated = week_plan.merge(lookahead[keys], on=keys, how="inner")
    return {
        "wwp": len(week_plan),
        "anticipated": len(anticipated),
        "ta_pct": percent_kept(len(anticipated), len(week_plan)),
        "lookahead": len(lookahead),
        "lookahead_kept": kept_count(lookahead),
        "tmr_pct": percent_kept(kept_count(lookahead), len(lookahead)),
        "ppc_week": percent_kept(kept_count(week_plan), len(week_plan)),
    }
