from functools import partial
from uuid import uuid4

import pandas as pd
import streamlit as st

from xerscope.analysis import query
from xerscope.analysis.activity_trail import linked_chain, logic_by_update
from xerscope.analysis.changelog import changelog
from xerscope.analysis.explain import KPI_FORMULAS
from xerscope.analysis.logic_graph import links_with_driving, logic_graph
from xerscope.analysis.logic_history import change_by_update, task_by_update
from xerscope.analysis.relationship_changes import (
    RelationshipChanges,
    relationship_changes,
    relationships_awaited,
)
from xerscope.analysis.standards import builtin_standards
from xerscope.analysis.task_filters import branch_tasks, filtered_tasks
from xerscope.analysis.wbs import ROOT, path_to, rollup, subtree_ids
from xerscope.app import sign_in, ui
from xerscope.app.activity_details import logic, recalculated_links, show_card
from xerscope.app.baselines import baseline_for_checks
from xerscope.app.cache import (
    memo,
    metric_result,
    project_point,
)
from xerscope.app.code_picker import pick_activity_code
from xerscope.app.downloads import (
    csv_download,
    sources_of,
)
from xerscope.app.loading import (
    file_variants,
    refusals,
    session_lexicon,
    teach,
)
from xerscope.app.session import COMPARE_BL, COMPARE_FIRST, COMPARE_NONE, COMPARE_PREV
from xerscope.app.sets import show_steps
from xerscope.app.state import (
    checks_rule,
    compare_picker,
    page_header,
    require_store,
    snapshot_picker,
)
from xerscope.app.task_panel import chain_request, show_history, show_trail, task_from_row_id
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
OPEN_STATE_KEY = "gantt_open_state"  # (filtering, Ask text) of the last run: what the open branches were computed on
OPEN_EPOCH_KEY = "gantt_open_epoch"  # counted up when that state changes; the chart drops the branches it kept
CLICK_KEY = "gantt_clicked"  # the Activity ID of a click in the chart, until the run it causes
PICK_KEY = "gantt_task_pick"  # that list, with the number of picks made elsewhere (_list_key)
ELSEWHERE_KEY = "gantt_picked_elsewhere"  # that number
ASK_KEY = "gantt_ask"  # a sentence turned into filters (analysis/query.py), added to the widgets above
DROPPED_KEY = "gantt_ask_dropped"  # (sentence, [labels taken off with their × button])
CHOSEN_KEY = "gantt_ask_chosen"  # {"text": sentence, "chosen": {word: value}}: answers to Filter.clarify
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
FOCUS_KEY = "gantt_focus"  # {"codes": [...], "label": "P6-01 · Logic"} set by Schedule health; None otherwise
COMPARE_KEY = "gantt_cmp"
GANTT_FIGURES = ["% complete", "Forecast finish", "Labor hours", "Open critical", "Negative float"]
INDEX_FIGURES = ["SPI (labor units)", "BEI", "CPLI"]
INDEX_FLOOR = 0.95  # BEI and CPLI below it are flagged (DCMA-EA PAM 200.1 §3.1.2.3 and §3.1.2.4)
GANTT_HEIGHT = 760  # px at most (viz.gantt.fitted_height: less for a short tree); the chart scrolls inside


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


def _clear_ask() -> None:
    st.session_state[ASK_KEY] = ""
    st.session_state[DROPPED_KEY] = ("", [])


def _drop(sentence: str, label: str) -> None:
    """Take one understood filter off (its × button), for this sentence only."""
    held, labels = st.session_state.get(DROPPED_KEY, ("", []))
    st.session_state[DROPPED_KEY] = (sentence, [*(labels if held == sentence else []), label])


def _choose(text: str, word: str, value: str) -> None:
    """Keep the user's answer to one of the sentence's questions; another sentence drops it."""
    held = st.session_state.get(CHOSEN_KEY) or {}
    chosen = held.get("chosen", {}) if held.get("text") == text else {}
    st.session_state[CHOSEN_KEY] = {"text": text, "chosen": {**chosen, word: value}}


