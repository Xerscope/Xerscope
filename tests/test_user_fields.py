"""The text user defined fields of the tasks, read beside the Activity Codes (Snapshot.code_values, task_codes).

Source: Oracle, "P6 EPPM XER Import/Export Data Map Guide (Project)", as ``xer.model._udf_fields`` cites it: UDFTYPE
(``udf_type_label`` the title, ``table_name`` the table of the objects carrying the field, ``logical_data_type``) and
UDFVALUE (``udf_type_id``, ``fk_id`` the object, ``proj_id``, ``udf_text``). No public file holds a UDFVALUE table:
every file is built here. The name "<title> (user defined field)", the order of the values and what is left out are
design decisions. Every expected set and order is worked out by hand on the small schedules below.
"""

import pandas as pd
import pytest
from test_ask_proposals import CODES, NODES, TASKS
from test_site_links import linked
from xerkit import DD, snap, todo, with_second_project, with_user_fields, xer_text

from xerscope.analysis import query
from xerscope.analysis.ask.generated import terms
from xerscope.analysis.schedule.task_filters import CodeFilter, code_types_to_group_by, code_value_labels
from xerscope.analysis.schedule.wbs import tree
from xerscope.app.page.activity_details import card_sections
from xerscope.xer import Snapshot, build_snapshot, parse_text

pytestmark = pytest.mark.oracle("property")

TRADE = "Trade (user defined field)"
AREA = "Area (user defined field)"
ABC = [todo("A"), todo("B"), todo("C")]  # task_id 1, 2, 3
TRADE_FIELD = ("7", "Trade", "TASK", "FT_TEXT")


def text_value(type_id: str, task_id: str, text: str, project_id: str = "1") -> tuple:
    return type_id, task_id, project_id, {"udf_text": text}


def read(fields, values, tasks=ABC, **file_parts) -> Snapshot:
    text = with_user_fields(xer_text(tasks, **file_parts), fields, values)
    return build_snapshot(parse_text(text, source="test.xer"))


def values_of(snapshot: Snapshot, code_type: str) -> list[str]:
    """The values of ``code_type``, in the order of the file's table."""
    rows = snapshot.code_values
    return rows.loc[rows["code_type"] == code_type, "value"].tolist()


def assigned(snapshot: Snapshot) -> list[tuple[str, str, str]]:
    """(task, code type, value) of every assignment, sorted."""
    value_of = snapshot.code_values.set_index("code_id")["value"]
    rows = snapshot.task_codes
    return sorted(zip(rows["task_code"], rows["code_type"], rows["code_id"].map(value_of), strict=True))


# --- what is read ----------------------------------------------------------------------------------------


def test_each_text_field_of_the_tasks_gives_its_values_and_its_assignments():
    snapshot = snap(ABC, user_fields=[("A", "Trade", "ELEC"), ("B", "Trade", "CIVIL"), ("A", "Area", "Zone 1")])
    assert set(snapshot.code_values["code_type"]) == {TRADE, AREA}
    assert assigned(snapshot) == [("A", AREA, "Zone 1"), ("A", TRADE, "ELEC"), ("B", TRADE, "CIVIL")]
    rows = snapshot.code_values
    assert rows["type_name"].tolist() == rows["code_type"].tolist()
    assert set(rows["parent_id"]) == {""}
    elec = rows.loc[rows["value"] == "ELEC", "code_id"]
    assert snapshot.tasks_with_codes(TRADE, set(elec)) == {"A"}


def test_a_value_is_read_without_its_outer_blanks_and_a_blank_one_is_none():
    """ "ELEC" and "  ELEC " are one value, of A and B; C holds blanks only."""
    snapshot = snap(ABC, user_fields=[("A", "Trade", "ELEC"), ("B", "Trade", "  ELEC "), ("C", "Trade", "   ")])
    assert values_of(snapshot, TRADE) == ["ELEC"]
    assert assigned(snapshot) == [("A", TRADE, "ELEC"), ("B", TRADE, "ELEC")]


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_field_without_any_text_is_not_offered(blank):
    snapshot = snap(ABC, user_fields=[("A", "Trade", blank)])
    assert snapshot.code_values.empty and snapshot.task_codes.empty


def test_spellings_that_differ_stay_apart():
    """Nothing is merged or corrected but the outer blanks: case, accent, full stop and inner blanks count."""
    written = ["ELEC", "Elec", "Élec.", "ELEC  1", "ELEC 1"]
    tasks = [todo(code) for code in "ABCDE"]
    fields = [(task, "Trade", text) for task, text in zip("ABCDE", written, strict=True)]
    snapshot = snap(tasks, user_fields=fields)
    assert sorted(values_of(snapshot, TRADE)) == sorted(written)
    assert snapshot.code_values["code_id"].is_unique


