"""Earned Schedule min-max, written from the article and the contract of the analysis, without reading its code.

Ballesteros-Perez, Sanz-Ablanedo, Mora-Melia, Gonzalez-Cruz, Fuentes-Bargues, Pellicer (2019), "Earned
Schedule min-max: Two new EVM metrics for monitoring and controlling projects", Automation in Construction
103:279-290, doi:10.1016/j.autcon.2019.03.016, section 3.3:

    (3) ES_i = SD_i + PC_i x d_i      SD_i the planned start, PC_i the % complete, d_i the planned duration,
                                      "expressed in working days, not in calendar days"
    (4) ESmin = MIN(ES_i + s_i)       over the unfinished activities, PC_i in [0, 1); s_i the baseline slack
    (5) ESmax = MAX(ES_i)             over the started activities, PC_i in (0, 1]
    (1) EAC(t) = AT + PD - ESmin      (2) EAC(t) = AT + PD - ESmax

The article has one calendar and whole days. Here two calendars are read, each for what it owns:

- each activity is placed on its own baseline calendar, holidays and days off included: its earned date is
  its baseline start moved by PC_i x d_i working hours of that calendar, its late date the earned date
  moved by its baseline float;
- the project figures (AT, PD, the positions ES_i and ES_i + s_i, the forecast finishes) are counted on the
  project calendar of the update: its working time, a working day being its hours per day (``_wd``). An
  instant outside its working time counts the working time elapsed before it: a Saturday on a Monday to
  Friday project calendar is Friday's end.

Where an activity's calendar is the project calendar, the article's arithmetic holds as written. Elsewhere
ES_i is the position of the earned date in project days, not SD_i + PC_i x d_i in the activity's own days,
and what an activity's calendar works outside the project calendar (a weekend, an hour after the project
day, a holiday of the project) earns no project day. Every expected value is computed by hand in its
docstring.

Calendars (tests/xerkit.py): C8 = Monday to Friday 08:00-12:00 and 13:00-17:00, 8 h a day, off on Friday
2026-04-03; C10 = Monday to Friday 08:00-18:00, 10 h a day; C7D = every day 08:00-16:00, 8 h a day. The
project calendar is C8 unless said. Week 1 is Monday 2026-03-02 to Friday 03-06, week 2 03-09 to 03-13,
week 3 03-16 to 03-20. An instant reached by a move reads as the end of the earlier working period (Friday
17:00, not Monday 08:00), except the late date of an activity not started, which is a start (Monday 08:00).
An activity complete in the update counts as PC = 1. A finish is given only while PD - ES is above zero.
"""

from __future__ import annotations

import dataclasses
import math
from datetime import date
from functools import cache
from random import Random

import pandas as pd
import pytest
from xerkit import CALENDAR_IDS, FM, SM, clndr_data, snap

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.earned_schedule_min_max import earned_schedule_min_max
from xerscope.xer import Snapshot
from xerscope.xer.calendar import WorkCalendar

T = pd.Timestamp

MONDAY = "2026-03-02 08:00"  # the status date of every baseline file, and the plan start of most tests
COLUMNS = [
    "bl_start",
    "bl_duration_d",
    "pct_complete",
    "earned_date",
    "es_wd",
    "bl_total_float_d",
    "late_earned_date",
    "late_es_wd",
]
EXCEL_EPOCH = date(1899, 12, 30)
MONDAY_TO_FRIDAY = range(2, 7)  # P6 numbers the days from 1 = Sunday
C8_PERIODS = [("08:00", "12:00"), ("13:00", "17:00")]


def days(value: float):
    """``value`` working days of the project calendar, to a millionth of a day."""
    return pytest.approx(value, abs=1e-6)


def calendar_row(clndr_id: str, name: str, weekdays, periods=C8_PERIODS, days_off: tuple[str, ...] = ()) -> dict:
    """A CALENDAR row of 8 h a day working ``periods`` on ``weekdays``, off on the dates ``days_off``."""
    serials = tuple((date.fromisoformat(day) - EXCEL_EPOCH).days for day in days_off)
    return {
        "clndr_id": clndr_id,
        "clndr_name": name,
        "day_hr_cnt": "8",
        "week_hr_cnt": str(8 * len(weekdays)),
        "clndr_data": clndr_data(weekdays, periods, serials),
    }


# Monday, Tuesday, Thursday and Friday: the crew is stood down every Wednesday.
WEATHER = calendar_row("33", "No work on Wednesday", (2, 3, 5, 6))
# C8's hours, closed from Thursday 2026-12-24 to Friday 2027-01-01.
SHUTDOWN_DAYS = ("2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01")
SHUTDOWN = calendar_row("44", "Christmas shutdown", MONDAY_TO_FRIDAY, days_off=SHUTDOWN_DAYS)
# C8's hours every weekday of the year: Friday 2026-04-03, a holiday of C8, is worked.
NO_HOLIDAY = calendar_row("66", "Monday to Friday, no holiday", MONDAY_TO_FRIDAY)
EVERY_WEEKDAY_33 = calendar_row("33", "Monday to Friday", MONDAY_TO_FRIDAY)  # the id of WEATHER, another week


def planned(code: str, start: str, finish: str, duration_hr: object = 40, float_hr: object = 0, **fields) -> dict:
    """An activity not started, planned from ``start`` to ``finish``: ``duration_hr`` working hours of its
    calendar, total float ``float_hr`` ("" = blank). Its % complete is the physical one."""
    return {
        "task_code": code,
        "complete_pct_type": "CP_Phys",
        "target_start_date": start,
        "target_end_date": finish,
        "early_start_date": start,
        "early_end_date": finish,
        "target_drtn_hr_cnt": str(duration_hr),
        "remain_drtn_hr_cnt": str(duration_hr),
        "total_float_hr_cnt": str(float_hr),
        **fields,
    }


def progressed(task: dict, percent: float) -> dict:
    """``task`` in the update at ``percent`` physical % complete: not started at 0, complete at 100 (P6 then
    writes no total float)."""
    if percent == 0:
        return task
    progress = {
        "status_code": "TK_Active",
        "phys_complete_pct": str(percent),
        "act_start_date": task["target_start_date"],
    }
    if percent == 100:
        progress |= {"status_code": "TK_Complete", "act_end_date": task["target_end_date"], "total_float_hr_cnt": ""}
    return {**task, **progress}


FILES: dict[str, Snapshot] = {}


def file_of(tasks: list[dict], status_date: str, **content) -> Snapshot:
    """The file holding ``tasks`` on ``status_date``; ``content``: what it holds besides (``calendars``,
    ``project``). Built once for the same content: a snapshot is read-only, and many tests share a file."""
    described = repr((tasks, status_date, sorted(content.items())))
    if described not in FILES:
        FILES[described] = snap(tasks, data_date=status_date, **content)
    return FILES[described]


def baseline_of(tasks: list[dict], **content) -> Baseline:
    """The baseline file planning ``tasks``, its status date Monday 03-02 08:00."""
    return Baseline.from_snapshot(file_of(tasks, MONDAY, **content))


def update_and_baseline(
    tasks: list[dict], percents: dict[str, float], status_date: str, **content
) -> tuple[Snapshot, Baseline]:
    """The update holding ``tasks`` at ``percents`` on ``status_date``, and the baseline they were planned in.
    ``content``: what both files hold besides (``calendars``; ``project``, which names the project calendar)."""
    in_update = [progressed(task, percents.get(task["task_code"], 0)) for task in tasks]
    return file_of(in_update, status_date, **content), baseline_of(tasks, **content)


def measured(tasks: list[dict], percents: dict[str, float], status_date: str, **content):
    """The activity table and the result of ``update_and_baseline``."""
    update, baseline = update_and_baseline(tasks, percents, status_date, **content)
    result = earned_schedule_min_max(update, baseline)
    return result.activities, result


def project_on(calendar: str) -> dict:
    """What a file holds besides its tasks for ``calendar`` to be its project calendar: nothing for C8, the
    one xerkit gives every file."""
    return {} if calendar == "C8" else {"project": {"clndr_id": calendar}}


def measured_on(project_calendar: str, tasks: list[dict], percents: dict[str, float], status_date: str, **content):
    """The activity table and the result of the update holding ``tasks`` at ``percents`` on ``status_date``,
    its project calendar ``project_calendar``, against the baseline that planned them in a project on C8:
    the project calendar read is the update's. ``content``: what both files hold besides (``calendars``)."""
    in_update = [progressed(task, percents.get(task["task_code"], 0)) for task in tasks]
    update = file_of(in_update, status_date, **content, **project_on(project_calendar))
    result = earned_schedule_min_max(update, baseline_of(tasks, **content))
    return result.activities, result


@cache
def calendar_named(name: str) -> WorkCalendar:
    """The calendar xerkit calls ``name`` (C8, C10, C7D), as every file built here holds it."""
    return file_of([planned("ANY", *WEEK_1)], MONDAY).calendar(CALENDAR_IDS[name])


WEEK_1 = ("2026-03-02 08:00", "2026-03-06 17:00")
WEEK_2 = ("2026-03-09 08:00", "2026-03-13 17:00")
WEEK_3 = ("2026-03-16 08:00", "2026-03-20 17:00")
A = planned("A", *WEEK_1)
B = planned("B", *WEEK_2)
C = planned("C", *WEEK_3)
END_OF_WEEK_2 = "2026-03-13 17:00"
# Both 40 working hours of C8 late-dated after Monday 03-02 08:00: Y once at 50 %, X not started.
STARTED_WITH_FLOAT = planned("Y", *WEEK_1, float_hr=20)
NOT_STARTED_WITH_FLOAT = planned("X", *WEEK_1, float_hr=40)


# ---------------------------------------------------------------------------------------------------------
# Figure 1 of the article
# ---------------------------------------------------------------------------------------------------------

FIGURE_1_DURATIONS_D = (3, 3, 5, 2, 2)
FIGURE_1_SLACKS_D = (0, 2, 0, 1, 0)
FIGURE_1_PERCENTS = {"F1": 100, "F2": 100, "F3": 40, "F4": 100, "F5": 0}


def figure_1(dates: list[tuple[str, str]], calendar: str) -> list[dict]:
    """The five activities of Figure 1 on ``calendar`` (8 h a day), planned on ``dates`` (start, finish)."""
    return [
        planned(f"F{i + 1}", *dates[i], 8 * FIGURE_1_DURATIONS_D[i], 8 * FIGURE_1_SLACKS_D[i], clndr_id=calendar)
        for i in range(5)
    ]


@pytest.mark.oracle("standard")
def test_figure_1_of_the_article_on_a_seven_day_calendar():
    """Figure 1: PD = 10 days, AT = 6. SD = 0, 3, 3, 5, 8; d = 3, 3, 5, 2, 2; s = 0, 2, 0, 1, 0;
    PC = 1.00, 1.00, 0.40, 1.00, 0.00. ES_i = 3, 6, 5 (3 + 0.4 x 5), 7, 8. ESmin = MIN(5 + 0, 8 + 0) = 5 by
    activity 3; ESmax = MAX(3, 6, 5, 7) = 7 by activity 4. EAC(t) = 6 + 10 - 5 = 11 and 6 + 10 - 7 = 9 days.

    On C7D every day is day n: day 0 starts Monday 03-02 08:00, day n ends at 16:00 n - 1 days later.
    F1 Mon 03-02 to Wed 03-04, F2 Thu 03-05 to Sat 03-07, F3 Thu 03-05 to Mon 03-09, F4 Sat 03-07 to Sun
    03-08, F5 Tue 03-10 to Wed 03-11 (end of day 10). Status date: Saturday 03-07 16:00, end of day 6.
    Earned dates: F1 Wed 03-04 16:00, F2 Sat 03-07 16:00, F3 Thu 08:00 + 16 h = Fri 03-06 16:00, F4 Sun
    03-08 16:00, F5 its start, Tue 03-10 08:00. Late values (ES_i + s_i): 3, 8, 5, 8, 8.
    Day 11 ends Thursday 03-12 16:00, day 9 Tuesday 03-10 16:00."""
    dates = [
        ("2026-03-02 08:00", "2026-03-04 16:00"),
        ("2026-03-05 08:00", "2026-03-07 16:00"),
        ("2026-03-05 08:00", "2026-03-09 16:00"),
        ("2026-03-07 08:00", "2026-03-08 16:00"),
        ("2026-03-10 08:00", "2026-03-11 16:00"),
    ]
    update, baseline = update_and_baseline(
        figure_1(dates, "C7D"), FIGURE_1_PERCENTS, "2026-03-07 16:00", project={"clndr_id": "C7D"}
    )
    result = earned_schedule_min_max(update, baseline)
    activities = result.activities
    assert activities["es_wd"].to_dict() == days({"F1": 3, "F2": 6, "F3": 5, "F4": 7, "F5": 8})
    assert activities["late_es_wd"].to_dict() == days({"F1": 3, "F2": 8, "F3": 5, "F4": 8, "F5": 8})
    assert activities["earned_date"].to_dict() == {
        "F1": T("2026-03-04 16:00"),
        "F2": T("2026-03-07 16:00"),
        "F3": T("2026-03-06 16:00"),
        "F4": T("2026-03-08 16:00"),
        "F5": T("2026-03-10 08:00"),
    }
    assert (result.plan_start, result.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-11 16:00"))
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(10), days(6))
    assert (result.es_min_wd, result.es_min_task_code) == (days(5), "F3")
    assert (result.es_max_wd, result.es_max_task_code) == (days(7), "F4")
    assert result.finish_at_es_min == T("2026-03-12 16:00")
    assert result.finish_at_es_max == T("2026-03-10 16:00")
    seven_days = calendar_named("C7D")
    assert seven_days.working_days(result.plan_start, result.finish_at_es_min) == 11
    assert seven_days.working_days(result.plan_start, result.finish_at_es_max) == 9
    assert result.note == ""


