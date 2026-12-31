"""How far the dates moved: each activity against the two updates before, and the forecast finishes since the first.

The sign is the same everywhere: reference minus current, in working days, so NEGATIVE is later (late) and positive
earlier. The working days are those of the activity's calendar, of the project calendar for the project finish.
Example: a finish on Friday 16 January in W-1 and on Tuesday 20 January in W reads ``finish_var_w1`` -2 on
a 5-day calendar.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ....store import SnapshotStore

VARIANCE_COLUMNS = ["start_var_w1", "finish_var_w1", "start_var_w2", "finish_var_w2"]


def date_variances(store: SnapshotStore, index: int) -> pd.DataFrame:
    """Return, per activity of update ``index`` (W), its start and finish against update W-1 and W-2.

    Working days of the activity's calendar in W; dates are P6's Start / Finish (actual, else forecast). Blank, not
    0, when either date is missing. A start milestone has only the start columns, a finish milestone only the finish
    ones. Level of effort has no row: its dates follow the activities it spans, so its variance repeats theirs.
    """
    current = store[index]
    activities = current.by_code
    activities = activities[~activities["is_loe"]]
    variances = activities[["task_name", "wbs_code", "status", "start", "finish"]].copy()
    for updates_back in (1, 2):
        _add_variances(variances, store, index, updates_back, activities)
    _blank_missing_end(variances, activities)
    return variances.reset_index()


def _add_variances(
    variances: pd.DataFrame, store: SnapshotStore, index: int, updates_back: int, activities: pd.DataFrame
) -> None:
    """Write the start and finish columns against the update ``updates_back`` before; blank if there is none."""
    current = store[index]
    reference = store[index - updates_back].by_code if index >= updates_back else None
    for end in ("start", "finish"):
        column = f"{end}_var_w{updates_back}"
        if reference is None:
            variances[column] = np.nan
            continue
        reference_dates = reference[end].reindex(activities.index)
        variances[column] = current.working_days(activities["clndr_id"], activities[end], reference_dates)


def _blank_missing_end(variances: pd.DataFrame, activities: pd.DataFrame) -> None:
    """Blank the finish columns of the start milestones and the start columns of the finish milestones."""
    is_finish_milestone = activities["is_milestone"] & ~activities["is_start_milestone"]
    variances.loc[activities["is_start_milestone"], ["finish_var_w1", "finish_var_w2"]] = np.nan
    variances.loc[is_finish_milestone, ["start_var_w1", "start_var_w2"]] = np.nan


def moved_variances(variances: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of ``date_variances`` with a date that moved: one of the four variances is not 0.

    A blank variance (no reference date) is not a move.
    """
    is_moved = (variances[VARIANCE_COLUMNS].fillna(0) != 0).any(axis=1)
    return variances[is_moved]


# --- finish shifts --------------------------------------------------------------------------------------


def finish_shift_since_first(store: SnapshotStore) -> float | None:
    """Return the working days (project calendar) the forecast finish moved since the first update.

    Gained is positive, lost negative: a finish that went later reads negative. None if unknown.
    """
    first_finish, latest_finish = store.first.finish_date, store.latest.finish_date
    if len(store) < 2 or first_finish is None or latest_finish is None:
        return None
    return 0.0 - store.latest.project_working_days(first_finish, latest_finish)


def activity_finish_shift(store: SnapshotStore, history: pd.DataFrame) -> float | None:
    """Return the working days an activity's finish moved between its first and last forecast, later negative.

    ``history``: its rows, one per update. Read on its calendar in the last row, as the update of that row defines
    it (the latest update for an activity still in it; for one deleted since, the last update that holds it, where
    its calendar exists). None with one update or a missing finish.
    """
    if len(history) < 2 or history["finish"].isna().any():
        return None
    clndr_id = history["clndr_id"].iloc[-1]
    clndr_id = clndr_id if isinstance(clndr_id, str) else None
    last_update = store[int(history["snapshot_idx"].iloc[-1])]
    first_finish, last_finish = history["finish"].iloc[0], history["finish"].iloc[-1]
    return 0.0 - last_update.activity_working_days(clndr_id, first_finish, last_finish)
