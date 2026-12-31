"""Shortened remaining durations on the Delay analysis page: the sentence under the cards, the column of the path.

What the page is to say, and where the terms come from:

- UFGS 01 32 01.00 10, 3.9.1 (Artificially Improving Progress): "Artificially improving progress by means such as,
  but not limited to, revising the schedule logic, modifying, or adding constraints, shortening activity durations,
  or changing calendars in the project schedule is prohibited." The page states the durations and the finish, and
  leaves the judgement to the reader.
- Oracle, P6 EPPM 26 help, Durations Columns (https://docs.oracle.com/cd/G48897_01/p6help/en/47223.htm): "Before the
  activity is started, the remaining duration is the same as the planned duration."

No source defines the count nor the finish with the first durations: the tests carry the oracle kind ``property``
and count every date by hand.

Calendar C8 unless stated: Monday to Friday, 08:00-12:00 and 13:00-17:00, 8 h a day, no holiday in the period. Status
dates Monday 11, Monday 18 and Monday 25 May 2026, 08:00. Z (16 h, 2 days) starts when A finishes; A has 40 h (5 days)
left in the first update, then 16 h (2 days). B, tied to nothing, has 24 h, then 16 h: it ends before Z either way.

=========  =======================================  ==============================================  =======
read on    finish shown                             finish with the first durations                 shift
=========  =======================================  ==============================================  =======
18 May     A Mon 18-Tue 19, Z Wed 20-Thu 21 May     A Mon 18-Fri 22, Z Mon 25-Tue 26 May            -3.0 wd
25 May     A Mon 25-Tue 26, Z Wed 27-Thu 28 May     A Mon 25-Fri 29 May, Z Mon 1-Tue 2 June         -3.0 wd
=========  =======================================  ==============================================  =======

Days lost: Fri 22, Mon 25, Tue 26 May; then Fri 29 May, Mon 1, Tue 2 June. Five calendar days each time, not three.
"""

import json
import re
from pathlib import Path

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_page_golden import APP, shown
from xerkit import active, hours, todo, xer_text

pytestmark = pytest.mark.oracle("property")

STATUS_DATES = ("2026-05-11 08:00", "2026-05-18 08:00", "2026-05-25 08:00")
FINISHES = ("2026-05-19 17:00", "2026-05-21 17:00", "2026-05-28 17:00")  # of Z, as P6 would store them
A_THEN_Z = [("A", "Z", "FS", 0)]
COLUMN_LABEL = "First remaining duration (wd)"
OPENING = "Remaining duration shortened on"


def path_tasks(remaining_hr: float, finish: str, **columns) -> list[dict]:
    """A with ``remaining_hr`` left and Z, both on P6's longest path; ``finish`` is the project finish P6 stored."""
    return [
        todo("A", **hours(remaining_hr), driving_path_flag="Y", **columns),
        todo("Z", **hours(16), driving_path_flag="Y", early_end_date=finish),
    ]


def shortened_updates() -> list[list[dict]]:
    """The three updates of the module docstring: A and B shortened in the second, unchanged in the third."""
    return [
        [*path_tasks(remaining_hr, finish), todo("B", **hours(b_hr))]
        for remaining_hr, b_hr, finish in zip((40, 16, 16), (24, 16, 16), FINISHES, strict=True)
    ]


