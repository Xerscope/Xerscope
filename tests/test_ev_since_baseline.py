"""The indices of an update since its baseline was made, and an update read on several baselines.

DCMA PAM 200.1 (October 2012), section 3.1.2.1, for a programme with an over target baseline: "SPIcum =
BCWPcum - BCWPcum @ time of OTB / BCWScum - BCWScum @ time of OTB". The Earned Schedule is read the same way:
ES and AT less their values at the baseline's status date (Lipke restarts AT and PD at a re-plan). Every value
below is computed by hand in its docstring; 40 h tasks one after the other, C8 calendar (Monday to Friday, 8 h).
"""

from __future__ import annotations

import pandas as pd
import pytest
from test_earned_schedule import DAY_MIN, planned, progressed
from xerkit import snap

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.ev_since_baseline import gains_since_baseline, measures_by_baseline
from xerscope.analysis.against_baseline.evm import ev_point

pytestmark = pytest.mark.oracle("standard")

A = planned("A", "2026-03-02 08:00", "2026-03-06 17:00")
B = planned("B", "2026-03-09 08:00", "2026-03-13 17:00")
C = planned("C", "2026-03-16 08:00", "2026-03-20 17:00")
E_TASK = planned("E", "2026-03-02 08:00", "2026-03-06 17:00")  # beside A, in week 1
COPY_DATE, STATUS_DATE = "2026-03-06 17:00", "2026-03-13 17:00"


def project(percents: dict[str, int], data_date: str, tasks=(A, B, C)):
    """The tasks at ``percents`` physical % complete, on ``data_date``."""
    done = [progressed(task, percents[task["task_code"]]) if task["task_code"] in percents else task for task in tasks]
    return snap(done, data_date=data_date)


def test_the_work_and_the_plan_before_the_baseline_was_made_are_taken_out():
    """Baseline copied on Friday 03-06 with A at 50 %: PV 40 h, EV 20 h; ES 2.5 d, AT 5 d. One week later A
    is done and B at 50 %: PV 80, EV 60, ES 7.5 d, AT 10 d. Cumulative SPI 60 / 80 = 0.75; since the
    baseline (60 - 20) / (80 - 40) = 1.00, and SPI(t) (7.5 - 2.5) / (10 - 5) = 1.00."""
    baseline = Baseline.from_snapshot(project({"A": 50}, COPY_DATE))
    update = project({"A": 100, "B": 50}, STATUS_DATE)
    assert ev_point(update, baseline).spi == pytest.approx(0.75)
    gains = gains_since_baseline(update, baseline)
    assert gains["baseline_date"] == pd.Timestamp(COPY_DATE)
    assert (gains["ev_gain_hr"], gains["pv_gain_hr"]) == pytest.approx((40.0, 40.0))
    assert (gains["es_gain_min"], gains["at_gain_min"]) == (5 * DAY_MIN, 5 * DAY_MIN)


def test_a_slow_start_after_the_baseline_is_not_hidden_by_the_work_done_before_it():
    """Baseline copied with A done (EV = PV = 40 h). One week later B at 25 %: EV 50, PV 80. Cumulative
    0.625; since the baseline 10 / 40 = 0.25."""
    baseline = Baseline.from_snapshot(project({"A": 100}, COPY_DATE))
    update = project({"A": 100, "B": 25}, STATUS_DATE)
    assert ev_point(update, baseline).spi == pytest.approx(0.625)
    gains = gains_since_baseline(update, baseline)
    assert gains["ev_gain_hr"] / gains["pv_gain_hr"] == pytest.approx(0.25)


def test_a_task_deleted_since_is_left_out_at_both_ends():
    """A (done) and E (at 50 %), both of week 1, when the baseline was made; A is no longer in the update, E is done
    and B at 50 %. On E, B and C: PV 40 then 80, EV 20 then 60, so 40 h earned of 40 h planned. A's 40 h, in no
    total of the update, are not taken off them (they would leave 0 h of 0 h)."""
    baseline = Baseline.from_snapshot(project({"A": 100, "E": 50}, COPY_DATE, tasks=(A, E_TASK, B, C)))
    gains = gains_since_baseline(project({"E": 100, "B": 50}, STATUS_DATE, tasks=(E_TASK, B, C)), baseline)
    assert (gains["ev_gain_hr"], gains["pv_gain_hr"]) == pytest.approx((40.0, 40.0))


def test_without_the_deleted_task_there_was_no_work_before_the_baseline():
    """A, the only task of week 1, is gone: B and C had nothing planned nor earned when the baseline was made."""
    baseline = Baseline.from_snapshot(project({"A": 100}, COPY_DATE))
    assert gains_since_baseline(project({"B": 50}, STATUS_DATE, tasks=(B, C)), baseline) is None


@pytest.mark.parametrize(
    ("copied", "copy_date"),
    [
        ({}, "2026-03-02 08:00"),  # made before any work was planned or done: the cumulative index says it
        ({"A": 100, "B": 50}, STATUS_DATE),  # made at the update's own status date: nothing since
        ({"A": 100, "B": 100}, "2026-03-20 17:00"),  # made after it
    ],
)
def test_without_work_before_the_baseline_or_time_after_it_there_is_nothing_apart(copied, copy_date):
    baseline = Baseline.from_snapshot(project(copied, copy_date))
    assert gains_since_baseline(project({"A": 100, "B": 50}, STATUS_DATE), baseline) is None


def test_planned_dates_are_no_baseline_made_on_a_date():
    update = project({"A": 100, "B": 50}, STATUS_DATE)
    assert gains_since_baseline(update, Baseline.planned(update)) is None
    # nor those of an earlier update under way, which the page reads as the origin of the series
    assert gains_since_baseline(update, Baseline.planned(project({"A": 50}, COPY_DATE))) is None


def test_an_update_is_read_on_each_baseline_it_may_have():
    """Update of 03-13: A done, B at 50 %. On the first plan PV = 80, EV = 60, SPI 0.75. On a second one, B a
    week later and D (40 h, week 4) added: BAC of the tasks held 120, PV = 40, EV = 60, SPI 1.5; 3 of its 4
    tasks are in the update."""
    b_later = planned("B", "2026-03-16 08:00", "2026-03-20 17:00")
    d_added = planned("D", "2026-03-23 08:00", "2026-03-27 17:00")
    first = Baseline.from_snapshot(project({}, "2026-03-02 08:00"))
    second = Baseline.from_snapshot(project({}, "2026-03-02 08:00", tasks=(A, b_later, C, d_added)))
    measures = measures_by_baseline(project({"A": 100, "B": 50}, STATUS_DATE), {"101": first, "201": second})
    assert measures["baseline"].tolist() == ["101", "201"]
    assert measures["tasks_held"].tolist() == [3, 3]
    assert measures["bac_hr"].tolist() == [120.0, 120.0]
    assert measures["pv_hr"].tolist() == [80.0, 40.0]
    assert measures["ev_hr"].tolist() == [60.0, 60.0]
    assert measures["spi"].tolist() == pytest.approx([0.75, 1.5])
