"""The column "Critical path drag (wd)" of the table "Longest path", on the page Delay analysis.

Definition of the expected values. Jan van den Berg, "Drag and Drag Cost: What Your Schedule Isn't Telling You"
(https://janvandenberg.substack.com/p/drag-and-drag-cost-what-your-schedule): "Set the activity's remaining duration to
zero, reschedule, and see how far the Project finish moves. That movement is the drag." Wikipedia, "Critical path drag"
(https://en.wikipedia.org/wiki/Critical_path_drag), gives the worked example.

Every expected value is a hand calculation, written in the test. The update read has the status date Monday 2026-03-02
08:00; the one before it, a week earlier, holds the same plan with the lead-in LEAD still to do, which the update read
has complete: both files store the dates their plan gives, so that the recalculated finish is P6's. "A 0-10" reads: A
starts after 0 days of work from 2 March and ends after 10. Two calendars of ``xerkit``:

- C7D, seven days of 8 h, 08:00-16:00: the calendar of the project and of the tasks unless said;
- C8, Monday to Friday, 8 h, 08:00-17:00: day 5 = 6 March, day 10 = 13 March, day 12 = 17 March, day 15 = 20 March.
"""

from __future__ import annotations

import json
import re

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_page_golden import APP
from xerkit import FM, active, done, hours, todo, xer_text

LABEL = "Critical path drag (wd)"
HELP = (
    "Working days the finish comes forward if this task's remaining duration were 0. A maximum. Do not add two tasks."
)
WEEK_BEFORE = "2026-02-23 08:00"
STATUS_DATE = pd.Timestamp("2026-03-02 08:00")
EXPECTED_FINISH_ON = {"sched_use_expect_end_flag": "Y"}
ON_THE_PATH = {"driving_path_flag": "Y"}


# --- the two updates --------------------------------------------------------------------------------------


def early_dates(start: str, finish: str) -> dict:
    return {"early_start_date": start, "early_end_date": finish}


def seven_day_dates(after_d: int, until_d: int) -> dict:
    """Early dates, on C7D, of work that starts after ``after_d`` days and ends after ``until_d``."""
    start = STATUS_DATE + pd.Timedelta(days=after_d)
    finish = STATUS_DATE + pd.Timedelta(days=until_d - 1, hours=8)
    return early_dates(f"{start:%Y-%m-%d %H:%M}", f"{finish:%Y-%m-%d %H:%M}")


def path_task(code: str, after_d: int, until_d: int, **columns) -> dict:
    """A task not started of the longest path, on C7D, that lasts from ``after_d`` to ``until_d``."""
    fields = {"clndr_id": "C7D", **hours((until_d - after_d) * 8), **seven_day_dates(after_d, until_d), **ON_THE_PATH}
    return todo(code, **{**fields, **columns})


LEAD_TO_DO = path_task("LEAD", -7, 0)  # 23 February to 1 March
LEAD_DONE = done("LEAD", clndr_id="C7D", act_start_date="2026-02-23 08:00", act_end_date="2026-03-01 16:00", **hours(0))


