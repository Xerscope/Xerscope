"""Reading a Dalux list export (dalux/): the columns by title, the statuses, the dates, the refusals.

Expected values are read off the rows each test writes. The rules are those of docs/adr/0035: a column
is found by its title, nothing unknown is guessed, and what is left out is said.
"""

import datetime as dt
import io
import unicodedata
import zipfile
from xml.etree import ElementTree

import pandas as pd
import pytest
from xlsxkit import MAIN, xlsx_bytes

from xerscope.cli import main
from xerscope.dalux import DaluxError, archive, load_columns, loads_columns, read_dalux_export, reader, template_text

pytestmark = pytest.mark.oracle("property")

COLUMNS = """
[columns]
room = "Pièces"
subject = "Sujet"
description = "Description"
lot = "Flux de travail"
number = "Numéro"
status = "Statut"
created = "Créé le"

[status]
open = ["Ouvert", "En cours"]
closed = ["Fermé"]

[dates]
formats = ["%d/%m/%Y %H:%M", "%d/%m/%Y"]
"""
HEADER = ["Numéro", "Sujet", "Description", "Pièces", "Flux de travail", "Statut", "Créé le"]
LEAK = ["T1", "Fuite", "Sous évier", "B2-104", "Peinture", "Ouvert", "05/10/2026 09:30"]
CRACK = ["T2", "Fissure", None, "B2-105", "Cloisons", "Fermé", None]


@pytest.fixture
def columns():
    return loads_columns(COLUMNS)


@pytest.fixture
def read(tmp_path, columns):
    def _read(*sheets, name="2026-10-19.xlsx", mapping=columns):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(xlsx_bytes(*sheets))
        return read_dalux_export(path, mapping)

    return _read


def test_each_field_comes_from_the_column_of_its_title(read):
    export = read([HEADER, LEAK, CRACK])
    leak, crack = export.items.to_dict("records")
    assert (leak["number"], leak["subject"]) == ("T1", "Fuite")
    assert (leak["room"], leak["lot"], leak["status"]) == ("B2-104", "Peinture", "Ouvert")
    assert leak["created"] == pd.Timestamp("2026-10-05 09:30")
    assert pd.isna(crack["created"])
    assert export.items["row"].tolist() == [2, 3]  # the row numbers a reader sees in Excel
    assert export.warnings == []


def test_the_description_of_an_item_is_not_read(read, columns):
    """It can name people and nothing uses it; a column file that still maps it loads, and it is passed over."""
    export = read([HEADER, LEAK])
    assert "description" not in export.items and "Sous évier" not in export.items.astype(str).to_numpy()
    assert "description" not in columns.titles and export.warnings == []
    assert "description" not in load_columns().titles


def test_the_order_of_the_columns_changes_nothing(read):
    straight = read([HEADER, LEAK, CRACK]).items
    mirrored = read([row[::-1] for row in (HEADER, LEAK, CRACK)]).items
    pd.testing.assert_frame_equal(straight, mirrored)


def test_a_title_is_matched_whatever_its_case_and_spaces(read):
    titles = ["  numéro", "SUJET", "description", "pièces ", "Flux\u00a0de  travail", "statut", "créé le"]
    pd.testing.assert_frame_equal(read([titles, LEAK]).items, read([HEADER, LEAK]).items)


def test_a_title_with_decomposed_accents_is_the_same_title(read):  # "e" and its accent apart, as macOS writes them
    titles = [unicodedata.normalize("NFD", title) for title in HEADER]
    assert titles != HEADER
    assert read([titles, LEAK]).items["room"].tolist() == ["B2-104"]


def test_a_title_block_above_the_header_is_passed(read):
    export = read([["Liste des tâches"], [], HEADER, LEAK])
    assert export.items["row"].tolist() == [4]


def test_the_list_is_found_on_another_sheet(read):
    assert len(read([["Résumé"]], [HEADER, LEAK]).items) == 1


