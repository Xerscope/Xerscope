"""What the check, series and overview pages say in the cases where their words or colours were wrong."""

import re
from pathlib import Path

import pandas as pd
import pytest
from conftest import baseline_box, read_folder
from streamlit.testing.v1 import AppTest
from xerkit import FM, active, done, todo, xer_text

import xerscope
from xerscope.analysis.against_baseline.confidence import confidence_reading
from xerscope.analysis.against_baseline.variance_by_group import variance_reading
from xerscope.analysis.quality.standards import builtin_standards
from xerscope.app.base.session import BL_PLANNED
from xerscope.app.debug.diagnostic import diagnostic_frames
from xerscope.viz.charts import build_slip_trend

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
GRAY = 2  # st.metric's colour in the element sent to the browser (Metric.proto: RED 0, GREEN 1, GRAY 2)


def pages(folder, monkeypatch, *files: str) -> AppTest:
    """The app with ``files`` (XER texts, oldest first) read."""
    for number, text in enumerate(files):
        (folder / f"update_{number}.xer").write_text(text)
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def opened(app: AppTest, page: str) -> AppTest:
    app.switch_page(f"views/{page}.py").run()
    assert not app.exception, app.exception
    return app


@pytest.fixture
def demo(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def figure(app: AppTest, label: str):
    return next(metric for metric in app.metric if metric.label == label)


def texts(elements) -> str:
    return "\n".join(str(element.value) for element in elements)


@pytest.mark.oracle("property")
def test_the_count_beside_a_check_result_is_drawn_neutral(demo):
    """A count is not a change: no status colour on it, whatever the check's status (ui.py, style.css)."""
    app = opened(demo, "audit")
    next(box for box in app.selectbox if box.label == "Check").set_value("P6-01").run()
    counted = figure(app, "Standard")
    assert counted.delta and not counted.delta.startswith("0 ")
    assert counted.proto.color == GRAY


@pytest.mark.oracle("property")
@pytest.mark.parametrize("added, deleted", [(0, 0), (1, 0), (0, 1), (1, 1)])
def test_tasks_added_and_deleted_are_drawn_neutral(tmp_path, monkeypatch, added, deleted):
    before = [todo("A"), todo("D")][: 1 + deleted]
    now = [todo("A"), todo("N")][: 1 + added]
    app = opened(
        pages(tmp_path, monkeypatch, xer_text(before), xer_text(now, data_date="2026-03-09 08:00")), "forensics"
    )
    matched = figure(app, "Tasks matched")
    assert matched.delta == f"{added} added, {deleted} deleted"
    assert matched.proto.color == GRAY


@pytest.mark.oracle("property")
def test_a_report_line_that_is_not_compared_is_named(demo):
    app = opened(demo, "health")
    upload = next(box for box in app.file_uploader if box.key == "report_csv_P6")
    upload.set_value(("r.csv", b"id,found,total\np6-01,99999,99999\nP6-99,7,7\nXX,,\n", "text/csv")).run()
    assert [error.value for error in app.error] == ["1 of 1 checks differ from the report"]  # p6-01 is P6-01
    assert "1 line of the file not compared (id of no check of this standard): P6\\-99" in texts(app.warning)
    upload = next(box for box in app.file_uploader if box.key == "report_csv_P6")
    upload.set_value(("r.csv", b"id,found,total\nP6-98,7,7\nP6-99,7,7\n", "text/csv")).run()
    assert not app.error and not app.success
    assert "2 lines of the file not compared" in texts(app.warning)


@pytest.mark.oracle("property")
def test_an_unselected_standard_keeps_the_p6_checks(demo):
    app = opened(demo, "health")
    app.session_state["health_std"] = None
    app.run()
    assert not app.exception
    assert any(metric.label == "P6 Check Schedule score" for metric in app.metric)


@pytest.mark.oracle("property")
def test_debug_says_what_stays_on_the_page(demo):
    """The tables of the page's blocks 1 to 9, 11 and 13 that the zip lacks are those the caption names: the options
    against the baseline, five of block 5, the Earned Schedule four of block 9, the meaning of block 11."""
    app = opened(demo, "debug")
    assert "Not in the zip, on the page only" in texts(app.caption)
    page = (Path(APP).parent / "views" / "debug.py").read_text(encoding="utf-8")
    on_page = set(re.findall(r'"debug_((?:0[1-9]|11|13)[a-z]?_\w+)"', page))
    zipped = set(diagnostic_frames(demo.session_state["store"][1], None, builtin_standards()["P6"]))
    assert on_page - zipped - {"05_guid_match"} == {
        "01_options_vs_baseline",
        "05_baseline_pointers",
        "05_baseline_resolution",
        "05_baseline_used",
        "05_renumbered",
        "05_xml_baselines",
        "05_xml_projects",
        "09_baseline_changes",
        "09_earned_schedule",
        "09_schedule_gap_by_status",
        "09_window_weeks",
        "11_project_settings_meaning",
    }


@pytest.mark.oracle("property")
def test_debug_of_a_looped_file_shows_every_block_but_the_recalculation(tmp_path, monkeypatch):
    """Blocks 2 and 3 need the scheduling pass; the others read the file."""
    looped = xer_text(
        [todo("A", expect_end_date="2026-03-20 17:00"), todo("B")], [("A", "B", "FS", 0), ("B", "A", "FS", 0)]
    )
    app = opened(pages(tmp_path, monkeypatch, looped), "debug")
    assert [error.value for error in app.error]
    labels = [expander.label for expander in app.expander]
    assert [label for label in labels if label.startswith(("1 ·", "2 ·", "3 ·", "13 ·"))] == [
        "1 · Scheduling options (SCHEDOPTIONS, PROJECT)",
        "2 · Expected finish",
        "3 · INT-01 / INT-03 differences",
        "13 · Calendar detail (CALENDAR.clndr_data, hours per time period)",
    ]
    assert len(app.dataframe) > 5
    app.button(key="debug_build").click().run()
    assert not app.exception, app.exception


@pytest.mark.oracle("property")
def test_the_diagnostic_of_a_looped_file_says_which_blocks_it_lacks():
    from xerkit import snap

    looped = snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("B", "A", "FS", 0)])
    for anonymous in (False, True):
        frames = diagnostic_frames(looped, None, builtin_standards()["P6"], anonymous=anonymous)
        recalculated = ("02_expected", "02b_", "03_int", "03a_", "03b_", "03c_")
        assert not [name for name in frames if name.startswith(recalculated)]
        lacking = frames["02_03_not_recalculated"]
        assert len(lacking) == 1
        assert ("loop" in lacking["error"].iloc[0]) is not anonymous  # the error names tasks


