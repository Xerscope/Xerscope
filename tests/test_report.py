"""The report: its layout file, its figures against the pages', its HTML, the page and the command.

Hand case: the project runs Monday to Friday, 8 h a day; days lost are negative. The demo series gives the
rest, each figure compared with the analysis the other pages show.
"""

import re
from dataclasses import replace

import pandas as pd
import pytest
from conftest import baseline_box, file_boxes, files_done, open_files, read_folder
from streamlit.testing.v1 import AppTest
from test_page_golden import APP
from xerkit import active, hours, snap, todo, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import evm_series
from xerscope.analysis.readings import KPI_HELP, OVERVIEW_KPI_HELP, READINGS
from xerscope.analysis.updates.forensics import half_step
from xerscope.analysis.updates.longest_path import due_soon
from xerscope.anonymize import Anonymizer
from xerscope.app.base import ui
from xerscope.app.base.session import BL_PLANNED
from xerscope.cli import main
from xerscope.report.figures import check_results, gather, without_names
from xerscope.report.html import LABELS, ROW_LIMIT, _table, render
from xerscope.report.layout import (
    LAYOUT_NAMES,
    TITLES,
    WEEK_TITLES,
    Layout,
    Section,
    builtin_layout,
    dumps_layout,
    loads_layout,
)
from xerscope.report.month import gather_month, months
from xerscope.report.month_sections import MONTH_CONTENTS
from xerscope.report.periods import PERIODS
from xerscope.report.sections import CONTENTS, Table, summary_sentences
from xerscope.store import SnapshotStore
from xerscope.viz.charts import SCURVE_PX
from xerscope.xer.parser import parse_bytes

CODES = [("M", "Discipline", "CIVIL WORKS"), ("E", "Discipline", "ELECTRICAL")]


def forecast(start: str, end: str) -> dict[str, str]:
    """The dates P6 stores for open work, from ``start`` 08:00 to ``end`` 17:00 (days of March 2026)."""
    first, last = f"2026-03-{start} 08:00", f"2026-03-{end} 17:00"
    return dict(early_start_date=first, early_end_date=last, restart_date=first, reend_date=last)


# the start of E at the close of Friday 6: before the status date of Monday 9 at 08:00, so committed for that week
# (a start at the status date itself is the next week's); no working time lies between the two instants
START_ON_FRIDAY_EVENING = dict.fromkeys(["early_start_date", "restart_date"], "2026-03-06 17:00")


def report_files(first_status: str = "2026-03-02 08:00", **work: str) -> dict[str, bytes]:
    """Two updates a week apart: M (5 d, then E 5 d) has 4 d left where 0 were planned.

    ``work``: labor unit columns given to both tasks; without them there is no SPI. ``first_status``: the
    status date of the first update; on 02 Mar at 08:00 nothing is planned yet, so it has no SPI."""
    raft, cables = dict(task_name="Pour <b>raft</b>", **work), dict(task_name="Pull cables", **work)
    plan = [
        todo("M", **hours(40), **forecast("02", "06"), **raft),
        todo("E", **hours(40), **forecast("09", "13") | START_ON_FRIDAY_EVENING, **cables),
    ]
    half_done = dict(act_start_date="2026-03-02 08:00", target_drtn_hr_cnt="40", remain_drtn_hr_cnt="32")
    late = [
        active("M", **half_done, **forecast("09", "12"), **raft),
        todo("E", **hours(40), **forecast("13", "19"), **cables),
    ]
    links = [("M", "E", "FS", 0)]
    return {
        "KRAKEN_w1.xer": xer_text(plan, links, codes=CODES, data_date=first_status).encode(),
        "KRAKEN_w2.xer": xer_text(late, links, codes=CODES, data_date="2026-03-09 08:00").encode(),
    }


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("report")
    for name, data in report_files().items():
        (out / name).write_bytes(data)
    return out


