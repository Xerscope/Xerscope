"""The text user defined fields in every list that offers the Activity Codes: the pages and the command line.

Each page is read on files that hold fields and no Activity Code. The figures are those that the test of the same page
works out by hand with an Activity Code of the same values (the module each schedule is taken from).
"""

import pytest
from test_app import _gantt_data, _ok, _run
from test_delay_by_code import PARALLEL_LATER, PARALLEL_LINKS, PARALLEL_PLAN, TWO_WEEKS_LATER
from test_earned_schedule import planned, progressed
from test_evm_code_filter import DISCIPLINE, PLAN, WEEK_1, WEEK_2
from test_pace_by_part import NO_CODE, PLAN_DATE, STATUS_DATE, _page, _parts, every_task, three_parts, trade_codes
from test_ppc_page_code_filter import DD0, DD1, DONE, counts_line, plan
from test_site_alerts import COLUMNS
from test_site_items_page import checked, upload
from test_variance_by_group import _shown as earned_value_page
from test_variance_by_group import _variances
from xerkit import todo, xer_text

from xerscope.cli import main

pytestmark = pytest.mark.oracle("property")

TRADE = "Trade (user defined field)"
DISCIPLINE_FIELD = "Discipline (user defined field)"


def write(folder, name: str, tasks, links=(), **file_parts) -> None:
    (folder / f"{name}.xer").write_text(xer_text(tasks, links, **file_parts), encoding="utf-8")


@pytest.fixture
def two_updates(tmp_path):
    """M (CIV) and E (ELEC), both late by themselves; Z has no trade: the parallel delays of test_delay_by_code."""
    fields = [("M", "Trade", "CIV"), ("E", "Trade", "ELEC")]
    write(tmp_path, "a", PARALLEL_PLAN, PARALLEL_LINKS, user_fields=fields)
    write(tmp_path, "b", PARALLEL_LATER, PARALLEL_LINKS, user_fields=fields, data_date=TWO_WEEKS_LATER)
    return tmp_path


def task_code_box(at):
    return next(box for box in at.selectbox if box.label.startswith("Task code"))


def says_user_defined_fields(box) -> bool:
    return "user defined field" in f"{box.label} {box.help}".lower()


def pick(at, key_prefix: str, code_type: str, *picks: str) -> None:
    task_code_box(at).set_value(code_type).run()
    at.multiselect(key=f"{key_prefix}_code_values:{code_type}").set_value(list(picks)).run()
    _ok(at)


