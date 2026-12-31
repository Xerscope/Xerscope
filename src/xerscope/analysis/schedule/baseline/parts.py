"""A baseline cut down to some of its activities: what a part of the project is measured against."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace

from .plan import Baseline


def restricted(baseline: Baseline, task_codes: Collection[str]) -> Baseline:
    """Return ``baseline`` with only the activities ``task_codes`` names.

    Its frame, their assignment costs and the tasks of its own file, which the checks that count the
    baseline's activities read (BEI of P6 Professional). Used for the activities of an activity code.
    """
    costs = baseline.assignment_costs
    tasks = baseline.snapshot.tasks
    return replace(
        baseline,
        frame=baseline.frame[baseline.frame.index.isin(task_codes)],
        assignment_costs=costs[costs["task_code"].isin(task_codes)],
        snapshot=replace(baseline.snapshot, tasks=tasks[tasks["task_code"].isin(task_codes)]),
    )


def held_by_both(
    first: Baseline, first_codes: Collection[str], second: Baseline, second_codes: Collection[str]
) -> tuple[Baseline, Baseline]:
    """Return two readings of one baseline, each with only the activities both ends of a week hold.

    ``first`` and ``second`` have the same rows (``relinked``); an activity is kept when ``first_codes``
    holds its ID in ``first`` and ``second_codes`` its ID in ``second``.
    """
    is_held = first.frame.index.isin(first_codes) & second.frame.index.isin(second_codes)
    return restricted(first, first.frame.index[is_held]), restricted(second, second.frame.index[is_held])
