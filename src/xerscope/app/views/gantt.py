from dataclasses import replace
from datetime import date
from functools import partial
from uuid import uuid4

import pandas as pd
import streamlit as st

from xerscope.analysis import Baseline
from xerscope.analysis.quality.checks import CheckResult
from xerscope.analysis.quality.standards import builtin_standards
from xerscope.analysis.quality.task_selection import TaskSelection, with_sequence
from xerscope.analysis.readings import KPI_FORMULAS
from xerscope.analysis.schedule.task_filters import branch_tasks, dated_within, filtered_tasks
from xerscope.analysis.schedule.wbs import ROOT, path_to, rollup, subtree_ids
from xerscope.analysis.updates.activity_trail import logic_by_update
from xerscope.analysis.updates.changelog import changelog
from xerscope.analysis.updates.logic_graph import links_with_driving, logic_graph
from xerscope.analysis.updates.logic_history import change_by_update, task_by_update
from xerscope.analysis.updates.longest_path import P6_FLAG, UNKNOWN, driving_tasks
from xerscope.analysis.updates.relationship_changes import (
    RelationshipChanges,
    relationship_changes,
    relationships_awaited,
)
from xerscope.app.access import sign_in
from xerscope.app.base import ui
from xerscope.app.base.code_picker import pick_activity_code
from xerscope.app.base.session import (
    COMPARE_BL,
    COMPARE_FIRST,
    COMPARE_NONE,
    COMPARE_PREV,
    GANTT_ORIGIN,
    TRACE_ASKED,
    counted,
)
from xerscope.app.baseline.baselines import baseline_for, baseline_for_checks
from xerscope.app.page.activity_details import logic, recalculated_links, show_card
from xerscope.app.page.ask_field import ask_sentence, asked_funnel, asks_for_level_of_effort
from xerscope.app.page.cache import (
    memo,
    metric_result,
    project_point,
)
from xerscope.app.page.downloads import (
    csv_download,
    sources_of,
)
from xerscope.app.page.gantt_drawing import drawing_to_send, send_again
from xerscope.app.page.sets import show_steps
from xerscope.app.page.state import (
    baseline_mismatches,
    checks_rule,
    compare_picker,
    go_to,
    page_header,
    require_store,
    snapshot_picker,
)
from xerscope.app.page.task_panel import chain_request, show_history, show_trail, task_from_row_id
from xerscope.viz import categorise, gantt_data, gantt_rows, logic_graph_data
from xerscope.viz.gantt import CATEGORY_ORDER, open_row_ids
from xerscope.viz.task_sheet import task_sheet
from xerscope.xer import Snapshot
from xerscope.xer.model import STATUS

NODE_KEY = "gantt_node"  # the WBS node the page opens on, kept across reruns
NEXT_NODE_KEY = "gantt_node_next"  # a node to open on the next run (the picker is drawn before the chart)
TASK_KEY = "gantt_task"  # the Activity ID picked in the chart or in the list under it
SENT_KEY = "gantt_sent"  # the drawing whose rows and links the browser was sent
CHART_KEY = "gantt_chart"
OPEN_STATE_KEY = (
    "gantt_open_state"  # (filtering, Ask text, its filters) of the last run: what the open branches were computed on
)
OPEN_EPOCH_KEY = "gantt_open_epoch"  # counted up when that state changes; the chart drops the branches it kept
CLICK_KEY = "gantt_clicked"  # the Activity ID of a click in the chart, until the run it causes
PICK_KEY = "gantt_task_pick"  # that list, with the number of picks made elsewhere (_list_key)
ELSEWHERE_KEY = "gantt_picked_elsewhere"  # that number
LOGIC_ASKED_KEY = "gantt_logic_asked"  # the chart on screen asked for the driving flags and the longest path
LOGIC_REQUESTS_KEY = "gantt_logic_requests"  # how many drawings awaited their logic: the number of the next
TRAIL_KEY = "gantt_trail"  # the Activity IDs opened in the task panel, in order: what Back returns to
TRAIL_MAX = 12  # tasks kept there, the oldest dropped first
TRAIL_LEVELS_KEY = "gantt_trail_levels"  # links followed from the task shown: 1 = its direct neighbours
TRAIL_DRIVING_KEY = "gantt_trail_driving"  # follow only the driving links
TRAIL_AFTER_KEY = "gantt_trail_after"  # links followed towards the successors
TRAIL_MAX_LEVELS = 6
TABS_KEY = "gantt_task_tabs"
GRAPH_KEY = "gantt_logic_graph"
GRAPH_SINCE_KEY = "gantt_logic_since"  # the label of the update the explorer compares with
FOCUS_KEY = "gantt_focus"  # the TaskSelection a page sends (state.show_in_gantt); None: every task
COMPARE_KEY = "gantt_cmp"
P6_ONLY, P6_ELSE_RECALCULATED = "P6 only", "P6, else recalculated"  # where the driving tasks are read
ANY_DATE = "Any date"
PERIOD_MIN, PERIOD_MAX = date(1970, 1, 1), date(2100, 12, 31)  # past the ten years Streamlit offers by default
PERIOD_DATES = {  # the dates a period can be read on -> the column of the tasks
    "Start": "start",
    "Finish": "finish",
    "Early start": "early_start_date",
    "Early finish": "early_end_date",
    "Late start": "late_start_date",
    "Late finish": "late_end_date",
}
NO_DRIVING_P6 = (
    "P6 flagged no driving task in this update (Longest Path column): the file was not scheduled, or exported "
    f"without it. Under Filters, “{P6_ELSE_RECALCULATED}” reads xerscope's own longest path."
)
NO_DRIVING = "No driving task: P6 flagged none in this update, and its longest path cannot be recalculated."
GANTT_FIGURES = ["% complete", "Forecast finish", "Labor hours", "Open critical", "Negative float"]
INDEX_FIGURES = ["SPI (labor units)", "BEI", "CPLI"]
INDEX_FLOOR = 0.95  # BEI and CPLI below it are flagged (DCMA-EA PAM 200.1 §3.1.2.3 and §3.1.2.4)
GANTT_HEIGHT = 760  # px at most (viz.gantt.fitted_height: less for a short tree); the chart scrolls inside


