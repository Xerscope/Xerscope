"""The report as one HTML file: opens offline in any browser, prints to PDF. Every text is escaped."""

from __future__ import annotations

from html import escape
from importlib import resources

import pandas as pd

from .figures import Figures
from .layout import Layout, Section
from .sections import CONTENTS, Table, format_date, headline, summary_sentences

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
}


def _cell(value: object) -> str:
    """One cell: dates written out, moves signed, everything else as text."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return "<td>–</td>"
    if isinstance(value, pd.Timestamp):
        return f'<td class="figure">{format_date(value)}</td>'
    if isinstance(value, float):
        return f'<td class="figure">{"0" if abs(value) < 0.05 else f"{value:+.1f}"}</td>'
    if isinstance(value, bool):
        return f"<td>{'Yes' if value else 'No'}</td>"
    return f"<td>{escape(str(value)) or '–'}</td>"


def _table(table: Table) -> str:
    heading = f"<h3>{escape(table.heading)}</h3>" if table.heading else ""
    if table.frame.empty:
        return f'{heading}<p class="none">{escape(table.empty)}</p>'
    head = "".join(f'<th scope="col">{escape(LABELS[column])}</th>' for column in table.frame.columns)
    shown = table.frame.head(ROW_LIMIT).astype(object)
    rows = "".join(f"<tr>{''.join(map(_cell, row))}</tr>" for row in shown.itertuples(index=False))
    left = len(table.frame) - len(shown)
    more = f'<p class="none">{left} more rows are in xerscope.</p>' if left else ""
    grid = f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"
    return f'{heading}<div class="scroll">{grid}</div>{more}'


def _chart(figure, name: str) -> str:
    figure.update_layout(height=300, template="plotly_white")
    options = {"displayModeBar": False, "responsive": True}
    return figure.to_html(full_html=False, include_plotlyjs=False, config=options, div_id=f"chart-{name}")


def _written(text: str) -> str:
    """Return the planner's own words, set apart from the calculated ones by a line in the margin."""
    return f'<p class="written">{escape(text.strip())}</p>' if text.strip() else ""


def _section(section: Section, figures: Figures) -> str:
    content = CONTENTS[section.kind](figures)
    parts = [f"<h2>{escape(section.title)}</h2>", *(f"<p>{escape(words)}</p>" for words in content.paragraphs)]
    if content.chart is not None:
        parts.append(_chart(content.chart, section.kind))
    parts += [_table(table) for table in content.tables]
    if content.source:
        parts.append(f'<p class="source">Source: {escape(content.source)}</p>')
    return f"<section>{''.join(parts)}{_written(section.text)}</section>"


def _is_printed(section: Section) -> bool:
    """Return whether the section prints: an empty text section is a reminder for the planner, not a heading."""
    return section.kind != "text" or bool(section.text.strip())


def _headline(figures: Figures) -> str:
    cards = (
        f"<div><span>{escape(label)}</span><b>{escape(value)}</b><span>{escape(before)}</span></div>"
        for label, value, before in headline(figures)
    )
    return f'<div class="headline">{"".join(cards)}</div>'


def _context(figures: Figures) -> str:
    parts = [
        figures.project,
        f"status date {format_date(figures.data_date)}",
        f"compared with {format_date(figures.previous_date)}",
        f"baseline: {figures.baseline}" if figures.baseline else "",
    ]
    return " · ".join(escape(part) for part in parts if part)


def _footer(figures: Figures) -> str:
    files = f"Read from {' and '.join(figures.sources)}. " if all(figures.sources) else "Names replaced. "
    return escape(f"{files}Text beside a blue line was written by the planner; the rest is calculated by xerscope.")


def render(layout: Layout, figures: Figures) -> str:
    """Return the whole report: ``layout``'s printed sections filled with ``figures``."""
    from plotly.offline import get_plotlyjs

    sections = [_section(section, figures) for section in layout.printed if _is_printed(section)]
    style = (resources.files("xerscope.report") / "report.css").read_text(encoding="utf-8")
    title = escape(layout.title)
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title><style>{style}</style><script>{get_plotlyjs()}</script></head><body><main>"
        f'<h1>{title}</h1><p class="context">{_context(figures)}<br>wd = working days; days lost are negative.</p>'
        f'<p class="lead">{escape(" ".join(summary_sentences(figures)))}</p>{_headline(figures)}'
        f"{_written(layout.text)}{''.join(sections)}"
        f'<p class="source">{_footer(figures)}</p></main></body></html>\n'
    )
