"""The S-curve: what was planned (PV), earned (EV) and spent (AC), and where the hours end.

Worked example: at the status date PV is 1,000 h, EV 900 h and the BAC 4,000 h. A vertical mark joins the
PV and EV points, labelled "SV -100 h" and red (behind). As a share of the BAC the same points read 25 %
and 22.5 %, and the label "SV -2.5 % of BAC".

Read ``build_scurve``, then the steps in the order it calls them.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

from .end_labels import add_end_labels, axis_ends, fit_dates
from .style import LINE, NEUTRAL, SERIES, STATUS, with_house_style

SCURVE_PX = 500  # height of the chart
SCURVE_LABELS_PX = 160  # right margin holding the labels at the end of the lines
SCURVE_PLOT_PX = 300  # the least its plot can be: on a phone, the legend above


@dataclass(frozen=True)
class _Unit:
    """The unit the S-curve is drawn in, hours or % of BAC, and what turns hours into it."""

    curve_scale: float  # for the PV and forecast curves: of the update they are drawn for
    update_scale: object  # for EV, AC and SV: one number, or each update's own (a Series)
    title: str
    is_percent: bool


def build_scurve(
    curve: pd.DataFrame,
    series: pd.DataFrame,
    forecast: pd.DataFrame | None,
    data_date=None,
    percent: bool = False,
) -> go.Figure:
    """Draw PV (baseline), EV and AC per update, the forecast, and SV marked at ``data_date``.

    ``curve`` and ``forecast`` hold the value at each instant (``pv_curve``, ``forecast_curve``): the PV curve
    passes through the SV mark, whose PV is the update's own (``series.pv_hr``, as in the KPIs).
    ``percent``: each hour as a share of a BAC, which one is said by ``_unit``.
    """
    updates = series.dropna(subset=["data_date"])
    marked = _updates_at(updates, data_date)
    unit = _unit(updates, marked, percent)
    figure = go.Figure()
    figure.add_trace(_pv_trace(curve, unit))
    figure.add_trace(_ev_trace(updates, unit))
    figure.add_trace(_ac_trace(updates, unit))
    if _has_forecast(forecast):
        figure.add_trace(_forecast_trace(forecast, unit))
    _add_scurve_labels(figure, curve, forecast, unit.curve_scale)
    fit_dates(figure)
    if len(marked):
        # drawn last, over the AC marker and the data-date line it shares x with
        _add_schedule_variance(figure, marked, unit, data_date)
    _mark_data_date(figure, data_date)
    # a hovertemplate would bring back the hover the SV mark turns off (Plotly gives it precedence)
    figure.update_traces(hovertemplate="%{y:,.1f}", selector=_has_plain_hover)
    return with_house_style(figure, "scurve", SCURVE_PX, unit.title, right_margin_px=SCURVE_LABELS_PX)


def _updates_at(updates: pd.DataFrame, data_date) -> pd.DataFrame:
    """Return the updates whose status date is ``data_date``; none without one."""
    if data_date is None:
        return updates.iloc[0:0]
    return updates[updates["data_date"] == data_date]


def _unit(updates: pd.DataFrame, marked: pd.DataFrame, percent: bool) -> _Unit:
    """Return hours as they are, or as a share of the BAC when asked and the update drawn has one.

    The curves are over the BAC of the update at the status date (else the last): they are drawn for it.
    Each update's points are over its own BAC, as the KPIs' ``ev_pct``.
    """
    bac_hr = 0.0
    if len(updates):
        drawn = marked if len(marked) else updates
        bac_hr = float(drawn["bac_hr"].iloc[-1])
    if not (percent and bac_hr):
        return _Unit(1.0, 1.0, "labor hours", False)
    own_scale = 100 / updates["bac_hr"].where(updates["bac_hr"] > 0)
    return _Unit(100 / bac_hr, own_scale, "% of BAC", True)


def _pv_trace(curve: pd.DataFrame, unit: _Unit) -> go.Scatter:
    """Return the planned value curve of the baseline."""
    return _series_trace(curve["date"], curve["pv_cum_hr"] * unit.curve_scale, "PV (baseline)", SERIES[0])


def _ev_trace(updates: pd.DataFrame, unit: _Unit) -> go.Scatter:
    """Return the earned value of each update, its schedule variance in the hover."""
    variance = updates["sv_hr"] * unit.update_scale
    return _series_trace(
        updates["data_date"],
        updates["ev_hr"] * unit.update_scale,
        "EV (earned)",
        SERIES[1],
        mode="lines+markers",
        marker=dict(size=8),
        customdata=variance.to_frame().to_numpy(),
        hovertemplate="%{y:,.1f}  (SV %{customdata[0]:+,.1f})",
    )


def _ac_trace(updates: pd.DataFrame, unit: _Unit) -> go.Scatter:
    """Return the actual hours of each update."""
    return _series_trace(
        updates["data_date"],
        updates["ac_hr"] * unit.update_scale,
        "AC (actual)",
        SERIES[2],
        mode="lines+markers",
        marker=dict(size=8, symbol="square"),
    )


def _series_trace(dates, hours, name: str, colour: str, mode: str = "lines", **properties) -> go.Scatter:
    """Return a solid line in one series colour; ``properties`` are the trace's own (marker, hover)."""
    return go.Scatter(x=dates, y=hours, mode=mode, name=name, line=dict(color=colour, width=LINE), **properties)


