"""Completion rate, the past forecast finishes by lead time: how many were made by their date, and how long after.

Sources. The dates are P6's (Finish, Actual Finish). The population leaves out milestones and level of effort, as BEI
does (DCMA 14-Point, check 14). The lead times, the 28 days and the least number of tasks are definitions of the
project. Every expected value is counted by hand in its docstring or beside its tasks.

Unless a test says otherwise, two updates: the past one of Monday 2026-06-01 08:00, and the one shown, of Monday
2026-09-28 08:00, 119 days later. A task is written by its lead (calendar days from 1 June to the finish forecast) and
by what came of it: the days from that finish to the actual one, ``OPEN``, ``DELETED`` or ``NO_DATE``.
"""

from __future__ import annotations

import re

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_past_promises import by_trade, due_at, finished_at, with_blanks
from xerkit import FM, SM, active, done, snap

from xerscope.analysis.against_baseline.completion_rate import forecast_lead_times
from xerscope.analysis.against_baseline.completion_rate.asked_finishes import WorkPart
from xerscope.anonymize import Anonymizer
from xerscope.store import SnapshotStore

PAST, SHOWN = "2026-06-01 08:00", "2026-09-28 08:00"
UP_TO_2, TO_4, TO_8 = "Up to 2 weeks", "2 to 4 weeks", "4 to 8 weeks"
SHARES = ["by_the_date_pct", "one_week_later_pct", "two_weeks_later_pct", "four_weeks_later_pct"]
COLUMNS = ["lead_time", "forecasts", "different_tasks", *SHARES]
OPEN, DELETED, NO_DATE = "open", "deleted", "complete without an actual finish"
NO_CODE = "(no value)"


def day(count: int, hour: str = "17:00") -> str:
    """The day ``count`` calendar days after Monday 2026-06-01, at ``hour``."""
    return f"{pd.Timestamp('2026-06-01') + pd.Timedelta(days=count):%Y-%m-%d} {hour}"


def forecast_on(lead: int, count: int, prefix: str = "T") -> list[dict]:
    """``count`` open tasks forecast to finish ``lead`` days after 1 June."""
    return [due_at(f"{prefix}{number:02d}", day(lead)) for number in range(1, count + 1)]


def came_to(lead: int, outcomes: list, prefix: str = "T") -> list[dict]:
    """The same tasks in the update shown, one per outcome."""
    tasks = []
    for number, outcome in enumerate(outcomes, start=1):
        code = f"{prefix}{number:02d}"
        if outcome == OPEN:
            tasks.append(due_at(code, "2026-10-09 17:00"))
        elif outcome == NO_DATE:
            tasks.append(done(code, act_end_date=""))
        elif outcome != DELETED:
            tasks.append(finished_at(code, day(lead + outcome)))
    return tasks


def two_updates(before: list[dict], after: list[dict], shown_on: str = SHOWN, **fields) -> SnapshotStore:
    """The update of 1 June with ``before``, the one shown with ``after`` and a task no update held before."""
    after = [*after, due_at("LAST", "2026-12-18 17:00")]
    return SnapshotStore([snap(before, data_date=PAST, **fields), snap(after, data_date=shown_on)])


def site(lead: int, outcomes: list, shown_on: str = SHOWN) -> SnapshotStore:
    """One task per outcome, all forecast ``lead`` days ahead."""
    return two_updates(forecast_on(lead, len(outcomes)), came_to(lead, outcomes), shown_on)


def read(store: SnapshotStore, part: WorkPart | None = None, shown=None) -> pd.DataFrame:
    """The forecasts the table, its sentence and its line are made from."""
    return forecast_lead_times.past_forecasts(store, store.latest if shown is None else shown, part)


def table_of(store: SnapshotStore, part: WorkPart | None = None) -> pd.DataFrame:
    return forecast_lead_times.finishes_by_lead_time(read(store, part))


def counts_of(table: pd.DataFrame) -> dict[str, tuple[int, int]]:
    """The forecasts and the different tasks of each lead time that has any."""
    rows = zip(table["lead_time"], table["forecasts"], table["different_tasks"], strict=True)
    return {lead_time: (forecasts, tasks) for lead_time, forecasts, tasks in rows if forecasts}


def shares_of(table: pd.DataFrame, lead_time: str) -> list[float | None]:
    """The four shares of one lead time, from left to right, None for a blank one."""
    (row,) = table.loc[table["lead_time"] == lead_time, SHARES].to_numpy().tolist()
    return with_blanks(row)


