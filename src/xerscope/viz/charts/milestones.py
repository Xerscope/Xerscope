"""Draw the milestone trend analysis (MTA).

The question: when was each milestone forecast, at each reporting date?

Both axes are dates: the reporting date across, the forecast date up. A flat line is a milestone that holds;
a rising one slips. The diagonal is the reporting line (forecast = status date): what is under it is past.

Worked example: a milestone first forecast on 1 June is forecast on 25 June three updates later, after being
on 6 July the week before. It drifted 18 working days later and came back 7 in the last update: its last
point is red, and its label reads "▲ M100 (-18.0 wd · last +7.0)" (negative = later).

Read ``build_mta``, then the steps in the order it calls them. The rules of the figure: docs/formulas.md,
"Milestone trend chart".
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

from .end_labels import add_end_labels
from .style import DATE_AXIS, LINE, NEUTRAL, SERIES, STATUS, plotly_text, with_house_style

MTA_PX = 640  # height of the chart
MTA_LABELS_PX = 110  # right margin holding the labels at the end of the lines
MTA_PLOT_PX = 384  # the least its plot can be: on a phone, the legend above


@dataclass(frozen=True)
class _Move:
    """How one milestone moved, in working days (negative = later), and the colour that says it."""

    drift_wd: float  # since the first update
    last_wd: float | None  # in the last update
    colour: str | None  # none when the date never drifted


def build_mta(
    trend: pd.DataFrame,
    total_shift_wd: dict[str, float],
    last_shift_wd: dict[str, float] | None = None,
    order: list[str] | None = None,
    bounds: tuple[pd.Timestamp | None, pd.Timestamp | None] = (None, None),
) -> go.Figure:
    """Draw the milestone trend analysis: forecast date (y) per reporting date (x), diagonal = today.

    ``total_shift_wd``, ``last_shift_wd``: working days per Activity ID, since the first update and in the last
    one (``milestone_slips.slip_wd`` and ``last_week_wd``). ``order``: the user's pick order, which gives each
    line its colour, so the picker's tags can match; else its position in ``trend``. ``bounds``: project start
    and finish, the span of both axes.
    """
    first_date, last_date = _mta_axis_span(trend, bounds)
    figure = go.Figure()
    figure.add_trace(_past_area(first_date, last_date))
    figure.add_trace(_reporting_line(first_date, last_date))
    order = order or list(dict.fromkeys(trend["task_code"]))
    ends = []
    for code, rows in trend.groupby("task_code", sort=False):
        if rows["forecast"].isna().all():
            continue
        line_colour = SERIES[order.index(code) % len(SERIES)]
        move = _milestone_move(code, total_shift_wd, last_shift_wd)
        drawn = rows.loc[: rows["forecast"].last_valid_index()]  # blank forecast = hidden update: the line breaks
        figure.add_trace(_mta_trace(code, drawn, line_colour, move.colour))
        label = _mta_end_label(plotly_text(code), move)
        ends.append((drawn["data_date"].iloc[-1], drawn["forecast"].iloc[-1], label))
    add_end_labels(figure, ends, first_date, last_date, MTA_PLOT_PX)
    figure = with_house_style(
        figure, "mta", MTA_PX, "Forecast date", x_title="Reporting date (status date)", right_margin_px=MTA_LABELS_PX
    )
    _set_same_range(figure, first_date, last_date)
    return figure


def _mta_axis_span(
    trend: pd.DataFrame, bounds: tuple[pd.Timestamp | None, pd.Timestamp | None]
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return the first and last date of both axes.

    Every update and forecast drawn, widened to the project's start and finish (``bounds``) when they are known.
    """
    dates = pd.concat([trend["data_date"], trend["forecast"]]).dropna()
    project_start, project_finish = bounds
    first_date = min(dates.min(), project_start) if project_start is not None else dates.min()
    last_date = max(dates.max(), project_finish) if project_finish is not None else dates.max()
    if last_date <= first_date:  # one date only: a day either side so the axes have a span
        return first_date - pd.Timedelta(days=1), last_date + pd.Timedelta(days=1)
    return first_date, last_date


