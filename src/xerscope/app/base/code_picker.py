"""The widgets that pick a task code, a P6 Activity Code or a text user defined field, then the tasks it keeps.

One filter for the session (``CODE_FILTER``), in force on the Gantt, PPC & progress and Earned value; the Debug page
holds its own. The values come from the snapshot shown; nothing but the picked labels and typed texts comes back from
the browser.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace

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
from xerscope.app.base.session import CODE_FILTER, FILTER_ASIDE
from xerscope.xer.model import Snapshot

MOST_VALUES_TO_COUNT = 20  # more would fill the page


@dataclass(frozen=True)
class PickedCode:
    """What the reader picked, held in the session: Streamlit forgets the widgets of a page left.

    ``code_type`` is the file's label of the code, None when none is picked; ``listed``, the ``picks`` taken from the
    list, not typed: settled when a pick appears, on the labels offered then, for the update shown next may not hold
    the value.
    """

    code_type: str | None = None
    picks: tuple[str, ...] = ()
    listed: frozenset[str] = frozenset()
    without_value: bool = False

    def is_filter(self) -> bool:
        """Return whether it filters the tasks: a code alone does not."""
        return bool(self.picks) or self.without_value


NOTHING_PICKED = PickedCode()


def _held(holder: str) -> PickedCode:
    return st.session_state.get(holder) or NOTHING_PICKED


def _hold(holder: str, picked: PickedCode | None) -> None:
    """Hold what the reader has just picked or cleared: it replaces the session's filter put aside, if any."""
    st.session_state[holder] = picked
    if holder == CODE_FILTER:
        st.session_state.pop(FILTER_ASIDE, None)


def _hold_code(holder: str, key: str) -> None:
    """Hold the code picked in the widget ``key``, with no value and no tick: those were of another code."""
    _hold(holder, PickedCode(st.session_state[key]))


def _hold_picks(holder: str, key: str, code_type: str, labels: Collection[str]) -> None:
    """Hold the picks of the widget ``key``, drawn for ``code_type`` with ``labels`` in its list."""
    held = _held(holder)
    if held.code_type != code_type:  # cleared, or another code picked, in the same run
        return
    picks = tuple(st.session_state[key])
    just_listed = set(labels) - set(held.picks)
    _hold(holder, replace(held, picks=picks, listed=(held.listed | just_listed) & set(picks)))


def _hold_tick(holder: str, key: str, code_type: str) -> None:
    """Hold the tick of the widget ``key``, drawn for ``code_type``."""
    held = _held(holder)
    if held.code_type == code_type:
        _hold(holder, replace(held, without_value=st.session_state[key]))


def put_filter_aside() -> None:
    """Put the session's filter aside for the Gantt, where it could hide the tasks a page opens there.

    It is in force again on the next page shown (``session.set_page_shown``), unless another is picked on the Gantt.
    """
    if _held(CODE_FILTER).is_filter():
        st.session_state[FILTER_ASIDE] = st.session_state.pop(CODE_FILTER)


def _show_held(key: str, value: object) -> str:
    """Set the widget ``key`` to the ``value`` held when it shows another; return ``key``.

    Not on every run: the browser takes a value set here for its own, and would lose a pick made meanwhile.
    """
    if st.session_state.get(key) != value:
        st.session_state[key] = value
    return key


def _held_in(snapshot: Snapshot, holder: str) -> PickedCode:
    """Return what is held when ``snapshot`` lists its code, else nothing: it is kept for the updates that do."""
    held = _held(holder)
    return held if held.code_type in set(snapshot.code_values["code_type"]) else NOTHING_PICKED


def _held_to_draw(snapshot: Snapshot, holder: str) -> PickedCode:
    """Return what the widgets show on ``snapshot``, which start afresh when it does not list the code held.

    Where the page then ends by ``st.stop()``, Streamlit keeps the picks of the widgets left and the browser drops
    them: back on an update that lists the code, the list would look empty under a filter in force.
    """
    held = _held_in(snapshot, holder)
    if held != _held(holder):
        ui.start_afresh(CODE_FILTER)
    return held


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


def _draw_values(snapshot: Snapshot, held: PickedCode, holder: str) -> None:
    """Draw the list of the values of the code ``held``, on the picks held."""
    code_type, by_label, placeholder = held.code_type, {}, "Pick a task code first"
    if code_type:
        by_label = code_value_labels(snapshot, code_type)
        placeholder = "Type to search; pick a value, or press Enter to keep every value containing the text"
    key = ui.fresh_key(CODE_FILTER, f"{holder}:values:{code_type}")
    st.multiselect(
        "Code values",
        list(by_label),
        placeholder=placeholder,
        accept_new_options=True,
        filter_mode="contains",
        disabled=code_type is None,
        help="The values of the picked code type to keep; a typed text followed by Enter keeps every value "
        "containing it. Use it to narrow to a few values when the type has many.",
        key=_show_held(key, list(held.picks)),
        on_change=_hold_picks,
        args=(holder, key, code_type, frozenset(by_label)),
    )