# --- The lead time ---------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_lead_times_come_shortest_first():
    """Contract: the columns, and the order of the rows whatever the order of the tasks."""
    before = [*forecast_on(42, 10, "C"), *forecast_on(7, 10, "A"), *forecast_on(21, 10, "B")]
    table = table_of(two_updates(before, [finished_at(task["task_code"], day(50)) for task in before]))
    assert table.columns.tolist() == COLUMNS
    assert table["lead_time"].tolist() == [UP_TO_2, TO_4, TO_8]
    assert table["forecasts"].tolist() == [10, 10, 10]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("hour", ["00:00", "08:00", "23:00"])
@pytest.mark.parametrize(
    ("lead", "lead_time"),
    [(1, UP_TO_2), (14, UP_TO_2), (15, TO_4), (28, TO_4), (29, TO_8), (56, TO_8), (57, None)],
)
def test_a_lead_time_is_counted_from_day_to_day(lead, lead_time, hour):
    """Boundaries 14/15, 28/29 and 56/57: the hour of the finish, before or after the 08:00 of the status date, moves no
    task to another row. Over 56 days a forecast is in none."""
    before = [due_at(f"T{number:02d}", day(lead, hour)) for number in range(1, 11)]
    table = table_of(two_updates(before, came_to(lead, [0] * 10)))
    assert counts_of(table) == ({lead_time: (10, 10)} if lead_time else {})


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("hour", "counted"), [("07:59", {}), ("08:00", {}), ("08:01", {UP_TO_2: (10, 10)})])
def test_a_finish_already_due_is_no_forecast(hour, counted):
    """Boundary: the finish is later than the status date of its update, 08:00. Later the same day is a lead of 0."""
    before = [due_at(f"T{number:02d}", day(0, hour)) for number in range(1, 11)]
    assert counts_of(table_of(two_updates(before, came_to(0, [1] * 10)))) == counted


# --- Four weeks to be made good --------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("shown_on", "counted"),
    [("2026-07-19 08:00", {TO_4: (10, 10)}), ("2026-07-19 23:00", {TO_4: (10, 10)}), ("2026-07-18 23:00", {})],
)
def test_a_forecast_is_read_from_28_days_after_its_date(shown_on, counted):
    """Boundary, by hand: 20 days after 1 June is 21 June, 17:00. 19 July is 28 days later whatever the hour; 18 July is
    27 days later."""
    assert counts_of(table_of(site(20, [OPEN] * 10, shown_on))) == counted


@pytest.mark.oracle("standard")
def test_a_recent_forecast_is_left_out_even_when_it_was_made():
    """Equivalence class: the 28 days are asked of the forecast, not of the outcome. Status date 18 July, 27 days after
    the 21 June forecast: ten tasks finished that very day bring no row."""
    assert counts_of(table_of(site(20, [0] * 10, "2026-07-18 08:00"))) == {}


# --- What came of it -------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_shares_add_up_from_the_date_to_four_weeks_later():
    """Boundaries, by hand, ten tasks: finished 3 days early and on the day, 2 by the date; 1 and 7 days late, 4 a week
    later; 8 and 14, 6 two weeks later; 15 and 28, 8 four weeks later; 29 days late and still open, never."""
    table = table_of(site(20, [-3, 0, 1, 7, 8, 14, 15, 28, 29, OPEN]))
    assert counts_of(table) == {TO_4: (10, 10)}
    assert shares_of(table, TO_4) == pytest.approx([20, 40, 60, 80])


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("forecast_hour", "actual_hour"), [("12:00", "17:00"), ("17:00", "12:00"), ("00:00", "23:59")])
def test_the_same_day_at_another_hour_is_by_the_date(forecast_hour, actual_hour):
    """Equivalence class: day to day, a finish later on the day forecast is on time."""
    codes = [f"T{number:02d}" for number in range(1, 11)]
    before = [due_at(code, day(20, forecast_hour)) for code in codes]
    after = [finished_at(code, day(20, actual_hour)) for code in codes]
    assert shares_of(table_of(two_updates(before, after)), TO_4) == [100, 100, 100, 100]


@pytest.mark.oracle("standard")
def test_an_open_task_is_late_in_every_column():
    """Known answer: ten tasks, none finished: 0 %, which is not a blank."""
    assert shares_of(table_of(site(20, [OPEN] * 10)), TO_4) == [0, 0, 0, 0]