def test_a_column_nobody_mapped_is_not_kept(read):
    export = read([[*HEADER, "Créé par"], [*LEAK, "Jane Doe"]])
    assert "Jane Doe" not in export.items.astype(str).to_numpy()


@pytest.mark.parametrize("title", ["Pièces", "Sujet", "Statut"])
def test_a_missing_required_column_is_refused_by_name(read, title):
    position = HEADER.index(title)
    rows = [row[:position] + row[position + 1 :] for row in (HEADER, LEAK)]
    with pytest.raises(DaluxError, match=title):
        read(rows)


def test_a_missing_optional_column_is_empty_and_said(read):
    export = read([HEADER[:-1], LEAK[:-1]])
    assert export.items["created"].isna().all()
    assert len(export.warnings) == 1 and "Créé le" in export.warnings[0]


def test_a_repeated_title_is_refused(read):
    with pytest.raises(DaluxError, match="Statut"):
        read([[*HEADER, "Statut"], [*LEAK, "Fermé"]])


def test_open_closed_and_unknown_statuses(read):
    rows = [[*LEAK[:5], status, *LEAK[6:]] for status in ("Ouvert", "EN COURS", "Fermé", "Rejeté", None)]
    export = read([HEADER, *rows])
    assert export.items["is_open"].tolist() == [True, True, False, pd.NA, pd.NA]
    assert len(export.warnings) == 1
    assert "2 row(s)" in export.warnings[0] and "Rejeté" in export.warnings[0]


@pytest.mark.parametrize("total", [["Total", 1], [None, "Total : 1"], ["Total"]])
def test_a_total_row_is_left_out_and_said(read, total):
    export = read([HEADER, LEAK, total])
    assert export.items["number"].tolist() == ["T1"]
    assert len(export.warnings) == 1 and "row(s) 3" in export.warnings[0]


def test_an_item_without_a_room_is_kept(read):
    no_room = [*LEAK[:3], None, *LEAK[4:]]
    export = read([HEADER, no_room])
    assert export.items["room"].tolist() == [""] and export.warnings == []


def test_empty_rows_are_passed_in_silence(read):
    export = read([HEADER, LEAK, [], ["  "], CRACK])
    assert export.items["row"].tolist() == [2, 5] and export.warnings == []


def test_a_date_cell_and_a_whole_number(read):
    row = [104, *LEAK[1:6], dt.datetime(2026, 10, 5, 9, 30)]
    item = read([HEADER, row]).items.iloc[0]
    assert item["number"] == "104"  # a spreadsheet stores 104 as 104.0
    assert item["created"] == pd.Timestamp("2026-10-05 09:30")


def test_day_comes_before_month_as_the_format_says(read):
    item = read([HEADER, [*LEAK[:6], "03/04/2026"]]).items.iloc[0]
    assert item["created"] == pd.Timestamp("2026-04-03")


def test_an_unreadable_date_is_blank_and_said(read):
    export = read([HEADER, [*LEAK[:6], "next week"], [*CRACK[:6], "31/02/2026"]])
    assert export.items["created"].isna().all()
    assert len(export.warnings) == 1 and "2 date(s)" in export.warnings[0] and "Créé le" in export.warnings[0]


@pytest.mark.parametrize(
    "name, expected",
    [
        ("2026-10-19.xlsx", "2026-10-19"),
        ("taches_2026-10-19.xlsx", "2026-10-19"),
        ("2026-10-19/taches.xlsx", "2026-10-19"),
        ("2026-10-12/taches_2026-10-19.xlsx", "2026-10-19"),  # the file's own name first
    ],
)
def test_the_export_date_comes_from_the_name(read, name, expected):
    assert read([HEADER, LEAK], name=name).export_date == pd.Timestamp(expected)


@pytest.mark.parametrize("name", ["taches.xlsx", "2026-02-30.xlsx", "12026-10-19.xlsx", "2026-10-191.xlsx"])
def test_no_date_in_the_name_is_said(read, name):
    export = read([HEADER, LEAK], name=name)
    assert export.export_date is None
    assert any("YYYY-MM-DD" in warning for warning in export.warnings)


