"""Draw the Gantt & WBS page: the tasks of one update on their dates, by WBS, and one task in detail.

The reader picks an update, what to compare it with, a WBS branch and filters, or asks a sentence. The page
gives the chart of the tasks kept, with their relationships and what changed in them; under it the Task list
and, for the task picked, its card, its history, the floats of its neighbours and Trace Logic; at the bottom
the figures of the branch and the same tasks as a table.

Picking a task runs ``chart_and_task`` alone, on the rows the widgets above kept. Read ``show_page``, then the
steps in the order it calls them.
"""

from dataclasses import dataclass, replace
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
from xerscope.store import SnapshotStore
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
TABLE_COLUMNS = [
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


@dataclass(frozen=True)
class Update:
    """The update shown and what it is compared with, as picked at the top of the page."""

    store: SnapshotStore
    snapshot: Snapshot
    compare: pd.DataFrame | None  # the activities of the update or baseline whose bars are drawn behind
    compare_label: str | None
    baseline: Baseline | None  # the checks'


@dataclass(frozen=True)
class Wbs:
    """The WBS of the update and the node the page is focused on."""

    nodes: pd.DataFrame  # ``rollup``, one row per node
    current: str  # the wbs_id picked


@dataclass(frozen=True)
class Filters:
    """What the reader asks of the tasks under the focus, and whether to draw the relationships."""

    status: list[str]
    categories: list[str]
    search: str
    code_type: str | None
    code_ids: set[str] | None
    period_date: str
    period: tuple  # (first day, last day), empty: every date
    is_driving_only: bool
    driving_source: str
    show_links: bool
    hide_loe: bool


@dataclass(frozen=True)
class Branch:
    """The tasks under the focus, before the filters."""

    ids: set  # the wbs_id of the node and of all under it
    rows: pd.DataFrame  # their rows of the roll-up
    tasks: pd.DataFrame  # with their float category


@dataclass(frozen=True)
class Chart:
    """What the chart and the panel of a task are drawn from: all that ``chart_and_task`` needs to run alone."""

    update: Update
    wbs: Wbs
    branch_ids: set
    tasks: pd.DataFrame  # those the filters keep
    rows: list  # ``gantt_rows`` of them
    filtering: bool  # some task under the focus is left out
    show_links: bool
    sequence: list[str]  # row ids highlighted: the sequence of the tasks another page sent
    epoch: int  # changes when the chart must drop the branches the viewer opened
    page_run: str  # names this run of the whole page


def show_page() -> None:
    """Draw the page from top to bottom."""
    store = require_store()
    update, ask_column, filters_column = pick_update(store)
    nodes = wbs_nodes(update)
    # the first control of the page: a sentence offers sets of filters, applied to the rows once one is picked
    asked = ask_sentence(ask_column, "gantt")
    answer_box = st.container(key="ask_answer")
    # The lines that come and go above the chart are written in this one place: an element added to the page
    # itself would move the chart down a slot, and Streamlit mounts anew a component that changes slot, which
    # empties "Find a task" and closes what the viewer opened
    above = st.container(key="gantt_above")
    filters_popover = draw_filters_popover(filters_column)
    labels = dict(zip(nodes["wbs_id"], nodes["label"], strict=True))
    wbs = Wbs(nodes, pick_wbs_node(filters_popover, nodes, labels))
    show_breadcrumbs(above, wbs, labels)
    filters = pick_filters(filters_popover, update.snapshot)
    focus = st.session_state.get(FOCUS_KEY)
    branch = tasks_of_branch(update.snapshot, wbs, is_loe_hidden(filters, asked, update.snapshot, wbs, focus))
    tasks = filtered_branch(branch, update.snapshot, filters, above)
    ask_funnel = apply_ask(answer_box, asked, tasks, update, wbs)
    if ask_funnel is not None:
        tasks = ask_funnel.rows
    show_back_button(above)
    if focus:
        tasks = show_focus(above, tasks, focus, update.snapshot)
    chart = prepare_chart(update, wbs, branch, tasks, filters, focus, asked, ask_funnel, above)
    chart_and_task(chart)
    show_figures(update, wbs)
    if ask_funnel is not None and ask_funnel.steps:
        with st.expander("Population, step by step"):
            show_steps(ask_funnel, key="ask_funnel")
    show_table(tasks, update.snapshot)


def pick_update(store) -> tuple:
    """Draw the top row and the page header; return the update picked and the columns of Ask and Filters."""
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
    return Update(store, snapshot, compare, compare_label, baseline), ask_column, filters_column


def figure_baseline_warnings(snapshot: Snapshot, baseline: Baseline | None) -> None:
    """Say what is wrong with the baseline of each figure: the SPI reads ``baseline_for``, BEI and CPLI the
    checks' (``baseline``).

    One set of messages when they agree, else each says which figures it concerns.
    """
    spi_baseline = baseline_for(snapshot)
    of_spi = [] if spi_baseline is None else baseline_mismatches(snapshot, spi_baseline)
    of_checks = [] if baseline is None else baseline_mismatches(snapshot, baseline)
    if of_spi == of_checks:
        ui.notices(of_spi)
        return
    ui.notices([*concerning(of_spi, "the SPI"), *concerning(of_checks, "BEI and CPLI")])


def concerning(messages: list[ui.Notice], figures: str) -> list[ui.Notice]:
    """Add to each message the figures it concerns."""
    return [replace(message, sentence=f"{message.sentence} Concerns {figures}.") for message in messages]


def wbs_nodes(update: Update) -> pd.DataFrame:
    """Return the WBS roll-up of the update, and settle which node the picker opens on."""
    nodes = memo(("rollup", update.snapshot.source), rollup, update.snapshot, update.baseline)
    # a focus asked after the WBS picker was drawn (a double click in the chart) applies on the next run
    if (wanted := st.session_state.pop(NEXT_NODE_KEY, None)) in set(nodes["wbs_id"]):
        st.session_state[NODE_KEY] = wanted
    if st.session_state.get(NODE_KEY) not in set(nodes["wbs_id"]):
        st.session_state[NODE_KEY] = ROOT  # first visit, or a node the picked update does not have
    return nodes


def draw_filters_popover(column):
    """Draw the Filters button and return the window it opens."""
    return column.popover(
        "Filters",
        icon=":material/filter_alt:",
        width="stretch",
        help="WBS branch, status, float, text and P6 code: the tasks drawn. Use it to read one trade or the critical "
        "work alone.",
    )


def pick_wbs_node(filters_popover, nodes: pd.DataFrame, labels: dict) -> str:
    """Draw the WBS picker, each node named with the nodes above it, and return the wbs_id picked."""
    # "CIV · Civil works › ZA · Zone A": built once (the list formats every node on each rerun)
    path_labels = {
        wbs_id: " › ".join(labels[above] for above in reversed(ancestors) if above != ROOT) or labels[ROOT]
        for wbs_id, ancestors in zip(nodes["wbs_id"], nodes["ancestors"], strict=True)
    }
    # every option is a key of path_labels (both come from nodes["wbs_id"]), so .get never gives None
    return filters_popover.selectbox(
        "WBS",
        nodes["wbs_id"].tolist(),
        format_func=path_labels.get,  # type: ignore[arg-type]
        **ui.kept(NODE_KEY),
        help="The WBS branch drawn: the node, its tasks, then its child nodes, as P6 groups them by WBS. "
        "Use it to focus a branch; picking the project draws it whole again.",
    )


def focus_node(wbs_id: str) -> None:
    """Focus the page on ``wbs_id``."""
    st.session_state[NODE_KEY] = wbs_id


def show_breadcrumbs(above, wbs: Wbs, labels: dict) -> None:
    """Draw the path to the node, each step above it a button that moves the focus up ("Project › CIV › ZA").

    Nothing at the top node (ancestors list the node itself first).
    """
    path = path_to(wbs.nodes, wbs.current)  # type: ignore[arg-type]
    if len(path) <= 1:
        return
    with above, st.container(horizontal=True, gap="small", vertical_alignment="center", key="gantt_crumbs"):
        for step in path:
            show_breadcrumb(step, labels[step], is_focus=step == wbs.current)


def show_breadcrumb(step: str, label: str, is_focus: bool) -> None:
    """Draw one node of the path: the focus in bold, each node above it as a button."""
    if is_focus:
        st.markdown(f"**{ui.md_text(label)}**")
        return
    st.button(
        f"{ui.md_text(label)} ›",
        key=f"crumb_{step}",
        type="tertiary",
        on_click=focus_node,
        args=(step,),
        help="Moves the chart up to this ancestor node. Use it to climb back from a branch.",
    )


def pick_filters(filters_popover, snapshot: Snapshot) -> Filters:
    """Draw the filters and the two switches, and return what they hold."""
    with filters_popover:
        status, categories, search = pick_task_filters()
        code_type, code_ids = pick_activity_code(snapshot, "gantt")
        period_date, period = pick_period()
        is_driving_only, driving_source = pick_driving()
    show_links = filters_popover.toggle(
        "Logic links",
        value=True,
        **ui.kept("gantt_links"),
        help="Draws the relationships between the tasks shown and what changed in them since the update compared "
        "with; the legend above the chart shows or hides each kind. Switch it off to read the bars alone.",
    )
    hide_loe = filters_popover.toggle(
        "Hide LOE",
        value=True,
        **ui.kept("gantt_hide_loe"),
        help="Leaves out Level of Effort tasks, whose bars span their predecessors and successors and carry "
        "no float of their own. Switch it off to see hammocks and management tasks. Level of effort tasks another "
        "page sent here are drawn anyway.",
    )
    return Filters(
        status,
        categories,
        search,
        code_type,
        code_ids,
        period_date,
        period,
        is_driving_only,
        driving_source,
        show_links,
        hide_loe,
    )


def pick_task_filters() -> tuple[list, list, str]:
    """Draw the Status, Float and Search filters."""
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
    return status, categories, search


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


def pick_driving() -> tuple[bool, str]:
    """Draw the Driving tasks switch and, when on, where to read them."""
    is_driving_only = st.toggle(
        "Driving tasks only",
        **ui.kept("gantt_driving_only"),
        help="Keeps the open tasks on the longest path: those that set the project finish through their "
        "relationships. Not the same as critical: a constraint can bring a task's float to 0 without it driving "
        "the finish.",
    )
    if not is_driving_only:
        return is_driving_only, P6_ONLY
    driving_source = st.radio(
        "Read from",
        [P6_ONLY, P6_ELSE_RECALCULATED],
        **ui.kept("gantt_driving_source"),
        horizontal=True,
        help="P6 only: the tasks P6 flagged (Longest Path column, TASK.driving_path_flag), none when the file "
        "flags none. P6, else recalculated: xerscope's longest path when the file flags none.",
    )
    return is_driving_only, driving_source


def is_loe_hidden(filters: Filters, asked, snapshot: Snapshot, wbs: Wbs, focus: TaskSelection | None) -> bool:
    """Say whether level of effort tasks are left out: the switch, unless they are what is asked for."""
    # "LOE" in the sentence overrides the toggle
    hide_loe = filters.hide_loe and not asks_for_level_of_effort(asked, snapshot, wbs.nodes)
    # so do the tasks another page sent: a check of level of effort tasks would open an empty chart
    if focus and (snapshot.by_code["is_loe"] & snapshot.by_code.index.isin(focus.tasks)).any():
        return False
    return hide_loe


def tasks_of_branch(snapshot: Snapshot, wbs: Wbs, hide_loe: bool) -> Branch:
    """Return the nodes and the tasks under the focus."""
    nodes, current = wbs.nodes, wbs.current
    # st.selectbox types its value as None-able for an empty option list; nodes always holds the ROOT row
    ids = set(nodes["wbs_id"]) if current == ROOT else subtree_ids(nodes, current)  # type: ignore[arg-type]
    rows = nodes[nodes["wbs_id"].isin(ids)]
    tasks = branch_tasks(snapshot, None if current == ROOT else ids, hide_loe=hide_loe)
    return Branch(ids, rows, tasks.assign(category=categorise(tasks)))


def filtered_branch(branch: Branch, snapshot: Snapshot, filters: Filters, above) -> pd.DataFrame:
    """Return the tasks of the branch the filters keep; say above the chart what the period and driving did."""
    tasks = filtered_tasks(
        branch.tasks,
        snapshot,
        filters.status,
        filters.categories,
        filters.search,
        filters.code_type,
        filters.code_ids,
    )
    if filters.period:
        tasks = tasks_in_period(tasks, filters, above)
    if filters.is_driving_only:
        tasks = tasks[tasks["task_code"].isin(driving_codes(snapshot, filters.driving_source, above))]
    return tasks


def tasks_in_period(tasks: pd.DataFrame, filters: Filters, above) -> pd.DataFrame:
    """Return the tasks whose date picked falls in the period, and say how many have no such date."""
    column, period = PERIOD_DATES[filters.period_date], filters.period
    without_date = int(tasks[column].isna().sum())
    kept = dated_within(tasks, column, *period)
    left_out = f"; {without_date} without this date left out" if without_date else ""
    above.caption(f"{filters.period_date} from {period[0]} to {period[1]}{left_out}.")
    return kept


def driving_codes(snapshot: Snapshot, driving_source: str, above) -> list[str]:
    """Return the driving tasks of the update; say how many there are and where they were read."""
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


def apply_ask(answer_box, asked, tasks: pd.DataFrame, update: Update, wbs: Wbs):
    """Return what the sentence keeps of ``tasks``, step by step; None without a sentence applied."""
    with answer_box:
        # "late" reads the page's baseline
        return asked_funnel(asked, "gantt", tasks, update.snapshot, wbs.nodes, update.baseline)


def show_back_button(above) -> None:
    """Draw the way back to the page that opened the Gantt, if one did."""
    origin = st.session_state.get(GANTT_ORIGIN)
    if origin and above.button(
        f"Back to {origin['title']}",
        icon=":material/arrow_back:",
        key="gantt_back",
        type="tertiary",
        help="Returns to the page that opened the Gantt, on the same standard, check or week.",
    ):
        go_to(origin["page"], **{GANTT_ORIGIN: None})


def show_focus(above, tasks: pd.DataFrame, focus: TaskSelection, snapshot: Snapshot) -> pd.DataFrame:
    """Return the tasks another page sent, say what they are above the chart, and offer their sequence."""
    tasks = tasks[tasks["task_code"].isin(focus.shown)]
    with above, st.container(horizontal=True, gap="small", vertical_alignment="center"):
        show_focus_line(tasks, focus)
    with above, st.expander("Add their sequence", icon=":material/account_tree:"):
        show_chain(snapshot, focus, prefix="selection_chain")
    return tasks


def show_focus_line(tasks: pd.DataFrame, focus: TaskSelection) -> None:
    """Say how many tasks of the selection are shown, with the button that drops it."""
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


def show_chain(snapshot: Snapshot, selection: TaskSelection, prefix: str) -> None:
    """Draw the chain controls; asked, the Gantt draws ``selection`` and its sequence alone, highlighted."""
    asked = chain_request(selection.label, prefix)
    if asked is None:
        return
    direction, depth, driving_only = asked
    links = recalculated_links(snapshot)
    if links is None:  # no recalculation: every link is followed, none is known to drive
        links = snapshot.relationships.assign(driving=False)
    st.session_state[FOCUS_KEY] = with_sequence(selection, links, direction, depth, driving_only)
    st.rerun(scope="app")


def prepare_chart(
    update: Update, wbs: Wbs, branch: Branch, tasks: pd.DataFrame, filters: Filters, focus, asked, ask_funnel, above
) -> Chart:
    """Return what the chart is drawn from: once per run of the whole page.

    Picking a task, which runs the chart's part alone, changes no row.
    """
    sequence = [f"a:{task_code}" for task_code in focus.linked] if focus else []
    filtering = len(tasks) < len(branch.tasks)  # every status ticked filters nothing: the outline stays closed
    if filtering:
        above.caption(f"{len(tasks)} of {counted(len(branch.tasks), 'task')} drawn: the filters hide the others.")
    epoch = open_epoch(filtering, asked, ask_funnel)
    rows = gantt_rows(tasks, branch.rows, compare=update.compare, snapshot=update.snapshot, keep_empty=not filtering)
    return Chart(
        update, wbs, branch.ids, tasks, rows, filtering, filters.show_links, sequence, epoch, page_run=uuid4().hex
    )


def open_epoch(filtering: bool, asked, ask_funnel) -> int:
    """Return the count of runs that changed the filter state or the Ask text.

    The chart drops the branches the viewer opened when it changes, because the open branches were computed again.
    """
    state = (filtering, asked, ask_funnel and tuple(step.label for step in ask_funnel.steps))
    if st.session_state.get(OPEN_STATE_KEY) != state:
        st.session_state[OPEN_STATE_KEY] = state
        st.session_state[OPEN_EPOCH_KEY] = st.session_state.get(OPEN_EPOCH_KEY, 0) + 1
    return st.session_state[OPEN_EPOCH_KEY]


@st.fragment
@sign_in.checked
def chart_and_task(chart: Chart) -> None:
    """Draw the chart, the Task list and the panel of the task picked, on the rows the widgets above kept.

    Picking an activity (a click in the chart, the list, a row of the panel) runs this part alone: the
    page above and the sidebar are not drawn again.
    """
    picked = picked_task(chart.tasks)
    shown = shown_task(chart.update.snapshot, picked)
    show_chart(chart, picked, shown)
    show_task_picker(chart.tasks, picked)
    if shown:
        show_panel(chart.update, picked, shown)


def show_panel(update: Update, picked: str | None, shown: str) -> None:
    """Draw the panel of the task ``shown``, saying when the chart does not draw it."""
    with st.container(border=True):
        if shown != picked:
            st.caption(f"Task {ui.md_text(shown)} is not drawn in the chart with the filters above.")
        show_details(update, shown)


def picked_task(tasks: pd.DataFrame) -> str | None:
    """Return the activity picked in the chart or in the list, when the filters and the update still draw it."""
    drawn = set(tasks["task_code"])
    # the browser sends a row id only; it counts when it names an activity drawn in this chart
    clicked = st.session_state.pop(CLICK_KEY, None)
    if clicked in drawn:
        st.session_state[TASK_KEY] = clicked
    picked = st.session_state.get(TASK_KEY)
    return picked if picked in drawn else None


def shown_task(snapshot: Snapshot, picked: str | None) -> str | None:
    """Return the task whose panel is drawn.

    The one picked in the chart, else the one opened from the panel (a card of the explorer, a row of Logic)
    when this update has it, though the filters hide it.
    """
    if picked:
        return picked
    held = st.session_state.get(TASK_KEY)
    return held if held in set(snapshot.activities["task_code"]) else None


def clicked() -> None:
    """Keep the row a click picked: the row id the browser sent, applied by the run it causes."""
    st.session_state[CLICK_KEY] = task_from_row_id(st.session_state[CHART_KEY].get("picked"))


def show_chart(chart: Chart, picked: str | None, shown: str | None) -> None:
    """Draw the chart, the sheet of the task ``shown`` beside it.

    A double click on a WBS row moves the page's focus there.
    """
    nodes, current, tasks, snapshot = chart.wbs.nodes, chart.wbs.current, chart.tasks, chart.update.snapshot
    root_row = nodes[nodes["wbs_id"] == ROOT].iloc[0]
    picked_wbs_id = tasks.loc[tasks["task_code"] == picked, "wbs_id"].iloc[0] if picked else None
    drawn = ui.GANTT(
        data=gantt_data(
            chart.rows,
            **drawing_options(chart),
            data_date=snapshot.data_date,
            span=(root_row["start"], root_row["finish"]),
            task=sheet_of(chart.update, shown),
            open_ids=open_row_ids(chart.rows, nodes, chart.branch_ids, current, picked_wbs_id, chart.filtering),  # type: ignore[arg-type]
            selected=f"a:{picked}" if picked else f"w:{current}",
            sequence=chart.sequence,
            compare_label=chart.update.compare_label or "",
            height=GANTT_HEIGHT,
            open_epoch=chart.epoch,
        ),
        key=CHART_KEY,
        on_picked_change=clicked,  # a click on an activity row sends "a:<Activity ID>"
        on_focus_change=lambda: None,  # a double click on a WBS row sends "w:<wbs_id>"
        on_opened_change=partial(open_sent, snapshot, CHART_KEY, "opened"),  # a card of the sheet sends a Task ID
        on_missing_change=partial(send_again, SENT_KEY),
        on_logic_change=ask_logic,  # the chart, once drawn without the driving flags, asks for them
    )
    move_focus(drawn.get("focus"), chart)


def move_focus(focused, chart: Chart) -> None:
    """Rerun the page on the WBS node double clicked, when it is another one of the branch."""
    if not isinstance(focused, str) or not focused.startswith("w:"):
        return
    if focused[2:] in chart.branch_ids and focused[2:] != chart.wbs.current:
        st.session_state[NEXT_NODE_KEY] = focused[2:]
        st.rerun(scope="app")  # the WBS picker is above this part


def drawing_options(chart: Chart) -> dict:
    """Return the logic to draw, and whether the browser holds the rows and the links already.

    Megabytes on a large schedule, sent once per run of the page and once more with the relationships.
    """
    options = logic_options(chart)
    drawing = f"{chart.page_run} {'awaited' if 'logic_request' in options else 'complete'}"
    return options | drawing_to_send(SENT_KEY, drawing)


def logic_options(chart: Chart) -> dict:
    """Return what ``gantt_data`` draws of the logic, switched on: the relationships and what changed in them.

    The driving flags and the longest path take a CPM pass per update, and a large schedule has thousands of
    links to draw: the chart is drawn without them first and asks for them once it is on screen
    (LOGIC_ASKED_KEY), so that the page opens at once.
    """
    if not chart.show_links:
        return {}
    snapshot = chart.update.snapshot
    old = logic_compared(chart.update.store, snapshot)
    links_key = ("relationship_changes", old.label, snapshot.label)
    # read, not taken: a run stopped by a click elsewhere leaves the request to the next one
    if not st.session_state.get(LOGIC_ASKED_KEY, False) and not is_held(links_key):
        return links_options(relationships_awaited(), old, snapshot) | {"logic_request": next_request()}
    changes = memo(links_key, relationship_changes, old, snapshot, baseline=False)
    st.session_state.pop(LOGIC_ASKED_KEY, None)  # served
    return links_options(changes, old, snapshot)


def logic_compared(store, snapshot: Snapshot):
    """Return the update the relationships are compared with: the one picked under "Compare with".

    For the baseline, whose relationships are not read here, the previous update; the update itself (no
    change) when there is none.
    """
    choice = st.session_state[COMPARE_KEY]
    previous = store.previous(snapshot) or snapshot
    named = {COMPARE_PREV: previous, COMPARE_BL: previous, COMPARE_FIRST: store.first, COMPARE_NONE: snapshot}
    return named[choice] if choice in named else store.by_label(choice)


def is_held(key: tuple) -> bool:
    """Say whether the session already holds this analysis (page/cache.py: memo, of those that read no baseline)."""
    return memo(key, lambda: None, keep=False, baseline=False) is not None


def next_request() -> int:
    """Count a drawing that awaits its logic: the chart asks once per drawing, and again for a later one."""
    st.session_state[LOGIC_REQUESTS_KEY] = st.session_state.get(LOGIC_REQUESTS_KEY, 0) + 1
    return st.session_state[LOGIC_REQUESTS_KEY]


def links_options(changes: RelationshipChanges, old: Snapshot, snapshot: Snapshot) -> dict:
    """Return the links, the longest path and the date they are compared from, as ``gantt_data`` takes them."""
    since = "" if old is snapshot else ui.fmt_date(old.data_date)
    return {"links": changes.links, "path": changes.path, "logic_since": since}


def ask_logic() -> None:
    """Note that the chart drawn without the driving flags asks for them: the run this causes computes them."""
    st.session_state[LOGIC_ASKED_KEY] = True


def open_sent(snapshot: Snapshot, component_key: str, trigger: str) -> None:
    """Pick the task a component sent (``trigger``: its Task ID), drawn by the filters or not.

    Only when this update has it.
    """
    sent = st.session_state[component_key].get(trigger)
    if sent in set(snapshot.activities["task_code"]):
        st.session_state[TASK_KEY] = sent


def sheet_of(update: Update, task_code: str | None) -> dict | None:
    """Return the sheet beside the chart: the task picked with all its predecessors and successors."""
    snapshot = update.snapshot
    rows = snapshot.activities[snapshot.activities["task_code"] == task_code]
    if len(rows) != 1:  # none picked, or a Task ID on several rows: the card under the chart says so
        return None
    return task_sheet(rows.iloc[0], logic(snapshot, rows.iloc[0]["task_code"]), len(update.store))


def list_key() -> str:
    """Return the key of the Task list under the chart."""
    return f"{PICK_KEY}_{st.session_state.get(ELSEWHERE_KEY, 0)}"


def pick_from_list() -> None:
    """Pick the task chosen in the list."""
    st.session_state[TASK_KEY] = st.session_state[list_key()]


def show_task_picker(tasks: pd.DataFrame, picked: str | None) -> None:
    """Draw the Task list under the chart, on the picked activity.

    A pick made elsewhere starts another list: a run started before the browser has it carries the former
    value, which the same list would take for a choice.
    """
    names = tasks.set_index("task_code")["task_name"]  # the names of the update shown, not the latest ones
    if st.session_state.get(list_key()) != picked:
        st.session_state[ELSEWHERE_KEY] = st.session_state.get(ELSEWHERE_KEY, 0) + 1
    st.session_state[list_key()] = picked  # also None: the list would open on its first task
    st.selectbox(
        "Task",
        tasks["task_code"].tolist(),
        format_func=partial(ui.code_label, names),
        placeholder="Click a task in the chart, or pick one here",
        **ui.kept(list_key()),
        on_change=pick_from_list,
        help="The task whose card (P6 properties, assignments, logic) and history are shown under the chart. "
        "Click a bar or a row in the chart, or pick a Task ID here.",
    )


def show_details(update: Update, task_code: str) -> None:
    """Draw the task shown under the chart: its card and logic, its history, its neighbours' floats.

    One tab each. The two tabs that read the logic of every update are written once open: each update is
    scheduled for them, seconds on a large project.
    """
    store, snapshot = update.store, update.snapshot
    card, history, floats, trace = st.tabs(
        ["Details", "History", "Floats and constraints", "Trace Logic settings"], key=TABS_KEY, on_change="rerun"
    )
    with trace:
        settings = st.container()
    show_explorer(update, task_code, settings)
    with card:
        show_card(snapshot, task_code, open_task=open_from_panel)
        show_chain(snapshot, TaskSelection(task_code, (task_code,)), prefix="task_chain")
    if history.open:
        with history:
            show_history(store, task_code, neighbours_by_update(store, task_code))
    if floats.open:
        with floats:
            neighbours = neighbours_by_update(store, task_code)
            show_trail(store, st.session_state[TRAIL_KEY], neighbours, open_task=open_from_panel)


def open_from_panel(task_code: str) -> None:
    """Open in the panel the task of a row of Logic or of the table by update, whatever the filters draw."""
    st.session_state[TASK_KEY] = task_code
    st.rerun()  # scope "fragment" is refused when the whole page runs, as on the first run


def neighbours_by_update(store, task_code: str) -> pd.DataFrame:
    """Return the neighbours of the task in each update, as far as Trace Logic follows them."""
    depth = int(st.session_state.get(TRAIL_LEVELS_KEY, 1))
    return logic_by_update(store, task_code, depth, bool(st.session_state.get(TRAIL_DRIVING_KEY, False)))


def show_explorer(update: Update, task_code: str, settings) -> None:
    """Draw the settings of Trace Logic and Trace Logic itself.

    The task between all its predecessors and its successors, with what changed on each since an earlier
    update. ``settings``: where its settings are written; Trace Logic itself stays out of the tabs, a tab that
    is shut would hide it.
    """
    trail = trail_with(task_code)
    with settings, st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        since = pick_explorer_settings(update, trail)
    show_logic_graph(update, task_code, since, trail, settings)


def trail_with(task_code: str) -> list[str]:
    """Return the tasks opened once ``task_code`` is opened, the TRAIL_MAX latest.

    Back to it when it is already there, else after the others.
    """
    trail = list(st.session_state.get(TRAIL_KEY, []))
    trail = trail[: trail.index(task_code) + 1] if task_code in trail else [*trail, task_code]
    st.session_state[TRAIL_KEY] = trail[-TRAIL_MAX:]
    return st.session_state[TRAIL_KEY]


def pick_explorer_settings(update: Update, trail: list[str]) -> str | None:
    """Draw the settings of Trace Logic and return the label of the update to compare with, None without one."""
    earlier = update.store.labels[: update.store.index_of(update.snapshot)][::-1]  # the previous update first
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
    pick_layers()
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
        on_click=trace_previous,
    )
    return since


