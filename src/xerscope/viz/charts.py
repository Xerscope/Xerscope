"""Trend charts: S-curve, performance indices, milestone trend, PPC, metric history.

Colours follow the reference data-viz palette: categorical slots in fixed order (an
entity keeps its colour whatever the filter), one y-axis per chart, 1.5 px lines, >= 8 px
markers, recessive grid, legend + direct end labels for a few series.
"""

from __future__ import annotations

import html
import math
from collections.abc import Iterable, Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go

# The app's colours, in one place. One set for both themes: every mark in SERIES and STATUS
# (except "info", used as a label background only) and NEUTRAL reaches 3:1 against the light
# and the dark page backgrounds (WCAG 2.2 SC 1.4.11), so a chart need not be redrawn when the
# viewer switches theme. Text, grid and axes are left to Streamlit's Plotly theme, which the
# browser applies live (app/base/style.css only fades the grid). STATUS is reserved for
# meaning (critical / warning / pass / complete / info / muted, the grey of a check that does
# not apply, and the check statuses in app/base/ui.py) and never decorates; SERIES is the categorical
# palette for lines and keeps clear of those hues: azure, copper, teal, brass, orchid, violet. Order
# checked with the data-viz palette validator, light (#ffffff) and dark (#070b14) surfaces: adjacent
# pairs >= 8 CVD delta E (worst 12.6) and >= 15 normal-vision delta E (worst 16.0); the first three
# also all-pairs.
SERIES = ["#3478e6", "#d0652a", "#2f9e8f", "#a27f1f", "#c0509a", "#7c5ce6"]
STATUS = {
    "critical": "#c0392b",
    "warning": "#a15c00",
    "good": "#2e7d32",
    "complete": "#818e9f",
    "info": "#1d6a73",
    "muted": "#5b6b82",
}
NEUTRAL = "#7b8794"  # reference lines: data date, reporting line, index 1.0
# Decoration (app/base/style.css, through CSS light-dark()), one per theme: the theme's linkColor.
ACCENT = {"light": "#2456d6", "dark": "#7fa8ff"}
# The theme's textColor, for the hover text (app/base/ui.py: chart): Streamlit's Plotly theme fades it.
TEXT = {"light": "#15171a", "dark": "#eceef0"}
MIN_DATE_SPAN = pd.Timedelta(days=14)  # a date axis narrower than this is widened by DATE_PAD each side
DATE_PAD = pd.Timedelta(days=7)
DAY = "%Y-%m-%d"  # a date written to the day, in the labels pandas and Python build
LINE = 1.5  # data line width, px
# The theme's body font (app/.streamlit/config.toml, served from app/static/): the charts are
# drawn in the page, so the font the theme loads applies to them.
FONT_FAMILY = "IBM Plex Sans, sans-serif"
FONT = dict(size=13)
TICK = dict(size=12)
PLAIN_MARGIN_PX = 20
INDEX_LABELS_PX, SCURVE_LABELS_PX, MTA_LABELS_PX = 130, 160, 110  # right margins holding labels at the end of lines
END_LABEL_PX = 16  # height of one of those labels
INDEX_TREND_PX, SCURVE_PX, MTA_PX = 380, 500, 640  # heights of the charts with several of them
INDEX_PLOT_PX, SCURVE_PLOT_PX, MTA_PLOT_PX = 160, 300, 384  # the least their plots can be: on a phone, the legend above
INDEX_ALERT = 0.95  # performance index below this is flagged (SPI, BEI, EV / AC)
PPC_TARGET = 80  # default PPC target, in percent
# Weekly updates are read to the day: no time in hovers, and zooming below one day keeps
# day labels instead of Plotly's hour and minute ticks. For date axes only.
DATE_AXIS = dict(hoverformat="%Y-%m-%d", tickformatstops=[dict(dtickrange=[None, 86_400_000], value="%d %b")])


def _with_house_style(
    figure: go.Figure,
    reading: str,
    height: int = 380,
    y_title: str = "",
    *,
    x_title: str = "Status date",
    right_margin_px: int = PLAIN_MARGIN_PX,
    legend: bool | None = None,
) -> go.Figure:
    """House style: 13 px text, legend on top, titled axes. Text, grid and axis colours come from the
    theme (st.plotly_chart's default theme="streamlit").

    ``right_margin_px``: wider for a chart that writes labels right of its lines. ``legend``: shown when the
    figure has more than one trace, unless given. ``x_title``: the x axis' title, "Status date" for a trend
    over the updates.

    ``reading`` is the key of the figure's "How to read" text (analysis/readings.py READINGS), kept in the
    figure's layout for ``ui.chart``: viz imports nothing from analysis."""
    if legend is None:
        legend = len(figure.data) > 1
    figure.update_layout(
        meta={"reading": reading},
        height=height,
        margin=dict(l=10, r=right_margin_px, t=56, b=10),
        showlegend=legend,
        legend=dict(orientation="h", yref="container", y=0.995, yanchor="top", x=0, font=FONT),
        hovermode="x unified",
        font=dict(family=FONT_FAMILY, **FONT),
        hoverlabel=dict(font=FONT, align="left"),
    )
    figure.update_xaxes(
        showspikes=True,
        spikethickness=1,
        spikedash="dot",
        tickfont=TICK,
        title=x_title,
        title_font=FONT,
        **DATE_AXIS,
    )
    figure.update_yaxes(title=y_title, tickfont=TICK, title_font=FONT)
    return figure


