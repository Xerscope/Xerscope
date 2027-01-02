"""The section "If this task lasts longer" of the task details: on the Gantt (a tab of the panel) and on the Tasks page.

Each schedule is small enough to date by hand; the docstring of the test gives the dates, and the file holds the same
ones (``dated``) unless the test is about a file that differs. C8, links and status date as in test_longer_task.py.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pytest
from test_app import _ok, _run, downloads  # noqa: F401
from test_longer_task import following, lasting
from xerkit import FM, active, done, hours, todo, xer_text

from xerscope.analysis.schedule import cpm
from xerscope.analysis.schedule.what_if import longer_task
from xerscope.app.base.ui import COLUMNS
from xerscope.viz import gantt as gantt_viz

pytestmark = pytest.mark.oracle("property")

TITLE = "If this task lasts longer"
RESOURCES = "Resources are not levelled: two tasks that share a crew do not delay each other here."
# What tells each of the other five sentences from the rest of the page, whatever its figures.
MARKS = {
    "option": "Some work was done out of sequence",
    "held": "The delay stops at a date",
    "dates": "other dates in the file",
    "earlier": "working days earlier: a link or a date holds its finish",
    "nobody": "No other task finishes later",
    "free float": "working days of free float",
    "expected finish": "has an expected finish",
}


def dated(task: dict, start: str, finish: str) -> dict:
    """``task`` with the early dates of the file, month-day of 2026: a start at 08:00 and a finish at 17:00."""
    return task | {"early_start_date": f"2026-{start} 08:00", "early_end_date": f"2026-{finish} 17:00"}


def gantt_on(folder, monkeypatch, tasks, links, task_code: str = "A", **file_parts):
    """The Gantt with the section of ``task_code`` open, on a folder of one file."""
    (folder / "one.xer").write_text(xer_text(tasks, links, **file_parts), encoding="utf-8")
    at = _run(folder, monkeypatch)
    at.switch_page("views/gantt.py").run()
    return pick(at, task_code)


def pick(at, task_code: str):
    at.session_state["gantt_task"] = task_code
    at.session_state["gantt_task_tabs"] = TITLE
    at.run()
    _ok(at)
    return at


def recalculate_buttons(at) -> list:
    return [button for button in at.main.button if button.label == "Recalculate"]


def ask(at, days: float | None = None):
    """Press the button, after typing the number of working days when one is given."""
    if days is not None:
        at.number_input(key="longer_days").set_value(days).run()
    recalculate_buttons(at)[0].click().run()
    _ok(at)
    return at


def text_of(at) -> str:
    """The sentences of the page, without the escapes of the names read from the file."""
    boxes = [element for kind in ("caption", "markdown", "info", "warning") for element in at.main.get(kind)]
    return "\n".join(box.value for box in boxes).replace("\\", "")


def tables(at) -> list[pd.DataFrame]:
    """The tables of the tasks that finish later."""
    return [grid.value for grid in at.main.dataframe if "finish_later_d" in grid.value.columns]


TWO_TASKS = [dated(lasting("A", 5), "03-02", "03-06"), dated(lasting("Z", 5), "03-09", "03-13")]
TWO_LINKS = following("A", "Z")


# --- asked, then answered -------------------------------------------------------------------------


def test_nothing_is_calculated_until_the_reader_asks(tmp_path, monkeypatch):
    """A (5) then Z (5). Opened: 5 days proposed, no run with a longer task and no answer. Asked: one run, 40 h."""
    runs = []

    def recorded(snapshot, extra_hours=None, options=None, base=None):
        runs.append(extra_hours)
        return cpm.schedule(snapshot, extra_hours, options, base)

    monkeypatch.setattr(longer_task, "schedule", recorded)
    at = gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS)
    assert at.number_input(key="longer_days").value == 5
    assert [extra_hours for extra_hours in runs if extra_hours] == []
    assert tables(at) == [] and RESOURCES not in text_of(at)
    ask(at)
    assert [extra_hours for extra_hours in runs if extra_hours] == [{"A": 40}]


def test_the_answer_is_the_table_and_the_project_finish(tmp_path, monkeypatch):
    """Z goes from Mon 9 - Fri 13 to Mon 16 - Fri 20 with 5 days more, and to Wed 11 - Tue 17 with 2."""
    at = ask(gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS))
    (moved,) = tables(at)
    assert moved["task_code"].tolist() == ["Z"]
    assert moved[["start_before", "start_after", "finish_before", "finish_after"]].iloc[0].tolist() == [
        pd.Timestamp(date) for date in ("2026-03-09 08:00", "2026-03-16 08:00", "2026-03-13 17:00", "2026-03-20 17:00")
    ]
    assert "The project finish goes from 13 Mar 2026 to 20 Mar 2026: 5.0 working days later." in text_of(at)
    ask(at, 2)
    assert tables(at)[0]["finish_after"].tolist() == [pd.Timestamp("2026-03-17 17:00")]
    assert "The project finish goes from 13 Mar 2026 to 17 Mar 2026: 2.0 working days later." in text_of(at)


def test_the_answer_of_one_task_is_not_shown_under_another(tmp_path, monkeypatch):
    """Asked on A, then Z opened: no table until it is asked on Z too."""
    at = ask(gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS))
    assert len(tables(at)) == 1
    pick(at, "Z")
    assert tables(at) == [] and RESOURCES not in text_of(at)
    ask(at)
    assert "No other task finishes later by 1 working day or more" in text_of(at)


def test_the_answer_of_one_update_is_not_shown_under_another(tmp_path, monkeypatch):
    """Two updates hold A and Z: asked on the second, one week later, then the first is shown: nothing until asked.

    In the second Z goes from Mon 16 - Fri 20 to Mon 23 - Fri 27, in the first from Mon 9 - Fri 13 to Mon 16 - Fri 20.
    """
    earlier = xer_text(TWO_TASKS, TWO_LINKS)
    (tmp_path / "earlier.xer").write_text(earlier, encoding="utf-8")
    later = [dated(lasting("A", 5), "03-09", "03-13"), dated(lasting("Z", 5), "03-16", "03-20")]
    at = ask(gantt_on(tmp_path, monkeypatch, later, TWO_LINKS, data_date="2026-03-09 08:00"))
    assert tables(at)[0]["finish_after"].tolist() == [pd.Timestamp("2026-03-27 17:00")]
    update = next(box for box in at.main.selectbox if box.key == "gantt_snap")
    update.set_value(update.options[0]).run()
    pick(at, "A")
    assert len(recalculate_buttons(at)) == 1
    assert tables(at) == [] and RESOURCES not in text_of(at)
    ask(at)
    assert tables(at)[0]["finish_after"].tolist() == [pd.Timestamp("2026-03-20 17:00")]


def test_the_project_finish_that_does_not_move_is_said(tmp_path, monkeypatch):
    """A (1) on Mon 2, B (1) on Tue 3, X (5) to Fri 6, Z (1) on Mon 9. A, 2 days longer: B on Thu 5, Z on Mon 9."""
    tasks = [
        dated(lasting("A", 1), "03-02", "03-02"),
        dated(lasting("B", 1), "03-03", "03-03"),
        dated(lasting("X", 5), "03-02", "03-06"),
        dated(lasting("Z", 1), "03-09", "03-09"),
    ]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, [*following("A", "B", "Z"), *following("X", "Z")]), 2)
    assert tables(at)[0]["task_code"].tolist() == ["B"]
    assert "The project finish does not move: 09 Mar 2026." in text_of(at)


def test_a_project_that_finishes_earlier_is_said_so(tmp_path, monkeypatch):
    """X (10) holds the finish of A (5) on Fri 13; B (20) starts with A, Mon 9, and ends Mon 6 April (Fri 3 off).
    A, 5 days longer, starts Mon 2: B ends Fri 27 March, 5 days earlier."""
    tasks = [
        dated(lasting("X", 10), "03-02", "03-13"),
        dated(lasting("A", 5), "03-09", "03-13"),
        dated(lasting("B", 20), "03-09", "04-06"),
    ]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, [("X", "A", "FF", 0), ("A", "B", "SS", 0)]))
    assert "The project finish goes from 06 Apr 2026 to 27 Mar 2026: 5.0 working days earlier." in text_of(at)
    assert tables(at) == []


@pytest.mark.parametrize(
    ("task", "links", "sentence"),
    [
        (TWO_TASKS[0], [], "A finishes 13 Mar 2026 instead of 06 Mar 2026."),
        (TWO_TASKS[0] | {"expect_end_date": "2026-03-13 17:00"}, [],
         "With its expected finish put aside, A finishes 20 Mar 2026 instead of 13 Mar 2026."),
        (dated(lasting("A", 5), "03-09", "03-13"), [("X", "A", "FF", 0)], "A still finishes 13 Mar 2026."),
    ],
    ids=["free", "expected finish", "finish link"],
)  # fmt: skip
def test_the_answer_opens_with_the_finish_of_the_task_itself(tmp_path, monkeypatch, task, links, sentence):
    """A (5), 5 days longer: from Fri 6 to Fri 13; from its expected finish, Fri 13, to Fri 20; X (10) holds Fri 13."""
    tasks = [task, dated(lasting("X", 10), "03-02", "03-13")]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, links, sched={"sched_use_expect_end_flag": "Y"}))
    sentences = [box.value.replace("\\", "") for box in at.main.markdown]
    (project_finish,) = [place for place, text in enumerate(sentences) if text.startswith("The project finish")]
    assert sentence in sentences[:project_finish]


@pytest.mark.parametrize(
    ("days", "finish", "free_float"),
    [
        (4, "A still finishes 11 Mar 2026.", ["it has 4.0 working days of free float left."]),
        (6, "A finishes 12 Mar 2026 instead of 11 Mar 2026.", []),
    ],
    ids=["the whole", "a part"],
)  # fmt: skip
def test_a_link_holds_the_finish_of_the_task_then_a_part_of_it(tmp_path, monkeypatch, days, finish, free_float):
    """X (8) holds the finish of A (3) on Wed 11, and Y (12) the start of Z on Wed 18: Thu 12 to Tue 17, 4 days, free.

    4 days longer, A (7) runs Tue 3 to Wed 11: the 4 days are all left. 6 days longer, A (9) starts on Mon 2, the
    status date, and ends Thu 12: later, though it starts 5 days earlier. Its free float, below 6 days, is not given.
    """
    tasks = [
        dated(lasting("X", 8), "03-02", "03-11"),
        dated(lasting("A", 3), "03-09", "03-11"),
        dated(lasting("Y", 12), "03-02", "03-17"),
        dated(lasting("Z", 2), "03-18", "03-19"),
    ]
    links = [("X", "A", "FF", 0), *following("A", "Z"), *following("Y", "Z")]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, links), days)
    text = text_of(at)
    assert finish in text.splitlines()
    assert "No other task finishes later by 1 working day or more" in text
    assert [line.rpartition(", ")[2] for line in text.splitlines() if MARKS["free float"] in line] == free_float


def test_the_free_float_left_is_read_in_days_of_the_calendar_of_the_task(tmp_path, monkeypatch):
    """A (20 h on C10, 10 h a day) ends Tue 3; Y (12) holds Z until Wed 18: Wed 4 to Tue 17 free, 10 days of 10 h.

    3 days longer, A ends Fri 6: 7 days of 10 h are left, 8.8 if they were read as days of 8 h.
    """
    tasks = [
        todo("A", clndr_id="C10", early_start_date="2026-03-02 08:00", early_end_date="2026-03-03 18:00", **hours(20)),
        dated(lasting("Y", 12), "03-02", "03-17"),
        dated(lasting("Z", 2), "03-18", "03-19"),
    ]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, [*following("A", "Z"), *following("Y", "Z")]), 3)
    assert (
        "A has 10.0 working days of free float. Made 3 working days longer, it has 7.0 working days of free float left."
        in text_of(at)
    )


def test_the_tasks_that_move_are_counted_with_the_immediate_successors(tmp_path, monkeypatch):
    """A (5), then the milestone M and B (1), then C (1) after B: three finish later, M and B right after A."""
    tasks = [
        TWO_TASKS[0],
        dated(todo("M", **FM), "03-06", "03-06"),
        dated(lasting("B", 1), "03-09", "03-09"),
        dated(lasting("C", 1), "03-10", "03-10"),
    ]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, [*following("A", "M"), *following("A", "B", "C")]))
    counted = (
        "Tasks that finish later by 1 working day or more, milestones included: 3, of which 2 immediate successors."
    )
    assert counted in text_of(at)
    assert sorted(tables(at)[0]["task_code"]) == ["B", "C", "M"]


@pytest.mark.parametrize("days", [1, 5], ids=["nobody moves", "a task moves"])
def test_how_to_read_is_there_once_whether_a_task_moves_or_not(tmp_path, monkeypatch, days):
    """A (1) has 4 days of free float: nobody moves with 1 day more, Z does with 5."""
    at = ask(gantt_on(tmp_path, monkeypatch, WITH_FREE_FLOAT, [*following("A", "Z"), *following("X", "Z")]), days)
    how = "one row per open task or milestone that finishes later"
    assert text_of(at).count(how) == 1


# --- the six sentences ----------------------------------------------------------------------------

OUT_OF_SEQUENCE = [
    dated(lasting("A", 2), "03-02", "03-03"),
    dated(active("B", **hours(8)), "03-04", "03-04"),
]
HELD_BY_A_DATE = [TWO_TASKS[0], TWO_TASKS[1] | {"cstr_type": "CS_MANDSTART", "cstr_date": "2026-03-09 08:00"}]
STARTS_EARLIER = [
    dated(lasting("X", 10), "03-02", "03-13"),
    dated(lasting("A", 5), "03-09", "03-13"),
    dated(lasting("Z", 5), "03-16", "03-20"),
]
WITH_FREE_FLOAT = [
    dated(lasting("A", 1), "03-02", "03-02"),
    dated(lasting("X", 5), "03-02", "03-06"),
    dated(lasting("Z", 1), "03-09", "03-09"),
]
EXPECTED_FINISH = [
    dated(lasting("A", 5, expect_end_date="2026-03-13 17:00"), "03-02", "03-13"),
    dated(lasting("Z", 5), "03-16", "03-20"),
]
OTHER_DATES = [*TWO_TASKS[:1], dated(lasting("Z", 5), "03-10", "03-16"), dated(lasting("Y", 1), "03-17", "03-17")]


@pytest.mark.parametrize(
    ("tasks", "links", "days", "expected"),
    [
        (TWO_TASKS, TWO_LINKS, 5, {}),
        (OUT_OF_SEQUENCE, following("A", "B"), 5,
         {"option": "Some work was done out of sequence: this follows the scheduling option of the file, "
                    "Retained Logic."}),
        (HELD_BY_A_DATE, TWO_LINKS, 5,
         {"held": "The delay stops at a date: Z (mandatory date).",
          "nobody": "No other task finishes later by 1 working day or more."}),
        ([WITH_FREE_FLOAT[0], HELD_BY_A_DATE[1]], TWO_LINKS, 6,
         {"held": "The delay stops at a date: Z (mandatory date).",
          "nobody": "No other task finishes later by 1 working day or more."}),
        (OTHER_DATES, following("A", "Z", "Y"), 5,
         {"dates": "2 tasks have other dates in the file: the dates before are recalculated here, not P6's."}),
        (STARTS_EARLIER, [("X", "A", "FF", 0), *following("A", "Z")], 5,
         {"earlier": "A starts 5.0 working days earlier: a link or a date holds its finish.",
          "nobody": "No other task finishes later by 1 working day or more."}),
        (TWO_TASKS[:1] + [dated(lasting("Z", 5), "03-02", "03-06")], [("A", "Z", "SS", 0)], 5,
         {"nobody": "No other task finishes later by 1 working day or more."}),
        (EXPECTED_FINISH, TWO_LINKS, 5,
         {"expected finish": "A has an expected finish, 13 Mar 2026, put aside here: P6 would set the Remaining "
                             "Duration back to it, and no task would move."}),
        (WITH_FREE_FLOAT, [*following("A", "Z"), *following("X", "Z")], 4,
         {"nobody": "No other task finishes later by 1 working day or more: A has 4.0 working days of free float.",
          "free float": "A has 4.0 working days of free float. Made 4 working days longer, it has 0.0 working days of "
                        "free float left."}),
    ],
    ids=["none but the resources", "out of sequence", "mandatory date",
         "mandatory date past the free float", "other dates in the file", "starts earlier",
         "start to start", "expected finish", "nobody moves"],
)  # fmt: skip
def test_each_sentence_is_said_when_it_applies_and_only_then(tmp_path, monkeypatch, tasks, links, days, expected):
    """One schedule per sentence; the one on resources is always there.

    Out of sequence: B has started, its predecessor A is open. Mandatory date: Z starts Mon 9 whatever the logic.
    Past the free float: A (1) has Tue 3 to Fri 6 free, 4 days; 6 days longer it ends Tue 10, and the date holds Z.
    Other dates: Z and Y are one day later in the file than Mon 9 - Fri 13 and Mon 16. Starts earlier: X (10) holds the
    finish of A (5) on Fri 13. Nobody: A (1) has Tue 3 to Fri 6 free, as X (5) holds Z. Nobody moves for a date or
    a start to start link too: the free float is given only when it covers the days asked. Expected finish: Fri 13 is
    the finish of A in P6 whatever its Remaining Duration.
    """
    options = {"sched_retained_logic": "Y", "sched_progress_override": "N", "sched_use_expect_end_flag": "Y"}
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, links, sched=options), days)
    text = text_of(at)
    assert RESOURCES in text
    assert [sentence for sentence in expected.values() if sentence not in text] == []
    assert {name for name, mark in MARKS.items() if mark in text} == set(expected)
    assert len(tables(at)) == (0 if "nobody" in expected else 1)  # a sentence, not an empty table


@pytest.mark.parametrize(
    ("count", "ending"), [(5, "Z5 (mandatory date)."), (7, "Z5 (mandatory date) and 2 other tasks.")]
)
def test_five_dates_are_named_and_the_others_counted(tmp_path, monkeypatch, count, ending):
    """A (5) leads to ``count`` tasks held on Mon 9 March: A, 5 days longer, goes past each date."""
    held = [TWO_TASKS[1] | HELD_BY_A_DATE[1] | {"task_code": f"Z{number}"} for number in range(1, count + 1)]
    links = [("A", task["task_code"], "FS", 0) for task in held]
    at = ask(gantt_on(tmp_path, monkeypatch, [TWO_TASKS[0], *held], links))
    named = ", ".join(f"Z{number} (mandatory date)" for number in range(1, 5))
    assert f"The delay stops at a date: {named}, {ending}" in text_of(at)


def test_the_option_named_is_the_one_of_the_file(tmp_path, monkeypatch):
    """Progress Override: B goes on, on Mon 2, whatever A lasts."""
    tasks = [OUT_OF_SEQUENCE[0], dated(active("B", **hours(8)), "03-02", "03-02")]
    options = {"sched_retained_logic": "N", "sched_progress_override": "Y"}
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, following("A", "B"), sched=options))
    assert "the scheduling option of the file, Progress Override." in text_of(at)
    assert tables(at) == []


# --- not offered ----------------------------------------------------------------------------------


def test_the_section_says_why_it_is_not_offered_and_has_no_button(tmp_path, monkeypatch):
    tasks = [
        done("DONE"),
        lasting("EFFORT", 5, task_type="TT_LOE"),
        todo("GATE", **FM),
        active("EMPTY", **hours(0)),
        lasting("LATEST", 5, cstr_type="CS_ALAP"),
        lasting("A", 5),
    ]
    at = gantt_on(tmp_path, monkeypatch, tasks, [("A", "EFFORT", "SS", 0), ("A", "EFFORT", "FF", 0)])
    assert len(recalculate_buttons(at)) == 1
    sentences = {
        "DONE": "This task is complete: it has no Remaining Duration to make longer.",
        "EFFORT": "This task is a level of effort: its dates come from the tasks it is linked to.",
        "GATE": "This task is a milestone: it has no duration.",
        "EMPTY": "This task has no Remaining Duration left to make longer.",
        "LATEST": "This task is As Late As Possible: made longer, it starts earlier instead of finishing later.",
    }
    for task_code, sentence in sentences.items():
        pick(at, task_code)
        assert sentence in text_of(at), task_code
        assert recalculate_buttons(at) == [], task_code


def test_a_loop_in_the_logic_is_said_instead_of_an_answer(tmp_path, monkeypatch):
    """A and Z wait for each other: nothing can be recalculated, and the page stays up."""
    at = ask(gantt_on(tmp_path, monkeypatch, TWO_TASKS, [*TWO_LINKS, ("Z", "A", "FS", 0)]))
    assert "This update cannot be recalculated." in "\n".join(error.value for error in at.main.error)
    assert tables(at) == [] and RESOURCES not in text_of(at)


# --- words, columns, the Tasks page, downloads ----------------------------------------------------


def test_the_words_are_those_of_p6(tmp_path, monkeypatch):
    at = ask(gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS))
    shown = f"{text_of(at)} {' '.join(COLUMNS[name][0] for name in tables(at)[0].columns)}".lower()
    assert [word for word in ("domino", "knock-on", "overrun", "ripple", "gao") if word in shown] == []


def test_the_columns_are_labelled():
    """The names of the table, in its order, as COLUMNS writes them for every page."""
    labels = {name: COLUMNS[name][0] for name in longer_task.MOVED_COLUMNS if name in COLUMNS}
    assert labels == {
        "task_code": "Task ID",
        "task_name": "Task name",
        "start_before": "Start before",
        "start_after": "Start after",
        "finish_before": "Finish before",
        "finish_after": "Finish after",
        "finish_later_d": "Later by (wd)",
        "float_before_d": "Total float before (wd)",
        "immediate_successor": "Immediate successor",
    }


def test_a_long_task_name_does_not_push_the_last_column_out_of_view(tmp_path, monkeypatch):
    """Nine columns in about 1,010 pixels: the name has a set width, and the float the short title of P6."""
    tasks = [TWO_TASKS[0], TWO_TASKS[1] | {"task_name": "Masonry of the north wall, second floor, " * 3}]
    at = ask(gantt_on(tmp_path, monkeypatch, tasks, TWO_LINKS))
    (grid,) = [grid for grid in at.main.dataframe if "finish_later_d" in grid.value.columns]
    shown = json.loads(grid.proto.columns)
    assert shown["task_name"]["width"] <= 160
    assert shown["float_before_d"]["label"] == "Total float (wd)"


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Equipment setting", "Equipment setting"),
        ("Piping installation – unit 10", "Piping inst… – unit 10"),
        ("Piping installation – unit 11", "Piping inst… – unit 11"),
        ("Equipment delivery – unit 12", "Equipment d… – unit 12"),
        ("Equipment setting – unit 12", "Equipment s… – unit 12"),
        ("Masonry of the north wall, second floor, " * 3 + "zone 12", "Masonry of …r, zone 12"),
    ],
)
def test_a_long_task_name_is_shown_with_its_end(tmp_path, monkeypatch, name, shown):
    """Two names that differ by their end read apart; the value the filter and a click read is whole."""
    at = ask(gantt_on(tmp_path, monkeypatch, [TWO_TASKS[0], TWO_TASKS[1] | {"task_name": name}], TWO_LINKS))
    (grid,) = [grid for grid in at.main.dataframe if "finish_later_d" in grid.value.columns]
    assert grid.value["task_name"].tolist() == [name]
    display_values = pa.ipc.open_stream(grid.proto.arrow_data.styler.display_values).read_pandas()
    assert display_values.iloc[0, grid.value.columns.get_loc("task_name")] == shown


def send(at, widget_id: str, **value) -> None:
    """Run the page with what the browser sends for a widget AppTest has no class for."""
    states = at._tree.get_widget_states()
    states.widgets.add(id=widget_id, **value)
    at._run(widget_state=states)
    _ok(at)


def select_first_row(at) -> None:
    (grid,) = [grid for grid in at.main.dataframe if "finish_later_d" in grid.value.columns]
    send(at, grid.proto.id, string_value=json.dumps({"selection": {"rows": [0], "columns": [], "cells": []}}))


def test_a_row_opens_its_task_on_the_gantt(tmp_path, monkeypatch):
    at = ask(gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS))
    select_first_row(at)
    next(button for button in at.main.button if button.label == "Open Z in the Gantt").click().run()
    _ok(at)
    assert at.session_state["gantt_task"] == "Z"


def test_a_row_opens_its_task_on_the_tasks_page(tmp_path, monkeypatch):
    at = gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS)
    at.switch_page("views/tasks.py").run()
    at.session_state["tasks_picked"] = "A"
    ask(at.run())
    select_first_row(at)
    assert at.session_state["tasks_picked"] == "Z"


def test_the_sheet_beside_the_chart_opens_the_section(tmp_path, monkeypatch):
    """The button of the sheet, under Open Trace Logic, sends the task: its tab under the chart is the one open.

    The event is the one gantt.js sends for the button, read in the script: the page must hear that very name.
    """
    at = gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS)
    at.session_state["gantt_task_tabs"] = "Details"
    at.run()
    assert recalculate_buttons(at) == []
    chart = at.get("bidi_component")[0].proto
    scripts = Path(gantt_viz.__file__).parent
    button_event = r'askLonger: \(\) => setTriggerValue\("(\w+)", payload\.task\.code\)'
    (event,) = re.findall(button_event, (scripts / "gantt.js").read_text(encoding="utf-8"))
    sent = json.dumps([{"event": event, "value": "A"}])
    send(at, f"$$STREAMLIT_INTERNAL_KEY_{chart.id}__events", json_trigger_value=sent)
    assert at.session_state["gantt_task_tabs"] == TITLE
    assert len(recalculate_buttons(at)) == 1
    sheet = (scripts / "gantt_side.js").read_text(encoding="utf-8")
    assert f'actionButton("{TITLE}, below the chart", actions.askLonger' in sheet


def test_the_tasks_page_has_the_section_too(tmp_path, monkeypatch):
    """A tab after P6's own. Z goes from Mon 9 - Fri 13 to Mon 16 - Fri 20."""
    at = gantt_on(tmp_path, monkeypatch, TWO_TASKS, TWO_LINKS)
    at.switch_page("views/tasks.py").run()
    at.session_state["tasks_picked"] = "A"
    at.run()
    _ok(at)
    assert at.tabs[-1].label == TITLE
    ask(at)
    assert tables(at)[0]["finish_after"].tolist() == [pd.Timestamp("2026-03-20 17:00")]


