"""The six kinds of change of a week, in the order they are put onto the earlier plan.

``STEPS`` (at the end) is that order: progress, scope, durations, logic, constraints, calendars and options. Each
step takes the plan the step before left and copies one kind of value from the later update onto it. After the last
step the plan holds every input of the later update the recalculation reads.

What is progress and what is a revision follows AACE RP 29R-03, 3.4.K.4. Progress: actual start, actual finish, an
increased percent complete, a decreased remaining duration (3.4.K.4.b). Revisions: activities added or deleted,
logic links and lags, constraints, original durations, a remaining duration increased or changed without a change in
percent complete, calendar and holiday assignments.

So the remaining duration of an activity started in the later update belongs to progress when it decreased, and to
the durations step otherwise, as does a decrease with an unchanged Physical % complete. Its resource assignments go
with it: on Resource Dependent work the remaining duration is their remaining work.

Conventions no source settles (stated on the page): the order of the kinds of revision, and where the P6 fields the
RP does not name go. The full list: docs/formulas.md, "Half-step reading of a week".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import pandas as pd

from ....xer import Snapshot
from ....xer.model import SCHEDULE_OPTIONS
from ..changelog import is_without_physical_progress
from .derivation import (
    UpdatePair,
    update_pair,
    with_later_assignments,
    with_later_columns,
    with_named_calendars,
)

PROGRESS_COLUMNS = [
    "status_code",
    "status",
    "is_complete",
    "is_started",
    "act_start_date",
    "act_end_date",
    "suspend_date",
    "resume_date",
    "phys_complete_pct",  # carried with progress, but the recalculation does not read it
    # the bounds the links to other projects set, as P6 stored them at the later status date
    "external_early_start_date",
    "external_late_end_date",
]
TYPE_COLUMNS = ["task_type", "type", "is_milestone", "is_start_milestone", "is_loe", "is_wbs_summary"]
DURATION_COLUMNS = ["target_drtn_hr_cnt", "expect_end_date"]
CONSTRAINT_COLUMNS = ["cstr_type", "cstr_date", "cstr_type2", "cstr_date2", "has_hard_constraint"]
CALENDAR_COLUMNS = ["clndr_id", "hours_per_day"]

_ROUNDING_HR = 1e-9  # two readings of the same number of hours


# --- progress ---------------------------------------------------------------------------------------


def progressed(old: Snapshot, new: Snapshot) -> Snapshot:
    """Return the half-step update: the plan of ``old`` with ``new``'s progress data, at ``new``'s status date."""
    return _apply_progress(update_pair(old, new), old)


def _apply_progress(pair: UpdatePair, before: Snapshot) -> Snapshot:
    """Carry the progress data of the later update onto the earlier plan, at the later status date.

    3.4.K.4.b: actual start, actual finish, percent complete, remaining duration decreased with
    progress. The assignments of those activities come with it: "The activity's duration is determined
    by the availability of resources to work on the activity" (Oracle P6 Professional 24 help,
    Resource dependent activity).
    """
    tasks = with_later_columns(before.tasks, pair, pair.common, PROGRESS_COLUMNS)
    progressed_codes = _codes_with_progressed_remaining_duration(pair)
    tasks = with_later_columns(tasks, pair, progressed_codes, ["remain_drtn_hr_cnt"])
    assignments = with_later_assignments(before, pair, progressed_codes)
    after = replace(before, tasks=tasks, assignments=assignments, data_date=pair.new.data_date)
    return with_named_calendars(after, pair)


def _codes_with_progressed_remaining_duration(pair: UpdatePair) -> pd.Index:
    """Activities of both updates whose decreased remaining duration is progress data (3.4.K.4.b (iv)).

    Started in the later update, with less remaining than before. Any other change of a remaining duration
    is a revision (3.4.K.4), a decrease with an unchanged Physical % complete included
    (``is_without_physical_progress``).
    """
    old, new = pair.old.by_code, pair.new.by_code
    common = new.index.intersection(old.index)
    is_started = new.loc[common, "is_started"].astype(bool)
    is_decreased = new.loc[common, "remain_drtn_hr_cnt"] < old.loc[common, "remain_drtn_hr_cnt"] - _ROUNDING_HR
    is_reported = ~is_without_physical_progress(old.loc[common], new.loc[common])
    return common[is_started & is_decreased & is_reported]


# --- scope ------------------------------------------------------------------------------------------


def _apply_scope(pair: UpdatePair, before: Snapshot) -> Snapshot:
    """Carry the work the later plan holds.

    Activities added come with the links and assignments that reach them, deleted ones go with
    theirs, and types changed are carried.
    """
    tasks = _tasks_of_later_scope(pair, before.tasks)
    links = _links_of_later_scope(pair, before.relationships)
    assignments = _assignments_of_later_scope(pair, before.assignments)
    after = replace(before, tasks=tasks, relationships=links, assignments=assignments)
    return with_named_calendars(after, pair)


def _tasks_of_later_scope(pair: UpdatePair, tasks: pd.DataFrame) -> pd.DataFrame:
    """Return the activities without the deleted ones, with the added ones and the types of the later update."""
    typed = with_later_columns(tasks, pair, pair.common, TYPE_COLUMNS)
    kept = typed[~typed["task_code"].isin(pair.deleted)]
    added = pair.new.tasks[pair.new.tasks["task_code"].isin(pair.added)]
    return pd.concat([kept, added], ignore_index=True)


def _links_of_later_scope(pair: UpdatePair, links: pd.DataFrame) -> pd.DataFrame:
    """Return the links without those of deleted activities, with those that reach an added one."""
    deleted, added = pair.deleted, pair.added
    kept = links[~links["pred_code"].isin(deleted) & ~links["succ_code"].isin(deleted)]
    later = pair.new.relationships
    reaching_added = later[later["pred_code"].isin(added) | later["succ_code"].isin(added)]
    return pd.concat([kept, reaching_added], ignore_index=True)


def _assignments_of_later_scope(pair: UpdatePair, assignments: pd.DataFrame) -> pd.DataFrame:
    """Return the resource assignments without those of deleted activities, with those of added ones."""
    kept = assignments[~assignments["task_code"].isin(pair.deleted)]
    added = pair.new.assignments[pair.new.assignments["task_code"].isin(pair.added)]
    return pd.concat([kept, added], ignore_index=True)


# --- durations, logic, constraints ------------------------------------------------------------------


def _apply_durations(pair: UpdatePair, before: Snapshot) -> Snapshot:
    """Carry the replanned effort.

    Original durations, expected finishes, every remaining duration the progress step left (an
    increase, a change on work not started, or a decrease with an unchanged Physical % complete:
    revisions under 3.4.K.4), and the resource assignments of the same activities (their
    remaining units drive resource-dependent work).
    """
    tasks = with_later_columns(before.tasks, pair, pair.common, DURATION_COLUMNS)
    revised_codes = pd.Index(pair.common).difference(_codes_with_progressed_remaining_duration(pair))
    tasks = with_later_columns(tasks, pair, revised_codes, ["remain_drtn_hr_cnt"])
    assignments = with_later_assignments(before, pair, revised_codes)
    after = replace(before, tasks=tasks, assignments=assignments)
    return with_named_calendars(after, pair)


def _apply_logic(pair: UpdatePair, before: Snapshot) -> Snapshot:
    """Carry every relationship of the later update.

    The scope step already brought the links that reach an added activity; the rest are the links
    between activities of both updates and the links to other projects, whose far end is no
    activity of either update.
    """
    return replace(before, relationships=pair.new.relationships)


def _apply_constraints(pair: UpdatePair, before: Snapshot) -> Snapshot:
    """Carry the activity constraints and the project's Must Finish By of the later update."""
    tasks = with_later_columns(before.tasks, pair, pair.common, CONSTRAINT_COLUMNS)
    options = {**before.options, "must_finish_by": pair.new.options.get("must_finish_by")}
    return replace(before, tasks=tasks, options=options)