@pytest.mark.oracle("standard")
def test_an_actual_finish_after_the_status_date_is_not_made_yet():
    """Boundary, by hand: shown on 19 July 08:00, 28 days after the forecast. Five tasks finished that day at 08:00;
    five are dated 08:01, after the status date, so they are not finished: 5 of 10 four weeks later."""
    codes = [f"T{number:02d}" for number in range(1, 11)]
    after = [finished_at(code, day(48, "08:00" if i < 5 else "08:01")) for i, code in enumerate(codes)]
    table = table_of(two_updates(forecast_on(20, 10), after, "2026-07-19 08:00"))
    assert shares_of(table, TO_4) == [0, 0, 0, 50]


@pytest.mark.oracle("standard")
def test_a_deleted_task_and_one_without_an_actual_finish_are_left_out_and_counted():
    """Known answer, by hand, 15 tasks: 10 finished on the day, 3 no longer in the update shown, 2 complete without a
    date. 10 forecasts are counted, 100 %, and the line gives the 3 and the 2."""
    forecasts = read(site(20, [0] * 10 + [DELETED] * 3 + [NO_DATE] * 2))
    table = forecast_lead_times.finishes_by_lead_time(forecasts)
    assert counts_of(table) == {TO_4: (10, 10)}
    assert shares_of(table, TO_4) == [100, 100, 100, 100]
    note = forecast_lead_times.left_out_note(forecasts)
    assert sorted(re.findall(r"\d+", note)) == ["2", "3"]
    assert "actual finish" in note.lower()


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("outcome", [DELETED, NO_DATE])
def test_the_line_names_only_what_was_left_out(outcome):
    """Equivalence classes: one of the two alone gives one number, no 0 for the other; neither gives no line."""
    note = forecast_lead_times.left_out_note(read(site(20, [0] * 10 + [outcome] * 4)))
    assert re.findall(r"\d+", note) == ["4"]
    assert forecast_lead_times.left_out_note(read(site(20, [0, OPEN] * 5))) == ""


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("after", "said"),
    [([], "1 task no longer"), ([done("T01", act_end_date="")], "1 complete task without")],
    ids=["deleted", "undated"],
)
def test_the_line_counts_a_task_once_however_many_updates_forecast_it(after, said):
    """Known answer, by hand: T01, forecast by the updates of 1 and 8 June and then left out, is two rows and one
    task."""
    past = [snap(forecast_on(28, 1), data_date=date) for date in (PAST, "2026-06-08 08:00")]
    shown = snap([*after, due_at("LAST", "2026-12-18 17:00")], data_date=SHOWN)
    forecasts = read(SnapshotStore([*past, shown]))
    assert len(forecasts) == 2
    assert said in forecast_lead_times.left_out_note(forecasts)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("lead", "shown_on"), [(57, SHOWN), (20, "2026-07-18 08:00")])
def test_the_line_counts_no_task_the_table_would_not_have_read(lead, shown_on):
    """Equivalence classes: deleted tasks forecast 57 days ahead, or 27 days before the status date, are not missing
    from the table: it would not hold them either way."""
    assert forecast_lead_times.left_out_note(read(site(lead, [DELETED] * 4, shown_on))) == ""


# --- What is a forecast ----------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_milestones_level_of_effort_and_finished_tasks_are_no_forecast():
    """Equivalence classes, by hand: nine tasks not started and one in progress are counted; the two milestones, the
    level of effort and the task already complete on 1 June are not."""
    before = [
        *forecast_on(20, 9),
        active("T10", early_end_date=day(20)),
        due_at("M1", day(20), **FM),
        due_at("M2", day(20), **SM),
        due_at("LOE", day(20), task_type="TT_LOE"),
        done("D1"),
    ]
    after = [*came_to(20, [0] * 10), *before[10:]]
    table = table_of(two_updates(before, after))
    assert counts_of(table) == {TO_4: (10, 10)}
    assert shares_of(table, TO_4) == [100, 100, 100, 100]


@pytest.mark.oracle("standard")
def test_a_task_is_counted_in_each_update_against_the_date_that_one_gave():
    """Known answer, by hand: the update of 1 June forecasts ten tasks for 29 June, the one of 8 June for 6 July, both
    28 days ahead. All finish on 30 June: a day after the first date, before the second. 20 forecasts of 10 tasks, 10 by
    the date, 20 a week later."""
    updates = [
        snap(forecast_on(28, 10), data_date=PAST),
        snap(forecast_on(35, 10), data_date="2026-06-08 08:00"),
        snap(came_to(28, [1] * 10), data_date=SHOWN),
    ]
    table = table_of(SnapshotStore(updates))
    assert counts_of(table) == {TO_4: (20, 10)}
    assert shares_of(table, TO_4) == [50, 100, 100, 100]