@pytest.mark.parametrize("anonymous", [True, False], ids=["switched on", "switched off"])
def test_the_switch_decides_whether_the_table_names_the_tasks(
    tmp_path, monkeypatch, downloads, anonymous  # noqa: F811
):  # fmt: skip
    """Anonymous exports on: new Task IDs and names, the same dates and days. Off: those of the file."""
    tasks = [TWO_TASKS[0], TWO_TASKS[1] | {"task_code": "ZEBRA-1", "task_name": "Masonry by Dupont"}]
    at = gantt_on(tmp_path, monkeypatch, tasks, following("A", "ZEBRA-1"))
    at.sidebar.toggle(key="anon_exports").set_value(anonymous).run()
    ask(at)
    for button in [button for button in at.main.button if button.label.startswith("Prepare")]:
        button.click().run()
    _ok(at)
    texts = [data.decode("utf-8-sig", errors="replace") for data in downloads.values()]
    (text,) = {text for text in texts if "finish_later_d" in text}
    row = pd.read_csv(io.StringIO(text)).iloc[0]
    assert (row["finish_later_d"], str(row["finish_after"])[:10]) == (5, "2026-03-20")
    if anonymous:
        assert "ZEBRA" not in text and "Dupont" not in text
        assert row["task_code"].startswith("XA")
    else:
        assert (row["task_code"], row["task_name"]) == ("ZEBRA-1", "Masonry by Dupont")
