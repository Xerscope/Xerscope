"""Report page, weekly or monthly: choose the sections, read them, comment on them, download it (report/)."""

import re
from collections.abc import Callable
from dataclasses import replace
from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis import builtin_standards
from xerscope.anonymize import Anonymizer, LeakError
from xerscope.app.base import ui
from xerscope.app.baseline.baselines import baseline_for, data_identity
from xerscope.app.page.cache import memo, standard_results
from xerscope.app.page.downloads import anonymous_exports, built_download, download, downloads_ready
from xerscope.app.page.state import baseline_warnings, checks_rule, page_header, require_store, snapshot_picker
from xerscope.report.figures import Results, gather
from xerscope.report.html import AnyFigures, render
from xerscope.report.layout import BUILTIN, MAX_SECTIONS, TEXT, Layout, builtin_layout, dumps_layout, loads_layout
from xerscope.report.month import MonthFigures, Span, gather_month, months, reasons_unplaced
from xerscope.report.periods import PERIODS
from xerscope.report.sections import Table
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot

TEXT_CHARS = 20_000  # the longest text a field of the report takes, about seven printed pages
DRAFTS = "report_draft"  # session key: period -> the layout being edited, with the planner's texts
DRAFTS_OF = "report_draft_of"  # the project code those drafts were written on
DRAFTS_ASIDE = "report_drafts_aside"  # project code -> the drafts of a project not loaded now
PERIOD = "report_period"  # the period shown: each keeps its own draft
PERIOD_KEPT = "report_period_kept"  # the same, kept when the page is left
SCOPE = "report"  # the widgets that edit the draft: they start afresh when its sections move
FIELDS = ("shown", "title", "text")
CHANGES_SHOWN = 20  # changes listed at once, each with its field
WORDS_NAMED = 5  # words of the schedule a refused text is told to change


def show_drafts_of(project: str) -> None:
    """Hold in ``DRAFTS`` the drafts of ``project`` only, the others put aside.

    A text written on one project must not print in the report of another, whose anonymous export does not know
    its names.
    """
    written_on = st.session_state.setdefault(DRAFTS_OF, project)
    if written_on == project:
        return
    aside = st.session_state.setdefault(DRAFTS_ASIDE, {})
    aside[written_on] = st.session_state.get(DRAFTS, {})
    st.session_state[DRAFTS] = aside.pop(project, {})
    st.session_state[DRAFTS_OF] = project
    ui.start_afresh(SCOPE)


def period() -> str:
    """Return the period of the report shown, "week" or "month"."""
    return st.session_state.setdefault(PERIOD, st.session_state.get(PERIOD_KEPT, "week"))


def field_key(index: int, name: str) -> str:
    """Return the key of the widget that edits one field of section ``index``."""
    return ui.fresh_key(SCOPE, f"{period()}:{index}:{name}")


def head_key(name: str) -> str:
    """Return the key of the widget that edits the report's title or summary."""
    return ui.fresh_key(SCOPE, f"{period()}:{name}")


def current_draft() -> Layout:
    """Return the draft with what the widgets hold now: a text just typed is in it."""
    drafts: dict[str, Layout] = st.session_state.setdefault(DRAFTS, {})
    draft = drafts.get(period()) or builtin_layout(next(iter(BUILTIN[period()])))
    state = st.session_state
    head = {name: state[head_key(name)] for name in ("title", "text") if head_key(name) in state}
    draft = replace(draft, **head)
    for index in range(len(draft.sections)):
        typed = {name: state[field_key(index, name)] for name in FIELDS if field_key(index, name) in state}
        draft = draft.with_section(index, **typed) if typed else draft
    drafts[period()] = draft.with_reasons(reasons_typed())
    return drafts[period()]


def reason_key(change: str) -> str:
    """Return the key of the field that holds the reason of one change."""
    return head_key(f"reason:{change}")


def reasons_typed() -> dict[str, str]:
    """Return the reasons the fields of the page hold now, by change."""
    shown = [change for part in ("changes", "unplaced") for change in st.session_state.get(head_key(part), ())]
    return {change: st.session_state[reason_key(change)] for change in shown if reason_key(change) in st.session_state}


