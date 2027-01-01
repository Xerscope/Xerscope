"""PPC & progress, section "Not completed this week": what was committed and did not take place, at a glance.

Written from the specification (maintainer, 1 January 2027: "il faut voir ce qui n'a pas été complété"), not from the
page. One row per commitment missed, lowest total float first; the slip is in working days of the task's calendar,
from the date W-1 forecast to W's (or to the actual date, when it happened after the status date), negative when
later as every variance of the app. A start planned at the status date belongs to the next week (decision D11).

Status dates: Mondays 2 (W-1), 9 (W) and 16 March 2026, 08:00. C8: Monday to Friday, 8 h; C7D: every day, 8 h.

    task      committed by W-1       in W                              float   slip (wd)
    FRI       finish Fri 6, 17:00    finish Mon 9, 17:00               -1.0    Mon = -1
    SEVEN     finish Fri 6, 16:00    finish Mon 9, 16:00, on C7D        0.0    Sat, Sun, Mon = -3
    INVALID   start Thu 5, 08:00     started Tue 10, after W            1.0    Thu, Fri, Mon = -3
    OVERDUE   start Wed 25 Feb       start Mon 9                        2.0    Wed to Fri, Mon to Fri = -8
    START     start Fri 6, 08:00     start Mon 9, 08:00                 3.0    Fri = -1
    DONE10    finish Fri 6, 17:00    finished Tue 10, 17:00, after W    blank  Mon, Tue = -2
    KEPT_F    finish Fri 6, 17:00    finished Fri 6                     kept
    KEPT_S    start Tue 3, 08:00     started Tue 3                      kept
    GONE      finish Fri 6, 17:00    deleted                            a scope change, not a miss
    NEXT      start Mon 9, 08:00     the same                           not of this week (D11)
    SM        start milestone Thu 5  not reached                        in the milestones' own section

Missed 6 + kept 2 + deleted 1 = 9 commitments. Only OVERDUE was late at W-1. In the update of 16 March only
NEXT is left, to start on Tue 17.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import ROOT_WBS, SM, active, done, todo, xer_text

import xerscope
from xerscope.app.base import ui

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
SECTION = "Not completed this week"
FAR = "2026-03-20 17:00"
MISSED = ["FRI", "SEVEN", "INVALID", "OVERDUE", "START", "DONE10"]  # lowest float first, blank last
LABELS = ["Task ID", "Task name", "Commitment", "Forecast now", "Slip (wd)", "% complete", "Total float (wd)", "WBS"]
SITE = {"wbs_id": "20", "proj_id": "1", "parent_wbs_id": "10", "wbs_short_name": "SITE", "wbs_name": "Site works"}


def opened(task_code: str, start: str, finish: str = FAR, **columns) -> dict:
    """A task not started, from ``start`` to ``finish``."""
    return todo(task_code, early_start_date=start, early_end_date=finish, wbs_id="20", **columns)


def under_way(task_code: str, finish: str = FAR, **columns) -> dict:
    """A task under way, 40 h left of 80: 50 % complete."""
    return active(task_code, early_end_date=finish, wbs_id="20", **columns)


def float_of(hours: int) -> dict:
    return dict(total_float_hr_cnt=str(hours))


def updates() -> list[tuple[str, list[dict]]]:
    """The three updates of the module's table."""
    friday, seven = "2026-03-06 17:00", dict(clndr_id="C7D")
    plan = [
        opened("START", "2026-03-06 08:00"),
        under_way("DONE10", friday),
        under_way("FRI", friday, task_name="Rebar"),
        under_way("SEVEN", "2026-03-06 16:00", **seven),
        opened("INVALID", "2026-03-05 08:00"),
        opened("OVERDUE", "2026-02-25 08:00"),
        under_way("KEPT_F", friday),
        opened("KEPT_S", "2026-03-03 08:00"),
        under_way("GONE", friday),
        opened("NEXT", "2026-03-09 08:00"),
        opened("SM", "2026-03-05 08:00", "2026-03-05 08:00", **SM),
    ]
    week = [
        opened("START", "2026-03-09 08:00", **float_of(24)),
        done("DONE10", act_end_date="2026-03-10 17:00", wbs_id="20"),
        under_way("FRI", "2026-03-09 17:00", task_name="Rebar", **float_of(-8)),
        under_way("SEVEN", "2026-03-09 16:00", **float_of(0), **seven),
        under_way("INVALID", act_start_date="2026-03-10 08:00", **float_of(8)),
        opened("OVERDUE", "2026-03-09 08:00", **float_of(16)),
        done("KEPT_F", act_end_date=friday, wbs_id="20"),
        under_way("KEPT_S", act_start_date="2026-03-03 08:00", **float_of(-80)),
        opened("NEXT", "2026-03-09 08:00"),
        opened("SM", "2026-03-10 08:00", "2026-03-10 08:00", **SM),
    ]
    return [
        ("2026-03-02 08:00", plan),
        ("2026-03-09 08:00", week),
        ("2026-03-16 08:00", [opened("NEXT", "2026-03-17 08:00", **float_of(40))]),
    ]


