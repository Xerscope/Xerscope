"""Draw one activity across the updates.

The question: where were its dates, its total float and its logic?

Worked example: in one update C3020 has a total float of 0 wd, its predecessor C3010 a driving FS link and
TF 0.0 wd. The line of C3020 touches the dotted "critical" line there, and the hover of that point lists
"C3010 FS driving · TF 0.0 wd" under Predecessors.

Read in this order: the dates, the float, then the two stacked (``build_activity_history``); after them the
line of one activity and the words of its hover.
"""

from __future__ import annotations

import html
from collections.abc import Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .style import DATE_AXIS, FONT, LINE, SERIES, STATUS, TICK, plotly_text, update_line, widen_dates, with_house_style

# How each kind of line of the float chart is drawn: the task, then the neighbours picked (the roles of
# analysis.updates.activity_trail.logic_by_update, written here as text: viz does not import that module).
LOGIC_DASH = {"task": "solid", "predecessor": "dot", "successor": "dash"}
LOGIC_ROLE = {"task": "task", "predecessor": "pred", "successor": "succ"}
NEIGHBOUR_HEADINGS = [("predecessor", "Predecessors"), ("successor", "Successors")]


def build_activity_dates(history: pd.DataFrame) -> go.Figure:
    """Draw the forecast start and finish of one activity in every update."""
    figure = go.Figure(
        [update_line(history, "start", "Start", SERIES[0]), update_line(history, "finish", "Finish", SERIES[1])]
    )
    figure = with_house_style(figure, "activity_dates", 380, "Forecast date")
    figure.update_yaxes(**DATE_AXIS)
    first_date = history[["start", "finish"]].min().min()
    last_date = history[["start", "finish"]].max().max()
    # dates that never move (a reached milestone): Plotly would zoom the axis down to milliseconds
    widen_dates(figure.update_yaxes, first_date, last_date)
    return figure


def build_activity_float(logic: pd.DataFrame, shown: Sequence[str] = ()) -> go.Figure:
    """Draw the total float of one activity in every update, zero marked as critical.

    ``logic``: rows of ``activity_trail.logic_by_update``. The hover of each point of the task lists that
    update's predecessors and successors (link, driving, total float, constraints). ``shown``: Activity
    IDs of neighbours drawn as lines too, in the updates whose relationships link them; an open point:
    the link does not drive there; a diamond: the activity carries a constraint.
    """
    figure = go.Figure()
    task = logic[logic["role"] == "task"].sort_values("data_date")
    figure.add_trace(_logic_line(task, "task", SERIES[0], _neighbour_summaries(logic, task["data_date"])))
    neighbours = logic[(logic["role"] != "task") & logic["task_code"].isin(shown)]
    for trace in _neighbour_lines(neighbours):
        figure.add_trace(trace)
    figure.add_hline(
        y=0,
        line=dict(color=STATUS["critical"], width=1, dash="dot"),
        annotation_text="critical",
        annotation_position="bottom left",
    )
    # hovermode stays "x unified" (house style): one box per status date lists every line drawn there
    return with_house_style(figure, "activity_float", 380, "Working days", legend=bool(len(neighbours)))


def _neighbour_lines(neighbours: pd.DataFrame) -> list[go.Scatter]:
    """Return a line per neighbour and role.

    One colour per activity, whatever its role: the dash tells predecessor from successor.
    """
    picked = list(neighbours["task_code"].drop_duplicates())
    lines = []
    for role, code in neighbours[["role", "task_code"]].drop_duplicates().itertuples(index=False):
        rows = neighbours[(neighbours["role"] == role) & (neighbours["task_code"] == code)].sort_values("data_date")
        lines.append(_logic_line(rows, role, SERIES[(picked.index(code) + 1) % len(SERIES)]))
    return lines


