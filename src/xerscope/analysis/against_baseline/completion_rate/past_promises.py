"""What each past update forecast to finish in its next weeks, beside what the site then finished.

NDIA PASEG v6.1, 10.4.8, draws the "Forecast Finish (Cumulative)" of the update shown: "Cumulative actual finishes plus
the total number of tasks with Forecast Finish on or prior to the end of each status period." Keeping the forecasts of
the past updates beside it, the share actual / forecast and the number drawn are xerscope's (docs/formulas.md 4). That
share is not the Current Execution Index of PASEG 10.4.5, "the number of those tasks that actually did finish": it
counts every finish, forecast or not.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ....store import SnapshotStore
from ....xer import Snapshot
from ...schedule.baseline import Baseline
from ..variance_by_group import WBS_LEVEL_1
from .asked_finishes import WorkPart, finishes_asked_funnel
from .pace import counted, finishes_made, parts_with_baseline, planned_finishes

PROMISES_DRAWN = 8  # more lines than that cannot be told apart; the table holds them all

# The lines of the chart, as viz/charts.py names them too.
FINISHED = "Finished"
BASELINE = "Baseline"
FORECAST_NOW = "Forecast by this update"
FORECAST_BEFORE = "Forecast by a past update"

PROMISE_COLUMNS = ["data_date", "until", "finished_then", "forecast_finishes", "actual_finishes", "actual_forecast_pct"]
CURVE_COLUMNS = ["line", "update", "date", "finishes"]


def past_promises(store: SnapshotStore, snapshot: Snapshot, weeks: int, part: WorkPart | None = None) -> pd.DataFrame:
    """Return one row per update dated before ``snapshot``, the oldest first: its forecast for its next ``weeks``.

    Milestones and level of effort are out of every count. ``finished_then``: the finishes made, as the update said.
    ``actual_finishes``: those ``snapshot`` dates after the update and on or before ``until``, forecast or not; blank,
    with ``actual_forecast_pct``, while ``until`` is after its status date. A task counts in the ``part`` the update
    gives it for ``forecast_finishes``, in the one ``snapshot`` gives it for ``actual_finishes``. An update without the
    code of ``part`` cannot say what it forecast: blank.
    """
    made = _finishes_of_part(snapshot, part)
    rows = [_promise(update, snapshot, made, weeks, part) for update in _past_updates(store, snapshot)]
    return pd.DataFrame(rows, columns=PROMISE_COLUMNS)


def _past_updates(store: SnapshotStore, snapshot: Snapshot) -> list[Snapshot]:
    """Return the updates dated before ``snapshot``; one without a status date has no weeks to come."""
    return [update for update in store if update.data_date is not None and update.data_date < snapshot.data_date]


def _promise(update: Snapshot, snapshot: Snapshot, made: pd.Series, weeks: int, part: WorkPart | None) -> dict:
    """Return the row of ``update``; ``made``: the finishes of the part in ``snapshot``."""
    until = update.data_date + pd.Timedelta(weeks=weeks)
    finished_then = forecast = actual = math.nan
    if _has_part_code(update, part):
        finished_then = len(_finishes_of_part(update, part))
        forecast = len(finishes_asked_funnel(update, weeks, part).rows)
    if until <= snapshot.data_date:
        actual = int(((made > update.data_date) & (made <= until)).sum())
    return {
        "data_date": update.data_date,
        "until": until,
        "finished_then": finished_then,
        "forecast_finishes": forecast,
        "actual_finishes": actual,
        "actual_forecast_pct": 100 * actual / forecast if forecast > 0 else math.nan,
    }


def _has_part_code(update: Snapshot, part: WorkPart | None) -> bool:
    """Tell whether ``update`` can say which tasks are in ``part``: it holds the task code the part is a value of."""
    return part is None or part.grouping == WBS_LEVEL_1 or part.grouping in set(update.code_values["code_type"])


def _finishes_of_part(snapshot: Snapshot, part: WorkPart | None) -> pd.Series:
    finishes = finishes_made(snapshot)
    return finishes if part is None else finishes[finishes.index.isin(part.tasks(snapshot))]


def promise_curves(
    store: SnapshotStore, snapshot: Snapshot, baseline: Baseline | None, weeks: int, part: WorkPart | None = None
) -> pd.DataFrame:
    """Return the points of the cumulative finishes: those made, the baseline's, and those each update drawn forecast.

    One point per day with a finish, at the last of them; a value holds until the next point. The finishes made go on to
    the status date, the baseline up to the end of the weeks to come. At most ``PROMISES_DRAWN`` past updates are drawn,
    the first and the latest among them.
    """
    past = [update for update in _past_updates(store, snapshot) if _has_part_code(update, part)]
    lines = [
        _line(FINISHED, snapshot, _made_curve(snapshot, part)),
        *(_line(FORECAST_BEFORE, update, _asked_curve(update, weeks, part)) for update in _evenly_spaced(past)),
        _line(FORECAST_NOW, snapshot, _asked_curve(snapshot, weeks, part)),
    ]
    if baseline is not None and not baseline.is_planned:
        until = snapshot.data_date + pd.Timedelta(weeks=weeks)
        planned = _planned_of_part(snapshot, baseline, part)
        lines.append(_line(BASELINE, baseline.snapshot, _cumulative(planned[planned <= until])))
    return pd.concat([line for line in lines if not line.empty], ignore_index=True)


def _evenly_spaced(updates: list[Snapshot]) -> list[Snapshot]:
    """Return ``PROMISES_DRAWN`` of ``updates``, from the first to the last in equal steps; all when they are fewer."""
    if len(updates) <= PROMISES_DRAWN:
        return updates
    places = np.linspace(0, len(updates) - 1, PROMISES_DRAWN).round().astype(int)
    return [updates[place] for place in places]


def _line(name: str, update: Snapshot, points: pd.DataFrame) -> pd.DataFrame:
    return points.assign(line=name, update=update.label)[CURVE_COLUMNS]


def _made_curve(snapshot: Snapshot, part: WorkPart | None) -> pd.DataFrame:
    made = _finishes_of_part(snapshot, part)
    return pd.concat([_cumulative(made), _points((snapshot.data_date, len(made)))])


def _asked_curve(update: Snapshot, weeks: int, part: WorkPart | None) -> pd.DataFrame:
    """Return the forecast of ``update``, from the finishes made then to the end of its weeks.

    The finishes already due stand at the status date: they cannot come before it any more.
    """
    forecast = finishes_asked_funnel(update, weeks, part).rows
    finished_then = len(_finishes_of_part(update, part))
    due = finished_then + int(forecast["due_before"].sum())
    until = update.data_date + pd.Timedelta(weeks=weeks)
    ahead = _cumulative(forecast.loc[~forecast["due_before"], "finish"], from_count=due)
    start = _points((update.data_date, finished_then), (update.data_date, due))
    return pd.concat([start, ahead, _points((until, finished_then + len(forecast)))]).drop_duplicates()


def _planned_of_part(snapshot: Snapshot, baseline: Baseline, part: WorkPart | None) -> pd.Series:
    """Return the baseline finishes of ``part``, a task counting in the part ``pace_by_part`` puts it in."""
    planned = planned_finishes(baseline)
    if part is None:
        return planned
    part_of_task = parts_with_baseline(snapshot, baseline, part.grouping)
    return planned[planned.index.isin(part_of_task.index[part_of_task == part.value])]


def _cumulative(finishes: pd.Series, from_count: int = 0) -> pd.DataFrame:
    """Return ``finishes`` (dates) added up from ``from_count``, one point per day, at the last finish of the day."""
    days = finishes.dropna().groupby(finishes.dt.normalize()).agg(["max", "size"])
    return pd.DataFrame({"date": days["max"], "finishes": from_count + days["size"].cumsum()})


def _points(*points: tuple[pd.Timestamp, int]) -> pd.DataFrame:
    return pd.DataFrame(points, columns=["date", "finishes"])


def last_forecast_over(promises: pd.DataFrame) -> str:
    """Say what the last of ``promises`` (``past_promises``) that is over forecast, and what came of it; "" for none."""
    over = promises[promises["forecast_finishes"].notna() & promises["actual_finishes"].notna()]
    if over.empty:
        return ""
    last = over.iloc[-1]
    forecast = counted(int(last["forecast_finishes"]), "finish", "finishes")
    share = "" if pd.isna(last["actual_forecast_pct"]) else f" ({last['actual_forecast_pct']:.0f} %)"
    return (
        f"The update of {last['data_date']:%d %b %Y} forecast {forecast} by {last['until']:%d %b %Y}; "
        f"the site finished {last['actual_finishes']:.0f}{share}."
    )


def promises_sentence(promises: pd.DataFrame) -> str:
    """Say what came of the last of ``promises`` (at least one row) that is over, or why there is none."""
    known = promises[promises["forecast_finishes"].notna()]
    if known.empty:
        return "No past update holds the code of this part: what each forecast for it is not known."
    first_end = known["until"].iloc[0]
    return last_forecast_over(known) or f"No past forecast is over yet: the first one ends on {first_end:%d %b %Y}."
