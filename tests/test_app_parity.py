"""The app shows what the analyses compute: each number on a page equals the analysis API's.

P6 Check Schedule stays the reference for the calculations themselves (test_p6_check_schedule.py,
`xerscope check --expect`); this file proves the pages add nothing to them: no recomputation, no
lost parameter (baseline, update, standard), no stale cache. The expected values are built here
from the same API the CLI uses, with the page's display format.
"""

import ast
from pathlib import Path

import pandas as pd
import pytest
from conftest import baseline_box, notices, read_folder
from streamlit.testing.v1 import AppTest
from test_audit import NO_CHECKED_SET, NO_EXCLUDED_LIST
from xerkit import done, hours, snap, todo, xer_text

import xerscope
from xerscope.analysis import AnalysisContext, Baseline, builtin_standards, run_standard
from xerscope.analysis.against_baseline.evm import bei_series, evm_series, evm_series_on_own_baselines
from xerscope.analysis.quality.checks import results_frame, run_metric
from xerscope.analysis.quality.explain import fmt_value
from xerscope.analysis.updates.progress import ppc_series
from xerscope.app.base import ui
from xerscope.app.base.session import BL_NONE, BL_PLANNED
from xerscope.app.base.ui import md_text, status_label

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
STANDARDS = builtin_standards()


@pytest.fixture(scope="module")
def app(sample_dir):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XERSCOPE_DATA", str(sample_dir))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        yield read_folder(AppTest.from_file(APP, default_timeout=180).run())


def _run(at):
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def _metrics(at) -> dict[str, str]:
    return {metric.label: metric.value for metric in at.metric}


def _number(value) -> float:
    """A result's value, None (no population) as NaN like the series."""
    return float("nan") if value is None else float(value)


def _baseline(store, choice: str, snapshot):
    """The baseline of ``snapshot``: its own planned dates, or the update picked, for the latest update alone."""
    if choice == BL_NONE or (choice != BL_PLANNED and snapshot is not store.latest):
        return None
    if choice == BL_PLANNED:
        return Baseline.planned(snapshot)
    return Baseline.from_snapshot(store.by_label(choice))


@pytest.mark.oracle("differential")
@pytest.mark.parametrize("bl_choice", ["first update", BL_PLANNED, BL_NONE])
@pytest.mark.parametrize("standard_id", sorted(STANDARDS))
def test_health_table_equals_run_standard(app, store, standard_id, bl_choice):
    """Status, value, counts and items listed of every check, on the first and the latest update."""
    choice = store.labels[0] if bl_choice == "first update" else bl_choice
    baseline_box(app).set_value(choice)
    _run(app)
    app.switch_page("views/health.py")
    _run(app)
    app.get("button_group")[0].set_value(standard_id)
    _run(app)
    standard = STANDARDS[standard_id]
    for label in (store.labels[0], store.labels[-1]):
        app.selectbox(key="health_snap").set_value(label)
        _run(app)
        snapshot = store.by_label(label)
        results = run_standard(standard, AnalysisContext(snapshot, store, _baseline(store, choice, snapshot)))
        columns = ["status", "result", "count", "flagged"]
        expected = results_frame(results).assign(flagged=[len(result.flagged) for result in results])
        expected["status"] = expected["status"].map(status_label)
        shown = app.dataframe[0].value
        pd.testing.assert_frame_equal(
            shown[columns].reset_index(drop=True).astype({"flagged": int}),
            expected[columns].astype({"flagged": int}),
            check_dtype=False,
            obj=f"health table {label}",
        )
        assert list(shown["id"]) == list(expected["id"])