def ppc_page(patch: pytest.MonkeyPatch, folder: Path, written: list[tuple[str, list[dict]]], week: str) -> AppTest:
    """PPC & progress on ``written`` (status date, tasks), the week ending at ``week`` picked."""
    for number, (date, tasks) in enumerate(written):
        (folder / f"u{number}.xer").write_text(xer_text(tasks, data_date=date, wbs=[*ROOT_WBS, SITE]), encoding="utf-8")
    patch.setenv("XERSCOPE_DATA", str(folder))
    patch.delenv("XERSCOPE_BASELINE", raising=False)
    patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    at.switch_page("views/ppc.py").run()
    pick_week(at, week)
    return at


def pick_week(at: AppTest, week: str) -> None:
    box = at.selectbox(key="ppc_week")
    box.set_value(next(option for option in box.options if week in option)).run()
    assert not at.exception, [error.value for error in at.exception]


@pytest.fixture
def page(tmp_path, monkeypatch) -> AppTest:
    return ppc_page(monkeypatch, tmp_path, updates(), "2026-03-09")


def section(at: AppTest, title: str) -> list:
    """What the page shows between the heading ``title`` and the next heading, top to bottom."""
    elements = list(at.main)
    starts = [i for i, element in enumerate(elements) if element.type == "subheader"]
    titles = [elements[i].value for i in starts]
    assert titles.count(title) == 1, f"{title!r} is not a section of the page: {titles}"
    first = starts[titles.index(title)]
    return elements[first + 1 : next((i for i in starts if i > first), len(elements))]


def missed_grids(at: AppTest) -> list:
    return [element for element in section(at, SECTION) if element.type == "dataframe"]


def missed_rows(at: AppTest) -> pd.DataFrame:
    """The table of the section, each column under the heading a reader sees."""
    grids = missed_grids(at)
    assert len(grids) == 1, f"one table expected under {SECTION!r}, {len(grids)} found"
    return grids[0].value.rename(columns=headings(grids[0]))


def headings(grid) -> dict[str, str]:
    """The heading of each column a grid shows, in order; a hidden column is left out."""
    settings = json.loads(grid.proto.columns)
    names = list(grid.proto.column_order) or list(grid.value.columns)
    shown = [name for name in names if not (settings.get(name) or {}).get("hidden")]
    return {name: (settings.get(name) or {}).get("label") or name for name in shown}


def missed_codes(at: AppTest) -> list[str]:
    return list(missed_rows(at)["Task ID"])


def kept_expander(at: AppTest):
    """The expander "Commitments kept (N)" of the section Commitments."""
    found = [block for block in at.expander if block.label.startswith("Commitments kept")]
    assert len(found) == 1, [block.label for block in at.expander]
    return found[0]


