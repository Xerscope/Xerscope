"""Earned Schedule min-max, written from the article alone, before the code.

Ballesteros-Perez, Sanz-Ablanedo, Mora-Melia, Gonzalez-Cruz, Fuentes-Bargues, Pellicer (2019), "Earned
Schedule min-max: Two new EVM metrics for monitoring and controlling projects", Automation in Construction
103:279-290, doi:10.1016/j.autcon.2019.03.016, section 3.3:

    (3) ES_i = SD_i + PC_i x d_i      SD_i the planned start, PC_i the % complete, d_i the planned duration,
                                      "expressed in working days, not in calendar days"
    (4) ESmin = MIN(ES_i + s_i)       over the unfinished activities, PC_i in [0, 1); s_i the baseline slack
    (5) ESmax = MAX(ES_i)             over the started activities, PC_i in (0, 1]
    (1) EAC(t) = AT + PD - ESmin      (2) EAC(t) = AT + PD - ESmax

The article has one calendar and whole days. Here each activity is moved on its own baseline calendar,
and the result is counted in plan time, the time when at least one baseline calendar of the activities
measured works; a plan day is the hours per day of the update's project calendar. Every expected value is
computed by hand in its docstring.

Calendars (tests/xerkit.py): C8 = Monday to Friday 08:00-12:00 and 13:00-17:00, 8 h a day, off on Friday
2026-04-03; C10 = Monday to Friday 08:00-18:00; C7D = every day 08:00-16:00, 8 h a day. The project
calendar is C8 unless said. Week 1 is Monday 2026-03-02 to Friday 03-06, week 2 03-09 to 03-13, week 3
03-16 to 03-20. An instant reached by a move reads as the end of the earlier working period (Friday 17:00,
not Monday 08:00), except the late date of an activity not started, which is a start (Monday 08:00).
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
from xerscope.analysis.earned_schedule_min_max import earned_schedule_min_max
from xerscope.xer import Snapshot
from xerscope.xer.calendar import WorkCalendar

T = pd.Timestamp

MONDAY = "2026-03-02 08:00"  # the status date of every baseline file, and the plan start of most tests
COLUMNS = [
    "bl_start",
    "bl_duration_d",
    "pct_complete",
    "earned_date",
    "es_plan_d",
    "bl_total_float_d",
    "late_earned_date",
    "late_es_plan_d",
]
EXCEL_EPOCH = date(1899, 12, 30)
MONDAY_TO_FRIDAY = range(2, 7)  # P6 numbers the days from 1 = Sunday
C8_PERIODS = [("08:00", "12:00"), ("13:00", "17:00")]


def days(value: float):
    """``value`` plan days, to a millionth of a day."""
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
# Monday to Friday 08:00-16:00 without a break: with C7D, plan time is exactly C7D's.
STRAIGHT = calendar_row("55", "Monday to Friday 08:00-16:00", MONDAY_TO_FRIDAY, periods=[("08:00", "16:00")])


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
    ``content``: what both files hold besides (``calendars``, ``project``)."""
    in_update = [progressed(task, percents.get(task["task_code"], 0)) for task in tasks]
    return file_of(in_update, status_date, **content), baseline_of(tasks, **content)


def measured(tasks: list[dict], percents: dict[str, float], status_date: str, **content):
    """The activity table and the result of ``update_and_baseline``."""
    update, baseline = update_and_baseline(tasks, percents, status_date, **content)
    result = earned_schedule_min_max(update, baseline)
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
    assert activities["es_plan_d"].to_dict() == days({"F1": 3, "F2": 6, "F3": 5, "F4": 7, "F5": 8})
    assert activities["late_es_plan_d"].to_dict() == days({"F1": 3, "F2": 8, "F3": 5, "F4": 8, "F5": 8})
    assert activities["earned_date"].to_dict() == {
        "F1": T("2026-03-04 16:00"),
        "F2": T("2026-03-07 16:00"),
        "F3": T("2026-03-06 16:00"),
        "F4": T("2026-03-08 16:00"),
        "F5": T("2026-03-10 08:00"),
    }
    assert (result.plan_start, result.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-11 16:00"))
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(10), days(6))
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "F3")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7), "F4")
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
    assert activities["es_plan_d"].to_dict() == days({"F1": 3, "F2": 6, "F3": 5, "F4": 7, "F5": 8})
    assert activities["late_es_plan_d"].to_dict() == days({"F1": 3, "F2": 8, "F3": 5, "F4": 8, "F5": 8})
    assert activities["earned_date"].to_dict() == {
        "F1": T("2026-03-04 17:00"),
        "F2": T("2026-03-09 17:00"),
        "F3": T("2026-03-06 17:00"),
        "F4": T("2026-03-10 17:00"),
        "F5": T("2026-03-12 08:00"),
    }
    assert (result.plan_start, result.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-13 17:00"))
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(10), days(6))
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "F3")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7), "F4")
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
    ("percent", "earned_date", "es_plan_d"),
    [
        (0, "2026-03-09 08:00", 5.0),
        (25, "2026-03-10 10:00", 6.25),
        (50, "2026-03-11 12:00", 7.5),
        (100, "2026-03-13 17:00", 10.0),
    ],
)
def test_equation_3_the_planned_start_plus_the_share_of_the_planned_duration_done(percent, earned_date, es_plan_d):
    """A fills week 1, B (40 h = 5 days) starts on day 5, Monday 03-09 08:00. ES_B = 5 + PC x 5:
    - 0 %: 5, B's own start, Monday 03-09 08:00 (no move);
    - 25 %: 6.25, 10 h in: Monday 8 h, Tuesday 2 h -> Tuesday 03-10 10:00;
    - 50 %: 7.5, 20 h in: Wednesday 03-11 12:00, the end of the morning, not 13:00;
    - 100 %: 10, 40 h in: Friday 03-13 17:00, not Monday 03-16 08:00."""
    activities, _ = measured([A, B], {"A": 100, "B": percent}, END_OF_WEEK_2)
    assert activities.loc["B", "earned_date"] == T(earned_date)
    assert activities.loc["B", "es_plan_d"] == days(es_plan_d)
    assert activities.loc["B", "pct_complete"] == percent


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("percent", "earned_date", "es_plan_d"),
    [(50, "2026-03-09 15:00", 5.75), (75, "2026-03-10 09:00", 6.125)],
)
def test_equation_3_with_a_duration_that_is_not_whole_days(percent, earned_date, es_plan_d):
    """X is planned 12 h (1.5 days) from Monday 03-09 08:00 to Tuesday 03-10 12:00, after A's week 1.
    50 %: 6 h in, Monday 08:00-12:00 then 13:00-15:00 -> Monday 15:00; ES = 5 + 6 / 8 = 5.75.
    75 %: 9 h in, Monday's 8 h and Tuesday's first -> Tuesday 09:00; ES = 5 + 9 / 8 = 6.125."""
    half_days = planned("X", "2026-03-09 08:00", "2026-03-10 12:00", duration_hr=12)
    activities, _ = measured([A, half_days], {"A": 100, "X": percent}, END_OF_WEEK_2)
    assert activities.loc["X", "bl_duration_d"] == 1.5
    assert activities.loc["X", "earned_date"] == T(earned_date)
    assert activities.loc["X", "es_plan_d"] == days(es_plan_d)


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
    assert (row["earned_date"], row["es_plan_d"]) == (T("2026-03-11 12:00"), days(7.5))
    assert (row["late_earned_date"], row["late_es_plan_d"]) == (T("2026-03-13 12:00"), days(9.5))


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
    assert activities.loc["B", "late_es_plan_d"] == days(8.25)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(8.25), "B")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(6.25), "B")