def keep_period_left() -> None:
    """Keep in its draft what was typed just before the period was changed."""
    chosen = st.session_state[PERIOD]
    st.session_state[PERIOD] = st.session_state[PERIOD_KEPT]
    current_draft()
    st.session_state[PERIOD] = chosen


def edit_draft(change: Callable[[Layout], Layout]) -> None:
    """Apply ``change`` to the draft and redraw its widgets from the result."""
    changed = change(current_draft())
    st.session_state[DRAFTS][period()] = changed
    ui.start_afresh(SCOPE)


def use_builtin() -> None:
    """Give the draft the layout picked; the texts already written are kept."""
    layout = builtin_layout(st.session_state[f"report_builtin_{period()}"])
    edit_draft(layout.keeping_texts_of)


def open_file() -> None:
    """Replace the draft with the uploaded file, or keep the reason it cannot be read."""
    upload = st.session_state["report_upload"]
    st.session_state.pop("report_error", None)
    if upload is None:
        return
    try:
        layout = loads_layout(upload.getvalue(), upload.name)
    except ValueError as error:
        st.session_state["report_error"] = str(error)
        return
    current_draft()  # keeps what was just typed in the period left
    st.session_state[PERIOD] = layout.period
    edit_draft(lambda draft: layout if layout.own_texts else layout.keeping_texts_of(draft))


def show_start() -> None:
    """Pick a layout, or open a saved file."""
    ui.section("1. Start from a layout")
    names = BUILTIN[period()]
    pick, saved = st.columns(2)
    with pick:
        st.selectbox(
            "Layout",
            options=list(names),
            format_func=names.__getitem__,
            **ui.kept(f"report_builtin_{period()}"),
            help="Picks which sections the report starts with. The complete one holds everything; Management is "
            "short; Delay follows what moved the finish.",
        )
        st.button(
            "Use this layout",
            key="report_use",
            on_click=use_builtin,
            help="Replaces the sections below by those of the layout. Your comments stay with their section.",
        )
    with saved:
        st.file_uploader(
            "Or open a file saved from this page (.toml)",
            type=["toml"],
            key="report_upload",
            on_change=open_file,
            help="Opens a layout or a draft you saved in step 4, to go on with it or to reuse it now. A file of the "
            "other period switches the page to it.",
        )
        if error := st.session_state.get("report_error"):
            st.error(f"This file was not opened. {ui.md_text(error)}")


def show_order(draft: Layout) -> None:
    """List the sections, each with its tick and its two arrows."""
    ui.section("2. Choose the sections")
    last = len(draft.sections) - 1
    for index, section in enumerate(draft.sections):
        tick, up, down = st.columns([8, 1, 1], vertical_alignment="center")
        tick.checkbox(
            ui.label_text(section.title) or "Untitled section",
            value=section.shown,
            key=field_key(index, "shown"),
            help="Ticked: the section is in the report. Its comment is kept when you untick it.",
        )
        for column, step, word in ((up, -1, "Up"), (down, 1, "Down")):
            column.button(
                word,
                key=field_key(index, word),
                disabled=index == (0 if step < 0 else last),
                on_click=edit_draft,
                args=(lambda layout, index=index, step=step: layout.moved(index, step),),
                help=f"Moves this section one place {word.lower()} in the report.",
            )
    st.button(
        "Add a text section",
        icon=":material/add:",
        key="report_add",
        disabled=len(draft.sections) >= MAX_SECTIONS,
        on_click=edit_draft,
        args=(Layout.with_new_text,),
        help="Adds a section of your own at the end: a title and a text, such as a site visit or a letter received.",
    )


