"""Level of effort: a bar that spans other work and drives nothing, for example site supervision.

It has no duration of its own: it starts with the earliest work it is tied to and finishes with the latest. Each
relationship ties one end of it: SS and FS predecessors, SS and SF successors give its start; the others its
finish (Boyle, "constructing LOE activities in P6"). Sources: docs/cpm-evidence.md, "Level of effort".

Example: "Supervision", tied to the start of A (Monday) and to the finish of D (Friday the week after), runs from
that Monday to that Friday, and stretches if D slips.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

import pandas as pd

from ...resource_placement import shift
from ..network.activity import Activity, Link
from ..network.lags import lag_left
from ..network.recalculation import Recalculation
from .floats import total_float
from .forward import actual_dates

DateThrough = Callable[[Link], pd.Timestamp | None]


@dataclass
class TiedDates:
    """The dates the relationships of a level of effort give to its start and to its finish."""

    starts: list[pd.Timestamp] = field(default_factory=list)
    finishes: list[pd.Timestamp] = field(default_factory=list)

    def add(self, date: pd.Timestamp | None, *, to_start: bool) -> None:
        """Keep a date for one end; None is no date."""
        if date is not None:
            (self.starts if to_start else self.finishes).append(date)


def date_levels_of_effort(run: Recalculation) -> None:
    """Write the dates and the floats of the levels of effort, once the work they span is dated."""
    for loe in run.levels_of_effort:
        if loe.is_finished:
            loe.early_start, loe.early_finish = actual_dates(run, loe)
            continue
        _write_early_dates(run, loe)
        _write_late_dates(run, loe)
        loe.total_float_hr = total_float(run, loe)
        loe.free_float_hr = 0.0


def _tied_dates(loe: Activity, from_predecessor: DateThrough, from_successor: DateThrough) -> TiedDates:
    """Return the date each relationship gives, by the end of the level of effort it ties."""
    tied = TiedDates()
    for link in loe.predecessors:
        tied.add(from_predecessor(link), to_start=link.to_start)
    for link in loe.successors:
        tied.add(from_successor(link), to_start=link.from_start)
    return tied


# --- early dates --------------------------------------------------------------------------------------------


def _write_early_dates(run: Recalculation, loe: Activity) -> None:
    """From the earliest start it is tied to, never before the data date, to the latest finish.

    Under way, it shows its actual start and its remaining start is the data date. Tied to no finish, it runs
    to the end of the project.
    """
    axis = loe.axis
    tied = _tied_dates(loe, partial(_early_date_from_predecessor, run), _early_date_from_successor)
    first_opening = axis.snap_start(run.data_date)
    start = axis.snap_start(max(run.data_date, min(tied.starts))) if tied.starts else first_opening
    if loe.is_under_way and loe.actual_start is None:
        run.warnings.append(f"{loe.code}: in progress without an actual start")
    elif loe.is_under_way:
        start = loe.actual_start
    finish = start
    if tied.finishes:
        finish = axis.snap_finish(max(tied.finishes))
    elif run.finish is not None:
        finish = axis.snap_finish(run.finish)
    loe.early_start = start
    loe.remaining_start = first_opening if loe.is_under_way else start
    loe.early_finish = max(finish, axis.snap_start(max(start, run.data_date)))


def _early_date_from_predecessor(run: Recalculation, link: Link) -> pd.Timestamp:
    """Return the predecessor's early date plus the lag; from the data date on work under way linked by its start."""
    predecessor = link.predecessor
    if link.from_start and predecessor.is_under_way:
        return shift(link.axis, run.data_date, lag_left(run, predecessor, link.axis, link.lag_minutes))
    measured_from = predecessor.remaining_start if link.from_start else predecessor.early_finish
    return shift(link.axis, measured_from, link.lag_minutes)


def _early_date_from_successor(link: Link) -> pd.Timestamp:
    """Return the successor's early date less the lag."""
    successor = link.successor
    measured_to = successor.remaining_start if link.to_start else successor.early_finish
    return shift(link.axis, _actual_start_if_begun(link) or measured_to, -link.lag_minutes)


def _actual_start_if_begun(link: Link) -> pd.Timestamp | None:
    """Return the actual start of an FS successor under way, which stands for its early and late start."""
    return link.successor.actual_start if link.link_type == "FS" and link.successor.is_under_way else None


# --- late dates ---------------------------------------------------------------------------------------------


def _write_late_dates(run: Recalculation, loe: Activity) -> None:
    """From the earliest late start it is tied to, never after its late finish, to the latest late finish.

    Tied to no finish, it runs to the end of the project; tied to no start, it starts where it finishes.
    """
    axis = loe.axis
    tied = _tied_dates(loe, partial(_late_date_from_predecessor, run), _late_date_from_successor)
    if tied.finishes:
        loe.late_finish = axis.snap_finish(max(tied.finishes))
    else:
        loe.late_finish = loe.early_finish if run.finish is None else axis.snap_finish(run.finish)
    loe.late_start = loe.late_finish
    if tied.starts:
        loe.late_start = min(axis.snap_start(min(tied.starts)), loe.late_finish)


def _late_date_from_predecessor(run: Recalculation, link: Link) -> pd.Timestamp | None:
    """Return the predecessor's late date plus the lag, None when it gives none.

    Under Progress Override, work under way linked by its start gives none: observed, not explained.
    """
    predecessor = link.predecessor
    if predecessor.is_finished:
        return _late_start_from_finished_predecessor(link)
    if run.is_progress_override and link.from_start and predecessor.is_under_way:
        return None
    measured_from = predecessor.late_start if link.from_start else predecessor.late_finish
    return shift(link.axis, measured_from, link.lag_minutes)


def _late_date_from_successor(link: Link) -> pd.Timestamp | None:
    """Return the successor's late date less the lag; None from a finished one."""
    successor = link.successor
    if successor.is_finished:
        return None
    measured_to = successor.late_start if link.to_start else successor.late_finish
    return shift(link.axis, _actual_start_if_begun(link) or measured_to, -link.lag_minutes)


def _late_start_from_finished_predecessor(link: Link) -> pd.Timestamp | None:
    """Return the late start a finished predecessor gives through SS or FS, None when it gives none.

    Through SS, or FS from a start milestone: the late date it passes back (Retained Logic) plus the lag.
    Through FS from a task: its actual finish plus the lag.
    """
    predecessor = link.predecessor
    is_from_start_milestone = link.link_type == "FS" and predecessor.task_type == "TT_Mile"
    if predecessor.passed_late is not None and (link.link_type == "SS" or is_from_start_milestone):
        return shift(link.axis, predecessor.passed_late, link.lag_minutes)
    if link.link_type == "FS" and not predecessor.is_milestone and predecessor.actual_finish is not None:
        return shift(link.axis, predecessor.actual_finish, link.lag_minutes)
    return None
