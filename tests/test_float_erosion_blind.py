"""Float erosion between two updates (analysis/float_erosion.py): hand cases written from the contract.

The analysis lists the activities whose total float went down between an earlier and a later update
of a series: the float before, the float after, the loss, and the number of updates of the window in
which float was lost. Every float is the one P6 stored in the file (TASK.total_float_hr_cnt); nothing
is recalculated.

Oracle: the expected values are computed by hand from the contract of the analysis, written before
its code and without reading it ("standard"). The contract follows the float rule of the changelog's
"total float changed" row (analysis/changelog.py): float is compared in hours, as P6 stores it, and
the change is expressed in working days of the activity's calendar in the later update, rounded to
2 decimals; a calendar change alone creates no change. The relations that hold on any series are
marked "property".

Calendars (tests/xerkit.py): C8 = 8 h/day (the default), C10 = 10 h/day. The updates of a series are a
week apart, from Mon 2026-03-02 08:00.

Rounding: a change of exactly half a hundredth of a day (0.04 h on C8, 0.05 h on C10) is a tie that
binary floats do not settle the way decimals do, so no hand case sits on one. The values each side of
the tie are used instead, and the docstrings give the unrounded quotient.
"""

from __future__ import annotations

import random
from functools import cache
from itertools import combinations

import pandas as pd
import pytest
from xerkit import FM, active, done, snap, todo

from xerscope.analysis.float_erosion import EROSION_COLUMNS, erosion_funnel, float_erosion
from xerscope.analysis.longest_path import RECALCULATED, longest_path
from xerscope.analysis.populations import Funnel
from xerscope.store import SnapshotStore

STATUS_DATES = ["2026-03-02 08:00", "2026-03-09 08:00", "2026-03-16 08:00", "2026-03-23 08:00"]  # Mondays
WINDOWS = list(combinations(range(len(STATUS_DATES)), 2))  # every (first, last) with first < last

NOT_COMPLETE = "not complete"
NOT_LOE = "not level of effort"
FLOAT_IN_BOTH = "with a total float in both updates"
WENT_DOWN = "total float went down"
STEP_LABELS = [NOT_COMPLETE, NOT_LOE, FLOAT_IN_BOTH, WENT_DOWN]

LEADING_COLUMNS = [
    "task_code",
    "task_name",
    "wbs_code",
    "float_before_d",
    "total_float_d",
    "float_change_wd",
    "updates_with_loss",
]
OTHER_COLUMNS = {
    "type",
    "status",
    "start",
    "finish",
    "remaining_d",
    "original_d",
    "constraint",
    "is_critical",
    "on_longest_path",
}
ON_PATH = {"driving_path_flag": "Y"}
TOLERANCE = 1e-9  # absorbs the binary writing of a rounded value; the grain of the table is 1e-2 day
SEEDS = range(6)  # a series is four files to build: few seeds, each one reproducible


def activity(code: str, total_float_hr: float | str, **columns) -> dict:
    """An open activity whose stored total float is ``total_float_hr`` hours ("" for a blank)."""
    return todo(code, total_float_hr_cnt=str(total_float_hr), **columns)


def series(*updates: list[dict]) -> SnapshotStore:
    """A series of weekly updates, oldest first, each given as its list of xerkit activities."""
    return SnapshotStore([snap(tasks, data_date=STATUS_DATES[i]) for i, tasks in enumerate(updates)])


def float_values(erosion: pd.DataFrame, code: str) -> tuple:
    """(float_before_d, total_float_d, float_change_wd, updates_with_loss) of the activity ``code``."""
    row = erosion.set_index("task_code").loc[code]
    return (row["float_before_d"], row["total_float_d"], row["float_change_wd"], row["updates_with_loss"])


def removed_codes(funnel: Funnel) -> dict[str, list[str]]:
    """Step label -> the Activity IDs the step removed, sorted."""
    return {step.label: sorted(step.removed["task_code"]) for step in funnel.steps}


def removed(not_complete=(), not_loe=(), float_in_both=(), went_down=()) -> dict[str, list[str]]:
    """The expected ``removed_codes``: the Activity IDs each of the four steps of the contract removes."""
    return {
        NOT_COMPLETE: list(not_complete),
        NOT_LOE: list(not_loe),
        FLOAT_IN_BOTH: list(float_in_both),
        WENT_DOWN: list(went_down),
    }


# --- equivalence classes -------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_an_activity_that_lost_float_is_listed_with_its_two_floats_and_the_loss():
    """A on C8: 80 h of total float in the earlier update, 40 h in the later one.
    float_before_d = 80 / 8 = 10.0; total_float_d = 40 / 8 = 5.0;
    float_change_wd = (40 - 80) / 8 = -5.0; one pair of updates, float lost in it: updates_with_loss = 1."""
    store = series([activity("A", 80)], [activity("A", 40)])
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["A"]
    assert float_values(erosion, "A") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed()


@pytest.mark.oracle("standard")
def test_an_unchanged_float_is_not_erosion():
    """SAME keeps 40 h: (40 - 40) / 8 = 0.0, not below 0: removed by the last step.
    LOST (80 h -> 40 h, -5.0 wd) is the only row."""
    store = series([activity("SAME", 40), activity("LOST", 80)], [activity("SAME", 40), activity("LOST", 40)])
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["SAME"])


@pytest.mark.oracle("standard")
def test_a_gained_float_is_not_erosion():
    """GAINED goes from 40 h to 80 h: (80 - 40) / 8 = +5.0, not below 0: removed by the last step.
    LOST (80 h -> 40 h, -5.0 wd) is the only row."""
    store = series([activity("GAINED", 40), activity("LOST", 80)], [activity("GAINED", 80), activity("LOST", 40)])
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["GAINED"])