def test_the_values_are_in_alphabetical_order_accents_and_case_ignored():
    """By code point it would read Béton, Zinc, acier, élec; the file holds them in yet another order."""
    written = ["Zinc", "élec", "acier", "Béton"]
    fields = [(task, "Trade", text) for task, text in zip("ABCD", written, strict=True)]
    snapshot = snap([todo(code) for code in "ABCD"], user_fields=fields)
    assert values_of(snapshot, TRADE) == ["acier", "Béton", "élec", "Zinc"]
    assert list(code_value_labels(snapshot, TRADE)) == ["acier", "Béton", "élec", "Zinc"]  # each once, no "A · A"


def test_a_value_written_twice_counts_once():
    """The row of A twice, the second time padded."""
    values = [text_value("7", "1", "ELEC"), text_value("7", "1", "ELEC"), text_value("7", "1", "ELEC ")]
    snapshot = read([TRADE_FIELD], values)
    assert values_of(snapshot, TRADE) == ["ELEC"]
    assert assigned(snapshot) == [("A", TRADE, "ELEC")]


def test_only_the_project_read_and_its_tasks_count():
    """Project 1 holds A and B (ids 1 and 2), project 2 holds X (id 100). One row is of project 2 though its object id
    is A's, one is of a task no project holds (99): neither is read in project 1, and the second nowhere."""
    text = with_second_project(xer_text([todo("A"), todo("B")]), "OTHER", ["X"], DD)
    values = [
        text_value("7", "1", "Zone 1"),
        text_value("7", "99", "Zone 8"),
        text_value("7", "1", "Zone 9", project_id="2"),
        text_value("7", "100", "Zone 2", project_id="2"),
    ]
    raw = parse_text(with_user_fields(text, [TRADE_FIELD], values), source="test.xer")
    for project_id, expected in (("1", [("A", TRADE, "Zone 1")]), ("2", [("X", TRADE, "Zone 2")])):
        snapshot = build_snapshot(raw, project_id=project_id)
        assert assigned(snapshot) == expected
        assert values_of(snapshot, TRADE) == [expected[0][2]]


@pytest.mark.parametrize("table", ["TASKRSRC", "PROJWBS", "RSRC", "PROJECT"])
def test_a_field_of_another_table_gives_nothing_though_its_object_id_is_a_task_s(table):
    fields = [TRADE_FIELD, ("8", "Supplier", table, "FT_TEXT")]
    snapshot = read(fields, [text_value("7", "2", "ELEC"), text_value("8", "1", "ACME")])
    assert assigned(snapshot) == [("B", TRADE, "ELEC")]
    assert set(snapshot.code_values["code_type"]) == {TRADE}


@pytest.mark.parametrize(
    ("data_type", "value"),
    [
        ("FT_INT", {"udf_number": "4"}),
        ("FT_FLOAT_2_DECIMALS", {"udf_number": "4.25"}),
        ("FT_MONEY", {"udf_number": "1500"}),
        ("FT_START_DATE", {"udf_date": "2026-03-02 08:00"}),
        ("FT_END_DATE", {"udf_date": "2026-03-06 17:00"}),
        ("FT_STATICTYPE", {"udf_text": "Green"}),  # an indicator: its type, not its column, leaves it out
    ],
)
def test_a_number_a_date_a_cost_and_an_indicator_are_not_offered(data_type, value):
    fields = [TRADE_FIELD, ("8", "Other", "TASK", data_type)]
    snapshot = read(fields, [text_value("7", "2", "ELEC"), ("8", "1", "1", value)])
    assert assigned(snapshot) == [("B", TRADE, "ELEC")]
    assert set(snapshot.code_values["code_type"]) == {TRADE}


def test_a_value_whose_field_the_file_does_not_describe_is_not_offered():
    """UDFVALUE without UDFTYPE: neither the title, nor the table, nor the type is known."""
    snapshot = read([], [text_value("7", "1", "ELEC")])
    assert snapshot.code_values.empty and snapshot.task_codes.empty


# --- names and ids ---------------------------------------------------------------------------------------


def test_two_fields_of_one_title_stay_two_told_apart_by_their_id():
    """Field 7 "Trade": ELEC on A; field 8 "Trade": ELEC on B."""
    fields = [TRADE_FIELD, ("8", "Trade", "TASK", "FT_TEXT")]
    snapshot = read(fields, [text_value("7", "1", "ELEC"), text_value("8", "2", "ELEC")])
    first, second = sorted(set(snapshot.code_values["code_type"]))
    assert all(label.startswith("Trade (user defined field") for label in (first, second))
    assert "7" in first and "8" in second
    assert assigned(snapshot) == [("A", first, "ELEC"), ("B", second, "ELEC")]
    assert set(snapshot.code_values["type_name"]) == {TRADE}
    for label, task in ((first, "A"), (second, "B")):
        assert snapshot.tasks_with_codes(label, set(snapshot.code_paths(label))) == {task}