@pytest.mark.oracle("standard")
def test_an_update_without_a_status_date_is_not_read():
    """Equivalence class: it has no day to count a lead time from."""
    store = site(20, [0] * 10)
    undated = snap(forecast_on(20, 10), data_date="")
    table = forecast_lead_times.finishes_by_lead_time(
        forecast_lead_times.past_forecasts(SnapshotStore([*store, undated]), store.latest, None)
    )
    assert counts_of(table) == {TO_4: (10, 10)}


@pytest.mark.oracle("standard")
def test_the_outcome_is_the_one_of_the_update_shown():
    """Equivalence class: with the update of 20 July shown, the ten tasks are open; the one of 28 September, which
    reports them late as finished on the day, is not read."""
    middle = snap(came_to(20, [OPEN] * 10), data_date="2026-07-20 08:00")
    latest = snap(came_to(20, [0] * 10), data_date=SHOWN)
    store = SnapshotStore([snap(forecast_on(20, 10), data_date=PAST), middle, latest])
    table = forecast_lead_times.finishes_by_lead_time(read(store, shown=store[1]))
    assert counts_of(table) == {TO_4: (10, 10)}
    assert shares_of(table, TO_4) == [0, 0, 0, 0]


# --- Enough tasks ----------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("tasks", "shares"), [(9, [None] * 4), (10, [100] * 4)])
def test_fewer_than_ten_tasks_give_counts_and_no_share(tasks, shares):
    """Boundary 9/10: blank, never 0."""
    table = table_of(site(20, [0] * tasks))
    assert counts_of(table) == {TO_4: (tasks, tasks)}
    assert shares_of(table, TO_4) == shares


@pytest.mark.oracle("standard")
def test_it_is_the_different_tasks_that_must_be_ten():
    """Decision table, by hand: nine tasks forecast by two updates, 28 then 21 days ahead, are 18 forecasts of 9 tasks:
    blank."""
    updates = [
        snap(forecast_on(28, 9), data_date=PAST),
        snap(forecast_on(28, 9), data_date="2026-06-08 08:00"),
        snap(came_to(28, [0] * 9), data_date=SHOWN),
    ]
    table = table_of(SnapshotStore(updates))
    assert counts_of(table) == {TO_4: (18, 9)}
    assert shares_of(table, TO_4) == [None] * 4


@pytest.mark.oracle("standard")
def test_a_task_left_out_does_not_make_the_tenth():
    """Boundary: nine tasks finished and one deleted are nine."""
    table = table_of(site(20, [0] * 9 + [DELETED]))
    assert counts_of(table) == {TO_4: (9, 9)}
    assert shares_of(table, TO_4) == [None] * 4


@pytest.mark.oracle("standard")
def test_a_single_update_has_no_forecast_to_read():
    """Equivalence class: no count, the columns stay, no sentence and no line."""
    forecasts = read(SnapshotStore([snap(forecast_on(20, 10), data_date=PAST)]))
    table = forecast_lead_times.finishes_by_lead_time(forecasts)
    assert table.columns.tolist() == COLUMNS and counts_of(table) == {}
    assert forecast_lead_times.lead_time_sentence(table) == ""
    assert forecast_lead_times.left_out_note(forecasts) == ""


# --- A part of the work ----------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_a_task_counts_in_the_part_the_past_update_gave_it():
    """Decision table, by hand: on 1 June T01 to T09 are CIV, T10 to T19 ELE, T20 has no trade; the update shown calls
    every task CIV. CIV has 9 forecasts, ELE 10, all finished on the day, and 1 is without a trade."""
    before = forecast_on(20, 20)
    trades = [(f"T{n:02d}", "Trade", "CIV" if n < 10 else "ELE") for n in range(1, 20)]
    after = came_to(20, [0] * 20)
    store = SnapshotStore([
        snap(before, data_date=PAST, codes=trades),
        snap(after, data_date=SHOWN, codes=by_trade(after, dict.fromkeys(range(10), "CIV"))),
    ])  # fmt: skip
    parts = {trade: table_of(store, WorkPart("Trade", trade)) for trade in ("CIV", "ELE", NO_CODE)}
    assert {trade: counts_of(table) for trade, table in parts.items()} == {
        "CIV": {TO_4: (9, 9)}, "ELE": {TO_4: (10, 10)}, NO_CODE: {TO_4: (1, 1)},
    }  # fmt: skip
    assert shares_of(parts["ELE"], TO_4) == [100, 100, 100, 100]
    assert counts_of(table_of(store)) == {TO_4: (20, 20)}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("trade", ["CIV", NO_CODE])