@pytest.mark.oracle("standard")
def test_an_activity_complete_in_the_later_update_is_removed_first():
    """FINISHED had 40 h and is complete in the later update (blank float, as P6 exports it).
    STORED is complete too, but its row still carries 0 h where it had 40 h: a complete activity has no
    total float, so it is not a loss of 5.0 wd. Both are removed by "not complete".
    LOST (80 h -> 40 h) is the only row."""
    store = series(
        [activity("FINISHED", 40), activity("STORED", 40), activity("LOST", 80)],
        [done("FINISHED"), done("STORED", total_float_hr_cnt="0"), activity("LOST", 40)],
    )
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(not_complete=["FINISHED", "STORED"])


@pytest.mark.oracle("standard")
def test_a_level_of_effort_is_removed_even_when_its_float_went_down():
    """LOE (TT_LOE) goes from 80 h to 40 h, -5.0 wd were it counted: removed by "not level of effort".
    LOST (80 h -> 40 h) is the only row."""
    store = series(
        [activity("LOE", 80, task_type="TT_LOE"), activity("LOST", 80)],
        [activity("LOE", 40, task_type="TT_LOE"), activity("LOST", 40)],
    )
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(not_loe=["LOE"])


@pytest.mark.oracle("standard")
def test_level_of_effort_is_read_on_the_later_update():
    """The funnel is built on the later update's activities. WAS_LOE was a level of effort (80 h) and
    is a task in the later update (40 h): kept, 80 / 8 = 10.0 -> 40 / 8 = 5.0, change -5.0.
    NOW_LOE was a task (80 h) and is a level of effort in the later update (40 h): removed by
    "not level of effort"."""
    store = series(
        [activity("WAS_LOE", 80, task_type="TT_LOE"), activity("NOW_LOE", 80)],
        [activity("WAS_LOE", 40), activity("NOW_LOE", 40, task_type="TT_LOE")],
    )
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["WAS_LOE"]
    assert float_values(erosion, "WAS_LOE") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(not_loe=["NOW_LOE"])


@pytest.mark.oracle("standard")
def test_an_activity_added_since_the_earlier_update_has_no_float_to_lose():
    """ADDED is only in the later update (0 h): no float in the earlier update, removed by
    "with a total float in both updates". LOST (80 h -> 40 h) is the only row."""
    store = series([activity("LOST", 80)], [activity("LOST", 40), activity("ADDED", 0)])
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(float_in_both=["ADDED"])


@pytest.mark.oracle("standard")
def test_an_activity_complete_in_the_earlier_update_and_reopened_has_no_float_to_lose():
    """REOPENED was complete (blank float) and is under way with 0 h in the later update.
    STORED was complete with 40 h still written in its row, and is under way with 0 h: a complete
    activity has no total float, so this is not a loss of 5.0 wd.
    Both are removed by "with a total float in both updates". LOST (80 h -> 40 h) is the only row."""
    store = series(
        [done("REOPENED"), done("STORED", total_float_hr_cnt="40"), activity("LOST", 80)],
        [active("REOPENED", total_float_hr_cnt="0"), active("STORED", total_float_hr_cnt="0"), activity("LOST", 40)],
    )
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(float_in_both=["REOPENED", "STORED"])


@pytest.mark.oracle("standard")
def test_a_blank_float_in_the_earlier_update_is_not_a_float_of_zero():
    """BLANK has no total float in the earlier update (blank total_float_hr_cnt) and -8 h in the later
    one. Read as 0 the blank would give (-8 - 0) / 8 = -1.0 wd; it is no float: removed by
    "with a total float in both updates". LOST (80 h -> 40 h) is the only row."""
    store = series([activity("BLANK", ""), activity("LOST", 80)], [activity("BLANK", -8), activity("LOST", 40)])
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(float_in_both=["BLANK"])


@pytest.mark.oracle("standard")
def test_a_blank_float_in_the_later_update_is_not_a_float_of_zero():
    """BLANK had 40 h and has no total float in the later update. Read as 0 the blank would give
    (0 - 40) / 8 = -5.0 wd; it is no float: removed by "with a total float in both updates".
    LOST (80 h -> 40 h) is the only row."""
    store = series([activity("BLANK", 40), activity("LOST", 80)], [activity("BLANK", ""), activity("LOST", 40)])
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["LOST"]
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(float_in_both=["BLANK"])


