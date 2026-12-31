"""Linking the items of a Dalux export to the activities of an update (analysis/site/site_links.py).

Schedules are built in code; the expected activities are read off the codes each test writes. The rules
are the maintainer's (2026-12-21, docs/adr/0036): room and lot are P6 activity codes, the lots sit at
different levels in the two tools, and nothing is linked by likeness.
"""

import pandas as pd
import pytest
from xerkit import done, snap, todo
from xlsxkit import xlsx_bytes

from xerscope.analysis.site.site_links import site_links
from xerscope.cli import main
from xerscope.dalux import DaluxError, loads_columns

pytestmark = pytest.mark.oracle("property")

TITLES = '[columns]\nroom = "Pièces"\nsubject = "Sujet"\nstatus = "Statut"\nlot = "Flux de travail"\n'
P6 = '[p6]\nroom_code = "Room"\nlot_code = "Trade"\n'
LOTS = '[lots]\n"Peinture" = ["CSA"]\n"Cloisons" = ["CSA"]\n"Technique" = ["ELEC", "MECH"]\n'
# B2-104 holds two CSA activities and one ELEC; B2-105 one CSA; the lot of B2-106 is on nothing
CODES = [
    ("A1200", "Room", "B2/B2-104"),
    ("A1210", "Room", "B2/B2-104"),
    ("A1300", "Room", "B2/B2-104"),
    ("A1400", "Room", "B2/B2-105"),
    ("A1500", "Room", "B2/B2-106"),
    ("A1200", "Trade", "CSA"),
    ("A1210", "Trade", "CSA"),
    ("A1300", "Trade", "ELEC"),
    ("A1400", "Trade", "CSA"),
    ("A1500", "Trade", "MECH"),
]
TASKS = [done("A1200"), todo("A1210"), todo("A1300"), todo("A1400"), todo("A1500")]


def links(text=P6 + LOTS):
    return loads_columns(TITLES + text).links


def items(*pairs):
    """Items of these (room, lot), numbered from row 2."""
    rows = [{"row": i, "number": f"T{i}", "room": room, "lot": lot} for i, (room, lot) in enumerate(pairs, start=2)]
    return pd.DataFrame(rows, columns=["row", "number", "room", "lot"])


def linked(pair, snapshot=None, text=P6 + LOTS):
    """(link, activities, reason) of one item."""
    found = site_links(snapshot or snap(TASKS, codes=CODES), items(pair), links(text))
    row = found.rows.iloc[0]
    return row["link"], row["activities"], row["reason"]


@pytest.mark.parametrize(
    "pair, expected",
    [
        (("B2-105", "Peinture"), ("linked", ("A1400",), "")),
        (("B2-105", "Cloisons"), ("linked", ("A1400",), "")),  # two workflows, one lot
        (("B2-104", "Peinture"), ("to confirm", ("A1200", "A1210"), "2 activities")),
        (("B2-104", "Technique"), ("linked", ("A1300",), "")),  # one workflow, two lots, one of them here
        (("B2-104", "ELEC"), ("linked", ("A1300",), "")),  # no line in the table: the same name
        (
            ("B2-104", ""),
            ("to confirm", ("A1200", "A1210", "A1300"), "3 activities, by the room alone"),
        ),
        (("B2-105", ""), ("linked", ("A1400",), "by the room alone")),
        (("B2-106", "Peinture"), ("not linked", (), "no activity of this lot in the room")),
        (("B2-104", "Sécurité"), ("not linked", (), "lot matches no P6 value")),
        (("B2-999", "Peinture"), ("not linked", (), "room matches no P6 value")),
        (("", "Peinture"), ("not linked", (), "no room")),
    ],
)
def test_the_activities_of_a_room_and_a_lot(pair, expected):
    assert linked(pair) == expected


NO_LOT_CODE = '[p6]\nroom_code = "Room"\n'
UNREAD_LOTS = "no activity code for the lots ([p6] lot_code): items are found by their room alone"


@pytest.mark.parametrize(
    "lot, text, room, reason, is_said",
    [
        ("Peinture", P6 + LOTS, "B2-105", "", False),
        ("Peinture", NO_LOT_CODE, "B2-105", "by the room alone", True),
        ("Peinture", NO_LOT_CODE, "B2-104", "3 activities, by the room alone", True),
        ("", P6, "B2-105", "by the room alone", False),
        ("", P6, "B2-104", "3 activities, by the room alone", False),
        ("", NO_LOT_CODE, "B2-105", "by the room alone", False),
    ],
)
def test_a_link_made_by_the_room_alone_says_so(lot, text, room, reason, is_said):
    """ADR-0036: an item without a lot is read by its room alone and says so; a lot that is not read too."""
    found = site_links(snap(TASKS, codes=CODES), items((room, lot)), links(text))
    assert found.rows.loc[0, "reason"] == reason
    assert found.warnings == ([UNREAD_LOTS] if is_said else [])


def test_a_name_one_letter_away_is_never_linked():
    assert linked(("B2-105", "CEA"))[0] == "not linked"  # CEA is not CSA
    assert linked(("B2-107", "CSA"))[0] == "not linked"


