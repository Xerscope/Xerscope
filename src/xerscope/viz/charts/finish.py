"""Draw the project finish across the updates.

The question: where is it forecast, and what moved it?

Worked example: one update forecasts 14 September, the next 21 September on a calendar of five days a week.
``build_finish_trend`` rises by a week and its hover reads " (-5.0 wd)": negative = later.

Read in this order: the finish of each update, the steps of one half-step reading, the finish with and
without replanning.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .style import (
    DATE_AXIS,
    DAY,
    LINE,
    NEUTRAL,
    SERIES,
    STATUS,
    plotly_text,
    update_line,
    widen_dates,
    with_house_style,
)


def build_finish_trend(summary: pd.DataFrame) -> go.Figure:
    """Draw the forecast project finish of each weekly update: the single most-watched planning trend."""
    updates = summary.dropna(subset=["data_date", "forecast_finish"])
    figure = go.Figure(_finish_trace(updates))
    figure = with_house_style(figure, "finish_trend", 380, "Forecast finish")
    figure.update_yaxes(**DATE_AXIS)
    figure.update_layout(hovermode="closest", margin_t=20)
    if len(updates):  # one update: both axes would zoom on a point
        widen_dates(figure.update_xaxes, updates["data_date"].min(), updates["data_date"].max())
        widen_dates(figure.update_yaxes, updates["forecast_finish"].min(), updates["forecast_finish"].max())
    return figure


def _finish_trace(updates: pd.DataFrame) -> go.Scatter:
    """Return the finish each update forecasts, its file and the move in the hover."""
    colour = SERIES[0]
    shift_texts = updates["finish_shift_wd"].map(format_shift)
    hover_values = None
    if len(updates):
        hover_values = np.stack([updates["source"].map(plotly_text), shift_texts], axis=-1)
    return go.Scatter(
        x=updates["data_date"],
        y=updates["forecast_finish"],
        mode="lines+markers",
        line=dict(color=colour, width=LINE),
        marker=dict(size=8, color=colour),
        customdata=hover_values,
        hovertemplate="Update %{x|%Y-%m-%d}<br>Forecast finish %{y|%Y-%m-%d}%{customdata[1]}"
        "<br>%{customdata[0]}<extra></extra>",
    )


def format_shift(shift_wd: float) -> str:
    """Return a move in working days as it follows a date or a code: " (+2.5 wd)"; nothing when unknown.

    Written as ui.SHIFT_WD_FORMAT writes it: viz does not import app.
    """
    return "" if pd.isna(shift_wd) else f" ({shift_wd:+.1f} wd)"


def build_half_step(steps: pd.DataFrame) -> go.Figure:
    """Draw the shift of the project finish at each step of a half-step reading.

    One bar per step after the as-scheduled row (analysis/updates/forensics/): working days lost (negative,
    critical colour) or gained (positive, good colour), the finish once the step is applied in the hover.
    """
    stepped = steps.iloc[1:]
    figure = go.Figure(_step_bars(stepped))
    figure = with_house_style(figure, "half_step", 320, "Finish shift (wd)", x_title="")
    figure.add_hline(y=0, line_color=NEUTRAL, line_width=1)
    figure.update_layout(margin_t=30)
    return figure


def _step_bars(stepped: pd.DataFrame) -> go.Bar:
    """Return one bar per step, red when the step made the finish later."""
    colours = [STATUS["critical"] if shift < 0 else STATUS["good"] for shift in stepped["shift_wd"].fillna(0)]
    finishes = stepped["finish"].map(_day_or_dash)
    hover_values = None
    if len(stepped):
        hover_values = np.stack([finishes, stepped["changes"]], axis=-1)
    return go.Bar(
        x=stepped["step"],
        y=stepped["shift_wd"],
        marker_color=colours,
        text=stepped["shift_wd"].map(format_shift),
        textposition="outside",
        customdata=hover_values,
        hovertemplate="%{x}<br>Finish once applied %{customdata[0]}<br>%{customdata[1]} change(s)<extra></extra>",
    )


def _day_or_dash(stamp) -> str:
    """Return a date to the day, a dash when there is none."""
    return "–" if pd.isna(stamp) else stamp.strftime(DAY)


def build_slip_trend(series: pd.DataFrame) -> go.Figure:
    """Draw the finish shown and the finish before replanning of each update.

    From analysis/updates/forensics/ ``half_step_series``: the recalculated finish of each update, and where
    the previous update's plan lands with that update's progress alone. The gap of a week is what that week's
    replanning did: the second line later, a delay absorbed; earlier, a delay added. An update that could not
    be read has no finish: the lines break there.
    """
    figure = go.Figure(
        [
            update_line(series, "finish_before_replanning", "Finish before replanning", SERIES[1], connectgaps=False),
            update_line(series, "finish", "Finish shown", SERIES[0], connectgaps=False),
        ]
    )
    figure = with_house_style(figure, "slip_trend", 380, "Finish")
    figure.update_yaxes(**DATE_AXIS)
    finishes = series[["finish", "finish_before_replanning"]]
    widen_dates(figure.update_yaxes, finishes.min().min(), finishes.max().max())
    return figure