def _mark_data_date(figure: go.Figure, data_date) -> None:
    """A dashed vertical line at the status date, with its date above the plot."""
    if data_date is not None:
        figure.add_vline(x=data_date, line=dict(color=NEUTRAL, width=1.5, dash="dash"))
        figure.add_annotation(
            x=data_date,
            y=1,
            yref="paper",
            text=f"Status date {data_date:%Y-%m-%d}",
            showarrow=False,
            xanchor="left",
            yanchor="bottom",
            font=dict(size=12),
        )


def _as_number(value) -> float:
    """A number or a date as a number, to order and space labels along the y axis."""
    return float(pd.Timestamp(value).value) if isinstance(value, pd.Timestamp) else float(value)


def _stacked(places_px: list[float], top_px: float) -> list[float]:
    """Where to write labels so that none covers another nor passes ``top_px``.

    ``places_px``: where their lines end, in px up from the bottom of the plot, the lowest first.
    """
    stacked = []
    floor_px = -math.inf
    for place_px in places_px:
        stacked.append(max(place_px, floor_px))
        floor_px = stacked[-1] + END_LABEL_PX
    ceiling_px = top_px
    for index in reversed(range(len(stacked))):
        stacked[index] = min(stacked[index], ceiling_px)
        ceiling_px = stacked[index] - END_LABEL_PX
    return stacked


def _add_end_labels(figure: go.Figure, ends: list[tuple], lowest, highest, plot_px: int) -> None:
    """End labels for several lines, ``ends`` = (x, y, text) with y numeric or Timestamp.

    Plotly does not move colliding annotations: they are stacked (``_stacked``), those of lines ending on
    the same point too. ``lowest``, ``highest``: the y axis' ends, in y's unit;
    ``plot_px``: the least the plot's height can be, which the browser alone knows; a taller plot sets the
    labels further apart. No colour is given: the text follows the theme's.
    """
    ends = sorted(ends, key=lambda end: _as_number(end[1]))
    bottom, span = _as_number(lowest), _as_number(highest) - _as_number(lowest)
    places_px = [(_as_number(end[1]) - bottom) / span * plot_px for end in ends]
    for (*point, text), place_px, stacked_px in zip(ends, places_px, _stacked(places_px, plot_px), strict=True):
        figure.add_annotation(
            x=point[0],
            y=point[1],
            text=text,
            showarrow=False,
            xanchor="left",
            xshift=6,
            yshift=stacked_px - place_px,
            font=dict(size=12),
        )


def _axis_ends(shown: list, least_edge) -> list:
    """The ends of an axis that shows all of ``shown`` (numbers or dates), with the room Plotly leaves at each."""
    edge = max(0.06 * (max(shown) - min(shown)), least_edge)
    return [min(shown) - edge, max(shown) + edge]


def _fit_dates(figure: go.Figure) -> None:
    """End the x axis just after the last point: Plotly would otherwise bring the end labels inside the plot, and
    leave the lines what remains, 30 px on a phone."""
    dates = []
    for trace in figure.data:
        dates.extend(pd.to_datetime(trace.x))
    if dates:
        figure.update_xaxes(range=_axis_ends(dates, pd.Timedelta(days=1)))


# --- earned value -------------------------------------------------------------------------------


def build_scurve(
    curve: pd.DataFrame,
    series: pd.DataFrame,
    forecast: pd.DataFrame | None,
    data_date=None,
    percent: bool = False,
) -> go.Figure:
    """PV (baseline), EV and AC per update, forecast of hours to completion.

    At ``data_date`` a vertical mark joins that update's PV and EV, labelled SV = EV − PV in
    the chart's unit: green when EV >= PV (ahead), red when behind. PV there is the update's
    own (``series.pv_hr``, as in the KPIs). ``curve`` and ``forecast`` hold the value at each
    instant (``pv_curve``, ``forecast_curve``): the PV curve passes through that mark.

    ``percent``: each update's EV, AC and SV over its own BAC (``series.bac_hr``, as the KPIs'
    ``ev_pct``); the PV and forecast curves over the BAC of the update at ``data_date`` (else the
    last), the update they are drawn for.
    """
    updates = series.dropna(subset=["data_date"])
    at_data_date = updates[updates["data_date"] == data_date] if data_date is not None else updates.iloc[0:0]
    bac_hr = float((at_data_date if len(at_data_date) else updates)["bac_hr"].iloc[-1]) if len(updates) else 0.0
    percent = bool(percent and bac_hr)
    # hours as they are, or as a share of the BAC: of the update drawn for the curves, of its own for each point
    curve_scale = (100 / bac_hr) if percent else 1.0
    update_scale = 100 / updates["bac_hr"].where(updates["bac_hr"] > 0) if percent else 1.0
    unit = "% of BAC" if percent else "labor hours"
    figure = go.Figure()
    figure.add_trace(_series_trace(curve["date"], curve["pv_cum_hr"] * curve_scale, "PV (baseline)", SERIES[0]))
    figure.add_trace(
        _series_trace(
            updates["data_date"],
            updates["ev_hr"] * update_scale,
            "EV (earned)",
            SERIES[1],
            mode="lines+markers",
            marker=dict(size=8),
            customdata=(updates["sv_hr"] * update_scale).to_frame().to_numpy(),
            hovertemplate="%{y:,.1f}  (SV %{customdata[0]:+,.1f})",
        )
    )
    figure.add_trace(
        _series_trace(
            updates["data_date"],
            updates["ac_hr"] * update_scale,
            "AC (actual)",
            SERIES[2],
            mode="lines+markers",
            marker=dict(size=8, symbol="square"),
        )
    )
    if forecast is not None and len(forecast) > 1:
        figure.add_trace(
            go.Scatter(
                x=forecast["date"],
                y=forecast["fc_cum_hr"] * curve_scale,
                mode="lines",
                name="Forecast (AC + remaining)",
                line=dict(color=SERIES[2], width=LINE, dash="dash"),
            )
        )
    _add_scurve_labels(figure, curve, forecast, curve_scale)
    _fit_dates(figure)
    if len(at_data_date):
        # drawn last, over the AC marker and the data-date line it shares x with
        _add_schedule_variance(figure, at_data_date, curve_scale, data_date, percent)
    _mark_data_date(figure, data_date)
    # a hovertemplate would bring back the hover the SV mark turns off (Plotly gives it precedence)
    figure.update_traces(hovertemplate="%{y:,.1f}", selector=_has_plain_hover)
    return _with_house_style(figure, "scurve", SCURVE_PX, unit, right_margin_px=SCURVE_LABELS_PX)


