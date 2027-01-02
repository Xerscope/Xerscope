from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis.against_baseline.baseline_lookahead import (
    ASKED_COLUMNS,
    LOOKAHEAD_DAYS,
    dates_asked_funnel,
    given_count,
    late_funnel,
    lookahead_reading,
)
from xerscope.analysis.readings import KPI_FORMULAS
from xerscope.analysis.schedule.wbs import tree
from xerscope.analysis.updates.progress import (
    LOOKAHEAD_HORIZONS,
    VARIANCE_COLUMNS,
    committed,
    committed_milestones,
    date_variances,
    is_missed,
    kept_count,
    lookahead_of_week,
    lookahead_series,
    missed_first,
    missed_float_reading,
    moved_variances,
    not_completed,
    ppc_counts,
    ppc_of_week,
    progress_delta,
    progress_of_code,
    progressed_tasks,
    project_progress,
    renumbered,
    rollup_delta,
    unplanned_work,
)
from xerscope.app.base import ui
from xerscope.app.base.code_picker import pick_code_filter, say_code_filter
from xerscope.app.base.columns import COLUMNS
from xerscope.app.base.session import counted
from xerscope.app.baseline.baselines import baseline_for, baseline_for_checks, what_gives_a_baseline
from xerscope.app.page.ask_field import ask_sentence, asked_funnel
from xerscope.app.page.cache import memo, ppc_by_week
from xerscope.app.page.downloads import csv_download, sources_of
from xerscope.app.page.sets import show_steps
from xerscope.app.page.state import keep_picks, open_in_gantt, page_header, require_store, show_in_gantt
from xerscope.viz.charts import PPC_TARGET, build_ppc

NOT_COMPLETED_COLUMNS = [
    "task_code",
    "task_name",
    "commitment",
    "planned_date",
    "forecast_now",
    "commitment_slip_wd",
    "pct_complete",
    "total_float_d",
    "wbs_code",
]
COMMITMENT_COLUMNS = [
    "task_code",
    "total_float_d",  # of the commitments only: the milestones' rows hold none, the table leaves it out
    "task_name",
    "commitment",
    "kept",
    "planned_date",
    "actual_date",
    "forecast_now",
    "status_now",
    "wbs_code",
    "in_update",
]
UNPLANNED_COLUMNS = ["task_code", "task_name", "status", "act_start_date", "act_end_date", "wbs_code"]
PPC_COLUMNS = [
    "data_date",
    "starts_kept",
    "starts_committed",
    "ppc_start",
    "finishes_kept",
    "finishes_committed",
    "ppc_finish",
    "kept",
    "committed",
    "ppc_week",
    "note",
]
# the status date of a week's row is the week it closes: COLUMNS calls data_date "Status date"
WEEK_ENDING = st.column_config.DateColumn("Week ending", format="YYYY-MM-DD")
# the day alone: with the hour the nine columns do not fit on a 1440 px screen; the CSV has it
COMMITMENT_DAYS = {
    column: st.column_config.DatetimeColumn(COLUMNS[column][0], format="YYYY-MM-DD", help=COLUMNS[column][2])
    for column in ("planned_date", "forecast_now")
}
VARIANCE_TABLE_COLUMNS = ["task_code", "task_name", "status", "start", "finish", *VARIANCE_COLUMNS, "wbs_code"]
WBS_COLUMNS = ["wbs_code", "progress_pts", "earned_hr_week", "actual_hr_week", "budget_hr", "activities_progressed"]
ACTIVITY_COLUMNS = [
    "task_code",
    "task_name",
    "pct_prev",
    "pct_now",
    "pct_delta",
    "earned_hr_week",
    "actual_hr_week",
    "labor_budget_hr",
    "labor_actual_hr",
    "status",
    "wbs_l1",
    "new",
    "deleted",
]


def _pct(value) -> str:
    return ui.fmt_number(value, "{:.0f} %")


def show_ppc_weeks(ppc: pd.DataFrame) -> None:
    with st.expander("Every week: counts behind the three PPC"):
        ui.table(
            ppc.sort_values("data_date", ascending=False),
            columns=PPC_COLUMNS,
            key="ppc_weeks",
            reading="ppc_weeks",
            overrides={
                "data_date": WEEK_ENDING,
                # elsewhere kept is yes / no per commitment; here the weeks' counts of starts and finishes together
                **ui.count_columns(kept="Kept (starts + finishes)", committed="Committed (starts + finishes)"),
            },
        )