def pick_layers() -> None:
    """Draw the numbers of links followed before and after the task shown."""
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


def trace_previous() -> None:
    """Open the task opened before the task shown: Trace Logic's "Previous task"."""
    trail = st.session_state.get(TRAIL_KEY, [])
    if len(trail) > 1:
        st.session_state[TRAIL_KEY] = trail[:-1]
        st.session_state[TASK_KEY] = trail[-2]


def set_layers() -> None:
    """Keep what Trace Logic's steppers sent: the links to follow before and after, within what the inputs allow."""
    asked = st.session_state[GRAPH_KEY].get("layers")
    if not isinstance(asked, list) or len(asked) != 2 or not all(isinstance(count, int) for count in asked):
        return
    st.session_state[TRAIL_LEVELS_KEY] = min(TRAIL_MAX_LEVELS, max(1, asked[0]))
    st.session_state[TRAIL_AFTER_KEY] = min(TRAIL_MAX_LEVELS, max(0, asked[1]))


def traced_graph(old: Snapshot, snapshot: Snapshot, task_code: str):
    """Return the graph around the task, compared with ``old``, as far as the settings follow it."""
    links = memo(("links_with_driving", old.label, snapshot.label), links_with_driving, old, snapshot, baseline=False)
    log = memo(("changelog", old.label, snapshot.label), changelog, old, snapshot, baseline=False)
    return logic_graph(
        old,
        snapshot,
        links,
        log,
        task_code,
        int(st.session_state[TRAIL_LEVELS_KEY]),
        bool(st.session_state[TRAIL_DRIVING_KEY]),
        int(st.session_state[TRAIL_AFTER_KEY]),
    )