@pytest.mark.oracle("differential")
def test_earned_value_kpis_equal_evm_series(app, store):
    """EV %, PV %, SPI, SV, BEI and EAC of every update, each on its own planned dates; BEI is the value of the
    Health checks P6-13 / DCMA-14."""
    baseline_box(app).set_value(BL_PLANNED)
    _run(app)
    app.switch_page("views/earned_value.py")
    _run(app)
    assert "SPI" not in _metrics(app)  # Costs off by default: no cost card
    app.sidebar.checkbox(key="costs").set_value(True)
    _run(app)
    series = evm_series_on_own_baselines(store, Baseline.planned)
    bei_metrics = {"P6": STANDARDS["P6"]["P6-13"], "DCMA": STANDARDS["DCMA"]["DCMA-14"]}
    bei = bei_series(store, bei_metrics, Baseline.planned).set_index("data_date")
    for snapshot in store:
        app.selectbox(key="ev_snap").set_value(snapshot.label)
        _run(app)
        row = series[series["data_date"] == snapshot.data_date].iloc[-1]
        context = AnalysisContext(snapshot, store, Baseline.planned(snapshot))
        health_bei = [_number(run_metric(metric, context).value) for metric in bei_metrics.values()]
        assert list(bei.loc[snapshot.data_date, ["bei_p6", "bei_dcma"]]) == pytest.approx(health_bei, nan_ok=True)
        shown = _metrics(app)
        assert shown["Percent complete"] == f"{row['ev_pct']:.1f} %", snapshot.label
        assert shown["Percent scheduled"] == f"{row['pv_pct']:.1f} %", snapshot.label
        expected_cost_spi = "n/a — no cost in the baseline" if pd.isna(row["spi_cost"]) else f"{row['spi_cost']:.2f}"
        assert shown["SPI"] == expected_cost_spi, snapshot.label
        assert shown["SPI (labor units)"] == ("–" if pd.isna(row["spi"]) else f"{row['spi']:.2f}"), snapshot.label
        assert shown["SV"] == f"{row['sv_hr']:+,.0f} h", snapshot.label
        assert shown["BEI (P6 / DCMA)"] == " / ".join(
            "–" if pd.isna(value) else f"{value:.2f}" for value in health_bei
        ), snapshot.label
        assert shown["EAC"] == f"{row['eac_hr']:,.0f} h", snapshot.label


@pytest.mark.oracle("differential")
def test_ppc_kpis_equal_ppc_series(app, store):
    """Finishes kept, starts kept and the three PPC of every week: the KPI row and the chart's series agree."""
    app.switch_page("views/ppc.py")
    _run(app)
    series = ppc_series(store).set_index("snapshot_idx")
    for index, label in enumerate(store.labels[1:], start=1):
        app.selectbox(key="ppc_week").set_value(label)
        _run(app)
        row, shown = series.loc[index], _metrics(app)
        assert shown["Finishes kept"] == f"{row['finishes_kept']} / {row['finishes_committed']}", label
        assert shown["Starts kept"] == f"{row['starts_kept']} / {row['starts_committed']}", label
        tiles = (("PPC Start", "ppc_start"), ("PPC Finish", "ppc_finish"), ("PPC W/W−1", "ppc_week"))
        for tile, column in tiles:
            assert shown[tile] == (ui.MISSING if pd.isna(row[column]) else f"{row[column]:.0f} %"), (label, tile)


@pytest.mark.oracle("hand")
def test_ppc_leaves_a_deleted_commitment_out(tmp_path, monkeypatch):
    """W-1 commits A, B, C to start and finish before W's data date. W: A complete, B not
    started, C deleted. A deleted activity is a scope change, not a miss: finishes 1 / 2 (A),
    PPC 50 %; starts 1 / 2 (A), PPC Start 50 %; all commitments 2 / 4 = 50 %."""
    week_1 = [todo(code, early_end_date="2026-03-06 17:00") for code in ("A", "B", "C")]
    week_2 = [done("A", act_end_date="2026-03-06 17:00"), todo("B", early_start_date="2026-03-09 08:00")]
    (tmp_path / "w1.xer").write_text(xer_text(week_1, data_date="2026-03-02 08:00"))
    (tmp_path / "w2.xer").write_text(xer_text(week_2, data_date="2026-03-09 08:00"))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    assert not at.exception, [e.value for e in at.exception]
    at.switch_page("views/ppc.py")
    _run(at)
    shown = _metrics(at)
    assert (shown["Finishes kept"], shown["Starts kept"], shown["PPC Finish"]) == ("1 / 2", "1 / 2", "50 %")
    assert (shown["PPC Start"], shown["PPC W/W−1"]) == ("50 %", "50 %")


