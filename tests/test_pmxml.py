"""Baselines read from a P6 XML export (xer/pmxml/): the baseline chosen, the fields and calendars
converted to the XER's, and the result identical to the same baseline read from XER."""

import re
from datetime import date

import pandas as pd
import pytest
from pmxmlkit import activity, baseline, pmxml_bytes
from xerkit import snap, todo

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import ev_point
from xerscope.xer import XerError, build_snapshot, is_pmxml, load_snapshot, pmxml
from xerscope.xer.pmxml import DiskFile, index_pmxml, read_pmxml_baseline

# activity dates as P6 XML writes them: the true end of the last period (17:00), unlike calendar periods
A1 = activity("A1", "1001", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40)
A2 = activity("A2", "1002", "2026-03-09T08:00:00", "2026-03-13T17:00:00", 40)
TWO = pmxml_bytes([baseline("370", "BL-1", [A1]), baseline("380", "BL-2", [A1, A2])], current_baseline="380")


def test_a_p6_xml_export_is_recognised_and_its_baselines_listed():
    assert is_pmxml(TWO) and not is_pmxml(b"ERMHDR\t23.12")
    index = index_pmxml(TWO, "export.xml")
    assert [(b.object_id, b.code, b.activities) for b in index.baselines] == [("370", "BL-1", 1), ("380", "BL-2", 2)]
    assert index.current_baseline_id == "380" and index.baselines[0].original_project_id == "1"


def test_the_baseline_read_is_the_one_asked_for_else_the_project_baseline():
    assert load_snapshot(TWO, name="export.xml").project_id == "380"  # CurrentBaselineProjectObjectId
    assert load_snapshot(TWO, name="export.xml", project_id="370").project_id == "370"  # an update's pointer
    only = pmxml_bytes([baseline("370", "BL-1", [A1])])
    assert load_snapshot(only, name="one.xml").project_id == "370"  # the only one, none named


def test_an_ambiguous_or_absent_baseline_is_refused_with_the_list():
    several = pmxml_bytes([baseline("370", "BL-1", [A1]), baseline("380", "BL-2", [A1])])
    with pytest.raises(XerError, match=r"2 baselines and none named.*370 \(BL-1\), 380 \(BL-2\)"):
        load_snapshot(several, name="export.xml")
    with pytest.raises(XerError, match=r"baseline 999 is not in this file"):
        load_snapshot(TWO, name="export.xml", project_id="999")
    with pytest.raises(XerError, match="no baseline in this P6 XML export"):
        load_snapshot(pmxml_bytes([]), name="export.xml")


def _link(object_id: str, successor_project: str) -> str:
    return (
        f"<Relationship><ObjectId>{object_id}</ObjectId><PredecessorActivityObjectId>1001</PredecessorActivityObjectId>"
        "<SuccessorActivityObjectId>1002</SuccessorActivityObjectId>"
        f"<SuccessorProjectObjectId>{successor_project}</SuccessorProjectObjectId>"
        "<Type>Finish to Start</Type><Lag>0</Lag></Relationship>"
    )


def test_a_value_p6_would_not_write_is_a_xer_error():
    bad_percent = activity("A1", "1001", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40, PhysicalPercentComplete="x")
    with pytest.raises(XerError, match="unreadable value in P6 XML"):
        load_snapshot(pmxml_bytes([baseline("370", "BL-1", [bad_percent])]), name="export.xml")
    bad_date = pmxml_bytes([baseline("370", "BL-1", [A1])]).replace(b"2026-04-03T00:00:00", b"2026-13-03T00:00:00")
    with pytest.raises(XerError, match="unreadable value in P6 XML"):
        load_snapshot(bad_date, name="export.xml")


def test_a_baseline_link_naming_another_successor_project_is_counted():
    """Successor project 370 (the baseline) is kept; 1 (the original project) is left out and counted."""
    data = pmxml_bytes([baseline("370", "BL-1", [A1, A2, _link("1", "370"), _link("2", "1")])])
    snapshot = load_snapshot(data, name="export.xml")
    assert len(snapshot.relationships) == 1
    assert (
        "export.xml: 1 relationship(s) of baseline 370 name another project as successor project; left out of its logic"
    ) in snapshot.warnings


def test_a_calendar_reads_as_the_xer_writes_it():
    """XML work periods end on their last working minute (11:59), the XER's on the next one (12:00);
    an exception without work time is a holiday, one with work time a worked day."""
    calendar = load_snapshot(TWO, name="export.xml").calendar("8")
    assert calendar.week[0] == ((480, 720), (780, 1020))  # Monday 08:00-12:00, 13:00-17:00
    assert calendar.week[6] == ()  # Sunday
    assert calendar.exceptions[date(2026, 4, 3)] == ()
    assert calendar.exceptions[date(2026, 3, 7)] == ((480, 720),)
    assert calendar.hours_per_day == 8