# The Ask field: a sentence turned into the page's filters (analysis/query.py: the grammar, the
# lexicon, the file's own labels; no model), the first control of the page. The answer (one
# sentence over the rows, the funnel line) is written into ``answer_box`` once the rows are
# known, below; a × button per filter understood takes it off. max_chars is the browser's; the
# server cuts too (a message sent past it), keeping one character more so the parser names the cut.
asked = ask_column.text_input(
    "Ask the schedule",
    placeholder='"critical not started in civil works", "jalons en retard", "crew tasks"…',
    key=ASK_KEY,
    icon=":material/search:",
    max_chars=query.MAX_CHARS,
    help='A sentence in English or French ("critical not started in civil works", "jalons en retard") turned '
    "into the page's filters from the file's own words; no model reads the schedule. Use it instead of the "
    "filters below; a × on a chip drops that filter.",
)[: query.MAX_CHARS + 1]
answer_box = st.container(key="ask_answer")
taught = st.session_state.get("taught", [])
# the variants of each source column, generated from every loaded file, in memory (never written)
generated = memo(("ask_variants",), query.variants, list(store), baseline=False)
lexicon = memo(  # the labels of every loaded file (memo's key names them all), rebuilt when a word is taught
    ("vocabulary", snapshot.source, tuple(taught)),
    query.vocabulary,
    snapshot,
    nodes,
    session_lexicon(),
    [other for other in store if other is not snapshot],
    query.lexicons(query.refuse(generated, refusals()), file_variants()),
    baseline=False,
)
ask = None
chosen_held = st.session_state.get(CHOSEN_KEY) or {}
chosen = chosen_held.get("chosen", {}) if chosen_held.get("text") == asked else {}
if asked:
    try:
        ask = memo(  # once per sentence, answers and update, baseline-independent
            ("ask", snapshot.source, asked, len(taught), tuple(sorted(chosen.items()))),
            query.parse_keywords,
            asked,
            lexicon,
            chosen,
            baseline=False,
        )
    except RecursionError:  # parentheses nested past the recursive parser: said, never echoed
        st.warning("This sentence nests too many parentheses to be read.")
if ask is not None:  # the filters taken off this sentence (× buttons), from query.without
    held, dropped = st.session_state.get(DROPPED_KEY, ("", []))
    for label in dropped if held == asked else []:
        ask = query.without(ask, label, lexicon)
if ask is not None and ask.matched:  # what was understood, one button each: "Critical ×" takes it off
    with st.container(horizontal=True, gap="small", key="ask_chips"):
        for label in ask.matched:
            st.button(
                f"{ui.md_text(label)} ×",
                key=f"ask_drop:{label}",
                help="Remove this filter",
                on_click=_drop,
                args=(asked, label),
            )
if ask is not None:
    # a word naming several code values or types of one name: nothing filtered on it until a
    # click picks one (query.Filter.clarify); the choice is kept for this sentence
    for word in dict.fromkeys(choice.word for choice in ask.clarify):
        with st.container(horizontal=True, gap="small", vertical_alignment="center", key=f"clarify_{word}"):
            st.markdown(f"Which **{ui.md_text(word)}**:")
            for choice in (c for c in ask.clarify if c.word == word):
                if st.button(
                    ui.md_text(choice.label),
                    key=f"clarify_{word}_{choice.value}",
                    type="tertiary",
                    help="Picks which code value or type the word meant when the file has several of that name. "
                    "Click one; the choice is kept for this sentence.",
                ):
                    _choose(asked, word, choice.value)
                    st.rerun()
    # a word nothing holds: the closest labels, a click teaches it for the session; the first
    # MAX_FUZZY words only, each searched once per update and lexicon
    for word in ask.ignored[: query.MAX_FUZZY]:
        offers = memo(
            ("suggest", snapshot.source, word, len(taught)),
            query.suggestions,
            word,
            lexicon,
            baseline=False,
        )
        if offers:
            with st.container(horizontal=True, gap="small", vertical_alignment="center", key=f"teach_{word}"):
                st.markdown(f"Did you mean, for **{ui.md_text(word)}**:")
                for kind, label, _ratio in offers:
                    if st.button(
                        ui.md_text(label),
                        key=f"teach_{word}_{kind}_{label}",  # a WBS node and a resource may share a label
                        type="tertiary",
                        help="Teaches, for this session, that the word you typed means this label of the file. "
                        "Click the right one; a pick is kept for review in the lexicon folder of the server.",
                    ):
                        st.session_state["teach_unrecorded"] = not teach(word, label, kind)
                        st.rerun()
    if st.session_state.pop("teach_unrecorded", False):  # neutral: the visitor's word is never echoed
        st.caption("Taught for this session; not kept as a suggestion.")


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
    key=NODE_KEY,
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
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key="gantt_crumbs"):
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


def index_figure(label: str, value: float | None, help_text: str) -> tuple:
    """One project index of the readout; "below 0.95" under it when it is flagged."""
    is_flagged = value is not None and not pd.isna(value) and value < INDEX_FLOOR
    return label, ui.fmt_number(value, "{:.2f}"), f"below {INDEX_FLOOR}" if is_flagged else None, help_text, "inverse"


