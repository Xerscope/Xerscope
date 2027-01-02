"""The section "If this task lasts longer" of a task's details: a number of working days asked, then who finishes later.

Shared by the Gantt's panel and the Tasks page. Nothing is calculated before the reader presses the button.
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import streamlit as st

from xerscope.analysis.schedule.cpm import ScheduleError
from xerscope.analysis.schedule.what_if.longer_task import LongerTask, recalculate_longer, why_not_offered
from xerscope.app.base import ui
from xerscope.app.base.session import counted
from xerscope.app.baseline.baselines import snapshot_identity
from xerscope.app.page.cache import memo
from xerscope.app.page.downloads import csv_download, sources_of
from xerscope.xer import Snapshot

TITLE = "If this task lasts longer"
ASKED_KEY = "longer_asked"  # the question of the last press: the update, the task and the working days
DAYS = 5  # proposed: one week of work
MAX_DAYS = 250  # about one year of work
NAME_WIDTH = 160  # pixels of the task names
# Characters kept at each end of a longer name: two names often differ by their end alone ("unit 10", "unit 11")
NAME_START, NAME_END = 11, 10
NAMED = 5  # tasks named in a sentence, the others counted


def show_longer_task(
    snapshot: Snapshot,
    task_code: str,
    open_task: Callable[[str], None] | None = None,
    pick_task: Callable[[str], None] | None = None,
) -> None:
    """Ask for the working days and show the answer, or say why the question is not offered for this task.

    A row opens its task: with a button (``open_task``) or at once (``pick_task``).
    """
    reason = why_not_offered(snapshot, task_code)
    if reason:
        st.caption(reason)
        return
    question = _asked(snapshot, task_code)
    if question is None:
        return
    try:
        answer = memo(("longer_task", *question), recalculate_longer, snapshot, *question[2:], baseline=False)
    except ScheduleError as error:
        ui.notices([ui.Notice("This update cannot be recalculated.", ui.without_addresses(str(error)), "error")])
        return
    _show_answer(snapshot, task_code, answer, open_task, pick_task)


def _asked(snapshot: Snapshot, task_code: str) -> tuple | None:
    """Show the number of days and the button; return the question once asked, None after it is changed."""
    st.caption(
        "As in P6 with a longer Remaining Duration and the project scheduled again (F9): every task is recalculated, "
        "and the file is not changed."
    )
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        days = st.number_input(
            "Working days longer",
            min_value=1,
            max_value=MAX_DAYS,
            value=DAYS,
            key="longer_days",
            width=180,
            help="Added to the task's Remaining Duration, in working days of its own calendar.",
        )
        question = (*snapshot_identity(snapshot), task_code, days)
        if st.button("Recalculate", key="longer_recalculate", help="Calculates the dates of every task again."):
            st.session_state[ASKED_KEY] = question
    return question if st.session_state.get(ASKED_KEY) == question else None


def _show_answer(
    snapshot: Snapshot,
    task_code: str,
    answer: LongerTask,
    open_task: Callable[[str], None] | None,
    pick_task: Callable[[str], None] | None,
) -> None:
    task = ui.md_text(task_code)
    st.markdown(_task_finish_sentence(task, answer))
    if answer.expected_finish is not None:
        st.markdown(
            f"{task} has an expected finish, {ui.fmt_date(answer.expected_finish)}, put aside here: P6 would set the "
            "Remaining Duration back to it, and no task would move."
        )
    st.markdown(_project_finish_sentence(answer))
    if answer.starts_earlier_d > 0:
        st.markdown(
            f"{task} starts {answer.starts_earlier_d:.1f} working days earlier: a link or a date holds its finish."
        )
    if answer.moved.empty:
        st.markdown(_nobody_moves_sentence(task, answer))
        ui.reading_popover("longer_task")
    else:
        st.markdown(_count_sentence(answer.moved))
        ui.table(
            answer.moved,
            key=f"longer_task:{task_code}",
            reading="longer_task",
            overrides=_narrow_columns(),
            shown_as={"task_name": _with_its_end},
            open_task=open_task,
            pick_task=pick_task,
        )
    for sentence in _reservations(answer):
        st.caption(sentence)
    if not answer.moved.empty:
        csv_download(answer.moved, "tasks_finishing_later.csv", key="longer_task_csv", sources=sources_of(snapshot))


def _task_finish_sentence(task: str, answer: LongerTask) -> str:
    """Say when the task made longer finishes, before and after; a link or a date can hold its finish."""
    before, after = ui.fmt_date(answer.task_finish_before), ui.fmt_date(answer.task_finish_after)
    if after == before:
        return f"{task} still finishes {before}."
    condition = "" if answer.expected_finish is None else "With its expected finish put aside, "
    return f"{condition}{task} finishes {after} instead of {before}."


def _project_finish_sentence(answer: LongerTask) -> str:
    before, after = ui.fmt_date(answer.finish_before), ui.fmt_date(answer.finish_after)
    if answer.finish_after == answer.finish_before:
        return f"The project finish does not move: {before}."
    direction = "later" if answer.finish_after > answer.finish_before else "earlier"
    return (
        f"The project finish goes from {before} to {after}: "
        f"{abs(answer.project_finish_later_d):.1f} working days {direction}."
    )


def _count_sentence(moved: pd.DataFrame) -> str:
    successors = counted(int(moved["immediate_successor"].sum()), "immediate successor")
    return (
        f"Tasks that finish later by 1 working day or more, milestones included: {len(moved):,}, of which {successors}."
    )


def _nobody_moves_sentence(task: str, answer: LongerTask) -> str:
    """Say that no other task finishes later, with the free float when it is the reason: it covers the days asked."""
    sentence = "No other task finishes later by 1 working day or more"
    if answer.free_float_d < answer.days:
        return f"{sentence}."
    left = f"{answer.free_float_left_d:.1f} working days of free float left"
    return (
        f"{sentence}: {task} has {answer.free_float_d:.1f} working days of free float. Made "
        f"{counted(answer.days, 'working day')} longer, it has {left}."
    )


def _with_its_end(name: str) -> str:
    """Return a task name that fits its column, a long one cut in its middle."""
    if len(name) <= NAME_START + NAME_END + 1:
        return name
    return f"{name[:NAME_START]}…{name[-NAME_END:]}"


def _narrow_columns() -> dict:
    """Return the two columns that take less room here, so that the last, Immediate successor, is in view at 1440 px."""
    return {
        "task_name": st.column_config.TextColumn(ui.COLUMNS["task_name"][0], width=NAME_WIDTH),
        "float_before_d": st.column_config.NumberColumn(
            "Total float (wd)", format=ui.NUMBER_FORMATS["d1"], help="In the plan recalculated as it is."
        ),
    }


def _reservations(answer: LongerTask) -> list[str]:
    """Return what the reader must know to use the answer, one sentence each, those that apply."""
    sentences = []
    if answer.held_by:
        sentences.append(f"The delay stops at a date: {_named(answer.held_by)}.")
    if answer.scheduling_option:
        sentences.append(
            "Some work was done out of sequence: this follows the scheduling option of the file, "
            f"{answer.scheduling_option}."
        )
    count = answer.tasks_dated_otherwise
    if count:
        sentences.append(
            f"{counted(count, 'task')} {'has' if count == 1 else 'have'} other dates in the file: the dates before are "
            "recalculated here, not P6's."
        )
    return [*sentences, "Resources are not levelled: two tasks that share a crew do not delay each other here."]


def _named(held_by: list[tuple[str, str]]) -> str:
    """Return the first tasks with their reason, and how many are left."""
    named = ", ".join(f"{ui.md_text(code)} ({reason})" for code, reason in held_by[:NAMED])
    others = len(held_by) - NAMED
    return f"{named} and {counted(others, 'other task')}" if others > 0 else named
