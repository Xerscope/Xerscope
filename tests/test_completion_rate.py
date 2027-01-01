"""Completion rate: the parts with the least float first, one sentence for the weeks picked, standard planning terms.

Sources. The words are those of P6 (Finish, Actual Finish, Baseline Finish, Total Float) and of the trade; the counts
are xerscope's own, in none of P6, DCMA 14-Point and DECM: the page says it. The order of the parts and what the
sentence holds are decisions of the project. BEI, DCMA 14-Point, check 14: finishes against the baseline. Every
expected value is counted by hand in its docstring.

The clock is the one of ``test_pace``, unless a test says otherwise: status date Monday 2026-06-29 08:00, Monday to
Friday, 8 hours a day; working day -1 is Friday 26 June, 5 is Friday 3 July; the next 4 weeks end on Monday 27 July
08:00, 20 working days.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import baseline_box, read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from test_pace import STATUS_DATE, STEADY_DAYS, asked_tasks, finished_on, open_until, working_day
from test_pace_by_part import Trades, by_trade, due_together, every_task, trade_codes
from xerkit import FM, active, done, xer_text

from xerscope.analysis.readings import READINGS
from xerscope.app.base import ui
from xerscope.app.base.session import BL_NONE, BL_PLANNED, PAGE_SHOWN

DOCS = Path(__file__).parents[1] / "docs"
SOURCES = Path(__file__).parents[1] / "src" / "xerscope"
DUE = f"{working_day(5)} 17:00"  # Friday 3 July, inside the next 4 weeks
WEEK_BEFORE = "2026-06-22 08:00"
OLD_TERMS = re.compile(
    r"\b(asked|promis\w*|held|windows?)\b|finishes to come|best so far|baseline's most|done / asked", re.IGNORECASE
)
OTHER_GUIDES = re.compile(r"PASEG|NDIA|GAO|NASA|Gabai|\bCEI\b|bow[ -]wave", re.IGNORECASE)
# The Baseline window is a dialog of the app: the header of every page names it, and it is no term of this one.
SHARED_WORDS = re.compile(r"the window's choice|the Baseline window")


# --- The order of the parts ------------------------------------------------------------------------------------------


def with_floats(prefix: str, *floats_hr: str, **fields) -> list[dict]:
    """One task forecast to finish on 3 July per total float, in hours as the file writes it."""
    return [
        task
        for number, float_hr in enumerate(floats_hr, start=1)
        for task in open_until(DUE, prefix=f"{prefix}{number}-", total_float_hr_cnt=float_hr, **fields)
    ]


def order_of(tasks_of: Trades) -> list[str]:
    """The parts of the next 4 weeks in the order of the table, without a baseline."""
    return by_trade(tasks_of)["work_part"].tolist()


@pytest.mark.oracle("standard")
def test_the_part_with_the_most_tasks_without_float_comes_first():
    """Decision table, by hand: tasks of 0 h or less, B 2, A 1, C none. C has the most finishes forecast, 5, and A the
    lowest float, -80 h: neither decides."""
    tasks = {
        "A": with_floats("A", "-80", "40", "40"),
        "B": with_floats("B", "-8", "-8"),
        "C": with_floats("C", "40", "40", "40", "40", "40"),
    }
    assert order_of(tasks) == ["B", "A", "C"]


@pytest.mark.oracle("standard")
def test_parts_with_as_many_tasks_without_float_come_by_their_lowest_float():
    """Decision table, by hand: one task without float in each, at -8, -40 and -16 h: -1, -5 and -2 days."""
    tasks = {"A": with_floats("A", "-8"), "B": with_floats("B", "-40"), "C": with_floats("C", "-16")}
    assert order_of(tasks) == ["B", "C", "A"]


@pytest.mark.oracle("standard")
def test_parts_equal_on_both_counts_come_by_name():
    """Decision table, by hand: one task at -8 h in each; the file holds C first, and B has more finishes forecast."""
    tasks = {"C": with_floats("C", "-8"), "A": with_floats("A", "-8"), "B": with_floats("B", "-8", "80", "80")}
    assert order_of(tasks) == ["A", "B", "C"]


@pytest.mark.oracle("standard")
def test_a_part_without_any_float_in_the_file_comes_last():
    """Equivalence class, by hand: the float of A is blank in the file, B has 400 h and C 80 h: none is 0 or less, and
    what is not known comes after what is."""
    tasks = {"A": with_floats("A", "", ""), "B": with_floats("B", "400"), "C": with_floats("C", "80")}
    assert order_of(tasks) == ["C", "B", "A"]


@pytest.mark.oracle("standard")
def test_a_float_of_exactly_zero_is_no_float_left():
    """Boundary, on it: two tasks at 0 h in B; one at -40 h in A, with two at 40 h. Were 0 left out, A would lead 1 to
    0."""
    assert order_of({"A": with_floats("A", "-40", "40", "40"), "B": with_floats("B", "0", "0")}) == ["B", "A"]


@pytest.mark.oracle("standard")
def test_one_hour_of_float_is_float_left():
    """Boundary, just above: two tasks at 1 h in A, none without float; one at 0 h in B. Were a float rounded to the
    day before it is compared, A would lead 2 to 1."""
    assert order_of({"A": with_floats("A", "1", "1"), "B": with_floats("B", "0")}) == ["B", "A"]


@pytest.mark.oracle("standard")
def test_floats_are_compared_in_days_of_each_calendar():
    """Equivalence classes, two calendars, by hand: A 16 h on 8 hours a day, 2.0 days; B 18 h on 10 hours a day, 1.8
    days. B comes first; in hours, or on one length of day, A would."""
    tasks = {"A": with_floats("A", "16"), "B": with_floats("B", "18", clndr_id="C10")}
    assert order_of(tasks) == ["B", "A"]


@pytest.mark.oracle("standard")
def test_only_the_tasks_forecast_in_the_weeks_to_come_give_their_float():
    """Equivalence classes, by hand: A has one task forecast at 40 h, and, at -80 h, a milestone and a task due on 31
    July, after the 4 weeks. B has one at 32 h, 4 days against 5: B first."""
    left_out = open_until(DUE, prefix="M", total_float_hr_cnt="-80", **FM) + open_until(
        "2026-07-31 17:00", prefix="AFTER", total_float_hr_cnt="-80"
    )
    assert order_of({"A": with_floats("A", "40") + left_out, "B": with_floats("B", "32")}) == ["B", "A"]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("finish", "forecast", "no_float_left", "lowest_total_float_d"),
    [("2026-07-27 08:00", 1, 1, -1), ("2026-07-27 08:01", 0, 0, float("nan"))],
)
def test_a_task_due_at_the_end_of_the_weeks_gives_its_float(finish, forecast, no_float_left, lowest_total_float_d):
    """Boundary, by hand: 29 June 08:00 plus 28 days is 27 July 08:00. A task at -8 h, -1 day, due that minute is
    forecast in the weeks and gives its float; due the next minute, neither. The columns of one row count one set."""
    row = by_trade({"A": open_until(finish, total_float_hr_cnt="-8")}).iloc[0]
    assert (row["forecast_finishes"], row["no_float_left"]) == (forecast, no_float_left)
    assert row["lowest_total_float_d"] == pytest.approx(lowest_total_float_d, nan_ok=True)


# --- The page, its tables and its texts ------------------------------------------------------------------------------


def write_updates(folder: Path, updates: dict[str, list[dict]], codes=(), **fields) -> Path:
    """One file per status date of ``updates``, the oldest first; ``codes`` go to the last one."""
    latest = max(updates)
    for date, tasks in updates.items():
        text = xer_text(tasks, codes=codes if date == latest else (), data_date=date, **fields)
        (folder / f"{date[:10]}.xer").write_text(text, encoding="utf-8")
    return folder


def open_page(folder: Path, monkeypatch, has_baseline: bool = True) -> AppTest:
    """The page on the latest file of ``folder``, against its first file or no baseline."""
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    if not has_baseline:
        baseline_box(at).set_value(BL_NONE).run()
    at.switch_page("views/progress/pace.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def pick_weeks(at: AppTest, weeks: int) -> None:
    at.segmented_control(key="pace_weeks").set_value(weeks).run()
    assert not at.exception, [error.value for error in at.exception]


def pick_trade(at: AppTest) -> None:
    at.selectbox(key="pace_grouping").set_value("Trade").run()
    assert not at.exception, [error.value for error in at.exception]


def elements_of(block, folds: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], object]]:
    """Every element under ``block`` in the order of the page, with the expanders and popovers that fold it."""
    found = []
    for element in getattr(block, "children", {}).values():
        found.append((folds, element))
        is_fold = element.type in ("expander", "popover")
        label = element.proto.popover.label if element.type == "popover" else getattr(element, "label", "")
        found += elements_of(element, (*folds, label) if is_fold else folds)
    return found


def plain(text: str) -> str:
    """``text`` without what Markdown adds: escapes and bold."""
    return text.replace("\\", "").replace("**", "")


def visible_columns(frame) -> dict[str, dict]:
    """The settings of each column of a table that is not hidden, by field name."""
    settings = json.loads(frame.proto.columns)
    return {name: settings[name] for name in frame.value.columns if not settings.get(name, {}).get("hidden")}


def as_shown(frame) -> pd.DataFrame:
    """A table of the page under the labels its reader sees."""
    labels = {name: setting["label"] for name, setting in visible_columns(frame).items()}
    return frame.value[list(labels)].rename(columns=labels)


def table_with(at: AppTest, *labels: str) -> pd.DataFrame:
    """The one table of the page that shows all of ``labels``."""
    tables = [as_shown(frame) for frame in at.dataframe]
    found = [table for table in tables if set(labels) <= set(table.columns)]
    assert len(found) == 1, f"{labels} not in one table of {[table.columns.tolist() for table in tables]}"
    return found[0]


def headings(at: AppTest) -> list[str]:
    return [heading.value for heading in at.subheader]


def texts_of(at: AppTest) -> list[str]:
    """What the page itself writes: texts, widgets, tables. The steps of a population are those of other pages too."""
    texts = []
    for folds, element in elements_of(at.main):
        if "Population, step by step" in folds:
            continue
        texts += [str(getattr(element, name, None) or "") for name in ("label", "help")]
        texts += [str(option) for option in getattr(element, "options", [])]
        if element.type == "dataframe":
            texts += [str(cell) for cell in element.value.select_dtypes(["object", "string"]).stack()]
            for setting in visible_columns(element).values():
                texts += [setting.get("label", ""), setting.get("help", "")]
        elif element.type in ("title", "subheader", "caption", "markdown", "info", "warning"):
            texts.append(element.value)
    return [SHARED_WORDS.sub("", plain(text)) for text in texts if text]


def old_terms_in(texts: list[str]) -> list[str]:
    """The pieces of ``texts`` that hold a term the page no longer uses; a field name is read word by word."""
    return [text for text in texts if OLD_TERMS.search(text.replace("_", " "))]


@pytest.fixture
def three_trades(tmp_path):
    """Two updates, a week apart. The site finished one task a day for 60 days in each trade: 20 in 4 weeks at most, 20
    on average. ELE is forecast 20 finishes, CIV and MEC 21; the baseline has 21 of CIV on one day and 20 of ELE and
    MEC."""
    forecast = {"ELE": 20, "CIV": 21, "MEC": 21}
    planned = {"ELE": 20, "CIV": 21, "MEC": 20}
    tasks = {trade: finished_on(STEADY_DAYS, f"{trade}F") + due_together(forecast[trade], trade) for trade in forecast}
    baseline = [task for trade, count in planned.items() for task in due_together(count, trade)]
    return write_updates(tmp_path, {WEEK_BEFORE: baseline, STATUS_DATE: every_task(tasks)}, codes=trade_codes(tasks))


@pytest.mark.oracle("standard")
def test_the_table_of_the_parts_gives_the_tasks_without_float_and_the_lowest_float(tmp_path, monkeypatch):
    """Known answer, by hand; each trade finished a task a day for 60 days, so that its history is long enough. CIV: -8
    h, 0 h and 40 h on 8 hours a day, 2 at 0 or less, lowest -1 day. ELE: 16 h on 8 hours a day, 2 days, and 18 h on 10
    hours a day, 1.8 days: none, lowest 1.8. MEC: blank in the file: none, blank."""
    tasks = {
        "MEC": finished_on(STEADY_DAYS, "MF") + with_floats("M", ""),
        "ELE": finished_on(STEADY_DAYS, "EF") + with_floats("E8-", "16") + with_floats("E10-", "18", clndr_id="C10"),
        "CIV": finished_on(STEADY_DAYS, "CF") + with_floats("C", "-8", "0", "40"),
    }
    folder = write_updates(tmp_path, {STATUS_DATE: every_task(tasks)}, codes=trade_codes(tasks))
    at = open_page(folder, monkeypatch)
    pick_trade(at)
    rows = table_with(at, "Forecast finishes", "Total float ≤ 0", "Lowest total float (wd)", "Part of the work")
    assert rows["Part of the work"].tolist() == ["CIV", "ELE", "MEC"]
    assert rows["Forecast finishes"].tolist() == [3, 2, 1]
    assert rows["Total float ≤ 0"].tolist() == [2, 0, 0]
    assert rows["Lowest total float (wd)"].tolist() == pytest.approx([-1, 1.8, float("nan")], nan_ok=True)


@pytest.mark.oracle("standard")
def test_the_word_of_each_part_stands_after_the_rates_and_before_the_floats(three_trades, monkeypatch):
    """Contract: the rates compared come before the word (ADR-0052); at 1440 px the floats before it hide it."""
    at = open_page(three_trades, monkeypatch)
    columns = table_with(at, "Part of the work", "Highest actual rate").columns.tolist()
    assert columns[:7] == [
        "Part of the work", "Forecast finishes", "Highest actual rate", "Highest rate planned in the baseline",
        "Compared with the past", "Total float ≤ 0", "Lowest total float (wd)",
    ]  # fmt: skip


@pytest.mark.oracle("standard")
def test_the_page_is_named_completion_rate_and_keeps_its_address(sample_dir, monkeypatch):
    """Contract: the name of the page as title and in the menu; a link to /pace kept by a reader still opens it."""
    at = open_page(sample_dir, monkeypatch)
    assert [title.value for title in at.title] == ["Completion rate"]
    assert (at.session_state[PAGE_SHOWN]["page"], at.session_state[PAGE_SHOWN]["title"]) == ("pace", "Completion rate")


@pytest.mark.oracle("standard")
def test_the_tables_use_the_planning_terms(three_trades, monkeypatch):
    """Contract, the terms of the module docstring; the column of the last weeks names how many they are."""
    at = open_page(three_trades, monkeypatch)
    pick_weeks(at, 8)
    rates = ("Forecast finishes", "Highest actual rate", "Average actual rate", "Highest rate planned in the baseline")
    whole = table_with(at, "Weeks", *rates)
    assert any(label.startswith("Actual finishes, last") for label in whole.columns)
    assert "Actual finishes, last 8 weeks" in table_with(at, "Part of the work", *rates).columns
    assert "Actual / forecast" in table_with(at, "Status date", "Forecast finishes").columns
    sections = headings(at)
    assert "Forecast against actual finishes" in sections and "Tasks forecast to finish" in sections


@pytest.mark.oracle("standard")
def test_each_part_reads_against_the_actual_and_the_baseline_rates(three_trades, monkeypatch):
    """Decision table, by hand in ``three_trades``: ELE 20 for 20 made; CIV 21 for 20 made and 21 in the baseline; MEC
    21 for 20 made and 20 in the baseline."""
    at = open_page(three_trades, monkeypatch)
    pick_trade(at)
    rows = table_with(at, "Part of the work", "Highest actual rate").set_index("Part of the work")
    assert "Within the highest actual rate" in rows.loc["ELE"].tolist()
    assert "Above the highest actual rate" in rows.loc["CIV"].tolist()
    assert "Above the highest actual and baseline rates" in rows.loc["MEC"].tolist()


@pytest.mark.oracle("standard")
def test_the_two_first_tables_leave_the_ratio_and_the_tasks_already_due_to_the_csv(tmp_path, monkeypatch):
    """Contract, by hand: 60 finished in 60 days, 20 in 4 weeks on average; 30 forecast, one of them due since Friday 26
    June: 30 / 20 = 1.5, and 1 already due."""
    late = open_until(f"{working_day(-1)} 17:00", prefix="LATE")
    tasks = {"ELE": finished_on(STEADY_DAYS) + asked_tasks(29) + late}
    folder = write_updates(tmp_path, {STATUS_DATE: every_task(tasks)}, codes=trade_codes(tasks))
    given = csv_given(monkeypatch)
    at = open_page(folder, monkeypatch)
    given.clear()
    pick_trade(at)
    csv_of = {"work_part" in frame: frame for frame, _ in given if "already_due" in frame}
    for label, is_by_part in (("Weeks", False), ("Part of the work", True)):
        first_row = table_with(at, label, "Forecast finishes", "Highest actual rate").iloc[0]
        assert "Already due" not in first_row.index and 1.5 not in first_row.tolist()
        in_csv = csv_of[is_by_part].iloc[0]
        assert in_csv["already_due"] == 1 and 1.5 in in_csv.tolist()


@pytest.mark.oracle("standard")
def test_thirteen_weeks_without_enough_history_say_so_in_their_row(sample_dir, monkeypatch):
    """Equivalence class: the site of the demo started on 31 August, 49 days before its last status date; twice 91 are
    needed."""
    rows = table_with(open_page(sample_dir, monkeypatch), "Weeks", "Forecast finishes").set_index("Weeks")
    assert any("history" in str(cell).lower() for cell in rows.loc[13])


@pytest.mark.oracle("standard")
def test_the_page_says_first_what_it_counts_and_what_it_does_not_say(sample_dir, monkeypatch):
    """Contract: the text decided for the lead, before the first section."""
    elements = [element for _, element in elements_of(open_page(sample_dir, monkeypatch).main)]
    first_section = next(i for i, element in enumerate(elements) if element.type == "subheader")
    lead = [plain(element.value) for element in elements[:first_section] if element.type == "caption"]
    assert (
        "How many tasks this update forecasts to finish in the next weeks, beside what the site has finished so far. "
        "It does not say that the project will be late. An xerscope indicator, in none of P6, DCMA 14-Point and DECM."
    ) in lead


@pytest.mark.oracle("standard")
def test_no_part_is_named_the_one_to_call(sample_dir, monkeypatch):
    """Contract: the order says where a miss may move the finish, not who will miss."""
    assert [text for text in texts_of(open_page(sample_dir, monkeypatch)) if "to call" in text] == []


# --- The sentence ----------------------------------------------------------------------------------------------------

DAY = re.compile(r"\d{2} [A-Z][a-z]{2} \d{4}")
WEEKS = re.compile(r"\d+[ -]weeks?\b")


def sentence_of(at: AppTest) -> str:
    """The sentence at the top, the one text above the first section that starts with the end of the weeks to come."""
    elements = [element for _, element in elements_of(at.main)]
    first_section = next(i for i, element in enumerate(elements) if element.type == "subheader")
    said = [plain(element.value) for element in elements[:first_section] if element.type in ("info", "markdown")]
    found = [text for text in said if text.startswith("By ")]
    assert len(found) == 1, said
    return found[0]


def figures_of(sentence: str) -> tuple[list[str], list[int]]:
    """The dates of a sentence, then its other numbers, "4 weeks" apart, in the order written."""
    return DAY.findall(sentence), [int(number) for number in re.findall(r"\d+", WEEKS.sub("", DAY.sub("", sentence)))]


def every_day(first: int, last: int, count: int) -> list[dict]:
    """``count`` tasks started at 08:00 and finished at 16:00 of each day, ``first`` to ``last`` days before the status
    date, on the calendar that works 7 days a week."""
    days = [pd.Timestamp(STATUS_DATE[:10]) - pd.Timedelta(days=number) for number in range(first, last - 1, -1)]
    return [
        done(f"F{day:%m%d}-{i}", act_start_date=f"{day:%Y-%m-%d} 08:00", act_end_date=f"{day:%Y-%m-%d} 16:00",
             clndr_id="C7D")
        for day in days for i in range(count)
    ]  # fmt: skip


def forecast_on(counts: dict[str, int]) -> list[dict]:
    """Open tasks O1, O2... on the calendar that works 7 days a week, so many on each day of ``counts`` at 16:00."""
    days = [day for day, count in counts.items() for _ in range(count)]
    return [
        task
        for number, day in enumerate(days, start=1)
        for task in open_until(f"{day} 16:00", prefix=f"O{number}-", clndr_id="C7D")
    ]


@pytest.fixture
def half_a_year_of_updates(tmp_path):
    """Five updates of a site that works 7 days a week, the baseline first. It finished 1 task a day from 182 to 92 days
    before the status date, then 3 a day: 91 + 273 = 364. Open now: 120 due on 9 July, 100 on 8 August, 90 on 7
    September. The baseline has 100 finishes on 1 August, 50 on 10 September, 25 on 20 October."""
    return write_updates(
        tmp_path,
        {
            "2025-12-29 08:00": forecast_on({"2026-08-01": 100, "2026-09-10": 50, "2026-10-20": 25}),
            "2026-03-30 08:00": forecast_on({"2026-06-20": 364}),
            "2026-05-04 08:00": forecast_on({"2026-06-20": 200}),
            "2026-06-01 08:00": forecast_on({"2026-06-20": 105}),
            STATUS_DATE: every_day(182, 92, 1)
            + every_day(91, 1, 3)
            + forecast_on({"2026-07-09": 120, "2026-08-08": 100, "2026-09-07": 90}),
        },
        project={"clndr_id": "C7D"},
    )


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("weeks", "dates", "figures"),
    [
        (4, ["27 Jul 2026", "01 Jun 2026", "29 Jun 2026"], [120, 84, 56, 105, 84, 80]),
        (8, ["24 Aug 2026", "04 May 2026", "29 Jun 2026"], [220, 168, 112, 200, 168, 84]),
        (13, ["28 Sep 2026", "30 Mar 2026", "29 Jun 2026"], [310, 273, 182, 364, 273, 75]),
    ],
)
def test_the_sentence_follows_the_weeks_picked(half_a_year_of_updates, monkeypatch, weeks, dates, figures):
    """State transition and known answers, by hand in ``half_a_year_of_updates``, for 28, 56 and 91 days.

    Forecast: 120; 120 + 100; 120 + 100 + 90. Highest actual rate: 3 a day, 84, 168, 273. Average: 364 finishes in 182
    days, 2 a day, 56, 112, 182. The rate of the baseline, 100, 150 or 175, is left to the table. The last forecast
    that is over is the one that ends on the status date: that of 1 June, 84 / 105 = 80 %; of 4 May, 168 / 200 = 84 %;
    of 30 March, 273 / 364 = 75 %."""
    at = open_page(half_a_year_of_updates, monkeypatch)
    pick_weeks(at, weeks)
    sentence = sentence_of(at)
    assert f"({weeks} weeks)" in sentence
    assert figures_of(sentence) == (dates, figures)


@pytest.mark.oracle("standard")
def test_the_sentence_uses_the_terms_of_the_tables(half_a_year_of_updates, monkeypatch):
    """Contract: one name for one figure, in the sentence as in the columns."""
    sentence = sentence_of(open_page(half_a_year_of_updates, monkeypatch)).lower()
    assert "highest actual rate" in sentence and "average" in sentence
    assert "baseline" not in sentence
    assert old_terms_in([sentence]) == []


@pytest.mark.oracle("standard")
def test_the_sentence_of_a_site_not_started_leaves_out_the_actual_rates(tmp_path, monkeypatch):
    """Equivalence class, no history, by hand: 12 forecast by 27 July; the 15 of the baseline are not said. The only
    earlier update is a week old: its 4 weeks are not over."""
    folder = write_updates(tmp_path, {WEEK_BEFORE: asked_tasks(15), STATUS_DATE: asked_tasks(12)})
    sentence = sentence_of(open_page(folder, monkeypatch))
    assert figures_of(sentence) == (["27 Jul 2026"], [12])
    assert "actual" not in sentence.lower() and "average" not in sentence.lower()


@pytest.mark.oracle("standard")
def test_the_sentence_leaves_out_the_average_of_a_history_too_short(tmp_path, monkeypatch):
    """Boundary, by hand: 10 finishes on day -39, 39 working days of history for the 40 needed; 11 forecast, 10 made at
    most; the 15 of the baseline are not said."""
    latest = finished_on([-39] * 10) + asked_tasks(11)
    folder = write_updates(tmp_path, {WEEK_BEFORE: asked_tasks(15), STATUS_DATE: latest})
    sentence = sentence_of(open_page(folder, monkeypatch))
    assert figures_of(sentence) == (["27 Jul 2026"], [11, 10])
    assert "average" not in sentence.lower()


@pytest.mark.oracle("standard")
def test_the_sentence_without_a_baseline_leaves_out_its_rate(tmp_path, monkeypatch):
    """Equivalence class, by hand: 10 finishes on day -60 and 14 on day -1, 14 at most in 20 days, 24 x 20 / 60 = 8 on
    average; 21 forecast; no earlier update."""
    folder = write_updates(tmp_path, {STATUS_DATE: finished_on([-60] * 10 + [-1] * 14) + asked_tasks(21)})
    sentence = sentence_of(open_page(folder, monkeypatch, has_baseline=False))
    assert figures_of(sentence) == (["27 Jul 2026"], [21, 14, 8])
    assert "baseline" not in sentence.lower()


# --- The parts whose history is too short ----------------------------------------------------------------------------


def write_trades(folder: Path, tasks: Trades) -> Path:
    """One update, its tasks coded by trade, without a baseline."""
    return write_updates(folder, {STATUS_DATE: every_task(tasks)}, codes=trade_codes(tasks))


def rows_by_part(at: AppTest) -> dict[str, int]:
    """The forecast finishes of each part of the table, none when the page shows no such table."""
    tables = [as_shown(frame) for frame in at.dataframe if "work_part" in frame.value]
    return {
        part: int(count)
        for table in tables
        for part, count in zip(table["Part of the work"], table["Forecast finishes"], strict=True)
    }


def lines_on_short_history(at: AppTest) -> list[str]:
    """The texts in view of the section By part of the work that speak of the history."""
    elements = [element for folds, element in elements_of(at.main) if not folds]
    start = next(
        i for i, element in enumerate(elements) if element.type == "subheader" and element.value.startswith("By part")
    )
    end = next(i for i, element in enumerate(elements) if i > start and element.type == "subheader")
    texts = [plain(element.value) for element in elements[start:end] if element.type in ("caption", "markdown", "info")]
    return [text for text in texts if "history" in text.lower()]


def numbers_in(text: str) -> list[int]:
    """The numbers of ``text``, "4 weeks" apart."""
    return [int(number) for number in re.findall(r"\d+", WEEKS.sub("", text))]


def short_trade(prefix: str, forecast: int, first_day: int = -39) -> list[dict]:
    """10 tasks finished on working day ``first_day`` and ``forecast`` finishes to come."""
    return finished_on([first_day] * 10, f"{prefix}F") + due_together(forecast, prefix)


@pytest.mark.oracle("standard")
def test_the_parts_without_enough_history_go_to_one_line_and_the_counts_add_up(tmp_path, monkeypatch):
    """Sum of the parts, by hand, for 4 weeks. ELE finished a task a day for 60 days: 20 at most, 20 forecast. CIV and
    MEC finished 10 on day -39, 39 days of history for the 40 needed, 11 and 12 forecast. 20 + (11 + 12) = 43."""
    tasks = {"ELE": finished_on(STEADY_DAYS, "EF") + due_together(20, "E"), "CIV": short_trade("C", 11)}
    tasks["MEC"] = short_trade("M", 12)
    at = open_page(write_trades(tmp_path, tasks), monkeypatch)
    pick_trade(at)
    assert rows_by_part(at) == {"ELE": 20}
    (line,) = lines_on_short_history(at)
    assert "CIV" in line and "MEC" in line and "ELE" not in line
    assert 23 in numbers_in(line)
    whole = table_with(at, "Weeks", "Forecast finishes").set_index("Weeks")
    assert whole.loc[4, "Forecast finishes"] == 20 + 23
    assert set(at.selectbox(key="pace_part").options) >= {"ELE", "CIV", "MEC"}  # their tasks can still be listed


@pytest.mark.oracle("standard")
def test_every_part_is_in_the_table_or_in_the_line_and_in_the_csv(tmp_path, monkeypatch):
    """Sum of the parts, by hand, for 4 weeks. ELE: 20 at most, 20 forecast. MEC finished 5 in its last 60 days and is
    forecast 6: fewer than 10 finishes, it stays in the table. CIV, 11 forecast: not enough history, in the line. 20 + 6
    + 11 = 37, and the CSV has the three parts."""
    tasks = {"ELE": finished_on(STEADY_DAYS, "EF") + due_together(20, "E"), "CIV": short_trade("C", 11)}
    tasks["MEC"] = finished_on([-60, -59, -58, -57, -56], "MF") + due_together(6, "M")
    given = csv_given(monkeypatch)
    at = open_page(write_trades(tmp_path, tasks), monkeypatch)
    given.clear()
    pick_trade(at)
    words = table_with(at, "Part of the work", "Compared with the past").set_index("Part of the work")
    assert words.loc["MEC", "Compared with the past"] == "Fewer than 10 finishes"
    assert rows_by_part(at) == {"ELE": 20, "MEC": 6}
    (line,) = lines_on_short_history(at)
    assert "CIV" in line and "MEC" not in line and 11 in numbers_in(line)
    assert table_with(at, "Weeks", "Forecast finishes").set_index("Weeks").loc[4, "Forecast finishes"] == 37
    (parts,) = [frame for frame, name in given if name.startswith("completion_rate_by_part")]
    assert dict(zip(parts["work_part"], parts["forecast_finishes"], strict=True)) == {"ELE": 20, "CIV": 11, "MEC": 6}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("first_day", "is_in_table"), [(-39, False), (-40, True)])
def test_a_part_stays_in_the_table_from_twice_the_weeks_of_history(tmp_path, monkeypatch, first_day, is_in_table):
    """Boundary, by hand: twice 20 working days are needed. CIV has 39, then 40; 11 forecast either way."""
    tasks = {"ELE": finished_on(STEADY_DAYS, "EF") + due_together(20, "E"), "CIV": short_trade("C", 11, first_day)}
    at = open_page(write_trades(tmp_path, tasks), monkeypatch)
    pick_trade(at)
    lines = lines_on_short_history(at)
    assert rows_by_part(at) == ({"ELE": 20, "CIV": 11} if is_in_table else {"ELE": 20})
    assert len(lines) == (0 if is_in_table else 1)
    assert is_in_table or (11 in numbers_in(lines[0]) and "CIV" in lines[0])


@pytest.mark.oracle("standard")
def test_a_site_where_no_part_has_enough_history_keeps_every_count(tmp_path, monkeypatch):
    """Equivalence class, no row left, by hand: 11 + 12 = 23 forecast finishes, all in the line."""
    at = open_page(write_trades(tmp_path, {"CIV": short_trade("C", 11), "MEC": short_trade("M", 12)}), monkeypatch)
    pick_trade(at)
    assert rows_by_part(at) == {}
    (line,) = lines_on_short_history(at)
    assert "CIV" in line and "MEC" in line and 23 in numbers_in(line)


# --- The sections below ----------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_tasks_come_with_their_percent_complete(tmp_path, monkeypatch):
    """Equivalence classes, by hand: 40 hours left of 80, 50 %; not started, 0 %."""
    started = active("O2", target_drtn_hr_cnt="80", remain_drtn_hr_cnt="40", early_end_date=DUE)
    folder = write_updates(tmp_path, {STATUS_DATE: asked_tasks(1) + [started]})
    rows = table_with(open_page(folder, monkeypatch), "Task ID", "Total float (wd)", "% complete")
    assert rows.set_index("Task ID")["% complete"].to_dict() == {"O1": 0, "O2": 50}


@pytest.mark.oracle("standard")
def test_the_button_to_the_gantt_stands_above_the_tasks(tmp_path, monkeypatch):
    """Contract: a reader who selects a row of a long table sees what it opened. AppTest cannot select a row: the first
    one is given as selected."""
    drawn = ui.st.dataframe

    def dataframe(data=None, **options):
        shown = drawn(data, **options)
        is_tasks = "task_code" in getattr(data, "columns", [])
        return SimpleNamespace(selection=SimpleNamespace(rows=[0])) if is_tasks else shown

    at = open_page(write_updates(tmp_path, {STATUS_DATE: asked_tasks(3)}), monkeypatch)
    monkeypatch.setattr(ui.st, "dataframe", dataframe)
    at.run()
    elements = [element for folds, element in elements_of(at.main) if not folds]
    is_table = [element.type == "dataframe" and "task_code" in element.value for element in elements]
    is_button = [element.type == "button" and "Gantt" in element.label for element in elements]
    assert True in is_button and is_button.index(True) < is_table.index(True)


@pytest.mark.oracle("standard")
def test_the_past_forecasts_are_drawn_for_a_part_and_tabled_always(sample_dir, monkeypatch):
    """State transition, whole project, one part, whole project: the table each time, the chart for the part alone."""
    at = open_page(sample_dir, monkeypatch)
    parts = at.selectbox(key="pace_part")
    drawn = []
    for option in (parts.options[0], parts.options[1], parts.options[0]):
        at.selectbox(key="pace_part").set_value(option).run()
        assert not at.exception, [error.value for error in at.exception]
        assert len(table_with(at, "Status date", "Forecast finishes", "Actual / forecast")) == 7
        drawn.append(len(at.get("plotly_chart")))
    assert drawn == [0, 1, 0]


@pytest.mark.oracle("standard")
def test_three_limits_are_in_view_and_the_others_folded(sample_dir, monkeypatch):
    """Contract: the two whose text was decided, one more, and the rest behind a click."""
    in_view, folded = [], []
    for folds, element in elements_of(open_page(sample_dir, monkeypatch).main):
        if element.type == "markdown" and "How to read" not in folds:
            lines = [line[2:] for line in plain(element.value).splitlines() if line.startswith("- ")]
            (folded if folds else in_view).extend(lines)
    assert "A short task counts as much as a long one." in in_view
    assert "The page does not know crews, materials or access." in in_view
    assert len(in_view) == 3
    assert "Nothing published shows that using this reading shortens a project." in folded


@pytest.mark.oracle("standard")
def test_the_page_says_it_is_in_no_standard_and_what_differs_from_it(sample_dir, monkeypatch):
    """Contract, the maintainer's decision of 2026-12-31: the sources of the project are P6, DCMA and DECM. The page
    says that its counts are in none of them, names no other guide, and says why BEI counts otherwise. What PPC &
    progress counts is said once, in view (``test_what_ppc_counts_is_said_once_under_the_whole_project``)."""
    elements = elements_of(open_page(sample_dir, monkeypatch).main)
    readings = [plain(element.value) for folds, element in elements if folds == ("How to read",)]
    said = " ".join(readings)
    everything = " ".join(plain(str(getattr(element, "value", ""))) for _, element in elements)
    assert "An xerscope indicator, in none of P6, DCMA 14-Point and DECM." in everything
    assert OTHER_GUIDES.findall(everything) == []
    assert "BEI" in said and "against the baseline" in said
    assert "the baseline dates in" not in said


PPC_COUNTS = "PPC & progress counts only the finishes the baseline dates in the next four weeks."


@pytest.mark.oracle("standard")
def test_what_ppc_counts_is_said_once_under_the_whole_project(sample_dir, monkeypatch):
    """Contract: in view, after the table of the whole project and before the next section, and nowhere else."""
    elements = elements_of(open_page(sample_dir, monkeypatch).main)
    saying = [i for i, (_, element) in enumerate(elements) if PPC_COUNTS in plain(str(getattr(element, "value", "")))]
    assert len(saying) == 1
    table = next(i for i, (_, element) in enumerate(elements) if element.type == "dataframe")
    next_section = next(i for i, (_, element) in enumerate(elements) if i > table and element.type == "subheader")
    assert table < saying[0] < next_section
    assert elements[saying[0]][0] == ()


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("choice", "said"),
    [(BL_NONE, "No baseline for this update"), (BL_PLANNED, "The planned dates of this update are no baseline")],
)
def test_what_ppc_counts_is_not_said_without_a_baseline(tmp_path, monkeypatch, choice, said):
    """Equivalence classes: without a baseline, or with the planned dates of the update, there is no finish it dates."""
    folder = write_updates(tmp_path, {STATUS_DATE: finished_on(STEADY_DAYS) + asked_tasks(21)})
    at = open_page(folder, monkeypatch)
    baseline_box(at).set_value(choice).run()
    assert not at.exception, [error.value for error in at.exception]
    texts = [plain(str(getattr(element, "value", ""))) for _, element in elements_of(at.main)]
    assert any(said in text for text in texts)
    assert [text for text in texts if "the baseline dates in" in text] == []


@pytest.mark.oracle("standard")
def test_the_page_spells_out_level_of_effort_and_the_planned_rate(three_trades, monkeypatch):
    """Contract: no acronym for level of effort, and one name for the rate of the baseline, in texts and tooltips."""
    texts = texts_of(open_page(three_trades, monkeypatch))
    assert [text for text in texts if re.search(r"\bLOEs?\b", text)] == []
    assert any("level of effort" in text.lower() or "levels of effort" in text.lower() for text in texts)
    assert [text for text in texts if "highest baseline rate" in text.lower()] == []


@pytest.mark.oracle("standard")
def test_the_page_links_to_ppc_and_progress(sample_dir, monkeypatch):
    """Contract: a link of the page's own, besides the tab every page of the section has; both open /ppc."""
    links = open_page(sample_dir, monkeypatch).main.get("page_link")
    assert [link.proto.page for link in links if "PPC & progress" in link.label] == ["ppc", "ppc"]


