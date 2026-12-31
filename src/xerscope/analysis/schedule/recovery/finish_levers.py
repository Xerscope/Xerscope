"""Days each driving task, lag or date holds the finish: the finish recalculated without it.

Critical path drag, by its definition (J. van den Berg, "Drag and Drag Cost: What Your Schedule Isn't Telling You"):
"Set the activity's remaining duration to zero, reschedule, and see how far the Project finish moves." The days do not
add up from one row to another. P6 has no such field: the figures are the engine's.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from functools import partial

import pandas as pd

from ....xer import Snapshot
from ....xer.model import CONSTRAINT, TASK_TYPE
from ..cpm import Recalculation
from .driving_network import (
    Arc,
    DrivingNetwork,
    constraint_words,
    driving_network,
    has_expected_finish_put_aside,
    is_only_way,
)
from .replay import days_won, driving_minutes, finish_of, plain_run, recalculated, without_work

COLUMNS = ["kind", "task_code", "task_name", "what", "pred_code", "size_d", "won_wd"]


@dataclass(frozen=True)
class FinishLevers:
    """What holds the finish of an update, or of one of its milestones."""

    finish: pd.Timestamp | None  # recalculated, nothing taken away
    driving: dict[str, int]  # kind -> how many lead to the finish, alone or beside another chain
    table: pd.DataFrame  # COLUMNS: those that win days alone; won_wd in working days of the project calendar
    resource_dependent: int  # driving tasks placed by the calendars of their resources
    expected_finish_put_aside: int  # driving tasks whose expected finish a link keeps from applying


@dataclass(frozen=True)
class Candidate:
    """A driving duration, lag or constraint, and the forward pass without it."""

    kind: str
    task_code: str
    what: str
    arc: Arc
    recalculate_without: Callable[[], Recalculation]
    size_d: float | None = None  # days of the task's calendar; None for a constraint
    pred_code: str = ""  # for a lag


def finish_levers(snapshot: Snapshot, milestone: str | None = None) -> FinishLevers:
    """Return the days each driving duration, lag or constraint holds the project finish, or that of ``milestone``.

    Only what every driving chain passes by is recalculated: the rest cannot win a day alone, and is counted, not
    listed (docs/formulas.md 5.7). The last two counts are of the tasks before which a change can win days and not be
    listed. Raises ``ValueError`` when ``milestone`` is not an open task with a finish of its own, and
    ``ScheduleError`` when the update cannot be scheduled.
    """
    run = plain_run(snapshot)
    if milestone is not None and (milestone not in run.open_ or run.is_as_late_as_possible(milestone)):
        raise ValueError(_why_no_finish(run, milestone))
    network = driving_network(run, milestone)
    candidates = [*_durations(run, network), *_lags(snapshot, network), *_constraints(run, network)]
    finish = finish_of(run, milestone)
    rows = []
    for candidate in [candidate for candidate in candidates if is_only_way(network, candidate.arc)]:
        without = finish_of(candidate.recalculate_without(), milestone)
        rows.append(_row(snapshot, candidate, days_won(snapshot, finish, without)))
    kinds = [candidate.kind for candidate in candidates]
    return FinishLevers(
        finish=finish,
        driving={kind: kinds.count(kind) for kind in ("duration", "lag", "constraint")},
        table=_most_days_first(rows),
        resource_dependent=len(run.rsrc_dep.intersection(network.open_tasks)),
        expected_finish_put_aside=sum(has_expected_finish_put_aside(run, code) for code in network.open_tasks),
    )


def critical_path_drags_wd(snapshot: Snapshot, task_codes: Iterable[str]) -> dict[str, float]:
    """Return the working days the project finish comes forward with the remaining duration of each task at 0.

    By Activity ID; 0.0 when it does not come forward. Without the tasks that have no remaining duration to take away:
    complete work, milestones, levels of effort, Activity IDs the update does not hold. The lags and the constraints
    stay as they are. Raises ``ScheduleError`` when the update cannot be scheduled.
    """
    run = plain_run(snapshot)
    network = driving_network(run)
    is_hiding_days = _is_hiding_days(run, network)
    drags = {}
    for code in task_codes:
        if code not in run.open_ or not _minutes_left(run, code):
            continue
        drags[code] = 0.0
        # at 0 a task loses its expected finish as well: another date can then move, off the network
        if is_hiding_days or run.has_expected_finish(code) or is_only_way(network, network.duration_arc(code)):
            without = finish_of(without_work(run, code), None)
            drags[code] = max(0.0, days_won(snapshot, run.finish, without))
    return drags


def _is_hiding_days(run: Recalculation, network: DrivingNetwork) -> bool:
    """Tell whether a task that one way through the network avoids can win days all the same.

    It can before resource-dependent work and before an expected finish put aside (docs/formulas.md 5.7, Limits).
    """
    return any(code in run.rsrc_dep or has_expected_finish_put_aside(run, code) for code in network.open_tasks)


def _why_no_finish(run: Recalculation, code: str) -> str:
    """Return why the update has no finish to read for ``code``."""
    if code in run.open_:
        return f"{code} is As Late As Possible: it takes its finish from what comes after it; give a task after it"
    tasks = run.snapshot.tasks
    types = tasks.loc[(tasks["task_code"] == code) & ~tasks["is_complete"], "task_type"]
    if types.isin(["TT_LOE", "TT_WBS"]).any():
        task_type = TASK_TYPE[types.iloc[0]]
        return f"{code} is of type {task_type}: it takes its finish from the tasks it spans; give one of them"
    return f"no open task {code} in this update"


def _row(snapshot: Snapshot, candidate: Candidate, won_wd: float) -> dict:
    return {
        "kind": candidate.kind,
        "task_code": candidate.task_code,
        "task_name": snapshot.by_code.at[candidate.task_code, "task_name"],
        "what": candidate.what,
        "pred_code": candidate.pred_code,
        "size_d": candidate.size_d,
        "won_wd": won_wd,
    }


def _most_days_first(rows: list[dict]) -> pd.DataFrame:
    """Return the rows that win days, most days first, then by Activity ID."""
    table = pd.DataFrame(rows, columns=COLUMNS).astype({"size_d": float, "won_wd": float})
    winning = table[table["won_wd"] > 0]
    return winning.sort_values(["won_wd", "task_code"], ascending=[False, True], ignore_index=True, kind="stable")


def _minutes_left(run: Recalculation, code: str) -> list[float]:
    """Return the remaining minutes of an open task (``driving_minutes``); empty for a milestone."""
    return driving_minutes(run, code) if run.kind(code) == "task" else []


def _durations(run: Recalculation, network: DrivingNetwork) -> Iterator[Candidate]:
    """Yield the driving tasks with work left, milestones apart.

    A resource-dependent one has the size of its longest driving assignment.
    """
    hours_per_day = run.activities["hours_per_day"]
    for code in network.open_tasks:
        minutes = _minutes_left(run, code)
        if not minutes:
            continue
        remaining_hr = max(minutes) / 60
        yield Candidate(
            kind="duration",
            task_code=code,
            what="Remaining duration",
            arc=network.duration_arc(code),
            recalculate_without=partial(without_work, run, code),
            size_d=round(remaining_hr / float(hours_per_day[code]), 2),
        )


def _lags(snapshot: Snapshot, network: DrivingNetwork) -> Iterator[Candidate]:
    """Yield the lags of the driving links that hold a date, those with a complete task at one end included."""
    for link in snapshot.relationships.itertuples():
        arc = network.lags.get((link.pred_code, link.succ_code, link.type))
        if arc is None:
            continue
        yield Candidate(
            kind="lag",
            task_code=link.succ_code,
            what=f"Lag {link.type} after",
            arc=arc,
            recalculate_without=partial(_without_lag, snapshot, link.Index),
            size_d=link.lag_d,
            pred_code=link.pred_code,
        )


def _constraints(run: Recalculation, network: DrivingNetwork) -> Iterator[Candidate]:
    """Yield the dated constraints, first or second, that hold an end of a driving task."""
    holding = [
        (node, type_column, words)
        for node, held_by in network.holds.items()
        for type_column, words in _constraints_written(run, node[0]).items()
        if words in held_by
    ]
    for node, type_column, words in holding:
        yield Candidate(
            kind="constraint",
            task_code=node[0],
            what=words,
            arc=network.hold_arc(node),
            recalculate_without=partial(_without_constraint, run.snapshot, node[0], type_column),
        )


def _constraints_written(run: Recalculation, code: str) -> dict[str, str]:
    """Return the words of each dated constraint of a task, as the engine schedules it, by column of its type."""
    written = run.inputs[code]
    slots = {
        "cstr_type": (written.get("cstr_type"), written.get("cstr_date")),
        "cstr_type2": (run.second_constraint_type(code), written.get("cstr_date2")),
    }
    return {
        type_column: constraint_words(constraint_type, date)
        for type_column, (constraint_type, date) in slots.items()
        if constraint_type in CONSTRAINT and pd.notna(date)
    }


def _without_lag(snapshot: Snapshot, row_label: object) -> Recalculation:
    """Return the forward pass with the lag of one row of ``relationships`` at 0."""
    links = snapshot.relationships.copy()
    links.loc[row_label, "lag_hr"] = 0.0
    return recalculated(replace(snapshot, relationships=links))


def _without_constraint(snapshot: Snapshot, code: str, type_column: str) -> Recalculation:
    """Return the forward pass with one constraint of a task removed."""
    tasks = snapshot.tasks.copy()
    tasks.loc[tasks["task_code"] == code, type_column] = ""
    return recalculated(replace(snapshot, tasks=tasks))
