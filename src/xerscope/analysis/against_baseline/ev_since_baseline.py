"""The earned value of an update since its baseline was made, and the same update read on several baselines.

A baseline copied from a project under way holds the work done before the copy: the cumulative SPI and SPI(t)
of an update carry it, and the more of it there is the less they move. DCMA takes it out for a programme with
an over target baseline (PAM 200.1, October 2012, section 3.1.2.1): "SPIcum = BCWPcum - BCWPcum @ time of OTB /
BCWScum - BCWScum @ time of OTB". Lipke restarts the actual time and the planned duration at a re-plan, whose
indicators "are not to be interpreted as performance from the original project beginning".

These figures stand beside the cumulative ones of ``evm``, which they do not change.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from ...xer import Snapshot
from ..schedule.baseline import Baseline, restricted
from .evm import EarnedSchedule, earned_schedule, ev_point, gain_ratio, time_gains

MEASURE_COLUMNS = ["baseline", "tasks_held", "bac_hr", "pv_hr", "ev_hr", "spi"]


def gains_since_baseline(snapshot: Snapshot, baseline: Baseline) -> pd.Series | None:
    """Return what was earned, planned, gained and elapsed (``evm.GAIN_COLUMNS``) since ``baseline`` was made.

    From the status date of the baseline's own project, ``baseline_date``, to that of ``snapshot``.

    The opening figures are those of the baseline's project on itself: its % complete is the progress the
    copy was made with. Both ends count the tasks the update holds. ``evm.gain_ratio`` of the hours is the SPI
    since the baseline, of the times its SPI(t). None when there is nothing to take apart: planned dates
    (no baseline was made), a baseline made on or after the update's status date, or one made before any
    hour was planned or earned, whose cumulative indices already start with it.
    """
    baseline_date = baseline.snapshot.data_date
    if baseline.is_planned or baseline_date is None or snapshot.data_date is None:
        return None
    if baseline_date >= snapshot.data_date:
        return None
    plan = restricted(baseline, set(snapshot.by_code.index))
    opening, closing = ev_point(plan.snapshot, plan), ev_point(snapshot, plan)
    if opening.pv_hr == 0 and opening.ev_hr == 0:
        return None
    schedule_then, schedule_now = earned_schedule(plan.snapshot, plan), earned_schedule(snapshot, plan)
    es_gain_min, at_gain_min = time_gains(schedule_then, schedule_now)
    return pd.Series(
        {
            "baseline_date": baseline_date,
            "ev_gain_hr": closing.ev_hr - opening.ev_hr,
            "pv_gain_hr": closing.pv_hr - opening.pv_hr,
            "es_gain_min": es_gain_min,
            "at_gain_min": at_gain_min,
        }
    )


@dataclass(frozen=True)
class PaceHeld:
    """The pace held up to an update and what it covers."""

    ratio: float | None  # plan time gained / time elapsed: 1 = the plan's pace
    days: int  # calendar days covered, up to the status date
    baseline_date: pd.Timestamp | None  # where it starts, when it does not start with the plan


def pace_held(schedule: EarnedSchedule, since: pd.Series | None) -> PaceHeld:
    """Return the pace held up to the update: SPI(t), or SPI(t) ``since`` the baseline (``gains_since_baseline``).

    The second when the baseline was made with work under way, which the first carries. It reads the update and
    its baseline alone, no other update. No ratio when the schedule has no plan to read.
    """
    started, status = schedule.plan_start, schedule.status_date
    if started is None or status is None:
        return PaceHeld(None, 0, None)
    if since is None:
        return PaceHeld(schedule.spi_t, (status - started).days, None)
    made_on = since["baseline_date"]
    return PaceHeld(gain_ratio(since, "es_gain_min", "at_gain_min"), (status - made_on).days, made_on)


def measures_by_baseline(snapshot: Snapshot, baselines: Mapping[str, Baseline]) -> pd.DataFrame:
    """Return one row per baseline ``snapshot`` may be measured against.

    Its key, the tasks of the update it holds (``tasks_held``), and the BAC, PV, EV and SPI it gives. What choosing
    one of them changes.
    """
    rows = []
    for key, baseline in baselines.items():
        point = ev_point(snapshot, baseline)
        rows.append(
            {
                "baseline": key,
                "tasks_held": len(baseline.frame) - len(point.deleted),
                "bac_hr": point.bac_hr,
                "pv_hr": point.pv_hr,
                "ev_hr": point.ev_hr,
                "spi": point.spi,
            }
        )
    return pd.DataFrame(rows, columns=MEASURE_COLUMNS)


def compared_baselines(snapshot: Snapshot, baselines: Mapping[str, Baseline]) -> pd.DataFrame:
    """Return ``measures_by_baseline`` with the status date and the finish of each plan, the oldest plan first."""
    plans = pd.DataFrame(
        {
            "baseline": list(baselines),
            "data_date": [baseline.snapshot.data_date for baseline in baselines.values()],
            "bl_finish": [baseline.frame["ev_finish"].max() for baseline in baselines.values()],
        }
    )
    table = plans.merge(measures_by_baseline(snapshot, baselines), on="baseline")
    return table.sort_values("data_date", kind="stable", ignore_index=True)


def comparison_reading(table: pd.DataFrame, data_date: pd.Timestamp) -> str:
    """How far apart the baselines put the update of ``data_date`` (``compared_baselines``); empty with fewer than two.

    It gives the two ends and names no choice: the baseline is the one in force, whatever its figure. A baseline that
    holds under half the tasks the fullest one does is another project's more often than not: left out, and said so.
    """
    measured = table.dropna(subset="spi").sort_values("spi", kind="stable")
    alike = measured[measured["tasks_held"] * 2 >= measured["tasks_held"].max()]
    if len(alike) < 2:
        return ""
    lowest, highest = alike.iloc[0], alike.iloc[-1]
    if f"{lowest['spi']:.2f}" == f"{highest['spi']:.2f}":
        text = f"The SPI of the update is {lowest['spi']:.2f} on every baseline, on the earned value basis picked"
        text += _still_apart(alike)
    else:
        text = (
            f"The same update reads SPI {lowest['spi']:.2f} on {lowest['baseline']} and {highest['spi']:.2f} on "
            f"{highest['baseline']}. Take the baseline in force on {data_date:%d %b %Y}, the update's status date, not "
            "the one with the best figure."
        )
    left_out = measured[~measured.index.isin(alike.index)]["baseline"]
    return text + "".join(f" {name} holds few of its tasks: not compared here." for name in left_out)


def _still_apart(alike: pd.DataFrame) -> str:
    """Return how the sentence of equal SPIs ends: whether the finishes and the hours of the plans differ."""
    finishes, hours = alike["bl_finish"].dropna(), alike["bac_hr"]
    apart = []
    if finishes.nunique() > 1:
        apart.append(f"the planned finish goes from {finishes.min():%d %b %Y} to {finishes.max():%d %b %Y}")
    if round(hours.max() - hours.min()) > 0:
        apart.append(f"the BAC from {hours.min():,.0f} to {hours.max():,.0f} h")
    return f", but {' and '.join(apart)}: the choice still counts." if apart else "."
