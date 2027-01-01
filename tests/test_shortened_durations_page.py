"""Shortened remaining durations on the Delay analysis page: the sentence under the cards, the list of the tasks.

What the page is to say, and where the terms come from:

- Oracle, P6 EPPM 26 help, Durations Columns (https://docs.oracle.com/cd/G48897_01/p6help/en/47223.htm): "Before the
  activity is started, the remaining duration is the same as the planned duration."
- The form of the sentence and the columns of the list are decisions of the project: a move of the finish is said in
  words, earlier or later, never by a sign. The page leaves the judgement to the reader.

No source defines the count nor the finish with the first durations: the tests carry the oracle kind ``property``
and count every date by hand.

Calendar C8 unless stated: Monday to Friday, 08:00-12:00 and 13:00-17:00, 8 h a day, no holiday in the period. Status
dates Monday 11, Monday 18 and Monday 25 May 2026, 08:00. Z (16 h, 2 days) starts when A finishes; A has 40 h (5 days)
left in the first update, then 16 h (2 days). B, tied to nothing, has 24 h, then 16 h: it ends before Z either way.

=========  =======================================  ==============================================  =======
read on    finish shown                             finish with the first durations                 earlier
=========  =======================================  ==============================================  =======
18 May     A Mon 18-Tue 19, Z Wed 20-Thu 21 May     A Mon 18-Fri 22, Z Mon 25-Tue 26 May            3.0 wd
25 May     A Mon 25-Tue 26, Z Wed 27-Thu 28 May     A Mon 25-Fri 29 May, Z Mon 1-Tue 2 June         3.0 wd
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

from xerscope.analysis.schedule.cpm import ScheduleError

pytestmark = pytest.mark.oracle("property")

STATUS_DATES = ("2026-05-11 08:00", "2026-05-18 08:00", "2026-05-25 08:00")
FINISHES = ("2026-05-19 17:00", "2026-05-21 17:00", "2026-05-28 17:00")  # of Z, as P6 would store them
A_THEN_Z = [("A", "Z", "FS", 0)]
OLD_COLUMN_LABEL = "First remaining duration (wd)"
LIST_LABEL = "Tasks with a shortened remaining duration"
REFERENCE = "shorter than in the first update loaded ("  # in the sentence, and in no other text of the page
FIRST_SENTENCE_OF_ONE = (
    "The remaining duration of 1 task not started is shorter than in the first update loaded (11 May 2026)."
)
DOCS = Path(__file__).parents[1] / "docs"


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


def delay_analysis(folder: Path, updates: list[list[dict]], patch: pytest.MonkeyPatch, links=A_THEN_Z) -> AppTest:
    """The Delay analysis page, open on the last of ``updates``, one file per status date.

    ``patch`` names the folder to the app, and has to hold as long as the page is used.
    """
    for tasks, status_date in zip(updates, STATUS_DATES, strict=False):
        text = xer_text(tasks, links, data_date=status_date)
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
    return [line for line in lines_of(app) if REFERENCE in line]


def only_sentence(app: AppTest) -> str:
    """The one line about the shortened remaining durations."""
    found = sentences(app)
    assert len(found) == 1, f"one line with {REFERENCE!r} expected on the page, {len(found)} found"
    return found[0]


def day(date: str, year: str = "") -> str:
    """Pattern of a day as a page writes it, ``21 May``, with its year when ``year`` is given and else optional."""
    written = pd.Timestamp(date)
    end = f" {year}" if year else f"(?: {written.year})?"
    return rf"0?{written.day} {written:%b}[a-z]*{end}"


def expected_sentence(count: int, first_durations: str, shown_finish: str, days: str) -> str:
    """Pattern of the whole sentence for several tasks brought earlier; the first update loaded is that of 11 May."""
    return (
        rf"The remaining duration of {count} tasks not started is shorter than in the first update loaded "
        rf"\({day('2026-05-11', '2026')}\)\. With their first durations the finish would be "
        rf"{day(first_durations, '2026')}: the shorter durations bring it {re.escape(days)} wd earlier, "
        rf"to {day(shown_finish, '2026')}\.$"
    )


def shortened_list(app: AppTest):
    """The expander of the tasks with a shortened remaining duration."""
    found = [expander for expander in app.expander if expander.label.startswith(LIST_LABEL)]
    assert len(found) == 1, f"one expander {LIST_LABEL!r} expected, among {[each.label for each in app.expander]}"
    return found[0]


def shortened_rows(app: AppTest) -> pd.DataFrame:
    """The table of that expander under the labels its reader sees, hidden columns left out."""
    (table,) = shortened_list(app).dataframe
    settings = json.loads(table.proto.columns)
    names = list(table.proto.column_order) or list(table.value.columns)
    labels = {name: settings[name]["label"] for name in names if not settings.get(name, {}).get("hidden")}
    return table.value[list(labels)].rename(columns=labels)


@pytest.fixture(scope="module")
def two_updates(tmp_path_factory):
    """The page on the first two updates, read on 18 May; the tests using it click nothing."""
    with pytest.MonkeyPatch.context() as patch:
        yield delay_analysis(tmp_path_factory.mktemp("two"), shortened_updates()[:2], patch)


# --- the sentence ------------------------------------------------------------------------------------------------


def test_the_sentence_gives_the_count_and_the_finish_with_the_first_durations(two_updates):
    """Equivalence partition, two tasks shortened: line 18 May of the module docstring, 26 May brought to 21 May."""
    assert re.search(expected_sentence(2, "2026-05-26", "2026-05-21", "3.0"), only_sentence(two_updates))


def test_the_sentence_stands_under_the_cards(two_updates):
    """Position: after the last card (a metric) and before the first section, "Step by step"."""
    lines = lines_of(two_updates)
    position = lines.index(only_sentence(two_updates))

    cards = [i for i, line in enumerate(lines) if line.startswith("metric: ")]
    assert max(cards) < position < lines.index("subheader: Step by step")


def test_the_sentence_still_counts_from_the_first_update_in_the_weeks_after(tmp_path, monkeypatch):
    """State transition, shortened then unchanged: nothing moved since 18 May, the reference stays 11 May.

    Line 25 May of the module docstring: 2 June brought to 28 May, 3 working days.
    """
    app = delay_analysis(tmp_path, shortened_updates(), monkeypatch)

    assert re.search(expected_sentence(2, "2026-06-02", "2026-05-28", "3.0"), only_sentence(app))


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

    app = delay_analysis(tmp_path, updates, monkeypatch)

    assert "The remaining duration of 2 tasks not started is shorter than" in only_sentence(app)
    assert sorted(shortened_rows(app)["Task ID"]) == ["A", "B"]


def test_the_sentence_goes_when_the_first_durations_are_back(tmp_path, monkeypatch):
    """State transition: shortened on 18 May, 40 h and 24 h again on 25 May. Said on 18 May, no longer on 25 May.

    The update of 18 May is read as it was then: the update after it changes nothing to its sentence.
    """
    first, second, _ = shortened_updates()
    restored = [*path_tasks(40, "2026-06-02 17:00"), todo("B", **hours(24))]
    app = delay_analysis(tmp_path, [first, second, restored], monkeypatch)
    assert sentences(app) == []
    assert [expander.label for expander in app.expander if LIST_LABEL in expander.label] == []

    read_update(app, STATUS_DATES[1])

    assert re.search(expected_sentence(2, "2026-05-26", "2026-05-21", "3.0"), only_sentence(app))


@pytest.mark.parametrize(
    ("a_hr_on_11_may", "expected"),
    [
        pytest.param(
            40, "2 tasks not started is shorter than in the first update loaded that shows each of them", id="A, N"
        ),
        pytest.param(16, "1 task not started is shorter than in the first update loaded that shows it", id="N alone"),
    ],
)
def test_a_task_added_later_is_not_said_to_be_in_the_first_update(tmp_path, monkeypatch, a_hr_on_11_may, expected):
    """Equivalence partition: N is added on 18 May with 40 h and has 24 h on 25 May; the update of 11 May has no N."""
    first, second, third = (
        path_tasks(hr, finish) for hr, finish in zip((a_hr_on_11_may, 16, 16), FINISHES, strict=True)
    )
    updates = [first, [*second, todo("N", **hours(40))], [*third, todo("N", **hours(24))]]

    lines = lines_of(delay_analysis(tmp_path, updates, monkeypatch))

    (sentence,) = [line for line in lines if "The remaining duration of " in line]
    assert f"The remaining duration of {expected} not started. With " in sentence
    assert "11 May 2026" not in sentence


@pytest.mark.parametrize(
    ("p6_finish", "is_said"),
    [
        pytest.param("2026-05-21 17:00", False, id="P6 has the recalculated finish"),
        pytest.param("2026-05-22 17:00", True, id="P6 has one day more"),
    ],
)
def test_the_finish_is_called_recalculated_when_it_is_not_p6s(tmp_path, monkeypatch, p6_finish, is_said):
    """Decision table on the finish stored in the file; the finish 26 May is brought to stays 21 May, the card's."""
    first, _, _ = shortened_updates()
    second = [*path_tasks(16, p6_finish), todo("B", **hours(16))]

    sentence = only_sentence(delay_analysis(tmp_path, [first, second], monkeypatch))

    assert ("recalculated" in sentence) is is_said
    as_p6 = sentence.replace("recalculated ", "")
    assert re.search(expected_sentence(2, "2026-05-26", "2026-05-21", "3.0"), as_p6)