@pytest.mark.oracle("property")
@pytest.mark.filterwarnings("error::pandas.errors.Pandas4Warning")
def test_debug_reads_an_update_of_wbs_summaries_alone(tmp_path, monkeypatch):
    """ADR-0002 lets such a file load: no activity, its one labour assignment on the summary row."""
    summary = xer_text([todo("S", task_type="TT_WBS")], rsrc=["S"])
    app = opened(pages(tmp_path, monkeypatch, summary), "debug")
    counts = next(t.value for t in app.dataframe if "labor_assignments" in t.value.columns)
    assert counts["labor_assignments"].tolist() == [0]  # its only row is on the summary, which is no activity


def ask_for_nothing(app: AppTest, page: str) -> None:
    """Apply an Ask filter no task meets, as a list changed after "Show" leaves it: a complete task is not critical."""
    app.text_input(key=f"{page}_ask").set_value("complete critical").run()
    app.session_state[f"{page}_ask_held"]["applied"] = True
    app.run()
    assert not app.exception, app.exception


def milestones(count: int, **kw) -> list[dict]:
    return [todo(f"M{n}", **FM, **kw) for n in range(count)]


@pytest.mark.oracle("property")
def test_the_milestone_button_says_how_many_it_picks(demo):
    app = opened(demo, "milestones")
    assert "up to 6" in app.button(key="mta_finish").proto.help