@pytest.mark.oracle("standard")
def test_equation_4_leaves_out_a_complete_activity_whose_value_is_the_lowest():
    """A done: ES_A + s_A = 5 + 0 = 5. B at 50 %: 7.5 + 0. PC_A = 1 is outside [0, 1): ESmin = 7.5 by B, not 5."""
    activities, result = measured([A, B], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["A", "late_es_plan_d"] == days(5)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(7.5), "B")


@pytest.mark.oracle("standard")
def test_equation_4_takes_an_activity_that_is_not_started():
    """A done, B (week 2) at 50 %: 7.5. N (week 2, slack 8 h) not started: PC = 0 is inside [0, 1), ES_N = 5,
    ES_N + s_N = 6: its late start, Tuesday 03-10 08:00 (a start: not Monday 17:00). ESmin = 6 by N."""
    late_starter = planned("N", *WEEK_2, float_hr=8)
    activities, result = measured([A, B, late_starter], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["N", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["N", "late_earned_date"] == T("2026-03-10 08:00")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(6), "N")


@pytest.mark.oracle("standard")
def test_a_negative_baseline_float_moves_the_late_date_of_a_started_activity_earlier():
    """A done, B (week 2, total float -16 h) at 50 %: ES_B = 7.5, Wednesday 03-11 12:00. 16 h earlier:
    Wednesday morning 4 h, Tuesday 8 h, Monday afternoon 4 h -> Monday 13:00, which reads as the end of the
    morning, Monday 03-09 12:00. Late value 7.5 - 2 = 5.5 = ESmin; ESmax stays 7.5."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=-16)], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["B", "bl_total_float_d"] == -2
    assert activities.loc["B", "late_earned_date"] == T("2026-03-09 12:00")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5.5), "B")
    assert result.es_max_plan_d == days(7.5)


@pytest.mark.oracle("standard")
def test_a_negative_baseline_float_moves_the_late_start_of_an_activity_not_started_earlier():
    """A done, B (week 2, total float -16 h) not started: ES_B = 5, Monday 03-09 08:00. 16 h earlier is the
    start of Thursday 03-05 (a start: 08:00, not Wednesday 17:00). Late value 5 - 2 = 3 = ESmin."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=-16)], {"A": 100}, END_OF_WEEK_2)
    assert activities.loc["B", "late_earned_date"] == T("2026-03-05 08:00")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(3), "B")


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_float_has_no_late_value_and_cannot_set_es_min():
    """A done. B (week 2, baseline float blank) at 50 %: ES_B = 7.5, no late date. C (week 3) not started:
    10 + 0 = 10. ESmin = 10 by C, though B is less advanced; ESmax = 7.5 by B, which needs no float."""
    activities, result = measured([A, planned("B", *WEEK_2, float_hr=""), C], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert pd.isna(activities.loc["B", "bl_total_float_d"])
    assert pd.isna(activities.loc["B", "late_earned_date"])
    assert math.isnan(activities.loc["B", "late_es_plan_d"])
    assert activities.loc["B", "es_plan_d"] == days(7.5)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(10), "C")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7.5), "B")


@pytest.mark.oracle("standard")
def test_without_any_baseline_float_on_the_unfinished_activities_there_is_no_es_min():
    """A done, B (baseline float blank) at 50 %: no unfinished activity has a late value. ESmin is not
    given; ESmax = 7.5 by B, and its finish 2.5 days after Friday 03-13 17:00: Wednesday 03-18 12:00."""
    _, result = measured([A, planned("B", *WEEK_2, float_hr="")], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert (result.es_min_plan_d, result.es_min_task_code, result.finish_at_es_min) == (None, "", None)
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7.5), "B")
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
    assert activities.loc["C", "es_plan_d"] == days(10)
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(2.5), "A")


@pytest.mark.oracle("standard")
def test_equation_5_takes_a_complete_activity():
    """A done: ES_A = 5, PC_A = 1 is inside (0, 1]. B not started. ESmax = 5 by A; ESmin = 5 + 0 by B."""
    _, result = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(5), "A")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "B")


