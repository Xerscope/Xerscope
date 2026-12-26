"""Finishes to come: what the plan asks of the next weeks, beside the most the site ever finished in as much time."""

import streamlit as st

from xerscope.analysis.against_baseline.pace import left_out_note, pace_of_project, pace_sentence
from xerscope.analysis.readings import PACE_LIMITS
from xerscope.app import ui
from xerscope.app.baselines import baseline_for, what_gives_a_baseline
from xerscope.app.cache import memo
from xerscope.app.downloads import csv_download, sources_of
from xerscope.app.state import page_header, require_store, snapshot_picker

# The three counts first, then the word that compares them, in view on a narrow screen. The CSV keeps the frame's order.
SHOWN = ["weeks", "until", "asked", "best", "baseline_most", "pace_reading", "average", "asked_ratio", "last_window",
         "asked_not_in_baseline", "already_due", "window_wd", "finished", "open_tasks", "history_wd"]  # fmt: skip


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


store = require_store()
top = st.container()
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

show_missing_baseline(store, snapshot, baseline)
show_whole_project(snapshot, baseline)
with st.expander("What this page does not say"):
    st.markdown("\n".join(f"- {limit}" for limit in PACE_LIMITS))