@pytest.mark.oracle("standard")
def test_figure_1_of_the_article_on_a_five_day_calendar_with_a_weekend_inside():
    """Figure 1 again on C8: the same day counts, later dates. Working day n ends at 17:00: days 1 to 5 are
    Mon 03-02 to Fri 03-06, days 6 to 10 Mon 03-09 to Fri 03-13, day 11 Mon 03-16.
    F1 days 1-3 (Mon 03-02 to Wed 03-04), F2 days 4-6 (Thu 03-05 to Mon 03-09, over the weekend), F3 days
    4-8 (Thu 03-05 to Wed 03-11), F4 days 6-7 (Mon 03-09 to Tue 03-10), F5 days 9-10 (Thu 03-12 to Fri
    03-13). Status date: Monday 03-09 17:00, end of day 6.
    Earned dates: F1 Wed 03-04 17:00 (3), F2 Mon 03-09 17:00 (6), F3 Thu 08:00 + 16 h = Fri 03-06 17:00 (5,
    the end of Friday, not Monday 08:00), F4 Tue 03-10 17:00 (7), F5 its start Thu 03-12 08:00 (8).
    ESmin = 5 by F3, ESmax = 7 by F4. Day 11 ends Monday 03-16 17:00, day 9 Thursday 03-12 17:00."""
    dates = [
        ("2026-03-02 08:00", "2026-03-04 17:00"),
        ("2026-03-05 08:00", "2026-03-09 17:00"),
        ("2026-03-05 08:00", "2026-03-11 17:00"),
        ("2026-03-09 08:00", "2026-03-10 17:00"),
        ("2026-03-12 08:00", "2026-03-13 17:00"),
    ]
    update, baseline = update_and_baseline(figure_1(dates, "C8"), FIGURE_1_PERCENTS, "2026-03-09 17:00")
    result = earned_schedule_min_max(update, baseline)
    activities = result.activities
    assert activities["es_wd"].to_dict() == days({"F1": 3, "F2": 6, "F3": 5, "F4": 7, "F5": 8})
    assert activities["late_es_wd"].to_dict() == days({"F1": 3, "F2": 8, "F3": 5, "F4": 8, "F5": 8})
    assert activities["earned_date"].to_dict() == {
        "F1": T("2026-03-04 17:00"),
        "F2": T("2026-03-09 17:00"),
        "F3": T("2026-03-06 17:00"),
        "F4": T("2026-03-10 17:00"),
        "F5": T("2026-03-12 08:00"),
    }
    assert (result.plan_start, result.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-13 17:00"))
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(10), days(6))
    assert (result.es_min_wd, result.es_min_task_code) == (days(5), "F3")
    assert (result.es_max_wd, result.es_max_task_code) == (days(7), "F4")
    assert result.finish_at_es_min == T("2026-03-16 17:00")
    assert result.finish_at_es_max == T("2026-03-12 17:00")
    five_days = calendar_named("C8")
    assert five_days.working_days(result.plan_start, result.finish_at_es_min) == 11
    assert five_days.working_days(result.plan_start, result.finish_at_es_max) == 9


# ---------------------------------------------------------------------------------------------------------
# Equation (3): ES_i = SD_i + PC_i x d_i
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("percent", "earned_date", "es_wd"),
    [
        (0, "2026-03-09 08:00", 5.0),
        (25, "2026-03-10 10:00", 6.25),
        (50, "2026-03-11 12:00", 7.5),
        (100, "2026-03-13 17:00", 10.0),
    ],
)
def test_equation_3_the_planned_start_plus_the_share_of_the_planned_duration_done(percent, earned_date, es_wd):
    """A fills week 1, B (40 h = 5 days) starts on day 5, Monday 03-09 08:00. ES_B = 5 + PC x 5:
    - 0 %: 5, B's own start, Monday 03-09 08:00 (no move);
    - 25 %: 6.25, 10 h in: Monday 8 h, Tuesday 2 h -> Tuesday 03-10 10:00;
    - 50 %: 7.5, 20 h in: Wednesday 03-11 12:00, the end of the morning, not 13:00;
    - 100 %: 10, 40 h in: Friday 03-13 17:00, not Monday 03-16 08:00."""
    activities, _ = measured([A, B], {"A": 100, "B": percent}, END_OF_WEEK_2)
    assert activities.loc["B", "earned_date"] == T(earned_date)
    assert activities.loc["B", "es_wd"] == days(es_wd)
    assert activities.loc["B", "pct_complete"] == percent


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("percent", "earned_date", "es_wd"),
    [(50, "2026-03-09 15:00", 5.75), (75, "2026-03-10 09:00", 6.125)],
)
def test_equation_3_with_a_duration_that_is_not_whole_days(percent, earned_date, es_wd):
    """X is planned 12 h (1.5 days) from Monday 03-09 08:00 to Tuesday 03-10 12:00, after A's week 1.
    50 %: 6 h in, Monday 08:00-12:00 then 13:00-15:00 -> Monday 15:00; ES = 5 + 6 / 8 = 5.75.
    75 %: 9 h in, Monday's 8 h and Tuesday's first -> Tuesday 09:00; ES = 5 + 9 / 8 = 6.125."""
    half_days = planned("X", "2026-03-09 08:00", "2026-03-10 12:00", duration_hr=12)
    activities, _ = measured([A, half_days], {"A": 100, "X": percent}, END_OF_WEEK_2)
    assert activities.loc["X", "bl_duration_d"] == 1.5
    assert activities.loc["X", "earned_date"] == T(earned_date)
    assert activities.loc["X", "es_wd"] == days(es_wd)


@pytest.mark.oracle("standard")
def test_equation_3_reads_the_start_the_duration_and_the_float_in_the_baseline_and_the_percentage_in_the_update():
    """Baseline: B, 40 h in week 2, float 16 h. In the update B was replanned: 80 h over weeks 3 and 4,
    float 0, and half of those 80 h are left: 50 % by duration.
    SD and d are the baseline's: ES_B = 5 + 0.5 x 5 = 7.5, Wednesday 03-11 12:00 (the update's own plan
    would give Friday 03-20 17:00). s is the baseline's: 7.5 + 2 = 9.5, 16 h after Wednesday 12:00 ->
    Friday 03-13 12:00."""
    baseline = baseline_of([A, planned("B", *WEEK_2, float_hr=16)])
    replanned = planned("B", "2026-03-16 08:00", "2026-03-27 17:00", duration_hr=80, float_hr=0)
    replanned |= {
        "complete_pct_type": "CP_Drtn",
        "status_code": "TK_Active",
        "act_start_date": "2026-03-16 08:00",
        "remain_drtn_hr_cnt": "40",
    }
    update = file_of([progressed(A, 100), replanned], "2026-03-20 17:00")
    row = earned_schedule_min_max(update, baseline).activities.loc["B"]
    assert row["bl_start"] == T("2026-03-09 08:00")
    assert (row["bl_duration_d"], row["pct_complete"], row["bl_total_float_d"]) == (5, 50, 2)
    assert (row["earned_date"], row["es_wd"]) == (T("2026-03-11 12:00"), days(7.5))
    assert (row["late_earned_date"], row["late_es_wd"]) == (T("2026-03-13 12:00"), days(9.5))


