"""Finishes to come: the finishes the plan asks for in the next weeks, beside the most the site ever finished in as
much working time.

Sources. GAO-16-89G, Schedule Assessment Guide, p. 144: "if on average 15 detail activities have been accomplished
per 2-week period yet forecasts imply that 30 detail activities need to be completed every 2 weeks to finish on time,
the schedule is most likely unrealistic." NDIA, Planning & Scheduling Excellence Guide v6.1, section 10.4.8: compare
"historical monthly completion rates to forecasted monthly completion rates", "Avoid including LOE, Summary tasks",
"Every task in the schedule has to be baselined for the chart to be useful." Gabai et al. (2026), IGLC 34, doi
10.24928/2026/0149: 116 / 35 = 331 %. The best window so far, the busiest window of the baseline, the two guards (two
windows of history, ten finishes) and the words are definitions of the project: their expected values are counted by
hand below.

The clock of every schedule here: calendar C8, Monday to Friday, 08:00-12:00 and 13:00-17:00, status date Monday
2026-06-29 08:00. Working day -1 is Friday 26 June, -60 is Monday 6 April (its one holiday, 3 April, is before), 1 is
Monday 29 June. A task starts at 08:00 and finishes at 17:00 of one day. The next 4 weeks end on Monday 2026-07-27
08:00: 20 working days, 9,600 working minutes. A past window of 20 working days holds the finishes of 20 days in a
row: its start is left out, its end is in it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

import numpy as np
import pandas as pd
import pytest
from conftest import baseline_box, read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from xerkit import FM, SM, clndr_data, done, snap, todo

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.completion_rate import pace
from xerscope.analysis.readings import PACE_LIMITS
from xerscope.analysis.schedule import finish_windows
from xerscope.app.base.session import BL_NONE

STATUS_DATE = "2026-06-29 08:00"
FOUR_WEEKS_MIN = 20 * 8 * 60  # 20 working days of 8 hours
STEADY_DAYS = range(-60, 0)  # one finish on each of the last 60 working days
COLUMNS = ["weeks", "until", "window_wd", "asked", "already_due", "asked_not_in_baseline", "last_window", "average",
           "best", "baseline_most", "asked_ratio", "pace_reading", "finished", "open_tasks", "history_wd"]  # fmt: skip
COUNTS = ["asked", "already_due", "asked_not_in_baseline", "last_window", "average", "best", "baseline_most",
          "finished", "open_tasks"]  # fmt: skip


def working_day(number: int) -> str:
    """The date of working day ``number``: -1 is the last one before the status date, 1 the first one from it."""
    offset = number if number < 0 else number - 1
    return str(np.busday_offset(STATUS_DATE[:10], offset))


def finished_on(days: Iterable[int], prefix: str = "F") -> list[dict]:
    """One complete task per number of ``days``, started at 08:00 and finished at 17:00 of that working day."""
    dates = [working_day(day) for day in days]
    return [
        done(f"{prefix}{i}", act_start_date=f"{date} 08:00", act_end_date=f"{date} 17:00")
        for i, date in enumerate(dates)
    ]


def open_until(finish: str, count: int = 1, prefix: str = "O", **fields) -> list[dict]:
    """``count`` tasks not started, forecast to finish at ``finish``."""
    start = f"{finish[:10]} 08:00"
    return [todo(f"{prefix}{i}", early_start_date=start, early_end_date=finish, **fields) for i in range(1, count + 1)]


def asked_tasks(count: int) -> list[dict]:
    """``count`` open tasks, O1, O2..., due on working day 5, Friday 3 July 17:00."""
    return open_until(f"{working_day(5)} 17:00", count)


def update_of(tasks: list[dict], **fields):
    return snap(tasks, data_date=STATUS_DATE, **fields)


def baseline_of(tasks: list[dict]) -> Baseline:
    """The baseline made of ``tasks``, a file of Monday 30 March 2026."""
    return Baseline.from_snapshot(snap(tasks, data_date="2026-03-30 08:00"))


def next_four_weeks(tasks: list[dict], baseline: Baseline | None = None, **fields) -> pd.Series:
    """The 4-week row of the pace of ``tasks`` at the status date."""
    rows = pace.pace_of_project(update_of(tasks, **fields), baseline)
    return rows.set_index("weeks").loc[4]


def sentence_of(tasks: list[dict], baseline: Baseline | None = None, **fields) -> str:
    return pace.pace_sentence(pace.pace_of_project(update_of(tasks, **fields), baseline))


# --- Published ratios ------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_thirty_asked_where_fifteen_were_done_every_two_weeks_is_twice_the_average():
    """Equivalence class, GAO-16-89G p. 144. Six blocks of 10 working days, 3 finishes on each of the first five days
    of a block: 90 finishes in 60 days. Average 90 x 10 / 60 = 15; any 10 days in a row hold 15; ratio 30 / 15 = 2."""
    days = [day + offset for day in range(-60, 0, 10) for offset in range(5) for _ in range(3)]
    rows = pace.pace_of_project(update_of(finished_on(days) + asked_tasks(30)), None, windows=(2,))
    assert rows["weeks"].tolist() == [2]
    row = rows.iloc[0]
    assert (row["asked"], row["average"], row["best"], row["last_window"]) == (30, pytest.approx(15), 15, 15)
    assert row["asked_ratio"] == pytest.approx(2.0)
    assert row["pace_reading"] == "Never held"


@pytest.mark.oracle("standard")
def test_a_peak_of_116_against_35_a_month_is_331_per_cent():
    """Equivalence class, Gabai et al. 2026: "331%", 116 / 35. Three blocks of 20 working days, 7 finishes on each of
    the first five days of a block: 105 finishes in 60 days. Average 105 x 20 / 60 = 35; ratio 116 / 35 = 3.314."""
    days = [day + offset for day in range(-60, 0, 20) for offset in range(5) for _ in range(7)]
    row = next_four_weeks(finished_on(days) + asked_tasks(116))
    assert (row["asked"], row["average"], row["best"]) == (116, pytest.approx(35), 35)
    assert row["asked_ratio"] == pytest.approx(3.314, abs=0.0005)


# --- The window to come ----------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_one_row_per_window_with_its_end_and_its_working_days():
    """Equivalence class, by hand: 28, 56 and 91 calendar days after 29 June 08:00; 4, 8 and 13 times 5
    working days."""
    rows = pace.pace_of_project(update_of(finished_on(STEADY_DAYS)), None)
    assert rows.columns.tolist() == COLUMNS
    assert rows["weeks"].tolist() == [4, 8, 13]
    assert [str(until) for until in rows["until"]] == [
        "2026-07-27 08:00:00", "2026-08-24 08:00:00", "2026-09-28 08:00:00",
    ]  # fmt: skip
    assert rows["window_wd"].tolist() == pytest.approx([20, 40, 65])


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("finish", "asked", "reading"),
    [("2026-07-27 08:00", 1, "Held before"), ("2026-07-27 08:01", 0, "Nothing asked")],
)
def test_the_end_of_the_window_is_in_it(finish, asked, reading):
    """Boundary, by hand: 29 June 08:00 plus 28 days is 27 July 08:00. That minute is asked, the next one is not. One
    asked against a best of 20 was held before."""
    row = next_four_weeks(finished_on(STEADY_DAYS) + open_until(finish))
    assert (row["asked"], row["pace_reading"]) == (asked, reading)


@pytest.mark.oracle("standard")
def test_nothing_is_asked_of_a_site_with_nothing_open():
    """Equivalence class, by hand: the 60 tasks are complete, so no window asks for one."""
    rows = pace.pace_of_project(update_of(finished_on(STEADY_DAYS)), None)
    assert rows["asked"].tolist() == [0, 0, 0]
    assert rows["pace_reading"].tolist() == ["Nothing asked"] * 3


# --- The best window so far ------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("asked", "reading"), [(20, "Held before"), (21, "Never held")])
def test_asking_for_the_best_so_far_was_held_and_one_more_never(asked, reading):
    """Boundary, by hand: one finish a day, so 20 working days hold 20."""
    row = next_four_weeks(finished_on(STEADY_DAYS) + asked_tasks(asked))
    assert (row["asked"], row["best"], row["pace_reading"]) == (asked, 20, reading)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("first_day", "best"), [(-21, 5), (-20, 10)])
def test_a_past_window_holds_twenty_working_days_its_start_left_out(first_day, best):
    """Boundary, by hand: 5 finishes on ``first_day`` and 5 on day -1. Days -21 to -1 are 21 days: 5 at most. Days -20
    to -1 are 20: all 10."""
    row = next_four_weeks(finished_on([first_day] * 5 + [-1] * 5))
    assert row["best"] == best


@pytest.mark.oracle("standard")
def test_the_best_window_may_start_on_any_day():
    """Equivalence class, by hand: 6 finishes on day -21 and 6 on day -20 are 12 in two days; blocks of 20 days counted
    back from the status date would see 6 and 6. The last window, days -20 to -1, holds the second 6."""
    row = next_four_weeks(finished_on([-60] + [-21] * 6 + [-20] * 6))
    assert (row["best"], row["last_window"]) == (12, 6)


@pytest.mark.oracle("standard")
def test_sixty_finishes_typed_on_one_date_read_as_held():
    """Equivalence class, by hand: the stated limit of a count of dates. All 60 on Friday 26 June: best 60, 21 asked."""
    row = next_four_weeks(finished_on([-1] * 60) + asked_tasks(21))
    assert (row["best"], row["pace_reading"]) == (60, "Held before")


@pytest.mark.oracle("standard")
def test_a_shutdown_to_come_shortens_the_past_windows_too():
    """Equivalence class, by hand: 6 to 17 July off on the project calendar. The 4 weeks hold 29 June to 3 July and 20
    to 24 July, 10 working days; 10 past days hold 10 finishes at most; average 60 x 10 / 60 = 10; ratio 15 / 10."""
    from_6_to_17_july = tuple(range(46209, 46221))  # P6 day numbers: 46115 is 2026-04-03, 94 days before 6 July
    shutdown = clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], from_6_to_17_july)
    calendar = {"clndr_id": "9", "clndr_name": "Shutdown", "day_hr_cnt": "8", "week_hr_cnt": "40",
                "clndr_data": shutdown}  # fmt: skip
    tasks = finished_on(STEADY_DAYS) + asked_tasks(15)
    row = next_four_weeks(tasks, calendars=[calendar], project={"clndr_id": "9"})
    assert row["window_wd"] == pytest.approx(10)
    assert (row["best"], row["last_window"], row["average"]) == (10, 10, pytest.approx(10))
    assert row["asked_ratio"] == pytest.approx(1.5)
    assert row["pace_reading"] == "Never held"


@pytest.mark.oracle("standard")
def test_the_same_weeks_without_the_shutdown_were_held_before():
    """Equivalence class, by hand: the pair of the test above. 20 working days, best 20, 15 asked."""
    row = next_four_weeks(finished_on(STEADY_DAYS) + asked_tasks(15))
    assert (row["window_wd"], row["best"], row["pace_reading"]) == (pytest.approx(20), 20, "Held before")


# --- The tasks counted -----------------------------------------------------------------------------------------------

NOT_COUNTED = [
    *open_until(f"{working_day(2)} 17:00", prefix="MO", **FM),
    *open_until(f"{working_day(2)} 17:00", prefix="L", task_type="TT_LOE"),
    *open_until(f"{working_day(2)} 17:00", prefix="W", task_type="TT_WBS"),
    *[row | FM for row in finished_on([-1], prefix="MF")],
    done("LATER", act_start_date=f"{working_day(-1)} 08:00", act_end_date="2026-06-30 17:00"),
    done("UNDATED", act_start_date=f"{working_day(-1)} 08:00", act_end_date="", early_end_date=""),
]
TWO_OPEN = open_until(f"{working_day(3)} 17:00", prefix="A") + open_until(f"{working_day(-1)} 17:00", prefix="B")


@pytest.mark.oracle("standard")
def test_milestones_level_of_effort_and_summaries_are_out_of_both_sides():
    """Equivalence class, PASEG 10.4.8 ("Avoid including LOE, Summary tasks"), by hand: 2 tasks open, one due on day 3
    and one since 26 June; 60 finished. The open and the finished milestone, the LOE, the WBS summary, the finish
    dated the day after the status date and the complete task without a finish are in neither count."""
    row = next_four_weeks(finished_on(STEADY_DAYS) + TWO_OPEN + NOT_COUNTED)
    assert (row["asked"], row["already_due"], row["open_tasks"]) == (2, 1, 2)
    assert (row["finished"], row["best"], row["last_window"]) == (60, 20, 20)


@pytest.mark.oracle("standard")
def test_the_note_counts_the_complete_tasks_without_a_usable_finish():
    """Equivalence class, by hand: a finish dated 30 June, after the status date, and a blank one make 2. The
    blank one has no date at all, and is not an open task."""
    note = pace.left_out_note(update_of(finished_on(STEADY_DAYS) + TWO_OPEN + NOT_COUNTED))
    assert note == ("Left out of the counts: 2 complete tasks without an actual finish on or before the status date.")


@pytest.mark.oracle("standard")
def test_an_open_task_without_a_finish_is_not_asked_and_the_note_counts_it():
    """Equivalence class, by hand: three open tasks without a date, nothing else open."""
    undated = [todo(code, early_start_date="", early_end_date="") for code in ("O1", "O2", "O3")]
    update = update_of(finished_on(STEADY_DAYS) + undated)
    assert pace.pace_of_project(update, None)["asked"].tolist() == [0, 0, 0]
    assert pace.left_out_note(update) == "Left out of the counts: 3 open tasks without a finish."


@pytest.mark.oracle("standard")
def test_there_is_no_note_when_nothing_was_left_out():
    """Equivalence class: every open task has a finish, every complete one an actual finish before the status date."""
    assert pace.left_out_note(update_of(finished_on(STEADY_DAYS) + asked_tasks(2))) == ""


# --- The average and the two guards ----------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_two_windows_of_history_are_enough_to_compare():
    """Boundary, by hand: 10 finishes on day -40, so 40 working days of history, 2 x 20. Average 10 x 20 / 40 = 5;
    ratio 11 / 5 = 2.2; 11 asked against a best of 10."""
    row = next_four_weeks(finished_on([-40] * 10) + asked_tasks(11))
    assert row["history_wd"] == pytest.approx(40)
    assert (row["average"], row["asked_ratio"]) == (pytest.approx(5), pytest.approx(2.2))
    assert row["pace_reading"] == "Never held"


@pytest.mark.oracle("standard")
def test_one_day_less_of_history_is_too_early_to_compare():
    """Boundary, by hand: the same 10 finishes on day -39: 39 working days of history for the 40 needed."""
    row = next_four_weeks(finished_on([-39] * 10) + asked_tasks(11))
    assert row["history_wd"] == pytest.approx(39)
    assert pd.isna(row["average"])
    assert pd.isna(row["asked_ratio"])
    assert row["pace_reading"] == "Too early to compare"


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("finished", "asked", "best", "reading"),
    [(10, 11, 9, "Never held"), (9, 11, 8, "Too few to compare"), (10, 10, 9, "Never held")],
)
def test_ten_finishes_are_needed_on_each_side(finished, asked, best, reading):
    """Boundary, by hand: one finish on day -60 and the others on day -1, so the best window holds all but one."""
    row = next_four_weeks(finished_on([-60] + [-1] * (finished - 1)) + asked_tasks(asked))
    assert (row["finished"], row["asked"], row["best"], row["pace_reading"]) == (finished, asked, best, reading)


@pytest.mark.oracle("standard")
def test_nine_finishes_asked_are_too_few_even_when_ten_were_made():
    """Boundary, by hand: 5 finishes on day -60 and 5 on day -1 are 10 made and 5 at best; 9 are asked, one short."""
    row = next_four_weeks(finished_on([-60] * 5 + [-1] * 5) + asked_tasks(9))
    assert (row["finished"], row["asked"], row["best"]) == (10, 9, 5)
    assert row["pace_reading"] == "Too few to compare"


@pytest.mark.oracle("standard")
def test_a_site_that_finished_nothing_has_no_ratio():
    """Equivalence class, by hand: one task under way since day -60, no finish. Average 0 x 20 / 60 = 0, and 11 / 0
    is no ratio."""
    under_way = todo("U", status_code="TK_Active", act_start_date=f"{working_day(-60)} 08:00",
                     early_end_date="2026-12-18 17:00")  # fmt: skip
    row = next_four_weeks([under_way, *asked_tasks(11)])
    assert (row["average"], row["best"], row["finished"]) == (pytest.approx(0), 0, 0)
    assert pd.isna(row["asked_ratio"])
    assert row["pace_reading"] == "Too few to compare"


@pytest.mark.oracle("standard")
def test_a_site_that_started_nothing_has_no_history():
    """Equivalence class, by hand: 11 open tasks, none started."""
    row = next_four_weeks(asked_tasks(11))
    assert (row["history_wd"], row["pace_reading"]) == (0, "Too early to compare")
    assert pd.isna(row["average"])


@pytest.mark.oracle("standard")
def test_a_first_start_dated_after_the_status_date_is_no_history():
    """Equivalence class, by hand: the only actual start is dated 30 June, the day after the status date."""
    ahead = todo("U", status_code="TK_Active", act_start_date="2026-06-30 08:00", early_end_date="2026-12-18 17:00")
    tasks = [ahead, *asked_tasks(11)]
    row = next_four_weeks(tasks)
    assert (row["history_wd"], row["pace_reading"]) == (0, "Too early to compare")
    assert sentence_of(tasks).endswith("Too early to compare: 0 working days of history, 40 are needed.")


# --- The baseline beside it ------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("planned", "reading"), [(21, "Planned, never held"), (20, "Never held, nor planned")])
def test_the_busiest_window_of_the_baseline_tells_a_planned_ramp_from_a_wave(planned, reading):
    """Decision table, by hand: 21 asked against a best of 20. The baseline holds ``planned`` finishes on one day."""
    row = next_four_weeks(finished_on(STEADY_DAYS) + asked_tasks(21), baseline_of(asked_tasks(planned)))
    assert (row["asked"], row["best"], row["baseline_most"]) == (21, 20, planned)
    assert row["asked_not_in_baseline"] == 21 - planned  # O21 is not in the baseline of 20
    assert row["pace_reading"] == reading


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("has_planned_dates", [False, True])
def test_without_a_baseline_the_word_stops_at_never_held(has_planned_dates):
    """Decision table: no baseline, then the planned dates of the update itself, which are no baseline."""
    update = update_of(finished_on(STEADY_DAYS) + asked_tasks(21))
    baseline = Baseline.planned(update) if has_planned_dates else None
    row = pace.pace_of_project(update, baseline).set_index("weeks").loc[4]
    assert pd.isna(row["baseline_most"])
    assert pd.isna(row["asked_not_in_baseline"])
    assert row["pace_reading"] == "Never held"


@pytest.mark.oracle("standard")
def test_milestones_and_level_of_effort_are_out_of_the_baseline_too():
    """Equivalence class, PASEG 10.4.8, by hand: 20 tasks, a start milestone and an LOE finish on one day: 20."""
    day = f"{working_day(5)} 17:00"
    others = open_until(day, prefix="M", **SM) + open_until(day, prefix="L", task_type="TT_LOE")
    row = next_four_weeks(finished_on(STEADY_DAYS) + asked_tasks(21), baseline_of(asked_tasks(20) + others))
    assert row["baseline_most"] == 20


@pytest.mark.oracle("standard")
def test_the_finishes_asked_that_the_baseline_lacks_are_counted_and_said():
    """Equivalence class, PASEG 10.4.8 ("Every task in the schedule has to be baselined"), by hand: the baseline holds
    16 of the 21 tasks asked and 4 deleted since, 20 finishes on one day. 21 - 16 = 5 are not in it."""
    deleted = open_until(f"{working_day(5)} 17:00", 4, prefix="DELETED")
    baseline = baseline_of(asked_tasks(16) + deleted)
    tasks = finished_on(STEADY_DAYS) + asked_tasks(21)
    row = next_four_weeks(tasks, baseline)
    assert (row["baseline_most"], row["asked_not_in_baseline"]) == (20, 5)
    assert row["pace_reading"] == "Never held, nor planned"
    assert sentence_of(tasks, baseline) == (
        "The next 4 weeks ask for 21 finishes. The most the site finished in as much working time is 20, its average "
        "20. The baseline never asked for more than 20. 5 of the finishes asked are of tasks it does not hold."
    )


@pytest.mark.oracle("standard")
def test_one_finish_asked_that_the_baseline_lacks_is_said_in_the_singular():
    """Boundary, by hand: 21 asked, the baseline holds O1 to O20: 1 is not in it."""
    said = sentence_of(finished_on(STEADY_DAYS) + asked_tasks(21), baseline_of(asked_tasks(20)))
    assert said.endswith("more than 20. 1 of the finishes asked is of a task it does not hold.")


# --- The words -------------------------------------------------------------------------------------------------------

TWO_WINDOWS_MIN = 2 * FOUR_WEEKS_MIN


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("asked", "best", "finished", "history", "length", "baseline_most", "reading"),
    [
        (0, 20, 60, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, 21, "Nothing asked"),
        (21, 0, 60, TWO_WINDOWS_MIN, 0, 21, "No working day"),
        (20, 20, 60, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, 21, "Held before"),
        (21, 20, 60, TWO_WINDOWS_MIN - 1, FOUR_WEEKS_MIN, 21, "Too early to compare"),
        (21, 8, 9, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, 21, "Too few to compare"),
        (21, 20, 60, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, None, "Never held"),
        (21, 20, 60, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, 21, "Planned, never held"),
        (21, 20, 60, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, 20, "Never held, nor planned"),
    ],
)
def test_each_line_of_the_reading_table_gives_its_word(asked, best, finished, history, length, baseline_most, reading):
    """Decision table, one call per line of the table."""
    assert pace.pace_reading(asked, best, finished, history, length, baseline_most) == reading


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("asked", "best", "finished", "history", "length", "baseline_most", "reading"),
    [
        (0, 0, 0, 0, 0, None, "Nothing asked"),
        (5, 5, 5, 0, 0, None, "No working day"),
        (5, 5, 5, 0, FOUR_WEEKS_MIN, None, "Held before"),
        (5, 4, 5, 0, FOUR_WEEKS_MIN, None, "Too early to compare"),
        (5, 4, 5, TWO_WINDOWS_MIN, FOUR_WEEKS_MIN, None, "Too few to compare"),
    ],
)
def test_the_first_line_that_applies_wins(asked, best, finished, history, length, baseline_most, reading):
    """Decision table, the order of the lines: every later line of the table applies too, down to "Never held"."""
    assert pace.pace_reading(asked, best, finished, history, length, baseline_most) == reading


STEADY_SENTENCE = (
    "The next 4 weeks ask for 21 finishes. The most the site finished in as much working time is 20, its average 20. "
)


@pytest.mark.oracle("standard")
def test_the_sentence_says_what_was_held_before():
    """Equivalence class, by hand: 20 asked, best 20, average 60 x 20 / 60 = 20."""
    assert sentence_of(finished_on(STEADY_DAYS) + asked_tasks(20)) == (
        "The next 4 weeks ask for 20 finishes. The most the site finished in as much working time is 20, its average "
        "20. Held before."
    )


@pytest.mark.oracle("standard")
def test_the_sentence_says_what_the_baseline_planned():
    """Equivalence class, by hand: 21 on one day in the baseline."""
    said = sentence_of(finished_on(STEADY_DAYS) + asked_tasks(21), baseline_of(asked_tasks(21)))
    assert said == STEADY_SENTENCE + "The baseline asked for up to 21: planned, but not held yet."


@pytest.mark.oracle("standard")
def test_the_sentence_names_no_missing_task_when_the_baseline_holds_them_all():
    """Equivalence class, by hand: the baseline holds the 21 tasks, 20 on one day and O21 on Friday 27 November, far
    from them: 20 at most, and none of the 21 is missing from it."""
    baseline = baseline_of(asked_tasks(20) + [todo("O21", early_end_date="2026-11-27 17:00")])
    said = sentence_of(finished_on(STEADY_DAYS) + asked_tasks(21), baseline)
    assert said == STEADY_SENTENCE + "The baseline never asked for more than 20."


@pytest.mark.oracle("standard")
def test_the_sentence_says_that_there_is_no_baseline():
    said = sentence_of(finished_on(STEADY_DAYS) + asked_tasks(21))
    assert said == STEADY_SENTENCE + "No baseline to say whether it was planned."


@pytest.mark.oracle("standard")
def test_the_sentence_says_how_much_history_is_missing_and_no_average():
    """Boundary, by hand: 10 finishes on day -39; twice 20 working days are needed. The average is blank: not said."""
    said = sentence_of(finished_on([-39] * 10) + asked_tasks(11))
    assert said.startswith(
        "The next 4 weeks ask for 11 finishes. The most the site finished in as much working time is 10"
    )
    assert said.endswith("Too early to compare: 39 working days of history, 40 are needed.")
    assert "average" not in said


@pytest.mark.oracle("standard")
def test_the_sentence_never_rounds_the_history_up_to_what_is_needed():
    """Boundary, by hand: 10 finishes at 17:00 of day -40, the first start at 13:00 of that day: 39 days and a half of
    history, said as 39 for the 40 needed."""
    afternoon = [task | {"act_start_date": f"{working_day(-40)} 13:00"} for task in finished_on([-40] * 10)]
    tasks = afternoon + asked_tasks(11)
    assert next_four_weeks(tasks)["history_wd"] == pytest.approx(39.5)
    assert sentence_of(tasks).endswith("Too early to compare: 39 working days of history, 40 are needed.")


@pytest.mark.oracle("standard")
def test_the_sentence_says_how_many_finishes_are_needed():
    """Boundary, by hand: 9 finishes, 8 of them on one day; average 9 x 20 / 60 = 3."""
    assert sentence_of(finished_on([-60] + [-1] * 8) + asked_tasks(11)) == (
        "The next 4 weeks ask for 11 finishes. The most the site finished in as much working time is 8, its average 3. "
        "Too few to compare: ten finishes are needed on each side."
    )


@pytest.mark.oracle("standard")
def test_the_sentence_says_when_nothing_is_asked():
    assert sentence_of(finished_on(STEADY_DAYS)) == "The next 4 weeks ask for no finish."


CLOSED_FOR_FOUR_WEEKS = {  # 29 June to 24 July off on the project calendar: P6 day numbers 46202 to 46227
    "calendars": [
        {
            "clndr_id": "9",
            "clndr_name": "Closed",
            "day_hr_cnt": "8",
            "week_hr_cnt": "40",
            "clndr_data": clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], tuple(range(46202, 46228))),
        }
    ],
    "project": {"clndr_id": "9"},
}


@pytest.mark.oracle("standard")
def test_four_weeks_without_a_working_day_have_no_pace():
    """Boundary, by hand: 29 June to 24 July off on the project calendar, and the window ends on 27 July at 08:00: no
    working minute. One finish is asked, no past window can hold as little time, and there is no ratio."""
    tasks = finished_on(STEADY_DAYS) + asked_tasks(1)
    row = next_four_weeks(tasks, **CLOSED_FOR_FOUR_WEEKS)
    assert (row["asked"], row["window_wd"], row["best"], row["pace_reading"]) == (1, 0, 0, "No working day")
    assert pd.isna(row["asked_ratio"])
    said = sentence_of(tasks, **CLOSED_FOR_FOUR_WEEKS)
    assert said == "The project calendar has no working day in the next 4 weeks."


@pytest.mark.oracle("standard")
def test_a_site_not_started_with_four_weeks_closed_has_no_average():
    """Boundary, by hand: no actual start and no working minute to come: 0 finishes x 0 / 0 is no average."""
    row = next_four_weeks(asked_tasks(1), **CLOSED_FOR_FOUR_WEEKS)
    assert (row["history_wd"], row["window_wd"], row["pace_reading"]) == (0, 0, "No working day")
    assert pd.isna(row["average"])


# --- Relations that hold on any schedule -----------------------------------------------------------------------------


def _twice(tasks: list[dict]) -> list[dict]:
    return tasks + [task | {"task_code": f"SECOND-{task['task_code']}"} for task in tasks]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("planned", [21, 20])
def test_every_task_twice_doubles_the_counts_and_keeps_the_ratio_and_the_word(planned):
    """Metamorphic relation: a schedule that holds each task twice, in the update and in the baseline."""
    tasks, plan = finished_on(STEADY_DAYS) + asked_tasks(21), asked_tasks(planned)
    once = next_four_weeks(tasks, baseline_of(plan))
    twice = next_four_weeks(_twice(tasks), baseline_of(_twice(plan)))
    assert twice[COUNTS].tolist() == pytest.approx([2 * count for count in once[COUNTS]])
    assert twice["asked_ratio"] == pytest.approx(once["asked_ratio"])
    assert twice["pace_reading"] == once["pace_reading"]
    assert (twice["window_wd"], twice["history_wd"]) == (once["window_wd"], once["history_wd"])


def _a_week_later(tasks: list[dict]) -> list[dict]:
    """``tasks`` with every date 7 days later."""

    def moved(value):
        is_date = isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", value)
        return (pd.Timestamp(value) + pd.Timedelta(days=7)).strftime("%Y-%m-%d %H:%M") if is_date else value

    return [{field: moved(value) for field, value in task.items()} for task in tasks]


@pytest.mark.oracle("property")
def test_the_same_schedule_a_week_later_reads_the_same():
    """Metamorphic relation: every date and the status date 7 days later. The one holiday of the calendar, 3 April,
    is before the first task in both."""
    tasks, plan = finished_on(STEADY_DAYS) + asked_tasks(21), asked_tasks(20)
    here = pace.pace_of_project(update_of(tasks), baseline_of(plan))
    later = pace.pace_of_project(
        snap(_a_week_later(tasks), data_date="2026-07-06 08:00"), baseline_of(_a_week_later(plan))
    )
    assert (later["until"] - here["until"]).tolist() == [pd.Timedelta(days=7)] * 3
    pd.testing.assert_frame_equal(later.drop(columns="until"), here.drop(columns="until"))


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("days_elapsed", [55, 65])
def test_a_plan_kept_to_the_day_never_asks_for_more_than_was_planned(seed, days_elapsed):
    """Property: when every task was done on its day and the others keep theirs, the window to come is one of the
    windows of the baseline; no task here finishes on a day off (the test below has some). 300 tasks of one day, on
    days drawn between 0 and 120 working days after 6 April, the most near the 90th: a ramp. Counted day by day outside
    xerscope, the 4 weeks ask for more than the best so far in these twelve cases (seed 0 on day 55: 68 asked, best 39,
    96 at most in the plan), so the word is never empty."""
    days = np.random.default_rng(seed).triangular(0, 90, 120, size=300).astype(int)
    dates = np.busday_offset("2026-04-06", days)
    status_date = np.busday_offset("2026-04-06", days_elapsed)
    tasks = []
    for i, date in enumerate(dates):
        start, finish = f"{date} 08:00", f"{date} 17:00"
        if date < status_date:
            tasks.append(done(f"T{i}", act_start_date=start, act_end_date=finish))
        else:
            tasks.append(todo(f"T{i}", early_start_date=start, early_end_date=finish))
    update = snap(tasks, data_date=f"{status_date} 08:00")
    rows = pace.pace_of_project(update, Baseline.from_snapshot(update))
    assert (rows["asked"] <= rows["baseline_most"]).all()
    assert "Never held, nor planned" not in rows["pace_reading"].tolist()
    assert rows["pace_reading"].tolist()[0] == "Planned, never held"


@pytest.mark.oracle("standard")
def test_a_finish_on_the_day_off_that_follows_the_status_date_is_asked_but_in_no_window_that_starts_there():
    """Boundary, by hand: the stated limit of the relation above. Status date Friday 26 June 17:00; the plan, kept to
    the day, is its own baseline. It finishes 3 tasks on Saturday 27 June, a day off, one on each of the working days 1
    to 19 and 10 on day 20, Friday 24 July. All 3 + 19 + 10 = 32 are asked by 24 July 17:00. On the clock of the
    project the Saturday is the status date itself, the start left out: days 1 to 20 hold 29, days 0 to 19 hold 22."""
    saturday = open_until("2026-06-27 17:00", 3, prefix="SATURDAY")
    one_a_day = [task for day in range(1, 20) for task in open_until(f"{working_day(day)} 17:00", prefix=f"D{day}-")]
    last_day = open_until(f"{working_day(20)} 17:00", 10, prefix="LAST")
    update = snap(finished_on(range(-60, -50)) + saturday + one_a_day + last_day, data_date="2026-06-26 17:00")
    row = pace.pace_of_project(update, Baseline.from_snapshot(update)).set_index("weeks").loc[4]
    assert (row["asked"], row["best"], row["baseline_most"], row["asked_not_in_baseline"]) == (32, 10, 29, 0)
    assert row["pace_reading"] == "Never held, nor planned"
    assert any("in the time off right after the status date" in limit for limit in PACE_LIMITS)


# --- The windows by themselves ---------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_positions_are_working_minutes_from_the_status_date():
    """Equivalence class, by hand: the end of Friday 26 June is the status date in working time; a day is 480 minutes.
    A blank date has no position."""
    dates = pd.Series(pd.to_datetime(["2026-06-25 17:00", "2026-06-26 17:00", None, "2026-06-29 17:00"]))
    assert finish_windows.finish_positions(update_of(asked_tasks(1)), dates).tolist() == [-480, 0, 480]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("positions", "length", "most"),
    [([0, 480], 480, 1), ([0, 480], 481, 2), ([480, 0, 480], 480, 2), ([], 480, 0), ([0, 0], 0, 0), ([0, 0], -480, 0)],
)
def test_the_most_in_a_window_leaves_its_start_out(positions, length, most):
    """Boundary, by hand: a window (x - length, x]. 480 minutes apart, two finishes are in one of 481, not of 480."""
    assert finish_windows.most_in_window(pd.Series(positions, dtype="int64"), length) == most


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("weeks", "working_days"), [(2, 10), (4, 20), (13, 65)])
def test_a_window_lasts_the_working_minutes_of_its_weeks(weeks, working_days):
    """Equivalence class, by hand: 5 days a week of 480 minutes."""
    assert finish_windows.window_length(update_of(asked_tasks(1)), weeks) == working_days * 480


@pytest.mark.oracle("standard")
def test_discrete_tasks_leave_out_milestones_and_level_of_effort():
    """Equivalence class, PASEG 10.4.8: both kinds of milestone and the LOE go, the task and the open one stay."""
    day = f"{working_day(5)} 17:00"
    tasks = [
        *finished_on([-1]),
        *asked_tasks(1),
        *open_until(day, prefix="S", **SM),
        *open_until(day, prefix="M", **FM),
        *open_until(day, prefix="L", task_type="TT_LOE"),
    ]
    assert finish_windows.discrete_tasks(update_of(tasks).by_code).index.tolist() == ["F0", "O1"]


# --- The page --------------------------------------------------------------------------------------------------------


def _page(sample_dir, monkeypatch, has_baseline: bool) -> AppTest:
    """Finishes to come on the latest update of the demo, against its first update or no baseline."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    if not has_baseline:
        baseline_box(at).set_value(BL_NONE).run()
    at.switch_page("views/progress/pace.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _table(at: AppTest) -> pd.DataFrame:
    return next(frame.value for frame in at.dataframe if "pace_reading" in frame.value)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("has_baseline", [True, False])
def test_the_page_reads_the_three_windows_of_the_demo(sample_dir, monkeypatch, has_baseline):
    """Equivalence class, counted in the text of the demo's last file: status date Monday 2026-10-19 08:00, 7-day week.
    Milestones and LOE apart, 5 open tasks finish by 16 November. Finished: 15, 25 and 28 September, 6 and 14 October
    (a sixth is dated the 21st, after the status date); 28 days in a row hold 4 of the 5, as 15 September and 14
    October are 29 days apart. First start on 31 August: 49 days, and 2 x 28 = 56 are needed."""
    at = _page(sample_dir, monkeypatch, has_baseline)
    assert [title.value for title in at.title] == ["Finishes to come"]
    table = _table(at)
    assert table["weeks"].tolist() == [4, 8, 13]
    row = table.set_index("weeks").loc[4]
    assert (row["asked"], row["best"], row["pace_reading"]) == (5, 4, "Too early to compare")
    said = [info.value.replace("\\", "") for info in at.info]
    assert any("Too early to compare: 49 working days of history, 56 are needed." in text for text in said), said


@pytest.mark.oracle("standard")
def test_the_page_follows_the_update_chosen(sample_dir, monkeypatch):
    """State transition: the latest update, then the one of Monday 5 October 2026. Counted in the text of that file,
    7-day week: milestones and LOE apart, 6 open tasks finish by 2 November, 10 by 30 November, 14 by 4 January.
    Finished: 5, 15, 25 and 28 September, 4 in 24 days. First start on 31 August: 35 days of history."""
    at = _page(sample_dir, monkeypatch, has_baseline=True)
    updates = at.selectbox(key="pace_snap")
    updates.set_value(next(label for label in updates.options if label.startswith("2026-10-05"))).run()
    assert not at.exception, [error.value for error in at.exception]
    table = _table(at)
    assert [str(until) for until in table["until"]] == [
        "2026-11-02 08:00:00", "2026-11-30 08:00:00", "2027-01-04 08:00:00",
    ]  # fmt: skip
    assert table["asked"].tolist() == [6, 10, 14]
    assert table["best"].tolist() == [4, 4, 4]
    assert table["history_wd"].tolist() == pytest.approx([35, 35, 35])


@pytest.mark.oracle("standard")
def test_the_page_gives_the_counts_before_the_word(sample_dir, monkeypatch):
    """The decision of ADR-0052: the three counts compared stand together, the word that sums them up after them."""
    shown = _table(_page(sample_dir, monkeypatch, has_baseline=True)).columns.tolist()
    assert shown[:6] == ["weeks", "until", "asked", "best", "baseline_most", "pace_reading"]


@pytest.mark.oracle("standard")
def test_the_page_says_how_to_give_a_baseline_when_there_is_none(sample_dir, monkeypatch):
    """Equivalence class: without a baseline its busiest window is blank, and the page says where one is chosen."""
    at = _page(sample_dir, monkeypatch, has_baseline=False)
    table = _table(at)
    assert table["baseline_most"].isna().all()
    assert any("Choose a baseline from the sidebar's Baseline line" in info.value for info in at.info)