def figure_baseline_warnings(snapshot: Snapshot, baseline: Baseline | None) -> None:
    """Say what is wrong with the baseline of each figure: the SPI reads ``baseline_for``, BEI and CPLI the
    checks' (``baseline``). One set of messages when they agree, else each says which figures it concerns.
    """
    spi_baseline = baseline_for(snapshot)
    of_spi = [] if spi_baseline is None else baseline_mismatches(snapshot, spi_baseline)
    of_checks = [] if baseline is None else baseline_mismatches(snapshot, baseline)
    if of_spi == of_checks:
        ui.notices(of_spi)
        return
    ui.notices([*_concerning(of_spi, "the SPI"), *_concerning(of_checks, "BEI and CPLI")])


def _concerning(messages: list[ui.Notice], figures: str) -> list[ui.Notice]:
    return [replace(message, sentence=f"{message.sentence} Concerns {figures}.") for message in messages]


store = require_store()
top = st.container(key="gantt_page")

ask_column, snapshot_column, compare_column, filters_column = st.columns(
    [2.2, 1.7, 1.2, 0.8], vertical_alignment="bottom"
)
with snapshot_column:
    snapshot = snapshot_picker(store, "Update", key="gantt_snap")
with compare_column:
    compare, compare_label = compare_picker(store, snapshot, key=COMPARE_KEY)
baseline = baseline_for_checks(snapshot)
with top:
    page_header(
        "Gantt & WBS",
        store,
        snapshot,
        baseline=baseline,
        rule=checks_rule(baseline),
    )
    figure_baseline_warnings(snapshot, baseline)

nodes = memo(
    ("rollup", snapshot.source),
    rollup,
    snapshot,
    baseline,
)
# a focus asked after the WBS picker was drawn (a double click in the chart) applies on the next run
if (wanted := st.session_state.pop(NEXT_NODE_KEY, None)) in set(nodes["wbs_id"]):
    st.session_state[NODE_KEY] = wanted
if st.session_state.get(NODE_KEY) not in set(nodes["wbs_id"]):
    st.session_state[NODE_KEY] = ROOT  # first visit, or a node the picked update does not have
labels = dict(zip(nodes["wbs_id"], nodes["label"], strict=True))


# the first control of the page: a sentence offers sets of filters, applied to the rows below once one is picked
asked = ask_sentence(ask_column, "gantt")
answer_box = st.container(key="ask_answer")
# The lines that come and go above the chart are written in this one place: an element added to the page itself
# would move the chart down a slot, and Streamlit mounts anew a component that changes slot, which empties
# "Find a task" and closes what the viewer opened
above = st.container(key="gantt_above")

# "CIV · Civil works › ZA · Zone A": each node and the nodes above it, built once (the list
# formats every node on each rerun)
filters = filters_column.popover(
    "Filters",
    icon=":material/filter_alt:",
    width="stretch",
    help="WBS branch, status, float, text and P6 code: the tasks drawn. Use it to read one trade or the critical "
    "work alone.",
)
path_labels = {
    wbs_id: " › ".join(labels[a] for a in reversed(ancestors) if a != ROOT) or labels[ROOT]
    for wbs_id, ancestors in zip(nodes["wbs_id"], nodes["ancestors"], strict=True)
}

