"""The total float of the missed commitments on the PPC page, checked by hand on tiny XER series.

Written from the contract, without reading the page. The table "Commitments" shows each task's
Total Float in the update that judges the commitment (W), in days of the task's own calendar:
``total_float_hr_cnt / day_hr_cnt`` (docs/formulas.md, "Total float (days)"). A completed task has no
float in P6, a task deleted since has none to read: blank, never 0. Rows: missed first, then the
lowest float, blank last, then the Task ID. A sentence above counts the same rows. A commitment of a
task deleted since is a scope change, not a miss (docs/formulas.md, section 4).

The series of ``page``: W-1 = 2 March 2026, W = 9 March (the week read), then 16 March. C8 counts 8 h a
day, C10 counts 10 h. Every task but K1 is under way in W-1 with its finish forecast on Fri 6 March:
one commitment, its finish. K1 commits its start, 3 March.

    task  in W                                   float in W        shown   kept
    A05   open                                   24 h / 8 =        3.0     no
    A10   open                                   24 h / 8 =        3.0     no
    A20   open                                   -72 h / 8 =       -9.0    no
    A30   open, no float in the file             -                 blank   no
    A40   open, on C10                           20 h / 10 =       2.0     no
    A60   complete, finished 10 March, after W   (0 h in the file) blank   no
    A70   deleted                                -                 blank   (not a miss)
    K1    started 3 March, as planned            -80 h / 8 =       -10.0   yes
    K2    finished 6 March, as planned           -                 blank   yes

W-1 gives every task 40 h (5.0 days) and the update after W 8 h (1.0 day): neither may show.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import active, done, todo, xer_text

import xerscope

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
BEFORE, WEEK, AFTER = "2026-03-02 08:00", "2026-03-09 08:00", "2026-03-16 08:00"
DUE = dict(early_end_date="2026-03-06 17:00")  # a finish W-1 commits for the week
MOVED = dict(early_end_date="2026-03-20 17:00")  # the same finish, not done in W: missed
KEPT = dict(act_end_date="2026-03-06 17:00")


def hours_of_float(hours: float | str) -> dict:
    return dict(total_float_hr_cnt=str(hours))


def missed(task_code: str, float_hr: float | str, **columns) -> dict:
    """An open task of W whose finish, committed for the week, did not take place."""
    return active(task_code, **MOVED, **hours_of_float(float_hr), **columns)


def due(task_code: str, **columns) -> dict:
    """The same task in W-1: under way, its finish forecast in the week, 5 days of float."""
    return active(task_code, **DUE, **hours_of_float(40), **columns)


def ppc_page(patch: pytest.MonkeyPatch, folder: Path, updates: list[tuple[str, list[dict]]]) -> AppTest:
    """The PPC page on ``updates`` (data date, tasks), the week ending at the second one selected."""
    for number, (data_date, tasks) in enumerate(updates):
        (folder / f"u{number}.xer").write_text(xer_text(tasks, data_date=data_date), encoding="utf-8")
    patch.setenv("XERSCOPE_DATA", str(folder))
    patch.delenv("XERSCOPE_BASELINE", raising=False)
    patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    at.switch_page("views/ppc.py").run()
    week = at.selectbox(key="ppc_week")
    week.set_value(next(option for option in week.options if "2026-03-09" in option)).run()
    assert not at.exception
    return at


def series() -> list[tuple[str, list[dict]]]:
    """The three updates of the module's table; A10 stands before A05 in the files, so the order is not theirs."""
    ten_hours = dict(clndr_id="C10")
    before = [due(code) for code in ("K2", "A70", "A60", "A30", "A20", "A05")]
    before += [due("A10", task_name="Rebar"), due("A40", **ten_hours)]
    before.append(todo("K1", early_start_date="2026-03-03 08:00", **MOVED, **hours_of_float(40)))
    week = [
        done("K2", **KEPT),
        done("A60", act_end_date="2026-03-10 17:00", **hours_of_float(0)),
        missed("A30", ""),
        missed("A20", -72),
        missed("A10", 24, task_name="Rebar"),
        missed("A05", 24),
        missed("A40", 20, **ten_hours),
        active("K1", act_start_date="2026-03-03 08:00", **MOVED, **hours_of_float(-80)),
    ]
    after = [missed(code, 8) for code in ("A05", "A10", "A20", "A30", "A40", "K1")]
    return [(BEFORE, before), (WEEK, week), (AFTER, after)]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        yield ppc_page(patch, tmp_path_factory.mktemp("missed_float"), series())