# ---------------------------------------------------------------------------------------------------------
# The boundary rule
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_a_late_date_on_a_weekend_boundary_is_friday_evening_once_started_and_monday_morning_before():
    """Both planned Monday 03-02 08:00, 40 h, on C8, and both 40 working hours late-dated:
    - Y at 50 % with 20 h of float: earned Wednesday 03-04 12:00, late 20 h later, the end of Friday 03-06;
    - X not started with 40 h of float: its late start, 40 h after Monday 08:00: Monday 03-09 08:00.
    On C8 alone no time is worked between the two: both are 5 plan days."""
    started = planned("Y", *WEEK_1, float_hr=20)
    not_started = planned("X", *WEEK_1, float_hr=40)
    activities, _ = measured([started, not_started], {"Y": 50}, "2026-03-04 12:00")
    assert activities.loc["Y", "late_earned_date"] == T("2026-03-06 17:00")
    assert activities.loc["X", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities.loc[["X", "Y"], "late_es_plan_d"].tolist() == days([5, 5])


@pytest.mark.oracle("standard")
def test_without_progress_and_without_float_the_earned_and_late_dates_are_the_baseline_start():
    """B not started, float 0: nothing moves. Both dates are B's baseline start, Monday 03-09 08:00, 5 days
    after the plan start (not Friday 03-06 17:00, the end of the period before)."""
    activities, _ = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert activities.loc["B", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["B", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["B", ["es_plan_d", "late_es_plan_d"]].tolist() == days([5, 5])


@pytest.mark.oracle("standard")
def test_a_complete_activity_without_float_has_its_late_date_on_its_earned_date():
    """A done, float 0 in the baseline: earned Friday 03-06 17:00, and the late date is the same instant."""
    activities, _ = measured([A, B], {"A": 100}, END_OF_WEEK_2)
    assert activities.loc["A", "earned_date"] == T("2026-03-06 17:00")
    assert activities.loc["A", "late_earned_date"] == T("2026-03-06 17:00")


# ---------------------------------------------------------------------------------------------------------
# Calendars
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_an_activity_on_a_weather_calendar_skips_the_days_it_does_not_work():
    """W, alone, on a calendar off every Wednesday: 40 h from Monday 03-02 08:00 are Monday, Tuesday,
    Thursday, Friday and Monday 03-09 (17:00). At 60 %: 24 h in, Monday, Tuesday, Thursday -> Thursday 03-05
    17:00 (Wednesday 17:00 on C8). Plan time is W's calendar: ES = 0 + 0.6 x 5 = 3 days, PD = 5.
    Status date Thursday 03-05 17:00: AT = 3 (Wednesday is no plan time). W is on its plan: both finishes
    are 5 - 3 = 2 days later, Friday and Monday -> Monday 03-09 17:00, the plan finish."""
    weather_task = planned("W", "2026-03-02 08:00", "2026-03-09 17:00", clndr_id="33")
    activities, result = measured([weather_task], {"W": 60}, "2026-03-05 17:00", calendars=[WEATHER])
    assert activities.loc["W", "earned_date"] == T("2026-03-05 17:00")
    assert activities.loc["W", "es_plan_d"] == days(3)
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(5), days(3))
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-09 17:00")


@pytest.mark.oracle("standard")
def test_two_activities_with_the_same_start_duration_and_percentage_on_two_calendars_earn_different_dates():
    """E on C8 and W on the calendar off on Wednesday, both 40 h from Monday 03-02 08:00, both at 60 %
    (24 h). E: Monday to Wednesday -> Wednesday 03-04 17:00. W: Monday, Tuesday, Thursday -> Thursday 03-05
    17:00. Plan time is the time one of them works, C8's: ES_E = 3, ES_W = 4 (Wednesday counts).
    The plan ends with W, Monday 03-09 17:00: PD = 6. Status date Thursday 03-05 17:00: AT = 4.
    ESmin = 3 by E, finish 6 - 3 = 3 days later: Tuesday 03-10 17:00. ESmax = 4 by W, finish 2 days later:
    Monday 03-09 17:00, the plan finish (W is on its plan)."""
    five_day_task = planned("E", *WEEK_1)
    weather_task = planned("W", "2026-03-02 08:00", "2026-03-09 17:00", clndr_id="33")
    activities, result = measured(
        [five_day_task, weather_task], {"E": 60, "W": 60}, "2026-03-05 17:00", calendars=[WEATHER]
    )
    assert activities.loc["E", "earned_date"] == T("2026-03-04 17:00")
    assert activities.loc["W", "earned_date"] == T("2026-03-05 17:00")
    assert activities["es_plan_d"].to_dict() == days({"E": 3, "W": 4})
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(6), days(4))
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(3), "E")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(4), "W")
    assert result.finish_at_es_min == T("2026-03-10 17:00")
    assert result.finish_at_es_max == T("2026-03-09 17:00")


@pytest.mark.oracle("standard")
def test_the_earned_date_skips_a_holiday_of_the_activity_calendar():
    """H on C8, 40 h from Wednesday 04-01 08:00; Friday 04-03 is a holiday of C8: Wednesday, Thursday,
    Monday 04-06, Tuesday, Wednesday 04-08 (17:00). At 60 %: 24 h in, Wednesday, Thursday, Monday -> Monday
    04-06 17:00 (Friday 04-03 17:00 without the holiday). ES = 3 days. Status date Monday 04-06 17:00:
    AT = 3, PD = 5, finishes 2 days later: Wednesday 04-08 17:00."""
    over_the_holiday = planned("H", "2026-04-01 08:00", "2026-04-08 17:00")
    activities, result = measured([over_the_holiday], {"H": 60}, "2026-04-06 17:00")
    assert activities.loc["H", "earned_date"] == T("2026-04-06 17:00")
    assert activities.loc["H", "es_plan_d"] == days(3)
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(5), days(3))
    assert result.finish_at_es_min == T("2026-04-08 17:00")


