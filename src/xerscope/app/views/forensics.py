"""Delay analysis page: the half-step reading of one week and its series (analysis/updates/forensics/)."""

from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis.readings import KPI_FORMULAS
from xerscope.analysis.schedule.baseline import renumbered_by_guid
from xerscope.analysis.schedule.cpm import ScheduleError
from xerscope.analysis.updates.delay_by_code import delay_by_code, half_step_and_delays
from xerscope.analysis.updates.forensics import (
    LAST_ACTIVITY,
    LAST_TASK_CONSTRAINT,
    MANDATORY_FINISH,
    MUST_FINISH_BY,
    HalfStep,
    finish_case,
    half_step,
    half_step_series,
    longest_path_float_d,
    revisions_by_horizon,
)
from xerscope.analysis.updates.longest_path import (
    SWITCHED,
    change_counts,
    longest_path,
    longest_path_funnel,
    path_changes,
    path_churn,
    path_commitments,
)
from xerscope.analysis.updates.progress import kept_count
from xerscope.app.base import ui
from xerscope.app.base.session import counted
from xerscope.app.page.cache import (
    memo,
)
from xerscope.app.page.downloads import (
    csv_download,
    sources_of,
)
from xerscope.app.page.sets import show_steps as show_funnel_steps
from xerscope.app.page.state import (
    open_in_gantt,
    page_header,
    require_store,
    snapshot_picker,
)
from xerscope.config import DEFAULT_SETTINGS
from xerscope.viz.charts import build_half_step, build_slip_trend

CASE_TEXT = {
    LAST_ACTIVITY: "the finish is the latest early finish of the project and moves freely",
    LAST_TASK_CONSTRAINT: "a constraint of the last task keeps the finish from coming before this date: a delay "
    "of the work before it first uses that work's float, and moves the finish only past the date",
    MUST_FINISH_BY: "a Must Finish By bounds the late dates only: the finish still moves, and the float of "
    "the longest path turns negative past the date",
    MANDATORY_FINISH: "a Mandatory Finish holds the last task's date: the delay shows in the float of "
    "the longest path, not in the finish",
}


def show_case(new) -> None:
    """Say how the finish of the update is held, and what it means for the reading."""
    case, held_by = finish_case(new)
    st.caption(f"Finish held by: **{case}** ({ui.fmt_date(held_by)}). In this case {CASE_TEXT[case]}.")


def show_renumbered(old, new) -> None:
    """Say which tasks changed Task ID: the steps below read them as deleted and added."""
    pairs = memo(("renumbered", old.label, new.label), renumbered_by_guid, old, new, baseline=False)
    if pairs.empty:
        return
    sentence = f"{counted(len(pairs), 'Task ID')} changed since the update compared with: read as deleted and added."
    why = (
        "Same GUID under a new Task ID. Its work leaves the plan at the progress step and comes back "
        f"at the scope step: read the two together. {ui.renumbering_listed(pairs)}"
    )
    ui.notices([ui.Notice(sentence, why)])


def show_engine_gap(read, old, new) -> None:
    """Warn when the recalculated finish of either update is not the one P6 stored in its file."""
    if read.is_finish_reproduced:
        return
    gaps = [
        f"{ui.fmt_date(snapshot.data_date)}: recalculated {ui.fmt_date(finish)}, in the file "
        f"{ui.fmt_date(snapshot.finish_date)} ({ui.fmt_number(gap_wd, ui.SHIFT_WD_FORMAT)})"
        for snapshot, finish, gap_wd in (
            (old, read.old_finish, read.old_engine_gap_wd),
            (new, read.new_finish, read.new_engine_gap_wd),
        )
        if gap_wd != 0.0
    ]
    why = (
        "; ".join(gaps) + ". The shifts below may come from the recalculation and not from the schedule. The Schedule "
        "health page, Integrity standard, lists the dates that differ; the Debug page, block 3, the tasks where the "
        "difference starts and their form."
    )
    ui.notices([ui.Notice("The recalculated finish is not P6's: read the shifts as indications only.", why)])


def show_kpis(read, new) -> None:
    """Readout of the week; the formulas are those of analysis/quality/explain/."""
    float_d = longest_path_float_d(new)
    # without a finish there is no shift: no change is drawn, rather than "+nan wd"
    slip = None if pd.isna(read.slip_wd) else ui.SHIFT_WD_FORMAT.format(read.slip_wd)
    replanned = (
        None if pd.isna(read.replanning_wd) else f"{ui.SHIFT_WD_FORMAT.format(read.replanning_wd)} by replanning"
    )
    ui.kpis(
        [
            (
                "Finish before replanning",
                ui.fmt_date(read.finish_before_replanning),
                slip,
            ),
            (
                "Finish shown",
                ui.fmt_date(read.new_finish),
                replanned,
            ),
            ("Longest path float", ui.fmt_number(float_d, "{:.1f} wd")),
            ("Tasks matched", f"{read.matched}", f"{read.added} added, {read.deleted} deleted", None, "off"),
        ],
        formulas=KPI_FORMULAS,
    )


