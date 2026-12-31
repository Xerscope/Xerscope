"""Smoke test of the Streamlit UI: every page renders, key options don't crash.

Uses Streamlit's headless AppTest, so it runs the same on Linux, Windows and macOS
without a browser. It checks that pages run; test_app_parity.py checks that they show the analyses' numbers.
"""

import hashlib
import io
import json
import platform
import re
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit
from conftest import (
    P6_CORPUS_HINT,
    baseline_box,
    close_window,
    file_boxes,
    file_name,
    files_done,
    files_line,
    files_upload,
    folder_input,
    missing,
    notices,
    open_files,
    pick_project,
    project_box,
    read_folder,
    selection,
    widget_named,
)
from streamlit.testing.v1 import AppTest
from test_earned_schedule import planned, progressed
from xerkit import active, hours, todo, with_second_project, xer_text

import xerscope
from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import earned, evm_series, evm_series_on_own_baselines
from xerscope.analysis.quality.checks import CheckResult
from xerscope.analysis.updates.changelog import category_totals, changelog, summary
from xerscope.analysis.updates.progress import ppc_of_week, ppc_series
from xerscope.app.base import theme, ui
from xerscope.app.base.session import BL_EACH, BL_FILE, BL_PLANNED, data_locked, debug_page
from xerscope.app.base.theme import font_fallback_css
from xerscope.app.baseline.baseline_file import picked_folder_baseline
from xerscope.app.baseline.xml_baselines import with_names
from xerscope.app.debug.diagnostic import baseline_pointers
from xerscope.app.files import loading
from xerscope.app.page.downloads import anonymizers_built
from xerscope.csv_safe import csv_safe
from xerscope.store import SnapshotStore
from xerscope.viz.gantt import ROW_PX
from xerscope.xer import build_snapshot
from xerscope.xer.parser import parse_text

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
PAGES = [
    "views/overview.py",
    "views/gantt.py",
    "views/health.py",
    "views/audit.py",
    "views/changelog.py",
    "views/forensics.py",
    "views/earned_value.py",
    "views/milestones.py",
    "views/ppc.py",
    "views/report.py",
    "views/site_items.py",
    "views/export.py",
    "views/messages.py",
    "views/debug.py",
]


# The ten rows of Debug block 12, in the order src/xerscope/app/base/ui.py runtime_table lists them.
RUNTIME_SETTINGS = [
    "Config read",
    "Working directory (config is read here)",
    "theme.font",
    "theme.fontFaces",
    "server.enableStaticServing (fonts folder)",
    "Fonts inlined as fallback",
    "Style sheet",
    "Package",
    "Streamlit",
    "Python",
]