# ---------------------------------------------------------------------------------------------------------
# Equation (4): ESmin = MIN(ES_i + s_i : PC_i in [0, 1))
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_equation_4_adds_the_baseline_slack_and_equation_5_does_not():
    """A done, B (week 2, slack 16 h = 2 days) at 25 %: ES_B = 6.25, Tuesday 03-10 10:00.
    ESmin = ES_B + s_B = 8.25: 16 h after Tuesday 10:00 is Thursday 03-12 10:00. ESmax = MAX(ES_A = 5,
    ES_B = 6.25) = 6.25, the slack left out. Here ESmin is above ESmax: B is the only unfinished activity
    and it has slack."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=16)], {"A": 100, "B": 25}, END_OF_WEEK_2)
    assert activities.loc["B", "late_earned_date"] == T("2026-03-12 10:00")
    assert activities.loc["B", "late_es_wd"] == days(8.25)
    assert (result.es_min_wd, result.es_min_task_code) == (days(8.25), "B")
    assert (result.es_max_wd, result.es_max_task_code) == (days(6.25), "B")


@pytest.mark.oracle("standard")
def test_equation_4_leaves_out_a_complete_activity_whose_value_is_the_lowest():
    """A done: ES_A + s_A = 5 + 0 = 5. B at 50 %: 7.5 + 0. PC_A = 1 is outside [0, 1): ESmin = 7.5 by B, not 5."""
    activities, result = measured([A, B], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["A", "late_es_wd"] == days(5)
    assert (result.es_min_wd, result.es_min_task_code) == (days(7.5), "B")


@pytest.mark.oracle("standard")
def test_equation_4_takes_an_activity_that_is_not_started():
    """A done, B (week 2) at 50 %: 7.5. N (week 2, slack 8 h) not started: PC = 0 is inside [0, 1), ES_N = 5,
    ES_N + s_N = 6: its late start, Tuesday 03-10 08:00 (a start: not Monday 17:00). ESmin = 6 by N."""
    late_starter = planned("N", *WEEK_2, float_hr=8)
    activities, result = measured([A, B, late_starter], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["N", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["N", "late_earned_date"] == T("2026-03-10 08:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(6), "N")


@pytest.mark.oracle("standard")
def test_a_negative_baseline_float_moves_the_late_date_of_a_started_activity_earlier():
    """A done, B (week 2, total float -16 h) at 50 %: ES_B = 7.5, Wednesday 03-11 12:00. 16 h earlier:
    Wednesday morning 4 h, Tuesday 8 h, Monday afternoon 4 h -> Monday 13:00, which reads as the end of the
    morning, Monday 03-09 12:00. Late value 7.5 - 2 = 5.5 = ESmin; ESmax stays 7.5."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=-16)], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["B", "bl_total_float_d"] == -2
    assert activities.loc["B", "late_earned_date"] == T("2026-03-09 12:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(5.5), "B")
    assert result.es_max_wd == days(7.5)


@pytest.mark.oracle("standard")
def test_a_negative_baseline_float_moves_the_late_start_of_an_activity_not_started_earlier():
    """A done, B (week 2, total float -16 h) not started: ES_B = 5, Monday 03-09 08:00. 16 h earlier is the
    start of Thursday 03-05 (a start: 08:00, not Wednesday 17:00). Late value 5 - 2 = 3 = ESmin."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=-16)], {"A": 100}, END_OF_WEEK_2)
    assert activities.loc["B", "late_earned_date"] == T("2026-03-05 08:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(3), "B")


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_float_has_no_late_value_and_cannot_set_es_min():
    """A done. B (week 2, baseline float blank) at 50 %: ES_B = 7.5, no late date. C (week 3) not started:
    10 + 0 = 10. ESmin = 10 by C, though B is less advanced; ESmax = 7.5 by B, which needs no float."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=""), C], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert pd.isna(activities.loc["B", "bl_total_float_d"])
    assert pd.isna(activities.loc["B", "late_earned_date"])
    assert math.isnan(activities.loc["B", "late_es_wd"])
    assert activities.loc["B", "es_wd"] == days(7.5)
    assert (result.es_min_wd, result.es_min_task_code) == (days(10), "C")
    assert (result.es_max_wd, result.es_max_task_code) == (days(7.5), "B")


@pytest.mark.oracle("standard")
def test_without_any_baseline_float_on_the_unfinished_activities_there_is_no_es_min():
    """A done, B (baseline float blank) at 50 %: no unfinished activity has a late value. ESmin is not
    given; ESmax = 7.5 by B, and its finish 2.5 days after Friday 03-13 17:00: Wednesday 03-18 12:00."""
    _, result = measured([A, planned("B", *WEEK_2, float_hr="")], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert (result.es_min_wd, result.es_min_task_code, result.finish_at_es_min) == (None, "", None)
    assert (result.es_max_wd, result.es_max_task_code) == (days(7.5), "B")
    assert result.finish_at_es_max == T("2026-03-18 12:00")
    assert result.note == ""


# ---------------------------------------------------------------------------------------------------------
# Equation (5): ESmax = MAX(ES_i : PC_i in (0, 1])
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_equation_5_leaves_out_an_activity_not_started_whose_value_is_the_highest():
    """A at 50 %: ES_A = 2.5. C (week 3) not started: ES_C = 10, but PC_C = 0 is outside (0, 1].
    ESmax = 2.5 by A."""
    activities, result = measured([A, C], {"A": 50}, END_OF_WEEK_2)
    assert activities.loc["C", "es_wd"] == days(10)
    assert (result.es_max_wd, result.es_max_task_code) == (days(2.5), "A")


@pytest.mark.oracle("standard")
def test_equation_5_takes_a_complete_activity():
    """A done: ES_A = 5, PC_A = 1 is inside (0, 1]. B not started. ESmax = 5 by A; ESmin = 5 + 0 by B."""
    _, result = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert (result.es_max_wd, result.es_max_task_code) == (days(5), "A")
    assert (result.es_min_wd, result.es_min_task_code) == (days(5), "B")


# ---------------------------------------------------------------------------------------------------------
# The boundary rule
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_a_late_date_on_a_weekend_boundary_is_friday_evening_once_started_and_monday_morning_before():
    """Both planned Monday 03-02 08:00, 40 h, on C8, and both 40 working hours late-dated:
    - Y at 50 % with 20 h of float: earned Wednesday 03-04 12:00, late 20 h later, the end of Friday 03-06;
    - X not started with 40 h of float: its late start, 40 h after Monday 08:00: Monday 03-09 08:00.
    The project calendar, C8 too, works no time between the two: both are 5 project days."""
    activities, _ = measured([STARTED_WITH_FLOAT, NOT_STARTED_WITH_FLOAT], {"Y": 50}, "2026-03-04 12:00")
    assert activities.loc["Y", "late_earned_date"] == T("2026-03-06 17:00")
    assert activities.loc["X", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities.loc[["X", "Y"], "late_es_wd"].tolist() == days([5, 5])


@pytest.mark.oracle("standard")
def test_without_progress_and_without_float_the_earned_and_late_dates_are_the_baseline_start():
    """B not started, float 0: nothing moves. Both dates are B's baseline start, Monday 03-09 08:00, 5 days
    after the plan start (not Friday 03-06 17:00, the end of the period before)."""
    activities, _ = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert activities.loc["B", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["B", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["B", ["es_wd", "late_es_wd"]].tolist() == days([5, 5])


@pytest.mark.oracle("standard")
def test_a_complete_activity_without_float_has_its_late_date_on_its_earned_date():
    """A done, float 0 in the baseline: earned Friday 03-06 17:00, and the late date is the same instant."""
    activities, _ = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert activities.loc["A", "earned_date"] == T("2026-03-06 17:00")
    assert activities.loc["A", "late_earned_date"] == T("2026-03-06 17:00")


# ---------------------------------------------------------------------------------------------------------
# Two calendars: the activity's own for its dates, the project's for the days counted
# ---------------------------------------------------------------------------------------------------------

WEATHER_TASK = ("2026-03-02 08:00", "2026-03-09 17:00")  # 40 h on the calendar off on Wednesday
WEATHER_CREW = [
    planned("W40", *WEATHER_TASK, clndr_id="33"),
    planned("W50", *WEATHER_TASK, clndr_id="33"),
    planned("W60", *WEATHER_TASK, clndr_id="33"),
    planned("X20", *WEATHER_TASK, float_hr=8, clndr_id="33"),
    planned("X0", *WEATHER_TASK, float_hr=16, clndr_id="33"),
    planned("E", *WEEK_1),
]
WEATHER_PERCENTS = {"W40": 40, "W50": 50, "W60": 60, "X20": 20, "E": 60}


def weather_week():
    """The table and the result of ``WEATHER_CREW`` on Thursday 03-05 17:00, in a project on C8."""
    return measured(WEATHER_CREW, WEATHER_PERCENTS, "2026-03-05 17:00", calendars=[WEATHER])


@pytest.mark.oracle("standard")
def test_an_activity_on_a_weather_calendar_is_placed_by_its_calendar_and_counted_in_project_days():
    """W40, W50 and W60 on a calendar off every Wednesday, in a project on C8: 40 h from Monday 03-02 08:00
    are Monday, Tuesday, Thursday, Friday and Monday 03-09 (17:00), 5 days of their calendar. The earned
    date is where that calendar puts it; the days are the project's, and C8 works on Wednesday:
    - W40 at 40 %: 16 h in, Tuesday 03-03 17:00: 2 project days (0.4 x 5 = 2 of its own);
    - W50 at 50 %: 20 h in, Thursday 03-05 12:00: Monday, Tuesday, Wednesday and a morning = 3.5 (2.5 of
      its own): the Wednesday the crew is stood down is a project day once crossed;
    - W60 at 60 %: 24 h in, Thursday 03-05 17:00 (Wednesday 17:00 had it been on C8): 4 (3 of its own).
    PD, to Monday 03-09 17:00, is 6 project days. Status date Thursday 03-05 17:00: AT = 4.
    ESmax = 4 by W60: finish 6 - 4 = 2 project days later, Friday and Monday 03-09 17:00, the plan finish
    (at 60 % on Thursday evening W60 is on its plan). ESmin = 2 by W40 (X20's late value is 2 too, W40 is
    the first Activity ID): finish 4 project days later, Friday, Monday, Tuesday, Wednesday 03-11 17:00, a
    day that crew does not work."""
    activities, result = weather_week()
    assert activities.loc[["W40", "W50", "W60"], "bl_duration_d"].tolist() == [5, 5, 5]
    assert activities["earned_date"][["W40", "W50", "W60"]].to_dict() == {
        "W40": T("2026-03-03 17:00"),
        "W50": T("2026-03-05 12:00"),
        "W60": T("2026-03-05 17:00"),
    }
    assert activities.loc[["W40", "W50", "W60"], "es_wd"].tolist() == days([2, 3.5, 4])
    assert activities.loc[["W40", "W50", "W60"], "late_es_wd"].tolist() == days([2, 3.5, 4])
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(6), days(4))
    assert (result.es_max_wd, result.es_max_task_code) == (days(4), "W60")
    assert (result.es_min_wd, result.es_min_task_code) == (days(2), "W40")
    assert result.finish_at_es_max == T("2026-03-09 17:00")
    assert result.finish_at_es_min == T("2026-03-11 17:00")


@pytest.mark.oracle("standard")
def test_two_activities_with_the_same_start_duration_and_percentage_on_two_calendars_earn_different_dates():
    """E on C8 and W60 on the calendar off on Wednesday, both 40 h from Monday 03-02 08:00, both at 60 %
    (24 h). E: Monday to Wednesday -> Wednesday 03-04 17:00. W60: Monday, Tuesday, Thursday -> Thursday
    03-05 17:00. In days of the project calendar, C8: ES_E = 3, ES_W60 = 4 (Wednesday counts)."""
    activities, _ = weather_week()
    assert activities.loc["E", "earned_date"] == T("2026-03-04 17:00")
    assert activities.loc["W60", "earned_date"] == T("2026-03-05 17:00")
    assert activities.loc[["E", "W60"], "es_wd"].tolist() == days([3, 4])
    assert activities.loc[["E", "W60"], ["bl_start", "bl_duration_d", "pct_complete"]].nunique().tolist() == [1, 1, 1]


@pytest.mark.oracle("standard")
def test_on_a_weather_calendar_the_late_start_after_the_day_off_is_a_project_day_after_the_late_date_before_it():
    """X20 and X0 on the calendar off on Wednesday, both 40 h from Monday 03-02 08:00, both late-dated 16
    working hours of that calendar after Monday 08:00:
    - X20 at 20 % (8 h in, Monday 17:00, 1 project day) with 8 h of float: late date Tuesday 03-03 17:00,
      an end: 2 project days;
    - X0 not started with 16 h of float: late start Thursday 03-05 08:00, a start, after the Wednesday the
      project calendar works: 3 project days."""
    activities, _ = weather_week()
    assert activities.loc["X20", "late_earned_date"] == T("2026-03-03 17:00")
    assert activities.loc["X0", "late_earned_date"] == T("2026-03-05 08:00")
    assert activities.loc[["X20", "X0"], "late_es_wd"].tolist() == days([2, 3])
    assert activities.loc[["X20", "X0"], "es_wd"].tolist() == days([1, 0])


@pytest.mark.oracle("standard")
def test_the_earned_date_skips_a_holiday_of_the_activity_calendar():
    """H on C8, the project calendar too, 40 h from Wednesday 04-01 08:00; Friday 04-03 is a holiday of C8:
    Wednesday, Thursday, Monday 04-06, Tuesday, Wednesday 04-08 (17:00). At 60 %: 24 h in, Wednesday,
    Thursday, Monday -> Monday 04-06 17:00 (Friday 04-03 17:00 without the holiday). ES = 3 days. Status
    date Monday 04-06 17:00: AT = 3, PD = 5, finishes 2 days later: Wednesday 04-08 17:00."""
    over_the_holiday = planned("H", "2026-04-01 08:00", "2026-04-08 17:00")
    activities, result = measured([over_the_holiday], {"H": 60}, "2026-04-06 17:00")
    assert activities.loc["H", "earned_date"] == T("2026-04-06 17:00")
    assert activities.loc["H", "es_wd"] == days(3)
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(5), days(3))
    assert result.finish_at_es_min == T("2026-04-08 17:00")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("status_date", "actual_time_wd", "finish_at_es_min", "finish_at_es_max"),
    [
        ("2026-04-03 17:00", 2, "2026-04-07 17:00", "2026-04-06 17:00"),
        ("2026-04-01 17:00", 1, "2026-04-06 17:00", "2026-04-02 17:00"),
    ],
)
def test_a_holiday_of_the_project_calendar_is_no_project_day_even_for_a_crew_that_works_it(
    status_date, actual_time_wd, finish_at_es_min, finish_at_es_max
):
    """N40, N60 and N80 on a calendar without holiday, in a project on C8, off on Friday 04-03: 40 h from
    Wednesday 04-01 08:00 are Wednesday, Thursday, Friday, Monday 04-06 and Tuesday 04-07 (17:00). PD
    counts no Friday: Wednesday, Thursday, Monday, Tuesday = 4 project days, for 5 days of their calendar.
    - N40 at 40 %: 16 h in, Thursday 04-02 17:00: ES = 2;
    - N60 at 60 %: 24 h in, Friday 04-03 17:00, a day the project calendar is off: the working time elapsed
      before it, ES = 2 still. The day worked on the holiday does not show;
    - N80 at 80 %: 32 h in, Monday 04-06 17:00: ES = 3.
    ESmin = 2 by N40 (N60 has the same value, N40 is the first Activity ID), ESmax = 3 by N80.
    Status date Friday 04-03 17:00, the holiday: AT = 2, as on Thursday evening. Finishes: 4 - 2 = 2 project
    days later, Monday, Tuesday 04-07 17:00; 4 - 3 = 1 later, Monday 04-06 17:00.
    Status date Wednesday 04-01 17:00: AT = 1. Finishes: 2 project days later, over the holiday and the
    weekend: Thursday, Monday 04-06 17:00; 1 later: Thursday 04-02 17:00, the end of the last day before the
    holiday, not Monday 04-06 08:00."""
    tasks = [planned(code, "2026-04-01 08:00", "2026-04-07 17:00", clndr_id="66") for code in ("N40", "N60", "N80")]
    activities, result = measured(tasks, {"N40": 40, "N60": 60, "N80": 80}, status_date, calendars=[NO_HOLIDAY])
    assert activities["earned_date"].to_dict() == {
        "N40": T("2026-04-02 17:00"),
        "N60": T("2026-04-03 17:00"),
        "N80": T("2026-04-06 17:00"),
    }
    assert activities["es_wd"].to_dict() == days({"N40": 2, "N60": 2, "N80": 3})
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(4), days(actual_time_wd))
    assert (result.es_min_wd, result.es_min_task_code) == (days(2), "N40")
    assert (result.es_max_wd, result.es_max_task_code) == (days(3), "N80")
    assert result.finish_at_es_min == T(finish_at_es_min)
    assert result.finish_at_es_max == T(finish_at_es_max)


THROUGH_CHRISTMAS = ("2026-12-21 08:00", "2027-01-01 17:00")  # 80 h on C8
CHRISTMAS_CREWS = [
    planned("X", "2026-12-21 08:00", "2027-01-12 17:00", duration_hr=80, clndr_id="44"),
    planned("Y30", *THROUGH_CHRISTMAS, duration_hr=80),
    planned("Y50", *THROUGH_CHRISTMAS, duration_hr=80),
    planned("Y100", *THROUGH_CHRISTMAS, duration_hr=80),
]
CHRISTMAS_PERCENTS = {"X": 50, "Y30": 30, "Y50": 50, "Y100": 100}


@pytest.mark.oracle("standard")
def test_a_christmas_shutdown_of_the_activity_calendar_moves_the_earned_date_and_counts_as_project_days():
    """X on a calendar closed from Thursday 2026-12-24 to Friday 2027-01-01, in a project on C8, which is
    not: 80 h from Monday 12-21 08:00 are 12-21 to 12-23 (24 h), 01-04 to 01-08 (40 h), 01-11 and 01-12
    (16 h) -> Tuesday 2027-01-12 17:00, 10 days of its calendar. At 50 %: 40 h in, the three days before
    the shutdown and Monday 01-04, Tuesday 01-05 -> Tuesday 2027-01-05 17:00.
    Y30, Y50 and Y100 on C8 work through: 80 h from Monday 12-21 08:00 to Friday 2027-01-01 17:00. At 30 %:
    24 h in, Wednesday 12-23 17:00; at 50 %: Friday 12-25 17:00; done: Friday 01-01 17:00.
    On the project calendar, C8: ES_Y30 = 3, ES_Y50 = 5, ES_Y100 = 10; ES_X = 12-21 to 12-25 (5), 12-28 to
    01-01 (5), 01-04 and 01-05 (2) = 12 (0.5 x 10 = 5 of X's own days). PD, to Tuesday 01-12 17:00: 12 +
    01-06 to 01-08 (3) + 01-11, 01-12 (2) = 17. Status date Tuesday 01-05 17:00: AT = 12.
    ESmax = 12 by X: finish 5 project days later, Tuesday 01-12 17:00, the plan finish (X is on its plan).
    ESmin = 3 by Y30: finish 14 days later, 01-06 to 01-08 (3), 01-11 to 01-15 (8), 01-18 to 01-22 (13),
    Monday 2027-01-25 17:00."""
    activities, result = measured(CHRISTMAS_CREWS, CHRISTMAS_PERCENTS, "2027-01-05 17:00", calendars=[SHUTDOWN])
    assert activities["bl_duration_d"].to_dict() == {"X": 10, "Y30": 10, "Y50": 10, "Y100": 10}
    assert activities["earned_date"].to_dict() == {
        "X": T("2027-01-05 17:00"),
        "Y30": T("2026-12-23 17:00"),
        "Y50": T("2026-12-25 17:00"),
        "Y100": T("2027-01-01 17:00"),
    }
    assert activities["es_wd"].to_dict() == days({"X": 12, "Y30": 3, "Y50": 5, "Y100": 10})
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(17), days(12))
    assert (result.es_min_wd, result.es_min_task_code) == (days(3), "Y30")
    assert (result.es_max_wd, result.es_max_task_code) == (days(12), "X")
    assert result.finish_at_es_min == T("2027-01-25 17:00")
    assert result.finish_at_es_max == T("2027-01-12 17:00")