@pytest.mark.oracle("property")
def test_no_critical_milestone_is_said(tmp_path, monkeypatch):
    files = [
        xer_text(milestones(2, total_float_hr_cnt="80"), data_date=date)
        for date in ("2026-03-02 08:00", "2026-03-09 08:00")
    ]
    app = opened(pages(tmp_path, monkeypatch, *files), "milestones")
    app.button(key="mta_clear").click().run()
    assert "No finish milestone of the latest update is critical." in texts(app.info)


@pytest.mark.oracle("property")
def test_ask_with_no_task_left_says_so_on_milestones(demo):
    app = opened(demo, "milestones")
    ask_for_nothing(app, "mta")
    assert not app.exception
    assert "No task meets the filters of Ask" in texts(app.info)


@pytest.mark.oracle("property")
def test_an_ask_filter_that_keeps_nothing_is_not_an_empty_update(demo):
    app = opened(demo, "tasks")
    ask_for_nothing(app, "tasks")
    assert not app.exception
    said = texts(app.caption)
    assert "No task meets the filters of Ask." in said
    assert "holds no task" not in said


@pytest.mark.oracle("property")
def test_a_milestone_without_a_forecast_is_not_said_complete(tmp_path, monkeypatch):
    blank = todo("MX", **FM, early_start_date="", early_end_date="")
    files = [
        xer_text([todo("A"), blank, done("MC", **FM)], data_date=date)
        for date in ("2026-03-02 08:00", "2026-03-09 08:00")
    ]
    app = opened(pages(tmp_path, monkeypatch, *files), "milestones")
    app.multiselect(key="mta_pick").set_value(["MX", "MC"]).run()
    said = texts(app.caption)
    assert "No forecast date in any update, nothing to plot: MX" in said
    assert "Complete before every status date, nothing to plot: MC" in said


@pytest.mark.oracle("property")
def test_a_download_of_a_whole_list_does_not_say_as_shown(demo):
    demo.sidebar.toggle(key="anon_exports").set_value(False).run()
    for page, label, whole in (
        ("changelog", "Download changelog (CSV)", "the filters above left aside"),
        ("health", "Download list (CSV)", "the whole list of this check"),
        ("ppc", "Download CSV", "the tasks the filters above keep, those that did not move included"),
        ("ppc", "Download variances (CSV)", "the tasks the filters above keep, level of effort aside,"),
    ):
        app = opened(demo, page)
        helps = [b.proto.help for b in app.get("download_button") if b.proto.label == label]
        said = [text for text in helps if whole in text]
        assert said and all("Anonymous exports" in text for text in said), (page, label, helps)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("page, title", [("forensics", "Delay analysis"), ("report", "Report")])
def test_the_page_keeps_its_title_on_the_first_update(demo, page, title):
    """docs/architecture.md: every page opens with the context banner."""
    app = opened(demo, page)
    key = f"{'forensics' if page == 'forensics' else 'report'}_snap"
    first = app.selectbox(key=key).options
    app.selectbox(key=key).set_value(demo.session_state["store"].labels[0]).run()
    assert not app.exception
    assert [element.value for element in app.title] == [title], first


@pytest.mark.oracle("standard")
def test_the_bei_note_does_not_give_one_formula_for_two_figures(demo):
    """P6-13 divides by every baseline activity, DCMA-14 by those due (standards/p6.toml, dcma)."""
    app = opened(demo, "earned_value")
    said = texts(app.caption)
    assert "BEI is a count, not hours (see Schedule health for the list)." in said
    assert "tasks due by the status date" not in said


@pytest.mark.oracle("property")
@pytest.mark.parametrize("count", [20, 21])
def test_the_tasks_of_a_technique_or_curve_not_modelled_are_counted(tmp_path, monkeypatch, count):
    """Both lists are cut after twenty names: the count says how many tasks there are."""
    wbs = [{"wbs_id": "9", "wbs_short_name": "W", "proj_id": "1", "ev_compute_type": "EC_WBS_pct"}]
    codes = [f"T{n:02d}" for n in range(1, count + 1)]
    week = dict(wbs_id="9", target_start_date="2026-03-02 08:00", target_end_date="2026-03-13 17:00")
    assign = [
        dict(task_code=code, rsrc_id="R1", rsrc_type="RT_Labor", target_qty="8", target_cost="100", curv_id="5")
        for code in codes
    ]
    plan = xer_text([todo(code, **week) for code in codes], assign=assign, wbs=wbs)
    app = pages(tmp_path, monkeypatch, plan)
    baseline_box(app).set_value(BL_PLANNED)
    app.sidebar.checkbox(key="costs").set_value(True).run()
    opened(app, "earned_value")
    for start in ("EV technique not modelled", "PV cost: resource curves not modelled"):
        line = next(c.value for c in app.caption if c.value.startswith(start))
        assert f"{count} tasks: T01, " in line and ("…" in line) is (count > 20), line
        assert "T20" in line and "T21" not in line


