"""The tasks or relationships a rule checks: the file's, less one exclusion at a time.

A funnel keeps what each step took out, so the audit page shows how the denominator was reached.
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ...schedule.populations import EXCLUSIONS, Exclusion, Funnel, activity_funnel, as_flag
from .parameters import Names
from .registry import AnalysisContext


def activities_funnel(context: AnalysisContext, exclude: Names) -> Funnel:
    """Return the tasks of the file less each ``exclude`` key, one step per key, in the order given.

    Same rows as ``without`` keeps, with what each step took out. The source of every step is
    xerscope's: a custom rule has no Oracle or DCMA page of its own for its exclusions.
    """
    funnel = activity_funnel(context.snapshot)
    for key in exclude:
        funnel.exclude(key, "xerscope")
    return funnel


def link_funnel(
    context: AnalysisContext, links: str, exclude_loe: bool = False, exclude: Names = (), source: str = "model"
) -> Funnel:
    """Return the relationships into a task of the file, with both names, narrowed step by step.

    ``links`` is "all", "not_both_complete" or "succ_incomplete"; ``source`` is the text every
    step but "into a task" follows.
    """
    snapshot = context.snapshot
    tasks = snapshot.activities.set_index("task_code")
    funnel = Funnel(snapshot.relationships)
    funnel.keep("into a task", "model", lambda rows: rows["succ_code"].isin(tasks.index))
    _keep_by_completion(funnel, tasks, links, source)
    for key in exclude:
        _drop_excluded_successors(funnel, snapshot, EXCLUSIONS[key], source)
    if exclude_loe:
        _drop_level_of_effort_ends(funnel, tasks, source)
    _add_task_names(funnel, tasks["task_name"])
    return funnel


def _keep_by_completion(funnel: Funnel, tasks: pd.DataFrame, links: str, source: str) -> None:
    """Drop the relationships ``links`` leaves out because work at their end is complete."""

    def is_done(rows: pd.DataFrame, end: str) -> pd.Series:
        return as_flag(rows[end].map(tasks["is_complete"]))

    def is_not_both_done(rows: pd.DataFrame) -> pd.Series:
        return ~(is_done(rows, "pred_code") & is_done(rows, "succ_code"))

    if links == "not_both_complete":
        funnel.keep("not both ends complete", source, is_not_both_done)
    elif links == "succ_incomplete":
        funnel.keep("successor not complete", source, lambda rows: ~is_done(rows, "succ_code"))


def _drop_excluded_successors(funnel: Funnel, snapshot: Snapshot, exclusion: Exclusion, source: str) -> None:
    """Drop the relationships whose successor ``exclusion`` removes.

    DCMA PAM 200.1 section 4.0 reading: a link counts when its successor is a retained task; the
    predecessor may itself be excluded (a link out of a milestone counts). One step per exclusion,
    so the audit page shows what each one removed.
    """
    is_excluded = as_flag(exclusion.removes(snapshot.activities, snapshot.data_date))
    excluded_codes = snapshot.activities.loc[is_excluded, "task_code"]
    funnel.keep(f"successor {exclusion.label}", source, lambda rows: ~rows["succ_code"].isin(excluded_codes))


def _drop_level_of_effort_ends(funnel: Funnel, tasks: pd.DataFrame, source: str) -> None:
    """Drop the relationships from or into a level of effort."""

    def is_between_other_tasks(rows: pd.DataFrame) -> pd.Series:
        from_loe = as_flag(rows["pred_code"].map(tasks["is_loe"]))
        into_loe = as_flag(rows["succ_code"].map(tasks["is_loe"]))
        return ~(from_loe | into_loe)

    funnel.keep("no level-of-effort end", source, is_between_other_tasks)


def _add_task_names(funnel: Funnel, names: pd.Series) -> None:
    rows = funnel.rows
    funnel.rows = rows.assign(pred_name=rows["pred_code"].map(names), succ_name=rows["succ_code"].map(names))