@pytest.fixture(scope="module")
def figures(folder):
    store = SnapshotStore.from_folder(folder)
    baseline = Baseline.from_snapshot(store.first)
    return gather(store, check_results(store, baseline), lambda update: baseline, "Discipline")


@pytest.fixture(scope="module")
def anonymous():
    return Anonymizer.from_raws(
        (parse_bytes(data, source=name) for name, data in report_files().items()), key=b"k" * 32
    )


# --- the layout file ------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "text",
    ["", 'a "quoted" \\ line\nand é, 日本, \t tab', "\x7f\x01", "[[section]]\nkind = 1", "'''"],
    ids=["empty", "quotes and accents", "control", "toml", "apostrophes"],
)
def test_a_saved_layout_is_read_back_unchanged(text):
    layout = Layout(text or "T", text, (Section("finish", text, text), Section("text", "Mine", text, shown=False)))
    read = loads_layout(dumps_layout(layout))
    assert (read.title, read.text, read.sections[:2]) == (layout.title, layout.text, layout.sections)
    assert loads_layout(dumps_layout(read)) == read


@pytest.mark.oracle("property")
def test_a_layout_offers_every_kind_and_prints_only_those_it_lists():
    layout = loads_layout('[report]\ntitle = "T"\n[[section]]\nkind = "finish"\n')
    assert [section.kind for section in layout.printed] == ["finish"]
    assert {section.kind for section in layout.sections} == set(WEEK_TITLES) - {"text"}
    assert layout.sections[0].title == WEEK_TITLES["finish"]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("not toml", "invalid TOML"),
        ("[report]\n", r"needs 1 to 40 \[\[section\]\]"),
        ('[[section]]\nkind = "finish"', r"needs a \[report\]"),
        ('[report]\n[[section]]\nkind = "nope"', "section 1: kind must be one of"),
        ("[report]\n[[section]]\nkind = [1]", "section 1: kind must be one of"),
        ('[report]\n[[section]]\nkind = "finish"\ntitle = 3', "section 1: title must be a text"),
        ('[report]\n[[section]]\nkind = "finish"\nshown = "no"', "shown must be true or false"),
        ('[report]\n[[section]]\nkind = "finish"\n[[section]]\nkind = "finish"', "given twice: finish"),
        ("[report]\n" + '[[section]]\nkind = "text"\n' * 41, "needs 1 to 40"),
        (b"\xff\xfe\x00", "not a text file"),
    ],
)
def test_a_wrong_layout_is_refused_with_its_place(text, said):
    with pytest.raises(ValueError, match=said):
        loads_layout(text, "mine.toml")


@pytest.mark.oracle("property")
def test_moving_a_section_keeps_every_other_in_order():
    layout = builtin_layout("weekly")
    kinds = [section.kind for section in layout.sections]
    moved = [section.kind for section in layout.moved(0, 1).sections]
    assert moved == [kinds[1], kinds[0], *kinds[2:]]
    assert layout.moved(0, -1) == layout and layout.moved(len(kinds) - 1, 1) == layout


@pytest.mark.oracle("property")
def test_changing_layout_loses_no_text():
    written = builtin_layout("weekly").with_section(3, text="on the path").with_section(9, text="a cause")
    assert (written.sections[3].kind, written.sections[9].title) == ("path", "Causes")
    changed = builtin_layout("management").keeping_texts_of(written)
    assert sorted(section.text for section in changed.sections if section.text) == ["a cause", "on the path"]
    assert next(section for section in changed.sections if section.kind == "path").text == "on the path"
    assert changed.printed[-1] == Section("text", "Causes", "a cause")  # no such section in it: added at the end


@pytest.mark.oracle("property")
def test_every_kind_has_a_title_and_a_content_and_every_builtin_layout_is_valid():
    assert {period: set(written.contents) for period, written in PERIODS.items()} == {
        period: set(titles) for period, titles in TITLES.items()
    }
    for name in LAYOUT_NAMES:
        assert builtin_layout(name).printed and not builtin_layout(name).own_words


