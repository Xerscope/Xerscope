"""The half-step reading over all the updates: one row per week.

Example: four updates give three rows, each update read against the one before it. A finish that stays on the same
date week after week while ``slip_wd`` reads -2 each time is a delay absorbed by replanning.

The moves of the series add up to the move between the first and the last update (AACE RP 29R-03, 3.4.E.16), the
residuals apart.
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.cpm import ScheduleError
from .finish_holder import finish_case, longest_path_float_d
from .reading import HalfStep, half_step

SERIES_COLUMNS = [
    "data_date",
    "finish_case",
    "held_by",
    "finish",
    "finish_before_replanning",
    "slip_wd",
    "replanning_wd",
    "residual_wd",
    "period_wd",
    "engine_gap_wd",
    "longest_path_float_d",
    "tasks_matched",
    "tasks_added",
    "tasks_deleted",
    "note",
]


def half_step_series(
    store: SnapshotStore, reading_of: Callable[[Snapshot, Snapshot], HalfStep] = half_step
) -> pd.DataFrame:
    """One row per update after the first, the week read against the update before it.

    A week that cannot be scheduled (the update itself, or a step: links carried one kind at a time can
    close a loop the two updates do not have) keeps its row, with the reason in ``note`` and no figure.
    ``reading_of`` gives the ``half_step`` of a pair: the app passes its cached one, so a pair already
    read is not read again.
    """
    rows = []
    for index in range(1, len(store)):
        old, new = store[index - 1], store[index]
        try:
            rows.append(_series_row(reading_of(old, new), new))
        except ScheduleError as error:
            rows.append({"data_date": new.data_date, "note": f"not read: {error}"})
    return pd.DataFrame(rows, columns=SERIES_COLUMNS)


def _series_row(read: HalfStep, new: Snapshot) -> dict:
    """Return the figures of one week: its reading, and how the finish of the later update is held."""
    case, held_by = finish_case(new)
    return {
        "data_date": new.data_date,
        "finish_case": case,
        "held_by": held_by,
        "finish": read.new_finish,
        "finish_before_replanning": read.finish_before_replanning,
        "slip_wd": read.slip_wd,
        "replanning_wd": read.replanning_wd,
        "residual_wd": read.residual_wd,
        "period_wd": read.period_wd,
        "engine_gap_wd": read.new_engine_gap_wd,
        "longest_path_float_d": longest_path_float_d(new),
        "tasks_matched": read.matched,
        "tasks_added": read.added,
        "tasks_deleted": read.deleted,
        "note": "",
    }
