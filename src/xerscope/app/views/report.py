"""Report page: choose the sections, read them, comment on them, download the report (report/)."""

from collections.abc import Callable
from dataclasses import replace

import streamlit as st

from xerscope.analysis import builtin_standards
from xerscope.anonymize import Anonymizer, LeakError
from xerscope.app import ui
from xerscope.app.baselines import origin_baseline
from xerscope.app.cache import memo, standard_results
from xerscope.app.downloads import anonymous_exports, built_download, download, downloads_ready
from xerscope.app.state import RULE_ORIGIN, baseline_warnings, page_header, require_store, snapshot_picker
from xerscope.report.figures import Figures, gather, without_names
from xerscope.report.html import render
from xerscope.report.layout import BUILTIN, MAX_SECTIONS, TEXT, Layout, builtin_layout, dumps_layout, loads_layout
from xerscope.report.sections import CONTENTS, Table, headline, summary_sentences
from xerscope.store import SnapshotStore

DRAFT = "report_draft"  # session key of the layout being edited, with the planner's texts
SCOPE = "report"  # the widgets that edit it: they start afresh when its sections move
FIELDS = ("shown", "title", "text")


def field_key(index: int, name: str) -> str:
    """Return the key of the widget that edits one field of section ``index``."""
    return ui.fresh_key(SCOPE, f"{index}:{name}")


def head_key(name: str) -> str:
    """Return the key of the widget that edits the report's title or summary."""
    return ui.fresh_key(SCOPE, name)


def current_draft() -> Layout:
    """Return the draft with what the widgets hold now: a text just typed is in it."""
    draft: Layout = st.session_state.setdefault(DRAFT, builtin_layout("weekly"))
    state = st.session_state
    head = {name: state[head_key(name)] for name in ("title", "text") if head_key(name) in state}
    draft = replace(draft, **head)
    for index in range(len(draft.sections)):
        typed = {name: state[field_key(index, name)] for name in FIELDS if field_key(index, name) in state}
        draft = draft.with_section(index, **typed) if typed else draft
    st.session_state[DRAFT] = draft
    return draft


def edit_draft(change: Callable[[Layout], Layout]) -> None:
    """Apply ``change`` to the draft and redraw its widgets from the result."""
    st.session_state[DRAFT] = change(current_draft())
    ui.start_afresh(SCOPE)


def use_builtin() -> None:
    """Give the draft the layout picked; the texts already written are kept."""
    layout = builtin_layout(st.session_state["report_builtin"])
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
    edit_draft(lambda draft: layout if layout.own_texts else layout.keeping_texts_of(draft))


def show_start() -> None:
    """Pick a layout, or open a saved file."""
    ui.section("1. Start from a layout", "Your comments are kept when you change layout.")
    pick, saved = st.columns(2)
    with pick:
        st.selectbox(
            "Layout",
            options=list(BUILTIN),
            format_func=lambda name: BUILTIN[name],
            key="report_builtin",
            help="Picks which sections the report starts with. Weekly holds everything; Management is short; Delay "
            "follows what moved the finish.",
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
            help="Opens a layout or a draft you saved in step 4, to go on with it or to reuse it this week.",
        )
        if error := st.session_state.get("report_error"):
            st.error(f"This file was not opened. {ui.md_text(error)}")


def show_order(draft: Layout) -> None:
    """List the sections, each with its tick and its two arrows."""
    ui.section("2. Choose the sections", "Tick what the report prints. Up and Down change the order.")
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


def show_code_type(store: SnapshotStore, index: int) -> str | None:
    """Pick the task code the slip is read by; None when there is none or none is picked."""
    code_types = list(dict.fromkeys(store[index - 1].code_values["code_type"]))
    if not code_types:
        st.caption("The previous update assigns no task code: the slip cannot be read by discipline or contractor.")
        return None
    return st.selectbox(
        "Read the slip by",
        code_types,
        index=None,
        placeholder="Pick a task code",
        key="report_code_type",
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
        help="Printed in the report beside a blue line, so the reader sees that you wrote it.",
    )


def show_table(table: Table) -> None:
    """Show one table of a section, under its heading when it has one."""
    if table.heading:
        ui.block(table.heading)
    ui.table(table.frame, key=table.key, reading=table.key, empty=table.empty, max_height=ui.TABLE_SHORT)


