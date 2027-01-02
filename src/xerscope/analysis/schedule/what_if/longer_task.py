"""If a task lasts longer: the tasks that finish later, and what the project finish becomes.

P6 answers by a longer Remaining Duration in a copy of the project, scheduled again (F9). This is the same on the
recalculation: one more run, the file untouched (ADR-0054). Definitions and limits: docs/formulas.md 5.6.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot
from ....xer.model import SCHEDULE_OPTIONS
from ..cpm import Schedule, compare_with_stored, hours_given_up, pinned_by_a_mandatory_date, schedule
from ..populations import as_flag, constrained_by, links_between, predecessors_ahead

MOVED_COLUMNS = [
    "task_code",
    "task_name",
    "start_before",
    "start_after",
    "finish_before",
    "finish_after",
    "finish_later_d",
    "float_before_d",
    "immediate_successor",
]
# Working days of its own calendar from which a later finish is listed. xerscope's: no source sets one. Part of the
# definition (docs/formulas.md 5.6), not a preference.
LISTED_FROM_D = 1.0
PROGRESSED_WORK = next(option for option in SCHEDULE_OPTIONS if option.keys == ("progressed",))


@dataclass(frozen=True)
class LongerTask:
    """What changes when one task lasts longer; a move is in working days, above 0 when later."""

    moved: pd.DataFrame  # MOVED_COLUMNS, one row per task that finishes later, the soonest start first
    finish_before: pd.Timestamp  # of the project
    finish_after: pd.Timestamp
    project_finish_later_d: float  # the project's calendar; below 0 when the project finishes earlier
    free_float_d: float  # of the task made longer, in the plan
    starts_earlier_d: float  # of the task made longer, 0 unless a link or a date holds its finish
    held_by: list[tuple[str, str]]  # (Task ID, "mandatory date" or "expected finish") where the delay stops
    scheduling_option: str  # P6's name of the option for progressed work, "" without work out of sequence
    tasks_dated_otherwise: int  # open tasks whose start or finish in the file is not the recalculated one


def why_not_offered(snapshot: Snapshot, task_code: str) -> str:
    """Return the sentence that says why the task cannot be made longer, "" when it can."""
    task = snapshot.by_code.loc[[task_code]]
    row = task.iloc[0]
    if row["is_complete"]:
        return "This task is complete: it has no Remaining Duration to make longer."
    if row["is_loe"]:
        return "This task is a level of effort: its dates come from the tasks it is linked to."
    if row["is_milestone"]:
        return "This task is a milestone: it has no duration."
    if not row["remain_drtn_hr_cnt"] > 0:  # blank included
        return "This task has no Remaining Duration left to make longer."
    if constrained_by(task, ["CS_ALAP"], ignore_started_starts=False).iloc[0]:
        return "This task is As Late As Possible: made longer, it starts earlier instead of finishing later."
    return ""


def recalculate_longer(snapshot: Snapshot, task_code: str, days: float) -> LongerTask:
    """Recalculate the schedule with ``days`` working days, of the task's calendar, added to its remaining duration.

    Raises ``ScheduleError`` as ``cpm.schedule`` does.
    """
    task = snapshot.by_code.loc[task_code]
    plan = schedule(snapshot)
    longer = schedule(snapshot, {task_code: days * task["hours_per_day"]}, base=plan)
    start_before, start_after = (run.frame.at[task_code, "remaining_start"] for run in (plan, longer))
    return LongerTask(
        moved=_moved(snapshot, task_code, plan, longer),
        finish_before=plan.finish,
        finish_after=longer.finish,
        project_finish_later_d=snapshot.project_working_days(plan.finish, longer.finish),
        free_float_d=plan.frame.at[task_code, "ff_hr"] / task["hours_per_day"],
        starts_earlier_d=max(0.0, snapshot.activity_working_days(task["clndr_id"], start_after, start_before)),
        held_by=_held_by(snapshot, task_code, plan, longer),
        scheduling_option=_scheduling_option(snapshot, plan),
        tasks_dated_otherwise=_tasks_dated_otherwise(snapshot, plan),
    )


def _moved(snapshot: Snapshot, task_code: str, plan: Schedule, longer: Schedule) -> pd.DataFrame:
    """Return the other open tasks and milestones, levels of effort left out, whose early finish is later."""
    tasks = snapshot.by_code.drop(index=task_code)
    tasks = tasks[~as_flag(tasks["is_complete"]) & ~as_flag(tasks["is_loe"])]
    before, after = plan.frame.reindex(tasks.index), longer.frame.reindex(tasks.index)
    links = snapshot.relationships
    successors = links.loc[links["pred_code"] == task_code, "succ_code"]
    moved = pd.DataFrame(
        {
            "task_code": tasks.index,
            "task_name": tasks["task_name"],
            "start_before": before["remaining_start"],  # the actual start of a task under way does not move
            "start_after": after["remaining_start"],
            "finish_before": before["ef"],
            "finish_after": after["ef"],
            # to the millionth of a day: the noise of the division, not a tolerance
            "finish_later_d": snapshot.working_days(tasks["clndr_id"], before["ef"], after["ef"]).round(6),
            "float_before_d": before["tf_hr"] / tasks["hours_per_day"],
            "immediate_successor": tasks.index.isin(successors),
        },
        columns=MOVED_COLUMNS,
    ).reset_index(drop=True)
    is_listed = moved["finish_later_d"] >= LISTED_FROM_D
    return moved[is_listed].sort_values(["start_before", "task_code"], ignore_index=True)


def _held_by(snapshot: Snapshot, task_code: str, plan: Schedule, longer: Schedule) -> list[tuple[str, str]]:
    """Return the tasks whose date stops the delay, by the two reasons of the critical path test.

    A mandatory date is named only where the delay runs into it, an expected finish where it takes remaining
    duration back.
    """
    reached = _reached_without_float(snapshot, task_code, longer)
    mandatory = [row["task_code"] for row in pinned_by_a_mandatory_date(snapshot.activities)]
    shortened = hours_given_up(plan, longer, task_code).sort_values(ascending=False).index
    return [(code, "mandatory date") for code in mandatory if code in reached] + [
        (code, "expected finish") for code in shortened
    ]


def _reached_without_float(snapshot: Snapshot, task_code: str, longer: Schedule) -> set[str]:
    """Return the tasks the longer one leads to through work whose total float is then below 0.

    A date that cannot move leaves negative float on all the work that pushes against it: with float left on the
    way, the delay does not get there. A complete task passes the delay on; a level of effort does not.
    """
    tasks, links = snapshot.by_code, snapshot.relationships
    passes_on = (longer.frame["tf_hr"] < 0) | as_flag(tasks["is_complete"]).reindex(longer.frame.index)
    passes_on &= ~as_flag(tasks["is_loe"]).reindex(longer.frame.index)
    passing = set(passes_on.index[passes_on])
    successors = links[links["pred_code"].isin(passing)].groupby("pred_code")["succ_code"].agg(list)
    reached: set[str] = set()
    to_read = [task_code]
    while to_read:
        following = set(successors.get(to_read.pop(), [])) - reached
        reached |= following
        to_read.extend(following)
    return reached


def _scheduling_option(snapshot: Snapshot, plan: Schedule) -> str:
    """Return P6's name of the option read for progressed work, "" when no task is out of sequence (INT-02)."""
    tasks = snapshot.by_code
    links = links_between(snapshot.relationships, tasks[as_flag(tasks["is_started"])], tasks)
    if predecessors_ahead(links, tasks).empty:
        return ""
    return str(PROGRESSED_WORK.value_name(plan.options.progressed))


def _tasks_dated_otherwise(snapshot: Snapshot, plan: Schedule) -> int:
    """Count the open tasks whose early start or finish in the file is not the recalculated one, to the minute."""
    compared = compare_with_stored(snapshot, plan)
    is_early_date = compared["field"].isin(["early_start_date", "early_end_date"])
    return compared.loc[is_early_date & ~compared["agree"].astype(bool), "task_code"].nunique()
