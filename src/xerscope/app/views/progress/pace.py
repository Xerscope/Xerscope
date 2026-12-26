"""Finishes to come: what the plan asks of the next weeks, beside the most the site ever finished in as much time."""

import streamlit as st

from xerscope.analysis.against_baseline.pace import (
    WINDOWS_WEEKS,
    left_out_note,
    pace_by_part,
    pace_of_project,
    pace_sentence,
)
from xerscope.analysis.readings import PACE_LIMITS
from xerscope.analysis.variance_by_group import WBS_LEVEL_1
from xerscope.app import ui
from xerscope.app.baselines import baseline_for, what_gives_a_baseline
from xerscope.app.cache import memo
from xerscope.app.downloads import csv_download, sources_of
from xerscope.app.state import keep_picks, page_header, require_store, snapshot_picker

# The three counts first, then the word that compares them, in view on a narrow screen. The CSV keeps the frame's order.
SHOWN = ["weeks", "until", "asked", "best", "baseline_most", "pace_reading", "average", "asked_ratio", "last_window",
         "asked_not_in_baseline", "already_due", "window_wd", "finished", "open_tasks", "history_wd"]  # fmt: skip
SHOWN_BY_PART = ["work_part", *(column for column in SHOWN if column not in ("weeks", "until", "window_wd"))]


def show_missing_baseline(store, snapshot, baseline) -> None:
    """Say why the baseline's columns are blank, and what fills them; nothing with a baseline to read."""
    if baseline is not None and not baseline.is_planned:
        return
    why = "No baseline for this update" if baseline is None else "The planned dates of this update are no baseline"
    ui.need(
        f"{why}: the page cannot say whether these finishes were planned. {what_gives_a_baseline(snapshot, store)}."
    )


def show_whole_project(snapshot, baseline) -> None:
    """Show the sentence on the next four weeks, then the table of the three windows, its note and its CSV."""
    rows = memo(("pace_windows", snapshot.source), pace_of_project, snapshot, baseline)
    st.info(ui.md_text(pace_sentence(rows)), icon=":material/speed:")
    ui.section("The whole project")
    ui.table(rows, key="pace_windows", columns=SHOWN, reading="pace_windows")
    note = left_out_note(snapshot)
    if note:
        st.caption(note)
    csv_download(
        rows,
        f"finishes_to_come_{ui.stamp(snapshot.data_date)}.csv",
        key="pace_windows_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


def grouping_picker(snapshot) -> str:
    """Return what the table by part is split by: WBS level 1, until one of the update's task codes is picked."""
    return st.selectbox(
        "Read by",
        [WBS_LEVEL_1, *dict.fromkeys(snapshot.code_values["code_type"])],
        key="pace_grouping",
        help="What the second table is split by: WBS level 1, or a task code of the update (ACTVTYPE in the file). "
        "Pick the one that says who does the work: the first row is then the trade to call.",
    )


def window_picker() -> int:
    """Return the weeks of the table by part: the first window until another is picked, and when none is."""
    # set before the widget, not as its default: the way back from the Gantt sets the same key
    st.session_state.setdefault("pace_weeks", WINDOWS_WEEKS[0])
    weeks = st.segmented_control(
        "Window",
        WINDOWS_WEEKS,
        format_func=lambda window_weeks: f"{window_weeks} weeks",
        key="pace_weeks",
        help="The weeks to come the second table reads, from the status date: 4, 8 or 13. Pick a longer one to see a "
        "ramp further ahead; 4 weeks when none is picked.",
    )
    return weeks or WINDOWS_WEEKS[0]


def show_by_part(snapshot, baseline, grouping: str, weeks: int) -> None:
    """Show the same comparison for each part of the work, the parts to call first, and its CSV."""
    rows = memo(("pace_parts", snapshot.source, grouping, weeks), pace_by_part, snapshot, baseline, grouping, weeks)
    ui.section("By part of the work")
    ui.table(
        rows,
        key="pace_parts",
        columns=SHOWN_BY_PART,
        reading="pace_parts",
        empty="No part to show: the update holds no task but milestones and level of effort.",
    )
    csv_download(
        rows.assign(split_by=grouping, weeks=weeks),
        f"finishes_to_come_by_part_{ui.stamp(snapshot.data_date)}.csv",
        "Download the parts (CSV)",
        key="pace_parts_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


store = require_store()
top = st.container()
update_column, grouping_column, window_column = st.columns([5, 4, 6])  # the three windows whole at 1000 px
with update_column:
    snapshot = snapshot_picker(store, "Update", key="pace_snap")
baseline = baseline_for(snapshot)
with top:
    page_header(
        "Finishes to come",
        store,
        snapshot,
        lead="Do the next weeks ask for more finishes than the site ever made? A plan that keeps its finish by moving "
        "late work into the coming weeks shows it here, the day the update arrives.",
        baseline=baseline,
    )
if snapshot.data_date is None:
    ui.need("This update has no status date: the weeks to come cannot be placed.")
    st.stop()

with grouping_column:
    grouping = grouping_picker(snapshot)
with window_column:
    weeks = window_picker()
keep_picks("pace_grouping", "pace_weeks")
show_missing_baseline(store, snapshot, baseline)
show_whole_project(snapshot, baseline)
show_by_part(snapshot, baseline, grouping, weeks)
with st.expander("What this page does not say"):
    st.markdown("\n".join(f"- {limit}" for limit in PACE_LIMITS))