# --- the figures ----------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_summary_says_what_a_hand_count_gives(figures):
    """M was due to end Friday 6 March; on Monday 9 it has 4 d left, so it ends Thursday 12: 4 working days
    lost, passed on to E and to the project (Friday 13 to Thursday 19 March)."""
    assert summary_sentences(figures)[0].startswith("The forecast finish is 19 Mar 2026: 4 working days lost")
    assert "Progress accounts for -4.0 wd and replanning for 0 wd." in summary_sentences(figures)
    values = figures.by_code.values.set_index("code_value")["alone_wd"].to_dict()
    assert values == {"CIVIL WORKS": -4.0}
    assert "1 of 3 commitments were kept (PPC 33 %, target 80 %)." in summary_sentences(figures)


@pytest.mark.oracle("property")
def test_due_soon_lists_open_starts_and_finishes_of_the_window():
    """Status Monday 2 March: A is due in the window (start and finish), C ends after it, D starts after it."""
    windows = {"A": ("02", "02"), "C": ("02", "27"), "D": ("30", "30")}
    tasks = [todo(code, **hours(8), **forecast(*window)) for code, window in windows.items()]
    due = due_soon(snap(tasks, [("C", "D", "FS", 0)]), 14)
    assert list(zip(due["task_code"], due["due"], strict=True)) == [("A", "Start"), ("C", "Start"), ("A", "Finish")]


@pytest.mark.oracle("property")
def test_the_report_of_the_demo_holds_the_figures_of_the_pages(sample_dir):
    store = SnapshotStore.from_folder(sample_dir)
    baseline = Baseline.from_snapshot(store.first)
    demo = gather(store, {}, lambda update: baseline, None)
    read = half_step(store[-2], store[-1])
    assert (demo.read.slip_wd, demo.read.replanning_wd) == (read.slip_wd, read.replanning_wd)
    assert [demo.spi_before, demo.spi] == evm_series(store, baseline)["spi"].tolist()[-2:]


@pytest.mark.oracle("property")
def test_a_report_without_baseline_or_code_says_so(folder):
    store = SnapshotStore.from_folder(folder)
    page = render(builtin_layout("weekly"), gather(store, check_results(store, None), lambda update: None, None))
    assert "no baseline" in page and "no task code was picked" in page


# --- the file -------------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_every_text_of_the_file_is_escaped(figures):
    layout = builtin_layout("weekly").with_section(0, title="<i>t</i>", text="<script>alert(1)</script>")
    page = render(layout, figures)
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)" in page
    assert "<b>raft" not in page and "Pour &lt;b&gt;raft" in page
    assert "<i>t</i>" not in page


@pytest.mark.oracle("property")
def test_the_file_prints_the_layout_and_opens_offline(figures):
    layout = builtin_layout("management").with_section(3, text="Decide on the crane")
    page = render(layout, figures)
    assert re.findall(r"<h2>(.*?)</h2>", page) == ["Needs attention", "Finish", "Milestones", "Decisions needed"]
    assert re.findall(r"<h2>(.*?)</h2>", render(builtin_layout("management"), figures))[-1] == "Milestones"
    assert not re.search(r"<(?:script|link|img)[^>]*(?:src|href)=", page)


@pytest.mark.oracle("property")
def test_a_long_table_says_how_many_rows_it_leaves_out():
    frame = pd.DataFrame({"task_code": [f"A{number}" for number in range(ROW_LIMIT + 3)]})
    text = _table(Table("t", frame, "none"), builtin_layout("weekly"))
    assert text.count("<tr>") == ROW_LIMIT + 1 and "3 more rows are in xerscope" in text


@pytest.mark.oracle("property")
def test_the_report_names_its_columns_as_the_app_does():
    app = {column: label for column, (label, _kind, _help) in ui.COLUMNS.items()}
    assert {column: app.get(column) for column in LABELS} == LABELS