def test_fields_are_converted_to_the_xer_codes():
    started = activity(
        "B1", "2001", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40,
        Status="In Progress", Type="Resource Dependent", PercentCompleteType="Physical",
        PhysicalPercentComplete=0.25, PrimaryConstraintType="Start On or After",
        PrimaryConstraintDate="2026-03-02T08:00:00", ActualStartDate="2026-03-02T08:00:00",
    )  # fmt: skip
    raw = read_pmxml_baseline(pmxml_bytes([baseline("370", "BL-1", [started])]), "export.xml")
    row = raw.table("TASK").iloc[0]
    assert (row["status_code"], row["task_type"], row["complete_pct_type"]) == ("TK_Active", "TT_Rsrc", "CP_Phys")
    assert row["phys_complete_pct"] == "25"  # a fraction in XML, 0-100 in XER
    assert (row["cstr_type"], row["cstr_date"]) == ("CS_MSOA", "2026-03-02 08:00")
    assert (row["target_start_date"], row["act_start_date"]) == ("2026-03-02 08:00", "2026-03-02 08:00")


@pytest.mark.oracle("characterization")
def test_current_dates_take_the_remaining_early_dates_first_and_the_start_and_finish_dates_otherwise():
    """pmxml/tables.py: early_start_date / early_end_date are RemainingEarlyStartDate / RemainingEarlyFinishDate
    when the XML has them (an activity in progress: StartDate is its actual start), else StartDate /
    FinishDate (a completed activity); restart_date / reend_date only ever hold the remaining dates."""
    in_progress = activity(
        "B1", "2001", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40, Status="In Progress",
        StartDate="2026-03-02T08:00:00", FinishDate="2026-03-06T17:00:00",
        RemainingEarlyStartDate="2026-03-04T08:00:00", RemainingEarlyFinishDate="2026-03-05T17:00:00",
    )  # fmt: skip
    completed = activity(
        "B2", "2002", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40, Status="Completed",
        StartDate="2026-03-03T08:00:00", FinishDate="2026-03-04T17:00:00",
    )  # fmt: skip
    raw = read_pmxml_baseline(pmxml_bytes([baseline("370", "BL-1", [in_progress, completed])]), "export.xml")
    rows = raw.table("TASK").set_index("task_code")
    columns = ["early_start_date", "early_end_date", "restart_date", "reend_date"]
    assert rows.loc["B1", columns].tolist() == ["2026-03-04 08:00", "2026-03-05 17:00"] * 2
    assert rows.loc["B2", columns].tolist() == ["2026-03-03 08:00", "2026-03-04 17:00", "", ""]


def dates(start: str, finish: str) -> dict:
    """Planned and current dates alike, as in a baseline taken before any progress."""
    return dict(target_start_date=start, target_end_date=finish, early_start_date=start, early_end_date=finish)


def test_the_same_baseline_read_from_xml_or_xer_gives_the_same_planned_value():
    """The XER of the baseline (xerkit) and its XML export give the same baseline frame and the same PV
    on an update: A1 runs 2026-03-02 08:00 to 2026-03-06 17:00 (40 h), A2 the next week; on Wednesday
    08:00, 16 of A1's 40 working hours are past: PV = 40 x 16 / 40 = 16 h."""
    from_xml = Baseline.from_snapshot(load_snapshot(TWO, name="export.xml"))
    planned = dict(target_work_qty="40", target_drtn_hr_cnt="40", remain_drtn_hr_cnt="40")
    from_xer = Baseline.from_snapshot(
        snap(
            [
                todo("A1", **dates("2026-03-02 08:00", "2026-03-06 17:00"), **planned),
                todo("A2", **dates("2026-03-09 08:00", "2026-03-13 17:00"), **planned),
            ]
        )
    )
    columns = ["bl_start", "bl_finish", "bl_labor_hr", "ev_start", "ev_finish", "ev_labor_hr"]
    pd.testing.assert_frame_equal(
        from_xml.frame[columns], from_xer.frame[columns], check_dtype=False, check_index_type=False
    )
    update = snap([todo("A1"), todo("A2")], data_date="2026-03-04 08:00")
    assert ev_point(update, from_xml).pv_hr == pytest.approx(16) == ev_point(update, from_xer).pv_hr