LOOKAHEAD_COLUMNS_SHOWN = [
    "data_date", "horizon", "lookahead_date", "wwp", "anticipated", "ta_pct", "lookahead", "lookahead_kept", "tmr_pct",
]  # fmt: skip


def show_lookahead(week_rows: pd.DataFrame, series: pd.DataFrame) -> None:
    """Show Tasks Anticipated and Tasks Made Ready of the week, then every week's rows.

    One pair of figures per horizon the series reaches.
    """
    ui.section("Lookahead reliability")
    if week_rows.empty:
        st.caption("No earlier update reaches this week: nothing to compare.")
        return
    items = []
    for row in week_rows.itertuples():
        items.append(
            (f"TA ({row.horizon} ahead)", _pct(row.ta_pct), None, f"{row.anticipated} of {row.wwp} commitments")
        )
        items.append(
            (f"TMR ({row.horizon} ahead)", _pct(row.tmr_pct), None, f"{row.lookahead_kept} of {row.lookahead}")
        )
    ui.kpis(items, formulas=KPI_FORMULAS)
    with st.expander("Every week: counts behind TA and TMR"):
        ui.table(
            series.sort_values(["data_date", "horizon"], ascending=[False, True]),
            columns=LOOKAHEAD_COLUMNS_SHOWN,
            key="ppc_lookahead",
            reading="ppc_lookahead",
            overrides={
                "data_date": WEEK_ENDING,
                "lookahead_date": st.column_config.DateColumn("Plan read", format="YYYY-MM-DD"),
            },
        )


def show_kpis(week: pd.Series, progress: pd.Series, is_filtered: bool) -> None:
    """Show the figures of the week; ``is_filtered``: the progress is that of the tasks picked, not the project's."""
    progress_label = "Progress of the tasks picked" if is_filtered else "Project progress"
    ui.kpis(
        [
            ("PPC Start", _pct(week["ppc_start"])),
            ("PPC Finish", _pct(week["ppc_finish"])),
            ("PPC W/W−1", _pct(week["ppc_week"])),
            ("Starts kept", f"{week['starts_kept']} / {week['starts_committed']}"),
            ("Finishes kept", f"{week['finishes_kept']} / {week['finishes_committed']}"),
            (progress_label, ui.fmt_number(progress["progress_pts"], "{:+.2f} pts")),
        ],
        formulas=KPI_FORMULAS,
    )


def show_not_completed(commitments: pd.DataFrame, previous, current) -> None:
    """Show the commitments missed, rows of ``missed_first``: how many have no float left, then one row each."""
    ui.section("Not completed this week")
    st.markdown(ui.md_text(missed_float_reading(commitments)))
    missed = not_completed(commitments, current)[NOT_COMPLETED_COLUMNS]
    if missed.empty:
        return
    ui.table(
        missed,
        max_height=ui.TABLE_LONG,
        key="ppc_not_completed",
        open_task=partial(open_in_gantt, snapshot=current),
        button_above=True,
        reading="ppc_not_completed",
        overrides=COMMITMENT_DAYS,
    )
    csv_download(
        missed,
        f"not_completed_{ui.stamp(current.data_date)}.csv",
        "Download what was not completed (CSV)",
        key="ppc_not_completed_csv",
        sources=sources_of(previous, current),
    )


def show_kept(commitments: pd.DataFrame) -> None:
    """Show the commitments kept and those of the tasks deleted since, out of the count, folded."""
    rows = commitments[~is_missed(commitments)]
    with st.expander(f"Commitments kept ({kept_count(rows)})"):
        ui.table(
            rows,
            columns=COMMITMENT_COLUMNS,
            key="ppc_commitments",
            reading="ppc_commitments",
            empty="No commitment of the week was kept, and none is of a task deleted since.",
        )
    st.caption("Those made on the previous update's longest path are listed in Delay analysis, under Longest path.")
    st.page_link(
        "views/forensics.py",
        label="See Delay analysis",
        help="The page opens on the update last picked on the other pages: pick there the one read here.",
    )