@pytest.mark.parametrize("stored", ["2026-05-21 17:00", "2026-05-22 17:00"])
def test_a_finish_that_does_not_move_is_said_without_a_number_of_days(tmp_path, monkeypatch, stored):
    """Equivalence partition, a shift of 0, on P6's finish and on another one: only B is shortened, 24 h then 16 h.

    With 24 h B ends on Wed 20 May; A (Mon 18, Tue 19) then Z (Wed 20, Thu 21) end on Thu 21 May either way.
    """
    updates = [
        [*path_tasks(16, finish), todo("B", **hours(b_hr))] for b_hr, finish in ((24, "2026-05-14 17:00"), (16, stored))
    ]

    sentence = only_sentence(delay_analysis(tmp_path, updates, monkeypatch))

    assert ("recalculated" in sentence) is (stored != "2026-05-21 17:00")
    as_p6 = sentence.replace("recalculated ", "")
    assert as_p6.endswith(f"{FIRST_SENTENCE_OF_ONE} With its first duration the finish would still be 21 May 2026.")


def test_a_finish_that_is_later_with_the_shorter_durations_is_said_later(tmp_path, monkeypatch):
    """Equivalence partition, the other direction: A has to finish with P (P -> A, FF) and Z starts with A (SS).

    Read on 18 May, P (40 h) ends on Fri 22 and so does A. With 40 h A starts on Mon 18, Z (40 h) ends on Fri 22. With
    16 h A starts on Thu 21 only, Z ends on Wed 27 May: Mon 25, Tue 26, Wed 27 are 3 working days more.
    """
    updates = [
        [todo("P", **hours(40)), todo("A", **hours(a_hr)), todo("Z", **hours(40), early_end_date=finish)]
        for a_hr, finish in ((40, "2026-05-15 17:00"), (16, "2026-05-27 17:00"))
    ]
    links = [("P", "A", "FF", 0), ("A", "Z", "SS", 0)]

    sentence = only_sentence(delay_analysis(tmp_path, updates, monkeypatch, links))

    assert sentence.endswith(
        f"{FIRST_SENTENCE_OF_ONE} With its first duration the finish would be 22 May 2026: "
        "the shorter duration brings it 3.0 wd later, to 27 May 2026."
    )