def build_activity_history(history: pd.DataFrame, logic: pd.DataFrame, shown: Sequence[str] = ()) -> go.Figure:
    """Draw forecast start and finish (above) and total float (below) on one status date axis.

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
    for trace in floats.data:
        colour = SERIES[(SERIES.index(trace.line.color) + len(dates.data)) % len(SERIES)]
        figure.add_trace(trace.update(yaxis="y2", line_color=colour, marker_color=colour))
    figure = with_house_style(figure, "activity_history", 640, legend=True)
    _stack_two_plots(figure, dates.layout.yaxis.range)
    _mark_critical_below(figure)
    return figure


def _stack_two_plots(figure: go.Figure, date_range) -> None:
    """Place the dates above and the float below, with one x axis and one hover box for both."""
    figure.update_layout(
        hovermode="x unified",
        hoversubplots="axis",
        xaxis=dict(anchor="y2"),
        yaxis=dict(domain=[0.56, 1], title=dict(text="Forecast date", font=FONT), range=date_range),
        yaxis2=dict(domain=[0, 0.44], title=dict(text="Working days", font=FONT), tickfont=TICK),
    )
    figure.update_layout(yaxis=DATE_AXIS)


def _mark_critical_below(figure: go.Figure) -> None:
    """Draw the zero float line of the lower plot, named "critical"."""
    figure.add_shape(
        type="line", xref="paper", x0=0, x1=1, yref="y2", y0=0, y1=0,
        line=dict(color=STATUS["critical"], width=1, dash="dot"),
    )  # fmt: skip
    figure.add_annotation(
        xref="paper", x=0, yref="y2", y=0, text="critical", showarrow=False, xanchor="left", yanchor="top"
    )


def _logic_line(rows: pd.DataFrame, role: str, colour: str, notes: Sequence[str] | None = None) -> go.Scatter:
    """Return one activity's total float across the updates; ``notes``: a hover line per point, after it."""
    if rows.empty:
        return go.Scatter(x=[], y=[], name=LOGIC_ROLE[role], line=dict(color=colour))
    code = plotly_text(rows["task_code"].iloc[0])
    role_text = _role_text(role, int(rows["level"].min()))
    constraints = _constraints_texts(rows)
    links = _link_texts(rows)
    notes = [""] * len(rows) if notes is None else list(notes)
    constraint_lines = [_hover_line(text) for text in constraints]
    return go.Scatter(
        x=rows["data_date"],
        y=rows["total_float_d"],
        name=f"{code} · {role_text}",
        mode="lines+markers",
        line=dict(color=colour, width=LINE * 2 if role == "task" else LINE, dash=LOGIC_DASH[role]),
        marker=_logic_markers(constraints, rows["driving_link"]),
        customdata=np.stack([links, constraint_lines, notes], axis=-1),
        meta=code,  # through %{meta}: written into the template, an ID holding %{y} would name a field
        hovertemplate=f"<b>%{{meta}}</b> · {role_text} %{{customdata[0]}}: TF %{{y}} wd"
        "%{customdata[1]}%{customdata[2]}<extra></extra>",
    )


def _constraints_texts(rows: pd.DataFrame) -> list[str]:
    """Return the constraints of the activity in each update."""
    pairs = zip(rows["primary"], rows["secondary"], strict=True)
    return [_constraints_text(primary, secondary) for primary, secondary in pairs]


def _link_texts(rows: pd.DataFrame) -> list[str]:
    """Return the link of the activity in each update, safe for a Plotly hover."""
    pairs = zip(rows["link_type"], rows["driving_link"], strict=True)
    return [plotly_text(link_text(kind, driving)) for kind, driving in pairs]


def _role_text(role: str, level: int) -> str:
    """Return the role as a line is named: "pred", or "pred 2" for a predecessor's predecessor."""
    return LOGIC_ROLE[role] + (f" {level}" if level > 1 else "")


def _logic_markers(constraints: list[str], driving: pd.Series) -> dict:
    """Return the points of a float line: a diamond where the activity carries a constraint.

    Drawn open where its link does not drive, not faded: a faded mark falls under 3:1 (WCAG 2.2 SC 1.4.11).
    Only an open mark has a line: round a filled one, Plotly draws it in grey.
    """
    shapes = ["diamond" if text else "circle" for text in constraints]
    symbols = [shape + "-open" if flag is False else shape for shape, flag in zip(shapes, driving, strict=True)]
    return dict(size=9, symbol=symbols, line=dict(width=[2 if flag is False else 0 for flag in driving]))


def _hover_line(text: str) -> str:
    """Return ``text`` escaped on a hover line of its own; nothing for an empty text."""
    return f"<br>{html.escape(text)}" if text else ""


def _neighbour_summaries(logic: pd.DataFrame, dates: pd.Series) -> list[str]:
    """Return, for each status date of ``dates``, the hover list of the update's neighbours.

    The predecessors, then the successors, under a heading each, one line per activity with its total float.
    """
    summaries = []
    for date in dates:
        rows = logic[logic["data_date"] == date]
        blocks = [_role_block(rows, role, heading) for role, heading in NEIGHBOUR_HEADINGS]
        summaries.append("".join(blocks))
    return summaries


def _role_block(rows: pd.DataFrame, role: str, heading: str) -> str:
    """Return one heading of the hover ("Predecessors") and its activities, "none" without one."""
    lines = [_neighbour_line(row) for row in rows[rows["role"] == role].itertuples()]
    return f"<br><br><b>{heading}</b><br>" + ("<br>".join(lines) if lines else "none")


def _neighbour_line(row) -> str:
    """Return one neighbour as a hover line, escaped: C3010 FS driving · TF 20.0 wd · its constraints."""
    float_text = "–" if pd.isna(row.total_float_d) else f"{row.total_float_d:.1f} wd"
    away = f" (level {row.level})" if row.level > 1 else ""  # a neighbour's neighbour and further
    parts = [f"{row.task_code}{away} {link_text(row.link_type, row.driving_link)}".strip(), f"TF {float_text}"]
    constraints = _constraints_text(row.primary, row.secondary)
    if constraints:
        parts.append(constraints)
    return html.escape(" · ".join(parts))


def link_text(link_type, driving) -> str:
    """Return the link as one update holds it ("FS driving", "SS"); "" on the task's own row."""
    if not isinstance(link_type, str):
        return ""
    return f"{link_type} driving" if driving is True else link_type


def _constraints_text(primary, secondary) -> str:
    """Return the constraints of one activity in one update, "" without one."""
    return " / ".join(text for text in (primary, secondary) if isinstance(text, str))
