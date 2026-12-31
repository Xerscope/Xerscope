"""The tasks behind the number of finishes forecast, for the project or one part of the work, step by step.

The number is the ``forecast_finishes`` of ``pace.pace_of_project`` and ``pace.pace_by_part``. Milestones and level of
effort are left out, as in BEI (DCMA 14-Point, check 14). The steps, their order and the order of the tasks are
xerscope's.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....xer import Snapshot
from ...schedule.populations import Funnel, activity_funnel
from .pace import parts_in_file

ASKED_FINISH_COLUMNS = [
    "task_code", "task_name", "start", "finish", "due_before", "pct_complete", "total_float_d", "wbs_code",
]  # fmt: skip


@dataclass(frozen=True)
class WorkPart:
    """The tasks of one row of the pace table by part: ``value`` of ``grouping``, as ``pace_by_part`` names them."""

    grouping: str
    value: str

    def tasks(self, snapshot: Snapshot) -> set[str]:
        """Return the Activity IDs of the part, whatever their type and status."""
        part_of_task = parts_in_file(snapshot, self.grouping)
        return set(part_of_task.index[part_of_task == self.value])


def finishes_asked_funnel(snapshot: Snapshot, weeks: int, part: WorkPart | None = None) -> Funnel:
    """Return the tasks forecast to finish in the next ``weeks`` of ``snapshot``, which must have a status date.

    Without ``part``, those of the whole project. Its rows are as many as ``forecast_finishes`` of the same window, by
    finish then Activity ID; ``due_before``: the finish is on or before the status date.
    """
    until = snapshot.data_date + pd.Timedelta(weeks=weeks)
    funnel = activity_funnel(snapshot)
    if part is not None:
        held = part.tasks(snapshot)
        funnel.keep(f"{part.grouping}: {part.value}", "xerscope", lambda rows: rows["task_code"].isin(held))
    for key in ("milestones", "loe", "complete"):
        funnel.exclude(key, "xerscope")
    funnel.keep("with a finish date", "xerscope", lambda rows: rows["finish"].notna())
    funnel.keep(f"due by {until:%d %b %Y %H:%M}", "xerscope", lambda rows: rows["finish"] <= until)
    forecast = funnel.rows.assign(due_before=funnel.rows["finish"] <= snapshot.data_date)
    funnel.rows = forecast.sort_values(["finish", "task_code"])[ASKED_FINISH_COLUMNS]
    return funnel