def test_an_update_without_the_code_says_nothing_of_a_part(trade):
    """Equivalence class: the file of 1 June has no code "Trade"; its tasks are neither CIV nor without a trade."""
    after = came_to(20, [0] * 10)
    codes = by_trade(after, dict.fromkeys(range(10), "CIV"))
    store = SnapshotStore([snap(forecast_on(20, 10), data_date=PAST), snap(after, data_date=SHOWN, codes=codes)])
    assert counts_of(table_of(store, WorkPart("Trade", trade))) == {}


# --- The sentence ----------------------------------------------------------------------------------------------------


def lead_times(*rows: tuple) -> pd.DataFrame:
    """A table of ``finishes_by_lead_time`` written by hand."""
    return pd.DataFrame(rows, columns=COLUMNS)


BLANKS = (float("nan"),) * 4


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("rows", "sentence"),
    [
        (
            [(UP_TO_2, 40, 30, 60, 90, 95, 99), (TO_4, 40, 30, 20, 70, 90, 95), (TO_8, 90, 41, 5.1, 53.8, 95.2, 97)],
            "Of the finishes forecast 4 to 8 weeks ahead, 5 % were made by the date, 54 % a week later, 95 % two weeks "
            "later.",
        ),
        (
            [(UP_TO_2, 40, 30, 60, 90, 95, 99), (TO_4, 40, 30, 20, 70, 90, 95), (TO_8, 12, 9, *BLANKS)],
            "Of the finishes forecast 2 to 4 weeks ahead, 20 % were made by the date, 70 % a week later, 90 % two "
            "weeks later.",
        ),
        (
            [(UP_TO_2, 40, 30, 0, 90, 100, 100), (TO_4, 12, 9, *BLANKS)],
            "Of the finishes forecast up to 2 weeks ahead, 0 % were made by the date, 90 % a week later, 100 % two "
            "weeks later.",
        ),
        ([(UP_TO_2, 9, 9, *BLANKS), (TO_4, 12, 9, *BLANKS)], ""),
    ],
)
def test_the_sentence_reads_the_furthest_lead_time_with_figures(rows, sentence):
    """Equivalence classes: each lead time as the furthest one with shares, then none."""
    assert forecast_lead_times.lead_time_sentence(lead_times(*rows)) == sentence


@pytest.mark.oracle("property")
def test_an_anonymised_export_keeps_the_lead_times():
    """Contract: they are words of xerscope, no name of the project: emptied, the rows could not be told apart."""
    table = lead_times((UP_TO_2, 9, 9, *BLANKS), (TO_4, 12, 9, *BLANKS), (TO_8, 40, 30, 5, 54, 95, 97))
    assert Anonymizer().frame(table)["lead_time"].tolist() == [UP_TO_2, TO_4, TO_8]


# --- Whatever the schedule -------------------------------------------------------------------------------------------

OUTCOMES = st.one_of(st.integers(-10, 45), st.sampled_from([OPEN, DELETED, NO_DATE]))


@pytest.mark.oracle("property")
@given(outcomes=st.lists(OUTCOMES, min_size=1, max_size=25), lead=st.integers(11, 56))
def test_the_shares_never_go_down_from_left_to_right(outcomes, lead):
    """Property: each share holds the tasks of the one before it. Each is also the count of the tasks late by no more
    than its days, over those with an outcome, and blank under ten of them."""
    late = [45 if outcome == OPEN else outcome for outcome in outcomes if outcome not in (DELETED, NO_DATE)]
    table = table_of(site(lead, outcomes))
    lead_time = UP_TO_2 if lead <= 14 else TO_4 if lead <= 28 else TO_8
    assert counts_of(table) == ({lead_time: (len(late), len(late))} if late else {})
    if len(late) >= 10:
        shares = shares_of(table, lead_time)
        assert shares == sorted(shares) and shares[0] >= 0 and shares[-1] <= 100
        made = [sum(days <= limit for days in late) for limit in (0, 7, 14, 28)]
        assert shares == pytest.approx([100 * count / len(late) for count in made])
    elif late:
        assert shares_of(table, lead_time) == [None] * 4