def show_steps(read, old, new) -> None:
    """Chart and table of the steps, the residual warning, the CSV."""
    ui.section("Step by step")
    ui.chart(build_half_step(read.steps))
    ui.table(read.steps, key="forensics_steps", reading="forensics_steps")
    if read.is_slip_beyond_period:
        sentence = f"Progress lost {abs(read.slip_wd):.1f} wd in a period of {read.period_wd:.1f} wd: check it."
        why = (
            "AACE 29R-03 3.4.K.4.g: a revision may sit in the half-step, or the lack of progress pushed work into a "
            "non-working stretch of a calendar."
        )
        ui.notices([ui.Notice(sentence, why)])
    if abs(read.residual_wd) > 0.005:
        sentence = f"{read.residual_wd:+.1f} wd of the shift are explained by no step."
        why = "An input of the recalculation that no step carries moved the finish, listed in the changelog or not."
        ui.notices([ui.Notice(sentence, why)])
    csv_download(
        read.steps,
        f"half_step_{ui.stamp(old.data_date)}_{ui.stamp(new.data_date)}.csv",
        "Download steps (CSV)",
        sources=sources_of(old, new),
    )


def show_by_code(old, new) -> None:
    """Pick a task code, then show the week's slip due to progress by value of that code."""
    ui.section("Slip by task code")
    code_types = list(dict.fromkeys(old.code_values["code_type"]))
    if not code_types:
        st.caption("The previous update assigns no task code: the slip cannot be read by code.")
        return
    code_type = st.selectbox(
        "Read the slip by",
        code_types,
        index=None,
        placeholder="Pick a task code",
        help="Picks the task code (ACTVTYPE in the file) that says who carries each task, such as a discipline or a "
        "contractor. Nothing is calculated until one is picked.",
        **ui.kept("forensics_code_type"),
    )
    if code_type is not None:
        show_code_values(old, new, code_type)


def show_code_values(old, new, code_type: str) -> None:
    """Figures, values and tasks of the slip read by ``code_type``, with the CSV of the tasks."""
    try:
        # the search of own delays reads no code: one per pair of updates, whatever codes are picked
        found = memo(("forensics_own_delays", old.label, new.label), half_step_and_delays, old, new, baseline=False)
        by_code = memo(
            ("forensics_by_code", old.label, new.label, code_type),
            delay_by_code, old, new, code_type, found, baseline=False,
        )  # fmt: skip
    except ScheduleError as error:
        ui.notices([ui.Notice("The slip cannot be read by task code.", ui.md_text(str(error)))])
        return
    ui.kpis(
        [
            ("Slip due to progress", ui.fmt_number(by_code.slip_wd, ui.SHIFT_WD_FORMAT)),
            ("Overlap between values", ui.fmt_number(by_code.overlap_wd, ui.SHIFT_WD_FORMAT)),
            ("Not attributed", ui.fmt_number(by_code.unattributed_wd, ui.SHIFT_WD_FORMAT)),
        ],
        formulas=KPI_FORMULAS,
    )
    if abs(by_code.unattributed_wd) > 0.005:
        sentence = f"{by_code.unattributed_wd:+.1f} wd of the slip are explained by no task: do not share them out."
        why = (
            "Look for actual dates rewritten since the previous update, started tasks set back to not started, a "
            "status date that went back, or a project already complete at the status date."
        )
        ui.notices([ui.Notice(sentence, why)])
    ui.table(
        by_code.values,
        key="forensics_code_values",
        reading="forensics_code_values",
        empty="No task left the plan by itself in this period.",
    )
    if by_code.tasks.empty:
        return
    ui.table(
        by_code.tasks,
        key="forensics_code_tasks",
        reading="forensics_code_tasks",
        max_height=ui.TABLE_SHORT,
        open_task=partial(open_in_gantt, snapshot=new),
    )
    csv_download(
        by_code.tasks,
        f"slip_by_code_{ui.stamp(old.data_date)}_{ui.stamp(new.data_date)}.csv",
        "Download tasks off plan (CSV)",
        sources=sources_of(old, new),
    )


def show_horizon(old, new) -> None:
    """Where the week's revisions fall: within the lookahead, where work is made ready, or beyond it."""
    weeks = DEFAULT_SETTINGS.lookahead_weeks
    horizon = memo(
        ("forensics_horizon", old.label, new.label, weeks),
        revisions_by_horizon, old, new, weeks, baseline=False,
    )  # fmt: skip
    st.caption(
        f"Where the revisions fall: on tasks starting within {weeks:g} weeks of the status date (work under "
        "way included), where a Last Planner team makes work ready, or beyond. Revisions that fall mostly "
        "beyond reshape the far plan."
    )
    ui.table(horizon, key="forensics_horizon", reading="forensics_horizon")