def show_code_type(opening: Snapshot) -> str | None:
    """Pick the task code the slip is read by; None when ``opening``, the plan worked to, has none or none is picked."""
    code_types = list(dict.fromkeys(opening.code_values["code_type"]))
    if not code_types:
        st.caption("The earlier update assigns no task code: the slip cannot be read by discipline or contractor.")
        return None
    return st.selectbox(
        "Read the slip by",
        code_types,
        index=None,
        placeholder="Pick a task code",
        **ui.kept("report_code_type"),
        help="Picks the task code that says who carries each task, such as a discipline or a contractor. It fills "
        "the section Slip by task code.",
    )


def comment_box(index: int, text: str, kind: str) -> None:
    """Show the box of one section's comment, or of a text section's text."""
    st.text_area(
        "Your text" if kind == TEXT else "Your comment",
        value=text,
        key=field_key(index, "text"),
        placeholder="Left empty, the section is not printed." if kind == TEXT else "Optional",
        max_chars=TEXT_CHARS,
        help="Printed in the report beside a blue line, so the reader sees that you wrote it.",
    )


def changes_shown(count: int) -> range:
    """Return the places of the changes to show, ``CHANGES_SHOWN`` at a time; pick which when there are more."""
    pages = {f"{first + 1} to {min(first + CHANGES_SHOWN, count)}": first for first in range(0, count, CHANGES_SHOWN)}
    if len(pages) == 1:
        return range(count)
    picked = st.selectbox(
        f"Changes shown, of {count}",
        list(pages),
        **ui.kept(head_key("changes_page")),
        help="Picks which changes are listed below. The reasons already typed are kept.",
    )
    return range(pages[picked], min(pages[picked] + CHANGES_SHOWN, count))


def show_reasons(table: Table, draft: Layout) -> None:
    """Show the changes of the month, each with a field for its reason."""
    if table.frame.empty:
        st.caption(table.empty)
        return
    ui.reading_popover(table.key)
    reasons, shown = dict(draft.reasons), changes_shown(len(table.frame))
    st.session_state[head_key("changes")] = [table.change_names[place] for place in shown]
    for place in shown:
        row, change = table.frame.iloc[place], table.change_names[place]
        who = f"{row['task_code']} {row['task_name']}: " if row["task_code"] else ""
        moved = f", {row['before'] or '–'} to {row['after'] or '–'}"
        st.text_input(
            ui.label_text(f"{row['data_date']:%d %b} · {who}{row['change']}{moved}"),
            value=reasons.get(change, ""),
            key=reason_key(change),
            placeholder="Why was it changed?",
            max_chars=TEXT_CHARS,
            help="Printed in the report beside this change.",
        )


def show_unplaced(reasons: list[tuple[str, str]]) -> None:
    """Show the reasons no change bears any more, to copy to their change or to delete; the first ones when many."""
    if not reasons:
        return
    ui.block("Reasons written for an earlier version of a file")
    st.caption(
        f"{len(reasons)} not printed: the changes of that week are no longer the same. Copy each one to its change "
        "above, or empty it to delete it."
    )
    st.session_state[head_key("unplaced")] = [change for change, _reason in reasons[:CHANGES_SHOWN]]
    for change, reason in reasons[:CHANGES_SHOWN]:
        st.text_input(
            ui.label_text(re.sub(r" \d+/\d+( #[0-9a-f]{4})? ", " · ", change)),
            value=reason,
            key=reason_key(change),
            placeholder="Emptied: deleted",
            max_chars=TEXT_CHARS,
            help="Kept in your draft, not printed in the report. Empty it to delete it.",
        )


def show_table(table: Table, draft: Layout) -> None:
    """Show one table of a section."""
    if table.heading:
        ui.block(table.heading)
    if table.change_names:
        show_reasons(table, draft)
        return
    weeks = [column for column in table.frame.columns if column not in ui.COLUMNS]  # by code value: one per week
    ui.table(
        table.frame,
        key=table.key,
        reading=table.key,
        empty=table.empty,
        max_height=ui.TABLE_SHORT,
        overrides={column: st.column_config.NumberColumn(column, format="%+.1f") for column in weeks},
    )