def test_each_update_is_measured_against_the_baseline_its_file_names_in_the_xml(tmp_path, monkeypatch):
    """The series' Project Baseline changed: a.xer names 370, b.xer 380, neither file holds it. With the
    P6 XML export as the separate baseline file, each update takes its own from it, as P6 measures it."""
    from pathlib import Path

    from conftest import baseline_box, read_folder
    from file_projects import two_projects
    from streamlit.testing.v1 import AppTest

    import xerscope
    from xerscope.app.base.session import BL_EACH, BL_FILE

    data = tmp_path / "updates"
    data.mkdir()
    (data / "a.xer").write_text(two_projects(pointer="370", with_baseline=False, data_date="2026-03-02 08:00"))
    (data / "b.xer").write_text(two_projects(pointer="380", with_baseline=False, data_date="2026-03-09 08:00"))
    export = tmp_path / "export.xml"
    export.write_bytes(TWO)
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(export))
    at = read_folder(
        AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120).run()
    )
    baseline_box(at, "bl_choice").select(BL_EACH)
    baseline_box(at, "bl_fallback").select(BL_FILE)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    used = {}
    at = at.switch_page("views/health.py").run()
    for stamp in ("2026-03-02", "2026-03-09"):
        picker = next(box for box in at.selectbox if box.key == "health_snap")
        picker.select(next(option for option in picker.options if option.startswith(stamp)))
        at.run()
        help_lines = at.button(key="context_banner").help.replace("\\", "").split("  \n")
        used[stamp] = next(line for line in help_lines if line.startswith(f"Baseline used for {stamp}"))
    assert used["2026-03-02"].endswith("P6 Project Baseline BL-1 name (BL-1) from export.xml")
    assert used["2026-03-09"].endswith("P6 Project Baseline BL-2 name (BL-2) from export.xml")


def test_a_name_found_only_in_the_xml_baseline_never_reaches_an_anonymized_download(tmp_path, monkeypatch):
    """An activity deleted since the baseline exists in the XML only, so the anonymizer, which reads the
    updates, never saw its name. The earned value CSV lists it (plain: yes); anonymized, neither its name
    nor its Activity ID is written."""
    from pathlib import Path

    from conftest import read_folder
    from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage
    from streamlit.testing.v1 import AppTest

    import xerscope
    from xerscope.sample import generate

    saved: dict[str, bytes] = {}
    real = MemoryMediaFileStorage.load_and_get_id

    def keep(self, path_or_data, mimetype, kind, filename=None):
        file_id = real(self, path_or_data, mimetype, kind, filename)
        saved[file_id] = self._files_by_id[file_id].content
        return file_id

    monkeypatch.setattr(MemoryMediaFileStorage, "load_and_get_id", keep)
    data = tmp_path / "updates"
    generate(data, weeks=2)
    from xerscope.xer import load_snapshot as read

    first = read(sorted(data.glob("*.xer"))[0])
    kept = [
        activity(
            row.task_code,
            str(row.task_id),
            row.target_start_date.isoformat(),
            row.target_end_date.isoformat(),
            float(row.labor_budget_hr),
            CalendarObjectId=row.clndr_id,
        )
        for row in first.activities.dropna(subset=["target_start_date", "target_end_date"]).itertuples()
    ]
    gone = activity("ZZGONE", "990001", "2026-08-31T08:00:00", "2026-09-04T17:00:00", 40, Name="Secret gone activity")
    export = tmp_path / "export.xml"
    export.write_bytes(pmxml_bytes([baseline("370", "BL-1", [*kept, gone], data_date="2026-08-31T08:00:00")]))
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(export))
    app = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
    at = read_folder(AppTest.from_file(app, default_timeout=300).run()).switch_page("views/earned_value.py").run()

    def ev_csv(at, label: str = "Download deleted tasks (CSV)") -> bytes:
        next(b for b in at.button if b.label == "Prepare anonymized downloads").click().run() if any(
            b.label == "Prepare anonymized downloads" for b in at.button
        ) else None
        button = next(b for b in at.get("download_button") if b.proto.label.startswith(label))
        return saved[button.proto.url.rsplit("/", 1)[-1].split(".")[0]]

    anonymized = ev_csv(at)
    assert b"Secret gone activity" not in anonymized and b"ZZGONE" not in anonymized
    assert b"ZZGONE" not in ev_csv(at, "Download CSV")  # the tasks the update holds only
    # the anonymized XER extract carries the baseline too, as an XER xerscope reads back, without its names
    import io
    import zipfile

    from xerscope.xer import parse_bytes

    at.switch_page("views/export.py").run()
    next(b for b in at.button if b.label == "Build anonymized extract").click().run()
    button = next(b for b in at.get("download_button") if b.proto.label == "Download anonymized XER (.zip)")
    with zipfile.ZipFile(io.BytesIO(saved[button.proto.url.rsplit("/", 1)[-1].split(".")[0]])) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    assert len(files) == 3  # two updates and the baseline
    assert not any(b"Secret gone activity" in body or b"ZZGONE" in body for body in files.values())
    read_back = [build_snapshot(parse_bytes(body, source=name)) for name, body in files.items()]
    assert sorted(len(s.activities) for s in read_back)[-1] == len(kept) + 1  # the baseline, deleted activity kept
    # anonymize.xer_name: "<code>_<status date>.xer"; the baseline's date is the data date written in the XML
    assert all(re.fullmatch(r"XP[0-9A-F]{8}_\d{4}-\d{2}-\d{2}\.xer", name) for name in files), list(files)
    baseline_names = [
        name for name, snapshot in zip(files, read_back, strict=True) if len(snapshot.activities) == len(kept) + 1
    ]
    assert len(baseline_names) == 1 and baseline_names[0].endswith("_2026-08-31.xer")
    at.session_state["anon_exports"] = False
    plain = ev_csv(at.switch_page("views/earned_value.py").run())
    assert b"ZZGONE" in plain  # the test exercises the case: the plain download does list it