def test_case_accents_and_spaces_do_not_matter():
    codes = [("A1400", "Room", "Hôpital  Est"), ("A1400", "Trade", "Électricité")]
    snapshot = snap([todo("A1400")], codes=codes)
    assert linked((" HOPITAL est", "electricite"), snapshot, P6)[:2] == ("linked", ("A1400",))


def test_punctuation_does():  # level -1 is not level 1
    codes = [("A1", "Room", "-1.04"), ("A2", "Room", "1.04")]
    snapshot = snap([todo("A1"), todo("A2")], codes=codes)
    text = '[p6]\nroom_code = "Room"\n'
    assert linked(("-1.04", ""), snapshot, text)[1] == ("A1",)
    assert linked(("1.04", ""), snapshot, text)[1] == ("A2",)


def test_a_parent_value_stands_for_its_children():
    codes = [("A1", "Room", "R1"), ("A1", "Trade", "CSA/Civil/Walls"), ("A2", "Room", "R1"), ("A2", "Trade", "ELEC")]
    snapshot = snap([todo("A1"), todo("A2")], codes=codes)
    assert linked(("R1", "Peinture"), snapshot)[:2] == ("linked", ("A1",))
    assert linked(("R1", "Walls"), snapshot)[:2] == ("linked", ("A1",))


def test_values_that_loop_in_the_file_end():
    snapshot = snap([todo("A1")], codes=[("A1", "Room", "B2/B2-104")])
    values = snapshot.code_values
    ids = dict(zip(values["value"], values["code_id"], strict=True))
    values.loc[values["value"] == "B2", "parent_id"] = ids["B2-104"]
    assert linked(("B2", ""), snapshot, '[p6]\nroom_code = "Room"\n')[1] == ("A1",)


def test_a_child_value_does_not_reach_its_parent():
    codes = [("A1", "Room", "B2"), ("A2", "Room", "B2/B2-104")]
    snapshot = snap([todo("A1"), todo("A2")], codes=codes)
    assert linked(("B2-104", ""), snapshot, '[p6]\nroom_code = "Room"\n')[1] == ("A2",)


def test_a_room_of_another_name_goes_through_the_table():
    text = P6 + LOTS + '[rooms]\n"Local 105" = ["B2-105"]\n'
    assert linked(("local 105", "Peinture"), text=text)[:2] == ("linked", ("A1400",))


def test_the_description_of_a_value_is_read_after_the_value_itself():
    # xerkit describes the value "B2-105" of "Room" as "Room B2/B2-105"
    assert linked(("room b2/B2-105", "Peinture"))[:2] == ("linked", ("A1400",))


SHARED = "several rooms have this name"
ROOM_ONLY = '[p6]\nroom_code = "Room"\n'


def two_offices(*tasks, milestones=()):
    """Rooms 101 and 102, both described "Bureau"; ``tasks`` are (Activity ID, room)."""
    rows = [todo(code, **({"task_type": "TT_FinMile"} if code in milestones else {})) for code, _room in tasks]
    snapshot = snap(rows, codes=[(code, "Room", room) for code, room in tasks])
    values = snapshot.code_values
    values.loc[values["value"].isin(["101", "102"]), "name"] = "Bureau"
    return snapshot


def test_two_rooms_of_one_name_with_a_task_in_one_only_are_to_confirm():
    # 102 is a room of the file with no candidate: it holds a milestone alone
    snapshot = two_offices(("A1", "101"), ("M1", "102"), milestones={"M1"})
    assert linked(("Bureau", ""), snapshot, ROOM_ONLY) == ("to confirm", ("A1",), f"{SHARED}, by the room alone")


def test_one_name_under_two_buildings_is_two_rooms():
    snapshot = snap([todo("A1"), todo("A2")], codes=[("A1", "Room", "BldgA/104"), ("A2", "Room", "BldgB/105")])
    assert linked(("104", ""), snapshot, ROOM_ONLY)[0] == "linked"  # one 104 only
    both = snap(
        [todo("A1"), todo("M1", task_type="TT_FinMile")],
        codes=[("A1", "Room", "BldgA/104"), ("M1", "Room", "BldgB/104")],
    )
    assert linked(("104", ""), both, ROOM_ONLY)[0] == "to confirm"


def test_a_line_of_the_table_that_names_the_rooms_settles_them():
    snapshot = two_offices(("A1", "101"), ("A2", "102"), ("A3", "103"))
    text = ROOM_ONLY + '[rooms]\n"Bureau" = ["101", "103"]\n'
    assert linked(("Bureau", ""), snapshot, text)[2] == "2 activities, by the room alone"
    other = ROOM_ONLY + '[rooms]\n"Accueil" = ["101"]\n'
    assert linked(("Bureau", ""), snapshot, other)[2] == "2 activities, by the room alone"
    assert linked(("Accueil", ""), snapshot, other)[0] == "linked"


def test_a_value_and_its_child_of_one_name_are_one_room():
    snapshot = snap([todo("A1")], codes=[("A1", "Room", "B2/B2")])
    assert linked(("B2", ""), snapshot, ROOM_ONLY)[0] == "linked"


