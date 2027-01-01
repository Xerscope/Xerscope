from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis.schedule.baseline import renumbered_by_guid
from xerscope.analysis.schedule.task_filters import rows_of_tasks, search_mask
from xerscope.analysis.updates.changelog import (
    category_totals,
    changelog,
    forecast_finish,
    headline_counts,
    summary,
    weekly_change_counts,
    weekly_change_matrix,
)
from xerscope.app.base import ui
from xerscope.app.base.session import counted
from xerscope.app.baseline.baselines import baseline_for_checks
from xerscope.app.page.ask_field import asked_of_update
from xerscope.app.page.cache import memo
from xerscope.app.page.downloads import ANONYMOUS_HELP, csv_download, sources_of
from xerscope.app.page.state import open_in_gantt, page_header, require_store

SEARCH_COLUMNS = ["task_code", "task_name", "wbs_code", "field"]


def show_kpis(log: pd.DataFrame, counts: pd.DataFrame) -> None:
    finish, shift_wd = forecast_finish(log)
    headline = headline_counts(counts)
    ui.kpis(
        [
            (
                "Forecast finish",
                ui.fmt_date(finish),
                None if shift_wd is None else ui.SHIFT_WD_FORMAT.format(shift_wd),
                f"Forecast finish between the two updates, on the project calendar. {ui.SHIFT_WD_SENTENCE}",
            ),
            ("Added / deleted", f"{headline['added']} / {headline['deleted']}"),
            ("Logic changes", headline["logic"]),
            ("Durations changed", headline["durations"]),
            ("Retroactive actuals", headline["retroactive_actuals"]),
            ("Became critical", headline["became_critical"]),
        ]
    )


def show_renumbered(old, new) -> None:
    """Say which tasks changed Task ID between the two updates: the changes read them as deleted and added."""
    pairs = memo(("renumbered", old.label, new.label), renumbered_by_guid, old, new, baseline=False)
    if pairs.empty:
        return
    sentence = f"{counted(len(pairs), 'Task ID')} changed since the update compared with: read as deleted and added."
    ui.notices([ui.Notice(sentence, f"Same GUID under a new Task ID. {ui.renumbering_listed(pairs)}")])


def show_categories(counts: pd.DataFrame, old, new) -> None:
    ui.section("Changes by category")
    ui.table(
        category_totals(counts),
        key="changelog_categories",
        reading="changelog_categories",
        empty=f"No change between {ui.md_text(old.label)} and {ui.md_text(new.label)}: no task, link, duration, "
        "date, resource or budget differs, the tasks being matched by Task ID.",
    )


def changes_asked_for(changes: pd.DataFrame, new) -> pd.DataFrame:
    """Draw the Ask field and return the changes of the tasks it keeps in ``new``, all of them without a filter."""
    asked = asked_of_update("changelog", new, baseline_for_checks(new))
    if asked is None:
        return changes
    st.caption(
        "Ask reads the tasks of the newer update. Left out of the list: the changes of the tasks deleted since, and "
        "those of no task (WBS codes, calendars, options). A relationship is listed with its successor."
    )
    return rows_of_tasks(changes, asked.rows["task_code"])


