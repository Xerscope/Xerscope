"""The report as one HTML file: opens offline in any browser, prints to PDF. Every text is escaped."""

from __future__ import annotations

from html import escape
from importlib import resources

import pandas as pd

from ..analysis.schedule.baseline import KIND_NONE, KIND_TEXT
from ..viz.charts import SCURVE_PX
from .figures import Figures
from .layout import Layout, Section
from .month import MonthFigures
from .periods import PERIODS, Period
from .sections import SMALLEST_WD, Table, format_date, written_wd

AnyFigures = Figures | MonthFigures
ROW_LIMIT = 40  # rows printed per table: past it a report is no longer read
LABELS = {  # column -> its heading, the one the app gives it (tests/test_report.py)
    "alert_subject": "Subject",
    "alert_message": "What the figures say",
    "step": "Step",
    "shift_wd": "Shift (wd)",
    "changes": "Changes applied",
    "code_value": "Code value",
    "delayed_tasks": "Tasks off plan",
    "alone_wd": "Finish shift, alone (wd)",
    "task_code": "Task ID",
    "task_name": "Task name",
    "start_move_d": "Own start move (wd)",
    "duration_move_d": "Own duration move (wd)",
    "change": "Change",
    "finish": "Finish",
    "commitment": "Commitment",
    "planned_date": "Forecast at W−1",
    "due_date": "Due date",
    "due": "Due",
    "on_longest_path": "On longest path",
    "latest_forecast": "Latest forecast",
    "last_week_wd": "Last update (wd)",
    "since_first_wd": "Since first update (wd)",
    "standard": "Standard",
    "passed_now": "Criteria passed",
    "passed_before": "Passed before",
    "newly_failing": "Newly failing",
    "fixed": "Fixed",
    "category": "Category",
    "total": "Changes",
    "kinds": "Kinds of change",
    "week_to": "Week to",
    "slip_wd": "Slip (wd)",
    "replanning_wd": "Replanning (wd)",
    "finish_shift_wd": "Finish shift (wd)",
    "bl_finish": "BL finish",
    "month_start": "Start of month",
    "month_wd": "This month (wd)",
    "baseline_wd": "Against baseline (wd)",
    "data_date": "Status date",
    "pv_hr": "PV (h)",
    "ev_hr": "EV (h)",
    "spi": "SPI (labor units)",
    "kept_of": "Kept",
    "ppc_week": "PPC W/W−1",
    "times_missed": "Times missed",
    "first_planned": "First announced for",
    "forecast_now": "Forecast now",
    "late_date": "Late date",
    "status": "Status",
    "start": "Start",
    "total_float_d": "Total float (wd)",
    "before": "Before",
    "after": "After",
    "planner_reason": "Reason",
}
UNBROKEN_ID = 16  # a task ID up to this length stays on one line; a longer one may break
NUMBER_FORMATS = {  # the columns of numbers that are not a move: a move is signed
    "pv_hr": "{:,.0f}",
    "ev_hr": "{:,.0f}",
    "spi": "{:.2f}",
    "ppc_week": "{:.0f} %",
    "total_float_d": "{:.1f}",
}


def _cell(value: object, column: str) -> str:
    """One cell: dates written out, moves signed, everything else as text."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return "<td>–</td>"
    if isinstance(value, pd.Timestamp):
        return f'<td class="figure">{format_date(value)}</td>'
    if isinstance(value, float):
        return f'<td class="figure">{_number(value, column)}</td>'
    if isinstance(value, bool):
        return f"<td>{'Yes' if value else 'No'}</td>"
    is_unbroken = column == "task_code" and len(str(value)) <= UNBROKEN_ID
    opening = '<td class="figure">' if is_unbroken else "<td>"
    return f"{opening}{escape(str(value)) or '–'}</td>"


def _number(value: float, column: str) -> str:
    """Write a number in the format of its column; a move, which has none, is signed."""
    if column in NUMBER_FORMATS:
        return NUMBER_FORMATS[column].format(value)
    if abs(value) <= SMALLEST_WD:
        return "0"
    return f"{'+' if value > 0 else ''}{written_wd(value)}"


def with_reasons(table: Table, layout: Layout) -> pd.DataFrame:
    """Return the table's rows, with the planner's reasons when it asks for them."""
    if not table.change_names:
        return table.frame
    reasons = dict(layout.reasons)
    return table.frame.assign(planner_reason=[reasons.get(name, "") for name in table.change_names])


def _explained_first(rows: pd.DataFrame) -> pd.DataFrame:
    """Return the rows with a reason before the others, so that they are the ones printed (``_rows_printed``)."""
    if "planner_reason" not in rows or len(rows) <= ROW_LIMIT:
        return rows
    return rows.sort_values("planner_reason", key=lambda reasons: reasons == "", kind="stable")


def _rows_printed(rows: pd.DataFrame) -> int:
    """Return how many rows of a table are printed: ``ROW_LIMIT``, more when more carry the planner's reason."""
    if "planner_reason" not in rows:
        return ROW_LIMIT
    return max(ROW_LIMIT, int((rows["planner_reason"] != "").sum()))