@pytest.mark.oracle("property")
def test_the_anonymized_report_holds_no_name_of_the_files(figures, anonymous):
    layout = builtin_layout("weekly")
    named, page = render(layout, figures), render(layout, without_names(figures, anonymous.frame))
    for name in ("raft", "Pull cables", "CIVIL WORKS", "KRAKEN", "Discipline"):
        assert name in named and name not in page, name
    # a value has the code the downloads of the session give it
    value = anonymous.frame(pd.DataFrame({"code_value": ["CIVIL WORKS"]}))["code_value"].iloc[0]
    assert value.startswith("XV") and value in page and "19 Mar 2026" in page


# --- the command ----------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_command_writes_the_report(folder, tmp_path, capsys):
    out = tmp_path / "r.html"
    layout = tmp_path / "mine.toml"
    layout.write_text('[report]\ntitle = "Week 11"\n[[section]]\nkind = "code"\n', encoding="utf-8")
    assert main(["report", str(folder), "--layout", str(layout), "--code", "Discipline", "--out", str(out)]) == 0
    assert "<h1>Week 11</h1>" in out.read_text(encoding="utf-8") and "CIVIL WORKS" in out.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["report", str(folder), "--code", "Trade", "--out", str(out)])
    assert "it holds: Discipline" in capsys.readouterr().err


# --- the page -------------------------------------------------------------------------------------------