def test_earned_value_of_two_updates_against_two_xml_baselines_of_the_same_date(tmp_path, monkeypatch):
    """a.xer names Project Baseline 370 (A1, 40 h), b.xer 380 (A1 and A2, 80 h); both baselines of the
    XML export have the same data date, so the same label. The Earned value page of b, opened after
    a's, measures b against 380: BAC 80 h, not a's cached 40 h: each update is read on its own baseline."""
    from pathlib import Path

    from conftest import baseline_box, read_folder
    from file_projects import two_projects
    from streamlit.testing.v1 import AppTest

    import xerscope
    from xerscope.app.base.session import BL_EACH, BL_FILE

    data = tmp_path / "updates"
    data.mkdir()
    (data / "a.xer").write_text(two_projects(pointer="370", with_baseline=False, data_date="2026-03-02 08:00"))
    (data / "b.xer").write_text(two_projects(pointer="380", with_baseline=False, data_date="2026-03-09 08:00"))
    (tmp_path / "export.xml").write_bytes(TWO)
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "export.xml"))
    at = read_folder(
        AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120).run()
    )
    baseline_box(at, "bl_choice").select(BL_EACH)
    baseline_box(at, "bl_fallback").select(BL_FILE)
    at.switch_page("views/earned_value.py").run()
    bac = {}
    for stamp in ("2026-03-02", "2026-03-09"):
        picker = at.selectbox(key="ev_snap")
        picker.select(next(option for option in picker.options if option.startswith(stamp)))
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        (table,) = [frame.value for frame in at.dataframe if "measure" in frame.value]
        bac[stamp] = table.loc[table["measure"] == "BAC", "this update"].iloc[0]
    assert bac == {"2026-03-02": "40.0 h", "2026-03-09": "80.0 h"}


def test_a_rerun_reads_the_xml_baselines_from_the_session(tmp_path, monkeypatch):
    """The P6 XML baseline of each update ("in each file", XML file as fallback) is listed and built once
    per file content, EV basis and pointer: a rerun goes through the file for no index and builds none of them."""
    from pathlib import Path

    from conftest import baseline_box, read_folder
    from file_projects import two_projects
    from streamlit.testing.v1 import AppTest

    import xerscope
    from xerscope.app.base import session
    from xerscope.app.base.session import BL_EACH, BL_FILE
    from xerscope.app.page import downloads

    data = tmp_path / "updates"
    data.mkdir()
    (data / "a.xer").write_text(two_projects(pointer="370", with_baseline=False, data_date="2026-03-02 08:00"))
    (data / "b.xer").write_text(two_projects(pointer="380", with_baseline=False, data_date="2026-03-09 08:00"))
    (tmp_path / "export.xml").write_bytes(TWO)
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "export.xml"))
    at = read_folder(
        AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120).run()
    )
    baseline_box(at, "bl_choice").select(BL_EACH)
    baseline_box(at, "bl_fallback").select(BL_FILE)
    at.switch_page("views/earned_value.py").run()
    calls = []
    indexed, built = pmxml.index_pmxml, Baseline.from_snapshot.__func__
    monkeypatch.setattr(session, "index_pmxml", lambda *a, **k: calls.append("index") or indexed(*a, **k))
    monkeypatch.setattr(downloads, "index_pmxml", lambda *a, **k: calls.append("index") or indexed(*a, **k))
    monkeypatch.setattr(pmxml, "index_pmxml", lambda *a, **k: calls.append("index") or indexed(*a, **k))
    monkeypatch.setattr(
        Baseline, "from_snapshot", classmethod(lambda c, *a, **k: calls.append("build") or built(c, *a, **k))
    )
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    # left: the sidebar's own separate-file baseline (the fallback), built on each rerun as before
    assert calls == ["build"]


