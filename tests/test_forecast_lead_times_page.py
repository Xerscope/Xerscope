"""Completion rate, the table of the past forecast finishes by lead time, as the page shows it.

Sources. The dates are P6's (Finish, Actual Finish); the lead times, the 28 days and the least number of tasks are
definitions of the project. The counts themselves are in ``test_forecast_lead_times``.

The site of ``two_files``: Monday 2026-06-01 08:00 and, 119 days later, Monday 2026-09-28 08:00. CIV: 20 tasks forecast
42 days ahead, 1 finished on the day, 10 three days late, 8 ten days late, 1 open; 3 more were deleted and 2 are
complete without a date. ELE: 10 tasks forecast 20 days ahead, 4 finished on the day and 6 twenty-one days late; and 9
tasks forecast 7 days ahead, all finished on the day.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from test_completion_rate import (
    as_shown,
    elements_of,
    headings,
    old_terms_in,
    open_page,
    pick_trade,
    pick_weeks,
    plain,
    visible_columns,
)
from test_past_promises import due_at, finished_at, with_blanks
from xerkit import done, xer_text

from xerscope.analysis.readings import READINGS

PAST, SHOWN = "2026-06-01 08:00", "2026-09-28 08:00"
SECTION = "Forecast against actual finishes"
LABELS = [
    "Forecast", "Forecast finishes", "Tasks", "Finished by the date", "1 week later", "2 weeks later", "4 weeks later",
]  # fmt: skip
CIV_ROW = ["4 to 8 weeks", 20, 20, 5, 55, 95, 95]
ELE_ROWS = [["Up to 2 weeks", 9, 9, None, None, None, None], ["2 to 4 weeks", 10, 10, 40, 40, 40, 100]]
CIV_SENTENCE = (
    "Of the finishes forecast 4 to 8 weeks ahead, 5 % were made by the date, 55 % a week later, 95 % two weeks later."
)
ELE_SENTENCE = (
    "Of the finishes forecast 2 to 4 weeks ahead, 40 % were made by the date, 40 % a week later, 40 % two weeks later."
)
FOUR_WEEKS_OVER = re.compile(r"\b(28 days|4 weeks|four weeks)\b")


def day(count: int) -> str:
    """17:00, ``count`` calendar days after Monday 2026-06-01."""
    return f"{pd.Timestamp('2026-06-01') + pd.Timedelta(days=count):%Y-%m-%d} 17:00"


def write_file(folder: Path, status_date: str, tasks: list[dict]) -> None:
    """One file of the site, its tasks given the trade their Task ID starts with."""
    codes = [(task["task_code"], "Trade", task["task_code"][:3]) for task in tasks]
    text = xer_text(tasks, codes=codes, data_date=status_date)
    (folder / f"{status_date[:10]}.xer").write_text(text, encoding="utf-8")


@pytest.fixture
def two_files(tmp_path):
    """The site of the docstring above, and one task to come so that the last file still forecasts."""
    civil = [f"CIV{number:02d}" for number in range(1, 26)]
    far, near = ([f"ELE{series}{number:02d}" for number in range(1, last)] for series, last in (("A", 11), ("B", 10)))
    before = [due_at(code, day(42)) for code in civil]
    before += [due_at(code, day(20)) for code in far] + [due_at(code, day(7)) for code in near]
    days_late = [0] + [3] * 10 + [10] * 8
    after = [finished_at(code, day(42 + late)) for code, late in zip(civil, days_late, strict=False)]
    after += [due_at(civil[19], "2026-10-09 17:00")]
    after += [done(code, act_end_date="") for code in civil[23:]]
    after += [finished_at(code, day(20 if i < 4 else 41)) for i, code in enumerate(far)]
    after += [finished_at(code, day(7)) for code in near]
    write_file(tmp_path, PAST, before)
    write_file(tmp_path, SHOWN, after + [due_at("ELEC01", "2026-10-09 17:00")])
    return tmp_path


def section_of(at: AppTest) -> list:
    """The elements in view under the heading of the section, up to the next heading."""
    in_view = [element for folds, element in elements_of(at.main) if not folds]
    places = [i for i, element in enumerate(in_view) if element.type == "subheader"]
    start = next(i for i in places if in_view[i].value == SECTION)
    return in_view[start + 1 : next(i for i in places if i > start)]


def has_lead_times(element) -> bool:
    """Whether ``element`` is the table by lead time, told by its columns."""
    if element.type != "dataframe":
        return False
    return [setting.get("label") for setting in visible_columns(element).values()] == LABELS


def lead_time_rows(at: AppTest) -> list[list]:
    """The rows with a forecast of the one table by lead time, as its reader sees them."""
    tables = [as_shown(element) for element in section_of(at) if has_lead_times(element)]
    assert len(tables) == 1, f"{len(tables)} tables by lead time in the section"
    rows = [with_blanks(row) for row in tables[0].round(6).to_numpy().tolist()]
    return [row for row in rows if row[1]]


def texts(elements: list) -> list[str]:
    """What ``elements`` write, tables apart."""
    return [plain(str(element.value)) for element in elements if element.type in ("markdown", "caption", "info")]


def is_said(sentence: str, elements: list) -> bool:
    return any(sentence in text for text in texts(elements))


@pytest.mark.oracle("standard")
def test_the_table_stands_under_the_one_by_update_between_its_sentence_and_its_line(two_files, monkeypatch):
    """Known answer, by hand. CIV, 20 tasks: 1, 11, 19 and 19, 5, 55, 95 and 95 %. ELE, 10 tasks: 4, 4, 4 and 10; 9
    tasks give no share. The 3 deleted tasks and the 2 without a date are in the line, which says which dates are
    read."""
    at = open_page(two_files, monkeypatch)
    assert lead_time_rows(at) == [*ELE_ROWS, CIV_ROW]
    section = section_of(at)
    tables = [i for i, element in enumerate(section) if element.type == "dataframe"]
    place = next(i for i, element in enumerate(section) if has_lead_times(element))
    assert tables == [tables[0], place]
    assert is_said(CIV_SENTENCE, section[tables[0] : place])
    under = " ".join(texts(section[place + 1 :]))
    assert FOUR_WEEKS_OVER.search(under)
    assert {"2", "3"} <= set(re.findall(r"\b\d+\b", under))


@pytest.mark.oracle("standard")
def test_the_table_is_the_one_of_the_part_picked(two_files, monkeypatch):
    """State transition, whole project, ELE, CIV: the rows and the sentence follow."""
    at = open_page(two_files, monkeypatch)
    pick_trade(at)
    for part, rows, sentence in (("ELE", ELE_ROWS, ELE_SENTENCE), ("CIV", [CIV_ROW], CIV_SENTENCE)):
        at.selectbox(key="pace_part").set_value(part).run()
        assert not at.exception, [error.value for error in at.exception]
        assert lead_time_rows(at) == rows
        assert is_said(sentence, section_of(at))


@pytest.mark.oracle("standard")
def test_the_table_does_not_change_with_the_weeks_picked(two_files, monkeypatch):
    """Metamorphic relation: 4, 8 then 13 weeks ahead, one table."""
    at = open_page(two_files, monkeypatch)
    for weeks in (4, 8, 13):
        pick_weeks(at, weeks)
        assert lead_time_rows(at) == [*ELE_ROWS, CIV_ROW]


@pytest.mark.oracle("standard")
def test_without_a_forecast_old_enough_one_line_says_so(tmp_path, monkeypatch):
    """Equivalence class: 20 days after 1 June is 21 June, 27 days before the status date of 18 July. No empty table,
    and one line more than the table by update, which says what a forecast needs to be read."""
    codes = [f"CIV{number:02d}" for number in range(1, 11)]
    write_file(tmp_path, PAST, [due_at(code, day(20)) for code in codes])
    write_file(tmp_path, "2026-07-18 08:00", [due_at(code, "2026-08-14 17:00") for code in codes])
    section = section_of(open_page(tmp_path, monkeypatch))
    tables = [i for i, element in enumerate(section) if element.type == "dataframe"]
    assert len(tables) == 1 and not has_lead_times(section[tables[0]])
    lines = [text for text in texts(section[tables[0] + 1 :]) if FOUR_WEEKS_OVER.search(text)]
    assert len(lines) == 1


@pytest.mark.oracle("standard")
def test_without_a_row_the_line_still_counts_the_tasks_left_out(tmp_path, monkeypatch):
    """Equivalence class: 5 tasks forecast for 21 June, 3 deleted and 2 complete without a date on 28 September. No
    table by lead time, and both numbers."""
    codes = [f"CIV{number:02d}" for number in range(1, 6)]
    write_file(tmp_path, PAST, [due_at(code, day(20)) for code in codes])
    after = [done(code, act_end_date="") for code in codes[3:]]
    write_file(tmp_path, SHOWN, [*after, due_at("CIV99", "2026-10-09 17:00")])
    section = section_of(open_page(tmp_path, monkeypatch))
    assert not any(has_lead_times(element) for element in section)
    assert is_said("3 tasks no longer in this update", section)
    assert is_said("2 complete tasks without an actual finish", section)


@pytest.mark.oracle("standard")
def test_the_table_is_the_one_of_the_update_picked(two_files, monkeypatch):
    """State transition, 28 September, 20 July, 28 September. By hand, on 20 July (day 49): the ELE forecasts of days 7
    and 20 are over 28 days old and all still open, 0 %; the CIV ones of day 42 are 7 days old, so not read."""
    tasks = [due_at(f"ELEA{number:02d}", "2026-10-09 17:00") for number in range(1, 11)]
    tasks += [due_at(f"ELEB{number:02d}", "2026-10-09 17:00") for number in range(1, 10)]
    write_file(two_files, "2026-07-20 08:00", tasks)
    at = open_page(two_files, monkeypatch)
    picker = at.selectbox(key="pace_snap")
    latest = picker.value
    (middle,) = [label for label in picker.options if label.endswith("2026-07-20.xer")]
    of_latest = lead_time_rows(at)
    at.selectbox(key="pace_snap").set_value(middle).run()
    assert not at.exception, [error.value for error in at.exception]
    assert lead_time_rows(at) == [ELE_ROWS[0], ["2 to 4 weeks", 10, 10, 0, 0, 0, 0]]
    at.selectbox(key="pace_snap").set_value(latest).run()
    assert lead_time_rows(at) == of_latest != []


@pytest.mark.oracle("standard")
def test_the_csv_holds_the_table_and_names_the_files_it_was_read_from(two_files, monkeypatch):
    """Contract: the rows shown, as sources both files (one for the forecasts, one for what came of them), and none of
    the words the page dropped."""
    given = []
    monkeypatch.setattr(
        "xerscope.app.page.downloads.csv_download",
        lambda frame, name, *args, **options: given.append((frame, name, options.get("sources"))),
    )
    open_page(two_files, monkeypatch)
    ((table, name, sources),) = [file for file in given if "four_weeks_later_pct" in file[0]]
    assert table.loc[table["forecasts"] > 0, "forecasts"].tolist() == [9, 10, 20]
    assert set(sources) == {"2026-06-01.xer", "2026-09-28.xer"}
    assert old_terms_in([name, *table.columns, *table["lead_time"]]) == []


@pytest.mark.oracle("standard")
def test_the_reading_says_what_is_counted_and_what_it_is_not(two_files, monkeypatch):
    """Contract: whose indicator it is, why it is not BEI, and that the weeks picked change nothing; folded under the
    table like the other readings of the page."""
    reading = READINGS["pace_lead_times"]
    said = repr(reading)
    assert "An xerscope indicator, in none of P6, DCMA 14-Point and DECM" in said
    assert "BEI" in said and "baseline" in said and "weeks picked" in said
    assert re.search(r"probab|likely|will be|activit", said, re.IGNORECASE) is None
    at = open_page(two_files, monkeypatch)
    assert SECTION in headings(at)
    folded = " ".join(
        plain(str(getattr(element, "value", "")))
        for folds, element in elements_of(at.main)
        if folds == ("How to read",)
    )
    assert plain(reading.how) in folded