def test_the_count_stands_alone_when_the_finish_cannot_be_computed(tmp_path, monkeypatch):
    """Error partition: the calculation with the first durations fails. The count is still right, no finish is given.

    A loop stops the comparison of the two updates before this sentence: the failure is planted.
    """

    def cannot_be_scheduled(*_args, **_options):
        raise ScheduleError("planted")

    monkeypatch.setattr("xerscope.analysis.updates.duration_cuts.finish_without_cuts", cannot_be_scheduled)

    app = delay_analysis(tmp_path, shortened_updates()[:2], monkeypatch)

    sentence = only_sentence(app)
    assert "The remaining duration of 2 tasks not started is shorter than" in sentence
    assert "the finish would" not in sentence and " wd" not in sentence
    assert shortened_rows(app)["Task ID"].tolist() == ["A", "B"]


# --- the list of the tasks ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def four_shortened(tmp_path_factory):
    """Four tasks shortened between 11 and 18 May, the smallest cut first in the file, and the CSV files of the page.

    In days of 8 h: A 12 to 10, the only one on the longest path with Z, unchanged; H and G 10 to 7; I 10 to 5.
    """
    first_hr = {"A": 96, "H": 80, "G": 80, "I": 80}
    last_hr = {"A": 80, "H": 56, "G": 56, "I": 40}
    updates = [
        [
            *(todo(code, **hours(hr), driving_path_flag="Y" if code == "A" else "N") for code, hr in durations.items()),
            todo("Z", **hours(16), driving_path_flag="Y", early_end_date=finish),
        ]
        # 11 May: A to Tue 26, Z Wed 27-Thu 28; 18 May: A to Fri 29 May, Z Mon 1-Tue 2 June
        for durations, finish in ((first_hr, "2026-05-28 17:00"), (last_hr, "2026-06-02 17:00"))
    ]
    given = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "xerscope.app.page.downloads.csv_download", lambda frame, *args, **options: given.append(frame.copy())
        )
        yield delay_analysis(tmp_path_factory.mktemp("four"), updates, patch), given


def test_the_list_is_closed_under_the_sentence_and_says_how_many(four_shortened):
    """Contract: between the sentence and the first section, closed, with the count of the sentence, 4."""
    app, _ = four_shortened
    lines = lines_of(app)
    label = "expander: Tasks with a shortened remaining duration (4)"

    assert lines.index(only_sentence(app)) < lines.index(label) < lines.index("subheader: Step by step")
    assert "of 4 tasks not started" in only_sentence(app)
    assert shortened_list(app).proto.expanded is False