# --- a baseline is read from its own bytes: the index of the file, then the bytes it points to -------


def _export_of_two_projects() -> bytes:
    """Calendar 8, resource 3, projects 1 and 2, baseline 500 of project 1 (activity A, and a calendar 21
    of its own), resource 4, baseline 501 of project 2 (activities A and B), calendar 9."""
    from pmxmlkit import NAMESPACE, _fields, calendar

    first = activity("A", "11", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40)
    second = activity("B", "12", "2026-03-09T08:00:00", "2026-03-13T17:00:00", 40)

    def resource(object_id: str) -> str:
        return "<Resource>" + _fields({"ObjectId": object_id, "Id": f"R{object_id}", "Name": "Crew"}) + "</Resource>"

    def project(object_id: str, current_baseline: str) -> str:
        fields = {"ObjectId": object_id, "Id": f"P{object_id}", "CurrentBaselineProjectObjectId": current_baseline}
        return f"<Project>{_fields(fields)}{first}</Project>"

    of_project_2 = baseline("501", "BL-P2", [first, second]).replace(
        "<OriginalProjectObjectId>1<", "<OriginalProjectObjectId>2<"
    )
    body = (
        calendar()
        + resource("3")
        + project("1", "500")
        + project("2", "501")
        + baseline("500", "BL-P1", [calendar("21", "Of baseline 500"), first])
        + resource("4")
        + of_project_2
        + calendar("9", "Last of the file")
    )
    head = f'<?xml version="1.0" encoding="UTF-8"?><APIBusinessObjects xmlns="{NAMESPACE}">'
    return f"{head}{body}</APIBusinessObjects>".encode()


def test_the_index_lists_each_baseline_and_where_its_bytes_are():
    data = _export_of_two_projects()
    index = index_pmxml(data, "export.xml")

    assert [(b.object_id, b.code, b.original_project_id, b.activities) for b in index.baselines] == [
        ("500", "BL-P1", "1", 1),
        ("501", "BL-P2", "2", 2),
    ]
    assert index.current_baseline_id == "500"  # of the first project of the file
    # each project with the baseline it names as its Project Baseline
    assert [(project.object_id, project.current_baseline_id) for project in index.projects] == [
        ("1", "500"),
        ("2", "501"),
    ]
    for object_id, (first_byte, end_byte) in index.baseline_spans.items():
        element = data[first_byte:end_byte]
        assert element.startswith(b"<BaselineProject><ObjectId>" + object_id.encode() + b"<")
        assert element.endswith(b"</BaselineProject>")
    # calendars 8, 21 (inside baseline 500) and 9, resources 3 and 4: five elements, none inside another
    assert len(index.shared_spans) == 5
    assert data[index.head_end :].startswith(b"<Calendar>")
    assert data[index.tail_start :] == b"</APIBusinessObjects>"


def test_a_baseline_is_read_with_the_calendars_and_resources_of_the_file_and_no_other_baseline():
    data = _export_of_two_projects()

    of_project_1 = read_pmxml_baseline(data, "export.xml", "500").tables
    assert of_project_1["TASK"]["task_code"].tolist() == ["A"]
    assert of_project_1["CALENDAR"]["clndr_id"].tolist() == ["8", "21", "9"]  # in the order of the file, 21 once
    assert of_project_1["RSRC"]["rsrc_id"].tolist() == ["3", "4"]

    of_project_2 = read_pmxml_baseline(data, "export.xml", "501").tables
    assert of_project_2["TASK"]["task_code"].tolist() == ["A", "B"]
    assert of_project_2["PROJECT"]["orig_proj_id"].tolist() == ["2"]
    assert of_project_2["CALENDAR"]["clndr_id"].tolist() == ["8", "21", "9"]  # every calendar of the file


@pytest.mark.parametrize("chunk_bytes", [1, 7, 4096])
def test_the_index_is_the_same_however_the_file_is_cut_for_the_parser(chunk_bytes, monkeypatch):
    data = _export_of_two_projects()
    whole = index_pmxml(data, "export.xml")
    monkeypatch.setattr("xerscope.xer.pmxml.full_pass.PARSE_CHUNK_BYTES", chunk_bytes)
    assert index_pmxml(data, "export.xml") == whole


