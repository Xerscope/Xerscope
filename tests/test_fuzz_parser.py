"""Fuzzing the file boundary: a crafted .xer must fail to load, never crash or escape.

Two properties, over arbitrary bytes and over mutations of a valid export built by
``xerkit.xer_text`` (tabs, newlines and ``%`` tags inserted, deleted or replaced, random bytes
spliced in):

- ``parse_bytes`` returns a ``RawXer`` or raises ``XerError``, never another exception;
- ``build_snapshot(parse_bytes(x))`` returns a ``Snapshot`` or raises ``XerError``.

The two other files a user uploads have the same property, over arbitrary bytes and over
mutations of a valid file:

- ``read_pmxml_baseline`` (a P6 XML export of baselines) returns a ``RawXer`` that
  ``build_snapshot`` accepts or refuses, or raises ``XerError``;
- ``loads_standard`` (a custom standard in TOML) returns a ``Standard`` or raises ``ValueError``.

An edited byte leaves almost no XML file well-formed, so the reader is also given files whose tags are kept and
whose values alone change.

``HYPOTHESIS_PROFILE=ci`` runs 1000 examples per property instead of 200 (tests/conftest.py).

A crash Hypothesis finds is recorded in ``REGRESSIONS`` with its minimal example and the audit
finding it belongs to, then fixed; ``test_former_crashes_stay_fixed`` replays each. The seven
entries are the crashes the audit's fuzzing found, all fixed.
"""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pmxmlkit import activity, baseline, pmxml_bytes
from xerkit import clndr_data, xer_text

from xerscope.analysis import loads_standard, template_text
from xerscope.analysis.quality.standards import Standard
from xerscope.xer import Snapshot, build_snapshot
from xerscope.xer.parser import RawXer, XerError, parse_bytes
from xerscope.xer.pmxml import read_pmxml_baseline

BASE = xer_text(
    [{"task_code": "A"}, {"task_code": "B", "target_drtn_hr_cnt": "16"}, {"task_code": "C"}],
    [("A", "B", "FS", 0), ("B", "C", "SS", 8)],
    rsrc=["A"],
).encode("cp1252")

TOKENS = [
    b"\t",
    b"\n",
    b"\r\n",
    b"%T\t",
    b"%F\t",
    b"%R\t",
    b"%E",
    b"%",
    b"ERMHDR\t",
    b"\x00",
    b"\xff",
    b'"',
    b"\\",
    b"+05",
    b"08Z",
]

# (finding, exception, "module.py:function", minimal failing input). The crash site, not the bytes,
# identifies a known crash: random inputs reach the same line in many ways.


def _calendar_file(start: str, finish: str) -> bytes:
    """A one-task export whose calendar holds one work period ``start``-``finish`` on Monday."""
    blob = clndr_data(range(2, 3), [(start, finish)])
    return (
        f"%T\tCALENDAR\n%F\tclndr_id\tclndr_data\n%R\t1\t{blob}\n"
        "%T\tPROJECT\n%F\tproj_id\n%R\t1\n%T\tTASK\n%F\ttask_id\ttask_code\n%R\t1\tA"
    ).encode()


REGRESSIONS = [  # the crashes the audit's fuzzing found, each fixed since; replayed as plain inputs
    pytest.param(b"%T\t\n%R", id="XER-03 empty table name then a row"),
    pytest.param(
        b"%T\tPROJECT\n%F\tproj_id\n%R\t1\n%T\tTASK\n%F\ttask_id\ttask_code\n%R\t1\tA\n%T\tTASKRSRC\n%F\t\n%R",
        id="TASKRSRC without columns",
    ),
    pytest.param(
        b"%T\tPROJECT\n%F\tproj_id\n%R\t1\n%T\tTASK\n%F\ttask_id\ttask_code\n%R\t1\tA\n"
        b"%T\tTASKRSRC\n%F\trsrc_id\ttask_id\trsrc_id\n%R",
        id="XER-04 duplicate TASKRSRC column",
    ),
    pytest.param(
        b"%T\tPROJECT\n%F\tproj_id\n%R\t1\n%T\tTASK\n%F\ttask_id\ttask_code\n%R\n"
        b"%T\tTASKRSRC\n%F\trsrc_id\ttask_id\trsrc_id\n%R",
        id="XER-04 duplicate TASKRSRC column, no activity",
    ),
    pytest.param(
        b"%T\tPROJECT\n%F\tproj_id\n%R\t1\n%T\tTASK\n%F\ttask_id\ttask_code\n%R\t1\tA\n"
        b"%T\tTASKPRED\n%F\ttask_id\tpred_task_id\tproj_id\tproj_id\n%R",
        id="XER-04 duplicate TASKPRED column",
    ),
    pytest.param(_calendar_file("a:b", "17:00"), id="XER-14 period start not hh:mm"),
    pytest.param(_calendar_file("8:00", ""), id="XER-14 period finish empty"),
]


