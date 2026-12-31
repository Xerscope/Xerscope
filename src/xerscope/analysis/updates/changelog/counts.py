"""The changelog counted and filtered: what a page or a report says of one week, or of every week.

Example. A week's log holds 3 activities added and 2 relationships whose lag changed: ``summary`` gives
("Scope", "added", 3) and ("Relationships", "lag changed", 2), and ``headline_counts`` added 3, logic 2.
"""

from __future__ import annotations

import pandas as pd

from ....store import SnapshotStore, update_labels
from ...schedule.populations import joined_sorted
from .comparison import changelog

# the kinds ``work`` writes for an actual date edited or removed after being reported
RETROACTIVE_ACTUALS = (
    "actual start changed (retroactive)",
    "actual finish changed (retroactive)",
    "actual start removed",
    "actual finish removed",
)
CALCULATED = ("Project", "Dates", "Float")  # categories that follow from the others: nobody typed them


def summary(log: pd.DataFrame) -> pd.DataFrame:
    """Return the number of changes per category and kind, the Project rows left out."""
    without_project = log[log["category"] != "Project"]
    return without_project.groupby(["category", "change"], observed=True).size().rename("count").reset_index()


def category_totals(counts: pd.DataFrame) -> pd.DataFrame:
    """Return per category the number of changes and the kinds seen, sorted, from ``summary``."""
    totals = counts.groupby("category", observed=True)["count"].sum().rename("total").reset_index()
    kinds = counts.groupby("category", observed=True)["change"].apply(joined_sorted).rename("kinds")
    return totals.merge(kinds.reset_index(), on="category")


def count_changes(counts: pd.DataFrame, category: str, *changes: str) -> int:
    """Return the number of changes of a category, of the kinds given or of all, from ``summary``."""
    is_wanted = counts["category"] == category
    if changes:
        is_wanted &= counts["change"].isin(changes)
    return int(counts[is_wanted]["count"].sum())


def headline_counts(counts: pd.DataFrame) -> dict[str, int]:
    """Return the counts the Changelog page shows above its tables, from ``summary``.

    Tasks added and deleted, relationship changes, duration changes, actual dates edited or removed after
    being reported, tasks that became critical.
    """
    return {
        "added": count_changes(counts, "Scope", "added"),
        "deleted": count_changes(counts, "Scope", "deleted"),
        "logic": count_changes(counts, "Relationships"),
        "durations": count_changes(counts, "Durations"),
        "retroactive_actuals": count_changes(counts, "Progress", *RETROACTIVE_ACTUALS),
        "became_critical": count_changes(counts, "Float", "became critical"),
    }


def forecast_finish(log: pd.DataFrame) -> tuple[pd.Timestamp | None, float | None]:
    """Return the forecast finish of the later update and its shift since the earlier one.

    Read in the "forecast finish" Project row every log has. The finish is None when the later update has
    none. The shift is in working days of the project calendar, days lost negative; None when the earlier
    update has no finish.
    """
    is_finish_row = (log["category"] == "Project") & (log["change"] == "forecast finish")
    row = log[is_finish_row].iloc[0]
    finish = pd.Timestamp(row["after"]) if row["after"] else None
    shift_wd = None if pd.isna(row["delta"]) else float(row["delta"])
    return finish, shift_wd


def plan_changes(store: SnapshotStore) -> pd.DataFrame:
    """Return every change someone made to the plan, week by week: what a monthly report must explain.

    The changelog of each consecutive pair, ``data_date`` being the later one's, less what the calculation
    moved (``CALCULATED``) and less progress, save an actual date already reported then changed or removed.
    """
    logs = []
    for index in range(1, len(store)):
        log = changelog(store[index - 1], store[index])
        made = log[_is_made_by_someone(log)]
        logs.append(made.assign(data_date=store[index].data_date))
    columns = ["data_date", "category", "task_code", "task_name", "change", "field", "before", "after", "delta"]
    return pd.concat(logs, ignore_index=True)[columns]


def _is_made_by_someone(log: pd.DataFrame) -> pd.Series:
    """Tell which rows were typed into the plan: not calculated, and not the ordinary record of progress."""
    is_typed = ~log["category"].isin(CALCULATED)
    is_rewritten_actual = log["change"].isin(RETROACTIVE_ACTUALS)
    return is_typed & ((log["category"] != "Progress") | is_rewritten_actual)


def weekly_change_counts(store: SnapshotStore) -> pd.DataFrame:
    """Return ``summary`` of every consecutive pair of updates.

    Column ``week``: the label of the later update (``update_labels``).
    """
    weeks = []
    labels = update_labels([snapshot.data_date for snapshot in store])
    for index in range(1, len(store)):
        counts = summary(changelog(store[index - 1], store[index]))
        counts["week"] = labels[index]
        weeks.append(counts)
    return pd.concat(weeks, ignore_index=True)


def weekly_change_matrix(weekly: pd.DataFrame) -> pd.DataFrame:
    """Return ``weekly_change_counts`` with one row per (category, change) and one column per week."""
    matrix = weekly.pivot_table(
        index=["category", "change"], columns="week", values="count", aggfunc="sum", observed=True
    )
    whole_counts = matrix.fillna(0).astype(int)
    return whole_counts.reset_index()