def kept_rows(at: AppTest) -> pd.DataFrame:
    grids = kept_expander(at).dataframe
    assert len(grids) == 1
    return grids[0].value


def texts(elements) -> list[str]:
    """The sentences of a part of the page, no Markdown escape, one minus sign."""
    kinds = {"markdown", "caption", "info", "success", "warning"}
    return [str(element.value).replace("\\", "").replace("−", "-") for element in elements if element.type in kinds]


# What is listed ------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_missed_are_listed_lowest_float_first(page):
    """Decision table of the module: six rows; not the kept, the deleted, the milestone nor NEXT, planned at the status
    date."""
    assert missed_codes(page) == MISSED
    assert dict(zip(missed_codes(page), missed_rows(page)["Commitment"], strict=True)) == {
        "FRI": "Finish", "SEVEN": "Finish", "INVALID": "Start", "OVERDUE": "Start", "START": "Start",
        "DONE10": "Finish",
    }  # fmt: skip


@pytest.mark.oracle("standard")
def test_each_row_says_when_it_was_planned_and_when_it_is_forecast_now(page):
    """The dates of the module's table. What W reports for DONE10 and INVALID, done after the status date, is
    read by the slip."""
    rows = missed_grids(page)[0].value.set_index("task_code")
    planned = {"FRI": "03-06 17:00", "SEVEN": "03-06 16:00", "INVALID": "03-05 08:00", "OVERDUE": "02-25 08:00",
               "START": "03-06 08:00", "DONE10": "03-06 17:00"}  # fmt: skip
    now = {"FRI": "03-09 17:00", "SEVEN": "03-09 16:00", "OVERDUE": "03-09 08:00", "START": "03-09 08:00"}
    assert rows["planned_date"].to_dict() == {code: pd.Timestamp(f"2026-{date}") for code, date in planned.items()}
    assert rows["forecast_now"][list(now)].to_dict() == {
        code: pd.Timestamp(f"2026-{date}") for code, date in now.items()
    }


@pytest.mark.oracle("standard")
def test_the_slip_is_in_working_days_of_the_task_s_calendar(page):
    """Hand count of the module's table. Across the weekend: 1 day on C8, 3 on C7D. DONE10 and INVALID took place after
    the status date: counted to the actual date. Later reads negative."""
    rows = missed_rows(page)
    assert dict(zip(rows["Task ID"], rows["Slip (wd)"], strict=True)) == {
        "FRI": -1, "SEVEN": -3, "INVALID": -3, "OVERDUE": -8, "START": -1, "DONE10": -2,
    }  # fmt: skip


@pytest.mark.oracle("standard")
def test_each_row_gives_the_progress_the_float_and_the_wbs_of_its_task(page):
    """40 h left of 80 = 50 %, nothing done = 0 %, complete = 100 %; float hours / 8, blank once complete."""
    rows = missed_rows(page).set_index("Task ID")
    assert rows["% complete"].to_dict() == {
        "FRI": 50, "SEVEN": 50, "INVALID": 50, "OVERDUE": 0, "START": 0, "DONE10": 100,
    }  # fmt: skip
    floats = rows["Total float (wd)"]
    assert floats[MISSED[:5]].tolist() == [-1.0, 0.0, 1.0, 2.0, 3.0]
    assert pd.isna(floats["DONE10"])
    assert set(rows["WBS"]) == {"SITE"}
    assert rows.loc["FRI", "Task name"] == "Rebar"


