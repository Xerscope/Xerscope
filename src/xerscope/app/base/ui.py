"""Shared presentation: KPI readout, labelled tables, status colours (the page header and its
context banner are state.page_header: they read the session's choices).

Every page goes through these helpers so the app reads as one product: same readout style,
the same column names and number formats everywhere.

    ui.kpis([("Pass", 3), ("Fail", 11, None, "Checks above target")])
    ui.table(flagged)                     # labelled, formatted, technical columns hidden
"""

from __future__ import annotations

import hashlib
import os
import re
import zlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import streamlit as st

from xerscope.analysis.readings import KPI_HELP, READINGS, SECTION_CAPTIONS
from xerscope.app.base.columns import COLUMNS
from xerscope.app.base.glossary import GLOSSARY, spelled_out
from xerscope.app.base.table_filters import FILTER_HINT, FILTER_RULE, as_dates, keep_mask
from xerscope.app.base.theme import STYLE, theme_loaded
from xerscope.config import DEFAULT_SETTINGS
from xerscope.viz import gantt_assets, logic_graph_assets
from xerscope.viz.charts import STATUS, TEXT


class StatusStyle(NamedTuple):
    label: str
    tone: str  # key of the label's background in STATUS
    mark: str  # Markdown, coloured by the theme


# Check status -> style. Red / amber / green are reserved for status.
FILTER_CHARS = 200  # the longest text a filter field takes: as long as a name
STATUS_STYLE = {
    "pass": StatusStyle("Pass", "good", ":green[**PASS**]"),
    "fail": StatusStyle("Fail", "critical", ":red[**FAIL**]"),
    "info": StatusStyle("Info", "info", ":blue[**INFO**]"),
    "n/a": StatusStyle("N/A", "muted", ":gray[**N/A**]"),
    "error": StatusStyle("Error", "warning", ":orange[**ERROR**]"),
}


# The WBS Gantt (viz/gantt.js), registered once: this module is imported once per process. A
# component, not an iframe, so its colours follow the theme's --st-* variables in the browser.
# gantt_assets() holds only the html, css and js strings; mypy reads its dict[str, str] as also feeding the bool option
GANTT = st.components.v2.component("xerscope_gantt", **gantt_assets())  # type: ignore[arg-type]
# the Gantt's Trace Logic (viz/logic_graph.js), registered the same way
LOGIC_GRAPH = st.components.v2.component("xerscope_logic_graph", **logic_graph_assets())  # type: ignore[arg-type]
# what shuts the menu on a phone: a component, as deploy/Caddyfile refuses the inline script of st.html
MENU_CLOSER = st.components.v2.component(
    "xerscope_page_menu", js=Path(__file__).with_name("page_menu.js").read_text(encoding="utf-8")
)


STRICT_READINGS = "XERSCOPE_STRICT_READINGS"  # set by the tests: a figure without a reading raises


def runtime_table() -> pd.DataFrame:
    """Debug block 12: where the app runs and what Streamlit read, one row per setting."""
    import platform

    import streamlit as st_module

    fonts = ", ".join(f"{face.get('family')} ({face.get('url')})" for face in st.get_option("theme.fontFaces") or [])
    rows = [
        ("Config read", "yes" if theme_loaded() else "no — start with `xerscope app`"),
        ("Working directory (config is read here)", str(Path.cwd())),
        ("theme.font", str(st.get_option("theme.font"))),
        ("theme.fontFaces", fonts or "none"),
        ("server.enableStaticServing (fonts folder)", str(st.get_option("server.enableStaticServing"))),
        ("Fonts inlined as fallback", "no" if theme_loaded() else "yes"),
        ("Style sheet", f"{STYLE} ({STYLE.stat().st_size} bytes)"),
        ("Package", str(Path(__file__).resolve().parents[2])),
        ("Streamlit", st_module.__version__),
        ("Python", platform.python_version()),
    ]
    return pd.DataFrame(rows, columns=["setting", "value"])


ROW_HEIGHT = 33  # pixels per dataframe row, header included in HEADER_HEIGHT
HEADER_HEIGHT = 38
# Tallest a table grows before it scrolls: a table of parameters or a summary, and a list of items.
TABLE_SHORT = 420
TABLE_LONG = 640

HIDDEN = {"total_float_hr_cnt"}  # stored P6 units, kept in exports but not shown
MISSING = "–"  # written for a value that is not there: a date, a number, a cell of a table
SHIFT_WD_FORMAT = "{:+.1f} wd"  # a move of a finish, in working days, the same on every page
SHIFT_WD_SENTENCE = "Working days gained (+) or lost (−); a later finish reads negative."