# every option is a key of path_labels (both come from nodes["wbs_id"]), so .get never gives None
current = filters.selectbox(
    "WBS",
    nodes["wbs_id"].tolist(),
    format_func=path_labels.get,  # type: ignore[arg-type]
    **ui.kept(NODE_KEY),
    help="The WBS branch drawn: the node, its tasks, then its child nodes, as P6 groups them by WBS. "
    "Use it to focus a branch; picking the project draws it whole again.",
)
node = nodes[nodes["wbs_id"] == current].iloc[0]


def _focus_node(wbs_id: str) -> None:
    st.session_state[NODE_KEY] = wbs_id


# the path to the node, each step a button that moves the focus up ("Project › CIV › ZA");
# nothing at the top node (ancestors list the node itself first)
path = path_to(nodes, current)  # type: ignore[arg-type]
if len(path) > 1:
    with above, st.container(horizontal=True, gap="small", vertical_alignment="center", key="gantt_crumbs"):
        for step in path:
            if step == current:
                st.markdown(f"**{ui.md_text(labels[step])}**")
            else:
                st.button(
                    f"{ui.md_text(labels[step])} ›",
                    key=f"crumb_{step}",
                    type="tertiary",
                    on_click=_focus_node,
                    args=(step,),
                    help="Moves the chart up to this ancestor node. Use it to climb back from a branch.",
                )


def negative_float_count() -> int:
    """The open tasks under the focus whose total float is below 0."""
    below = snapshot.activities if current == ROOT else branch_tasks(snapshot, subtree_ids(nodes, current), False)  # type: ignore[arg-type]
    return int((~below["is_complete"] & (below["total_float_d"] < 0)).sum())


def index_figure(label: str, result: CheckResult, help_text: str) -> tuple:
    """One project index of the readout, as its check decided it; the check's note ends the help.

    "for review" when the check does not judge the value (status info), else "below 0.95" when it is flagged.
    """
    if result.note:
        help_text = f"{help_text}\n\n{ui.md_text(result.note)}"
    shown = ui.fmt_number(result.value, "{:.2f}")
    if result.status == "info":
        return label, shown, "for review", help_text, "off"
    is_flagged = result.value is not None and not pd.isna(result.value) and result.value < INDEX_FLOOR
    return label, shown, f"below {INDEX_FLOOR}" if is_flagged else None, help_text, "inverse"


def project_indices() -> list[tuple]:
    """SPI, BEI and CPLI of the whole project, as Earned value and Schedule health compute them."""
    point = project_point(snapshot)
    checks = builtin_standards()["DCMA"]
    whole = "Whole project, whatever the focus."
    bei, cpli = (metric_result(checks[metric_id], snapshot, store) for metric_id in ("DCMA-14", "DCMA-13"))
    return [
        (
            "SPI (labor units)",
            ui.fmt_number(point and point.spi, "{:.2f}"),
            None,
            f"{whole} The figure of the Earned value page.",
        ),
        index_figure("BEI", bei, f"{whole} Check DCMA-14 of Schedule health."),
        index_figure("CPLI", cpli, f"{whole} Check DCMA-13 of Schedule health."),
    ]


def pick_period() -> tuple[str, tuple]:
    """Return the date picked and its period (first day, last day); an empty or half-picked period filters nothing."""
    date_read = st.selectbox(
        "Date in a period",
        [ANY_DATE, *PERIOD_DATES],
        **ui.kept("gantt_period_date"),
        help="Keeps the tasks whose date falls in a period. Start and Finish are the dates of the bars: actual once "
        "done, forecast until then. Early and late dates are those P6 stored; a completed task has no late date.",
    )
    if date_read == ANY_DATE:
        return date_read, ()
    period = st.date_input(
        "Period",
        value=(),
        min_value=PERIOD_MIN,
        max_value=PERIOD_MAX,
        format="YYYY-MM-DD",
        **ui.kept("gantt_period"),
        help="The first and the last day, both included. Pick the same day twice for one day.",
    )
    return date_read, period if len(period) == 2 else ()


