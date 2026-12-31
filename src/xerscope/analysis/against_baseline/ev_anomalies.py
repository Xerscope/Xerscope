"""The updates whose earned value data do not add up, before an index is read on them.

GAO-20-195G, chapter 19, "Validate the Data", lists what an analyst checks: "negative values for ACWP, BAC, BCWP,
BCWS, or EAC; unusually large performance swings (BCWP) from month to month; [...] BCWP with no BCWS; BCWP with no
ACWP; ACWP with no BCWP". DOE asks it of each period (EVMSIH 2.0, 16.A.3): "There should not be months with
significant BCWP without ACWP or vice versa". A negative total is a state of an update; the rest is read here
between one update and the next.

Left unread, of GAO's list: the large swings (no threshold is given), "ACWP that is far greater or less than the
planned value", "inconsistency between EAC and BAC", "ACWP exceeds EAC", "BCWP or BCWS exceed BAC" and "BCWP and
BCWS data with no corresponding ACWP".
"""

from __future__ import annotations

import pandas as pd

TOLERANCE_HR = 0.01  # below this a difference of two sums of hours is rounding (P6 shows two decimals)
ANOMALY_COLUMNS = ["data_date", "anomaly", "ev_gain_hr", "ac_gain_hr"]
TOTALS = {"bac_hr": "BAC", "pv_hr": "PV", "ev_hr": "EV", "ac_hr": "AC", "eac_hr": "EAC"}  # column -> its name


def _moves(series: pd.DataFrame, column: str) -> pd.Series:
    """Return what each update adds to ``column``, the first from the start of the project."""
    moves = series[column].diff()
    moves.iloc[:1] = series[column].iloc[:1]
    return moves


def _begins(is_true: pd.Series) -> pd.Series:
    """Return the updates at which a state of the series begins."""
    return is_true & ~is_true.shift(fill_value=False)


def _negative_totals(series: pd.DataFrame) -> dict[str, pd.Series]:
    """Return, per total, the updates at which it turns negative, by the name of the anomaly."""
    return {f"negative {name}": _begins(series[column] < -TOLERANCE_HR) for column, name in TOTALS.items()}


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
    rules = {
        "actual hours fell": lost_actual,
        "earned hours fell": lost_earned,
        "earned hours without actual hours": has_earned & ~has_spent & ~lost_actual,
        "actual hours without earned hours": earned_hr.notna() & has_spent & ~has_earned & ~lost_earned,
        "earned hours without planned hours": _begins(is_unplanned),
    } | _negative_totals(series)
    moves = pd.DataFrame({"data_date": series["data_date"], "ev_gain_hr": earned_hr, "ac_gain_hr": actual_hr})
    found = [moves[is_met].assign(anomaly=anomaly) for anomaly, is_met in rules.items()]
    return pd.concat(found).sort_index(kind="stable")[ANOMALY_COLUMNS].reset_index(drop=True)