def test_a_list_without_a_row_is_an_empty_table(read):
    items = read([HEADER]).items
    assert items.empty and list(items.columns) == list(read([HEADER, LEAK]).items.columns)


@pytest.mark.parametrize("data", [b"", b"not a workbook", b"PK\x03\x04 cut short", xlsx_bytes([HEADER, LEAK])[:-200]])
def test_a_file_that_is_no_workbook_is_refused(tmp_path, columns, data):
    path = tmp_path / "2026-10-19.xlsx"
    path.write_bytes(data)
    with pytest.raises(DaluxError, match=r"2026-10-19\.xlsx"):
        read_dalux_export(path, columns)


def test_the_contents_of_a_file_read_as_the_file(tmp_path, columns):
    data = xlsx_bytes([HEADER, LEAK, CRACK])
    (tmp_path / "2026-10-19.xlsx").write_bytes(data)
    from_disk = read_dalux_export(tmp_path / "2026-10-19.xlsx", columns)
    from_memory = read_dalux_export(data, columns, "2026-10-19.xlsx")
    pd.testing.assert_frame_equal(from_memory.items, from_disk.items)
    assert (from_memory.source, from_memory.export_date) == (from_disk.source, from_disk.export_date)


def test_an_entry_that_fails_its_checksum_is_refused(tmp_path, columns):
    padding = b"a padding entry stored as it is"
    info = zipfile.ZipInfo("xl/padding.bin")  # a ZipInfo is stored, not deflated: its bytes can be found
    data = xlsx_bytes([HEADER, LEAK], extra={info: padding})
    assert data.count(padding) == 1
    path = tmp_path / "2026-10-19.xlsx"
    path.write_bytes(data.replace(padding, padding.upper()))
    with pytest.raises(DaluxError, match="damaged"):
        read_dalux_export(path, columns)


def _zip_of(part: bytes, method: int = zipfile.ZIP_STORED) -> bytearray:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", method) as archive_file:
        archive_file.writestr("xl/workbook.xml", part)
    return bytearray(file.getvalue())


