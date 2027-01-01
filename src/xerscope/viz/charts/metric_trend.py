"""Draw one check of a standard across the updates.

The question: is the schedule getting healthier?

Worked example: the check found 12 of 200 relationships in one update. Its point is at 6.00, under or over
the dotted target line, and the hover reads "2026-03-02: 6.00 (12 / 200)".
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from .style import LINE, SERIES, STATUS, with_house_style


def build_metric_trend(
    history: pd.DataFrame, name: str, threshold: float | None, threshold_label: str, unit: str
) -> go.Figure:
    """Draw one check of a standard in every update, its target as a dotted line.

    The hover gives its value with what it found over what it checked.
    """
    figure = go.Figure(_value_trace(history, name))
    if threshold is not None and unit != "pass/fail":
        figure.add_hline(
            y=threshold,
            line=dict(color=STATUS["critical"], width=1, dash="dot"),
            annotation_text=f"target {threshold_label}",
            annotation_position="top left",
        )
    figure = with_house_style(figure, "metric_trend", 360, unit)
    figure.update_layout(hovermode="closest")
    return figure


def _value_trace(history: pd.DataFrame, name: str) -> go.Scatter:
    """Return the value of the check at each status date."""
    return go.Scatter(
        x=history["data_date"],
        y=history["actual"],
        mode="lines+markers",
        name=name,
        line=dict(color=SERIES[0], width=LINE),
        marker=dict(size=8),
        customdata=history[["found", "total"]].astype("float").to_numpy(),
        hovertemplate="%{x|%Y-%m-%d}: %{y:.2f} (%{customdata[0]:.0f} / %{customdata[1]:.0f})<extra></extra>",
    )
