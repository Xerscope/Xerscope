"""The updates whose earned value data do not add up, before an index is read on them.

GAO-20-195G, chapter 19, "Validate the Data", lists what an analyst checks: "negative values for ACWP, BAC, BCWP,
BCWS, or EAC; unusually large performance swings (BCWP) from month to month; [...] BCWP with no BCWS; BCWP with no
ACWP; ACWP with no BCWP". DOE asks it of each period (EVMSIH 2.0, 16.A.3): "There should not be months with
significant BCWP without ACWP or vice versa". Read here between one update and the next. The large swings are
left out: GAO gives no threshold.
"""

from __future__ import annotations

import pandas as pd

TOLERANCE_HR = 0.01  # below this a difference of two sums of hours is rounding (P6 shows two decimals)
ANOMALY_COLUMNS = ["data_date", "anomaly", "ev_gain_hr", "ac_gain_hr"]


def _moves(series: pd.DataFrame, column: str) -> pd.Series:
    """Return what each update adds to ``column``, the first from the start of the project."""
    moves = series[column].diff()
    moves.iloc[:1] = series[column].iloc[:1]
    return moves


def ev_anomalies(series: pd.DataFrame) -> pd.DataFrame:
    """Return the anomalies of ``evm.evm_series``, one row each, by update.

    What is wrong (``anomaly``) and the hours earned and spent since the previous update. The first update is read
    from the start of the project. On an update read on another plan than the one before it (``baseline_changed``,
    ``evm.evm_series_on_own_baselines``) the earned hours have no move to read: the difference is between two
    plans. The actual hours do: they are summed over every activity, whatever the plan.
    """
    is_same_plan = pd.Series(False, index=series.index)  # one baseline for the whole series
    changed = series.get("baseline_changed", is_same_plan).astype(bool)
    earned_hr, actual_hr = _moves(series, "ev_hr").mask(changed), _moves(series, "ac_hr")
    has_earned, has_spent = earned_hr > TOLERANCE_HR, actual_hr > TOLERANCE_HR
    lost_earned, lost_actual = earned_hr < -TOLERANCE_HR, actual_hr < -TOLERANCE_HR
    # a cumulative state, not a move of the week: told at the update it begins at
    is_unplanned = (series["ev_hr"] > TOLERANCE_HR) & (series["pv_hr"] <= TOLERANCE_HR)
    begins_unplanned = is_unplanned & ~is_unplanned.shift(fill_value=False)
    rules = {
        "actual hours fell": lost_actual,
        "earned hours fell": lost_earned,
        "earned hours without actual hours": has_earned & ~has_spent & ~lost_actual,
        "actual hours without earned hours": earned_hr.notna() & has_spent & ~has_earned & ~lost_earned,
        "earned hours without planned hours": begins_unplanned,
    }
    moves = pd.DataFrame({"data_date": series["data_date"], "ev_gain_hr": earned_hr, "ac_gain_hr": actual_hr})
    found = [moves[is_met].assign(anomaly=anomaly) for anomaly, is_met in rules.items()]
    return pd.concat(found).sort_index(kind="stable")[ANOMALY_COLUMNS].reset_index(drop=True)