def delay_analysis(folder, monkeypatch, tasks, links, *, earlier_tasks=None, clndr_id="C7D", **file_options) -> AppTest:
    """The page Delay analysis on ``tasks``, read against the update of the week before."""
    before = [LEAD_TO_DO, *(tasks if earlier_tasks is None else earlier_tasks)]
    for name, rows, data_date in (
        ("a", before, WEEK_BEFORE),
        ("b", [LEAD_DONE, *tasks], f"{STATUS_DATE:%Y-%m-%d %H:%M}"),
    ):
        present = {row["task_code"] for row in rows}
        kept = [link for link in links if {link[0], link[1]} <= present]
        text = xer_text(rows, kept, data_date=data_date, project={"clndr_id": clndr_id}, **file_options)
        (folder / f"{name}.xer").write_text(text, encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    app.switch_page("views/forensics.py").run()
    ask_for_the_drag(app)
    assert not app.exception, [error.value for error in app.exception]
    return app


def ask_for_the_drag(app: AppTest) -> None:
    """Press the button of the drag, when the page computes it on request only."""
    for button in app.button:
        if "drag" in button.label.lower():
            button.click().run()
            return


# --- what the page shows ----------------------------------------------------------------------------------


def path_table(app: AppTest):
    """The table of the section "Longest path": the one with the total float of the earlier update."""
    return next(table for table in app.dataframe if "float_before_d" in table.value)


def drag_column(app: AppTest) -> tuple[str, dict]:
    """Name and settings of the column whose header is ``LABEL``."""
    settings = json.loads(path_table(app).proto.columns)
    found = {name: column for name, column in settings.items() if column.get("label") == LABEL}
    headers = [column.get("label") for column in settings.values()]
    assert len(found) == 1, f'no single column "{LABEL}" in the table "Longest path": {headers}'
    return next(iter(found.items()))


def drags(app: AppTest) -> dict[str, float | None]:
    """The column by Activity ID, in the order of the rows; None for a blank."""
    name, _ = drag_column(app)
    rows = path_table(app).value
    assert rows["task_code"].is_unique
    return {code: None if pd.isna(days) else float(days) for code, days in rows.set_index("task_code")[name].items()}


def drag_captions(app: AppTest) -> str:
    """The captions of the page that speak of the drag, in lower case."""
    return "\n".join(caption.value for caption in app.caption if "drag" in caption.value.lower()).lower()


# --- the worked example of Wikipedia ----------------------------------------------------------------------

# "Activities A, B, C, D, and E comprise the critical path, while Activities F, G, and H are off the critical path with
# floats of 15 days, 5 days, and 20 days": A 10, B 20, C 5, D 10, E 20 in a row; F 10, G 5 and H 15 beside them.
OFF_THE_PATH = {"driving_path_flag": "N"}
WIKIPEDIA_TASKS = [
    path_task("A", 0, 10),
    path_task("B", 10, 30),
    path_task("C", 30, 35),
    path_task("D", 35, 45),
    path_task("E", 45, 65),
    path_task("F", 10, 20, **OFF_THE_PATH),
    path_task("G", 35, 40, **OFF_THE_PATH),
    path_task("H", 10, 25, **OFF_THE_PATH),
]
WIKIPEDIA_PAIRS = ["AB", "BC", "CD", "DE", "AF", "FD", "CG", "GE", "AH", "HE"]
WIKIPEDIA_LINKS = [("LEAD", "A", "FS", 0), *((before, after, "FS", 0) for before, after in WIKIPEDIA_PAIRS)]


@pytest.fixture(scope="module")
def wikipedia_page(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        yield delay_analysis(tmp_path_factory.mktemp("wikipedia"), patch, WIKIPEDIA_TASKS, WIKIPEDIA_LINKS)


@pytest.mark.oracle("standard")
def test_the_column_gives_the_drags_of_the_worked_example_of_wikipedia(wikipedia_page):
    """Equivalence class: tasks not started, alone or beside others. "Activities A and E have nothing in parallel and
    therefore have drags of 10 days and 20 days"; "B has a duration of 20 and drag of 15 (equal to F's float), while C
    has a duration of only 5 days and thus drag of only 5"; D: "its drag is equal to 5, the float of G".

    By recalculation, from 65 d: A at 0, 55; B at 0, A-F-D-E = 50; C at 0, 60; D at 0, A-B-C-G-E = 60; E at 0, 45."""
    shown = drags(wikipedia_page)
    assert {code: shown[code] for code in "ABCDE"} == {"A": 10, "B": 15, "C": 5, "D": 5, "E": 20}


@pytest.mark.oracle("property")
def test_the_rows_come_largest_drag_first_and_blank_last(wikipedia_page):
    """Order asked for, on the days above: E 20, B 15, A 10, then C and D, 5 each, then LEAD, complete, blank."""
    shown = drags(wikipedia_page)
    assert list(shown.values()) == [20, 15, 10, 5, 5, None]
    assert list(shown)[-1] == "LEAD"


@pytest.mark.oracle("property")
def test_the_help_of_the_column_says_what_the_days_are_and_are_not(wikipedia_page):
    """Contract of the text. "Set the activity's remaining duration to zero" (van den Berg): the most one task can give;
    each task is tested from the same schedule, so that the days of two tasks do not add up."""
    _, settings = drag_column(wikipedia_page)
    assert HELP in (settings.get("help") or "")


# --- nothing to win: 0 ------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("beside_d", "drag_wd"), [(10, 0), (9, 1)])
def test_a_task_beside_another_chain_is_worth_what_it_has_over_it(tmp_path, monkeypatch, beside_d, drag_wd):
    """Boundary: the chain beside is as long, or one day shorter. A 10 d and B side by side, both before C 5 d: 15 d.
    A at 0 leaves B then C: 10 + 5 = 15, nothing won, shown 0; or 9 + 5 = 14, 1 won."""
    is_as_long = beside_d == 10
    tasks = [
        path_task("A", 0, 10),
        path_task("B", 0, beside_d, **(ON_THE_PATH if is_as_long else OFF_THE_PATH)),
        path_task("C", 10, 15),
    ]
    links = [("LEAD", "A", "FS", 0), ("LEAD", "B", "FS", 0), ("A", "C", "FS", 0), ("B", "C", "FS", 0)]
    assert drags(delay_analysis(tmp_path, monkeypatch, tasks, links))["A"] == drag_wd


# --- the unit, and what is set to 0 -----------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_days_are_working_days_of_the_project_calendar(tmp_path, monkeypatch):
    """Equivalence class: a calendar with days off. Monday to Friday, A 0-5 then B 5-15: the finish is Friday 20 March.
    A at 0: B 0-10, Friday 13 March: 7 calendar days, 5 working days. B at 0: Friday 6 March, 10 working days."""
    monday_to_friday = {"clndr_id": "C8"}
    tasks = [
        path_task("A", 0, 5, **monday_to_friday, **early_dates("2026-03-02 08:00", "2026-03-06 17:00")),
        path_task("B", 5, 15, **monday_to_friday, **early_dates("2026-03-09 08:00", "2026-03-20 17:00")),
    ]
    links = [("LEAD", "A", "FS", 0), ("A", "B", "FS", 0)]
    shown = drags(delay_analysis(tmp_path, monkeypatch, tasks, links, clndr_id="C8"))
    assert (shown["A"], shown["B"]) == (5, 10)


@pytest.mark.oracle("property")
def test_a_task_in_progress_is_worth_its_remaining_duration(tmp_path, monkeypatch):
    """State: in progress. "Set the activity's remaining duration to zero": A, 10 d of which 4 remain, 0-4, then B 4-9.
    The finish is day 9. A at 0: B 0-5, 4 won, not the 10 of its original duration."""
    in_progress = active(
        "A",
        clndr_id="C7D",
        act_start_date="2026-02-24 08:00",
        target_drtn_hr_cnt="80",
        remain_drtn_hr_cnt="32",
        **seven_day_dates(0, 4),
        **ON_THE_PATH,
    )
    planned = [path_task("A", -7, 3), path_task("B", 3, 8)]  # from 23 February, the status date of the week before
    links = [("A", "B", "FS", 0)]
    page = delay_analysis(tmp_path, monkeypatch, [in_progress, path_task("B", 4, 9)], links, earlier_tasks=planned)
    assert drags(page)["A"] == 4


@pytest.mark.oracle("property")
def test_a_lag_gives_no_days_to_the_task_after_it(tmp_path, monkeypatch):
    """Decision table: what holds the finish, a duration or a lag; the column is of the durations only. A 0-5, a lag
    of 10 d, B 15-20. A at 0: 10 + 5 = 15, 5 won. B at 0: 5 + 10 = 15, 5 won. The lag at 0 would win 10: on no row."""
    tasks = [path_task("A", 0, 5), path_task("B", 15, 20)]
    links = [("LEAD", "A", "FS", 0), ("A", "B", "FS", 80)]
    assert drags(delay_analysis(tmp_path, monkeypatch, tasks, links)) == {"A": 5, "B": 5, "LEAD": None}


@pytest.mark.oracle("property")
def test_a_constraint_gives_no_days_to_its_task(tmp_path, monkeypatch):
    """Decision table: a dated constraint. A 5 d, Start On or After 12 March (after day 10): 10-15. A at 0: the finish
    is the end of day 10, 5 won. Without the constraint A would run 0-5, 10 won: that is not the drag of the task."""
    held = path_task("A", 10, 15, cstr_type="CS_MSOA", cstr_date="2026-03-12 08:00")
    shown = drags(delay_analysis(tmp_path, monkeypatch, [held], [("LEAD", "A", "FS", 0)]))
    assert shown == {"A": 5, "LEAD": None}


# --- blank, and why ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def page_with_work_that_is_not_calculated(tmp_path_factory):
    """A 0-10, the level of effort L that spans it, the finish milestone Z: all three on P6's longest path."""
    level_of_effort = path_task("L", 0, 10, task_type="TT_LOE")
    milestone = path_task("Z", 10, 10, **FM, **early_dates("2026-03-11 16:00", "2026-03-11 16:00"))
    links = [("LEAD", "A", "FS", 0), ("A", "L", "SS", 0), ("A", "L", "FF", 0), ("A", "Z", "FS", 0)]
    with pytest.MonkeyPatch.context() as patch:
        folder = tmp_path_factory.mktemp("not_calculated")
        yield delay_analysis(folder, patch, [path_task("A", 0, 10), level_of_effort, milestone], links)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("code", ["L", "Z", "LEAD"])
def test_a_level_of_effort_a_milestone_and_a_complete_task_are_blank(page_with_work_that_is_not_calculated, code):
    """Equivalence classes without a remaining duration to set to 0: a level of effort takes its own from the tasks it
    spans, a milestone and a complete task have none. Blank, not 0; A beside them, 10 d alone, is worth 10."""
    shown = drags(page_with_work_that_is_not_calculated)
    assert (shown["A"], shown[code]) == (10, None)


@pytest.mark.oracle("property")
def test_the_caption_says_why_a_level_of_effort_and_a_milestone_are_blank(page_with_work_that_is_not_calculated):
    captions = drag_captions(page_with_work_that_is_not_calculated)
    assert re.search("levels? of effort", captions) and "milestone" in captions


@pytest.fixture(scope="module")
def page_with_another_finish_than_p6(tmp_path_factory):
    """A 0-10 on C7D ends on 11 March 16:00; the file stores 12 March 16:00, one working day later."""
    a_day_later = path_task("A", 0, 10, early_end_date="2026-03-12 16:00")
    with pytest.MonkeyPatch.context() as patch:
        folder = tmp_path_factory.mktemp("another_finish")
        yield delay_analysis(folder, patch, [a_day_later], [("LEAD", "A", "FS", 0)])


@pytest.mark.oracle("property")
def test_the_column_is_blank_when_the_recalculated_finish_is_not_that_of_p6(page_with_another_finish_than_p6):
    """Boundary: one working day between the two finishes (none in the tests above). The recalculation is not P6's
    schedule there: its 10 d for A are not shown."""
    assert drags(page_with_another_finish_than_p6) == {"A": None, "LEAD": None}


@pytest.mark.oracle("property")
def test_the_caption_says_that_the_recalculated_finish_is_not_that_of_p6(page_with_another_finish_than_p6):
    captions = drag_captions(page_with_another_finish_than_p6)
    assert "p6" in captions and "finish" in captions


@pytest.mark.oracle("property")
@pytest.mark.parametrize("stored_time", ["12:00", "15:50"])
def test_the_caption_tells_apart_two_finishes_of_the_same_day(tmp_path, monkeypatch, stored_time):
    """Boundary: less than one working day between the two finishes. A 0-10 on C7D ends on 11 March 16:00; the file
    stores the same day, 4 h earlier (half a day of 8 h) or 10 minutes earlier (0.02 day, 0.0 with one decimal). The
    day alone would give the same date twice."""
    earlier_that_day = path_task("A", 0, 10, early_end_date=f"2026-03-11 {stored_time}")
    page = delay_analysis(tmp_path, monkeypatch, [earlier_that_day], [("LEAD", "A", "FS", 0)])
    assert drags(page) == {"A": None, "LEAD": None}
    captions = drag_captions(page)
    assert "recalculated finish (11 mar 2026 16:00)" in captions and f"p6's (11 mar 2026 {stored_time})" in captions


@pytest.mark.oracle("property")
def test_a_task_whose_days_the_calculation_cannot_read_is_not_shown_as_0(tmp_path, monkeypatch):
    """Error guessing, the limit written in docs/formulas.md 5.7: an expected finish put aside by a finish link.
    Monday to Friday: A 0-10; B, 12 d, expected on 4 March (day 3), finishes with A (FF). A's day 10 is after day 3, so
    B runs its 12 d: 0-12, finish 17 March. A at 0: B is expected on day 3 again, 9 won. The calculation does not list
    A: 0 would be false; blank, or the 9 days, is right."""
    monday_to_friday = {"clndr_id": "C8"}
    tasks = [
        path_task("A", 0, 10, **monday_to_friday, **early_dates("2026-03-02 08:00", "2026-03-13 17:00")),
        path_task(
            "B",
            0,
            12,
            expect_end_date="2026-03-04 17:00",
            **monday_to_friday,
            **early_dates("2026-03-02 08:00", "2026-03-17 17:00"),
        ),
    ]
    links = [("LEAD", "A", "FS", 0), ("LEAD", "B", "FS", 0), ("A", "B", "FF", 0)]
    page = delay_analysis(tmp_path, monkeypatch, tasks, links, clndr_id="C8", sched=EXPECTED_FINISH_ON)
    assert drags(page)["A"] in (None, 9)
