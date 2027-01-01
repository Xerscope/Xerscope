"""The Earned Schedule figures of an update put into words (``readings.schedule_reading``).

Hand cases: each sentence follows from the figures given, in the order a reader asks them (where the project
stands, at what pace, whether it ends on the planned finish). The TSPI band is Lipke's ("Earned Schedule - Ten
Years After", PM World Journal, January 2014): up to 1.00 the duration objective is achievable, up to 1.10
recovery may be possible, above it is unachievable (worded here "rarely caught up").
"""

import pandas as pd
import pytest

from xerscope.analysis.readings import KPI_HELP, calendar_days_after, schedule_reading

pytestmark = pytest.mark.oracle("standard")


def test_a_late_project_slowing_down_that_cannot_hold_its_date():
    text = schedule_reading(-26, "20 Oct 2026", 0.80, 0.93, "15 Oct 2027", "20 Aug 2027", "30 Jun 2027", 1.12)
    assert text == (
        "26 calendar days behind the plan: the work done was planned for 20 Oct 2026. "
        "Pace over the last 4 weeks 0.80, slower than since the first update (0.93). "
        "The plan ends at the recent pace on 15 Oct 2027 and at the overall pace on 20 Aug 2027. "
        "Ending on the planned finish (30 Jun 2027) needs a pace of 1.12: it is rarely caught up (Lipke)."
    )


@pytest.mark.parametrize(
    ("tspi", "verdict"),
    [
        (0.95, "achievable (Lipke)"),
        (1.00, "achievable (Lipke)"),
        (1.01, "recovery may be possible (Lipke)"),
        (1.10, "recovery may be possible (Lipke)"),
        (1.11, "rarely caught up (Lipke)"),
    ],
)
def test_the_tspi_band_is_lipke_s(tspi, verdict):
    assert verdict in schedule_reading(None, "", None, None, "", "", "30 Jun 2027", tspi)


def test_ahead_on_plan_and_done():
    assert schedule_reading(3, "18 Nov 2026", None, None, "", "", "", None).startswith("3 calendar days ahead of")
    assert schedule_reading(0.2, "15 Nov 2026", None, None, "", "", "", None).startswith("On plan")
    assert schedule_reading(None, "", None, None, "", "", "", None) == "Every planned hour is earned."


def test_one_day_is_written_in_the_singular():
    assert schedule_reading(-1, "18 Nov 2026", None, None, "", "", "", None).startswith(
        "1 calendar day behind the plan"
    )


def test_a_missing_figure_leaves_its_sentence_out():
    """No window yet (fewer than 28 days of updates): no pace sentence, the overall forecast alone; no TSPI
    once the planned finish is passed."""
    text = schedule_reading(-5, "10 Nov 2026", None, 0.9, "", "20 Aug 2027", "30 Jun 2027", None)
    assert "Pace" not in text and "needs a pace" not in text
    assert "The plan ends at the overall pace on 20 Aug 2027." in text


def reading_of_the_planned_finish(tspi: float | None, p6_finish: str | None) -> str:
    """The paragraph on a plan ending on 14 Aug 2026, P6 ending on ``p6_finish``."""
    days = calendar_days_after(pd.Timestamp(p6_finish or "NaT"), pd.Timestamp("2026-08-14 17:00"))
    return schedule_reading(None, "", None, None, "", "", "14 Aug 2026", tspi, p6_days_after_plan=days)


def test_a_pace_that_suffices_in_hours_is_told_with_the_later_finish_of_p6():
    """14 Aug to 11 Sep 2026: 17 days left in August + 11 = 28."""
    text = reading_of_the_planned_finish(0.92, "2026-09-11 17:00")
    assert text.endswith(
        "needs a pace of 0.92: achievable (Lipke). P6 ends the tasks with baseline hours 28 calendar days after it."
    )
    assert "the date holds" not in text


@pytest.mark.parametrize(
    ("p6_finish", "ending"),
    [
        ("2026-08-15 08:00", "P6 ends the tasks with baseline hours 1 calendar day after it."),
        ("2026-08-14 23:00", "achievable (Lipke)."),
        ("2026-08-13 17:00", "achievable (Lipke)."),
        (None, "achievable (Lipke)."),
    ],
)
def test_p6_is_named_only_when_it_ends_on_a_later_day_than_the_plan(p6_finish, ending):
    assert reading_of_the_planned_finish(0.92, p6_finish).endswith(ending)


def test_no_tspi_means_no_word_on_the_planned_finish():
    assert reading_of_the_planned_finish(None, "2026-09-11 17:00") == "Every planned hour is earned."


def test_the_tspi_help_gives_the_sample_lipke_tested_1_10_on():
    """Lipke, "Examination of the Threshold for the To Complete Indexes", The Measurable News, 2016.01: 25
    projects, each read from 20 % complete on; only the test "TSPI <= 1.10, no reserve" had a sample of three
    projects, none of which finished late."""
    told = KPI_HELP["TSPI (planned finish)"]
    assert "tested 1.10 on 25 projects from 20 % complete on" in told
    assert "without reserve, only three projects could be checked, none late" in told


@pytest.mark.parametrize(("recent", "overall"), [(0.832, 0.834), (0.834, 0.832), (0.826, 0.834)])
def test_two_paces_written_alike_are_the_same(recent, overall):
    assert "0.83, the same as since the first update (0.83)." in schedule_reading(
        None, "", recent, overall, "", "", "", None
    )


@pytest.mark.parametrize(
    ("tspi", "said"),
    [
        (1.004, "a pace of 1.004: recovery may be possible"),
        (1.006, "a pace of 1.01: recovery may be possible"),
        (1.104, "a pace of 1.104: it is rarely caught up"),
        (1.10, "a pace of 1.10: recovery may be possible"),
    ],
)
def test_the_pace_needed_is_never_written_on_the_other_side_of_its_bound(tspi, said):
    assert said in schedule_reading(None, "", None, None, "", "", "30 Jun 2027", tspi)