def show_commitments(commitments: pd.DataFrame, week: pd.Series) -> None:
    formula = (
        f"PPC Start = {week['starts_kept']} / {week['starts_committed']} = {_pct(week['ppc_start'])}; "
        f"PPC Finish = {week['finishes_kept']} / {week['finishes_committed']} = {_pct(week['ppc_finish'])}; "
        f"PPC W/W−1 = {week['kept']} / {week['committed']} = {_pct(week['ppc_week'])}"
    )
    if isinstance(week["note"], str):
        formula += f". {week['note']}"
    ui.section("Commitments", formula)
    if not commitments.empty:
        show_kept(commitments)


def show_progress_by_wbs(wbs_progress: pd.DataFrame) -> None:
    ui.section("Progress by WBS")
    ui.table(
        wbs_progress.rename(columns={"wbs_l1": "wbs_code"}),
        columns=WBS_COLUMNS,
        key="ppc_wbs",
        reading="ppc_wbs",
        empty="No task to roll up by WBS: the progress table of the week (W−1 against W, after the code filter) "
        "holds no task.",
    )


def show_milestones_and_unplanned(milestones: pd.DataFrame, unplanned: pd.DataFrame) -> None:
    left, right = st.columns(2, gap="large")
    with left:
        ui.section(
            "Milestones committed",
            f"Read as the commitments above, out of the PPC counts: {kept_count(milestones)} kept "
            f"of {len(milestones)}. A start milestone commits its start, a finish milestone its finish.",
        )
        if milestones.empty:
            st.caption("No milestone was forecast this week.")
        else:
            ui.table(
                milestones.sort_values(["kept", "planned_date"]),
                columns=COMMITMENT_COLUMNS,
                key="ppc_milestones",
                reading="ppc_milestones",
            )
    with right:
        ui.section("Unplanned work")
        if unplanned.empty:
            st.caption("No new task started this week.")
        else:
            ui.table(
                unplanned.sort_values("act_start_date"),
                columns=UNPLANNED_COLUMNS,
                key="ppc_unplanned",
                reading="ppc_unplanned",
            )


def show_renumbered(pairs: pd.DataFrame, scope: str) -> None:
    """Name the tasks renumbered since last week; ``scope``: the words that say where, "" on a page not filtered."""
    if pairs.empty:
        return
    listed = ", ".join(f"{ui.md_text(a)} → {ui.md_text(b)}" for a, b in pairs.itertuples(index=False))
    ui.notices(
        [
            ui.Notice(
                f"{counted(len(pairs), 'Task ID')} changed since last week{scope}: their commitments leave the PPC.",
                f"Same GUID or P6 task_id under a new Task ID: deleted in W−1, new in W. {listed}",
            )
        ]
    )


def show_asked_by_baseline(store, snapshot, code_filter) -> None:
    """Show what the baseline asks for in the four weeks after ``snapshot``, or why it cannot be read."""
    ui.section("What the baseline asks for in the next four weeks")
    baseline = baseline_for(snapshot)
    if baseline is None:
        ui.need(f"No baseline for this update. {what_gives_a_baseline(snapshot, store)}.")
        return
    if snapshot.data_date is None:
        st.caption("This update has no status date: the four weeks cannot be placed.")
        return
    dates_asked = memo(("ppc_asked", snapshot.source, code_filter), dates_asked_funnel, snapshot, baseline, code_filter)
    late = memo(("ppc_late", snapshot.source, code_filter), late_funnel, snapshot, baseline, code_filter)
    _show_asked(dates_asked.rows[ASKED_COLUMNS], late, snapshot, baseline)