@pytest.mark.oracle("standard")
def test_the_earned_date_skips_a_christmas_shutdown_of_the_activity_calendar():
    """X, alone, on a calendar closed from Thursday 2026-12-24 to Friday 2027-01-01: 80 h from Monday 12-21
    08:00 are 12-21 to 12-23 (24 h), 01-04 to 01-08 (40 h), 01-11 and 01-12 (16 h) -> Tuesday 2027-01-12
    17:00. At 50 %: 40 h in, the three days before the shutdown and Monday 01-04, Tuesday 01-05 -> Tuesday
    2027-01-05 17:00. Plan time is X's calendar: ES = 0.5 x 10 = 5, PD = 10; status date Tuesday 01-05
    17:00: AT = 5. On its plan: the finishes are the plan finish."""
    over_christmas = planned("X", "2026-12-21 08:00", "2027-01-12 17:00", duration_hr=80, clndr_id="44")
    activities, result = measured([over_christmas], {"X": 50}, "2027-01-05 17:00", calendars=[SHUTDOWN])
    assert activities.loc["X", "earned_date"] == T("2027-01-05 17:00")
    assert activities.loc["X", "es_plan_d"] == days(5)
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(10), days(5))
    assert result.finish_at_es_min == result.finish_at_es_max == T("2027-01-12 17:00")


@pytest.mark.oracle("standard")
def test_a_shutdown_one_crew_works_through_is_plan_time():
    """X as above, and Y on C8 (no shutdown), 80 h from Monday 12-21 08:00 to Friday 2027-01-01 17:00, both
    at 50 % (40 h). Y: Friday 12-25 17:00. X: Tuesday 2027-01-05 17:00.
    Plan time is C8's, Y working through the shutdown: ES_Y = 5; ES_X = 12 (12-21 to 12-25, 12-28 to 01-01,
    01-04, 01-05). PD to Tuesday 01-12 17:00 = 17 days; status date Tuesday 01-05 17:00: AT = 12.
    ESmax = 12 by X: finish 5 days later, Tuesday 01-12 17:00 (X is on its plan). ESmin = 5 by Y: finish 12
    days later, 01-06 to 01-08 (3), 01-11 to 01-15 (8), 01-18 to 01-21 (12): Thursday 2027-01-21 17:00."""
    over_christmas = planned("X", "2026-12-21 08:00", "2027-01-12 17:00", duration_hr=80, clndr_id="44")
    through_christmas = planned("Y", "2026-12-21 08:00", "2027-01-01 17:00", duration_hr=80)
    activities, result = measured(
        [over_christmas, through_christmas], {"X": 50, "Y": 50}, "2027-01-05 17:00", calendars=[SHUTDOWN]
    )
    assert activities.loc["Y", "earned_date"] == T("2026-12-25 17:00")
    assert activities.loc["X", "earned_date"] == T("2027-01-05 17:00")
    assert activities["es_plan_d"].to_dict() == days({"X": 12, "Y": 5})
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(17), days(12))
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "Y")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(12), "X")
    assert result.finish_at_es_min == T("2027-01-21 17:00")
    assert result.finish_at_es_max == T("2027-01-12 17:00")


@pytest.mark.oracle("standard")
def test_the_calendar_is_the_one_the_baseline_file_gives_the_activity():
    """In the baseline W is on calendar 33, off on Wednesday. In the update W was moved to C8, and the
    update's own calendar 33 works Monday to Friday. The baseline's file is read: 60 % of 40 h from Monday
    03-02 08:00 skips Wednesday -> Thursday 03-05 17:00 (Wednesday 03-04 17:00 on either calendar of the
    update), and Wednesday is no plan time: ES = 3, AT = 3 on Thursday 17:00."""
    weather_task = planned("W", "2026-03-02 08:00", "2026-03-09 17:00", clndr_id="33")
    baseline = baseline_of([weather_task], calendars=[WEATHER])
    every_weekday = calendar_row("33", "Monday to Friday", MONDAY_TO_FRIDAY)
    moved_to_c8 = progressed(weather_task, 60) | {"clndr_id": "C8"}
    update = file_of([moved_to_c8], "2026-03-05 17:00", calendars=[every_weekday])
    result = earned_schedule_min_max(update, baseline)
    activities = result.activities
    assert activities.loc["W", "earned_date"] == T("2026-03-05 17:00")
    assert activities.loc["W", "es_plan_d"] == days(3)
    assert result.actual_time_plan_d == days(3)


@pytest.mark.oracle("standard")
def test_plan_days_count_the_weekend_a_seven_day_crew_works():
    """S on C7D (08:00-16:00 every day), 56 h from Monday 03-02 08:00 to Sunday 03-08 16:00, done. N on C8,
    week 2, not started. Plan time is the time C7D or C8 works: Monday to Friday 08:00-17:00 (C7D works
    through C8's lunch break, C8 from 16:00 to 17:00), 9 h; Saturday and Sunday 08:00-16:00, 8 h.
    A plan day is 8 h (project calendar C8).
    ES_S: to Sunday 03-08 16:00 = 5 x 9 + 2 x 8 = 61 h = 7.625 plan days.
    ES_N: to its start, Monday 03-09 08:00 = the same 61 h = 7.625 (5 on C8 alone).
    PD to Friday 03-13 17:00 = 61 + 45 = 106 h = 13.25. Status date Monday 03-09 08:00: AT = 7.625."""
    weekend_crew = planned("S", "2026-03-02 08:00", "2026-03-08 16:00", duration_hr=56, clndr_id="C7D")
    next_week = planned("N", *WEEK_2)
    activities, result = measured([weekend_crew, next_week], {"S": 100}, "2026-03-09 08:00")
    assert activities.loc["S", "earned_date"] == T("2026-03-08 16:00")
    assert activities["es_plan_d"].to_dict() == days({"S": 7.625, "N": 7.625})
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(13.25), days(7.625))
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7.625), "S")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(7.625), "N")


