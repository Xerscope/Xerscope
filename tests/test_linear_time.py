"""Text a visitor or a file supplies is read in time linear in its length, and a folder's headers are read once.

Every text is synthetic. A bound is far above the linear cost and far below the quadratic one it guards against.
"""

from __future__ import annotations

import random
import re
import string
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from askkit import read
from xerkit import snap, todo

from xerscope.analysis import query
from xerscope.analysis.ask import generated
from xerscope.analysis.quality.standards import loads_standard, parse_target
from xerscope.analysis.schedule.task_filters import fold
from xerscope.app.base import file_headers, table_filters, ui
from xerscope.xer import XerError, parse_text
from xerscope.xer.parser import _Reader

pytestmark = pytest.mark.oracle("property")

BLANKS = " " * 32_000
TASK_TABLE = "ERMHDR\t23.12\t2026-03-02\n%T\tTASK\n"


def seconds(function, *arguments) -> float:
    """Return how long one call takes."""
    start = time.perf_counter()
    function(*arguments)
    return time.perf_counter() - start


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
    started = time.perf_counter()
    label = ui.label_text("-" * 400_000)
    assert label == "\\-" + "-" * 399_999  # by hand: only the first hyphen could start a list
    assert time.perf_counter() - started < 2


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

    def load_header(path: Path) -> SimpleNamespace:
        read.append(path)
        return SimpleNamespace(data_date=pd.Timestamp("2026-01-05"))

    monkeypatch.setattr(file_headers, "load_header", load_header)
    monkeypatch.setattr(file_headers.st, "session_state", {})
    assert len(file_headers.date_doubles(files, set())) == 300
    assert file_headers.date_doubles(files, set()) and len(read) == 300


def test_the_headers_kept_are_bounded_and_the_oldest_goes_first(tmp_path, monkeypatch):
    monkeypatch.setattr(file_headers, "HEADERS_KEPT", 2)
    monkeypatch.setattr(file_headers, "load_header", lambda path: SimpleNamespace(data_date=None))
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


def test_a_long_name_without_a_dot_gives_its_words_at_once():
    """Boundary on the length: no dot ends the 40,000 letters, so no abbreviation is ever found."""
    snapshot = snap([todo("A", task_name="x" * 40_000)])
    assert seconds(generated.add_terms, {}, snapshot) < 1.0


@pytest.mark.parametrize(
    ("name", "abbreviations"),
    [
        ("elec. works", {"elec"}),
        ("a.b.c.", set()),  # one letter each, under MIN_ABBREVIATION (3)
        ("install.test.", {"install", "test"}),
        ("no. 12", set()),  # 2 letters, one under MIN_ABBREVIATION
        ("béton arm. 2e", {"arm"}),  # exactly 3 letters
        ("no dot", set()),
        ("...", set()),
        ("x1elec.", {"elec"}),  # the digit cuts the run
    ],
)
def test_an_abbreviation_is_the_whole_run_of_letters_before_its_dot(name, abbreviations):
    """Metamorphic: the search that starts again at each letter finds the same words, in quadratic time."""
    found = generated.terms([snap([todo("A", task_name=name)])])
    restarted = {word for word in re.findall(r"([a-z]+)\.", fold(name)) if len(word) >= generated.MIN_ABBREVIATION}
    assert found["TASK.task_name"][1] == abbreviations == restarted