def _draw_code_widgets(snapshot: Snapshot, held: PickedCode, holder: str) -> tuple[str | None, CodeFilter | None]:
    """Draw the widgets of a file with task codes; return the type picked and the filter, None when it is empty.

    They show ``held``, and a change in one is written in the session key ``holder`` before the page is drawn.
    """
    type_column, value_column = st.columns([1, 2])
    key = ui.fresh_key(CODE_FILTER, f"{holder}:code")
    type_column.selectbox(
        "Task code",
        list(dict.fromkeys(snapshot.code_values["code_type"])),
        index=None,
        placeholder="None",
        help="Picks one P6 activity code (ACTVTYPE) or one text user defined field of the tasks (UDFTYPE); its "
        "values then filter the page's tasks. Use it to read one trade, area or contract on its own; None keeps "
        "every task.",
        key=_show_held(key, held.code_type),
        on_change=_hold_code,
        args=(holder, key),
    )
    with value_column:  # another code type starts with nothing picked
        _draw_values(snapshot, held, holder)
    if held.code_type is None:
        return None, None
    # drawn also when every task has a value: a tick kept for the next update
    key = ui.fresh_key(CODE_FILTER, f"{holder}:without_value:{held.code_type}")
    st.checkbox(
        "Tasks without a value",
        help="Adds the tasks assigned no value of the picked task code to those of the values picked; alone, keeps "
        "only them. Use it to find the work that no trade, area or contract holds.",
        key=_show_held(key, held.without_value),
        on_change=_hold_tick,
        args=(holder, key, held.code_type),
    )
    if held.is_filter():
        type_name = _type_name(snapshot, held.code_type)
        return held.code_type, CodeFilter(type_name, held.picks, held.listed, held.without_value)
    return held.code_type, None


def _kept_words(held: PickedCode) -> str:
    """Return the values and texts picked and the tick, as the sentence of the filter names them."""
    picks = [ui.md_text(pick) for pick in held.picks]
    return ", ".join([*picks, "tasks without a value"] if held.without_value else picks)


def say_code_filter(snapshot: Snapshot, effect: str, reads_one_code: bool = False) -> None:
    """Say in view that the page is filtered: the code, its values and the ``effect``, with the button that clears it.

    ``reads_one_code``: the page reads the code picked alone, not every code of its name. An update that does not list
    the code is read whole: one line says that the filter waits. Nothing is said when nothing is picked nor ticked.
    """
    held = _held(CODE_FILTER)
    if not held.is_filter():
        return
    if _held_in(snapshot, CODE_FILTER) != held:
        st.caption(
            f"The task code {ui.md_text(held.code_type)} is not listed under this name in this update: every task is "
            "read. The filter on it applies again in an update that lists it."
        )
        return
    name = held.code_type if reads_one_code else _type_name(snapshot, held.code_type)
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        st.caption(f"Filtered on {ui.md_text(name)}: {_kept_words(held)}. {effect}")
        st.button(
            "Clear the filter",
            icon=":material/close:",
            key=f"{CODE_FILTER}_clear",
            type="tertiary",
            help="Drops the task code and its values on the Gantt, PPC & progress and Earned value: every task is "
            "read again.",
            on_click=_hold,
            args=(CODE_FILTER, None),
        )


def say_filter_put_aside() -> None:
    """Say on the Gantt which filter is put aside, and when it is in force again; nothing when none is."""
    aside = st.session_state.get(FILTER_ASIDE)
    if aside is not None:
        st.caption(
            f"The filter on {ui.md_text(aside.code_type)}: {_kept_words(aside)} is put aside: it could hide what was "
            'opened here. "Back to", or any other page, sets it again.'
        )


def types_to_group_by(snapshot: Snapshot) -> list[str]:
    """Return the task codes a page may group by, and name in a caption the user defined fields with too many values."""
    code_types, left_out = code_types_to_group_by(snapshot)
    if left_out:
        st.caption(
            f"Not listed to group by, more than {MOST_VALUES_TO_GROUP} different values: "
            f"{ui.md_text(', '.join(left_out))}. The Gantt filters on any of them."
        )
    return code_types


def pick_activity_code(snapshot: Snapshot) -> tuple[str | None, set[str] | None, bool]:
    """Draw the widgets; return the code type picked, the ``code_id`` of the values kept, and the tick.

    A value picked from the suggestions is that value exactly ("equals"), also once another update is
    shown, which may not hold it; a text typed keeps every value containing it ("contains").
    Returns no code type when the file has none or none is picked, and ``code_ids`` None when nothing is
    picked nor ticked: no filter on the code.
    """
    held = _held_to_draw(snapshot, CODE_FILTER)
    if snapshot.code_values.empty:
        return None, None, False
    code_type, code_filter = _draw_code_widgets(snapshot, held, CODE_FILTER)
    if code_type is None:
        return None, None, False
    _show_task_counts(snapshot, code_type, [code_type])
    if code_filter is None:
        return code_type, None, False
    return code_type, code_filter.code_ids(snapshot)[code_type], code_filter.without_value


def pick_code_filter(snapshot: Snapshot, holder: str = CODE_FILTER) -> CodeFilter | None:
    """Draw the widgets; return the filter they make, None when nothing is picked nor ticked.

    The filter names the code type by its P6 name, so it holds in every file of the series.
    ``holder``: the session key that holds the picks, another one for a page with a filter of its own.
    """
    held = _held_to_draw(snapshot, holder)
    if snapshot.code_values.empty:
        return None
    code_type, code_filter = _draw_code_widgets(snapshot, held, holder)
    if code_type is not None:
        _show_task_counts(snapshot, code_type, code_types_of_name(snapshot, _type_name(snapshot, code_type)))
    return code_filter
