"""The tasks without a value of a task code: what the pick "(no value)" keeps (CodeFilter).

Written from the specification of the change, a design decision of 2 January 2027: "(no value)" keeps the tasks of the
update assigned no value of the code type, an Activity Code and a user defined field alike; it adds to the other picks;
in an update that does not hold the code every task is without value; a typed text searches the real values only.

The schedule, Trade of each task (D carries two values of the code, L is a level of effort, M a milestone):

    A     B      C     D             L     M
    CIV   ELEC   -     CIV, ELEC     -     -
"""

import ast
from pathlib import Path

import pandas as pd
import pytest
from test_ppc_code_filter import two_types_snap
from xerkit import FM, done, snap, todo

import xerscope
from xerscope.analysis.schedule.task_filters import CodeFilter

pytestmark = pytest.mark.oracle("property")

NO_VALUE = "(no value)"  # the words the reader sees, written here in full
TASKS = [todo("A"), todo("B"), done("C"), todo("D"), todo("L", task_type="TT_LOE"), todo("M", **FM)]
TRADES = [("A", "Trade", "CIV"), ("B", "Trade", "ELEC"), ("D", "Trade", "CIV"), ("D", "Trade", "ELEC")]
BOTH_KINDS = pytest.mark.parametrize(
    ("file_part", "type_name"), [("codes", "Trade"), ("user_fields", "Trade (user defined field)")]
)


@BOTH_KINDS
@pytest.mark.parametrize("listed", [frozenset(), frozenset({NO_VALUE})], ids=["typed", "picked"])
def test_no_value_keeps_the_tasks_assigned_none_whatever_their_type_and_status(file_part, type_name, listed):
    """One value (A, B) and two values (D) are out; C complete, L and M are in. Typed or picked, the same."""
    schedule = snap(TASKS, **{file_part: TRADES})
    assert CodeFilter(type_name, (NO_VALUE,), listed).tasks(schedule) == {"C", "L", "M"}


@BOTH_KINDS
def test_no_value_adds_to_the_other_picks(file_part, type_name):
    """CIV is A and D; with the tasks without value: A, D, C, L, M. With both values too, every task."""
    schedule = snap(TASKS, **{file_part: TRADES})
    assert CodeFilter(type_name, ("civ", NO_VALUE)).tasks(schedule) == {"A", "C", "D", "L", "M"}
    assert CodeFilter(type_name, (NO_VALUE, "civ", "elec")).tasks(schedule) == set("ABCDLM")


@BOTH_KINDS
def test_every_task_is_without_value_in_an_update_that_does_not_hold_the_code(file_part, type_name):
    """Equivalence classes: no task code at all, and a task code of another name only. A real value keeps nothing."""
    for schedule in (snap(TASKS), snap(TASKS, **{file_part: [("A", "Area", "North")]})):
        assert CodeFilter(type_name, (NO_VALUE,)).tasks(schedule) == set("ABCDLM")
        assert CodeFilter(type_name, ("civ",)).tasks(schedule) == set()
        assert CodeFilter(type_name, ("civ", NO_VALUE)).tasks(schedule) == set("ABCDLM")


@BOTH_KINDS
def test_no_value_keeps_nothing_when_every_task_has_one(file_part, type_name):
    schedule = snap([todo("A"), todo("B")], **{file_part: TRADES[:2]})
    assert CodeFilter(type_name, (NO_VALUE,)).tasks(schedule) == set()


@BOTH_KINDS
def test_a_value_of_another_code_is_not_a_value_of_this_one(file_part, type_name):
    """C has an area and no trade."""
    schedule = snap(TASKS, **{file_part: [*TRADES, ("C", "Area", "North")]})
    assert CodeFilter(type_name, (NO_VALUE,)).tasks(schedule) == {"C", "L", "M"}


def test_the_activity_code_and_the_field_of_one_name_are_read_apart():
    """A has the Activity Code only, B the field only."""
    schedule = snap([todo("A"), todo("B")], codes=[("A", "Trade", "CIV")], user_fields=[("B", "Trade", "CIV")])
    assert CodeFilter("Trade", (NO_VALUE,)).tasks(schedule) == {"B"}
    assert CodeFilter("Trade (user defined field)", (NO_VALUE,)).tasks(schedule) == {"A"}


def test_two_codes_of_one_name_are_read_together():
    """Two Activity Codes "Discipline", global and of the project: A has the first, B the second, C neither."""
    schedule = two_types_snap([todo("A"), todo("B"), todo("C")], {"A": "CIV"}, {"B": "CIV"}, "2026-03-02 08:00")
    assert CodeFilter("Discipline", (NO_VALUE,)).tasks(schedule) == {"C"}


def test_a_field_that_holds_blanks_only_is_no_value():
    schedule = snap([todo("A"), todo("B")], user_fields=[("A", "Trade", "CIV"), ("B", "Trade", "  ")])
    assert CodeFilter("Trade (user defined field)", (NO_VALUE,)).tasks(schedule) == {"B"}


@BOTH_KINDS
@pytest.mark.parametrize(("typed", "kept"), [("no", {"A"}), ("value", {"B"}), ("(no", set()), (")", set())])
def test_a_typed_text_searches_the_real_values_only(file_part, type_name, typed, kept):
    """A is of "North", B of "Value 2", C of none: a part of the words "(no value)" never finds C."""
    zones = [("A", "Trade", "North"), ("B", "Trade", "Value 2")]
    schedule = snap([todo("A"), todo("B"), todo("C")], **{file_part: zones})
    assert CodeFilter(type_name, (typed,)).tasks(schedule) == kept


def test_the_rows_of_the_tasks_without_value_are_kept_in_their_order():
    schedule = snap(TASKS, codes=TRADES)
    rows = pd.DataFrame({"task_code": ["M", "A", "C", "M", "B"], "line": [1, 2, 3, 4, 5]})
    assert CodeFilter("Trade", (NO_VALUE,)).keep(rows, schedule)["line"].tolist() == [1, 3, 4]


def test_the_words_are_written_once_in_the_source():
    """One definition, so that the filter and the tables cannot part."""
    places = [
        path.name
        for path in Path(xerscope.__file__).parent.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and node.value == NO_VALUE
    ]
    assert len(places) == 1, places