# --- No old term left ------------------------------------------------------------------------------------------------


def csv_given(monkeypatch) -> list[tuple[pd.DataFrame, str]]:
    """The tables handed over as CSV with their file names, filled as the page is drawn."""
    given = []
    monkeypatch.setattr(
        "xerscope.app.page.downloads.csv_download", lambda frame, name, *args, **options: given.append((frame, name))
    )
    return given


@pytest.mark.oracle("standard")
def test_the_page_holds_no_old_term(three_trades, monkeypatch):
    """Contract: texts, labels, tooltips and words of the tables, with a part picked so that all is drawn."""
    at = open_page(three_trades, monkeypatch)
    pick_trade(at)
    at.selectbox(key="pace_part").set_value("ELE").run()
    assert old_terms_in(texts_of(at)) == []


@pytest.mark.oracle("standard")
def test_the_csv_files_hold_no_old_term(three_trades, monkeypatch):
    """Contract: the four files, their names, their columns and their words."""
    given = csv_given(monkeypatch)
    at = open_page(three_trades, monkeypatch)
    given.clear()
    pick_trade(at)
    assert len(given) == 4
    texts = [name for _, name in given] + [str(column) for frame, _ in given for column in frame.columns]
    for frame, _ in given:
        texts += [str(cell) for cell in frame.select_dtypes(["object", "string"]).stack()]
    assert old_terms_in(texts) == []