def _table(table: Table, layout: Layout) -> str:
    heading = f"<h3>{escape(table.heading)}</h3>" if table.heading else ""
    if table.frame.empty:
        return f'{heading}<p class="none">{escape(table.empty)}</p>'
    rows = _explained_first(with_reasons(table, layout))
    head = "".join(f'<th scope="col">{escape(LABELS.get(column, column))}</th>' for column in rows.columns)
    shown = rows.head(_rows_printed(rows)).astype(object)
    body = "".join(
        f"<tr>{''.join(map(_cell, row, shown.columns))}</tr>" for row in shown.itertuples(index=False, name=None)
    )
    left = len(table.frame) - len(shown)
    more = f'<p class="none">{left} more rows are in xerscope.</p>' if left else ""
    grid = f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    return f'{heading}<div class="scroll">{grid}</div>{more}'


def _chart(figure, name: str) -> str:
    # the S-curve's end labels are placed for its own height: squeezed, they overprint
    height = SCURVE_PX if figure.layout.height == SCURVE_PX else 300
    figure.update_layout(height=height, template="plotly_white")
    options = {"displayModeBar": False, "responsive": True}
    return figure.to_html(full_html=False, include_plotlyjs=False, config=options, div_id=f"chart-{name}")


def _written(text: str) -> str:
    """Return the planner's own words, set apart from the calculated ones by a line in the margin."""
    return f'<p class="written">{escape(text.strip())}</p>' if text.strip() else ""


def _section(section: Section, layout: Layout, figures: AnyFigures) -> str:
    content = PERIODS[layout.period].contents[section.kind](figures)
    parts = [f"<h2>{escape(section.title)}</h2>", *(f"<p>{escape(words)}</p>" for words in content.paragraphs)]
    if content.chart is not None:
        parts.append(_chart(content.chart, section.kind))
    parts += [_table(table, layout) for table in content.tables]
    if content.source:
        parts.append(f'<p class="source">Source: {escape(content.source)}</p>')
    return f"<section>{''.join(parts)}{_written(section.text)}</section>"


def _is_printed(section: Section) -> bool:
    """Return whether the section prints: an empty text section is a reminder for the planner, not a heading."""
    return section.kind != "text" or bool(section.text.strip())


def _headline(period: Period, figures: AnyFigures) -> str:
    cards = (
        f"<div><span>{escape(label)}</span><b>{escape(value)}</b><span>{escape(before)}</span></div>"
        for label, value, before in period.headline(figures)
    )
    return f'<div class="headline">{"".join(cards)}</div>'


def _baseline_line(figures: AnyFigures) -> str:
    """Say what the SPI is measured against: the baseline's label and kind, one alone, or that there is none."""
    label, kind = figures.baseline, figures.baseline_kind
    if kind == KIND_TEXT[KIND_NONE]:
        return kind
    named = f"{label} ({kind})" if label and kind else label or kind
    return f"baseline: {named}" if named else ""


def _earlier_baselines_line(figures: AnyFigures) -> str:
    """Say which earlier SPI is read on a doubtful baseline or on planned dates; empty when none is."""
    found = "; ".join(f"{words} ({', '.join(map(format_date, dates))})" for words, dates in figures.earlier_baselines)
    return f"SPI of earlier updates: {found}" if found else ""


def _context(figures: AnyFigures) -> str:
    before = figures.start_date if isinstance(figures, MonthFigures) else figures.previous_date
    parts = [
        figures.project,
        f"{figures.month:%B %Y}" if isinstance(figures, MonthFigures) else "",
        f"status date {format_date(figures.data_date)}",
        f"compared with {format_date(before)}",
        _baseline_line(figures),
        _earlier_baselines_line(figures),
    ]
    return " · ".join(escape(part) for part in parts if part)


def _footer(figures: AnyFigures) -> str:
    files = f"Read from {' and '.join(figures.sources)}. " if all(figures.sources) else "Names replaced. "
    return escape(f"{files}Text beside a blue line was written by the planner; the rest is calculated by xerscope.")


def render(layout: Layout, figures: AnyFigures) -> str:
    """Return the whole report: ``layout``'s printed sections filled with ``figures``, those of its period."""
    from plotly.offline import get_plotlyjs

    period = PERIODS[layout.period]
    sections = [_section(section, layout, figures) for section in layout.printed if _is_printed(section)]
    style = (resources.files("xerscope.report") / "report.css").read_text(encoding="utf-8")
    title = escape(layout.title)
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title><style>{style}</style><script>{get_plotlyjs()}</script></head><body><main>"
        f'<h1>{title}</h1><p class="context">{_context(figures)}<br>wd = working days; days lost are negative.</p>'
        f'<p class="lead">{escape(" ".join(period.summary_sentences(figures)))}</p>{_headline(period, figures)}'
        f"{_written(layout.text)}{''.join(sections)}"
        f'<p class="source">{_footer(figures)}</p></main></body></html>\n'
    )
