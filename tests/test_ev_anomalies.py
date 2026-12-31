"""The anomalies of the earned value series GAO tells an analyst to look for.

GAO-20-195G (March 2020), chapter 19, "Validate the Data": "negative values for ACWP, BAC, BCWP,
BCWS, or EAC; ... BCWP with no BCWS; BCWP with no ACWP; ACWP with no BCWP; ... ACWP exceeds EAC". DOE EVMSIH,
16.A.3: "There should not be months with significant BCWP without ACWP or vice versa".
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import snap

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.ev_anomalies import ev_anomalies
from xerscope.analysis.against_baseline.evm import evm_series_on_own_baselines
from xerscope.store import SnapshotStore

pytestmark = pytest.mark.oracle("standard")


def series(*updates: tuple[float, float, float]) -> pd.DataFrame:
    """Weekly updates of (PV, EV, AC) hours, BAC and EAC 1,000 h."""
    dates = pd.date_range("2026-03-06 17:00", periods=len(updates), freq="7D")
    totals = pd.DataFrame(updates, columns=["pv_hr", "ev_hr", "ac_hr"]).astype(float)
    return totals.assign(data_date=dates, bac_hr=1000.0, eac_hr=1000.0)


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


@pytest.mark.parametrize(
    ("column", "anomaly"),
    [
        ("bac_hr", "negative BAC"),
        ("pv_hr", "negative PV"),
        ("ev_hr", "negative EV"),
        ("ac_hr", "negative AC"),
        ("eac_hr", "negative EAC"),
    ],
)
def test_a_negative_total_is_told_once_where_it_begins(column, anomaly):
    """GAO's first anomaly. -40 h at the second and third updates: said at the second. 0.009 h under 0 is
    rounding. A state of the update, not a move: told on a new baseline too."""
    weeks = series((40, 40, 40), (80, 80, 80), (120, 120, 120)).assign(baseline_changed=[False, True, False])
    weeks.loc[1:, column] = -40.0
    named = ev_anomalies(weeks).query("anomaly.str.startswith('negative')")
    assert [(f"{row.data_date:%m-%d}", row.anomaly) for row in named.itertuples()] == [("03-13", anomaly)]
    weeks.loc[1:, column] = -0.009
    assert not ev_anomalies(weeks)["anomaly"].str.startswith("negative").any()


def test_a_negative_total_of_the_first_update_is_both_a_state_and_a_fall_from_the_start():
    assert found((40, -40, 40)) == [
        ("03-06", "earned hours fell"),
        ("03-06", "negative EV"),
    ]


def new_plan(*second_week: float) -> list[tuple]:
    """The anomalies of a week that ends on a new baseline, after 80 h planned, earned and spent."""
    weeks = series((80, 80, 80), second_week).assign(baseline_changed=[False, True])
    return [(row.anomaly, row.ac_gain_hr, pd.isna(row.ev_gain_hr)) for row in ev_anomalies(weeks).itertuples()]


def test_actual_hours_that_fall_are_told_on_a_new_baseline():
    """AC is Σ actual hours, the plan does not enter it: 60 - 80 = -20 h. No move of EV is read."""
    assert new_plan(60, 60, 60) == [("actual hours fell", -20.0, True)]


@pytest.mark.parametrize(("earned", "spent"), [(60, 90), (60, 80), (100, 80)])
def test_on_a_new_baseline_no_rule_reads_the_move_of_the_earned_hours(earned, spent):
    """Hours spent, or none, with an EV that differs between two plans: nothing to tell."""
    assert new_plan(60, earned, spent) == []


def test_the_rounding_bound_holds_for_actual_hours_on_a_new_baseline():
    """0.009 h less is rounding, 0.011 h less is a fall."""
    assert new_plan(60, 60, 80 - 0.009) == []
    assert [anomaly for anomaly, *_ in new_plan(60, 60, 80 - 0.011)] == ["actual hours fell"]


def test_actual_hours_lost_at_a_new_baseline_are_told_in_the_series():
    """Two updates of one task, AC 40 h then 25 h, the second on a plan moved by a week: -15 h."""
    task = {"task_code": "A", "status_code": "TK_Active", "complete_pct_type": "CP_Phys", "phys_complete_pct": "50"}
    task |= {"target_work_qty": "80", "remain_work_qty": "40", "act_start_date": "2026-03-02 08:00"}
    weeks = [("2026-03-02 08:00", "2026-03-13 17:00"), ("2026-03-09 08:00", "2026-03-20 17:00")]
    updates, plans = [], []
    for (start, finish), data_date, actual_hr in zip(
        weeks, ("2026-03-06 17:00", "2026-03-13 17:00"), ("40", "25"), strict=True
    ):
        dated = task | {"target_start_date": start, "target_end_date": finish}
        updates.append(snap([dated | {"act_work_qty": actual_hr}], data_date=data_date))
        plans.append(Baseline.from_snapshot(snap([dated], data_date="2026-03-02 08:00")))
    by_update = {id(update): plan for update, plan in zip(updates, plans, strict=True)}
    read = evm_series_on_own_baselines(SnapshotStore(updates), lambda update: by_update[id(update)])
    lost = ev_anomalies(read).query("anomaly == 'actual hours fell'")
    assert lost["ac_gain_hr"].tolist() == [-15.0]
