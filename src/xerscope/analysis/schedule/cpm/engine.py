"""Run the passes on a snapshot and return its ``Schedule``; hold the plain one on the snapshot."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields, replace

import pandas as pd
from pandas.errors import OutOfBoundsDatetime

from ....xer import Snapshot
from ....xer.calendar import WorkCalendar
from .driving import driving_links, driving_links_on_p6_dates, longest_path
from .errors import ScheduleError, refuse_unbounded_delays
from .network.graph import LINK_COLUMNS
from .network.recalculation import Recalculation
from .options import Options
from .passes.as_late_as_possible import has_multiple_float_paths
from .passes.backward import backward_pass
from .passes.floats import compute_floats
from .passes.forward import forward_pass, latest_early_finish
from .passes.level_of_effort import date_levels_of_effort
from .results import LINK_COLS, Schedule, assignments_table, dates_table, early_dates_table

# --- what the rest of xerscope calls -------------------------------------------------------------------------


def schedule(
    snapshot: Snapshot,
    extra_hours: dict[str, float] | None = None,
    options: Options | None = None,
    base: Schedule | None = None,
) -> Schedule:
    """Recompute the early and late dates and the floats of every activity.

    ``extra_hours``: Activity ID -> hours to add to its remaining duration. ``options``: in place of the file's.
    ``base``: the plain recalculation, given with ``extra_hours``; a delayed activity then drops its expected
    finish, which would absorb the delay, and works its duration in ``base`` plus the delay.

    The plain recalculation (no delay, the file's options) is held on the snapshot, which is immutable: the
    checks, the critical path test and the weekly history share it. Each call returns its own copy.

    Raises ``CycleError`` on a logic loop, ``ScheduleError`` (its base) on a duration or a lag the engine cannot
    place, or without any date to schedule from.
    """
    if extra_hours or options is not None:
        return _recalculated(snapshot, extra_hours, options, base, run_all_passes)
    held = getattr(snapshot, "_xs_schedule", None)
    if held is None:
        held = _recalculated(snapshot, None, None, None, _run_all_passes_with_links)
        held = replace(held, plain=True)
        object.__setattr__(snapshot, "_xs_schedule", held)
    return held.copy()  # 0.1 ms on Hotel, against 1 s of scheduling


def early_dates(
    snapshot: Snapshot, extra_hours: dict[str, float] | None = None, base: Schedule | None = None
) -> Schedule:
    """Recompute the early dates alone: ``es``, ``ef``, ``rem_override_hr`` and the finish, as ``schedule`` gives them.

    Without the levels of effort, dated by a later pass. Never held on the snapshot. Raises as ``schedule`` does.
    """
    held = getattr(snapshot, "_xs_schedule", None)
    if not extra_hours and held is not None:
        return held.copy()
    return _recalculated(snapshot, extra_hours, None, base, _run_forward_pass)


def driving_on_p6_dates(snapshot: Snapshot) -> pd.DataFrame:
    """Return whether each relationship drives its successor on the dates P6 stored (LINK_COLS); no date is recomputed.

    Raises as ``schedule`` does on a file it cannot read a network from.
    """
    return _refusing_dates_out_of_range(
        lambda: driving_links_on_p6_dates(Recalculation(snapshot, {}, Options.from_snapshot(snapshot)))
    )


def has_same_inputs(one: Snapshot, other: Snapshot) -> bool:
    """Tell whether the engine reads the same thing in two snapshots, so ``schedule`` gives the same result.

    Every field of ``Snapshot`` counts but ``NOT_READ``: a new one counts without a change here. A difference the
    engine would not see (a renamed task, a moved row) answers False too: that costs a recalculation, never a
    wrong date.
    """
    names = [read.name for read in fields(Snapshot) if read.name not in NOT_READ]
    return all(_is_same(name, getattr(one, name), getattr(other, name)) for name in names)


# --- the passes ------------------------------------------------------------------------------------------------


def run_all_passes(run: Recalculation) -> Schedule:
    """Run every pass, in the order P6 does, and return the result."""
    forward_pass(run)
    backward_pass(run)
    compute_floats(run)
    date_levels_of_effort(run)
    on_longest_path = longest_path(run)
    _warn_of_what_is_not_as_p6(run)
    return Schedule(
        frame=dates_table(run, on_longest_path),
        finish=latest_early_finish(run),
        options=run.options,
        warnings=run.warnings,
        assignments=assignments_table(run),
        assignment_minutes=run.assignment_minutes,
        links=pd.DataFrame(columns=LINK_COLS),
    )


def _run_all_passes_with_links(run: Recalculation) -> Schedule:
    return replace(run_all_passes(run), links=driving_links(run))


def _run_forward_pass(run: Recalculation) -> Schedule:
    """Run the forward pass alone; all of them when open work is As Late As Possible, which reads the late dates."""
    if any(activity.is_as_late_as_possible and not activity.is_finished for activity in run.order):
        return run_all_passes(run)
    forward_pass(run)
    return Schedule(
        frame=early_dates_table(run),
        finish=latest_early_finish(run),
        options=run.options,
        warnings=run.warnings,
        assignment_minutes=run.assignment_minutes,
    )


def _recalculated(
    snapshot: Snapshot,
    extra_hours: dict[str, float] | None,
    options: Options | None,
    base: Schedule | None,
    passes: Callable[[Recalculation], Schedule],
) -> Schedule:
    """Run ``passes`` on a snapshot, a date the time axis cannot hold refused as a ``ScheduleError``."""
    refuse_unbounded_delays(extra_hours or {})
    return _refusing_dates_out_of_range(
        lambda: passes(Recalculation(snapshot, extra_hours or {}, options or Options.from_snapshot(snapshot), base))
    )


def _refusing_dates_out_of_range(read: Callable):
    """Return what ``read`` returns, a date the time axis cannot hold refused as a ``ScheduleError``."""
    try:
        return read()
    except ScheduleError:
        raise
    except (OverflowError, OutOfBoundsDatetime) as error:  # past the year 2262
        raise ScheduleError(f"a date falls outside the schedulable range: {error}") from error
    except ValueError as error:  # the time axis refuses to grow to a date outside its range
        if "date out of range" not in str(error):
            raise
        raise ScheduleError(f"a date falls outside the schedulable range: {error}") from error


def _warn_of_what_is_not_as_p6(run: Recalculation) -> None:
    """Say what the project asks for that the result does not hold, or that no P6 file confirms."""
    has_progress = any(not activity.is_not_started for activity in run.activities.values())
    if run.is_actual_dates and has_progress:
        run.warnings.append(
            "the project schedules progressed activities with Actual Dates: no P6 output xerscope is "
            "tested against uses it, compare with P6"
        )
    if has_multiple_float_paths(run):
        run.warnings.append(
            "the project asks for multiple float paths: the float path numbers (float_path, "
            "float_path_order) are not calculated; dates and float are"
        )
    bounded = run.bounded_by_other_projects
    if bounded:
        run.warnings.append(
            f"{len(bounded)} tasks bounded by P6's external early start / late finish "
            f"(relationships to projects not in the file): {sorted(bounded)[:5]}"
        )
    unapplied = run.with_constraint_not_applied
    if unapplied:
        run.warnings.append(
            f"{len(unapplied)} in-progress tasks carry a constraint: their start is kept and no "
            f"constraint moves their early dates; on the late dates only Finish On and Finish On or Before "
            f"hold, unless the other constraint is a Start On or Before or a mandatory date: "
            f"{unapplied[:5]}"
        )


# --- comparing the inputs of two snapshots ------------------------------------------------------------------------

NOT_READ = {"calendars"}  # the table as the file gives it: the engine reads ``work_calendars``


def _is_same(name: str, one, other) -> bool:
    if one is other:
        return True
    if name == "relationships":
        one, other = one[LINK_COLUMNS], other[LINK_COLUMNS]
    if isinstance(one, pd.DataFrame):
        return one.reset_index(drop=True).equals(other.reset_index(drop=True))
    if name == "work_calendars":
        return _calendar_values(one) == _calendar_values(other)
    return bool(one == other)


def _calendar_values(calendars: dict[str, WorkCalendar]) -> list[tuple]:
    """Return each calendar with its exceptions, which ``WorkCalendar`` leaves out of its own equality.

    In order: the first calendar is the default of a project that names none.
    """
    return [(key, calendar, calendar.exceptions) for key, calendar in calendars.items()]
