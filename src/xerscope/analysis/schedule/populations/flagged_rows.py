"""What is shown of a flagged activity or relationship: its columns and the reason."""

from __future__ import annotations

import numpy as np
import pandas as pd

ACTIVITY_COLS = [
    "task_code",
    "task_name",
    "wbs_code",
    "type",
    "status",
    "start",
    "finish",
    "total_float_d",
    "total_float_hr_cnt",
    "remaining_d",
    "original_d",
    "constraint",
]
LINK_COLS = ["pred_code", "pred_name", "succ_code", "succ_name", "type", "lag_hr", "lag_d"]


def flagged_activities(activities: pd.DataFrame, **extra_columns) -> pd.DataFrame:
    """Return the standard activity columns of the flagged rows, plus any extra column."""
    shown = [column for column in ACTIVITY_COLS if column in activities.columns]
    flagged = activities[shown].copy()
    for name, values in extra_columns.items():
        flagged[name] = values
    return flagged


def flagged_relationships(relationships: pd.DataFrame) -> pd.DataFrame:
    """Return the standard relationship columns of the flagged rows."""
    shown = [column for column in LINK_COLS if column in relationships.columns]
    return relationships[shown].copy()


def open_end_reason(missing_predecessor: pd.Series, missing_successor: pd.Series) -> pd.Series:
    """Return why an activity is an open end; blank where it has both a predecessor and a successor."""
    reasons = np.select(
        [missing_predecessor & missing_successor, missing_predecessor, missing_successor],
        ["no predecessor, no successor", "no predecessor", "no successor"],
        default="",
    )
    return pd.Series(reasons, index=missing_predecessor.index)