with filters:
    status = st.multiselect(
        "Status",
        list(STATUS.values()),
        placeholder="All",
        **ui.kept("gantt_status"),
        help="Keeps the tasks with the picked P6 status (Not started, In progress, Complete). Empty keeps all.",
    )
    categories = st.multiselect(
        "Float",
        CATEGORY_ORDER,
        placeholder="All",
        **ui.kept("gantt_float"),
        help="Keeps the tasks of the picked float category: Critical (P6 critical, float ≤ 0 d or driving "
        "path), Near critical (total float ≤ 10 wd), Normal, Complete (thresholds in `config.py`). "
        "Use it to see the critical and near-critical work alone.",
    )
    search = st.text_input(
        "Search",
        placeholder="Task ID or name",
        **ui.kept("gantt_search"),
        max_chars=ui.FILTER_CHARS,
        help="Keeps the tasks whose Task ID or name contains the text, ignoring case and accents.",
    )
    code_type, code_ids = pick_activity_code(snapshot, "gantt")
    period_date, period = pick_period()
    is_driving_only = st.toggle(
        "Driving tasks only",
        **ui.kept("gantt_driving_only"),
        help="Keeps the open tasks on the longest path: those that set the project finish through their "
        "relationships. Not the same as critical: a constraint can bring a task's float to 0 without it driving "
        "the finish.",
    )
    driving_source = P6_ONLY
    if is_driving_only:
        driving_source = st.radio(
            "Read from",
            [P6_ONLY, P6_ELSE_RECALCULATED],
            **ui.kept("gantt_driving_source"),
            horizontal=True,
            help="P6 only: the tasks P6 flagged (Longest Path column, TASK.driving_path_flag), none when the file "
            "flags none. P6, else recalculated: xerscope's longest path when the file flags none.",
        )
show_links = filters.toggle(
    "Logic links",
    value=True,
    **ui.kept("gantt_links"),
    help="Draws the relationships between the tasks shown and what changed in them since the update compared "
    "with; the legend above the chart shows or hides each kind. Switch it off to read the bars alone.",
)
hide_loe = filters.toggle(
    "Hide LOE",
    value=True,
    **ui.kept("gantt_hide_loe"),
    help="Leaves out Level of Effort tasks, whose bars span their predecessors and successors and carry "
    "no float of their own. Switch it off to see hammocks and management tasks. Level of effort tasks another "
    "page sent here are drawn anyway.",
)
# st.selectbox types its value as None-able for an empty option list; nodes always holds the ROOT row
branch_ids = set(nodes["wbs_id"]) if current == ROOT else subtree_ids(nodes, current)  # type: ignore[arg-type]
branch = nodes[nodes["wbs_id"].isin(branch_ids)]
# "LOE" in the sentence overrides the toggle
hide_loe = hide_loe and not asks_for_level_of_effort(asked, snapshot, nodes)
focus = st.session_state.get(FOCUS_KEY)
# so do the tasks another page sent: a check of level of effort tasks would open an empty chart
if focus and (snapshot.by_code["is_loe"] & snapshot.by_code.index.isin(focus.tasks)).any():
    hide_loe = False
in_branch = branch_tasks(snapshot, None if current == ROOT else branch_ids, hide_loe=hide_loe)
in_branch = in_branch.assign(category=categorise(in_branch))


def driving_codes() -> list[str]:
    """The driving tasks of the update; says how many there are and where they were read."""
    is_p6_only = driving_source == P6_ONLY
    codes, source = memo(
        ("driving_tasks", snapshot.source, is_p6_only), driving_tasks, snapshot, is_p6_only, baseline=False
    )
    if source == UNKNOWN:
        above.info(NO_DRIVING_P6 if is_p6_only else NO_DRIVING)
        return codes
    level_of_effort = int(snapshot.by_code["is_loe"].reindex(codes).sum())
    read = "flagged by P6" if source == P6_FLAG else "recalculated: P6 flagged none"
    said = f", {level_of_effort} of them level of effort" if level_of_effort else ""
    above.caption(f"{counted(len(codes), 'driving task')} in the project ({read}){said}.")
    return codes


tasks = filtered_tasks(in_branch, snapshot, status, categories, search, code_type, code_ids)
if period:
    without_date = int(tasks[PERIOD_DATES[period_date]].isna().sum())
    tasks = dated_within(tasks, PERIOD_DATES[period_date], *period)
    left_out = f"; {without_date} without this date left out" if without_date else ""
    above.caption(f"{period_date} from {period[0]} to {period[1]}{left_out}.")
if is_driving_only:
    tasks = tasks[tasks["task_code"].isin(driving_codes())]
with answer_box:
    ask_funnel = asked_funnel(asked, "gantt", tasks, snapshot, nodes, baseline)  # "late" reads the page's baseline
if ask_funnel is not None:
    tasks = ask_funnel.rows


def show_chain(selection: TaskSelection, prefix: str) -> None:
    """The chain controls; asked, the Gantt draws ``selection`` and its sequence alone, the sequence highlighted."""
    asked = chain_request(selection.label, prefix)
    if asked is None:
        return
    direction, depth, driving_only = asked
    links = recalculated_links(snapshot)
    if links is None:  # no recalculation: every link is followed, none is known to drive
        links = snapshot.relationships.assign(driving=False)
    st.session_state[FOCUS_KEY] = with_sequence(selection, links, direction, depth, driving_only)
    st.rerun(scope="app")


origin = st.session_state.get(GANTT_ORIGIN)
if origin and above.button(
    f"Back to {origin['title']}",
    icon=":material/arrow_back:",
    key="gantt_back",
    type="tertiary",
    help="Returns to the page that opened the Gantt, on the same standard, check or week.",
):
    go_to(origin["page"], **{GANTT_ORIGIN: None})
