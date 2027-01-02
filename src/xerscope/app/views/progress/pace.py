"""Completion rate: the finishes forecast in the next weeks, beside the actual and the baseline rates."""

from functools import partial

import streamlit as st

from xerscope.analysis.against_baseline.completion_rate.asked_finishes import WorkPart, finishes_asked_funnel
from xerscope.analysis.against_baseline.completion_rate.forecast_lead_times import (
    finishes_by_lead_time,
    lead_time_sentence,
    past_forecasts,
)
from xerscope.analysis.against_baseline.completion_rate.forecast_lead_times import left_out_note as lead_times_left_out
from xerscope.analysis.against_baseline.completion_rate.pace import (
    SHORT_HISTORY,
    WINDOWS_WEEKS,
    left_out_note,
    pace_by_part,
    pace_of_project,
    rates_sentence,
    short_history_note,
)
from xerscope.analysis.against_baseline.completion_rate.past_promises import (
    last_forecast_over,
    past_promises,
    promise_curves,
    promises_sentence,
)
from xerscope.analysis.against_baseline.variance_by_group import WBS_LEVEL_1
from xerscope.analysis.readings import PACE_LIMITS, PACE_LIMITS_IN_VIEW
from xerscope.app.base import ui
from xerscope.app.base.code_picker import types_to_group_by
from xerscope.app.baseline.baselines import baseline_for, what_gives_a_baseline
from xerscope.app.page.cache import memo
from xerscope.app.page.downloads import csv_download, sources_of
from xerscope.app.page.sets import show_steps
from xerscope.app.page.state import (
    keep_picks,
    open_in_gantt,
    page_header,
    require_store,
    show_in_gantt,
    snapshot_picker,
)
from xerscope.viz.charts import build_finishes_promised

# The counts compared stand before the word that compares them (docs/adr/0052). The CSV keeps the frame's order, with
# the finishes already due and the ratio to the average, which the tables leave out.
RATES = ["highest_actual_rate", "highest_baseline_rate", "pace_reading", "average_actual_rate", "actual_last_weeks",
         "forecast_not_in_baseline"]  # fmt: skip
SHOWN = ["weeks", "until", "forecast_finishes", *RATES, "weeks_wd", "finished", "open_tasks", "history_wd"]
# The floats come after the word: before it, they push it out of view on a screen 1440 px wide.
SHOWN_BY_PART = ["work_part", "forecast_finishes", "highest_actual_rate", "highest_baseline_rate", "pace_reading",
                 "no_float_left", "lowest_total_float_d", "average_actual_rate", "actual_last_weeks",
                 "forecast_not_in_baseline", "finished", "open_tasks", "history_wd"]  # fmt: skip
WHOLE_PROJECT = "The whole project"


def show_missing_baseline(store, snapshot, baseline) -> None:
    """Say why the baseline's columns are blank, and what fills them; nothing with a baseline to read."""
    if baseline is not None and not baseline.is_planned:
        return
    why = "No baseline for this update" if baseline is None else "The planned dates of this update are no baseline"
    ui.need(
        f"{why}: the page cannot say whether these finishes were planned. {what_gives_a_baseline(snapshot, store)}."
    )


def promises_of(store, snapshot, weeks: int, part: WorkPart | None):
    """Return ``past_promises``, kept for the session."""
    key = ("pace_promises", snapshot.source, weeks, part)
    return memo(key, past_promises, store, snapshot, weeks, part, baseline=False)


def show_sentence(rows, store, snapshot, weeks: int) -> None:
    """Say what the ``weeks`` picked forecast, the rates beside it, and what came of the last forecast that is over."""
    row = rows.set_index("weeks", drop=False).loc[weeks]
    said = [rates_sentence(row), last_forecast_over(promises_of(store, snapshot, weeks, None))]
    st.info(ui.md_text(" ".join(filter(None, said))), icon=":material/speed:")


