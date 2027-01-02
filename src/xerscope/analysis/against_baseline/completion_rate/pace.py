"""Completion rates: the finishes forecast in the next weeks, beside the actual and the baseline rates.

An indicator of xerscope's own, in none of P6, DCMA 14-Point and DECM: the dates and the total float are P6's, the
rates, over any past window of as much working time and any window of the baseline, the two guards, the words, the parts
and their order are xerscope's (docs/adr/0052).
"""

from __future__ import annotations

import math
from typing import NamedTuple

import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ...schedule.finish_windows import discrete_tasks, finish_positions, most_in_window, window_length
from ...schedule.task_filters import NO_VALUE
from ..variance_by_group import group_of_tasks

WINDOWS_WEEKS = (4, 8, 13)
# The two guards. No source gives them: they only silence a comparison, never raise one. They define the words, which
# the page and the guides explain with these numbers: constants, not settings (docs/adr/0052).
LEAST_FINISHES = 10  # forecast, and finished so far; written in TOO_FEW and in analysis/readings.py
HISTORY_WINDOWS = 2  # with a single one, the highest rate would only be compared with itself

NO_FINISH_FORECAST = "No finish forecast"
NO_WORKING_DAY = "No working day"
WITHIN_ACTUAL = "Within the highest actual rate"
SHORT_HISTORY = "Not enough history"
TOO_FEW = "Fewer than 10 finishes"
ABOVE_ACTUAL_NO_BASELINE = "Above the highest actual rate; no baseline"
ABOVE_ACTUAL = "Above the highest actual rate"
ABOVE_ACTUAL_AND_BASELINE = "Above the highest actual and baseline rates"

PART_COLUMNS = [
    "work_part", "forecast_finishes", "no_float_left", "lowest_total_float_d", "already_due",
    "forecast_not_in_baseline", "actual_last_weeks", "average_actual_rate", "highest_actual_rate",
    "highest_baseline_rate", "forecast_ratio", "pace_reading", "finished", "open_tasks", "history_wd",
]  # fmt: skip


class _Record(NamedTuple):
    """What the windows are counted on, by Activity ID; positions in working minutes from the status date."""

    open_finishes: pd.Series  # forecast finish of each open task, blank without one
    open_floats_d: pd.Series  # total float of each open task in the file, blank without one
    starts: pd.Series  # actual starts on or before the status date
    finishes: pd.Series  # positions of the finishes made
    planned: pd.Series | None  # positions of the baseline finishes, None without a baseline to read
    baseline_codes: pd.Index


def pace_reading(
    forecast: int, highest_actual: int, finished: int, history: int, length: int, highest_baseline: int | None
) -> str:
    """Return the word for one window, the first line of the table of docs/formulas.md 4 that applies.

    ``history`` and ``length`` in working minutes; ``highest_baseline`` None without a baseline to read.
    """
    guards = [
        (forecast == 0, NO_FINISH_FORECAST),
        (length <= 0, NO_WORKING_DAY),
        (forecast <= highest_actual, WITHIN_ACTUAL),
        (history < HISTORY_WINDOWS * length, SHORT_HISTORY),
        (min(forecast, finished) < LEAST_FINISHES, TOO_FEW),
    ]
    for applies, word in guards:
        if applies:
            return word
    if highest_baseline is None:
        return ABOVE_ACTUAL_NO_BASELINE
    return ABOVE_ACTUAL if forecast <= highest_baseline else ABOVE_ACTUAL_AND_BASELINE


def pace_of_project(
    snapshot: Snapshot, baseline: Baseline | None, windows: tuple[int, ...] = WINDOWS_WEEKS
) -> pd.DataFrame:
    """Return one row per window of ``windows`` (weeks from the status date, which ``snapshot`` must have).

    Milestones and level of effort are out of every count. ``forecast_finishes``: open tasks forecast to finish by
    ``until``, those already due included. ``highest_actual_rate``, ``average_actual_rate``, ``actual_last_weeks``:
    finishes made in as much working time. ``highest_baseline_rate``: the busiest window of the whole baseline.
    ``*_wd``: working days of the project calendar.
    """
    record = _record(snapshot, baseline)
    return pd.DataFrame([_window_row(snapshot, record, weeks) for weeks in windows])


