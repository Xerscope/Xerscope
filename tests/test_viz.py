"""Chart readability: labels that would print on top of each other, colours that would collide."""

import itertools
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pandas as pd
import pytest
from xerkit import active, snap, todo

from xerscope.analysis.readings import READINGS
from xerscope.analysis.schedule.wbs import rollup
from xerscope.analysis.updates.relationship_changes import relationship_changes
from xerscope.viz import build_finish_trend, categorise, gantt_assets, gantt_data, gantt_rows
from xerscope.viz import gantt as gantt_module
from xerscope.viz.charts import (
    NEUTRAL,
    SERIES,
    STATUS,
    build_activity_dates,
    build_activity_history,
    build_index_trend,
    build_mta,
    build_ppc,
    build_scurve,
    build_slip_trend,
)


def _mta_frame(lines: dict[str, list[str]]) -> pd.DataFrame:
    """MTA rows: one forecast per weekly data date for each milestone."""
    dates = pd.date_range("2026-03-02", periods=3, freq="7D")
    rows = [
        {"data_date": d, "task_code": code, "task_name": code, "forecast": pd.Timestamp(f), "is_complete": False}
        for code, forecasts in lines.items()
        for d, f in zip(dates, forecasts, strict=True)
    ]
    return pd.DataFrame(rows)


def test_mta_identical_lines_have_an_end_label_each_one_above_the_other():
    """One label for both, "M1 · K2", with the drift of each, was wider than a phone: cut on the right."""
    same = ["2026-06-01", "2026-06-05", "2026-06-10"]
    fig = build_mta(_mta_frame({"M1": same, "K2": same}), {})
    shift = {a.text: a.yshift for a in fig.layout.annotations}
    assert set(shift) == {"M1", "K2"}
    assert abs(shift["M1"] - shift["K2"]) == 16  # the height of a label: they do not print on each other
    assert fig.layout.hovermode == "x unified"  # hover lists both hidden lines


def test_mta_close_end_labels_are_pushed_apart():
    fig = build_mta(_mta_frame({"M1": ["2026-06-01"] * 3, "M2": ["2026-06-02"] * 3, "M3": ["2026-12-01"] * 3}), {})
    shift = {a.text: a.yshift or 0 for a in fig.layout.annotations}
    assert shift["M1"] != shift["M2"]  # one day apart on a 6-month axis: same pixel row
    assert shift["M3"] == 0


@pytest.mark.oracle("property")
@pytest.mark.parametrize("plot_px", [400, 474, 574])  # the legend on several lines, on four, on one
def test_mta_end_labels_never_print_on_each_other_nor_above_the_plot(plot_px):
    """Five milestones within ten days, a sixth 45 days later at the end of a 15-month project: the labels of the
    five, stacked, used to reach the sixth. A label is 16 px high; its place is its point's, moved by yshift."""
    start, finish = pd.Timestamp("2026-08-31"), pd.Timestamp("2027-11-30")
    ends = ["2027-10-06", "2027-10-08", "2027-10-10", "2027-10-13", "2027-10-16", "2027-11-30"]
    lines = {f"M{number}": [end] * 3 for number, end in enumerate(ends)}
    trend = _mta_frame(lines).assign(data_date=lambda rows: rows["data_date"] + pd.Timedelta(days=189))
    labels = build_mta(trend, {}, bounds=(start, finish)).layout.annotations
    places = [
        (pd.Timestamp(label.y) - start) / (finish - start) * plot_px + (label.yshift or 0)
        for label in sorted(labels, key=lambda label: label.text)
    ]
    assert all(upper - lower >= 16 for lower, upper in itertools.pairwise(places)), places
    assert places[-1] <= plot_px


@pytest.mark.oracle("property")
def test_mta_spans_the_project_on_both_axes_and_fills_the_width():
    """x and y run from the project start to its finish: the reporting line (forecast = data date)
    joins the plot's corners. No 1:1 scale: a square plot sat in a third of a wide page and in
    145 px of a phone's 760 px box."""
    trend = _mta_frame({"M1": ["2026-08-03"] * 3})  # updates 2026-03-02..16
    start, finish = pd.Timestamp("2026-01-05"), pd.Timestamp("2027-06-30")
    fig = build_mta(trend, {}, bounds=(start, finish))
    assert [pd.Timestamp(v) for v in fig.layout.xaxis.range] == [start, finish]
    assert [pd.Timestamp(v) for v in fig.layout.yaxis.range] == [start, finish]
    assert fig.layout.yaxis.scaleanchor is None and fig.layout.xaxis.constrain is None
    line = next(t for t in fig.data if t.name and t.name.startswith("Reporting line"))
    assert [pd.Timestamp(v) for v in line.x] == [start, finish] == [pd.Timestamp(v) for v in line.y]


def test_mta_widens_the_project_bounds_to_keep_every_point():
    """A data date before the project start, a forecast after its finish (an earlier update's
    finish milestone later than today's), or no bounds at all: no point falls off the chart."""
    trend = _mta_frame({"M1": ["2027-09-01", "2027-03-01", "2027-03-01"]})
    fig = build_mta(trend, {}, bounds=(pd.Timestamp("2026-03-09"), pd.Timestamp("2027-06-30")))
    assert [pd.Timestamp(v) for v in fig.layout.xaxis.range] == [pd.Timestamp("2026-03-02"), pd.Timestamp("2027-09-01")]
    fig = build_mta(trend, {})
    assert [pd.Timestamp(v) for v in fig.layout.yaxis.range] == [pd.Timestamp("2026-03-02"), pd.Timestamp("2027-09-01")]