if focus:
    tasks = tasks[tasks["task_code"].isin(focus.shown)]
    with above, st.container(horizontal=True, gap="small", vertical_alignment="center"):
        in_sequence = int(tasks["task_code"].isin(focus.linked).sum())
        selected = len(tasks) - in_sequence
        noun = "task" if selected == 1 else "tasks"  # not ``counted``: the count alone is bold
        and_sequence = f" and **{in_sequence}** of their sequence" if in_sequence else ""
        st.markdown(f"Showing the **{selected}** {noun} of **{ui.md_text(focus.label)}**{and_sequence}")
        if st.button(
            "Show all",
            icon=":material/close:",
            key="gantt_focus_clear",
            type="tertiary",
            help="Drops the tasks another page sent and draws the whole branch again.",
        ):
            st.session_state[FOCUS_KEY] = None
            st.rerun()
    with above, st.expander("Add their sequence", icon=":material/account_tree:"):
        show_chain(focus, prefix="selection_chain")
sequence = [f"a:{task_code}" for task_code in focus.linked] if focus else []
filtering = len(tasks) < len(in_branch)  # every status ticked filters nothing: the outline stays closed


if filtering:
    above.caption(f"{len(tasks)} of {counted(len(in_branch), 'task')} drawn: the filters hide the others.")


def logic_compared():
    """The update the relationships are compared with: the one picked under "Compare with"; for the
    baseline, whose relationships are not read here, the previous update; the update itself (no change)
    when there is none."""
    choice = st.session_state[COMPARE_KEY]
    previous = store.previous(snapshot) or snapshot
    named = {COMPARE_PREV: previous, COMPARE_BL: previous, COMPARE_FIRST: store.first, COMPARE_NONE: snapshot}
    return named[choice] if choice in named else store.by_label(choice)


def open_epoch() -> int:
    """The count of runs that changed the filter state or the Ask text; the chart drops the branches
    the viewer opened when it changes, because the open branches were computed again."""
    state = (filtering, asked, ask_funnel and tuple(step.label for step in ask_funnel.steps))
    if st.session_state.get(OPEN_STATE_KEY) != state:
        st.session_state[OPEN_STATE_KEY] = state
        st.session_state[OPEN_EPOCH_KEY] = st.session_state.get(OPEN_EPOCH_KEY, 0) + 1
    return st.session_state[OPEN_EPOCH_KEY]


epoch = open_epoch()


def _clicked() -> None:
    """A click on an activity row: the row id the browser sent, applied by the run it causes."""
    st.session_state[CLICK_KEY] = task_from_row_id(st.session_state[CHART_KEY].get("picked"))


def _list_key() -> str:
    return f"{PICK_KEY}_{st.session_state.get(ELSEWHERE_KEY, 0)}"


def _pick_from_list() -> None:
    st.session_state[TASK_KEY] = st.session_state[_list_key()]


def picked_task() -> str | None:
    """The activity picked in the chart or in the list, when the filters and the update still draw it."""
    drawn = set(tasks["task_code"])
    # the browser sends a row id only; it counts when it names an activity drawn in this chart
    clicked = st.session_state.pop(CLICK_KEY, None)
    if clicked in drawn:
        st.session_state[TASK_KEY] = clicked
    picked = st.session_state.get(TASK_KEY)
    return picked if picked in drawn else None


def _is_held(key: tuple) -> bool:
    """Whether the session already holds this analysis (page/cache.py: memo, of the analyses that read no baseline)."""
    return memo(key, lambda: None, keep=False, baseline=False) is not None


def logic_options() -> dict:
    """What ``gantt_data`` draws of the logic, switched on: the relationships and what changed in them.

    The driving flags and the longest path take a CPM pass per update, and a large schedule has thousands of
    links to draw: the chart is drawn without them first and asks for them once it is on screen
    (LOGIC_ASKED_KEY), so that the page opens at once.
    """
    if not show_links:
        return {}
    old = logic_compared()
    links_key = ("relationship_changes", old.label, snapshot.label)
    # read, not taken: a run stopped by a click elsewhere leaves the request to the next one
    if not st.session_state.get(LOGIC_ASKED_KEY, False) and not _is_held(links_key):
        return _links_options(relationships_awaited(), old) | {"logic_request": _next_request()}
    changes = memo(links_key, relationship_changes, old, snapshot, baseline=False)
    st.session_state.pop(LOGIC_ASKED_KEY, None)  # served
    return _links_options(changes, old)


def _next_request() -> int:
    """The number of a drawing that awaits its logic: the chart asks once per drawing, and again for a later one."""
    st.session_state[LOGIC_REQUESTS_KEY] = st.session_state.get(LOGIC_REQUESTS_KEY, 0) + 1
    return st.session_state[LOGIC_REQUESTS_KEY]