@pytest.mark.oracle("hand")
def test_ppc_page_late_commitments_option_renumbering_and_unplanned_work(tmp_path, monkeypatch):
    """W-1 (DD 03-09): A 03-10 -> 03-13, B start 03-04 (late at W-1), T 03-10 -> 03-13, none
    started. W (DD 03-16): A renumbered A-NEW (same task_id) and complete, B not started, T
    complete. A leaves the counts (deleted + new), with a warning naming both IDs, and A-NEW is
    unplanned work. Late commitments included (default): starts B, T, kept 1 / 2; left out: T
    only, 1 / 1. Finishes T, 1 / 1 either way."""
    week_1 = [
        todo("A", early_start_date="2026-03-10 08:00", early_end_date="2026-03-13 17:00"),
        todo("B", early_start_date="2026-03-04 08:00", early_end_date="2026-03-20 17:00"),
        todo("T", early_start_date="2026-03-10 08:00", early_end_date="2026-03-13 17:00"),
    ]
    week_2 = [
        done("A-NEW", act_start_date="2026-03-10 08:00", act_end_date="2026-03-13 17:00"),
        todo("B", early_start_date="2026-03-16 08:00", early_end_date="2026-03-27 17:00"),
        done("T", act_start_date="2026-03-10 08:00", act_end_date="2026-03-13 17:00"),
    ]
    (tmp_path / "w1.xer").write_text(xer_text(week_1, data_date="2026-03-09 08:00"))
    (tmp_path / "w2.xer").write_text(xer_text(week_2, data_date="2026-03-16 08:00"))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/ppc.py")
    _run(at)
    shown = _metrics(at)
    assert (shown["Starts kept"], shown["Finishes kept"]) == ("1 / 2", "1 / 1")
    said = notices(at.main, "warning")
    assert any(text.startswith("1 Task ID changed") and "A → A-NEW" in text for text in said), said
    assert any(f"A → {md_text('A-NEW')}" in text.value for text in at.markdown)  # shown literally
    headers = [h.value for h in at.subheader]
    assert "Milestones committed" in headers and "Unplanned work" in headers
    unplanned = next(
        frame.value for frame in at.dataframe if "act_start_date" in frame.value.columns and len(frame.value) == 1
    )
    assert unplanned.iloc[0]["task_code"] == "A-NEW"
    at.checkbox(key="ppc_overdue").uncheck()
    _run(at)
    shown = _metrics(at)
    assert (shown["Starts kept"], shown["Finishes kept"]) == ("1 / 1", "1 / 1")


@pytest.mark.oracle("differential")
def test_overview_kpis_equal_store_summary(app, store):
    app.switch_page("views/overview.py")
    _run(app)
    last, before = store.summary.iloc[-1], store.summary.iloc[-2]
    shown = _metrics(app)
    assert shown["Tasks complete"] == f"{int(last['complete'])} / {int(last['activities'])}"
    assert int(shown["Critical tasks"]) == int(last["critical"])
    critical = next(metric for metric in app.metric if metric.label == "Critical tasks")
    assert critical.delta == f"{int(last['critical'] - before['critical']):+d} since the previous update"


@pytest.mark.oracle("differential")
def test_debug_page_shows_the_options_comparisons_and_targets_as_computed(app, store):
    """Block 1 = ``Options.from_snapshot``, block 3 = the rows of ``compare_with_stored`` that
    disagree, block 4 = the targets of standards/p6.toml, on the latest update."""
    from xerscope.analysis.schedule.cpm import Options, compare_with_stored

    app.switch_page("views/debug.py")
    _run(app)
    snapshot = store.latest
    frames = [frame.value for frame in app.dataframe]
    options = next(frame for frame in frames if "origin" in frame).set_index("option")["applied"]
    expected = Options.from_snapshot(snapshot)
    for name in ("float_type", "progressed", "lag_calendar", "use_expected_finish", "open_critical"):
        assert options[name] == str(getattr(expected, name)), name
    comparison = compare_with_stored(snapshot)
    disagreeing = sorted(comparison[comparison["stored"].notna() & ~comparison["agree"]]["task_code"].unique())
    listed = [frame for frame in frames if "differs" in frame and "taskrsrc_id" not in frame]
    assert (sorted(listed[0]["task_code"]) if listed else []) == disagreeing
    parameters = next(frame for frame in frames if "tab" in frame).set_index("check")
    for metric in STANDARDS["P6"].metrics:
        row = parameters.loc[f"{metric.id} · {metric.name}"]
        assert row["target"] == metric.threshold_label
        # x is read from p6.toml (limit_hours), not from a constant: 352 on P6-04/05/06, blank elsewhere
        expected_x = metric.params.get("limit_hours")
        assert (None if pd.isna(row["x_hours"]) else row["x_hours"]) == expected_x, metric.id