@pytest.mark.oracle("standard")
def test_on_a_project_calendar_closed_for_christmas_the_work_done_during_the_shutdown_reads_as_its_eve():
    """The same activities at the same percentages, the same earned dates; the project calendar of the
    update is now the one closed from Thursday 12-24 to Friday 01-01.
    X: Tuesday 2027-01-05 17:00, 3 days before the shutdown and 2 after: ES_X = 5.
    Y30: Wednesday 12-23 17:00, the eve of the shutdown: 3. Y50: Friday 12-25 17:00, inside the shutdown:
    the working time elapsed before it, 3. Y100: Friday 01-01 17:00, the last day of the shutdown: 3 still.
    Their own days read 3, 5 and 10: seven days of work the project days do not show.
    PD to Tuesday 01-12 17:00: 3 + 01-04 to 01-08 (5) + 01-11, 01-12 (2) = 10. Status date Tuesday 01-05
    17:00: AT = 5. ESmin = 3 by Y30 (Y50 has the same value, Y30 is the first Activity ID): finish 10 - 3
    = 7 project days later, 01-06 to 01-08 (3), 01-11 to 01-14 (7): Thursday 2027-01-14 17:00. ESmax = 5 by
    X: 5 days later, Tuesday 01-12 17:00."""
    activities, result = measured_on(
        "44", CHRISTMAS_CREWS, CHRISTMAS_PERCENTS, "2027-01-05 17:00", calendars=[SHUTDOWN]
    )
    assert activities.loc["Y50", "earned_date"] == T("2026-12-25 17:00")
    assert activities["es_wd"].to_dict() == days({"X": 5, "Y30": 3, "Y50": 3, "Y100": 3})
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(10), days(5))
    assert (result.es_min_wd, result.es_min_task_code) == (days(3), "Y30")
    assert (result.es_max_wd, result.es_max_task_code) == (days(5), "X")
    assert result.finish_at_es_min == T("2027-01-14 17:00")
    assert result.finish_at_es_max == T("2027-01-12 17:00")


@pytest.mark.oracle("standard")
def test_the_activity_calendar_is_read_in_the_baseline_file_and_the_project_calendar_in_the_update_file():
    """Calendar 33 is off on Wednesday in the baseline's file, where W is on it. In the update's file
    calendar 33 works Monday to Friday and is the project calendar, and W was moved to C8.
    W is placed on the baseline's calendar 33: 60 % of 40 h from Monday 03-02 08:00 skips Wednesday ->
    Thursday 03-05 17:00 (Wednesday 03-04 17:00 on either calendar of the update).
    The project days are counted on the update's calendar 33: Monday to Thursday, ES = 4 (3 on the
    baseline's). PD, to Monday 03-09 17:00: 6 (5 on the baseline's). Status date Thursday 03-05 17:00: AT =
    4. Finish 2 project days later: Friday, Monday 03-09 17:00."""
    weather_task = planned("W", *WEATHER_TASK, clndr_id="33")
    baseline = baseline_of([weather_task], calendars=[WEATHER])
    moved_to_c8 = progressed(weather_task, 60) | {"clndr_id": "C8"}
    update = file_of([moved_to_c8], "2026-03-05 17:00", calendars=[EVERY_WEEKDAY_33], project={"clndr_id": "33"})
    result = earned_schedule_min_max(update, baseline)
    assert result.activities.loc["W", "earned_date"] == T("2026-03-05 17:00")
    assert result.activities.loc["W", "es_wd"] == days(4)
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(6), days(4))
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-09 17:00")


# ---------------------------------------------------------------------------------------------------------
# A weekend crew in a Monday to Friday project
# ---------------------------------------------------------------------------------------------------------

TEN_DAYS_OF_SEVEN = ("2026-03-02 08:00", "2026-03-11 16:00")  # 80 h on C7D
WEEKEND_CREW = [
    planned("S50", *TEN_DAYS_OF_SEVEN, duration_hr=80, clndr_id="C7D"),
    planned("S60", *TEN_DAYS_OF_SEVEN, duration_hr=80, clndr_id="C7D"),
    planned("S70", *TEN_DAYS_OF_SEVEN, duration_hr=80, clndr_id="C7D"),
    planned("S80", *TEN_DAYS_OF_SEVEN, duration_hr=80, clndr_id="C7D"),
    planned("D", "2026-03-02 08:00", "2026-03-08 16:00", duration_hr=56, clndr_id="C7D"),
    planned("N", *WEEK_2),
]
WEEKEND_PERCENTS = {"S50": 50, "S60": 60, "S70": 70, "S80": 80, "D": 100}


def weekend_worked():
    """The table and the result of ``WEEKEND_CREW`` on Sunday 03-08 16:00, in a project on C8."""
    return measured(WEEKEND_CREW, WEEKEND_PERCENTS, "2026-03-08 16:00")


@pytest.mark.oracle("standard")
def test_an_earned_date_on_a_saturday_or_a_sunday_counts_as_the_end_of_friday_on_a_five_day_project_calendar():
    """S50 to S80 on C7D (every day 08:00-16:00), 80 h from Monday 03-02 08:00 to Wednesday 03-11 16:00, 10
    days of their calendar, in a project on C8 (Monday to Friday, to 17:00 with an hour for lunch):
    - S50 at 50 %: 40 h in, Friday 03-06 16:00: four days and 08:00-12:00, 13:00-16:00 = 39 h = 4.875
      project days;
    - S60 at 60 %: 48 h in, Saturday 03-07 16:00: outside the project calendar, Friday's end: 5;
    - S70 at 70 %: 56 h in, Sunday 03-08 16:00: Friday's end still: 5;
    - S80 at 80 %: 64 h in, Monday 03-09 16:00: 5 days and 7 h = 5.875.
    Their own days read 5, 6, 7 and 8: the Saturday and the Sunday worked are hidden, S60 and S70 cannot be
    told apart, and from S50 to S60 a day of work shows as an hour."""
    activities, _ = weekend_worked()
    crew = ["S50", "S60", "S70", "S80"]
    assert activities.loc[crew, "bl_duration_d"].tolist() == [10, 10, 10, 10]
    assert activities["earned_date"][crew].to_dict() == {
        "S50": T("2026-03-06 16:00"),
        "S60": T("2026-03-07 16:00"),
        "S70": T("2026-03-08 16:00"),
        "S80": T("2026-03-09 16:00"),
    }
    assert activities.loc[crew, "es_wd"].tolist() == days([4.875, 5, 5, 5.875])
    assert activities.loc[crew, "late_es_wd"].tolist() == days([4.875, 5, 5, 5.875])


@pytest.mark.oracle("standard")
def test_the_weekend_a_seven_day_crew_works_is_no_project_day_on_a_five_day_project_calendar():
    """Next to them D on C7D, 56 h from Monday 03-02 08:00 to Sunday 03-08 16:00, done, and N on C8, week 2,
    not started. ES_D: its earned date is Sunday 03-08 16:00, outside the project calendar: Monday to
    Friday = 5 project days for 7 days of D's calendar. ES_N: its start, Monday 03-09 08:00 = 5 too.
    PD to Friday 03-13 17:00 = 10. Status date Sunday 03-08 16:00, outside the project calendar: the working
    time elapsed before it, AT = 5.
    ESmin = 4.875 by S50: finish 5.125 project days = 41 h after Friday's end: Monday 03-09 to Friday 03-13
    (40 h), Monday 03-16 09:00. ESmax = 5.875 by S80: 4.125 days = 33 h: Monday to Thursday (32 h), Friday
    03-13 09:00."""
    activities, result = weekend_worked()
    assert activities.loc["D", "bl_duration_d"] == 7
    assert activities.loc["D", "earned_date"] == T("2026-03-08 16:00")
    assert activities.loc[["D", "N"], "es_wd"].tolist() == days([5, 5])
    assert (result.plan_start, result.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-13 17:00"))
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(10), days(5))
    assert (result.es_min_wd, result.es_min_task_code) == (days(4.875), "S50")
    assert (result.es_max_wd, result.es_max_task_code) == (days(5.875), "S80")
    assert result.finish_at_es_min == T("2026-03-16 09:00")
    assert result.finish_at_es_max == T("2026-03-13 09:00")


@pytest.mark.oracle("standard")
def test_a_plan_worked_on_a_weekend_only_has_no_project_day_on_a_five_day_project_calendar():
    """Z, alone, on C7D, 16 h on Saturday 03-07 and Sunday 03-08, at 50 % (Saturday 16:00) on Sunday 12:00,
    in a project on C8. The plan starts on Saturday 08:00 and ends on Sunday 16:00: the project calendar
    works none of it. PD = 0, AT = 0, ES_Z = 0 and its late value 0: ESmin = ESmax = 0 by Z, and with
    PD - ES = 0 no finish is given."""
    weekend_only = planned("Z", "2026-03-07 08:00", "2026-03-08 16:00", duration_hr=16, clndr_id="C7D")
    activities, result = measured([weekend_only], {"Z": 50}, "2026-03-08 12:00")
    assert activities.loc["Z", "earned_date"] == T("2026-03-07 16:00")
    assert activities.loc["Z", ["es_wd", "late_es_wd"]].tolist() == days([0, 0])
    assert (result.plan_start, result.plan_finish) == (T("2026-03-07 08:00"), T("2026-03-08 16:00"))
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(0), days(0))
    assert (result.es_min_wd, result.es_min_task_code) == (days(0), "Z")
    assert (result.es_max_wd, result.es_max_task_code) == (days(0), "Z")
    assert (result.finish_at_es_min, result.finish_at_es_max) == (None, None)


# ---------------------------------------------------------------------------------------------------------
# Monday to Friday crews in a seven day project
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_on_a_seven_day_project_calendar_a_five_day_week_spans_seven_project_days_once_the_weekend_is_crossed():
    """A (week 1, done) and B0, B20, B50, B100 (week 2) on C8, in a project on C7D (every day 08:00-16:00).
    Their dates are C8's; the project calendar counts 8 h every day, the weekend included:
    - A done: Friday 03-06 17:00, Monday to Friday = 5 project days;
    - B0 not started: its start, Monday 03-09 08:00, after Saturday and Sunday: 7 (5 on a C8 project);
    - B20 at 20 %: 8 h in, Monday 03-09 17:00, a full project day: 8;
    - B50 at 50 %: 20 h in, Wednesday 03-11 12:00: 7 + 2 + 08:00-12:00 = 9.5;
    - B100 done: Friday 03-13 17:00: 12.
    PD = 12 project days for 10 days of work, and AT = 12 on Friday 03-13 17:00.
    ESmin = 7 by B0: finish 12 - 7 = 5 project days later, Saturday, Sunday, Monday, Tuesday, Wednesday
    03-18 16:00. ESmax = 12 by B100 = PD: no finish."""
    tasks = [A, *(planned(code, *WEEK_2) for code in ("B0", "B20", "B50", "B100"))]
    percents = {"A": 100, "B20": 20, "B50": 50, "B100": 100}
    activities, result = measured_on("C7D", tasks, percents, END_OF_WEEK_2)
    assert activities["bl_duration_d"].tolist() == [5, 5, 5, 5, 5]
    assert activities["earned_date"].to_dict() == {
        "A": T("2026-03-06 17:00"),
        "B0": T("2026-03-09 08:00"),
        "B20": T("2026-03-09 17:00"),
        "B50": T("2026-03-11 12:00"),
        "B100": T("2026-03-13 17:00"),
    }
    assert activities["es_wd"].to_dict() == days({"A": 5, "B0": 7, "B20": 8, "B50": 9.5, "B100": 12})
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(12), days(12))
    assert (result.es_min_wd, result.es_min_task_code, result.finish_at_es_min) == (
        days(7),
        "B0",
        T("2026-03-18 16:00"),
    )
    assert (result.es_max_wd, result.es_max_task_code, result.finish_at_es_max) == (days(12), "B100", None)