def pace_by_part(snapshot: Snapshot, baseline: Baseline | None, grouping: str, weeks: int) -> pd.DataFrame:
    """Return one row per part of the work for the next ``weeks``, the parts with the least total float first.

    ``grouping``: ``WBS_LEVEL_1`` or a task code type of the update (``group_of_tasks``). The columns are those of
    ``pace_of_project``, each counted on the tasks of the part alone, its first actual start included; the window is the
    project's. A part has a row when the update holds an open or a finished task of it. ``no_float_left``: the tasks
    forecast whose total float in the file is 0 or less; ``lowest_total_float_d``: the lowest, in working days of each
    task's calendar.
    """
    record = _record(snapshot, baseline)
    part_of_task = parts_with_baseline(snapshot, baseline, grouping)
    counted_codes = record.open_finishes.index.union(record.finishes.index)
    rows = [
        _part_row(snapshot, _record_of_part(record, part_of_task, part), part, weeks)
        for part in part_of_task.loc[counted_codes].unique()
    ]
    return _least_float_first(pd.DataFrame(rows, columns=PART_COLUMNS))


def _part_row(snapshot: Snapshot, record: _Record, part: str, weeks: int) -> dict:
    """Return the row of ``part``, whose tasks ``record`` holds: the window's, and the float of the tasks forecast."""
    until = snapshot.data_date + pd.Timedelta(weeks=weeks)
    floats_d = record.open_floats_d[record.open_finishes <= until]
    return {
        "work_part": part,
        "no_float_left": int((floats_d <= 0).sum()),
        "lowest_total_float_d": floats_d.min(),
        **_window_row(snapshot, record, weeks),
    }


def parts_with_baseline(snapshot: Snapshot, baseline: Baseline | None, grouping: str) -> pd.Series:
    """Return the part of each Activity ID: the update's, or the baseline file's for a task the update lacks."""
    parts_now = parts_in_file(snapshot, grouping)
    if baseline is None:
        return parts_now
    parts_planned = parts_in_file(baseline.snapshot, grouping)
    return pd.concat([parts_now, parts_planned[~parts_planned.index.isin(parts_now.index)]])


def parts_in_file(snapshot: Snapshot, grouping: str) -> pd.Series:
    """Return the part of each Activity ID of ``snapshot``, ``NO_VALUE`` for a task the grouping does not name."""
    return group_of_tasks(snapshot, grouping).reindex(snapshot.by_code.index).fillna(NO_VALUE)


def _record_of_part(record: _Record, part_of_task: pd.Series, part: str) -> _Record:
    codes = part_of_task.index[part_of_task == part]
    return record._replace(
        open_finishes=_of_codes(record.open_finishes, codes),
        open_floats_d=_of_codes(record.open_floats_d, codes),
        starts=_of_codes(record.starts, codes),
        finishes=_of_codes(record.finishes, codes),
        planned=None if record.planned is None else _of_codes(record.planned, codes),
    )


def _of_codes(values: pd.Series, codes: pd.Index) -> pd.Series:
    return values[values.index.isin(codes)]


def _least_float_first(parts: pd.DataFrame) -> pd.DataFrame:
    """Return ``parts`` by their tasks without float, the most first, then by lowest float, blank last, then by name.

    Where a miss may move the finish, not who will miss: the order is xerscope's.
    """
    return parts.sort_values(
        ["no_float_left", "lowest_total_float_d", "work_part"], ascending=[False, True, True], ignore_index=True
    )


def _record(snapshot: Snapshot, baseline: Baseline | None) -> _Record:
    tasks = discrete_tasks(snapshot.by_code)
    open_tasks = tasks[~tasks["is_complete"]]
    starts = tasks["act_start_date"]
    is_read = baseline is not None and not baseline.is_planned
    return _Record(
        open_finishes=open_tasks["finish"],
        open_floats_d=open_tasks["total_float_d"],
        starts=starts[starts <= snapshot.data_date],
        finishes=finish_positions(snapshot, finishes_made(snapshot)),
        planned=finish_positions(snapshot, planned_finishes(baseline)) if is_read else None,
        baseline_codes=baseline.frame.index if is_read else pd.Index([]),
    )


def finishes_made(snapshot: Snapshot) -> pd.Series:
    """Return the actual finish of each task complete on or before the status date, milestones and LOE left out."""
    tasks = discrete_tasks(snapshot.by_code)
    return tasks.loc[_is_finished(tasks, snapshot), "act_end_date"]


def _is_finished(tasks: pd.DataFrame, snapshot: Snapshot) -> pd.Series:
    """Tell the complete tasks whose actual finish is on or before the status date."""
    return tasks["is_complete"] & (tasks["act_end_date"] <= snapshot.data_date)


def planned_finishes(baseline: Baseline) -> pd.Series:
    """Return the baseline finish of each task of ``baseline``, milestones and level of effort left out."""
    planned_tasks = discrete_tasks(baseline.snapshot.by_code)
    planned = baseline.frame["bl_finish"]
    return planned[planned.index.isin(planned_tasks.index)]