def show_section(index: int, draft: Layout, figures: Figures) -> None:
    """Show one section as the report prints it, with its title and comment to edit."""
    section = draft.sections[index]
    content = CONTENTS[section.kind](figures)
    with st.container(border=True):
        st.text_input(
            "Section title",
            value=section.title,
            key=field_key(index, "title"),
            help="The heading of this section in the report. Type over it to rename the section.",
        )
        for words in content.paragraphs:
            st.markdown(ui.md_text(words))
        if content.chart is not None:
            ui.chart(content.chart)
        for table in content.tables:
            show_table(table)
        comment_box(index, section.text, section.kind)


def show_report(draft: Layout, figures: Figures) -> None:
    """Show the report as it stands, every title and comment open to editing."""
    ui.section(
        "3. Read and comment", "Titles and comments are yours. The figures are calculated: they cannot be typed over."
    )
    st.text_input(
        "Report title",
        value=draft.title,
        key=head_key("title"),
        help="The title at the top of the report. Type over it, for instance to add the week number.",
    )
    st.markdown(ui.md_text(" ".join(summary_sentences(figures))))
    ui.kpis([(label, value, None, before) for label, value, before in headline(figures)])
    st.text_area(
        "Your summary",
        value=draft.text,
        key=head_key("text"),
        placeholder="Optional: two or three sentences for the reader in a hurry",
        help="Printed under the four main figures, before the first section.",
    )
    for index, section in enumerate(draft.sections):
        if section.shown:
            show_section(index, draft, figures)


def checked(layout: Layout, anonymous: Anonymizer) -> Layout:
    """Return ``layout`` when the planner's texts name nothing of the files; refuse it otherwise."""
    if found := sum(anonymous.leaks(layout.own_words).values()):
        raise LeakError(
            f"Not written: {found} of your titles or comments hold a name, a code or a file name of the schedule. "
            "Reword them, or turn off Anonymous exports in the sidebar."
        )
    return layout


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


def show_downloads(draft: Layout, figures: Figures) -> None:
    """Build the report on request, and save the layout or the draft to go on later."""
    ui.section("4. Download", "To get a PDF: open the report in your browser, then Print, then Save as PDF.")
    if anonymous_exports():
        st.caption(
            "Anonymous exports is on (sidebar): Task IDs, names and code values are replaced in the report. Turn it "
            "off to send the report to someone who works on the project."
        )
    stamp = ui.stamp(figures.data_date)
    built_download(
        "report_built",
        (draft, figures.data_date, figures.code_type),
        "Build the report",
        "Download the report (HTML)",
        f"schedule_report_{stamp}.html",
        "text/html",
        lambda: render(draft, figures).encode("utf-8"),
        lambda anonymous: render(checked(draft, anonymous), without_names(figures, anonymous.frame)).encode("utf-8"),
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
        "Keeps the sections only, to reuse each week.",
    )


store = require_store()
top = st.container()
if len(store) < 2:
    with top:
        page_header("Report", store)
    st.info("A report compares an update with the one before it: load at least two.")
    st.stop()
new = snapshot_picker(store, "Update", key="report_snap")
new_index = store.labels.index(new.label)
if new_index == 0:
    st.info("Pick an update after the first: the report needs the one before it.")
    st.stop()
baseline = origin_baseline(store, new)
with top:
    page_header(
        "Report",
        store,
        new,
        lead="Build the report of an update: choose the sections, read the figures, add your comments, download it.",
        baseline=baseline,
        rule=RULE_ORIGIN,
    )
    baseline_warnings(new, baseline, series=True)

code_type = show_code_type(store, new_index)
read_so_far = SnapshotStore(list(store)[: new_index + 1])  # a report on an earlier update ignores the later ones
results = {
    standard.name: (standard_results(standard, new, store), standard_results(standard, store[new_index - 1], store))
    for standard in builtin_standards().values()
}
figures = memo(
    ("report", new.label, code_type),
    gather, read_so_far, results, origin_baseline(store, new, link=False), code_type,
)  # fmt: skip
draft = current_draft()
show_start()
show_order(draft)
show_report(draft, figures)
show_downloads(draft, figures)