def test_mta_line_breaks_at_a_hidden_update_and_ends_at_its_last_shown_one():
    trend = _mta_frame({"M1": ["2026-08-03"] * 3, "M2": ["2026-09-01"] * 3})
    trend.loc[(trend["task_code"] == "M1") & (trend["data_date"] == "2026-03-09"), "forecast"] = pd.NaT
    trend.loc[trend["task_code"] == "M2", "forecast"] = [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-09-01"), pd.NaT]
    fig = build_mta(trend, {})
    lines = {t.name.split()[0]: t for t in fig.data if t.name and t.name.split()[0] in ("M1", "M2")}
    assert list(lines["M1"].y)[1] is None and len(lines["M1"].y) == 3  # a gap, not a join
    assert len(lines["M2"].y) == 2  # nothing drawn after the last shown update
    assert any(pd.Timestamp(a.x) == pd.Timestamp("2026-03-09") and "M2" in a.text for a in fig.layout.annotations)


@pytest.mark.oracle("property")
def test_mta_lines_keep_their_own_colour_and_the_last_point_shows_the_drift_since_the_first():
    """The colour followed the last update's move alone: a milestone 18 wd later than at the first
    update, back 7 wd after a jump, read green with a down arrow. Colour and arrow follow the drift
    since the first update (``milestone_slips.slip_wd``, later = negative); the label adds the
    last move."""
    lines = {"DRIFT": ["2026-06-01"] * 3, "AHEAD": ["2026-07-01"] * 3, "SAME": ["2026-08-01"] * 3}
    total = {"DRIFT": -18.0, "AHEAD": 1.5, "SAME": 0.0}
    last = {"DRIFT": 7.0, "AHEAD": 1.5, "SAME": 0.0}
    fig = build_mta(_mta_frame(lines), total, last)
    traces = {t.name.split()[0]: t for t in fig.data if t.name and t.name.split()[0] in lines}
    red, green = STATUS["critical"], STATUS["good"]
    # one series colour per milestone, in order, so lines stay distinguishable
    assert [traces[code].line.color for code in lines] == SERIES[:3]
    # earlier points in the line colour, the last one red (later since the first) / green / unchanged
    assert list(traces["DRIFT"].marker.color) == [SERIES[0]] * 2 + [red]
    assert list(traces["AHEAD"].marker.color) == [SERIES[1]] * 2 + [green]
    assert list(traces["SAME"].marker.color) == [SERIES[2]] * 3
    assert list(traces["DRIFT"].marker.size) == [9, 9, 13] and list(traces["SAME"].marker.size) == [9, 9, 9]
    texts = sorted(a.text for a in fig.layout.annotations)
    # the arrow carries the colour; the text keeps the theme's, so it follows a theme switch
    assert texts == sorted(
        [
            "SAME",
            f'<span style="color:{red}">▲</span> DRIFT (-18.0 wd · last +7.0)',
            f'<span style="color:{green}">▼</span> AHEAD (+1.5 wd · last +1.5)',
        ]
    )


@pytest.mark.oracle("property")
def test_mta_label_without_a_last_move_shows_the_drift_alone():
    """A milestone deleted from the latest update has no last move (``last_week_wd`` blank)."""
    fig = build_mta(_mta_frame({"M1": ["2026-06-01"] * 3}), {"M1": -3.0}, {"M1": float("nan")})
    red = STATUS["critical"]
    assert [a.text for a in fig.layout.annotations if "M1" in a.text] == [
        f'<span style="color:{red}">▲</span> M1 (-3.0 wd)'
    ]


def test_mta_colour_follows_pick_order_even_with_a_line_missing():
    # picked C, A, B; A has no trend to plot: B and C keep the colours of their picker tags
    lines = {"B": ["2026-06-01"] * 3, "C": ["2026-07-01"] * 3}
    fig = build_mta(_mta_frame(lines), {}, order=["C", "A", "B"])
    colour = {t.name.split()[0]: t.line.color for t in fig.data if t.name and t.name.split()[0] in lines}
    assert colour == {"C": SERIES[0], "B": SERIES[2]}


def _ppc_frame(ppc, kept, committed):
    """A PPC series whose three ratios share the same counts (enough for layout tests)."""
    weeks = len(ppc)
    return pd.DataFrame(
        {
            "data_date": pd.date_range("2026-03-02", periods=weeks, freq="7D"),
            "ppc_start": ppc,
            "ppc_finish": ppc,
            "ppc_week": ppc,
            "finishes_kept": kept,
            "finishes_committed": committed,
            "starts_kept": kept,
            "starts_committed": committed,
            "kept": kept,
            "committed": committed,
            "note": None,
        }
    )


@pytest.mark.parametrize(
    "fig",
    [
        build_mta(_mta_frame({"M1": ["2026-08-03"] * 3}), {"M1": 1.0}),
        build_ppc(_ppc_frame([100.0, 50], [1, 1], [1, 2]), 80),
    ],
)  # fmt: skip
def test_charts_leave_text_grid_and_axes_to_the_theme(fig):
    """Streamlit's Plotly theme colours text, grid and axes in the browser, live on a theme
    switch; a colour set here would stay the one of the theme the page was drawn with."""
    assert fig.layout.font.color is None and fig.layout.paper_bgcolor is None
    for axis in (fig.layout.xaxis, fig.layout.yaxis):
        assert axis.gridcolor is None and axis.linecolor is None and axis.zerolinecolor is None
    assert all(a.font.color is None for a in fig.layout.annotations)


def test_ppc_target_label_sits_outside_the_plot():
    label = build_ppc(_ppc_frame([100.0, 50, 100], [1, 1, 1], [1, 2, 1]), 80).layout.annotations[0]
    assert label.xref == "paper" and label.x >= 1  # in the right margin, not over the last point


def test_ppc_chart_has_a_line_for_finishes_one_for_starts_and_one_for_all():
    """Finishes 1/2 = 50 %, starts 2/3 = 66.7 %, all 3/5 = 60 % in week 1; nothing committed in week 2.
    Each trace carries its own ratio and counts, so a swap between two series fails. The week's
    hover lists the three lines (x unified): equal values draw one line over another."""
    frame = _ppc_frame([50.0, None], [1, 0], [2, 0])
    frame["ppc_start"], frame["starts_kept"], frame["starts_committed"] = [200 / 3, None], [2, 0], [3, 0]
    frame["ppc_week"], frame["kept"], frame["committed"] = [60.0, None], [3, 0], [5, 0]
    fig = build_ppc(frame, 80)
    assert [(t.type, t.mode) for t in fig.data] == [("scatter", "lines+markers")] * 3
    assert [t.name for t in fig.data] == ["PPC Finish", "PPC Start", "PPC W/W−1"]
    assert fig.data[0].y[0] == 50.0 and fig.data[0].customdata[0] == "50% (1/2)"
    assert fig.data[1].y[0] == pytest.approx(200 / 3) and fig.data[1].customdata[0] == "67% (2/3)"
    assert fig.data[2].y[0] == 60.0 and fig.data[2].customdata[0] == "60% (3/5)"
    assert fig.data[0].customdata[1] == "no commitment"
    assert fig.layout.hovermode == "x unified"


def test_ppc_chart_marks_a_point_that_spans_more_than_a_week():
    """The second point covers 14 days (an update missing): its marker is open on the three lines
    and the hover of that week carries the note once, under the last line."""
    frame = _ppc_frame([100.0, 50.0], [1, 1], [1, 2])
    note = "14 days since the previous update: this point covers more than one week"
    frame["note"] = [None, note]
    fig = build_ppc(frame, 80)
    for trace in fig.data:
        assert list(trace.marker.symbol) == ["circle", "circle-open"]
        assert note not in trace.customdata[0]
    assert [trace.customdata[1].endswith(note) for trace in fig.data] == [False, False, True]


def test_ppc_week_without_commitment_is_a_gap_not_a_zero():
    """Week 2 committed nothing: no PPC, so no point and a gap in each line (a point at 0 reads as
    0 % kept); week 3 kept 0 of 1: a real point at 0."""
    fig = build_ppc(_ppc_frame([50.0, None, 0.0], [1, 0, 0], [2, 0, 1]), 80)
    for trace in fig.data:
        assert trace.y[0] == 50.0 and pd.isna(trace.y[1]) and trace.y[2] == 0.0
        assert trace.connectgaps is False
    assert [a.text for a in fig.layout.annotations] == ["target 80%"]


def test_open_row_ids_open_the_focus_every_branch_under_a_filter_and_the_way_to_the_picked_task():
    """Rows: Eng (W1) with Design (W11) under it, Civil (W2). Without a filter the node in focus
    opens alone; a filter opens every WBS row. A task picked in Design opens Design and Eng, and
    the top node only when the branch drawn holds it."""
    from xerscope.viz.gantt import open_row_ids

    rows = [
        {"id": "w:W1", "kind": "wbs"},
        {"id": "w:W11", "kind": "wbs"},
        {"id": "a:A", "kind": "task"},
        {"id": "w:W2", "kind": "wbs"},
    ]
    nodes = pd.DataFrame(
        {
            "wbs_id": ["TOP", "W1", "W11", "W2"],
            "ancestors": [["TOP"], ["W1", "TOP"], ["W11", "W1", "TOP"], ["W2", "TOP"]],
        }
    )
    eng = {"W1", "W11"}
    assert open_row_ids(rows, nodes, eng, "W1") == {"w:W1"}
    assert open_row_ids(rows, nodes, eng, "W1", filtering=True) == {"w:W1", "w:W11", "w:W2"}
    assert open_row_ids(rows, nodes, eng, "W1", picked_wbs_id="W11") == {"w:W1", "w:W11"}
    whole = {"TOP", "W1", "W11", "W2"}
    assert open_row_ids(rows, nodes, whole, "TOP", picked_wbs_id="W11") == {"w:TOP", "w:W1", "w:W11"}
    assert open_row_ids(rows, nodes, whole, "W2", picked_wbs_id="W9") == {"w:W2"}  # a node the update no longer has


def test_activity_dates_axis_keeps_days_when_dates_never_move():
    day = pd.Timestamp("2026-08-31 08:00")
    history = pd.DataFrame(
        {"data_date": pd.date_range("2026-08-31", periods=3, freq="7D"), "start": day, "finish": day}
    )
    low, high = (pd.Timestamp(x) for x in build_activity_dates(history).layout.yaxis.range)
    assert (low, high) == (day - pd.Timedelta(days=7), day + pd.Timedelta(days=7))


def test_finish_trend_shows_dates_to_the_day(store):
    """Weekly reporting reads dates, not times: no hour in hovers or tick labels."""
    trend = build_finish_trend(store.summary)
    assert len(trend.data[0].x) == len(store)  # one point per update
    for axis in (trend.layout.xaxis, trend.layout.yaxis):
        assert axis.hoverformat == "%Y-%m-%d"
        assert axis.tickformatstops[0].dtickrange[1] == 86_400_000  # below a day: day labels


# --- WBS Gantt -------------------------------------------------------------------------------

WBS = [  # project W0 > E (W1) > D (W11), project > C (W2)
    {
        "wbs_id": "W0",
        "proj_id": "1",
        "parent_wbs_id": "",
        "proj_node_flag": "Y",
        "wbs_short_name": "T",
        "wbs_name": "Project",
        "seq_num": "0",
    },
    {
        "wbs_id": "W1",
        "proj_id": "1",
        "parent_wbs_id": "W0",
        "proj_node_flag": "N",
        "wbs_short_name": "E",
        "wbs_name": "Engineering",
        "seq_num": "1",
    },
    {
        "wbs_id": "W11",
        "proj_id": "1",
        "parent_wbs_id": "W1",
        "proj_node_flag": "N",
        "wbs_short_name": "D",
        "wbs_name": "Design",
        "seq_num": "1",
    },
    {
        "wbs_id": "W2",
        "proj_id": "1",
        "parent_wbs_id": "W0",
        "proj_node_flag": "N",
        "wbs_short_name": "C",
        "wbs_name": "Civil",
        "seq_num": "2",
    },
]


def _wbs_snapshot(**names):
    activities = [
        todo("B", wbs_id="W1", early_start_date="2026-03-09 08:00", early_end_date="2026-03-13 17:00"),
        todo("A", wbs_id="W11", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00"),
        todo("C", wbs_id="W2", early_start_date="2026-03-02 08:00", early_end_date="2026-03-04 17:00"),
        todo("P", wbs_id="W0", early_start_date="2026-03-02 08:00", early_end_date="2026-03-02 17:00"),
    ]
    for row in activities:
        row["task_name"] = names.get(row["task_code"], row["task_code"])
    return snap(activities, [("A", "B", "FS", 0), ("B", "C", "FS", 0)], wbs=WBS)


def _rows(s, nodes=None, **kw):
    tasks = s.activities.assign(category=categorise(s.activities))
    return gantt_rows(tasks, rollup(s) if nodes is None else nodes, **kw)


def test_gantt_rows_follow_the_wbs_tree_in_p6_order():
    rows = _rows(_wbs_snapshot())
    assert [(r["id"], r["parent"], r["depth"]) for r in rows] == [
        ("w:__project__", None, 0),
        ("a:P", "w:__project__", 1),  # on the project node itself
        ("w:W1", "w:__project__", 1),
        ("a:B", "w:W1", 2),  # a node's own activities come before its child nodes
        ("w:W11", "w:W1", 2),
        ("a:A", "w:W11", 3),
        ("w:W2", "w:__project__", 1),
        ("a:C", "w:W2", 2),
    ]


def test_gantt_rows_of_one_branch_and_filtered():
    s = _wbs_snapshot()
    nodes = rollup(s)
    branch = nodes[nodes["wbs_id"].isin(["W1", "W11"])]
    in_branch = s.activities[s.activities["wbs_id"].isin(["W1", "W11"])]
    rows = gantt_rows(in_branch.assign(category=categorise(in_branch)), branch)
    assert [(r["id"], r["parent"], r["depth"]) for r in rows] == [
        ("w:W1", None, 0),  # the branch's top node is the root of the drawing
        ("a:B", "w:W1", 1),
        ("w:W11", "w:W1", 1),
        ("a:A", "w:W11", 2),
    ]
    only_c = s.activities[s.activities["task_code"] == "C"]
    filtered = gantt_rows(only_c.assign(category=categorise(only_c)), nodes, keep_empty=False)
    assert [r["id"] for r in filtered] == ["w:__project__", "w:W2", "a:C"]  # empty W1, W11 dropped


def test_gantt_rows_compare_dates_and_shift():
    s = _wbs_snapshot()
    earlier = s.activities.assign(finish=s.activities["finish"] - pd.Timedelta(days=1))
    row = next(r for r in _rows(s, compare=earlier, snapshot=s) if r["id"] == "a:B")
    assert row["cmp_finish"] == "2026-03-12T17:00" and row["finish"] == "2026-03-13T17:00"
    # Thu 12 -> Fri 13 March, Mon-Fri calendar: one working day later reads -1 (comparison finish minus finish)
    assert row["shift_wd"] == -1
    same = next(r for r in _rows(s, compare=s.activities, snapshot=s) if r["id"] == "a:B")
    assert same["shift_wd"] == 0 and str(same["shift_wd"]) == "0.0"  # no move: 0.0, never -0.0


def test_gantt_keeps_schedule_text_out_of_the_markup():
    hostile = "</script><img src=x onerror=alert(1)>"
    s = _wbs_snapshot(B=hostile)
    data = gantt_data(_rows(s), data_date=s.data_date)
    assert not [part for part in gantt_assets().values() if "<img" in part]  # markup, style, script: fixed text
    sent = json.dumps(data, allow_nan=False)  # what the browser receives: data only, written with textContent
    assert json.loads(sent)["rows"][3]["name"] == hostile


def test_gantt_script_never_parses_text_as_html_nor_calls_out():
    script = gantt_assets()["js"]  # gantt_logic.js and gantt.js, as the browser receives them
    for unsafe in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "Function(",
        "fetch(",
        "XMLHttpRequest",
        "WebSocket",
        "sendBeacon",
        "import(",
        "DOMParser",
        'setAttribute("on',
        "javascript:",
    ):
        assert unsafe not in script


def test_gantt_script_writes_every_text_through_one_function():
    """The component is not sandboxed: the only text write is the one in ``element``, which sets textContent."""
    script = gantt_assets()["js"]  # gantt_logic.js and gantt.js, as the browser receives them
    assert script.count(".textContent =") == 1
    assert "node.textContent = String(text)" in script
    for other_text_write in ("innerText", "createTextNode", "insertAdjacentText"):
        assert other_text_write not in script


@pytest.mark.oracle("property")
def test_gantt_sends_the_project_window_whatever_the_timescale():
    """The scales' densities are the browser's (gantt.js: SCALES), so the page sends one window, the
    project's span with 7 days each side, and the scale's name, whichever of the four scales is asked."""
    s = _wbs_snapshot()
    rows = _rows(s)
    span = (pd.Timestamp("2026-03-02"), pd.Timestamp("2026-03-31"))
    for timescale in ("project", "quarter", "month", "week"):
        data = gantt_data(rows, data_date=s.data_date, span=span, timescale=timescale)
        assert data["projectWindow"] == ["2026-02-23T00:00", "2026-04-07T00:00"], timescale
        assert data["timescale"] == timescale and "window" not in data, timescale


@pytest.mark.oracle("property")
def test_gantt_project_window_without_a_span_is_the_rows_dates_with_the_margin():
    """No span (a page without the project's root row): the earliest start and the latest finish of the
    rows, 7 days each side. Hand calculation on the fixture: starts Mon 2 March 08:00, ends Fri 13 March 17:00."""
    data = gantt_data(_rows(_wbs_snapshot()))
    assert data["projectWindow"] == ["2026-02-23T08:00", "2026-03-20T17:00"]


@pytest.mark.oracle("property")
def test_gantt_refuses_a_timescale_the_script_has_no_scale_for():
    with pytest.raises(ValueError, match="timescale"):
        gantt_data(_rows(_wbs_snapshot()), timescale="fortnight")


def test_gantt_timescales_and_links():
    s = _wbs_snapshot()
    rows = _rows(s)
    assert gantt_data(rows, data_date=s.data_date)["timescale"] == "month"  # the default
    assert gantt_data(rows)["links"] == []  # off unless asked
    changes = relationship_changes(s, s)  # compared with itself: the links, no change
    linked = gantt_data(rows, links=changes.links)["links"]
    assert [link[:5] for link in linked] == [["a:A", "a:B", "FS", "FS", ""], ["a:B", "a:C", "FS", "FS", ""]]
    no_c = [r for r in rows if r["id"] != "a:C"]
    assert [link[:2] for link in gantt_data(no_c, links=changes.links)["links"]] == [["a:A", "a:B"]]


@pytest.mark.oracle("property")
def test_the_rows_and_links_the_browser_holds_are_not_sent_again():
    """The rest of the data is the same: the window, the branches open and the height come from the rows."""
    rows = _rows(_wbs_snapshot())
    sent, held = (gantt_data(rows, drawing="first", is_held=is_held) for is_held in (False, True))
    assert sent["rows"] == rows and held["rows"] is None and held["links"] == []
    assert {name: value for name, value in held.items() if name != "rows"} == {
        name: value for name, value in sent.items() if name != "rows"
    }


def test_gantt_rows_scale_to_a_large_schedule():
    """3,000 activities on 300 WBS nodes: rows are built in one pass, not one pandas lookup per cell
    (per-node sorting and itertuples took about 3 s here, and kept a real schedule loading)."""
    wbs = [WBS[0]] + [
        {
            "wbs_id": f"N{k}",
            "proj_id": "1",
            "parent_wbs_id": "W0",
            "proj_node_flag": "N",
            "wbs_short_name": f"N{k}",
            "wbs_name": f"Node {k}",
            "seq_num": str(k),
        }
        for k in range(300)
    ]
    tasks = [
        todo(f"A{k}", wbs_id=f"N{k % 300}", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00")
        for k in range(3000)
    ]
    s = snap(tasks, wbs=wbs)
    started = time.thread_time()
    rows = _rows(s, compare=s.activities, snapshot=s)
    assert time.thread_time() - started < 2
    assert len(rows) == 1 + 300 + 3000


def _ev_series(pv: float, ev: float) -> pd.DataFrame:
    dates = pd.to_datetime(["2026-03-02 08:00", "2026-03-09 08:00"])
    return pd.DataFrame(
        {
            "data_date": dates,
            "bac_hr": 1000.0,
            "pv_hr": [100.0, pv],
            "ev_hr": [90.0, ev],
            "ac_hr": [80.0, 150.0],
            "sv_hr": [-10.0, ev - pv],
        }
    )


def test_scurve_marks_the_schedule_variance_at_the_data_date():
    """A vertical mark from PV to EV at the viewed update, labelled with SV = EV − PV in the
    chart's unit: green when EV >= PV (ahead), red when behind; SV in every update's hover."""
    curve = pd.DataFrame({"date": pd.date_range("2026-03-01", periods=30), "pv_cum_hr": range(0, 300, 10)})
    series = _ev_series(pv=200.0, ev=231.0)
    data_date = series["data_date"].iloc[-1]
    fig = build_scurve(curve, series, None, data_date)
    mark = next(t for t in fig.data if t.name == "SV (EV − PV)")
    assert [pd.Timestamp(x) for x in mark.x] == [data_date, data_date] and list(mark.y) == [200.0, 231.0]
    assert mark.line.color == STATUS["good"] and not mark.showlegend
    assert any(a.text == "SV +31 h" for a in fig.layout.annotations)
    ev = next(t for t in fig.data if t.name == "EV (earned)")
    assert [row[0] for row in ev.customdata] == [-10.0, 31.0] and "SV" in ev.hovertemplate

    behind = build_scurve(curve, _ev_series(pv=200.0, ev=150.0), None, data_date, percent=True)
    mark = next(t for t in behind.data if t.name == "SV (EV − PV)")
    assert mark.line.color == STATUS["critical"] and list(mark.y) == [20.0, 15.0]  # % of BAC
    assert any(a.text == "SV -5.0 % of BAC" for a in behind.layout.annotations)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("remaining_hr", [130.0, 139.0, 145.0])  # the EAC under the BAC of 290 h, 1 h under it, over it
def test_scurve_end_labels_stand_one_above_the_other(remaining_hr):
    """The BAC and its tasks, on one line, were wider than a phone: cut on the right. They take a line each, 16 px
    high, and the EAC, whose line ends close by, stays clear of both. The plot is 300 px high at least, and Plotly
    leaves 6 % of it free above the highest point and under 0."""
    curve = pd.DataFrame({"date": pd.date_range("2026-03-01", periods=30), "pv_cum_hr": range(0, 300, 10)})
    forecast = pd.DataFrame(
        {"date": pd.date_range("2026-03-10", periods=2), "fc_cum_hr": [150.0, 150.0 + remaining_hr]}
    )
    labels = build_scurve(curve, _ev_series(pv=200.0, ev=231.0), forecast).layout.annotations
    highest = max(290.0, 150.0 + remaining_hr)
    placed = [label for label in labels if label.yshift is not None]
    places = {label.text: label.y / (1.12 * highest) * 300 + label.yshift for label in placed}
    assert set(places) == {"BAC 290", "baseline tasks of this update", f"EAC {150 + remaining_hr:.0f}"}
    assert places["BAC 290"] > places["baseline tasks of this update"]  # read in this order
    assert all(round(upper - lower, 6) >= 16 for lower, upper in itertools.pairwise(sorted(places.values()))), places


@pytest.mark.oracle("property")
def test_index_labels_leave_to_the_legend_what_is_in_brackets_unless_two_names_would_read_the_same():
    """ "EV / AC (baselined work) 0.76" was wider than a phone: cut on the right."""
    table = pd.DataFrame(
        {"data_date": pd.to_datetime(["2026-03-02"]), "spi": 0.681, "spi_4w": 0.7, "productivity": 0.76}
    )
    names = {"spi": "SPI (labor units)", "spi_4w": "SPI (4 weeks)", "productivity": "EV / AC (baselined work)"}
    figure = build_index_trend(table, names)
    texts = {label.text for label in figure.layout.annotations}
    assert {"SPI (labor units) 0.681", "SPI (4 weeks) 0.70", "EV / AC 0.76"} == texts
    assert [trace.name for trace in figure.data] == list(names.values())  # the legend: the whole names
    # the labels are in the margin: the axis ends a day after the last point, no further
    assert pd.Timestamp(figure.layout.xaxis.range[1]) == pd.Timestamp("2026-03-03")


@pytest.mark.oracle("property")
def test_the_alert_threshold_is_a_line_with_no_figure_on_it():
    """ "0.95" was written on the line, over the first point of an index that starts near it: the text above the
    chart says it."""
    table = pd.DataFrame({"data_date": pd.to_datetime(["2026-03-02", "2026-03-09"]), "spi_4w": [0.93, 0.91]})
    figure = build_index_trend(table, {"spi_4w": "SPI (4 weeks)"})
    assert [shape.y0 for shape in figure.layout.shapes] == [1.0, 0.95]
    assert [label.text for label in figure.layout.annotations] == ["SPI 0.91"]


@pytest.mark.oracle("property")
def test_scurve_hover_never_shows_the_schedule_variance_mark():
    """The SV mark spans PV to EV at one x: under the pointer it would read "SV (EV − PV): 231"
    (its EV end), not SV = +31. SV is read in the EV point's hover instead; the mark has none."""
    curve = pd.DataFrame({"date": pd.date_range("2026-03-01", periods=30), "pv_cum_hr": range(0, 300, 10)})
    series = _ev_series(pv=200.0, ev=231.0)
    for percent in (False, True):
        fig = build_scurve(curve, series, None, series["data_date"].iloc[-1], percent=percent)
        mark = next(t for t in fig.data if t.name == "SV (EV − PV)")
        assert mark.hoverinfo == "skip" and mark.hovertemplate is None


def test_finish_trend_of_one_update_keeps_a_span_of_days_on_both_axes():
    """One point: Plotly would zoom both axes to the hour and repeat "31 Aug" on every tick."""
    summary = pd.DataFrame(
        {
            "data_date": [pd.Timestamp("2026-08-31")],
            "forecast_finish": [pd.Timestamp("2027-03-08 16:00")],
            "finish_shift_wd": [float("nan")],
            "source": ["a.xer"],
        }
    )
    trend = build_finish_trend(summary)
    x0, x1 = (pd.Timestamp(v) for v in trend.layout.xaxis.range)
    y0, y1 = (pd.Timestamp(v) for v in trend.layout.yaxis.range)
    assert x1 - x0 >= pd.Timedelta(days=14) and x0 < summary["data_date"][0] < x1
    assert y1 - y0 >= pd.Timedelta(days=14) and y0 < summary["forecast_finish"][0] < y1


def test_gantt_height_follows_the_rows_drawn_up_to_the_cap():
    rows = [
        {"id": "w:0", "parent": None, "kind": "wbs", "start": None, "finish": None},
        {"id": "w:1", "parent": "w:0", "kind": "wbs", "start": None, "finish": None},
        *({"id": f"a:{i}", "parent": "w:1", "kind": "task", "start": None, "finish": None} for i in range(40)),
    ]
    assert gantt_module.visible_rows(rows, {"w:0"}) == 2
    assert gantt_module.visible_rows(rows, {"w:0", "w:1"}) == 42
    row, chrome, least = gantt_module.ROW_PX, gantt_module.CHROME_PX, gantt_module.MIN_ROWS
    assert gantt_module.fitted_height(rows, {"w:0"}, 680) == chrome + least * row
    assert gantt_module.fitted_height(rows, {"w:0", "w:1"}, 680) == 680
    assert gantt_data(rows, open_ids={"w:0"}, height=680)["height"] == chrome + least * row
    assert gantt_data(rows[:10], open_ids={"w:0", "w:1"}, height=680)["height"] == chrome + 10 * row


def test_scurve_pv_and_forecast_at_the_data_date_are_the_kpis():
    """A: 40 h Mon 03-02 08:00 → Fri 03-06 17:00 (8 h a day); update at Wed 08:00 with 8 h spent and
    24 h remaining. By hand: PV at Wed 08:00 = Mon + Tue = 16 h (Wed 00:00 too), 24 h at Thu 00:00;
    the forecast starts from AC = 8 h at the data date. Each trace point is the value at its instant."""
    from xerscope.analysis import Baseline
    from xerscope.analysis.against_baseline.evm import evm_series, forecast_curve, pv_curve
    from xerscope.store import SnapshotStore

    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00", "target_work_qty": "40"}
    baseline = Baseline.from_snapshot(snap([todo("A", **week)], data_date="2026-03-02 08:00"))
    spent = {"act_work_qty": "8", "remain_work_qty": "24", "act_start_date": "2026-03-02 08:00"}
    update = snap([todo("A", **week, **spent, status_code="TK_Active")], data_date="2026-03-04 08:00")
    series = evm_series(SnapshotStore([update]), baseline)
    data_date = update.data_date
    fig = build_scurve(pv_curve(baseline, update), series, forecast_curve(update), data_date)
    pv = next(t for t in fig.data if t.name == "PV (baseline)")
    at = {pd.Timestamp(x): y for x, y in zip(pv.x, pv.y, strict=True)}
    assert at[data_date] == pytest.approx(series["pv_hr"].iloc[-1]) == pytest.approx(16)
    assert at[pd.Timestamp("2026-03-04")] == pytest.approx(16) and at[pd.Timestamp("2026-03-05")] == pytest.approx(24)
    forecast = next(t for t in fig.data if t.name == "Forecast (AC + remaining)")
    assert pd.Timestamp(forecast.x[0]) == data_date and forecast.y[0] == pytest.approx(8)
    assert pd.Timestamp(forecast.x[1]) == pd.Timestamp("2026-03-05") and forecast.y[1] == pytest.approx(16)


def test_scurve_percent_of_bac_is_each_update_s_own_as_in_the_kpis():
    """Baseline A and D, 40 h each; u1 holds both, u2 only A (D deleted), A half done. By hand: BAC
    80 h then 40 h; EV at u2 = 20 h = 50 % of its BAC (the KPI), not 25 % of the first update's."""
    from xerscope.analysis import Baseline
    from xerscope.analysis.against_baseline.evm import evm_series, pv_curve
    from xerscope.store import SnapshotStore

    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00", "target_work_qty": "40"}
    first = snap([todo("A", **week), todo("D", **week)], data_date="2026-03-02 08:00")
    half = {
        "complete_pct_type": "CP_Phys",
        "phys_complete_pct": "50",
        "act_start_date": "2026-03-02 08:00",
        "status_code": "TK_Active",
    }
    second = snap([todo("A", **week, **half)], data_date="2026-03-04 08:00")
    baseline = Baseline.from_snapshot(first)
    series = evm_series(SnapshotStore([first, second]), baseline)
    assert list(series["bac_hr"]) == [80, 40] and series["ev_pct"].iloc[-1] == pytest.approx(50)
    fig = build_scurve(pv_curve(baseline, second), series, None, second.data_date, percent=True)
    ev = next(t for t in fig.data if t.name == "EV (earned)")
    assert list(ev.y) == pytest.approx(list(series["ev_pct"]))
    mark = next(t for t in fig.data if t.name == "SV (EV − PV)")
    assert list(mark.y) == pytest.approx([series["pv_pct"].iloc[-1], series["ev_pct"].iloc[-1]])


@pytest.mark.oracle("property")
def test_gantt_grid_fits_the_longest_wbs_label_within_bounds():
    """The tree grid's width (--grid-w) is set from the WBS rows' labels, measured on a hidden row
    drawn with the page's own styles and again once the fonts are loaded, with at least 320 px and at
    most 60 % of the page; a width the viewer chose wins. A static check of the script: the browser
    rendering was checked by hand (a 64-character WBS name read whole at 1400 px)."""
    script = (Path(gantt_module.__file__).parent / "gantt.js").read_text(encoding="utf-8")
    measure = script[script.index("const labelsWidthPx") : script.index("// The number columns are hidden")]
    assert "!kinds.includes(row.kind)" in measure and "getBoundingClientRect" in measure
    assert "probe.remove()" in measure
    assert 'const measureWbsLabels = () => { wbsLabelsPx = labelsWidthPx(["wbs"]); }' in script
    css = script[script.index("const gridWidthCss") : script.index("const applyGridWidth")]
    assert "if (host.xsGridPx) return" in css
    assert '"min(" + Math.max(320, wbsLabelsPx + shownColumnsPx()) + "px, 60vw, " + maxGridPx() + "px)"' in css
    assert "if (wbsLabelsPx !== measuredPx && scroll.isConnected) render();" in script  # fonts loaded: measured again


@pytest.mark.oracle("property")
def test_gantt_separator_resizes_the_grid_by_pointer_and_keyboard_and_keeps_the_width():
    """The grid had a fixed width: on a narrow page the timeline kept 90 px. A separator between the
    grid and the timeline is dragged (pointer: mouse, pen, touch), moved from the keyboard (arrows,
    Home, End) and named for assistive technology (role separator, aria-value*); "Fit names" and a
    double click widen the grid to the longest activity or WBS name. The width is clamped so the
    timeline keeps MIN_TIMELINE_PX, and kept on the host element across reruns. A static check of
    the script: the browser behaviour was checked with Playwright (drag, Fit names, keys, rerun)."""
    script = gantt_assets()["js"]
    assert 'setAttribute("role", "separator")' in script and 'setAttribute("aria-valuenow"' in script
    assert "splitter.tabIndex = 0" in script and "setPointerCapture" in script
    for key in ("ArrowLeft", "ArrowRight", '"Home"', '"End"'):
        assert key in script
    assert 'addEventListener("dblclick", part.reset)' in script and "reset: fitNames" in script
    assert "scroll.clientWidth - MIN_TIMELINE_PX" in script and "host.xsGridPx = clampGridPx(px)" in script
    assert "if (payload.timeline) root.append(splitter.node)" in script  # no separator on the grid alone (Tasks)
    style = (Path(gantt_module.__file__).parent / "gantt.css").read_text(encoding="utf-8")
    assert "cursor: col-resize" in style and "touch-action: none" in style


def _gantt_script():
    return (Path(gantt_module.__file__).parent / "gantt.js").read_text(encoding="utf-8")


@pytest.mark.oracle("property")
def test_gantt_script_writes_the_grid_width_in_one_place():
    """--grid-w was written by the fit, by render and by the separator, so which width won depended
    on the order of the calls. One function (applyView) writes it, from gridWidthCss, which holds
    the order of priority: the viewer's width, else the width fitted to the WBS labels."""
    script = _gantt_script()
    assert script.count("--grid-w") == 1 and script.count('setProperty("--grid-w"') == 1
    assert 'root.style.setProperty("--grid-w", gridWidthCss())' in script


@pytest.mark.oracle("property")
def test_gantt_script_declares_the_view_state_before_any_use():
    """ "Cannot access 'windowStartMs' before initialization": the window, the scale and the scroll
    position are bindings that a function called early may read. Each one's first mention is its
    declaration, in the view-state section; the scroll position, kept on the host, is first set there too."""
    script = _gantt_script()
    section = (script.index("// --- view state"), script.index("// --- skeleton"))
    for name in ("windowStartMs", "windowEndMs", "timescale", "pxPerDay", "timelinePx", "wbsLabelsPx"):
        first_mention = re.search(rf"(?<![.\w]){name}\b", script)
        assert first_mention, name
        assert script[: first_mention.start()].endswith(("let ", "const ")), name
        assert section[0] < first_mention.start() < section[1], name
    for state in ("host.xsCentreMs", "host.xsCentreFor", "host.xsWhole", "host.xsGridPx"):
        assert section[0] < script.index(state) < section[1], state


@pytest.mark.oracle("property")
def test_gantt_whole_project_toggles_one_state_and_gives_the_old_view_back():
    """ "Whole project", a choice of the scale list (browser check: scripts/gantt_check.py): it opens every
    branch, shows the page's project window and hides the number columns (class whole); any other scale
    restores the branches and width kept at the first, and the state survives a rerun on the host element."""
    script = _gantt_script()
    pick = _braced(script, "const pickScale = (name) => {")
    assert "if (isWhole()) stopWholeProject();" in pick and 'if (name === "whole") startWholeProject();' in pick
    assert 'root.classList.toggle("whole", isWhole())' in script
    start = script[script.index("const startWholeProject") : script.index("const stopWholeProject")]
    assert "host.xsWhole = { open: [...open], gridPx: host.xsGridPx }" in start and "openEverything()" in start
    stop = script[script.index("const stopWholeProject") : script.index("const pickScale")]
    assert "host.xsWhole.open" in stop and "host.xsGridPx = host.xsWhole.gridPx" in stop
    assert "host.xsWhole = null" in stop
    assert "if (isWhole()) openEverything()" in script  # a rerun keeps the view whole
    style = (Path(gantt_module.__file__).parent / "gantt.css").read_text(encoding="utf-8")
    assert ".whole .row .num" in style and ".whole .cols" in style


@pytest.mark.oracle("property")
def test_gantt_whole_project_is_the_project_scale_and_nothing_else_for_the_timeline():
    """ "Whole project" and the Project scale are one mechanism for the timeline: whole forces the scale
    named "project" (the project fits the width, no scroll), whatever the viewer picked, and that
    scale comes back after; there is no window of its own, the script has one (projectWindow)."""
    script = _gantt_script()
    scale = script[script.index("const applyScale") : script.index("const applyScroll")]
    assert 'timescale = isWhole() ? "project" : scalePicked()' in scale
    assert "payload.window" not in script and "applyWindow" not in script


def _braced(text: str, opening: str) -> str:
    """The block of ``text`` that starts at ``opening`` and ends at the first closing line of its own indent."""
    start = text.index(opening)
    indent = text[text.rindex("\n", 0, start) + 1 : start]
    return text[start : text.index("\n" + indent + "}", start)]


@pytest.mark.oracle("property")
def test_gantt_scales_are_one_table_in_the_script_named_as_the_page_offers_them():
    """The density (px per day) and the two tiers of the header of every scale are one table of the
    script; Python holds the names only (TIMESCALES, what the page offers), so a scale is never
    defined twice: the table's keys are the names, every tier names a unit the script defines, and
    the module of the page data holds no density nor window of its own."""
    script = gantt_assets()["js"]
    assert script.count("const SCALES = {") == 1 and script.count("pxPerDay: ") == len(gantt_module.TIMESCALES)
    table = _braced(script, "const SCALES = {")
    assert tuple(re.findall(r"^\s+(\w+): \{ pxPerDay: ", table, re.M)) == gantt_module.TIMESCALES
    assert "project: { pxPerDay: null," in table  # the scale that fits has no density of its own
    named = set(re.findall(r'(?:upper|lower): "([\w-]+)"', table))
    defined = set(re.findall(r'^\s+"?([\w-]+)"?: \{', _braced(script, "const UNITS = {"), re.M))
    assert named and named <= defined
    python_source = Path(gantt_module.__file__).read_text(encoding="utf-8")
    assert not re.search(r"px_per_day|pxperday|week_window", python_source, re.I)


@pytest.mark.oracle("property")
def test_gantt_view_state_is_applied_by_one_function():
    """The scale, the timeline's width, the scroll position, the grid width and the "whole" class
    all follow from the view state. One function (applyView) calls the functions that write them,
    each once and in the order the next needs: the grid width before the scale (the scale measures the
    room the grid leaves), the scale before the scroll (the density turns the centre date into pixels).
    Each written thing has one writer: no second path writes the window, the width or the scroll."""
    script = _gantt_script()
    appliers = re.findall(r"^\s+(\w+)\(\);", _braced(script, "const applyView = () => {"), re.M)
    assert appliers == ["applyGridWidth", "applyScale", "applyScroll"]
    for applier in appliers:
        assert script.count(f"{applier}()") == 1, applier
    assert script.count("applyView()") == 1  # render, the one function every change goes through
    assert script.count('setProperty("--tl-w"') == 1 and script.count("scroll.scrollLeft =") == 1
    assert not re.search(r"scroll\.scroll(To|By)\([^)]*\bleft\b", script)  # no other spelling of that write
    assert script.count("windowStartMs =") == 1 and script.count("windowEndMs =") == 1  # declared, never moved
    for derived in ("timescale", "pxPerDay", "timelinePx"):
        assert script.count(f"{derived} =") == 2, derived  # declared in the view state, given by applyScale


@pytest.mark.oracle("property")
def test_gantt_scroll_position_is_a_date_kept_on_the_host_and_centred_on_the_data_date_at_first():
    """The scroll position is kept as the date under the middle of the timeline, not as pixels: it survives
    a change of scale (another density), a rerun (a click on a task) and a resize. It starts on the data
    date, and again when the update picked changes; a timeline that fits has no scroll position to keep
    (the Project scale, or a short project), so what the viewer had comes back with the scale."""
    script = _gantt_script()
    assert "if (host.xsCentreFor !== payload.dataDate) host.xsCentreMs = timestampMs(payload.dataDate);" in script
    assert "host.xsCentreFor = payload.dataDate;" in script
    remember = _braced(script, "const rememberCentre = () => {")
    assert "if (timelinePx <= timelineViewPx()) return;" in remember and "host.xsCentreMs =" in remember
    apply = _braced(script, "const applyScroll = () => {")
    assert "if (host.xsCentreMs === null) return;" in apply and "host.xsCentreMs" in apply
    handler = script[script.index('scroll.addEventListener("scroll"') :]
    assert "rememberCentre();" in handler[: handler.index("});")]


@pytest.mark.oracle("property")
def test_gantt_timeline_scrolls_sideways_under_a_grid_and_header_that_stay():
    """One scroller moves the header and the rows together (both axes); the grid, its header cell and the
    header's top edge are sticky, so the names stay when the timeline moves and the scale stays when the
    rows scroll, the header above the grid's rows. The timeline and its header have the width the script
    computes (--tl-w). The label of an upper tick (the year or month) is sticky too, to the scroller, so it
    is read wherever the timeline is scrolled to: the scale clips its ticks instead of hiding them, or it
    would become the scroller the label sticks to."""
    style = (Path(gantt_module.__file__).parent / "gantt.css").read_text(encoding="utf-8")

    def rule(selector: str) -> str:
        found = re.search(rf"^{re.escape(selector)} \{{([^}}]*)\}}", style, re.M)
        assert found, selector
        return found.group(1)

    def layer(selector: str) -> int:
        return int(re.search(r"z-index: (\d+)", rule(selector)).group(1))

    assert "overflow: auto" in rule(".scroll")
    assert "position: sticky" in rule(".head") and "top: 0" in rule(".head")
    assert layer(".head") > layer(".gcol")
    for selector in (".ghead", ".gcol"):
        assert "position: sticky" in rule(selector) and "left: 0" in rule(selector), selector
    for selector in (".scale", ".tcol"):
        assert "width: var(--tl-w)" in rule(selector), selector
    assert "overflow: clip" in rule(".scale") and "position: sticky" in rule(".scale .tier1 span")


@pytest.mark.oracle("property")
def test_gantt_separator_keys_move_it_in_the_direction_they_point():
    """ArrowLeft narrows and ArrowRight widens by KEY_STEP_PX, Home goes to the least width, End
    fits the names (the same as a double click); any other key is left to the browser."""
    script = gantt_assets()["js"]
    handler = script[script.index('splitter.addEventListener("keydown"') :]
    handler = handler[: handler.index("event.preventDefault()")]
    assert "ArrowLeft: -KEY_STEP_PX, ArrowRight: KEY_STEP_PX" in handler
    assert "resize(part.widthPx() + part.turn * steps[event.key])" in handler
    assert 'event.key === "Home") resize(part.leastPx())' in handler
    assert 'event.key === "End") part.reset()' in handler
    assert "else return;" in handler


@pytest.mark.oracle("property")
def test_gantt_one_function_gives_the_width_that_shows_every_name():
    """Fit names, End, a double click and "Whole project" all want the width that shows every WBS
    and activity name, plus the number columns only when they are shown: not under "Whole project",
    nor on a narrow page where gantt.css hides them (read from the header, not a second breakpoint)."""
    script = _gantt_script()
    assert 'const namesFitPx = () => labelsWidthPx(["wbs", "task"]) + shownColumnsPx();' in script
    assert "const fitNames = () => setGridPx(namesFitPx());" in script
    assert script.count('labelsWidthPx(["wbs", "task"])') == 1  # only namesFitPx measures both kinds
    start = script[script.index("const startWholeProject") : script.index("const stopWholeProject")]
    assert "Math.min(namesFitPx(), root.clientWidth * WHOLE_GRID_SHARE)" in start
    shown = script[script.index("const areColumnsShown") : script.index("const shownColumnsPx")]
    assert "if (isWhole() || !columns.length) return false;" in shown
    assert 'getComputedStyle(gridHeader.children[1]).display !== "none"' in shown
    assert "Math.max(MIN_GRID_PX, columnSet.totalPx() + LEAST_NAME_PX) : MIN_NAMES_PX" in script


@pytest.mark.oracle("property")
def test_gantt_grid_bounds_have_their_reasons():
    """MIN_GRID_PX 240: the name and its number columns stay readable. MIN_NAMES_PX 120: a name alone
    (a 390 px page, where the number columns are hidden, must still let the separator move: with
    240 it could not, the timeline keeping 118 px). MIN_TIMELINE_PX 160: the least timeline that
    shows a few months. WHOLE_GRID_SHARE 0.4: the names get 40 % of the page, the project the rest."""
    script = _gantt_script()
    for declaration in (
        "const MIN_GRID_PX = 240;",
        "const MIN_NAMES_PX = 120;",
        "const MIN_TIMELINE_PX = 160;",
        "const WHOLE_GRID_SHARE = 0.4;",
    ):
        assert declaration in script


@pytest.mark.oracle("property")
def test_gantt_whole_project_hides_the_number_columns_in_the_stylesheet():
    style = (Path(gantt_module.__file__).parent / "gantt.css").read_text(encoding="utf-8")
    rule = style[style.index(".whole .ghead") :]
    rule = rule[: rule.index("}") + 1]
    assert ".whole .row .num" in rule and "display: none" in rule
    assert ".whole .cols { grid-template-columns: 1fr; }" in style


@pytest.mark.oracle("property")
def test_gantt_every_grid_width_stays_between_the_bounds_the_separator_announces():
    """A width outside [minGridPx, maxGridPx] hid the timeline or the names: every width goes
    through clampGridPx, whose two bounds are the separator's aria-valuemin / aria-valuemax, and the
    default width is capped by the same maximum (234 px on a 360 px page held a 200 px maximum
    until the first drag). The number columns count only while shown. Static check of the script;
    the browser behaviour was checked with Playwright at 390 and 1440 px."""
    script = gantt_assets()["js"]
    assert "const clampGridPx = (px) => Math.round(Math.min(maxGridPx(), Math.max(minGridPx(), px)));" in script
    assert "const shownColumnsPx = () => (areColumnsShown() ? columnSet.totalPx() : 0);" in script
    assert "leastPx: minGridPx, mostPx: maxGridPx" in script
    assert 'setAttribute("aria-valuemin", String(part.leastPx()))' in script
    assert 'setAttribute("aria-valuemax", String(part.mostPx()))' in script
    default_width = script[script.index("const gridWidthCss") : script.index("const gridWidthCss") + 300]
    assert 'px, 60vw, " + maxGridPx() + "px)"' in default_width


@pytest.mark.oracle("standard")
def test_a_wbs_bar_starts_at_the_earliest_start_of_the_activities_below_it():
    """A WBS node's start is the earliest start of the activities below it (the node's own
    and its child nodes'), as the P6 Gantt draws a WBS summary bar. Hand calculation on the
    fixture: W1 holds B (Mon 9 Mar 08:00) and, through its child W11, A (Mon 2 Mar 08:00), so
    W1 starts on 2 Mar, not 9 Mar. The project root holds A, B, C and P, all of them
    2 Mar except B."""
    s = _wbs_snapshot()
    starts = rollup(s).set_index("wbs_id")["start"]
    assert starts["W1"] == pd.Timestamp("2026-03-02 08:00")
    assert starts["__project__"] == pd.Timestamp("2026-03-02 08:00")
    bar = next(r for r in _rows(s) if r["id"] == "w:W1")
    assert bar["start"] == "2026-03-02T08:00"


@pytest.mark.oracle("property")
def test_mta_grey_when_the_date_did_not_move_in_the_last_update_even_after_a_drift():
    """Decision table on (drift since the first update, move in the last update), in wd, later =
    negative: drift and a last move keep red; drift and no last move is grey (last point and arrow),
    still bigger as the end of a drifting line; no drift stays the line colour; a missing last move
    (milestone deleted) keeps the drift colour."""
    lines = {
        "STILL": ["2026-06-01"] * 3,
        "MOVED": ["2026-07-01"] * 3,
        "FLAT": ["2026-08-01"] * 3,
        "GONE": ["2026-09-01"] * 3,
        "PUSHED": ["2026-10-01"] * 3,
        "UNREAD": ["2026-11-01"] * 3,
    }
    # PUSHED: later again in the last update (a "<= 0" test would grey it); UNREAD: no last move
    # given at all (None), read like a deleted milestone, not like "did not move"
    total = {"STILL": -18.0, "MOVED": -18.0, "FLAT": 0.0, "GONE": -3.0, "PUSHED": -18.0, "UNREAD": -4.0}
    last = {"STILL": 0.0, "MOVED": 7.0, "FLAT": 0.0, "GONE": float("nan"), "PUSHED": -7.0}
    fig = build_mta(_mta_frame(lines), total, last)
    traces = {t.name.split()[0]: t for t in fig.data if t.name and t.name.split()[0] in lines}
    red, grey = STATUS["critical"], NEUTRAL
    assert list(traces["STILL"].marker.color) == [SERIES[0]] * 2 + [grey]
    assert list(traces["MOVED"].marker.color) == [SERIES[1]] * 2 + [red]
    assert list(traces["FLAT"].marker.color) == [SERIES[2]] * 3
    assert list(traces["GONE"].marker.color) == [SERIES[3]] * 2 + [red]
    assert list(traces["PUSHED"].marker.color) == [SERIES[4]] * 2 + [red]
    assert list(traces["UNREAD"].marker.color) == [SERIES[5]] * 2 + [red]
    assert list(traces["STILL"].marker.size) == [9, 9, 13]
    assert list(traces["FLAT"].marker.size) == [9, 9, 9]
    texts = {a.text for a in fig.layout.annotations}
    assert f'<span style="color:{grey}">▲</span> STILL (-18.0 wd · last +0.0)' in texts
    assert f'<span style="color:{red}">▲</span> MOVED (-18.0 wd · last +7.0)' in texts
    assert "FLAT" in texts
    assert f'<span style="color:{red}">▲</span> GONE (-3.0 wd)' in texts


@pytest.mark.oracle("property")
def test_ppc_chart_keeps_two_weeks_of_one_day_apart():
    """Two updates of one day are two points: the labels given are the axis; without them, the day."""
    frame = _ppc_frame([100.0, 50, 100], [1, 1, 1], [1, 2, 1])
    frame["data_date"] = pd.to_datetime(["2026-03-09 08:00", "2026-03-16 08:00", "2026-03-16 17:00"])
    labels = ["2026-03-09", "2026-03-16 08:00", "2026-03-16 17:00"]
    assert list(build_ppc(frame, 80, labels=labels).data[0].x) == labels
    assert list(build_ppc(frame, 80).data[0].x) == ["2026-03-09", "2026-03-16", "2026-03-16"]


@pytest.mark.oracle("property")
def test_the_note_of_a_week_reaches_the_ppc_hover_as_written():
    """The note names Activity IDs of the files: Plotly reads a hover as HTML."""
    weeks = _ppc_frame([100.0, 50], [1, 1], [1, 2]).assign(note=["<b>B1</b> is now B2", None])
    hover = build_ppc(weeks, 80).data[2].customdata
    assert hover[0].endswith("<br>&lt;b&gt;B1&lt;/b&gt; is now B2")


@pytest.mark.oracle("property")
def test_the_hover_of_the_finish_trend_of_delay_analysis_writes_its_names_whole():
    """Plotly cuts a name over ``hoverlabel.namelength`` characters (15 by default) in the hover of a trace
    without a template; -1 cuts none."""
    series = pd.DataFrame({"data_date": [pd.Timestamp("2026-03-02")], "finish": [pd.Timestamp("2026-06-01")]}).assign(
        finish_before_replanning=pd.Timestamp("2026-06-05")
    )
    assert build_slip_trend(series).layout.hoverlabel.namelength == -1


def _neighbours() -> pd.DataFrame:
    """A task and four neighbours in two updates; N1 is a predecessor, then a successor."""
    roles = [("task", "T", 0), ("predecessor", "N1", 0), ("predecessor", "N2", 0), ("predecessor", "N3", 0)]
    later = [("task", "T", 1), ("successor", "N1", 1), ("predecessor", "N2", 1), ("predecessor", "N3", 1)]
    rows = [
        {
            "role": role, "task_code": code, "level": 1,
            "data_date": pd.Timestamp("2026-03-02") + pd.Timedelta(7 * week, "D"),
            "total_float_d": 1.0, "primary": None, "secondary": None, "link_type": "FS", "driving_link": True,
        }
        for role, code, week in roles + later
    ]  # fmt: skip
    return pd.DataFrame(rows)


@pytest.mark.oracle("property")
def test_no_colour_of_the_task_history_means_two_activities():
    """Six colours: the two dates, the task, and three neighbours, each one whatever its role."""
    history = pd.DataFrame({"data_date": [pd.Timestamp("2026-03-02")], "start": pd.Timestamp("2026-03-02")}).assign(
        finish=pd.Timestamp("2026-03-06")
    )
    figure = build_activity_history(history, _neighbours(), shown=["N1", "N2", "N3"])
    colours: dict[str, set[str]] = {}
    for trace in figure.data:
        colours.setdefault(trace.name.split(" · ")[0], set()).add(trace.line.color)
    assert all(len(used) == 1 for used in colours.values()), colours
    assert len(set().union(*colours.values())) == len(colours), colours


@pytest.mark.oracle("property")
def test_the_project_window_holds_the_lines_of_the_update_compared_with():
    """A comparison that starts before the project and ends after it: 7 days each side of its dates. Hand
    calculation: 3 November 2025 - 7 days = 27 October, 31 December 2026 + 7 days = 7 January 2027."""
    rows = _rows(_wbs_snapshot())
    rows[-1] |= {"cmp_start": "2025-11-03T00:00", "cmp_finish": "2026-12-31T00:00"}
    span = (pd.Timestamp("2026-03-02"), pd.Timestamp("2026-03-31"))
    for window_span in (span, None):
        data = gantt_data(rows, span=window_span)
        assert data["projectWindow"] == ["2025-10-27T00:00", "2027-01-07T00:00"], window_span


@pytest.mark.oracle("property")
def test_the_gantt_names_its_forecast_finish_line():
    """An amber line of the colour of the longest path, with no label, was in no reading."""
    assert 'element("div", "now finish", "Finish")' in gantt_assets()["js"]
    assert "forecast finish" in READINGS["gantt"].how


TICKS = """
const DAY = 864e5;
const read = SPANS.map(([years, widthPx]) => {
  // 7 days before the first year, as the window opens before the project
  const start = Date.UTC(2025, 11, 25), end = Date.UTC(2026 + years, 0, 1) - DAY;
  const pixelX = (timeMs) => ((timeMs - start) / (end - start)) * widthPx;
  const { top, bottom } = ticksOf("project", start, end, pixelX);
  const months = bottom.filter((tick) => tick.label).map((tick) => new Date(tick.timeMs).getUTCMonth()
    + 12 * new Date(tick.timeMs).getUTCFullYear());
  return {
    ticks: top.length, years: top.map((tick) => tick.label).filter(Boolean),
    steps: [...new Set(months.slice(1).map((month, i) => month - months[i]))],
    lines: bottom.length,
  };
});
console.log(JSON.stringify(read));
"""


@pytest.mark.oracle("property")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_header_of_a_narrow_timeline_drops_no_year_and_steps_its_months_evenly():
    """4 years on 250 px (62 px a year), 4 on 150 px (37 px), 25 on 300 px (12 px: one label in 3, "'27"
    being 26 px wide). Every year keeps its tick, every month its line; the months labelled are one in 6
    from January at 62 px a year, and January alone at 37 px."""
    script = Path(gantt_module.__file__).with_name("gantt_time.js").read_text(encoding="utf-8")
    printed = subprocess.run(
        ["node", "-"], input="const SPANS = [[4, 250], [4, 150], [25, 300]];" + script + TICKS,
        capture_output=True, encoding="utf-8", check=True,
    ).stdout  # fmt: skip
    wide, narrow, long = json.loads(printed)
    assert wide == {"ticks": 4, "years": ["2026", "2027", "2028", "2029"], "steps": [6], "lines": 48}
    assert narrow == {"ticks": 4, "years": ["'26", "'27", "'28", "'29"], "steps": [12], "lines": 48}
    assert long["ticks"] == 25 and long["lines"] == 300
    assert long["years"] == [f"'{year % 100:02d}" for year in range(2026, 2051) if year % 3 == 0]


@pytest.mark.oracle("property")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_status_date_and_finish_labels_keep_the_order_of_their_lines():
    """On 1000 px, a label 36 px inside each edge and 66 px between two. Lines at 980 and 990 px: the finish at
    964, the status date at 898. Finish before the status date, at 500 and 510 px: finish 500, status date 566.
    Far apart, and a finish alone: each on its line."""
    script = Path(gantt_module.__file__).with_name("gantt_time.js").read_text(encoding="utf-8")
    cases = "console.log(JSON.stringify([[980, 990], [510, 500], [200, 700], [990]].map((p) => footLefts(p, 1000))));"
    printed = subprocess.run(["node", "-"], input=script + cases, capture_output=True, encoding="utf-8", check=True)
    assert json.loads(printed.stdout) == [[898, 964], [566, 500], [200, 700], [964]]


@pytest.mark.oracle("property")
def test_the_gantt_writes_percent_complete_with_one_decimal():
    """As every percentage of the app (ui.NUMBER_FORMATS): 99.6 % physical complete does not read 100 %."""
    begun = active("A", complete_pct_type="CP_Phys", phys_complete_pct="99.6")
    rows = _rows(snap([begun]))
    assert [row["pct"] for row in rows] == [99.6, 99.6]  # the project's WBS row, then the activity