@st.composite
def mutated(draw, base: bytes, tokens: list[bytes]) -> bytes:
    """``base`` with a few edits: a token or random bytes inserted, a span deleted or replaced."""
    data = bytearray(base)
    for _ in range(draw(st.integers(min_value=1, max_value=6))):
        pos = draw(st.integers(min_value=0, max_value=len(data)))
        payload = draw(st.one_of(st.sampled_from(tokens), st.binary(min_size=1, max_size=8)))
        op = draw(st.sampled_from(["insert", "delete", "replace"]))
        end = min(len(data), pos + draw(st.integers(min_value=1, max_value=40)))
        if op == "insert":
            data[pos:pos] = payload
        elif op == "delete":
            del data[pos:end]
        else:
            data[pos:end] = payload
    return bytes(data)


INPUTS = st.one_of(st.binary(max_size=4096), mutated(BASE, TOKENS))


def _parse(data: bytes) -> RawXer | None:
    """A RawXer, None for a clean refusal; any other exception is the failure."""
    try:
        raw = parse_bytes(data, source="fuzz.xer")
    except XerError:
        return None
    assert isinstance(raw, RawXer)
    return raw


def _snapshot(raw: RawXer) -> Snapshot | None:
    try:
        snapshot = build_snapshot(raw)
    except XerError:
        return None
    assert isinstance(snapshot, Snapshot)
    return snapshot


def _load(data: bytes) -> None:
    raw = _parse(data)
    if raw is not None:
        _snapshot(raw)


@given(INPUTS)
def test_parse_bytes_returns_rawxer_or_xererror(data: bytes):
    try:
        _parse(data)
    except XerError:
        raise
    except Exception:
        raise


@given(INPUTS)
def test_build_snapshot_returns_snapshot_or_xererror(data: bytes):
    raw = None
    try:
        raw = _parse(data)
        if raw is not None:
            _snapshot(raw)
    except XerError:
        raise
    except Exception:
        raise


@pytest.mark.parametrize("data", REGRESSIONS)
def test_former_crashes_stay_fixed(data: bytes):
    _load(data)


def _element(tag: str, **fields) -> str:
    return f"<{tag}>" + "".join(f"<{name}>{value}</{name}>" for name, value in fields.items()) + f"</{tag}>"


# one element of each table the reader builds from a baseline, beside the calendar pmxml_bytes writes
XML_BASE = pmxml_bytes(
    [
        baseline(
            "100",
            "BL1",
            [
                activity("A", "1", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40),
                activity("B", "2", "2026-03-09T08:00:00", "2026-03-13T17:00:00", 40),
                _element("WBS", ObjectId="5", Code="W", Name="Works", SequenceNumber=1),
                _element(
                    "Relationship",
                    ObjectId="7",
                    PredecessorActivityObjectId="1",
                    SuccessorActivityObjectId="2",
                    Type="Finish to Start",
                    Lag=8,
                ),
                _element(
                    "ResourceAssignment",
                    ObjectId="9",
                    ActivityObjectId="1",
                    ResourceObjectId="3",
                    PlannedUnits=40,
                    PlannedCost=500,
                    PlannedStartDate="2026-03-02T08:00:00",
                ),
                _element("ActivityExpense", ObjectId="11", ActivityObjectId="2", PlannedCost=100),
            ],
        ),
        _element("Resource", ObjectId="3", Id="R1", Name="Crew", ResourceType="Labor", CalendarObjectId="8"),
    ],
    current_baseline="100",
)
XML_TOKENS = [b"<", b">", b"</", b"/>", b"&", b'"', b"<Activity>", b"</Activity>", b"<ObjectId>", b"<Calendar>",
              b"T08:00:00", b"-", b"\x00"]  # fmt: skip
XML_VALUE = re.compile(rb">([^<>]+)<")
XML_VALUES = [b"", b"x", b"0", b"-1", b"1e999", b"nan", b"0.5.5", b"1,5", b"99999999999999999999", b"24:00", b"-1:00",
              b"2026-13-40T99:99:99", b"0001-01-01T00:00:00", b"9999-12-31T23:59:59", b"2026-03-02T08:00:00+05:00",
              b"Sunday", b"Completed", b"WBS Summary", b"1"]  # fmt: skip


@st.composite
def values_mutated(draw, base: bytes) -> bytes:
    """``base`` with the text of a few elements replaced, its tags kept: the file stays XML, so the reader goes
    past the syntax to the values."""
    spans = [found.span(1) for found in XML_VALUE.finditer(base)]
    chosen = draw(st.lists(st.sampled_from(spans), min_size=1, max_size=3, unique=True))
    free_text = st.text(st.characters(codec="utf-8", categories=("L", "N", "P", "Zs"), exclude_characters="<>&"))
    values = st.one_of(st.sampled_from(XML_VALUES), free_text.map(str.encode))
    data = bytearray(base)
    for first, end in sorted(chosen, reverse=True):  # from the end: the earlier spans do not move
        data[first:end] = draw(values)
    return bytes(data)