def show_all_changes(log: pd.DataFrame, counts: pd.DataFrame, old, new) -> None:
    ui.section("All changes")
    view = changes_asked_for(log[log["category"] != "Project"], new)
    category_column, change_column, search_column = st.columns([2, 3, 2])
    categories = category_column.multiselect(
        "Category",
        [name for name in log["category"].cat.categories if name != "Project"],
        placeholder="All",
        **ui.kept("cl_categories"),
        help="Keeps the changes of the picked categories (Scope, Dates, Relationships, Durations, Resources, "
        "Constraints…; the Project rows are never listed here). Empty keeps all.",
    )
    kinds = change_column.multiselect(
        "Change",
        sorted(counts["change"].unique()),
        placeholder="All",
        **ui.kept("cl_kinds"),
        help="Keeps the picked kinds of change within the categories. "
        "Use it to list one kind, such as durations changed, on its own.",
    )
    search = search_column.text_input(
        "Search",
        placeholder="ID, name or WBS",
        **ui.kept("cl_search"),
        max_chars=ui.FILTER_CHARS,
        help="Keeps the rows whose Task ID, name, WBS or field contains the text, ignoring case and accents. "
        "Use it to follow one task or one WBS branch.",
    )
    if categories:
        view = view[view["category"].isin(categories)]
    if kinds:
        view = view[view["change"].isin(kinds)]
    if search:
        view = view[search_mask(view, SEARCH_COLUMNS, search)]
    st.caption(
        f"{len(view):,} change(s) shown. Δ of a start or a finish: working days gained (+) or lost (−), a later "
        "date reads negative. Δ of the other rows: after minus before."
    )
    ui.table(
        view,
        max_height=ui.TABLE_LONG,
        key="changelog_all",
        reading="changelog_all",
        open_task=partial(open_in_gantt, snapshot=new),
        empty=f"No change to list between {ui.md_text(old.label)} and {ui.md_text(new.label)}: the Ask, Category, "
        "Change and Search filters above keep none of the log (the log itself is empty only when the two files hold "
        "the same tasks, links, dates and resources).",
    )
    csv_download(
        log,
        f"changelog_{ui.stamp(old.data_date)}_{ui.stamp(new.data_date)}.csv",
        "Download changelog (CSV)",
        sources=sources_of(old, new),
        help_text=f"Downloads every change between the two updates, the filters above left aside; {ANONYMOUS_HELP}",
    )


def show_weekly(store) -> None:
    with st.expander("Every week, side by side"):
        weekly = memo(("changelog_weekly",), weekly_change_counts, store, baseline=False)
        wide = weekly_change_matrix(weekly)
        ui.table(
            wide,
            max_height=ui.TABLE_LONG,
            key="changelog_weekly",
            reading="changelog_weekly",
            empty="No change was recorded between any two consecutive updates of the series.",
        )


store = require_store()
top = st.container()
if len(store) < 2:
    with top:
        page_header("Changelog", store)
    st.info("Load at least two XER files to compare them.")
    st.stop()

labels = store.labels
old_column, new_column = st.columns(2)
# From is always older than To: a log read backwards shows a slip as a gain and actuals as removed
new_label = new_column.selectbox(
    "To (newer)",
    labels[1:],
    index=len(labels) - 2,
    **ui.kept("cl_new"),
    help="The later of the two updates compared; the changes are read as To minus From. "
    "Use it with From to compare any two weeks, not only consecutive ones.",
)
new_index = labels.index(new_label)
older_labels = labels[:new_index]
if st.session_state.get("cl_old") not in older_labels:
    st.session_state["cl_old"] = older_labels[-1]  # To moved before From: From follows, one update back
old_label = old_column.selectbox(
    "From (older)",
    older_labels,
    **ui.kept("cl_old"),
    help="The earlier of the two updates compared: only the updates before To are listed. The buttons below "
    "set it one, four updates back or to the first loaded.",
)


def _from(back: int | None) -> None:
    """From = ``back`` updates before To (None: the first loaded)."""
    index = labels.index(st.session_state["cl_new"])
    st.session_state["cl_old"] = labels[0 if back is None else max(index - back, 0)]


with old_column, st.container(horizontal=True, gap="small"):
    for text, back in (("Previous", 1), ("4 back", 4), ("First", None)):
        st.button(
            text,
            key=f"cl_from_{text}",
            type="secondary",
            on_click=_from,
            args=(back,),
            help="Sets From to the update before To, four updates before it, or the first loaded. "
            'Use "4 back" for a monthly reading.',
        )
old, new = store.by_label(old_label), store.by_label(new_label)
with top:
    page_header(
        "Changelog",
        store,
        new,
        lead="The differences between two XER files in tasks, durations, relationships, progress, dates, float, "
        "constraints, budgeted labor hours, resource assignments, calendars and scheduling options. Not compared: "
        "activity codes, user defined fields, WBS elements added, renamed or deleted, percent complete and "
        "duration types, planned dates, costs and expenses. Tasks are matched by Task ID.",
    )
log = memo(("changelog", old_label, new_label), changelog, old, new, baseline=False)
counts = summary(log)
show_renumbered(old, new)
show_kpis(log, counts)
show_categories(counts, old, new)
show_all_changes(log, counts, old, new)
show_weekly(store)