@pytest.mark.oracle("property")
def test_recalculation_table_lists_the_activity_whose_stored_date_differs():
    """INT-01. A stored early finish 03-03 17:00 against the CPM's 03-02 17:00 (8 h from the data
    date, Monday 03-02 08:00) differs; B stores the dates the CPM gives, so it is not listed."""
    from xerscope.app.debug.diagnostic import recalculation_table

    snapshot = snap(
        [
            todo("A", early_start_date="2026-03-02 08:00", early_end_date="2026-03-03 17:00", **hours(8)),
            todo("B", early_start_date="2026-03-02 08:00", early_end_date="2026-03-02 17:00", **hours(8)),
        ]
    )
    table = recalculation_table(snapshot)
    assert table["task_code"].tolist() == ["A"]
    assert table["differs"].tolist() == ["early_end_date"]


def _page_function(page: str, name: str):
    """A function of a page script, compiled from the page's own source: importing a page runs it
    (it needs the app's session), so the function alone is taken from its syntax tree."""
    path = Path(xerscope.__file__).parent / "app" / "views" / page
    definition = next(
        node
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    namespace = {"pd": pd}
    exec(compile(ast.Module([definition], []), str(path), "exec"), namespace)
    return namespace[name]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("spi_cost", "bac_cost", "expected"),
    [
        (float("nan"), 0.0, "n/a — no cost in the baseline"),
        (float("nan"), 1000.0, "n/a — no planned value cost yet"),
        (0.876, 1000.0, "0.88"),
    ],
    ids=["no_cost_in_the_baseline", "no_planned_value_yet", "ratio_to_two_decimals"],
)
def test_cost_spi_text_says_why_there_is_no_cost_spi(spi_cost, bac_cost, expected):
    """earned_value.cost_spi_text: no ratio and no baseline cost, no ratio but a baseline cost (its
    planned value is still 0 at the data date), or the ratio at two decimals (0.876 -> 0.88)."""
    cost_spi_text = _page_function("earned_value.py", "cost_spi_text")
    assert cost_spi_text(pd.Series({"spi_cost": spi_cost, "bac_cost": bac_cost})) == expected


def _open_audit(app, standard_id: str, metric_id: str):
    app.switch_page("views/audit.py")
    _run(app)
    app.get("button_group")[0].set_value(standard_id)
    _run(app)
    app.selectbox(key=f"audit_check:{standard_id}").set_value(metric_id)
    _run(app)


def _shown_sets(app) -> dict[str, int]:
    """Tab label 'Counted (12)' -> {'Counted': 12}."""
    return {tab.label.rsplit(" (", 1)[0]: int(tab.label.rsplit("(", 1)[1].rstrip(")")) for tab in app.tabs}