@pytest.mark.oracle("property")
def test_an_update_not_read_leaves_a_gap_in_the_finish_chart():
    dates = pd.to_datetime(["2026-03-02", "2026-03-09", "2026-03-16"])
    finishes = [pd.Timestamp("2026-04-01"), pd.NaT, pd.Timestamp("2026-04-08")]
    series = pd.DataFrame({"data_date": dates, "finish": finishes, "finish_before_replanning": finishes})
    for trace in build_slip_trend(series).data:
        assert len(trace.x) == 3 and pd.isna(pd.to_datetime(trace.y[1])) and trace.connectgaps is False
    unread = series.assign(finish=pd.NaT, finish_before_replanning=pd.NaT)
    assert len(build_slip_trend(unread).data) == 2  # no update read: still a figure


@pytest.mark.oracle("property")
def test_a_missing_finish_is_a_dash_in_delay_analysis(tmp_path, monkeypatch):
    """A level of effort alone has no finish to recalculate."""
    loe = [active("L", task_type="TT_LOE")]
    code = [("L", "Area", "X")]
    files = [xer_text(loe, codes=code), xer_text(loe, data_date="2026-03-09 08:00", codes=code)]
    app = opened(pages(tmp_path, monkeypatch, *files), "forensics")
    app.selectbox(key="forensics_code_type").set_value("Area").run()
    assert not app.exception, app.exception
    assert figure(app, "Finish before replanning").value == "–"
    shown = [m.value for m in app.metric] + [m.delta for m in app.metric]
    shown += [e.value for e in [*app.markdown, *app.caption, *app.warning, *app.info]]
    assert not [text for text in shown if "nan" in str(text).lower()]


@pytest.mark.oracle("property")
def test_no_conclusion_where_no_group_was_compared():
    empty = pd.DataFrame(columns=["work_part", "sv_hr"]).astype({"sv_hr": float})
    assert variance_reading(empty) == ""


@pytest.mark.oracle("property")
def test_no_range_where_p6_own_count_has_no_planned_hours():
    """SPI = EV / PV (analysis/readings.py). The tasks of P6's count plan 0 h, so the SPI has no value; the
    one added would give one (10 / 0 planned) only under another way of counting."""
    tasks = pd.DataFrame(
        {
            "change": ["same", "deleted"],
            "pv_hr": [0.0, 20.0],
            "ev_hr": [0.0, 0.0],
            "pv_now_hr": [0.0, 20.0],
            "ev_now_hr": [0.0, 0.0],
        },
        index=["A", "D"],
    )
    said = confidence_reading(tasks)
    assert said == "Confidence in the SPI: 0 %. Tasks: 1 deleted."


@pytest.mark.oracle("property")
def test_a_change_of_a_month_is_not_called_a_week(tmp_path, monkeypatch):
    plan = dict(target_start_date="2026-03-02 08:00", target_end_date="2026-03-13 17:00")
    files = [
        xer_text([todo("A", **plan)], rsrc=["A"]),
        xer_text([done("A", **plan)], rsrc=["A"], data_date="2026-03-30 08:00"),
    ]
    app = pages(tmp_path, monkeypatch, *files)
    assert figure(opened(app, "overview"), "Tasks complete").delta == "+1 since the previous update"
    baseline_box(app).set_value(BL_PLANNED)
    percent = figure(opened(app, "earned_value"), "Percent complete")
    assert percent.delta == "+100.0 pts since the previous update"
