"""The finishes the plan asks for in the next weeks, beside the most the site ever finished in as much working time.

GAO-16-89G p. 144 compares the finishes forecast with the average finished so far; NDIA PASEG v6.1, 10.4.8, compares
historical with forecast completion rates to find a wave of work pushed forward. Gabai et al. (2026), IGLC 34, read the
capability "of each phase": hence the same figures part by part. The best window so far, the busiest window of the
baseline, the two guards, the words, the parts and their order are xerscope's (docs/adr/0052).
"""

from __future__ import annotations

import math
from typing import NamedTuple

import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ...schedule.finish_windows import discrete_tasks, finish_positions, most_in_window, window_length
from ...updates.delay_by_code import NO_VALUE
from ..variance_by_group import group_of_tasks

WINDOWS_WEEKS = (4, 8, 13)
# The two guards. No source gives them: they only silence a comparison, never raise one. They define the words, which
# the page and the guides explain with these numbers: constants, not settings (docs/adr/0052).
LEAST_FINISHES = 10  # asked, and finished so far; written in words by _verdict and analysis/readings.py
HISTORY_WINDOWS = 2  # with a single one, the best window would only be compared with itself

NOTHING_ASKED = "Nothing asked"
NO_WORKING_DAY = "No working day"
HELD_BEFORE = "Held before"
TOO_EARLY = "Too early to compare"
TOO_FEW = "Too few to compare"
NEVER_HELD = "Never held"
PLANNED_NEVER_HELD = "Planned, never held"
NEVER_HELD_NOR_PLANNED = "Never held, nor planned"

# The parts of the work come in this order: those asked for more than they ever did first, those asked nothing last.
PARTS_ORDER = [NEVER_HELD_NOR_PLANNED, NEVER_HELD, PLANNED_NEVER_HELD, TOO_FEW, TOO_EARLY, HELD_BEFORE, NO_WORKING_DAY,
               NOTHING_ASKED]  # fmt: skip
PART_COLUMNS = [
    "work_part", "asked", "already_due", "asked_not_in_baseline", "last_window", "average", "best", "baseline_most",
    "asked_ratio", "pace_reading", "finished", "open_tasks", "history_wd",
]  # fmt: skip


class _Record(NamedTuple):
    """What the windows are counted on, by Activity ID; positions in working minutes from the status date."""

    open_finishes: pd.Series  # forecast finish of each open task, blank without one
    starts: pd.Series  # actual starts on or before the status date
    finishes: pd.Series  # positions of the finishes made
    planned: pd.Series | None  # positions of the baseline finishes, None without a baseline to read
    baseline_codes: pd.Index


def pace_reading(asked: int, best: int, finished: int, history: int, length: int, baseline_most: int | None) -> str:
    """Return the word for one window, the first line of the table of docs/formulas.md 4 that applies.

    ``history`` and ``length`` in working minutes; ``baseline_most`` None without a baseline to read.
    """
    guards = [
        (asked == 0, NOTHING_ASKED),
        (length <= 0, NO_WORKING_DAY),
        (asked <= best, HELD_BEFORE),
        (history < HISTORY_WINDOWS * length, TOO_EARLY),
        (min(asked, finished) < LEAST_FINISHES, TOO_FEW),
    ]
    for applies, word in guards:
        if applies:
            return word
    if baseline_most is None:
        return NEVER_HELD
    return PLANNED_NEVER_HELD if asked <= baseline_most else NEVER_HELD_NOR_PLANNED


def pace_of_project(
    snapshot: Snapshot, baseline: Baseline | None, windows: tuple[int, ...] = WINDOWS_WEEKS
) -> pd.DataFrame:
    """Return one row per window of ``windows`` (weeks from the status date, which ``snapshot`` must have).

    Milestones and level of effort are out of every count. ``asked``: open tasks forecast to finish by ``until``, those
    already due included. ``best``, ``average``, ``last_window``: finishes made in as much working time.
    ``baseline_most``: the busiest window of the whole baseline. ``*_wd``: working days of the project calendar.
    """
    record = _record(snapshot, baseline)
    return pd.DataFrame([_window_row(snapshot, record, weeks) for weeks in windows])


def pace_by_part(snapshot: Snapshot, baseline: Baseline | None, grouping: str, weeks: int) -> pd.DataFrame:
    """Return one row per part of the work for the next ``weeks``, the parts asked for more than they ever did first.

    ``grouping``: ``WBS_LEVEL_1`` or a task code type of the update (``group_of_tasks``). The columns are those of
    ``pace_of_project``, each counted on the tasks of the part alone, its first actual start included; the window is the
    project's. A part has a row when the update holds an open or a finished task of it. Under one word, the furthest
    above its best comes first.
    """
    record = _record(snapshot, baseline)
    part_of_task = parts_with_baseline(snapshot, baseline, grouping)
    counted_codes = record.open_finishes.index.union(record.finishes.index)
    rows = [
        {"work_part": part, **_window_row(snapshot, _record_of_part(record, part_of_task, part), weeks)}
        for part in part_of_task.loc[counted_codes].unique()
    ]
    return _in_calling_order(pd.DataFrame(rows, columns=PART_COLUMNS))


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
        starts=_of_codes(record.starts, codes),
        finishes=_of_codes(record.finishes, codes),
        planned=None if record.planned is None else _of_codes(record.planned, codes),
    )