@pytest.mark.oracle("differential")
@pytest.mark.parametrize("standard_id", sorted(STANDARDS))
def test_audit_page_equals_run_metric_for_every_check(app, store, standard_id):
    """Every check of every standard on the latest update, first update as baseline: the value, the
    counts and the size of each set shown are those of run_metric and audit.split."""
    from xerscope.analysis.quality.audit import split

    baseline_box(app).set_value(store.labels[0])
    _run(app)
    snapshot = store.latest
    context = AnalysisContext(snapshot, store, Baseline.from_snapshot(store.first))
    for metric in STANDARDS[standard_id].metrics:
        _open_audit(app, standard_id, metric.id)
        result = run_metric(metric, context)
        shown = _metrics(app)
        assert shown["Standard"] == results_frame([result]).loc[0, "result"], metric.id
        assert shown["Standard status"] == status_label(result.status), metric.id
        assert "Audit" not in shown, metric.id  # nothing changed: one result only
        sets = split(result, snapshot)
        if metric.id in NO_CHECKED_SET:
            assert sets is None and not app.tabs, metric.id
            continue
        tabs = _shown_sets(app)
        assert tabs["Checked, not counted"] == len(sets.not_counted), metric.id
        if result.numerator is not None:
            assert tabs["Counted"] == result.numerator, metric.id
        if metric.id in NO_EXCLUDED_LIST:
            assert "Excluded" not in tabs, metric.id
        else:
            assert tabs["Excluded"] == len(sets.excluded), metric.id


@pytest.mark.oracle("differential")
def test_audit_settings_rerun_the_check_and_leave_schedule_health_alone(app, store):
    """x = 100 h on P6-06: the Audit column is run_metric with that parameter; Schedule health and the
    standard keep x = 352 h; Reset brings the standard back."""
    from xerscope.analysis.quality.audit import with_settings

    baseline_box(app).set_value(store.labels[0])
    _run(app)
    _open_audit(app, "P6", "P6-06")
    app.number_input(key="audit:P6:P6-06:limit_hours").set_value(100.0)
    app.text_input(key="audit:P6:P6-06:target").set_value("< 10%")
    _run(app)
    metric = STANDARDS["P6"]["P6-06"]
    context = AnalysisContext(store.latest, store, Baseline.from_snapshot(store.first))
    audited = run_metric(with_settings(metric, "< 10%", {"limit_hours": 100.0}), context)
    standard = run_metric(metric, context)
    assert audited.numerator != standard.numerator  # the demo has float between 100 and 352 h
    shown = _metrics(app)
    assert shown["Audit"] == fmt_value(audited.value, "%")
    assert shown["Audit status"] == status_label(audited.status)
    assert shown["Standard"] == fmt_value(standard.value, "%")
    assert _shown_sets(app)["Counted"] == audited.numerator
    assert any("limit_hours = 100" in code.value for code in app.code)
    assert builtin_standards()["P6"]["P6-06"].params == {"limit_hours": 352}

    app.switch_page("views/health.py")
    _run(app)
    app.get("button_group")[0].set_value("P6")
    _run(app)
    app.selectbox(key="health_snap").set_value(store.labels[-1])
    _run(app)
    row = app.dataframe[0].value.set_index("id").loc["P6-06"]
    assert row["count"] == f"{standard.numerator} / {standard.denominator}"

    _open_audit(app, "P6", "P6-06")
    assert "Audit" in _metrics(app)  # the session keeps the audit settings while it lasts
    app.button(key="audit:P6:P6-06:reset").click()
    _run(app)
    assert "Audit" not in _metrics(app)


@pytest.mark.oracle("differential")
def test_audit_page_shows_the_calculation_sheet_of_a_p6_check(app):
    """The sheet shown is the file's text (the P6-04 sheet names its field and x)."""
    from xerscope.analysis.quality.audit import sheet

    _open_audit(app, "P6", "P6-04")
    expected = sheet("P6", STANDARDS["P6"]["P6-04"])
    shown = [block.value for block in app.markdown if "remain_drtn_hr_cnt" in block.value]
    assert shown == [expected.strip()]


@pytest.mark.oracle("differential")
@pytest.mark.parametrize("metric_id", [m.id for m in STANDARDS["P6"].metrics])
def test_audit_funnel_equals_the_rule_steps(app, store, metric_id):
    """The step table of the Audit page is the rule's funnel: start, removed and left per step, counted."""
    baseline_box(app).set_value(store.labels[0])
    _run(app)
    _open_audit(app, "P6", metric_id)
    result = run_metric(
        STANDARDS["P6"][metric_id], AnalysisContext(store.latest, store, Baseline.from_snapshot(store.first))
    )
    shown = next(frame.value for frame in app.dataframe if "step" in frame.value.columns)
    expected = [("start", "", None, result.funnel.start)]
    expected += [(s.label, s.source, len(s.removed), s.left) for s in result.funnel.steps]
    expected += [("counted", "", None, result.numerator)]
    got = [
        (row.step, row.source, None if row.removed == "–" or pd.isna(row.removed) else int(row.removed), int(row.left))
        for row in shown.itertuples()
    ]
    assert got == expected


