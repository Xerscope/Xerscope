"""Hours laid evenly over working time between two dates, each row on its own calendar.

PV grows this way between a task's baseline start and finish: 80 h from Monday 08:00 to Friday 17:00
of the next week, on 8 h days, give 8 h per working day and nothing over the weekend. ``elapsed_share``
answers for one instant, row by row; ``WorkSpread`` sums all the rows at many instants at once.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ....xer import Snapshot
from ....xer.calendar import TimeAxis


def elapsed_share(
    snapshot: Snapshot, frame: pd.DataFrame, start: str, finish: str, calendar: str, when: pd.Timestamp,
    working_time: bool = True,
) -> pd.Series:  # fmt: skip
    """Return the share (0 to 1) of each row's start-to-finish span elapsed at ``when``.

    NaN where a date is missing. ``start``, ``finish`` and ``calendar`` name columns of ``frame``.
    Working time of the row's calendar, or calendar time when ``working_time`` is False; a zero-length
    span is 0 before its instant and 1 from then on.
    """
    share = pd.Series(np.nan, index=frame.index)
    has_dates = frame[start].notna() & frame[finish].notna()
    if not has_dates.any():
        return share
    first_day = min(frame.loc[has_dates, start].min(), when).date()
    last_day = max(frame.loc[has_dates, finish].max(), when).date()
    dated = frame[has_dates]
    calendar_ids = frame.loc[has_dates, calendar].fillna("")
    for calendar_id, rows in dated.groupby(calendar_ids, sort=False):
        if working_time:
            axis = TimeAxis(snapshot.calendar(calendar_id), first_day, last_day)
            starts, finishes = axis.work_many(rows[start]), axis.work_many(rows[finish])
            now = axis.work(when)
        else:
            starts = _clock_nanoseconds(rows[start])
            finishes = _clock_nanoseconds(rows[finish])
            now = np.datetime64(when, "ns").astype("int64")
        is_past = rows[finish].to_numpy("datetime64[ns]") <= np.datetime64(when)
        share.loc[rows.index] = _share_of_spans(starts, finishes, now, is_past)
    return share


def _clock_nanoseconds(dates: pd.Series) -> np.ndarray:
    """Return each date as nanoseconds of calendar time."""
    return dates.to_numpy("datetime64[ns]").astype("int64")


def _share_of_spans(starts: np.ndarray, finishes: np.ndarray, now: int, is_past: np.ndarray) -> np.ndarray:
    """Return the share of each span elapsed at ``now``; a span without length is all or nothing (``is_past``)."""
    durations = (finishes - starts).astype(float)
    divisors = np.where(durations > 0, durations, 1)
    linear = np.clip((now - starts) / divisors, 0, 1)
    return np.where(durations > 0, linear, is_past.astype(float))


@dataclass
class _Ramps:
    """The rows of one calendar whose hours grow from a start to a later finish, in working minutes."""

    axis: TimeAxis
    work_starts: np.ndarray
    work_finishes: np.ndarray
    hours: np.ndarray


@dataclass
class _Steps:
    """Rows without working time between their dates: their hours come all at once at the finish."""

    instants: np.ndarray
    hours: np.ndarray

    def total_at(self, stamps: pd.DatetimeIndex) -> np.ndarray:
        """Return the hours of the rows whose instant has come at each of ``stamps``."""
        order = np.argsort(self.instants)
        cumulative = np.concatenate([[0.0], np.cumsum(self.hours[order])])
        return cumulative[np.searchsorted(self.instants[order], stamps.values, side="right")]


@dataclass
class WorkSpread:
    """Hours spread linearly in working time between two dates, calendar by calendar."""

    ramps: list[_Ramps] = field(default_factory=list)
    steps: list[_Steps] = field(default_factory=list)

    @classmethod
    def build(
        cls, snapshot: Snapshot, frame: pd.DataFrame, hours: str, start: str, finish: str, calendar: str
    ) -> WorkSpread:
        """Return the spread of ``frame``: ``hours``, ``start``, ``finish`` and ``calendar`` name its columns.

        Rows without hours or without both dates are left out.
        """
        rows = frame[(frame[hours] != 0) & frame[start].notna() & frame[finish].notna()]
        spread = cls()
        if rows.empty:
            return spread
        dates = pd.concat([rows[start], rows[finish]])
        first_day, last_day = dates.min().date(), dates.max().date()
        for calendar_id, group in rows.groupby(rows[calendar].fillna(""), sort=False):
            axis = TimeAxis(snapshot.calendar(calendar_id), first_day, last_day)
            spread._add_calendar(axis, group[start], group[finish], group[hours].to_numpy(float))
        return spread

    def _add_calendar(self, axis: TimeAxis, starts: pd.Series, finishes: pd.Series, hours: np.ndarray) -> None:
        """Add the rows of one calendar, as ramps or, without working time between their dates, as steps."""
        work_starts, work_finishes = axis.work_many(starts), axis.work_many(finishes)
        # as elapsed_share (Schedule %): a span of zero or negative working time (finish not after start)
        # is all at once at its finish
        is_instant = work_finishes <= work_starts
        if (~is_instant).any():
            ramps = _Ramps(axis, work_starts[~is_instant], work_finishes[~is_instant], hours[~is_instant])
            self.ramps.append(ramps)
        if is_instant.any():
            instants = finishes.to_numpy("datetime64[ns]")[is_instant]
            self.steps.append(_Steps(instants, hours[is_instant]))

    def at(self, stamps) -> np.ndarray:
        """Return the hours spread by each of the instants ``stamps``."""
        stamps = pd.DatetimeIndex(pd.to_datetime(pd.Series(stamps).reset_index(drop=True))).as_unit("ns")
        total = np.zeros(len(stamps))
        for ramps in self.ramps:
            positions = ramps.axis.work_many(stamps).astype(float)
            total += _ramp_sum(ramps.work_starts, ramps.work_finishes, ramps.hours, positions)
        for steps in self.steps:
            total += steps.total_at(stamps)
        return total


def _ramp_sum(work_starts: np.ndarray, work_finishes: np.ndarray, hours: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Return, at every grid value g, the sum over rows of hours * clip((g - start) / (finish - start), 0, 1).

    The sum is piecewise linear, its slope changing only at a start or a finish: it is computed there
    once and read off for each g, in O((rows + grid) log rows) instead of rows x grid.
    """
    if len(work_starts) == 0:
        return np.zeros(len(grid))
    durations = (work_finishes - work_starts).astype(float)
    breakpoints = np.concatenate([work_starts, work_finishes]).astype(float)
    slope_changes = np.concatenate([hours / durations, -hours / durations])
    order = np.argsort(breakpoints, kind="stable")
    sorted_breakpoints = breakpoints[order]
    slopes_after = np.cumsum(slope_changes[order])
    rises = slopes_after[:-1] * np.diff(sorted_breakpoints)
    values_at_breakpoints = np.concatenate([[0.0], np.cumsum(rises)])
    position = np.searchsorted(sorted_breakpoints, grid, side="right") - 1
    previous = np.clip(position, 0, len(sorted_breakpoints) - 1)
    result = values_at_breakpoints[previous] + slopes_after[previous] * (grid - sorted_breakpoints[previous])
    return np.where(position < 0, 0.0, result)
