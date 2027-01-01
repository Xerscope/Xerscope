from functools import partial

import streamlit as st

from xerscope.analysis.against_baseline.evm import plan_before
from xerscope.analysis.updates.progress import (
    codes_to_follow,
    milestone_codes,
    milestone_slips,
    milestone_trend,
    milestones_against_baseline,
    plotted_trend,
)
from xerscope.app.base import ui
from xerscope.app.baseline.baselines import baseline_for, baseline_for_checks
from xerscope.app.page.ask_field import asked_of_update
from xerscope.app.page.cache import memo
from xerscope.app.page.state import open_in_gantt, page_header, require_store
from xerscope.viz.charts import SERIES, build_mta

store = require_store()
page_header(
    "Milestone trend",
    store,
    store.latest,
    lead="Each line is one milestone's forecast date in every update. Flat = stable, rising = slipping. "
    "A milestone complete before an update's status date is not drawn in that update.",
)

milestones = milestone_codes(store)
names = ui.latest_names(store)
others = sorted(set(store.history["task_code"]) - set(milestones))
cap = len(SERIES)
SAVED = "mta_saved"  # the picks, kept while other pages are visited (a widget's value is not)


def _finish_milestones(critical_only: bool) -> list[str]:
    """Finish milestones of the latest update, critical first then by forecast finish, at most
    ``cap``: the project's contractual dates are finish milestones."""
    tasks = store.latest.activities
    rows = tasks[tasks["is_milestone"] & ~tasks["is_start_milestone"]]
    if critical_only:
        rows = rows[rows["is_critical"].astype(bool)]
    rows = rows.sort_values(["is_critical", "finish"], ascending=[False, False])
    return rows["task_code"].head(cap).tolist()


def _set_picks(codes: list[str]) -> None:
    st.session_state[SAVED] = st.session_state["mta_pick"] = codes


def _keep_picks() -> None:
    st.session_state[SAVED] = st.session_state["mta_pick"]


def _pick() -> list[str]:
    """Draw the picker and its buttons; return the codes picked."""
    with st.container(horizontal=True, gap="small"):
        st.button(
            "Finish milestones",
            key="mta_finish",
            on_click=_set_picks,
            args=(_finish_milestones(False),),
            help=f"Picks the finish milestones of the latest update, up to {cap}: the critical ones first, "
            "then the latest forecast finishes. Use it as the usual MTA set.",
        )
        st.button(
            "Critical milestones",
            key="mta_critical",
            on_click=_set_picks,
            args=(_finish_milestones(True),),
            help="Picks the critical finish milestones only. "
            "Use it on a large schedule where every milestone would crowd the chart.",
        )
        st.button("Clear", key="mta_clear", on_click=_set_picks, args=([],), help="Empties the pick.")
    return st.multiselect(
        f"Milestones and key tasks (up to {cap})",
        milestones + others,
        max_selections=cap,
        format_func=partial(ui.code_label, names),
        key="mta_pick",
        on_change=_keep_picks,
        help=f"The milestones and tasks whose forecast date is followed update by update; each keeps the colour of "
        f"its tag in the chart. Up to {cap} at a time; a task's finish is used, a start milestone's start.",
    )


st.session_state.setdefault(SAVED, _finish_milestones(critical_only=False))
st.session_state["mta_pick"] = [code for code in st.session_state[SAVED] if code in milestones or code in others]
asked = asked_of_update("mta", store.latest, baseline_for_checks(store.latest))
if asked is None:
    picked = _pick()
else:
    picked = codes_to_follow(asked.rows, cap)
    noun = "task" if len(asked.rows) == 1 else "tasks"  # not ``counted``: the count keeps its thousands separator
    verb = "is" if len(picked) == 1 else "are"
    st.caption(
        f"{len(picked)} of the {len(asked.rows):,} {noun} asked for {verb} followed: the milestones first, then the "
        f"latest finishes, up to {cap}. Show all brings the picker back."
    )

nothing_picked = "Pick at least one milestone or task."
if asked is not None:
    nothing_picked = "No task meets the filters of Ask. Show all brings the picker back."
elif not _finish_milestones(critical_only=True):
    nothing_picked += " No finish milestone of the latest update is critical."
if not picked:
    st.info(nothing_picked)
    st.stop()
if len(store) < 2:
    st.info("The trend needs at least two updates.")
    st.stop()

trend = memo(("mta", tuple(picked)), milestone_trend, store, picked, baseline=False)
plotted = plotted_trend(trend)
if hidden := sorted(set(picked) - set(plotted.loc[plotted["forecast"].notna(), "task_code"])):
    dated = set(trend.loc[trend["forecast"].notna(), "task_code"])  # before the complete ones are blanked
    complete = ", ".join(code for code in hidden if code in dated)
    undated = ", ".join(code for code in hidden if code not in dated)
    if complete:
        st.caption(f"Complete before every status date, nothing to plot: {ui.md_text(complete)}")
    if undated:
        st.caption(f"No forecast date in any update, nothing to plot: {ui.md_text(undated)}")
slips = milestone_slips(trend, store)
if plotted["forecast"].notna().any():
    figure = build_mta(
        plotted,
        dict(zip(slips["task_code"], slips["slip_wd"], strict=True)),
        dict(zip(slips["task_code"], slips["last_week_wd"], strict=True)),
        order=picked,
        bounds=(store.latest.planned_start, store.latest.finish_date),  # the latest update's project
    )
    ui.chart(figure)
    st.caption(
        "One colour per milestone, named at the end of its line. Last point and arrow = drift since the first update: "
        "red later, green earlier, grey when the date did not move in the last update; in wd on the label, "
        "then the move in the last update (last)."
    )

ui.section("Slippage")
baseline = baseline_for(store.latest)
before = memo(("plan_before",), plan_before, store, baseline_for)
ui.table(
    milestones_against_baseline(slips, store.latest, baseline, before),
    key="mta_slips",
    reading="mta_slips",
    open_task=partial(open_in_gantt, snapshot=store.latest),
    # in COLUMNS slip_wd is the slip of a finish due to progress (Delay analysis); here it runs since the first update
    overrides=ui.number_columns("signed", slip_wd="Slip since first (wd)"),
)
if baseline is not None:
    st.caption(f"Baseline: {ui.md_text(baseline.source or baseline.label)}.")
if before is not None:
    st.caption(f"The plan before: {ui.md_text(before.source or before.label)}.")
with st.expander("Data"):
    ui.table(trend, max_height=ui.TABLE_LONG, key="mta_trend", reading="mta_trend")