@pytest.mark.oracle("differential")
def test_audit_lists_the_rows_a_step_removed(app, store):
    """P6-04, step 'not milestone': the table shown is the milestones the rule removed there."""
    _open_audit(app, "P6", "P6-04")
    result = run_metric(STANDARDS["P6"]["P6-04"], AnalysisContext(store.latest, store))
    removed = next(step.removed for step in result.funnel.steps if step.label == "not milestone")
    assert not removed.empty  # the demo has open milestones
    app.selectbox(key="funnel_step:P6-04").set_value("not milestone")
    _run(app)
    shown = [frame.value for frame in app.dataframe if "task_code" in frame.value.columns]
    assert any(sorted(frame["task_code"]) == sorted(removed["task_code"]) for frame in shown)


@pytest.mark.oracle("differential")
def test_baseline_in_each_file_equals_check_baseline_in_file(tmp_path, monkeypatch, capsys):
    """The app's "Baseline in each file" on a file holding its P6 Project Baseline: P6-12 and P6-13 on the Health page,
    and the label of the baseline the app builds, equal ``xerscope check --baseline-in-file`` on that file.
    By hand (file_projects.two_projects): 2 late of 2, 0 of the 2 baseline activities complete."""
    from file_projects import two_projects

    from xerscope import cli
    from xerscope.app.base.session import BL_EACH

    data, out_dir = tmp_path / "data", tmp_path / "out"
    data.mkdir()
    (data / "two.xer").write_text(two_projects())
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    assert baseline_box(at).value == BL_EACH
    at.switch_page("views/health.py")
    _run(at)
    at.get("button_group")[0].set_value("P6")
    _run(at)
    checks, columns = ["P6-12", "P6-13"], ["status", "result", "count"]
    shown = at.dataframe[0].value.set_index("id").loc[checks, columns]

    dest = out_dir / "cli.csv"
    out_dir.mkdir()
    assert cli.main(["check", str(data / "two.xer"), "--standard", "P6", "--baseline-in-file", "--out", str(dest)]) == 0
    printed = capsys.readouterr().out
    got = pd.read_csv(dest, keep_default_na=False).set_index("id").loc[checks]
    assert list(zip(got["found"], got["total"], strict=True)) == [(2, 2), (0, 2)]
    expected = got[columns].astype(str).assign(status=got["status"].map(status_label))
    pd.testing.assert_frame_equal(shown.astype(str), expected, check_names=False)
    (built,) = at.session_state["_file_baselines"][1].values()
    assert built.label == "BL (P6 Project Baseline in two.xer)"
    assert f"baseline {built.label}" in printed