ENGLISH_TERMS = [
    "Completion rate", "Forecast finishes", "Highest actual rate", "Average actual rate",
    "Highest rate planned in the baseline",
    "Within the highest actual rate", "Above the highest actual rate", "Above the highest actual and baseline rates",
    "Forecast against actual finishes", "Actual / forecast", "Tasks forecast to finish", "Total float ≤ 0",
    "Lowest total float (wd)", "Finished by the date", "4 to 8 weeks",
]  # fmt: skip
FRENCH_TERMS = [
    "Rythme d'achèvement", "Fins prévues (Forecast)", "Rythme réel le plus haut", "Rythme réel moyen",
    "Highest rate planned in the baseline", "Dans le rythme déjà atteint", "Au-dessus du rythme déjà atteint",
    "Au-dessus des rythmes réel et Baseline", "Fins prévues et fins réelles", "Réel / prévu",
    "Tâches dont la fin est prévue", "Marge totale ≤ 0", "Marge totale la plus basse (jo)",
    "4 à 8 semaines",
]  # fmt: skip


@pytest.mark.oracle("standard")
def test_no_source_of_the_page_names_another_guide():
    """Contract, the same decision: neither the code of the page and of its counts, nor its texts."""
    analysis = SOURCES / "analysis"
    files = [
        *(analysis / "against_baseline" / "completion_rate").glob("*.py"),
        analysis / "schedule" / "finish_windows.py",
    ]
    files.append(SOURCES / "app" / "views" / "progress" / "pace.py")
    assert len(files) >= 5
    assert {path.name: OTHER_GUIDES.findall(path.read_text(encoding="utf-8")) for path in files} == {
        path.name: [] for path in files
    }
    texts = {key: repr(reading) for key, reading in READINGS.items() if key.startswith("pace_")}
    assert len(texts) >= 5
    assert {key: OTHER_GUIDES.findall(text) for key, text in texts.items()} == dict.fromkeys(texts, [])