def test_the_gantt_filters_on_a_field(two_updates, monkeypatch):
    at = _run(two_updates, monkeypatch)
    at.switch_page("views/gantt.py").run()
    _ok(at)
    assert task_code_box(at).options == [TRADE]
    pick(at, "gantt", TRADE, "ELEC")
    assert at.multiselect(key=f"gantt_code_values:{TRADE}").options == ["CIV", "ELEC"]
    assert {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"} == {"E"}


def test_the_gantt_lists_the_fields_after_the_activity_codes(tmp_path, monkeypatch):
    tasks = [todo("A"), todo("B")]
    write(tmp_path, "a", tasks, codes=[("A", "Trade", "CIV")], user_fields=[("B", "Trade", "CIV")])
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/gantt.py").run()
    assert task_code_box(at).options == ["Trade", TRADE]


def test_ppc_counts_the_commitments_of_a_field_value(tmp_path, monkeypatch):
    """Planned in the week: A (CIV), done, and B (ELEC), not done: 2 kept of 4. CIV: 2 of 2; ELEC: 0 of 2."""
    fields = [("A", "Trade", "CIV"), ("B", "Trade", "ELEC")]
    write(tmp_path, "a", [todo("A", **plan("03", "06")), todo("B", **plan("03", "06"))], user_fields=fields,
          data_date=DD0)  # fmt: skip
    write(tmp_path, "b", [todo("A", **DONE), todo("B", **plan("10", "13"))], user_fields=fields, data_date=DD1)
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/ppc.py").run()
    _ok(at)
    assert "PPC W/W−1 = 2 / 4 = " in counts_line(at)
    for value, counted in (("CIV", "2 / 2"), ("ELEC", "0 / 2")):
        pick(at, "ppc", TRADE, value)
        assert f"PPC W/W−1 = {counted} = " in counts_line(at)


def test_the_completion_rate_groups_by_a_field(tmp_path, monkeypatch):
    """The site of test_pace_by_part: ELE, 8 finishes at best in the baseline, then no trade and CIV, 2 each."""
    parts = three_parts()
    planned_parts = {trade: [task for task in held if "act_end_date" not in task] for trade, held in parts.items()}
    for name, held, date in (("w0", planned_parts, PLAN_DATE), ("w1", parts, STATUS_DATE)):
        write(tmp_path, name, every_task(held), user_fields=trade_codes(held), data_date=date)
    at = _page(tmp_path, monkeypatch)
    assert at.selectbox(key="pace_grouping").options == ["WBS level 1", TRADE]
    at.selectbox(key="pace_grouping").set_value(TRADE).run()
    rows = _parts(at)
    assert rows["work_part"].tolist() == ["ELE", NO_CODE, "CIV"]
    assert rows["actual_last_4_weeks"].tolist() == [0, 5, 15]
    assert rows["highest_baseline_rate"].tolist() == [8, 2, 2]


def test_earned_value_reads_a_field(tmp_path, monkeypatch):
    """The plan, then the end of week 2 with A done: CIV 40 - 80 = -40, MEC 0 - 80 = -80, E, without a value, -40.
    On CIV alone: 40 h earned of 80 planned, SPI 0.50, against 40 / 200 = 0.20 for the whole."""
    fields = [(code, "Discipline", value) for code, value in DISCIPLINE.items()]
    tasks = [planned(code, *dates) for code, dates in PLAN.items()]
    write(tmp_path, "w0", tasks, user_fields=fields, data_date=WEEK_1[0])
    write(tmp_path, "w2", [progressed(tasks[0], 100), *tasks[1:]], user_fields=fields, data_date=WEEK_2[1])
    at = earned_value_page(tmp_path, monkeypatch)

    def spi() -> str:
        return next(metric.value for metric in at.metric if metric.label == "SPI (labor units)")

    box = at.selectbox(key="ev_variance_group")
    assert box.options == ["WBS level 1", DISCIPLINE_FIELD]
    box.set_value(DISCIPLINE_FIELD).run()
    _ok(at)
    assert _variances(at) == {"CIV": -40.0, "MEC": -80.0, "(no value)": -40.0}
    assert spi() == "0.20"
    pick(at, "ev", DISCIPLINE_FIELD, "CIV")
    assert spi() == "0.50"
    assert says_user_defined_fields(at.selectbox(key="ev_variance_group"))


def test_delay_analysis_reads_the_slip_by_a_field(two_updates, monkeypatch):
    """test_delay_by_code.test_parallel_delays_overlap: -8 days for CIV alone, -6 for ELEC."""
    at = _run(two_updates, monkeypatch)
    at.switch_page("views/forensics.py").run()
    assert at.selectbox(key="forensics_code_type").options == [TRADE]
    at.selectbox(key="forensics_code_type").set_value(TRADE).run()
    _ok(at)
    table = next(table.value for table in at.dataframe if "alone_wd" in table.value)
    assert table.set_index("code_value")["alone_wd"].to_dict() == {"CIV": -8.0, "ELEC": -6.0}


def test_the_report_page_offers_a_field(two_updates, monkeypatch):
    at = _run(two_updates, monkeypatch)
    at.switch_page("views/report.py").run()
    _ok(at)
    assert at.selectbox(key="report_code_type").options == [TRADE]


def test_the_report_command_reads_the_slip_by_a_field(two_updates, tmp_path, capsys):
    out = tmp_path / "report.html"
    assert main(["report", str(two_updates), "--code", TRADE, "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "ELEC" in page and "CIV" in page
    with pytest.raises(SystemExit):
        main(["report", str(two_updates), "--code", "Trade", "--out", str(out)])
    assert f"it holds: {TRADE}" in capsys.readouterr().err


def test_site_items_names_the_fields_and_links_by_them(tmp_path, monkeypatch):
    """The export of test_site_items_page against one update: R1 and R2 are each the room of one task, R3 of two, and
    R9 of none."""
    rooms = {"A1200": "R1", "A1400": "R2", "A1500": "R3", "A1510": "R3"}
    fields = [(task, "Room", room) for task, room in rooms.items()]
    write(tmp_path, "a", [todo(task) for task in rooms], user_fields=fields)
    at = _run(tmp_path, monkeypatch)
    checked(at.switch_page("views/site_items.py").run())
    at = upload(at)  # the column file names the Activity Code "Room", which the update does not have
    assert any("Room (user defined field)" in caption.value.replace("\\", "") for caption in at.caption)
    at = upload(at, columns=COLUMNS.replace('room_code = "Room"', 'room_code = "Room (user defined field)"'))
    shown = {metric.label: metric.value for metric in at.main.metric}
    assert (shown["To confirm"], shown["Not linked"]) == ("1", "1")


def test_every_list_says_that_it_holds_the_user_defined_fields(two_updates, monkeypatch, capsys):
    """Said in the label or in the help, wherever one picks a task code; Earned value, which needs a baseline, says it
    in test_earned_value_reads_a_field."""
    at = _run(two_updates, monkeypatch)
    silent = []
    for page, key in (
        ("gantt", None),
        ("ppc", None),
        ("progress/pace", "pace_grouping"),
        ("forensics", "forensics_code_type"),
        ("report", "report_code_type"),
    ):
        at.switch_page(f"views/{page}.py").run()
        _ok(at)
        box = at.selectbox(key=key) if key else task_code_box(at)
        if not says_user_defined_fields(box):
            silent.append(page)
    with pytest.raises(SystemExit):
        main(["report", "--help"])
    if "user defined field" not in " ".join(capsys.readouterr().out.split()).lower():
        silent.append("report --code")
    assert silent == []


def test_a_field_too_long_to_group_by_is_named_and_still_filters(tmp_path, monkeypatch, capsys):
    """201 values: Delay analysis and Report say that they do not list it, the command refuses it, the Gantt has it."""
    tasks = [todo(f"T{n:03d}") for n in range(201)]
    fields = [(task["task_code"], "Room", f"R{n:03d}") for n, task in enumerate(tasks)]
    for name, date in (("a", DD0), ("b", DD1)):
        write(tmp_path, name, tasks, user_fields=fields, data_date=date)
    room = "Room (user defined field)"
    at = _run(tmp_path, monkeypatch)
    for page in ("forensics", "report", "progress/pace"):
        at.switch_page(f"views/{page}.py").run()
        _ok(at)
        assert not any(room in box.options for box in at.selectbox)
        said = [caption.value.replace("\\", "") for caption in at.caption if "to group by" in caption.value]
        assert len(said) == 1 and room in said[0]
        assert not any("assigns no task code" in caption.value for caption in at.caption)
    at.switch_page("views/gantt.py").run()
    assert task_code_box(at).options == [room]
    with pytest.raises(SystemExit):
        main(["report", str(tmp_path), "--code", room, "--out", str(tmp_path / "r.html")])
    assert "more than 200 different values" in capsys.readouterr().err
