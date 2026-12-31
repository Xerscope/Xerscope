"""The earned value of one update: the figures of the per-task table summed, with AC, ETC and the indices.

PV 40 h, EV 24 h and AC 32 h give SPI = 24 / 40 = 0.60, SV = -16 h and CPI = 24 / 32 = 0.75. BAC, PV
and EV are summed over the baseline tasks the update holds; AC and ETC over every task of the update.
docs/formulas.md, "3. Earned value".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ...schedule.ev_techniques import NOT_MODELLED_TECHNIQUES
from .activity_values import earned


@dataclass
class EvPoint:
    """The earned value of one update; hours are labour units."""

    data_date: pd.Timestamp
    bac_hr: float
    pv_hr: float
    ev_hr: float
    ac_hr: float
    etc_hr: float
    unbaselined: list[str]
    not_modelled: list[str] = field(default_factory=list)  # activities on a fallback technique
    ac_unbaselined_hr: float = 0.0  # part of ac_hr spent on activities the baseline does not know
    bac_cost: float = 0.0
    pv_cost: float = 0.0
    ev_cost: float = 0.0
    not_modelled_cost: list[str] = field(default_factory=list)  # activities with a resource curve (PV cost)
    deleted: list[str] = field(default_factory=list)  # baseline activities the update no longer holds
    pv_deleted_hr: float = 0.0  # their PV, left out of pv_hr

    @property
    def eac_hr(self) -> float:
        """Estimate At Completion in labour hours: actual + remaining."""
        return self.ac_hr + self.etc_hr

    @property
    def vac_hr(self) -> float:
        """Variance At Completion in labor hours, BAC - EAC: negative = overrun."""
        return self.bac_hr - self.eac_hr

    @property
    def ac_baselined_hr(self) -> float:
        """Actual hours spent on the activities the baseline has."""
        return self.ac_hr - self.ac_unbaselined_hr

    @property
    def spi(self) -> float | None:
        """EV / PV in labour units; None without planned value."""
        return self.ev_hr / self.pv_hr if self.pv_hr else None

    @property
    def spi_cost(self) -> float | None:
        """P6 "Schedule Performance Index": EV cost / PV cost; None without planned value cost."""
        return self.ev_cost / self.pv_cost if self.pv_cost else None

    @property
    def productivity(self) -> float | None:
        """EV per hour spent on baselined work; None without such hours.

        EV only exists for baselined activities, so hours spent on the others would make the ratio look
        worse than the work is.
        """
        return self.ev_hr / self.ac_baselined_hr if self.ac_baselined_hr else None

    @property
    def cpi(self) -> float | None:
        """P6 "Cost Performance Index - Labor Units": EV / all actual labour units."""
        return self.ev_hr / self.ac_hr if self.ac_hr else None

    def as_row(self) -> dict:
        """Return the point as one row of the series table."""
        return {
            "data_date": self.data_date,
            "bac_hr": self.bac_hr,
            "pv_hr": self.pv_hr,
            "ev_hr": self.ev_hr,
            "ac_hr": self.ac_hr,
            "etc_hr": self.etc_hr,
            "eac_hr": self.eac_hr,
            "pv_pct": self._percent_of_bac(self.pv_hr),
            "ev_pct": self._percent_of_bac(self.ev_hr),
            "sv_hr": self.ev_hr - self.pv_hr,
            "spi": self.spi,
            "productivity": self.productivity,
            "cpi": self.cpi,
            "unbaselined": len(self.unbaselined),
            "ac_unbaselined_hr": self.ac_unbaselined_hr,
            "ac_baselined_hr": self.ac_baselined_hr,
            "deleted_since_bl": len(self.deleted),
            "pv_deleted_hr": self.pv_deleted_hr,
            "vac_hr": self.vac_hr,
            "bac_cost": self.bac_cost,
            "pv_cost": self.pv_cost,
            "ev_cost": self.ev_cost,
            "spi_cost": self.spi_cost,
        }

    def _percent_of_bac(self, hours: float) -> float | None:
        """Return ``hours`` in percent of the BAC; None without one."""
        return 100 * hours / self.bac_hr if self.bac_hr else None


def ev_point(snapshot: Snapshot, baseline: Baseline, earned_values: pd.DataFrame | None = None) -> EvPoint:
    """Return BAC, PV, EV (hours and cost), AC and ETC of one update.

    ``earned_values``: ``earned`` of the same pair when already computed.
    """
    if earned_values is None:
        earned_values = earned(snapshot, baseline)
    current = earned_values[earned_values["in_snapshot"]]
    deleted = earned_values[~earned_values["in_snapshot"]]
    activities = snapshot.activities
    unbaselined = baseline.unbaselined(snapshot)
    is_on_fallback = current["ev_technique"].isin(NOT_MODELLED_TECHNIQUES)
    is_unbaselined = activities["task_code"].isin(unbaselined)
    return EvPoint(
        snapshot.data_date,
        float(current["bl_labor_hr"].sum()),
        float(current["pv_hr"].sum()),
        float(current["ev_hr"].sum()),
        float(activities["labor_actual_hr"].sum()),
        float(activities["labor_remaining_hr"].sum()),
        unbaselined,
        sorted(current.index[is_on_fallback]),
        ac_unbaselined_hr=float(activities.loc[is_unbaselined, "labor_actual_hr"].sum()),
        bac_cost=float(current["bl_cost"].sum()),
        pv_cost=float(current["pv_cost"].sum()),
        ev_cost=float(current["ev_cost"].sum()),
        not_modelled_cost=_tasks_with_a_resource_curve(baseline, current),
        deleted=sorted(deleted.index),
        pv_deleted_hr=float(deleted["pv_hr"].sum()),
    )


def _tasks_with_a_resource_curve(baseline: Baseline, current: pd.DataFrame) -> list[str]:
    """Return the tasks of ``current`` with an assignment on a resource curve, which PV cost does not model."""
    assignments = baseline.assignment_costs
    curved = assignments.loc[assignments["curve"].astype(bool), "task_code"]
    return sorted(set(curved) & set(current.index))


def priced_assignment_count(snapshot: Snapshot) -> int:
    """Return the number of resource assignments of the update that carry a budgeted cost (``target_cost``)."""
    return int((snapshot.assignments["target_cost"].fillna(0.0) != 0).sum())