@pytest.mark.oracle("property")
def test_a_reader_sees_the_nine_columns_in_order_and_no_other(page):
    """Contract: nine columns, so that the table fits without scrolling; for the same reason the two dates
    show the day alone. The date planned is the fourth, under the heading the app has for it."""
    shown = headings(missed_grids(page)[0])
    assert list(shown)[3] == "planned_date"
    assert [label for name, label in shown.items() if name != "planned_date"] == LABELS
    settings = json.loads(missed_grids(page)[0].proto.columns)
    formats = {name: settings[name]["type_config"].get("format") for name in ("planned_date", "forecast_now")}
    assert formats == {"planned_date": "YYYY-MM-DD", "forecast_now": "YYYY-MM-DD"}


@pytest.mark.oracle("standard")
def test_the_sentence_of_the_missed_stands_in_the_section_and_nowhere_else(page):
    """6 missed: the finishes FRI, SEVEN and DONE10, the starts INVALID, OVERDUE and START. Two at 0 or less: FRI -1
    and SEVEN 0. KEPT_S, at -10, was kept."""
    sentence = (
        "6 commitments missed (3 finishes, 3 starts); 2 have a total float of 0 or less: FRI (-1 wd), SEVEN (0 wd)."
    )
    assert sentence in texts(section(page, SECTION))
    assert sum(sentence in text for text in texts(page.main)) == 1


# Its place on the page -----------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_section_stands_right_after_the_cards_of_the_week(page):
    """Contract: cards of the week, "Not completed this week", "Commitments", then the weeks before."""
    elements = list(page.main)
    marks = [e.value if e.type == "subheader" else e.label for e in elements if e.type in ("subheader", "metric")]
    place = marks.index(SECTION)
    assert marks[place - 1] == "Project progress"  # the last card of the week
    assert marks[place + 1 : place + 3] == ["Commitments", "Percent plan complete by week"]


@pytest.mark.oracle("property")
def test_the_table_takes_the_full_width(page):
    """Contract: the table is in no column of the page."""
    in_columns = {grid.proto.id for column in page.main.columns for grid in column.dataframe}
    assert missed_grids(page)[0].proto.id not in in_columns


# Nothing is lost -----------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_kept_and_the_deleted_are_in_a_closed_expander_of_commitments(page):
    """KEPT_F and KEPT_S kept: N = 2. GONE, deleted, is listed with them and not counted as kept."""
    expander = kept_expander(page)
    assert expander.label == "Commitments kept (2)"
    assert expander.proto.expanded is False
    grid = expander.dataframe[0]
    assert any(getattr(e, "proto", None) is grid.proto for e in section(page, "Commitments"))
    rows = kept_rows(page)
    assert sorted(rows["task_code"]) == ["GONE", "KEPT_F", "KEPT_S"]
    assert rows.set_index("task_code")["kept"].astype(bool).to_dict() == {
        "GONE": False, "KEPT_F": True, "KEPT_S": True,
    }  # fmt: skip


@pytest.mark.oracle("standard")
def test_missed_kept_and_deleted_add_up_to_the_commitments_of_the_week(page):
    """6 + 2 + 1 = 9, no commitment twice. The cards, without the deleted one: starts 1 / 4, finishes 1 / 4."""
    missed, others = missed_grids(page)[0].value, kept_rows(page)
    pairs = [pair for rows in (missed, others) for pair in zip(rows["task_code"], rows["commitment"], strict=True)]
    assert len(pairs) == len(set(pairs)) == 9
    cards = {card.label: card.value for card in page.metric}
    assert (cards["Starts kept"], cards["Finishes kept"]) == ("1 / 4", "1 / 4")


@pytest.mark.oracle("standard")
def test_a_milestone_missed_stays_in_its_own_section(page):
    grids = [e for e in section(page, "Milestones committed") if e.type == "dataframe"]
    assert [list(grid.value["task_code"]) for grid in grids] == [["SM"]]


