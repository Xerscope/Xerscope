"""Draw the performance indices of each update on one ratio axis.

The question: is the work keeping up with the plan?

Worked example: the SPI (labor units) of three updates is 1.002, 0.97 and 0.931. The line crosses the dotted
alert threshold 0.95 at the third, and its end label reads "SPI 0.931".
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import pandas as pd
import plotly.graph_objects as go

from .end_labels import add_end_labels, axis_ends, fit_dates
from .style import INDEX_ALERT, LINE, NEUTRAL, SERIES, STATUS, with_house_style

INDEX_TREND_PX = 380  # height of the chart
INDEX_LABELS_PX = 130  # right margin holding the labels at the end of the lines
INDEX_PLOT_PX = 160  # the least its plot can be: on a phone, the legend above


def build_index_trend(
    series: pd.DataFrame, columns: dict[str, str], new_baselines: Sequence[pd.Timestamp] = ()
) -> go.Figure:
    """Draw the performance indices of each update on one ratio axis, 1.0 and the alert threshold marked.

    ``columns``: the columns of ``series`` drawn, each with the name of its line.
    ``new_baselines``: the status dates of the updates read on another plan than the one before, each marked,
    as the line on its left and on its right are not one trend.
    """
    figure = go.Figure()
    ends = []
    for i, (column, name) in enumerate(columns.items()):
        updates = series.dropna(subset=[column])
        figure.add_trace(_index_trace(updates, column, name, SERIES[i]))
        if len(updates):
            ends.append(_index_end(updates, column, name, columns.values()))
    lowest, highest = _index_axis_ends(series, columns)
    add_end_labels(figure, ends, lowest, highest, INDEX_PLOT_PX)
    fit_dates(figure)
    _mark_thresholds(figure)
    _mark_new_baselines(figure, new_baselines)
    return with_house_style(figure, "index_trend", INDEX_TREND_PX, "index", right_margin_px=INDEX_LABELS_PX)


def _digits(column: str) -> int:
    """Return the decimals of an index: three for the SPI, where 1.002, ahead of plan, would read 1.00."""
    return 3 if column in ("spi", "spi_cost") else 2


def _index_trace(updates: pd.DataFrame, column: str, name: str, colour: str) -> go.Scatter:
    """Return the line of one index over the updates that have it."""
    return go.Scatter(
        x=updates["data_date"],
        y=updates[column],
        mode="lines+markers",
        name=name,
        line=dict(color=colour, width=LINE),
        marker=dict(size=8),
        hovertemplate=f"%{{y:.{_digits(column)}f}}",
    )


def _index_end(updates: pd.DataFrame, column: str, name: str, names: Iterable[str]) -> tuple:
    """Return where the line of an index ends, and what is written there: its short name and last value."""
    last_index = float(updates[column].iloc[-1])
    label = f"{_short_name(name, names)} {last_index:.{_digits(column)}f}"
    return updates["data_date"].iloc[-1], last_index, label


def _short_name(name: str, names: Iterable[str]) -> str:
    """Return ``name`` without what it says in brackets, which the legend says.

    The whole name when another of ``names`` would then read the same.
    """
    short_names = [other.split(" (")[0] for other in names]
    short_name = name.split(" (")[0]
    return short_name if short_names.count(short_name) == 1 else name


def _index_axis_ends(series: pd.DataFrame, columns: dict[str, str]) -> list:
    """Return the ends of the y axis: every value drawn, and the two marks, always in sight."""
    drawn = [column for column in columns if series[column].notna().any()]
    highest = max((float(series[column].max()) for column in drawn), default=1.0)
    lowest = min((float(series[column].min()) for column in drawn), default=0.0)
    return axis_ends([lowest, highest, INDEX_ALERT, 1.0], 0.0)


def _mark_thresholds(figure: go.Figure) -> None:
    """Draw a line at 1.0 (on plan) and a dotted one at the alert threshold."""
    figure.add_hline(y=1.0, line=dict(color=NEUTRAL, width=1))
    figure.add_hline(y=INDEX_ALERT, line=dict(color=STATUS["critical"], width=1, dash="dot"))


def _mark_new_baselines(figure: go.Figure, new_baselines: Sequence[pd.Timestamp]) -> None:
    """Draw a dashed vertical line where the plan the indices are read against changes."""
    for date in new_baselines:
        figure.add_vline(x=date, line=dict(color=NEUTRAL, width=1, dash="dash"))
        figure.add_annotation(x=date, y=1, yref="paper", text="New baseline", showarrow=False, xanchor="left", xshift=4)