def project_indices() -> list[tuple]:
    """SPI, BEI and CPLI of the whole project, as Earned value and Schedule health compute them."""
    point = project_point(snapshot)
    checks = builtin_standards()["DCMA"]
    whole = "Whole project, whatever the focus."
    bei, cpli = (metric_result(checks[metric_id], snapshot, store).value for metric_id in ("DCMA-14", "DCMA-13"))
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


with filters:
    status = st.multiselect(
        "Status",
        list(STATUS.values()),
        placeholder="All",
        help="Keeps the tasks with the picked P6 status (Not started, In progress, Complete). Empty keeps all.",
    )
    categories = st.multiselect(
        "Float",
        CATEGORY_ORDER,
        placeholder="All",
        help="Keeps the tasks of the picked float category: Critical (P6 critical, float ≤ 0 d or driving "
        "path), Near critical (total float ≤ 10 wd), Normal, Complete (thresholds in `config.py`). "
        "Use it to see the critical and near-critical work alone.",
    )
    search = st.text_input(
        "Search",
        placeholder="Task ID or name",
        max_chars=ui.FILTER_CHARS,
        help="Keeps the tasks whose Task ID or name contains the text, ignoring case and accents.",
    )
    code_type, code_ids = pick_activity_code(snapshot, "gantt")
show_links = filters.toggle(
    "Logic links",
    value=True,
    help="Draws the relationships between the tasks shown and what changed in them since the update compared "
    "with; the legend above the chart shows or hides each kind. Switch it off to read the bars alone.",
)
hide_loe = filters.toggle(
    "Hide LOE",
    value=True,
    help="Leaves out Level of Effort tasks, whose bars span their predecessors and successors and carry "
    "no float of their own. Switch it off to see hammocks and management tasks.",
)
# st.selectbox types its value as None-able for an empty option list; nodes always holds the ROOT row
branch_ids = set(nodes["wbs_id"]) if current == ROOT else subtree_ids(nodes, current)  # type: ignore[arg-type]
branch = nodes[nodes["wbs_id"].isin(branch_ids)]
# "LOE" in the sentence overrides the toggle
in_branch = branch_tasks(
    snapshot, None if current == ROOT else branch_ids, hide_loe=hide_loe and not (ask is not None and ask.loe)
)
in_branch = in_branch.assign(category=categorise(in_branch))
tasks = filtered_tasks(in_branch, snapshot, status, categories, search, code_type, code_ids)
ask_funnel = None
if ask is not None:  # the sentence's filters, intersected with the widgets', one funnel step each
    ask_funnel = query.apply(ask, tasks, snapshot, nodes, baseline)  # "late" reads the page's baseline
    tasks = ask_funnel.rows
    with answer_box:  # the banner: the sentence's answer, amber when a word was left out, "Show all"
        # nothing understood but words left out: no row (query.apply); only stop words: no filter
        if ask_funnel.steps:  # in the question's language
            said = query.answer(ask, ask_funnel, lexicon, query.language(asked))
        elif ask.clarify:
            said = "Pick one of the choices below: nothing is filtered on that word until then."
        else:
            said = "No filter: showing all."
        banner = st.container(
            border=True,
            horizontal=True,
            vertical_alignment="center",
            key="ask_banner_warn" if ask.ignored or ask.confidence < query.SURE else "ask_banner",
        )
        with banner:
            st.markdown(ui.md_text(said), width="stretch")
            st.button(
                "Show all",
                key="ask_clear",
                type="tertiary",
                icon=":material/close:",
                on_click=_clear_ask,
                help="Empties the Ask field and its filters; every task of the branch is drawn again.",
            )
        how = " · unsure reading" if ask.confidence < query.SURE else ""
        st.caption((ui.md_text(query.funnel_line(ask_funnel)) if ask_funnel.steps else "no filter") + how)
focus = st.session_state.get(FOCUS_KEY)  # the tasks a check listed (Schedule health)
if focus:
    tasks = tasks[tasks["task_code"].isin(focus["codes"])]
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        st.markdown(f"Showing the **{len(tasks)}** tasks of **{ui.md_text(focus['label'])}**")
        if st.button(
            "Show all",
            icon=":material/close:",
            key="gantt_focus_clear",
            type="tertiary",
            help="Drops the focus a Schedule health check set (its listed tasks) and draws the whole branch again.",
        ):
            st.session_state[FOCUS_KEY] = None
            st.rerun()