def _links_options(changes: RelationshipChanges, old: Snapshot) -> dict:
    since = "" if old is snapshot else ui.fmt_date(old.data_date)
    return {"links": changes.links, "path": changes.path, "logic_since": since}


def _ask_logic() -> None:
    """The chart drawn without the driving flags asks for them: the run this causes computes them."""
    st.session_state[LOGIC_ASKED_KEY] = True


def _open_sent(component_key: str, trigger: str) -> None:
    """Pick the task a component sent (``trigger``: its Task ID), drawn by the filters or not, when this
    update has it."""
    sent = st.session_state[component_key].get(trigger)
    if sent in set(snapshot.activities["task_code"]):
        st.session_state[TASK_KEY] = sent


def sheet_of(task_code: str | None) -> dict | None:
    """The sheet beside the chart: the task picked with all its predecessors and successors."""
    rows = snapshot.activities[snapshot.activities["task_code"] == task_code]
    if len(rows) != 1:  # none picked, or a Task ID on several rows: the card under the chart says so
        return None
    return task_sheet(rows.iloc[0], logic(snapshot, rows.iloc[0]["task_code"]), len(store))


# once per run of the page: picking a task, which runs the chart's part alone, changes no row
rows = gantt_rows(tasks, branch, compare=compare, snapshot=snapshot, keep_empty=not filtering)
page_run = uuid4().hex


def drawing_options() -> dict:
    """The logic to draw, and whether the browser holds the rows and the links already: megabytes on a large
    schedule, sent once per run of the page and once more with the relationships."""
    options = logic_options()
    drawing = f"{page_run} {'awaited' if 'logic_request' in options else 'complete'}"
    return options | drawing_to_send(SENT_KEY, drawing)


def show_chart(picked: str | None, shown: str | None) -> None:
    """The chart on the rows the widgets above kept, the sheet of the task ``shown`` beside it; a double click
    on a WBS row moves the page's focus there."""
    root_row = nodes[nodes["wbs_id"] == ROOT].iloc[0]
    picked_wbs_id = tasks.loc[tasks["task_code"] == picked, "wbs_id"].iloc[0] if picked else None
    chart = ui.GANTT(
        data=gantt_data(
            rows,
            **drawing_options(),
            data_date=snapshot.data_date,
            span=(root_row["start"], root_row["finish"]),
            task=sheet_of(shown),
            open_ids=open_row_ids(rows, nodes, branch_ids, current, picked_wbs_id, filtering),  # type: ignore[arg-type]
            selected=f"a:{picked}" if picked else f"w:{current}",
            sequence=sequence,
            compare_label=compare_label or "",
            height=GANTT_HEIGHT,
            open_epoch=epoch,
        ),
        key=CHART_KEY,
        on_picked_change=_clicked,  # a click on an activity row sends "a:<Activity ID>"
        on_focus_change=lambda: None,  # a double click on a WBS row sends "w:<wbs_id>"
        on_opened_change=partial(_open_sent, CHART_KEY, "opened"),  # a card of the sheet sends a Task ID
        on_missing_change=partial(send_again, SENT_KEY),
        on_logic_change=_ask_logic,  # the chart, once drawn without the driving flags, asks for them
    )
    focused = chart.get("focus")
    if isinstance(focused, str) and focused.startswith("w:") and focused[2:] in branch_ids and focused[2:] != current:
        st.session_state[NEXT_NODE_KEY] = focused[2:]
        st.rerun(scope="app")  # the WBS picker is above this part


def show_task_picker(picked: str | None) -> None:
    """The Task list under the chart, on the picked activity.

    A pick made elsewhere starts another list: a run started before the browser has it carries the former
    value, which the same list would take for a choice.
    """
    names = tasks.set_index("task_code")["task_name"]  # the names of the update shown, not the latest ones
    if st.session_state.get(_list_key()) != picked:
        st.session_state[ELSEWHERE_KEY] = st.session_state.get(ELSEWHERE_KEY, 0) + 1
    st.session_state[_list_key()] = picked  # also None: the list would open on its first task
    st.selectbox(
        "Task",
        tasks["task_code"].tolist(),
        format_func=partial(ui.code_label, names),
        placeholder="Click a task in the chart, or pick one here",
        **ui.kept(_list_key()),
        on_change=_pick_from_list,
        help="The task whose card (P6 properties, assignments, logic) and history are shown under the chart. "
        "Click a bar or a row in the chart, or pick a Task ID here.",
    )


def shown_task(picked: str | None) -> str | None:
    """The task whose panel is drawn: the one picked in the chart, else the one opened from the panel
    (a card of the explorer, a row of Logic) when this update has it, though the filters hide it."""
    if picked:
        return picked
    held = st.session_state.get(TASK_KEY)
    return held if held in set(snapshot.activities["task_code"]) else None