XML_INPUTS = st.one_of(st.binary(max_size=4096), mutated(XML_BASE, XML_TOKENS))  # for the syntax: nearly all refused
XML_VALUES_MUTATED = values_mutated(XML_BASE)  # for the reader behind the syntax

TOML_BASE = template_text().encode()
TOML_TOKENS = [b"[", b"]", b"[[metric]]\n", b"=", b'"', b"{", b"}", b",", b"\n", b"params = ", b"id = ", b"1",
               b"true", b"#"]  # fmt: skip
TOML_INPUTS = st.one_of(st.binary(max_size=4096), mutated(TOML_BASE, TOML_TOKENS))


def _load_pmxml(data: bytes) -> bool:
    """Tell whether ``data`` was read as a baseline; a clean refusal is False, any other exception the failure."""
    try:
        raw = read_pmxml_baseline(data, "fuzz.xml")
    except XerError:
        return False
    assert isinstance(raw, RawXer)
    _snapshot(raw)
    return True


def test_the_bases_of_the_mutations_are_valid_files():
    """Mutations start from files the readers accept, so one edit reaches the code past the first check."""
    raw = read_pmxml_baseline(XML_BASE, "base.xml")
    assert set(raw.tables) == {"PROJECT", "PROJWBS", "TASK", "TASKPRED", "TASKRSRC", "PROJCOST", "CALENDAR", "RSRC"}
    assert isinstance(build_snapshot(raw), Snapshot)
    assert isinstance(loads_standard(TOML_BASE, "base.toml"), Standard)


@pytest.mark.oracle("property")
@given(XML_INPUTS)
def test_read_pmxml_baseline_returns_rawxer_or_xererror(data: bytes):
    _load_pmxml(data)


@pytest.mark.oracle("property")
@settings(max_examples=200)  # in CI too: most of these files are read to the end, about 0.2 s each
@given(XML_VALUES_MUTATED)
def test_a_changed_value_of_a_pmxml_gives_rawxer_or_xererror(data: bytes):
    _load_pmxml(data)


@pytest.mark.oracle("property")
def test_a_quarter_at_least_of_the_changed_values_is_read_as_a_baseline():
    """A floor on what the property above exercises: a file refused is not read to its end."""
    read = []

    @settings(max_examples=200, derandomize=True, database=None, deadline=None)
    @given(XML_VALUES_MUTATED)
    def draw(data: bytes):
        read.append(_load_pmxml(data))

    draw()
    assert sum(read) >= len(read) / 4, f"{sum(read)} of {len(read)} inputs read"


@pytest.mark.oracle("property")
@given(TOML_INPUTS)
def test_loads_standard_returns_standard_or_valueerror(data: bytes):
    try:
        standard = loads_standard(data, "fuzz.toml")
    except ValueError:
        return
    assert isinstance(standard, Standard)


def _names_given_as(value: str) -> bytes:
    """The template with its first ``exclude`` list replaced by ``value``."""
    first_list = 'exclude = ["complete", "loe"], pred_exempt'
    return template_text().replace(first_list, f"exclude = {value}, pred_exempt", 1).encode()


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "value",
    [  # found by test_loads_standard_returns_standard_or_valueerror: a list of names given as another type
        pytest.param("true", id="boolean (TypeError)"),
        pytest.param("1", id="number (TypeError)"),
        pytest.param("{}", id="table (silently read as no names)"),
        pytest.param("[1]", id="a number among the names"),
    ],
)
def test_names_given_as_something_else_than_a_list_are_refused(value: str):
    with pytest.raises(ValueError, match="expected a list of names"):
        loads_standard(_names_given_as(value), "fuzz.toml")


def _declared(encoding: str) -> bytes:
    return XML_BASE.replace(b'encoding="UTF-8"', f'encoding="{encoding}"'.encode())


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "data",
    [  # found by test_read_pmxml_baseline_returns_rawxer_or_xererror: the encoding the XML declaration names
        pytest.param(_declared("U"), id="unknown encoding (LookupError)"),
        pytest.param(_declared("utf-32"), id="multi-byte encoding (ValueError)"),
        pytest.param(_declared("undefined"), id="undefined encoding (UnicodeError)"),
    ],
)
def test_pmxml_declaring_an_encoding_python_cannot_read_is_refused(data: bytes):
    with pytest.raises(XerError, match="not a readable P6 XML file"):
        read_pmxml_baseline(data, "fuzz.xml")
