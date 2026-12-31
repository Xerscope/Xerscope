"""What P6 reads off a TASK row that the file does not write: forecast dates, % complete, leveled work.

Example: an activity of 80 h with 20 h remaining is 75 % complete by duration; one with 30 actual and 10
remaining units is 75 % complete by units.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def forecast_dates(tasks: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Return P6's current forecast start and finish of a TASK frame.

    The remaining early dates (restart / reend, what P6 shows and what leveling moves), the early dates
    when an exporter left them blank. The one reading of "when is this scheduled" for the model and the checks.
    """
    return (
        tasks["restart_date"].combine_first(tasks["early_start_date"]),
        tasks["reend_date"].combine_first(tasks["early_end_date"]),
    )


def remaining_starts(tasks: pd.DataFrame) -> pd.Series:
    """Return where the remaining work of each activity starts: P6's Remaining Early Start, else its Start."""
    if "restart_date" not in tasks:
        return tasks["start"]
    return tasks["restart_date"].combine_first(tasks["start"])


def leveled(tasks: pd.DataFrame) -> pd.Series:
    """Return the open activities whose remaining early start (restart_date) differs from their early start.

    Leveling with "preserve scheduled early and late dates" leaves the remaining early dates
    (restart/reend) apart from the early dates; a plain CPM cannot reproduce them.
    """
    return (
        (tasks["status_code"] != "TK_Complete")
        & tasks["restart_date"].notna()
        & tasks["early_start_date"].notna()
        & (tasks["restart_date"] != tasks["early_start_date"])
    )


def percent_complete(tasks: pd.DataFrame) -> pd.Series:
    """Return the activity % complete (0-100) as P6 computes it, chosen by ``complete_pct_type``.

    Physical is the entered value, Duration and Units are computed; where the chosen basis cannot be
    computed (no duration, no units) the stored physical % is used, then the status. Not rounded.
    Formulas and sources: docs/formulas.md, "1.3 Percent complete".
    """
    kind = tasks["complete_pct_type"] if "complete_pct_type" in tasks else pd.Series("", index=tasks.index)
    is_complete = tasks["status_code"] == "TK_Complete"
    physical = _numbers_of(tasks, "phys_complete_pct")
    percent = pd.Series(
        np.select(
            [kind == "CP_Drtn", kind == "CP_Units"],
            [_percent_by_duration(tasks, is_complete), _percent_by_units(tasks)],
            default=physical,
        ),
        index=tasks.index,
        dtype=float,
    )
    percent_by_status = is_complete.map({True: 100.0, False: 0.0})
    percent = percent.fillna(physical).fillna(percent_by_status)
    return percent.clip(0, 100)


def _percent_by_duration(tasks: pd.DataFrame, is_complete: pd.Series) -> pd.Series:
    """(original - remaining) / original, never below 0; 100 once complete; NaN without an original duration."""
    original = _numbers_of(tasks, "target_drtn_hr_cnt")
    remaining = _numbers_of(tasks, "remain_drtn_hr_cnt")
    by_duration = ((original - remaining) / original * 100).where(original > 0).clip(lower=0)
    return by_duration.mask(is_complete, 100.0)


def _percent_by_units(tasks: pd.DataFrame) -> pd.Series:
    """Actual units / (actual + remaining units), labour and non-labour; NaN without units."""
    actual_units = _numbers_of(tasks, "act_work_qty").fillna(0) + _numbers_of(tasks, "act_equip_qty").fillna(0)
    remaining_work = _numbers_of(tasks, "remain_work_qty").fillna(0)
    total_units = actual_units + remaining_work + _numbers_of(tasks, "remain_equip_qty").fillna(0)
    return (actual_units / total_units * 100).where(total_units > 0)


def _numbers_of(tasks: pd.DataFrame, column: str) -> pd.Series:
    """Return the column as numbers, all NaN when the frame lacks it."""
    if column in tasks:
        return pd.to_numeric(tasks[column], errors="coerce")
    return pd.Series(np.nan, index=tasks.index)