def history_by_update(store, task_code: str, codes: list[str]) -> dict:
    """Return what Trace Logic shows of each update: its date, what changed on ``codes`` and the task itself."""
    return {
        "updates": [update.data_date for update in store],
        "states": memo(("change_by_update", tuple(codes)), change_by_update, store, codes),
        "task": memo(("task_by_update", task_code), task_by_update, store, task_code),
    }


def show_logic_graph(update: Update, task_code: str, since: str | None, trail: list[str], settings) -> None:
    """Draw Trace Logic around the task, compared with the update ``since``."""
    store, snapshot = update.store, update.snapshot
    old = store.by_label(since) if since else snapshot  # compared with itself: the logic without changes
    graph = traced_graph(old, snapshot, task_code)
    with settings:
        ui.reading_popover("logic_graph")
    by_update = history_by_update(store, task_code, graph.nodes["task_code"].tolist())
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
        on_layers_change=set_layers,  # its steppers send [before, after]
        on_traced_change=partial(open_sent, snapshot, GRAPH_KEY, "traced"),  # a click on a card sends its Task ID
        on_back_change=trace_previous,
    )


def show_figures(update: Update, wbs: Wbs) -> None:
    """Draw the figures of the branch and of the project, under a fold."""
    node = wbs.nodes[wbs.nodes["wbs_id"] == wbs.current].iloc[0]
    with st.expander("Figures"), st.container(key="gantt_hero"):
        ui.kpis(
            [
                *branch_cards(node, wbs.current),
                ("Negative float", negative_float_count(update.snapshot, wbs)),
                *project_indices(update),
            ]
        )
        with st.container(horizontal=True):
            ui.reading_popover("gantt")
            ui.formulas_popover(GANTT_FIGURES + INDEX_FIGURES, KPI_FORMULAS)


