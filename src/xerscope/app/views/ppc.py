from functools import partial

import pandas as pd
import streamlit as st

from xerscope.analysis.baseline_lookahead import (
    ASKED_COLUMNS,
    LOOKAHEAD_DAYS,
    asked_funnel,
    given_count,
    late_funnel,
    lookahead_reading,
)
from xerscope.analysis.explain import KPI_FORMULAS
from xerscope.analysis.progress import (
    LOOKAHEAD_HORIZONS,
    VARIANCE_COLUMNS,
    committed,
    committed_milestones,
    date_variances,
    kept_count,
    lookahead_of_week,
    lookahead_series,
    moved_variances,
    ppc_of_week,
    ppc_series,
    progress_delta,
    progress_of_code,
    progressed_tasks,
    project_progress,
    renumbered,
    rollup_delta,
    unplanned_work,
)
from xerscope.app import ui
from xerscope.app.baselines import baseline_for, what_gives_a_baseline
from xerscope.app.cache import memo
from xerscope.app.code_picker import pick_code_filter
from xerscope.app.downloads import csv_download, sources_of
from xerscope.app.session import counted
from xerscope.app.sets import show_steps
from xerscope.app.state import keep_picks, open_in_gantt, page_header, require_store, show_in_gantt
from xerscope.viz.charts import PPC_TARGET, build_ppc

COMMITMENT_COLUMNS = [
    "task_code",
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
    ui.section(
        "Lookahead reliability",
        "How well the plans of the earlier updates saw this week coming (Hamzeh, Ballard & Tommelein 2012). "
        "TA: share of this week's commitments the plan of n updates before already held for it. TMR: share of "
        "what that earlier plan held for this week that was done. The sources measure one and two weeks "
        "ahead; four and eight are this project's reading.",
    )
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


def show_kpis(week: pd.Series, project_progress: pd.Series) -> None:
    ui.kpis(
        [
            (
                "PPC Start",
                _pct(week["ppc_start"]),
                None,
                "Starts kept / starts committed; n/a when nothing was due to start",
            ),
            (
                "PPC Finish",
                _pct(week["ppc_finish"]),
                None,
                "Finishes kept / finishes committed (Last Planner: complete / planned); n/a when nothing "
                "was due to finish",
            ),
            (
                "PPC W/W−1",
                _pct(week["ppc_week"]),
                None,
                "(Starts + finishes kept) / (starts + finishes committed); n/a when nothing was due",
            ),
            (
                "Starts kept",
                f"{week['starts_kept']} / {week['starts_committed']}",
                None,
                "Not started at W−1, start at W−1 on or before this status date; actual start on or before it now",
            ),
            (
                "Finishes kept",
                f"{week['finishes_kept']} / {week['finishes_committed']}",
                None,
                "Not complete at W−1, finish at W−1 on or before this status date; actual finish on or before it now",
            ),
            (
                "Project progress",
                ui.fmt_number(project_progress["progress_pts"], "{:+.2f} pts"),
                None,
                "Earned labor hours this week / budget hours (baseline hours and EV technique when a baseline is set)",
            ),
        ],
        formulas=KPI_FORMULAS,
    )


def show_commitments_and_wbs(commitments: pd.DataFrame, wbs_progress: pd.DataFrame, week: pd.Series) -> None:
    left, right = st.columns(2, gap="large")
    with left:
        formula = (
            f"PPC Start = {week['starts_kept']} / {week['starts_committed']} = {_pct(week['ppc_start'])}; "
            f"PPC Finish = {week['finishes_kept']} / {week['finishes_committed']} = {_pct(week['ppc_finish'])}; "
            f"PPC W/W−1 = {week['kept']} / {week['committed']} = {_pct(week['ppc_week'])}"
        )
        if isinstance(week["note"], str):
            formula += f". {week['note']}"
        ui.section("Commitments", formula)
        if commitments.empty:
            st.caption("Nothing was forecast to start or finish this week.")
        else:
            ui.table(
                commitments.sort_values(["kept", "commitment"]),
                columns=COMMITMENT_COLUMNS,
                key="ppc_commitments",
                reading="ppc_commitments",
            )
    with right:
        ui.section("Progress by WBS", "Points of % complete gained this week, weighted by labor hours.")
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
        ui.section(
            "Unplanned work",
            "Tasks absent from W−1 with an actual start on or before this status date: done outside "
            "W−1's plan, out of the PPC counts.",
        )
        if unplanned.empty:
            st.caption("No new task started this week.")
        else:
            ui.table(
                unplanned.sort_values("act_start_date"),
                columns=UNPLANNED_COLUMNS,
                key="ppc_unplanned",
                reading="ppc_unplanned",
            )


def show_renumbered(pairs: pd.DataFrame) -> None:
    if pairs.empty:
        return
    listed = ", ".join(f"{ui.md_text(a)} → {ui.md_text(b)}" for a, b in pairs.itertuples(index=False))
    ui.notices(
        [
            ui.Notice(
                f"{counted(len(pairs), 'Task ID')} changed since last week: their commitments leave the PPC.",
                f"Same GUID or P6 task_id under a new Task ID: deleted in W−1, new in W. {listed}",
            )
        ]
    )


def show_asked_by_baseline(store, snapshot, code_filter) -> None:
    """Show what the baseline asks for in the four weeks after ``snapshot``, or why it cannot be read."""
    ui.section(
        "What the baseline asks for in the next four weeks",
        "The starts and finishes the baseline dates in the 28 days after this status date, and those it dates "
        "before that are still open, beside P6's dates in this update. Milestones and LOE left out.",
    )
    baseline = baseline_for(snapshot)
    if baseline is None:
        ui.need(f"No baseline for this update. {what_gives_a_baseline(snapshot, store)}.")
        return
    if snapshot.data_date is None:
        st.caption("This update has no status date: the four weeks cannot be placed.")
        return
    asked = memo(("ppc_asked", snapshot.source, code_filter), asked_funnel, snapshot, baseline, code_filter)
    late = memo(("ppc_late", snapshot.source, code_filter), late_funnel, snapshot, baseline, code_filter)
    _show_asked(asked.rows[ASKED_COLUMNS], late, snapshot, baseline)


def _show_asked(asked: pd.DataFrame, late, snapshot, baseline) -> None:
    until = snapshot.data_date + pd.Timedelta(days=LOOKAHEAD_DAYS)
    st.info(ui.md_text(lookahead_reading(asked, until)), icon=":material/event_upcoming:")
    ui.kpis(_asked_cards(asked))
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
        asked,
        f"asked_by_baseline_{ui.stamp(snapshot.data_date)}.csv",
        "Download what the baseline asks for (CSV)",
        key="ppc_asked_csv",
        sources=sources_of(snapshot, baseline=baseline),
    )


