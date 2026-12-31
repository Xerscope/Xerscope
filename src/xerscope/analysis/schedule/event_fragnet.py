"""A plan with an event typed by the planner inserted in it, or the reason why it cannot be.

An event is a late approval, a change order, a stop of the works: a few activities in sequence the plan did not hold.
UFGS 01 32 01.00 10 (August 2026), 3.8.5, asks for it as "a sequence of new activities that are proposed to be added
to the project schedule", tied to its predecessors and successors; 3.8.3 allows "no other changes": every task and
link of the plan stays as it is. The first activity starts on or after the first day of the event: Oracle P6
Professional 24 help, "limits the earliest time it can begin [...] affects only early dates".

No source settles the links, finish to start without lag, nor the words of a refusal: both are xerscope's.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

from xerscope.analysis.schedule.cpm import MAX_HOURS
from xerscope.xer import Snapshot
from xerscope.xer.model import STATUS, TASK_TYPE


class EventError(ValueError):
    """An event that cannot be read on a plan: the message says why, in words for the planner."""


@dataclass(frozen=True)
class EventStep:
    """One activity of an event, its duration in days of the event's calendar."""

    name: str
    duration_d: float


@dataclass(frozen=True)
class Event:
    """An event as typed: a few activities in sequence, tied to tasks of the plan.

    The first of ``steps`` starts after the finish of every task of ``predecessors``; every task of
    ``successors`` starts after the finish of the last (Activity IDs). ``code`` numbers the steps
    ("EV1" gives EV1-1, EV1-2). A blank ``clndr_id`` is the project's calendar.
    """

    code: str
    name: str
    first_day: pd.Timestamp
    steps: tuple[EventStep, ...]
    predecessors: tuple[str, ...] = ()
    successors: tuple[str, ...] = ()
    clndr_id: str = ""

    @property
    def step_codes(self) -> tuple[str, ...]:
        """Activity ID of each step, in sequence."""
        return tuple(f"{self.code}-{number}" for number in range(1, len(self.steps) + 1))

    @property
    def tied_codes(self) -> tuple[str, ...]:
        """Activity IDs of the plan's tasks the event is tied to, predecessors first."""
        return (*self.predecessors, *self.successors)

    def without_duration(self) -> Event:
        """Return the same event with every step at 0 days: what its first day and its links do alone."""
        return replace(self, steps=tuple(replace(step, duration_d=0.0) for step in self.steps))


def with_event(plan: Snapshot, event: Event) -> Snapshot:
    """Return a copy of ``plan``, an update with a status date, that holds the activities and links of ``event``.

    Raises ``EventError`` when the event cannot be read on the plan. A loop the event closes is not looked for
    here: ``cpm.schedule`` refuses it with a ``CycleError``.
    """
    _refuse_unfit(plan, event)
    return replace(
        plan,
        tasks=_with_rows(plan.tasks, _step_rows(plan, event)),
        relationships=_with_rows(plan.relationships, _link_rows(event)),
    )


# --- what is refused ----------------------------------------------------------------------------


def _refuse_unfit(plan: Snapshot, event: Event) -> None:
    """Raise ``EventError`` on the first fault of ``event``.

    The tasks are read in ``plan.tasks``: ``by_code`` leaves the WBS summaries out, and one would be
    refused as absent from the update.
    """
    tasks = plan.tasks
    plan_codes = set(tasks["task_code"])
    spanning_codes = set(tasks.loc[tasks["is_loe"] | tasks["is_wbs_summary"], "task_code"])
    complete_codes = set(tasks.loc[tasks["is_complete"], "task_code"])
    update = f"the update of {plan.data_date:%Y-%m-%d}"

    _refuse_codes(event, f"not in {update}", [code for code in event.tied_codes if code not in plan_codes])
    if event.clndr_id and event.clndr_id not in plan.work_calendars:
        raise EventError(f"{event.name}: its calendar is not in {update}.")
    if not event.steps:
        raise EventError(f"{event.name}: an event needs at least one activity.")
    if not all(0 <= hours <= MAX_HOURS for hours in _step_hours(plan, event)):  # false on a NaN too
        raise EventError(f"{event.name}: a duration is a number of days, 0 or more.")
    if not event.successors:
        raise EventError(f"{event.name}: pick at least one task it holds: without one it moves nothing.")
    _refuse_codes(event, "already a Task ID of the plan", _shared(event.step_codes, plan_codes))
    _refuse_codes(event, "a level of effort or a WBS summary drives nothing", _shared(event.tied_codes, spanning_codes))
    _refuse_codes(event, "already complete, nothing left to hold", _shared(event.successors, complete_codes))