def _add_scurve_labels(figure: go.Figure, curve: pd.DataFrame, forecast: pd.DataFrame | None, scale: float) -> None:
    """Write what the forecast and the PV curve end on: the EAC, and the BAC over the words that say its tasks
    (on one line they are wider than a phone)."""
    ends = []
    if forecast is not None and len(forecast) > 1:
        estimate_at_completion = forecast["fc_cum_hr"].iloc[-1] * scale
        ends.append((forecast["date"].iloc[-1], estimate_at_completion, f"EAC {estimate_at_completion:,.0f}"))
    if len(curve):
        budget_at_completion = curve["pv_cum_hr"].iloc[-1] * scale
        for label in ("baseline tasks of this update", f"BAC {budget_at_completion:,.0f}"):
            ends.append((curve["date"].iloc[-1], budget_at_completion, label))
    _add_end_labels(figure, ends, *_axis_ends([0.0, *(end[1] for end in ends)], 1.0), SCURVE_PLOT_PX)


def _has_plain_hover(trace) -> bool:
    """A trace whose hover is its y value alone: not EV (which adds SV), not a mark with no hover."""
    return trace.name != "EV (earned)" and trace.hoverinfo != "skip"


def _series_trace(x, y, name: str, colour: str, mode: str = "lines", **properties) -> go.Scatter:
    """A solid line in one series colour; ``properties`` are the trace's own (marker, hover)."""
    return go.Scatter(x=x, y=y, mode=mode, name=name, line=dict(color=colour, width=LINE), **properties)


