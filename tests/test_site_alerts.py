"""Alerts of the open Dalux items against one update (analysis/site/site_alerts.py).

Hand cases on schedules built in code. The rules are the maintainer's (docs/adr/0037): the creation
date and not the deadline, 14 calendar days by default, the latest update only.
"""

from pathlib import Path

import pandas as pd
import pytest
from xerkit import done, snap, todo, xer_text
from xlsxkit import xlsx_bytes

from xerscope.analysis.site.site_alerts import FINISHED, RAISED_AFTER, RAISED_BEFORE, by_activity, site_alerts
from xerscope.anonymize import Anonymizer
from xerscope.cli import main
from xerscope.config import DEFAULT_SETTINGS
from xerscope.dalux import loads_columns
from xerscope.xer import parse_text

pytestmark = pytest.mark.oracle("property")

TITLES = '[columns]\nroom = "Pièces"\nsubject = "Sujet"\nstatus = "Statut"\ncreated = "Créé le"\n'
COLUMNS = (
    TITLES
    + '[status]\nopen = ["Ouvert"]\nclosed = ["Fermé"]\n[dates]\nformats = ["%d/%m/%Y"]\n[p6]\nroom_code = "Room"\n'
)
DATA_DATE = "2026-03-02 08:00"
ON_PATH = {"driving_path_flag": "Y"}
OLD, RECENT = "2026-02-01", "2026-02-27"  # 29 and 3 days before the data date
SOME = "an alert for some of its activities only: choose the activity"
TASKS = [
    done("DONE1"),  # xerkit: finished on 2026-02-13 at 17:00
    done("DONE2", act_end_date="2026-02-20 17:00"),
    todo("PATH1", **ON_PATH),
    todo("PATH2", **ON_PATH),
    todo("OFF"),
]
ROOMS = {
    "finished": ["DONE1"],
    "all finished": ["DONE1", "DONE2"],
    "half finished": ["DONE1", "OFF"],
    "path": ["PATH1"],
    "all path": ["PATH1", "PATH2"],
    "half path": ["PATH1", "OFF"],
    "off": ["OFF"],
}


def update(tasks=TASKS, **kw):
    codes = [(code, "Room", room) for room, members in ROOMS.items() for code in members]
    known = {task["task_code"] for task in tasks}
    return snap(tasks, codes=[code for code in codes if code[0] in known], data_date=DATA_DATE, **kw)


def alerts(room, created, is_open=True, max_open_days=14, snapshot=None, export_date=None):
    items = pd.DataFrame(
        [{"row": 2, "number": "T1", "room": room, "lot": "", "is_open": is_open, "created": pd.Timestamp(created)}]
    ).astype({"is_open": "boolean"})
    return site_alerts(snapshot or update(), items, loads_columns(COLUMNS).links, max_open_days, export_date)


def judged(*args, **kw):
    row = alerts(*args, **kw).rows.iloc[0]
    return row["alert"], row["note"]


@pytest.mark.parametrize(
    "room, created, expected",
    [
        ("finished", "2026-02-10", ("DX-01", RAISED_BEFORE)),
        ("finished", "2026-02-13 18:30", ("DX-01", RAISED_BEFORE)),  # the day of the finish, after the shift
        ("finished", "2026-02-14", ("DX-01", RAISED_AFTER)),
        ("finished", None, ("DX-01", FINISHED)),
        ("all finished", "2026-02-13", ("DX-01", RAISED_BEFORE)),
        ("all finished", "2026-02-16", ("DX-01", FINISHED)),  # after one, before the other
        ("all finished", "2026-02-21", ("DX-01", RAISED_AFTER)),
        ("half finished", RECENT, ("", SOME)),
        ("path", OLD, ("DX-02", "open for 29 days on the longest path")),
        ("path", RECENT, ("", "")),
        ("path", None, ("", "no creation date")),
        ("all path", OLD, ("DX-02", "open for 29 days on the longest path")),
        ("half path", OLD, ("", SOME)),
        ("half path", RECENT, ("", "")),
        ("off", OLD, ("", "")),
        ("off", None, ("", "")),
        ("nowhere", OLD, ("", "not linked")),
    ],
)
def test_the_alert_of_an_open_item(room, created, expected):
    assert judged(room, created) == expected


@pytest.mark.parametrize(("task", "created"), [(done("A1"), "2026-02-10"), (todo("A1", **ON_PATH), OLD)])
def test_a_room_name_two_rooms_share_raises_no_alert(task, created):
    """Rooms 104 of two buildings, a task in one only: the item may be about the other (ADR-0036)."""
    codes = [("A1", "Room", "BldgA/104"), ("M1", "Room", "BldgB/104")]
    snapshot = snap([task, todo("M1", task_type="TT_FinMile")], codes=codes, data_date=DATA_DATE)
    assert judged("104", created, snapshot=snapshot) == ("", "several rooms have this name: confirm the room")