def commitments_grid(at: AppTest):
    """The table "Commitments" of the page: the milestones, listed apart, are not in these files."""
    return next(grid for grid in at.dataframe if {"commitment", "planned_date"} <= set(grid.value.columns))


def texts(at: AppTest) -> list[str]:
    """The texts of the page as a reader sees them: no Markdown escape, one minus sign."""
    shown = [*at.caption, *at.markdown, *at.info, *at.warning, *at.success, *at.error]
    return [str(element.value).replace("\\", "").replace("−", "-") for element in shown]


def missed_sentence(at: AppTest) -> str:
    """The sentence that counts the missed commitments: "4 commitments missed", "No commitment missed"."""
    counted = r"\b(\d+|no)\b (commitments? (was |were )?missed|missed commitments?)\b"
    found = [text for text in texts(at) if re.search(counted, text, re.IGNORECASE)]
    assert found, "no sentence of the page counts the missed commitments"
    return found[0]


def one_week(patch: pytest.MonkeyPatch, folder: Path, before: list[dict], week: list[dict]) -> AppTest:
    return ppc_page(patch, folder, [(BEFORE, before), (WEEK, week)])


# The column ---------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_float_is_the_one_of_the_judging_update_in_days_of_the_task_s_calendar(page):
    """Equivalence partitioning, calendars of 8 h and 10 h: -72 / 8 = -9.0; 24 / 8 = 3.0; 20 / 10 = 2.0 (2.5
    if read on 8 h); -80 / 8 = -10.0. The 5.0 of W-1 and the 1.0 of the update after W would be the wrong file's."""
    floats = commitments_grid(page).value.set_index("task_code")["total_float_d"]
    assert floats[["A20", "A05", "A10", "A40", "K1"]].to_dict() == pytest.approx(
        {"A20": -9.0, "A05": 3.0, "A10": 3.0, "A40": 2.0, "K1": -10.0}
    )


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("task_code", "why"),
    [
        ("A30", "open, but the file holds no float"),
        ("A60", "complete in W: P6 shows no float, whatever the file holds"),
        ("A70", "deleted since W-1"),
        ("K2", "complete in W, kept"),
    ],
)
def test_a_float_that_cannot_be_read_is_blank_not_zero(page, task_code, why):
    """Equivalence partitioning, the tasks without a float to read (docs/formulas.md: NaN when complete)."""
    floats = commitments_grid(page).value.set_index("task_code")["total_float_d"]
    assert pd.isna(floats[task_code]), why


@pytest.mark.oracle("property")
def test_the_missed_come_first_then_the_lowest_float_then_the_task_id(page):
    """Decision table on (missed, float, Task ID). Missed: A20 -9, A40 2, then A05 and A10 at 3 by Task ID, then
    the blanks A30 and A60 by Task ID. Kept, after them although K1 has the lowest float of all: K1 -10, K2 blank.
    The place of A70, deleted, is not stated beyond its blank: left out."""
    rows = commitments_grid(page).value
    still_there = rows[rows["in_update"].astype(bool)]
    assert list(still_there["task_code"]) == ["A20", "A40", "A05", "A10", "A30", "A60", "K1", "K2"]


@pytest.mark.oracle("property")
def test_the_column_has_its_usual_name_and_its_help_says_when_it_is_blank(page):
    """Use case: a reader who meets a blank opens the help of the column header."""
    column = json.loads(commitments_grid(page).proto.columns).get("total_float_d", {})
    assert column.get("label") == "Total float (wd)"
    assert "blank" in (column.get("help") or "").lower()


@pytest.mark.oracle("property")
def test_the_float_stands_right_after_the_task_id(page):
    """Contract: the second column a reader sees, so that no scrolling is needed to reach it."""
    grid = commitments_grid(page)
    settings = json.loads(grid.proto.columns)
    names = list(grid.proto.column_order) or list(grid.value.columns)
    labels = [settings.get(name, {}).get("label") for name in names if not settings.get(name, {}).get("hidden")]
    assert labels[:2] == ["Task ID", "Total float (wd)"]


