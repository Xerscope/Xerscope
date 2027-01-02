"""No anonymous export names a value or a title of a user defined field: they can name people or firms.

Rule: they are treated at least as the values and the names of the Activity Codes are (docs/adr/0015). Each export is
built from two updates whose fields hold made-up names, one of them padded, as a planner can type it; where the named
export exists, the test first shows that the names are in it, so that a file without them cannot pass by accident.
"""

import io
import zipfile

import pandas as pd
import pytest
from test_app import _debug_zip, _ok, _run, _session_anonymizer, downloads  # noqa: F401 (downloads: a fixture)
from test_delay_by_code import PARALLEL_LATER, PARALLEL_LINKS, PARALLEL_PLAN, TWO_WEEKS_LATER
from xerkit import DD, with_user_fields, xer_text

from xerscope.analysis import Baseline, builtin_standards
from xerscope.analysis.against_baseline.completion_rate.pace import pace_by_part
from xerscope.analysis.against_baseline.variance_by_group import group_of_tasks
from xerscope.analysis.updates.delay_by_code import delay_by_code
from xerscope.anonymize import Anonymizer, LeakError
from xerscope.app.debug.diagnostic import diagnostic_frames, own_text
from xerscope.export import csv_bytes
from xerscope.report.figures import check_results, gather, without_names
from xerscope.report.html import render
from xerscope.report.layout import builtin_layout
from xerscope.report.month import gather_month, month_without_names, months
from xerscope.store import SnapshotStore
from xerscope.xer import build_snapshot
from xerscope.xer.parser import parse_text

pytestmark = pytest.mark.oracle("property")

TITLE = "Contracting firm"
FIELD = f"{TITLE} (user defined field)"
MASONS, FITTERS = "Zorglub Masonry", "Krakenfels Fitters"
NAMES = (TITLE, MASONS, FITTERS)
FIELDS = [("M", TITLE, MASONS), ("E", TITLE, f"  {FITTERS} ")]


def files(fields=FIELDS) -> dict[str, str]:
    """M and E, both late by themselves (test_delay_by_code), two weeks apart."""
    return {
        "w1.xer": xer_text(PARALLEL_PLAN, PARALLEL_LINKS, user_fields=fields, data_date=DD),
        "w2.xer": xer_text(PARALLEL_LATER, PARALLEL_LINKS, user_fields=fields, data_date=TWO_WEEKS_LATER),
    }


def written(folder, fields=FIELDS):
    for name, text in files(fields).items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


@pytest.fixture(scope="module")
def raws():
    return [parse_text(text, source=name) for name, text in files().items()]


@pytest.fixture(scope="module")
def anonymizer(raws):
    return Anonymizer.from_raws(raws, key=b"k" * 32)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return SnapshotStore.from_folder(written(tmp_path_factory.mktemp("fields")))


def names_in(text: str) -> list[str]:
    return [name for name in NAMES if name in text]