def trail_with(task_code: str) -> list[str]:
    """The tasks opened once ``task_code`` is opened: back to it when it is already there, else after the
    others; the TRAIL_MAX latest kept."""
    trail = list(st.session_state.get(TRAIL_KEY, []))
    trail = trail[: trail.index(task_code) + 1] if task_code in trail else [*trail, task_code]
    st.session_state[TRAIL_KEY] = trail[-TRAIL_MAX:]
    return st.session_state[TRAIL_KEY]


def open_from_panel(task_code: str) -> None:
    """A row of Logic or of the table by update opens its task in the panel, whatever the filters draw."""
    st.session_state[TASK_KEY] = task_code
    st.rerun()  # scope "fragment" is refused when the whole page runs, as on the first run


def _set_layers() -> None:
    """Trace Logic's steppers: the links to follow before and after the task, within what the inputs allow."""
    asked = st.session_state[GRAPH_KEY].get("layers")
    if not isinstance(asked, list) or len(asked) != 2 or not all(isinstance(count, int) for count in asked):
        return
    st.session_state[TRAIL_LEVELS_KEY] = min(TRAIL_MAX_LEVELS, max(1, asked[0]))
    st.session_state[TRAIL_AFTER_KEY] = min(TRAIL_MAX_LEVELS, max(0, asked[1]))


def _trace_previous() -> None:
    """Trace Logic's "Previous task": the one opened before the task shown."""
    trail = st.session_state.get(TRAIL_KEY, [])
    if len(trail) > 1:
        st.session_state[TRAIL_KEY] = trail[:-1]
        st.session_state[TASK_KEY] = trail[-2]


def show_explorer(task_code: str, settings) -> None:
    """What Trace Logic follows from the task shown, and Trace Logic itself: the task between all its
    predecessors and its successors, with what changed on each since an earlier update. ``settings``: where its
    settings are written; Trace Logic itself stays out of the tabs, a tab that is shut would hide it."""
    trail = trail_with(task_code)
    earlier = store.labels[: store.index_of(snapshot)][::-1]  # the previous update first
    with settings, st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        since = st.selectbox(
            "Changes since",
            earlier,
            **ui.kept(GRAPH_SINCE_KEY),
            width=320,
            disabled=not earlier,
            placeholder="No earlier update",
            help="The earlier update the graph is compared with: a link or a task added, deleted or changed "
            "since then is marked. The previous update by default.",
        )
        st.number_input(
            "Layers before",
            min_value=1,
            max_value=TRAIL_MAX_LEVELS,
            value=1,
            **ui.kept(TRAIL_LEVELS_KEY),
            width=130,
            help="How many links to follow back from the task shown: 1 draws its predecessors, 2 adds theirs, "
            "and so on, one column per layer. Trace Logic's own steppers set the same value.",
        )
        st.number_input(
            "Layers after",
            min_value=0,
            max_value=TRAIL_MAX_LEVELS,
            value=1,
            **ui.kept(TRAIL_AFTER_KEY),
            width=130,
            help="How many links to follow forward from the task shown: 1 draws its successors, 0 none.",
        )
        st.toggle(
            "Driving links only",
            **ui.kept(TRAIL_DRIVING_KEY),
            help="Follow only the links that set their successor's date: the chain that drives the task "
            "(P6's Driving checkbox, recalculated by the CPM because the XER does not export it).",
        )
        st.button(
            "Back",
            icon=":material/arrow_back:",
            key="gantt_trail_back",
            type="tertiary",
            disabled=len(trail) < 2,
            help="Opens the task shown before this one.",
            on_click=_trace_previous,
        )
    old = store.by_label(since) if since else snapshot  # compared with itself: the logic without changes
    links = memo(("links_with_driving", old.label, snapshot.label), links_with_driving, old, snapshot, baseline=False)
    log = memo(("changelog", old.label, snapshot.label), changelog, old, snapshot, baseline=False)
    graph = logic_graph(
        old,
        snapshot,
        links,
        log,
        task_code,
        int(st.session_state[TRAIL_LEVELS_KEY]),
        bool(st.session_state[TRAIL_DRIVING_KEY]),
        int(st.session_state[TRAIL_AFTER_KEY]),
    )
    with settings:
        ui.reading_popover("logic_graph")
    codes = graph.nodes["task_code"].tolist()
    by_update = {
        "updates": [update.data_date for update in store],
        "states": memo(("change_by_update", tuple(codes)), change_by_update, store, codes),
        "task": memo(("task_by_update", task_code), task_by_update, store, task_code),
    }
    layers = (int(st.session_state[TRAIL_LEVELS_KEY]), int(st.session_state[TRAIL_AFTER_KEY]))
    asked_code, request = st.session_state.get(TRACE_ASKED, ("", ""))
    ui.LOGIC_GRAPH(
        data=logic_graph_data(
            graph.nodes,
            graph.links,
            graph.changes,
            ui.fmt_date(old.data_date) if since else "",
            by_update,
            layers,
            previous=trail[-2] if len(trail) > 1 else "",
        )
        | {"request": request if asked_code == task_code else ""},
        key=GRAPH_KEY,
        on_layers_change=_set_layers,  # its steppers send [before, after]
        on_traced_change=partial(_open_sent, GRAPH_KEY, "traced"),  # a click on a card sends its Task ID
        on_back_change=_trace_previous,
    )