@pytest.mark.oracle("standard")
def test_a_milestone_is_kept_like_any_activity():
    """M, a finish milestone on C8, goes from 16 h to 8 h: 16 / 8 = 2.0, 8 / 8 = 1.0,
    change (8 - 16) / 8 = -1.0, lost in the one pair: updates_with_loss = 1."""
    store = series([activity("M", 16, **FM)], [activity("M", 8, **FM)])
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["M"]
    assert float_values(erosion, "M") == pytest.approx((2.0, 1.0, -1.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_float_going_from_zero_to_negative_is_a_loss():
    """A on C8 goes from 0 h to -8 h: 0 / 8 = 0.0, -8 / 8 = -1.0, change (-8 - 0) / 8 = -1.0."""
    store = series([activity("A", 0)], [activity("A", -8)])
    assert float_values(float_erosion(store, 0, 1), "A") == pytest.approx((0.0, -1.0, -1.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_negative_float_going_more_negative_is_a_loss_and_less_negative_is_not():
    """On C8. DEEPER goes from -8 h to -24 h: -8 / 8 = -1.0, -24 / 8 = -3.0, change (-24 + 8) / 8 = -2.0.
    RECOVERING goes from -24 h to -8 h: change (-8 + 24) / 8 = +2.0, removed by the last step although
    its float is still negative."""
    store = series(
        [activity("DEEPER", -8), activity("RECOVERING", -24)],
        [activity("DEEPER", -24), activity("RECOVERING", -8)],
    )
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["DEEPER"]
    assert float_values(erosion, "DEEPER") == pytest.approx((-1.0, -3.0, -2.0, 1), abs=TOLERANCE)
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["RECOVERING"])


@pytest.mark.oracle("standard")
def test_float_crossing_zero_is_measured_across_it():
    """A on C8 goes from 8 h to -8 h: 8 / 8 = 1.0, -8 / 8 = -1.0, change (-8 - 8) / 8 = -2.0."""
    store = series([activity("A", 8)], [activity("A", -8)])
    assert float_values(float_erosion(store, 0, 1), "A") == pytest.approx((1.0, -1.0, -2.0, 1), abs=TOLERANCE)


# --- boundary values: the last step and the rounding -----------------------------------------


@pytest.mark.oracle("standard")
def test_a_loss_of_a_hundredth_of_a_day_is_listed():
    """A on C8 goes from 40 h to 39.92 h: (39.92 - 40) / 8 = -0.01 wd, below 0: kept.
    float_before_d = 5.0; total_float_d = 39.92 / 8 = 4.99. (-0.01 is no rounding tie.)"""
    store = series([activity("A", 40)], [activity("A", 39.92)])
    assert float_values(float_erosion(store, 0, 1), "A") == pytest.approx((5.0, 4.99, -0.01, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_a_loss_just_above_half_a_hundredth_rounds_to_a_hundredth_and_is_listed():
    """A on C8 goes from 40 h to 39.95 h: (39.95 - 40) / 8 = -0.00625, rounded to 2 decimals -0.01
    (the tie is at -0.005, i.e. 0.04 h): below 0, kept. total_float_d = 39.95 / 8 = 4.99375."""
    store = series([activity("A", 40)], [activity("A", 39.95)])
    assert float_values(float_erosion(store, 0, 1), "A") == pytest.approx((5.0, 4.99375, -0.01, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_a_loss_that_rounds_to_zero_is_not_listed():
    """A on C8 goes from 40 h to 39.97 h: (39.97 - 40) / 8 = -0.00375, rounded to 2 decimals -0.0
    (the tie is at -0.005, i.e. 0.04 h), which is not below 0: removed by the last step, the table is
    empty."""
    store = series([activity("A", 40)], [activity("A", 39.97)])
    assert float_erosion(store, 0, 1).empty
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["A"])


@pytest.mark.oracle("standard")
def test_the_same_small_loss_in_hours_is_kept_or_not_by_the_later_calendar():
    """EIGHT (C8) and TEN (C10) both go from 40 h to 39.955 h, a loss of 0.045 h.
    EIGHT: -0.045 / 8 = -0.005625, rounded -0.01: kept. TEN: -0.045 / 10 = -0.0045, rounded -0.0: removed
    by the last step. (Ties: 0.04 h on C8, 0.05 h on C10; 0.045 h is on neither.)"""
    store = series(
        [activity("EIGHT", 40), activity("TEN", 40, clndr_id="C10")],
        [activity("EIGHT", 39.955), activity("TEN", 39.955, clndr_id="C10")],
    )
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["EIGHT"]
    assert erosion["float_change_wd"].tolist() == pytest.approx([-0.01], abs=TOLERANCE)
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["TEN"])


# --- units and calendars ---------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_days_are_those_of_the_activity_calendar():
    """TEN on C10 (10 h/day) goes from 50 h to 30 h: 50 / 10 = 5.0, 30 / 10 = 3.0,
    change (30 - 50) / 10 = -2.0 wd (on 8 h days it would read -2.5)."""
    store = series([activity("TEN", 50, clndr_id="C10")], [activity("TEN", 30, clndr_id="C10")])
    assert float_values(float_erosion(store, 0, 1), "TEN") == pytest.approx((5.0, 3.0, -2.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_a_calendar_change_with_a_loss_reads_the_loss_in_days_of_the_later_calendar():
    """MOVED is on C8 with 40 h in the earlier update, on C10 with 20 h in the later one.
    float_before_d = 40 / 8 = 5.0 (its calendar then); total_float_d = 20 / 10 = 2.0 (its calendar now);
    float_change_wd = (20 - 40) / 10 = -2.0, not 2.0 - 5.0 = -3.0: the change is not the difference of
    the two day columns."""
    store = series([activity("MOVED", 40)], [activity("MOVED", 20, clndr_id="C10")])
    assert float_values(float_erosion(store, 0, 1), "MOVED") == pytest.approx((5.0, 2.0, -2.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_a_calendar_change_alone_is_not_erosion():
    """MOVED has 40 h on C8 in the earlier update and 40 h on C10 in the later one: 5.0 days then
    4.0 days, but (40 - 40) / 10 = 0.0: removed by the last step, the table is empty."""
    store = series([activity("MOVED", 40)], [activity("MOVED", 40, clndr_id="C10")])
    assert float_erosion(store, 0, 1).empty
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["MOVED"])


@pytest.mark.oracle("standard")
def test_the_hours_decide_not_the_days():
    """FEWER_HOURS: 50 h on C10 (5.0 days), then 48 h on C8 (6.0 days). The days went up, the hours
    down: change (48 - 50) / 8 = -0.25 wd, kept.
    FEWER_DAYS: 40 h on C8 (5.0 days), then 45 h on C10 (4.5 days). The days went down, the hours up:
    change (45 - 40) / 10 = +0.5 wd, removed by the last step."""
    store = series(
        [activity("FEWER_HOURS", 50, clndr_id="C10"), activity("FEWER_DAYS", 40)],
        [activity("FEWER_HOURS", 48), activity("FEWER_DAYS", 45, clndr_id="C10")],
    )
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["FEWER_HOURS"]
    assert float_values(erosion, "FEWER_HOURS") == pytest.approx((5.0, 6.0, -0.25, 1), abs=TOLERANCE)
    assert removed_codes(erosion_funnel(store, 0, 1)) == removed(went_down=["FEWER_DAYS"])


# --- the window --------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_steady_erosion_counts_every_update_of_the_window():
    """A on C8 over four updates: 120 h, 96 h, 72 h, 48 h. Window 0 to 3:
    float_before_d = 120 / 8 = 15.0; total_float_d = 48 / 8 = 6.0; change (48 - 120) / 8 = -9.0.
    Pairs: -24 h, -24 h, -24 h, i.e. -3.0 wd each: updates_with_loss = 3."""
    store = series(*[[activity("A", float_hr)] for float_hr in (120, 96, 72, 48)])
    assert float_values(float_erosion(store, 0, 3), "A") == pytest.approx((15.0, 6.0, -9.0, 3), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_a_single_drop_counts_one_update():
    """A on C8 over four updates: 80 h, 80 h, 40 h, 40 h. Window 0 to 3: 10.0 -> 5.0, change -5.0.
    Pairs: 0, -40 h (-5.0 wd), 0: updates_with_loss = 1."""
    store = series(*[[activity("A", float_hr)] for float_hr in (80, 80, 40, 40)])
    assert float_values(float_erosion(store, 0, 3), "A") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_float_lost_gained_then_lost_counts_the_two_losses():
    """A on C8 over four updates: 80 h, 40 h, 60 h, 20 h. Window 0 to 3:
    80 / 8 = 10.0 -> 20 / 8 = 2.5, change (20 - 80) / 8 = -7.5.
    Pairs: -40 h (-5.0 wd), +20 h (+2.5 wd), -40 h (-5.0 wd): updates_with_loss = 2."""
    store = series(*[[activity("A", float_hr)] for float_hr in (80, 40, 60, 20)])
    assert float_values(float_erosion(store, 0, 3), "A") == pytest.approx((10.0, 2.5, -7.5, 2), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_float_lost_then_recovered_is_not_listed():
    """BACK on C8 over three updates: 80 h, 40 h, 80 h. Window 0 to 2: (80 - 80) / 8 = 0.0, removed by
    the last step although it lost 5.0 wd in the first pair. Window 0 to 1 lists it: -5.0 wd."""
    store = series(*[[activity("BACK", float_hr)] for float_hr in (80, 40, 80)])
    assert float_erosion(store, 0, 2).empty
    assert removed_codes(erosion_funnel(store, 0, 2)) == removed(went_down=["BACK"])
    assert float_values(float_erosion(store, 0, 1), "BACK") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_an_update_without_the_activity_breaks_the_two_pairs_around_it():
    """GONE on C8 over four updates: 80 h, absent, 60 h, 40 h (BASE keeps 40 h throughout).
    Window 0 to 3: in both ends with a float, 80 / 8 = 10.0 -> 40 / 8 = 5.0, change -5.0: listed.
    Pairs: (0, 1) and (1, 2) have no float on one side, not counted; (2, 3) -20 h (-2.5 wd):
    updates_with_loss = 1."""
    base = activity("BASE", 40)
    store = series([base, activity("GONE", 80)], [base], [base, activity("GONE", 60)], [base, activity("GONE", 40)])
    erosion = float_erosion(store, 0, 3)
    assert erosion["task_code"].tolist() == ["GONE"]
    assert float_values(erosion, "GONE") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_an_update_where_the_activity_is_complete_breaks_the_two_pairs_around_it():
    """REOPENED on C8 over four updates: 80 h, complete (its row still carrying 70 h), 60 h, 40 h.
    Window 0 to 3: open with a float at both ends, 10.0 -> 5.0, change (40 - 80) / 8 = -5.0: listed.
    A complete activity has no total float: pairs (0, 1) and (1, 2) are not counted (read from the row,
    80 -> 70 -> 60 would count two more); (2, 3) -20 h (-2.5 wd): updates_with_loss = 1."""
    store = series(
        [activity("REOPENED", 80)],
        [done("REOPENED", total_float_hr_cnt="70")],
        [activity("REOPENED", 60)],
        [activity("REOPENED", 40)],
    )
    assert float_values(float_erosion(store, 0, 3), "REOPENED") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_a_row_can_have_lost_float_in_no_pair_of_updates():
    """A on C8 over three updates: 80 h, blank, 40 h. Window 0 to 2: 10.0 -> 5.0, change -5.0: listed.
    Both pairs have the blank on one side, neither is counted: updates_with_loss = 0."""
    store = series([activity("A", 80)], [activity("A", "")], [activity("A", 40)])
    assert float_values(float_erosion(store, 0, 2), "A") == pytest.approx((10.0, 5.0, -5.0, 0), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_losses_below_the_rounding_in_each_pair_add_up_over_the_window():
    """A on C8 over three updates: 40 h, 39.97 h, 39.94 h.
    Each pair: -0.03 / 8 = -0.00375, rounded -0.0, not below 0: not counted, updates_with_loss = 0.
    Window 0 to 2: (39.94 - 40) / 8 = -0.0075, rounded -0.01: listed. total_float_d = 39.94 / 8 = 4.9925.
    (Ties at 0.04 h; 0.03 h and 0.06 h are on neither side of one.)"""
    store = series(*[[activity("A", float_hr)] for float_hr in (40, 39.97, 39.94)])
    assert float_values(float_erosion(store, 0, 2), "A") == pytest.approx((5.0, 4.9925, -0.01, 0), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_each_pair_is_read_in_days_of_its_own_later_update():
    """A over three updates: 40 h on C8, 39.955 h on C8, 39.91 h on C10 (0.045 h lost each time).
    Pair (0, 1), days of update 1 (C8): -0.045 / 8 = -0.005625, rounded -0.01: counted.
    Pair (1, 2), days of update 2 (C10): -0.045 / 10 = -0.0045, rounded -0.0: not counted.
    updates_with_loss = 1 (0 were every pair read on C10, 2 were each read on its earlier update).
    Window 0 to 2: float_before_d = 40 / 8 = 5.0; total_float_d = 39.91 / 10 = 3.991;
    change (39.91 - 40) / 10 = -0.009, rounded -0.01."""
    store = series([activity("A", 40)], [activity("A", 39.955)], [activity("A", 39.91, clndr_id="C10")])
    assert float_values(float_erosion(store, 0, 2), "A") == pytest.approx((5.0, 3.991, -0.01, 1), abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_the_float_before_is_read_on_the_first_update_of_the_window_not_on_the_oldest():
    """A on C8 over four updates: 120 h, 80 h, 80 h, 40 h.
    Window 1 to 3: float_before_d = 80 / 8 = 10.0 (15.0 in the oldest update), total_float_d = 5.0,
    change (40 - 80) / 8 = -5.0; pairs (1, 2) 0 and (2, 3) -5.0 wd: updates_with_loss = 1 (the loss of pair
    (0, 1) is before the window).
    Window 0 to 3: 15.0 -> 5.0, change (40 - 120) / 8 = -10.0, pairs -5.0, 0, -5.0: updates_with_loss = 2.
    Window 1 to 2: 80 h -> 80 h, nothing listed."""
    store = series(*[[activity("A", float_hr)] for float_hr in (120, 80, 80, 40)])
    assert float_values(float_erosion(store, 1, 3), "A") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)
    assert float_values(float_erosion(store, 0, 3), "A") == pytest.approx((15.0, 5.0, -10.0, 2), abs=TOLERANCE)
    assert float_erosion(store, 1, 2).empty


@pytest.mark.oracle("standard")
def test_the_later_update_is_the_last_of_the_window_not_the_latest_of_the_series():
    """A on C8 over three updates: 80 h, 40 h, 8 h; NEW appears in the third update only.
    Window 0 to 1: total_float_d = 40 / 8 = 5.0 (1.0 in the latest update), change -5.0, one pair:
    updates_with_loss = 1 (the loss of pair (1, 2) is after the window). The funnel starts from the one
    activity of update 1."""
    store = series([activity("A", 80)], [activity("A", 40)], [activity("A", 8), activity("NEW", 0)])
    assert float_values(float_erosion(store, 0, 1), "A") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)
    assert erosion_funnel(store, 0, 1).start == 1


# --- the funnel --------------------------------------------------------------------------------


def one_activity_per_class() -> SnapshotStore:
    """Two updates holding at least one activity of each class of the contract, named after its class."""
    earlier = [
        activity("LOST", 80),
        activity("SAME", 40),
        activity("GAINED", 40),
        activity("FINISHED", 40),
        activity("FINISHED_LOE", 40, task_type="TT_LOE"),
        activity("LOE", 80, task_type="TT_LOE"),
        done("REOPENED"),
        activity("BLANK_BEFORE", ""),
        activity("BLANK_AFTER", 40),
        activity("MILESTONE", 16, **FM),
        activity("DELETED", 80),
        activity("SUMMARY", 80, task_type="TT_WBS"),
    ]
    later = [
        activity("LOST", 40),
        activity("SAME", 40),
        activity("GAINED", 80),
        done("FINISHED"),
        done("FINISHED_LOE", task_type="TT_LOE"),
        activity("LOE", 40, task_type="TT_LOE"),
        active("REOPENED", total_float_hr_cnt="0"),
        activity("BLANK_BEFORE", 40),
        activity("BLANK_AFTER", ""),
        activity("MILESTONE", 8, **FM),
        activity("ADDED", 40),
        activity("SUMMARY", 40, task_type="TT_WBS"),
    ]
    return series(earlier, later)


@pytest.mark.oracle("standard")
def test_the_funnel_names_its_four_steps_and_what_each_removed():
    """The later update has 12 TASK rows, one a WBS summary (SUMMARY, never an activity): start = 11.
    DELETED is only in the earlier update and is never in the funnel.
    1. "not complete" removes FINISHED and FINISHED_LOE (complete comes first): 9 left.
    2. "not level of effort" removes LOE (80 h -> 40 h, a loss were it counted): 8 left.
    3. "with a total float in both updates" removes ADDED (not in the earlier update), REOPENED
       (complete there), BLANK_BEFORE and BLANK_AFTER (a blank float on one side): 4 left.
    4. "total float went down" removes SAME (40 h -> 40 h) and GAINED (40 h -> 80 h): 2 left,
       LOST (80 h -> 40 h) and MILESTONE (16 h -> 8 h)."""
    funnel = erosion_funnel(one_activity_per_class(), 0, 1)
    assert funnel.start == 11
    assert [step.label for step in funnel.steps] == STEP_LABELS
    assert [step.left for step in funnel.steps] == [9, 8, 4, 2]
    assert removed_codes(funnel) == removed(
        not_complete=["FINISHED", "FINISHED_LOE"],
        not_loe=["LOE"],
        float_in_both=["ADDED", "BLANK_AFTER", "BLANK_BEFORE", "REOPENED"],
        went_down=["GAINED", "SAME"],
    )
    assert sorted(funnel.rows["task_code"]) == ["LOST", "MILESTONE"]


@pytest.mark.oracle("standard")
def test_the_table_is_the_rows_the_funnel_leaves():
    """Same two updates. LOST on C8: 80 h -> 40 h, 10.0 -> 5.0, change -5.0.
    MILESTONE on C8: 16 h -> 8 h, 2.0 -> 1.0, change -1.0. Largest loss first: LOST, MILESTONE."""
    erosion = float_erosion(one_activity_per_class(), 0, 1)
    assert erosion["task_code"].tolist() == ["LOST", "MILESTONE"]
    assert float_values(erosion, "LOST") == pytest.approx((10.0, 5.0, -5.0, 1), abs=TOLERANCE)
    assert float_values(erosion, "MILESTONE") == pytest.approx((2.0, 1.0, -1.0, 1), abs=TOLERANCE)


# --- ordering, columns, empty result -------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_rows_are_sorted_largest_loss_first_and_renumbered():
    """On C8, in the file's order: SMALL 48 h -> 40 h (-1.0 wd), LARGE 80 h -> 40 h (-5.0 wd),
    KEPT 40 h -> 40 h (not listed), MEDIUM 60 h -> 40 h (-2.5 wd).
    float_change_wd ascending: LARGE, MEDIUM, SMALL; the index restarts at 0."""
    store = series(
        [activity("SMALL", 48), activity("LARGE", 80), activity("KEPT", 40), activity("MEDIUM", 60)],
        [activity("SMALL", 40), activity("LARGE", 40), activity("KEPT", 40), activity("MEDIUM", 40)],
    )
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["LARGE", "MEDIUM", "SMALL"]
    assert erosion["float_change_wd"].tolist() == pytest.approx([-5.0, -2.5, -1.0], abs=TOLERANCE)
    assert erosion.index.tolist() == [0, 1, 2]


@pytest.mark.oracle("standard")
def test_equal_losses_are_sorted_by_the_float_left():
    """On C8, both lose 40 h (-5.0 wd): HIGH 120 h -> 80 h keeps 10.0 days, LOW 40 h -> 0 h keeps 0.0.
    total_float_d ascending: LOW, HIGH (the file's order and the Activity ID order both say HIGH, LOW)."""
    store = series([activity("HIGH", 120), activity("LOW", 40)], [activity("HIGH", 80), activity("LOW", 0)])
    erosion = float_erosion(store, 0, 1)
    assert erosion["task_code"].tolist() == ["LOW", "HIGH"]
    assert erosion["total_float_d"].tolist() == pytest.approx([0.0, 10.0], abs=TOLERANCE)


@pytest.mark.oracle("standard")
def test_equal_losses_and_floats_are_sorted_by_activity_id():
    """On C8, B200, C300 and A100 (the file's order) all go from 80 h to 40 h: -5.0 wd, 5.0 days left.
    Activity ID ascending: A100, B200, C300."""
    codes = ["B200", "C300", "A100"]
    store = series([activity(code, 80) for code in codes], [activity(code, 40) for code in codes])
    assert float_erosion(store, 0, 1)["task_code"].tolist() == ["A100", "B200", "C300"]


@pytest.mark.oracle("standard")
def test_the_sort_reads_the_rounded_loss_of_the_table():
    """On C8. WIDE goes from 16.1 h to 16 h: -0.1 / 8 = -0.0125, rounded -0.01; 16 / 8 = 2.0 days left.
    NARROW goes from 8.07 h to 8 h: -0.07 / 8 = -0.00875, rounded -0.01; 8 / 8 = 1.0 day left.
    The table's float_change_wd is -0.01 for both, so the float left decides: NARROW (1.0), WIDE (2.0).
    (Sorted on the unrounded quotient WIDE would come first. Neither quotient is a tie.)"""
    store = series([activity("WIDE", 16.1), activity("NARROW", 8.07)], [activity("WIDE", 16), activity("NARROW", 8)])
    erosion = float_erosion(store, 0, 1)
    assert erosion["float_change_wd"].tolist() == pytest.approx([-0.01, -0.01], abs=TOLERANCE)
    assert erosion["task_code"].tolist() == ["NARROW", "WIDE"]


@pytest.mark.oracle("standard")
def test_the_columns_are_those_announced_the_identity_and_the_floats_first():
    """EROSION_COLUMNS starts with the Activity ID, name, WBS, then the float before, after, the change
    and the count of updates, and holds the standard activity columns and the two flags; the table has
    exactly these columns, in this order."""
    store = series([activity("A", 80)], [activity("A", 40)])
    assert EROSION_COLUMNS[: len(LEADING_COLUMNS)] == LEADING_COLUMNS
    assert set(EROSION_COLUMNS) >= OTHER_COLUMNS
    assert len(EROSION_COLUMNS) == len(set(EROSION_COLUMNS))
    assert list(float_erosion(store, 0, 1).columns) == EROSION_COLUMNS


@pytest.mark.oracle("standard")
def test_no_activity_lost_float_gives_an_empty_table_with_the_columns():
    """A keeps 40 h, B goes from 40 h to 80 h: no row, and the columns are still EROSION_COLUMNS."""
    store = series([activity("A", 40), activity("B", 40)], [activity("A", 40), activity("B", 80)])
    erosion = float_erosion(store, 0, 1)
    assert len(erosion) == 0
    assert list(erosion.columns) == EROSION_COLUMNS


@pytest.mark.oracle("standard")
def test_updates_with_loss_is_a_whole_number():
    """A count of updates: A 80 h -> 40 h -> 8 h lost float in 2 pairs, and the column is integer."""
    store = series(*[[activity("A", float_hr)] for float_hr in (80, 40, 8)])
    erosion = float_erosion(store, 0, 2)
    assert pd.api.types.is_integer_dtype(erosion["updates_with_loss"])
    assert erosion["updates_with_loss"].tolist() == [2]


@pytest.mark.oracle("standard")
def test_the_activity_columns_are_those_of_the_later_update():
    """SLAB in the earlier update: not started, named "Slab", 80 h remaining of 80 h, 80 h of float.
    In the later update: under way since Mon 2026-02-23 08:00, named "Slab level 1", 40 h remaining of
    120 h on C8, finishing Fri 2026-03-20 17:00, 40 h of float.
    The row reads the later update: remaining_d = 40 / 8 = 5.0, original_d = 120 / 8 = 15.0, the later
    name, status, start and finish; only float_before_d (80 / 8 = 10.0) comes from the earlier one."""
    earlier = todo("SLAB", task_name="Slab", total_float_hr_cnt="80")
    later = active(
        "SLAB",
        task_name="Slab level 1",
        total_float_hr_cnt="40",
        target_drtn_hr_cnt="120",
        early_end_date="2026-03-20 17:00",
    )
    row = float_erosion(series([earlier], [later]), 0, 1).set_index("task_code").loc["SLAB"]
    assert (row["task_name"], row["status"]) == ("Slab level 1", "In progress")
    assert (row["remaining_d"], row["original_d"]) == pytest.approx((5.0, 15.0), abs=TOLERANCE)
    assert (row["start"], row["finish"]) == (pd.Timestamp("2026-02-23 08:00"), pd.Timestamp("2026-03-20 17:00"))
    assert (row["float_before_d"], row["total_float_d"]) == pytest.approx((10.0, 5.0), abs=TOLERANCE)


# --- flags -------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_critical_and_longest_path_are_those_of_the_later_update():
    """The later file flags its longest path (driving_path_flag = Y), and no critical definition is
    written in it: critical = total float <= 0 (the model's default).
    DRIVING: 40 h -> 0 h, flagged in the later update: critical (0 h), on the path.
    FLAGGED: 80 h -> 40 h, flagged in the later update: not critical (40 h), on the path.
    BEFORE: 40 h -> 8 h, flagged in the earlier update only: not critical, not on the path.
    SIDE: 80 h -> 40 h, never flagged: not critical, not on the path."""
    store = series(
        [activity("DRIVING", 40), activity("FLAGGED", 80), activity("BEFORE", 40, **ON_PATH), activity("SIDE", 80)],
        [
            activity("DRIVING", 0, **ON_PATH),
            activity("FLAGGED", 40, **ON_PATH),
            activity("BEFORE", 8),
            activity("SIDE", 40),
        ],
    )
    flags = float_erosion(store, 0, 1).set_index("task_code").loc[["DRIVING", "FLAGGED", "BEFORE", "SIDE"]]
    assert flags["is_critical"].tolist() == [True, False, False, False]
    assert flags["on_longest_path"].tolist() == [True, True, False, False]


@pytest.mark.oracle("standard")
def test_a_later_update_that_flags_nothing_takes_the_recalculated_longest_path():
    """No activity carries P6's flag. A (80 h) then B (80 h), finish to start, is the recalculated
    longest path of the later update; C (80 h, alone) ends before it (the same network as
    test_longest_path_blind: longest_path gives A and B, "recalculated").
    Floats: A and B 8 h -> 0 h (-1.0 wd, critical), C 80 h -> 40 h (-5.0 wd, not critical).
    on_longest_path: A and B True, C False (read from the file's flag, all three would be False)."""
    links = [("A", "B", "FS", 0)]
    earlier = snap([activity("A", 8), activity("B", 8), activity("C", 80)], links, data_date=STATUS_DATES[0])
    later = snap([activity("A", 0), activity("B", 0), activity("C", 40)], links, data_date=STATUS_DATES[1])
    assert longest_path(later) == (["A", "B"], RECALCULATED)
    flags = float_erosion(SnapshotStore([earlier, later]), 0, 1).set_index("task_code").loc[["A", "B", "C"]]
    assert flags["on_longest_path"].tolist() == [True, True, False]
    assert flags["is_critical"].tolist() == [True, True, False]


# --- metamorphic relations -----------------------------------------------------------------------

FLOATS_HR = [-16, 0, 8, 24, 39.97, 40, 56, 80]


def random_activity(code: str, draw: random.Random) -> dict | None:
    """The activity ``code`` in a state drawn at random, on C8 or C10, a task or a level of effort:
    absent (None), complete, open without a float, or open with one of FLOATS_HR."""
    state = draw.choice(["absent", "complete", "blank", "open", "open", "open", "open"])
    columns = {
        "clndr_id": draw.choice(["C8", "C10"]),
        "task_type": draw.choice(["TT_Task", "TT_Task", "TT_Task", "TT_LOE"]),
    }
    if state == "absent":
        return None
    if state == "complete":
        return done(code, **columns)
    if state == "blank":
        return activity(code, "", **columns)
    return activity(code, draw.choice(FLOATS_HR), **columns)


def random_update(draw: random.Random) -> list[dict]:
    """BASE, always there with 40 h, so that no update is empty, then up to eight random activities."""
    drawn = [random_activity(f"A{i}", draw) for i in range(8)]
    return [activity("BASE", 40)] + [task for task in drawn if task is not None]


@cache
def random_series(seed: int) -> SnapshotStore:
    """Four random updates: activities come, go, finish, reopen, change calendar and type.
    Built once per seed: the tests read it and change nothing in it."""
    draw = random.Random(seed)
    return series(*[random_update(draw) for _ in STATUS_DATES])


def walking_series(seed: int, calendar: str, step_hr: int, steps: tuple[int, ...]) -> SnapshotStore:
    """Four updates of six activities on ``calendar``, always open: each starts at 40 h and moves at
    each update by ``step_hr`` hours times a number drawn from ``steps``."""
    draw = random.Random(seed)
    floats_hr = {f"A{i}": 40 for i in range(6)}
    updates = []
    for _ in STATUS_DATES:
        updates.append([activity(code, float_hr, clndr_id=calendar) for code, float_hr in floats_hr.items()])
        floats_hr = {code: float_hr + step_hr * draw.choice(steps) for code, float_hr in floats_hr.items()}
    return series(*updates)


def consecutive_changes(store: SnapshotStore, first: int, last: int) -> list[pd.Series]:
    """float_change_wd by Activity ID in each pair of consecutive updates of the window, oldest first."""
    return [
        float_erosion(store, i - 1, i).set_index("task_code")["float_change_wd"] for i in range(first + 1, last + 1)
    ]


# One calendar, and floats whose day value has at most 2 decimals, so that no rounding enters the sums:
# whole hours on C10 (tenths of a day), even hours on C8 (quarters of a day). A single hour on C8 is
# 0.125 day, a rounding tie, and two of them would not add up to the 0.25 of the window.
EXACT_GRIDS = [("C10", 1), ("C8", 2)]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", SEEDS)
def test_an_update_against_its_own_copy_at_a_later_date_lists_nothing(seed):
    """Metamorphic (a): three copies of one random update, a week apart. No float moved between any two
    of them, so every window gives the empty table, with its columns."""
    tasks = random_update(random.Random(seed))
    store = series(tasks, tasks, tasks)
    for first, last in [(0, 1), (1, 2), (0, 2)]:
        erosion = float_erosion(store, first, last)
        assert len(erosion) == 0
        assert list(erosion.columns) == EROSION_COLUMNS


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("calendar", "step_hr"), EXACT_GRIDS)
@pytest.mark.parametrize("seed", SEEDS)
def test_steady_erosion_over_a_window_is_the_sum_of_its_consecutive_losses(seed, calendar, step_hr):
    """Metamorphic (b): six activities that lose 1 to 20 steps of float at every update (EXACT_GRIDS:
    no rounding). Each is listed in every window, lost float in every pair of it, and its
    float_change_wd over the window is the sum of its float_change_wd in the consecutive pairs."""
    store = walking_series(seed, calendar, step_hr, steps=tuple(range(-20, 0)))
    codes = sorted(store[0].activities["task_code"])
    for first, last in WINDOWS:
        window = float_erosion(store, first, last).set_index("task_code")
        pairs = consecutive_changes(store, first, last)
        assert sorted(window.index) == codes
        assert (window["updates_with_loss"] == last - first).all()
        for code in codes:
            expected = sum(pair[code] for pair in pairs)
            assert window.loc[code, "float_change_wd"] == pytest.approx(expected, abs=TOLERANCE)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("calendar", "step_hr"), EXACT_GRIDS)
@pytest.mark.parametrize("seed", SEEDS)
def test_updates_with_loss_counts_the_consecutive_tables_that_list_the_activity(seed, calendar, step_hr):
    """Metamorphic (b), with gains: six activities, always open tasks, whose float goes up, down or
    stays at each update (EXACT_GRIDS: no rounding). For each row of a window, updates_with_loss is the
    number of consecutive pairs whose own table lists the activity, and the loss over the window is no
    larger than the sum of those losses (the gains between them only reduce it)."""
    store = walking_series(seed, calendar, step_hr, steps=(-12, -5, -1, 0, 0, 3, 8))
    for first, last in WINDOWS:
        window = float_erosion(store, first, last).set_index("task_code")
        pairs = consecutive_changes(store, first, last)
        for code in window.index:
            losses = [pair[code] for pair in pairs if code in pair.index]
            assert window.loc[code, "updates_with_loss"] == len(losses)
            assert window.loc[code, "float_change_wd"] >= sum(losses) - TOLERANCE


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", SEEDS)
def test_every_row_lost_float_in_no_more_updates_than_the_window_holds(seed):
    """Metamorphic (c): on any series and any window, every row has float_change_wd < 0 and
    0 <= updates_with_loss <= last - first (the number of pairs of the window)."""
    store = random_series(seed)
    for first, last in WINDOWS:
        erosion = float_erosion(store, first, last)
        assert (erosion["float_change_wd"] < 0).all()
        assert erosion["updates_with_loss"].between(0, last - first).all()


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", SEEDS)
def test_the_table_and_the_funnel_agree_on_any_series(seed):
    """On any series and any window: the funnel starts from the later update's activities, has the
    four steps, each step leaves what the one before left less what it removed, and the table holds
    the Activity IDs the funnel is left with, once each, numbered from 0."""
    store = random_series(seed)
    for first, last in WINDOWS:
        funnel = erosion_funnel(store, first, last)
        erosion = float_erosion(store, first, last)
        assert funnel.start == len(store[last].activities)
        assert [step.label for step in funnel.steps] == STEP_LABELS
        left = funnel.start
        for step in funnel.steps:
            left -= len(step.removed)
            assert step.left == left
        assert sorted(erosion["task_code"]) == sorted(funnel.rows["task_code"])
        assert len(erosion) == left
        assert erosion.index.tolist() == list(range(left))


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", SEEDS)
def test_rows_are_sorted_on_any_series(seed):
    """On any series and any window the rows are in the order of the contract: float_change_wd, then
    total_float_d, then Activity ID, all ascending."""
    store = random_series(seed)
    for first, last in WINDOWS:
        erosion = float_erosion(store, first, last)
        keys = list(zip(erosion["float_change_wd"], erosion["total_float_d"], erosion["task_code"], strict=True))
        assert keys == sorted(keys)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", SEEDS)
def test_an_added_activity_that_keeps_its_float_changes_no_other_row(seed):
    """Metamorphic (d): two random updates, then the same two with KEPT (24 h on C8 in both) added at
    the end of each. KEPT lost nothing and is not listed; every other row is unchanged.
    BASE carries P6's longest path flag in the later update, so that on_longest_path is read from the
    file: a recalculated path could move with any activity added to the network."""
    draw = random.Random(seed)
    earlier, later = random_update(draw), random_update(draw)
    later[0] = activity("BASE", 40, **ON_PATH)
    kept = activity("KEPT", 24)
    without_kept = float_erosion(series(earlier, later), 0, 1)
    with_kept = float_erosion(series([*earlier, kept], [*later, kept]), 0, 1)
    pd.testing.assert_frame_equal(with_kept, without_kept)