@pytest.fixture
def page(folder, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    return ran(app.switch_page("views/report.py"))


def ran(element):
    """The app rerun after an action on it or on one of its widgets, without error."""
    app = element.run()
    assert not app.exception, [error.value for error in app.exception]
    return app


def labelled(widgets, label):
    return next(widget for widget in widgets if widget.label == label)


def ticks(app):
    return [box.label for box in app.main.checkbox]


def built(app):
    ran(app.button(key="report_build").click())
    return app.session_state["report_built"][2]


def is_report_offered(app) -> bool:
    return any(button.label.startswith("Download the report") for button in app.get("download_button"))


@pytest.mark.oracle("property")
def test_a_text_typed_stays_with_its_section_when_it_moves_and_when_the_page_is_left(page):
    ran(page.text_area[1].set_value("Look at the crane"))  # the first section, after the summary
    first, second = ticks(page)[:2]
    ran(labelled(page.button, "Down").click())
    assert ticks(page)[:2] == [second, first] and page.text_area[2].value == "Look at the crane"
    ran(page.switch_page("views/ppc.py"))
    ran(page.switch_page("views/report.py"))
    assert ticks(page)[:2] == [second, first] and page.text_area[2].value == "Look at the crane"


@pytest.mark.oracle("property")
def test_a_text_typed_and_a_click_sent_together_are_both_kept(page):
    page.text_area[1].set_value("Typed, then clicked")
    ran(labelled(page.button, "Down").click())
    assert page.text_area[2].value == "Typed, then clicked"


@pytest.mark.oracle("property")
def test_the_report_built_is_the_one_on_the_page(page):
    ran(page.sidebar.toggle(key="anon_exports").set_value(False))
    ran(page.text_input[0].set_value("Week 11"))
    ran(labelled(page.checkbox, "Milestones").uncheck())
    ran(page.selectbox(key="report_code_type").set_value("Discipline"))
    text = built(page).data.decode()
    assert "<h1>Week 11</h1>" in text and "<h2>Milestones</h2>" not in text and "CIVIL WORKS" in text


@pytest.mark.oracle("property")
def test_a_report_with_the_real_names_is_not_offered_once_exports_are_anonymous(page):
    """Built with the names of the files, then "Anonymous exports" switched on: the file kept holds the real
    names, so it must be built again (SEC-04). Switched off again, it is the report asked for."""
    ran(page.sidebar.toggle(key="anon_exports").set_value(False))
    assert b"Pull cables" in built(page).data
    assert is_report_offered(page)
    ran(page.sidebar.toggle(key="anon_exports").set_value(True))
    assert not is_report_offered(page)


@pytest.mark.oracle("property")
def test_a_report_is_not_offered_once_the_baseline_has_changed(page):
    """Its figures are measured against the baseline: another one makes the file kept a stale report."""
    built(page)
    assert is_report_offered(page)
    baseline_box(page).set_value(BL_PLANNED)
    page.session_state["files_open"] = False  # the box leaves its window open
    ran(page)
    assert page.button(key="report_build") and not is_report_offered(page)


@pytest.mark.oracle("property")
def test_the_anonymized_report_refuses_a_text_that_names_the_schedule(page):
    ran(page.text_area[0].set_value("All is well"))
    fetched = built(page)
    assert fetched.anonymised and b"All is well" in fetched.data and b"CIVIL WORKS" not in fetched.data
    ran(page.text_area[0].set_value("Pull cables is late"))
    fetched = built(page)
    assert fetched.data is None and "1 of your titles or comments" in fetched.refused
    assert "Words to change: Pull cables." in fetched.refused  # the planner's own words, on the planner's screen
    ran(page.text_area[0].set_value("Pull CABLES is late"))
    fetched = built(page)
    assert fetched.data is None and "Words to change: Pull CABLES." in fetched.refused
    ran(page.sidebar.toggle(key="anon_exports").set_value(False))
    assert b"Pull CABLES is late" in built(page).data


# --- what the SPI is measured against --------------------------------------------------------------------

# the words the app gives each kind of baseline (ADR-0018; the sidebar's)
KIND_WORDS = {
    "in file": "the baseline of its file",
    "exact": "the baseline it names, from the export",
    "probable": "an uncertain baseline",
    "chosen": "a baseline chosen in the window",
    "fallback": "the fallback",
    "picked": "the baseline picked for it",
}


def context_of(page: str) -> str:
    """The line under the title of a report."""
    return re.search(r'<p class="context">(.*?)<br>', page).group(1)


def both_pages(folder, anonymous, baseline_of) -> tuple[str, str]:
    """The weekly report with each update measured against ``baseline_of(store, update)``: named, anonymised."""
    store = SnapshotStore.from_folder(folder)
    chosen = {update.source: baseline_of(store, update) for update in store}
    figures = gather(store, check_results(store, chosen[store.latest.source]), lambda u: chosen[u.source], None)
    layout = builtin_layout("weekly")
    return render(layout, figures), render(layout, without_names(figures, anonymous.frame))


WORK = dict(target_work_qty="40", remain_work_qty="40")


def written(out, files: dict[str, bytes]):
    for name, data in files.items():
        (out / name).write_bytes(data)
    return out


@pytest.fixture(scope="module")
def worked_folder(tmp_path_factory):
    """``folder`` with 40 budgeted labor hours on each task and a first status date of 04 Mar, so that both
    updates have an SPI."""
    return written(tmp_path_factory.mktemp("report_worked"), report_files("2026-03-04 08:00", **WORK))


@pytest.fixture(scope="module")
def unstarted_folder(tmp_path_factory):
    """As ``worked_folder``, the first status date on 02 Mar, when nothing is planned yet: no SPI before."""
    return written(tmp_path_factory.mktemp("report_unstarted"), report_files(**WORK))


def of_first(folder, kind: str) -> Baseline:
    """A baseline of ``kind``, built from the first of the two updates."""
    return replace(Baseline.from_snapshot(SnapshotStore.from_folder(folder).first), kind=kind)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("kind", "words"), list(KIND_WORDS.items()))
def test_the_report_says_how_its_baseline_relates_to_the_update(folder, anonymous, kind, words):
    """A probable figure must not read as an exact one (ADR-0019: marked on every page and download).
    Anonymised, the kind stays and the baseline's name goes."""
    against = of_first(folder, kind)
    named, hidden = both_pages(folder, anonymous, lambda store, update: against)
    assert f"baseline: {against.label} ({words})" in context_of(named)
    assert f"baseline: {words}" in context_of(hidden)
    assert "KRAKEN" not in context_of(hidden)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("kind", "words"), [("planned", "its planned dates"), ("fallback", "the fallback, its planned dates")]
)
def test_the_report_says_that_its_baseline_is_the_planned_dates(folder, anonymous, kind, words):
    named, hidden = both_pages(
        folder, anonymous, lambda store, update: replace(Baseline.planned(store.first), kind=kind)
    )
    assert f"({words})" in context_of(named) and f"baseline: {words}" in context_of(hidden)
    assert "KRAKEN" not in context_of(hidden)