def test_a_line_of_the_table_replaces_the_same_name():
    text = P6 + '[lots]\n"ELEC" = ["CSA"]\n'
    assert linked(("B2-104", "ELEC"), text=text)[1] == ("A1200", "A1210")  # and not A1300, coded ELEC


def test_milestones_and_level_of_effort_are_no_candidate():
    tasks = [todo("A1"), todo("M1", task_type="TT_FinMile"), todo("L1", task_type="TT_LOE")]
    snapshot = snap(tasks, codes=[(code, "Room", "R1") for code in ("A1", "M1", "L1")])
    assert linked(("R1", ""), snapshot, '[p6]\nroom_code = "Room"\n')[1] == ("A1",)


def test_a_finished_activity_is_a_candidate():
    snapshot = snap([done("A1")], codes=[("A1", "Room", "R1")])
    assert linked(("R1", ""), snapshot, '[p6]\nroom_code = "Room"\n')[0] == "linked"


def test_every_item_keeps_its_row_in_its_order():
    pairs = [("B2-105", "Peinture"), ("", ""), ("B2-105", "Peinture"), ("B2-104", "Peinture")]
    rows = site_links(snap(TASKS, codes=CODES), items(*pairs), links()).rows
    assert rows["row"].tolist() == [2, 3, 4, 5]
    assert rows["link"].tolist() == ["linked", "not linked", "linked", "to confirm"]


def test_no_item_gives_an_empty_table():
    rows = site_links(snap(TASKS, codes=CODES), items(), links()).rows
    assert rows.empty and "activities" in rows


@pytest.mark.parametrize("text", ["", '[p6]\nlot_code = "Trade"\n'])
def test_the_room_code_must_be_named(text):
    with pytest.raises(ValueError, match="room_code"):
        site_links(snap(TASKS, codes=CODES), items(), links(text))


def test_an_activity_code_the_update_does_not_have_is_refused_by_name():
    with pytest.raises(ValueError, match=r"'Zone'.*'Room'.*'Trade'"):
        site_links(snap(TASKS, codes=CODES), items(), links('[p6]\nroom_code = "Zone"\n'))


def test_a_table_line_to_no_value_is_said():
    text = P6 + '[lots]\n"Peinture" = ["CSA", "CSB"]\n'
    found = site_links(snap(TASKS, codes=CODES), items(("B2-105", "Peinture")), links(text))
    assert found.rows["link"].tolist() == ["linked"]
    assert len(found.warnings) == 1 and "CSB" in found.warnings[0] and "Peinture" in found.warnings[0]


@pytest.mark.parametrize(
    "text, message",
    [
        ("[p6]\nroom_code = 3\n", "room_code"),
        ('[p6]\nroom = "Room"\n', "room"),
        ('[lots]\n"Peinture" = "CSA"\n', "Peinture"),
        ('[lots]\n"Peinture" = []\n', "Peinture"),
        ('[lots]\n"Peinture" = ["CSA"]\n"PEINTURE" = ["ELEC"]\n', "PEINTURE"),
        (P6 + '[lots]\n"Métal" = ["CSA"]\n"Metal" = ["ELEC"]\n', "Metal"),
        ('[p6]\nroom_code = "Room"\n[lots]\n"Peinture" = ["CSA"]\n', "lot_code"),
    ],
)
def test_a_wrong_link_table_is_refused_by_name(text, message):
    with pytest.raises(DaluxError, match=message):
        links(text)


def test_the_command_counts_the_links_and_writes_them(tmp_path, capsys):
    from xerkit import xer_text

    export, update = tmp_path / "2026-10-19.xlsx", tmp_path / "update.xer"
    mapping, out = tmp_path / "mine.toml", tmp_path / "links.csv"
    rows = [
        ["Pièces", "Sujet", "Statut", "Flux de travail"],
        ["B2-105", "Secret", "Ouvert", "Peinture"],
        ["B2-104", "Secret", "Ouvert", "Peinture"],
        ["B2-104", "Secret", "Ouvert", "Sécurité"],
    ]
    export.write_bytes(xlsx_bytes(rows))
    update.write_text(xer_text(TASKS, codes=CODES), encoding="utf-8")
    mapping.write_text(TITLES + P6 + LOTS, encoding="utf-8")
    command = ["dalux", str(export), "--columns", str(mapping), "--xer", str(update), "--out", str(out)]
    assert main(command) == 0
    printed = capsys.readouterr().out
    assert "1 linked, 1 to confirm, 1 not linked" in printed and "Sécurité" in printed
    written = out.read_text(encoding="utf-8-sig")
    assert "A1200" in written and "A1210" in written and "Secret" not in written + printed


def test_the_command_writes_no_links_without_an_update(tmp_path, capsys):
    export = tmp_path / "2026-10-19.xlsx"
    export.write_bytes(xlsx_bytes([["Pièces", "Sujet", "Statut"], ["R1", "x", "y"]]))
    with pytest.raises(SystemExit) as stop:
        main(["dalux", str(export), "--out", str(tmp_path / "links.csv")])
    assert stop.value.code == 2 and "--xer" in capsys.readouterr().err