def _show_asked(dates_asked: pd.DataFrame, late, snapshot, baseline) -> None:
    until = snapshot.data_date + pd.Timedelta(days=LOOKAHEAD_DAYS)
    st.info(ui.md_text(lookahead_reading(dates_asked, until)), icon=":material/event_upcoming:")
    ui.kpis(_asked_cards(dates_asked))
    ui.table(
        late.rows,
        columns=ASKED_COLUMNS,
        max_height=ui.TABLE_LONG,
        key="ppc_asked",
        open_task=partial(open_in_gantt, snapshot=snapshot),
        reading="ppc_asked",
        overrides={"bl_date": st.column_config.DatetimeColumn("BL date", format="YYYY-MM-DD")},
        empty="Every start and finish the baseline asks for is done or on its date.",
    )
    with st.expander("Population, step by step"):
        open_tasks = partial(show_in_gantt, snapshot=snapshot)
        show_steps(late, key="ppc_asked_funnel", label="Asked by the baseline", open_tasks=open_tasks)
    csv_download(
        dates_asked,
        f"asked_by_baseline_{ui.stamp(snapshot.data_date)}.csv",
        "Download what the baseline asks for (CSV)",
        key="ppc_asked_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


def _asked_cards(dates_asked: pd.DataFrame) -> list[tuple]:
    starts, finishes = given_count(dates_asked, "Start"), given_count(dates_asked, "Finish")
    given = "In the current schedule by the end of the four weeks, on time or late / asked for by the baseline"
    return [
        ("Finishes within 4 weeks", f"{finishes[0]} / {finishes[1]}", None, given),
        ("Starts within 4 weeks", f"{starts[0]} / {starts[1]}", None, given),
        (
            "Already overdue",
            int(dates_asked["overdue"].sum()),
            None,
            "Starts and finishes the baseline dated before, open",
        ),
    ]


def show_progress_by_activity(progress: pd.DataFrame, previous, current) -> None:
    ui.section("Progress by task")
    moved = progressed_tasks(progress).sort_values("earned_hr_week", ascending=False)
    ui.table(
        moved,
        max_height=ui.TABLE_LONG,
        columns=ACTIVITY_COLUMNS,
        key="ppc_progress",
        reading="ppc_progress",
        empty="No task moved this week: none has a % complete, earned hours or actual hours different from W−1's.",
    )
    csv_download(progress, f"progress_{ui.stamp(current.data_date)}.csv", sources=sources_of(previous, current))


def show_variances(variances: pd.DataFrame, sources: list[str], current) -> None:
    ui.section("Start and finish variance")
    moved = moved_variances(variances).sort_values(VARIANCE_COLUMNS)
    ui.table(
        moved,
        max_height=ui.TABLE_LONG,
        columns=VARIANCE_TABLE_COLUMNS,
        key="ppc_variances",
        reading="ppc_variances",
        empty="No task moved against W−1 or W−2: every start and finish variance is zero or blank.",
    )
    csv_download(
        variances,
        f"variances_{ui.stamp(current.data_date)}.csv",
        "Download variances (CSV)",
        key="variances_csv",
        sources=sources,
    )


store = require_store()
top = st.container()
if len(store) < 2:
    with top:
        page_header("PPC & weekly progress", store)
    ui.notices([ui.Notice("Load at least two updates.", "The PPC compares each update with the one before.", "info")])
    st.stop()

ask_column, target_column, overdue_column, week_column = st.columns([2, 1, 1, 2], vertical_alignment="bottom")
target = target_column.number_input(
    "PPC target (%)",
    0,
    100,
    PPC_TARGET,
    step=5,
    help="The dotted line of the chart: the share of commitments kept you aim for, in percent. 80 is "
    "xerscope's default (`PPC_TARGET`); Last Planner System (PPC) sets no fixed target in the sources this "
    "repository names.",
)
# both set before their widget, not as its default: the way back from the Gantt sets the same keys
st.session_state.setdefault("ppc_overdue", True)
include_overdue = overdue_column.checkbox(
    "Include commitments late at W−1",
    key="ppc_overdue",
    help="Checked: what was already late at W−1's status date and still not done is committed for the week too. "
    "Unchecked: only the starts forecast from that date on, and the finishes forecast after it, commit.",
)
week_labels = store.labels[1:]
if st.session_state.get("ppc_week") not in week_labels:
    st.session_state["ppc_week"] = week_labels[-1]
keep_picks("ppc_overdue", "ppc_week")
week = week_column.selectbox(
    "Week ending",
    week_labels,
    key="ppc_week",
    help="The update W whose commitments are read: what W−1 forecast to start before W's status date, or to "
    "finish by it, against what W reports done. Pick a week; the first update has no W−1.",
)
week_index = store.labels.index(week)
previous, current = store[week_index - 1], store[week_index]
with top:
    page_header(
        "PPC & weekly progress",
        store,
        current,
        lead="PPC Start = of the starts update W−1 planned before W's status date, the share W shows "
        "actually started by then; PPC Finish the same for finishes planned on or before it (Last Planner: complete / "
        "planned); "
        "PPC W/W−1 = both together. Milestones and LOE left out of the counts; milestones and unplanned work "
        "listed apart. Weekly progress = actual in W minus actual in W−1.",
    )

code_filter = pick_code_filter(current)
say_code_filter(
    current,
    "Every block below counts only the tasks picked, in the update that makes each figure (W−1 for the commitments, "
    "W for the rest). In a file without this code type, no task has a value.",
)
ppc = ppc_by_week(store, include_overdue, code_filter)
planned_tasks = previous.activities if code_filter is None else code_filter.keep(previous.activities, previous)
asked = asked_funnel(
    ask_sentence(ask_column, "ppc"),
    "ppc",
    planned_tasks,
    previous,
    memo(("wbs_tree", previous.source), tree, previous, baseline=False),
    baseline_for_checks(previous),
)


def of_filter(rows: pd.DataFrame, snapshot) -> pd.DataFrame:
    return rows if code_filter is None else code_filter.keep(rows, snapshot)


def of_sentence(rows: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of the tasks the filters of Ask keep in W−1, all of them without a filter."""
    return rows if asked is None else rows[rows["task_code"].isin(asked.rows["task_code"])]


def show_scope_of_sentence(shown: pd.Series, whole: pd.Series) -> None:
    """Say what the filters of Ask hold on this page, and the PPC of the week without them."""
    st.info(
        f"The week's figures below count the tasks the filters of Ask keep, read in W−1, where the commitments were "
        f"made: PPC W/W−1 {_pct(shown['ppc_week'])} ({shown['kept']} of {shown['committed']}) against "
        f"{_pct(whole['ppc_week'])} ({whole['kept']} of {whole['committed']}) without them. Ask does not filter the "
        "chart of the weeks, the lookahead, what the baseline asks for and the unplanned work, absent from W−1.",
        icon=":material/filter_alt:",
    )


commitments = memo(
    ("ppc_commitments", week, include_overdue), committed, previous, current, include_overdue, baseline=False
)
milestones = memo(
    ("ppc_milestones", week, include_overdue), committed_milestones, previous, current, include_overdue, baseline=False
)
unplanned = memo(("ppc_unplanned", week), unplanned_work, previous, current, baseline=False)
commitments, milestones = (
    of_sentence(of_filter(commitments, previous)),
    of_sentence(of_filter(milestones, previous)),
)
unplanned = of_filter(unplanned, current)
renumbered_tasks = memo(("ppc_renumbered", week), renumbered, previous, current, baseline=False)
progress = memo(("ppc_progress", week), progress_delta, previous, current, baseline_for(current))
if code_filter is not None:
    progress = progress_of_code(progress, code_filter, previous, current)
progress = of_sentence(progress)
wbs_progress = rollup_delta(progress)
week_ppc = ppc_of_week(ppc, week_index)
if asked is not None:
    whole_ppc, week_ppc = week_ppc, pd.Series({**week_ppc, **ppc_counts(commitments)}, dtype=object)
    show_scope_of_sentence(week_ppc, whole_ppc)
is_filtered = code_filter is not None or asked is not None
show_kpis(week_ppc, project_progress(wbs_progress), is_filtered)
commitments = missed_first(commitments, current)
show_not_completed(commitments, previous, current)
show_commitments(commitments, week_ppc)
ui.section("Percent plan complete by week")
ui.chart(build_ppc(ppc, target))
show_ppc_weeks(ppc)
lookahead = memo(
    ("ppc_lookahead", include_overdue, code_filter),
    lookahead_series,
    store,
    LOOKAHEAD_HORIZONS,
    include_overdue,
    code_filter,
    baseline=False,
)
show_lookahead(lookahead_of_week(lookahead, week_index), lookahead)
show_asked_by_baseline(store, current, code_filter)
show_renumbered(renumbered_tasks, "" if code_filter is None else " in the whole project")
show_progress_by_wbs(wbs_progress)
show_milestones_and_unplanned(milestones, unplanned)
show_progress_by_activity(progress, previous, current)
variances = memo(("date_variances", week), date_variances, store, week_index, baseline=False)
variances = of_sentence(of_filter(variances, current))
before_previous = store[week_index - 2] if week_index >= 2 else None
show_variances(variances, sources_of(before_previous, previous, current), current)