@pytest.mark.oracle("property")
def test_a_week_with_nothing_missed_says_so_in_one_line(tmp_path, monkeypatch):
    """Equivalence class: one commitment, kept. One sentence, no table; the kept one is in its expander."""
    friday = "2026-03-06 17:00"
    at = ppc_page(
        monkeypatch,
        tmp_path,
        [
            ("2026-03-02 08:00", [under_way("KEPT_F", friday)]),
            ("2026-03-09 08:00", [done("KEPT_F", act_end_date=friday)]),
        ],
        "2026-03-09",
    )
    assert texts(section(at, SECTION)).count("No commitment missed.") == 1
    assert missed_grids(at) == []
    assert kept_expander(at).label == "Commitments kept (1)"


# What it follows -----------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_commitments_late_at_w1_leave_with_the_box(page):
    """OVERDUE, planned on 25 February, was late on 2 March: in the list with the box ticked, out without it."""
    page.checkbox(key="ppc_overdue").set_value(False).run()
    assert not page.exception
    assert missed_codes(page) == [code for code in MISSED if code != "OVERDUE"]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("include_overdue", [True, False])
def test_the_start_planned_at_the_status_date_is_missed_in_the_next_week(page, include_overdue):
    """D11: NEXT, planned 9 March 08:00, is of the week to 16 March, late ones or not. Now Tue 17: Monday 9 to Monday 16
    = 6 days later."""
    pick_week(page, "2026-03-16")
    page.checkbox(key="ppc_overdue").set_value(include_overdue).run()
    rows = missed_rows(page)
    assert rows[["Task ID", "Commitment", "Slip (wd)"]].values.tolist() == [["NEXT", "Start", -6]]


@pytest.mark.oracle("property")
def test_a_sentence_asked_keeps_its_tasks(page):
    """ "rebar" is the name of FRI alone; its sentence follows."""
    page.text_input(key="ppc_ask").set_value("rebar").run()
    page.button(key="ppc_ask_apply").click().run()
    assert not page.exception
    assert missed_codes(page) == ["FRI"]
    assert any(text.startswith("1 commitment missed") for text in texts(section(page, SECTION)))


# What it opens -------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_a_row_opens_its_task_in_the_gantt_which_leads_back(page, monkeypatch):
    """State transition, page, Gantt, page: the second row is SEVEN, opened on update W; back, the week
    picked is still the one read.

    AppTest cannot select a row: the event is given in its place, the click itself is checked in a browser."""
    drawn = ui.st.dataframe

    def with_the_second_row_selected(data=None, **options):
        shown = drawn(data, **options)
        frame = getattr(data, "data", data)
        if "task_code" not in frame or list(frame["task_code"]) != MISSED:
            return shown
        return SimpleNamespace(selection=SimpleNamespace(rows=[1]))

    monkeypatch.setattr(ui.st, "dataframe", with_the_second_row_selected)
    page.run()
    buttons = [element for element in section(page, SECTION) if element.type == "button"]
    open_seven = next(button for button in buttons if button.label == "Open SEVEN in the Gantt")
    kinds = [element.type for element in section(page, SECTION)]
    assert kinds.index("button") < kinds.index("dataframe")  # above: a long table hides what is under it
    open_seven.click().run()
    page.switch_page("views/gantt.py").run()
    assert not page.exception, [error.value for error in page.exception]
    assert page.session_state["gantt_task"] == "SEVEN"
    assert "2026-03-09" in page.selectbox(key="gantt_snap").value  # W: neither W-1 nor the latest update
    page.button(key="gantt_back").click().run()
    assert page.title[0].value == "PPC & weekly progress"
    assert "2026-03-09" in page.selectbox(key="ppc_week").value


@pytest.mark.oracle("property")
def test_the_csv_holds_the_rows_of_the_table(page, monkeypatch):
    """Contract: a file handed over by the page is the table shown, in its order."""
    handed_over = []
    monkeypatch.setattr(
        "xerscope.app.page.downloads.csv_download", lambda frame, *args, **options: handed_over.append(frame)
    )
    page.run()
    assert not page.exception
    assert MISSED in [list(frame["task_code"]) for frame in handed_over if "commitment" in frame]