@pytest.mark.oracle("standard")
def test_with_a_weekend_crew_the_late_start_on_monday_is_two_plan_days_after_the_late_date_on_friday():
    """X and Y on a Monday-to-Friday calendar 08:00-16:00, both planned 40 h from Monday 03-02 08:00, next
    to S on C7D (56 h, Monday 03-02 08:00 to Sunday 03-08 16:00): plan time is C7D's, 8 h every day.
    - Y at 50 % with 20 h of float: earned Wednesday 03-04 12:00 (2.5 days), late 20 h later at the end of
      Friday 03-06, 16:00: 5 plan days;
    - X not started with 40 h of float: late start Monday 03-09 08:00, after the weekend S works: 7 plan days.
    Both are 40 working hours of their own calendar after Monday 08:00; in plan time they are 2 days apart.
    S at 50 %: 28 h in, Thursday 03-05 12:00, 3.5 days. ESmin = MIN(3.5, 5, 7) = 3.5 by S."""
    started = planned("Y", "2026-03-02 08:00", "2026-03-06 16:00", float_hr=20, clndr_id="55")
    not_started = planned("X", "2026-03-02 08:00", "2026-03-06 16:00", float_hr=40, clndr_id="55")
    weekend_crew = planned("S", "2026-03-02 08:00", "2026-03-08 16:00", duration_hr=56, clndr_id="C7D")
    activities, result = measured(
        [started, not_started, weekend_crew], {"Y": 50, "S": 50}, "2026-03-04 12:00", calendars=[STRAIGHT]
    )
    assert activities.loc["Y", "late_earned_date"] == T("2026-03-06 16:00")
    assert activities.loc["X", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities["late_es_plan_d"].to_dict() == days({"S": 3.5, "Y": 5, "X": 7})
    assert activities["es_plan_d"].to_dict() == days({"S": 3.5, "Y": 2.5, "X": 0})
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(3.5), "S")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("update_calendar", "baseline_calendar", "plan_day_hr"), [("C10", "C8", 10), ("C8", "C10", 8), ("C8", "C8", 8)]
)
def test_a_plan_day_is_the_hours_per_day_of_the_project_calendar_of_the_update(
    update_calendar, baseline_calendar, plan_day_hr
):
    """A done, B at 50 %, both on C8; status date Friday 03-13 17:00. In hours of plan time: ES_B = 60 h,
    PD = AT = 80 h. The project calendar of the update gives the day: on C10 (10 h a day) ES = 6, PD = AT
    = 8 plan days; on C8 7.5 and 10. The baseline's project calendar is not read.
    The finish is the same date either way: 20 h after Friday 03-13 17:00 -> Wednesday 03-18 12:00."""
    baseline = baseline_of([A, B], project={"clndr_id": baseline_calendar})
    in_update = [progressed(A, 100), progressed(B, 50)]
    update = file_of(in_update, END_OF_WEEK_2, project={"clndr_id": update_calendar})
    result = earned_schedule_min_max(update, baseline)
    assert result.es_min_plan_d == result.es_max_plan_d == days(60 / plan_day_hr)
    assert result.planned_duration_plan_d == result.actual_time_plan_d == days(80 / plan_day_hr)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-18 12:00")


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
    assert result.planned_duration_plan_d == days(10)
    assert activities.loc["B", "es_plan_d"] == days(5)


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_start_is_not_measured():
    """U has no date at all in the baseline. It is 50 % done in the update: no row; ESmax = 5 by A (done)."""
    undated = planned("U", "", "")
    activities, result = measured([A, B, undated], {"A": 100, "U": 50}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["A", "B"]
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(5), "A")


@pytest.mark.oracle("standard")
def test_an_activity_without_baseline_duration_is_not_measured_and_does_not_open_the_plan():
    """V starts the week before week 1 (Monday 02-23) but its baseline duration is blank: no row, and the
    plan still starts with A, Monday 03-02 08:00. ESmin = 5 by B (not started), not V's."""
    no_duration = planned("V", "2026-02-23 08:00", "2026-02-27 17:00", duration_hr="")
    activities, result = measured([A, B, no_duration], {"A": 100, "V": 50}, END_OF_WEEK_2)
    assert activities.index.tolist() == ["A", "B"]
    assert result.plan_start == T("2026-03-02 08:00")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "B")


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
    assert activities.loc["R", "es_plan_d"] == days(14.5)
    assert result.plan_finish == T("2026-03-18 08:00")
    assert result.planned_duration_plan_d == days(12)
    assert (result.es_max_plan_d, result.es_max_task_code, result.finish_at_es_max) == (days(14.5), "R", None)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "B")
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
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(10), "M")


@pytest.mark.oracle("standard")
def test_a_start_milestone_not_reached_is_measured_and_can_set_es_min():
    """K, start milestone planned Monday 03-09 08:00 with 8 h of float, not reached: ES_K = 5, late start
    Tuesday 03-10 08:00, 6. A done, B at 50 %: 7.5. ESmin = 6 by K."""
    milestone = planned("K", "2026-03-09 08:00", "2026-03-09 08:00", duration_hr=0, float_hr=8, **SM)
    activities, result = measured([A, B, milestone], {"A": 100, "B": 50}, END_OF_WEEK_2)
    assert activities.loc["K", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["K", "late_earned_date"] == T("2026-03-10 08:00")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(6), "K")