def branch_cards(node: pd.Series, current: str) -> list[tuple]:
    """Return the cards read from the roll-up of the node."""
    finish_change = None if pd.isna(node["finish_variance_wd"]) else f"{node['finish_variance_wd']:+.1f} wd vs BL"
    left_out = f"; {counted(node['outside_bl'], 'task')} not in the baseline left out" if node["outside_bl"] else ""
    return [
        (
            "Forecast finish",
            ui.fmt_date(node["finish"]),
            finish_change,
            "Variance to BL: latest finish of the baselined tasks against their latest BL finish"
            + left_out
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
    ]


def negative_float_count(snapshot: Snapshot, wbs: Wbs) -> int:
    """Return the number of open tasks under the focus whose total float is below 0."""
    if wbs.current == ROOT:
        below = snapshot.activities
    else:
        below = branch_tasks(snapshot, subtree_ids(wbs.nodes, wbs.current), False)  # type: ignore[arg-type]
    return int((~below["is_complete"] & (below["total_float_d"] < 0)).sum())


def index_figure(label: str, result: CheckResult, help_text: str) -> tuple:
    """Return the card of one project index, as its check decided it; the check's note ends the help.

    "for review" when the check does not judge the value (status info), else "below 0.95" when it is flagged.
    """
    if result.note:
        help_text = f"{help_text}\n\n{ui.md_text(result.note)}"
    shown = ui.fmt_number(result.value, "{:.2f}")
    if result.status == "info":
        return label, shown, "for review", help_text, "off"
    is_flagged = result.value is not None and not pd.isna(result.value) and result.value < INDEX_FLOOR
    return label, shown, f"below {INDEX_FLOOR}" if is_flagged else None, help_text, "inverse"


def project_indices(update: Update) -> list[tuple]:
    """Return SPI, BEI and CPLI of the whole project, as Earned value and Schedule health compute them."""
    snapshot, store = update.snapshot, update.store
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


def show_table(tasks: pd.DataFrame, snapshot: Snapshot) -> None:
    """List the tasks drawn, with their download."""
    with st.expander("Table view"):
        ui.table(
            tasks[TABLE_COLUMNS],
            key="gantt_tasks",
            reading="gantt_tasks",
            empty=f"No task of {ui.md_text(snapshot.label)} matches the filters above: widen the WBS branch, the "
            "status, the category, the search, the code values or the Ask sentence.",
        )
        csv_download(tasks[TABLE_COLUMNS], f"gantt_{ui.stamp(snapshot.data_date)}.csv", sources=sources_of(snapshot))


show_page()