def test_a_field_named_like_an_activity_code_is_another_entry():
    snapshot = snap(ABC, codes=[("A", "Trade", "ELEC")], user_fields=[("B", "Trade", "ELEC")])
    assert list(dict.fromkeys(snapshot.code_values["code_type"])) == ["Trade", TRADE]
    assert CodeFilter("Trade", ("ELEC",)).tasks(snapshot) == {"A"}
    assert CodeFilter(TRADE, ("ELEC",)).tasks(snapshot) == {"B"}


def test_the_rows_of_the_activity_codes_come_first_and_do_not_change():
    codes = [("B", "Zone", "B1/L2"), ("A", "Zone", "B1/L1"), ("A", "Trade", "CIV")]
    alone = snap(ABC, codes=codes)
    both = snap(ABC, codes=codes, user_fields=[("A", "Aaa", "1"), ("C", "Trade", "CIV")])
    for table in ("code_values", "task_codes"):
        before, after = getattr(alone, table), getattr(both, table)
        pd.testing.assert_frame_equal(after.head(len(before)).reset_index(drop=True), before.reset_index(drop=True))
        assert len(after) == len(before) + 2


def test_an_id_names_one_value_and_is_never_an_activity_code_s():
    """Field 7 holds "1x", field 71 "x": glued together, type id and text would read the same. P6's own ids are whole
    numbers, so an id that is not one cannot be an Activity Code's."""
    fields = [("7", "Trade", "TASK", "FT_TEXT"), ("71", "Area", "TASK", "FT_TEXT"), ("72", "Lot", "TASK", "FT_TEXT")]
    values = [
        text_value("7", "1", "1x"),
        text_value("71", "1", "x"),
        text_value("72", "1", "x"),
        text_value("72", "2", "7000"),  # the id xerkit gives the first Activity Code value
    ]
    snapshot = read(fields, values, codes=[("A", "Trade", "ELEC")])
    ids = snapshot.code_values["code_id"]
    assert len(ids) == 5 and ids.is_unique
    of_fields = ids[snapshot.code_values["code_type"].str.endswith("(user defined field)")]
    assert len(of_fields) == 4 and not any(code_id.isdecimal() for code_id in of_fields)


def test_one_value_has_one_id_in_every_update():
    """The second update adds "CIVIL", first in order, and moves "MECH" from A to B."""
    first = snap(ABC, user_fields=[("A", "Trade", "MECH")])
    second = snap(ABC, user_fields=[("C", "Trade", "CIVIL"), ("B", "Trade", "MECH ")])

    def id_of(snapshot: Snapshot) -> str:
        return code_value_labels(snapshot, TRADE)["MECH"]

    assert id_of(first) == id_of(second)
    picked = CodeFilter(TRADE, ("MECH",))
    assert (picked.tasks(first), picked.tasks(second)) == ({"A"}, {"B"})


# --- files without a field, files with many values ---------------------------------------------------------


@pytest.mark.parametrize("codes", [(), [("A", "Zone", "B1/L1")]])
def test_a_file_whose_fields_hold_nothing_reads_as_before(codes):
    """Equivalence classes: no UDFTYPE, UDFTYPE alone, and values of another table only."""
    before = snap(ABC, codes=codes)
    supplier = ("8", "Supplier", "TASKRSRC", "FT_TEXT")
    for fields, values in (([TRADE_FIELD], []), ([TRADE_FIELD, supplier], [text_value("8", "1", "ACME")])):
        after = read(fields, values, codes=codes)
        pd.testing.assert_frame_equal(after.code_values, before.code_values)
        pd.testing.assert_frame_equal(after.task_codes, before.task_codes)
        rows = after.activities.set_index("task_code", drop=False)
        assert card_sections(after, rows.loc["A"]) == card_sections(before, rows.loc["A"])


def test_a_field_of_3500_values_keeps_them_all():
    """4,000 tasks: the text of task n is that of n modulo 3,500, so 500 values are carried twice."""
    tasks = [todo(f"T{n:04d}") for n in range(4000)]
    fields = [(task["task_code"], "Remark", f"note {n % 3500:04d}") for n, task in enumerate(tasks)]
    snapshot = snap(tasks, user_fields=fields)
    assert values_of(snapshot, "Remark (user defined field)") == [f"note {n:04d}" for n in range(3500)]
    assert len(snapshot.task_codes) == 4000
    assert CodeFilter("Remark (user defined field)", ("note 0007",)).tasks(snapshot) == {"T0007", "T3507"}


# --- task details and site items ---------------------------------------------------------------------------


def details(snapshot: Snapshot, task_code: str) -> dict[str, str]:
    rows = snapshot.activities.set_index("task_code", drop=False)
    return {name: value for _, lines in card_sections(snapshot, rows.loc[task_code]) for name, value in lines}


