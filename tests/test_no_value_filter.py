"""The tasks without a value of a task code: what ``without_value`` keeps (CodeFilter), and the tasks of each value.

Written from the specification of the change, a design decision of 2 January 2027: the filter's ``without_value`` keeps
the tasks of the update assigned no value of the code type, an Activity Code and a user defined field alike; it adds to
the picks; in an update that does not hold the code every task is without value; a typed text, whatever it is, searches
the real values only. The count of a value is that of the tasks the filter keeps when it alone is picked.

The schedule, Trade of each task (D carries two values of the code, L is a level of effort, M a milestone):

    A     B      C     D             L     M
    CIV   ELEC   -     CIV, ELEC     -     -
"""

import pandas as pd
import pytest
from test_ppc_code_filter import two_types_snap
from xerkit import FM, done, snap, todo

from xerscope.analysis.schedule.task_filters import CodeFilter, code_value_labels, task_counts, tasks_without_value

pytestmark = pytest.mark.oracle("property")

TASKS = [todo("A"), todo("B"), done("C"), todo("D"), todo("L", task_type="TT_LOE"), todo("M", **FM)]
TRADES = [("A", "Trade", "CIV"), ("B", "Trade", "ELEC"), ("D", "Trade", "CIV"), ("D", "Trade", "ELEC")]
BOTH_KINDS = pytest.mark.parametrize(
    ("file_part", "type_name"), [("codes", "Trade"), ("user_fields", "Trade (user defined field)")]
)


@BOTH_KINDS
def test_without_value_alone_keeps_the_tasks_assigned_none_whatever_their_type_and_status(file_part, type_name):
    """One value (A, B) and two values (D) are out; C complete, L and M are in."""
    schedule = snap(TASKS, **{file_part: TRADES})
    assert CodeFilter(type_name, (), without_value=True).tasks(schedule) == {"C", "L", "M"}


@BOTH_KINDS
def test_without_value_adds_to_the_other_picks(file_part, type_name):
    """CIV is A and D; with the tasks without value: A, D, C, L, M. With both values too, every task."""
    schedule = snap(TASKS, **{file_part: TRADES})
    assert CodeFilter(type_name, ("civ",), without_value=True).tasks(schedule) == {"A", "C", "D", "L", "M"}
    assert CodeFilter(type_name, ("civ", "elec"), without_value=True).tasks(schedule) == set("ABCDLM")


@BOTH_KINDS
def test_every_task_is_without_value_in_an_update_that_does_not_hold_the_code(file_part, type_name):
    """Equivalence classes: no task code at all, and a task code of another name only. A real value keeps nothing."""
    for schedule in (snap(TASKS), snap(TASKS, **{file_part: [("A", "Area", "North")]})):
        assert CodeFilter(type_name, (), without_value=True).tasks(schedule) == set("ABCDLM")
        assert CodeFilter(type_name, ("civ",)).tasks(schedule) == set()
        assert CodeFilter(type_name, ("civ",), without_value=True).tasks(schedule) == set("ABCDLM")


@BOTH_KINDS
def test_without_value_keeps_nothing_when_every_task_has_one(file_part, type_name):
    schedule = snap([todo("A"), todo("B")], **{file_part: TRADES[:2]})
    assert CodeFilter(type_name, (), without_value=True).tasks(schedule) == set()


@BOTH_KINDS
def test_a_value_of_another_code_is_not_a_value_of_this_one(file_part, type_name):
    """C has an area and no trade."""
    schedule = snap(TASKS, **{file_part: [*TRADES, ("C", "Area", "North")]})
    assert CodeFilter(type_name, (), without_value=True).tasks(schedule) == {"C", "L", "M"}


def test_the_activity_code_and_the_field_of_one_name_are_read_apart():
    """A has the Activity Code only, B the field only."""
    schedule = snap([todo("A"), todo("B")], codes=[("A", "Trade", "CIV")], user_fields=[("B", "Trade", "CIV")])
    assert CodeFilter("Trade", (), without_value=True).tasks(schedule) == {"B"}
    assert CodeFilter("Trade (user defined field)", (), without_value=True).tasks(schedule) == {"A"}


