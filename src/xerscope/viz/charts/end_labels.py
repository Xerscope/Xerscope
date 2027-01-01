"""The text written where each line ends, on the right of the plot.

Plotly does not move annotations that collide, so their places are worked out here, in pixels up from the
bottom of the plot, each label being END_LABEL_PX high.

Worked example: three lines end 10, 12 and 100 px up. The second label would cover the first, so it moves up
to 26 px; the third is clear of it and stays at 100 px.

Read ``add_end_labels`` first, then ``_stacked``, which finds those places.
"""

from __future__ import annotations

import math

import pandas as pd
import plotly.graph_objects as go

END_LABEL_PX = 16  # height of one label


def add_end_labels(figure: go.Figure, ends: list[tuple], lowest, highest, plot_px: int) -> None:
    """Write a label at the end of each line, ``ends`` = (x, y, text) with y a number or a Timestamp.

    ``lowest``, ``highest``: the y axis' ends, in y's unit. ``plot_px``: the least the plot's height can be,
    which the browser alone knows; a taller plot sets the labels further apart. No colour is given: the text
    follows the theme's. Labels of lines ending on the same point are stacked too.
    """
    ends = sorted(ends, key=lambda end: _as_number(end[1]))
    bottom = _as_number(lowest)
    span = _as_number(highest) - _as_number(lowest)
    places_px = [(_as_number(end[1]) - bottom) / span * plot_px for end in ends]
    stacked_places_px = _stacked(places_px, plot_px)
    for (date, height, text), place_px, stacked_px in zip(ends, places_px, stacked_places_px, strict=True):
        _add_end_label(figure, date, height, text, stacked_px - place_px)


def _add_end_label(figure: go.Figure, date, height, text: str, shift_up_px: float) -> None:
    """Write one label just right of the point its line ends on, moved up by ``shift_up_px``."""
    figure.add_annotation(
        x=date,
        y=height,
        text=text,
        showarrow=False,
        xanchor="left",
        xshift=6,
        yshift=shift_up_px,
        font=dict(size=12),
    )


def _stacked(places_px: list[float], top_px: float) -> list[float]:
    """Return where to write labels so that none covers another nor passes ``top_px``.

    ``places_px``: where their lines end, in px up from the bottom of the plot, the lowest first.
    """
    pushed_up = _pushed_up(places_px)
    return _held_under(pushed_up, top_px)


def _pushed_up(places_px: list[float]) -> list[float]:
    """Return each label at its line's end, or just above the label under it when it would cover it."""
    pushed = []
    floor_px = -math.inf
    for place_px in places_px:
        pushed.append(max(place_px, floor_px))
        floor_px = pushed[-1] + END_LABEL_PX
    return pushed


def _held_under(places_px: list[float], top_px: float) -> list[float]:
    """Return the places from the highest down: none above ``top_px``, each a label's height under the next."""
    held = list(places_px)
    ceiling_px = top_px
    for index in reversed(range(len(held))):
        held[index] = min(held[index], ceiling_px)
        ceiling_px = held[index] - END_LABEL_PX
    return held


def _as_number(value) -> float:
    """Return a number or a date as a number, to order and space labels along the y axis."""
    return float(pd.Timestamp(value).value) if isinstance(value, pd.Timestamp) else float(value)


def axis_ends(shown: list, least_edge) -> list:
    """Return the ends of an axis that shows all of ``shown``, with the room Plotly leaves at each."""
    edge = max(0.06 * (max(shown) - min(shown)), least_edge)
    return [min(shown) - edge, max(shown) + edge]


def fit_dates(figure: go.Figure) -> None:
    """End the x axis just after the last point.

    Plotly would otherwise bring the end labels inside the plot, and leave the lines what remains, 30 px on a phone.
    """
    dates = []
    for trace in figure.data:
        dates.extend(pd.to_datetime(trace.x))
    if dates:
        figure.update_xaxes(range=axis_ends(dates, pd.Timedelta(days=1)))