def _has_forecast(forecast: pd.DataFrame | None) -> bool:
    """Say whether there is a curve to completion: two points at least."""
    return forecast is not None and len(forecast) > 1


def _forecast_trace(forecast: pd.DataFrame, unit: _Unit) -> go.Scatter:
    """Return the actual hours plus the remaining ones, dashed in the colour of AC."""
    return go.Scatter(
        x=forecast["date"],
        y=forecast["fc_cum_hr"] * unit.curve_scale,
        mode="lines",
        name="Forecast (AC + remaining)",
        line=dict(color=SERIES[2], width=LINE, dash="dash"),
    )


def _add_scurve_labels(figure: go.Figure, curve: pd.DataFrame, forecast: pd.DataFrame | None, scale: float) -> None:
    """Write what the forecast and the PV curve end on: the EAC and the BAC.

    The BAC stands over the words that say its tasks: on one line they are wider than a phone.
    """
    ends = []
    if _has_forecast(forecast):
        estimate_at_completion = forecast["fc_cum_hr"].iloc[-1] * scale
        ends.append((forecast["date"].iloc[-1], estimate_at_completion, f"EAC {estimate_at_completion:,.0f}"))
    if len(curve):
        budget_at_completion = curve["pv_cum_hr"].iloc[-1] * scale
        for label in ("baseline tasks of this update", f"BAC {budget_at_completion:,.0f}"):
            ends.append((curve["date"].iloc[-1], budget_at_completion, label))
    values = [0.0, *(value for _, value, _ in ends)]
    lowest, highest = axis_ends(values, 1.0)
    add_end_labels(figure, ends, lowest, highest, SCURVE_PLOT_PX)


def _add_schedule_variance(figure: go.Figure, marked: pd.DataFrame, unit: _Unit, data_date) -> None:
    """Mark SV = EV − PV at the data date by a vertical segment from PV to EV.

    Green when EV >= PV (ahead), red when behind.
    """
    planned = float(marked["pv_hr"].iloc[-1]) * unit.curve_scale
    earned = float(marked["ev_hr"].iloc[-1]) * unit.curve_scale
    variance = float(marked["sv_hr"].iloc[-1]) * unit.curve_scale
    colour = STATUS["good"] if variance >= 0 else STATUS["critical"]
    figure.add_trace(_variance_mark(planned, earned, colour, data_date))
    text = f"SV {variance:+,.1f} % of BAC" if unit.is_percent else f"SV {variance:+,.0f} h"
    # above the mark's top end, left of the data date: clear of the curves, which rise to the right
    figure.add_annotation(
        x=data_date,
        y=max(planned, earned),
        text=text,
        showarrow=False,
        xanchor="right",
        yanchor="bottom",
        xshift=-6,
        yshift=4,
    )


def _variance_mark(planned: float, earned: float, colour: str, data_date) -> go.Scatter:
    """Return the vertical segment, capped at both ends, without a hover or a legend entry."""
    return go.Scatter(
        x=[data_date, data_date],
        y=[planned, earned],
        mode="lines+markers",
        name="SV (EV − PV)",
        line=dict(color=colour, width=3),
        marker=dict(symbol="line-ew-open", size=12, color=colour),
        showlegend=False,
        hoverinfo="skip",
    )


def _mark_data_date(figure: go.Figure, data_date) -> None:
    """Draw a dashed vertical line at the status date, with its date above the plot."""
    if data_date is None:
        return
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


def _has_plain_hover(trace) -> bool:
    """Say whether the hover of a trace is its y value alone: not EV (which adds SV), not a mark."""
    return trace.name != "EV (earned)" and trace.hoverinfo != "skip"