# --- calendars and options --------------------------------------------------------------------------


def _apply_calendars_and_options(pair: UpdatePair, before: Snapshot) -> Snapshot:
    """Carry the calendars (assigned and defined) and the scheduling options of the later update.

    Last: after this step the snapshot holds every input of the later update the engine reads.
    """
    tasks = with_later_columns(before.tasks, pair, pair.common, CALENDAR_COLUMNS)
    new = pair.new
    return replace(
        before,
        tasks=tasks,
        calendars=new.calendars,
        work_calendars=new.work_calendars,
        project_clndr_id=new.project_clndr_id,
        options=dict(new.options),
        planned_start=new.planned_start,
    )


# --- the order of the steps -------------------------------------------------------------------------

_MUST_FINISH_BY_FIELD = next(option.name for option in SCHEDULE_OPTIONS if option.keys == ("must_finish_by",))


@dataclass(frozen=True)
class Step:
    """One kind of change of the week.

    Its name, the changelog categories it accounts for, and how it carries that kind from the
    later update onto the snapshot before it. ``half_step`` reads the steps through this type
    only, so a new kind of change is a new ``Step`` in ``STEPS``, nothing else.
    """

    name: str
    categories: tuple[str, ...]
    apply: Callable[[UpdatePair, Snapshot], Snapshot]
    # the kinds of the changelog's Tasks category the step carries: a rename or a move to
    # another WBS is no input of the recalculation and belongs to no step
    task_changes: tuple[str, ...] = ()
    # the changelog lists the Must Finish By among the scheduling options; the constraints step carries it
    carries_must_finish_by: bool = False

    def is_carried(self, log: pd.DataFrame) -> pd.Series:
        """Flag the rows of a changelog this step accounts for."""
        is_task_change = (log["category"] == "Tasks") & log["change"].isin(self.task_changes)
        is_must_finish_by = (log["category"] == "Options") & (log["field"] == _MUST_FINISH_BY_FIELD)
        is_of_category = log["category"].isin(self.categories) & ~is_must_finish_by
        return is_of_category | is_task_change | (is_must_finish_by & self.carries_must_finish_by)


STEPS = [
    Step("progress", ("Progress",), _apply_progress),
    Step("scope", ("Scope",), _apply_scope, task_changes=("type changed",)),
    Step("durations", ("Durations", "Resources"), _apply_durations),
    Step("logic", ("Relationships",), _apply_logic),
    Step("constraints", ("Constraints",), _apply_constraints, carries_must_finish_by=True),
    Step("calendars and options", ("Calendars", "Options"), _apply_calendars_and_options, ("calendar changed",)),
]
STEP_NAMES = [step.name for step in STEPS]