def show_details(task_code: str) -> None:
    """The task shown under the chart: its card and logic, its history, its neighbours' floats and
    constraints, one tab each. The two tabs that read the logic of every update are written once open: each
    update is scheduled for them, seconds on a large project."""
    card, history, floats, trace = st.tabs(
        ["Details", "History", "Floats and constraints", "Trace Logic settings"], key=TABS_KEY, on_change="rerun"
    )
    with trace:
        settings = st.container()
    show_explorer(task_code, settings)
    with card:
        show_card(snapshot, task_code, open_task=open_from_panel)
        show_chain(TaskSelection(task_code, (task_code,)), prefix="task_chain")
    if history.open:
        with history:
            show_history(store, task_code, neighbours_by_update(task_code))
    if floats.open:
        with floats:
            show_trail(store, st.session_state[TRAIL_KEY], neighbours_by_update(task_code), open_task=open_from_panel)


def neighbours_by_update(task_code: str) -> pd.DataFrame:
    """The neighbours of the task in each update, as far as Trace Logic follows them."""
    depth = int(st.session_state.get(TRAIL_LEVELS_KEY, 1))
    return logic_by_update(store, task_code, depth, bool(st.session_state.get(TRAIL_DRIVING_KEY, False)))


@st.fragment
@sign_in.checked
def chart_and_task() -> None:
    """The chart, the Task list and the panel of the task picked, on the rows the widgets above kept.
    Picking an activity (a click in the chart, the list, a row of the panel) runs this part alone: the
    page above and the sidebar are not drawn again."""
    picked = picked_task()
    shown = shown_task(picked)
    show_chart(picked, shown)
    show_task_picker(picked)
    if shown:
        with st.container(border=True):
            if shown != picked:
                st.caption(f"Task {ui.md_text(shown)} is not drawn in the chart with the filters above.")
            show_details(shown)


chart_and_task()

with st.expander("Figures"), st.container(key="gantt_hero"):
    ui.kpis(
        [
            (
                "Forecast finish",
                ui.fmt_date(node["finish"]),
                None if pd.isna(node["finish_variance_wd"]) else f"{node['finish_variance_wd']:+.1f} wd vs BL",
                "Variance to BL: latest finish of the baselined tasks against their latest BL finish"
                + (f"; {node['outside_bl']} task(s) not in the baseline left out" if node["outside_bl"] else "")
                + f". {ui.SHIFT_WD_SENTENCE}",
            ),
            (
                "Focus",
                ui.md_text(node["wbs_code"]) if current != ROOT else "Whole project",
                None,
                ui.md_text(node["wbs_name"]),
            ),
            (
                "% complete",
                ui.fmt_number(node["pct_complete"], "{:.1f} %"),
                None,
                f"Weighted by {node['weight']}",
            ),
            ("Labor hours", f"{node['actual_hr']:,.0f} / {node['budget_hr']:,.0f}"),
            ("Open critical", int(node["critical"])),
            ("Negative float", negative_float_count()),
            *project_indices(),
        ]
    )
    with st.container(horizontal=True):
        ui.reading_popover("gantt")
        ui.formulas_popover(GANTT_FIGURES + INDEX_FIGURES, KPI_FORMULAS)

if ask_funnel is not None and ask_funnel.steps:
    with st.expander("Population, step by step"):
        show_steps(ask_funnel, key="ask_funnel")
with st.expander("Table view"):
    table_columns = [
        "task_code",
        "task_name",
        "wbs_code",
        "status",
        "category",
        "start",
        "finish",
        "total_float_d",
        "remaining_d",
        "pct_complete",
        "labor_budget_hr",
        "constraint",
    ]
    ui.table(
        tasks[table_columns],
        key="gantt_tasks",
        reading="gantt_tasks",
        empty=f"No task of {ui.md_text(snapshot.label)} matches the filters above: widen the WBS branch, the "
        "status, the category, the search, the code values or the Ask sentence.",
    )
    csv_download(tasks[table_columns], f"gantt_{ui.stamp(snapshot.data_date)}.csv", sources=sources_of(snapshot))