_MD_SPECIAL = str.maketrans({character: "\\" + character for character in "\\`*_{}[]()#+-.!|<>~$"})


# A date in a KPI or a caption is read inside a sentence, so its month is a word ("02 Nov 2026");
# a date in a table or a chart hover is a column to compare and sort, so it stays ISO
# (2026-11-02), the order P6 shows in its own grids.
def fmt_date(timestamp, missing: str = MISSING) -> str:
    """A date for display ("02 Nov 2026"); ``missing`` stands for NaT / None."""
    return missing if pd.isna(timestamp) else f"{timestamp:%d %b %Y}"


def stamp(timestamp) -> str:
    """A date for file names and titles (2026-11-02)."""
    return f"{timestamp:%Y-%m-%d}"


def fmt_number(value, template: str = "{:.1f}", missing: str = MISSING) -> str:
    """A number for display; ``missing`` stands for NaN / None."""
    return missing if value is None or pd.isna(value) else template.format(value)


def numbers_as_text(frame: pd.DataFrame, columns: Iterable[str], missing: str = MISSING) -> tuple[pd.DataFrame, dict]:
    """``columns`` written as text in their usual format, ``missing`` for NaN: st.dataframe writes
    "None" for a missing number. Returns the frame and the column_config overrides for ``table``
    (right-aligned text under the usual label)."""
    frame = frame.copy()
    overrides = {}
    for column in columns:
        if column not in frame.columns:
            continue
        label, kind, _ = COLUMNS.get(column, (str(column).replace("_", " ").capitalize(), "", ""))
        template = PY_FORMATS.get(kind or _infer_kind(frame[column]), "{:.1f}")
        frame[column] = [fmt_number(value, template, missing) for value in frame[column]]
        overrides[column] = st.column_config.TextColumn(label, alignment="right", help=column_help(column, label))
    return frame, overrides


def blank_missing(frame: pd.DataFrame, missing: str = MISSING) -> pd.DataFrame:
    """None / NaN in the text columns written as ``missing``: st.dataframe would write "None"."""
    out = None
    for column in frame.columns:
        values = frame[column]
        if (pd.api.types.is_object_dtype(values) or pd.api.types.is_string_dtype(values)) and values.isna().any():
            out = frame.copy() if out is None else out
            out[column] = values.astype(object).where(values.notna(), missing)
    return frame if out is None else out


def chart(figure, reading: str | None = None, **kwargs) -> None:
    """A Plotly figure in the house style: no mode bar (it stays on screen on a touch screen), the
    hover text in the theme's text colour (Streamlit's Plotly theme fades it to 3.5:1).

    A "How to read" popover goes above it: the READINGS key given as ``reading``, else the one the
    builder set in the figure's layout. Under XERSCOPE_STRICT_READINGS=1 a figure with neither raises."""
    key = reading
    if key is None and figure.layout.meta:
        key = figure.layout.meta.get("reading")
    if key is None and os.environ.get(STRICT_READINGS) == "1":
        raise ValueError("A figure without a reading key: its builder sets layout.meta['reading'].")
    reading_popover(key)
    theme = getattr(st.context.theme, "type", None) or "light"
    figure.update_layout(hoverlabel=dict(font=dict(color=TEXT.get(theme, TEXT["light"]))))
    kwargs.setdefault("width", "stretch")
    st.plotly_chart(figure, config={"displayModeBar": False}, **kwargs)


def reading_popover(key: str | None) -> None:
    """A "How to read" popover with the paragraphs of ``READINGS[key]``, the empty ones left out;
    nothing when ``key`` is None. The source is shown without web addresses, as ``show_method``
    shows a check's."""
    if key is None:
        return
    reading = READINGS[key]
    paragraphs = {
        "How to read": reading.how,
        "What it means": reading.meaning,
        "What to conclude": reading.conclude,
        "Source": without_addresses(reading.source),
    }
    with st.popover("How to read", icon=":material/help:"):
        st.markdown("\n\n".join(f"**{title}.** {text}" for title, text in paragraphs.items() if text))


def table_height(rows: int, max_height: int) -> int:
    """Pixel height of a dataframe with ``rows`` rows, capped at ``max_height``."""
    return min(ROW_HEIGHT * rows + HEADER_HEIGHT, max_height)


_ADDRESS_IN_BRACKETS = re.compile(r"\s*\((?:https?://|www\.)[^\s)]*\)")
_ADDRESS = re.compile(r"(?:https?://|www\.)\S+")