def _same_tables(one, other) -> bool:
    return one.keys() == other.keys() and all(one[name].equals(other[name]) for name in one)


def test_the_layout_and_the_encoding_of_the_file_do_not_change_what_is_read():
    """Blanks, a comment and a byte order mark between the elements, a prefix on every tag, UTF-16:
    each baseline reads as from the plain file."""
    plain = _export_of_two_projects()
    text = plain.decode()
    spaced = b"\xef\xbb\xbf" + text.replace("><", ">\r\n  <").replace("?>", "?>\r\n<!-- export -->", 1).encode()
    body = text.split("?>", 1)[1].replace("</", "\0").replace("<", "<p:").replace("\0", "</p:")
    prefixed = ('<?xml version="1.0"?>' + body.replace(" xmlns=", " xmlns:p=", 1)).encode()
    utf_16 = text.replace("UTF-8", "UTF-16").encode("utf-16")
    for other in (spaced, prefixed, utf_16):
        for object_id in ("500", "501"):
            expected = read_pmxml_baseline(plain, "export.xml", object_id).tables
            assert _same_tables(read_pmxml_baseline(other, "export.xml", object_id).tables, expected)


def test_a_file_cut_short_is_a_xer_error():
    data = _export_of_two_projects()
    for cut in (data[: len(data) // 2], data[:-1], b""):
        with pytest.raises(XerError, match="not a readable P6 XML file"):
            index_pmxml(cut, "export.xml")


# --- the index of the file is made once, then handed to each read ------------------------------------


def _count_index_passes(monkeypatch) -> list[str]:
    """Each pass ``index_pmxml`` makes through a file from now on adds the file's name to the list."""
    from xerscope.app.base import session
    from xerscope.app.page import downloads

    passes: list[str] = []
    indexed = pmxml.index_pmxml

    def counted(data, source):
        passes.append(source)
        return indexed(data, source)

    monkeypatch.setattr(pmxml, "index_pmxml", counted)
    monkeypatch.setattr(session, "index_pmxml", counted)
    monkeypatch.setattr(downloads, "index_pmxml", counted)
    return passes


def test_a_baseline_is_read_from_an_index_made_before_without_another_pass(monkeypatch):
    data = _export_of_two_projects()
    index = index_pmxml(data, "export.xml")
    expected = read_pmxml_baseline(data, "export.xml", "501").tables
    passes = _count_index_passes(monkeypatch)

    assert _same_tables(read_pmxml_baseline(data, "export.xml", "501", index).tables, expected)
    snapshot = load_snapshot(data, name="export.xml", project_id="500", pmxml_index=index)
    assert snapshot.activities["task_code"].tolist() == ["A"] and passes == []

    load_snapshot(data, name="export.xml", project_id="500")  # without an index: the file is gone through
    assert passes == ["export.xml"]


def test_a_session_goes_through_the_p6_xml_baseline_file_once(tmp_path, monkeypatch):
    """Two updates name baselines 370 and 380 of the export, the fallback of "in each file". Listing its
    baselines and reading the two of them, over three pages and a rerun: one pass through the file."""
    from pathlib import Path

    from conftest import baseline_box, read_folder
    from file_projects import two_projects
    from streamlit.testing.v1 import AppTest

    import xerscope
    from xerscope.app.base.session import BL_EACH, BL_FILE

    data = tmp_path / "updates"
    data.mkdir()
    (data / "a.xer").write_text(two_projects(pointer="370", with_baseline=False, data_date="2026-03-02 08:00"))
    (data / "b.xer").write_text(two_projects(pointer="380", with_baseline=False, data_date="2026-03-09 08:00"))
    (tmp_path / "export.xml").write_bytes(TWO)
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "export.xml"))
    passes = _count_index_passes(monkeypatch)
    at = read_folder(
        AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120).run()
    )
    baseline_box(at, "bl_choice").select(BL_EACH)
    baseline_box(at, "bl_fallback").select(BL_FILE)
    for page in ("views/earned_value.py", "views/health.py", "views/overview.py"):
        at.switch_page(page).run()
        assert not at.exception, [e.value for e in at.exception]
    at.run()
    baselines = at.session_state["_xml_baselines"].values()
    assert sorted(baseline.snapshot.project_code for baseline in baselines) == ["BL-1", "BL-2"]
    assert passes == ["export.xml"]


def test_the_anonymizer_reads_every_baseline_of_the_export_from_one_index(monkeypatch):
    from xerscope.app.page.downloads import source_raws

    passes = _count_index_passes(monkeypatch)
    raws = source_raws("export.xml", TWO)
    assert [raw.tables["PROJECT"]["proj_short_name"].iloc[0] for raw in raws] == ["BL-1", "BL-2"]
    assert passes == ["export.xml"]