# The sentence -------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_sentence_counts_the_missed_and_names_the_one_without_float_left(page):
    """Decision table: missed A05, A10, A20, A30, A40, A60 = 6; A70 is deleted, a scope change and not a miss.
    At 0 or less: A20 alone. The blanks (A30, A60) are not 0, and K1 (-10) was kept."""
    assert "6 commitments missed; 1 has a total float of 0 or less: A20 (-9 wd)" in missed_sentence(page)


@pytest.mark.oracle("standard")
def test_a_float_of_zero_counts_and_one_hour_above_does_not(tmp_path, monkeypatch):
    """Boundary values around 0, one hour each side: M1 at -1 h (-0.125 day) and Z1 at 0 h are "0 or less",
    P1 at +1 h (0.125 day) is not, though it rounds to 0. Missed 3, of which 2."""
    at = one_week(
        monkeypatch, tmp_path, [due("M1"), due("Z1"), due("P1")], [missed("M1", -1), missed("Z1", 0), missed("P1", 1)]
    )
    found = re.search(r"3 commitments missed; 2 ha\w+ a total float of 0 or less: (.*)", missed_sentence(at))
    assert found, missed_sentence(at)
    assert re.findall(r"\b(M1|Z1|P1)\b", found[1]) == ["M1", "Z1"]


@pytest.mark.oracle("standard")
def test_a_task_that_missed_its_start_and_its_finish_is_two_commitments(tmp_path, monkeypatch):
    """Equivalence partitioning, a task due to start and finish within the week: two commitments
    (docs/formulas.md, section 4), both missed, both at -16 h / 8 = -2 days. The sentence counts commitments."""
    planned = todo("S1", early_start_date="2026-03-03 08:00", **DUE, **hours_of_float(40))
    not_started = todo("S1", early_start_date="2026-03-10 08:00", **MOVED, **hours_of_float(-16))
    sentence = missed_sentence(one_week(monkeypatch, tmp_path, [planned], [not_started]))
    assert re.search(r"2 commitments missed; 2 ha\w+ a total float of 0 or less: .*S1 \(-2 wd\)", sentence), sentence


@pytest.mark.oracle("property")
def test_the_sentence_says_that_no_missed_commitment_is_without_float(tmp_path, monkeypatch):
    """Decision table, missed but none at 0 or less: 8 h and 24 h, 1 and 3 days. No task is named."""
    sentence = missed_sentence(
        one_week(monkeypatch, tmp_path, [due("P1"), due("P2")], [missed("P1", 8), missed("P2", 24)])
    )
    assert re.search(r"2 commitments missed.*\b(none|no|0)\b.*0 or less", sentence), sentence
    assert "P1" not in sentence and "P2" not in sentence


@pytest.mark.oracle("property")
def test_the_sentence_says_that_no_commitment_was_missed(tmp_path, monkeypatch):
    """Decision table, nothing missed: one commitment, kept. Few words, and no float to speak of."""
    sentence = missed_sentence(one_week(monkeypatch, tmp_path, [due("K2")], [done("K2", **KEPT)]))
    assert re.search(r"\b(no|none|0)\b", sentence, re.IGNORECASE), sentence
    assert "0 or less" not in sentence


@pytest.mark.oracle("property")
def test_the_sentence_reads_the_rows_the_table_shows(tmp_path, monkeypatch):
    """Metamorphic relation: asked for "rebar" (A10 alone, missed, 3 days), the table keeps one row and the
    sentence counts that row: 1 missed instead of 6, and A20 is no longer named."""
    at = ppc_page(monkeypatch, tmp_path, series())
    at.text_input(key="ppc_ask").set_value("rebar").run()
    at.button(key="ppc_ask_apply").click().run()
    assert not at.exception
    assert list(commitments_grid(at).value["task_code"]) == ["A10"]
    sentence = missed_sentence(at)
    assert re.search(r"\b1 commitment missed", sentence), sentence
    assert "A20" not in sentence


# The neighbour ------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_page_leads_to_the_commitments_on_the_previous_longest_path(page):
    """Use case: Delay analysis lists the week's commitments made on the previous update's longest path. The PPC
    page names that table and links to the page that holds it."""
    links = [link.proto.label for link in page.main.get("page_link")]
    assert any("Delay analysis" in label for label in links), links
    assert any("previous" in text and "longest path" in text.lower() for text in [*texts(page), *links])