@pytest.mark.oracle("standard")
def test_a_start_milestone_reached_without_float_keeps_its_baseline_start_as_earned_and_late_date():
    """K, start milestone planned Monday 03-09 08:00, float 0, reached: duration 0, nothing moves, and with
    no float the late date is the same instant: both Monday 03-09 08:00 as the baseline writes it, not
    Friday 03-06 17:00. ES_K = 5 = its late value."""
    milestone = planned("K", "2026-03-09 08:00", "2026-03-09 08:00", duration_hr=0, **SM)
    activities, _ = measured([A, B, milestone], {"A": 100, "K": 100}, END_OF_WEEK_2)
    assert activities.loc["K", "earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["K", "late_earned_date"] == T("2026-03-09 08:00")
    assert activities.loc["K", ["es_plan_d", "late_es_plan_d"]].tolist() == days([5, 5])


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
    assert (without.es_min_plan_d, without.es_min_task_code) == (days(7.5), "B")
    assert without.finish_at_es_min == T("2026-03-18 12:00")
    included = earned_schedule_min_max(update, baseline, include_level_of_effort=True)
    assert included.activities.index.tolist() == ["L", "A", "B"]
    assert (included.es_min_plan_d, included.es_min_task_code) == (days(1), "L")
    assert included.finish_at_es_min == T("2026-03-26 17:00")
    assert (without.es_max_task_code, included.es_max_task_code) == ("B", "B")


@pytest.mark.oracle("standard")
def test_a_level_of_effort_left_out_gives_the_plan_neither_its_dates_nor_its_calendar():
    """L, level of effort on C7D from Saturday 02-28 08:00 to Sunday 03-15 16:00 (16 days, 128 h), around A
    (week 1, done) and B (week 2, not started), status date Friday 03-13 17:00.
    Left out: the plan is A and B's, Monday 03-02 08:00 to Friday 03-13 17:00 on C8: PD = 10, ES_B = 5.
    Asked for: the plan opens Saturday 02-28 08:00 and ends Sunday 03-15 16:00, and plan time is the time
    C8 or C7D works: three weekends of 16 h and ten weekdays of 9 h (08:00-17:00) = 138 h = 17.25 plan days.
    ES_B, to Monday 03-09 08:00: 16 + 45 + 16 = 77 h = 9.625."""
    around = planned("L", "2026-02-28 08:00", "2026-03-15 16:00", duration_hr=128, task_type="TT_LOE", clndr_id="C7D")
    update, baseline = update_and_baseline([A, B, around], {"A": 100}, END_OF_WEEK_2)
    without = earned_schedule_min_max(update, baseline)
    assert (without.plan_start, without.plan_finish) == (T("2026-03-02 08:00"), T("2026-03-13 17:00"))
    assert without.planned_duration_plan_d == days(10)
    assert without.activities.loc["B", "es_plan_d"] == days(5)
    included = earned_schedule_min_max(update, baseline, include_level_of_effort=True)
    assert (included.plan_start, included.plan_finish) == (T("2026-02-28 08:00"), T("2026-03-15 16:00"))
    assert included.planned_duration_plan_d == days(17.25)
    assert included.activities.loc["B", "es_plan_d"] == days(9.625)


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
    assert (row["earned_date"], row["es_plan_d"]) == (T("2026-03-10 10:00"), days(6.25))


@pytest.mark.oracle("standard")
def test_the_physical_percent_complete_is_read_on_a_physical_type_activity():
    """B, % complete type Physical, 70 % entered, though 30 h are left of 40 (25 % by duration).
    ES_B = 5 + 0.7 x 5 = 8.5: 28 h in, Monday to Wednesday and Thursday morning -> Thursday 03-12 12:00."""
    baseline = baseline_of([A, B])
    by_physical = in_progress(B, complete_pct_type="CP_Phys", remain_drtn_hr_cnt="30", phys_complete_pct="70")
    update = file_of([progressed(A, 100), by_physical], END_OF_WEEK_2)
    row = earned_schedule_min_max(update, baseline).activities.loc["B"]
    assert row["pct_complete"] == 70
    assert (row["earned_date"], row["es_plan_d"]) == (T("2026-03-12 12:00"), days(8.5))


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
    assert (row["earned_date"], row["es_plan_d"]) == (T("2026-03-10 10:00"), days(6.25))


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
    assert activities.loc["B", "late_es_plan_d"] == days(10)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(11), "C")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(10), "B")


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
    assert result.activities.loc["B", "es_plan_d"] == days(10)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(11), "C")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(10), "B")


# ---------------------------------------------------------------------------------------------------------
# Ties and the table
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("started_code", "not_started_code"), [("K20", "K30"), ("K30", "K20")])
def test_on_a_tie_the_first_activity_id_in_text_order_sets_es_min(started_code, not_started_code):
    """Two activities planned 40 h from Monday 03-02 08:00 on C8: one at 50 % with 20 h of float (late date
    Friday 03-06 17:00), one not started with 40 h of float (late start Monday 03-09 08:00). No time is
    worked between the two dates: both are 5 plan days. K20 sets ESmin, whichever of the two it is and
    though the file lists K30 first. Only the started one has an ES for ESmax: 2.5."""
    started = planned(started_code, *WEEK_1, float_hr=20)
    not_started = planned(not_started_code, *WEEK_1, float_hr=40)
    tasks = sorted([started, not_started], key=lambda task: task["task_code"], reverse=True)
    _, result = measured(tasks, {started_code: 50}, "2026-03-04 12:00")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(5), "K20")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(2.5), started_code)


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("first", "second"), [("K20", "K30"), ("K10", "K9")])
def test_on_a_tie_the_first_activity_id_in_text_order_sets_es_max(first, second):
    """Two activities in week 2, both at 50 %: ES = 7.5 for both; the file lists ``second`` first. ESmax =
    7.5 by ``first``, the first of the two as text compares: K20 before K30, and K10 before K9 ("1" is
    before "9"). ``first`` has 8 h of float and ``second`` none: late values 8.5 and 7.5, ESmin by ``second``."""
    tasks = [A, planned(second, *WEEK_2), planned(first, *WEEK_2, float_hr=8)]
    _, result = measured(tasks, {"A": 100, first: 50, second: 50}, END_OF_WEEK_2)
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7.5), first)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(7.5), second)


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
    assert activities["late_es_plan_d"].tolist()[:4] == days([5, 5, 5, 7.5])
    assert activities["late_es_plan_d"].isna().tolist() == [False, False, False, False, True, True]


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
    assert (row["earned_date"], row["es_plan_d"]) == (T("2026-03-10 10:00"), days(6.25))
    assert (row["bl_total_float_d"], row["late_earned_date"]) == (2, T("2026-03-12 10:00"))
    assert row["late_es_plan_d"] == days(8.25)
    assert activities.loc["A", "pct_complete"] == 100