@pytest.fixture
def app(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def test_files_window_opens_from_the_button_reads_on_done_and_reopens_with_the_choice(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = AppTest.from_file(APP, default_timeout=120).run()
    _ok(at)
    assert not file_boxes(at) and files_line(at) == "Files · none read"
    open_files(at)
    _ok(at)
    assert len(file_boxes(at)) == 8 and folder_input(at).value == str(sample_dir)
    for box in file_boxes(at)[:2]:
        box.check()
    at.run()
    assert at.session_state["store"] is None  # ticking reads nothing: the files are read on Done
    files_done(at)
    _ok(at)
    assert not file_boxes(at) and not at.session_state["files_open"]  # Done closed the window
    assert files_line(at) == "Files · 2 files · 1 project"
    open_files(at)
    assert [box.value for box in file_boxes(at)] == [True, True] + [False] * 6


def test_widget_keys_do_not_show_the_folder_path(sample_dir, monkeypatch):
    # A widget key is written into the page as a CSS class (st-key-...). On the remote image the
    # folder is the server's and the visitor never sees it (data_locked), so no key may hold it.
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "1")
    at = open_files(read_folder(AppTest.from_file(APP, default_timeout=120).run()))
    keys = [element.key for element in [*at.checkbox, *at.button, *at.expander] if element.key]
    assert len(file_boxes(at)) == len(list(sample_dir.glob("*.xer")))
    assert keys and not [key for key in keys if str(sample_dir) in key]


@pytest.mark.oracle("property")
def test_milestone_trend_starts_on_finish_milestones_and_keeps_the_picks(app, store):
    """The page opens on the finish milestones of the latest update (critical first, at most six);
    Clear empties it; a pick survives a visit to another page."""
    from xerscope.analysis.updates.progress import milestone_codes

    app.switch_page("views/milestones.py").run()
    _ok(app)
    picker = app.multiselect(key="mta_pick")
    latest = store.latest.activities
    finish = latest[latest["is_milestone"] & ~latest["is_start_milestone"]]
    assert picker.value and set(picker.value) <= set(finish["task_code"]) and len(picker.value) <= 6
    assert len(app.get("plotly_chart")) == 1
    # "Critical milestones": the critical finish milestones, latest forecast finish first; the sample's
    # latest update also holds a finish milestone that is not critical (M3099), which the button leaves out
    critical = finish[finish["is_critical"].astype(bool)].sort_values("finish", ascending=False)
    assert "M3099" in set(finish["task_code"]) - set(critical["task_code"])
    app.button(key="mta_critical").click().run()
    _ok(app)
    assert app.multiselect(key="mta_pick").value == critical["task_code"].tolist() == ["M9999", "X4050"]
    app.button(key="mta_finish").click().run()
    assert "M3099" in app.multiselect(key="mta_pick").value
    app.button(key="mta_clear").click().run()
    _ok(app)
    assert app.multiselect(key="mta_pick").value == [] and not app.get("plotly_chart")
    picks = milestone_codes(store, open_only=True)[:2]
    app.multiselect(key="mta_pick").set_value(picks).run()
    _ok(app)
    assert len(app.get("plotly_chart")) == 1
    app.switch_page("views/overview.py").run()
    app.switch_page("views/milestones.py").run()
    _ok(app)
    assert app.multiselect(key="mta_pick").value == picks


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


def _shown(markdown: str) -> str:
    """Text as the page shows it: file text reaches Markdown escaped (ui.md_text), with its invisible joiners."""
    return markdown.replace("\\", "").replace(ui.NO_LINK, "")


def test_every_page_renders(app):
    _ok(app)
    for page in PAGES:
        app.switch_page(page).run()
        _ok(app)
        assert app.title, f"{page} rendered no title"


@pytest.fixture
def one_file_app(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run(), count=1)


@pytest.mark.parametrize(
    "page, message",
    [
        ("views/changelog.py", "Load at least two XER files to compare them."),
        ("views/forensics.py", "Load at least two updates."),
        ("views/milestones.py", "The trend needs at least two updates."),
        ("views/ppc.py", "Load at least two updates."),
    ],
)
def test_pages_comparing_updates_ask_for_two_and_show_nothing_else(one_file_app, page, message):
    """Changelog, milestone trend and PPC compare updates with each other: with one file read they
    say so and compute nothing."""
    one_file_app.switch_page(page).run()
    _ok(one_file_app)
    assert [i.value for i in one_file_app.info] == [message]
    assert not one_file_app.metric
    assert not one_file_app.dataframe
    assert not one_file_app.get("plotly_chart")


def test_earned_value_renders_with_a_single_update(one_file_app):
    """Earned value measures one update against its baseline: one file is enough, the page shows its
    six indicators, the ten of the Earned Schedule, the four of the Earned Schedule min-max and its two
    charts, and does not ask for a second update."""
    one_file_app.switch_page("views/earned_value.py").run()
    _ok(one_file_app)
    assert [m.label for m in one_file_app.metric] == [
        "Percent complete",
        "Percent scheduled",
        "SPI (labor units)",
        "SV",
        "BEI (P6 / DCMA)",
        "EAC",
        "Plan reached",
        "Time gap",
        "SPI(t)",
        "Pace (4 weeks)",
        "Pace (all updates)",
        "Planned finish",
        "Forecast finish (P6)",
        "Forecast finish (pace so far)",
        "Forecast finish (4 weeks)",
        "Forecast finish (all updates)",
        "Forecast finish (plan's pace)",
        "TSPI (planned finish)",
        "ESmin",
        "ESmax",
        "Forecast finish (ESmin)",
        "Forecast finish (ESmax)",
    ]
    assert len(one_file_app.get("plotly_chart")) == 2
    assert not any("at least two" in i.value for i in one_file_app.info)
    assert not one_file_app.warning


def _gantt_data(at) -> dict:
    """The Gantt component's data, as the browser receives it."""
    return json.loads(at.get("bidi_component")[0].proto.json)


def _group(at, key: str):
    """The pills or segmented control with ``key``."""
    return next(group for group in at.get("button_group") if group.key == key)


def _ask(at, sentence: str) -> dict[str, list[str]]:
    """Type a sentence in the Gantt's Ask field; the readings its lists offer, {word: labels}."""
    at.text_input(key="gantt_ask").set_value(sentence).run()
    _ok(at)
    lists = [box for box in at.selectbox if str(box.key).startswith("gantt_ask_slot:")]
    return {box.label: [option.rsplit(" · ", 1)[0] for option in box.options] for box in lists}


def _show_asked(at) -> set[str]:
    """Apply the readings picked; the Activity IDs then drawn."""
    at.button(key="gantt_ask_apply").click().run()
    _ok(at)
    return _drawn(at)


def _drawn(at) -> set[str]:
    return {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"}


def _toggle(at, label: str, value: bool) -> None:
    next(toggle for toggle in at.toggle if toggle.label == label).set_value(value).run()
    _ok(at)


@pytest.mark.oracle("characterization")
def test_gantt_payload_carries_the_row_size_the_height_cap_and_an_epoch_that_follows_the_filters(app):
    """The browser sizes the chart from the payload: the row height from viz.gantt, the
    cap from the page. The epoch tells it to drop the branches it kept: it moves when a word is typed
    in Ask or erased, and holds when a run changes no filter."""
    app.switch_page("views/gantt.py").run()
    data = _gantt_data(app)
    assert (data["rowPx"], data["maxHeight"]) == (ROW_PX, 760)
    assert data["height"] <= data["maxHeight"]
    start = data["openEpoch"]
    _toggle(app, "Logic links", False)
    assert _gantt_data(app)["openEpoch"] == start  # no filter changed
    app.text_input[0].set_value("critical").run()
    typed = _gantt_data(app)["openEpoch"]
    assert typed != start
    app.text_input[0].set_value("jalons civil").run()  # another sentence, the filters still on
    reworded = _gantt_data(app)["openEpoch"]
    assert reworded not in (start, typed)
    app.text_input[0].set_value("").run()
    assert _gantt_data(app)["openEpoch"] not in (start, typed, reworded)


@pytest.mark.oracle("property")
def test_the_page_opens_the_gantt_on_the_month_scale(app):
    """The scale is picked in the chart itself, so that it can be in full screen too (gantt.js: pickScale;
    browser check: scripts/gantt_check.py): the page sends the one the chart opens on, and no control of its own."""
    app.switch_page("views/gantt.py").run()
    assert _gantt_data(app)["timescale"] == "month"
    assert not [group for group in app.button_group if group.key == "gantt_timescale"]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("flagged", "p6_only", "else_recalculated"),
    [
        ({"C": "Y"}, {"C"}, {"C"}),  # P6's own path is read, whatever xerscope would recalculate
        ({}, set(), {"A", "B"}),  # none flagged: A (80 h) then B (80 h) sets the finish, C (8 h) has float
    ],
)
def test_the_gantt_keeps_the_driving_tasks_alone(tmp_path, monkeypatch, flagged, p6_only, else_recalculated):
    """Driving: on the longest path, "the sequence of driving activities that determine the project end date"
    (Oracle, About Critical Path Activities). P6's flags alone by default, and the page says when there are none."""
    tasks = [
        todo(code, **hours(length), driving_path_flag=flagged.get(code, "N"))
        for code, length in [("A", 80), ("B", 80), ("C", 8)]
    ]
    (tmp_path / "path.xer").write_text(xer_text(tasks, [("A", "B", "FS", 0)]), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/gantt.py").run()
    assert _drawn(at) == {"A", "B", "C"}
    _toggle(at, "Driving tasks only", True)
    assert _drawn(at) == p6_only
    assert any("P6 flagged no driving task" in info.value for info in at.info) == (not p6_only)
    at.radio(key="gantt_driving_source").set_value("P6, else recalculated").run()
    _ok(at)
    assert _drawn(at) == else_recalculated
    read = "flagged by P6" if flagged else "recalculated: P6 flagged none"
    counted = "1 driving task" if len(else_recalculated) == 1 else f"{len(else_recalculated)} driving tasks"
    assert any(caption.value.startswith(f"{counted} in the project ({read})") for caption in at.caption)


@pytest.mark.oracle("property")
def test_the_gantt_opens_without_a_cpm_pass_and_computes_the_driving_links_when_asked(app, monkeypatch):
    """The page's first run draws the chart without its links and schedules no update; the run the chart
    then asks for (trigger "logic", stored as gantt_logic_asked) gives the driving flags and the path."""
    from xerscope.analysis.schedule.cpm import engine

    passes = []
    scheduled = engine._recalculated

    def counted_pass(*arguments, **options):
        passes.append(1)
        return scheduled(*arguments, **options)

    monkeypatch.setattr(engine, "_recalculated", counted_pass)
    app.switch_page("views/gantt.py").run()
    _ok(app)
    first = _gantt_data(app)
    assert passes == []
    assert first["isLogicPending"] and first["hasLogic"] and first["links"] == [] and not first["isDrivingKnown"]
    app.session_state["gantt_logic_asked"] = True
    app.run()
    _ok(app)
    asked = _gantt_data(app)
    assert passes and not asked["isLogicPending"] and asked["isDrivingKnown"]
    assert asked["links"]
    app.run()  # held by the session from then on: not pending again
    assert not _gantt_data(app)["isLogicPending"]


@pytest.mark.oracle("property")
def test_a_run_stopped_while_the_gantt_computes_its_links_is_taken_up_by_the_next(app, monkeypatch):
    """A click elsewhere stops the run the chart asked for: the next run still owes the links, without the chart
    asking again; and each drawing without links carries a new request number, so that the chart can ask again."""
    from xerscope.analysis.updates import relationship_changes

    compared = relationship_changes.relationship_changes

    def stopped(*_arguments, **_options):
        raise RuntimeError("the run was stopped")

    app.switch_page("views/gantt.py").run()
    first = _gantt_data(app)["logicRequest"]
    app.run()
    assert _gantt_data(app)["logicRequest"] > first > 0  # another drawing without links: another request
    monkeypatch.setattr(relationship_changes, "relationship_changes", stopped)
    app.session_state["gantt_logic_asked"] = True
    app.run()
    assert app.exception  # stopped before anything was held
    monkeypatch.setattr(relationship_changes, "relationship_changes", compared)
    app.run()
    _ok(app)
    data = _gantt_data(app)
    assert not data["isLogicPending"] and data["links"] and data["logicRequest"] == 0
    assert "gantt_logic_asked" not in app.session_state  # served: the next series asks for its own


@pytest.mark.oracle("characterization")
def test_gantt_wbs_choice_filters_and_options(app, store):
    app.switch_page("views/gantt.py").run()
    _ok(app)
    app.session_state["gantt_logic_asked"] = True  # what the chart sends once drawn: the links are computed
    app.run()
    data = _gantt_data(app)
    tasks = [r for r in data["rows"] if r["kind"] == "task"]
    assert data["rows"][0]["id"] == "w:__project__" and data["open"] == ["w:__project__"]
    assert {r["code"] for r in tasks} >= {"C3020", "M9999"} and data["links"]  # the logic is drawn unless switched off
    app.selectbox(key="gantt_node").set_value("7003").run()  # demo WBS "CIV"
    _ok(app)
    data = _gantt_data(app)
    assert data["rows"][0]["id"] == "w:7003" and data["selected"] == "w:7003"
    assert {r["code"][0] for r in data["rows"] if r["kind"] == "task"} <= {"C", "M"}  # CIV only
    assert any(m.label == "Focus" and m.value == "CIV" for m in app.metric)
    _toggle(app, "Logic links", False)
    assert _gantt_data(app)["links"] == [] and not _gantt_data(app)["hasLogic"]
    app.multiselect[0].set_value(["Not started", "In progress", "Complete"]).run()
    assert _gantt_data(app)["open"] == ["w:7003"]  # every status ticked: nothing filtered, nothing opened
    app.multiselect[0].set_value([]).run()
    app.text_input[1].set_value("earthworks").run()  # a search opens every branch on the matches
    data = _gantt_data(app)
    assert [r["code"] for r in data["rows"] if r["kind"] == "task"] == ["C3020"]
    assert set(data["open"]) == {r["id"] for r in data["rows"] if r["kind"] == "wbs"}
    app.text_input[1].set_value("").run()
    app.selectbox(key="gantt_node").set_value("__project__").run()
    app.selectbox(key="gantt_cmp").set_value("Baseline (BL)").run()
    # the baseline outline is the file's planned dates (target_start_date, target_end_date), start before finish
    data = _gantt_data(app)
    assert data["compareLabel"] == "baseline"
    planned = store.by_label(app.selectbox(key="gantt_snap").value).activities.set_index("task_code")
    outlined = [r for r in data["rows"] if r["kind"] == "task" and r["cmp_start"] is not None]
    assert outlined
    for row in outlined:
        task = planned.loc[row["code"]]
        assert row["cmp_start"] == task["target_start_date"].strftime("%Y-%m-%dT%H:%M")
        assert row["cmp_finish"] == task["target_end_date"].strftime("%Y-%m-%dT%H:%M")
        if not row[
            "milestone"
        ]:  # a finish milestone is planned at the end of a day: P6 puts its start after its finish
            assert row["cmp_start"] <= row["cmp_finish"]
    # C3010 is planned 2026-08-31 08:00 to 2026-09-04 16:00 and finishes 2026-10-21: 47 days later on its
    # seven-day calendar. The finish shift is comparison finish minus finish, negative when late (viz/gantt.py)
    late = next(r for r in outlined if r["code"] == "C3010")
    assert (late["cmp_start"], late["cmp_finish"]) == ("2026-08-31T08:00", "2026-09-04T16:00")
    assert late["finish"] == "2026-10-21T16:00" and late["shift_wd"] == -47.0
    first = app.selectbox(key="gantt_snap").options[0]
    app.selectbox(key="gantt_snap").set_value(first).run()
    _ok(app)


@pytest.mark.oracle("property")
def test_the_gantt_filters_on_the_ask_readings_once_the_reader_shows_them(app):
    """Nothing is filtered by a sentence alone; shown, a change in a list applies at once; Show all lets go."""
    app.switch_page("views/gantt.py").run()
    everything = _drawn(app)
    readings = _ask(app, "not started in civil works")
    assert list(readings) == ["Condition", "civil works"]
    assert readings["civil works"][0] == "WBS: Civil works" and readings["civil works"][-1] == "(left out)"
    assert _drawn(app) == everything
    shown = _show_asked(app)
    assert shown and shown < everything and {code[0] for code in shown} <= {"C", "M"}
    funnel = next(line.value for line in app.caption if "Not started" in line.value and "→" in line.value)
    assert funnel.endswith(f" {len(shown)}")
    condition = next(box for box in app.selectbox if box.label == "Condition")
    condition.set_value("(left out)").run()  # left out: every task of the branch, without another click
    _ok(app)
    assert shown < _drawn(app)
    app.button(key="gantt_ask_clear").click().run()
    _ok(app)
    assert app.text_input(key="gantt_ask").value == "" and _drawn(app) == everything


@pytest.mark.oracle("property")
def test_the_ask_field_names_the_words_it_leaves_out_and_never_picks_a_close_one(app):
    app.switch_page("views/gantt.py").run()
    everything = _drawn(app)
    assert _ask(app, "xyzzy") == {}
    assert any("Not found in this schedule, left out: **xyzzy**" in m.value for m in app.markdown)
    readings = _ask(app, "commisionning")
    assert "WBS: Commissioning" in readings["Not found: “commisionning”. Did you mean"]
    assert app.selectbox(key="gantt_ask_slot:0").value == "(left out)"
    assert app.button(key="gantt_ask_apply").disabled and _drawn(app) == everything


@pytest.mark.parametrize("std", ["P6", "DCMA", "INTEGRITY"])
@pytest.mark.parametrize("baseline", ["Planned dates in each file (target_*)", "None"])
def test_health_standards_and_baselines(app, std, baseline):
    baseline_box(app).set_value(baseline).run()
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value(std).run()  # segmented control
    _ok(app)
    assert app.dataframe[0].value["status"].notna().all()


def test_integrity_page_states_its_purpose(app):
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value("P6").run()
    assert not any("Integrity answers one question" in c.value for c in app.caption)
    app.get("button_group")[0].set_value("INTEGRITY").run()
    _ok(app)
    purpose = [_shown(c.value) for c in app.caption if "Integrity answers one question" in c.value]
    assert purpose and "Schedule Project Log" in purpose[0] and "reschedule in P6 (F9)" in purpose[0]
    summary = app.dataframe[0].value
    assert list(summary["id"]) == [f"INT-0{n}" for n in range(1, 9)]


def test_health_lists_culprits_of_every_check(app):
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value("P6").run()
    _ok(app)
    summary = app.dataframe[0].value
    listed = summary.loc[summary["flagged"] > 0]
    # one table per check that flags something, holding exactly the flagged items
    tables = {e.label.split(" · ")[0].split()[-1]: e for e in app.expander if "target" in e.label}
    for _, row in listed.iterrows():
        frames = tables[row["id"]].dataframe
        assert frames and len(frames[-1].value) == row["flagged"], row["id"]


def test_health_compares_counts_typed_from_a_p6_report(app):
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value("P6").run()

    def report():
        return next(u for u in app.file_uploader if u.key == "report_csv_P6")

    report().set_value(("report.csv", b"id,found,total\nP6-01,99999,99999\n", "text/csv")).run()
    _ok(app)
    assert [e.value for e in app.error] == ["1 of 1 checks differ from the report"]
    compared = next(d.value for d in app.dataframe if "match" in d.value.columns)
    row = compared.iloc[0]  # xerscope's own counts, typed back as the report
    text = f"id,found,total\nP6-01,{row['found']},{row['total']}\n".encode()
    report().set_value(("report.csv", text, "text/csv")).run()
    _ok(app)
    assert not app.error and [s.value for s in app.success] == ["All 1 checks match the report"]
    # a count the report writes "n/a" is a blank one: not compared, and the other lines still are
    report().set_value(("report.csv", text + b"P6-02,n/a,NA\n", "text/csv")).run()
    _ok(app)
    assert not app.error and [s.value for s in app.success] == ["All 1 checks match the report"]


def test_earned_value_needs_hours_and_baseline(app):
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    assert app.metric[0].label == "Percent complete"
    baseline_box(app).set_value("None").run()
    _ok(app)
    assert any("Choose a baseline" in i.value for i in app.info)


def _costs(at, on: bool):
    at.sidebar.checkbox(key="costs").set_value(on).run()
    _ok(at)
    return at


def _caption_texts(at):
    return [c.value for c in at.caption]


def test_earned_value_shows_the_labour_units_spi_first_while_costs_are_off(app):
    """The demo schedules carry hours, no cost: the labour units index leads and no caption mentions costs."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    labels = [m.label for m in app.metric]
    assert "SPI" not in labels
    assert labels.index("SPI (labor units)") == labels.index("Percent scheduled") + 1
    labour = next(m for m in app.metric if m.label == "SPI (labor units)")
    assert "Schedule Performance Index - Labor Units" in labour.help
    assert not any("Costs ignored" in text for text in _caption_texts(app))


def test_earned_value_shows_the_cost_spi_first_and_the_labour_units_one_second_when_costs_are_on(app):
    """No cost in the demo schedules: the cost SPI reads n/a and the labour units index stays."""
    app.switch_page("views/earned_value.py").run()
    _costs(app, True)
    labels = [m.label for m in app.metric]
    assert labels.index("SPI") + 1 == labels.index("SPI (labor units)")
    cost = next(m for m in app.metric if m.label == "SPI")
    assert cost.value == "n/a — no cost in the baseline"
    assert "EV cost / PV cost" in cost.help and "Schedule Performance Index" in cost.help


def test_earned_value_bei_help_states_the_two_populations(app):
    """P6-13 divides by every baseline task (no 'due' step); DCMA-14 by the tasks due, a task without a
    baseline finish counted as due (fourteen_point.dcma_14_bei)."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    bei = next(m for m in app.metric if m.label == "BEI (P6 / DCMA)")
    assert "P6 (P6-13): completed / every baseline task" in bei.help
    assert "no baseline finish = due" in bei.help.split("DCMA (DCMA-14)")[1]


def _banner(at) -> str:
    return at.button(key="context_banner").label.replace("\\", "")


def test_earned_value_says_each_update_is_read_on_its_own_planned_dates(app):
    """With the planned dates as baseline, every update is measured against its own: the page says so, and
    leaves none blank."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    assert not any("against its own planned dates (`target_*`)" in text for text in _caption_texts(app))
    baseline_box(app).set_value(BL_PLANNED)
    app.session_state["files_open"] = False
    app.run()
    _ok(app)
    legend = [text for text in _caption_texts(app) if "against its own planned dates (`target_*`)" in text]
    assert len(legend) == 1 and "Left blank" not in legend[0]


@pytest.mark.oracle("standard")
def test_the_gantt_marks_the_cpli_of_planned_dates_for_review(app):
    """docs/standards.md, DCMA-13: on the planned dates of the file the CPLI is 1.00 by construction, status
    info; the card says "for review" and its help gives the check's reason, as Schedule health does."""
    app.switch_page("views/gantt.py").run()
    baseline_box(app).set_value(BL_PLANNED)
    app.session_state["files_open"] = False
    app.run()
    _ok(app)
    cpli = next(metric for metric in app.metric if metric.label == "CPLI")
    assert (cpli.value, cpli.delta) == ("1.00", "for review")
    assert "by construction" in cpli.proto.help


@pytest.mark.parametrize(
    ("status", "value", "shown", "delta"),
    [
        ("pass", 1.10, "1.10", ""),
        ("pass", 0.95, "0.95", ""),
        ("fail", 0.949, "0.95", "below 0.95"),
        ("info", 0.90, "0.90", "for review"),  # a value that measures nothing is not flagged
        ("n/a", None, "–", ""),
    ],
)
@pytest.mark.oracle("standard")
def test_the_gantt_shows_what_the_check_decided_of_an_index(app, monkeypatch, status, value, shown, delta):
    def decided(metric, *args):
        return CheckResult(metric, status, value, note="the reason of the check")

    monkeypatch.setattr("xerscope.app.page.cache.metric_result", decided)
    app.switch_page("views/gantt.py").run()
    _ok(app)
    for label in ("BEI", "CPLI"):
        card = next(metric for metric in app.metric if metric.label == label)
        assert (card.value, card.delta) == (shown, delta)
        assert "the reason of the check" in card.proto.help


def test_the_context_banner_states_each_setting_and_follows_its_changes(app, store):
    """Projects, data date of the update shown, baseline, EV basis, costs, files: each change shows."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    first = store.labels[0].split(" · ")[0]
    code = store.latest.project_code
    assert _banner(app) == (
        f"{code} · status date {ui.fmt_date(store.latest.data_date)} · BL update {first} (the window's choice) · "
        "EV budgeted, planned dates · costs off · 8 files · 1 project"
    )
    app.selectbox(key="ev_snap").set_value(store.labels[2]).run()
    assert f"status date {ui.fmt_date(store[2].data_date)} ·" in _banner(app)
    baseline_box(app).set_value(BL_PLANNED)
    assert " · BL planned dates (the window's choice) · " in _banner(app)
    baseline_box(app, "ev_basis").set_value("at_completion_current")
    assert " · EV at completion, current dates · " in _banner(app)
    app.session_state["files_open"] = False  # baseline_box leaves the window open
    _costs(app.run(), True)
    assert " · costs on · " in _banner(app)
    assert (
        f"Status date of the update shown: {ui.fmt_date(store[2].data_date)}" in app.button(key="context_banner").help
    )


def test_the_context_banner_counts_the_files_read_and_opens_the_window(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run(), count=3)
    _ok(at)
    assert _banner(at).endswith(" · 3 files · 1 project")
    at.button(key="context_banner").click().run()
    assert at.session_state["files_open"] and file_boxes(at)


def _costed_week(tmp_path, cost: str = "5000"):
    """A (cost 5000, 50 % complete) over Mon-Fri, data date Wednesday 08:00: PV cost 5000 x 0.4 = 2000,
    EV cost 5000 x 0.5 = 2500, SPI 1.25; the labour units index (40 h x 0.5 / 40 h x 0.4) is the same here.
    A second assignment without cost makes the count 1 of 2."""
    week = dict(
        target_start_date="2026-03-02 08:00",
        target_end_date="2026-03-06 17:00",
        early_start_date="2026-03-02 08:00",
        early_end_date="2026-03-06 17:00",
    )
    tasks = [
        active(
            "A", target_work_qty="40", remain_work_qty="20", target_drtn_hr_cnt="40", remain_drtn_hr_cnt="20", **week
        )
    ]
    assign = [
        dict(task_code="A", rsrc_id="R1", rsrc_type="RT_Labor", target_qty="40", target_cost=cost),
        dict(task_code="A", rsrc_id="R2", rsrc_type="RT_Labor", target_qty="0", target_cost="0"),
    ]
    (tmp_path / "w1.xer").write_text(xer_text(tasks, assign=assign, data_date="2026-03-04 08:00"))


def _ev_table(at):
    return next(d.value for d in at.dataframe if "measure" in d.value.columns).set_index("measure")


def test_earned_value_cost_spi_from_a_file_with_costs(tmp_path, monkeypatch):
    _costed_week(tmp_path)
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/earned_value.py").run()
    _costs(at, True)
    assert next(m for m in at.metric if m.label == "SPI").value == "1.25"
    assert not any("Costs ignored" in text for text in _caption_texts(at))
    table = _ev_table(at)
    assert table.loc["BAC cost"].iloc[-1] == "5,000.0"
    assert table.loc["PV cost"].iloc[-1].startswith("2,000.0")
    assert table.loc["EV cost"].iloc[-1].startswith("2,500.0")
    assert table.loc["SPI", "P6 column"] == "Schedule Performance Index"
    assert table.loc["SPI"].iloc[-1] == "2,500.0 / 2,000.0 = 1.25"


def test_earned_value_hides_every_cost_figure_while_costs_are_off(tmp_path, monkeypatch):
    _costed_week(tmp_path)
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/earned_value.py").run()
    _ok(at)
    labour = next(m for m in at.metric if m.label == "SPI (labor units)")
    assert labour.value == "1.25"
    assert [m.label for m in at.metric].index("SPI (labor units)") == 2
    assert (
        "Costs ignored: 1 of 2 assignments carry a cost in the file (resource prices). "
        "Turn on Costs in the sidebar to see P6's cost SPI."
    ) in _caption_texts(at)
    table = _ev_table(at)
    assert not [name for name in table.index if "cost" in name.lower() or name == "SPI"]
    for frame in (d.value for d in at.dataframe):
        assert not [c for c in frame.columns if "cost" in str(c).lower()]
        assert "SPI" not in frame.columns


def test_earned_value_hours_do_not_depend_on_the_costs_in_the_file(tmp_path):
    """Same schedule with and without prices: hours, PV, EV and SPI are the same per activity and per update."""
    results = []
    for cost in ("5000", "0"):
        _costed_week(tmp_path, cost)
        snapshot = build_snapshot(parse_text((tmp_path / "w1.xer").read_text(), source="w1.xer"))
        baseline = Baseline.from_snapshot(snapshot)
        results.append((earned(snapshot, baseline), evm_series(SnapshotStore([snapshot]), baseline)))
    columns = ["bl_labor_hr", "pv_hr", "ev_hr"]
    pd.testing.assert_frame_equal(results[0][0][columns], results[1][0][columns])
    series = ["bac_hr", "pv_hr", "ev_hr", "ac_hr", "etc_hr", "eac_hr", "spi"]
    pd.testing.assert_frame_equal(results[0][1][series], results[1][1][series])
    assert results[0][1]["ev_cost"].iloc[0] == 2500 and results[1][1]["ev_cost"].iloc[0] == 0


def test_earned_value_warns_when_a_wbs_computes_its_etc_with_a_performance_factor(tmp_path, monkeypatch):
    """Two WBS, one on remaining units and one on PF = 1: the calculation table counts 1 / 1 and
    the warning names the second."""
    wbs = [
        {
            "wbs_id": code,
            "proj_id": "1",
            "wbs_short_name": code,
            "wbs_name": code,
            "proj_node_flag": "N",
            "parent_wbs_id": "",
            "seq_num": "1",
            "ev_compute_type": "EC_Cmp_pct",
            "ev_etc_compute_type": etc,
            "ev_etc_user_value": "1",
        }
        for code, etc in (("WREM", "EE_Rem_hr"), ("WPF", "EE_PF_1"))
    ]
    labour = {"target_start_date": "2026-03-02 08:00", "target_end_date": "2026-03-13 17:00"}
    tasks = [
        todo("A", wbs_id="WREM", target_work_qty="80", remain_work_qty="80", **labour),
        todo("B", wbs_id="WPF", target_work_qty="40", remain_work_qty="40", **labour),
    ]
    (tmp_path / "w1.xer").write_text(xer_text(tasks, wbs=wbs))
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/earned_value.py").run()
    _ok(at)
    table = next(d.value for d in at.dataframe if "measure" in d.value.columns).set_index("measure")
    assert table.loc["ETC technique"].iloc[-1] == "PF = 1: 1 WBS · remaining units: 1 WBS"
    warnings = [text for text in notices(at.main, "warning") if "performance factor" in text]
    assert len(warnings) == 1 and "1 WBS with a performance factor" in warnings[0] and "WPF" in warnings[0]
    assert "WREM" not in warnings[0]


def test_earned_value_shows_the_cpi_beside_ev_per_ac_on_baselined_work(app):
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    table = next(d.value for d in app.dataframe if "measure" in d.value.columns).set_index("measure")
    assert table.loc["CPI (labor units)", "P6 column"] == "Cost Performance Index - Labor Units"
    ev, ac, cpi = (
        float(n.replace(",", "")) for n in re.findall(r"[\d,]+\.\d+", table.loc["CPI (labor units)"].iloc[-1])
    )
    assert cpi == pytest.approx(ev / ac, abs=0.005)
    assert "not a P6 column" in table.loc["EV / AC (baselined work)", "P6 column"]


@pytest.mark.oracle("property")
def test_ev_calculation_rows_add_up_as_shown(app, store):
    """The operands shown, one decimal, give the result shown to the last digit: an
    independently rounded pair could otherwise read 186,420 − 186,110 = +311. The BAC, PV, EV, AC
    and ETC rows are read against each update's own planned dates."""
    app.switch_page("views/earned_value.py").run()
    baseline_box(app).set_value(BL_PLANNED)
    app.session_state["files_open"] = False
    app.run()
    series = evm_series_on_own_baselines(store, Baseline.planned)
    for label in app.selectbox(key="ev_snap").options:
        app.selectbox(key="ev_snap").set_value(label).run()
        table = next(d.value for d in app.dataframe if "measure" in d.value.columns).set_index("measure")
        shown = table.iloc[:, -1]
        numbers = {
            measure: [float(n.replace(",", "")) for n in re.findall(r"[+-]?[\d,]+\.\d+", text)]
            for measure, text in shown.items()
        }
        point = series.iloc[store.labels.index(label)]
        assert numbers["BAC"] == [pytest.approx(point["bac_hr"], abs=0.05)], label
        assert numbers["PV"] == [pytest.approx(point["pv_hr"], abs=0.05), pytest.approx(point["pv_pct"], abs=0.05)], (
            label
        )
        assert numbers["EV"] == [pytest.approx(point["ev_hr"], abs=0.05), pytest.approx(point["ev_pct"], abs=0.05)], (
            label
        )
        assert numbers["AC"] == [pytest.approx(point["ac_hr"], abs=0.05)], label
        assert numbers["ETC"] == [numbers["EAC"][1]], label
        assert numbers["AC"] == [numbers["EAC"][0]], label
        ev, pv, sv = numbers["SV"]
        assert sv == pytest.approx(ev - pv, abs=0.1 + 1e-9), label
        ac, etc, eac = numbers["EAC"]
        assert eac == pytest.approx(ac + etc, abs=0.1 + 1e-9), label
        if shown["SPI (labor units)"].endswith("–"):
            continue
        ev, pv, spi = numbers["SPI (labor units)"]
        assert len(shown["SPI (labor units)"].rsplit(".", 1)[-1]) == 2  # SPI to 2 decimals, as BEI and EV / AC
        assert spi == pytest.approx(ev / pv, abs=0.005), label


@pytest.mark.oracle("property")
def test_changelog_and_ppc_pick_weeks(app, store):
    """The Changelog compares the two picked updates, not the default pair or the first update; the
    PPC page reads the week picked, not the last one. Expected tables come from the analysis layer
    called on the picked snapshots, and must differ from what the default pick would show."""
    app.switch_page("views/changelog.py").run()
    labels = store.labels  # To lists labels[1:], From the updates before To (#369)
    app.selectbox(key="cl_new").set_value(labels[4]).run()
    app.selectbox(key="cl_old").set_value(labels[1]).run()
    _ok(app)

    def categories_between(old_index: int, new_index: int) -> pd.DataFrame:
        log = changelog(store.by_label(labels[old_index]), store.by_label(labels[new_index]))
        return category_totals(summary(log))

    expected = categories_between(1, 4)
    assert not expected.equals(categories_between(3, 4)), "the previous update must read differently"
    assert not expected.equals(categories_between(0, 4)), "the first update must read differently"
    page_categories = next(d.value for d in app.dataframe if list(d.value.columns) == ["category", "total", "kinds"])
    pd.testing.assert_frame_equal(
        page_categories.reset_index(drop=True), expected.reset_index(drop=True), check_dtype=False
    )

    app.switch_page("views/ppc.py").run()
    picked = app.selectbox(key="ppc_week").options[2]
    app.selectbox(key="ppc_week").set_value(picked).run()
    _ok(app)
    weeks = ppc_series(store, True, None)
    picked_week = ppc_of_week(weeks, store.labels.index(picked))
    last_week = ppc_of_week(weeks, len(store) - 1)
    assert ui.fmt_number(picked_week["ppc_week"], "{:.0f} %") != ui.fmt_number(last_week["ppc_week"], "{:.0f} %")
    shown = {metric.label: metric.value for metric in app.metric}
    assert shown["PPC W/W−1"] == ui.fmt_number(picked_week["ppc_week"], "{:.0f} %")
    assert shown["Starts kept"] == f"{picked_week['starts_kept']} / {picked_week['starts_committed']}"
    assert shown["Finishes kept"] == f"{picked_week['finishes_kept']} / {picked_week['finishes_committed']}"


def _anonymised_extract(at):
    """Build the anonymised extract on the Export page; return its file names and the new project codes."""
    at.switch_page("views/export.py").run()
    at.button(key="anon_build").click().run()
    _ok(at)
    archive = zipfile.ZipFile(io.BytesIO(at.session_state["anon_extract"][2].data))
    codes = next(iter(at.session_state["_anonymizers"][1].values())).codes["P"]
    return archive.namelist(), codes


@pytest.mark.oracle("property")
def test_the_anonymised_baseline_is_named_after_the_project_picked_in_the_file(tmp_path, monkeypatch):
    """Of a file of two projects, the one picked in the window is read, not the one with more tasks."""
    data, other = tmp_path / "data", tmp_path / "baseline"
    data.mkdir()
    other.mkdir()
    (data / "w1.xer").write_text(xer_text([todo("A")]), encoding="utf-8")
    small = xer_text([todo("Z")], data_date="2026-01-05 08:00", project={"proj_short_name": "SMALL"})
    (other / "bl.xer").write_text(
        with_second_project(small, "BIG", ["A", "B"], data_date="2026-02-02 08:00"), encoding="utf-8"
    )
    at = _run(data, monkeypatch, baseline=other / "bl.xer")
    at.session_state["bl_file_project"] = "1"
    at.run()
    names, codes = _anonymised_extract(at)
    assert f"{codes['SMALL']}_2026-01-05.xer" in names


@pytest.mark.oracle("property")
def test_a_baseline_without_tasks_in_an_export_leaves_the_extract_built(tmp_path, monkeypatch):
    """A P6 XML export holds every baseline ticked at the export; one with no activity has no header to read,
    and is written without a date in its name."""
    from file_projects import two_projects
    from pmxmlkit import activity, baseline, pmxml_bytes

    task = activity("A", "11", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40)
    baselines = [baseline("370", "BL-1", [task]), baseline("380", "BL-2", [])]
    data = tmp_path / "data"
    data.mkdir()
    update = two_projects(pointer="370", with_baseline=False, data_date="2026-03-02 08:00")
    (data / "w1.xer").write_text(update, encoding="utf-8")
    (tmp_path / "export.xml").write_bytes(pmxml_bytes(baselines, current_baseline="370"))
    at = _run(data, monkeypatch, baseline=tmp_path / "export.xml")
    names, _codes = _anonymised_extract(at)
    assert len(names) == 3


def test_the_app_skips_a_file_without_a_status_date(tmp_path, monkeypatch):
    """The app's boundary: such a file never reaches the weekly pages (ppc_series copes with it
    for a SnapshotStore built in code). The window refuses it, and the read skips one it is given."""
    from xerscope.app.base.reading import store_of

    task = todo("A", early_end_date="2026-03-05 17:00")
    undated = xer_text([task], data_date="", project={"plan_start_date": ""})
    (tmp_path / "w1.xer").write_text(xer_text([task], data_date="2026-03-02 08:00"), encoding="utf-8")
    (tmp_path / "w2.xer").write_text(undated, encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    dated, refused = file_boxes(at)
    assert refused.disabled and "no status date" in refused.label
    dated.check()
    files_done(at).switch_page("views/ppc.py").run()
    _ok(at)
    assert [snapshot.source for snapshot in at.session_state["store"]] == ["w1.xer"]
    _store, errors = store_of([("w2.xer", build_snapshot(parse_text(undated, source="w2.xer")))])
    assert errors == ["w2.xer: no status date (PROJECT.last_recalc_date); the file is skipped"]


def test_empty_state_explains_what_to_do_under_the_page_title(monkeypatch):
    monkeypatch.delenv("XERSCOPE_DATA", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    _ok(at)
    assert any("xerscope sample" in i.value for i in at.info)
    assert [title.value for title in at.title] == ["Overview"]
    at.switch_page("views/debug.py").run()
    _ok(at)
    assert [title.value for title in at.title] == ["Debug"] and any("xerscope sample" in i.value for i in at.info)


def _run(data_dir, monkeypatch, baseline=None):
    monkeypatch.setenv("XERSCOPE_DATA", str(data_dir))
    if baseline is None:
        monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    else:
        monkeypatch.setenv("XERSCOPE_BASELINE", str(baseline))
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def test_debug_says_which_scheduling_options_differ_between_the_update_and_its_baseline_file(tmp_path, monkeypatch):
    """The update is scheduled with total float = start float (FT_SS); its baseline file writes no float
    type, so P6's default applies (FT_FF). The Debug page names float_type as differing, and nothing
    else. With the update's own options in the baseline file, it says every option is the same."""
    data, other = tmp_path / "data", tmp_path / "baseline"
    data.mkdir()
    other.mkdir()
    (data / "w1.xer").write_text(xer_text([todo("A")], sched={"sched_float_type": "FT_SS"}), encoding="utf-8")

    def debug_page(baseline_sched):
        (other / "bl.xer").write_text(xer_text([todo("A")], sched=baseline_sched), encoding="utf-8")
        at = _run(data, monkeypatch, baseline=other / "bl.xer")
        at.switch_page("views/debug.py").run()
        _ok(at)
        return at

    at = debug_page({"sched_retained_logic": "Y"})
    assert any(
        text.startswith("1 schedule option not as in the baseline") and "float_type. " in text
        for text in notices(at.main, "warning")
    )
    at = debug_page({"sched_float_type": "FT_SS"})
    assert not any("not as in the baseline" in w.value for w in at.warning)
    assert any("the same value applied for every option" in c.value for c in at.caption)


def test_gantt_filters_by_p6_activity_code_values_or_text(app, tmp_path, monkeypatch):
    """Two steps: the code type, then values picked from the suggestions (exact, as P6's
    "equals") or text typed (every value containing it, as "contains")."""
    app.switch_page("views/gantt.py").run()
    assert not [box for box in app.selectbox if box.label == "Task code (P6 activity code)"]  # the demo has no codes

    codes = [("A", "Zone", "B1/L1"), ("B", "Zone", "B1/L2"), ("C", "Zone", "B2"), ("D", "Zone", "B1")]
    tasks = [todo(code) for code in "ABCD"]
    (tmp_path / "codes.xer").write_text(xer_text(tasks, codes=codes), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/gantt.py").run()
    _ok(at)
    code_type = next(box for box in at.selectbox if box.label == "Task code (P6 activity code)")
    assert code_type.value is None  # nothing picked by default
    code_type.set_value("Zone").run()
    search = at.multiselect(key="gantt_code_values:Zone")
    labels = search.options

    def shown(picks):
        search.set_value(picks).run()
        _ok(at)
        return {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"}

    b1 = next(label for label in labels if label.split(" · ")[0] == "B1")  # path · description
    assert shown([b1]) == {"D"}  # picked value: exactly B1, not its sub-values L1, L2
    assert shown(["l"]) == {"A", "B"}  # typed text: values L1, L2 (case ignored)


def _app_on_two_disciplines(tmp_path, monkeypatch):
    """The update of ``test_evm_code_filter`` (Friday 03-13 17:00) against its plan, given as the baseline
    file. Whole project: BAC 200, PV 200, EV 120. CIV (A, B): BAC 80, PV 80, EV 60."""
    from test_evm_code_filter import DISCIPLINE, PLAN, WEEK_1, WEEK_2

    done_or_not = {"A": 100, "B": 50, "C": 50, "E": 100}
    plan = [planned(code, *dates) for code, dates in PLAN.items()]
    update = [
        progressed(task, done_or_not[task["task_code"]]) if task["task_code"] in done_or_not else task for task in plan
    ]
    codes = [(code, "Discipline", value) for code, value in DISCIPLINE.items()]
    data, other = tmp_path / "data", tmp_path / "baseline"
    data.mkdir()
    other.mkdir()
    (other / "plan.xer").write_text(xer_text(plan, data_date=WEEK_1[0]), encoding="utf-8")
    (data / "w2.xer").write_text(xer_text(update, codes=codes, data_date=WEEK_2[1]), encoding="utf-8")
    return _run(data, monkeypatch, baseline=other / "plan.xer")


def _pick_discipline(at, key_prefix: str, text: str) -> None:
    next(box for box in at.selectbox if box.label == "Task code (P6 activity code)").set_value("Discipline").run()
    at.multiselect(key=f"{key_prefix}_code_values:Discipline").set_value([text]).run()
    _ok(at)


def test_earned_value_on_a_task_code_counts_the_tasks_of_its_values(tmp_path, monkeypatch):
    """Whole project: 120 / 200 = 60.0 % complete, SPI 120 / 200 = 0.60, BEI 2 complete / 5 due = 0.40.
    On CIV: 60 / 80 = 75.0 %, SPI 60 / 80 = 0.75, BEI 1 / 2 = 0.50, and the page says what it is filtered on."""
    at = _app_on_two_disciplines(tmp_path, monkeypatch)
    at.switch_page("views/earned_value.py").run()
    _ok(at)

    def card(label: str) -> str:
        return next(metric.value for metric in at.metric if metric.label == label)

    assert (card("Percent complete"), card("SPI (labor units)")) == ("60.0 %", "0.60")
    assert card("BEI (P6 / DCMA)") == "0.40 / 0.40"
    _pick_discipline(at, "ev", "CIV")
    assert (card("Percent complete"), card("SPI (labor units)")) == ("75.0 %", "0.75")
    assert card("BEI (P6 / DCMA)") == "0.50 / 0.50"
    assert any(text.startswith("Filtered on Discipline") for text in _caption_texts(at))


def test_earned_value_shows_the_date_the_plan_is_reached_and_the_gap_in_days(tmp_path, monkeypatch):
    """Friday 03-13 17:00. Whole project, EV 120 h: the plan held them from Friday 03-06 17:00 to Monday
    03-09 08:00, the end of that stretch is the date reached: 09 Mar, 4 d 9 h before the status date,
    shown -4 cal. d. On CIV, EV 60 h, reached on Wednesday 03-11 at 13:00: 11 Mar, 2 d 4 h before, shown -2 cal. d,
    SPI(t) 7.5 / 10 = 0.750."""
    at = _app_on_two_disciplines(tmp_path, monkeypatch)
    at.switch_page("views/earned_value.py").run()
    _ok(at)

    def card(label: str) -> str:
        return next(metric.value for metric in at.metric if metric.label == label)

    assert (card("Plan reached"), card("Time gap")) == ("09 Mar 2026", "-4 cal. d")
    _pick_discipline(at, "ev", "CIV")
    assert (card("Plan reached"), card("Time gap"), card("SPI(t)")) == ("11 Mar 2026", "-2 cal. d", "0.750")


def test_earned_value_shows_the_spi_of_the_last_four_weeks_and_the_forecast_finish(tmp_path, monkeypatch):
    """The six weekly updates of ``test_evm_weekly``, which all name one baseline of a P6 XML export, plan 1 (four
    weeks of 40 h, ending Friday 03-20). At the last one, Friday 03-27: 140 h earned of 160, SPI 0.88 since the
    start. Over the four weeks from the update of 02-27: 120 h earned for 120 planned, SPI 1.00; 15 working days
    of plan gained (2.5 to 17.5) in 20: pace 0.75. 2.5 days are left: 3.33 at that pace, Thursday 04-02. Every
    week read is in the window: the forecast at the pace of all updates is the same date."""
    from pmxmlkit import activity, baseline, pmxml_bytes
    from test_evm_weekly import FRIDAYS, PLAN_1, PROGRESS, tasks_at

    monkeypatch.setattr("pmxmlkit.EXCEPTIONS", [])  # Monday to Friday, without the half Saturday of the kit
    activities = [
        activity(code, str(number), f"{start.replace(' ', 'T')}:00", f"{finish.replace(' ', 'T')}:00", 40)
        for number, (code, (start, finish)) in enumerate(PLAN_1.items())
    ]
    (tmp_path / "export.xml").write_bytes(pmxml_bytes([baseline("370", "BL-1", activities)], current_baseline="370"))
    for index, (friday, percents) in enumerate(zip(FRIDAYS, PROGRESS, strict=True)):
        update = xer_text(tasks_at(PLAN_1, percents), data_date=friday, project={"sum_base_proj_id": "370"})
        (tmp_path / f"w{index}.xer").write_text(update, encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    baseline_box(at).set_value(BL_EACH)
    at.session_state["files_open"] = False
    at.switch_page("views/earned_value.py").run()
    _ok(at)

    def card(label: str) -> str:
        return next(metric.value for metric in at.metric if metric.label == label)

    assert (card("SPI (labor units)"), card("SPI (4 weeks)")) == ("0.88", "0.46")  # test_week_by_week.py
    spi = next(metric for metric in at.metric if metric.label == "SPI (labor units)")
    assert re.fullmatch(r"[+-]\d\.\d\d", spi.delta), spi.delta  # one plan in both updates: the change is read
    assert card("Planned finish") == "20 Mar 2026"
    assert (card("Forecast finish (4 weeks)"), card("Forecast finish (all updates)")) == ("02 Apr 2026", "02 Apr 2026")
    # 15 days of plan gained in the 20 of the four weeks, the same since the first update: pace 0.75
    assert "Last 4 weeks: read from the update of 27 Feb 2026, 4 updates since." in _caption_texts(at)
    assert (card("Pace (4 weeks)"), card("Pace (all updates)")) == ("0.75", "0.75")
    # the first week opens on the update of 02-20, before the plan starts
    not_summed = "A week is not summed when it opens on an update without a baseline, or before the plan starts."
    assert f"All updates: 4 of 5 weeks read. {not_summed}" in _caption_texts(at)
    # the planned finish, 03-20, is passed: no pace holds it
    assert card("TSPI (planned finish)") == "–"
    # the update of 03-06: 7.5 of the plan's 20 days reached in 10, 12.5 left for 10: TSPI 1.25; no update
    # 28 days before it: no window
    third = at.selectbox(key="ev_snap").options[2]
    at.selectbox(key="ev_snap").set_value(third).run()
    _ok(at)
    assert card("TSPI (planned finish)") == "1.25" and "SPI (4 weeks)" not in [metric.label for metric in at.metric]
    assert f"All updates: 1 of 2 weeks read. {not_summed}" in _caption_texts(at)  # said without a window too
    fifth = at.selectbox(key="ev_snap").options[4]  # 03-20: its window opens on 02-20, before the plan starts
    at.selectbox(key="ev_snap").set_value(fifth).run()
    _ok(at)
    assert any("or before the plan starts." in text for text in _caption_texts(at) if text.startswith("Last 4 weeks"))


def test_the_help_of_the_spi_over_four_weeks_says_what_it_reads_and_what_it_does_not(app):
    """The help says how the figure is calculated, that no baseline enters it, and what to read beside it."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    card = next(metric for metric in app.metric if metric.label == "SPI (4 weeks)")
    assert "Σ ΔEV / Σ ΔPV" in card.help and "1,260 h were earned for 1,520 planned: 0.83" in card.help
    assert "no baseline" in card.help and "SPI (labor units)" in [metric.label for metric in app.metric]
    assert "Read it with SPI (labor units)" in card.help


def test_debug_reads_the_earned_schedule_on_a_task_code(tmp_path, monkeypatch):
    """EV of the Earned Schedule row: 120 h on the whole project, 60 h on CIV; the table by status then
    holds CIV's two tasks."""
    at = _app_on_two_disciplines(tmp_path, monkeypatch)
    at.switch_page("views/debug.py").run()
    _ok(at)

    def table_with(column: str) -> pd.DataFrame:
        return next(frame.value for frame in at.dataframe if column in frame.value.columns)

    assert table_with("es_plan_d")["ev_hr"].tolist() == [120.0]
    _pick_discipline(at, "debug_es", "CIV")
    assert table_with("es_plan_d")["ev_hr"].tolist() == [60.0]
    assert table_with("behind_hr")["tasks"].sum() == 2


def test_gantt_ask_lists_each_code_value_of_a_name_and_filters_on_the_one_picked(tmp_path, monkeypatch):
    """ "P1" under two "Phase" types: the list names each type, and nothing is filtered before the reader
    shows the tasks."""
    from test_code_types_blind import _code_text

    (tmp_path / "phases.xer").write_text(_code_text(), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/gantt.py").run()
    readings = _ask(at, "P1")["p1"]
    assert {"Phase (global): P1", "Phase (project): P1"} <= set(readings)
    assert _drawn(at) == {"A", "B", "C"}
    at.selectbox(key="gantt_ask_slot:0").set_value("Phase (project): P1").run()
    assert _show_asked(at) == {"B"}


def test_gantt_code_search_scales_to_a_thousand_values(tmp_path, monkeypatch):
    """1,000 values of one code: all offered as suggestions, and one typed text keeps every
    value containing it without ticking them one by one."""
    tasks = [todo(f"T{n:04d}") for n in range(1000)]
    codes = [(f"T{n:04d}", "Room", f"R{n:04d}") for n in range(1000)]
    (tmp_path / "rooms.xer").write_text(xer_text(tasks, codes=codes), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/gantt.py").run()
    next(box for box in at.selectbox if box.label == "Task code (P6 activity code)").set_value("Room").run()
    search = at.multiselect(key="gantt_code_values:Room")
    assert len(search.options) == 1000
    search.set_value(["r012"]).run()  # R0120..R0129
    _ok(at)
    assert {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"} == {
        f"T{n:04d}" for n in range(120, 130)
    }


def test_one_snapshot_renders_every_page(sample_dir, tmp_path, monkeypatch):
    """No page fails with a single update read. What the pages comparing updates say then, and what
    earned value shows, is pinned by test_pages_comparing_updates_ask_for_two_and_show_nothing_else
    and test_earned_value_renders_with_a_single_update."""
    first = sorted(sample_dir.glob("*.xer"))[0]
    (tmp_path / first.name).write_bytes(first.read_bytes())
    at = _run(tmp_path, monkeypatch)
    _ok(at)
    for page in PAGES:
        at.switch_page(page).run()
        _ok(at)


def test_baseline_file_from_env_and_its_date_check(sample_dir, tmp_path, monkeypatch):
    files = sorted(sample_dir.glob("*.xer"))
    for f in files[:3]:
        (tmp_path / f.name).write_bytes(f.read_bytes())
    # the first export as the baseline: read, named in the sidebar, no warning
    at = _run(tmp_path, monkeypatch, baseline=files[0])
    _ok(at)
    assert baseline_box(at).value == "Separate baseline file"
    assert any(files[0].stem in _shown(c.value) and "labor h" in c.value for c in at.sidebar.caption)
    assert not at.sidebar.warning
    # the last export as the baseline: newer than every loaded update
    at = _run(tmp_path, monkeypatch, baseline=files[-1])
    _ok(at)
    assert any("after the latest update" in w.value for w in at.sidebar.warning)


def _run_choice(data_dir, monkeypatch, names):
    """Read ``names`` of the folder as a choice in force: the window disables the boxes of a file the reader
    would refuse, so the choice is set as a session that kept one while the folder changed would hold it."""
    monkeypatch.setenv("XERSCOPE_DATA", str(data_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.session_state["files_source"] = ("folder", str(data_dir), tuple(names))
    return at.run()


def test_same_data_date_twice_is_refused(sample_dir, tmp_path, monkeypatch):
    """No series is built while two files of the choice share a data date: the reader says which to untick."""
    files = sorted(sample_dir.glob("*.xer"))
    for f in files[:2]:
        (tmp_path / f.name).write_bytes(f.read_bytes())
    (tmp_path / "zz-copy.xer").write_bytes(files[0].read_bytes())
    at = _run_choice(tmp_path, monkeypatch, [*sorted(p.name for p in tmp_path.glob("*.xer"))])
    _ok(at)
    assert any(f"{files[0].name}, zz-copy.xer" in _shown(e.value) and "Untick" in e.value for e in at.sidebar.error)
    assert files_line(at) == "Files · none read"


def test_a_file_the_model_cannot_type_is_named_and_the_others_load(sample_dir, tmp_path, monkeypatch):
    """Two TASK rows on one task_id made the model raise a pandas error that only the background
    reader caught. On the synchronous path (XERSCOPE_SYNC_LOAD as here) every
    page then failed and the Files line was no longer drawn: the session could not untick the
    file. The file is now refused as unreadable, named in the sidebar, and the others load."""
    files = sorted(sample_dir.glob("*.xer"))[:2]
    for f in files:
        (tmp_path / f.name).write_bytes(f.read_bytes())
    lines = files[0].read_bytes().decode("cp1252").split("\r\n")
    first_task = lines.index("%T\tTASK") + 2
    lines.insert(first_task, lines[first_task])
    (tmp_path / "zz-crafted.xer").write_bytes("\r\n".join(lines).encode("cp1252"))
    at = _run_choice(tmp_path, monkeypatch, sorted(p.name for p in tmp_path.glob("*.xer")))
    _ok(at)
    assert any("zz-crafted.xer" in _shown(e.value) and "duplicate task_id" in _shown(e.value) for e in at.sidebar.error)
    assert files_line(at).startswith("Files · 2 files")


def test_folder_not_found_keeps_the_series_and_blocks_done(sample_dir, monkeypatch):
    at = _run(sample_dir, monkeypatch)
    loaded = at.session_state["store"]
    open_files(at)
    folder_input(at).input(str(sample_dir / "missing")).run()
    _ok(at)
    assert any("Folder not found" in e.value for e in at.error) and not file_boxes(at)
    assert at.button(key="files_done").disabled  # Done would unload the series (EDGE-01; it used to)
    close_window(at)
    assert at.session_state["store"] is loaded


def _with_baseline_file_choice(at):
    baseline_box(at).set_value(baseline_box(at).options[0]).run()
    _ok(at)
    return at


def test_locked_folder_gives_the_visitor_no_path_field_and_no_upload(sample_dir, monkeypatch):
    """Remote deployment (XERSCOPE_DATA_LOCKED): the server's folder is read, no field can point
    elsewhere and nothing can be uploaded (exports and baseline: each parsed one costs memory), so
    the window offers no separate baseline file either."""
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    at = open_files(_with_baseline_file_choice(_run(sample_dir, monkeypatch)))
    assert "…or read a folder" in [t.label for t in at.text_input]
    assert len(at.get("file_uploader")) == 1  # the exports, in the Files window
    at.button(key="window_link").click().run()
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    assert len(at.get("file_uploader")) == 1  # the baseline file, in the Baseline window
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _run(sample_dir, monkeypatch)
    assert BL_FILE not in baseline_box(at).options
    open_files(at)
    assert "…or read a folder" not in [t.label for t in at.text_input]
    assert len(at.get("file_uploader")) == 0
    assert len(file_boxes(at)) == 8  # the window lists the server's files only
    files_done(at)
    _ok(at)
    assert files_line(at) == "Files · 8 files · 1 project"


def test_locked_server_offers_the_baseline_file_it_names(sample_dir, monkeypatch):
    """XERSCOPE_BASELINE on a locked server: the separate file is the server's, read without upload."""
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _run(sample_dir, monkeypatch, baseline=sorted(sample_dir.glob("*.xer"))[0])
    _ok(at)
    assert baseline_box(at).value == BL_FILE and not at.get("file_uploader")
    assert at.button(key="baseline_button").label == f"Baseline · {sorted(sample_dir.glob('*.xer'))[0].name}"
    assert isinstance(at.session_state["baseline"], Baseline)


def _updates_and_a_p6_xml_export(folder):
    """Two updates that budget 40 h on A, and export.xml, a P6 XML export whose baseline budgets 80 h on A."""
    from pmxmlkit import activity, baseline, pmxml_bytes

    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00", "target_work_qty": "40"}
    (folder / "w1.xer").write_text(xer_text([todo("A", **week)], data_date="2026-03-02 08:00"), encoding="utf-8")
    (folder / "w2.xer").write_text(xer_text([todo("A", **week)], data_date="2026-03-09 08:00"), encoding="utf-8")
    planned = activity("A", "1001", "2026-03-02T08:00:00", "2026-03-13T17:00:00", 80)
    (folder / "export.xml").write_bytes(pmxml_bytes([baseline("370", "BL-1", [planned])], current_baseline="370"))


def _pick_the_folder_baseline_file(at, name):
    baseline_box(at).set_value(BL_FILE)
    baseline_box(at, "bl_folder_file").set_value(name)
    _ok(at)
    return at


def test_locked_server_offers_the_p6_xml_files_of_its_folder_as_the_baseline_file(tmp_path, monkeypatch):
    """A P6 XML export placed next to the .xer files of a locked server is never listed as an update;
    without XERSCOPE_BASELINE it is offered under the separate baseline file, and read once picked:
    the baseline in force holds the 80 h of the export, not the 40 h of the updates."""
    _updates_and_a_p6_xml_export(tmp_path)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _run(tmp_path, monkeypatch)
    _ok(at)
    assert files_line(at) == "Files · 2 files · 1 project"
    assert BL_FILE in baseline_box(at).options
    baseline_box(at).set_value(BL_FILE)
    assert baseline_box(at, "bl_folder_file").options == ["(none)", "export.xml"]
    assert baseline_box(at, "bl_folder_file").value == "export.xml"  # the folder's only export, by default
    baseline_box(at, "bl_folder_file").set_value("")
    assert at.button(key="files_done").disabled  # none picked: Done waits for a file
    _pick_the_folder_baseline_file(at, "export.xml")
    assert not at.get("file_uploader")
    assert at.button(key="baseline_button").label == "Baseline · export.xml"
    baseline = at.session_state["baseline"]
    assert isinstance(baseline, Baseline) and baseline.bac_hours == 80.0


def test_a_folder_baseline_file_is_the_same_baseline_as_the_file_named_by_the_server(tmp_path, monkeypatch):
    """export.xml picked in the folder gives the baseline XERSCOPE_BASELINE gives for the same file."""
    _updates_and_a_p6_xml_export(tmp_path)
    named = _run(tmp_path, monkeypatch, baseline=tmp_path / "export.xml")
    _ok(named)
    picked = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    expected, found = named.session_state["baseline"], picked.session_state["baseline"]
    assert isinstance(expected, Baseline) and expected.bac_hours == 80.0
    pd.testing.assert_frame_equal(found.frame, expected.frame)


def test_a_folder_baseline_file_no_longer_in_the_folder_is_not_read(tmp_path, monkeypatch):
    """The name kept from the window is only taken from the folder's own list: a file removed since,
    or a name pointing outside the folder, reads nothing and the choice starts again from the default,
    the folder's only export."""
    _updates_and_a_p6_xml_export(tmp_path)
    outside = tmp_path.parent / "outside.xml"
    outside.write_bytes((tmp_path / "export.xml").read_bytes())
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    for name in ("../outside.xml", str(outside), "gone.xml"):
        at.session_state["bl_folder_file"] = name
        at.run()
        _ok(at)
        assert at.session_state["bl_folder_file"] == "export.xml", name
        assert picked_folder_baseline(at.session_state) == tmp_path / "export.xml", name
    (tmp_path / "export.xml").unlink()
    at.run()
    _ok(at)
    assert BL_FILE not in baseline_box(at).options


def test_downloads_read_the_folder_baseline_file_by_a_name_of_the_folder_only(tmp_path, monkeypatch):
    """What an anonymized download is built from (``baseline_items``): the export picked in the folder;
    nothing for a name that is not one of the folder's files, whatever path it spells."""
    from xerscope.app.baseline.baseline_file import baseline_items

    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    monkeypatch.setenv("XERSCOPE_FOLDER_ROOT", str(tmp_path))  # a file outside the root is not read
    _updates_and_a_p6_xml_export(tmp_path)
    outside = tmp_path.parent / "outside.xml"
    outside.write_bytes(b"<APIBusinessObjects/>")
    session = {"bl_choice": BL_FILE, "files_source": ("folder", str(tmp_path), ("w1.xer",))}
    # a P6 XML export of the disk is handed out to be read where asked, never whole: here, all of it
    ((name, export),) = baseline_items({**session, "bl_folder_file": "export.xml"})
    assert (name, export[:]) == ("export.xml", (tmp_path / "export.xml").read_bytes())
    for name in ("", "../outside.xml", str(outside), "w1.xer"):
        assert baseline_items({**session, "bl_folder_file": name}) == [], name


def _a_baseline_xer_in_the_baselines_subfolder(folder, name="w1.xer"):
    """``baselines/<name>``: A planned as the export's baseline (2 to 13 March, 80 h), as its own XER."""
    held = folder / "baselines"
    held.mkdir()
    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-13 17:00", "target_work_qty": "80"}
    (held / name).write_text(xer_text([todo("A", **week)], data_date="2026-02-23 08:00"), encoding="utf-8")


def test_a_baseline_xer_of_the_baselines_subfolder_is_picked_under_the_name_of_an_update(tmp_path, monkeypatch):
    """A locked server takes no upload, and a folder cannot hold two files of one name: the baseline exported
    as its own XER goes in the ``baselines`` subfolder, under the name of an update if need be. It is listed
    by its place there, never read as an update, and once picked is the baseline in force: 80 h, not the 40 h
    of the update w1.xer it shares its name with."""
    _updates_and_a_p6_xml_export(tmp_path)
    _a_baseline_xer_in_the_baselines_subfolder(tmp_path)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _run(tmp_path, monkeypatch)
    _ok(at)
    assert files_line(at) == "Files · 2 files · 1 project"  # the subfolder is not read for updates
    baseline_box(at).set_value(BL_FILE)
    assert baseline_box(at, "bl_folder_file").options == ["(none)", "export.xml", "baselines/w1.xer"]
    assert baseline_box(at, "bl_folder_file").value == "export.xml"  # the only P6 XML export, as before
    _pick_the_folder_baseline_file(at, "baselines/w1.xer")
    assert at.button(key="baseline_button").label == "Baseline · baselines/w1.xer"
    baseline = at.session_state["baseline"]
    assert isinstance(baseline, Baseline) and baseline.bac_hours == 80.0
    assert baseline.snapshot.source == "baselines/w1.xer"  # never the update's own name
    # a name built to leave the list reads nothing
    for name in ("baselines/../w1.xer", "baselines/gone.xer"):
        at.session_state["bl_folder_file"] = name
        at.run()
        _ok(at)
        assert at.session_state["bl_folder_file"] == "export.xml", name


def test_the_project_read_from_a_baseline_xer_of_several_is_picked_in_the_window(tmp_path, monkeypatch):
    """A baseline XER exported with the project it copies holds two projects: the analysed one (UPD: A1, A2)
    and the baseline (BL: A1 only). The window offers both, the file's default first; the one picked is
    the baseline in force, and only one of the file's own projects is taken."""
    from file_projects import two_projects

    _updates_and_a_p6_xml_export(tmp_path)
    (tmp_path / "baselines").mkdir()
    (tmp_path / "baselines" / "two.xer").write_text(two_projects(baseline_ids=("A1",)), encoding="utf-8")
    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "baselines/two.xer")
    assert baseline_box(at, "bl_file_project").options == ["UPD", "BL"]
    assert len(at.session_state["baseline"].frame) == 2  # the default project, UPD
    baseline_box(at, "bl_file_project").set_value("2")
    _ok(at)
    assert list(at.session_state["baseline"].frame.index) == ["A1"]  # BL
    at.session_state["bl_file_project"] = "9"  # no project of the file: its default
    at.run()
    _ok(at)
    assert len(at.session_state["baseline"].frame) == 2


def test_a_baseline_read_from_its_xer_or_from_the_p6_xml_export_is_the_same_baseline(tmp_path, monkeypatch):
    """The same plan of A (2 to 13 March, 80 h), in the P6 XML export and as its own XER in the baselines
    subfolder: picked as the separate baseline file, both give the same dates and hours to measure against."""
    _updates_and_a_p6_xml_export(tmp_path)
    _a_baseline_xer_in_the_baselines_subfolder(tmp_path, "bl.xer")
    from_xml = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml").session_state["baseline"]
    from_xer = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "baselines/bl.xer").session_state["baseline"]
    assert from_xml.bac_hours == from_xer.bac_hours == 80.0
    columns = ["bl_start", "bl_finish"]
    pd.testing.assert_frame_equal(from_xer.frame[columns], from_xml.frame[columns], check_index_type=False)


def test_debug_draws_without_the_baselines_of_an_export_that_cannot_be_read(tmp_path, monkeypatch):
    """export.xml, picked as the baseline file of two updates that name no baseline, then cut short: the sidebar
    says it was not read, and the Debug page draws without the list of its baselines."""
    _updates_and_a_p6_xml_export(tmp_path)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    monkeypatch.setenv("XERSCOPE_DEBUG_PAGE", "1")
    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    whole = (tmp_path / "export.xml").read_bytes()
    (tmp_path / "export.xml").write_bytes(whole[: len(whole) // 2])
    at.switch_page("views/debug.py").run()
    _ok(at)
    assert any("cannot be read" in text and "export" in text for text in notices(at.sidebar, "error"))
    assert not [d for d in at.dataframe if "updates_naming_it" in d.value.columns]
    found = next(d.value for d in at.dataframe if "version_before" in d.value.columns)
    assert found["found_by"].tolist() == ["not found", "not found"]


def test_an_export_that_cannot_be_read_is_said_in_the_sidebar_when_an_update_names_a_baseline(tmp_path, monkeypatch):
    """w2 names baseline 370; export.xml, picked as the baseline file, is cut short afterwards. The sidebar
    says the baseline was not read; the page still draws. In "Baseline in each file" the same export is
    said not read, and no update is measured against it."""
    from xerscope.app.base.session import BL_EACH

    _updates_and_a_p6_xml_export(tmp_path)
    named = {"proj_id": "20", "sum_base_proj_id": "370"}
    (tmp_path / "w2.xer").write_text(
        xer_text([todo("A", proj_id="20")], project=named, data_date="2026-03-09 08:00"), encoding="utf-8"
    )
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    assert isinstance(at.session_state["baseline"], Baseline)
    whole = (tmp_path / "export.xml").read_bytes()
    (tmp_path / "export.xml").write_bytes(whole[: len(whole) // 2])
    at.run()
    _ok(at)
    assert at.session_state["baseline"] is None
    assert any("cannot be read" in text and "export" in text for text in notices(at.sidebar, "error"))

    baseline_box(at).set_value(BL_EACH)
    _ok(at)
    assert any(said.startswith("Baselines export not read. export") for said in notices(at.sidebar, "error"))
    damaged = hashlib.sha256((tmp_path / "export.xml").read_bytes()).hexdigest()
    assert not [key for key in at.session_state.get("_xml_baselines", {}) if key[1] == damaged]


def _updates_and_a_larger_p6_xml_export(folder, hours: int):
    """``_updates_and_a_p6_xml_export`` with a baseline of ``hours`` on A and twenty activities without
    hours after it: an export of more than the 4096 bytes that tell a P6 XML export from an XER."""
    from pmxmlkit import activity, baseline, pmxml_bytes

    _updates_and_a_p6_xml_export(folder)
    planned = activity("A", "1001", "2026-03-02T08:00:00", "2026-03-13T17:00:00", hours)
    others = [activity(f"Z{n}", str(2000 + n), "2026-03-02T08:00:00", "2026-03-02T17:00:00", 0) for n in range(20)]
    export = pmxml_bytes([baseline("370", "BL-1", [planned, *others])], current_baseline="370")
    assert len(export) > 2 * 4096
    (folder / "export.xml").write_bytes(export)


def test_a_p6_xml_baseline_file_of_the_folder_is_never_read_whole_and_a_rerun_reads_nothing_of_it(
    tmp_path, monkeypatch
):
    """export.xml picked in the folder. Its index and its baseline are read by pieces and its digest is
    computed once, from the file itself; nothing holds its bytes. A rerun of a page then reads its first
    4096 bytes, which tell a P6 XML export from an XER, and no other."""
    import hashlib

    from xerscope.xer.pmxml import DiskFile

    _updates_and_a_larger_p6_xml_export(tmp_path, hours=80)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    whole, digests, pieces = [], [], []
    read_bytes, file_digest, read_piece = Path.read_bytes, hashlib.file_digest, DiskFile.__getitem__
    read_in_folder = loading._read_bytes  # how a file of a folder is read whole

    def counted_read_bytes(path):
        whole.extend([path.name] if path.name == "export.xml" else [])
        return read_bytes(path)

    def counted_read_in_folder(path):
        whole.extend([path.name] if path.name == "export.xml" else [])
        return read_in_folder(path)

    def counted_file_digest(file, *arguments):
        digests.extend([Path(file.name).name] if Path(file.name).name == "export.xml" else [])
        return file_digest(file, *arguments)

    def counted_read_piece(export, span):
        pieces.append(span.indices(len(export))[:2])
        return read_piece(export, span)

    monkeypatch.setattr(Path, "read_bytes", counted_read_bytes)
    monkeypatch.setattr(loading, "_read_bytes", counted_read_in_folder)
    monkeypatch.setattr(hashlib, "file_digest", counted_file_digest)
    monkeypatch.setattr(DiskFile, "__getitem__", counted_read_piece)

    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    at.switch_page("views/health.py").run()
    _ok(at)
    baseline = at.session_state["baseline"]
    assert isinstance(baseline, Baseline) and baseline.bac_hours == 80.0
    assert whole == [] and digests == ["export.xml"]

    digests.clear()
    pieces.clear()
    at.run()
    _ok(at)
    assert whole == [] and digests == []
    assert pieces and set(pieces) == {(0, 4096)}


def test_a_p6_xml_baseline_file_replaced_in_the_folder_is_read_again(tmp_path, monkeypatch):
    """The same name, another content: the next rerun measures against the new baseline."""
    _updates_and_a_larger_p6_xml_export(tmp_path, hours=80)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    assert at.session_state["baseline"].bac_hours == 80.0
    _updates_and_a_larger_p6_xml_export(tmp_path, hours=120)
    at.run()
    _ok(at)
    assert at.session_state["baseline"].bac_hours == 120.0


@pytest.mark.oracle("property")
def test_baseline_names_to_look_for_come_from_the_loaded_projects(tmp_path):
    """A Project Baseline pointer is named from what the loaded files hold (xml_baselines.with_names):
    a loaded update's project by "name (Project ID)", another project of a file by its code. w1 is
    project 10, code T, named Tower; w2 (project 20, code U) points to 10, and w3 to project 30, which
    only w3's PROJECT table holds, as BL-OLD."""
    tower = {
        "wbs_id": "W10", "proj_id": "10", "wbs_short_name": "Tower", "wbs_name": "Tower",
        "proj_node_flag": "Y", "parent_wbs_id": "", "seq_num": "1",
    }  # fmt: skip
    plain = xer_text(
        [todo("A", proj_id="20")], project={"proj_id": "20", "proj_short_name": "U", "sum_base_proj_id": "10"}
    )
    (tmp_path / "w1.xer").write_text(
        xer_text([todo("A", proj_id="10")], project={"proj_id": "10", "proj_short_name": "T"}, wbs=[tower],
                 data_date="2026-03-02 08:00"),
        encoding="utf-8",
    )  # fmt: skip
    (tmp_path / "w2.xer").write_text(plain.replace("2026-03-02", "2026-03-09"), encoding="utf-8")
    third = xer_text(
        [todo("A", proj_id="20")],
        project={"proj_id": "20", "proj_short_name": "U", "sum_base_proj_id": "30"},
        data_date="2026-03-16 08:00",
    )
    lines = third.split("\n")
    fields = lines[lines.index("%T\tPROJECT") + 1].split("\t")[1:]
    row = {"proj_id": "30", "proj_short_name": "BL-OLD"}
    first_row = lines.index("%T\tPROJECT") + 2
    lines.insert(first_row + 1, "%R\t" + "\t".join(row.get(field, "") for field in fields))
    (tmp_path / "w3.xer").write_text("\n".join(lines), encoding="utf-8")
    store = SnapshotStore.from_folder(tmp_path)
    named = with_names(baseline_pointers(store), store, None)
    assert named[["file", "sum_base_proj_id", "baseline_name"]].values.tolist() == [
        ["w1.xer", "", ""],
        ["w2.xer", "10", "Tower (T)"],
        ["w3.xer", "30", "BL-OLD"],
    ]


def test_debug_holds_the_baselines_of_the_p6_xml_file_against_what_each_update_names(tmp_path, monkeypatch):
    """w1 names no baseline, w2 names baseline 370; the export holds 370 and 371. The Debug page says,
    update by update, whether the export holds the baseline named, and lists both baselines with the
    number of updates that name each. Without a P6 XML baseline file, the list is not shown."""
    from pmxmlkit import activity, baseline, pmxml_bytes

    named = {"proj_id": "20", "sum_base_proj_id": "370"}
    (tmp_path / "w1.xer").write_text(xer_text([todo("A")], data_date="2026-03-02 08:00"), encoding="utf-8")
    (tmp_path / "w2.xer").write_text(
        xer_text([todo("A", proj_id="20")], project=named, data_date="2026-03-09 08:00"), encoding="utf-8"
    )
    planned = activity("A", "1001", "2026-03-02T08:00:00", "2026-03-13T17:00:00", 80)
    export = pmxml_bytes([baseline("370", "BL-1", [planned]), baseline("371", "BL-2", [])], current_baseline="370")
    (tmp_path / "export.xml").write_bytes(export)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "true")
    monkeypatch.setenv("XERSCOPE_DEBUG_PAGE", "1")  # a locked server shows the page only when asked

    def debug_tables(at):
        at.switch_page("views/debug.py").run()
        _ok(at)
        pointers = next(d.value for d in at.dataframe if "baseline_in_file" in d.value.columns)
        listed = [d.value for d in at.dataframe if "updates_naming_it" in d.value.columns]
        found = next(d.value for d in at.dataframe if "version_before" in d.value.columns)
        return pointers, listed, found

    at = _run(tmp_path, monkeypatch)
    baseline_box(at).set_value(BL_EACH)
    baseline_box(at, "bl_folder_file").set_value("")  # the folder's only export is picked by default
    pointers, listed, found = debug_tables(at)
    assert pointers["baseline_in_xml_file"].tolist() == ["–", "–"] and not listed  # blank: no P6 XML file
    # what to look for in P6: the update's project, and 370 nowhere held, so only P6 can name it
    assert pointers[["project", "baseline_name"]].values.tolist() == [["T", ""], ["T", ""]]
    assert found["found_by"].tolist() == ["not found", "not found"]

    at = _pick_the_folder_baseline_file(_run(tmp_path, monkeypatch), "export.xml")
    pointers, (listed,), found = debug_tables(at)
    assert pointers[["file", "sum_base_proj_id", "baseline_in_xml_file"]].values.tolist() == [
        ["w1.xer", "", False],
        ["w2.xer", "370", True],
    ]
    assert pointers["baseline_name"].tolist() == ["", "BL-1 name (BL-1)"]  # as the export names 370
    assert listed[["object_id", "activities", "project_baseline", "updates_naming_it"]].values.tolist() == [
        ["370", 1, True, 1],
        ["371", 0, False, 0],
    ]
    # the baseline each update would be measured against: w1 names none, w2 names one the export holds
    assert found[["file", "found_by", "baseline"]].values.tolist() == [
        ["w1.xer", "not found", ""],
        ["w2.xer", "in the export, by id", "370"],
    ]


def test_a_folder_without_a_p6_xml_export_offers_no_folder_baseline_file(sample_dir, monkeypatch):
    at = _run(sample_dir, monkeypatch)
    baseline_box(at).set_value(BL_FILE)
    assert widget_named(at, "bl_folder_file") is None


@pytest.mark.oracle("property")
def test_the_window_that_asks_for_the_baseline_shows_no_file_and_done_keeps_the_series(sample_dir, monkeypatch):
    """Once a series is read the window opens by itself for the baseline. It showed the Files section
    too: in a browser its boxes came back unticked under "8 of 8 ticked", and Done there read no file
    at all. Asked for the baseline, the window holds the Baseline section alone and Done keeps the
    files read: the same series, not read again. From the sidebar's lines it keeps both sections."""
    from conftest import is_waiting_for_baseline

    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    for box in file_boxes(at):
        box.check()
    at.button(key="files_done").click()
    at.run()
    _ok(at)
    assert is_waiting_for_baseline(at) and at.session_state["files_open"]
    assert widget_named(at, "bl_choice") is not None  # the Baseline window alone
    assert file_boxes(at) == []
    series, source = at.session_state["store"], at.session_state["files_source"]
    assert len(series) == 8  # the demo: eight weekly updates
    widget_named(at, "bl_choice").set_value(series.labels[0]).run()

    at.button(key="files_done").click()
    at.run()
    _ok(at)
    assert not is_waiting_for_baseline(at) and not at.session_state["files_open"]
    assert at.session_state["store"] is series and at.session_state["files_source"] == source
    assert files_line(at) == "Files · 8 files · 1 project"
    open_files(at)
    assert len(file_boxes(at)) == 8 and all(box.value for box in file_boxes(at))


def test_baseline_line_opens_the_baseline_window_and_the_choice_outlives_the_window(app):
    """The sidebar's Baseline line opens the Baseline window, the Files line the Files one; a choice applied
    with Done stays once the window is closed, although its selectors are no longer drawn."""
    _ok(app)
    assert app.button(key="baseline_button").label.startswith("Baseline · ")
    baseline_box(app).set_value(BL_PLANNED)
    assert widget_named(app, "bl_choice") is not None and not file_boxes(app)  # the Baseline window alone
    files_done(app)
    _ok(app)
    assert not app.session_state["files_open"] and widget_named(app, "bl_choice") is None
    app.run()
    assert app.session_state["bl_choice"] == BL_PLANNED and app.session_state["baseline"] == BL_PLANNED
    assert app.button(key="baseline_button").label == "Baseline · planned dates"
    open_files(app)
    assert file_boxes(app) and widget_named(app, "bl_choice") is None  # the Files window alone
    assert baseline_box(app).value == BL_PLANNED


def _earned_value_metrics(at):
    return [(m.label, m.value) for m in at.metric]


def test_a_baseline_choice_closed_without_done_changes_nothing_and_done_applies_it(app, store):
    """The window's selectors are drafts: closed without Done (Esc, ✕, a click outside run
    close_window), the baseline, its EV basis and the PV / SPI figures stay as they were."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    before = _earned_value_metrics(app)
    in_force = (app.session_state["bl_choice"], app.session_state["ev_basis"])
    assert before and in_force[0] == store.labels[0]
    app.button(key="baseline_button").click().run()
    widget_named(app, "bl_choice").set_value(BL_PLANNED).run()
    widget_named(app, "ev_basis").set_value("at_completion_current").run()
    assert widget_named(app, "bl_choice").value == BL_PLANNED
    assert (app.session_state["bl_choice"], app.session_state["ev_basis"]) == in_force  # a draft only
    app.session_state["files_open"] = False  # what close_window does on dismissal
    app.run()
    _ok(app)
    assert (app.session_state["bl_choice"], app.session_state["ev_basis"]) == in_force
    assert isinstance(app.session_state["baseline"], Baseline) and _earned_value_metrics(app) == before
    app.button(key="baseline_button").click().run()
    assert widget_named(app, "bl_choice").value == in_force[0]  # the draft starts from the value in force
    widget_named(app, "bl_choice").set_value(BL_PLANNED).run()
    files_done(app)
    _ok(app)
    assert app.session_state["bl_choice"] == BL_PLANNED and app.session_state["baseline"] == BL_PLANNED
    assert _earned_value_metrics(app) != before


def test_closing_the_window_without_done_reads_nothing(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    file_boxes(at)[0].check()
    at.run()
    at.session_state["files_open"] = False  # what close_window does on Esc or a click outside
    at.run()
    _ok(at)
    assert not file_boxes(at) and at.session_state["store"] is None
    assert files_line(at) == "Files · none read"


def test_the_window_reopened_after_esc_shows_the_folder_and_its_files(sample_dir, monkeypatch):
    """Esc leaves the folder field's key in the session state with an empty value (the browser's
    doing, which AppTest does not reproduce: written here by hand): reopened, the window shows the
    folder again, lists its files, and Select all then Done reads them."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    assert folder_input(at).value == str(sample_dir)
    close_window(at)
    at.session_state["files_folder:path"] = ""
    at.run()
    open_files(at)
    _ok(at)
    assert folder_input(at).value == str(sample_dir)
    count = len(list(sample_dir.glob("*.xer")))
    assert len(file_boxes(at)) == count
    _button(at, "Select all").click()
    at.run()
    files_done(at)
    _ok(at)
    assert files_line(at) == f"Files · {count} files · 1 project"


def test_a_new_session_reuses_nothing_parsed_by_another(sample_dir, monkeypatch):
    """Parsed files live in their session only: once it ends, nothing of them stays in the process."""
    from xerscope.app.base import session

    calls = []
    real = session.load_snapshot  # the session's parse cache calls it

    def counting(data, **kwargs):
        calls.append(kwargs.get("name"))
        return real(data, **kwargs)

    monkeypatch.setattr(session, "load_snapshot", counting)
    first = _run(sample_dir, monkeypatch)
    _ok(first)
    parsed_once = len(calls)
    assert parsed_once == 8  # the eight demo weeks
    second = _run(sample_dir, monkeypatch)  # another browser session, same files
    _ok(second)
    assert len(calls) == 2 * parsed_once


def test_folder_files_can_be_picked(sample_dir, monkeypatch):
    """No file is read until ticked; only the ticked files enter the series."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    boxes = file_boxes(at)
    assert len(boxes) == 8 and not any(box.value for box in boxes)
    assert "store" not in at.session_state or at.session_state["store"] is None
    assert any("Tick at least one file" in i.value for i in at.info)
    for box in boxes[:3]:
        box.check()
    at.run()
    files_done(at)
    _ok(at)
    assert files_line(at) == "Files · 3 files · 1 project"
    assert len(_selection(at)) == 3  # unticked files are not read at all


def test_uploaded_files_are_read_on_done_and_an_unticked_one_leaves_the_series(sample_dir, monkeypatch):
    """Uploads are read as before, once Done is pressed; reopened, the window lists them, and
    unticking one takes its snapshot out of the series."""
    for name in ("XERSCOPE_DATA", "XERSCOPE_BASELINE", "XERSCOPE_DATA_LOCKED"):
        monkeypatch.delenv(name, raising=False)
    files = sorted(sample_dir.glob("*.xer"))[:3]
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    files_upload(at).set_value([(f.name, f.read_bytes(), "text/plain") for f in files]).run()
    _ok(at)
    keep = [box for box in at.checkbox if box.key.startswith("keep:")]
    assert [_shown(box.label).split(" — ")[0] for box in keep] == [f.name for f in files]
    assert all(box.value for box in keep)
    assert at.session_state["store"] is None
    files_done(at)
    _ok(at)
    assert [s.source for s in at.session_state["store"]] == [f.name for f in files]
    open_files(at)
    keep = [box for box in at.checkbox if box.key.startswith("keep:")]
    assert [_shown(box.label).split(" — ")[0] for box in keep] == [f.name for f in files]  # kept, upload box empty
    keep[1].uncheck()
    at.run()
    files_done(at)
    _ok(at)
    assert [s.source for s in at.session_state["store"]] == [files[0].name, files[2].name]
    assert files_line(at) == "Files · 2 files · 1 project"


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def test_select_all_and_clear_buttons_are_explicit_clicks(sample_dir, monkeypatch):
    """Nothing is ticked at first; "Select all" ticks every file of the folder and reads the
    series; "Clear" unticks them all and empties it."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    count = len(list(sample_dir.glob("*.xer")))
    assert len(file_boxes(at)) == count and not any(box.value for box in file_boxes(at))
    assert at.session_state["store"] is None
    _button(at, "Select all").click()
    at.run()
    _ok(at)
    assert all(box.value for box in file_boxes(at)) and len(file_boxes(at)) == count
    files_done(at)
    assert files_line(at) == f"Files · {count} files · 1 project"
    open_files(at)
    _button(at, "Clear").click()
    at.run()
    _ok(at)
    assert not any(box.value for box in file_boxes(at))
    assert at.button(key="files_done").disabled  # Done with nothing ticked would unload the series (EDGE-01)
    close_window(at)
    assert files_line(at) == f"Files · {count} files · 1 project"


def test_select_all_ticks_one_file_per_data_date_and_the_list_names_the_double(sample_dir, tmp_path, monkeypatch):
    """Two files of the folder share a status date: the list says which file the second doubles,
    Select all ticks the first by name only, and Done reads the series."""
    files = sorted(sample_dir.glob("*.xer"))
    for f in files[:2]:
        (tmp_path / f.name).write_bytes(f.read_bytes())
    (tmp_path / "zz-copy.xer").write_bytes(files[0].read_bytes())
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    _button(at, "Select all").click()
    at.run()
    labels = {file_name(box): box.label.replace("\u00a0", "") for box in file_boxes(at)}
    assert f"— same date as {files[0].name}" in labels["zz-copy.xer"]  # the ticked one: the twin waits
    assert not any("same date as" in labels[f.name] for f in files[:2])
    assert {file_name(box): box.value for box in file_boxes(at)} == {
        files[0].name: True,
        files[1].name: True,
        "zz-copy.xer": False,
    }
    files_done(at)
    _ok(at)
    assert not at.sidebar.error and files_line(at) == "Files · 2 files · 1 project"


@pytest.mark.oracle("property")
@pytest.mark.parametrize("by", ["upload", "folder"])
def test_done_waits_when_no_listed_file_can_be_read(by, tmp_path, monkeypatch):
    """Done closed the window with nothing read and no word: the only file is not an XER."""
    for name in ("XERSCOPE_DATA", "XERSCOPE_BASELINE", "XERSCOPE_DATA_LOCKED"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "notes.xer").write_text("not a schedule", encoding="utf-8")
    if by == "folder":
        monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    if by == "upload":
        files_upload(at).set_value([("notes.xer", b"not a schedule", "text/plain")]).run()
    at.run()
    _ok(at)
    assert at.button(key="files_done").disabled
    assert "No listed file can be read" in [caption.value for caption in at.caption]


@pytest.mark.oracle("property")
def test_the_first_screen_gives_a_way_to_the_demo_that_works(monkeypatch):
    """It said to read the folder `data/sample`: a relative path is read from the app's own folder."""
    monkeypatch.delenv("XERSCOPE_DATA", raising=False)
    at = AppTest.from_file(APP, default_timeout=120).run()
    _ok(at)
    (first,) = [info.value for info in at.info if "No files yet?" in info.value]
    assert "upload the .xer files of `data/sample`" in first
    assert "read the folder `data/sample`" not in first


@pytest.mark.oracle("property")
def test_the_first_screen_of_a_locked_server_does_not_say_to_upload(monkeypatch):
    """The Files window of a locked server draws no upload field."""
    monkeypatch.delenv("XERSCOPE_DATA", raising=False)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "1")
    at = AppTest.from_file(APP, default_timeout=120).run()
    _ok(at)
    (first,) = [info.value for info in at.info if "Files line" in info.value]
    assert "upload" not in first and "xerscope sample" not in first


def test_select_all_skips_unreadable_files_and_their_box_cannot_be_ticked(sample_dir, tmp_path, monkeypatch):
    """An unreadable file is listed with its box disabled, so neither Select all nor a click ticks it:
    Done reads the others and the sidebar has no error to show."""
    files = sorted(sample_dir.glob("*.xer"))
    (tmp_path / files[0].name).write_bytes(files[0].read_bytes())
    (tmp_path / "garbage.xer").write_bytes(bytes(range(256)) * 4)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    _button(at, "Select all").click()
    at.run()
    assert {file_name(box): box.value for box in file_boxes(at)} == {files[0].name: True, "garbage.xer": False}
    assert {file_name(box): box.disabled for box in file_boxes(at)} == {files[0].name: False, "garbage.xer": True}
    files_done(at)
    _ok(at)
    assert not at.sidebar.error and files_line(at) == "Files · 1 file · 1 project"


@pytest.fixture
def renamed_project(tmp_path):
    """Week 1 holds project NEW plus a second project OLD; week 2 holds NEW only."""
    tasks = [{"task_code": c} for c in ("A1", "A2", "A3")]
    week1 = xer_text(tasks, data_date="2026-03-02 08:00", project={"proj_short_name": "NEW"})
    (tmp_path / "w1.xer").write_text(with_second_project(week1, "OLD", ["A1", "A2"], "2026-03-02 08:00"))
    (tmp_path / "w2.xer").write_text(xer_text(tasks, data_date="2026-03-09 08:00", project={"proj_short_name": "NEW"}))
    return tmp_path


def _pick_project(at, code: str) -> None:
    """Pick ``code`` for w1.xer, the file that holds two projects (NEW proj_id 1, OLD proj_id 2)."""
    pick_project(at, "w1.xer", {"NEW": "1", "OLD": "2"}[code])


def test_project_choice_applies_to_the_files_that_hold_it(renamed_project, monkeypatch):
    """A project in one file only: the other files keep their own project, none is rejected."""
    at = _run(renamed_project, monkeypatch)
    _ok(at)
    _pick_project(at, "OLD")
    _ok(at)
    assert not at.sidebar.error
    store = at.session_state["store"]
    assert [s.project_code for s in store] == ["OLD", "NEW"]
    assert [len(s.activities) for s in store] == [2, 3]


def test_switching_project_recomputes_cached_tables(renamed_project, monkeypatch):
    """Analyses cached for one project are not served for another."""
    at = _run(renamed_project, monkeypatch)
    at.switch_page("views/export.py").run()
    _ok(at)
    _pick_project(at, "OLD")
    _ok(at)
    exported = [list(v["dim_snapshot"]["project"]) for k, v in at.session_state["_memo"].items() if "export" in k]
    assert ["OLD", "NEW"] in exported


@pytest.mark.oracle("property")
def test_a_picked_project_without_a_status_date_is_refused(tmp_path, monkeypatch):
    """As at the read (``store_of``), no update enters the series without a status date: the pick is dropped
    and said."""
    tasks = [{"task_code": c} for c in ("A1", "A2", "A3")]
    week1 = xer_text(tasks, data_date="2026-03-02 08:00", project={"proj_short_name": "NEW"})
    undated = {"data_date": "", "project": {"proj_id": "2", "proj_short_name": "OLD", "plan_start_date": ""}}
    second = xer_text([{"task_code": "A1", "task_id": "100", "proj_id": "2"}], **undated)
    lines, extra = week1.splitlines(), second.splitlines()
    lines.insert(lines.index("%T\tPROJECT") + 3, extra[extra.index("%T\tPROJECT") + 2])
    lines.insert(lines.index("%T\tTASK") + 2, extra[extra.index("%T\tTASK") + 2])
    (tmp_path / "w1.xer").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "w2.xer").write_text(xer_text(tasks, data_date="2026-03-09 08:00", project={"proj_short_name": "NEW"}))
    at = _run(tmp_path, monkeypatch)
    _pick_project(at, "OLD")
    _ok(at)
    assert [s.project_code for s in at.session_state["store"]] == ["NEW", "NEW"]
    assert any("status date" in e.value and "Pick another project" in e.value for e in at.sidebar.error)


@pytest.mark.oracle("property")
def test_the_anonymized_extract_texts_name_the_check_that_differs(renamed_project, monkeypatch):
    """Costs are written 0 in the copy (test_anonymize, cost alone), so neither text may promise every result."""
    at = _run(renamed_project, monkeypatch)
    at.switch_page("views/export.py").run()
    _ok(at)
    promises = [at.button(key="anon_build").help] + [c.value for c in at.caption if "compute the same" in c.value]
    assert len(promises) == 2
    assert all("save DCMA-10 on a task loaded by cost alone" in text for text in promises), promises


def _selection(at):
    return selection(at)


def test_selection_panel_shows_each_file_its_project_and_why(renamed_project, monkeypatch):
    """w1 holds NEW (3 TASK rows) and OLD (2): NEW wins on TASK rows; w2 holds NEW only."""
    at = _run(renamed_project, monkeypatch)
    _ok(at)
    table = _selection(at).set_index("file")
    assert table.loc["w1.xer", ["project", "selected_by", "projects_in_file"]].tolist() == [
        "NEW",
        "most TASK rows",
        "NEW (3) · OLD (2)",
    ]
    assert table.loc["w2.xer", ["project", "selected_by", "data_date_from"]].tolist() == [
        "NEW",
        "only project",
        "last_recalc_date",
    ]
    _pick_project(at, "OLD")
    _ok(at)
    table = _selection(at).set_index("file")
    assert table.loc["w1.xer", ["project", "selected_by", "activities"]].tolist() == ["OLD", "chosen", 2]
    assert table.loc["w2.xer", "project"] == "NEW"


def _project_rows(at) -> dict[str, str]:
    """The window's row of each file of the series: ``<file> — **<project>** · <picked by>``."""
    rows = [m.value.replace("\\", "") for m in at.markdown if " — **" in m.value]
    return {row.split(" — ")[0]: row.split(" — ", 1)[1] for row in rows}


def test_the_window_lists_the_projects_of_a_file_that_holds_several_and_why_each_file_is_read(
    renamed_project, monkeypatch
):
    at = _run(renamed_project, monkeypatch)
    _ok(at)
    box = project_box(at, "w1.xer")
    assert box.value == "1"
    assert box.options == ["NEW · 02 Mar 2026 · 3 tasks", "OLD · 02 Mar 2026 · 2 tasks"]
    assert project_box(at, "w2.xer") is None  # one project: no list
    assert _project_rows(at) == {"w1.xer": "**NEW** · most TASK rows", "w2.xer": "**NEW** · only project"}
    assert not [box for box in at.sidebar.selectbox if box.label == "Project"]  # no project picker for all files


def test_a_project_picked_in_the_window_applies_on_done_only(renamed_project, monkeypatch):
    at = _run(renamed_project, monkeypatch)
    project_box(at, "w1.xer").set_value("2").run()
    assert [s.project_code for s in at.session_state["store"]] == ["NEW", "NEW"]  # nothing before Done
    close_window(at)  # Esc
    assert [s.project_code for s in at.session_state["store"]] == ["NEW", "NEW"]
    assert files_line(at) == "Files · 2 files · 1 project"
    assert project_box(at, "w1.xer").value == "1"  # the draft starts again from the project read
    pick_project(at, "w1.xer", "2")
    _ok(at)
    assert [s.project_code for s in at.session_state["store"]] == ["OLD", "NEW"]
    assert files_line(at) == "Files · 2 files · :orange[2 projects]"


def test_file_boxes_describe_each_file_before_it_is_read(renamed_project, monkeypatch):
    """Unticked files are described from PROJECT and TASK only: default project, data date,
    projects in the file; none of them is parsed into a snapshot."""
    monkeypatch.setenv("XERSCOPE_DATA", str(renamed_project))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    boxes = {file_name(box): box for box in file_boxes(at)}
    # the project's number of tasks on the label: the project info reads without opening the help
    assert _shown(boxes["w1.xer"].label) == "w1.xer — NEW · 02 Mar 2026 · 3 tasks · 2 projects"
    assert _shown(boxes["w2.xer"].label).startswith("w2.xer — NEW · 09 Mar 2026 · ") and boxes["w2.xer"].label.endswith(
        " tasks"
    )
    assert "NEW (3) · OLD (2)" in boxes["w1.xer"].help and "most TASK rows" in boxes["w1.xer"].help
    assert "from last_recalc_date" in boxes["w2.xer"].help
    assert "_parsed" not in at.session_state or not at.session_state["_parsed"]


def test_unreadable_file_is_named_in_the_picker(tmp_path, monkeypatch):
    (tmp_path / "broken.xer").write_text("ERMHDR\t23.12\t2026-03-02\n%T\tPROJECT\n%F\tproj_id\n%R\t1\n%E\n")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    (box,) = file_boxes(at)
    assert _shown(box.label) == "broken.xer — unreadable" and "TASK table missing" in box.help


@pytest.fixture
def downloads(monkeypatch):
    """Every file the app hands to a download button, by its media id (AppTest keeps them in memory)."""
    from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage

    saved: dict[str, bytes] = {}
    real = MemoryMediaFileStorage.load_and_get_id

    def keep(self, path_or_data, mimetype, kind, filename=None):
        file_id = real(self, path_or_data, mimetype, kind, filename)
        saved[file_id] = self._files_by_id[file_id].content
        return file_id

    monkeypatch.setattr(MemoryMediaFileStorage, "load_and_get_id", keep)
    return saved


def _download(at, downloads: dict[str, bytes], label: str) -> bytes:
    button = next(b for b in at.get("download_button") if b.proto.label == label)
    return downloads[button.proto.url.rsplit("/", 1)[-1].split(".")[0]]


def test_flagged_lists_and_xer_leave_the_app_anonymised_only(app, store, downloads):
    """No download names an activity of the loaded files; the lists and the XER extract share the new IDs."""
    import io
    import zipfile

    import pandas as pd

    from xerscope.xer import load_snapshot

    originals = set(store.history["task_code"]) | set(store.history["task_name"])
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value("P6").run()
    _ok(app)
    assert [b.proto.label for b in app.get("download_button")] == ["Download the template"]  # nothing before Prepare
    next(b for b in app.button if b.label == "Prepare anonymized downloads").click().run()
    _ok(app)
    flagged = pd.read_csv(
        io.BytesIO(_download(app, downloads, "All flagged items (CSV) · anonymized")), encoding="utf-8-sig"
    )
    assert not set(flagged.astype(str).to_numpy().ravel()) & originals
    codes = pd.concat([flagged[column].dropna() for column in ("task_code", "pred_code", "succ_code")])
    assert len(codes) and codes.str.fullmatch(r"XA[0-9A-F]{12}").all()

    app.switch_page("views/export.py").run()
    next(b for b in app.button if b.label == "Build anonymized extract").click().run()
    _ok(app)
    with zipfile.ZipFile(io.BytesIO(_download(app, downloads, "Download anonymized XER (.zip)"))) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    assert len(files) == len(store)
    for name, data in files.items():
        text = data.decode("utf-8")
        assert not [value for value in originals if len(value) >= 4 and value in text], name
    latest = load_snapshot(files[max(files)], name="latest.xer")
    assert set(codes) <= set(latest.activities["task_code"])


@pytest.mark.oracle("property")
def test_export_says_what_the_anonymized_extract_left_out(tmp_path, monkeypatch):
    """A memo table and a resource e-mail cannot leave the file (anonymize.py KEEP): the page names the
    table and the column emptied, sorted, in one caption; a file with nothing to drop has none."""
    resource = {"rsrc_id": "R1", "rsrc_short_name": "JDOE", "rsrc_name": "John Doe"}
    memo = "%T\tTASKMEMO\n%F\tmemo_id\ttask_id\ttask_memo\n%R\t1\t1\tbudget overrun\n"

    def left_out(extra_table: str, email: str) -> list[str]:
        folder = tmp_path / ("with" if extra_table else "without")
        folder.mkdir()
        text = xer_text([todo("A1")], rsrc=("A1",), resources=({**resource, "email_addr": email},))
        (folder / "w1.xer").write_text(text.replace("%E", extra_table + "%E"), encoding="utf-8")
        at = _run(folder, monkeypatch)
        at.switch_page("views/export.py").run()
        next(b for b in at.button if b.label == "Build anonymized extract").click().run()
        _ok(at)
        return [c.value for c in at.caption if c.value.startswith("Left out")]

    said = f"Left out: tables TASKMEMO; columns emptied {ui.md_text('RSRC.email_addr')}."
    assert left_out(memo, "j@x.io") == [said]
    assert left_out("", "") == []


HELD_OUT_CASE = (
    Path(__file__).parent
    / "reference"
    / "data"
    / "p6-heldout"
    / "validation"
    / "held-out"
    / "H1"
    / "cases"
    / "H1-02.xer"
)


def _debug_zip(at, downloads) -> dict[str, pd.DataFrame]:
    import io
    import zipfile

    at.switch_page("views/debug.py").run()
    _ok(at)
    next(b for b in at.button if b.label == "Build diagnostic").click().run()
    _ok(at)
    assert not at.error, [e.value for e in at.error]
    with zipfile.ZipFile(io.BytesIO(_download(at, downloads, "Download diagnostic (.zip) · anonymized"))) as archive:
        return {name: pd.read_csv(io.BytesIO(archive.read(name)), encoding="utf-8-sig") for name in archive.namelist()}


def _assert_anonymised(tables: dict, store, anonymous) -> None:
    """Nothing of the originals' text in any table; Activity IDs are the extract's codes."""
    names = set(store.history["task_name"]) | set(store.history["task_code"]) | {store.latest.project_name}
    cells = {str(value) for table in tables.values() for value in table.astype(str).to_numpy().ravel()}
    assert anonymous.leaks(cells) == {}
    assert not cells & {name for name in names if len(name) >= 3}
    codes = pd.concat([table["task_code"].dropna() for table in tables.values() if "task_code" in table])
    assert codes.str.fullmatch(r"XA[0-9A-F]{12}").all()


def test_debug_diagnostic_leaves_the_app_anonymised(app, store, downloads):
    from xerscope.app.debug.diagnostic import diagnostic_frames

    tables = _debug_zip(app, downloads)
    assert set(tables) == {f"{name}.csv" for name in diagnostic_frames(store.latest, None, _p6())} | {
        "05_guid_match.csv"
    }
    assert tables["01_options.csv"]["option"].tolist()[0] == "use_expected_finish"
    # counts only: the latest update against the baseline and the previous update, no code or GUID
    assert tables["05_guid_match.csv"]["against"].tolist() == ["baseline", "previous update"]
    _assert_anonymised(tables, store, _session_anonymizer(app))


def test_debug_calendar_detail_downloads_the_three_tables_anonymised(app, store, downloads):
    """Block 13: the calendar zip holds the summary, the weekly periods and the exceptions, no calendar name."""
    import io
    import zipfile

    app.switch_page("views/debug.py").run()
    _ok(app)
    next(b for b in app.button if b.label == "Build calendar detail").click().run()
    _ok(app)
    assert not app.error, [e.value for e in app.error]
    content = _download(app, downloads, "Download calendar detail (.zip) · anonymized")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        tables = {name: pd.read_csv(io.BytesIO(archive.read(name))) for name in archive.namelist()}
    assert set(tables) == {"13_calendar_summary.csv", "13_calendar_week.csv", "13_calendar_exceptions.csv"}
    assert "clndr_name" not in tables["13_calendar_summary.csv"].columns
    calendars = set(store.latest.work_calendars)
    assert set(tables["13_calendar_summary.csv"]["clndr_id"].astype(str)) == calendars
    assert len(tables["13_calendar_week.csv"]) == 7 * len(calendars)
    cells = {str(value) for table in tables.values() for value in table.astype(str).to_numpy().ravel()}
    assert _session_anonymizer(app).leaks(cells) == {}  # no text value of the loaded files


def test_debug_renders_a_held_out_case_with_an_expected_finish(tmp_path, monkeypatch, downloads):
    """H1-02 (corpus witness of ``expected_finish``): the page renders, block 2 lists A1170 with its
    remaining brought to 0, and the diagnostic leaves anonymised."""
    if not HELD_OUT_CASE.exists():
        missing("p6-corpus", P6_CORPUS_HINT)
    (tmp_path / HELD_OUT_CASE.name).write_bytes(HELD_OUT_CASE.read_bytes())
    at = _run(tmp_path, monkeypatch)
    tables = _debug_zip(at, downloads)
    expected = tables["02_expected_finish.csv"]
    assert len(expected) == 1 and bool(expected["remaining_set_to_0"].iloc[0])
    _assert_anonymised(tables, at.session_state["store"], _session_anonymizer(at))


def test_debug_block_6_lists_the_leveled_activities_anonymised(tmp_path, monkeypatch, downloads):
    """One activity moved by leveling: the warning, block 6 and the zip name it, the zip by its
    extract code only."""
    tasks = [
        {"task_code": "LEVELED-1", "early_start_date": "2026-03-02 08:00", "restart_date": "2026-03-09 08:00"},
        {"task_code": "PLAIN-2"},
    ]
    (tmp_path / "w1.xer").write_text(xer_text(tasks))
    at = _run(tmp_path, monkeypatch)
    tables = _debug_zip(at, downloads)
    assert any("1 open tasks have a remaining early start" in c.value for c in at.main.caption)
    leveling = tables["06_leveling.csv"]
    assert len(leveling) == 1 and leveling["task_code"].str.fullmatch(r"XA[0-9A-F]{12}").all()
    _assert_anonymised(tables, at.session_state["store"], _session_anonymizer(at))


def test_debug_zip_is_written_when_an_activity_code_value_is_a_word_of_a_check_name(tmp_path, monkeypatch, downloads):
    """An activity code value "Late" is a word of the packaged check "P6-12 · Late Activities": the
    anonymized zip is written all the same, block 4 with the packaged names."""
    (tmp_path / "w1.xer").write_text(xer_text([{"task_code": "PLAIN-1"}], codes=[("PLAIN-1", "Phase", "Late")]))
    at = _run(tmp_path, monkeypatch)
    tables = _debug_zip(at, downloads)
    assert _session_anonymizer(at).secrets_["Late"] == "ACTVCODE.short_name"  # the file's value is still kept out
    assert "P6-12 · Late Activities" in tables["04_check_parameters.csv"]["check"].tolist()


def test_debug_page_shows_the_export_version(tmp_path, monkeypatch, downloads):
    """Block 1 lists the ERMHDR version and product with the rule applied; the anonymised zip keeps the row."""
    header = "26.8\t2026-03-02\tProject\tadmin\tPlanner\tdbxDatabaseNoName\tProject Management Cloud\tEUR"
    (tmp_path / "u1.xer").write_text(xer_text([todo("A", **hours(8))], header=header), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    tables = _debug_zip(at, downloads)
    row = tables["01_options.csv"].set_index("option").loc["export_version"]
    assert row["raw"] == "26.8 / Project Management Cloud"
    assert row["applied"] == "collapse_early_expected_finish=False"


def test_debug_page_keeps_p6_field_names_and_its_blocks_open(app):
    """Debug columns carry the XER / analysis field names as written, to set beside P6; each block
    is keyed, so a count in its label changing with the update does not redraw it closed."""
    app.switch_page("views/debug.py").run()
    _ok(app)
    blocks = list(app.main.expander)
    assert len(blocks) == 15 and all(block.key and block.key.startswith("debug_") for block in blocks)
    assert app.main.selectbox(key="debug_snap").label == "Update"


def test_raw_labels_are_the_column_names():
    frame = pd.DataFrame({"task_code": ["A1"], "remain_drtn_hr_cnt": [8.0]})
    config = ui.column_config(frame, raw_labels=True)
    assert [config[column]["label"] for column in frame] == ["task_code", "remain_drtn_hr_cnt"]
    assert ui.column_config(frame)["task_code"]["label"] == "Task ID"  # the default stays


def _csv(data: bytes):
    import io

    return pd.read_csv(io.BytesIO(data), encoding="utf-8-sig")


def _zip(data: bytes) -> dict[str, bytes]:
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_exports_are_anonymised_by_default_and_plain_when_switched_off(app, store, downloads):
    """The sidebar switch decides every export: on (default) new IDs and names, off the file's own."""
    originals = set(store.history["task_code"]) | set(store.history["task_name"])
    assert app.sidebar.toggle(key="anon_exports").value is True
    app.switch_page("views/gantt.py").run()
    _ok(app)
    assert not [b for b in app.get("download_button") if b.proto.label.startswith("Download CSV")]
    next(b for b in app.button if b.label == "Prepare anonymized downloads").click().run()
    _ok(app)
    gantt = _csv(_download(app, downloads, "Download CSV · anonymized"))
    assert not set(gantt.astype(str).to_numpy().ravel()) & originals
    assert gantt["task_code"].dropna().str.fullmatch(r"XA[0-9A-F]{12}").all()

    app.switch_page("views/export.py").run()
    _ok(app)
    # the Gantt's anonymizer read one update; the Power BI tables cover the series: prepared again
    next(b for b in app.button if b.label == "Prepare anonymized downloads").click().run()
    _ok(app)
    tables = _zip(_download(app, downloads, "Download PARQUET tables (.zip) · anonymized"))
    activity = pd.read_parquet(__import__("io").BytesIO(tables["fact_activity.parquet"]))
    assert not set(activity.astype(str).to_numpy().ravel()) & originals
    assert len(activity) == len(store.history)  # same rows, renamed

    app.sidebar.toggle(key="anon_exports").set_value(False).run()
    _ok(app)
    tables = _zip(_download(app, downloads, "Download PARQUET tables (.zip)"))
    activity = pd.read_parquet(__import__("io").BytesIO(tables["fact_activity.parquet"]))
    assert set(activity["task_code"]) == set(store.history["task_code"])
    app.switch_page("views/gantt.py").run()
    _ok(app)
    assert set(_csv(_download(app, downloads, "Download CSV"))["task_code"]) <= set(store.history["task_code"])


def test_debug_diagnostic_in_plain_when_anonymous_exports_are_off(app, downloads):
    app.sidebar.toggle(key="anon_exports").set_value(False).run()
    app.switch_page("views/debug.py").run()
    _ok(app)
    next(b for b in app.button if b.label == "Build diagnostic").click().run()
    _ok(app)
    tables = _zip(_download(app, downloads, "Download diagnostic (.zip)"))
    assert set(tables) >= {"01_options.csv", "04_check_parameters.csv"}


def test_debug_ask_variants_block_shows_counts_only(app):
    """Block 14 shows the number of generated groups per column; the groups themselves (the
    files' words) leave the app through `xerscope lexicon build` only, whatever the switch."""
    for anonymous in (True, False):
        app.sidebar.toggle(key="anon_exports").set_value(anonymous).run()
        app.switch_page("views/debug.py").run()
        app.session_state["debug_ask_variants"] = True  # the block computes once opened
        app.run()
        _ok(app)
        block = next(e for e in app.main.expander if e.key == "debug_ask_variants")
        assert (
            block.dataframe
            and not block.get("download_button")
            and not [c for c in block.caption if "download" in c.value]
        )


@pytest.mark.oracle("property")
def test_debug_generates_the_ask_variants_once_block_14_is_opened(app, monkeypatch):
    """Streamlit computes what a closed expander holds unless the block asks for a rerun on opening
    (st.expander, ``on_change="rerun"`` and ``.open``)."""
    from xerscope.analysis import query

    calls = []
    generate = query.variants
    monkeypatch.setattr(query, "variants", lambda *args, **kw: calls.append(1) or generate(*args, **kw))
    app.switch_page("views/debug.py").run()
    _ok(app)
    assert not calls
    app.session_state["debug_ask_variants"] = True
    app.run()
    _ok(app)
    block = next(e for e in app.main.expander if e.key == "debug_ask_variants")
    assert calls == [1] and len(block.dataframe) == 1


def _session_anonymizer(at):
    """The anonymizer the session built last (one per set of files read)."""
    return list(anonymizers_built(at.session_state).values())[-1]


def test_a_page_download_reads_its_update_only_and_keeps_the_series_codes(app, store, downloads):
    """Preparing the Gantt download reads the update shown, not the series; its codes are those
    of the anonymised XER extract of every file, made later in the same session."""
    app.switch_page("views/gantt.py").run()
    next(b for b in app.button if b.label == "Prepare anonymized downloads").click().run()
    _ok(app)
    shown = app.session_state["gantt_snap"]
    assert list(anonymizers_built(app.session_state)) == [frozenset({store.by_label(shown).source})]
    gantt = _csv(_download(app, downloads, "Download CSV · anonymized"))

    app.switch_page("views/export.py").run()
    next(b for b in app.button if b.label == "Build anonymized extract").click().run()
    _ok(app)
    series = _session_anonymizer(app)
    assert len(anonymizers_built(app.session_state)) == 2  # the update alone, then every file
    new_of = series.codes["A"]
    original = store.by_label(shown).activities.sort_values("task_code")["task_code"]
    shown_codes = set(gantt["task_code"])  # LOE hidden by default: a part of the update
    assert shown_codes and shown_codes <= {new_of[code] for code in original}


def _p6():
    from xerscope.analysis import builtin_standards

    return builtin_standards()["P6"]


def test_audit_downloads_follow_the_anonymous_exports_switch(app, store, downloads):
    """Audit's set downloads (Counted tab): on, new IDs after Prepare and nothing original; off, the file's own."""
    originals = set(store.history["task_code"]) | set(store.history["task_name"])
    app.sidebar.toggle(key="anon_exports").set_value(True).run()
    app.switch_page("views/audit.py").run()
    _ok(app)
    app.get("button_group")[0].set_value("P6").run()
    app.selectbox(key="audit_check:P6").set_value("P6-01").run()
    _ok(app)
    assert not [b for b in app.get("download_button") if b.proto.label == "Download CSV"]
    next(b for b in app.button if b.label == "Prepare anonymized downloads").click().run()
    _ok(app)
    counted = _csv(_download(app, downloads, "Download CSV · anonymized"))
    assert len(counted) and not set(counted.astype(str).to_numpy().ravel()) & originals

    app.sidebar.toggle(key="anon_exports").set_value(False).run()
    _ok(app)
    counted = _csv(_download(app, downloads, "Download CSV"))
    assert set(counted["task_code"]) <= set(store.history["task_code"])


def _memo_runs(at) -> int:
    return len(at.session_state["runs"])


def _probe_script():
    import streamlit as st

    from xerscope.app.page.cache import memo

    runs = st.session_state.setdefault("runs", [])
    memo(("probe",), lambda: runs.append(1))


@pytest.mark.parametrize("change", ["other_file", "none", "planned", "ev_basis"])
def test_memo_recomputes_when_the_baseline_changes(store, change):
    """The cache key carries the baseline's identity: a page need not add it by hand."""
    from xerscope.analysis.schedule.baseline import Baseline
    from xerscope.app.base.session import BL_PLANNED

    first, second = store.labels[:2]
    at = AppTest.from_function(_probe_script, default_timeout=120)
    at.session_state["ev_basis"] = "budgeted_planned"
    at.session_state["baseline"] = Baseline.from_snapshot(store.by_label(first), "budgeted_planned")
    at.run()
    at.run()
    assert _memo_runs(at) == 1  # same baseline: served from the cache
    if change == "other_file":
        at.session_state["baseline"] = Baseline.from_snapshot(store.by_label(second), "budgeted_planned")
    elif change == "none":
        at.session_state["baseline"] = None
    elif change == "planned":
        at.session_state["baseline"] = BL_PLANNED
    else:
        at.session_state["ev_basis"] = "at_completion_current"
        at.session_state["baseline"] = Baseline.from_snapshot(store.by_label(first), "at_completion_current")
    at.run()
    assert _memo_runs(at) == 2


def _check_parameters_rows(at) -> int:
    frame = next(f.value for f in at.dataframe if {"tab", "check", "target", "x_hours"} <= set(f.value.columns))
    return len(frame)


def test_debug_block_4_follows_an_uploaded_standard_with_the_builtin_id(app):
    """A session standard that takes a built-in id replaces it (state.standards): Debug must show it."""
    import dataclasses

    from xerscope.analysis.quality.standards import builtin_standards

    app.switch_page("views/debug.py").run()
    _ok(app)
    before = _check_parameters_rows(app)
    builtin = builtin_standards()["P6"]
    app.session_state["uploaded_standards"] = {"P6": dataclasses.replace(builtin, metrics=builtin.metrics[:-1])}
    app.run()
    _ok(app)
    assert _check_parameters_rows(app) == before - 3  # P6-17 and its two Dangling options


def test_memo_recomputes_for_a_baseline_file_of_other_content(store):
    """Same name, same budget, other bytes (dates moved): not served from the cache."""
    from xerscope.analysis.schedule.baseline import Baseline

    baseline = Baseline.from_snapshot(store.by_label(store.labels[0]), "budgeted_planned")
    at = AppTest.from_function(_probe_script, default_timeout=120)
    at.session_state["ev_basis"] = "budgeted_planned"
    at.session_state["baseline"] = baseline
    at.session_state["baseline_digest"] = "a" * 64
    at.run()
    at.run()
    assert _memo_runs(at) == 1
    at.session_state["baseline_digest"] = "b" * 64
    at.run()
    assert _memo_runs(at) == 2


def test_uploading_a_standard_with_a_builtin_id_is_refused(app):
    """A built-in id is not replaceable from the page: the upload is rejected and not kept."""
    from xerscope.analysis.quality.standards import template_text

    app.switch_page("views/health.py").run()
    text = template_text().replace('id = "CUSTOM"', 'id = "P6"', 1)
    app.file_uploader(key="std_upload").set_value(("p6.toml", text.encode(), "application/toml")).run()
    _ok(app)
    assert any("P6" in error.value and "built-in" in _shown(error.value) for error in app.error)
    assert "P6" not in app.session_state["uploaded_standards"] if "uploaded_standards" in app.session_state else True
    assert not app.success


@pytest.fixture
def lexicon_root(tmp_path, monkeypatch):
    """XERSCOPE_LEXICON with its three folders; the app's cached reads start and end empty."""
    from xerscope.app.files import loading

    for folder in ("generated", "curated"):
        (tmp_path / folder).mkdir()
    monkeypatch.setenv("XERSCOPE_LEXICON", str(tmp_path))
    for read in (loading.lexicon_and_errors, loading.refusals, loading.file_variants):
        read.cache_clear()
    yield tmp_path
    for read in (loading.lexicon_and_errors, loading.refusals, loading.file_variants):
        read.cache_clear()


def test_the_ask_field_reads_curated_words_only(app, lexicon_root):
    """Trade words come from curated/ only: a group at the root is not read."""
    for where, word in (("curated", "qwfp"), (".", "vbnm")):
        group = f'[[group]]\nwords = ["{word}", "CIV", "Civil works"]\n'
        (lexicon_root / where / "words.toml").write_text(group, encoding="utf-8")
    app.switch_page("views/gantt.py").run()
    assert _ask(app, "qwfp")["qwfp"][0] == "WBS: Civil works"
    assert "vbnm" not in _ask(app, "vbnm")


def test_the_gantt_ask_field_keeps_max_chars_of_a_huge_sentence(app):
    """A sentence sent past the browser's max_chars (a crafted websocket message) is cut on the server
    before anything reads it: what the session keeps of it holds MAX_CHARS characters at most."""
    from xerscope.analysis.query import MAX_CHARS

    app.switch_page("views/gantt.py").run()
    assert "Condition" in _ask(app, "critical " + "x" * 1_000_000)
    assert len(app.session_state["gantt_ask_held"]["about"][0]) == MAX_CHARS
    assert not [part for key in app.session_state["_memo"] for part in key if isinstance(part, str) and "xxx" in part]
    assert app.text_input(key="gantt_ask").max_chars == MAX_CHARS  # the browser cuts first


def test_the_gantt_ask_field_says_a_sentence_nests_too_deep_without_failing(app):
    """Parentheses nested past the parser's recursion: a neutral line, the page draws, the
    sentence is not repeated."""
    app.switch_page("views/gantt.py").run()
    everything = _drawn(app)
    assert _ask(app, "(" * 290 + "critical") == {}
    assert [w.value for w in app.warning] == ["This sentence nests too many parentheses to be read."]
    assert _drawn(app) == everything


def test_a_standard_nested_too_deep_is_refused_without_failing(app):
    """A TOML nested past the recursion limit (well under the 1 MB upload cap): an error naming
    the file, no exception on the page."""
    app.switch_page("views/health.py").run()
    nested = b"x = " + b"[" * 5000 + b"]" * 5000 + b"\n"
    app.file_uploader(key="std_upload").set_value(("deep.toml", nested, "application/toml")).run()
    _ok(app)
    assert any("deep.toml: TOML too deeply nested" in error.value.replace("\\", "") for error in app.error)


def test_the_gantt_funnel_line_shows_a_wbs_name_literally(tmp_path, monkeypatch):
    """A WBS name written as Markdown in the export (a link, an image) is shown as typed in the
    Ask funnel line: the browser fetches nothing."""
    wbs = [
        {"wbs_id": "W1", "proj_id": "1", "wbs_short_name": "LNK", "wbs_name": "[a](http://x)",
         "proj_node_flag": "N", "parent_wbs_id": "", "seq_num": "1"},
    ]  # fmt: skip
    (tmp_path / "w1.xer").write_text(xer_text([todo("A", wbs_id="W1")], wbs=wbs))
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/gantt.py").run()
    at.text_input(key="gantt_ask").set_value("LNK").run()
    _ok(at)
    funnel = [c.value for c in at.caption if "WBS: " in c.value]
    literal = "\\[a\\]\\(http" + ui.NO_LINK + "://x\\)"  # escaped, and the address kept from linking by itself
    assert funnel and all(literal in line for line in funnel), funnel


def test_debug_lists_the_curated_load_errors_to_every_session_without_their_words(app, lexicon_root):
    """A curated/ file that cannot be read, or a refusal that cannot apply, is named in block 14
    with where it fails, in every session (not only the first that loaded the lexicon); the text
    an error quotes (a word, a key) is never shown."""
    from xerscope.app.base import ui

    (lexicon_root / "curated" / "bad.toml").write_text('[[group]]\nwords = ["qwfpsecret" "CIV"]\n', encoding="utf-8")
    (lexicon_root / "curated" / "refusals.toml").write_text(
        '[[refuse]]\nwords = ["zxcvsecret", "fondations"]\n', encoding="utf-8"
    )
    app.switch_page("views/gantt.py").run()  # the first session loads the lexicon
    for session in (app, read_folder(AppTest.from_file(APP, default_timeout=120).run())):
        session.switch_page("views/debug.py").run()
        _ok(session)
        block = next(e for e in session.main.expander if e.key == "debug_ask_variants")
        shown = " ".join(m.value for m in [*block.markdown, *block.caption, *block.warning])
        assert all(ui.md_text(e) in shown for e in ("bad.toml: line 2, column 23", "refusals.toml: refuse #1")), shown
        assert "secret" not in shown


def test_debug_names_a_curated_file_not_utf8_or_misshaped_and_the_gantt_still_renders(app, lexicon_root):
    """A curated/ file in another encoding, or a refusal that is not a table, does not stop the
    Gantt page; block 14 names it with where it fails, never its words."""
    from xerscope.app.base import ui

    latin = '[[group]]\nwords = ["Mécaniquesecret", "MEC"]\n'
    (lexicon_root / "curated" / "latin.toml").write_bytes(latin.encode("cp1252"))
    (lexicon_root / "curated" / "refuse.toml").write_text('refuse = "zxcvsecret"\n', encoding="utf-8")
    app.switch_page("views/gantt.py").run()
    _ok(app)
    app.switch_page("views/debug.py").run()
    _ok(app)
    block = next(e for e in app.main.expander if e.key == "debug_ask_variants")
    shown = " ".join(m.value for m in [*block.markdown, *block.caption, *block.warning])
    expected = (f"latin.toml: byte {latin.index('é')}", "refuse.toml: refuse #1")
    assert all(ui.md_text(e) in shown for e in expected), shown
    assert "secret" not in shown


def test_generated_variants_are_read_less_the_curated_refusals(lexicon_root):
    from xerscope.app.files import loading

    (lexicon_root / "generated" / "variants.toml").write_text(
        '[[group]]\ncolumn = "PROJWBS.wbs_name"\nwords = ["fondation", "fondations"]\n'
        '[[group]]\ncolumn = "PROJWBS.wbs_name"\nwords = ["beton", "betons"]\n',
        encoding="utf-8",
    )
    (lexicon_root / "curated" / "refusals.toml").write_text(
        '[[refuse]]\ncolumn = "PROJWBS.wbs_name"\nwords = ["fondation", "fondations"]\n'
        '[[group]]\ncolumn = "TASK.task_name"\nwords = ["coffrage", "coffrages"]\n',
        encoding="utf-8",
    )
    assert loading.file_variants() == {
        "PROJWBS.wbs_name": [["beton", "betons"]],
        "TASK.task_name": [["coffrage", "coffrages"]],
    }
    assert loading.refusals() == [("PROJWBS.wbs_name", frozenset({"fondation", "fondations"}))]


def test_a_lexicon_uploaded_as_a_standard_never_reaches_the_ask_field(app):
    """The only upload of the locked app is a standard (.toml); the Ask field reads the folder
    XERSCOPE_LEXICON names and nothing else. A lexicon file is not a standard: refused. A standard
    carrying lexicon tables is a standard: its groups are not read as trade words."""
    from xerscope.analysis.quality.standards import template_text

    group = '\n[[group]]\nwords = ["qwfp", "CIV", "Civil works"]\n'
    app.switch_page("views/health.py").run()
    app.file_uploader(key="std_upload").set_value(("lexicon.toml", group.encode(), "application/toml")).run()
    _ok(app)
    assert any("needs a [standard] table" in error.value.replace("\\", "") for error in app.error) and not app.success
    mixed = template_text().replace('id = "CUSTOM"', 'id = "MIXED"', 1) + group
    app.file_uploader(key="std_upload").set_value(("mixed.toml", mixed.encode(), "application/toml")).run()
    _ok(app)
    assert "MIXED" in app.session_state["uploaded_standards"]
    app.switch_page("views/gantt.py").run()
    assert _ask(app, "qwfp") == {}  # "qwfp" names no node: the uploaded groups were not read


# --- Schedule health: the sets of a check on demand, and all sets as a file ---------------------


def _open_health(at, store, standard_id="DCMA", anonymous=True):
    """Schedule health on ``standard_id``, the first update as baseline; returns (snapshot, results)."""
    from xerscope.analysis import AnalysisContext, Baseline, builtin_standards, run_standard

    at.sidebar.toggle(key="anon_exports").set_value(anonymous).run()
    baseline_box(at).set_value(store.labels[0]).run()
    at.switch_page("views/health.py").run()
    at.get("button_group")[0].set_value(standard_id).run()
    _ok(at)
    snapshot = store.by_label(at.session_state["health_snap"])
    context = AnalysisContext(snapshot, store, Baseline.from_snapshot(store.first))
    return snapshot, run_standard(builtin_standards()[standard_id], context)


def _pick(at, standard_id, check_id):
    at.selectbox(key=f"health_sets_check:{standard_id}").set_value(check_id).run()
    _ok(at)


def test_health_lists_no_set_until_a_check_is_picked(app, store):
    _open_health(app, store)
    picker = app.selectbox(key="health_sets_check:DCMA")
    assert picker.label == "Show the sets of" and picker.value is None
    assert picker.options[0].startswith("DCMA-01")
    assert not app.tabs
    assert not [b for b in app.get("download_button") if "CSV" in b.proto.label and "All" not in b.proto.label]


def test_health_picked_check_lists_its_counted_and_checked_sets(app, store):
    """DCMA-03: Counted = the numerator, Counted + Checked not counted = the denominator, as run_standard counts."""
    _, results = _open_health(app, store)
    result = next(r for r in results if r.metric.id == "DCMA-03")
    assert result.numerator and result.denominator > result.numerator
    _pick(app, "DCMA", "DCMA-03")
    counted, checked, excluded = app.tabs
    assert counted.label == f"Counted ({result.numerator})"
    assert len(counted.dataframe[0].value) == result.numerator
    assert len(counted.dataframe[0].value) + len(checked.dataframe[0].value) == result.denominator
    assert excluded.label.startswith("Excluded")
    key = ["pred_code", "succ_code", "type"]  # DCMA-03 counts relationships (lags)
    assert set(map(tuple, counted.dataframe[0].value[key].to_numpy())) == set(
        map(tuple, result.flagged[key].to_numpy())
    )
    app.selectbox(key="health_sets_check:DCMA").set_value(None).run()
    assert not app.tabs  # un-picking clears it


@pytest.mark.parametrize("check_id", ["DCMA-12", "DCMA-13"])
def test_health_check_without_rows_shows_its_note(app, store, check_id):
    _, results = _open_health(app, store)
    result = next(r for r in results if r.metric.id == check_id)
    assert result.checked is None and result.note
    shown = f"**Note** · {ui.md_text(result.note)}"
    before = [m.value for m in app.markdown].count(shown)  # the check's own panel shows its note too
    _pick(app, "DCMA", check_id)
    assert not app.tabs
    assert [m.value for m in app.markdown].count(shown) == before + 1


def _sets_files(at, downloads, suffix=""):
    next(b for b in at.button if b.label == "Prepare all sets").click().run()
    _ok(at)
    long = _csv(_download(at, downloads, f"All sets (CSV){suffix}"))
    archive = _zip(_download(at, downloads, f"All sets (ZIP){suffix}"))
    return long, archive


@pytest.mark.parametrize("standard_id", ["P6", "DCMA", "DECM", "INTEGRITY"])
def test_health_all_sets_file_counts_each_check_as_the_check_does(app, store, downloads, standard_id):
    """Plain export: per check, `counted` rows = numerator, `counted` + `checked` rows = denominator."""
    from xerscope.analysis.quality.audit import split

    snapshot, results = _open_health(app, store, standard_id, anonymous=False)
    long, archive = _sets_files(app, downloads)
    assert list(long.columns[:3]) == ["check_id", "set", "note"]
    assert sorted(archive) == sorted(f"{r.metric.id}.csv" for r in results)
    for result in results:
        rows = long[long["check_id"] == result.metric.id]
        name = f"{standard_id} {result.metric.id}"
        sets = split(result, snapshot)
        if sets is None:
            assert len(rows) == 1 and rows["set"].isna().all(), name
            continue
        counted, checked = (rows["set"] == "counted").sum(), (rows["set"] == "checked").sum()
        assert counted == (result.numerator if result.numerator is not None else len(sets.counted)), name
        if result.denominator is not None:
            assert counted - sets.counted_outside + checked == result.denominator, name
        # one CSV per check holds the same rows
        assert len(_csv(archive[f"{result.metric.id}.csv"])) == len(rows), name


def test_health_screen_and_file_list_the_same_items(app, store, downloads):
    """P6-07 (relationships) and DCMA-03 (activities): each tab equals the file's rows of that set."""
    _open_health(app, store, "P6", anonymous=False)
    long, _ = _sets_files(app, downloads)
    for check_id, key in (("P6-07", ["pred_code", "succ_code", "type"]), ("P6-03", ["task_code"])):
        _pick(app, "P6", check_id)
        for tab, name in zip(app.tabs, ("counted", "checked", "excluded"), strict=True):
            shown = tab.dataframe[0].value if tab.dataframe else None
            rows = long[(long["check_id"] == check_id) & (long["set"] == name)]
            assert (0 if shown is None else len(shown)) == len(rows), (check_id, name)
            if shown is not None:
                assert sorted(map(tuple, shown[key].astype(str).to_numpy())) == sorted(
                    map(tuple, rows[key].astype(str).to_numpy())
                )


def test_health_all_sets_file_anonymised_holds_no_original_value(app, store, downloads):
    """Switch on: nothing before Prepare; then new IDs in the long file, the zip and the notes."""
    snapshot, results = _open_health(app, store, "DCMA")
    assert not [b for b in app.get("download_button") if b.proto.label.startswith("All sets")]
    long, archive = _sets_files(app, downloads, " · anonymized")
    originals = {v for v in set(store.history["task_code"]) | set(store.history["task_name"]) if isinstance(v, str)}
    files = list(store.labels)
    tables = [long, *(_csv(data) for data in archive.values())]
    for table in tables:
        cells = [cell for cell in table.astype(str).to_numpy().ravel() if isinstance(cell, str)]
        assert not set(cells) & originals
        assert not [cell for cell in cells if any(len(code) >= 5 and code in cell for code in originals)]
        assert not [
            cell for cell in cells if any(label.split(" · ")[-1].removesuffix(".xer") in cell for label in files)
        ]
    note = long.loc[long["check_id"] == "DCMA-12", "note"].iloc[0]
    assert "wd on XA" in note  # the activity is named, by its new ID
    summary = _csv(_download(app, downloads, "Summary (CSV) · anonymized"))
    assert "wd on XA" in summary.loc[summary["id"] == "DCMA-12", "note"].iloc[0]
    assert long["task_code"].dropna().str.fullmatch(r"XA[0-9A-F]{12}").all()


def test_health_summary_file_gains_the_notes(app, store, downloads):
    snapshot, results = _open_health(app, store, "DCMA", anonymous=False)
    summary = _csv(_download(app, downloads, "Summary (CSV)"))
    assert list(summary.columns[-3:]) == ["flagged", "baseline", "note"]
    for result in results:
        got = summary.loc[summary["id"] == result.metric.id, "note"].iloc[0]
        expected = result.note_with_baseline  # a note starting with +/- is CSV-guarded (csv_safe)
        assert (got if isinstance(got, str) else "") == csv_safe(pd.DataFrame({"n": [expected]}))["n"].iloc[0]
    assert "BL finish" in summary.loc[summary["id"] == "DCMA-13", "note"].iloc[0]


def test_debug_costs_block_serialises_without_streamlit_fallback(tmp_path, monkeypatch):
    """TASKRSRC with a cost (rows_with_cost 1) and no PROJCOST row (rows_with_cost "absent"): the
    costs block mixes numbers and text in one column, which Arrow cannot type without a fallback."""
    from streamlit import dataframe_util

    fallbacks = []
    monkeypatch.setattr(dataframe_util._LOGGER, "info", lambda msg, *a, **k: fallbacks.append(msg))
    assign = [dict(task_code="A", rsrc_id="R1", rsrc_type="RT_Labor", target_qty="40", target_cost="5000")]
    (tmp_path / "w1.xer").write_text(xer_text([todo("A")], assign=assign))
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/debug.py").run()
    _ok(at)
    assert not [m for m in fallbacks if "Arrow" in str(m)]


def test_changelog_tables_keep_their_filters_under_their_own_names(app):
    """Each table of the Changelog page is drawn with a key: its column filters are kept in the
    session under that name, not under the file and line of the call. On the demo, the list of all
    changes and the week-by-week table are long enough to carry filters; the table of categories
    (3 rows) is not."""
    app.switch_page("views/changelog.py").run()
    _ok(app)
    inputs = [*app.text_input, *app.multiselect]
    filter_keys = [widget.key for widget in inputs if (widget.key or "").startswith("filter:")]
    assert {key.split(":")[1] for key in filter_keys} == {"changelog_all", "changelog_weekly"}
    assert len(filter_keys) == len(set(filter_keys))


def test_earned_value_tables_keep_their_filters_under_their_own_names(app):
    """Each table of the Earned value page is drawn with a key: its column filters are kept in the
    session under that name, not under the file and line of the call. On the demo, with costs off,
    the calculation table (11 rows), the tasks table (29) and the table of the Earned Schedule min-max
    (28) are long enough to carry filters; the table of updates (8 rows) is not."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    inputs = [*app.text_input, *app.multiselect]
    filter_keys = [widget.key for widget in inputs if (widget.key or "").startswith("filter:")]
    assert {key.split(":")[1] for key in filter_keys} == {"ev_calculation", "ev_es_min_max", "ev_tasks"}
    assert len(filter_keys) == len(set(filter_keys))


def test_ppc_tables_keep_their_filters_under_their_own_names(app):
    """Each table of the PPC page is drawn with a key: its column filters are kept in the session
    under that name, not under the file and line of the call. On the demo's last week only the
    table of variances (24 rows), the lookahead's (14: the weeks that reach 1, 2 and 4 updates
    before) and what the baseline asks for (13) are long
    enough to carry filters: the weeks (7 rows), the commitments (4), the WBS (7)
    and the tasks that progressed (4) are not, and no milestone was committed nor unplanned work
    started."""
    app.switch_page("views/ppc.py").run()
    _ok(app)
    inputs = [*app.text_input, *app.multiselect]
    filter_keys = [widget.key for widget in inputs if (widget.key or "").startswith("filter:")]
    assert {key.split(":")[1] for key in filter_keys} == {"ppc_variances", "ppc_lookahead", "ppc_asked"}
    assert len(filter_keys) == len(set(filter_keys))


def test_health_tables_keep_their_filters_under_their_own_names(app):
    """Each table of the Schedule health page is drawn with a key: its column filters are kept in
    the session under that name, not under the file and line of the call. On the demo with the P6
    standard: the results (18 checks) and the lists of P6-12 (19 tasks) and P6-14 (13) are long
    enough to carry filters, the other lists and the parameters are not; the trend table (18 checks)
    comes with its button, the comparison (18 checks) with a report that types every check."""
    from xerscope.analysis import builtin_standards

    app.switch_page("views/health.py").run()
    _ok(app)

    def filter_names() -> set[str]:
        inputs = [*app.text_input, *app.multiselect]
        keys = [widget.key for widget in inputs if (widget.key or "").startswith("filter:")]
        assert len(keys) == len(set(keys))
        return {key.split(":")[1] for key in keys}

    assert filter_names() == {"health_results", "flag_P6-12", "flag_P6-14"}
    app.button(key="health_trend_btn").click().run()
    assert filter_names() == {"health_results", "flag_P6-12", "flag_P6-14", "health_trend"}
    lines = "".join(f"{metric.id},1,1\n" for metric in builtin_standards()["P6"].metrics)
    report = next(u for u in app.file_uploader if u.key == "report_csv_P6")
    report.set_value(("report.csv", f"id,found,total\n{lines}".encode(), "text/csv")).run()
    _ok(app)
    assert filter_names() == {"health_results", "flag_P6-12", "flag_P6-14", "health_trend", "health_report"}


def test_step_sources_read_the_same_under_the_ask_field_and_on_the_audit_page(app):
    """The line under a population's steps names each source once: its key alone when the source is
    a web page (the address is in docs/standards.md, Sources), its text otherwise. The Ask field's
    steps follow "ask" (a text); P6-04's on the Audit page follow Oracle's pages 101248 and 46282."""
    from xerscope.analysis.schedule.populations import STEP_SOURCES

    app.switch_page("views/gantt.py").run()
    _ask(app, "critical")
    _show_asked(app)
    assert f"ask: {STEP_SOURCES['ask']}" in [caption.value for caption in app.caption]
    app.switch_page("views/audit.py").run()
    app.get("button_group")[0].set_value("P6").run()
    app.selectbox(key="audit_check:P6").set_value("P6-04").run()
    _ok(app)
    assert "101248 · 46282" in [caption.value for caption in app.caption]


def test_without_addresses_takes_the_web_addresses_out_of_a_source():
    """An address in brackets goes with its brackets, a bare one alone, "www." as "http"; a source
    that is only an address leaves nothing; a text without one is unchanged."""
    cited = 'Schedule Log, Errors: "invalid loops" (https://docs.example.com/p6/99374.htm); Exceptions'
    assert ui.without_addresses(cited) == 'Schedule Log, Errors: "invalid loops"; Exceptions'
    assert ui.without_addresses("see www.example.com/page and PAM 200.1 §4.1") == "see and PAM 200.1 §4.1"
    assert ui.without_addresses("https://docs.example.com/101393.htm") == ""
    assert ui.without_addresses("DCMA-EA PAM 200.1 (Oct 2012), section 4") == "DCMA-EA PAM 200.1 (Oct 2012), section 4"


# what Streamlit's Markdown turns into a link by itself (GFM autolink literals): a web address, a mail address
AUTOLINK = re.compile(r"https?://|www\.|[\w.+-]+@[\w-]+\.[\w-]", re.IGNORECASE)


@pytest.mark.parametrize(
    "name",
    [
        "Pour slab, see https://example.com/pour_plan.htm",
        "HTTP://EXAMPLE.COM/A",
        "detail on www.example.com/a",
        "ask a.b@example.com",
        "(https://example.com) <https://example.com>",
    ],
)
def test_md_text_leaves_nothing_streamlit_would_turn_into_a_link(name):
    """A task or WBS name from a schedule file may hold an address: shown through ui.md_text it reads
    the same (once Markdown has taken its escapes away, and but for an invisible character) and
    holds nothing Streamlit links."""
    shown = ui.md_text(name).replace("\\", "")
    assert not AUTOLINK.search(shown), shown
    assert shown.replace(ui.NO_LINK, "") == name


def test_md_text_leaves_a_plain_name_as_it_was():
    assert ui.md_text("Pour slab L2 at 8:30, zone A.1") == "Pour slab L2 at 8:30, zone A\\.1"
    assert ui.NO_LINK not in ui.md_text("http is a protocol; www without a dot; 5 @ 3 bars")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "name", ["Block :a: level :100:", "Icon :material/bug: end", "Zone :red wall", "Zone:red", "Score :+1:"]
)
def test_md_text_breaks_every_shortcode(name):
    """Streamlit draws ":name:" as an emoji, ":material/name:" as an icon and ":red" as a colour
    (st.markdown): a text of a file keeps its characters."""
    for shown in (ui.md_text(name), ui.label_text(name)):
        assert not re.search(r":(?=[A-Za-z]|[\w+-]+:)", shown), shown
        assert shown.replace("\\", "").replace(ui.NO_LINK, "") == name


WEB_ADDRESS = re.compile(r"https?://|www\.")


def _texts(at) -> list[str]:
    return [element.value for kind in (at.caption, at.markdown, at.info, at.warning) for element in kind]


@pytest.mark.parametrize("standard_id", ["P6", "DCMA", "DECM", "INTEGRITY"])
def test_health_and_audit_write_no_web_address(app, standard_id):
    """The app shows no external link, and Streamlit turns a bare address into one: no text of the
    Schedule health page (every check open) or of the Audit page (the standard's first check)
    holds a web address. DECM and P6 name a web page as their reference, INTEGRITY's checks cite
    Oracle's pages in their source, the steps of P6's checks follow Oracle's pages."""
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value(standard_id).run()
    app.toggle(key="health_expand").set_value(True).run()
    _ok(app)
    assert not [text for text in _texts(app) if WEB_ADDRESS.search(text)]
    app.switch_page("views/audit.py").run()
    app.get("button_group")[0].set_value(standard_id).run()
    _ok(app)
    assert not [text for text in _texts(app) if WEB_ADDRESS.search(text)]


def test_every_table_of_the_debug_page_has_a_key_of_its_own():
    """The Debug page draws 41 tables, most of them too short to carry filters on the demo: read in
    the page's source, every call of its ``table`` passes a ``key``, each one a different name, none
    the key of another widget of the page (a table's key is also its dataframe's)."""
    import ast

    source = (Path(xerscope.__file__).parent / "app" / "views" / "debug.py").read_text(encoding="utf-8")
    calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]

    def keys_of(nodes) -> list[str]:
        keywords = [keyword for node in nodes for keyword in node.keywords if keyword.arg == "key"]
        return [keyword.value.value for keyword in keywords if isinstance(keyword.value, ast.Constant)]

    tables = [call for call in calls if isinstance(call.func, ast.Name) and call.func.id == "table"]
    table_keys = keys_of(tables)
    assert len(tables) == 50 and len(table_keys) == 50 and len(set(table_keys)) == 50
    assert all(key.startswith("debug_") for key in table_keys)
    other_keys = keys_of(call for call in calls if call not in tables)
    assert not set(table_keys) & set(other_keys)


def test_debug_tables_keep_their_filters_under_their_own_names(app):
    """On the demo the tables of the Debug page long enough to carry filters do so under their key,
    none under the file and line of the call."""
    app.switch_page("views/debug.py").run()
    _ok(app)
    inputs = [*app.text_input, *app.multiselect]
    names = {widget.key.split(":")[1] for widget in inputs if (widget.key or "").startswith("filter:")}
    assert names and all(name.startswith("debug_") for name in names), names


def test_every_table_of_the_app_has_a_key():
    """Read in the app's source: every call of ui.table (and of the Debug page's ``table``, the same
    function) passes a ``key``. A table's column filters are kept under that name; without one they
    were kept under the file and line of the call, which a moved line changed."""
    import ast

    keyless = []
    for path in sorted((Path(xerscope.__file__).parent / "app").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            called = node.func
            is_ui_table = (
                isinstance(called, ast.Attribute) and called.attr == "table" and ast.unparse(called.value) == "ui"
            )
            is_debug_table = isinstance(called, ast.Name) and called.id == "table"
            if (is_ui_table or is_debug_table) and not any(keyword.arg == "key" for keyword in node.keywords):
                keyless.append(f"{path.name}:{node.lineno}")
    assert not keyless, keyless


def test_a_table_without_a_key_is_refused():
    with pytest.raises(TypeError, match="key"):
        ui.table(pd.DataFrame({"a": [1]}))


def test_export_milestones_and_overview_tables_keep_their_filters_under_their_own_names(app):
    """The last tables drawn without a key. On the demo, long enough to carry filters: the preview
    of fact_activity on the Export page (200 rows) and the trend data of the Milestones page; the
    list of export tables and the updates of the Overview (8 rows) are not."""
    names = {}
    for page in ("export", "milestones", "overview"):
        app.switch_page(f"views/{page}.py").run()
        _ok(app)
        inputs = [*app.text_input, *app.multiselect]
        names[page] = {widget.key.split(":")[1] for widget in inputs if (widget.key or "").startswith("filter:")}
    assert names == {"export": {"export_fact_activity"}, "milestones": {"mta_trend"}, "overview": set()}


def test_table_column_filters_keep_the_matching_rows(app):
    app.switch_page("views/gantt.py").run()
    _ok(app)

    def task_table():
        return next(d.value for d in app.dataframe if "task_code" in d.value.columns)

    def task_filter():
        # the Gantt task list keeps its filters under its own name
        keys = (t for t in app.text_input if (t.key or "").startswith("filter:gantt_tasks:"))
        return next(t for t in keys if t.key.endswith(":task_code"))

    everything = task_table()
    assert len(everything) > 10  # long enough to carry filters
    task_filter().set_value("c3020").run()
    _ok(app)
    assert task_table()["task_code"].tolist() == ["C3020"]
    assert any(caption.value == f"1 of {len(everything):,} rows" for caption in app.caption)
    task_filter().set_value("").run()
    assert len(task_table()) == len(everything)


@pytest.mark.oracle("property")
def test_status_filter_keeps_only_the_rows_of_the_statuses_picked(app):
    """The status column's filter is a choice among its labels: the rows kept are those whose status
    is picked (ui._filtered), all the rows when none is picked."""
    app.switch_page("views/health.py").run()
    _ok(app)

    def results():
        return next(d.value for d in app.dataframe if {"status", "id"} <= set(d.value.columns))

    before = results()
    present = set(before["status"])
    assert {"Pass", "Fail"} <= present  # the sample has both, so a filter on one drops rows
    picker = "filter:health_results:status"
    app.multiselect(key=picker).set_value(["Pass"]).run()
    _ok(app)
    after = results()
    assert set(after["status"]) == {"Pass"}
    assert set(after["id"]) == set(before.loc[before["status"] == "Pass", "id"])
    assert 0 < len(after) < len(before)
    assert any(caption.value == f"{len(after)} of {len(before)} rows" for caption in app.caption)
    app.multiselect(key=picker).set_value(["Pass", "Fail"]).run()
    assert set(results()["id"]) == set(before.loc[before["status"].isin(["Pass", "Fail"]), "id"])
    app.multiselect(key=picker).set_value([]).run()
    assert len(results()) == len(before)


def _task_list(app):
    """The Task list under the chart: its key changes with a pick made elsewhere."""
    return next(box for box in app.selectbox if box.label == "Task")


def test_gantt_panel_keeps_the_picked_activity_when_the_filters_hide_it(app, store):
    app.switch_page("views/gantt.py").run()
    _ok(app)
    assert not any(
        {"data_date", "original_d"} <= set(d.value.columns) for d in app.dataframe
    )  # nothing picked, no panel
    app.session_state["gantt_task"] = "C3020"  # what a click on its row stores
    _open_task_tab(app, "History")
    history = next(d.value for d in app.dataframe if {"data_date", "original_d"} <= set(d.value.columns))
    assert len(history) == (store.history["task_code"] == "C3020").sum()  # one row per update holding it
    assert _task_list(app).value == "C3020"
    app.text_input[1].set_value("no task has this name").run()  # the Gantt search leaves C3020 out
    _ok(app)
    # the panel stays on C3020, opened from the chart or from a row of the panel, and says it is not drawn
    assert any({"data_date", "original_d"} <= set(d.value.columns) for d in app.dataframe)
    assert any("C3020" in caption.value and "not drawn" in caption.value for caption in app.caption)


def _open_task_tab(app, name: str) -> None:
    """Open one tab of the task's panel: History and Floats and constraints are written once open."""
    app.session_state["gantt_task_tabs"] = name
    app.run()
    _ok(app)


@pytest.mark.oracle("property")
def test_a_task_picked_schedules_no_other_update_until_its_history_is_opened(app, monkeypatch):
    """The first click took 5 s on 3,243 tasks: the logic of all eight updates, for tabs that were shut."""
    from xerscope.analysis.updates import activity_trail

    asked = []
    read = activity_trail.logic_by_update
    monkeypatch.setattr(activity_trail, "logic_by_update", lambda *given: asked.append(given) or read(*given))
    app.switch_page("views/gantt.py").run()
    app.session_state["gantt_task"] = "C3020"
    app.run()
    _ok(app)
    assert not asked
    _open_task_tab(app, "Floats and constraints")
    assert len(asked) == 1


def _panel_table(app, columns: set[str]) -> pd.DataFrame:
    return next(d.value for d in app.dataframe if columns <= set(d.value.columns))


def _relationship_tables(app) -> list[pd.DataFrame]:
    """The predecessors and successors tables of a task's relationships, in the order drawn (left, right)."""
    columns = {"task_code", "link type", "driving_link", "status", "on_longest_path", "total_float_d"}
    tables = [d.value for d in app.dataframe if columns <= set(d.value.columns)]
    assert len(tables) == 2, len(tables)
    return tables


def _trail(app, store) -> pd.DataFrame:
    """The table by update under the explorer: a column per status date, headed as the panel writes a date."""
    return _panel_table(app, {"task_code", f"{store.first.data_date:%d %b %Y}"})


@pytest.mark.oracle("property")
def test_gantt_panel_drills_through_logic_table_by_update_constraints_and_chain(app, store):
    """C3020 on the demo: its Logic rows carry the driving flag (recalculated: the XER has none) and the
    other task's longest path flag and float; the table by update, a column each, holds the
    tasks opened then the predecessors and successors of the one shown; opening a predecessor adds it;
    Back returns; the chain button draws the chain alone in the Gantt."""
    app.switch_page("views/gantt.py").run()
    app.session_state["gantt_task"] = "C3020"
    app.run()
    _ok(app)
    predecessors, successors = _relationship_tables(app)  # P6's Relationships tab: predecessors left
    assert predecessors["task_code"].tolist() == ["C3010", "E1020"]
    assert successors["task_code"].tolist() == ["C3030", "C3040"]
    predecessor = predecessors["task_code"].iloc[0]
    _open_task_tab(app, "Floats and constraints")
    trail = _trail(app, store)
    # the task opened, then its predecessors and successors (demo: C3010, E1020; C3030, C3040)
    assert list(zip(trail["role"], trail["task_code"], strict=True)) == [
        ("opened", "C3020"),
        ("predecessor", "C3010"),
        ("predecessor", "E1020"),
        ("successor", "C3030"),
        ("successor", "C3040"),
    ]
    assert len(trail.columns) == 3 + len(store)  # role, level, Task ID, then one column per update
    assert trail["level"].tolist()[1:] == [1, 1, 1, 1] and pd.isna(trail["level"].iloc[0])
    assert trail.iloc[0, 3].startswith("TF ")
    assert trail.iloc[2, 3].startswith("FS driving · TF ")  # E1020 -> C3020 drives in the first update
    app.number_input(key="gantt_trail_levels").set_value(2).run()  # their neighbours too
    _ok(app)
    deeper = _trail(app, store)
    assert (deeper["level"] == 2).any() and len(deeper) > len(trail)
    assert set(trail["task_code"]) <= set(deeper["task_code"])
    app.number_input(key="gantt_trail_levels").set_value(1).run()
    _ok(app)
    # the demo changes no constraint (tests/test_activity_trail.py covers a change): the panel says so
    _open_task_tab(app, "History")
    assert any("No constraint added" in caption.value for caption in app.caption)
    app.session_state["gantt_task"] = predecessor  # what a Logic row's button stores
    _open_task_tab(app, "Floats and constraints")
    after = _trail(app, store)
    assert after.loc[after["role"] == "opened", "task_code"].tolist() == ["C3020", predecessor]
    assert "C3020" in after.loc[after["role"] == "successor", "task_code"].tolist()  # the predecessor's successor
    app.button(key="gantt_trail_back").click().run()
    _ok(app)
    assert app.session_state["gantt_task"] == "C3020"
    app.button(key="task_chain_show").click().run()
    _ok(app)
    focus = app.session_state["gantt_focus"]
    assert focus.tasks == ("C3020",) and predecessor in focus.linked


def _logic_graph(app) -> dict:
    """The logic explorer's data: the page's second component, after the Gantt."""
    return json.loads(app.get("bidi_component")[1].proto.json)


@pytest.mark.oracle("characterization")
def test_gantt_logic_explorer_draws_the_changes_since_the_update_picked(app, store):
    """C3040 on the demo: between the updates of 21 and 28 September its link to C3060 was deleted and
    C3045 slipped in between. Since the previous update, nothing of that; since 21 September, all of it.
    The task opened before is where Back returns."""
    app.switch_page("views/gantt.py").run()
    assert len(app.main.get("bidi_component")) == 1  # nothing picked: the Gantt alone
    app.session_state["gantt_task"] = "C3040"
    app.run()
    _ok(app)
    assert {link["state"] for link in _logic_graph(app)["links"]} == {"unchanged"}
    since = app.selectbox(key="gantt_logic_since")
    assert since.options == store.labels[-2::-1] and since.value == store.labels[-2]
    since.set_value(next(label for label in store.labels if label.startswith("2026-09-21"))).run()
    _ok(app)
    graph = _logic_graph(app)
    links = {(link["from"], link["to"]): link["state"] for link in graph["links"]}
    assert links == {
        ("C3020", "C3040"): "unchanged",
        ("C3040", "C3045"): "added",
        ("C3040", "C3060"): "deleted",
        ("C3045", "C3060"): "added",
    }
    assert {node["code"]: node["state"] for node in graph["nodes"]}["C3045"] == "added"
    first = app.selectbox(key="gantt_snap")
    first.set_value(first.options[-1] if first.options[0] == store.labels[-1] else first.options[0]).run()
    _ok(app)  # the first update has none before it: the logic alone, and the picker says so
    assert app.selectbox(key="gantt_logic_since").disabled
    assert _logic_graph(app)["since"] == ""


def test_gantt_a_click_in_the_chart_picks_an_activity_drawn_only(app):
    """A click stores the row's Activity ID (the chart's callback); the run it causes picks it when
    the chart draws it, and ignores it otherwise, keeping the activity picked before."""
    app.switch_page("views/gantt.py").run()
    app.session_state["gantt_clicked"] = "C3020"  # what the callback stores for a click on its row
    app.run()
    _ok(app)
    assert app.session_state["gantt_task"] == "C3020" and "gantt_clicked" not in app.session_state
    assert _task_list(app).value == "C3020"
    app.session_state["gantt_clicked"] = "NOT-DRAWN"
    app.run()
    _ok(app)
    assert app.session_state["gantt_task"] == "C3020"


@pytest.mark.oracle("property")
def test_a_click_in_the_chart_is_kept_when_the_browser_still_sends_the_list_before_it(app):
    """A run started before the browser has the list of the last pick carries the list's former value: it is not
    a choice. A choice made in the list is."""
    app.switch_page("views/gantt.py").run()
    app.session_state["gantt_clicked"] = "C3020"
    app.run()
    before = app._tree.get_widget_states()
    app.session_state["gantt_clicked"] = "C3040"
    app.run()
    app._run(before)
    _ok(app)
    assert app.session_state["gantt_task"] == "C3040" == _task_list(app).value
    _task_list(app).set_value("C3020").run()
    assert app.session_state["gantt_task"] == "C3020" == _task_list(app).value


def test_a_finish_that_goes_later_reads_negative_and_red_on_every_readout(app):
    """Demo series: the forecast finish goes 2 working days later in the last update and 15 since the
    first (tests/test_weekly.py); the CIV node finishes after its baseline finish. Each readout shows
    working days lost as a negative number, drawn by st.metric in its normal colours (negative = red):
    a readout left on "inverse" would draw the loss in green."""
    normal = 0  # st.metric delta_color as AppTest reports it: 0 normal, 1 inverse, 2 off

    def readout(label):
        return next(m for m in app.metric if m.label == label)

    app.switch_page("views/changelog.py").run()
    _ok(app)
    finish = readout("Forecast finish")
    assert (finish.delta, finish.color) == ("-2.0 wd", normal)
    assert any("a later date reads negative" in caption.value for caption in app.caption)
    app.switch_page("views/gantt.py").run()
    app.selectbox(key="gantt_node").set_value("7003").run()  # demo WBS "CIV"
    _ok(app)
    finish = readout("Forecast finish")
    assert finish.delta.startswith("-") and finish.delta.endswith(" wd vs BL") and finish.color == normal
    app.selectbox(key="gantt_node").set_value("__project__").run()  # back to the whole project
    app.session_state["gantt_task"] = "M9999"  # the project finish milestone: it follows the forecast finish
    _open_task_tab(app, "History")
    finishes = [metric for metric in app.metric if metric.label == "Forecast finish"]
    finish = finishes[0]  # the task panel, above the node's figures
    assert (finish.delta, finish.color) == ("-15.0 wd since first", normal)


@pytest.mark.parametrize(
    ("delta", "colour", "expected"),
    [
        ("+0 this week", "inverse", "off"),  # no change: neutral, not red
        ("+0.0 wd", "normal", "off"),
        ("−0 wd", "normal", "off"),
        ("+0.051", "normal", "normal"),  # a small change is still a change
        ("+2 wd vs previous update", "inverse", "inverse"),
        ("-12.5", "normal", "normal"),
        (None, "normal", "normal"),
        (3, "normal", "normal"),
        (0, "normal", "off"),
    ],
)
def test_a_change_of_zero_is_drawn_neutral(delta, colour, expected):
    assert ui.delta_colour(delta, colour) == expected


def test_debug_block_10_compares_a_p6_export_and_keeps_the_activity_list_out_of_the_zip(app, store, downloads):
    """An export built from xerscope's own PV and EV matches it: no activity in gap; block 10 in the
    anonymized zip as four tables with no Activity ID; the activity list on screen only."""
    import io
    import zipfile

    from xerscope.analysis.against_baseline.evm import earned

    app.switch_page("views/debug.py").run()
    values = earned(app.session_state["store"].latest, app.session_state["baseline"])
    export = pd.DataFrame(
        {
            "Activity ID": values.index,
            "Planned Value Labor Units": values["pv_hr"],
            "Earned Value Labor Units": values["ev_hr"],
            "Schedule % Complete": values["schedule_pct"],
        }
    )
    app.file_uploader(key="debug_p6_export").set_value(
        ("p6.csv", export.to_csv(index=False).encode(), "text/csv")
    ).run()
    _ok(app)
    assert any(c.value.startswith("Tasks in gap (PV or EV)") for c in app.caption)
    next(b for b in app.button if b.label == "Build diagnostic").click().run()
    _ok(app)
    with zipfile.ZipFile(io.BytesIO(_download(app, downloads, "Download diagnostic (.zip) · anonymized"))) as archive:
        names = [n for n in archive.namelist() if n.startswith("10_")]
        causes = pd.read_csv(io.BytesIO(archive.read("10_pv_p6_gap_causes.csv")), encoding="utf-8-sig")
        text = "".join(archive.read(n).decode("utf-8-sig") for n in names)
    assert len(names) == 4 and causes.loc[0, "gap_activities"] == 0
    assert not set(store.latest.activities["task_code"]) & {c for line in text.splitlines() for c in line.split(",")}


def test_score_cards_not_computed_show_a_short_value(app):
    """A card cuts a long value with an ellipsis: the state goes in the change line instead."""
    cards = [m for m in app.metric if m.label.endswith(" score")]
    assert len(cards) == 4
    assert all(m.value == "–" and m.delta == "not computed yet" for m in cards)


def test_score_cards_include_a_standard_of_the_standards_folder(sample_dir, tmp_path, monkeypatch):
    """A standard read from XERSCOPE_STANDARDS gets its score card beside the four built-in ones,
    with the standard's name; the Schedule health and Audit pages already list it."""
    from xerscope.analysis.quality.standards import template_text

    (tmp_path / "mine.toml").write_text(template_text(), encoding="utf-8")  # id CUSTOM, "My standard"
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_STANDARDS", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    cards = [m.label for m in at.metric if m.label.endswith(" score")]
    assert len(cards) == 5 and cards[-1] == "My standard score"


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("config_loaded", "config_read", "fonts_inlined"),
    [(True, "yes", "no"), (False, "no — start with `xerscope app`", "yes")],
)
def test_runtime_block_names_what_the_app_read(app, monkeypatch, config_loaded, config_read, fonts_inlined):
    """Debug block 12, read from the table the page draws: the ten settings in order, the config
    read and the fonts inlined as fallback opposite to each other, the package that runs."""
    monkeypatch.setattr(ui, "theme_loaded", lambda: config_loaded)
    app.switch_page("views/debug.py").run()
    _ok(app)
    assert any("12 · App runtime" in e.label for e in app.expander)
    page_table = next(d.value for d in app.dataframe if list(d.value.get("setting", [])) == RUNTIME_SETTINGS)
    values = page_table.set_index("setting")["value"]
    assert values["Config read"] == config_read
    assert values["Fonts inlined as fallback"] == fonts_inlined
    assert values["Package"] == str((Path(__file__).parents[1] / "src" / "xerscope").resolve())
    assert values["Streamlit"] == streamlit.__version__
    assert values["Python"] == platform.python_version()


def test_font_fallback_inlines_both_faces():
    """Without the config (no static folder served), the theme's four font files come as data: URLs."""
    css = font_fallback_css()
    assert css.count("data:font/woff2;base64,") == 4
    assert all(f'font-family: "{family}"' in css for family in ("Hanken Grotesk", "IBM Plex Sans", "IBM Plex Mono"))


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize("config_loaded", [True, False])
def test_apply_style_writes_the_colour_variables_the_style_sheet_reads(monkeypatch, config_loaded):
    """apply_style sends one `:root` block (accent, --s1 to --s6 from viz/charts.py SERIES, one
    --status-<name> per STATUS entry), the fonts as data: URLs only without the config, then style.css.
    Colours are written here as in viz/charts.py."""
    sent = []
    monkeypatch.setattr(theme.st, "html", sent.append)
    monkeypatch.setattr(theme, "theme_loaded", lambda: config_loaded)
    theme.apply_style()
    (html,) = sent
    root = html.split("}", 1)[0]
    series = ["#3478e6", "#d0652a", "#2f9e8f", "#a27f1f", "#c0509a", "#7c5ce6"]
    status = {
        "critical": "#c0392b",
        "warning": "#a15c00",
        "good": "#2e7d32",
        "complete": "#818e9f",
        "info": "#1d6a73",
        "muted": "#5b6b82",
    }
    assert "--accent: light-dark(#2456d6, #7fa8ff);" in root
    for number, colour in enumerate(series, start=1):
        assert f"--s{number}: {colour};" in root
    assert "--s0:" not in root and "--s7:" not in root
    for name, colour in status.items():
        assert f"--status-{name}: {colour};" in root
    # every series and status variable the style sheet reads is defined in the block
    sheet = theme.STYLE.read_text(encoding="utf-8")
    for used in set(re.findall(r"var\(--(s\d|status-[a-z]+)", sheet)):
        assert f"--{used}: #" in root, used
    assert html.endswith(sheet + "</style>")
    assert html.count("data:font/woff2;base64,") == (0 if config_loaded else 4)


def test_the_update_picked_on_one_page_is_the_update_of_every_page(app, store):
    """One choice of update for the session: picked on Schedule health, the Gantt and Earned value
    open on it; a page never visited starts on it too."""
    app.switch_page("views/health.py").run()
    older = store.labels[0]
    app.selectbox(key="health_snap").set_value(older).run()
    _ok(app)
    app.switch_page("views/gantt.py").run()
    _ok(app)
    assert app.selectbox(key="gantt_snap").value == older
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    assert app.selectbox(key="ev_snap").value == older


def test_a_check_opens_the_gantt_on_its_tasks_and_the_audit_on_itself(app):
    """Schedule health: the tasks a failed check lists open the Gantt filtered on them, on the
    update shown; Audit this check opens the Audit on that standard, check and update."""
    app.switch_page("views/health.py").run()
    _ok(app)
    app.toggle(key="health_expand").set_value(True).run()
    opener = next(b for b in app.button if b.key and b.key.startswith("gantt_P6-"))
    metric_id = opener.key.removeprefix("gantt_")
    opener.click().run()
    _ok(app)
    focus = app.session_state["gantt_focus"]
    assert focus.label.startswith(metric_id) and focus.tasks
    assert app.session_state["snap_choice"] == app.session_state["health_snap"]
    app.switch_page("views/gantt.py").run()
    _ok(app)
    drawn = {r["id"] for r in _gantt_data(app)["rows"] if r["kind"] == "task"}
    assert drawn == {f"a:{code}" for code in focus.tasks}
    app.button(key="gantt_focus_clear").click().run()
    _ok(app)
    assert app.session_state["gantt_focus"] is None
    app.switch_page("views/health.py").run()
    app.toggle(key="health_expand").set_value(True).run()
    app.button(key=f"audit_{metric_id}").click().run()
    _ok(app)
    assert app.session_state["audit_std"] == "P6" and app.session_state["audit_check:P6"] == metric_id


@pytest.mark.oracle("property")
def test_every_page_is_a_tab_of_one_of_the_six_entries_of_the_menu(app):
    """The menu in the order a schedule is read; the pages of an entry are tabs above the page, the current entry
    and the current tab in bold and in words, which a screen reader says. Report, set aside, is in neither."""
    menu = {
        "Overview": [],
        "Schedule": ["Gantt & WBS", "Tasks", "Milestone trend"],
        "Changes": ["Changelog", "Delay analysis"],
        "Progress": ["Earned value", "PPC & progress", "Site items"],
        "Quality": ["Schedule health", "Audit", "Messages"],
        "Reports": ["Export for Power BI", "Debug"],
    }
    first_pages = ["overview", "gantt", "changelog", "earned_value", "health", "export"]

    def labels(block, count):
        return [link.proto.label for link in block.get("page_link")][:count]

    def named(names, current):
        return [f"**{name}** *(current)*" if name == current else name for name in names]

    for page, (entry, tabs) in zip(first_pages, menu.items(), strict=True):
        app.switch_page(f"views/{page}.py").run()
        _ok(app)
        assert labels(app.sidebar, len(menu)) == named(menu, entry)
        assert labels(app.main, len(tabs)) == named(tabs, tabs[0] if tabs else None)
    app.switch_page("views/report.py").run()
    assert labels(app.sidebar, len(menu))[-1] == "**Reports** *(current)*"
    assert labels(app.main, None) == menu["Reports"]


@pytest.mark.oracle("property")
def test_overview_says_the_finish_then_what_is_under_a_threshold(app):
    """Demo series: 15 working days lost since the first update, 2 in the last (tests/test_weekly.py). "To look at"
    gives each figure under a threshold with its page; the P6 checks join it once computed (score 29 %, 5 of 17)."""
    app.switch_page("views/overview.py").run()
    _ok(app)
    assert app.title[0].value == "The project finishes on 23 Mar 2027: 15 working days lost since the first update"
    assert any(caption.value.startswith("This update: 2 working days lost.") for caption in app.caption)

    def to_look_at():
        return [_shown(text.value).partition("  \n")[::2] for text in app.markdown if "  \n" in text.value]

    performance = [
        ("**Finish**", "The finish went later in this update: 2 working days lost."),
        ("**Commitments**", "PPC is 67 %, under the 80 % target; 3 of the 6 periods read are below it."),
        ("**Earned value**", "SPI is 0.68: less work earned than planned to date."),
    ]
    assert to_look_at() == performance
    app.button(key="overview_scores").click().run()
    _ok(app)
    assert to_look_at() == [*performance, ("**Schedule quality**", "12 of the 17 P6 criteria evaluated fail.")]
    links = [link.proto.label for link in app.main.get("page_link")]
    assert links == ["See Delay analysis", "See PPC & progress", "See Earned value", "See Schedule health"]


@pytest.mark.oracle("property")
def test_overview_of_one_update_says_the_finish_alone(one_file_app):
    """Nothing to compare with: no move in the title, nothing to look at."""
    _ok(one_file_app)
    assert re.fullmatch(r"The project finishes on \d{2} \w{3} \d{4}", one_file_app.title[0].value)
    assert "No figure crossed a threshold in this update." in [caption.value for caption in one_file_app.caption]


@pytest.mark.oracle("property")
def test_audit_opens_on_the_p6_checks_as_health_does(app):
    """A direct visit offers the checks of P6 Check Schedule: only the check is left to pick."""
    app.switch_page("views/audit.py").run()
    _ok(app)
    assert app.session_state["audit_std"] == "P6"
    assert app.selectbox(key="audit_check:P6").value is None


@pytest.mark.oracle("property")
def test_schedule_health_opens_when_the_standard_kept_is_gone(app):
    """A kept value can name a standard no longer offered: a file taken out of the standards folder."""
    app.switch_page("views/health.py").run()
    app.switch_page("views/overview.py").run()
    app.session_state["health_std"] = "GONE"
    app.switch_page("views/health.py").run()
    _ok(app)


@pytest.mark.oracle("property")
def test_audit_this_check_wins_over_the_check_kept(app):
    """ "Audit this check" of Schedule health writes the keys of the pickers, which keep their values."""
    app.switch_page("views/audit.py").run()
    app.selectbox(key="audit_check:P6").set_value("P6-01").run()
    app.switch_page("views/health.py").run()
    app.toggle(key="health_expand").set_value(True).run()
    app.button(key="audit_P6-02").click().run()
    _ok(app)
    assert app.selectbox(key="audit_check:P6").value == "P6-02"


@pytest.mark.oracle("property")
def test_audit_asks_again_when_the_standard_kept_is_gone(app):
    """A kept value can name a standard no longer offered: a file taken out of the standards folder."""
    app.switch_page("views/audit.py").run()
    app.switch_page("views/overview.py").run()
    app.session_state["audit_std"] = "GONE"
    app.switch_page("views/audit.py").run()
    _ok(app)
    assert [info.value for info in app.info] == ["Pick a standard, then a check."]
    app.session_state["audit_std"], app.session_state["audit_check:P6"] = "P6", "GONE"
    app.run()
    _ok(app)
    assert [info.value for info in app.info] == ["Pick a check."]


def test_a_table_with_task_ids_offers_to_open_the_gantt(app):
    """A table with Task IDs (here the milestone slips) is selectable: without a selected row it says
    how to open a task in the Gantt."""
    app.switch_page("views/milestones.py").run()
    _ok(app)
    assert any(c.value.startswith("Select a row: a button then opens its task in the Gantt") for c in app.caption)


@pytest.mark.oracle("property")
def test_a_row_selected_in_the_session_opens_its_task_in_the_gantt(app):
    """A selection set in the session state, as a click on the third row of the milestone slips would leave
    it: the button names that row's task and opens the Gantt on it."""
    app.switch_page("views/milestones.py").run()
    slips = next(table for table in app.dataframe if str(table.key).startswith("mta_slips:"))
    task_code = slips.value["task_code"].iloc[2]
    app.session_state[slips.key] = {"selection": {"rows": [2], "columns": [], "cells": []}}
    app.run()
    button = app.button(key="mta_slips:open")
    assert button.label == f"Open {task_code} in the Gantt"
    button.click().run()
    _ok(app)
    assert app.session_state["gantt_task"] == task_code


@pytest.mark.oracle("property")
def test_the_open_in_gantt_button_opens_the_task_of_the_selected_row(monkeypatch):
    """The button of a table opens the Gantt on the row selected (index 1 -> A200), not the first
    row; with no row selected the table shows the invitation and opens nothing."""
    frame = pd.DataFrame({"task_code": ["A100", "A200", "A300"]})
    opened, labels, captions = [], [], []
    monkeypatch.setattr(ui.st, "button", lambda label, **kwargs: labels.append(label) or True)
    monkeypatch.setattr(ui.st, "caption", captions.append)
    selected_second_row = SimpleNamespace(selection=SimpleNamespace(rows=[1]))
    ui._open_in_gantt_button(selected_second_row, frame, "demo", opened.append)
    assert opened == ["A200"]
    assert len(labels) == 1 and "A200" in labels[0] and not captions
    for nothing_selected in (None, SimpleNamespace(selection=SimpleNamespace(rows=[]))):
        ui._open_in_gantt_button(nothing_selected, frame, "demo", opened.append)
    assert opened == ["A200"] and len(labels) == 1
    assert captions == ["Select a row: a button then opens its task in the Gantt."] * 2


def test_debug_page_and_runtime_block_are_not_shown_on_a_locked_deployment(sample_dir, monkeypatch):
    """XERSCOPE_DATA_LOCKED (the remote stack): no Debug page unless XERSCOPE_DEBUG_PAGE=1, and even
    then not the block that names the server's folders, package path and versions."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "1")
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        at.switch_page("views/debug.py")
    monkeypatch.setenv("XERSCOPE_DEBUG_PAGE", "1")
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/debug.py").run()
    _ok(at)
    assert not any("12 · App runtime" in e.label for e in at.expander)
    assert len([e for e in at.expander if e.key and e.key.startswith("debug_")]) == 14
    assert any("13 · Calendar detail" in e.label for e in at.expander)  # the calendar block stays on a locked instance
    assert any("14 · Ask vocabulary" in e.label for e in at.expander)  # counts only; the download needs exports plain


# --- visual defects (Playwright campaign): what AppTest can see of each fix --------------------


def test_audit_lists_every_standard_in_one_full_width_control(app):
    """The segmented control stood in a narrow column and cut its labels: it is on a row of its
    own, the Update and Check pickers under it."""
    app.switch_page("views/audit.py").run()
    _ok(app)
    control = app.get("button_group")[0]
    assert control.proto.label == "Standard"
    names = [o.content for o in control.proto.options]
    assert len(names) == 4 and "P6 Check Schedule" in names and "Integrity" in names


def test_earned_value_vac_delta_starts_with_its_sign_and_indices_read_to_two_decimals(app):
    """st.metric colours a delta by the sign it starts with: "VAC -648 h" read as a gain. The first update is the
    baseline of the latest alone: the SPI has no change since an update that was not measured."""
    app.switch_page("views/earned_value.py").run()
    _ok(app)
    metrics = {m.label: m for m in app.metric}
    assert re.fullmatch(r"[+-][\d,]+ h", metrics["EAC"].delta), metrics["EAC"].delta
    assert "VAC" in metrics["EAC"].proto.help
    assert re.fullmatch(r"\d\.\d\d", metrics["SPI (labor units)"].value)
    assert metrics["SPI (labor units)"].delta == ""
    series = next(d.value for d in app.dataframe if {"data_date", "spi"} <= set(d.value.columns))
    assert pd.isna(series["spi"].iloc[0]) and series["spi"].dtype == float  # a number, so it sorts as one
    drawn = next(d.proto for d in app.dataframe if {"data_date", "spi"} <= set(d.value.columns))
    assert drawn.placeholder == "–" and json.loads(drawn.columns)["spi"]["type_config"]["format"] == "%.2f"


def test_gantt_table_view_writes_a_dash_for_a_missing_float_and_shrinks_to_its_rows(app):
    app.switch_page("views/gantt.py").run()
    _ok(app)
    drawn = next(d for d in app.dataframe if "total_float_d" in d.value.columns)
    missing = drawn.value["total_float_d"]  # numbers, so that the column filters and sorts as numbers
    assert missing.dtype == float and missing.isna().any() and drawn.proto.placeholder == "–"
    data = _gantt_data(app)
    opened = [r for r in data["rows"] if r["parent"] is None or r["parent"] in data["open"]]
    assert len(opened) < 20 and data["height"] < 680  # a short tree takes less than the cap


@pytest.mark.oracle("property")
def test_a_missing_number_reads_as_a_dash_in_a_table(app):
    """st.dataframe writes "None" for a missing number unless told what to write. The Changelog of
    the demo holds changes without a Δ (a status, an actual date): every table writes the dash the
    text columns already take (``ui.blank_missing``)."""
    app.switch_page("views/changelog.py").run()
    _ok(app)
    changes = next(d for d in app.dataframe if "delta" in d.value.columns)
    assert changes.value["delta"].isna().any()  # numbers, some missing: not a text column
    assert {d.proto.placeholder for d in app.dataframe} == {"–"}


@pytest.mark.oracle("property")
def test_the_audit_settings_are_read_as_text_not_as_dates(app):
    """The sheet's "now" column holds a target ("<= 0") or a parameter. ``ui.COLUMNS`` knows a
    "now" that is a date (the Changelog's), and the target was drawn as 2000-01-01."""
    app.switch_page("views/audit.py").run()
    app.get("button_group")[0].set_value("DCMA").run()
    app.selectbox(key="audit_check:DCMA").set_value("DCMA-02").run()
    _ok(app)
    sheet = next(d for d in app.dataframe if list(d.value.columns) == ["setting", "now", "default", "accepts"])
    assert sheet.value.loc[0, ["now", "default"]].tolist() == ["<= 0", "<= 0"]  # dcma.toml, DCMA-02
    drawn_as = json.loads(sheet.proto.columns)
    kinds = {name: drawn_as[name]["type_config"]["type"] for name in sheet.value.columns}
    assert kinds == {"setting": "text", "now": "text", "default": "text", "accepts": "text"}


@pytest.mark.oracle("characterization")
def test_the_audit_says_the_settings_in_use_above_the_calculation_sheet(app):
    """The sheet of a built-in check is written for P6's shipped settings (x = 352 h); the line above it gives
    those the page audits, here another x."""
    app.switch_page("views/audit.py").run()
    app.selectbox(key="audit_check:P6").set_value("P6-04").run()
    _ok(app)

    def line() -> str:
        said = [_shown(c.value) for c in app.caption if "settings as shipped" in c.value]
        assert len(said) == 1
        return said[0]

    assert "remaining duration > 352 hours" in line() and "< 5 %" in line()
    next(number for number in app.number_input if number.label == "limit_hours").set_value(100.0).run()
    _ok(app)
    assert "remaining duration > 100 hours" in line()


@pytest.fixture
def float_audit(sample_dir, tmp_path, monkeypatch):
    """The Audit page on CUS-06 of the template standard: rule "float", op ">", 30 days, target <= 10%."""
    from xerscope.analysis.quality.standards import template_text

    (tmp_path / "mine.toml").write_text(template_text(), encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_STANDARDS", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/audit.py").run()
    at.get("button_group")[0].set_value("CUSTOM").run()
    at.selectbox(key="audit_check:CUSTOM").set_value("CUS-06").run()
    _ok(at)
    return at


FLOAT = "audit:CUSTOM:CUS-06"


def _settings_in_words(at) -> list[str]:
    """The sentences under the settings form (the only st.info of the Audit page once a check is picked)."""
    (said,) = at.info
    return _shown(said.value).split("  \n")


def _toml(at) -> str:
    return next(c.value for c in at.code if c.value.startswith("[[metric]]"))


@pytest.mark.oracle("property")
def test_a_standard_uploaded_again_is_audited_with_its_new_settings(app):
    """The template standard, then the same id with CUS-06 at 5 days and <= 50%, nothing touched: the form holds
    the new file's values and no Audit line is drawn. A value then typed survives a visit to another page."""
    from xerscope.analysis.quality.standards import loads_standard, template_text

    second = template_text().replace("value = 30", "value = 5").replace('target = "<= 10%"', 'target = "<= 50%"')
    app.session_state["uploaded_standards"] = {"CUSTOM": loads_standard(template_text())}
    app.switch_page("views/audit.py").run()
    app.get("button_group")[0].set_value("CUSTOM").run()
    app.selectbox(key="audit_check:CUSTOM").set_value("CUS-06").run()
    app.session_state["uploaded_standards"] = {"CUSTOM": loads_standard(second)}
    app.run()
    _ok(app)

    def form() -> tuple:
        value = next(number.value for number in app.number_input if number.label == "value")
        return value, next(text.value for text in app.text_input if text.label == "Target")

    assert form() == (5.0, "<= 50%")
    assert "Audit" not in [metric.label for metric in app.metric]
    next(number for number in app.number_input if number.label == "value").set_value(7.0).run()
    app.switch_page("views/overview.py").run()
    app.switch_page("views/audit.py").run()
    app.get("button_group")[0].set_value("CUSTOM").run()
    app.selectbox(key="audit_check:CUSTOM").set_value("CUS-06").run()
    _ok(app)
    assert form() == (7.0, "<= 50%")


@pytest.mark.oracle("property")
def test_the_audit_of_bei_from_the_baseline_neither_asks_for_nor_keeps_missing_baseline(app):
    """CUS-12 of the template writes ``missing_baseline = "ignore"``, which ``due_from = "baseline"``
    does not read: the form drops it, the check is computed, and "snapshot" finds the value again."""
    from xerscope.analysis.quality.standards import loads_standard, template_text

    app.session_state["uploaded_standards"] = {"CUSTOM": loads_standard(template_text())}
    app.switch_page("views/audit.py").run()
    app.get("button_group")[0].set_value("CUSTOM").run()
    app.selectbox(key="audit_check:CUSTOM").set_value("CUS-12").run()
    _ok(app)

    def missing_baseline() -> list:
        return [box.value for box in app.selectbox if box.label == "missing_baseline"]

    def due_from():
        return next(box for box in app.selectbox if box.label == "due_from")

    assert missing_baseline() == ["ignore"]
    due_from().set_value("baseline").run()
    _ok(app)
    assert not app.error and missing_baseline() == []
    assert 'due_from = "baseline"' in _toml(app) and "missing_baseline" not in _toml(app)
    due_from().set_value("snapshot").run()
    _ok(app)
    assert missing_baseline() == ["ignore"]


@pytest.mark.oracle("property")
def test_the_audit_form_asks_for_the_parameters_then_for_the_target_and_says_both(float_audit):
    """Target stood above ``op`` and ``value``: two comparisons in one column, nothing saying that
    the second flags a task and the first judges the share. Two titled blocks, in that order, and
    under them the settings in sentences, which follow every change."""
    at = float_audit
    blocks = [m.value for m in at.markdown if m.value.startswith("##### ")]
    assert blocks == ["##### Rule parameters", "##### Target"]
    assert _settings_in_words(at) == [
        "Excludes: completed tasks, level of effort.",
        "Flagged when total float > 30 days.",
        "Passes when flagged / checked is ≤ 10 %.",
    ]
    at.text_input(key=f"{FLOAT}:target").set_value("< 5%").run()
    at.number_input(key=f"{FLOAT}:value").set_value(40.0).run()
    _ok(at)
    assert _settings_in_words(at)[1:] == [
        "Flagged when total float > 40 days.",
        "Passes when flagged / checked is < 5 %.",
    ]
    assert [n.proto.format for n in at.number_input] == ["%g"]  # 40, not 40.00


@pytest.mark.oracle("property")
def test_the_audit_form_asks_for_the_end_of_a_band_only_under_a_band(float_audit):
    """``value_max`` was always drawn, at 0.00, and a number typed there under ">" was ignored
    without a word, then written in the TOML block. It is asked for under "between" alone, its
    value is kept for the session, and the block holds it only when the check reads it."""
    at = float_audit
    assert [n.label for n in at.number_input] == ["value"]
    at.selectbox(key=f"{FLOAT}:op").set_value("between").run()
    assert [n.label for n in at.number_input] == ["value", "value_max"]
    # the band opens on a valid end, the value itself: no refusal before anything is typed
    assert not at.error and at.number_input(key=f"{FLOAT}:value_max").value == 30.0
    assert "== n" in next(c.value for c in at.caption if c.value.startswith("The result that passes."))
    at.number_input(key=f"{FLOAT}:value").set_value(40.0).run()
    assert "needs value_max (30.0) >= value (40.0)" in _shown(at.error[0].value)  # once drawn, the end is kept
    at.number_input(key=f"{FLOAT}:value").set_value(30.0).run()
    at.number_input(key=f"{FLOAT}:value_max").set_value(60.0).run()
    _ok(at)
    assert not at.error and "Flagged when total float is from 30 to 60 days (both included)." in _settings_in_words(at)
    assert 'op = "between", value = 30, value_max = 60, unit = "days"' in _toml(at)
    at.selectbox(key=f"{FLOAT}:op").set_value("<=").run()
    _ok(at)
    assert [n.label for n in at.number_input] == ["value"]
    assert "value_max" not in _toml(at) and "Flagged when total float ≤ 30 days." in _settings_in_words(at)
    at.selectbox(key=f"{FLOAT}:op").set_value("between").run()
    assert at.number_input(key=f"{FLOAT}:value_max").value == 60.0  # the session kept it


@pytest.mark.oracle("property")
def test_reset_puts_every_setting_of_the_audit_back_and_a_rule_without_parameter_has_one_block(float_audit):
    at = float_audit
    at.selectbox(key=f"{FLOAT}:op").set_value("<").run()
    at.text_input(key=f"{FLOAT}:target").set_value("< 5%").run()
    assert [m.label for m in at.metric if m.label.startswith("Audit")]  # the audited result beside the standard's
    at.button(key=f"{FLOAT}:reset").click().run()
    _ok(at)
    assert at.selectbox(key=f"{FLOAT}:op@1").value == ">" and at.text_input(key=f"{FLOAT}:target@1").value == "<= 10%"
    assert not [m.label for m in at.metric if m.label.startswith("Audit")]
    at.get("button_group")[0].set_value("DCMA").run()
    at.selectbox(key="audit_check:DCMA").set_value("DCMA-01").run()  # dcma_01_logic: no parameter
    _ok(at)
    assert [m.value for m in at.markdown if m.value.startswith("##### ")] == ["##### Target"]


@pytest.mark.oracle("property")
def test_reset_gives_the_audit_widgets_new_keys(float_audit):
    """Reset only dropped the server's copy: the browser kept the typed 40 in the widget and sent it
    back at the next rerun, so the audit ran again on 40 with the form showing it. A widget under a
    new key starts from the standard's value in the browser too; the old keys are gone."""
    at = float_audit
    at.number_input(key=f"{FLOAT}:value").set_value(40.0).run()
    for resets in (1, 2):
        at.button(key=f"{FLOAT}:reset").click().run()
        _ok(at)
        assert [n.key for n in at.number_input] == [f"{FLOAT}:value@{resets}"]
        assert at.number_input(key=f"{FLOAT}:value@{resets}").value == 30.0  # the template's CUS-06
        assert at.text_input(key=f"{FLOAT}:target@{resets}").value == "<= 10%"
        assert f"{FLOAT}:value" not in at.session_state
    at.text_input(key=f"{FLOAT}:target@2").set_value("< 5%").run()
    assert at.number_input(key=f"{FLOAT}:value@2").value == 30.0
    assert "Flagged when total float > 30 days." in _settings_in_words(at)


def test_charts_hide_the_plotly_mode_bar(app):
    for page in ("views/overview.py", "views/earned_value.py", "views/ppc.py"):
        app.switch_page(page).run()
        _ok(app)
        for chart in app.get("plotly_chart"):
            assert json.loads(chart.proto.config) == {"displayModeBar": False}, page
            assert "hoverlabel" in json.loads(chart.proto.spec)["layout"], page


def test_health_names_each_group_once_and_offers_one_prepare_button(app):
    app.switch_page("views/health.py").run()
    _ok(app)
    titles = [markdown.value for markdown in app.markdown if markdown.value.startswith("#### ")]
    assert titles and len(titles) == len(set(titles)), titles
    assert len(titles) == 3, titles  # the three groups of the P6 standard: no check's formula is a heading
    assert [b.label for b in app.button].count("Prepare anonymized downloads") == 1


@pytest.mark.oracle("property")
def test_changelog_from_is_always_older_than_to(app):
    """From after To read the log backwards ("+15 wd" for a slip, actuals "removed"): From lists
    only the updates before To, To never the first one, and moving To before From brings From
    back to the update just before To."""
    app.switch_page("views/changelog.py").run()
    labels = list(app.selectbox(key="cl_new").options)
    newer, older = app.selectbox(key="cl_new"), app.selectbox(key="cl_old")
    first = older.options[0]
    assert first not in newer.options and newer.value not in older.options
    app.selectbox(key="cl_old").set_value(newer.options[-2]).run()  # the update just before the last
    app.selectbox(key="cl_new").set_value(newer.options[1]).run()  # the third update
    _ok(app)
    older = app.selectbox(key="cl_old")
    assert older.options == [first, labels[0]] and older.value == labels[0], (older.options, older.value)
    for text in ("Previous", "4 back", "First"):
        app.button(key=f"cl_from_{text}").click().run()
        assert app.selectbox(key="cl_old").value in app.selectbox(key="cl_old").options
    _ok(app)


def test_changelog_offset_buttons_are_drawn_as_buttons(app):
    app.switch_page("views/changelog.py").run()
    _ok(app)
    for text in ("Previous", "4 back", "First"):
        assert app.button(key=f"cl_from_{text}").proto.type == "secondary"


@pytest.mark.oracle("property")
def test_changelog_offset_buttons_set_from_by_counting_back_from_to(app, store):
    """From = To minus 1 (Previous), minus 4 (4 back) or the first update, never before the first
    (changelog.py `_from`: labels[0 if back is None else max(index - back, 0)]). The 8 updates of the
    sample give labels[0..7]: To = labels[5] reads from labels[4], labels[1] and labels[0]; To = labels[2]
    clamps 4 back to labels[0]."""
    app.switch_page("views/changelog.py").run()
    labels = store.labels
    assert len(labels) == 8
    assert app.selectbox(key="cl_new").options == labels[1:]  # the first update has nothing before it
    app.selectbox(key="cl_new").set_value(labels[5]).run()
    for button, expected_from in (("Previous", labels[4]), ("4 back", labels[1]), ("First", labels[0])):
        app.button(key=f"cl_from_{button}").click().run()
        _ok(app)
        assert app.selectbox(key="cl_old").value == expected_from, button
    app.selectbox(key="cl_new").set_value(labels[2]).run()
    app.button(key="cl_from_4 back").click().run()
    _ok(app)
    assert app.selectbox(key="cl_old").value == labels[0]


def test_milestone_page_title_is_the_navigation_entry(app):
    app.switch_page("views/milestones.py").run()
    _ok(app)
    assert [t.value for t in app.title] == ["Milestone trend"]


def test_score_cards_carry_the_whole_list_of_failed_checks_in_their_help(app):
    app.switch_page("views/health.py").run()  # computes the P6 results
    app.switch_page("views/overview.py").run()
    _ok(app)
    card = next(m for m in app.metric if m.label == "P6 Check Schedule score")
    assert "evaluated" in card.delta and card.delta in card.proto.help.replace("\\", "")


@pytest.mark.oracle("property")
def test_overview_counts_a_period_across_midnight_as_a_limit_listed_on_messages(tmp_path, monkeypatch):
    """A calendar period 22:00-06:00 loads (no work counted, as MPXJ): Overview counts it as one message to
    check, and Messages lists it under "limits"."""
    periods = "(0||0(s|22:00|f|06:00)())(0||1(s|08:00|f|12:00)())"
    night = f"(0||CalendarData()((0||DaysOfWeek()((0||2()({periods}))))))"
    calendar = {"clndr_id": "40", "clndr_name": "", "day_hr_cnt": "4", "clndr_data": night}
    options = {"sched_float_type": "FT_Total"}  # a file without the row is warned of
    (tmp_path / "w1.xer").write_text(xer_text([todo("A")], calendars=[calendar], sched=options))
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/overview.py").run()
    _ok(at)
    assert [link.proto.label for link in at.main.get("page_link")] == [
        "1 message while reading the files, 1 to check → Messages"
    ]
    at.switch_page("views/messages.py").run()
    _ok(at)
    messages = at.main.dataframe[0].value
    assert messages["category"].tolist() == ["limits"]
    assert "crosses midnight" in messages.at[0, "message"] and "may differ from P6" in messages.at[0, "message"]


# --- a standard of your own: the funnel names its source, the picker lists it on the run it loads


def test_funnel_caption_names_the_standard_source_behind_an_exclusion_of_your_own():
    """An exclusion set in a company standard's TOML follows no Oracle or DCMA page: its step is sourced
    "xerscope", and the caption then names the standard's own ``source`` text, when it has one."""
    from xerscope.analysis.schedule.populations import Funnel, Step
    from xerscope.app.page.sets import source_caption

    funnel = Funnel(pd.DataFrame(), steps=[Step("not complete", "xerscope", pd.DataFrame(), 0)])
    assert _shown(source_caption(funnel, "Internal procedure XYZ rev. A")) == "xerscope: Internal procedure XYZ rev. A"
    assert source_caption(funnel).startswith("xerscope: docs/standards.md")
    oracle = Funnel(pd.DataFrame(), steps=[Step("not complete", "101248", pd.DataFrame(), 0)])
    assert source_caption(oracle, "Internal procedure XYZ rev. A") == "101248"


def test_uploaded_standard_is_in_the_picker_on_the_run_that_loads_it(app):
    """The picker sits above the upload box: the standard just uploaded is read before the picker is
    drawn, so it is listed at once, not on the next rerun."""
    from xerscope.analysis.quality.standards import template_text

    app.switch_page("views/health.py").run()
    app.file_uploader(key="std_upload").set_value(("mine.toml", template_text().encode(), "application/toml")).run()
    _ok(app)
    assert any(s.value.startswith("Loaded") for s in app.success)
    assert "My standard" in app.segmented_control(key="health_std").options


@pytest.mark.oracle("property")
def test_the_tasks_page_keeps_the_tasks_of_a_sentence_once_the_reader_shows_them(app, store):
    """The page keeps what the Gantt keeps: the tasks of the filters picked, with the branches that hold them, open.
    A task picked before and hidden by the filters is no longer detailed; "Show all" brings the tree back."""
    tasks = store.latest.activities
    wanted = set(tasks.loc[(tasks["status"] == "Not started") & tasks["is_milestone"], "task_code"])
    assert wanted and "C3010" not in wanted
    app.switch_page("views/tasks.py").run()
    app.session_state["tasks_picked"] = "C3010"
    app.text_input(key="tasks_ask").set_value("milestones not started").run()
    _ok(app)
    assert _drawn(app) == set(tasks["task_code"])  # nothing is filtered before the button
    app.button(key="tasks_ask_apply").click().run()
    _ok(app)
    data = _gantt_data(app)
    branches = {row["id"] for row in data["rows"] if row["kind"] == "wbs"}
    assert _drawn(app) == wanted and set(data["open"]) == branches
    assert branches < {f"w:{wbs_id}" for wbs_id in store.latest.wbs["wbs_id"]} | {data["rows"][0]["id"]}
    assert data["selected"] is None and not app.tabs
    app.button(key="tasks_ask_clear").click().run()
    _ok(app)
    assert _drawn(app) == set(tasks["task_code"])


def test_tasks_lists_the_wbs_and_its_tasks_and_details_the_one_picked(app):
    """The Tasks page, P6's Activities view, on the demo: the Gantt's tree without its timeline, WBS bands
    shaded by level, P6's columns; the project row first, each WBS node before its activities; C3020 picked
    (what a click on its row stores) shows the Activity Details tabs, its predecessors (C3010, E1020) left of
    its successors (C3030, C3040), and opens the branch that holds it; a task picked in the Relationships tab
    becomes the task shown."""
    app.switch_page("views/tasks.py").run()
    _ok(app)
    data = _gantt_data(app)
    assert (data["timeline"], data["levelBands"]) == (False, True)
    assert [column["key"] for column in data["columns"]] == [
        "original_d",
        "remaining_d",
        "pct",
        "start",
        "finish",
        "float_d",
    ]
    rows = data["rows"]
    assert rows[0]["kind"] == "wbs" and rows[0]["parent"] is None
    civ = next(index for index, row in enumerate(rows) if row["code"] == "CIV")
    assert rows[civ + 1]["kind"] == "task" and rows[civ + 1]["code"].startswith("C")  # the CIV node, then its tasks
    assert data["selected"] is None
    assert any("Select a task" in caption.value for caption in app.caption)
    app.session_state["tasks_picked"] = "C3020"
    app.run()
    _ok(app)
    data = _gantt_data(app)
    assert data["selected"] == "a:C3020"
    assert rows[civ]["id"] in data["open"]  # the branch holding C3020 is drawn open
    assert [tab.label for tab in app.tabs] == ["General", "Status", "Resources", "Relationships", "Constraints"]
    predecessors, successors = _relationship_tables(app)
    assert predecessors["task_code"].tolist() == ["C3010", "E1020"]
    assert successors["task_code"].tolist() == ["C3030", "C3040"]
    app.session_state["tasks_picked"] = "C3010"
    app.run()
    _ok(app)
    assert "C3020" in _relationship_tables(app)[1]["task_code"].tolist()  # C3010's successor
    # Next / Previous step through the tree's tasks, WBS rows skipped
    tasks = [row["code"] for row in rows if row["kind"] == "task"]
    app.button(key="tasks_next").click().run()
    _ok(app)
    assert app.session_state["tasks_picked"] == tasks[tasks.index("C3010") + 1]
    app.button(key="tasks_previous").click().run()
    _ok(app)
    assert app.session_state["tasks_picked"] == "C3010"


@pytest.mark.oracle("property")
def test_the_help_of_category_names_categories_that_exist(app):
    app.switch_page("views/changelog.py").run()
    _ok(app)
    shown = next(widget for widget in app.multiselect if widget.label == "Category")
    named = re.search(r"\((.*)…", shown.help)[1].split(", ")
    assert named and set(named) <= set(shown.options)


@pytest.mark.oracle("property")
def test_a_button_on_one_task_reads_in_the_singular(app):
    app.switch_page("views/health.py").run()
    _ok(app)
    labels = [button.label for button in app.button]
    assert "Show the 1 task in the Gantt" in labels and "Show the 1 tasks in the Gantt" not in labels
    next(button for button in app.button if button.label == "Show the 1 task in the Gantt").click().run()
    _ok(app)
    shown = [_shown(text.value) for text in app.markdown if text.value.startswith("Showing the ")]
    assert len(shown) == 1 and shown[0].startswith("Showing the **1** task of **")


@pytest.mark.oracle("property")
def test_the_debug_block_titles_count_one_task_in_the_singular(tmp_path, monkeypatch):
    task = todo("A", expect_end_date="2026-03-04 17:00")
    (tmp_path / "w1.xer").write_text(xer_text([task]), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/debug.py").run()
    _ok(at)
    titles = [block.label for block in at.expander]
    assert "2 · Expected finish (1 task)" in titles
    assert not [title for title in titles if re.search(r"\b1 (leveled )?(tasks|assignments)\b", title)]


@pytest.mark.oracle("property")
def test_the_columns_of_the_pace_and_of_the_export_have_labels():
    frame = pd.DataFrame(columns=["es_gain_plan_d", "at_gain_plan_d", "wbs_sort", "clndr_id", "task_type", "type"])
    labels = [column["label"] for column in ui.column_config(frame).values()]
    assert labels == ["Plan days gained", "Plan days elapsed", "WBS sort order", "Calendar ID", "Type code", "Type"]


@pytest.mark.oracle("property")
def test_the_debug_blocks_are_in_the_order_of_their_numbers(app):
    app.switch_page("views/debug.py").run()
    _ok(app)
    numbers = [int(found[1]) for block in app.expander if (found := re.match(r"(\d+) · ", block.label))]
    assert numbers == sorted(numbers) and {11, 12, 13} <= set(numbers)


@pytest.mark.oracle("property")
def test_schedule_health_leads_to_trace_logic_when_a_date_absorbs_part_of_the_critical_path_test(tmp_path, monkeypatch):
    """A (10 wd) under a Finish On or After on 20 July 2027, FS B: the DCMA-12 result offers A's logic, and the
    Gantt opens on A."""
    delayed = todo("A", cstr_type="CS_MEOA", cstr_date="2027-07-20 17:00")
    (tmp_path / "held.xer").write_text(xer_text([delayed, todo("B")], [("A", "B", "FS", 0)]), encoding="utf-8")
    at = _run(tmp_path, monkeypatch)
    at.switch_page("views/health.py").run()
    at.session_state["health_std"] = "DCMA"
    at.run()
    at.button(key="trace_DCMA-12").click().run()
    _ok(at)
    assert at.session_state["gantt_task"] == "A"
    # the data of the page's second component, Trace Logic: it opens on a request it has not served
    sent = _logic_graph(at)
    assert [node["code"] for node in sent["nodes"] if node["level"] == 0] == ["A"] and sent["request"]
    at.session_state["gantt_task"] = "B"  # another task picked in the Gantt: nothing is asked for it
    at.run()
    assert _logic_graph(at)["request"] == ""


@pytest.mark.oracle("property")
def test_the_anonymised_baseline_is_named_by_the_date_and_project_the_model_reads(tmp_path, monkeypatch):
    """A baseline with no last_recalc_date is dated by its plan start (formula sheet, data date); of a file of
    two projects, the name holds the date and the code of the one with more tasks, the one read."""
    data, other = tmp_path / "data", tmp_path / "baseline"
    data.mkdir()
    other.mkdir()
    (data / "w1.xer").write_text(xer_text([todo("A")]), encoding="utf-8")
    small = xer_text([todo("Z")], data_date="", project={"proj_short_name": "SMALL", "plan_start_date": "2026-01-05"})
    bl = with_second_project(small, "BIG", ["A", "B"], data_date="")
    bl = bl.replace("BIG\t\t\t", "BIG\t\t2026-02-02\t")  # no last_recalc_date, a plan start
    (other / "bl.xer").write_text(bl, encoding="utf-8")
    at = _run(data, monkeypatch, baseline=other / "bl.xer")
    at.switch_page("views/export.py").run()
    at.button(key="anon_build").click().run()
    _ok(at)
    archive = zipfile.ZipFile(io.BytesIO(at.session_state["anon_extract"][2].data))
    big = at.session_state["_anonymizers"][1]
    codes = next(iter(big.values())).codes["P"]
    assert f"{codes['BIG']}_2026-02-02.xer" in archive.namelist()


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("value", "locked"),
    [
        ("", False),
        ("0", False),
        ("false", False),
        ("No", False),
        (" off ", False),
        ("1", True),
        ("true", True),
        ("YES", True),
        ("true ", True),
        ("on", True),
        ("ture", True),
    ],
)
def test_only_a_word_that_says_no_unlocks_the_data(monkeypatch, value, locked):
    """A mistyped line must not open a deployment meant to be locked, as for XERSCOPE_SIGN_IN."""
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", value)
    monkeypatch.delenv("XERSCOPE_DEBUG_PAGE", raising=False)
    assert data_locked() is locked
    assert debug_page() is not locked


@pytest.mark.oracle("property")
def test_a_number_filter_reads_a_decimal_comma_and_never_multiplies_by_it():
    """A comma groups thousands only by three, not after a leading 0; a single other comma is a decimal."""
    from xerscope.app.base.table_filters import keep_mask
    from xerscope.app.debug.diagnostic import p6_number

    values = pd.Series([0.5, 1.5, 5.0, 15.0, 500.0, 1500.0])

    def kept(text: str) -> list[float]:
        return values[keep_mask("number", text, values)].tolist()

    assert kept("=1,5") == [1.5]
    assert kept("<1,5") == [0.5]
    assert kept("0,5..1,5") == [0.5, 1.5]
    assert kept("=0,500") == [0.5]
    assert kept("=1,500") == [1500.0]
    assert kept("=1,500.0") == [1500.0]
    for unread in ("1,5,0", "1,50.5", "1.234,5"):
        with pytest.raises(ValueError):
            keep_mask("number", unread, values)
    assert p6_number("0,500") == 0.5 and p6_number("1,500") == 1500.0


@pytest.mark.oracle("property")
def test_md_text_keeps_streamlit_from_replacing_signs_and_entities():
    """Streamlit writes an arrow or a dash for ``->``, ``--``, ``>=``... standing alone, and Markdown reads
    ``&amp;`` as ``&``: a name copied from the page would no longer be the file's."""
    for sign in ("<->", "->", "<-", "--", ">=", "<=", "~="):
        shown = ui.md_text(f"A {sign} B").replace("\\", "")
        assert sign not in shown and shown.replace(ui.NO_LINK, "") == f"A {sign} B", sign
    assert ui.NO_LINK not in ui.md_text("A->B, R&D, x>=3")
    assert ui.md_text("R&amp;D") == "R\\&amp;D"
    assert ui.md_text("R&#38;D").startswith("R\\&")
    assert ui.md_text("R&D") == "R&D"


@pytest.mark.oracle("property")
def test_the_filter_of_a_yes_no_column_says_what_it_reads():
    for values in (pd.Series([True, False]), pd.Series([True, None], dtype="boolean")):
        for column in ("on_longest_path", "critical"):  # "critical" is also the name of a count
            assert ui.filter_hint(column, values) == "true, false"
            rows, errors = ui.filter_rows(pd.DataFrame({column: values}), {column: "true"})
            assert len(rows) == 1 and not errors
    assert ui.filter_hint("task_name", pd.Series(["a"])) == "contains…"


@pytest.mark.oracle("property")
def test_a_refused_project_pick_stops_being_said_once_a_pick_is_applied(monkeypatch):
    """A pick whose status date another update has is dropped and said; the sentence goes with the next pick
    that is applied, and never joins the errors of the read."""
    first = build_snapshot(parse_text(xer_text([todo("A")], data_date="2026-03-02 08:00"), source="a.xer"))
    second = build_snapshot(parse_text(xer_text([todo("A")], data_date="2026-03-09 08:00"), source="b.xer"))
    store = SnapshotStore([first, second])
    session = {"items": [("a.xer", b"")], "errors": []}
    picks = {}
    read = SimpleNamespace(snapshot=None)
    monkeypatch.setattr(loading, "st", SimpleNamespace(session_state=session))
    monkeypatch.setattr(loading, "picked_project_by_file", lambda: picks)
    monkeypatch.setattr(loading, "_read", lambda name, data: read.snapshot)

    picks["a.xer"] = "other"
    read.snapshot = build_snapshot(parse_text(xer_text([todo("A")], data_date="2026-03-09 08:00"), source="a.xer"))
    assert loading._apply_file_choices(store) is store and picks == {}
    assert "Pick another project" in session["pick_error"] and session["errors"] == []
    loading._apply_file_choices(store)  # the next run, no pick waiting: still said
    assert "pick_error" in session

    picks["a.xer"] = "another"
    read.snapshot = build_snapshot(parse_text(xer_text([todo("A")], data_date="2026-03-03 08:00"), source="a.xer"))
    assert loading._apply_file_choices(store) is not store
    assert "pick_error" not in session
