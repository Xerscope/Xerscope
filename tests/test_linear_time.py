"""Text a visitor or a file supplies is read in time linear in its length, and a folder's headers are read once.

Every text is synthetic. A bound is far above the linear cost and far below the quadratic one it guards against.
"""

from __future__ import annotations

import random
import string
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from askkit import read
from xerkit import ROOT_WBS, snap, todo

from xerscope.analysis import query
from xerscope.analysis.ask import generated
from xerscope.analysis.quality.standards import loads_standard, parse_target
from xerscope.analysis.schedule.wbs import tree
from xerscope.app.base import file_headers, table_filters, ui
from xerscope.app.debug.diagnostic import p6_export_frame, read_p6_export
from xerscope.xer import XerError, parse_text
from xerscope.xer.parser import _Reader

pytestmark = pytest.mark.oracle("property")

BLANKS = " " * 32_000
TASK_TABLE = "ERMHDR\t23.12\t2026-03-02\n%T\tTASK\n"


def seconds(function, *arguments) -> float:
    """Return the processor time of one call, on this thread: what else the machine runs is not counted."""
    start = time.thread_time()
    function(*arguments)
    return time.thread_time() - start


def test_a_long_malformed_target_is_refused_at_once():
    def refused() -> None:
        with pytest.raises(ValueError, match="write e.g."):
            parse_target("<= 5" + BLANKS + "x", "%")

    assert seconds(refused) < 0.5


def test_an_uploaded_standard_with_a_long_malformed_target_is_refused_at_once():
    text = f"""
        [standard]
        id = "own"
        name = "Own"

        [[metric]]
        id = "a"
        name = "A"
        rule = "missing_logic"
        unit = "%"
        target = "<= 5{BLANKS}x"
    """

    def refused() -> None:
        with pytest.raises(ValueError, match="target has 32005 characters; at most 200"):
            loads_standard(text.encode(), "own.toml")

    assert seconds(refused) < 0.5


@pytest.mark.parametrize(
    ("text", "unit", "read"),
    [
        ("  <= 5 % ", "%", ("<=", 5.0)),
        ("\t>=0.95\n", "ratio", (">=", 0.95)),
        ("== 0", "count", ("==", 0.0)),
        ("<-1.5", "days", ("<", -1.5)),
    ],
)
def test_a_target_with_blanks_around_its_parts_is_read(text, unit, read):
    assert parse_target(text, unit) == read


@pytest.mark.parametrize(
    ("kind", "text", "column"),
    [
        ("number", "<" + BLANKS + "\nx\ny", pd.Series([1.0])),
        ("date", ">=" + BLANKS + "\n2026\n2027", pd.Series(pd.to_datetime(["2026-01-01"]))),
    ],
)
def test_a_long_column_filter_holding_a_line_break_is_refused_at_once(kind, text, column):
    def refused() -> None:
        with pytest.raises(ValueError):
            table_filters.keep_mask(kind, text, column)

    assert seconds(refused) < 0.5


@pytest.mark.parametrize(
    ("text", "kept"),
    [("<0", [-1]), (">=3", [3, 7]), ("= 3", [3]), ("3", [3]), ("-1..3", [-1, 3])],
)
def test_a_number_filter_reads_as_its_hint_says(text, kept):
    column = pd.Series([-1, 3, 7])
    assert column[table_filters.keep_mask("number", text, column)].tolist() == kept


def test_a_long_project_code_gives_its_label_at_once():
    started = time.thread_time()
    label = ui.label_text("-" * 400_000)
    assert label == "\\-" + "-" * 399_999  # by hand: only the first hyphen could start a list
    assert time.thread_time() - started < 2


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("1. first", "1\\. first"),
        ("A-1.2 (rev)", "A-1.2 (rev)"),
        ("-x", "\\-x"),
        ("12-34", "12\\-34"),
        ("a_b", "a_b"),
        ("", ""),
    ],
)
def test_a_label_keeps_only_the_escapes_of_its_start(text, label):
    assert ui.label_text(text) == label


