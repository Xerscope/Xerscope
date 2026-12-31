"""What a check says under its result about the activities it could not judge or the links it did not read.

Each note is blank when there is nothing to say.
"""

from __future__ import annotations

import pandas as pd


def not_judged_note(blank: pd.Series, missing: str) -> str:
    """Return how many activities a date check cannot judge for want of ``missing``.

    They pass and stay in the denominator.
    """
    count = int(blank.sum())
    if not count:
        return ""
    return f"{count} task(s) without {missing}: not judged, still counted"


def no_float_note(tasks: pd.DataFrame) -> str:
    """Return how many activities have no total float.

    Such an activity stays in the base of a high or negative float check and cannot be flagged.
    """
    missing = int(tasks["total_float_d"].isna().sum())
    if not missing:
        return ""
    return f"{missing} without total float (kept in the checked population, cannot be flagged)"


def successors_elsewhere_note(tasks: pd.DataFrame, what: str) -> str:
    """Return how many of ``tasks`` drive work of another project, in the file or not.

    That link is not among the relationships, so a link check says it. ``what`` names the activities.
    """
    count = int(tasks["has_external_succ"].sum())
    if not count:
        return ""
    return f"{count} {what} with a successor in another project: that link is not read"