def _add_schedule_variance(
    figure: go.Figure, at_data_date: pd.DataFrame, scale: float, data_date, percent: bool
) -> None:
    """A vertical mark from PV to EV at the data date, labelled SV = EV − PV: green when EV >= PV
    (ahead), red when behind. ``scale``: the update's values in the chart's unit."""
    planned, earned, variance = (float(at_data_date[column].iloc[-1]) * scale for column in ("pv_hr", "ev_hr", "sv_hr"))
    colour = STATUS["good"] if variance >= 0 else STATUS["critical"]
    figure.add_trace(
        go.Scatter(
            x=[data_date, data_date],
            y=[planned, earned],
            mode="lines+markers",
            name="SV (EV − PV)",
            line=dict(color=colour, width=3),
            marker=dict(symbol="line-ew-open", size=12, color=colour),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    # above the mark's top end, left of the data date: clear of the curves, which rise to the right
    figure.add_annotation(
        x=data_date,
        y=max(planned, earned),
        text=f"SV {variance:+,.1f} % of BAC" if percent else f"SV {variance:+,.0f} h",
        showarrow=False,
        xanchor="right",
        yanchor="bottom",
        xshift=-6,
        yshift=4,
    )


def _short_name(name: str, names: Iterable[str]) -> str:
    """``name`` without what it says in brackets, which the legend says; whole when another of ``names`` would
    then read the same."""
    short_names = [other.split(" (")[0] for other in names]
    short_name = name.split(" (")[0]
    return short_name if short_names.count(short_name) == 1 else name


def build_index_trend(
    series: pd.DataFrame, columns: dict[str, str], new_baselines: Sequence[pd.Timestamp] = ()
) -> go.Figure:
    """Performance indices per update on one ratio axis, 1.0 and the alert threshold marked.

    ``new_baselines``: the status dates of the updates read on another plan than the one before, each marked,
    as the line on its left and on its right are not one trend.
    """
    figure = go.Figure()
    ends = []
    for i, (column, name) in enumerate(columns.items()):
        updates = series.dropna(subset=[column])
        digits = 3 if column in ("spi", "spi_cost") else 2  # SPI: 1.002 ahead of plan would read 1.00
        figure.add_trace(
            go.Scatter(
                x=updates["data_date"],
                y=updates[column],
                mode="lines+markers",
                name=name,
                line=dict(color=SERIES[i], width=LINE),
                marker=dict(size=8),
                hovertemplate=f"%{{y:.{digits}f}}",
            )
        )
        if len(updates):
            last_index = float(updates[column].iloc[-1])
            label = f"{_short_name(name, columns.values())} {last_index:.{digits}f}"
            ends.append((updates["data_date"].iloc[-1], last_index, label))
    drawn = [column for column in columns if series[column].notna().any()]
    highest = max((float(series[column].max()) for column in drawn), default=1.0)
    lowest = min((float(series[column].min()) for column in drawn), default=0.0)
    # the two marks are always in sight
    _add_end_labels(figure, ends, *_axis_ends([lowest, highest, INDEX_ALERT, 1.0], 0.0), INDEX_PLOT_PX)
    _fit_dates(figure)
    figure.add_hline(y=1.0, line=dict(color=NEUTRAL, width=1))
    figure.add_hline(y=INDEX_ALERT, line=dict(color=STATUS["critical"], width=1, dash="dot"))
    for date in new_baselines:
        figure.add_vline(x=date, line=dict(color=NEUTRAL, width=1, dash="dash"))
        figure.add_annotation(x=date, y=1, yref="paper", text="New baseline", showarrow=False, xanchor="left", xshift=4)
    return _with_house_style(figure, "index_trend", INDEX_TREND_PX, "index", right_margin_px=INDEX_LABELS_PX)


# --- milestones ---------------------------------------------------------------------------------


def build_mta(
    trend: pd.DataFrame,
    total_shift_wd: dict[str, float],
    last_shift_wd: dict[str, float] | None = None,
    order: list[str] | None = None,
    bounds: tuple[pd.Timestamp | None, pd.Timestamp | None] = (None, None),
) -> go.Figure:
    """Milestone trend analysis: forecast date (y) per reporting date (x), diagonal = today.

    Both axes run over the same dates, so the reporting line (forecast = data date) is the
    diagonal from corner to corner; below it is the past. The span is ``bounds`` (project start,
    project finish), widened to any update or forecast outside it so no point is cut; a
    missing bound comes from the points.

    Each line keeps its own series colour so milestones stay distinguishable: the colour of
    its position in ``order`` (the user's pick order, so the picker's tags can match), else
    of its position in ``trend``. The drift since the first update (``total_shift_wd``, working
    days, ``milestone_slips.slip_wd``: negative = later) marks the last point and the end label:
    red later, green earlier, line colour unchanged; grey when the date did not move in the last
    update (``last_shift_wd`` is 0), the point staying bigger as the end of a drifting line. The
    label adds the move in the last update
    (``last_shift_wd``, ``milestone_slips.last_week_wd``): a milestone back 7 wd after a jump of
    25 still drifts 18 wd later, and reads red.
    Lines with the same dates hide each other: the unified hover lists every line at a
    reporting date, and each keeps its end label.
    """
    figure = go.Figure()
    first_date, last_date = _mta_axis_span(trend, bounds)
    figure.add_trace(
        go.Scatter(
            x=[first_date, last_date, last_date],
            y=[first_date, last_date, first_date],
            mode="lines",  # Plotly draws a marker at each corner otherwise
            fill="toself",
            fillcolor="rgba(123, 135, 148, 0.12)",  # NEUTRAL, faint: the past, below the reporting line
            line=dict(width=0),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    figure.add_trace(
        go.Scatter(
            x=[first_date, last_date],
            y=[first_date, last_date],
            mode="lines",
            name="Reporting line (forecast = status date)",
            line=dict(color=NEUTRAL, width=3),
            hoverinfo="skip",
        )
    )
    ends = []
    order = order or list(dict.fromkeys(trend["task_code"]))
    for code, rows in trend.groupby("task_code", sort=False):
        if rows["forecast"].isna().all():
            continue
        line_colour = SERIES[order.index(code) % len(SERIES)]
        drift_wd = total_shift_wd.get(code, 0.0)
        last_wd = (last_shift_wd or {}).get(code)
        move_colour = _mta_move_colour(drift_wd, last_wd)
        drawn = rows.loc[: rows["forecast"].last_valid_index()]  # blank forecast = hidden update: the line breaks
        figure.add_trace(_mta_trace(code, drawn, line_colour, move_colour))
        label = _mta_end_label(_plotly_text(code), drift_wd, last_wd, move_colour)
        ends.append((drawn["data_date"].iloc[-1], drawn["forecast"].iloc[-1], label))
    _add_end_labels(figure, ends, first_date, last_date, MTA_PLOT_PX)
    figure = _with_house_style(
        figure, "mta", MTA_PX, "Forecast date", x_title="Reporting date (status date)", right_margin_px=MTA_LABELS_PX
    )
    # same range on both axes: the reporting line joins the corners; no 1:1 scale, the plot
    # takes the page's width instead of a square in a third of it
    axis_range = [first_date, last_date]
    figure.update_xaxes(range=axis_range)
    figure.update_yaxes(range=axis_range, **DATE_AXIS)
    return figure


def _mta_move_colour(drift_wd: float, last_wd: float | None) -> str | None:
    """The colour of a milestone's last point and arrow: none when the date never drifted; grey
    when it drifted but did not move in the last update; else red when later than at the first
    update, green when earlier. A missing last move (milestone deleted) is not "did not move"."""
    if not drift_wd:
        return None
    if last_wd is not None and not pd.isna(last_wd) and last_wd == 0:
        return NEUTRAL
    return STATUS["critical"] if drift_wd < 0 else STATUS["good"]


def _mta_trace(code: str, drawn: pd.DataFrame, line_colour: str, move_colour: str | None) -> go.Scatter:
    """The line of one milestone: its forecast at each update, the last point in ``move_colour``
    (and bigger) when the date drifted since the first update."""
    earlier_points = len(drawn) - 1
    return go.Scatter(
        x=drawn["data_date"],
        y=drawn["forecast"].astype(object).where(drawn["forecast"].notna(), None),
        mode="lines+markers",
        name=_plotly_text(f"{code} {drawn['task_name'].iloc[-1]}"),
        line=dict(color=line_colour, width=LINE),
        marker=dict(
            # the last point bigger when it drifted: red / orange series stay apart
            size=[9] * earlier_points + [13 if move_colour else 9],
            symbol=["diamond" if is_complete else "circle" for is_complete in drawn["is_complete"].to_numpy()],
            color=[line_colour] * earlier_points + [move_colour or line_colour],
        ),
        meta=_plotly_text(code),
        hovertemplate="%{meta}: %{y|%Y-%m-%d}<extra></extra>",
        cliponaxis=False,  # the first update's points sit on the left edge: drawn whole
    )


def _mta_axis_span(
    trend: pd.DataFrame, bounds: tuple[pd.Timestamp | None, pd.Timestamp | None]
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """First and last date of both axes: every update and forecast drawn, widened to the
    project's start and finish (``bounds``) when they are known."""
    dates = pd.concat([trend["data_date"], trend["forecast"]]).dropna()
    project_start, project_finish = bounds
    first_date = min(dates.min(), project_start) if project_start is not None else dates.min()
    last_date = max(dates.max(), project_finish) if project_finish is not None else dates.max()
    if last_date <= first_date:  # one date only: a day either side so the axes have a span
        return first_date - pd.Timedelta(days=1), last_date + pd.Timedelta(days=1)
    return first_date, last_date


def _mta_end_label(code: str, drift_wd: float, last_wd: float | None, move_colour: str | None) -> str:
    """The milestone's code, its drift since the first update and its last move in working days,
    behind an arrow when it drifted: up for later, down for earlier. The arrow carries the colour
    (a mark, 3:1 on both themes); the text keeps the theme's."""
    if not drift_wd:
        return code
    label = f"{code} ({drift_wd:+.1f} wd"
    label += ")" if last_wd is None or pd.isna(last_wd) else f" · last {last_wd:+.1f})"
    if not move_colour:
        return label
    return f'<span style="color:{move_colour}">{"▲" if drift_wd < 0 else "▼"}</span> {label}'


# --- one activity / project finish across updates ------------------------------------------------


def _line(history: pd.DataFrame, column: str, name: str, colour: str, **options) -> go.Scatter:
    return go.Scatter(
        x=history["data_date"],
        y=history[column],
        name=name,
        mode="lines+markers",
        line=dict(color=colour, width=LINE),
        marker=dict(size=8),
        **options,
    )


def build_activity_dates(history: pd.DataFrame) -> go.Figure:
    """Forecast start and finish of one activity in every update."""
    figure = go.Figure([_line(history, "start", "Start", SERIES[0]), _line(history, "finish", "Finish", SERIES[1])])
    figure = _with_house_style(figure, "activity_dates", 380, "Forecast date")
    figure.update_yaxes(**DATE_AXIS)
    low, high = history[["start", "finish"]].min().min(), history[["start", "finish"]].max().max()
    # dates that never move (a reached milestone): Plotly would zoom the axis down to milliseconds
    _widen_dates(figure.update_yaxes, low, high)
    return figure


def _widen_dates(update_axis, low, high) -> None:
    """A date axis of less than MIN_DATE_SPAN (one update, a date that never moves) gets DATE_PAD
    each side: zoomed to the hour, Plotly would repeat the same day label on every tick."""
    if pd.notna(low) and pd.notna(high) and high - low < MIN_DATE_SPAN:
        update_axis(range=[low - DATE_PAD, high + DATE_PAD])


# How each kind of line of the float chart is drawn: the task, then the neighbours picked (the roles of
# analysis.updates.activity_trail.logic_by_update, written here as text: viz does not import that module).
LOGIC_DASH = {"task": "solid", "predecessor": "dot", "successor": "dash"}
LOGIC_ROLE = {"task": "task", "predecessor": "pred", "successor": "succ"}
NOT_DRIVING_OPACITY = 0.35  # a point whose link does not drive, still readable on both themes
NEIGHBOUR_HEADINGS = [("predecessor", "Predecessors"), ("successor", "Successors")]


def build_activity_float(logic: pd.DataFrame, shown: Sequence[str] = ()) -> go.Figure:
    """Total float of one activity in every update, zero marked as critical.

    ``logic``: rows of ``activity_trail.logic_by_update``. The hover of each point of the task lists that
    update's predecessors and successors (link, driving, total float, constraints). ``shown``: Activity
    IDs of neighbours drawn as lines too, in the updates whose relationships link them; a faded point:
    the link does not drive there; a diamond: the activity carries a constraint.
    """
    figure = go.Figure()
    task = logic[logic["role"] == "task"].sort_values("data_date")
    figure.add_trace(_logic_line(task, "task", SERIES[0], _neighbour_summaries(logic, task["data_date"])))
    neighbours = logic[(logic["role"] != "task") & logic["task_code"].isin(shown)]
    for number, (role, code) in enumerate(neighbours[["role", "task_code"]].drop_duplicates().itertuples(index=False)):
        rows = neighbours[(neighbours["role"] == role) & (neighbours["task_code"] == code)].sort_values("data_date")
        figure.add_trace(_logic_line(rows, role, SERIES[(number + 1) % len(SERIES)]))
    figure.add_hline(
        y=0,
        line=dict(color=STATUS["critical"], width=1, dash="dot"),
        annotation_text="critical",
        annotation_position="bottom left",
    )
    figure = _with_house_style(figure, "activity_float", 380, "Working days", legend=bool(len(neighbours)))
    # hovermode stays "x unified" (house style): one box per status date lists every line drawn there
    return figure


def build_activity_history(history: pd.DataFrame, logic: pd.DataFrame, shown: Sequence[str] = ()) -> go.Figure:
    """Forecast start and finish (above) and total float (below) of one activity, on one status date axis.

    The lines of ``build_activity_dates`` and ``build_activity_float`` drawn as two stacked plots that share
    their x axis, so hovering a status date on either opens one box with both plots' values at that date
    (Plotly ``hoversubplots="axis"`` with the unified hover).
    """
    dates = build_activity_dates(history)
    floats = build_activity_float(logic, shown)
    figure = go.Figure()
    for trace in dates.data:
        figure.add_trace(trace.update(yaxis="y"))
    # the float lines take the colours after the dates' two, so no colour means two things in the hover
    for number, trace in enumerate(floats.data):
        colour = SERIES[(number + len(dates.data)) % len(SERIES)]
        figure.add_trace(trace.update(yaxis="y2", line_color=colour, marker_color=colour))
    figure = _with_house_style(figure, "activity_history", 640, legend=True)
    figure.update_layout(
        hovermode="x unified",
        hoversubplots="axis",
        xaxis=dict(anchor="y2"),
        yaxis=dict(domain=[0.56, 1], title=dict(text="Forecast date", font=FONT), range=dates.layout.yaxis.range),
        yaxis2=dict(domain=[0, 0.44], title=dict(text="Working days", font=FONT), tickfont=TICK),
    )
    figure.update_layout(yaxis=DATE_AXIS)
    figure.add_shape(
        type="line", xref="paper", x0=0, x1=1, yref="y2", y0=0, y1=0,
        line=dict(color=STATUS["critical"], width=1, dash="dot"),
    )  # fmt: skip
    figure.add_annotation(
        xref="paper", x=0, yref="y2", y=0, text="critical", showarrow=False, xanchor="left", yanchor="top"
    )
    return figure


def _plotly_text(value: object) -> str:
    """Text from a file for a Plotly label or hover, which read HTML: shown as written."""
    return html.escape(str(value), quote=False)


def _logic_line(rows: pd.DataFrame, role: str, colour: str, notes: Sequence[str] | None = None) -> go.Scatter:
    """One activity's total float across the updates; ``notes``: a hover line per point, after the float."""
    if rows.empty:
        return go.Scatter(x=[], y=[], name=LOGIC_ROLE[role], line=dict(color=colour))
    code = _plotly_text(rows["task_code"].iloc[0])
    role_text = _role_text(role, int(rows["level"].min()))
    constraints = [
        _constraints_text(first, second) for first, second in zip(rows["primary"], rows["secondary"], strict=True)
    ]
    link = [
        _plotly_text(link_text(kind, driving))
        for kind, driving in zip(rows["link_type"], rows["driving_link"], strict=True)
    ]
    notes = [""] * len(rows) if notes is None else list(notes)
    return go.Scatter(
        x=rows["data_date"],
        y=rows["total_float_d"],
        name=f"{code} · {role_text}",
        mode="lines+markers",
        line=dict(color=colour, width=LINE * 2 if role == "task" else LINE, dash=LOGIC_DASH[role]),
        marker=_logic_markers(constraints, rows["driving_link"]),
        customdata=np.stack([link, [_hover_line(text) for text in constraints], notes], axis=-1),
        meta=code,  # through %{meta}: written into the template, an ID holding %{y} would name a field
        hovertemplate=f"<b>%{{meta}}</b> · {role_text} %{{customdata[0]}}: TF %{{y}} wd"
        "%{customdata[1]}%{customdata[2]}<extra></extra>",
    )


def _role_text(role: str, level: int) -> str:
    """The role as a line is named: "pred", or "pred 2" for a predecessor's predecessor."""
    return LOGIC_ROLE[role] + (f" {level}" if level > 1 else "")


def _logic_markers(constraints: list[str], driving: pd.Series) -> dict:
    """A diamond where the activity carries a constraint; faded where its link does not drive."""
    return dict(
        size=9,
        symbol=["diamond" if text else "circle" for text in constraints],
        opacity=[NOT_DRIVING_OPACITY if flag is False else 1.0 for flag in driving],
    )


def _hover_line(text: str) -> str:
    """``text`` escaped on a hover line of its own; nothing for an empty text."""
    return f"<br>{html.escape(text)}" if text else ""


def _neighbour_summaries(logic: pd.DataFrame, dates: pd.Series) -> list[str]:
    """For each status date of ``dates``: the update's predecessors, then its successors, under a heading
    each, one hover line per activity with its total float in working days."""
    summaries = []
    for date in dates:
        rows = logic[logic["data_date"] == date]
        blocks = [_role_block(rows, role, heading) for role, heading in NEIGHBOUR_HEADINGS]
        summaries.append("".join(blocks))
    return summaries


def _role_block(rows: pd.DataFrame, role: str, heading: str) -> str:
    """One heading of the hover ("Predecessors") and its activities, "none" without one."""
    lines = [_neighbour_line(row) for row in rows[rows["role"] == role].itertuples()]
    return f"<br><br><b>{heading}</b><br>" + ("<br>".join(lines) if lines else "none")


def _neighbour_line(row) -> str:
    """One neighbour as a hover line, escaped: C3010 FS driving · TF 20.0 wd · its constraints."""
    float_text = "–" if pd.isna(row.total_float_d) else f"{row.total_float_d:.1f} wd"
    away = f" (level {row.level})" if row.level > 1 else ""  # a neighbour's neighbour and further
    parts = [f"{row.task_code}{away} {link_text(row.link_type, row.driving_link)}".strip(), f"TF {float_text}"]
    constraints = _constraints_text(row.primary, row.secondary)
    if constraints:
        parts.append(constraints)
    return html.escape(" · ".join(parts))


def link_text(link_type, driving) -> str:
    """The link as one update holds it ("FS driving", "SS"); "" on the task's own row."""
    if not isinstance(link_type, str):
        return ""
    return f"{link_type} driving" if driving is True else link_type


def _constraints_text(primary, secondary) -> str:
    """The constraints of one activity in one update, "" without one."""
    return " / ".join(text for text in (primary, secondary) if isinstance(text, str))


def build_finish_trend(summary: pd.DataFrame) -> go.Figure:
    """Forecast project finish per weekly update: the single most-watched planning trend."""
    colour = SERIES[0]
    updates = summary.dropna(subset=["data_date", "forecast_finish"])
    shift_texts = updates["finish_shift_wd"].map(format_shift)
    figure = go.Figure(
        go.Scatter(
            x=updates["data_date"],
            y=updates["forecast_finish"],
            mode="lines+markers",
            line=dict(color=colour, width=LINE),
            marker=dict(size=8, color=colour),
            customdata=np.stack([updates["source"].map(_plotly_text), shift_texts], axis=-1) if len(updates) else None,
            hovertemplate="Update %{x|%Y-%m-%d}<br>Forecast finish %{y|%Y-%m-%d}%{customdata[1]}"
            "<br>%{customdata[0]}<extra></extra>",
        )
    )
    figure = _with_house_style(figure, "finish_trend", 380, "Forecast finish")
    figure.update_yaxes(**DATE_AXIS)
    figure.update_layout(hovermode="closest", margin_t=20)
    if len(updates):  # one update: both axes would zoom on a point
        _widen_dates(figure.update_xaxes, updates["data_date"].min(), updates["data_date"].max())
        _widen_dates(figure.update_yaxes, updates["forecast_finish"].min(), updates["forecast_finish"].max())
    return figure


def format_shift(shift_wd: float) -> str:
    """A move in working days as it follows a date or a code: " (+2.5 wd)"; nothing when unknown.

    Written as ui.SHIFT_WD_FORMAT writes it: viz does not import app.
    """
    return "" if pd.isna(shift_wd) else f" ({shift_wd:+.1f} wd)"


# --- PPC ---------------------------------------------------------------------------------------


def _ppc_text(percents, kept, committed) -> list[str]:
    """One text per week: "63% (5/8)", the commitments kept over those made; "no commitment" for a
    week with none."""
    return [
        f"{percent:.0f}% ({kept_count}/{committed_count})" if pd.notna(percent) else "no commitment"
        for percent, kept_count, committed_count in zip(percents, kept, committed, strict=True)
    ]


def _with_note(texts: list[str], notes: pd.Series) -> list[str]:
    """Each text followed, on a new line, by the note of its week when it has one."""
    return [text if not isinstance(note, str) else f"{text}<br>{note}" for text, note in zip(texts, notes, strict=True)]


def build_ppc(ppc: pd.DataFrame, target: float = PPC_TARGET) -> go.Figure:
    """Three lines: PPC Finish (finishes kept / committed, Last Planner), PPC Start and PPC W/W-1
    (starts and finishes together). The hover of a week gives the three with their counts: equal
    values draw one line over another.

    A week with a ``note`` (`ppc_series`: more than a week since the previous update, or
    Activity IDs changed since it) has open markers and the note at the end of its hover.
    A week with nothing committed has no point, a gap in the line (a point at 0 would read as
    0 % kept); its hover says "no commitment"."""
    weeks = ppc.copy()
    weeks["label"] = weeks["data_date"].dt.strftime(DAY)
    has_note = [isinstance(note, str) for note in weeks["note"]]
    figure = go.Figure()
    for column, kept, committed, name, colour in (
        ("ppc_finish", "finishes_kept", "finishes_committed", "PPC Finish", SERIES[0]),
        ("ppc_start", "starts_kept", "starts_committed", "PPC Start", SERIES[2]),
        ("ppc_week", "kept", "committed", "PPC W/W−1", SERIES[1]),
    ):
        texts = _ppc_text(weeks[column], weeks[kept], weeks[committed])
        figure.add_trace(
            go.Scatter(
                x=weeks["label"],
                y=weeks[column],
                mode="lines+markers",
                name=name,
                line=dict(color=colour, width=2),
                marker=dict(
                    symbol=["circle-open" if noted else "circle" for noted in has_note],
                    size=[11 if noted else 7 for noted in has_note],  # an open marker reads smaller
                    line=dict(width=2, color=colour),
                ),
                connectgaps=False,
                cliponaxis=False,  # a point at 0 % is drawn whole, not cut by the axis
                # the week's hover lists the three lines: the note once, under the last
                customdata=_with_note(texts, weeks["note"]) if column == "ppc_week" else texts,
                hovertemplate=name + " %{customdata}<extra></extra>",
            )
        )
    critical = STATUS["critical"]
    figure.add_hline(y=target, line=dict(color=critical, width=1, dash="dot"))
    # top right of the plot, above its dotted line: the right margin is only PLAIN_MARGIN_PX
    figure.add_annotation(
        x=1,
        xref="paper",
        y=target,
        text=f"target {target:g}%",
        showarrow=False,
        xanchor="right",
        yanchor="bottom",
        xshift=-6,
        font=dict(size=12),  # the theme's text colour; the dotted line beside it is red
    )
    figure = _with_house_style(figure, "ppc", 400, "PPC (%)", x_title="Week ending (status date)")
    figure.update_yaxes(range=[0, 105])
    figure.update_xaxes(showspikes=False, type="category")
    return figure


# --- metric history (schedule health) -----------------------------------------------------------


def build_metric_trend(
    history: pd.DataFrame, name: str, threshold: float | None, threshold_label: str, unit: str
) -> go.Figure:
    """One check of a standard in every update: its value, with what it found over what it
    checked in the hover, and its target as a dotted line."""
    figure = go.Figure(
        go.Scatter(
            x=history["data_date"],
            y=history["actual"],
            mode="lines+markers",
            name=name,
            line=dict(color=SERIES[0], width=LINE),
            marker=dict(size=8),
            customdata=history[["found", "total"]].astype("float").to_numpy(),
            hovertemplate="%{x|%Y-%m-%d}: %{y:.2f} (%{customdata[0]:.0f} / %{customdata[1]:.0f})<extra></extra>",
        )
    )
    if threshold is not None and unit != "pass/fail":
        figure.add_hline(
            y=threshold,
            line=dict(color=STATUS["critical"], width=1, dash="dot"),
            annotation_text=f"target {threshold_label}",
            annotation_position="top left",
        )
    figure = _with_house_style(figure, "metric_trend", 360, unit)
    figure.update_layout(hovermode="closest")
    return figure


def build_half_step(steps: pd.DataFrame) -> go.Figure:
    """Shift of the project finish at each step of a half-step reading (analysis/updates/forensics.py).

    One bar per step after the as-scheduled row: working days lost (negative, critical colour) or
    gained (positive, good colour), the finish once the step is applied in the hover.
    """
    stepped = steps.iloc[1:]
    colours = [STATUS["critical"] if shift < 0 else STATUS["good"] for shift in stepped["shift_wd"].fillna(0)]
    finishes = stepped["finish"].map(lambda stamp: "–" if pd.isna(stamp) else stamp.strftime(DAY))
    figure = go.Figure(
        go.Bar(
            x=stepped["step"],
            y=stepped["shift_wd"],
            marker_color=colours,
            text=stepped["shift_wd"].map(format_shift),
            textposition="outside",
            customdata=np.stack([finishes, stepped["changes"]], axis=-1) if len(stepped) else None,
            hovertemplate="%{x}<br>Finish once applied %{customdata[0]}<br>%{customdata[1]} change(s)<extra></extra>",
        )
    )
    figure = _with_house_style(figure, "half_step", 320, "Finish shift (wd)", x_title="")
    figure.add_hline(y=0, line_color=NEUTRAL, line_width=1)
    figure.update_layout(margin_t=30)
    return figure


def build_slip_trend(series: pd.DataFrame) -> go.Figure:
    """Finish shown and finish before replanning per update (analysis/updates/forensics.py ``half_step_series``).

    Two lines, as ``build_activity_dates`` draws an activity's: the recalculated finish of each update,
    and where the previous update's plan lands with that update's progress alone. A gap between them,
    week after week, is the delay the replanning absorbs.
    """
    rows = series.dropna(subset=["finish"])
    figure = go.Figure(
        [
            _line(rows, "finish_before_replanning", "Finish before replanning", SERIES[1]),
            _line(rows, "finish", "Finish shown", SERIES[0]),
        ]
    )
    figure = _with_house_style(figure, "slip_trend", 380, "Finish")
    figure.update_yaxes(**DATE_AXIS)
    finishes = rows[["finish", "finish_before_replanning"]]
    _widen_dates(figure.update_yaxes, finishes.min().min(), finishes.max().max())
    return figure


# --- completion rate ------------------------------------------------------------------------------

# The lines of analysis/against_baseline/completion_rate/past_promises.py, in the order drawn: the finishes made come
# last, on top.
# Each differs from the others by its dash or its width, not by its colour alone (WCAG 2.2, 1.4.1). The past forecasts
# are faint on purpose, under 3:1: the table below the chart holds their figures (WCAG 2.2, Understanding 1.4.11).
PROMISE_LINES = {
    "Baseline": dict(line=dict(color=NEUTRAL, width=LINE, dash="dot")),
    "Forecast by a past update": dict(line=dict(color=SERIES[1], width=LINE), opacity=0.6),
    "Forecast by this update": dict(line=dict(color=SERIES[0], width=3, dash="dash")),
    "Finished": dict(line=dict(color=SERIES[0], width=3)),
}


def build_finishes_promised(curves: pd.DataFrame, data_date) -> go.Figure:
    """Cumulative finishes made, and those each update forecast in its next weeks (``past_promises.promise_curves``).

    Drawn in steps: a count holds until the next finish, so that a forecast leaves the line of the finishes on it.
    """
    figure = go.Figure()
    for line, look in PROMISE_LINES.items():
        updates = curves[curves["line"] == line].groupby("update", sort=False)
        for i, (update, points) in enumerate(updates):
            figure.add_trace(_promise_trace(line, update, points, look, showlegend=i == 0))
    _mark_data_date(figure, data_date)
    figure = _with_house_style(figure, "pace_promises", 420, "Finishes, cumulative", x_title="Date")
    # one line at a time: the past forecasts have their points on other days
    figure.update_layout(hovermode="closest", legend_traceorder="reversed")
    figure.update_yaxes(rangemode="tozero")
    return figure


def _promise_trace(line: str, update: str, points: pd.DataFrame, look: dict, showlegend: bool) -> go.Scatter:
    """One line of ``PROMISE_LINES``; the lines of one name share the entry of the first in the legend."""
    trace = go.Scatter(
        x=points["date"],
        y=points["finishes"],
        mode="lines",
        name=line,
        legendgroup=line,
        showlegend=showlegend,
        hovertemplate=f"{line}<br>Update {_plotly_text(update)}<br>%{{x|{DAY}}}: %{{y}} finishes<extra></extra>",
        **look,
    )
    return trace.update(line_shape="hv")
