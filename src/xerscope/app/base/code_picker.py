"""The widgets that pick a task code, a P6 Activity Code or a text user defined field, then the tasks it keeps.

Drawn on a page that filters tasks by task code (the Gantt). The values come from the
snapshot shown; nothing but the picked labels and typed texts comes back from the browser.
"""

from __future__ import annotations

from collections.abc import Collection

import streamlit as st

from xerscope.analysis.schedule.task_filters import (
    MOST_VALUES_TO_GROUP,
    CodeFilter,
    code_types_of_name,
    code_types_to_group_by,
    code_value_labels,
    task_counts,
    tasks_without_value,
)
from xerscope.app.base import ui
from xerscope.xer.model import Snapshot

MOST_VALUES_TO_COUNT = 20  # more would fill the page


def _picked_from_the_list(key: str, picks: list[str], labels: Collection[str]) -> frozenset[str]:
    """Return the ``picks`` of the widget ``key`` taken from its list, not typed.

    Settled when a pick appears, on the ``labels`` offered then, and kept in the session while it stays: the update
    shown next may not hold the value.
    """
    memory = f"{key}:from_list"
    known = st.session_state.get(memory, {})
    from_list = {pick: known.get(pick, pick in labels) for pick in picks}
    st.session_state[memory] = from_list
    return frozenset(pick for pick, is_listed in from_list.items() if is_listed)


def _type_name(snapshot: Snapshot, code_type: str) -> str:
    """Return the P6 name of ``code_type``, the same in every file of the series."""
    values = snapshot.code_values
    return values.loc[values["code_type"] == code_type, "type_name"].iloc[0]


def _show_task_counts(snapshot: Snapshot, code_type: str, code_types: list[str]) -> None:
    """Say how many tasks each value of ``code_type`` keeps, and how many have none, all the page's filter reads.

    ``code_types``: the types that filter reads, ``code_type`` and, on most pages, the others of its name. An Activity
    Code is named by its path alone: its description is in the list.
    """
    without_value = len(tasks_without_value(snapshot, code_types))
    labels = code_value_labels(snapshot, code_type)
    if len(labels) > MOST_VALUES_TO_COUNT:
        st.caption(f"In this update: {len(labels)} values · tasks without a value {without_value}")
        return
    counts, paths = task_counts(snapshot, code_types), snapshot.code_paths(code_type)
    said = [f"{ui.md_text(paths[code_id])} {counts[label]}" for label, code_id in labels.items()]
    st.caption(f"Tasks in this update: {' · '.join([*said, f'without a value {without_value}'])}")


def _draw_values(snapshot: Snapshot, code_type: str | None, key: str) -> tuple[list[str], frozenset[str]]:
    """Draw the list of the values of ``code_type``; return the picks, and those of them taken from the list."""
    by_label, placeholder = {}, "Pick a task code first"
    if code_type:
        by_label = code_value_labels(snapshot, code_type)
        placeholder = "Type to search; pick a value, or press Enter to keep every value containing the text"
    picks = st.multiselect(
        "Code values",
        list(by_label),
        placeholder=placeholder,
        accept_new_options=True,
        filter_mode="contains",
        disabled=code_type is None,
        help="The values of the picked code type to keep; a typed text followed by Enter keeps every value "
        "containing it. Use it to narrow to a few values when the type has many.",
        key=key,
    )
    return picks, _picked_from_the_list(key, picks, by_label)


def _draw_code_widgets(snapshot: Snapshot, key_prefix: str) -> tuple[str | None, CodeFilter | None]:
    """Draw the widgets of a file with task codes; return the type picked and the filter, None when it is empty."""
    type_column, value_column = st.columns([1, 2])
    code_type = type_column.selectbox(
        "Task code",
        list(dict.fromkeys(snapshot.code_values["code_type"])),
        index=None,
        placeholder="None",
        help="Picks one P6 activity code (ACTVTYPE) or one text user defined field of the tasks (UDFTYPE); its "
        "values then filter the page's tasks. Use it to read one trade, area or contract on its own; None keeps "
        "every task.",
    )
    with value_column:  # another code type starts with nothing picked
        picks, listed = _draw_values(snapshot, code_type, f"{key_prefix}_code_values:{code_type}")
    if code_type is None:
        return None, None
    # drawn also when every task has a value: a tick kept for the next update
    without_value = st.checkbox(
        "Tasks without a value",
        help="Adds the tasks assigned no value of the picked task code to those of the values picked; alone, keeps "
        "only them. Use it to find the work that no trade, area or contract holds.",
        key=f"{key_prefix}_without_value:{code_type}",
    )
    if picks or without_value:
        return code_type, CodeFilter(_type_name(snapshot, code_type), tuple(picks), listed, without_value)
    return code_type, None


def types_to_group_by(snapshot: Snapshot) -> list[str]:
    """Return the task codes a page may group by, and name in a caption the user defined fields with too many values."""
    code_types, left_out = code_types_to_group_by(snapshot)
    if left_out:
        st.caption(
            f"Not listed to group by, more than {MOST_VALUES_TO_GROUP} different values: "
            f"{ui.md_text(', '.join(left_out))}. The Gantt filters on any of them."
        )
    return code_types


def pick_activity_code(snapshot: Snapshot, key_prefix: str) -> tuple[str | None, set[str] | None, bool]:
    """Draw the widgets; return the code type picked, the ``code_id`` of the values kept, and the tick.

    A value picked from the suggestions is that value exactly ("equals"), also once another update is
    shown, which may not hold it; a text typed keeps every value containing it ("contains").
    Returns no code type when the file has none or none is picked, and ``code_ids`` None when nothing is
    picked nor ticked: no filter on the code. ``key_prefix`` names the page, so that each page keeps its own picks.
    """
    if snapshot.code_values.empty:
        return None, None, False
    code_type, code_filter = _draw_code_widgets(snapshot, key_prefix)
    if code_type is None:
        return None, None, False
    _show_task_counts(snapshot, code_type, [code_type])
    if code_filter is None:
        return code_type, None, False
    return code_type, code_filter.code_ids(snapshot)[code_type], code_filter.without_value


def pick_code_filter(snapshot: Snapshot, key_prefix: str) -> CodeFilter | None:
    """Draw the widgets; return the filter they make, None when nothing is picked nor ticked.

    The filter names the code type by its P6 name, so it holds in every file of the series.
    """
    if snapshot.code_values.empty:
        return None
    code_type, code_filter = _draw_code_widgets(snapshot, key_prefix)
    if code_type is not None:
        _show_task_counts(snapshot, code_type, code_types_of_name(snapshot, _type_name(snapshot, code_type)))
    return code_filter