@pytest.mark.parametrize(
    "created, limit, alert",
    [
        ("2026-02-15 23:59", 14, "DX-02"),  # 15 days
        ("2026-02-16 00:00", 14, ""),  # 14 days
        ("2026-02-16 00:00", 13, "DX-02"),
        ("2026-03-02", 0, ""),
        ("2026-03-05", 0, ""),  # raised after the data date
    ],
)
def test_the_alert_is_past_the_limit_not_on_it(created, limit, alert):
    assert judged("path", created, max_open_days=limit)[0] == alert


def test_the_default_is_fourteen_days():
    assert DEFAULT_SETTINGS.site_item_max_open_days == 14


@pytest.mark.parametrize("room", ["finished", "path"])
def test_a_closed_item_raises_nothing_and_an_unknown_status_is_said(room):
    assert judged(room, OLD, is_open=False) == ("", "")
    assert judged(room, OLD, is_open=pd.NA) == ("", "unknown status")


def test_a_finished_activity_without_an_actual_finish_is_not_dated():
    assert judged("finished", OLD, snapshot=update([done("DONE1", act_end_date="")])) == ("DX-01", FINISHED)


def test_a_negative_limit_is_refused():
    with pytest.raises(ValueError, match="negative"):
        alerts("path", OLD, max_open_days=-1)


@pytest.mark.parametrize(
    "day, words", [("2026-02-26", "4 day(s) before"), ("2026-03-05", "3 day(s) after"), ("2026-03-02", None)]
)
def test_an_export_of_another_day_than_the_update_is_said(day, words):
    warnings = alerts("path", OLD, export_date=pd.Timestamp(day)).warnings
    assert [words in warning for warning in warnings] == ([True] if words else [])


def test_an_update_without_a_known_path_says_the_second_alert_is_not_read():
    loop = [("PATH1", "OFF", "FS", 0), ("OFF", "PATH1", "FS", 0)]
    found = alerts("path", OLD, snapshot=snap([todo("PATH1"), todo("OFF")], loop, codes=[("PATH1", "Room", "path")]))
    assert found.rows["alert"].tolist() == [""]
    assert len(found.warnings) == 1 and "DX-02 is not read" in found.warnings[0]


def test_an_update_without_a_data_date_says_the_second_alert_is_not_read():
    codes = [("PATH1", "Room", "path"), ("DONE1", "Room", "finished")]
    snapshot = snap([todo("PATH1", **ON_PATH), done("DONE1")], codes=codes, data_date="")
    found = alerts("path", OLD, snapshot=snapshot, export_date=pd.Timestamp("2026-03-02"))
    assert found.rows["alert"].tolist() == [""]
    assert len(found.warnings) == 1 and "DX-02 is not read" in found.warnings[0]
    assert judged("finished", OLD, snapshot=snapshot)[0] == "DX-01"


@pytest.fixture
def files(tmp_path):
    """An export of one open item in the room of A, the column file, and a folder of two updates."""
    folder = tmp_path / "updates"
    folder.mkdir()
    codes = [("A", "Room", "R1")]
    # the later update has the name that sorts first
    (folder / "z.xer").write_text(xer_text([todo("A", **ON_PATH)], codes=codes, data_date="2026-02-02 08:00"))
    (folder / "a.xer").write_text(xer_text([done("A")], codes=codes, data_date=DATA_DATE))
    export, columns = tmp_path / "2026-03-02.xlsx", tmp_path / "mine.toml"
    rows = [["Pièces", "Sujet", "Statut", "Créé le"], ["R1", "Secret", "Ouvert", "10/02/2026"]]
    export.write_bytes(xlsx_bytes(rows))
    columns.write_text(COLUMNS, encoding="utf-8")
    return folder, ["dalux", str(export), "--columns", str(columns), "--xer"]


