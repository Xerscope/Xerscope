"""The steps that cut a check's population out of the file, as the page lists them.

Example: "start 5", then "not complete" removes 1 and leaves 4, then "counted 3".
"""

from __future__ import annotations

import pandas as pd

from ...schedule.populations import Funnel, Step, flagged_activities, flagged_relationships


def funnel_table(funnel: Funnel, counted: int | None) -> pd.DataFrame:
    """Return the steps of a check's population, then the items it counted (its numerator)."""
    rows = step_rows(funnel)
    rows.append({"step": "counted", "source": "", "removed": None, "left": counted})
    return pd.DataFrame(rows)


def step_rows(funnel: Funnel) -> list[dict]:
    """Return the start, then one row per population step (rows removed, rows left)."""
    rows = [{"step": "start", "source": "", "removed": None, "left": funnel.start}]
    rows += [
        {"step": step.label, "source": step.source, "removed": len(step.removed), "left": step.left}
        for step in funnel.steps
    ]
    return rows


def step_sources(funnel: Funnel) -> list[str]:
    """Return the sources the steps of a funnel follow (keys of ``STEP_SOURCES``), once each, sorted."""
    return sorted({step.source for step in funnel.steps})


def removing_steps(funnel: Funnel) -> list[Step]:
    """Return the steps that took rows out, in the funnel's order."""
    return [step for step in funnel.steps if not step.removed.empty]


def removed_set(step: Step) -> tuple[str, pd.DataFrame]:
    """Return what a step removed, in the standard columns of its subject.

    "relationships" when the rows are links, "activities" otherwise.
    """
    if "pred_code" in step.removed.columns:
        return "relationships", flagged_relationships(step.removed)
    return "activities", flagged_activities(step.removed)