def test_a_folder_of_300_exports_has_its_headers_read_once(tmp_path, monkeypatch):
    files = [tmp_path / f"{index:03d}.xer" for index in range(300)]
    for file in files:
        file.touch()
    read: list[Path] = []
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(tmp_path))  # a file outside the root is not read

    def load_header(path: Path, opener) -> SimpleNamespace:
        read.append(path)
        return SimpleNamespace(data_date=pd.Timestamp("2026-01-05"))

    monkeypatch.setattr(file_headers, "load_header", load_header)
    monkeypatch.setattr(file_headers.st, "session_state", {})
    assert len(file_headers.date_doubles(files, set())) == 300
    assert file_headers.date_doubles(files, set()) and len(read) == 300


def test_the_headers_kept_are_bounded_and_the_oldest_goes_first(tmp_path, monkeypatch):
    monkeypatch.setattr(file_headers, "HEADERS_KEPT", 2)
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(tmp_path))
    monkeypatch.setattr(file_headers, "load_header", lambda path, opener: SimpleNamespace(data_date=None))
    monkeypatch.setattr(file_headers.st, "session_state", {})
    for name in ("a.xer", "b.xer", "c.xer"):
        (tmp_path / name).touch()
        file_headers.header_of(tmp_path / name)
    assert [Path(key[0]).name for key in file_headers.st.session_state["_headers"]] == ["b.xer", "c.xer"]


def test_a_sentence_naming_no_node_is_read_in_bounded_time_with_a_large_lexicon():
    rng = random.Random(3)

    def word(length: int) -> str:
        return "".join(rng.choices(string.ascii_lowercase, k=length))

    words = [word(8) for _ in range(3000)]
    lexicon = {first: (second,) for first, second in zip(words, words[1:], strict=False)}
    vocabulary = query.Vocabulary(
        wbs={f"w{i}": f"Z{i:04d} · {word(7)} {word(6)} {word(8)}" for i in range(1000)},
        lexicon=lexicon,
    )
    assert seconds(read, "qqqqqqqq", vocabulary) < 1.0


def test_a_deep_chain_of_branches_of_one_name_is_labelled_at_once():
    """500 nodes, each under the one before, all of one name: a label climbs a bounded number of names."""
    nodes = [
        {
            "wbs_id": f"N{index}",
            "proj_id": "1",
            "parent_wbs_id": f"N{index - 1}" if index else "10",
            "wbs_short_name": "COM",
            "wbs_name": "Commissioning",
            "proj_node_flag": "N",
        }
        for index in range(500)
    ]
    schedule = snap([todo("A", wbs_id="N0")], wbs=[*ROOT_WBS, *nodes])
    branches = tree(schedule)
    vocabulary = query.vocabulary(schedule, branches)
    started = time.perf_counter()
    said = query.propose("commissioning", vocabulary, branches)
    assert time.perf_counter() - started < 3
    labels = [reading.label for reading in said.slots[0].readings]
    assert len(labels) == len(set(labels)) == 501  # the 500 branches together, then each alone
    assert max(label.count("›") for label in labels) == 9  # ten names at most


def test_a_field_line_of_32000_names_is_read_at_once():
    names = [f"column_{index}" for index in range(32_000)]
    text = TASK_TABLE + "%F\t" + "\t".join(names) + "\n%E\n"
    assert seconds(parse_text, text) < 0.5


def test_the_rows_ahead_are_counted_once_however_often_the_field_line_is_repeated(monkeypatch):
    """Calls counted, not seconds: each count reads the rest of the table, so one per %F line is quadratic."""
    counted_from: list[int] = []
    rows_ahead = _Reader.rows_ahead

    def counting_rows_ahead(reader: _Reader, pos: int) -> int:
        counted_from.append(pos)
        return rows_ahead(reader, pos)

    monkeypatch.setattr(_Reader, "rows_ahead", counting_rows_ahead)
    field_line = "%F\ttask_id\n"
    raw = parse_text(TASK_TABLE + field_line * 50 + "%R\t1\n%E\n")
    assert raw.table("TASK")["task_id"].tolist() == ["1"]
    assert counted_from == [len(TASK_TABLE + field_line)]  # from the line after the first %F line