def test_the_list_gives_both_durations_their_difference_and_the_longest_path(four_shortened):
    """Known answer, by hand in ``four_shortened``, and the order: largest cut first, G before H at 3 days each."""
    app, _ = four_shortened

    rows = shortened_rows(app)

    assert rows.columns[:4].tolist() == [
        "Task ID", "Task name", "Remaining duration, first update (wd)", "Remaining duration (wd)",
    ]  # fmt: skip
    difference, on_longest_path = rows.columns[4:]
    assert "(wd)" in difference and "longest path" in on_longest_path.lower()
    assert rows["Task ID"].tolist() == rows["Task name"].tolist() == ["I", "G", "H", "A"]
    assert rows["Remaining duration, first update (wd)"].tolist() == pytest.approx([10, 10, 10, 12])
    assert rows["Remaining duration (wd)"].tolist() == pytest.approx([5, 7, 7, 10])
    assert rows[difference].tolist() == pytest.approx([5, 3, 3, 2])
    assert rows[on_longest_path].tolist() == [False, False, False, True]


def test_the_list_reads_the_longest_path_of_the_update_shown(tmp_path, monkeypatch):
    """State transition: P6 flags A on 11 May and B on 18 May. Read on 18 May, B alone is on the longest path."""
    updates = [
        [
            todo("A", **hours(hr), driving_path_flag="Y" if on_path == "A" else "N"),
            todo("B", **hours(hr), driving_path_flag="Y" if on_path == "B" else "N"),
            todo("Z", **hours(16), driving_path_flag="Y", early_end_date=finish),
        ]
        for hr, on_path, finish in zip((40, 16), "AB", FINISHES[:2], strict=True)
    ]

    rows = shortened_rows(delay_analysis(tmp_path, updates, monkeypatch))

    assert dict(zip(rows["Task ID"], rows["On longest path"], strict=True)) == {"A": False, "B": True}


def test_the_list_can_be_downloaded(four_shortened):
    """Contract: a CSV like the other tables of the page, its rows in the order of the list."""
    _, given = four_shortened

    assert ["I", "G", "H", "A"] in [frame["task_code"].tolist() for frame in given if "task_code" in frame]


@pytest.mark.parametrize(
    ("calendar", "days"),
    [
        pytest.param("C8", [5.0, 2.0, 3.0], id="8 h a day"),  # 40 / 8, 16 / 8
        pytest.param("C10", [4.0, 1.6, 2.4], id="10 h a day"),  # 40 / 10, 16 / 10
    ],
)
def test_the_list_counts_in_days_of_the_calendar_of_the_task(tmp_path, monkeypatch, calendar, days):
    """Equivalence partitions of the calendar: 40 h then 16 h, in days of the task's own calendar."""
    updates = [path_tasks(hr, end, clndr_id=calendar) for hr, end in zip((40, 16), FINISHES[:2], strict=True)]

    rows = shortened_rows(delay_analysis(tmp_path, updates, monkeypatch))

    assert rows["Task ID"].tolist() == ["A"]
    assert rows.iloc[0, 2:5].tolist() == pytest.approx(days)


def test_the_new_texts_name_no_other_source_and_say_task(two_updates):
    """Contract: the sources of the project are P6, DCMA 14-Point, DECM and the CPM method; the word is "task"."""
    (table,) = shortened_list(two_updates).dataframe
    texts = [only_sentence(two_updates), *(str(setting) for setting in json.loads(table.proto.columns).values())]

    assert [text for text in texts if re.search(r"UFGS|GAO|NASA|activit", text, re.IGNORECASE)] == []


# --- the column that leaves the Longest path table ---------------------------------------------------------------


def test_the_longest_path_table_has_no_first_remaining_duration(two_updates):
    """Contract: the list above holds it; the table of the longest path keeps the remaining duration of the update."""
    (table,) = [table for table in two_updates.dataframe if "float_before_d" in table.value]
    labels = [(setting or {}).get("label") for setting in json.loads(table.proto.columns).values()]

    assert "first_remaining_d" not in table.value.columns
    assert OLD_COLUMN_LABEL not in labels
    assert "remaining_d" in table.value.columns


@pytest.mark.parametrize(
    "document", ["user-guide.md", "user-guide.fr.md", "formulas.md", "formula-sheet.md", "formula-sheet.fr.md"]
)
def test_the_documents_name_the_list_and_no_longer_the_column(document):
    """Contract: the documents follow the page."""
    text = " ".join((DOCS / document).read_text(encoding="utf-8").replace("*", "").split())

    assert OLD_COLUMN_LABEL not in text
    assert "Tasks with a shortened remaining duration" in text
