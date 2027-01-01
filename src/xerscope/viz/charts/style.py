"""What every chart shares: the colours, the house style, a date axis wide enough, text from a file.

Colours follow the reference data-viz palette: categorical slots in fixed order (an entity keeps its colour
whatever the filter), one y-axis per chart, 1.5 px lines, >= 8 px markers, recessive grid, legend and direct
end labels for a few series.
"""

from __future__ import annotations

import html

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
INDEX_ALERT = 0.95  # performance index below this is flagged (SPI, BEI, EV / AC)
# Weekly updates are read to the day: no time in hovers, and zooming below one day keeps
# day labels instead of Plotly's hour and minute ticks. For date axes only.
DATE_AXIS = dict(hoverformat="%Y-%m-%d", tickformatstops=[dict(dtickrange=[None, 86_400_000], value="%d %b")])


def with_house_style(
    figure: go.Figure,
    reading: str,
    height: int = 380,
    y_title: str = "",
    *,
    x_title: str = "Status date",
    right_margin_px: int = PLAIN_MARGIN_PX,
    legend: bool | None = None,
) -> go.Figure:
    """Give ``figure`` the house style: 13 px text, legend on top, titled axes.

    Text, grid and axis colours come from the theme (st.plotly_chart's default theme="streamlit").
    ``right_margin_px``: wider for a chart that writes labels right of its lines. ``legend``: shown when the
    figure has more than one trace, unless given. ``reading``: the key of the figure's "How to read" text
    (analysis/readings.py READINGS), kept in the layout for ``ui.chart``: viz imports nothing from analysis.
    """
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
        hoverlabel=dict(font=FONT, align="left", namelength=-1),  # -1: a trace's name is never cut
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


def update_line(history: pd.DataFrame, column: str, name: str, colour: str, **options) -> go.Scatter:
    """Return one column of a table of updates as a line with a point at each status date."""
    return go.Scatter(
        x=history["data_date"],
        y=history[column],
        name=name,
        mode="lines+markers",
        line=dict(color=colour, width=LINE),
        marker=dict(size=8),
        **options,
    )


def widen_dates(update_axis, low, high) -> None:
    """Widen a date axis of less than MIN_DATE_SPAN by DATE_PAD each side.

    One update, or a date that never moves: zoomed to the hour, Plotly would repeat the same day label on every tick.
    """
    if pd.notna(low) and pd.notna(high) and high - low < MIN_DATE_SPAN:
        update_axis(range=[low - DATE_PAD, high + DATE_PAD])


def plotly_text(value: object) -> str:
    """Return text from a file as a Plotly label or hover, which read HTML, shows it: as written."""
    return html.escape(str(value), quote=False)