@pytest.mark.oracle("property")
@pytest.mark.parametrize("method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_damaged_part_is_refused_whatever_its_compression(method, columns):
    """Each compression has its own error when its bytes are damaged (zlib.error, OSError, LZMAError): the
    reader of the page is told of an unreadable file, never shown a traceback."""
    data = _zip_of(b"<a>" + b"hello world " * 500 + b"</a>", method)
    first = 30 + len("xl/workbook.xml")  # the local header of the entry, then its name
    for index in range(first + 12, first + 40):
        data[index] ^= 0xFF
    with pytest.raises(DaluxError, match="not a readable XLSX file"):
        read_dalux_export(bytes(data), columns, "x.xlsx")


@pytest.mark.oracle("property")
@pytest.mark.parametrize("encoding", ["foo", "gb2312"])
def test_a_part_in_an_encoding_nobody_reads_is_refused(encoding, columns):
    part = f'<?xml version="1.0" encoding="{encoding}"?><a/>'.encode()
    with pytest.raises(DaluxError, match="not a readable XLSX file"):
        read_dalux_export(bytes(_zip_of(part)), columns, "x.xlsx")


def test_an_archive_that_unpacks_past_the_bound_is_refused(tmp_path, columns, monkeypatch):
    path = tmp_path / "2026-10-19.xlsx"
    path.write_bytes(xlsx_bytes([HEADER, LEAK], extra={"xl/padding.bin": b"0" * 100_000}))
    monkeypatch.setattr(archive, "MAX_UNPACKED_BYTES", 100_000)
    with pytest.raises(DaluxError, match="unpacks"):
        read_dalux_export(path, columns)


def test_a_sheet_past_the_cell_bound_is_refused(read, monkeypatch):
    monkeypatch.setattr(archive, "MAX_CELLS", 13)  # two rows of seven titles are 14 cells
    with pytest.raises(DaluxError, match="cells"):
        read([HEADER, LEAK])


def hostile_workbook(rows, shared_texts="", sheets=1):
    """The contents of a workbook whose sheets hold ``rows``, XML written by hand."""
    blank = [[["x"]]] * sheets
    source = zipfile.ZipFile(io.BytesIO(xlsx_bytes(*blank)))
    changed = io.BytesIO()
    with zipfile.ZipFile(changed, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            is_sheet = "worksheets/" in name and not name.endswith(".rels")
            text = f'<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData></worksheet>'
            target.writestr(name, text if is_sheet else source.read(name))
        if shared_texts:
            target.writestr("xl/sharedStrings.xml", f'<sst xmlns="{MAIN}">{shared_texts}</sst>')
    return changed.getvalue()


TWO_FAR_CELLS = '<row r="1"><c r="A1"><v>1</v></c></row><row r="50000"><c r="CV50000"><v>1</v></c></row>'


@pytest.mark.parametrize(
    "contents, message",
    [
        (hostile_workbook(TWO_FAR_CELLS.replace("50000", "950000")), "cells"),  # 95 million, 1 kB of file
        (hostile_workbook(TWO_FAR_CELLS, sheets=2), "cells"),  # each sheet is at the bound, both are past it
        (hostile_workbook('<row r="5000000"/><row><c/><c><v>1</v></c></row>'), "cells"),  # no reference
        (hostile_workbook('<row r="1"><c r="A99999999"/></row>'), "A99999999"),
        (hostile_workbook('<row r="x"/>'), "row 'x'"),
        (
            hostile_workbook('<c t="s"><v>0</v></c>' * 3000, f"<si><t>{'a' * 100_000}</t></si>"),
            "characters",
        ),  # one text of 100 kB shown by 3,000 cells: 300 MB
        (hostile_workbook('<c t="s"><v>-1</v></c>'), "shared text"),
    ],
    ids=["far-corner", "two-sheets", "no-reference", "long-reference", "bad-row", "shared-text", "bad-index"],
)
def test_a_small_file_that_asks_for_gigabytes_is_refused_before_it_is_opened(contents, message, columns, monkeypatch):
    monkeypatch.setattr(reader, "CalamineWorkbook", None)  # opening it would fail with another error
    with pytest.raises(DaluxError, match=message):
        read_dalux_export(contents, columns, "2026-10-19.xlsx")


def one_text_cell(kind: str, text: str) -> bytes:
    """A workbook of one cell holding ``text`` itself, not an index into the shared texts."""
    value = f"<is><t>{text}</t></is>" if kind == "inlineStr" else f"<v>{text}</v>"
    attribute = f' t="{kind}"' if kind else ""
    return hostile_workbook(f'<row r="1"><c r="A1"{attribute}>{value}</c></row>')


@pytest.mark.parametrize("kind", ["inlineStr", "str", "d", ""], ids=["inline", "formula", "date", "no-type"])
def test_text_written_in_a_cell_counts_against_the_character_bound(kind, columns, monkeypatch):
    """ADR-0035, Bounds: at the bound the file is read, one past it is refused before it is opened."""
    monkeypatch.setattr(archive, "MAX_TEXT_CHARS", 1_000)
    with pytest.raises(DaluxError, match="no row has"):
        read_dalux_export(one_text_cell(kind, "a" * 1_000), columns, "2026-10-19.xlsx")
    monkeypatch.setattr(reader, "CalamineWorkbook", None)
    with pytest.raises(DaluxError, match="more than 1,000 characters"):
        read_dalux_export(one_text_cell(kind, "a" * 1_001), columns, "2026-10-19.xlsx")


def indented_workbook() -> bytes:
    """One cell that shows a shared text and one that holds a number, indented as a pretty printer writes XML:
    3,000 blanks or more between elements, 3 characters in values ("0", "ab" for the shared text, "7")."""
    gap = "\n" + " " * 500
    cells = f'<c r="A1" t="s">{gap}<v>0</v>{gap}</c>{gap}<c r="B1">{gap}<v>7</v>{gap}</c>'
    return hostile_workbook(f'{gap}<row r="1">{gap}{cells}{gap}</row>{gap}', f"<si>{gap}<t>ab</t>{gap}</si>")


def test_the_indentation_between_elements_is_not_counted(columns, monkeypatch):
    """ADR-0035, Bounds: the blanks between two elements are no text of a cell; the workbook is read."""
    monkeypatch.setattr(archive, "MAX_TEXT_CHARS", 10)
    with pytest.raises(DaluxError, match="no row has"):
        read_dalux_export(indented_workbook(), columns, "2026-10-19.xlsx")


@pytest.mark.parametrize(
    "contents",
    [one_text_cell("inlineStr", " " * 1_001), hostile_workbook("", f"<si><t>{' ' * 1_001}</t></si>")],
    ids=["inline", "shared"],
)
def test_a_text_made_of_blanks_counts_against_the_character_bound(contents, columns, monkeypatch):
    """ADR-0035, Bounds: blanks inside a value are text the reader keeps."""
    monkeypatch.setattr(archive, "MAX_TEXT_CHARS", 1_000)
    with pytest.raises(DaluxError, match="more than 1,000 characters"):
        read_dalux_export(contents, columns, "2026-10-19.xlsx")


def named_twice(contents: bytes) -> bytes:
    """``contents`` with its first sheet part listed under a second name."""
    source = zipfile.ZipFile(io.BytesIO(contents))
    changed = io.BytesIO()
    with zipfile.ZipFile(changed, "w") as target:
        for name in source.namelist():
            text = source.read(name)
            if name == "xl/workbook.xml":
                text = text.replace(b"</sheets>", b'<sheet name="Again" sheetId="9" r:id="rId1"/></sheets>')
            target.writestr(name, text)
    return changed.getvalue()


@pytest.mark.parametrize("bound, value, message", [("MAX_CELLS", 20, "cells"), ("MAX_TEXT_CHARS", 250, "characters")])
def test_a_sheet_part_under_two_names_counts_each_time_it_is_read(bound, value, message, columns, monkeypatch):
    """CWE-770: the reader converts every name; 14 cells or 140 characters under two names pass the bound once."""
    contents = xlsx_bytes([["a" * 10] * 7] * 2)  # no list: both names are read
    monkeypatch.setattr(archive, bound, value)
    with pytest.raises(DaluxError, match="no row has"):
        read_dalux_export(contents, columns, "2026-10-19.xlsx")
    with pytest.raises(DaluxError, match=message):
        read_dalux_export(named_twice(contents), columns, "2026-10-19.xlsx")


def test_the_sheets_after_the_list_are_not_read(columns, monkeypatch):
    monkeypatch.setattr(archive, "MAX_CELLS", 14)
    assert len(read_dalux_export(named_twice(xlsx_bytes([HEADER, LEAK])), columns, "2026-10-19.xlsx").items) == 1


def test_a_workbook_with_a_doctype_is_refused(columns):
    source = zipfile.ZipFile(io.BytesIO(xlsx_bytes([HEADER, LEAK])))
    changed = io.BytesIO()
    with zipfile.ZipFile(changed, "w") as target:
        for name in source.namelist():
            text = source.read(name).decode()
            target.writestr(name, '<!DOCTYPE x [<!ENTITY a "b">]>' + text if "sheet1" in name else text)
    with pytest.raises(DaluxError, match="DOCTYPE"):
        read_dalux_export(changed.getvalue(), columns, "2026-10-19.xlsx")


def test_the_column_file_bounds_its_date_formats():
    """Each date is tried against each format: 2,000 formats took 30 s for 100 dates."""
    many = ", ".join(f'"%Y-%m-%d {number}"' for number in range(21))
    for formats, message in ((many, "20 at most"), (f'"{"%Y" + "x" * 99}"', "100 characters"), ('"%d%d"', "%d%d"),
                             ('"%Q"', "%Q")):  # fmt: skip
        text = COLUMNS.replace('"%d/%m/%Y %H:%M", "%d/%m/%Y"', formats)
        with pytest.raises(DaluxError, match=message):
            loads_columns(text)


def test_a_column_file_nested_too_deep_is_refused():
    with pytest.raises(DaluxError, match="nested"):
        loads_columns("a = " + "[" * 100_000)


@pytest.mark.parametrize(
    "old, new, message",
    [
        ('room = "Pièces"\n', "", "room"),
        ('room = "Pièces"', "room = 3", "room"),
        ('room = "Pièces"', 'room = " "', "room"),
        ('room = "Pièces"', 'room = "Sujet"', "Sujet"),
        ('room = "Pièces"', 'room = "Pièces"\nroon = "X"', "roon"),
        ('closed = ["Fermé"]', 'closed = ["fermé", "OUVERT"]', "OUVERT"),
        ('closed = ["Fermé"]', 'closed = "Fermé"', "closed"),
        ("[dates]", "[date]", "date"),
        ("[columns]", "[columns", "TOML"),
    ],
)
def test_a_wrong_column_file_is_refused_by_name(old, new, message):
    assert old in COLUMNS
    with pytest.raises(DaluxError, match=message):
        loads_columns(COLUMNS.replace(old, new), "mine.toml")


def test_the_built_in_columns_load_and_name_no_status():
    columns = load_columns()
    assert columns == loads_columns(template_text())
    assert columns.titles["room"] == "Pièces" and columns.titles["lot"] == "Flux de travail"
    assert not columns.open_statuses and not columns.closed_statuses  # Dalux's own are not known yet


def test_the_command_prints_counts_and_no_item_text(tmp_path, capsys):
    export, mapping = tmp_path / "2026-10-19.xlsx", tmp_path / "mine.toml"
    export.write_bytes(xlsx_bytes([HEADER, LEAK, CRACK]))
    mapping.write_text(COLUMNS, encoding="utf-8")
    assert main(["dalux", str(export), "--columns", str(mapping)]) == 0
    printed = capsys.readouterr().out
    assert "2026-10-19" in printed and "2 items" in printed and "1 open" in printed and "1 closed" in printed
    assert "Peinture" in printed and "Fuite" not in printed and "Sous évier" not in printed


def test_the_command_writes_the_column_file_to_edit(tmp_path, capsys):
    target = tmp_path / "mine.toml"
    assert main(["dalux", "--template", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == template_text()


def test_the_command_refuses_an_unusable_file_with_exit_2(tmp_path, capsys):
    path = tmp_path / "2026-10-19.xlsx"
    path.write_bytes(b"not a workbook")
    with pytest.raises(SystemExit) as stop:
        main(["dalux", str(path)])
    assert stop.value.code == 2 and "2026-10-19.xlsx" in capsys.readouterr().err


def elements_of(contents: bytes) -> int:
    """The XML elements of every part of a workbook."""
    source = zipfile.ZipFile(io.BytesIO(contents))
    return sum(len(list(ElementTree.fromstring(source.read(name)).iter())) for name in source.namelist())


def test_the_elements_of_every_part_count_against_one_bound(columns, monkeypatch):
    """CWE-770: each element costs a call, so the parts are counted together: at the bound read, one past refused."""
    contents = xlsx_bytes([HEADER, LEAK])
    monkeypatch.setattr(archive, "MAX_ELEMENTS", elements_of(contents))
    assert len(read_dalux_export(contents, columns, "2026-10-19.xlsx").items) == 1
    monkeypatch.setattr(archive, "MAX_ELEMENTS", elements_of(contents) - 1)
    monkeypatch.setattr(reader, "CalamineWorkbook", None)
    with pytest.raises(DaluxError, match="XML elements"):
        read_dalux_export(contents, columns, "2026-10-19.xlsx")


def test_the_elements_are_refused_before_the_part_is_read_to_its_end(columns, monkeypatch):
    """The part is not well formed past the bound: read to its end it would be passed over as a picture."""
    monkeypatch.setattr(archive, "MAX_ELEMENTS", 1_000)
    with pytest.raises(DaluxError, match="XML elements"):
        read_dalux_export(hostile_workbook("<x/>" * 1_000 + "<broken"), columns, "2026-10-19.xlsx")


@pytest.mark.parametrize(
    "second", [[HEADER, CRACK], [["Sujet", "Sujet", "Statut", "Pièces"]]], ids=["list", "title-twice"]
)
def test_a_list_on_a_second_sheet_is_said_and_not_read(second, read):
    """ADR-0035, nothing left out in silence; a title there twice on that sheet refuses nothing."""
    export = read([HEADER, LEAK], [["Résumé"]], second)
    assert export.items["number"].tolist() == ["T1"]
    assert export.warnings == ["2026-10-19.xlsx: sheet 'Sheet3' holds a list too and is not read"]


def test_a_sheet_without_the_titles_after_the_list_is_passed_in_silence(read):
    assert read([HEADER, LEAK], [["Résumé"], ["Pièces", "Total"]]).warnings == []


def test_a_search_for_a_second_list_past_the_bounds_is_said_and_refuses_nothing(columns, monkeypatch):
    monkeypatch.setattr(archive, "MAX_CELLS", 14)
    export = read_dalux_export(named_twice(xlsx_bytes([HEADER, LEAK])), columns, "2026-10-19.xlsx")
    assert len(export.items) == 1
    assert "a second list was not searched for" in " ".join(export.warnings)


@pytest.mark.parametrize("unknown, more", [(5, ""), (30, ""), (31, " and 1 more")])
def test_the_unknown_statuses_are_listed_to_be_copied_into_the_column_file(unknown, more, read):
    """columns.toml asks for every status of the export: up to 30 are named, past that their number is said."""
    statuses = [f"S{number:02}" for number in range(unknown)]
    rows = [[f"T{status}", "x", None, "R1", "", status, None] for status in statuses]
    (warning,) = [text for text in read([HEADER, *rows]).warnings if "neither open" in text]
    assert warning.endswith(f"{statuses[:30]}{more}")


def test_a_long_status_is_cut_in_the_warning(read):
    row = ["T1", "x", None, "R1", "", "s" * 5_000, None]
    (warning,) = [text for text in read([HEADER, row]).warnings if "neither open" in text]
    assert "s" * 100 in warning and "s" * 101 not in warning


@pytest.mark.parametrize("date_format", ["%d/%m", "%H:%M", "%Y", "%m/%Y"])
def test_a_date_format_without_a_full_date_is_refused(date_format):
    """strptime fills what a format lacks with 1900-01-01: the date would be a guess (ADR-0035)."""
    text = COLUMNS.replace('"%d/%m/%Y %H:%M", "%d/%m/%Y"', f'"{date_format}"')
    with pytest.raises(DaluxError, match="no full date"):
        loads_columns(text)


@pytest.mark.parametrize("date_format", ["%d/%m/%y", "%Y-%m-%d %H:%M", "%d %b %Y", "%j/%Y"])
def test_a_date_format_with_a_full_date_is_taken(date_format):
    text = COLUMNS.replace('"%d/%m/%Y %H:%M", "%d/%m/%Y"', f'"{date_format}"')
    assert loads_columns(text).date_formats == (date_format,)


def test_a_title_is_matched_without_its_accents(read):
    """ADR-0035: titles are compared without case, accents or extra spaces; the column file says the same."""
    titles = ["Numero", "Sujet", "Description", "Pieces", "Flux de travail", "Statut", "Cree le"]
    pd.testing.assert_frame_equal(read([titles, LEAK]).items, read([HEADER, LEAK]).items)
    assert "accents and extra spaces do not matter." in template_text()
