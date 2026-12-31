"""Completion rate, the past forecasts: what each past update forecast to finish, beside what the site then finished.

Sources. NDIA, Planning & Scheduling Excellence Guide v6.1, section 10.4.8: "Forecast Finish (Cumulative) - Cumulative
actual finishes plus the total number of tasks with Forecast Finish on or prior to the end of each status period.";
"Avoid including LOE, Summary tasks"; "If Milestones are included, understand the impact they may have on the results."
The guide draws the forecast of the update shown; keeping those of the past updates beside it, the share kept and the
number of promises drawn are definitions of the project. Every expected value is counted by hand in its docstring.

The site of every schedule here, unless its test says otherwise: 80 tasks, T01 to T80, calendar C8, updates every Monday
08:00 from 2026-06-01. Each update asks for the open tasks in order, 10 on each coming Friday 17:00: 5, 12, 19 and 26
June, 3, 10, 17 and 24 July. The site shown is the one of Monday 6 July, after five Fridays. Four weeks after an update
are 28 days, to the minute: 29 June 08:00 for the update of 1 June, 6 July 08:00 for that of 8 June.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterable

import numpy as np
import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from xerkit import FM, done, snap, todo, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.completion_rate import past_promises
from xerscope.analysis.against_baseline.completion_rate.asked_finishes import WorkPart, finishes_asked_funnel
from xerscope.analysis.against_baseline.completion_rate.pace import planned_finishes
from xerscope.app.base import ui
from xerscope.store import SnapshotStore
from xerscope.viz import charts

COLUMNS = ["data_date", "until", "finished_then", "forecast_finishes", "actual_finishes", "actual_forecast_pct"]
CURVE_COLUMNS = ["line", "update", "date", "finishes"]
FINISHED, BASELINE, FORECAST_NOW, FORECAST_BEFORE = (
    "Finished", "Baseline", "Forecast by this update", "Forecast by a past update",
)  # fmt: skip
NO_CODE = "(no value)"
SECTION = "Forecast against actual finishes"


def monday(week: int) -> str:
    """The status date of the update of ``week``: 0 is Monday 2026-06-01 08:00."""
    return f"{pd.Timestamp('2026-06-01') + pd.Timedelta(weeks=week):%Y-%m-%d} 08:00"


def friday(week: int) -> str:
    """The day the update of ``week`` asks for first: 0 is Friday 2026-06-05."""
    return f"{pd.Timestamp('2026-06-05') + pd.Timedelta(weeks=week):%Y-%m-%d}"


def finished_at(code: str, finish: str, **fields) -> dict:
    """A task finished at ``finish``, started the same day."""
    return done(code, act_start_date=f"{finish[:10]} 00:00", act_end_date=finish, **fields)


def due_at(code: str, finish: str, **fields) -> dict:
    """A task not started, forecast to finish at ``finish``."""
    return todo(code, early_start_date=f"{finish[:10]} 08:00", early_end_date=finish, **fields)


def site_tasks(week: int, made_each_week: int = 10, asked_each_week: int = 10, task_count: int = 80) -> list[dict]:
    """The tasks as the update of ``week`` holds them: ``made_each_week`` finished on each past Friday, the others
    asked ``asked_each_week`` at a time on the Fridays to come."""
    codes = [f"T{number:02d}" for number in range(1, task_count + 1)]
    made = min(week * made_each_week, task_count)
    finished = [finished_at(code, f"{friday(i // made_each_week)} 17:00") for i, code in enumerate(codes[:made])]
    asked = [due_at(code, f"{friday(week + i // asked_each_week)} 17:00") for i, code in enumerate(codes[made:])]
    return finished + asked


def update_of(week: int, tasks: list[dict], **fields):
    return snap(tasks, data_date=monday(week), **fields)


def kept_site(**fields) -> SnapshotStore:
    """Six updates, 1 June to 6 July, of a site that finishes the 10 tasks asked of each week."""
    return SnapshotStore([update_of(week, site_tasks(week), **fields) for week in range(6)])


def kept_site_shown_with(*tasks: dict) -> SnapshotStore:
    """``kept_site``, whose last update also holds ``tasks``, that no update held before."""
    shown = update_of(5, site_tasks(5) + list(tasks))
    return SnapshotStore([*list(kept_site())[:5], shown])


def promises_of(store: SnapshotStore, weeks: int = 4, part: WorkPart | None = None) -> pd.DataFrame:
    """The past promises, for the last update of ``store``."""
    return past_promises.past_promises(store, store.latest, weeks, part)


def with_blanks(values: Iterable) -> list:
    """The values as a list, None for a blank one."""
    return [None if pd.isna(value) else value for value in values]


def by_trade(tasks: list[dict], trade_of: dict[int, str]) -> list[tuple[str, str, str]]:
    """The assignments of the task code "Trade", by the last digit of the Activity ID; none for a digit not named."""
    trades = [(task["task_code"], trade_of.get(int(task["task_code"][-1]))) for task in tasks]
    return [(code, "Trade", trade) for code, trade in trades if trade is not None]


# --- Asked, done and the share kept ----------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_one_row_per_past_update_oldest_first():
    """Contract: five updates before the one of 6 July; each window ends 28 days after its status date."""
    rows = promises_of(kept_site())
    assert rows.columns.tolist() == COLUMNS
    assert [str(date) for date in rows["data_date"]] == [f"{monday(week)}:00" for week in range(5)]
    assert [str(date) for date in rows["until"]] == [
        "2026-06-29 08:00:00", "2026-07-06 08:00:00", "2026-07-13 08:00:00", "2026-07-20 08:00:00",
        "2026-07-27 08:00:00",
    ]  # fmt: skip


@pytest.mark.oracle("standard")
def test_a_site_that_finishes_what_is_asked_keeps_every_promise():
    """Known answer, by hand. Four Fridays of 10 in each window: 40 asked. 1 June: 5, 12, 19 and 26 June, 40 done.
    8 June: 12, 19 and 26 June, 3 July, 40 done. The windows of 15, 22 and 29 June end after 6 July: not over."""
    rows = promises_of(kept_site())
    assert rows["finished_then"].tolist() == [0, 10, 20, 30, 40]
    assert rows["forecast_finishes"].tolist() == [40] * 5
    assert with_blanks(rows["actual_finishes"]) == [40, 40, None, None, None]
    assert with_blanks(rows["actual_forecast_pct"]) == [100, 100, None, None, None]


@pytest.mark.oracle("standard")
def test_a_site_that_finishes_half_of_what_is_asked_keeps_half():
    """Known answer, by hand: 5 finishes a week, the rest moved to the next Fridays, 10 on each: 40 asked each time
    (60 tasks are still open on 29 June), 4 Fridays x 5 = 20 done, 20 / 40 = 50 %."""
    store = SnapshotStore([update_of(week, site_tasks(week, made_each_week=5)) for week in range(6)])
    rows = promises_of(store)
    assert rows["finished_then"].tolist() == [0, 5, 10, 15, 20]
    assert rows["forecast_finishes"].tolist() == [40] * 5
    assert with_blanks(rows["actual_finishes"]) == [20, 20, None, None, None]
    assert with_blanks(rows["actual_forecast_pct"]) == [50, 50, None, None, None]


@pytest.mark.oracle("standard")
def test_the_window_is_the_one_asked_for():
    """Equivalence class, by hand: 2 weeks hold two Fridays, 20 tasks. The window of 22 June ends on 6 July 08:00, the
    status date: over. That of 29 June ends on 13 July: not over."""
    rows = promises_of(kept_site(), weeks=2)
    assert rows["forecast_finishes"].tolist() == [20] * 5
    assert with_blanks(rows["actual_finishes"]) == [20, 20, 20, 20, None]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("status_date", "done_since"), [("2026-07-06 08:00", 40), ("2026-07-06 07:59", None)])
def test_a_promise_is_over_when_its_window_ends_at_the_status_date(status_date, done_since):
    """Boundary, by hand: the window of 8 June ends on 6 July 08:00. An update of that minute can say what was done; one
    of the minute before cannot."""
    before = [update_of(week, site_tasks(week)) for week in range(5)]
    rows = promises_of(SnapshotStore([*before, snap(site_tasks(5), data_date=status_date)]))
    assert with_blanks(rows["actual_finishes"].iloc[:2]) == [40, done_since]


@pytest.mark.oracle("standard")
def test_only_the_updates_before_the_one_shown_are_read():
    """Equivalence class: with the update of 8 June shown, that of 1 June alone is past, and its window ends on 29
    June: the updates after 8 June, which know what was done, are not read."""
    store = kept_site()
    rows = past_promises.past_promises(store, store[1], 4)
    assert [str(date) for date in rows["data_date"]] == ["2026-06-01 08:00:00"]
    assert rows["forecast_finishes"].tolist() == [40] and with_blanks(rows["actual_finishes"]) == [None]


@pytest.mark.oracle("standard")
def test_an_update_without_a_status_date_is_left_out():
    """Equivalence class: its weeks to come cannot be placed; the five others stay."""
    store = kept_site()
    rows = past_promises.past_promises(SnapshotStore([*store, snap(site_tasks(2), data_date="")]), store.latest, 4)
    assert len(rows) == 5 and rows["data_date"].notna().all()


@pytest.mark.oracle("standard")
def test_the_only_update_has_no_past_promise():
    """Equivalence class: no row, and the columns stay."""
    rows = promises_of(SnapshotStore([update_of(0, site_tasks(0))]))
    assert rows.empty and rows.columns.tolist() == COLUMNS


# --- What is counted -------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_a_finish_nobody_promised_is_done_and_not_asked():
    """Equivalence class, by hand: one task more, that no update held before, finished on Thursday 18 June, inside the
    windows of 1 and 8 June: 41 done for 40 asked, 41 / 40 = 102.5 %."""
    rows = promises_of(kept_site_shown_with(finished_at("ADDED", "2026-06-18 17:00")))
    assert rows["forecast_finishes"].tolist() == [40] * 5
    assert with_blanks(rows["actual_finishes"]) == [41, 41, None, None, None]
    assert rows["actual_forecast_pct"].iloc[:2].tolist() == pytest.approx([102.5, 102.5])


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("finish", "done_since"), [("2026-06-08 08:00", 40), ("2026-06-08 08:01", 41)])
def test_a_finish_at_the_status_date_of_the_promise_is_not_done_since(finish, done_since):
    """Boundary, by hand: the window of 8 June opens after 08:00. A finish at that minute was made before the promise;
    one minute later it is one more than the 40."""
    rows = promises_of(kept_site_shown_with(finished_at("EXTRA", finish)))
    assert rows["actual_finishes"].iloc[1] == done_since


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("finish", "done_since"), [("2026-06-29 08:00", 41), ("2026-06-29 08:01", 40)])
def test_a_finish_at_the_end_of_the_window_is_in_it(finish, done_since):
    """Boundary, by hand: the window of 1 June ends on 29 June 08:00, that minute included."""
    rows = promises_of(kept_site_shown_with(finished_at("EXTRA", finish)))
    assert rows["actual_finishes"].iloc[0] == done_since


@pytest.mark.oracle("standard")
def test_a_finish_reported_late_is_asked_and_not_done():
    """Equivalence class, by hand: T10, asked for 5 June, is still open in the update of 8 June, due on 12 June, and
    the next updates say it finished on 5 June. Update of 8 June: 9 finished, 40 + 1 = 41 asked; its window opens after
    5 June, so 40 done, 40 / 41 = 97.56 %. The update of 1 June asked for it and got it: 40 of 40."""
    late = [task for task in site_tasks(1) if task["task_code"] != "T10"] + [due_at("T10", "2026-06-12 17:00")]
    updates = list(kept_site())
    updates[1] = update_of(1, late)
    rows = promises_of(SnapshotStore(updates))
    assert rows["finished_then"].iloc[1] == 9
    assert rows["forecast_finishes"].iloc[:2].tolist() == [40, 41]
    assert rows["actual_finishes"].iloc[:2].tolist() == [40, 40]
    assert rows["actual_forecast_pct"].iloc[:2].tolist() == pytest.approx([100, 97.56], abs=0.005)


@pytest.mark.oracle("standard")
def test_a_finish_dated_after_the_status_date_is_not_finished_then():
    """Equivalence class, by hand: the update of 8 June, and the one shown, call one task more complete, finished on
    Wednesday 10 June, two days after that status date. On 8 June 10 tasks are finished, not 11, and the promise starts
    on the line of the finishes, at 10. The task is no longer open: 40 asked. It is done since: 40 + 1 = 41."""
    ahead = finished_at("AHEAD", "2026-06-10 17:00")
    updates = list(kept_site_shown_with(ahead))
    updates[1] = update_of(1, [*site_tasks(1), ahead])
    store = SnapshotStore(updates)
    row = promises_of(store).iloc[1]
    assert (row["finished_then"], row["forecast_finishes"], row["actual_finishes"]) == (10, 40, 41)
    assert ends_of(curve_of(curves_of(store), FORECAST_BEFORE, store[1]))[0] == ("2026-06-08 08:00:00", 10)


@pytest.mark.oracle("standard")
def test_milestones_and_level_of_effort_are_out_of_the_three_counts():
    """Equivalence class, PASEG 10.4.8, by hand: a milestone and a level of effort, finished on Tuesday 2 June in the
    updates from 8 June, asked for that day in the one of 1 June, change none of the counts of the kept site."""
    kinds = {"MILESTONE": FM, "LOE": {"task_type": "TT_LOE"}}
    day = "2026-06-02 17:00"
    first = site_tasks(0) + [due_at(code, day, **kind) for code, kind in kinds.items()]
    later = [finished_at(code, day, **kind) for code, kind in kinds.items()]
    updates = [update_of(0, first), *(update_of(week, site_tasks(week) + later) for week in range(1, 6))]
    rows = promises_of(SnapshotStore(updates))
    assert rows["finished_then"].tolist() == [0, 10, 20, 30, 40]
    assert rows["forecast_finishes"].tolist() == [40] * 5
    assert with_blanks(rows["actual_finishes"]) == [40, 40, None, None, None]


@pytest.mark.oracle("standard")
def test_no_share_is_kept_of_nothing_asked():
    """Equivalence class, by hand: the update of 1 June has one task, due on 3 August, 9 weeks later: 0 asked in 4
    weeks. It finishes on 5 June all the same: 1 done, and no share of 0."""
    updates = [
        update_of(0, [due_at("ONE", "2026-08-03 17:00")]),
        update_of(5, [finished_at("ONE", "2026-06-05 17:00")]),
    ]
    row = promises_of(SnapshotStore(updates)).iloc[0]
    assert (row["forecast_finishes"], row["actual_finishes"]) == (0, 1)
    assert pd.isna(row["actual_forecast_pct"])


@pytest.mark.oracle("property")
def test_the_number_asked_is_the_one_the_past_update_showed_itself():
    """Metamorphic relation: what a past update asked is what the page said the day it was the last one, tasks already
    due included. By hand, for the update of 8 June: 3 tasks due since 5 June and 4 due on 12 June."""
    past = [
        update_of(0, [due_at(f"T{number}", "2026-06-05 17:00") for number in range(1, 10)]),
        update_of(1, overdue_tasks()),
    ]
    rows = promises_of(SnapshotStore([*past, update_of(2, overdue_tasks())]))
    assert (
        rows["forecast_finishes"].tolist() == [len(finishes_asked_funnel(update, 4).rows) for update in past] == [9, 7]
    )


# --- A part of the work ----------------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_parts_add_up_to_the_whole_project():
    """Metamorphic relation, and by hand: of the 10 tasks of a week, those ending in 1 to 3 are CIV, 4 to 7 ELE, 8 to 0
    without a trade: 3, 4 and 3; over four Fridays 12, 16 and 12, which make 40."""
    trades = dict.fromkeys((1, 2, 3), "CIV") | dict.fromkeys((4, 5, 6, 7), "ELE")
    store = kept_site(codes=by_trade(site_tasks(0), trades))
    parts = {trade: promises_of(store, part=WorkPart("Trade", trade)) for trade in ("CIV", "ELE", NO_CODE)}
    assert {trade: rows["forecast_finishes"].tolist() for trade, rows in parts.items()} == {
        "CIV": [12] * 5, "ELE": [16] * 5, NO_CODE: [12] * 5,
    }  # fmt: skip
    whole = promises_of(store)
    for count in ("forecast_finishes", "actual_finishes"):
        added_up = sum(rows[count] for rows in parts.values())
        assert with_blanks(added_up) == with_blanks(whole[count])


@pytest.mark.oracle("standard")
def test_a_task_that_changes_trade_is_asked_of_the_old_one_and_done_by_the_new_one():
    """Decision table, by hand: the tasks ending in 1 to 3 go from ELE to CIV in the update shown, the others are CIV
    throughout. Update of 1 June, four Fridays: CIV was asked for 4 x 7 = 28 and finished 4 x 10 = 40, 40 / 28 =
    142.86 %; ELE was asked for 4 x 3 = 12 and finished none."""
    civ = dict.fromkeys(range(10), "CIV")
    before = by_trade(site_tasks(0), civ | dict.fromkeys((1, 2, 3), "ELE"))
    codes = [before] * 5 + [by_trade(site_tasks(0), civ)]
    store = SnapshotStore([update_of(week, site_tasks(week), codes=codes[week]) for week in range(6)])
    to_civ, to_ele = (promises_of(store, part=WorkPart("Trade", trade)).iloc[0] for trade in ("CIV", "ELE"))
    assert (to_civ["forecast_finishes"], to_civ["actual_finishes"], to_civ["actual_forecast_pct"]) == (
        28,
        40,
        pytest.approx(142.86, abs=0.005),
    )
    assert (to_ele["forecast_finishes"], to_ele["actual_finishes"], to_ele["actual_forecast_pct"]) == (12, 0, 0)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("trade", "asked"), [("CIV", 28), (NO_CODE, 12)])
def test_an_older_update_without_the_code_says_nothing_of_a_part(trade, asked):
    """Equivalence class, by hand: the file of 1 June has no code "Trade". What it asked of a trade is not known, which
    is neither 0 nor, for the tasks without a trade, the whole project's 40. From 8 June the tasks ending in 1 to 7 are
    CIV: 4 x 7 = 28, and 4 x 3 = 12 without a trade."""
    codes = by_trade(site_tasks(0), dict.fromkeys(range(1, 8), "CIV"))
    updates = [update_of(week, site_tasks(week), codes=codes if week else ()) for week in range(6)]
    rows = promises_of(SnapshotStore(updates), part=WorkPart("Trade", trade))
    assert with_blanks(rows["forecast_finishes"]) == [None, asked, asked, asked, asked]
    assert with_blanks(rows["actual_forecast_pct"]) == [None, 100, None, None, None]


def renamed_trade_tasks(week: int) -> str:
    """The file of ``week`` of the kept site: every task is CIV, a value the file of 6 July calls CIVIL."""
    trade = "CIVIL" if week == 5 else "CIV"
    codes = by_trade(site_tasks(week), dict.fromkeys(range(10), trade))
    return xer_text(site_tasks(week), data_date=monday(week), codes=codes)


@pytest.mark.oracle("standard")
def test_a_part_renamed_since_reads_as_asked_of_nothing(tmp_path, monkeypatch):
    """Equivalence class, by hand: no past update holds a task of CIVIL, so 0 asked by each; the file shown puts the 40
    finishes of the four Fridays in it: 40 done, no share. Names are not guessed: the page says what the 0 is."""
    for week in range(6):
        (tmp_path / f"w{week}.xer").write_text(renamed_trade_tasks(week), encoding="utf-8")
    at = _page(tmp_path, monkeypatch)
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    at.selectbox(key="pace_part").set_value("CIVIL").run()
    (shown,) = _promises(at)
    assert shown["forecast_finishes"].tolist() == [0] * 5
    assert with_blanks(shown["actual_finishes"]) == [40, 40, None, None, None]
    assert shown["actual_forecast_pct"].isna().all()
    assert _says(at, "The update of 08 Jun 2026 forecast 0 finishes by 06 Jul 2026; the site finished 40.")
    assert _says(at, "A WBS or a code value renamed since that update is another part")


# --- The curves ------------------------------------------------------------------------------------------------------


def curves_of(store: SnapshotStore, baseline: Baseline | None = None, **options) -> pd.DataFrame:
    """The curves of 4 weeks, for the last update of ``store``."""
    return past_promises.promise_curves(store, store.latest, baseline, 4, **options)


def curve_of(curves: pd.DataFrame, line: str, update=None) -> pd.DataFrame:
    """The points of one line, of one update when it is given."""
    points = curves[curves["line"] == line]
    return points if update is None else points[points["update"] == update.label]


def on_each_day(points: pd.DataFrame) -> dict[str, float]:
    """The finishes reached at the end of each day that has a point."""
    return points.groupby(points["date"].dt.strftime("%Y-%m-%d"))["finishes"].max().to_dict()


def ends_of(points: pd.DataFrame) -> list[tuple[str, float]]:
    """The date and the finishes of the first point, then of the last one."""
    return [(str(points["date"].iloc[i]), points["finishes"].iloc[i]) for i in (0, -1)]


def overdue_tasks() -> list[dict]:
    """Nine tasks on 8 June: 2 finished on 5 June, 3 open and due since that day, 4 due on 12 June."""
    finished = [finished_at(f"T{number}", "2026-06-05 17:00") for number in (1, 2)]
    overdue = [due_at(f"T{number}", "2026-06-05 17:00") for number in (3, 4, 5)]
    return finished + overdue + [due_at(f"T{number}", "2026-06-12 17:00") for number in (6, 7, 8, 9)]


@pytest.mark.oracle("standard")
def test_the_finishes_add_up_friday_after_friday():
    """Known answer, by hand: 10 on each Friday from 5 June to 3 July; the line goes on to the status date, 50 on 6
    July 08:00."""
    curves = curves_of(kept_site())
    assert curves.columns.tolist() == CURVE_COLUMNS
    reached = on_each_day(curve_of(curves, FINISHED))
    assert {day: reached.get(day) for day in map(friday, range(5))} == {
        "2026-06-05": 10, "2026-06-12": 20, "2026-06-19": 30, "2026-06-26": 40, "2026-07-03": 50,
    }  # fmt: skip
    assert max(reached.values()) == 50
    assert ends_of(curve_of(curves, FINISHED))[1] == ("2026-07-06 08:00:00", 50)


@pytest.mark.oracle("standard")
def test_two_finishes_of_one_day_make_one_point_at_the_later():
    """Equivalence class, by hand: on Wednesday 3 June one task finishes at 15:00, another at 09:00: one point, 2 at
    15:00, then the status date, 8 June."""
    tasks = [finished_at("LATER", "2026-06-03 15:00"), finished_at("SOONER", "2026-06-03 09:00")]
    points = curve_of(curves_of(SnapshotStore([update_of(1, tasks)])), FINISHED)
    assert len(points) == 2
    assert ends_of(points) == [("2026-06-03 15:00:00", 2), ("2026-06-08 08:00:00", 2)]


@pytest.mark.oracle("standard")
def test_each_promise_leaves_the_finishes_at_its_status_date():
    """Known answer, by hand: from the finishes made then, 10 a Friday during four Fridays. 1 June: 0 to 40 on 29 June;
    8 June: 10 to 50 on 6 July; the last, 29 June: 40 to 80 on 27 July. The five are drawn."""
    store = kept_site()
    curves = curves_of(store)
    assert curve_of(curves, FORECAST_BEFORE)["update"].unique().tolist() == store.labels[:5]
    assert ends_of(curve_of(curves, FORECAST_BEFORE, store[0])) == [
        ("2026-06-01 08:00:00", 0),
        ("2026-06-29 08:00:00", 40),
    ]
    assert ends_of(curve_of(curves, FORECAST_BEFORE, store[1])) == [
        ("2026-06-08 08:00:00", 10),
        ("2026-07-06 08:00:00", 50),
    ]
    assert ends_of(curve_of(curves, FORECAST_BEFORE, store[4])) == [
        ("2026-06-29 08:00:00", 40),
        ("2026-07-27 08:00:00", 80),
    ]
    reached = on_each_day(curve_of(curves, FORECAST_BEFORE, store[0]))
    assert [reached[friday(week)] for week in range(4)] == [10, 20, 30, 40]


@pytest.mark.oracle("standard")
def test_the_update_shown_asks_from_what_is_finished_now():
    """Known answer, by hand: 50 finished on 6 July; the 30 tasks left are due on 10, 17 and 24 July: 60, 70, 80."""
    store = kept_site()
    asked = curve_of(curves_of(store), FORECAST_NOW, store.latest)
    assert ends_of(asked)[0] == ("2026-07-06 08:00:00", 50)
    reached = on_each_day(asked)
    assert [reached[friday(week)] for week in (5, 6, 7)] == [60, 70, 80]
    assert asked["finishes"].iloc[-1] == 80


@pytest.mark.oracle("standard")
def test_the_finishes_already_due_stand_at_the_status_date():
    """Equivalence class, by hand, update of 8 June: 2 finished, then the 3 tasks due since 5 June: the promise starts
    at 2 and reaches 5 that same day, not before it; then 4 on 12 June, 9."""
    store = SnapshotStore([update_of(1, overdue_tasks()), update_of(2, overdue_tasks())])
    promise = curve_of(curves_of(store), FORECAST_BEFORE, store[0])
    assert ends_of(promise) == [("2026-06-08 08:00:00", 2), ("2026-07-06 08:00:00", 9)]
    reached = on_each_day(promise)
    assert (reached["2026-06-08"], reached["2026-06-12"]) == (5, 9)


@pytest.mark.oracle("standard")
def test_the_curves_of_a_part_hold_its_tasks_alone():
    """Equivalence class, by hand: CIV has 3 of the 10 tasks of each Friday: 15 finished on 6 July; the update of 8
    June had 3 finished and asked for 12."""
    store = kept_site(codes=by_trade(site_tasks(0), dict.fromkeys((1, 2, 3), "CIV")))
    curves = curves_of(store, part=WorkPart("Trade", "CIV"))
    assert curve_of(curves, FINISHED)["finishes"].max() == 15
    assert [finishes for _, finishes in ends_of(curve_of(curves, FORECAST_BEFORE, store[1]))] == [3, 15]


@pytest.mark.oracle("standard")
def test_the_baseline_stops_at_the_end_of_the_weeks_to_come():
    """Boundary, by hand: the baseline is the plan of 1 June, 10 on each of eight Fridays. With the update of 8 June
    shown, the 4 weeks end on 6 July: five Fridays, 50. With that of 6 July they end on 3 August: all 80."""
    store = kept_site()
    plan = Baseline.from_snapshot(store.first)
    in_june = curve_of(past_promises.promise_curves(store, store[1], plan, 4), BASELINE)
    in_july = curve_of(past_promises.promise_curves(store, store[5], plan, 4), BASELINE)
    assert (in_june["finishes"].max(), in_july["finishes"].max()) == (50, 80)
    assert on_each_day(in_june)["2026-06-05"] == 10


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("has_planned_dates", [False, True])
def test_no_baseline_is_drawn_without_one(has_planned_dates):
    """Equivalence class: no baseline, or the planned dates of the update itself, which are none. All 80 tasks have a
    planned finish, on the Friday they were asked for on 1 June: the dates are there, and are not drawn."""
    planned = [
        task | {"target_start_date": f"{friday(i // 10)} 08:00", "target_end_date": f"{friday(i // 10)} 17:00"}
        for i, task in enumerate(site_tasks(5))
    ]
    store = SnapshotStore([*list(kept_site())[:5], update_of(5, planned)])
    planned_dates = Baseline.planned(store.latest)
    assert len(planned_finishes(planned_dates).dropna()) == 80
    baseline = planned_dates if has_planned_dates else None
    assert set(curves_of(store, baseline)["line"]) == {FINISHED, FORECAST_NOW, FORECAST_BEFORE}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("past_updates", "drawn"),
    [(8, [0, 1, 2, 3, 4, 5, 6, 7]), (9, [0, 1, 2, 3, 5, 6, 7, 8]), (20, [0, 3, 5, 8, 11, 14, 16, 19])],
)
def test_at_most_eight_promises_are_drawn_the_first_and_the_latest_among_them(past_updates, drawn):
    """Boundary, by hand, a site of one task a week. Eight: all. Nine, steps of 8 / 7: 0, 1.14, 2.29, 3.43, 4.57,
    5.71, 6.86, 8. Twenty, steps of 19 / 7: 0, 2.71, 5.43, 8.14, 10.86, 13.57, 16.29, 19. Each rounded."""
    updates = [
        update_of(week, site_tasks(week, made_each_week=1, asked_each_week=1, task_count=26))
        for week in range(past_updates + 1)
    ]
    store = SnapshotStore(updates)
    assert past_promises.PROMISES_DRAWN == 8
    assert curve_of(curves_of(store), FORECAST_BEFORE)["update"].unique().tolist() == [store.labels[i] for i in drawn]
    assert len(promises_of(store)) == past_updates  # the table keeps them all


@pytest.mark.oracle("standard")
def test_the_baseline_of_a_part_holds_its_tasks_alone():
    """Equivalence class, by hand: CIV has 3 of the 10 tasks of each of the eight Fridays planned on 1 June: 24."""
    store = kept_site(codes=by_trade(site_tasks(0), dict.fromkeys((1, 2, 3), "CIV")))
    curves = curves_of(store, Baseline.from_snapshot(store.first), part=WorkPart("Trade", "CIV"))
    assert curve_of(curves, BASELINE)["finishes"].max() == 24


def site_without_the_code_before(first_week: int) -> SnapshotStore:
    """``kept_site`` where all tasks are CIV, in the updates from ``first_week`` on; the ones before hold no code."""
    codes = by_trade(site_tasks(0), dict.fromkeys(range(10), "CIV"))
    return SnapshotStore(
        [update_of(week, site_tasks(week), codes=codes if week >= first_week else ()) for week in range(6)]
    )


@pytest.mark.oracle("standard")
def test_an_update_without_the_code_of_the_part_is_not_drawn():
    """Equivalence class: what the file of 1 June asked of CIV is not known, the four others are drawn."""
    store = site_without_the_code_before(1)
    curves = curves_of(store, part=WorkPart("Trade", "CIV"))
    assert curve_of(curves, FORECAST_BEFORE)["update"].unique().tolist() == store.labels[1:5]


# --- The sentence ----------------------------------------------------------------------------------------------------


def three_promises(**changed) -> pd.DataFrame:
    """Three updates of a larger site: two promises over, the third not yet."""
    dates = pd.to_datetime(["2026-09-21 08:00", "2026-12-14 08:00", "2027-01-04 08:00"])
    columns = {
        "data_date": dates,
        "until": dates + pd.Timedelta(days=28),
        "finished_then": [300, 700, 900],
        "forecast_finishes": [113, 377, 371],
        "actual_finishes": [84, 325, float("nan")],
        "actual_forecast_pct": [100 * 84 / 113, 100 * 325 / 377, float("nan")],
    }
    return pd.DataFrame(columns | changed)


@pytest.mark.oracle("standard")
def test_the_sentence_says_what_came_of_the_last_promise_that_is_over():
    """Equivalence class, by hand: the update of 4 January is not over, that of 14 December is: 325 / 377 = 86.2 %."""
    assert past_promises.promises_sentence(three_promises()) == (
        "The update of 14 Dec 2026 forecast 377 finishes by 11 Jan 2027; the site finished 325 (86 %)."
    )


@pytest.mark.oracle("standard")
def test_the_sentence_says_when_the_first_promise_ends_while_none_is_over():
    """Equivalence class, by hand: 21 September and 28 days, 19 October. The sentence at the top then leaves it out."""
    blank = [float("nan")] * 3
    none_over = three_promises(actual_finishes=blank, actual_forecast_pct=blank)
    assert past_promises.promises_sentence(none_over) == (
        "No past forecast is over yet: the first one ends on 19 Oct 2026."
    )
    assert past_promises.last_forecast_over(none_over) == ""


@pytest.mark.oracle("standard")
def test_the_sentence_writes_no_blank_share():
    """Equivalence class: nothing asked by the last promise that is over, so no share to write."""
    share = [100 * 84 / 113, float("nan"), float("nan")]
    sentence = past_promises.promises_sentence(
        three_promises(forecast_finishes=[113, 0, 371], actual_forecast_pct=share)
    )
    assert "nan" not in sentence.lower()


@pytest.mark.oracle("standard")
def test_the_sentence_says_when_no_past_update_holds_the_code():
    """Equivalence class: the code comes with the update shown; two windows are over, and what they asked is unknown."""
    rows = promises_of(site_without_the_code_before(5), part=WorkPart("Trade", "CIV"))
    assert past_promises.promises_sentence(rows) == (
        "No past update holds the code of this part: what each forecast for it is not known."
    )


# --- The chart -------------------------------------------------------------------------------------------------------


@pytest.fixture
def drawn():
    """The chart of two past promises, with the two other lines and a baseline."""
    ends = {
        (FINISHED, "2026-06-15 · c.xer"): [("2026-06-05", 10), ("2026-06-12", 15)],
        (BASELINE, "2026-06-01 · a.xer"): [("2026-06-05", 10), ("2026-07-10", 60)],
        (FORECAST_BEFORE, "2026-06-01 · a.xer"): [("2026-06-01", 0), ("2026-06-29", 40)],
        (FORECAST_BEFORE, "2026-06-08 · b.xer"): [("2026-06-08", 10), ("2026-07-06", 50)],
        (FORECAST_NOW, "2026-06-15 · c.xer"): [("2026-06-15", 15), ("2026-07-13", 55)],
    }
    points = [
        (line, update, pd.Timestamp(date), finishes) for (line, update), both in ends.items() for date, finishes in both
    ]
    curves = pd.DataFrame(points, columns=CURVE_COLUMNS)
    return charts.build_finishes_promised(curves, pd.Timestamp("2026-06-15 08:00"))


def in_colour(figure, colour: str) -> list:
    return [trace for trace in figure.data if trace.line.color == colour]


@pytest.mark.oracle("standard")
def test_the_chart_tells_its_lines_apart_without_their_colour(drawn):
    """Contract (WCAG 2.2, 1.4.1, no meaning by colour alone): finished solid and wide, asked now the same colour and
    dashed, baseline grey and dotted, promises thin."""
    first = {trace.line.dash or "solid": trace.line.width for trace in in_colour(drawn, charts.SERIES[0])}
    assert set(first) == {"solid", "dash"} and first["solid"] == 3
    assert [trace.line.dash for trace in in_colour(drawn, charts.NEUTRAL)] == ["dot"]
    promises = in_colour(drawn, charts.SERIES[1])
    assert promises and {(trace.line.width, trace.opacity) for trace in promises} == {(1.5, 0.6)}


@pytest.mark.oracle("standard")
def test_every_line_holds_a_count_until_the_next_finish(drawn):
    """Contract (docs/formulas.md 4): steps, level then up ("hv"). A slope would show finishes on days without one."""
    assert [trace.line.shape for trace in drawn.data] == ["hv"] * 5


@pytest.mark.oracle("standard")
def test_the_past_promises_share_one_entry_of_the_legend(drawn):
    """Contract: four kinds of line, four entries, whatever the number of promises."""
    assert len([trace for trace in drawn.data if trace.showlegend is not False]) == 4
    assert len([trace for trace in in_colour(drawn, charts.SERIES[1]) if trace.showlegend is not False]) == 1


@pytest.mark.oracle("standard")
def test_the_chart_names_its_axis_its_status_date_and_its_reading(drawn):
    """Contract: no title in the figure, where it would share the line of the legend."""
    assert drawn.layout.yaxis.title.text == "Finishes, cumulative"
    assert drawn.layout.title.text is None
    assert drawn.layout.meta["reading"] == "pace_promises"
    assert "Status date 2026-06-15" in [note.text for note in drawn.layout.annotations]


# --- The page --------------------------------------------------------------------------------------------------------


def _page(folder, monkeypatch) -> AppTest:
    """Completion rate on the latest file of ``folder``, against its first one."""
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/progress/pace.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _promises(at: AppTest) -> list[pd.DataFrame]:
    """The table of the past promises: one, or none when it is not drawn."""
    assert not at.exception, [error.value for error in at.exception]
    return [frame.value for frame in at.dataframe if "actual_forecast_pct" in frame.value]


def _numbers(values: list | dict) -> list[float]:
    """The numbers of one axis of a chart sent to the browser: Plotly writes an array as base64 with its type."""
    if isinstance(values, dict):
        return np.frombuffer(base64.b64decode(values["bdata"]), dtype=values["dtype"]).tolist()
    return values


def _promises_drawn(at: AppTest) -> list[tuple[str, float]]:
    """The day each past promise of the chart ends, and the finishes it adds up from its start, the oldest first."""
    (chart,) = at.get("plotly_chart")
    lines = [trace for trace in json.loads(chart.proto.spec)["data"] if trace["name"] == FORECAST_BEFORE]
    counts = [_numbers(line["y"]) for line in lines]
    return [(line["x"][-1][:10], count[-1] - count[0]) for line, count in zip(lines, counts, strict=True)]


def _pick_civil_works(at: AppTest) -> None:
    """Pick the part CIV of the demo: the chart is drawn for one part."""
    picker = at.selectbox(key="pace_part")
    picker.set_value(next(option for option in picker.options if option.startswith("CIV"))).run()


def _says(at: AppTest, text: str) -> bool:
    """Whether the page writes ``text``, as it is or escaped for Markdown."""
    written = [element.value for kind in (at.markdown, at.caption, at.info, at.warning) for element in kind]
    return any(text in value or ui.md_text(text) in value for value in written)


@pytest.mark.oracle("standard")
def test_the_page_shows_what_the_seven_past_updates_of_the_demo_promised(sample_dir, monkeypatch):
    """Known answer, counted in the text of the demo's eight files, status dates every Monday 08:00 from 31 August to
    19 October 2026, milestones and level of effort apart. Open and due within 28 days: 4, 3, 6, 6, 6, 6, 5. Finished
    within them, in the last file: E1010 and P2010 (15 and 25 September) after 31 August; these and E1040 (28 September)
    after 7 September; these and P2020 (6 October) after the 14th; P2010, E1040, P2020 and E1020 (14 October) after the
    21st, whose 28 days end on 19 October 08:00. The three others are not over. 2 / 4, 3 / 3, 4 / 6 and 4 / 6."""
    at = _page(sample_dir, monkeypatch)
    (shown,) = _promises(at)
    assert with_blanks(shown["forecast_finishes"]) == [4, 3, 6, 6, 6, 6, 5]
    assert with_blanks(shown["actual_finishes"]) == [2, 3, 4, 4, None, None, None]
    assert shown["actual_forecast_pct"].iloc[:4].tolist() == pytest.approx([50, 100, 66.7, 66.7], abs=0.05)
    assert shown["actual_forecast_pct"].iloc[4:].isna().all()


@pytest.mark.oracle("standard")
def test_the_section_stands_between_the_parts_and_the_tasks(sample_dir, monkeypatch):
    """Contract: with its sentence, 4 of 6 being 66.7 %, and, for one part, its chart."""
    at = _page(sample_dir, monkeypatch)
    headings = [heading.value for heading in at.subheader]
    place = headings.index(SECTION)
    assert (headings[place - 1], headings[place + 1]) == ("By part of the work", "Tasks forecast to finish")
    assert _says(at, "The update of 21 Sep 2026 forecast 6 finishes by 19 Oct 2026; the site finished 4 (67 %).")
    _pick_civil_works(at)
    readings = [json.loads(chart.proto.spec)["layout"]["meta"]["reading"] for chart in at.get("plotly_chart")]
    assert readings == ["pace_promises"]


@pytest.mark.oracle("standard")
def test_the_promises_are_those_of_the_part_picked(sample_dir, monkeypatch):
    """State transition, whole project then CIV, counted in the text of the files. C3010 is due on 4 September in the
    file of 31 August; the last file gives it a finish of 21 October, outside the 28 days: 0 of 1. C3020 comes within
    28 days on 28 September, C3040 on 5 October; nothing in between, and no finish. The lines of the chart rise by what
    the table says was asked."""
    at = _page(sample_dir, monkeypatch)
    (whole,) = _promises(at)
    assert whole["forecast_finishes"].tolist() == [4, 3, 6, 6, 6, 6, 5]
    _pick_civil_works(at)
    (shown,) = _promises(at)
    assert with_blanks(shown["forecast_finishes"]) == [1, 0, 0, 0, 1, 2, 2]
    assert with_blanks(shown["actual_finishes"]) == [0, 0, 0, 0, None, None, None]
    assert with_blanks(shown["actual_forecast_pct"]) == [0, None, None, None, None, None, None]
    assert [rise for _, rise in _promises_drawn(at)] == [1, 0, 0, 0, 1, 2, 2]


@pytest.mark.oracle("standard")
def test_the_promises_are_those_of_the_window_picked(sample_dir, monkeypatch):
    """State transition, 4 weeks then 8, by hand: 31 August and 56 days are 26 October, after the last status date: no
    promise is over. The lines of the chart end 28 days, then 56, after each Monday from 31 August to 12 October."""
    at = _page(sample_dir, monkeypatch)
    _pick_civil_works(at)
    assert [end for end, _ in _promises_drawn(at)] == [
        "2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09",
    ]  # fmt: skip
    at.segmented_control(key="pace_weeks").set_value(8).run()
    (shown,) = _promises(at)
    assert len(shown) == 7 and shown["actual_finishes"].isna().all()
    assert _says(at, "No past forecast is over yet: the first one ends on 26 Oct 2026.")
    assert [end for end, _ in _promises_drawn(at)] == [
        "2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07",
    ]  # fmt: skip


@pytest.mark.oracle("standard")
def test_a_single_update_says_what_is_missing(tmp_path, monkeypatch):
    """Equivalence class: one file, no past promise to show, and the section says what brings one."""
    (tmp_path / "w0.xer").write_text(xer_text(site_tasks(0), data_date=monday(0)), encoding="utf-8")
    at = _page(tmp_path, monkeypatch)
    assert SECTION in [heading.value for heading in at.subheader]
    assert _says(at, "Load an earlier update to see what it forecast.")
    assert _promises(at) == [] and not at.get("plotly_chart")


@pytest.mark.oracle("standard")
def test_the_csv_names_every_update_it_was_read_from(sample_dir, monkeypatch):
    """Contract: the table shown, seven rows, and as sources the eight files of the demo, the last one for what was
    done."""
    handed_over = []
    monkeypatch.setattr(
        "xerscope.app.downloads.csv_download",
        lambda frame, *args, **options: handed_over.append((frame, options.get("sources"))),
    )
    _page(sample_dir, monkeypatch)
    ((promises, sources),) = [given for given in handed_over if "actual_forecast_pct" in given[0]]
    assert len(promises) == 7
    assert set(sources) == {path.name for path in sample_dir.glob("*.xer")}