def show_section(index: int, draft: Layout, figures: AnyFigures) -> None:
    """Show one section as the report prints it, with its title and comment to edit."""
    section = draft.sections[index]
    content = PERIODS[draft.period].contents[section.kind](figures)
    with st.container(border=True):
        st.text_input(
            "Section title",
            value=section.title,
            key=field_key(index, "title"),
            max_chars=TEXT_CHARS,
            help="The heading of this section in the report. Type over it to rename the section.",
        )
        for words in content.paragraphs:
            st.markdown(ui.md_text(words))
        if content.chart is not None:
            ui.chart(content.chart)
        for table in content.tables:
            show_table(table, draft)
        if isinstance(figures, MonthFigures) and section.kind == "changes":
            show_unplaced(reasons_unplaced(figures, draft.reasons))
        comment_box(index, section.text, section.kind)


def show_report(draft: Layout, figures: AnyFigures) -> None:
    """Show the report as it stands, every title and comment open to editing."""
    ui.section("3. Read and comment")
    st.text_input(
        "Report title",
        value=draft.title,
        key=head_key("title"),
        max_chars=TEXT_CHARS,
        help="The title at the top of the report. Type over it, for instance to add the week number.",
    )
    written = PERIODS[draft.period]
    st.markdown(ui.md_text(" ".join(written.summary_sentences(figures))))
    ui.kpis([(label, value, None, before) for label, value, before in written.headline(figures)])
    st.text_area(
        "Your summary",
        value=draft.text,
        key=head_key("text"),
        placeholder="Optional: two or three sentences for the reader in a hurry",
        max_chars=TEXT_CHARS,
        help="Printed under the four main figures, before the first section.",
    )
    for index, section in enumerate(draft.sections):
        if section.shown:
            show_section(index, draft, figures)


def checked(layout: Layout, anonymous: Anonymizer) -> Layout:
    """Return ``layout`` when the planner's texts name nothing of the files; refuse it otherwise.

    The refusal names the first words ``names_in`` found: the planner's own, shown on the page only.
    """
    texts = list(layout.own_words)
    read = zip(texts, anonymous.names_in(texts), strict=True)
    refused = [names for text, names in read if names or anonymous.leaks([text])]
    if not refused:
        return layout
    named = list(dict.fromkeys(name for names in refused for name in names))
    words = ", ".join(map(ui.md_text, named[:WORDS_NAMED]))
    raise LeakError(
        f"Not written: {len(refused)} of your titles or comments hold a name, a code or a file name of the schedule. "
        + (f"Words to change: {words}. " if words else "")
        + "Reword them, or turn off Anonymous exports in the sidebar."
    )


def save_file(name: str, label: str, layout: Layout, why: str) -> None:
    """Offer a layout as a file that step 1 opens."""
    download(
        label,
        f"report_{name}.toml",
        "application/toml",
        lambda: dumps_layout(layout).encode("utf-8"),
        lambda anonymous: dumps_layout(checked(layout, anonymous)).encode("utf-8"),
        key=f"report_save_{name}",
        help_text=f"{why} Open it again in step 1.",
    )


def report_tag(draft: Layout, span: Span, code_type: str | None) -> tuple:
    """Return all that the report built depends on: when one changes, the file kept is not offered any more.

    The switch "Anonymous exports" is one of them: a file built with the real names must not outlive it (SEC-04).
    """
    return *data_identity(), anonymous_exports(), draft, span.start, span.end, code_type