def _asked_cards(asked: pd.DataFrame) -> list[tuple]:
    starts, finishes = given_count(asked, "Start"), given_count(asked, "Finish")
    given = "In the current schedule by the end of the four weeks, on time or late / asked for by the baseline"
    return [
        ("Finishes within 4 weeks", f"{finishes[0]} / {finishes[1]}", None, given),
        ("Starts within 4 weeks", f"{starts[0]} / {starts[1]}", None, given),
        ("Already overdue", int(asked["overdue"].sum()), None, "Starts and finishes the baseline dated before, open"),
    ]


def show_progress_by_activity(progress: pd.DataFrame, previous, current) -> None:
    ui.section("Progress by task", "Tasks whose % complete, earned or actual hours moved this week.")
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
    ui.section(
        "Start and finish variance",
        "Per task, working days of its calendar between its date in an earlier update and now "
        "(reference − current): negative = later than W−1 / W−2. Blank when either date is missing; "
        "milestones have only their own end. Tasks that moved shown; the CSV has every task.",
    )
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

target_column, overdue_column, week_column = st.columns([1, 1, 2], vertical_alignment="bottom")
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
    help="Checked: a start or finish forecast before W−1's status date and still not done is committed "
    "for the week. Unchecked: only those forecast after W−1's status date commit.",
)
week_labels = store.labels[1:]
if st.session_state.get("ppc_week") not in week_labels:
    st.session_state["ppc_week"] = week_labels[-1]
keep_picks("ppc_overdue", "ppc_week")
week = week_column.selectbox(
    "Week ending",
    week_labels,
    key="ppc_week",
    help="The update W whose commitments are read: what W−1 forecast to start or finish by W's status date, "
    "against what W reports done. Pick a week; the first update has no W−1.",
)
week_index = store.labels.index(week)
previous, current = store[week_index - 1], store[week_index]
with top:
    page_header(
        "PPC & weekly progress",
        store,
        current,
        lead="PPC Start = of the starts update W−1 planned on or before W's status date, the share W shows "
        "actually started by then; PPC Finish the same for finishes (Last Planner: complete / planned); "
        "PPC W/W−1 = both together. Milestones and LOE left out of the counts; milestones and unplanned work "
        "listed apart. Weekly progress = actual in W minus actual in W−1.",
    )

code_filter = pick_code_filter(current, "ppc")
if code_filter is not None:
    st.caption(
        f"Filtered on {ui.md_text(code_filter.type_name)}: every block below counts only the tasks of the "
        "values picked, in the update that makes each figure (W−1 for the commitments, W for the rest). "
        "A file without this code type holds no task."
    )
ppc = memo(("ppc", include_overdue, code_filter), ppc_series, store, include_overdue, code_filter, baseline=False)
ui.section("Percent plan complete by week")
ui.chart(build_ppc(ppc, target))
show_ppc_weeks(ppc)


def of_filter(rows: pd.DataFrame, snapshot) -> pd.DataFrame:
    return rows if code_filter is None else code_filter.keep(rows, snapshot)


commitments = memo(
    ("ppc_commitments", week, include_overdue), committed, previous, current, include_overdue, baseline=False
)
milestones = memo(
    ("ppc_milestones", week, include_overdue), committed_milestones, previous, current, include_overdue, baseline=False
)
unplanned = memo(("ppc_unplanned", week), unplanned_work, previous, current, baseline=False)
commitments, milestones = of_filter(commitments, previous), of_filter(milestones, previous)
unplanned = of_filter(unplanned, current)
renumbered_tasks = memo(("ppc_renumbered", week), renumbered, previous, current, baseline=False)
progress = memo(("ppc_progress", week), progress_delta, previous, current, baseline_for(current))
if code_filter is not None:
    progress = progress_of_code(progress, code_filter, previous, current)
wbs_progress = rollup_delta(progress)
week_ppc = ppc_of_week(ppc, week_index)
show_kpis(week_ppc, project_progress(wbs_progress))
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
show_renumbered(renumbered_tasks)
show_commitments_and_wbs(commitments, wbs_progress, week_ppc)
show_milestones_and_unplanned(milestones, unplanned)
show_progress_by_activity(progress, previous, current)
variances = memo(("date_variances", week), date_variances, store, week_index, baseline=False)
variances = of_filter(variances, current)
before_previous = store[week_index - 2] if week_index >= 2 else None
show_variances(variances, sources_of(before_previous, previous, current), current)