def show_whole_project(rows, snapshot, baseline) -> None:
    """Show the table of the 4, 8 and 13 weeks to come (``pace_of_project``), its note, its CSV and the page beside."""
    ui.section(WHOLE_PROJECT)
    ui.table(rows, key="pace_windows", columns=SHOWN, reading="pace_windows")
    if baseline is not None and not baseline.is_planned:
        st.caption("PPC & progress counts only the finishes the baseline dates in the next four weeks.")
    note = left_out_note(snapshot)
    if note:
        st.caption(note)
    csv_download(
        rows,
        f"completion_rate_{ui.stamp(snapshot.data_date)}.csv",
        key="pace_windows_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )
    st.page_link(
        "views/ppc.py",
        label="See PPC & progress",
        help="Use it to see which of the baseline's next finishes the update gives late.",
    )


def grouping_picker(snapshot) -> str:
    """Return what the table by part is split by: WBS level 1, until one of the update's task codes is picked."""
    return st.selectbox(
        "Group by",
        [WBS_LEVEL_1, *types_to_group_by(snapshot)],
        key="pace_grouping",
        help="What the second table is split by: WBS level 1, or a task code of the update (ACTVTYPE in the file), "
        "or a text user defined field (UDFTYPE). "
        "Pick the one that says where the work is, or who does it.",
    )


def weeks_picker() -> int:
    """Return the weeks to come the page reads: 4 until others are picked, and when none are."""
    # set before the widget, not as its default: the way back from the Gantt sets the same key
    st.session_state.setdefault("pace_weeks", WINDOWS_WEEKS[0])
    weeks = st.segmented_control(
        "Weeks ahead",
        WINDOWS_WEEKS,
        format_func=lambda choice: f"{choice} weeks",
        key="pace_weeks",
        help="The weeks to come, from the status date, that the sentence, the parts, the past forecasts and the tasks "
        "below read: 4, 8 or 13. Pick more to see a ramp further ahead; 4 weeks when none are picked. The table of the "
        "past forecasts by lead time does not change with them.",
    )
    return weeks or WINDOWS_WEEKS[0]


def show_by_part(rows, snapshot, baseline, grouping: str, weeks: int) -> None:
    """Show the same comparison for each part of the work (``pace_by_part``), the least float first, and its CSV.

    The parts without enough history to compare go to one line under the table; the CSV keeps them.
    """
    ui.section("By part of the work")
    last_weeks = {"actual_last_weeks": f"actual_last_{weeks}_weeks"}  # the header names the weeks picked
    note = short_history_note(rows)
    ui.table(
        rows[rows["pace_reading"] != SHORT_HISTORY].rename(columns=last_weeks),
        key="pace_parts",
        columns=[last_weeks.get(column, column) for column in SHOWN_BY_PART],
        reading="pace_parts",
        empty="No part can be compared with its past yet."
        if note
        else "No part to show: the update holds no task but milestones and level of effort.",
    )
    if note:
        st.caption(ui.md_text(note))
    csv_download(
        rows.assign(split_by=grouping, weeks=weeks),
        f"completion_rate_by_part_{ui.stamp(snapshot.data_date)}.csv",
        "Download the parts (CSV)",
        key="pace_parts_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


def part_picker(parts: list[str], grouping: str) -> WorkPart | None:
    """Return the part of the work the past forecasts and the tasks below are read for, None for the whole project.

    Streamlit puts the first option, the whole project, in place of a part that another grouping or update lacks.
    """
    value = st.selectbox(
        "Part of the work",
        [WHOLE_PROJECT, *parts],
        key="pace_part",
        help="Whose past forecasts and tasks the two sections below show: the whole project, or one part of By part of "
        "the work. Pick a part to draw its past forecasts too.",
    )
    return None if value == WHOLE_PROJECT else WorkPart(grouping, value)


def show_past_promises(store, snapshot, baseline, weeks: int, part: WorkPart | None) -> None:
    """Show what the earlier updates forecast for their next weeks, beside what was then finished, and its CSV."""
    ui.section("Forecast against actual finishes")
    promises = promises_of(store, snapshot, weeks, part)
    if promises.empty:
        ui.need("Load an earlier update to see what it forecast.")
        return
    st.markdown(ui.md_text(promises_sentence(promises)))
    if part is not None:  # on the whole project the lines lie too close to one another to be read
        key = ("pace_promise_curves", snapshot.source, weeks, part)
        curves = memo(key, promise_curves, store, snapshot, baseline, weeks, part)
        ui.chart(build_finishes_promised(curves, snapshot.data_date), key="pace_promise_curves")
    ui.table(promises, key="pace_promises", reading="pace_promises_table")
    earlier = [update for update in store if update.data_date in set(promises["data_date"])]
    csv_download(
        promises,
        f"completion_rate_past_forecasts_{ui.stamp(snapshot.data_date)}.csv",
        "Download the past forecasts (CSV)",
        key="pace_promises_csv",
        sources=sources_of(*earlier, snapshot),
    )
    show_lead_times(store, snapshot, part, earlier)


def show_lead_times(store, snapshot, part: WorkPart | None, earlier: list) -> None:
    """Show how late the finishes the ``earlier`` updates forecast were made, by lead time, and the CSV."""
    ui.section("How late past forecast finishes were")
    key = ("pace_lead_times", snapshot.source, part)
    forecasts = memo(key, past_forecasts, store, snapshot, part, baseline=False)
    table = finishes_by_lead_time(forecasts)
    left_out = lead_times_left_out(forecasts)
    if table.empty:
        nothing = (
            "No finish to count by lead time: it takes one forecast up to 8 weeks ahead, whose forecast date is "
            "at least 28 days before this status date."
        )
        st.caption(f"{nothing} {left_out}".strip())
        return
    sentence = lead_time_sentence(table)
    if sentence:
        st.markdown(sentence)
    ui.table(table, key="pace_lead_times", reading="pace_lead_times")
    counted = (
        "Only the finishes whose forecast date is at least 28 days before this status date: each had the same four "
        "weeks to be made after that date."
    )
    st.caption(f"{counted} {left_out}".strip())
    csv_download(
        table,
        f"completion_rate_by_lead_time_{ui.stamp(snapshot.data_date)}.csv",
        "Download the lead times (CSV)",
        key="pace_lead_times_csv",
        sources=sources_of(*earlier, snapshot),
    )


def show_tasks_forecast(snapshot, weeks: int, part: WorkPart | None) -> None:
    """Show the tasks behind the number forecast, the way to the Gantt, how they were counted, and their CSV."""
    ui.section("Tasks forecast to finish")
    whose = WHOLE_PROJECT if part is None else part.value
    key = ("pace_asked", snapshot.source, weeks, part)
    funnel = memo(key, finishes_asked_funnel, snapshot, weeks, part, baseline=False)
    ui.table(
        funnel.rows,
        key="pace_asked",
        max_height=ui.TABLE_LONG,
        open_task=partial(open_in_gantt, snapshot=snapshot),
        button_above=True,
        reading="pace_asked",
        empty=f"{ui.md_text(whose)}: no open task is forecast to finish in the next {weeks} weeks, milestones and "
        "level of effort left out.",
    )
    with st.expander("Population, step by step"):
        show_steps(
            funnel,
            # a part adds a first step: under one key, the row selected for the project would name another step
            key="pace_asked_funnel" if part is None else "pace_asked_part_funnel",
            label=f"Forecast finishes, {WHOLE_PROJECT.lower() if part is None else part.value}",
            open_tasks=partial(show_in_gantt, snapshot=snapshot),
        )
    csv_download(
        funnel.rows,
        f"completion_rate_tasks_{ui.stamp(snapshot.data_date)}.csv",
        "Download the tasks (CSV)",
        key="pace_asked_csv",
        sources=sources_of(snapshot),
    )


def show_limits() -> None:
    """Show the three limits that matter first, the others folded."""
    ui.section("What this page does not say")
    st.markdown(as_list(PACE_LIMITS_IN_VIEW))
    with st.expander("Other limits"):
        st.markdown(as_list(PACE_LIMITS))


def as_list(lines: tuple[str, ...]) -> str:
    """Return ``lines`` as a Markdown list."""
    return "\n".join(f"- {line}" for line in lines)


store = require_store()
top = st.container()
update_column, grouping_column, weeks_column = st.columns([5, 4, 6])  # the three choices of weeks whole at 1000 px
with update_column:
    snapshot = snapshot_picker(store, "Update", key="pace_snap")
baseline = baseline_for(snapshot)
with top:
    page_header(
        "Completion rate",
        store,
        snapshot,
        lead="How many tasks this update forecasts to finish in the next weeks, beside what the site has finished so "
        "far. It does not say that the project will be late. "
        "An xerscope indicator, in none of P6, DCMA 14-Point and DECM.",
        baseline=baseline,
    )
if snapshot.data_date is None:
    ui.need("This update has no status date: the weeks to come cannot be placed.")
    st.stop()

with grouping_column:
    grouping = grouping_picker(snapshot)
with weeks_column:
    weeks = weeks_picker()
keep_picks("pace_grouping", "pace_weeks", "pace_part")
show_missing_baseline(store, snapshot, baseline)
rows = memo(("pace_windows", snapshot.source), pace_of_project, snapshot, baseline)
show_sentence(rows, store, snapshot, weeks)
show_whole_project(rows, snapshot, baseline)
parts = memo(("pace_parts", snapshot.source, grouping, weeks), pace_by_part, snapshot, baseline, grouping, weeks)
show_by_part(parts, snapshot, baseline, grouping, weeks)
part = part_picker(parts["work_part"].tolist(), grouping)
show_past_promises(store, snapshot, baseline, weeks, part)
show_tasks_forecast(snapshot, weeks, part)
show_limits()