def one_line(text: str) -> str:
    """``text`` without its line breaks and its emphasis, in lower case: a term may be cut by a line or open a
    sentence."""
    return " ".join(text.replace("*", "").split()).lower()


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("guide", "terms"), [("user-guide.md", ENGLISH_TERMS), ("user-guide.fr.md", FRENCH_TERMS)])
def test_the_guides_use_the_terms_of_the_page(guide, terms):
    """Contract: every term of the page, in the language of the guide."""
    text = one_line((DOCS / guide).read_text(encoding="utf-8"))
    assert [term for term in terms if term.lower() not in text] == []


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("guide", ["user-guide.md", "user-guide.fr.md"])
def test_the_guides_hold_no_old_term_about_the_page(guide):
    """Contract: the section on the page, and every line elsewhere that names it (menu, downloads, limits)."""
    text = (DOCS / guide).read_text(encoding="utf-8")
    sections = [
        section for section in re.split(r"^#{2,4} ", text, flags=re.MULTILINE) if "**Completion rate**" in section
    ]
    assert sections, "no section names the page Completion rate"
    about = [line for section in sections for line in section.splitlines() if "**Completion rate**" in line]
    about += [section for section in sections if re.search(r"^1\. ", section, re.MULTILINE) and "≤ 0" in section]
    assert len(about) > 1
    assert old_terms_in(about) == []


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    "document", ["user-guide.md", "user-guide.fr.md", "formulas.md", "formula-sheet.md", "formula-sheet.fr.md"]
)
def test_no_document_names_the_page_as_before(document):
    """Contract: the page has one name in the documents its reader opens."""
    text = one_line((DOCS / document).read_text(encoding="utf-8"))
    assert re.findall(r"finishes to come|held before|planned, never held|never held, nor planned", text) == []