def show_downloads(draft: Layout, figures: AnyFigures, span: Span) -> None:
    """Build the report on request, and save the layout or the draft to go on later."""
    ui.section("4. Download")
    if anonymous_exports():
        st.caption(
            "Anonymous exports is on (sidebar): Task IDs, names and code values are replaced in the report. Turn it "
            "off to send the report to someone who works on the project."
        )
    stamp = ui.stamp(figures.data_date)
    built_download(
        "report_built",
        report_tag(draft, span, figures.code_type),
        "Build the report",
        "Download the report (HTML)",
        f"schedule_report_{draft.period}_{stamp}.html",
        "text/html",
        lambda: render(draft, figures).encode("utf-8"),
        lambda anonymous: render(
            checked(draft, anonymous), PERIODS[draft.period].without_names(figures, anonymous.frame)
        ).encode("utf-8"),
        None,
        key="report_download",
        build_key="report_build",
        icon=":material/description:",
        help_text="Writes the report as one file that opens in any browser, without internet. Build it again after "
        "a change.",
        spinner="Writing the report…",
    )
    if not downloads_ready():
        st.caption("Build the report first: the two files below it, to save your work, then show here.")
        return
    save_file("draft", "Save my draft (.toml)", draft, "Keeps the sections and your texts, to go on later.")
    save_file(
        "layout",
        "Save the layout (.toml)",
        draft.without_texts(),
        f"Keeps the sections only, to reuse each {draft.period}.",
    )


def pick_month(store: SnapshotStore) -> Span | None:
    """Pick the month of the report; None, and why, when no month holds two updates to compare."""
    spans = {str(span.month): span for span in months(store)}
    if not spans:
        st.info("A monthly report compares two updates of a month, or one with the update before it: load more files.")
        return None
    picked = st.selectbox(
        "Month",
        list(spans)[::-1],
        format_func=lambda name: f"{spans[name].month:%B %Y}",
        **ui.kept("report_month"),
        help="Picks the month. It runs from the last update before the month to its last one, read week by week. A "
        "status date on the 1st closes the month before.",
    )
    return spans[picked]


def pick_week(store: SnapshotStore) -> Span | None:
    """Pick the update of the report, read against the one before it; None, and why, for the first."""
    index = store.labels.index(snapshot_picker(store, "Update", key="report_snap").label)
    if index == 0:
        with top:
            page_header("Report", store, store.first)
        st.info("Pick an update after the first: the report needs the one before it.")
        return None
    return Span(pd.NaT, index - 1, index)


def both_results(store: SnapshotStore, span: Span) -> Results:
    """Return the checks of the last update of the period, then of the one it is compared with."""
    old, new = store[span.start], store[span.end]
    return {
        standard.name: (standard_results(standard, new, store), standard_results(standard, old, store))
        for standard in builtin_standards().values()
    }


def read_period(store: SnapshotStore, span: Span, code_type: str | None) -> AnyFigures:
    """Return the figures of the period; a report on an earlier update ignores the later ones."""
    new = store[span.end]
    results, own = both_results(store, span), partial(baseline_for, link=False)
    key = ("report", period(), store[span.start].label, new.label, code_type)
    if period() == "month":
        with st.spinner("Reading the month week by week…"):
            return memo(key, gather_month, store, results, own, code_type, span)
    return memo(key, gather, SnapshotStore(list(store)[: span.end + 1]), results, own, code_type)


store = require_store()
show_drafts_of(store[len(store) - 1].project_code)  # the latest update's: next week's file keeps the drafts
top = st.container()
if len(store) < 2:
    with top:
        page_header("Report", store)
    st.info("A report compares an update with the one before it: load at least two.")
    st.stop()
period()  # the choice kept from the last visit, before the widget is drawn
st.radio(
    "Period",
    ["week", "month"],
    format_func=str.capitalize,
    horizontal=True,
    key=PERIOD,
    on_change=keep_period_left,
    help="Picks a weekly or a monthly report. Each keeps its own sections and comments: changing it loses nothing.",
)
st.session_state[PERIOD_KEPT] = period()
span = pick_month(store) if period() == "month" else pick_week(store)
if span is None:
    st.stop()
new = store[span.end]
baseline = baseline_for(new)
with top:
    page_header(
        "Report",
        store,
        new,
        lead="Build the report of a week or a month: choose the sections, read the figures, add your comments, "
        "download it.",
        baseline=baseline,
        rule=checks_rule(baseline),
    )
    baseline_warnings(new, baseline)

code_type = show_code_type(store[span.start])
figures = read_period(store, span, code_type)
draft = current_draft()
show_start()
show_order(draft)
show_report(draft, figures)
show_downloads(draft, figures, span)
