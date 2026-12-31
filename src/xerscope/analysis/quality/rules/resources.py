"""The rule on resource loading: the tasks that carry nothing."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from ...schedule.populations import flagged_activities
from .funnels import activities_funnel
from .parameters import Names
from .registry import RuleOutput, rule


@rule("no_resource", "%")
def no_resource(
    context,
    exclude: Names = ("complete", "loe", "milestones"),
    expenses_count: bool = True,
    kind: Literal["any", "labour_units"] = "any",
) -> RuleOutput:
    """Tasks with no resource assignment.

    Counts: without resources / checked

    Tasks with no resource assignment (and, if ``expenses_count``, no expense).
    ``kind = "labour_units"`` asks for budgeted labour units above zero instead (P6's Budgeted
    Labor Units: TASK target_work_qty, else the labour and role assignments' target_qty): a
    material-only or a zero-hour assignment does not count.
    """
    funnel = activities_funnel(context, exclude)
    population = funnel.rows
    flagged = population[~_is_loaded(population, expenses_count, kind)]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(population), checked=population, funnel=funnel)


def _is_loaded(tasks: pd.DataFrame, expenses_count: bool, kind: str) -> pd.Series:
    """Tasks with a resource (or labour hours, by ``kind``), or an expense when ``expenses_count``."""
    has_work = tasks["labor_budget_hr"].fillna(0) > 0 if kind == "labour_units" else tasks["has_resource"]
    return has_work | (tasks["has_expense"] if expenses_count else False)