@pytest.mark.oracle("standard")
def test_on_a_seven_day_project_calendar_the_weekend_lies_between_a_week_done_and_the_next_one_not_started():
    """A (week 1) done, B (week 2) not started, both on C8, status date Friday 03-13 17:00.
    On a C7D project A reads 5 (Friday 03-06 17:00, an end) and B 7 (Monday 03-09 08:00, a start): ESmax = 5
    by A, ESmin = 7 by B, two project days apart though C8 works no time between the two dates. AT = PD =
    12. Finishes: 12 - 7 = 5 project days after Friday 17:00 -> Saturday, Sunday, Monday, Tuesday, Wednesday
    03-18 16:00; 12 - 5 = 7 -> Friday 03-20 16:00.
    On a C8 project both are 5, AT = PD = 10, and both finishes are 5 days later, Friday 03-20 17:00."""
    seven_days = measured_on("C7D", [A, B], {"A": 100}, END_OF_WEEK_2)[1]
    assert (seven_days.es_max_wd, seven_days.es_max_task_code) == (days(5), "A")
    assert (seven_days.es_min_wd, seven_days.es_min_task_code) == (days(7), "B")
    assert (seven_days.planned_duration_wd, seven_days.actual_time_wd) == (days(12), days(12))
    assert seven_days.finish_at_es_min == T("2026-03-18 16:00")
    assert seven_days.finish_at_es_max == T("2026-03-20 16:00")
    five_days = measured([A, B], {"A": 100}, END_OF_WEEK_2)[1]
    assert (five_days.es_max_wd, five_days.es_min_wd) == (days(5), days(5))
    assert five_days.finish_at_es_min == five_days.finish_at_es_max == T("2026-03-20 17:00")


@pytest.mark.oracle("standard")
def test_on_a_seven_day_project_calendar_the_late_start_on_monday_is_two_days_after_the_late_date_on_friday():
    """The two activities of the boundary rule, on C8, both planned 40 h from Monday 03-02 08:00, in a
    project on C7D:
    - Y at 50 % with 20 h of float: earned Wednesday 03-04 12:00 (2.5 days), late 20 h later at the end of
      Friday 03-06, 17:00: 5 project days;
    - X not started with 40 h of float: late start Monday 03-09 08:00, after the weekend the project
      calendar works: 7 project days.
    Both are 40 working hours of C8 after Monday 08:00; in project days they are 2 apart (both 5 on a C8
    project). PD, to Friday 03-06 17:00 = 5; status date Wednesday 03-04 12:00: AT = 2.5.
    ESmin = 5 by Y = PD: no finish. ESmax = 2.5 by Y: finish 2.5 project days = 20 h later: Wednesday 4 h,
    Thursday, Friday 03-06 16:00, the end of the project calendar's day."""
    activities, result = measured_on("C7D", [STARTED_WITH_FLOAT, NOT_STARTED_WITH_FLOAT], {"Y": 50}, "2026-03-04 12:00")
    assert activities.loc["Y", "late_earned_date"] == T("2026-03-06 17:00")
    assert activities.loc["X", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities["late_es_wd"].to_dict() == days({"Y": 5, "X": 7})
    assert activities["es_wd"].to_dict() == days({"Y": 2.5, "X": 0})
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(5), days(2.5))
    assert (result.es_min_wd, result.es_min_task_code, result.finish_at_es_min) == (days(5), "Y", None)
    assert (result.es_max_wd, result.es_max_task_code) == (days(2.5), "Y")
    assert result.finish_at_es_max == T("2026-03-06 16:00")


# ---------------------------------------------------------------------------------------------------------
# The hours of the project day
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("update_calendar", "baseline_calendar", "es_a_wd", "es_b_wd", "planned_duration_wd"),
    [("C10", "C8", 4.9, 7.4, 9.9), ("C8", "C10", 5.0, 7.5, 10.0), ("C8", "C8", 5.0, 7.5, 10.0)],
)
def test_the_project_days_are_counted_on_the_project_calendar_of_the_update_in_its_hours_per_day(
    update_calendar, baseline_calendar, es_a_wd, es_b_wd, planned_duration_wd
):
    """A done (Friday 03-06 17:00), B at 50 % (Wednesday 03-11 12:00), both on C8; status date Friday 03-13
    17:00. The project calendar of the update gives the working time and the day; the baseline's project
    calendar is not read.
    Update on C10 (Monday to Friday 08:00-18:00, 10 h a day): to Friday 03-06 17:00 it works 4 days and 9 h
    = 49 h, ES_A = 4.9; to Wednesday 03-11 12:00, 7 days and 4 h = 74 h, ES_B = 7.4; to Friday 03-13 17:00,
    9 days and 9 h = 99 h, PD = AT = 9.9. Finish 9.9 - 7.4 = 2.5 days = 25 h later on C10: Friday
    17:00-18:00, Monday, Tuesday, Wednesday 08:00-12:00 -> Wednesday 03-18 12:00.
    Update on C8: ES_A = 5, ES_B = 7.5, PD = AT = 10; 2.5 days = 20 h later: Monday, Tuesday, Wednesday
    03-18 12:00, the same instant by another count."""
    baseline = baseline_of([A, B], **project_on(baseline_calendar))
    in_update = [progressed(A, 100), progressed(B, 50)]
    update = file_of(in_update, END_OF_WEEK_2, **project_on(update_calendar))
    result = earned_schedule_min_max(update, baseline)
    assert result.activities["es_wd"].to_dict() == days({"A": es_a_wd, "B": es_b_wd})
    assert result.es_min_wd == result.es_max_wd == days(es_b_wd)
    assert result.planned_duration_wd == result.actual_time_wd == days(planned_duration_wd)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-18 12:00")


TEN_HOUR_TASK = ("2026-03-02 08:00", "2026-03-05 18:00")  # 40 h on C10
TEN_HOUR_CREW = [
    planned("X", *TEN_HOUR_TASK, float_hr=20, clndr_id="C10"),
    planned("X10", *TEN_HOUR_TASK, clndr_id="C10"),
    planned("X12", *TEN_HOUR_TASK, clndr_id="C10"),
    planned("X22", *TEN_HOUR_TASK, clndr_id="C10"),
    planned("X25", *TEN_HOUR_TASK, clndr_id="C10"),
]
TEN_HOUR_PERCENTS = {"X": 50, "X10": 10, "X12": 12.5, "X22": 22.5, "X25": 25}


def ten_hour_days():
    """The table and the result of ``TEN_HOUR_CREW`` on Tuesday 03-03 18:00, in a project on C8."""
    return measured(TEN_HOUR_CREW, TEN_HOUR_PERCENTS, "2026-03-03 18:00")


@pytest.mark.oracle("standard")
def test_the_hours_a_ten_hour_crew_works_outside_the_project_day_earn_no_project_time():
    """X10 to X25 on C10 (Monday to Friday 08:00-18:00), 40 h from Monday 03-02 08:00 to Thursday 03-05
    18:00, in a project on C8 (08:00-12:00 and 13:00-17:00):
    - X10 at 10 %: 4 h in, Monday 12:00: 0.5 project day; X12 at 12.5 %: 5 h in, Monday 13:00, after C8's
      lunch hour: 0.5 still;
    - X22 at 22.5 %: 9 h in, Monday 17:00: 1 project day; X25 at 25 %: 10 h in, Monday 18:00, after C8's
      day: 1 still."""
    activities, _ = ten_hour_days()
    crew = ["X10", "X12", "X22", "X25"]
    assert activities["earned_date"][crew].to_dict() == {
        "X10": T("2026-03-02 12:00"),
        "X12": T("2026-03-02 13:00"),
        "X22": T("2026-03-02 17:00"),
        "X25": T("2026-03-02 18:00"),
    }
    assert activities.loc[crew, "es_wd"].tolist() == days([0.5, 0.5, 1, 1])


# ---------------------------------------------------------------------------------------------------------
# The activities measured
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_an_activity_of_the_update_that_the_baseline_does_not_hold_is_not_measured():
    """NEW was added after the baseline and is complete. Rows: A and B only. ESmax = 7.5 by B (50 %)."""
    added = progressed(planned("NEW", *WEEK_3), 100)
    baseline = baseline_of([A, B])
    update = file_of([progressed(A, 100), progressed(B, 50), added], END_OF_WEEK_2)
    result = earned_schedule_min_max(update, baseline)
    assert result.activities.index.tolist() == ["A", "B"]
    assert result.es_max_task_code == "B"