def _window_row(snapshot: Snapshot, record: _Record, weeks: int) -> dict:
    until = snapshot.data_date + pd.Timedelta(weeks=weeks)
    length = window_length(snapshot, weeks)
    history, history_wd = _history(snapshot, record.starts)
    forecast_dates = record.open_finishes[record.open_finishes <= until]
    forecast, finished = len(forecast_dates), len(record.finishes)
    highest_actual = most_in_window(record.finishes, length)
    average = _average(finished, length, history)
    has_baseline = record.planned is not None
    highest_baseline = most_in_window(record.planned, length) if has_baseline else None
    not_in_baseline = int((~forecast_dates.index.isin(record.baseline_codes)).sum())
    return {
        "weeks": weeks,
        "until": until,
        "weeks_wd": snapshot.calendar().working_days(snapshot.data_date, until),
        "forecast_finishes": forecast,
        "already_due": int((forecast_dates <= snapshot.data_date).sum()),
        "forecast_not_in_baseline": not_in_baseline if has_baseline else math.nan,
        "actual_last_weeks": int((record.finishes > -length).sum()),
        "average_actual_rate": average,
        "highest_actual_rate": highest_actual,
        "highest_baseline_rate": highest_baseline if has_baseline else math.nan,
        "forecast_ratio": forecast / average if average > 0 else math.nan,
        "pace_reading": pace_reading(forecast, highest_actual, finished, history, length, highest_baseline),
        "finished": finished,
        "open_tasks": len(record.open_finishes),
        "history_wd": history_wd,
    }


def _history(snapshot: Snapshot, starts: pd.Series) -> tuple[int, float]:
    """Return the working minutes and the working days from the first of ``starts`` to the status date, 0 for none."""
    if starts.empty:
        return 0, 0.0
    first_start, calendar = starts.min(), snapshot.calendar()
    return (
        calendar.axis().between(first_start, snapshot.data_date),
        calendar.working_days(first_start, snapshot.data_date),
    )


def _average(finished: int, length: int, history: int) -> float:
    """Return the finishes made per ``length`` working minutes, blank while the history is too short to compare."""
    if history <= 0 or history < HISTORY_WINDOWS * length:
        return math.nan
    return finished * length / history


def rates_sentence(row: pd.Series) -> str:
    """Say in plain text what one row of ``pace_of_project`` forecasts, then the actual rates to compare it with.

    What the row has no data for is left out: both rates before the first start, the average of a short history. The
    rate of the baseline stays in the table.
    """
    forecast = counted(row["forecast_finishes"], "finish", "finishes")
    said = f"By {row['until']:%d %b %Y} ({row['weeks']} weeks), this update forecasts {forecast}."
    if row["weeks_wd"] == 0:
        return f"{said} The project calendar has no working day in these weeks."
    has_started = row["history_wd"] > 0
    rates = {
        "highest actual rate": row["highest_actual_rate"] if has_started else math.nan,
        "average actual rate": row["average_actual_rate"] if has_started else math.nan,
    }
    known = [f"the {name} is {rate:.0f}" for name, rate in rates.items() if pd.notna(rate)]
    return f"{said} In as much working time, {', '.join(known)}." if known else said


def short_history_note(parts: pd.DataFrame) -> str:
    """Name the rows of ``pace_by_part`` without enough history and count their forecast finishes, "" without any."""
    short = parts[parts["pace_reading"] == SHORT_HISTORY]
    if short.empty:
        return ""
    forecast = counted(short["forecast_finishes"].sum(), "forecast finish", "forecast finishes")
    return f"Not in the table, not enough history to compare: {'; '.join(short['work_part'])} ({forecast})."


def left_out_note(snapshot: Snapshot) -> str:
    """Say how many tasks have no date to be counted by, "" when every one has."""
    tasks = discrete_tasks(snapshot.by_code)
    undated = int((~tasks["is_complete"] & tasks["finish"].isna()).sum())
    unusable = int((tasks["is_complete"] & ~_is_finished(tasks, snapshot)).sum())
    parts = []
    if undated:
        parts.append(f"{counted(undated, 'open task', 'open tasks')} without a finish")
    if unusable:
        complete = counted(unusable, "complete task", "complete tasks")
        parts.append(f"{complete} without an actual finish on or before the status date")
    return f"Left out of the counts: {'; '.join(parts)}." if parts else ""


def counted(count: int, singular: str, plural: str) -> str:
    """Return ``count`` with its noun, in the plural unless it is 1."""
    return f"{count} {singular if count == 1 else plural}"