def show_path_commitments(old, new) -> None:
    """Show the week's commitments made on the previous update's longest path, kept or not."""
    commitments = path_commitments(old, new)
    st.caption(
        f"Commitments of the week on the previous update's longest path: {kept_count(commitments)} kept of "
        f"{len(commitments)}. PPC counts every commitment alike; a miss here can move the finish, and the "
        "progress step above gives what the week's progress as a whole did to it."
    )
    if not commitments.empty:
        ui.table(
            commitments.sort_values(["kept", "planned_date"]),
            key="forensics_path_commitments",
            reading="forensics_path_commitments",
            max_height=ui.TABLE_SHORT,
            open_task=partial(open_in_gantt, snapshot=new),
        )


def show_longest_path(old, new) -> None:
    """Tasks that entered or left the longest path since the previous update, then the table."""
    changes = path_changes(old, new)
    counts = change_counts(changes)
    ui.section(
        "Longest path",
        f"Open tasks on the longest path of this update ({longest_path(new)[1]}) against the previous one "
        f"({longest_path(old)[1]}). {counts[SWITCHED]} still open left the path: it switched away from them. "
        "AACE RP 29R-03 3.4.E.9 and SVP 2.3.B.6.",
    )
    show_funnel_steps(longest_path_funnel(new)[0], key="forensics_path_funnel")
    ui.table(
        changes,
        key="forensics_path",
        reading="forensics_path",
        max_height=ui.TABLE_SHORT,
        open_task=partial(open_in_gantt, snapshot=new),
        empty="No open task is on the longest path of either update: nothing entered, stayed on or left it.",
    )


def show_path_series(store) -> None:
    """Longest path of every update against the one before it: table, CSV."""
    churn = memo(("forensics_path_churn",), path_churn, store, baseline=False)
    ui.table(churn, key="forensics_path_churn", reading="forensics_path_churn", max_height=ui.TABLE_SHORT)
    csv_download(churn, "longest_path_churn.csv", "Download longest path (CSV)", sources=sources_of(*list(store)))


def reading_of(old, new) -> HalfStep:
    """Return the half-step reading of a pair of updates, computed once per session.

    The picked pair and the series share it.
    """
    return memo(("forensics", old.label, new.label), half_step, old, new, baseline=False)


def show_series(store) -> None:
    """Every update read against the one before it, computed on request: chart, table, CSV.

    A pair of updates takes about six recalculations, so the page opens without the series.
    """
    ui.section("Every update")
    key = ("forensics_series",)
    series = memo(key, lambda: None, keep=False, baseline=False)  # None until computed for these files
    if series is None:
        if not st.button(
            f"Compute the series on the {len(store)} updates",
            icon=":material/show_chart:",
            key="forensics_series_btn",
            help="Reads every update against the one before it, step by step, once per session. Use it to see "
            "a delay absorbed by replanning week after week; it takes from seconds to minutes on large files.",
        ):
            return
        series = memo(key, half_step_series, store, reading_of, baseline=False)
    ui.chart(build_slip_trend(series))
    ui.table(series, key="forensics_series", reading="forensics_series", max_height=ui.TABLE_SHORT)
    csv_download(series, "half_step_series.csv", "Download series (CSV)", sources=sources_of(*list(store)))


store = require_store()
top = st.container()
if len(store) < 2:
    with top:
        page_header("Delay analysis", store)
    ui.notices([ui.Notice("Load at least two updates.", "This page compares each update with the one before.", "info")])
    st.stop()

new = snapshot_picker(store, "Update", key="forensics_snap")
new_index = store.labels.index(new.label)
if new_index == 0:
    with top:
        page_header("Delay analysis", store, new)
    ui.notices([ui.Notice("Pick an update after the first.", "It is compared with the one before it.", "info")])
    st.stop()
old = store[new_index - 1]
with top:
    page_header(
        "Delay analysis",
        store,
        new,
        lead="What moved the project finish since the previous update, kind of change by kind of change: "
        "the previous plan is rescheduled with this update's progress first (the half-step schedule), then "
        "its revisions. AACE RP 29R-03 MIP 3.4, contemporaneous split (half-stepped update analysis); the "
        "baseline is not read.",
    )

try:
    read = reading_of(old, new)
except ScheduleError as error:
    ui.notices([ui.Notice("These two updates cannot be compared.", ui.md_text(str(error)), "error")])
    st.stop()
show_case(new)
show_renumbered(old, new)
show_engine_gap(read, old, new)
show_kpis(read, new)
show_steps(read, old, new)
show_by_code(old, new)
show_horizon(old, new)
show_longest_path(old, new)
show_path_commitments(old, new)
show_series(store)
show_path_series(store)