@pytest.mark.oracle("standard")
def test_the_duration_and_the_float_are_shown_in_days_of_the_activity_calendar_and_the_es_in_plan_days():
    """X, alone, on C10 (Monday to Friday 08:00-18:00, 10 h a day): 40 h from Monday 03-02 08:00 to Thursday
    03-05 18:00, total float 20 h. In days of C10: duration 4, float 2. The project calendar is C8: a plan
    day is 8 h, and plan time is C10's.
    At 50 %: 20 h in, Tuesday 03-03 18:00: ES = 20 h = 2.5 plan days (2 days of C10). Late date 20 h later,
    Thursday 03-05 18:00: 40 h = 5 plan days. PD = 40 h = 5 plan days.
    Status date Tuesday 03-03 18:00: AT = 2.5. ESmax = 2.5: finish 2.5 plan days = 20 h later, Thursday 03-05
    18:00. ESmin = 5 = PD: no finish."""
    ten_hour_task = planned("X", "2026-03-02 08:00", "2026-03-05 18:00", float_hr=20, clndr_id="C10")
    activities, result = measured([ten_hour_task], {"X": 50}, "2026-03-03 18:00")
    row = activities.loc["X"]
    assert (row["bl_duration_d"], row["bl_total_float_d"]) == (days(4), days(2))
    assert (row["earned_date"], row["es_plan_d"]) == (T("2026-03-03 18:00"), days(2.5))
    assert (row["late_earned_date"], row["late_es_plan_d"]) == (T("2026-03-05 18:00"), days(5))
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(5), days(2.5))
    assert (result.es_max_plan_d, result.finish_at_es_max) == (days(2.5), T("2026-03-05 18:00"))
    assert (result.es_min_plan_d, result.finish_at_es_min) == (days(5), None)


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
    assert activities.loc["B", "es_plan_d"] == days(7.5)
    assert pd.isna(activities.loc["B", "late_earned_date"])
    assert math.isnan(activities.loc["B", "late_es_plan_d"])
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(10), "C")
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(7.5), "B")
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
    assert math.isnan(activities.loc["X", "es_plan_d"]) and math.isnan(activities.loc["X", "late_es_plan_d"])
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(6.25), "B")
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(6.25), "B")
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
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(10), days(10))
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
    assert result.actual_time_plan_d == days(7.25)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-16 17:00")


@pytest.mark.oracle("standard")
def test_with_one_hour_of_the_plan_left_the_finish_is_one_hour_after_the_status_date():
    """A done, B at 97.5 %: 39 h in, Friday 03-13 16:00, ES_B = 9.875. PD - ES = 0.125 day = 1 h, above zero:
    1 h after the status date, Friday 03-13 17:00, is Monday 03-16 09:00."""
    activities, result = measured([A, B], {"A": 100, "B": 97.5}, END_OF_WEEK_2)
    assert activities.loc["B", "earned_date"] == T("2026-03-13 16:00")
    assert result.es_min_plan_d == result.es_max_plan_d == days(9.875)
    assert result.finish_at_es_min == result.finish_at_es_max == T("2026-03-16 09:00")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("status_date", ["2026-03-13 17:00", "2026-03-14 10:00", "2026-03-18 12:00"])
def test_with_everything_earned_es_max_is_the_planned_duration_and_no_finish_is_given(status_date):
    """A and B done: ESmax = 10 = PD by B. PD - ES = 0: nothing of the plan is left, no finish is given,
    whether the status date is the planned finish (Friday 03-13 17:00), a Saturday or a later day.
    No unfinished activity: no ESmin."""
    _, result = measured([A, B], {"A": 100, "B": 100}, status_date)
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(10), "B")
    assert result.finish_at_es_max is None
    assert (result.es_min_plan_d, result.es_min_task_code, result.finish_at_es_min) == (None, "", None)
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
    assert (result.planned_duration_plan_d, result.actual_time_plan_d) == (days(5), days(3))
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(9), "X")
    assert result.finish_at_es_min is None
    assert (result.es_max_plan_d, result.finish_at_es_max) == (days(4), T("2026-03-05 17:00"))


@pytest.mark.oracle("standard")
def test_on_the_plan_start_itself_the_result_is_computed_with_no_time_elapsed():
    """Status date Monday 03-02 08:00, the plan start, nothing started: AT = 0. ESmin = MIN(0, 5) = 0 by A,
    finish 10 - 0 = 10 days later, Friday 03-13 17:00, the plan finish. Nothing started: no ESmax."""
    _, result = measured([A, B], {}, "2026-03-02 08:00")
    assert result.note == ""
    assert result.actual_time_plan_d == days(0)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(0), "A")
    assert result.finish_at_es_min == T("2026-03-13 17:00")
    assert (result.es_max_plan_d, result.es_max_task_code, result.finish_at_es_max) == (None, "", None)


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
    assert (result.es_min_plan_d, result.es_min_task_code, result.finish_at_es_min) == (None, "", None)
    assert (result.es_max_plan_d, result.es_max_task_code) == (days(10), "B")
    assert result.finish_at_es_max is None
    assert result.actual_time_plan_d == days(15)


