"""Finishes to come: what the plan asks of the next weeks, beside the most the site ever finished in as much time."""

from functools import partial

import streamlit as st

from xerscope.analysis.against_baseline.completion_rate.asked_finishes import WorkPart, finishes_asked_funnel
from xerscope.analysis.against_baseline.completion_rate.pace import (
    WINDOWS_WEEKS,
    left_out_note,
    pace_by_part,
    pace_of_project,
    pace_sentence,
)
from xerscope.analysis.against_baseline.completion_rate.past_promises import (
    past_promises,
    promise_curves,
    promises_sentence,
)
from xerscope.analysis.against_baseline.variance_by_group import WBS_LEVEL_1
from xerscope.analysis.readings import PACE_LIMITS
from xerscope.app.base import ui
from xerscope.app.baselines import baseline_for, what_gives_a_baseline
from xerscope.app.cache import memo
from xerscope.app.downloads import csv_download, sources_of
from xerscope.app.sets import show_steps
from xerscope.app.state import keep_picks, open_in_gantt, page_header, require_store, show_in_gantt, snapshot_picker
from xerscope.viz.charts import build_finishes_promised

# The three counts first, then the word that compares them, in view on a narrow screen. The CSV keeps the frame's order.
SHOWN = ["weeks", "until", "asked", "best", "baseline_most", "pace_reading", "average", "asked_ratio", "last_window",
         "asked_not_in_baseline", "already_due", "window_wd", "finished", "open_tasks", "history_wd"]  # fmt: skip
WHOLE_PROJECT = "The whole project"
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
    ui.section(WHOLE_PROJECT)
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


def show_by_part(rows, snapshot, baseline, grouping: str, weeks: int) -> None:
    """Show the same comparison for each part of the work (``pace_by_part``), the parts to call first, and its CSV."""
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


def part_picker(parts: list[str], grouping: str) -> WorkPart | None:
    """Return the part of the work the promises and the tasks below are read for, None for the whole project.

    Streamlit puts the first option, the whole project, in place of a part that another grouping or update lacks.
    """
    value = st.selectbox(
        "Part of the work",
        [WHOLE_PROJECT, *parts],
        key="pace_part",
        help="Whose past promises and tasks the two sections below hold: the whole project, or one row of By part of "
        "the work. Pick the part to discuss with its trade.",
    )
    return None if value == WHOLE_PROJECT else WorkPart(grouping, value)


def show_past_promises(store, snapshot, baseline, weeks: int, part: WorkPart | None) -> None:
    """Show what the earlier updates asked of their next weeks, over what was then finished, and its CSV."""
    ui.section("What past updates promised")
    promises = memo(
        ("pace_promises", snapshot.source, weeks, part), past_promises, store, snapshot, weeks, part, baseline=False
    )
    if promises.empty:
        ui.need("Load an earlier update to see what it promised.")
        return
    st.markdown(ui.md_text(promises_sentence(promises)))
    key = ("pace_promise_curves", snapshot.source, weeks, part)
    curves = memo(key, promise_curves, store, snapshot, baseline, weeks, part)
    ui.chart(build_finishes_promised(curves, snapshot.data_date), key="pace_promise_curves")
    ui.table(promises, key="pace_promises", reading="pace_promises_table")
    earlier = [update for update in store if update.data_date in set(promises["data_date"])]
    csv_download(
        promises,
        f"finishes_to_come_promises_{ui.stamp(snapshot.data_date)}.csv",
        "Download the promises (CSV)",
        key="pace_promises_csv",
        sources=sources_of(*earlier, snapshot),
    )


def show_tasks_asked(snapshot, weeks: int, part: WorkPart | None) -> None:
    """Show the tasks behind the number asked, how they were counted, the way to the Gantt, and their CSV."""
    whose = WHOLE_PROJECT if part is None else part.value
    key = ("pace_asked", snapshot.source, weeks, part)
    funnel = memo(key, finishes_asked_funnel, snapshot, weeks, part, baseline=False)
    ui.table(
        funnel.rows,
        key="pace_asked",
        max_height=ui.TABLE_LONG,
        open_task=partial(open_in_gantt, snapshot=snapshot),
        reading="pace_asked",
        empty=f"{ui.md_text(whose)}: no open task is forecast to finish in the next {weeks} weeks, milestones and "
        "level of effort left out.",
    )
    with st.expander("Population, step by step"):
        show_steps(
            funnel,
            # a part adds a first step: under one key, the row selected for the project would name another step
            key="pace_asked_funnel" if part is None else "pace_asked_part_funnel",
            label=f"Finishes asked, {WHOLE_PROJECT.lower() if part is None else part.value}",
            open_tasks=partial(show_in_gantt, snapshot=snapshot),
        )
    csv_download(
        funnel.rows,
        f"finishes_to_come_tasks_{ui.stamp(snapshot.data_date)}.csv",
        "Download the tasks (CSV)",
        key="pace_asked_csv",
        sources=sources_of(snapshot),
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
keep_picks("pace_grouping", "pace_weeks", "pace_part")
show_missing_baseline(store, snapshot, baseline)
show_whole_project(snapshot, baseline)
parts = memo(("pace_parts", snapshot.source, grouping, weeks), pace_by_part, snapshot, baseline, grouping, weeks)
show_by_part(parts, snapshot, baseline, grouping, weeks)
part = part_picker(parts["work_part"].tolist(), grouping)
show_past_promises(store, snapshot, baseline, weeks, part)
ui.section("The tasks asked for")
show_tasks_asked(snapshot, weeks, part)
with st.expander("What this page does not say"):
    st.markdown("\n".join(f"- {limit}" for limit in PACE_LIMITS))