def delay_analysis(folder: Path, updates: list[list[dict]], patch: pytest.MonkeyPatch) -> AppTest:
    """The Delay analysis page, open on the last of ``updates``, one file per status date.

    ``patch`` names the folder to the app, and has to hold as long as the page is used.
    """
    for tasks, status_date in zip(updates, STATUS_DATES, strict=False):
        text = xer_text(tasks, A_THEN_Z, data_date=status_date)
        (folder / f"T_{status_date[:10]}.xer").write_text(text, encoding="utf-8")
    patch.setenv("XERSCOPE_DATA", str(folder))
    patch.delenv("XERSCOPE_BASELINE", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    app.switch_page("views/forensics.py").run()
    assert not app.exception
    return app


def read_update(app: AppTest, status_date: str) -> AppTest:
    """The same page once the update of ``status_date`` is picked."""
    picker = app.selectbox(key="forensics_snap")
    (index,) = [i for i, option in enumerate(picker.options) if status_date[:10] in option]
    picker.select_index(index).run()
    assert not app.exception
    return app


def lines_of(app: AppTest) -> list[str]:
    """What the page shows, top to bottom, without the marks of Markdown."""
    return [re.sub(r"[\\*]", "", line) for line in shown(app.main)]


def sentences(app: AppTest) -> list[str]:
    """The lines about the shortened remaining durations: none, or one."""
    return [line for line in lines_of(app) if OPENING in line]


def only_sentence(app: AppTest) -> str:
    """The one line about the shortened remaining durations."""
    found = sentences(app)
    assert len(found) == 1, f"one line with {OPENING!r} expected on the page, {len(found)} found"
    return found[0]


def day(date: str, year: str = "") -> str:
    """Pattern of a day as a page writes it, ``21 May``, with its year when ``year`` is given and else optional."""
    written = pd.Timestamp(date)
    end = f" {year}" if year else f"(?: {written.year})?"
    return rf"0?{written.day} {written:%b}[a-z]*{end}"


def expected_sentence(count: int, first_durations: str, shown_finish: str, shift: str) -> str:
    """Pattern of the whole sentence; the first update loaded is that of 11 May 2026."""
    return (
        rf"{OPENING} {count} tasks not started since the first update loaded \({day('2026-05-11', '2026')}\)\. "
        rf"With their first durations the finish is {day(first_durations, '2026')}, not {day(shown_finish)} "
        rf"\({re.escape(shift)} wd\)\."
    )


def longest_path_column(app: AppTest) -> tuple[pd.Series, str]:
    """The values of the column by Activity ID, in the table of the longest path, and its help."""
    (table,) = [table for table in app.dataframe if "float_before_d" in table.value]
    settings = json.loads(table.proto.columns)
    names = [name for name, setting in settings.items() if (setting or {}).get("label") == COLUMN_LABEL]
    assert len(names) == 1, f"no column {COLUMN_LABEL!r} in the Longest path table: {list(table.value.columns)}"
    return table.value.set_index("task_code")[names[0]], settings[names[0]].get("help") or ""


@pytest.fixture(scope="module")
def two_updates(tmp_path_factory):
    """The page on the first two updates, read on 18 May; the tests using it click nothing."""
    with pytest.MonkeyPatch.context() as patch:
        yield delay_analysis(tmp_path_factory.mktemp("two"), shortened_updates()[:2], patch)


# --- the sentence ------------------------------------------------------------------------------------------------


def test_the_sentence_gives_the_count_and_the_finish_with_the_first_durations(two_updates):
    """Equivalence partition, two tasks shortened: line 18 May of the module docstring, 26 May against 21 May."""
    assert re.search(expected_sentence(2, "2026-05-26", "2026-05-21", "-3.0"), only_sentence(two_updates))


def test_the_sentence_stands_under_the_cards(two_updates):
    """Position: after the last card (a metric) and before the first section, "Step by step"."""
    lines = lines_of(two_updates)
    position = lines.index(only_sentence(two_updates))

    cards = [i for i, line in enumerate(lines) if line.startswith("metric: ")]
    assert max(cards) < position < lines.index("subheader: Step by step")


def test_the_sentence_still_counts_from_the_first_update_in_the_weeks_after(tmp_path, monkeypatch):
    """State transition, shortened then unchanged: nothing moved since 18 May, the reference stays 11 May.

    Line 25 May of the module docstring: 2 June against 28 May, 3 working days.
    """
    app = delay_analysis(tmp_path, shortened_updates(), monkeypatch)

    assert re.search(expected_sentence(2, "2026-06-02", "2026-05-28", "-3.0"), only_sentence(app))


def test_only_the_tasks_not_started_and_shorter_than_at_first_are_counted(tmp_path, monkeypatch):
    """Decision table on the remaining durations of three updates, in hours; A and B count, the others do not.

    STARTED 24, 8, then in progress; UNDONE 24, 8, 24; SAME 24, 24, 24; LONGER 8, 8, 24. Two tasks.
    """
    others = [
        [
            todo("STARTED", **hours(24)),
            todo("UNDONE", **hours(24)),
            todo("SAME", **hours(24)),
            todo("LONGER", **hours(8)),
        ],
        [
            todo("STARTED", **hours(8)),
            todo("UNDONE", **hours(8)),
            todo("SAME", **hours(24)),
            todo("LONGER", **hours(8)),
        ],
        [
            active("STARTED", act_start_date="2026-05-22 08:00", target_drtn_hr_cnt="8", remain_drtn_hr_cnt="4"),
            todo("UNDONE", **hours(24)),
            todo("SAME", **hours(24)),
            todo("LONGER", **hours(24)),
        ],
    ]
    updates = [path + rest for path, rest in zip(shortened_updates(), others, strict=True)]

    assert f"{OPENING} 2 tasks not started" in only_sentence(delay_analysis(tmp_path, updates, monkeypatch))


def test_the_sentence_goes_when_the_first_durations_are_back(tmp_path, monkeypatch):
    """State transition: shortened on 18 May, 40 h and 24 h again on 25 May. Said on 18 May, no longer on 25 May.

    The update of 18 May is read as it was then: the update after it changes nothing to its sentence.
    """
    first, second, _ = shortened_updates()
    restored = [*path_tasks(40, "2026-06-02 17:00"), todo("B", **hours(24))]
    app = delay_analysis(tmp_path, [first, second, restored], monkeypatch)
    assert sentences(app) == []

    read_update(app, STATUS_DATES[1])

    assert re.search(expected_sentence(2, "2026-05-26", "2026-05-21", "-3.0"), only_sentence(app))


@pytest.mark.parametrize(
    ("p6_finish", "is_said"),
    [
        pytest.param("2026-05-21 17:00", False, id="P6 has the recalculated finish"),
        pytest.param("2026-05-22 17:00", True, id="P6 has one day more"),
    ],
)
def test_the_finish_is_called_recalculated_when_it_is_not_p6s(tmp_path, monkeypatch, p6_finish, is_said):
    """Decision table on the finish stored in the file; the finish set against 26 May stays 21 May, the card's."""
    first, _, _ = shortened_updates()
    second = [*path_tasks(16, p6_finish), todo("B", **hours(16))]

    sentence = only_sentence(delay_analysis(tmp_path, [first, second], monkeypatch))

    assert ("recalculated" in sentence) is is_said
    as_p6 = sentence.replace("recalculated ", "")
    assert re.search(expected_sentence(2, "2026-05-26", "2026-05-21", "-3.0"), as_p6)


# --- the column of the Longest path table ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("calendar", "first_d"),
    [
        pytest.param("C8", 5.0, id="8 h a day"),  # 40 h / 8
        pytest.param("C10", 4.0, id="10 h a day"),  # 40 h / 10
    ],
)
def test_the_longest_path_gives_the_first_remaining_duration_of_a_shortened_task(
    tmp_path, monkeypatch, calendar, first_d
):
    """Equivalence partitions of the calendar: the 40 h A had at first, in days of its own calendar."""
    updates = [path_tasks(hr, end, clndr_id=calendar) for hr, end in zip((40, 16), FINISHES[:2], strict=True)]

    first_remaining, _ = longest_path_column(delay_analysis(tmp_path, updates, monkeypatch))

    assert first_remaining["A"] == pytest.approx(first_d)


def test_the_column_is_blank_for_a_task_not_shortened(two_updates):
    """Equivalence partition: Z has 16 h in both updates. Blank, neither 0 nor its 2 days."""
    first_remaining, _ = longest_path_column(two_updates)

    assert pd.isna(first_remaining["Z"])


def test_the_help_of_the_column_says_when_it_is_blank_and_names_its_source(two_updates):
    """Contract of the help: the reason of a blank and the source of the term (UFGS 3.9.1 or GAO, the schedule
    narrative), in the words of the page: a remaining duration is shortened, not "cut"."""
    _, column_help = longest_path_column(two_updates)

    assert "blank" in column_help.lower()
    assert re.search(r"UFGS|GAO", column_help)
    assert not re.search(r"\bcuts?\b", column_help, flags=re.IGNORECASE)
