"""The two widgets that pick a task code, a P6 Activity Code or a text user defined field, then its values.

Drawn on a page that filters tasks by task code (the Gantt). The values come from the
snapshot shown; nothing but the picked labels and typed texts comes back from the browser.
"""

from __future__ import annotations

from collections.abc import Collection

import streamlit as st

from xerscope.analysis.schedule.task_filters import (
    MOST_VALUES_TO_GROUP,
    NO_VALUE,
    CodeFilter,
    code_types_to_group_by,
    code_value_labels,
    tasks_without_value,
)
from xerscope.app.base import ui
from xerscope.xer.model import Snapshot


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


def _values_offered(snapshot: Snapshot, code_type: str) -> list[str]:
    """Return the labels of the values of ``code_type``, then `NO_VALUE` when a task of ``snapshot`` has none.

    Streamlit's list matches a typed text on every entry, and cannot leave one out: Enter on "no" picks `NO_VALUE` too.
    It comes back as if picked by hand, so the help says it.
    """
    labels = list(code_value_labels(snapshot, code_type))
    is_offered = NO_VALUE not in labels and tasks_without_value(snapshot, [code_type])
    return [*labels, NO_VALUE] if is_offered else labels


def _filter_of(
    snapshot: Snapshot, code_type: str | None, picks: list[str], listed: frozenset[str]
) -> CodeFilter | None:
    """Return the filter on ``picks``, which names ``code_type`` by its P6 name; None when nothing is picked."""
    if not picks:
        return None
    values = snapshot.code_values
    return CodeFilter(values.loc[values["code_type"] == code_type, "type_name"].iloc[0], tuple(picks), listed)


def _draw_code_widgets(snapshot: Snapshot, key_prefix: str) -> tuple[str | None, CodeFilter | None]:
    """Draw the two widgets; return the code type picked (the file's label) and the filter, None without a value."""
    code_type, code_filter = None, None
    if not snapshot.code_values.empty:  # the file's task codes, if it has any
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
        values = _values_offered(snapshot, code_type) if code_type else []
        key = f"{key_prefix}_code_values:{code_type}"  # another code type starts with nothing picked
        placeholder = "Pick a task code first"
        if code_type:
            placeholder = "Type to search; pick a value, or press Enter to keep every value containing the text"
        picks = value_column.multiselect(
            "Code values",
            values,
            placeholder=placeholder,
            accept_new_options=True,
            filter_mode="contains",
            disabled=code_type is None,
            help="The values of the picked code type to keep; a typed text followed by Enter keeps every value "
            "containing it. (no value) keeps the tasks assigned none; the list searches it like a value, so a text it "
            'contains, such as "no" or "e", picks it too: remove it if you do not want it. Use it to narrow to a few '
            "values when the type has many.",
            key=key,
        )
        code_filter = _filter_of(snapshot, code_type, picks, _picked_from_the_list(key, picks, values))
    return code_type, code_filter


def types_to_group_by(snapshot: Snapshot) -> list[str]:
    """Return the task codes a page may group by, and name in a caption the user defined fields with too many values."""
    code_types, left_out = code_types_to_group_by(snapshot)
    if left_out:
        st.caption(
            f"Not listed to group by, more than {MOST_VALUES_TO_GROUP} different values: "
            f"{ui.md_text(', '.join(left_out))}. The Gantt filters on any of them."
        )
    return code_types


def pick_activity_code(snapshot: Snapshot, key_prefix: str) -> tuple[str | None, set[str] | None]:
    """Draw the two widgets; return the code type picked and the ``code_id`` of the values it keeps.

    A value picked from the suggestions is that value exactly ("equals"), also once another update is
    shown, which may not hold it; a text typed keeps every value containing it ("contains").
    Returns ``(None, None)`` when the file has no task code,
    and ``code_ids`` None when no value is picked: no filter on the code. ``key_prefix`` names the
    page, so that each page keeps its own picks.
    """
    code_type, code_filter = _draw_code_widgets(snapshot, key_prefix)
    if code_type is None or code_filter is None:  # nothing picked: no filter on the code
        return code_type, None
    return code_type, code_filter.code_ids(snapshot)[code_type]


def pick_code_filter(snapshot: Snapshot, key_prefix: str) -> CodeFilter | None:
    """Draw the two widgets; return the filter they make, None when no value is picked.

    The filter names the code type by its P6 name, so it holds in every file of the series.
    """
    return _draw_code_widgets(snapshot, key_prefix)[1]