@pytest.mark.oracle("standard")
def test_with_nothing_started_there_is_an_es_min_and_no_es_max():
    """Wednesday 03-04 12:00 (AT = 2.5), nothing started: no activity with PC > 0, so no ESmax.
    ESmin = MIN(0 + 0, 5 + 0) = 0 by A: EAC(t) = 2.5 + 10 - 0 = 12.5 days, 10 days after the status date:
    Wednesday 03-18 12:00."""
    _, result = measured([A, B], {}, "2026-03-04 12:00")
    assert (result.es_max_plan_d, result.es_max_task_code, result.finish_at_es_max) == (None, "", None)
    assert (result.es_min_plan_d, result.es_min_task_code) == (days(0), "A")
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
PLAN_DAY_TOLERANCE = 1e-6  # under a minute of a plan day: an ES this close to PD is PD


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
def random_case(seed: int, calendars: tuple[str, ...]):
    """The update and the baseline of ``random_tasks``, with the table and the result measured on them."""
    tasks, percents, status_date = random_tasks(seed, calendars)
    update, baseline = update_and_baseline(tasks, percents, status_date)
    result = earned_schedule_min_max(update, baseline)
    return update, baseline, result.activities, result


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_es_max_is_at_least_the_es_of_every_started_activity_and_is_one_of_them(seed, calendars):
    _, _, activities, result = random_case(seed, calendars)
    started = activities[activities["pct_complete"] > 0]
    if started.empty:
        assert result.es_max_plan_d is None
        return
    assert (started["es_plan_d"] <= result.es_max_plan_d + 1e-9).all()
    assert started.loc[result.es_max_task_code, "es_plan_d"] == days(result.es_max_plan_d)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_es_min_is_at_most_the_late_value_of_every_unfinished_activity_and_is_one_of_them(seed, calendars):
    _, _, activities, result = random_case(seed, calendars)
    unfinished = activities[(activities["pct_complete"] < 100) & activities["late_es_plan_d"].notna()]
    if unfinished.empty:
        assert result.es_min_plan_d is None
        return
    assert (unfinished["late_es_plan_d"] >= result.es_min_plan_d - 1e-9).all()
    assert unfinished.loc[result.es_min_task_code, "late_es_plan_d"] == days(result.es_min_plan_d)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("calendars", [ONE_CALENDAR, THREE_CALENDARS])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_finish_is_given_only_while_the_es_is_under_the_planned_duration_and_is_after_the_status_date(
    seed, calendars
):
    """PD - ES above zero: a finish, later than the status date. At or past PD, or without an ES: none."""
    update, _, _, result = random_case(seed, calendars)
    for es_plan_d, finish in (
        (result.es_min_plan_d, result.finish_at_es_min),
        (result.es_max_plan_d, result.finish_at_es_max),
    ):
        if es_plan_d is None or es_plan_d >= result.planned_duration_plan_d - PLAN_DAY_TOLERANCE:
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
    if result.es_min_plan_d <= result.es_max_plan_d:
        assert result.finish_at_es_min >= result.finish_at_es_max
    if result.es_min_plan_d >= result.es_max_plan_d:
        assert result.finish_at_es_min <= result.finish_at_es_max


@pytest.mark.oracle("property")
@pytest.mark.parametrize("more_float_hr", [4, 24])
@pytest.mark.parametrize("seed", SEEDS)
def test_on_one_calendar_the_same_float_added_to_every_unfinished_activity_raises_es_min_by_it(seed, more_float_hr):
    """Equation (4): MIN(ES_i + s_i + k) = MIN(ES_i + s_i) + k. On C8, k hours are k / 8 plan days."""
    tasks, percents, _ = random_tasks(seed, ONE_CALENDAR)
    update, _, _, result = random_case(seed, ONE_CALENDAR)
    with_more_float = [
        task | {"total_float_hr_cnt": str(int(task["total_float_hr_cnt"]) + more_float_hr)}
        if percents[task["task_code"]] < 100
        else task
        for task in tasks
    ]
    shifted = earned_schedule_min_max(update, baseline_of(with_more_float))
    if result.es_min_plan_d is None:
        assert shifted.es_min_plan_d is None
        return
    assert shifted.es_min_plan_d == days(result.es_min_plan_d + more_float_hr / 8)
    assert shifted.es_max_plan_d == result.es_max_plan_d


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
@pytest.mark.parametrize("seed", SEEDS)
def test_on_one_calendar_every_row_is_equation_3_and_its_late_value_adds_the_float(seed):
    """On C8 alone, in days of 8 h: ES_i = SD_i + PC_i x d_i, SD_i the working time from the plan start to
    the baseline start; the late value is ES_i + s_i."""
    _, _, activities, result = random_case(seed, ONE_CALENDAR)
    five_days = calendar_named("C8")
    for code, row in activities.iterrows():
        start_plan_d = five_days.working_days(result.plan_start, row["bl_start"])
        es_plan_d = start_plan_d + row["pct_complete"] / 100 * row["bl_duration_d"]
        assert row["es_plan_d"] == days(es_plan_d), code
        assert row["late_es_plan_d"] == days(es_plan_d + row["bl_total_float_d"]), code


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", SEEDS)
def test_on_one_calendar_the_finishes_are_equations_1_and_2_counted_from_the_plan_start(seed):
    """On C8 alone: the working days from the plan start to each finish given are AT + PD - ES."""
    _, _, _, result = random_case(seed, ONE_CALENDAR)
    five_days = calendar_named("C8")
    for es_plan_d, finish in (
        (result.es_min_plan_d, result.finish_at_es_min),
        (result.es_max_plan_d, result.finish_at_es_max),
    ):
        if finish is None:
            continue
        expected_plan_d = result.actual_time_plan_d + result.planned_duration_plan_d - es_plan_d
        assert five_days.working_days(result.plan_start, finish) == days(expected_plan_d)
