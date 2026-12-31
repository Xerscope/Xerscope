"""The ``Baseline``: its rows, the file they come from and how the app came to use it."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import pandas as pd

from ....xer import Snapshot
from .activity_rows import DEFAULT_EV_BASIS, Dates, activity_rows, baseline_dates
from .costs import ASSIGNMENT_COST_COLS, assignment_cost_rows, budgeted_cost


@dataclass
class Baseline:
    """A reference plan: one row per Activity ID, and the assignments behind its cost."""

    frame: pd.DataFrame  # index task_code, columns bl_* and ev_*
    label: str
    snapshot: Snapshot  # source file, for its calendars (PV spreading)
    ev_basis: str = DEFAULT_EV_BASIS
    is_planned: bool = False  # the planned dates (target_*) of the snapshot itself, no baseline file
    source: str = ""  # where it comes from, when the app chose it for an update (shown with every result)
    kind: str = ""  # how it relates to the update (KIND_*), set by the app; "" when built outside it
    found_by: str = ""  # what found it: a baseline_resolution constant, or the window's choice
    assignment_costs: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=ASSIGNMENT_COST_COLS))

    @classmethod
    def from_snapshot(cls, baseline_snapshot: Snapshot, ev_basis: str = DEFAULT_EV_BASIS) -> Baseline:
        """Read a baseline project."""
        activities = baseline_snapshot.activities
        dates = baseline_dates(activities, ev_basis)
        rows = activity_rows(activities, dates, ev_basis)
        label = f"BL {baseline_snapshot.label}"
        return cls._with_costs(rows, label, baseline_snapshot, ev_basis)

    @classmethod
    def planned(cls, snapshot: Snapshot, ev_basis: str = DEFAULT_EV_BASIS) -> Baseline:
        """Read the planned dates (target_*) stored in the update itself, for a file with no separate baseline."""
        activities = snapshot.activities
        dates = Dates(activities["target_start_date"], activities["target_end_date"])
        rows = activity_rows(activities, dates, ev_basis)
        label = f"planned dates (target_*) of {snapshot.label}"
        costed = cls._with_costs(rows, label, snapshot, ev_basis)
        return replace(costed, is_planned=True)

    @classmethod
    def _with_costs(cls, rows: pd.DataFrame, label: str, snapshot: Snapshot, ev_basis: str) -> Baseline:
        """Return the baseline of ``rows``, with their ``bl_cost`` and assignment costs."""
        costs = assignment_cost_rows(snapshot, rows, ev_basis)
        frame = rows.assign(bl_cost=budgeted_cost(snapshot, rows.index, costs))
        return cls(frame, label, snapshot, ev_basis, assignment_costs=costs)

    @property
    def bac_hours(self) -> float:
        """Return the budget at completion, labour hours, on the EV basis."""
        return float(self.frame["ev_labor_hr"].sum())

    def unbaselined(self, snapshot: Snapshot) -> list[str]:
        """Return the Activity IDs of ``snapshot`` this baseline does not hold, sorted.

        Matched by Activity ID as P6 matches an activity to its baseline (``relinked`` first when
        renumbered activities are linked by GUID). They earn nothing (``ev_point``) and have no baseline
        date. DECM 06A501a counts more: also the activities the baseline holds without a start or finish.
        """
        return sorted(set(snapshot.activities["task_code"]).difference(self.frame.index))
