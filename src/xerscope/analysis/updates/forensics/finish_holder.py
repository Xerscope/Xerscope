"""What holds the finish of a project, and where a delay goes when the finish cannot show it.

Example: the last activity of the plan has a Finish On or After Friday 27 March and could finish Friday 20. Its
early finish sits on the 27th: losing a few days of work before it does not move the finish. The case is
"constraint of the last task", held by 27 March.

The four cases, in the order they are read (``finish_case``), and their sources: docs/formulas.md, "Half-step
reading of a week", ``finish_case``.
"""

from __future__ import annotations

import pandas as pd

from ....xer import Snapshot
from ....xer.calendar import WorkCalendar
from ...schedule.cpm import EARLY_CONSTRAINTS, Schedule, schedule
from ...schedule.populations import has_successor_in_project, without

LAST_ACTIVITY = "last task"
MUST_FINISH_BY = "must finish by"
MANDATORY_FINISH = "mandatory finish"
LAST_TASK_CONSTRAINT = "constraint of the last task"


def finish_case(snapshot: Snapshot, recomputed: Schedule | None = None) -> tuple[str, pd.Timestamp | None]:
    """How the finish of ``snapshot`` is held, and the date that holds it.

    The finish is the latest early finish. Read in this order, the first case that applies:

    - ``mandatory finish``: an activity ending the project carries a Mandatory Finish, which sets its dates
      "regardless of its effect on network logic";
    - ``constraint of the last task``: such an activity, not started, sits on the date of a Finish On or After,
      Finish On, Start On or After or Start On constraint, primary or secondary: it cannot come before it;
    - ``must finish by``: the project has one, a late date only, so the finish still moves;
    - ``last task``: the finish moves freely.
    """
    recomputed = schedule(snapshot) if recomputed is None else recomputed
    last_tasks = _open_end_points_at_the_finish(snapshot, recomputed)
    mandatory_dates = last_tasks.loc[last_tasks["cstr_type"] == "CS_MANDFIN", "cstr_date"]
    if not mandatory_dates.empty:
        return MANDATORY_FINISH, mandatory_dates.max()
    holding_dates = _constraint_dates_holding(snapshot, recomputed, last_tasks)
    if holding_dates:
        return LAST_TASK_CONSTRAINT, max(holding_dates)
    must_finish_by = snapshot.options.get("must_finish_by")
    if must_finish_by is not None:
        return MUST_FINISH_BY, must_finish_by
    return LAST_ACTIVITY, recomputed.finish


def _open_end_points_at_the_finish(snapshot: Snapshot, recomputed: Schedule) -> pd.DataFrame:
    """Return the activities nothing follows, not complete and not LOE, whose early finish is the project's.

    Completed work holds nothing: its finish is its actual finish.
    """
    open_work = without(snapshot.activities, snapshot.data_date, ["loe", "complete"])
    end_points = open_work[~has_successor_in_project(snapshot, open_work)]
    early_finish = recomputed.frame["ef"].reindex(end_points["task_code"]).to_numpy()
    return end_points[early_finish == recomputed.finish]


def _constraint_dates_holding(snapshot: Snapshot, recomputed: Schedule, last_tasks: pd.DataFrame) -> list:
    """Return the constraint dates of the unstarted ``last_tasks`` that their early dates sit on."""
    holding_dates = []
    not_started = last_tasks[~last_tasks["is_started"].astype(bool)]
    for activity in not_started.to_dict("records"):
        early = recomputed.frame.loc[activity["task_code"]]
        holding_dates += _dates_sat_on(activity, snapshot, early)
    return holding_dates


def _dates_sat_on(activity: dict, snapshot: Snapshot, early: pd.Series) -> list:
    """Return the dates of the primary and secondary constraints of ``activity`` that its ``early`` dates sit on."""
    calendar = snapshot.calendar(activity["clndr_id"])
    dates = []
    for type_column, date_column in (("cstr_type", "cstr_date"), ("cstr_type2", "cstr_date2")):
        if _is_sat_on(activity[type_column], activity[date_column], calendar, early):
            dates.append(activity[date_column])
    return dates


def _is_sat_on(cstr_type: str, cstr_date: pd.Timestamp, calendar: WorkCalendar, early: pd.Series) -> bool:
    """Return True when the constraint bounds an early date and the one in ``early`` sits on the typed one.

    The types are those of ``cpm.EARLY_CONSTRAINTS``. The early date sits on the typed one when no working
    time of the activity's calendar lies between the two, so a date typed on a Saturday holds Monday 08:00.
    """
    side = EARLY_CONSTRAINTS.get(cstr_type)
    if side is None or pd.isna(cstr_date):
        return False
    early_date = early["es" if side == "start" else "ef"]
    return calendar.work_hours(cstr_date, early_date) == 0


def longest_path_float_d(snapshot: Snapshot, recomputed: Schedule | None = None) -> float | None:
    """Lowest total float of the recalculated longest path, in days of the project calendar.

    Under a Must Finish By or a Mandatory Finish, this is where the delay the finish cannot show
    goes. None when nothing is on the longest path.
    """
    recomputed = schedule(snapshot) if recomputed is None else recomputed
    on_path = recomputed.frame[recomputed.frame["longest_path"].astype(bool)]
    if on_path.empty:
        return None
    return float(on_path["tf_hr"].min()) / snapshot.calendar().hours_per_day
