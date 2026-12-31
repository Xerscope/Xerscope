"""Tasks: P6's Activities view.

Above, the WBS tree and the activities under each node in P6 order, drawn by the Gantt's component
without its timeline (viz.gantt_data): a WBS row folds open and closed, its band shaded by its level;
the columns are original and remaining duration, % complete, start, finish, total float. A click on an
activity selects it. Below, for the activity selected, P6's Activity Details tabs (activity_details):
General, Status, Resources, Relationships (predecessors on the left, successors on the right, the driving
flag recalculated by the CPM), Constraints. Every value is read from the update picked. A sentence in Ask keeps
some tasks: the tree holds them and their branches, open.
"""

from functools import partial
from uuid import uuid4

import pandas as pd
import streamlit as st

from xerscope.analysis.schedule.wbs import ROOT, rollup
from xerscope.app.access import sign_in
from xerscope.app.base import ui
from xerscope.app.baseline.baselines import baseline_for_checks
from xerscope.app.page.activity_details import show_activity_details
from xerscope.app.page.ask_field import ask_sentence, asked_funnel
from xerscope.app.page.cache import memo
from xerscope.app.page.gantt_drawing import drawing_to_send, send_again
from xerscope.app.page.state import page_header, require_store, snapshot_picker
from xerscope.app.page.task_panel import task_from_row_id
from xerscope.viz import categorise, gantt_rows
from xerscope.viz.gantt import ACTIVITIES_COLUMNS, gantt_data, open_row_ids

PICKED_KEY = "tasks_picked"  # the Activity ID whose details are shown, kept across reruns
TREE_KEY = "tasks_tree"  # the component's state: the row id of the last click
SENT_KEY = "tasks_sent"  # the drawing whose rows the browser was sent
TREE_HEIGHT = 560  # px at most; the tree scrolls inside

store = require_store()
top = st.container()
ask_column, snapshot_column = st.columns([2.2, 1.7], vertical_alignment="bottom")
with snapshot_column:
    snapshot = snapshot_picker(store, "Update", key="tasks_snap")
with top:
    page_header(
        "Tasks",
        store,
        snapshot,
        lead="The WBS and its tasks as P6's Activities view lists them. Click a task for its details: "
        "General, Status, Resources, Relationships (predecessors on the left, successors on the right), Constraints.",
    )


def pick(task_code: str) -> None:
    """Show the details of a task picked on the page (tree, relationships, buttons), when it is one of the update."""
    if task_code in set(snapshot.activities["task_code"]):
        st.session_state[PICKED_KEY] = task_code


def _clicked() -> None:
    """Select the activity clicked in the tree: the browser sends its row id ("a:<Activity ID>"), nothing else."""
    pick(task_from_row_id(st.session_state[TREE_KEY].get("picked")) or "")


def tree_rows(tasks: pd.DataFrame, nodes: pd.DataFrame, is_filtering: bool) -> list[dict]:
    """Return the Gantt's rows of ``tasks``: each WBS node followed by its activities, in P6 order.

    ``is_filtering``: the nodes without any of these tasks below them are left out.
    """
    return gantt_rows(tasks.assign(category=categorise(tasks)), nodes, keep_empty=not is_filtering)


def show_tree(picked: str | None) -> None:
    """Show the WBS tree, the top level open and, with an activity selected, the branch that holds it."""
    tasks = snapshot.activities
    picked_wbs_id = tasks.loc[tasks["task_code"] == picked, "wbs_id"].iloc[0] if picked else None
    ui.GANTT(
        data=gantt_data(
            rows,
            **drawing_to_send(SENT_KEY, page_run),
            open_ids=open_row_ids(rows, nodes, set(nodes["wbs_id"]), ROOT, picked_wbs_id, is_filtering),
            selected=f"a:{picked}" if picked else None,
            height=TREE_HEIGHT,
            columns=ACTIVITIES_COLUMNS,
            timeline=False,
            level_bands=True,
        ),
        key=TREE_KEY,
        on_picked_change=_clicked,
        on_focus_change=lambda: None,  # a double click on a WBS row: the Gantt page's focus, not used here
        on_missing_change=partial(send_again, SENT_KEY),
    )


def show_details_header(picked: str) -> None:
    """Show P6's details header: the task, by Task ID and name, and buttons to the tasks before and after it."""
    position = task_codes.index(picked)
    previous_code = task_codes[max(position - 1, 0)]
    next_code = task_codes[min(position + 1, len(task_codes) - 1)]
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.button(
            "Previous task",
            icon=":material/arrow_upward:",
            key="tasks_previous",
            type="tertiary",
            disabled=position == 0,
            on_click=pick,
            args=(previous_code,),
            help="Shows the task above this one in the tree.",
        )
        st.button(
            "Next task",
            icon=":material/arrow_downward:",
            key="tasks_next",
            type="tertiary",
            disabled=position == len(task_codes) - 1,
            on_click=pick,
            args=(next_code,),
            help="Shows the task below this one in the tree.",
        )
        name = snapshot.by_code.loc[[picked], "task_name"].iloc[0]
        st.markdown(f"**{ui.md_text(picked)}** · {ui.md_text(name)}")


def picked_task() -> str | None:
    """Return the task picked, None when there is none or the update shown does not have it."""
    held = st.session_state.get(PICKED_KEY)
    return held if held in task_codes else None


@st.fragment
@sign_in.checked
def tree_and_details() -> None:
    """Show the tree and the details of the task picked.

    Picking a task runs this part alone: the rows, unchanged, are not sent to the browser again.
    """
    picked = picked_task()
    show_tree(picked)
    if picked is None:
        st.caption(nothing_picked)
        return
    show_details_header(picked)
    show_activity_details(snapshot, picked, pick_task=pick)


nodes = memo(("tasks_nodes", snapshot.source), rollup, snapshot)
sentence = ask_sentence(ask_column, "tasks")
asked = asked_funnel(sentence, "tasks", snapshot.activities, snapshot, nodes, baseline_for_checks(snapshot))
is_filtering = asked is not None
if asked is None:
    rows = memo(("tasks", snapshot.source), tree_rows, snapshot.activities, nodes, is_filtering)
else:
    rows = tree_rows(asked.rows, nodes, is_filtering)
    st.caption(f"{len(asked.rows)} of {len(snapshot.activities)} tasks shown: the filters of Ask hide the others.")
task_codes = [row["code"] for row in rows if row["kind"] == "task"]  # the tree's activities, in its order
if task_codes:
    nothing_picked = "Select a task in the tree for its details."
elif is_filtering and not snapshot.activities.empty:
    nothing_picked = "No task meets the filters of Ask."
else:
    nothing_picked = f"{ui.md_text(snapshot.label)} holds no task."
page_run = uuid4().hex  # the drawing: the rows change with a run of the whole page only
ui.reading_popover("tasks_table")
tree_and_details()