def texts_of_zip(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return "\n".join(archive.read(name).decode("utf-8-sig") for name in archive.namelist())


def test_the_values_are_searched_for_in_every_anonymous_file(anonymizer):
    """As the pages write them, without the outer blanks. A cell that holds one stops the file."""
    assert {MASONS, FITTERS} <= set(anonymizer.secrets_)
    for name in (MASONS, FITTERS):
        with pytest.raises(LeakError):
            anonymizer.zip_frames({"01_note": pd.DataFrame({"note": [f"see {name}"]})})


def test_the_anonymized_xer_holds_none(raws, anonymizer):
    for raw in raws:
        text = anonymizer.xer(raw).decode("utf-8")
        assert "%T\tTASK" in text and names_in(text) == []
        copy = build_snapshot(parse_text(text, source="copy.xer"))
        assert not copy.task_codes["code_type"].str.contains(TITLE).any()


def test_the_anonymized_tables_by_value_number_the_values(store, anonymizer):
    """The tables of Delay analysis and Completion rate: a value is numbered, as an Activity Code's is."""
    old, new = store.first, store.latest
    by_value = delay_by_code(old, new, FIELD)
    by_part = pace_by_part(new, Baseline.from_snapshot(old), FIELD, 4).assign(split_by=FIELD)
    groups = group_of_tasks(new, FIELD).rename("work_part").rename_axis("task_code").reset_index()
    for frame, column in ((by_value.values, "code_value"), (by_value.tasks, None), (by_part, None),
                          (groups, "work_part")):  # fmt: skip
        assert names_in(anonymizer.csv(frame).decode("utf-8-sig")) == []
        if column:
            assert set(frame[column]) >= {MASONS, FITTERS}
            assert anonymizer.frame(frame)[column].str.fullmatch(r"Value \d+").all()


def test_the_anonymized_weekly_report_holds_none(store, anonymizer):
    baseline = Baseline.from_snapshot(store.first)
    figures = gather(store, check_results(store, baseline), lambda update: baseline, FIELD)
    layout = builtin_layout("weekly")
    assert names_in(render(layout, figures)) == list(NAMES)
    page = render(layout, without_names(figures, anonymizer.frame))
    assert names_in(page) == [] and "Value 1" in page


def test_the_anonymized_monthly_report_holds_none(store, anonymizer):
    baseline, span = Baseline.from_snapshot(store.first), months(store)[-1]
    results = check_results(store, baseline, span.start, span.end)
    figures = gather_month(store, results, lambda update: baseline, FIELD, span)
    layout = builtin_layout("monthly")
    assert names_in(render(layout, figures)) == list(NAMES)
    page = render(layout, month_without_names(figures, anonymizer.frame))
    assert names_in(page) == [] and "Value 1" in page


@pytest.mark.parametrize("fields", [FIELDS, [("M", TITLE, "Late"), ("E", TITLE, MASONS)]], ids=["names", "a word"])
def test_the_diagnostic_zip_is_written_and_holds_none(fields):
    """ "Late" is a word of the packaged check "P6-12 · Late Activities": it does not stop the zip."""
    raw = parse_text(files(fields)["w2.xer"], source="w2.xer")
    frames = diagnostic_frames(build_snapshot(raw), None, builtin_standards()["P6"], anonymous=True)
    text = texts_of_zip(Anonymizer.from_raws([raw]).zip_frames(frames, own_text()))
    assert "FT_TEXT" in text and names_in(text) == []


def test_a_value_of_a_field_xerscope_does_not_offer_is_searched_for_too():
    """A text field of the resources names a person: it is in the file, so no anonymous file may hold it."""
    fields = [("9", "Foreman", "RSRC", "FT_TEXT")]
    values = [("9", "1", "1", {"udf_text": MASONS})]
    raw = parse_text(with_user_fields(xer_text(PARALLEL_PLAN), fields, values), source="x.xer")
    assert MASONS in Anonymizer.from_raws([raw]).secrets_


# --- the switch "Anonymous exports" ----------------------------------------------------------------------------


def test_the_diagnostic_of_the_debug_page_holds_none(tmp_path, monkeypatch, downloads):  # noqa: F811
    at = _run(written(tmp_path), monkeypatch)
    tables = _debug_zip(at, downloads)
    assert {MASONS, FITTERS} <= set(_session_anonymizer(at).secrets_)
    assert names_in("\n".join(csv_bytes(table).decode("utf-8-sig") for table in tables.values())) == []


@pytest.mark.parametrize("anonymous", [True, False], ids=["switched on", "switched off"])
def test_the_switch_decides_whether_the_report_names_the_values(tmp_path, monkeypatch, anonymous):
    at = _run(written(tmp_path), monkeypatch)
    at.switch_page("views/report.py").run()
    at.sidebar.toggle(key="anon_exports").set_value(anonymous).run()
    at.selectbox(key="report_code_type").set_value(FIELD).run()
    at.button(key="report_build").click().run()
    _ok(at)
    fetched = at.session_state["report_built"][2]
    assert fetched.anonymised is anonymous
    assert names_in(fetched.data.decode("utf-8")) == ([] if anonymous else list(NAMES))


def test_a_text_typed_that_names_a_value_is_refused_in_the_anonymized_report(tmp_path, monkeypatch):
    at = _run(written(tmp_path), monkeypatch)
    at.switch_page("views/report.py").run()
    at.text_area[0].set_value(f"{FITTERS} is late").run()
    at.button(key="report_build").click().run()
    _ok(at)
    fetched = at.session_state["report_built"][2]
    assert fetched.data is None and "1 of your titles or comments" in fetched.refused


@pytest.mark.parametrize("anonymous", [True, False], ids=["switched on", "switched off"])
def test_the_switch_decides_whether_the_table_of_delay_analysis_names_them(
    tmp_path, monkeypatch, downloads, anonymous  # noqa: F811
):  # fmt: skip
    at = _run(written(tmp_path), monkeypatch)
    at.switch_page("views/forensics.py").run()
    at.sidebar.toggle(key="anon_exports").set_value(anonymous).run()
    at.selectbox(key="forensics_code_type").set_value(FIELD).run()
    for button in [button for button in at.button if button.label.startswith("Prepare")]:
        button.click().run()
    _ok(at)
    text = "\n".join(data.decode("utf-8-sig", errors="replace") for data in downloads.values())
    assert "start_move_d" in text  # the delays of each task, with its value
    assert {MASONS, FITTERS} & set(names_in(text)) == (set() if anonymous else {MASONS, FITTERS})
