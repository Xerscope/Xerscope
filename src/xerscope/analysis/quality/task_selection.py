"""A set of tasks that travels between the pages: what made it, its tasks, and the tasks linked to them.

Any page makes one from the rows behind a number (a funnel's step, a check's list); the Gantt draws it and
highlights its sequence.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

from ..schedule.populations import Funnel
from ..updates.activity_trail import linked_chain
from .checks import flagged_codes


@dataclass(frozen=True)
class TaskSelection:
    """Tasks by Activity ID; ``linked``: the sequence around them, never one of ``tasks``."""

    label: str  # what made it, e.g. "P6-01 · Logic"
    tasks: tuple[str, ...]
    linked: tuple[str, ...] = ()

    @property
    def shown(self) -> tuple[str, ...]:
        """The tasks selected, then their sequence."""
        return self.tasks + self.linked


def selection_of(label: str, rows: pd.DataFrame) -> TaskSelection:
    """Return the tasks ``rows`` names, once each: its activities, or both ends of its links."""
    return TaskSelection(label, tuple(flagged_codes(rows)))


def with_sequence(
    selection: TaskSelection, links: pd.DataFrame, direction: str, depth: int, driving_only: bool
) -> TaskSelection:
    """Return ``selection`` with the tasks ``linked_chain`` reaches from its own; an earlier sequence is lost."""
    reached: list[str] = []
    for task_code in selection.tasks:
        reached += linked_chain(links, task_code, direction, depth, driving_only)
    linked = dict.fromkeys(code for code in reached if code not in selection.tasks)
    return replace(selection, linked=tuple(linked))


def left_after(funnel: Funnel, position: int) -> pd.DataFrame:
    """Return the rows the step at ``position`` left, in the order they came in; -1: those the funnel started from."""
    removed_later = [step.removed for step in funnel.steps[position + 1 :]]
    return pd.concat([funnel.rows, *removed_later]).sort_index()