def without_addresses(text: str) -> str:
    """``text`` less its web addresses, an address in brackets going with its brackets: the app
    shows no external link, and Streamlit turns a bare address into one. The addresses of the
    sources are in docs/standards.md, Sources."""
    return " ".join(_ADDRESS.sub("", _ADDRESS_IN_BRACKETS.sub("", text)).split())


# Streamlit's Markdown links a bare web or mail address by itself, escaped or not. A word joiner
# (invisible, no line break) after "http", "https", "www" or "@" keeps it from reading one.
NO_LINK = "\u2060"
_LINKED_BY_ITSELF = re.compile(r"https?(?=://)|www(?=\.)|(?<=[\w.+-])@(?=[\w-])", re.IGNORECASE)


GENERATIONS = "widget_generations"  # scope -> how many times its widgets started afresh


def fresh_key(scope: str, name: str) -> str:
    """Key of a widget of ``scope``: ``scope:name``, then ``scope:name@n`` after the n-th ``start_afresh``.

    A widget whose key outlives a reset, or a window that closed, keeps its value in the browser or
    in the server (Streamlit drops stale widgets only after a run that was not stopped by st.stop()),
    and sends it back at the next rerun. A widget under a new key starts from its own default.
    """
    generation = st.session_state.get(GENERATIONS, {}).get(scope, 0)
    return f"{scope}:{name}" if generation == 0 else f"{scope}:{name}@{generation}"


def start_afresh(scope: str) -> None:
    """Give the widgets of ``scope`` new keys (``fresh_key``) and drop what the old ones hold."""
    generations = st.session_state.setdefault(GENERATIONS, {})
    generations[scope] = generations.get(scope, 0) + 1
    for key in [key for key in st.session_state if str(key).startswith(f"{scope}:")]:
        del st.session_state[key]


def show_read_errors(target) -> None:
    """Show the errors met reading the files, one box each, in ``target`` (the sidebar or the page).

    The one place their text is made, so the sidebar and the empty page say the same.
    """
    for error in st.session_state.get("errors", []):
        target.error(md_text(error))  # the file's text: a table or column name


def md_text(value: object) -> str:
    """Text from a schedule file, shown literally inside Markdown: no link, image, emphasis
    or LaTeX ($...$) can come from an activity name or code, an address in it included."""
    unlinked = _LINKED_BY_ITSELF.sub(lambda found: found.group() + NO_LINK, str(value))
    return unlinked.translate(_MD_SPECIAL)


# What md_text escapes only to keep a line from reading as a list, heading, link target or table cell:
# harmless inside a label, past its first characters (a line starts at the label's start, "1." included).
_INERT_IN_LABEL = re.compile(r"\\(?=[-.()+!#{}|])|(?<=[A-Za-z0-9])\\(?=_[A-Za-z0-9])")


def label_text(value: object) -> str:
    """Text from a schedule file for a widget's label: ``md_text`` without the escapes that only matter elsewhere.

    The label is also the widget's accessible name (Streamlit 1.67 has no separate one), and it reads
    the escapes out: a file name keeps its hyphens, dots, brackets and inner underscores plain.
    """
    text = md_text(value)
    leading_digits = sum(1 for _ in takewhile(str.isdigit, text))

    def unescape(found: re.Match) -> str:
        """Keep the escape on the label's first characters, where a list or heading could start."""
        return found.group() if found.start() <= leading_digits else ""

    return _INERT_IN_LABEL.sub(unescape, text)


_ZERO = re.compile(r"^[+\-\u2212]?0(\.0+)?(?![\d.])")


def delta_colour(delta, colour: str) -> str:
    """st.metric's delta_color, with a change of zero ("+0 this week", "+0.0 wd") drawn neutral:
    st.metric colours it by its sign, red or green, as if something had moved."""
    return "off" if delta is not None and _ZERO.match(str(delta).strip()) else colour