def test_two_codes_of_one_name_are_read_together():
    """Two Activity Codes "Discipline", global and of the project: A has the first, B the second, C neither."""
    schedule = two_types_snap([todo("A"), todo("B"), todo("C")], {"A": "CIV"}, {"B": "CIV"}, "2026-03-02 08:00")
    assert CodeFilter("Discipline", (), without_value=True).tasks(schedule) == {"C"}


def test_a_field_that_holds_blanks_only_is_no_value():
    schedule = snap([todo("A"), todo("B")], user_fields=[("A", "Trade", "CIV"), ("B", "Trade", "  ")])
    assert CodeFilter("Trade (user defined field)", (), without_value=True).tasks(schedule) == {"B"}


@BOTH_KINDS
@pytest.mark.parametrize(
    ("typed", "kept"),
    [("no", {"A"}), ("e", {"B"}), ("value", {"B"}), ("(no value)", set()), ("Tasks without a value", set())],
)
def test_a_typed_text_searches_the_real_values_only(file_part, type_name, typed, kept):
    """A is of "North", B of "Value 2", C of none: no text finds C, the words of the tables and of the box included."""
    zones = [("A", "Trade", "North"), ("B", "Trade", "Value 2")]
    schedule = snap([todo("A"), todo("B"), todo("C")], **{file_part: zones})
    assert CodeFilter(type_name, (typed,)).tasks(schedule) == kept


def test_a_value_written_no_value_is_a_value():
    """A is of the value "(no value)", typed by someone in P6; B has none. Each is kept on its own."""
    schedule = snap([todo("A"), todo("B")], user_fields=[("A", "Trade", "(no value)")])
    assert CodeFilter("Trade (user defined field)", ("(no value)",)).tasks(schedule) == {"A"}
    assert CodeFilter("Trade (user defined field)", (), without_value=True).tasks(schedule) == {"B"}


def test_the_rows_of_the_tasks_without_value_are_kept_in_their_order():
    schedule = snap(TASKS, codes=TRADES)
    rows = pd.DataFrame({"task_code": ["M", "A", "C", "M", "B"], "line": [1, 2, 3, 4, 5]})
    assert CodeFilter("Trade", (), without_value=True).keep(rows, schedule)["line"].tolist() == [1, 3, 4]


# --- the tasks of each value -----------------------------------------------------------------------------------


@BOTH_KINDS
def test_the_tasks_of_each_value(file_part, type_name):
    """CIV is A and D, ELEC B and D: 2 each, D counted in both; C, L and M are without value."""
    schedule = snap(TASKS, **{file_part: TRADES})
    assert list(task_counts(schedule, [type_name])) == [2, 2]
    assert list(task_counts(schedule, [type_name]).index) == list(code_value_labels(schedule, type_name))
    assert tasks_without_value(schedule, [type_name]) == {"C", "L", "M"}


def test_two_codes_of_one_name_are_counted_as_the_filter_reads_them():
    """ "Discipline" global: A, C are CIV. That of the project: B is CIV. D has neither.

    The global code alone: 2 CIV, B and D without. Both together, as the PPC page reads the name: the labels differ
    ("Global CIV", "Project CIV"), 2 and 1, and D alone is without."""
    schedule = two_types_snap(
        [todo(code) for code in "ABCD"], {"A": "CIV", "C": "CIV"}, {"B": "CIV"}, "2026-03-02 08:00"
    )
    first, second = dict.fromkeys(schedule.code_values["code_type"])
    assert task_counts(schedule, [first]).to_dict() == {"CIV · Global CIV": 2}
    assert tasks_without_value(schedule, [first]) == {"B", "D"}
    assert task_counts(schedule, [first, second]).to_dict() == {"CIV · Global CIV": 2, "CIV · Project CIV": 1}
    assert tasks_without_value(schedule, [first, second]) == {"D"}
