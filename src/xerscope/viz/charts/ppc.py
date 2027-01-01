"""Draw the Percent Plan Complete (PPC) of each week.

The question: how much of what was committed got done?

Worked example: 8 finishes were committed for a week and 6 kept. The PPC Finish line is at 75 % that week,
and its hover reads "75% (6/8)", under a dotted target line at 80 %. A week with nothing committed has no
point, and reads "no commitment".

Read ``build_ppc``, then the line of one of the three PPC and the texts of its hover.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

from .style import DAY, SERIES, STATUS, plotly_text, with_house_style

PPC_TARGET = 80  # default PPC target, in percent


@dataclass(frozen=True)
class _PpcLine:
    """One of the three lines: its column of percents, the two counts behind them, its name and colour."""

    percent_column: str
    kept_column: str
    committed_column: str
    name: str
    colour: str


PPC_LINES = (
    _PpcLine("ppc_finish", "finishes_kept", "finishes_committed", "PPC Finish", SERIES[0]),
    _PpcLine("ppc_start", "starts_kept", "starts_committed", "PPC Start", SERIES[2]),
    _PpcLine("ppc_week", "kept", "committed", "PPC W/W−1", SERIES[1]),
)


def build_ppc(ppc: pd.DataFrame, target: float = PPC_TARGET, labels: list[str] | None = None) -> go.Figure:
    """Draw PPC Finish (finishes kept / committed, Last Planner), PPC Start and PPC W/W-1.

    PPC W/W-1 counts starts and finishes together. The hover of a week gives the three with their counts:
    equal values draw one line over another. A week with a ``note`` (`ppc_series`: more than a week since the
    previous update, or Activity IDs changed since it) has open markers and the note at the end of its hover.
    ``labels``: the text of each week on the axis, its day when none is given.
    """
    weeks = ppc.copy()
    weeks["label"] = weeks["data_date"].dt.strftime(DAY) if labels is None else labels
    has_note = [isinstance(note, str) for note in weeks["note"]]
    figure = go.Figure()
    for line in PPC_LINES:
        figure.add_trace(_ppc_trace(weeks, line, has_note))
    _mark_target(figure, target)
    figure = with_house_style(figure, "ppc", 400, "PPC (%)", x_title="Week ending (status date)")
    figure.update_yaxes(range=[0, 105])
    figure.update_xaxes(showspikes=False, type="category")
    return figure


def _ppc_trace(weeks: pd.DataFrame, line: _PpcLine, has_note: list[bool]) -> go.Scatter:
    """Return one PPC over the weeks.

    A week with nothing committed is a gap in the line: a point at 0 would read as 0 % kept.
    """
    texts = _ppc_text(weeks[line.percent_column], weeks[line.kept_column], weeks[line.committed_column])
    # the week's hover lists the three lines: the note once, under the last
    if line.percent_column == "ppc_week":
        texts = _with_note(texts, weeks["note"])
    return go.Scatter(
        x=weeks["label"],
        y=weeks[line.percent_column],
        mode="lines+markers",
        name=line.name,
        line=dict(color=line.colour, width=2),
        marker=_week_markers(has_note, line.colour),
        connectgaps=False,
        cliponaxis=False,  # a point at 0 % is drawn whole, not cut by the axis
        customdata=texts,
        hovertemplate=line.name + " %{customdata}<extra></extra>",
    )


def _week_markers(has_note: list[bool], colour: str) -> dict:
    """Return the points of a line: open on a week with a note, a little bigger as it reads smaller."""
    return dict(
        symbol=["circle-open" if noted else "circle" for noted in has_note],
        size=[11 if noted else 7 for noted in has_note],
        line=dict(width=2, color=colour),
    )


def _ppc_text(percents, kept, committed) -> list[str]:
    """Return one text per week: "75% (6/8)", the commitments kept over those made.

    "no commitment" for a week with none.
    """
    return [
        f"{percent:.0f}% ({kept_count}/{committed_count})" if pd.notna(percent) else "no commitment"
        for percent, kept_count, committed_count in zip(percents, kept, committed, strict=True)
    ]


def _with_note(texts: list[str], notes: pd.Series) -> list[str]:
    """Return each text followed, on a new line, by the note of its week when it has one."""
    return [
        text if not isinstance(note, str) else f"{text}<br>{plotly_text(note)}"
        for text, note in zip(texts, notes, strict=True)
    ]


def _mark_target(figure: go.Figure, target: float) -> None:
    """Draw a dotted line at the target, named at the top right of the plot, above the line.

    The right margin is only PLAIN_MARGIN_PX.
    """
    figure.add_hline(y=target, line=dict(color=STATUS["critical"], width=1, dash="dot"))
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