def _past_area(first_date: pd.Timestamp, last_date: pd.Timestamp) -> go.Scatter:
    """Return the faint triangle below the reporting line: the past."""
    return go.Scatter(
        x=[first_date, last_date, last_date],
        y=[first_date, last_date, first_date],
        mode="lines",  # Plotly draws a marker at each corner otherwise
        fill="toself",
        fillcolor="rgba(123, 135, 148, 0.12)",  # NEUTRAL, faint
        line=dict(width=0),
        hoverinfo="skip",
        showlegend=False,
    )


def _reporting_line(first_date: pd.Timestamp, last_date: pd.Timestamp) -> go.Scatter:
    """Return the diagonal from corner to corner: forecast = status date."""
    return go.Scatter(
        x=[first_date, last_date],
        y=[first_date, last_date],
        mode="lines",
        name="Reporting line (forecast = status date)",
        line=dict(color=NEUTRAL, width=3),
        hoverinfo="skip",
    )


def _milestone_move(code: str, total_shift_wd: dict[str, float], last_shift_wd: dict[str, float] | None) -> _Move:
    """Return the drift and the last move of the milestone ``code``; no drift when it is not listed."""
    drift_wd = total_shift_wd.get(code, 0.0)
    last_wd = (last_shift_wd or {}).get(code)
    return _Move(drift_wd, last_wd, _mta_move_colour(drift_wd, last_wd))


def _mta_move_colour(drift_wd: float, last_wd: float | None) -> str | None:
    """Return the colour of a milestone's last point and arrow; none when the date never drifted.

    Grey when it drifted but did not move in the last update; else red when later than at the first update,
    green when earlier. A blank last move (an earlier update holds the milestone, one of the last two does
    not) is not "did not move".
    """
    if not drift_wd:
        return None
    if _is_unmoved_in_last_update(last_wd):
        return NEUTRAL
    return STATUS["critical"] if drift_wd < 0 else STATUS["good"]


def _is_unmoved_in_last_update(last_wd: float | None) -> bool:
    """Say whether the last move is known to be 0 working days."""
    return last_wd is not None and not pd.isna(last_wd) and last_wd == 0


def _mta_trace(code: str, drawn: pd.DataFrame, line_colour: str, move_colour: str | None) -> go.Scatter:
    """Return the line of one milestone: its forecast at each update.

    The last point is in ``move_colour``, and bigger, when the date drifted since the first update.
    """
    earlier_points = len(drawn) - 1
    return go.Scatter(
        x=drawn["data_date"],
        y=drawn["forecast"].astype(object).where(drawn["forecast"].notna(), None),
        mode="lines+markers",
        name=plotly_text(f"{code} {drawn['task_name'].iloc[-1]}"),
        line=dict(color=line_colour, width=LINE),
        marker=dict(
            # the last point bigger when it drifted: red / orange series stay apart
            size=[9] * earlier_points + [13 if move_colour else 9],
            symbol=["diamond" if is_complete else "circle" for is_complete in drawn["is_complete"].to_numpy()],
            color=[line_colour] * earlier_points + [move_colour or line_colour],
        ),
        meta=plotly_text(code),
        hovertemplate="%{meta}: %{y|%Y-%m-%d}<extra></extra>",
        cliponaxis=False,  # the first update's points sit on the left edge: drawn whole
    )


def _mta_end_label(code: str, move: _Move) -> str:
    """Return the milestone's code, its drift since the first update and its last move in working days.

    An arrow precedes it when it drifted: up for later, down for earlier. The arrow carries the colour
    (a mark, 3:1 on both themes); the text keeps the theme's.
    """
    if not move.drift_wd:
        return code
    label = f"{code} ({move.drift_wd:+.1f} wd"
    if move.last_wd is None or pd.isna(move.last_wd):
        label += ")"
    else:
        label += f" · last {move.last_wd:+.1f})"
    if not move.colour:
        return label
    arrow = "▲" if move.drift_wd < 0 else "▼"
    return f'<span style="color:{move.colour}">{arrow}</span> {label}'


def _set_same_range(figure: go.Figure, first_date: pd.Timestamp, last_date: pd.Timestamp) -> None:
    """Give both axes the same range, so that the reporting line joins the corners.

    No 1:1 scale: the plot takes the page's width instead of a square in a third of it.
    """
    axis_range = [first_date, last_date]
    figure.update_xaxes(range=axis_range)
    figure.update_yaxes(range=axis_range, **DATE_AXIS)