def _of_codes(values: pd.Series, codes: pd.Index) -> pd.Series:
    return values[values.index.isin(codes)]


def _in_calling_order(parts: pd.DataFrame) -> pd.DataFrame:
    """Return ``parts`` by the place of their word in ``PARTS_ORDER``, then furthest above its best, then by name."""
    sort_keys = parts.assign(
        word_place=parts["pace_reading"].map(PARTS_ORDER.index), above_best=parts["asked"] - parts["best"]
    )
    ordered = sort_keys.sort_values(
        ["word_place", "above_best", "work_part"], ascending=[True, False, True], ignore_index=True
    )
    return ordered[PART_COLUMNS]


def _record(snapshot: Snapshot, baseline: Baseline | None) -> _Record:
    tasks = discrete_tasks(snapshot.by_code)
    starts = tasks["act_start_date"]
    is_read = baseline is not None and not baseline.is_planned
    return _Record(
        open_finishes=tasks.loc[~tasks["is_complete"], "finish"],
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
    asked_finishes = record.open_finishes[record.open_finishes <= until]
    asked, finished = len(asked_finishes), len(record.finishes)
    best = most_in_window(record.finishes, length)
    average = _average(finished, length, history)
    has_baseline = record.planned is not None
    baseline_most = most_in_window(record.planned, length) if has_baseline else None
    not_in_baseline = int((~asked_finishes.index.isin(record.baseline_codes)).sum())
    return {
        "weeks": weeks,
        "until": until,
        "window_wd": snapshot.calendar().working_days(snapshot.data_date, until),
        "asked": asked,
        "already_due": int((asked_finishes <= snapshot.data_date).sum()),
        "asked_not_in_baseline": not_in_baseline if has_baseline else math.nan,
        "last_window": int((record.finishes > -length).sum()),
        "average": average,
        "best": best,
        "baseline_most": baseline_most if has_baseline else math.nan,
        "asked_ratio": asked / average if average > 0 else math.nan,
        "pace_reading": pace_reading(asked, best, finished, history, length, baseline_most),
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


def pace_sentence(rows: pd.DataFrame) -> str:
    """Say in plain text what the first window of ``rows`` (``pace_of_project``) asks for, and whether it was held."""
    row = rows.iloc[0]
    word = row["pace_reading"]
    if word == NOTHING_ASKED:
        return f"The next {row['weeks']} weeks ask for no finish."
    if word == NO_WORKING_DAY:
        return f"The project calendar has no working day in the next {row['weeks']} weeks."
    average = "" if pd.isna(row["average"]) else f", its average {row['average']:.0f}"
    return (
        f"The next {row['weeks']} weeks ask for {counted(row['asked'], 'finish', 'finishes')}. The most the site "
        f"finished in as much working time is {row['best']}{average}. {_verdict(row)}"
    )


def _verdict(row: pd.Series) -> str:
    """Return the end of the sentence: the word of the row, with the figure that decides it."""
    word = row["pace_reading"]
    if word == TOO_EARLY:
        # rounded apart, so that 39.96 days never read as the 40 needed
        history, needed = math.floor(row["history_wd"]), math.ceil(HISTORY_WINDOWS * row["window_wd"])
        return f"{TOO_EARLY}: {counted(history, 'working day', 'working days')} of history, {needed} are needed."
    if word == TOO_FEW:
        return f"{TOO_FEW}: ten finishes are needed on each side."
    if word == NEVER_HELD:
        return "No baseline to say whether it was planned."
    if word == PLANNED_NEVER_HELD:
        return f"The baseline asked for up to {row['baseline_most']:.0f}: planned, but not held yet."
    if word == NEVER_HELD_NOR_PLANNED:
        return f"The baseline never asked for more than {row['baseline_most']:.0f}.{_missing_from_baseline(row)}"
    return f"{word}."


def _missing_from_baseline(row: pd.Series) -> str:
    """Say how many of the finishes asked the baseline does not hold: added work may explain them, not only delay."""
    count = int(row["asked_not_in_baseline"])
    if count == 0:
        return ""
    whose = "is of a task" if count == 1 else "are of tasks"
    return f" {count} of the finishes asked {whose} it does not hold."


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