def kpis(
    items: Sequence[tuple],
    formulas: Mapping[str, Mapping[str, str]] | None = None,
    helps: Mapping[str, str] = KPI_HELP,
) -> None:
    """A readout, one line per figure: (label, value[, delta[, help[, delta_color]]]). Past four
    figures the lines run in two columns. The lines are st.metric, drawn as rows by style.css.
    ``formulas`` (label -> standard -> formula, analysis/readings.py KPI_FORMULAS) opens a
    "Formulas" popover under the readout for the labels it knows. A figure given no help takes the
    one ``helps`` holds for its label (analysis/readings.py KPI_HELP); a help that depends on the
    data is given with the figure."""
    labels = tuple(str(item[0]) for item in items)
    with st.container(key=f"kpis_{zlib.crc32('|'.join(labels).encode()):08x}"):
        columns = st.columns(2, gap="large") if len(items) > 4 else [st.container()]
        per_column = -(-len(items) // len(columns))  # read down the first column, then the second
        for index, item in enumerate(items):
            _figure(columns[index // per_column], index, item, helps)
    if formulas:
        formulas_popover(labels, formulas)


def _figure(box, index: int, item: tuple, helps: Mapping[str, str]) -> None:
    """One line of a readout, drawn in ``box``: (label, value[, delta[, help[, delta_color]]])."""
    label, value, *rest = item
    delta = rest[0] if len(rest) > 0 else None
    help_ = (rest[1] if len(rest) > 1 else None) or helps.get(label)
    colour = rest[2] if len(rest) > 2 else "normal"
    help_ = "\n\n".join(part for part in (help_, spelled_out(label)) if part) or None
    delta_color = delta_colour(delta, colour)
    if delta_color == "off":
        # marked for style.css: Streamlit's neutral chip is a fixed grey, too faint on the
        # light theme, and the page's text colour replaces it
        box = box.container(key=f"kpi_off_{index}_{zlib.crc32(label.encode()):08x}")
    # delta_color is "off" or the caller's colour name; st.metric checks it, its stub lists the names
    box.metric(label, value, delta=delta, help=help_, delta_color=delta_color)  # type: ignore[arg-type]


def formulas_popover(labels: Sequence[str], formulas: Mapping[str, Mapping[str, str]]) -> None:
    """A "Formulas" popover: how each figure of the readout is computed, by standard. Nothing when
    ``formulas`` knows none of the labels."""
    known = [label for label in labels if label in formulas]
    if not known:
        return
    with st.popover("Formulas", icon=":material/function:", help="How each figure is computed, by standard"):
        for label in known:
            lines = "\n".join(f"- *{standard}* · {formula}" for standard, formula in formulas[label].items())
            st.markdown(f"**{label}**\n{lines}")


SCORE_HELP = (
    "Criteria in pass / criteria evaluated (pass + fail); info and n/a checks are not evaluated; a criterion "
    "written as several metrics (the same item) fails when one of them fails. "
    "A xerscope convention: no source defines a global score, and a failed check is a flag to read, "
    "not a verdict on the schedule."
)


def score_cards(scores: dict) -> None:
    """One card per standard: ``"<name> score"``, the share of evaluated checks that pass, then the
    count evaluated and the failed ids. A standard whose score is None is not computed yet."""
    with st.container(key="score_cards"):
        cols = st.columns(len(scores))
    for col, (name, score) in zip(cols, scores.items(), strict=True):
        label = f"{label_text(name)} score"
        help_ = "\n\n".join(part for part in (SCORE_HELP, spelled_out(label)) if part)
        if score is None:
            # a short value: a long one is cut with an ellipsis in a card
            col.metric(
                label, MISSING, delta="not computed yet", delta_color="off", delta_arrow="off", help=help_, border=True
            )
        else:
            col.metric(
                label,
                score.value,
                delta=score.detail,
                delta_color="off",
                delta_arrow="off",
                # the card cuts a long list of failed checks: the help carries the whole of it
                help="\n\n".join((help_, md_text(score.detail))),
                border=True,
            )


def _shown_pages(section: list[st.Page]) -> list[st.Page]:
    return [page for page in section if page.visibility == "visible"]  # Report, set aside, is hidden


def _page_links(box, links: Mapping[str, st.Page], current: str) -> None:
    """Write one link per page in ``box``; ``current`` in bold, and in words for a screen reader (st.page_link
    sets no aria-current; style.css hides them from the eye)."""
    for label, page in links.items():
        box.page_link(page, label=f"**{label}** *(current)*" if label == current else label)


def page_menu(sections: Mapping[str, list[st.Page]], current: st.Page) -> None:
    """Write the menu in the sidebar, the same at every width: one entry per section, which opens its first page."""
    first_pages = {name: _shown_pages(pages)[0] for name, pages in sections.items()}
    shown = next(name for name, pages in sections.items() if current in pages)
    menu = st.sidebar.container(key="page_menu")
    _page_links(menu, first_pages, shown)
    with menu:
        MENU_CLOSER(key="page_menu_closer")


def section_tabs(sections: Mapping[str, list[st.Page]], current: st.Page) -> None:
    """Write the pages of the section ``current`` is in, side by side above it; nothing for a page alone."""
    section = next(pages for pages in sections.values() if current in pages)
    tabs = {page.title: page for page in _shown_pages(section)}
    if len(tabs) > 1:
        _page_links(st.container(key="section_tabs", horizontal=True), tabs, current.title)


def glossary() -> None:
    """Every acronym of the pages, spelled out with its definition and source, in the sidebar: it
    shows on every page, including those that stop early."""
    with st.sidebar.expander("Glossary", icon=":material/menu_book:"):
        st.markdown(
            "\n".join(
                f"- **{token}**: {name}. {definition} *({source})*"
                for token, (name, definition, source) in sorted(GLOSSARY.items(), key=lambda item: item[0].lower())
            )
        )


def section(title: str, caption: str = "") -> None:
    """Write a section heading and the line under it: ``caption``, else the one of its title.

    The fixed captions are analysis/readings.py SECTION_CAPTIONS; one that depends on the data is given.
    """
    st.subheader(title)
    caption = caption or SECTION_CAPTIONS.get(title, "")
    if caption:
        st.caption(caption)


# Message boxes, one rule for every page. info: a choice the user still has to make, or a page that does
# not apply (need). warning: a result is shown but is to be read with care (``notices``). error: nothing can
# be shown, and the page stops (st.error where it stops).
def need(text: str) -> None:
    """Show ``text`` as the choice still to make, or the reason the page does not apply."""
    st.info(text)


@dataclass(frozen=True)
class Notice:
    """A message: ``sentence``, one line on what is wrong and what to do; ``why``, its cause and figures."""

    sentence: str
    why: str = ""
    level: str = "warning"  # error: not read; warning: read the figures with care; info: a choice to make


NOTICE_ICONS = {"error": ":material/error:", "warning": ":material/warning:", "info": ":material/info:"}


def notices(messages: list[Notice], target=st) -> None:
    """Show the sentence of each message, then one button that opens the reasons of them all."""
    for message in messages:
        getattr(target, message.level)(message.sentence, icon=NOTICE_ICONS[message.level])
    explained = [message for message in messages if message.why]
    if not explained:
        return
    with target.popover("Why", icon=":material/help:", help="What each message comes from, and what it changes"):
        for message in explained:
            st.markdown(f"**{message.sentence}**  \n{message.why}")


def block(title: str, caption: str = "") -> None:
    """A titled part of a section: one question of a form among several."""
    st.markdown(f"##### {title}")
    if caption:
        st.caption(caption)


def _has_time(values: pd.Series) -> bool:
    timestamps = as_dates(values).dropna()
    return bool(len(timestamps)) and bool(((timestamps.dt.hour != 0) | (timestamps.dt.minute != 0)).any())


def _infer_kind(values: pd.Series) -> str:
    """Display kind of a column that is not in COLUMNS, from its dtype."""
    if pd.api.types.is_datetime64_any_dtype(values):
        return "datetime"
    if pd.api.types.is_bool_dtype(values):
        return "bool"
    if pd.api.types.is_float_dtype(values):
        return "d1"
    if pd.api.types.is_integer_dtype(values):
        return "int"
    return "text"


NUMBER_FORMATS = {
    "d0": "%.0f",
    "d1": "%.1f",
    "d2": "%.2f",
    "d3": "%.3f",
    "h0": "%,.0f",
    "thousands": "%,d",
    "pct": "%.1f %%",
    "signed": "%+.1f",
    "int": "%d",
}
# The same formats for Python (numbers_as_text writes a column as text).
PY_FORMATS = {
    "d0": "{:.0f}",
    "d1": "{:.1f}",
    "d2": "{:.2f}",
    "d3": "{:.3f}",
    "h0": "{:,.0f}",
    "pct": "{:.1f} %",
    "signed": "{:+.1f}",
    "int": "{:.0f}",
}


def column_help(column: str, label: str) -> str | None:
    """The tooltip of a column: its sentence in COLUMNS, then the acronyms its label holds, spelled out."""
    sentence = COLUMNS.get(column, ("", "", ""))[2]
    return "\n\n".join(part for part in (sentence, spelled_out(label)) if part) or None


def _column_for(label: str, kind: str, values: pd.Series, help_: str | None):
    if kind in ("date", "datetime"):
        with_time = kind == "datetime" and _has_time(values)
        return st.column_config.DatetimeColumn(
            label, format="YYYY-MM-DD HH:mm" if with_time else "YYYY-MM-DD", help=help_
        )
    if kind in NUMBER_FORMATS:
        return st.column_config.NumberColumn(label, format=NUMBER_FORMATS[kind], help=help_)
    if kind == "bool":
        return st.column_config.CheckboxColumn(label, help=help_)
    if kind == "wide":
        return st.column_config.TextColumn(label, width="medium", help=help_)
    if kind == "wider":
        return st.column_config.TextColumn(label, width="large", help=help_)
    return st.column_config.TextColumn(label, help=help_)


def number_columns(kind: str, *names: str, **labels: str) -> dict:
    """Return the ``overrides`` of ``table`` that write columns in the ``kind`` format of NUMBER_FORMATS.

    A column of ``names`` is labelled with its field name; ``labels`` gives column=label for the others.
    """
    labelled = {**{name: name for name in names}, **labels}
    return {
        column: st.column_config.NumberColumn(label, format=NUMBER_FORMATS[kind]) for column, label in labelled.items()
    }


def count_columns(*names: str, **labels: str) -> dict:
    """Return the ``overrides`` of ``table`` that write whole-number columns as counts (see ``number_columns``)."""
    return number_columns("int", *names, **labels)


def column_config(frame: pd.DataFrame, overrides: dict | None = None, raw_labels: bool = False) -> dict:
    """Label, format and tooltip of each column. ``raw_labels`` keeps the field names as written (the XER
    field, the analysis column), for tables read beside P6: formats are unchanged and the tooltip is the
    glossary's acronyms only, since a field name can mean another thing there than in COLUMNS."""
    config: dict = {}
    for column in frame.columns:
        label, kind, _ = COLUMNS.get(column, (str(column).replace("_", " ").capitalize(), "", ""))
        if raw_labels:
            label = str(column)
            help_ = spelled_out(label) or None
        else:
            help_ = column_help(column, label)
        config[column] = _column_for(label, kind or _infer_kind(frame[column]), frame[column], help_)
    config.update(overrides or {})
    return config


# How a filter text is read is in table_filters; the kind of a column comes from COLUMNS (base/columns.py).
def filter_kind(column: str, values: pd.Series) -> str:
    """text | number | date: how a column's filter text is read."""
    kind = COLUMNS.get(column, ("", "", ""))[1] or _infer_kind(values)
    if kind in ("date", "datetime"):
        return "date"
    if kind in NUMBER_FORMATS and pd.api.types.is_numeric_dtype(values):
        return "number"
    return "text"


def filter_rows(frame: pd.DataFrame, filters: Mapping[str, str]) -> tuple[pd.DataFrame, dict[str, str]]:
    """Rows of ``frame`` that every filter keeps, and the filters that could not be read
    (column -> message). A filter that cannot be read is skipped, not applied."""
    keep = pd.Series(True, index=frame.index)
    errors: dict[str, str] = {}
    for column, raw in filters.items():
        text = (raw or "").strip()
        if not text or column not in frame.columns:
            continue
        values = frame[column]
        kind = filter_kind(column, values)
        try:
            keep &= keep_mask(kind, text, values)
        except ValueError:
            errors[column] = f"Not read as a {kind} filter. Examples: {FILTER_HINT[kind]}"
    return frame[keep], errors


def _filtered(frame: pd.DataFrame, config: dict, key: str, status: str | None) -> pd.DataFrame:
    """A popover of column filters above the table; the rows they keep."""
    prefix = f"filter:{key}:"
    labels = {
        column: (spec.get("label") if isinstance(spec, dict) else spec) or str(column)
        for column, spec in config.items()
        if column in frame.columns
    }
    active = sum(bool(st.session_state.get(prefix + str(column))) for column in frame.columns)
    title = f"Filter columns · {active}" if active else "Filter columns"
    with st.popover(title, icon=":material/filter_list:"):
        filters, statuses_picked = _filter_inputs(frame, labels, prefix, status)
        rows, errors = filter_rows(frame, filters)
        for column, message in errors.items():
            st.caption(f":red[{md_text(labels[column])}: {md_text(message)}]")
    if status is not None and statuses_picked:
        rows = rows[rows[status].map(status_label).isin(statuses_picked)]
    if len(rows) != len(frame):
        st.caption(f"{len(rows):,} of {len(frame):,} rows")
    return rows


def _filter_help(label: str, *sentences: str) -> str:
    """The tooltip of a column filter: the column's help (the acronyms its label holds), then ``sentences``."""
    return "\n\n".join(part for part in (spelled_out(label), *sentences) if part)


def _filter_inputs(
    frame: pd.DataFrame, labels: dict, prefix: str, status: str | None
) -> tuple[dict[str, str], list[str]]:
    """One input per column: a text filter, or for the status column a choice among its labels.
    Returns the texts typed, by column, and the status labels picked."""
    filters: dict[str, str] = {}
    statuses_picked: list[str] = []
    for column in frame.columns:
        label, widget_key = labels[column], prefix + str(column)
        if column == status:
            options = sorted({status_label(value) for value in frame[column].dropna()})
            help_text = _filter_help(label, FILTER_RULE)
            statuses_picked = st.multiselect(label, options, key=widget_key, placeholder="any", help=help_text)
        else:
            hint = FILTER_HINT[filter_kind(column, frame[column])]
            help_text = _filter_help(label, f"Operators: {hint}", FILTER_RULE)
            filters[column] = st.text_input(
                label, key=widget_key, placeholder=hint, help=help_text, max_chars=FILTER_CHARS
            )
    return filters, statuses_picked


def table(
    frame: pd.DataFrame,
    *,
    key: str,
    columns: Iterable[str] | None = None,
    max_height: int = 560,
    overrides: dict | None = None,
    status: str | None = None,
    raw_labels: bool = False,
    open_task: Callable[[str], None] | None = None,
    button_above: bool = False,
    pick_task: Callable[[str], None] | None = None,
    reading: str | None = None,
    empty: str | None = None,
    shown_as: dict[str, Callable] | None = None,
    **kwargs,
) -> pd.DataFrame:
    """A labelled, formatted dataframe, height following the rows up to ``max_height``; returns the rows selected in it.

    ``status`` names a pass/fail column to show as coloured labels; ``raw_labels`` keeps the
    column names as headers (see ``column_config``). A table longer than
    ``Settings.table_filter_min_rows`` gets column filters, kept under ``key``, the table's own name on its page.
    ``open_task`` (state.open_in_gantt) makes the rows selectable: a selected row's Task ID gets a
    button that opens the Gantt on it, under the table, or above it (``button_above``: a long table hides what is
    under it). ``pick_task`` makes them selectable too: selecting a row hands its
    Task ID to ``pick_task`` at once, with no button (a page's own pick). When the rows change (a filter,
    another update), the selection goes. ``reading``, a READINGS key, puts a "How to read" popover above the table.
    ``empty``, the page's sentence on what was looked for and why nothing came out, replaces the grid of a ``frame``
    without a row. ``shown_as``: see ``_drawn_values``.
    """
    reading_popover(reading)
    if empty is not None and frame.empty:
        st.caption(empty)
        return frame
    frame = shown_columns(frame, columns)
    config = column_config(frame, overrides, raw_labels)
    if len(frame) > DEFAULT_SETTINGS.table_filter_min_rows:
        frame = _filtered(frame, config, key, status)
    kwargs.setdefault("hide_index", True)
    kwargs.setdefault("height", table_height(len(frame), max_height))
    kwargs.setdefault("width", "stretch")
    kwargs.setdefault("placeholder", MISSING)  # st.dataframe writes "None" for a missing number or date
    has_tasks = "task_code" in frame.columns and not frame.empty
    linked = has_tasks and open_task is not None
    if linked:
        kwargs.update(on_select="rerun", selection_mode="single-row")
    elif has_tasks and pick_task is not None:
        picked = _picked_row(frame, _grid_key(key, frame), pick_task)
        kwargs.update(on_select=picked, selection_mode="single-row")
    data = _drawn_values(frame, status, shown_as)
    button_place = _button_place(button_above)
    event = _drawn_grid(data, frame, key, column_config=config, **kwargs)
    if linked:
        with button_place:
            _open_in_gantt_button(event, frame, key, open_task)
    return _rows_selected(event, frame)


def _drawn_values(frame: pd.DataFrame, status: str | None, shown_as: dict[str, Callable] | None):
    """What the grid draws: the ``status`` column as labels, or per column the text ``shown_as`` gives for a value.

    The filters, and a double click on the cell, still read the value itself.
    """
    if shown_as:
        return frame.style.format(shown_as)
    return status_style(frame, status) if status else frame


def shown_columns(frame: pd.DataFrame, columns: Iterable[str] | None) -> pd.DataFrame:
    """``frame`` reduced to ``columns`` when they are given, less the technical columns, a missing text as MISSING."""
    if columns is not None:
        frame = frame[[column for column in columns if column in frame.columns]]
    return blank_missing(frame.drop(columns=[column for column in HIDDEN if column in frame.columns]))


def caption_why_empty(frame: pd.DataFrame, reason: str) -> None:
    """Under a grid kept although it has no row, because its header is the information: ``reason`` it is empty."""
    if frame.empty:
        st.caption(reason)


def _rows_selected(event, shown: pd.DataFrame) -> pd.DataFrame:
    """The rows of ``shown``, the table after its filters, that the viewer selected; none without an ``event``.

    The widget keeps the number of a row selected when a filter, or another update, leaves fewer rows: a number past
    the last row selects nothing, as on the screen.
    """
    numbers = event.selection.rows if event is not None else []
    return shown.iloc[[number for number in numbers if number < len(shown)]]


def _drawn_grid(data, frame: pd.DataFrame, table_key: str, **kwargs):
    """Draw the grid of ``frame`` and return its selection event, None for a table that is only read (what
    ``st.dataframe`` returns then holds no selection). A selectable grid has the key of ``_grid_key``."""
    if kwargs.get("on_select", "ignore") == "ignore":
        st.dataframe(data, key=table_key, **kwargs)
        return None
    return st.dataframe(data, key=_grid_key(table_key, frame), **kwargs)


def _grid_key(table_key: str, frame: pd.DataFrame) -> str:
    """Key of a grid with selectable rows: ``table_key``, then a digest of the Task IDs in the order shown, or of the
    whole table when it has none (the steps of a population).

    Streamlit 1.69 keeps the number of the selected row under the grid's key when the rows change
    (``elements/arrow.py``: "selections can become orphaned when the data changes"), and that number then names
    another row, or none. Under a key of their own, other rows start with no selection.
    """
    rows = frame["task_code"] if "task_code" in frame.columns else frame
    digest = hashlib.sha256(repr(rows.to_numpy().tolist()).encode()).hexdigest()
    return f"{table_key}:{digest[:12]}"


def _picked_row(frame: pd.DataFrame, grid_key: str, pick_task: Callable[[str], None]) -> Callable[[], None]:
    """The callback of a selectable table: hands the Task ID of the row just selected to ``pick_task``.

    It runs when the selection changes, before the page is drawn again; ``frame`` is the table as it was
    shown (its filters applied), so a row number names the row the viewer clicked.
    """

    def picked() -> None:
        rows = st.session_state[grid_key].selection.rows
        if rows:
            pick_task(str(frame.iloc[rows[0]]["task_code"]))

    return picked


def _button_place(above: bool):
    """Where the button of a table goes: a place kept ``above`` a grid not drawn yet, or the flow under it."""
    return st.container() if above else nullcontext()


def _open_in_gantt_button(event, frame: pd.DataFrame, table_key: str, open_task: Callable[[str], None]) -> None:
    """Beside a table with selectable rows: a button opening the Gantt on the row selected, or the
    invitation to select one."""
    selected = _rows_selected(event, frame)
    if selected.empty:
        st.caption("Select a row: a button then opens its task in the Gantt.")
        return
    code = str(selected.iloc[0]["task_code"])
    if st.button(
        f"Open {md_text(code)} in the Gantt",
        icon=":material/view_timeline:",
        key=f"{table_key}:open",
        help="Switches to the Gantt on the selected row's task, in the update shown. "
        "Use it to see the task's bar, logic and card.",
    ):
        open_task(code)


def status_style(frame: pd.DataFrame, column: str = "status"):
    """Styler drawing the status column as labels (pass green, fail red…), capitalised."""
    out = frame.copy()
    out[column] = out[column].map(status_label)
    # white text on a STATUS colour (>= 4.5:1): a label carries its own background, so it reads the
    # same on the light and the dark theme without a redraw
    background_of_label = {style.label: STATUS[style.tone] for style in STATUS_STYLE.values()}

    def colour_cell(label: str) -> str:
        background = background_of_label.get(label)
        if background is None:
            return ""
        return f"background-color: {background}; color: #ffffff; font-weight: 600"

    return out.style.map(colour_cell, subset=[column])


def status_label(status: str) -> str:
    return STATUS_STYLE[status].label if status in STATUS_STYLE else status


def latest_names(store) -> pd.Series:
    """Latest task name of every Activity ID in any update, indexed by task_code."""
    return store.history.drop_duplicates("task_code", keep="last").set_index("task_code")["task_name"]


def code_label(names: pd.Series, task_code: str) -> str:
    """Selectbox label for an Activity ID: the code and its latest name."""
    return f"{task_code} · {names.get(task_code, '')}"