def test_of_a_folder_only_the_latest_update_is_read(files, tmp_path, capsys):
    folder, command = files
    out = tmp_path / "alerts.csv"
    assert main([*command, str(folder), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "a.xer" in printed and "z.xer" not in printed and "latest of 2" in printed
    assert "1 DX-01" in printed and "Secret" not in printed
    written = out.read_text(encoding="utf-8-sig")
    assert "DX-01" in written and "Secret" not in written


def test_the_command_says_a_link_made_by_the_room_alone(files, capsys):
    folder, command = files
    export, columns = Path(command[1]), Path(command[3])
    columns.write_text(COLUMNS.replace("[status]", 'lot = "Lot"\n[status]'), encoding="utf-8")  # no [p6] lot_code
    rows = [["Pièces", "Sujet", "Statut", "Créé le", "Lot"], ["R1", "Secret", "Ouvert", "10/02/2026", "Peinture"]]
    export.write_bytes(xlsx_bytes(rows))
    assert main([*command, str(folder)]) == 0
    printed = capsys.readouterr()
    assert "check the actual date (by the room alone)" in printed.out
    assert "warning: no activity code for the lots" in printed.err


def test_a_folder_of_several_projects_is_said(files, capsys):
    folder, command = files
    text = (folder / "z.xer").read_text()
    (folder / "z.xer").write_text(text.replace("\tT\t", "\tOTHER\t"))
    main([*command, str(folder)])
    assert "several project codes" in capsys.readouterr().err


def test_the_limit_is_an_option_of_the_command(files, capsys):
    folder, command = files
    (folder / "a.xer").write_text(
        xer_text([todo("A", **ON_PATH)], codes=[("A", "Room", "R1")], data_date=DATA_DATE)  # 20 days after the item
    )
    main([*command, str(folder)])
    assert "1 DX-02" in capsys.readouterr().out
    main([*command, str(folder), "--max-open-days", "20"])
    assert "0 DX-02" in capsys.readouterr().out


def test_a_folder_whose_latest_update_is_not_known_is_refused(files, capsys):
    folder, command = files
    (folder / "b.xer").write_text(xer_text([todo("A")], codes=[("A", "Room", "R1")], data_date=""))
    with pytest.raises(SystemExit) as stop:
        main([*command, str(folder)])
    assert stop.value.code == 2 and "b.xer" in capsys.readouterr().err


def test_one_file_without_a_data_date_is_read(files, capsys):
    folder, command = files
    alone = folder / "a.xer"
    alone.write_text(xer_text([done("A")], codes=[("A", "Room", "R1")], data_date=""))
    assert main([*command, str(alone)]) == 0
    assert "1 DX-01" in capsys.readouterr().out


def test_one_row_per_item_and_candidate_with_its_name():
    snapshot = update()
    rows = pd.concat([alerts("all path", OLD).rows, alerts("nowhere", OLD).rows], ignore_index=True)
    listed = by_activity(rows, snapshot)
    assert listed[["room", "task_code", "task_name"]].to_numpy().tolist() == [
        ["all path", "PATH1", "PATH1"],
        ["all path", "PATH2", "PATH2"],
        ["nowhere", "", ""],
    ]
    assert "activities" not in listed and by_activity(rows.head(0), snapshot).empty


def test_the_anonymised_csv_keeps_the_verdict_and_no_word_of_the_export():
    raw = parse_text(xer_text(TASKS, codes=[("DONE1", "Room", "finished")], data_date=DATA_DATE), source="test.xer")
    anonymous = Anonymizer.from_raws([raw])
    out = anonymous.frame(by_activity(alerts("finished", OLD).rows, update()))
    row = out.iloc[0]
    assert (row["alert"], row["link"], row["note"]) == ("DX-01", "linked", RAISED_BEFORE)
    assert (row["room"], row["number"]) == ("", "")
    assert row["task_code"] not in ("", "DONE1")


def test_what_was_repaired_in_the_latest_update_is_said(files, capsys):
    folder, command = files
    (folder / "a.xer").write_text(
        xer_text([todo("A", remain_drtn_hr_cnt="2000000000")], codes=[("A", "Room", "R1")], data_date=DATA_DATE)
    )
    main([*command, str(folder)])
    assert "warning: a.xer: " in capsys.readouterr().err


LOOP = [("PATH1", "OFF", "FS", 0), ("OFF", "PATH1", "FS", 0)]
LOOPED = [("PATH1", "Room", "path"), ("OFF", "Room", "path"), ("DONE1", "Room", "half")]
LOOPED += [("OFF", "Room", "half")]


@pytest.mark.parametrize(
    "room, created, expected",
    [
        ("path", OLD, ("", "no longest path")),
        ("path", None, ("", "no longest path")),
        ("path", RECENT, ("", "")),  # 3 days: no path would raise DX-02
        ("half", OLD, ("", SOME)),
    ],
)
def test_without_a_longest_path_an_item_it_could_raise_is_not_judged(room, created, expected):
    """ADR-0037 and ``SiteAlerts``: an empty note means judged without alert."""
    tasks = [todo("PATH1"), todo("OFF"), done("DONE1")]
    snapshot = snap(tasks, LOOP, codes=LOOPED, data_date=DATA_DATE)
    assert judged(room, created, snapshot=snapshot) == expected


@pytest.mark.parametrize(
    "room, expected", [("path", ("", "no status date")), ("off", ("", "")), ("half path", ("", "no status date"))]
)
def test_without_a_status_date_an_item_on_the_path_is_not_judged(room, expected):
    codes = [("PATH1", "Room", "path"), ("OFF", "Room", "off"), ("PATH1", "Room", "half path")]
    codes += [("OFF", "Room", "half path")]
    snapshot = snap([todo("PATH1", **ON_PATH), todo("OFF")], codes=codes, data_date="")
    assert judged(room, OLD, snapshot=snapshot) == expected