filtering = len(tasks) < len(in_branch)  # every status ticked filters nothing: the outline stays closed


if filtering:
    st.caption(f"{len(tasks)} of {len(in_branch)} tasks drawn: the filters hide the others.")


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
    state = (filtering, asked)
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
    """Whether the session already holds this analysis (app/cache.py: memo, of the analyses that read no baseline)."""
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
    is_held = st.session_state.get(SENT_KEY) == drawing
    st.session_state[SENT_KEY] = drawing
    return options | {"drawing": drawing, "is_held": is_held}


def _send_again() -> None:
    """The browser was sent a drawing it did not get, replaced by the next one before it was shown."""
    st.session_state.pop(SENT_KEY, None)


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
            compare_label=compare_label or "",
            height=GANTT_HEIGHT,
            open_epoch=epoch,
        ),
        key=CHART_KEY,
        on_picked_change=_clicked,  # a click on an activity row sends "a:<Activity ID>"
        on_focus_change=lambda: None,  # a double click on a WBS row sends "w:<wbs_id>"
        on_opened_change=partial(_open_sent, CHART_KEY, "opened"),  # a card of the sheet sends a Task ID
        on_missing_change=_send_again,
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
        key=_list_key(),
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
            key=GRAPH_SINCE_KEY,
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
            key=TRAIL_LEVELS_KEY,
            width=130,
            help="How many links to follow back from the task shown: 1 draws its predecessors, 2 adds theirs, "
            "and so on, one column per layer. Trace Logic's own steppers set the same value.",
        )
        st.number_input(
            "Layers after",
            min_value=0,
            max_value=TRAIL_MAX_LEVELS,
            value=1,
            key=TRAIL_AFTER_KEY,
            width=130,
            help="How many links to follow forward from the task shown: 1 draws its successors, 0 none.",
        )
        st.toggle(
            "Driving links only",
            key=TRAIL_DRIVING_KEY,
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
    ui.LOGIC_GRAPH(
        data=logic_graph_data(
            graph.nodes,
            graph.links,
            graph.changes,
            ui.fmt_date(old.data_date) if since else "",
            by_update,
            layers,
            previous=trail[-2] if len(trail) > 1 else "",
        ),
        key=GRAPH_KEY,
        on_layers_change=_set_layers,  # its steppers send [before, after]
        on_traced_change=partial(_open_sent, GRAPH_KEY, "traced"),  # a click on a card sends its Task ID
        on_back_change=_trace_previous,
    )


def show_chain(task_code: str) -> None:
    """The chain controls; asked, the Gantt draws the chain alone (the focus a Schedule health check sets)."""
    asked = chain_request(task_code)
    if asked is None:
        return
    direction, depth, driving_only = asked
    links = recalculated_links(snapshot)
    if links is None:  # no recalculation: every link is followed, none is known to drive
        links = snapshot.relationships.assign(driving=False)
    codes = linked_chain(links, task_code, direction, depth, driving_only)
    which = "driving links" if driving_only else "links"
    st.session_state[FOCUS_KEY] = {"codes": codes, "label": f"{task_code} · {direction}, {depth} {which} deep"}
    st.rerun(scope="app")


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
        show_chain(task_code)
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
            ("Focus", node["wbs_code"] if current != ROOT else "Whole project", None, node["wbs_name"]),
            (
                "% complete",
                ui.fmt_number(node["pct_complete"], "{:.1f} %"),
                None,
                f"Weighted by {node['weight']}",
            ),
            ("Labor hours", f"{node['actual_hr']:,.0f} / {node['budget_hr']:,.0f}", None, "Actual / budgeted"),
            ("Open critical", int(node["critical"])),
            (
                "Negative float",
                negative_float_count(),
                None,
                "Open tasks of the focus with a total float below 0: they finish later than a constraint or the "
                "project's Must Finish By allows.",
            ),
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
    # a finished task has no float or remaining duration: a dash, not "None"
    shown, overrides = ui.numbers_as_text(tasks[table_columns], ["total_float_d", "remaining_d"])
    ui.table(
        shown,
        overrides=overrides,
        key="gantt_tasks",
        reading="gantt_tasks",
        empty=f"No task of {snapshot.label} matches the filters above: widen the WBS branch, the status, the "
        "category, the search, the code values or the Ask sentence.",
    )
    csv_download(tasks[table_columns], f"gantt_{ui.stamp(snapshot.data_date)}.csv", sources=sources_of(snapshot))