@pytest.mark.oracle("hand")
def test_earned_value_table_csv_and_chart_total_the_kpi_population(tmp_path, monkeypatch):
    """a (03-02): A and D, 40 h each over 03-02 → 03-06; b (03-04): A and N (D deleted, N new).
    Against a, at b by hand: BAC = 40 h (A only), PV = 16 h, EV = 0. The CSV of "Earned hours by
    task" sums to those KPI values (D and its 16 h of PV in a CSV of their own) and the PV curve ends at 40 h, its
    label naming its population."""
    import base64
    import io

    import numpy as np
    import plotly.io
    from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage

    from xerscope.store import SnapshotStore

    saved: dict[str, bytes] = {}
    real = MemoryMediaFileStorage.load_and_get_id

    def keep(self, path_or_data, mimetype, kind, filename=None):
        file_id = real(self, path_or_data, mimetype, kind, filename)
        saved[file_id] = self._files_by_id[file_id].content
        return file_id

    monkeypatch.setattr(MemoryMediaFileStorage, "load_and_get_id", keep)
    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00", "target_work_qty": "40"}
    (tmp_path / "a.xer").write_text(xer_text([todo("A", **week), todo("D", **week)], data_date="2026-03-02 08:00"))
    (tmp_path / "b.xer").write_text(xer_text([todo("A", **week), todo("N", **week)], data_date="2026-03-04 08:00"))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    at.sidebar.toggle(key="anon_exports").set_value(False)
    _run(at)
    at.switch_page("views/earned_value.py")
    _run(at)
    store: SnapshotStore = at.session_state["store"]
    row = evm_series(store, Baseline.from_snapshot(store.first)).iloc[-1]
    assert (row["bac_hr"], row["pv_hr"], row["ev_hr"]) == pytest.approx((40, 16, 0))
    files = {b.proto.label: saved[b.proto.url.rsplit("/", 1)[-1].split(".")[0]] for b in at.get("download_button")}
    csv = pd.read_csv(io.BytesIO(files["Download CSV"]))
    deleted = pd.read_csv(io.BytesIO(files["Download deleted tasks (CSV)"]))
    assert list(csv["task_code"]) == ["A"] and list(deleted["task_code"]) == ["D"]
    assert deleted["pv_hr"].sum() == pytest.approx(16)  # D's PV, apart from the KPI's
    assert csv[["ev_labor_hr", "pv_hr", "ev_hr"]].sum().tolist() == pytest.approx([40, 16, 0])
    # hours and finish of the EV basis, named as such: not the baseline's own (BL) columns
    assert not {"bl_labor_hr", "bl_finish"} & set(csv.columns)
    frame = Baseline.from_snapshot(store.first).frame
    assert list(pd.to_datetime(csv["ev_finish"])) == [frame.loc["A", "ev_finish"]]
    assert any("Budgeted values with planned dates" in caption.value for caption in at.caption)
    figure = plotly.io.from_json(at.get("plotly_chart")[0].proto.spec)
    pv = next(trace for trace in figure.data if trace.name == "PV (baseline)")
    pv_hours = np.frombuffer(base64.b64decode(pv.y["bdata"]), dtype=pv.y["dtype"])  # plotly's typed array
    assert pv_hours[-1] == pytest.approx(row["bac_hr"])
    labels = [a.text for a in figure.layout.annotations if a.text.startswith("BA") or "tasks" in a.text]
    assert sorted(labels) == ["BAC 40", "baseline tasks of this update"]


@pytest.mark.oracle("hand")
def test_earned_value_captions_list_what_ev_point_reports(tmp_path, monkeypatch):
    """a: A and M (WBS on EV technique "WBS milestones"), D; b: A, M and N (D deleted, N new). The page's
    "not modelled" and "not in the baseline" captions name ev_point's lists for b: M, and N."""
    from xerscope.analysis.against_baseline.evm import ev_point

    wbs = [{"wbs_id": "W1", "proj_id": "1", "wbs_short_name": "W1", "wbs_name": "W1", "proj_node_flag": "N",
            "parent_wbs_id": "", "seq_num": "1", "ev_compute_type": "EC_WBS_Mile"}]  # fmt: skip
    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00", "target_work_qty": "40"}
    tasks = [todo("A", **week), todo("M", wbs_id="W1", **week)]
    (tmp_path / "a.xer").write_text(xer_text([*tasks, todo("D", **week)], wbs=wbs, data_date="2026-03-02 08:00"))
    (tmp_path / "b.xer").write_text(xer_text([*tasks, todo("N", **week)], wbs=wbs, data_date="2026-03-04 08:00"))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    at.switch_page("views/earned_value.py")
    _run(at)
    store = at.session_state["store"]
    point = ev_point(store.latest, Baseline.from_snapshot(store.first))
    assert (point.not_modelled, point.unbaselined) == (["M"], ["N"])
    captions = [caption.value.replace("\\", "") for caption in at.caption]
    assert any(text.startswith("EV technique not modelled") and text.endswith(": M") for text in captions)
    assert any(text.startswith("Not in the baseline") and text.endswith(": N") for text in captions)
