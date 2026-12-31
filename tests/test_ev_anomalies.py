"""The anomalies of the earned value series GAO tells an analyst to look for.

GAO-20-195G (March 2020), chapter 19, "Validate the Data": "negative values for ACWP, BAC, BCWP,
BCWS, or EAC; ... BCWP with no BCWS; BCWP with no ACWP; ACWP with no BCWP; ... ACWP exceeds EAC". DOE EVMSIH,
16.A.3: "There should not be months with significant BCWP without ACWP or vice versa".
"""

from __future__ import annotations

import pandas as pd
import pytest

from xerscope.analysis.against_baseline.ev_anomalies import ev_anomalies

pytestmark = pytest.mark.oracle("standard")


def series(*updates: tuple[float, float, float]) -> pd.DataFrame:
    """Weekly updates of (PV, EV, AC) hours."""
    dates = pd.date_range("2026-03-06 17:00", periods=len(updates), freq="7D")
    return pd.DataFrame(updates, columns=["pv_hr", "ev_hr", "ac_hr"]).assign(data_date=dates)


def found(*updates) -> list[tuple[str, str]]:
    anomalies = ev_anomalies(series(*updates))
    return [(f"{row.data_date:%m-%d}", row.anomaly) for row in anomalies.itertuples()]


def test_a_series_that_earns_and_spends_each_week_has_none():
    assert found((40, 40, 38), (80, 70, 80), (120, 110, 125)) == []


def test_a_week_that_changes_nothing_has_none():
    assert found((40, 40, 38), (80, 40, 38)) == []


@pytest.mark.parametrize(
    ("second_week", "anomaly"),
    [
        ((80, 80, 30), "actual hours fell"),
        ((80, 30, 60), "earned hours fell"),
        ((80, 80, 40), "earned hours without actual hours"),
        ((80, 40, 80), "actual hours without earned hours"),
    ],
)
def test_each_anomaly_of_a_week_on_its_own(second_week, anomaly):
    assert found((40, 40, 40), second_week) == [("03-13", anomaly)]


def test_a_week_can_have_two_and_shows_what_moved():
    """EV 40 to 30, AC 40 to 25: both fell, by 10 h and 15 h."""
    anomalies = ev_anomalies(series((40, 40, 40), (80, 30, 25)))
    assert anomalies["anomaly"].tolist() == ["actual hours fell", "earned hours fell"]
    assert anomalies["ev_gain_hr"].tolist() == [-10.0, -10.0]
    assert anomalies["ac_gain_hr"].tolist() == [-15.0, -15.0]


def test_the_first_update_is_read_from_the_start_of_the_project():
    """Its totals are what was earned and spent since the start: 40 h earned with none spent."""
    assert found((40, 40, 0)) == [("03-06", "earned hours without actual hours")]


def test_hours_earned_before_the_plan_asked_for_any_are_told_once():
    """EV with no PV at the first two updates: said at the first one."""
    assert found((0, 10, 10), (0, 20, 20), (40, 30, 30)) == [("03-06", "earned hours without planned hours")]


def test_a_difference_below_the_rounding_of_a_sum_is_no_move():
    assert found((40, 40, 40), (80, 80, 80), (120, 80 - 1e-9, 80 - 1e-9)) == []


def test_an_empty_series_gives_an_empty_table():
    assert ev_anomalies(series()).empty