def _shared(codes: tuple[str, ...], others: set[str]) -> list[str]:
    """Return the ``codes`` that are also in ``others``, in their order."""
    return [code for code in codes if code in others]


def _refuse_codes(event: Event, reason: str, codes: list[str]) -> None:
    """Raise ``EventError`` with ``reason`` and the ``codes`` at fault, when there is one."""
    if codes:
        raise EventError(f"{event.name}: {reason}: {', '.join(codes)}.")


# --- the rows added to the plan -----------------------------------------------------------------


def _step_hours(plan: Snapshot, event: Event) -> list[float]:
    """Return the duration of each step in hours of the event's calendar."""
    hours_per_day = plan.calendar(event.clndr_id).hours_per_day
    return [step.duration_d * hours_per_day for step in event.steps]


def _step_rows(plan: Snapshot, event: Event) -> pd.DataFrame:
    """Return one task not started per step; only the first carries the first day of the event, as a constraint."""
    calendar = plan.calendar(event.clndr_id)
    hours = _step_hours(plan, event)
    days = [step.duration_d for step in event.steps]
    later_steps = len(event.steps) - 1
    return pd.DataFrame(
        {
            "task_id": event.step_codes,
            "task_code": event.step_codes,
            "task_name": [step.name for step in event.steps],
            "clndr_id": calendar.clndr_id,
            "hours_per_day": calendar.hours_per_day,
            "target_drtn_hr_cnt": hours,
            "remain_drtn_hr_cnt": hours,
            "original_d": days,
            "remaining_d": days,
            "task_type": "TT_Task",
            "type": TASK_TYPE["TT_Task"],
            "status_code": "TK_NotStart",
            "status": STATUS["TK_NotStart"],
            "cstr_type": ["CS_MSOA"] + [""] * later_steps,
            "cstr_date": [event.first_day.normalize()] + [pd.NaT] * later_steps,
        }
    )


def _link_rows(event: Event) -> pd.DataFrame:
    """Return the links of the event, finish to start without lag: into its first step, along it, out of its last."""
    first, last = event.step_codes[0], event.step_codes[-1]
    ends = [(code, first) for code in event.predecessors]
    ends += zip(event.step_codes[:-1], event.step_codes[1:], strict=True)
    ends += [(last, code) for code in event.successors]
    links = pd.DataFrame(ends, columns=["pred_code", "succ_code"])
    return links.assign(type="FS", lag_hr=0.0, lag_d=0.0, is_external=False)


def _with_rows(table: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """Return ``table`` followed by ``rows``: a flag they do not set is False, any other column is blank.

    Flags and date types are set before the two are joined: pandas would turn the columns to ``object``.
    """
    unset = [column for column in table.columns if column not in rows]
    flags = [column for column in unset if pd.api.types.is_bool_dtype(table[column])]
    texts = [column for column in unset if pd.api.types.is_string_dtype(table[column])]
    blanks = {**dict.fromkeys(texts, ""), **dict.fromkeys(flags, False)}  # as the model writes them on load
    date_types = table.select_dtypes("datetime").dtypes.to_dict()
    added = rows.assign(**blanks).reindex(columns=table.columns).astype(date_types)
    return pd.concat([table, added], ignore_index=True)
