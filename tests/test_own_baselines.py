"""Each update read against its own baseline: what an update says is true at its status date.

A baseline is reworked until it is frozen, and may be made again after: one baseline read over the whole
series gives the earlier updates a plan they never had. The series therefore reads each update against the
baseline it has, and an update without one is left blank, never measured against another's.

The six updates and the two plans of ``test_evm_weekly``: 40 h a task, U1 to U5 on Fridays 17:00.
"""

from __future__ import annotations

import pandas as pd
import pytest
from test_evm_weekly import FRIDAYS, PLAN_1, series, two_plans
from xerkit import snap

from xerscope.analysis import Baseline, builtin_standards
from xerscope.analysis.against_baseline.ev_anomalies import ev_anomalies
from xerscope.analysis.against_baseline.evm import evm_series, evm_series_on_own_baselines, update_and_previous
from xerscope.analysis.quality.checks import run_standard, standard_score
from xerscope.analysis.quality.rules import AnalysisContext
from xerscope.report.figures import quality_table

pytestmark = pytest.mark.oracle("standard")


def test_each_update_is_read_on_its_own_baseline():
    """U2 on plan 1: 60 h earned, A and B planned (80): SPI 0.75. U3 on plan 2: 80 h earned, A and B planned
    (80): SPI 1. On plan 1, the plan of the first updates, U3 would read 80 / 120."""
    store, baseline_for = two_plans()
    read = evm_series_on_own_baselines(store, baseline_for)
    assert read["spi"].iloc[2:4].tolist() == [0.75, 1.0]
    assert read["baseline_changed"].tolist() == [False, False, False, True, False, False]
    on_plan_1 = evm_series(store, baseline_for(store.first))
    assert on_plan_1["spi"].iloc[3] == pytest.approx(80 / 120)


def test_an_update_without_a_baseline_is_blank_and_takes_no_other():
    """Only the latest update has a baseline: one row holds figures, five hold their date alone. U5 on plan 2:
    A to C and half of D earned, 140 h, all four planned, 160: SPI 0.875."""
    store, baseline_for = two_plans()
    read = evm_series_on_own_baselines(store, lambda update: baseline_for(update) if update is store.latest else None)
    assert read["data_date"].tolist() == [pd.Timestamp(friday) for friday in FRIDAYS]
    assert read["spi"].iloc[:5].isna().all() and read["ev_hr"].iloc[:5].isna().all()
    assert (read["ev_hr"].iloc[5], read["spi"].iloc[5]) == (140.0, 0.875)


def test_with_one_baseline_kept_the_series_is_the_one_read_on_it():
    store, baseline_for = series([PLAN_1] * 6)
    read = evm_series_on_own_baselines(store, baseline_for)
    pd.testing.assert_frame_equal(read.drop(columns="baseline_changed"), evm_series(store, baseline_for(store.first)))
    assert not read["baseline_changed"].any()


def test_an_update_has_no_previous_one_across_a_change_of_baseline():
    """U3 is on another plan than U2: its SPI minus U2's would be a difference of plans. U4 follows U3 on plan 2."""
    store, baseline_for = two_plans()
    read = evm_series_on_own_baselines(store, baseline_for)
    assert update_and_previous(read, pd.Timestamp(FRIDAYS[3]))[1] is None
    assert update_and_previous(read, pd.Timestamp(FRIDAYS[4]))[1]["data_date"] == pd.Timestamp(FRIDAYS[3])


def _hours(*rows: tuple[float | None, float | None, float | None, bool]) -> pd.DataFrame:
    dates = pd.date_range("2026-03-06 17:00", periods=len(rows), freq="7D")
    columns = ["pv_hr", "ev_hr", "ac_hr", "baseline_changed"]
    return pd.DataFrame(rows, columns=columns).assign(data_date=dates, bac_hr=1000.0, eac_hr=1000.0)


def test_a_change_of_baseline_is_no_fall_of_the_earned_hours():
    """80 h earned on the first plan, 60 on the next one, which holds fewer tasks: two plans, not hours lost."""
    assert ev_anomalies(_hours((80, 80, 80, False), (60, 60, 90, True))).empty
    assert ev_anomalies(_hours((80, 80, 80, False), (60, 60, 90, False)))["anomaly"].tolist() == ["earned hours fell"]


def test_the_first_update_measured_after_blank_ones_has_no_move_to_read():
    """100 h earned and none spent so far: a state of the file, not a week that earned without spending."""
    blank = (None, None, None, True)
    assert ev_anomalies(_hours(blank, (80, 100, 0, True))).empty


def test_a_check_not_evaluated_the_week_before_is_neither_newly_failing_nor_fixed():
    """A due on 6 March and not finished on the 9th: P6-13 (BEI) fails against the baseline. The week before had
    no baseline, so the check was not evaluated: it did not begin to fail, and the reverse is no repair."""
    task = [{"task_code": "A", "target_start_date": "2026-03-02 08:00", "target_end_date": "2026-03-06 17:00"}]
    update = snap(task, data_date="2026-03-09 08:00")
    standard = builtin_standards()["P6"]
    measured = run_standard(standard, AnalysisContext(update, None, Baseline.planned(update)))
    blank = run_standard(standard, AnalysisContext(update, None, None))
    assert "P6-13" in standard_score(measured).failed_ids and "P6-13" not in standard_score(blank).failed_ids
    began, stopped = (quality_table({"P6": pair}).iloc[0] for pair in ((measured, blank), (blank, measured)))
    assert (began["newly_failing"], stopped["fixed"]) == ("", "")