# --- a large export is read from the disk where asked, never whole ------------------------------------


def _export_on_disk(tmp_path):
    path = tmp_path / "export.xml"
    path.write_bytes(_export_of_two_projects())
    return path


def test_an_export_read_from_the_disk_gives_what_its_bytes_give(tmp_path):
    path = _export_on_disk(tmp_path)
    data, on_disk = path.read_bytes(), DiskFile(path)
    assert is_pmxml(on_disk) and len(on_disk) == len(data)
    assert index_pmxml(on_disk, "export.xml") == index_pmxml(data, "export.xml")
    for object_id in ("500", "501"):
        expected = read_pmxml_baseline(data, "export.xml", object_id).tables
        assert _same_tables(read_pmxml_baseline(on_disk, "export.xml", object_id).tables, expected)
    snapshot = load_snapshot(on_disk, name="export.xml", project_id="501")
    assert snapshot.activities["task_code"].tolist() == ["A", "B"]


def test_a_baseline_read_with_its_index_reads_no_byte_of_another_baseline(tmp_path, monkeypatch):
    on_disk = DiskFile(_export_on_disk(tmp_path))
    index = index_pmxml(on_disk, "export.xml")
    other_first, other_end = index.baseline_spans["501"]
    reads = []
    read = DiskFile.__getitem__

    def recorded(self, span):
        first, end, _ = span.indices(len(self))
        reads.append((first, end))
        return read(self, span)

    monkeypatch.setattr(DiskFile, "__getitem__", recorded)
    tables = read_pmxml_baseline(on_disk, "export.xml", "500", index).tables
    assert tables["TASK"]["task_code"].tolist() == ["A"]
    assert reads and not any(first < other_end and end > other_first for first, end in reads)


def test_an_export_cut_or_gone_from_the_disk_since_its_index_is_a_xer_error(tmp_path):
    path = _export_on_disk(tmp_path)
    on_disk = DiskFile(path)
    index = index_pmxml(on_disk, "export.xml")
    path.write_bytes(path.read_bytes()[: index.baseline_spans["501"][0] + 40])  # cut inside baseline 501
    with pytest.raises(XerError, match="changed since it was listed"):
        read_pmxml_baseline(on_disk, "export.xml", "501", index)
    path.unlink()
    for read in (
        lambda: read_pmxml_baseline(on_disk, "export.xml", "500", index),
        lambda: index_pmxml(on_disk, "export.xml"),
    ):
        with pytest.raises(XerError, match="export.xml: cannot be read") as refused:
            read()
        assert str(tmp_path) not in str(refused.value)  # the reason, never the path of the file


# --- characters XML does not allow, which P6 can write (ADR-0019) -----------------------------------

REPLACED = "character(s) XML does not allow, replaced or removed; a name may be garbled"
NAME_A = b"<Name>A</Name>"  # the name of activity A, in baseline 500


def _with(data: bytes, written: bytes, instead: bytes) -> bytes:
    """``data`` with the first ``written`` of baseline 500, or of what every baseline shares, replaced:
    the project's own activity A, before it, is read by no baseline."""
    first = data.index(written, data.index(b"<BaselineProject>")) if written == NAME_A else data.index(written)
    return data[:first] + instead + data[first + len(written) :]


def _read_500(data):
    """The activities and the replacement notes of baseline 500."""
    raw = read_pmxml_baseline(data, "export.xml", "500")
    return raw.tables["TASK"]["task_code"].tolist(), [note for note in raw.warnings if REPLACED in note]


@pytest.mark.oracle("mpxj")
@pytest.mark.parametrize(
    ("written", "instead"),
    [
        (NAME_A, b"<Name>A</Name><Note>&lt;HTML&gt;&lt;/HTML&gt;&#0;</Note>"),
        (NAME_A, b"<Name>A\x0b</Name>"),
        (NAME_A, b"<Name>A\xe9</Name>"),  # no UTF-8 byte sequence
        (NAME_A, b"<Name>A\xef\xbf\xbe</Name>"),  # U+FFFE
        (b"<Name>Mon-Fri 8h</Name>", b"<Name>Mon\x01Fri 8h</Name>"),  # a calendar
        (b"<Name>Crew</Name>", b"<Name>Cr\x0bew</Name>"),  # a resource, outside the baseline
    ],
)
def test_a_character_p6_can_write_and_xml_forbids_is_replaced_and_counted(written, instead):
    """MPXJ 16.10 PrimaveraPMFileReader: "P6 doesn't seem to filter out characters which are invalid
    for XML or not encoded correctly"; it replaces them, and removes "&#0;" after "</HTML>"."""
    data = _with(_export_of_two_projects(), written, instead)
    assert _read_500(data) == (["A"], [f"1 {REPLACED}"])