@pytest.mark.oracle("property")
def test_the_report_says_when_there_is_no_baseline(folder, anonymous):
    for page in both_pages(folder, anonymous, lambda store, update: None):
        assert "no baseline" in context_of(page)
        assert "SPI of earlier updates" not in page


@pytest.mark.oracle("property")
def test_a_baseline_of_the_command_line_has_its_label_alone(folder, anonymous):
    against = of_first(folder, "")
    named, _ = both_pages(folder, anonymous, lambda store, update: against)
    assert context_of(named).endswith(f"baseline: {against.label}")


@pytest.mark.oracle("property")
@pytest.mark.parametrize("kind", ["probable", "chosen", "fallback"])
def test_the_report_says_when_the_spi_before_is_on_a_doubtful_baseline(worked_folder, anonymous, kind):
    """The SPI "before" is read on the baseline of the update compared with, of 04 Mar 2026."""
    before, latest = of_first(worked_folder, kind), of_first(worked_folder, "exact")
    pages = both_pages(worked_folder, anonymous, lambda store, update: before if update is store.first else latest)
    for page in pages:
        assert "–" not in " ".join(spi_card(page))
        assert f"SPI of earlier updates: {KIND_WORDS[kind]} (04 Mar 2026)" in context_of(page)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("before", "latest"), [("exact", "exact"), ("in file", "probable"), ("probable", None)])
def test_the_report_adds_nothing_on_a_sound_or_unprinted_earlier_spi(worked_folder, anonymous, before, latest):
    """An exact or in-file baseline needs no word; without a baseline for the latest update no SPI is printed."""
    chosen = (of_first(worked_folder, before), None if latest is None else of_first(worked_folder, latest))
    pages = both_pages(
        worked_folder, anonymous, lambda store, update: chosen[0] if update is store.first else chosen[1]
    )
    assert not any("SPI of earlier updates" in page for page in pages)


def spi_card(page: str) -> tuple[str, str]:
    """The value of the SPI card of a report and the words under it."""
    return re.search(r"<span>SPI \(labor units\)</span><b>(.*?)</b><span>(.*?)</span>", page).groups()


@pytest.mark.oracle("property")
def test_the_report_says_nothing_of_an_spi_before_it_does_not_print(unstarted_folder, anonymous):
    """Nothing is planned at the first status date: the card reads "– before", so there is no earlier SPI."""
    before, latest = of_first(unstarted_folder, "fallback"), of_first(unstarted_folder, "exact")
    pages = both_pages(unstarted_folder, anonymous, lambda store, update: before if update is store.first else latest)
    for page in pages:
        assert spi_card(page)[1] == "– before"
        assert "SPI of earlier updates" not in page


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("kind", "words"), [("fallback", "no labor units planned to date"), (None, "no baseline")])
def test_the_spi_card_says_why_there_is_no_spi(folder, anonymous, kind, words):
    """EV / PV without a PV: the tasks have no labor units. "no baseline" is for a report that has none."""
    against = None if kind is None else of_first(folder, kind)
    for page in both_pages(folder, anonymous, lambda store, update: against):
        assert spi_card(page) == ("–", words)


@pytest.mark.oracle("standard")
def test_every_help_of_spi_says_that_it_climbs_back_to_1_at_the_end_of_a_late_project():
    """PASEG v5.0, 10.4.9: "SPI returns to 1.0 and SV returns to $0 at the completion of every project,
    regardless of whether planned commitment dates were met or not." Overview and the reports show SPI alone."""
    helps = (
        KPI_HELP["SPI (labor units)"],
        OVERVIEW_KPI_HELP["SPI (labor units)"],
        READINGS["report_progress"].how,
    )
    assert all("climbs back to 1.00" in words and "late or not" in words for words in helps)
    assert "SV is the same gap in hours." not in KPI_HELP["Time gap"] and "SV shrinks to 0" in KPI_HELP["Time gap"]