@pytest.mark.parametrize("keep", [None, {"TASK": ("c",)}], ids=["every column", "only c kept"])
@pytest.mark.parametrize(
    ("names", "named"),
    [("a\tb\tc\ta", "a"), ("c\tb\ta\tb\ta", "a")],  # the second repeats b first: a is named, first in sorted order
    ids=["one repeated", "two repeated"],
)
def test_a_repeated_column_is_refused_and_named_even_when_it_is_not_kept(names, named, keep):
    """Equivalence classes of a %F line: one name repeated, two names repeated."""
    with pytest.raises(XerError, match=f"table TASK names column {named} twice"):
        parse_text(TASK_TABLE + f"%F\t{names}\n%E\n", keep=keep)


def test_a_field_line_without_a_repeated_column_is_read():
    """Equivalence class of a %F line: no name repeated; the blank names at its end are no column."""
    raw = parse_text(TASK_TABLE + "%F\ta\tb\tc\t\t\n%R\t1\t2\t3\n%E\n")
    assert raw.table("TASK").to_dict("list") == {"a": ["1"], "b": ["2"], "c": ["3"]}
    assert raw.warnings == []


@pytest.mark.parametrize(
    ("second_field_line", "task_ids", "warnings"),
    [
        ("%F\ttask_id\n", ["1", "2"], []),
        (
            "%F\ttask_code\n",
            ["1"],
            ["table TASK: a %F line with other columns than its first one; the rows under it are ignored"],
        ),
    ],
    ids=["the same line", "another line"],
)
def test_a_second_field_line_keeps_the_rows_under_it_only_when_it_repeats_the_first(
    second_field_line, task_ids, warnings
):
    """State transition: first %F line, a row, a second %F line, a row."""
    raw = parse_text(TASK_TABLE + "%F\ttask_id\n%R\t1\n" + second_field_line + "%R\t2\n%E\n")
    assert raw.table("TASK")["task_id"].tolist() == task_ids
    assert raw.warnings == warnings


def test_a_long_name_without_a_dot_is_read_at_once_by_the_word_list():
    schedule = snap([todo("A", task_name="x" * 40_000)])
    assert seconds(generated.add_terms, {}, schedule) < 1.0


def test_the_abbreviations_of_a_name_are_the_words_that_end_at_a_dot():
    """Read by hand: an abbreviation is three letters or more before a dot, a digit cuts the run."""
    names = ["elec. works", "a.b.c.", "install.test.", "béton arm. 2e", "no dot", "...", "x1mec."]
    found: generated.Terms = {}
    generated.add_terms(found, snap([todo(f"A{i}", task_name=name) for i, name in enumerate(names)]))
    assert found["TASK.task_name"][1] == {"elec", "install", "test", "arm", "mec"}


def test_a_long_date_cell_of_a_p6_export_loses_its_flag_at_once():
    content = (
        "Activity ID,PV,EV,Sched,Start\nA1,1,1,1,x" + " " * 100_000 + "y\nA2,1,1,1,01-Jan-26 A\nA3,1,1,1,01-Jan-26*\n"
    )
    raw = read_p6_export("export.csv", content.encode())

    def read_frame() -> None:
        assert p6_export_frame(
            raw, {"task_code": "Activity ID", "pv_hr": "PV", "ev_hr": "EV", "schedule_pct": "Sched", "start": "Start"}
        )[0]["start"].iloc[1:].tolist() == [
            "01-Jan-26",
            "01-Jan-26",
        ]

    assert seconds(read_frame) < 1
