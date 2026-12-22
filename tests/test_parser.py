import pytest

from xerscope.xer import XerError, parse_bytes, parse_text

MINI = (
    "ERMHDR\t23.12\t2026-10-20\tProject\r\n"
    "%T\tPROJECT\r\n%F\tproj_id\tproj_short_name\tlast_recalc_date\r\n"
    "%R\t1\tDEMO\t2026-10-19 08:00\r\n"
    "%T\tTASK\r\n%F\ttask_id\tproj_id\ttask_code\ttask_name\ttotal_float_hr_cnt\r\n"
    "%R\t10\t1\tA100\tCoulage béton\t16\r\n"
    "%R\t11\t1\tA200\tShort row\r\n"  # trailing field dropped by the exporter
    "%E\r\n"
)


def test_tables_and_header():
    raw = parse_text(MINI, source="mini.xer")
    assert raw.version == "23.12"
    assert raw.export_date == "2026-10-20"
    assert set(raw.tables) == {"PROJECT", "TASK"}
    assert raw.table("TASK").shape == (2, 5)


def test_short_rows_are_padded_not_shifted():
    task = parse_text(MINI).table("TASK")
    assert task.loc[1, "task_name"] == "Short row"
    assert task.loc[1, "total_float_hr_cnt"] == ""


def test_cp1252_fallback():
    raw = parse_bytes(MINI.encode("cp1252"), source="ansi.xer")
    assert raw.encoding == "cp1252"
    assert raw.table("TASK").loc[0, "task_name"] == "Coulage béton"


def test_utf8_is_preferred():
    raw = parse_bytes(MINI.encode("utf-8"))
    assert raw.encoding == "utf-8-sig"
    assert raw.table("TASK").loc[0, "task_name"] == "Coulage béton"


def test_missing_table_is_empty():
    assert parse_text(MINI).table("TASKPRED").empty


def test_rejects_non_xer():
    with pytest.raises(XerError):
        parse_text("hello\nworld")


@pytest.mark.oracle("property")
def test_a_long_field_line_over_short_rows_is_refused():
    """Short rows are padded to the %F width: 400 kB of file asked for 7.5 GB. Split over tables, it is refused too."""
    fields = "\t".join(f"c{number}" for number in range(3000))
    block = f"%F\t{fields}\n" + "%R\t1\n" * 4000
    with pytest.raises(XerError, match="3000 columns"):
        parse_text("ERMHDR\t8.0\n" + "".join(f"%T\tT{number}\n{block}" for number in range(2)) + "%E\n")
    assert parse_text(f"ERMHDR\t8.0\n%T\tT0\n{block}%E\n").table("T0").shape == (4000, 3000)
