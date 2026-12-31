"""What the baseline asks for in the next four weeks, beside the dates the current schedule gives.

The EV says how far behind the project is today. This says which starts and finishes the plan still counts on in the
weeks to come, and which of them the schedule already puts later: the work to act on before it is late.
"""

from __future__ import annotations

import pandas as pd

from ...xer import Snapshot
from ..schedule.baseline import Baseline
from ..schedule.populations import Funnel
from ..schedule.task_filters import CodeFilter

LOOKAHEAD_DAYS = 28  # calendar days, as SPI (4 weeks) looks back
DONE = "Done"
ON_TIME = "On time"
LATE_WITHIN = "Late, within the four weeks"
AFTER = "After the four weeks"
NO_DATE = "No date"
ABSENT = "Not in the update"
GIVEN = (DONE, ON_TIME, LATE_WITHIN)  # what the current schedule gives by the end of the four weeks
TO_ACT_ON = (LATE_WITHIN, AFTER, NO_DATE, ABSENT)
NO_STATUS_DATE = pd.Timestamp.min  # nothing is dated before it
ASKED_COLUMNS = [
    "task_code", "task_name", "due", "bl_date", "forecast_now", "baseline_wd", "outlook", "overdue", "total_float_d",
]  # fmt: skip


def dates_asked_funnel(snapshot: Snapshot, baseline: Baseline, code_filter: CodeFilter | None = None) -> Funnel:
    """Return the starts and finishes ``baseline`` asks of ``snapshot`` in the next four weeks, step by step.

    From every start and finish the baseline dates: tasks only, as in the PPC; dated up to 28 days after the status
    date; and either to come or, dated before (``overdue``), still open in the update. ``forecast_now``: the update's
    date, actual once done; ``baseline_wd``: working days from the baseline's date, late negative; ``outlook``: what
    the schedule gives. No row without a status date.
    """
    until = NO_STATUS_DATE if snapshot.data_date is None else snapshot.data_date + pd.Timedelta(days=LOOKAHEAD_DAYS)
    dates = pd.concat([_dates(snapshot, baseline, "Start", until), _dates(snapshot, baseline, "Finish", until)])
    dates = dates.sort_values(["bl_date", "task_code"], kind="stable", ignore_index=True)
    funnel = Funnel(dates, snapshot.data_date).exclude("milestones", "xerscope").exclude("loe", "xerscope")
    funnel.keep("dated by the end of the four weeks", "xerscope", lambda rows: rows["bl_date"] <= until)
    funnel.keep("to come, or overdue and still open", "xerscope", _is_owed)
    if code_filter is not None:
        held = code_filter.tasks(snapshot)
        funnel.keep(f"of the {code_filter.type_name} picked", "xerscope", lambda rows: rows["task_code"].isin(held))
    return funnel


def late_funnel(snapshot: Snapshot, baseline: Baseline, code_filter: CodeFilter | None = None) -> Funnel:
    """Return ``dates_asked_funnel`` down to the starts and finishes to act on: late, overdue, undated or gone."""
    asked = dates_asked_funnel(snapshot, baseline, code_filter)
    return asked.keep("not on its date", "xerscope", lambda rows: rows["overdue"] | rows["outlook"].isin(TO_ACT_ON))


def _is_owed(rows: pd.DataFrame) -> pd.Series:
    return ~rows["overdue"] | ~rows["outlook"].isin([DONE, ABSENT])


def _dates(snapshot: Snapshot, baseline: Baseline, due: str, until: pd.Timestamp) -> pd.DataFrame:
    """Return one row per baseline task for one end, ``due`` "Start" or "Finish", with the update's date beside."""
    end, done = ("start", "is_started") if due == "Start" else ("finish", "is_complete")
    planned = baseline.frame
    now = snapshot.by_code.reindex(planned.index)
    is_held = planned.index.isin(snapshot.by_code.index)
    is_done = now[done].eq(True)
    rows = pd.DataFrame(
        {
            "task_name": now["task_name"].combine_first(planned["bl_name"]),
            "due": due,
            "bl_date": planned[f"bl_{end}"],
            "forecast_now": now[end],
            "total_float_d": now["total_float_d"],
            "status": now["status"].fillna(ABSENT),
        }
    )
    kinds = baseline.snapshot.by_code.reindex(planned.index)
    for kind in ("is_milestone", "is_loe"):  # the update's type, the baseline's for a task deleted since
        rows[kind] = now[kind].combine_first(kinds[kind]).eq(True)
    rows["overdue"] = False if snapshot.data_date is None else rows["bl_date"] <= snapshot.data_date
    rows["outlook"] = _outlook(rows, until).mask(is_done, DONE).where(is_held, ABSENT)
    late_wd = snapshot.working_days(now["clndr_id"], rows["bl_date"], rows["forecast_now"])
    rows["baseline_wd"] = 0.0 - late_wd.round(1)  # 0.0 - x: a date held never reads -0.0
    return rows.rename_axis("task_code").reset_index()


def _outlook(rows: pd.DataFrame, until: pd.Timestamp) -> pd.Series:
    """Say where the update's date falls, for work not done."""
    forecast = rows["forecast_now"]
    outlook = pd.Series(AFTER, index=rows.index)
    outlook = outlook.mask(forecast <= until, LATE_WITHIN).mask(forecast <= rows["bl_date"], ON_TIME)
    return outlook.mask(forecast.isna(), NO_DATE)


def given_count(asked: pd.DataFrame, due: str) -> tuple[int, int]:
    """Return how many starts or finishes (``due``) the current schedule gives in time, and how many are asked for."""
    rows = asked[asked["due"] == due]
    return int(rows["outlook"].isin(GIVEN).sum()), len(rows)


def lookahead_reading(asked: pd.DataFrame, until: pd.Timestamp) -> str:
    """Say how many finishes the plan counts on by ``until``, how many the schedule gives, and the first to act on.

    The first is the late finish with the lowest total float, then the furthest from its date: a longer delay on a
    task with float does not move the project yet.
    """
    given, wanted = given_count(asked, "Finish")
    if wanted == 0:
        return f"The baseline asks for no finish by {until:%d %b %Y}."
    finishes = "1 finish" if wanted == 1 else f"{wanted} finishes"
    everything = "it" if wanted == 1 else "them all"
    held = everything if given == wanted else f"{given} of them"
    counted = f"By {until:%d %b %Y} the baseline asks for {finishes}: the current schedule gives {held}."
    is_late = (asked["due"] == "Finish") & (asked["baseline_wd"] < 0)
    late = asked[is_late].sort_values(["total_float_d", "baseline_wd"], kind="stable")
    if late.empty:
        return counted
    first = late.iloc[0]
    days_late = _days(-first["baseline_wd"], "working day")
    return f"{counted} Act first on {first['task_code']}: {days_late} late{_float_text(first['total_float_d'])}."


def _days(count: float, unit: str) -> str:
    return f"{count:g} {unit}{'' if abs(count) == 1 else 's'}"


def _float_text(total_float_d: float) -> str:
    """Say the total float, nothing when the file holds none."""
    if pd.isna(total_float_d):
        return ""
    left = " left" if total_float_d > 0 else ""
    return f", {_days(round(total_float_d, 1), 'day')} of float{left}"