@pytest.mark.oracle("property")
def test_every_replaced_character_is_counted_and_blanks_are_not():
    data = _with(_export_of_two_projects(), NAME_A, b"<Name>\tA\x0b\x0c\r\n\xef\xbf\xbd</Name>")
    assert _read_500(data) == (["A"], [f"2 {REPLACED}"])  # a U+FFFD the file holds is not one


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "instead",
    [b"<Name>A&#11;</Name>", b"<Name>A&#0;</Name>", b"<Name>A</Nom>", b"<Name>A\x0b</Nom>"],
)
def test_a_baseline_that_stays_unreadable_is_not_said_to_have_changed(tmp_path, instead):
    path = tmp_path / "export.xml"
    path.write_bytes(_with(_export_of_two_projects(), NAME_A, instead))
    for data in (path.read_bytes(), DiskFile(path)):
        with pytest.raises(XerError, match="export.xml: not a readable P6 XML file"):
            read_pmxml_baseline(data, "export.xml", "500")


@pytest.mark.oracle("property")
def test_a_utf_16_export_is_not_cleaned():
    text = _with(_export_of_two_projects(), NAME_A, b"<Name>A\x0b</Name>").decode()
    data = text.replace('encoding="UTF-8"', 'encoding="UTF-16"').encode("utf-16")
    with pytest.raises(XerError, match="not a readable P6 XML file"):
        read_pmxml_baseline(data, "export.xml", "500")


@pytest.mark.oracle("property")
def test_a_valid_export_is_parsed_once(monkeypatch):
    data = _export_of_two_projects()
    index = index_pmxml(data, "export.xml")
    parsers, xml_parser = [], pmxml.document.ET.XMLParser
    monkeypatch.setattr(pmxml.document.ET, "XMLParser", lambda: parsers.append(1) or xml_parser())
    raw = read_pmxml_baseline(data, "export.xml", "500", index)
    assert len(parsers) == 1 and not [note for note in raw.warnings if REPLACED in note]


@pytest.mark.oracle("standard")
def test_a_percent_complete_type_without_an_xer_code_is_named():
    """P6 EPPM web services, Activity, PercentCompleteType: 'Physical', 'Duration', 'Units' or
    'Scope'; Scope has no XER code here, so it reads as the physical % and says so."""
    scoped = activity("A1", "11", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40, PercentCompleteType="Scope")
    snapshot = build_snapshot(read_pmxml_baseline(pmxml_bytes([baseline("101", "B1", [scoped])]), "b.xml"))
    assert any("'Scope' is not a P6 code" in warning for warning in snapshot.warnings), snapshot.warnings
    assert not any("SCHEDOPTIONS" in warning for warning in snapshot.warnings)  # an XML export has none


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "doctype",
    [
        "<!DOCTYPE APIBusinessObjects>",
        '<!DOCTYPE APIBusinessObjects [<!ENTITY a "ha"><!ENTITY b "&a;&a;">]>',
        '<!DOCTYPE APIBusinessObjects SYSTEM "file:///nowhere.dtd">',
    ],
    ids=["bare", "entities", "external"],
)
def test_a_doctype_is_refused(doctype):
    """P6 writes no DOCTYPE: refusing one leaves no entity to expand, whatever the Expat version."""
    data = pmxml_bytes([baseline("101", "B1", [])]).replace(b"?>", b"?>" + doctype.encode(), 1)
    with pytest.raises(XerError, match=r"^b\.xml: not a P6 XML export \(it declares a DOCTYPE\)$"):
        index_pmxml(data, "b.xml")


@pytest.mark.oracle("property")
def test_of_a_bad_date_and_a_bad_time_in_one_exception_the_date_is_refused():
    """The holiday's date gets a 13th month and a period whose last working minute is 99:99: the error names
    the date, the first of the two read."""
    holiday = b"<Date>2026-04-03T00:00:00</Date>"
    bad_time = b"<WorkTime><Start>08:00:00</Start><Finish>99:99:00</Finish></WorkTime>"
    bad_both = pmxml_bytes([baseline("370", "BL-1", [A1])])
    bad_both = bad_both.replace(holiday, b"<Date>2026-13-03T00:00:00</Date>" + bad_time)
    with pytest.raises(XerError, match="unreadable value in P6 XML.*month must be in 1..12"):
        load_snapshot(bad_both, name="export.xml")