@pytest.mark.oracle("property")
def test_a_text_typed_stays_with_its_project(tmp_path, monkeypatch):
    """ADR-0034: the anonymous export knows the names of the files loaded only, so a text written on ALPHA is not
    carried to BETA's report. It is back with ALPHA, and stays when ALPHA's next update is added."""
    weeks = ("2026-03-02 08:00", "2026-03-09 08:00", "2026-03-16 08:00")
    for code, names in (("ALPHA", ("a1", "a2", "a3")), ("BETA", ("b1", "b2"))):
        for name, data_date in zip(names, weeks, strict=False):
            text = xer_text([todo("A")], data_date=data_date, project={"proj_short_name": code})
            (tmp_path / f"{name}.xer").write_text(text, encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    for name in ("XERSCOPE_BASELINE", "XERSCOPE_DATA_LOCKED"):
        monkeypatch.delenv(name, raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run(), count=2)
    ran(app.switch_page("views/report.py"))

    def texts() -> tuple[str, str]:
        return labelled(app.text_input, "Report title").value, labelled(app.text_area, "Your summary").value

    def tick(*names: str) -> None:
        open_files(app)
        labelled(app.button, "Clear").click()  # the window offers one project at a time
        app.run()
        for box in file_boxes(app):
            if box.label.replace("\\", "").split(".xer")[0] in names:
                box.check()
        app.run()
        files_done(app)

    untouched = texts()
    ran(labelled(app.text_input, "Report title").set_value("ALPHA week 10"))
    ran(labelled(app.text_area, "Your summary").set_value("AL100 is late."))
    tick("b1", "b2")
    assert texts() == untouched
    ran(labelled(app.text_area, "Your summary").set_value("BE100 is late."))
    tick("a1", "a2", "a3")
    assert texts() == ("ALPHA week 10", "AL100 is late.")
    tick("b1", "b2")
    assert texts()[1] == "BE100 is late."


@pytest.mark.oracle("property")
def test_both_reports_say_an_unknown_longest_path_instead_of_its_changes():
    """The later update flags no activity and has a loop A -> B -> A: its path is unknown, so neither
    report lists what left the path of the update before."""
    flagged = [todo(code, driving_path_flag="Y") for code in ("A", "B")]
    loop = [("A", "B", "FS", 0), ("B", "A", "FS", 0)]
    store = SnapshotStore([snap(flagged), snap([todo("A"), todo("B")], loop, data_date="2026-03-09 08:00")])
    weekly = CONTENTS["path"](gather(store, {}, lambda update: None, None))
    assert weekly.tables == () and "later update is unknown" in weekly.paragraphs[0]
    month = gather_month(store, {}, lambda update: None, None, months(store)[-1])
    monthly = MONTH_CONTENTS["path"](month)
    assert [table.key for table in monthly.tables] == ["report_path_open", "report_next_float"]
    assert "later update is unknown" in monthly.paragraphs[0]


@pytest.mark.oracle("property")
def test_the_s_curve_keeps_the_height_its_end_labels_are_stacked_for(sample_dir):
    """viz.charts places the labels for a chart of SCURVE_PX: squeezed, "BAC" and "EAC" overprint."""
    store = SnapshotStore.from_folder(sample_dir)
    baseline = Baseline.from_snapshot(store.first)
    demo = gather_month(store, check_results(store, baseline), lambda update: baseline, None, months(store)[-1])
    page = render(builtin_layout("monthly"), demo)
    scurve = page[page.index('id="chart-progress"') :]
    assert re.search(r'"height":(\d+)', scurve).group(1) == str(SCURVE_PX)
    assert f'"height":{SCURVE_PX}' not in page[: page.index('id="chart-progress"')]