@pytest.mark.oracle("standard")
def test_a_baseline_activity_that_the_update_no_longer_holds_is_not_measured_and_does_not_open_the_plan():
    """GONE was planned the week before week 1 (Monday 02-23) and to Friday 03-27, and was deleted since.
    Rows: A and B. The plan runs over A and B alone: Monday 03-02 08:00 to Friday 03-13 17:00, PD = 10;
    B, not started, keeps ES_B = 5."""
    deleted = planned("GONE", "2026-02-23 08:00", "2026-03-27 17:00", duration_hr=200)
    baseline = baseline_of([A, B, deleted])
    update = file_of([progressed(A, 100), B], END_OF_WEEK_2)
    result = earned_schedule_min_max(update, baseline)
    activities = result.activities
    assert activities.index.tolist() == ["A", "B"]
    assert (result.plan_start, result.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-13 17:00"))
    assert result.planned_duration_wd == days(10)
    assert activities.loc["B", "es_wd"] == days(5)


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_start_is_not_measured():
    """U has no date at all in the baseline. It is 50 % done in the update: no row; ESmax = 5 by A (done)."""
    undated = planned("U", "", "")
    activities, result = measured([A, B, undated], {"A": 100, "U": 50}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["A", "B"]
    assert (result.es_max_wd, result.es_max_task_code) == (days(5), "A")


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_duration_is_not_measured_and_does_not_open_the_plan():
    """V starts the week before week 1 (Monday 02-23) but its baseline duration is blank: no row, and the
    plan still starts with A, Monday 03-02 08:00. ESmin = 5 by B (not started), not V's."""
    no_duration = planned("V", "2026-02-23 08:00", "2026-02-27 17:00", duration_hr="")
    activities, result = measured([A, B, no_duration], {"A": 100, "V": 50}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["A", "B"]
    assert result.plan_start == T("2026-03-02 08:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(5), "B")


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_finish_is_measured_and_its_start_can_end_the_plan():
    """R has a baseline start, Wednesday 03-18 08:00, and a duration (40 h) but no baseline finish: equation
    (3) needs none. At 50 %: 20 h in, Friday 03-20 12:00; ES_R = 12 + 0.5 x 5 = 14.5.
    The plan finish is the latest of the baseline starts and finishes there are: R's start, Wednesday 03-18
    08:00, after B's finish (Friday 03-13 17:00): PD = 12 days.
    ESmax = 14.5 by R, past PD: no finish on that path. ESmin = 5 by B (not started): 12 - 5 = 7 days after
    the status date, Friday 03-20 17:00 -> Tuesday 03-31 17:00."""
    no_finish = planned("R", "2026-03-18 08:00", "") | {"early_end_date": ""}
    activities, result = measured([A, B, no_finish], {"A": 100, "R": 50}, "2026-03-20 17:00")
    assert activities.loc["R", "earned_date"] == T("2026-03-20 12:00")
    assert activities.loc["R", "es_wd"] == days(14.5)
    assert result.plan_finish == T("2026-03-18 08:00")
    assert result.planned_duration_wd == days(12)
    assert (result.es_max_wd, result.es_max_task_code, result.finish_at_es_max) == (days(14.5), "R", None)
    assert (result.es_min_wd, result.es_min_task_code) == (days(5), "B")
    assert result.finish_at_es_min == T("2026-03-31 17:00")


@pytest.mark.oracle("standard")
def test_a_wbs_summary_is_never_measured():
    """SUM is a WBS summary spanning weeks 1 and 2 in both files, at 10 %: no row, with or without the
    level of effort activities."""
    summary = planned("SUM", "2026-03-02 08:00", "2026-03-13 17:00", duration_hr=80, task_type="TT_WBS")
    update, baseline = update_and_baseline([A, B, summary], {"A": 100, "B": 50, "SUM": 10}, END_OF_WEEK_2)
    assert earned_schedule_min_max(update, baseline).activities.index.tolist() == ["A", "B"]
    with_level_of_effort = earned_schedule_min_max(update, baseline, include_level_of_effort=True)
    assert with_level_of_effort.activities.index.tolist() == ["A", "B"]


@pytest.mark.oracle("standard")
def test_a_complete_finish_milestone_is_measured_and_can_set_es_max():
    """M, finish milestone planned Friday 03-13 17:00 (duration 0), reached: ES_M = 10 + 1 x 0 = 10, its
    baseline date itself. A done (5), B at 50 % (7.5). ESmax = 10 by M."""
    milestone = planned("M", "2026-03-13 17:00", "2026-03-13 17:00", duration_hr=0, **FM)
    activities, result = measured([A, B, milestone], {"A": 100, "B": 50, "M": 100}, END_OF_WEEK_2)
    assert activities.loc["M", "bl_duration_d"] == 0
    assert activities.loc["M", "earned_date"] == T("2026-03-13 17:00")
    assert (result.es_max_wd, result.es_max_task_code) == (days(10), "M")


@pytest.mark.oracle("standard")
def test_a_start_milestone_not_reached_is_measured_and_can_set_es_min():
    """K, start milestone planned Monday 03-09 08:00 with 8 h of float, not reached: ES_K = 5, late start
    Tuesday 03-10 08:00, 6. A done, B at 50 %: 7.5. ESmin = 6 by K."""
    milestone = planned("K", "2026-03-09 08:00", "2026-03-09 08:00", duration_hr=0, float_hr=8, **SM)
    activities, result = measured([A, B, milestone], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["K", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["K", "late_earned_date"] == T("2026-03-10 08:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(6), "K")


@pytest.mark.oracle("standard")
def test_a_start_milestone_reached_without_float_keeps_its_baseline_start_as_earned_and_late_date():
    """K, start milestone planned Monday 03-09 08:00, float 0, reached: duration 0, nothing moves, and with
    no float the late date is the same instant: both Monday 03-09 08:00 as the baseline writes it, not
    Friday 03-06 17:00. ES_K = 5 = its late value."""
    milestone = planned("K", "2026-03-09 08:00", "2026-03-09 08:00", duration_hr=0, **SM)
    activities, _ = measured([A, B, milestone], {"A": 100, "K": 100}, END_OF_WEEK_2)
    assert activities.loc["K", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["K", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["K", ["es_wd", "late_es_wd"]].tolist() == days([5, 5])


LEVEL_OF_EFFORT = planned("L", "2026-03-02 08:00", "2026-03-13 17:00", duration_hr=80, task_type="TT_LOE")


@pytest.mark.oracle("standard")
def test_a_level_of_effort_is_left_out_unless_asked_for():
    """L, level of effort over weeks 1 and 2 (80 h), at 10 %: ES_L = 0 + 0.1 x 10 = 1. A done, B at 50 %
    (7.5). Status date Friday 03-13 17:00, PD = 10.
    Left out (default): rows A and B, ESmin = 7.5 by B, finish 2.5 days later, Wednesday 03-18 12:00.
    Asked for: rows L (1), A (5), B (7.5); ESmin = 1 by L, finish 9 days later, 03-16 to 03-20 then 03-23
    to Thursday 03-26 17:00. ESmax = 7.5 by B either way."""
    update, baseline = update_and_baseline([A, B, LEVEL_OF_EFFORT], {"A": 100, "B": 50, "L": 10}, END_OF_WEEK_2)
    without = earned_schedule_min_max(update, baseline)
    assert without.activities.index.tolist() == ["A", "B"]
    assert (without.es_min_wd, without.es_min_task_code) == (days(7.5), "B")
    assert without.finish_at_es_min == T("2026-03-18 12:00")
    included = earned_schedule_min_max(update, baseline, include_level_of_effort=True)
    assert included.activities.index.tolist() == ["L", "A", "B"]
    assert (included.es_min_wd, included.es_min_task_code) == (days(1), "L")
    assert included.finish_at_es_min == T("2026-03-26 17:00")
    assert (without.es_max_task_code, included.es_max_task_code) == ("B", "B")


@pytest.mark.oracle("standard")
def test_a_level_of_effort_left_out_does_not_open_the_plan():
    """L, level of effort on C7D from Saturday 02-21 08:00 to Sunday 03-15 16:00 (23 days, 184 h), around A
    (week 1, done) and B (week 2, not started), status date Friday 03-13 17:00, in a project on C8.
    Left out: the plan is A and B's, Monday 03-02 08:00 to Friday 03-13 17:00: PD = AT = 10, ES_B = 5.
    Asked for: the plan opens with L on Saturday 02-21 08:00 and ends with it on Sunday 03-15 16:00. The
    project calendar works neither weekend: the count starts on Monday 02-23 and stops on Friday 03-13
    17:00, three weeks: PD = AT = 15. ES_B, to Monday 03-09 08:00: two weeks, 10. L, not started, reads 0."""
    around = planned("L", "2026-02-21 08:00", "2026-03-15 16:00", duration_hr=184, task_type="TT_LOE", clndr_id="C7D")
    update, baseline = update_and_baseline([A, B, around], {"A": 100}, END_OF_WEEK_2)
    without = earned_schedule_min_max(update, baseline)
    assert (without.plan_start, without.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-13 17:00"))
    assert (without.planned_duration_wd, without.actual_time_wd) == (days(10), days(10))
    assert without.activities.loc["B", "es_wd"] == days(5)
    included = earned_schedule_min_max(update, baseline, include_level_of_effort=True)
    assert (included.plan_start, included.plan_finish) == (T("2026-02-21 08:00"), T("2026-03-15 16:00"))
    assert (included.planned_duration_wd, included.actual_time_wd) == (days(15), days(15))
    assert included.activities["es_wd"].to_dict() == days({"L": 0, "A": 10, "B": 10})
    assert included.activities.loc["L", "bl_duration_d"] == 23


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("baseline_type", "update_type"), [("TT_LOE", "TT_Task"), ("TT_Task", "TT_LOE"), ("TT_LOE", "TT_LOE")]
)
def test_a_level_of_effort_in_the_baseline_or_in_the_update_is_left_out_unless_asked_for(baseline_type, update_type):
    """L (weeks 1 and 2, at 10 %: ES = 1) is a level of effort in the baseline's file, in the update, or in
    both. In the three cases it is left out by default (rows A and B) and measured when asked for (L 1, A 5,
    B 7.5)."""
    baseline = baseline_of([A, B, LEVEL_OF_EFFORT | {"task_type": baseline_type}])
    in_update = progressed(LEVEL_OF_EFFORT, 10) | {"task_type": update_type}
    update = file_of([progressed(A, 100), progressed(B, 50), in_update], END_OF_WEEK_2)
    assert earned_schedule_min_max(update, baseline).activities.index.tolist() == ["A", "B"]
    included = earned_schedule_min_max(update, baseline, include_level_of_effort=True)
    assert included.activities.index.tolist() == ["L", "A", "B"]


@pytest.mark.oracle("standard")
def test_an_activity_that_is_a_task_in_both_files_is_measured_by_default():
    """The same L as a plain task in the baseline and in the update: rows L (1), A (5), B (7.5)."""
    as_task = LEVEL_OF_EFFORT | {"task_type": "TT_Task"}
    activities, _ = measured([A, B, as_task], {"A": 100, "B": 50, "L": 10}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["L", "A", "B"]


# ---------------------------------------------------------------------------------------------------------
# Started in the baseline
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_no_activity_is_started_in_a_baseline_made_before_the_work_whatever_the_update_shows():
    """The baseline holds no actual start. In the update A is done and B started: neither counts, the count
    reads the baseline's file."""
    _, result = measured([A, B], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert result.started_in_baseline == 0


@pytest.mark.oracle("standard")
def test_the_activities_measured_that_the_baseline_file_shows_started_are_counted():
    """A baseline saved on Wednesday 03-04 17:00, the work under way: A, GONE and L (a level of effort) have
    an actual start in its file, B has none. GONE was deleted since: not measured. Measured by default: A
    and B, one started in the baseline. With the level of effort activities: A, B and L, two."""
    deleted = planned("GONE", *WEEK_1)
    under_way = [progressed(A, 50), B, progressed(deleted, 50), progressed(LEVEL_OF_EFFORT, 10)]
    baseline = Baseline.from_snapshot(file_of(under_way, "2026-03-04 17:00"))
    update = file_of([progressed(A, 100), progressed(B, 50), progressed(LEVEL_OF_EFFORT, 50)], END_OF_WEEK_2)
    assert earned_schedule_min_max(update, baseline).started_in_baseline == 1
    assert earned_schedule_min_max(update, baseline, include_level_of_effort=True).started_in_baseline == 2


# ---------------------------------------------------------------------------------------------------------
# Which % complete
# ---------------------------------------------------------------------------------------------------------


def in_progress(task: dict, **fields) -> dict:
    """``task`` started in the update, with ``fields`` saying how far."""
    return {**task, "status_code": "TK_Active", "act_start_date": task["target_start_date"], **fields}


@pytest.mark.oracle("standard")
def test_the_duration_percent_complete_is_read_on_a_duration_type_activity():
    """B, % complete type Duration, 30 h left of 40: 25 %, though its physical % says 70.
    ES_B = 5 + 0.25 x 5 = 6.25, Tuesday 03-10 10:00."""
    baseline = baseline_of([A, B])
    by_duration = in_progress(B, complete_pct_type="CP_Drtn", remain_drtn_hr_cnt="30", phys_complete_pct="70")
    update = file_of([progressed(A, 100), by_duration], END_OF_WEEK_2)
    row = earned_schedule_min_max(update, baseline).activities.loc["B"]
    assert row["pct_complete"] == 25
    assert (row["earned_date"], row["es_wd"]) == (T("2026-03-10 10:00"), days(6.25))


@pytest.mark.oracle("standard")
def test_the_physical_percent_complete_is_read_on_a_physical_type_activity():
    """B, % complete type Physical, 70 % entered, though 30 h are left of 40 (25 % by duration).
    ES_B = 5 + 0.7 x 5 = 8.5: 28 h in, Monday to Wednesday and Thursday morning -> Thursday 03-12 12:00."""
    baseline = baseline_of([A, B])
    by_physical = in_progress(B, complete_pct_type="CP_Phys", remain_drtn_hr_cnt="30", phys_complete_pct="70")
    update = file_of([progressed(A, 100), by_physical], END_OF_WEEK_2)
    row = earned_schedule_min_max(update, baseline).activities.loc["B"]
    assert row["pct_complete"] == 70
    assert (row["earned_date"], row["es_wd"]) == (T("2026-03-12 12:00"), days(8.5))


@pytest.mark.oracle("standard")
def test_the_units_percent_complete_is_read_on_a_units_type_activity():
    """B, % complete type Units, 10 units done and 30 left: 25 %, though 20 h are left of 40 (50 % by
    duration) and its physical % says 70. ES_B = 6.25, Tuesday 03-10 10:00."""
    baseline = baseline_of([A, B])
    by_units = in_progress(
        B, complete_pct_type="CP_Units", act_work_qty="10", remain_work_qty="30", remain_drtn_hr_cnt="20",
        phys_complete_pct="70",
    )  # fmt: skip
    update = file_of([progressed(A, 100), by_units], END_OF_WEEK_2)
    row = earned_schedule_min_max(update, baseline).activities.loc["B"]
    assert row["pct_complete"] == 25
    assert (row["earned_date"], row["es_wd"]) == (T("2026-03-10 10:00"), days(6.25))


@pytest.mark.oracle("standard")
def test_an_activity_in_progress_at_100_percent_physical_is_not_unfinished():
    """B is still in progress (no actual finish) but its physical % is 100: PC_B = 1, outside [0, 1).
    ES_B = 10, and with float 0 its late value is 10 too. C (week 3, float 8 h) not started: 10 + 1 = 11.
    ESmin = 11 by C, not 10 by B; ESmax = 10 by B."""
    baseline = baseline_of([A, B, planned("C", *WEEK_3, float_hr=8)])
    all_entered = in_progress(B, complete_pct_type="CP_Phys", phys_complete_pct="100")
    update = file_of([progressed(A, 100), all_entered, planned("C", *WEEK_3, float_hr=8)], END_OF_WEEK_2)
    result = earned_schedule_min_max(update, baseline)
    activities = result.activities
    assert activities.loc["B", "late_es_wd"] == days(10)
    assert (result.es_min_wd, result.es_min_task_code) == (days(11), "C")
    assert (result.es_max_wd, result.es_max_task_code) == (days(10), "B")


@pytest.mark.oracle("standard")
def test_an_activity_complete_in_the_update_is_fully_earned_whatever_its_percentage_shows():
    """B has an actual finish (status complete) but its physical % was left at 90: PC_B = 1.
    ES_B = 5 + 1 x 5 = 10, Friday 03-13 17:00 (9.5, Friday 12:00, at 90 %). It is not unfinished: with C
    (week 3, float 8 h, not started: 10 + 1 = 11), ESmin = 11 by C, not 9.5 by B. ESmax = 10 by B."""
    baseline = baseline_of([A, B, planned("C", *WEEK_3, float_hr=8)])
    finished_at_90 = in_progress(
        B,
        status_code="TK_Complete",
        act_end_date="2026-03-13 17:00",
        complete_pct_type="CP_Phys",
        phys_complete_pct="90",
    )
    update = file_of([progressed(A, 100), finished_at_90, planned("C", *WEEK_3, float_hr=8)], END_OF_WEEK_2)
    result = earned_schedule_min_max(update, baseline)
    assert result.activities.loc["B", "earned_date"] == T("2026-03-13 17:00")
    assert result.activities.loc["B", "es_wd"] == days(10)
    assert (result.es_min_wd, result.es_min_task_code) == (days(11), "C")
    assert (result.es_max_wd, result.es_max_task_code) == (days(10), "B")


# ---------------------------------------------------------------------------------------------------------
# Ties and the table
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("started_code", "not_started_code"), [("K20", "K30"), ("K30", "K20")])
def test_on_a_tie_the_first_activity_id_in_text_order_sets_es_min(started_code, not_started_code):
    """Two activities planned 40 h from Monday 03-02 08:00 on C8: one at 50 % with 20 h of float (late date
    Friday 03-06 17:00), one not started with 40 h of float (late start Monday 03-09 08:00). No time is
    worked between the two dates: both are 5 project days. K20 sets ESmin, whichever of the two it is and
    though the file lists K30 first. Only the started one has an ES for ESmax: 2.5."""
    started = planned(started_code, *WEEK_1, float_hr=20)
    not_started = planned(not_started_code, *WEEK_1, float_hr=40)
    tasks = sorted([started, not_started], key=lambda task: task["task_code"], reverse=True)
    _, result = measured(tasks, {started_code: 50}, "2026-03-04 12:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(5), "K20")
    assert (result.es_max_wd, result.es_max_task_code) == (days(2.5), started_code)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("first", "second"), [("K20", "K30"), ("K10", "K9")])
def test_on_a_tie_the_first_activity_id_in_text_order_sets_es_max(first, second):
    """Two activities in week 2, both at 50 %: ES = 7.5 for both; the file lists ``second`` first. ESmax =
    7.5 by ``first``, the first of the two as text compares: K20 before K30, and K10 before K9 ("1" is
    before "9"). ``first`` has 8 h of float and ``second`` none: late values 8.5 and 7.5, ESmin by ``second``."""
    tasks = [A, planned(second, *WEEK_2), planned(first, *WEEK_2, float_hr=8)]
    _, result = measured(tasks, {"A": 100, first: 50, second: 50}, END_OF_WEEK_2)
    assert (result.es_max_wd, result.es_max_task_code) == (days(7.5), first)
    assert (result.es_min_wd, result.es_min_task_code) == (days(7.5), second)


@pytest.mark.oracle("standard")
def test_the_table_is_sorted_by_late_value_then_activity_id_with_the_rows_without_one_last():
    """Week 2 activities at 50 % (ES 7.5) unless said: K50 float 0 -> 7.5; K40 not started, float 0 -> 5;
    K30 not started, float 0 -> 5; K20 and K10 without baseline float -> none. A (week 1, done) -> 5.
    Order: the three at 5 by Activity ID (A, K30, K40), then K50 (7.5), then K10 and K20."""
    tasks = [
        planned("K50", *WEEK_2),
        planned("K40", *WEEK_2),
        planned("K20", *WEEK_2, float_hr=""),
        planned("K30", *WEEK_2),
        planned("K10", *WEEK_2, float_hr=""),
        A,
    ]
    activities, _ = measured(tasks, {"A": 100, "K50": 50, "K20": 50, "K10": 50}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["A", "K30", "K40", "K50", "K10", "K20"]
    assert activities["late_es_wd"].tolist()[:4] == days([5, 5, 5, 7.5])
    assert activities["late_es_wd"].isna().tolist() == [False, False, False, False, True, True]


@pytest.mark.oracle("standard")
def test_the_table_has_one_row_per_activity_indexed_by_activity_id_with_the_columns_of_the_contract():
    """A done, B (week 2, float 16 h) at 25 %: B's row in full. Start Monday 03-09 08:00, 40 h, 25 %,
    earned Tuesday 03-10 10:00 (6.25), float 16 h, late Thursday 03-12 10:00 (8.25)."""
    activities, _ = measured([A, planned("B", *WEEK_2, float_hr=16)], {"A": 100, "B": 25}, END_OF_WEEK_2)
    assert list(activities.columns) == COLUMNS
    assert activities.index.name == "task_code"
    assert activities.index.tolist() == ["A", "B"]
    row = activities.loc["B"]
    assert (row["bl_start"], row["bl_duration_d"], row["pct_complete"]) == (T("2026-03-09 08:00"), 5, 25)
    assert (row["earned_date"], row["es_wd"]) == (T("2026-03-10 10:00"), days(6.25))
    assert (row["bl_total_float_d"], row["late_earned_date"]) == (2, T("2026-03-12 10:00"))
    assert row["late_es_wd"] == days(8.25)
    assert activities.loc["A", "pct_complete"] == 100


@pytest.mark.oracle("standard")
def test_the_duration_and_the_float_are_shown_in_days_of_the_activity_calendar_and_the_es_in_project_days():
    """X on C10 (Monday to Friday 08:00-18:00, 10 h a day): 40 h from Monday 03-02 08:00 to Thursday 03-05
    18:00, total float 20 h. In days of C10: duration 4, float 2. The project calendar is C8, 8 h a day,
    which stops at 17:00.
    At 50 %: 20 h in, Tuesday 03-03 18:00; C8 has worked Monday and Tuesday: ES = 2 project days. Late date
    20 h later on C10, Thursday 03-05 18:00: 4 project days. PD, to Thursday 18:00: 4.
    Status date Tuesday 03-03 18:00, after the project day: AT = 2. ESmax = 2 by X: finish 2 project days
    later, Wednesday and Thursday -> Thursday 03-05 17:00, the end of the project calendar's day, not X's
    18:00. ESmin = 0.5 by X10 (X12 has the same value): 3.5 project days = 28 h later: Wednesday, Thursday,
    Friday, Monday 03-09 12:00."""
    activities, result = ten_hour_days()
    row = activities.loc["X"]
    assert (row["bl_duration_d"], row["bl_total_float_d"]) == (days(4), days(2))
    assert (row["earned_date"], row["es_wd"]) == (T("2026-03-03 18:00"), days(2))
    assert (row["late_earned_date"], row["late_es_wd"]) == (T("2026-03-05 18:00"), days(4))
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(4), days(2))
    assert (result.es_max_wd, result.es_max_task_code) == (days(2), "X")
    assert result.finish_at_es_max == T("2026-03-05 17:00")
    assert (result.es_min_wd, result.es_min_task_code) == (days(0.5), "X10")
    assert result.finish_at_es_min == T("2026-03-09 12:00")


# ---------------------------------------------------------------------------------------------------------
# Out of range
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_a_baseline_float_beyond_what_a_calendar_can_hold_gives_no_late_date_and_does_not_raise():
    """B (week 2) has 600 000 h of total float in the baseline, 75 000 days of C8: 288 years, past the last
    date a calendar holds (2262). At 50 %: ES_B = 7.5 as usual, no late date, no late value.
    C (week 3) not started: 10. ESmin = 10 by C; ESmax = 7.5 by B."""
    far_float = planned("B", *WEEK_2, float_hr=600000)
    activities, result = measured([A, far_float, C], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["B", "bl_total_float_d"] == days(75000)
    assert activities.loc["B", "es_wd"] == days(7.5)
    assert pd.isna(activities.loc["B", "late_earned_date"])
    assert math.isnan(activities.loc["B", "late_es_wd"])
    assert (result.es_min_wd, result.es_min_task_code) == (days(10), "C")
    assert (result.es_max_wd, result.es_max_task_code) == (days(7.5), "B")
    assert result.note == ""


@pytest.mark.oracle("standard")
def test_an_earned_date_beyond_what_a_calendar_can_hold_is_not_given_and_sets_neither_es():
    """X starts in week 2 with a baseline duration of 6 000 000 h. At 50 %: 3 000 000 h in, 375 000 days of
    C8, past the last date a calendar holds: no earned date, no ES, no late date, and X is still a row.
    A done (5), B (week 2) at 25 % (6.25): ESmax = 6.25 by B and ESmin = 6.25 by B, not X's."""
    far_duration = planned("X", *WEEK_2, duration_hr=6000000)
    activities, result = measured([A, B, far_duration], {"A": 100, "B": 25, "X": 50}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["A", "B", "X"]
    assert pd.isna(activities.loc["X", "earned_date"]) and pd.isna(activities.loc["X", "late_earned_date"])
    assert math.isnan(activities.loc["X", "es_wd"]) and math.isnan(activities.loc["X", "late_es_wd"])
    assert (result.es_max_wd, result.es_max_task_code) == (days(6.25), "B")
    assert (result.es_min_wd, result.es_min_task_code) == (days(6.25), "B")
    assert result.note == ""


# ---------------------------------------------------------------------------------------------------------
# Equations (1) and (2): the finishes
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_finish_is_the_status_date_plus_the_planned_duration_left_whole_days():
    """A done, B not started, status date Friday 03-13 17:00: AT = PD = 10. ESmin = 5 by B, ESmax = 5 by A.
    EAC(t) = 10 + 10 - 5 = 15 days for both: 5 days after the status date, the end of Friday 03-20 (17:00,
    not Monday 03-23 08:00)."""
    _, result = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(10), days(10))
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-20 17:00")
    assert calendar_named("C8").working_days(result.plan_start, result.finish_at_es_min) == 15


@pytest.mark.oracle("standard")
def test_the_finish_with_a_fraction_of_a_day_left_ends_before_the_lunch_break():
    """A done, B at 50 %, status date Friday 03-13 17:00: ESmin = ESmax = 7.5, PD - ES = 2.5 days = 20 h.
    Monday 03-16 and Tuesday 03-17 (16 h), then 4 h: Wednesday 03-18 12:00, not 13:00.
    EAC(t) = 10 + 10 - 7.5 = 12.5 days after the plan start."""
    _, result = measured([A, B], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-18 12:00")
    assert calendar_named("C8").working_days(result.plan_start, result.finish_at_es_min) == 12.5


@pytest.mark.oracle("standard")
def test_the_finish_from_a_status_date_in_the_middle_of_a_morning():
    """A done, B at 25 % (ES 6.25), status date Wednesday 03-11 10:00: AT = 7.25. PD - ES = 3.75 days = 30 h:
    Wednesday 6 h (10:00-12:00, 13:00-17:00), Thursday 8, Friday 8, Monday 03-16 8 -> Monday 03-16 17:00.
    EAC(t) = 7.25 + 10 - 6.25 = 11 days after the plan start: Monday 03-16 is day 11."""
    _, result = measured([A, B], {"A": 100, "B": 25}, "2026-03-11 10:00")
    assert result.actual_time_wd == days(7.25)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-16 17:00")


@pytest.mark.oracle("standard")
def test_with_one_hour_of_the_plan_left_the_finish_is_one_hour_after_the_status_date():
    """A done, B at 97.5 %: 39 h in, Friday 03-13 16:00, ES_B = 9.875. PD - ES = 0.125 day = 1 h, above zero:
    1 h after the status date, Friday 03-13 17:00, is Monday 03-16 09:00."""
    activities, result = measured([A, B], {"A": 100, "B": 97.5}, END_OF_WEEK_2)
    assert activities.loc["B", "earned_date"] == T("2026-03-13 16:00")
    assert result.es_min_wd == result.es_max_wd == days(9.875)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-16 09:00")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("status_date", "actual_time_wd"),
    [("2026-03-13 17:00", 10), ("2026-03-14 10:00", 10), ("2026-03-18 12:00", 12.5)],
)
def test_with_everything_earned_es_max_is_the_planned_duration_and_no_finish_is_given(status_date, actual_time_wd):
    """A and B done: ESmax = 10 = PD by B. PD - ES = 0: nothing of the plan is left, no finish is given,
    whether the status date is the planned finish (Friday 03-13 17:00, AT = 10), the Saturday after
    (outside the project calendar: Friday's end, AT = 10 still) or Wednesday 03-18 12:00 (AT = 12.5).
    No unfinished activity: no ESmin."""
    _, result = measured([A, B], {"A": 100, "B": 100}, status_date)
    assert result.actual_time_wd == days(actual_time_wd)
    assert (result.es_max_wd, result.es_max_task_code) == (days(10), "B")
    assert result.finish_at_es_max is None
    assert (result.es_min_wd, result.es_min_task_code, result.finish_at_es_min) == (None, "", None)
    assert result.note == ""


@pytest.mark.oracle("standard")
def test_a_late_value_beyond_the_plan_finish_is_given_without_a_finish():
    """X alone, 40 h in week 1, with 40 h of total float in the baseline (a float counted to a date later
    than the last planned finish): PD = 5. At 80 % on Wednesday 03-04 17:00 (AT = 3): ES_X = 4, Thursday
    03-05 17:00; late value 4 + 5 = 9, Thursday 03-12 17:00, beyond the plan finish.
    ESmin = 9 is still given; equation (1) would read 3 + 5 - 9 = -1 day, a finish before the plan starts:
    none is given. Equation (2): 3 + 5 - 4 = 4 days, one day after the status date: Thursday 03-05 17:00."""
    activities, result = measured([planned("X", *WEEK_1, float_hr=40)], {"X": 80}, "2026-03-04 17:00")
    assert activities.loc["X", "late_earned_date"] == T("2026-03-12 17:00")
    assert (result.planned_duration_wd, result.actual_time_wd) == (days(5), days(3))
    assert (result.es_min_wd, result.es_min_task_code) == (days(9), "X")
    assert result.finish_at_es_min is None
    assert (result.es_max_wd, result.finish_at_es_max) == (days(4), T("2026-03-05 17:00"))


@pytest.mark.oracle("standard")
def test_on_the_plan_start_itself_the_result_is_computed_with_no_time_elapsed():
    """Status date Monday 03-02 08:00, the plan start, nothing started: AT = 0. ESmin = MIN(0, 5) = 0 by A,
    finish 10 - 0 = 10 days later, Friday 03-13 17:00, the plan finish. Nothing started: no ESmax."""
    _, result = measured([A, B], {}, "2026-03-02 08:00")
    assert result.note == ""
    assert result.actual_time_wd == days(0)
    assert (result.es_min_wd, result.es_min_task_code) == (days(0), "A")
    assert result.finish_at_es_min == T("2026-03-13 17:00")
    assert (result.es_max_wd, result.es_max_task_code, result.finish_at_es_max) == (None, "", None)


# ---------------------------------------------------------------------------------------------------------
# Nothing computed
# ---------------------------------------------------------------------------------------------------------


def planned_dates_of_the_update() -> tuple[Snapshot, Baseline]:
    update = file_of([progressed(A, 100), progressed(B, 50)], END_OF_WEEK_2)
    return update, Baseline.planned(update)


def no_activity_in_common() -> tuple[Snapshot, Baseline]:
    baseline = baseline_of([A, B])
    return file_of([progressed(planned("NEW", *WEEK_2), 50)], END_OF_WEEK_2), baseline


def status_date_before_the_plan() -> tuple[Snapshot, Baseline]:
    return update_and_baseline([A, B], {}, "2026-02-27 17:00")


NOT_COMPUTED = [planned_dates_of_the_update, no_activity_in_common, status_date_before_the_plan]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("files", NOT_COMPUTED)
def test_nothing_is_computed_and_the_reason_is_given(files):
    """Three cases: the baseline is the planned dates of the update itself (they move with every
    scheduling until the activity starts); the update holds no activity of the baseline; the status date,
    Friday 02-27 17:00, is before the plan start, Monday 03-02 08:00. Every field is empty but the note,
    no activity is counted as started in the baseline, and the table has no row but its columns."""
    update, baseline = files()
    result = earned_schedule_min_max(update, baseline)
    for field in dataclasses.fields(result):
        if field.name not in ("note", "activities", "started_in_baseline"):
            assert getattr(result, field.name) in (None, ""), field.name
    assert (result.es_min_task_code, result.es_max_task_code) == ("", "")
    assert not result.started_in_baseline
    assert isinstance(result.note, str) and result.note.strip()
    assert result.activities.empty
    assert list(result.activities.columns) == COLUMNS


@pytest.mark.oracle("standard")
def test_each_reason_for_computing_nothing_has_its_own_note():
    notes = {earned_schedule_min_max(*files()).note for files in NOT_COMPUTED}
    assert len(notes) == 3


@pytest.mark.oracle("standard")
def test_with_everything_complete_there_is_an_es_max_and_no_es_min():
    """A and B done a week late, Friday 03-20 17:00 (AT = 15): no activity with PC < 1, so no ESmin.
    ESmax = 10 by B = PD: nothing of the plan is left, no finish."""
    _, result = measured([A, B], {"A": 100, "B": 100}, "2026-03-20 17:00")
    assert (result.es_min_wd, result.es_min_task_code, result.finish_at_es_min) == (None, "", None)
    assert (result.es_max_wd, result.es_max_task_code) == (days(10), "B")
    assert result.finish_at_es_max is None
    assert result.actual_time_wd == days(15)


@pytest.mark.oracle("standard")
def test_with_nothing_started_there_is_an_es_min_and_no_es_max():
    """Wednesday 03-04 12:00 (AT = 2.5), nothing started: no activity with PC > 0, so no ESmax.
    ESmin = MIN(0 + 0, 5 + 0) = 0 by A: EAC(t) = 2.5 + 10 - 0 = 12.5 days, 10 days after the status date:
    Wednesday 03-18 12:00."""
    _, result = measured([A, B], {}, "2026-03-04 12:00")
    assert (result.es_max_wd, result.es_max_task_code, result.finish_at_es_max) == (None, "", None)
    assert (result.es_min_wd, result.es_min_task_code) == (days(0), "A")
    assert result.finish_at_es_min == T("2026-03-18 12:00")
    assert result.note == ""


# ---------------------------------------------------------------------------------------------------------
# Properties, on seeded schedules
# ---------------------------------------------------------------------------------------------------------

SEEDS = range(5)
ONE_CALENDAR = ("C8",)
THREE_CALENDARS = ("C8", "C7D", "C10")
WEEKDAYS = [str(day.date()) for day in pd.bdate_range("2026-03-02", "2026-03-27")]  # four weeks, no holiday
DURATIONS_HR = (0, 4, 8, 12, 20, 40, 60)
FLOATS_HR = (-8, 0, 0, 4, 16, 40)
PERCENTS = (0, 0, 25, 40, 50, 75, 100, 100)  # of every duration above, a whole number of minutes
WORKING_DAY_TOLERANCE = 1e-6  # under a minute of a working day: an ES this close to PD is PD
# The three-calendar schedule of each seed on its C8 project, and once more on another project calendar.
OTHER_PROJECTS = [(0, "C7D"), (1, "C10"), (2, "C7D"), (3, "C10"), (4, "C7D")]
PROJECTS = [*((seed, "C8") for seed in SEEDS), *OTHER_PROJECTS]
DATES_AND_OWN_DAYS = [
    "bl_start",
    "bl_duration_d",
    "pct_complete",
    "earned_date",
    "bl_total_float_d",
    "late_earned_date",
]


def random_tasks(seed: int, calendars: tuple[str, ...]) -> tuple[list[dict], dict[str, float], str]:
    """Six to ten activities and a level of effort planned in March 2026 on ``calendars``, each starting a
    weekday at 08:00, the first one on Monday 03-02; their percentages and a status date in the afternoon."""
    random = Random(seed)
    tasks, percents = [], {}
    for number in range(random.randint(6, 10)):
        code = f"R{number:02d}"
        start = T(f"{WEEKDAYS[0] if number == 0 else random.choice(WEEKDAYS)} 08:00")
        duration_hr = random.choice(DURATIONS_HR)
        calendar = random.choice(calendars)
        finish = calendar_named(calendar).axis().add(start, duration_hr * 60) if duration_hr else start
        dates = (f"{start:%Y-%m-%d %H:%M}", f"{finish:%Y-%m-%d %H:%M}")
        tasks.append(planned(code, *dates, duration_hr, random.choice(FLOATS_HR), clndr_id=calendar))
        percents[code] = random.choice(PERCENTS)
    tasks.append(planned("R99", f"{WEEKDAYS[0]} 08:00", f"{WEEKDAYS[-1]} 17:00", duration_hr=160, task_type="TT_LOE"))
    percents["R99"] = random.choice(PERCENTS)
    return tasks, percents, f"{random.choice(WEEKDAYS)} 15:00"


@cache
def random_case(seed: int, calendars: tuple[str, ...], project_calendar: str = "C8"):
    """The update of ``random_tasks``, its project calendar ``project_calendar``, and their baseline in a
    project on C8, with the table and the result measured on them."""
    tasks, percents, status_date = random_tasks(seed, calendars)
    in_update = [progressed(task, percents[task["task_code"]]) for task in tasks]
    update = file_of(in_update, status_date, **project_on(project_calendar))
    baseline = baseline_of(tasks)
    result = earned_schedule_min_max(update, baseline)
    return update, baseline, result.activities, result


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_es_max_is_at_least_the_es_of_every_started_activity_and_is_one_of_them(seed, calendars):
    _, _, activities, result = random_case(seed, calendars)
    started = activities[activities["pct_complete"] > 0]
    if started.empty:
        assert result.es_max_wd is None
        return
    assert (started["es_wd"] <= result.es_max_wd + 1e-9).all()
    assert started.loc[result.es_max_task_code, "es_wd"] == days(result.es_max_wd)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_es_min_is_at_most_the_late_value_of_every_unfinished_activity_and_is_one_of_them(seed, calendars):
    _, _, activities, result = random_case(seed, calendars)
    unfinished = activities[(activities["pct_complete"] < 100) & activities["late_es_wd"].notna()]
    if unfinished.empty:
        assert result.es_min_wd is None
        return
    assert (unfinished["late_es_wd"] >= result.es_min_wd - 1e-9).all()
    assert unfinished.loc[result.es_min_task_code, "late_es_wd"] == days(result.es_min_wd)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_finish_is_given_only_while_the_es_is_under_the_planned_duration_and_is_after_the_status_date(
    seed, calendars
):
    """PD - ES above zero: a finish, later than the status date. At or past PD, or without an ES: none."""
    update, _, _, result = random_case(seed, calendars)
    for es_wd, finish in (
        (result.es_min_wd, result.finish_at_es_min),
        (result.es_max_wd, result.finish_at_es_max),
    ):
        if es_wd is None or es_wd >= result.planned_duration_wd - WORKING_DAY_TOLERANCE:
            assert finish is None
        else:
            assert finish > update.data_date


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_the_lower_of_es_min_and_es_max_gives_the_later_or_equal_finish(seed, calendars):
    """Equations (1) and (2) differ by the ES alone: EAC(t) falls as the ES rises. Compared where both
    finishes are given."""
    _, _, _, result = random_case(seed, calendars)
    if result.finish_at_es_min is None or result.finish_at_es_max is None:
        return
    if result.es_min_wd <= result.es_max_wd:
        assert result.finish_at_es_min >= result.finish_at_es_max
    if result.es_min_wd >= result.es_max_wd:
        assert result.finish_at_es_min <= result.finish_at_es_max


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("seed", "more_float_hr"), [(0, 4), (1, 24), (2, 4), (3, 24), (4, 4)])
def test_on_the_project_calendar_alone_the_same_float_added_to_every_unfinished_activity_raises_es_min_by_it(
    seed, more_float_hr
):
    """Equation (4): MIN(ES_i + s_i + k) = MIN(ES_i + s_i) + k. Every activity is on C8, the project
    calendar: k hours of float are k / 8 project days."""
    tasks, percents, _ = random_tasks(seed, ONE_CALENDAR)
    update, _, _, result = random_case(seed, ONE_CALENDAR)
    with_more_float = [
        task | {"total_float_hr_cnt": str(int(task["total_float_hr_cnt"]) + more_float_hr)}
        if percents[task["task_code"]] < 100
        else task
        for task in tasks
    ]
    shifted = earned_schedule_min_max(update, baseline_of(with_more_float))
    if result.es_min_wd is None:
        assert shifted.es_min_wd is None
        return
    assert shifted.es_min_wd == days(result.es_min_wd + more_float_hr / 8)
    assert shifted.es_max_wd == result.es_max_wd


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_asking_for_the_level_of_effort_activities_never_gives_fewer_rows(seed, calendars):
    update, baseline, activities, _ = random_case(seed, calendars)
    with_level_of_effort = earned_schedule_min_max(update, baseline, include_level_of_effort=True).activities
    assert len(with_level_of_effort) >= len(activities)
    assert set(activities.index) <= set(with_level_of_effort.index)
    assert "R99" in with_level_of_effort.index and "R99" not in activities.index


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_every_row_on_the_project_calendar_is_equation_3_and_its_late_value_adds_the_float(seed, calendars):
    """For an activity whose baseline calendar is the project calendar, C8, in days of 8 h: ES_i = SD_i +
    PC_i x d_i, SD_i the working time from the plan start to the baseline start; the late value is ES_i +
    s_i. Whatever calendars the other activities are on: they take no part in the count."""
    tasks, _, _ = random_tasks(seed, calendars)
    _, _, activities, result = random_case(seed, calendars)
    on_the_project_calendar = [task["task_code"] for task in tasks if task.get("clndr_id") == "C8"]
    five_days = calendar_named("C8")
    for code, row in activities[activities.index.isin(on_the_project_calendar)].iterrows():
        start_wd = five_days.working_days(result.plan_start, row["bl_start"])
        es_wd = start_wd + row["pct_complete"] / 100 * row["bl_duration_d"]
        assert row["es_wd"] == days(es_wd), code
        assert row["late_es_wd"] == days(es_wd + row["bl_total_float_d"]), code


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("seed", "project_calendar"), PROJECTS)
def test_every_position_is_the_working_time_of_the_project_calendar_from_the_plan_start_to_its_date(
    seed, project_calendar
):
    """Whatever calendar the activity is on, its ES and its late value are the working days of the project
    calendar from the plan start to its earned date and to its late date; PD and AT, the same to the plan
    finish and to the status date."""
    update, _, activities, result = random_case(seed, THREE_CALENDARS, project_calendar)
    calendar = calendar_named(project_calendar)
    for code, row in activities.iterrows():
        assert row["es_wd"] == days(calendar.working_days(result.plan_start, row["earned_date"])), code
        assert row["late_es_wd"] == days(calendar.working_days(result.plan_start, row["late_earned_date"])), code
    assert result.planned_duration_wd == days(calendar.working_days(result.plan_start, result.plan_finish))
    assert result.actual_time_wd == days(calendar.working_days(result.plan_start, update.data_date))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("seed", "project_calendar"), OTHER_PROJECTS)
def test_another_project_calendar_moves_no_date_of_an_activity(seed, project_calendar):
    """The project calendar counts; it places nothing. On a C7D or a C10 project the plan start, the plan
    finish and each activity's earned date, late date, duration and float in its own days are those of the
    C8 project."""
    _, _, activities, result = random_case(seed, THREE_CALENDARS)
    _, _, other_activities, other = random_case(seed, THREE_CALENDARS, project_calendar)
    assert (other.plan_start, other.plan_finish) == (result.plan_start, result.plan_finish)
    pd.testing.assert_frame_equal(
        other_activities.sort_index()[DATES_AND_OWN_DAYS], activities.sort_index()[DATES_AND_OWN_DAYS]
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("seed", "project_calendar"), PROJECTS)
def test_the_finishes_are_equations_1_and_2_counted_from_the_plan_start_on_the_project_calendar(seed, project_calendar):
    """Whatever calendars the activities are on: the working days of the project calendar from the plan
    start to each finish given are AT + PD - ES."""
    _, _, _, result = random_case(seed, THREE_CALENDARS, project_calendar)
    calendar = calendar_named(project_calendar)
    for es_wd, finish in (
        (result.es_min_wd, result.finish_at_es_min),
        (result.es_max_wd, result.finish_at_es_max),
    ):
        if finish is None:
            continue
        expected_wd = result.actual_time_wd + result.planned_duration_wd - es_wd
        assert calendar.working_days(result.plan_start, finish) == days(expected_wd)
