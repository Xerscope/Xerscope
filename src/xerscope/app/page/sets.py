"""The sets behind a check, as the Audit page and Schedule health show them.

Cut by ``analysis.quality.audit.split`` from what the rule returned, never rebuilt here. ``prefix`` keeps
the widget keys apart when several checks are shown on one page.
"""

from collections.abc import Callable

import pandas as pd
import streamlit as st

from xerscope.analysis.quality.audit import (
    counted_count,
    funnel_table,
    removed_set,
    removing_steps,
    split,
    step_rows,
    step_sources,
)
from xerscope.analysis.quality.checks import with_baseline_note
from xerscope.analysis.quality.explain import noun
from xerscope.analysis.quality.task_selection import TaskSelection, left_after, selection_of
from xerscope.analysis.schedule.populations import STEP_SOURCES, Funnel
from xerscope.app.base import ui
from xerscope.app.base.session import counted
from xerscope.app.page.downloads import csv_download


def source_text(key: str, own_source: str = "") -> str:
    """A step's source as the caption shows it: its key alone for a web page, with its text otherwise.

    An "xerscope" step (an exclusion a standard of your own sets) names that standard's ``source``.
    The app shows no external link: the address of a web page is in docs/standards.md, Sources.
    """
    if key == "xerscope" and own_source:
        return f"{key}: {ui.md_text(own_source)}"
    source = STEP_SOURCES[key]
    return key if source.startswith("http") else f"{key}: {source}"


def source_caption(funnel, own_source: str = "") -> str:
    """The sources a funnel's steps follow, on one line; ``own_source`` is the standard's own text."""
    return " · ".join(source_text(key, own_source) for key in step_sources(funnel))


def show_set(result, frame: pd.DataFrame, title: str, filename: str, key: str, sources: list[str]) -> None:
    """One set of a check of ``result``, shown and offered as a CSV; the file also names the baseline read."""
    if frame.empty:
        st.caption(f"No {title.lower()}.")
        return
    ui.table(frame, max_height=ui.TABLE_SHORT, key=f"table_{key}", reading="check_sets")
    # anonymised or raw as the sidebar switch says; only the files behind this result are read
    csv_download(with_baseline_note(frame, result), filename, "Download CSV", key=f"dl_{key}", sources=sources)


def show_steps(
    funnel: Funnel,
    key: str,
    *,
    label: str = "",
    open_tasks: Callable[[TaskSelection], None] | None = None,
    rows: pd.DataFrame | None = None,
    own_source: str = "",
) -> None:
    """A funnel's steps as a table, each step with the text it follows; ``key`` keeps two tables apart.

    With ``open_tasks`` (state.show_in_gantt), a step picked opens the tasks it left, named ``label``. ``rows``:
    the table when it says more than the steps (an Audit check's count).
    """
    shown = pd.DataFrame(step_rows(funnel)) if rows is None else rows
    on_select = "ignore" if open_tasks is None else "rerun"
    picked = ui.table(
        shown, raw_labels=True, key=key, reading="funnel", on_select=on_select, selection_mode="single-row"
    )
    if funnel.steps:
        st.caption(source_caption(funnel, own_source))
    if open_tasks is not None:
        offer_step(picked, funnel, label, open_tasks, key=key)


def offer_step(
    picked: pd.DataFrame, funnel: Funnel, label: str, open_tasks: Callable[[TaskSelection], None], key: str
) -> None:
    """A button handing the tasks left by the step picked to ``open_tasks``, or how to pick one.

    ``picked`` is the row selected (``ui.table``); its index is its number in the whole table, whatever the filters.
    """
    if picked.empty or picked.index[0] > len(funnel.steps):  # the row after the steps is the check's count
        st.caption("Select a step: a button then opens the tasks it left in the Gantt.")
        return
    position = picked.index[0] - 1  # row 0 is the start
    step = funnel.steps[position].label if position >= 0 else "start"
    selection = selection_of(f"{label} · {step}", left_after(funnel, position))
    if st.button(
        f"Show the {counted(len(selection.tasks), 'task')} in the Gantt",
        icon=":material/view_timeline:",
        key=f"{key}:open",
        help="The Gantt on the tasks this step left, in the update shown. Use it to read their dates and sequence.",
    ):
        open_tasks(selection)


def show_removed(result, snapshot, sources: list[str]) -> None:
    """The rows one step took out of the population, the step picked among those that removed any."""
    removing = removing_steps(result.funnel)
    if not removing:
        return
    label = st.selectbox(
        "Rows removed by",
        [step.label for step in removing],
        index=None,
        **ui.kept(f"funnel_step:{result.metric.id}"),
        help="Lists the rows one population step took out of this check's denominator (the steps are in the "
        "funnel table above). Use it to see which tasks or links an exclusion removed, and why.",
    )
    if label is None:
        return
    subject, frame = removed_set(next(step for step in removing if step.label == label))
    show_set(
        result,
        frame,
        f"{subject} removed",
        f"{result.metric.id}_{ui.stamp(snapshot.data_date)}_removed.csv",
        "removed",
        sources,
    )


def show_funnel(result, snapshot, sources: list[str], open_tasks: Callable[[TaskSelection], None]) -> None:
    """How the denominator was cut from the file, step by step, each step with the text it follows."""
    if result.funnel is None:
        return
    st.markdown("**Population, step by step**")
    show_steps(
        result.funnel,
        f"funnel:{result.metric.id}",
        label=f"{result.metric.id} · {result.metric.name}",
        open_tasks=open_tasks,
        rows=funnel_table(result.funnel, result.numerator),
        own_source=result.metric.source,
    )
    show_removed(result, snapshot, sources)


def show_sets(result, snapshot, sources: list[str], prefix: str = "") -> None:
    """Counted / Checked, not counted / Excluded tabs; for a check with no population, its note."""
    sets = split(result, snapshot)
    if sets is None:
        st.caption("This check has no population to list (a ratio or a pass/fail test).")
        if result.note:
            st.markdown(f"**Note** · {ui.md_text(result.note)}")
        return
    stamp = f"{result.metric.id}_{ui.stamp(snapshot.data_date)}"
    labels = [
        f"Counted ({counted_count(result, sets)})",
        f"Checked, not counted ({len(sets.not_counted)})",
    ]
    if sets.excluded is not None:
        labels.append(f"Excluded ({len(sets.excluded)})")
    tabs = st.tabs(labels)
    with tabs[0]:
        if sets.counted_outside:
            st.caption(
                f"{sets.counted_outside} {noun(sets.subject, sets.counted_outside)} counted here are not in the "
                "checked set (the numerator is not a part of the denominator for this check)."
            )
        show_set(result, sets.counted, "Counted items", f"{stamp}_counted.csv", f"{prefix}counted", sources)
    with tabs[1]:
        show_set(
            result,
            sets.not_counted,
            "Checked items not counted",
            f"{stamp}_not_counted.csv",
            f"{prefix}not_counted",
            sources,
        )
    if sets.excluded is not None:
        with tabs[2]:
            st.caption(f"The file's {sets.subject} outside the checked set; their status and type say why.")
            show_set(result, sets.excluded, "Excluded items", f"{stamp}_excluded.csv", f"{prefix}excluded", sources)