def test_the_details_of_a_task_give_its_fields_on_their_own_line():
    """A: one Activity Code and two fields. B: one field, no Activity Code."""
    fields = [("A", "Trade", "ELEC"), ("A", "Area", "Zone 1"), ("B", "Trade", "CIVIL")]
    snapshot = snap(ABC, codes=[("A", "Phase", "P1")], user_fields=fields)
    first, second = details(snapshot, "A"), details(snapshot, "B")
    assert first["Activity codes"] == "Phase: P1"
    assert all(word in first["User defined fields"] for word in ("Trade", "ELEC", "Area", "Zone 1"))
    assert "P1" not in first["User defined fields"]
    assert second["Activity codes"] == "–"
    assert "CIVIL" in second["User defined fields"] and "ELEC" not in second["User defined fields"]


def test_a_site_item_finds_its_task_by_the_room_and_lot_of_user_defined_fields():
    """A1 and A2 share the room; the lot tells them apart."""
    fields = [("A1", "Room", "B2-104"), ("A2", "Room", "B2-104"), ("A1", "Trade", "CSA"), ("A2", "Trade", "ELEC")]
    snapshot = snap([todo("A1"), todo("A2")], user_fields=fields)
    columns = f'[p6]\nroom_code = "Room (user defined field)"\nlot_code = "{TRADE}"\n'
    assert linked(("b2-104", "elec"), snapshot, columns)[:2] == ("linked", ("A2",))


# --- Ask the schedule ----------------------------------------------------------------------------------------

# texts that repeat what the sentences below say, on tasks other than those the sentences find
ASK_FIELDS = [
    ("C1", "Phase", "Commissioning"),
    ("B2", "Trade", "Electrical"),
    ("A3", "Responsible", "Zorglub"),
    ("C2", "Remark", "Cable pulling in May"),
]
SENTENCES = [
    "commissioning en mai", "electrical or civil works", "not civil works in May", "zorglub", "phase commissioning",
    "responsible zorglub", "cable pulling", "user defined field", "remark",
]  # fmt: skip


@pytest.fixture(scope="module")
def without_and_with_fields() -> list[Snapshot]:
    return [
        snap(TASKS, wbs=NODES, codes=CODES, data_date="2026-04-01 08:00", user_fields=fields)
        for fields in ((), ASK_FIELDS)
    ]


@pytest.mark.parametrize("sentence", SENTENCES)
def test_a_sentence_finds_the_same_with_and_without_the_fields(without_and_with_fields, sentence):
    def answer(snapshot: Snapshot) -> tuple:
        nodes = tree(snapshot)
        population = query.Population(snapshot.activities, snapshot, nodes, None, query.vocabulary(snapshot, nodes))
        asked = query.propose(sentence, population.vocab, nodes)
        readings = [(slot.word, [reading.label for reading in slot.readings]) for slot in asked.slots]
        funnel = query.funnel_of(asked, query.likeliest(asked, population), population)
        return readings, funnel.rows["task_code"].tolist()

    without, with_fields = without_and_with_fields
    assert len(with_fields.code_values) == len(without.code_values) + len(ASK_FIELDS)  # the fields are read
    assert answer(with_fields) == answer(without)


def test_the_words_ask_learns_from_a_file_leave_the_fields_out(without_and_with_fields):
    without, with_fields = without_and_with_fields
    assert len(with_fields.code_values) == len(without.code_values) + len(ASK_FIELDS)
    assert query.vocabulary(with_fields).codes == query.vocabulary(without).codes
    assert terms([with_fields]) == terms([without])


# --- picked from the list or typed, and the fields too long to group by ----------------------------------------


def test_a_value_picked_from_the_list_never_keeps_a_longer_one_of_another_update():
    """ "Lot 1" is picked; the other update holds "Lot 10" only. Typed, the same text keeps what contains it."""
    other = snap(ABC, user_fields=[("A", "Lot", "Lot 10")])
    lot = "Lot (user defined field)"
    assert CodeFilter(lot, ("Lot 1",), frozenset({"Lot 1"})).tasks(other) == set()
    assert CodeFilter(lot, ("Lot 1",)).tasks(other) == {"A"}


def test_a_field_of_more_than_200_values_filters_and_does_not_group():
    """201 rooms: the field is left out of the lists that group and named; an Activity Code of 201 values is not."""
    tasks = [todo(f"T{n:03d}") for n in range(201)]
    rooms = [(task["task_code"], "Room", f"R{n:03d}") for n, task in enumerate(tasks)]
    room = "Room (user defined field)"
    assert code_types_to_group_by(snap(tasks, codes=rooms, user_fields=rooms)) == (["Room"], [room])
    assert code_types_to_group_by(snap(tasks, user_fields=rooms[:200])) == ([room], [])
