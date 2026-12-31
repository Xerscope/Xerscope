"""Duration cuts followed to their outcome (analysis/updates/duration_cuts.py): hand-checked schedules.

Sources of the expected values:

- Actual duration: Oracle, P6 EPPM 26 help, Durations Columns
  (https://docs.oracle.com/cd/G48897_01/p6help/en/47223.htm): "The total working time from the activity Actual
  Start date to the Actual Finish date for completed activities, or the total working time from the Actual Start
  date to the data date for in-progress activities. The actual working time is computed using the activity's
  calendar."
- Duration planned before the start: same page, Remaining Duration: "Before the activity is started, the remaining
  duration is the same as the planned duration."
- Suspended time: Oracle, P6 Professional 24 help, Suspend or resume an activity's progress
  (https://docs.oracle.com/cd/F88968_01/client_help/en_US/suspend_or_resume_an_activity_s_progress.htm): "The amount
  of time an activity's progress is suspended is considered nonworktime".
- The outcomes themselves are xerscope's construction: no source defines them, so every test carries the oracle
  kind ``property`` and counts its hours by hand.

Calendar C8 unless stated: Monday to Friday, 08:00-12:00 and 13:00-17:00, 8 h a day, no holiday in the period.
Three updates, status dates Monday 2 February, Monday 9 February and Monday 9 March 2026, 08:00. Unless stated, a
task has 80 h (10 days) left in the first and 56 h (7 days) in the second, not started in both: a cut of 24 h.
"""

import pandas as pd
import pytest
from xerkit import FM, SM, active, done, hours, snap, todo

from xerscope.analysis.schedule.cpm import ScheduleError, schedule
from xerscope.analysis.updates.duration_cuts import duration_cuts, finish_without_cuts, uncut_durations_kept
from xerscope.xer import Snapshot

pytestmark = pytest.mark.oracle("property")

STATUS_DATES = ("2026-02-02 08:00", "2026-02-09 08:00", "2026-03-09 08:00")
COLUMNS = ["task_code", "task_name", "first_d", "planned_d", "cut_d", "cut_hr", "outcome", "actual_d"]
MONDAY_9_FEBRUARY = "2026-02-09 08:00"


def three_updates(first: list[dict], second: list[dict], third: list[dict], links=()) -> list[Snapshot]:
    """The three updates of the module docstring, each with its own tasks and the same ``links``."""
    return [
        snap(tasks, links, data_date=status_date)
        for tasks, status_date in zip((first, second, third), STATUS_DATES, strict=True)
    ]


def updates_after_cut(*last_rows: dict) -> list[Snapshot]:
    """Every task cut from 80 h to 56 h between the first two updates, then as ``last_rows`` in the third."""
    codes = [row["task_code"] for row in last_rows]
    return three_updates(
        [todo(code, **hours(80)) for code in codes],
        [todo(code, **hours(56)) for code in codes],
        list(last_rows),
    )


def updates_without_cut(*last_rows: dict) -> list[Snapshot]:
    """Every task at 80 h, not started, in the first two updates, then as ``last_rows`` in the third."""
    codes = [row["task_code"] for row in last_rows]
    before_start = [todo(code, **hours(80)) for code in codes]
    return three_updates(before_start, before_start, list(last_rows))


def finished(code: str, finish: str, **columns) -> dict:
    """A complete task that started on Monday 9 February 2026 at 08:00."""
    return done(code, act_start_date=MONDAY_9_FEBRUARY, act_end_date=finish, **columns)


def only_row(cuts: pd.DataFrame) -> pd.Series:
    """The one row of ``cuts``."""
    assert len(cuts) == 1
    return cuts.iloc[0]


def days_of(row: pd.Series) -> list[float]:
    """First, planned and cut durations of ``row``, in days."""
    return [row["first_d"], row["planned_d"], row["cut_d"]]


# --- outcome of a cut not finished yet ---------------------------------------------------------------------------


def test_a_cut_on_a_task_not_started_is_to_come():
    """State transition, not started: 80 h / 8 = 10 days, 56 h / 8 = 7 days, cut 3 days, no actual duration."""
    row = only_row(duration_cuts(updates_after_cut(todo("A", **hours(56)))))

    assert (row["task_code"], row["task_name"], row["outcome"]) == ("A", "A", "to come")
    assert days_of(row) == pytest.approx([10, 7, 3])
    assert pd.isna(row["actual_d"])


def test_a_cut_on_a_task_in_progress_is_under_way():
    """State transition, started: Monday 2 to Monday 9 March 08:00 = 5 days worked, 40 h, not over the 56 h planned."""
    row = only_row(duration_cuts(updates_after_cut(active("B", act_start_date="2026-03-02 08:00"))))

    assert row["outcome"] == "under way"
    assert days_of(row) == pytest.approx([10, 7, 3])
    assert row["actual_d"] == pytest.approx(5)


@pytest.mark.parametrize(
    ("start", "outcome", "actual_d"),
    [
        # Thu 26, Fri 27 February, Mon 2 to Fri 6 March: 7 days, 56 h, the duration planned
        ("2026-02-26 08:00", "under way", 7),
        # one day more, Wed 25 February: 8 days, 64 h, over 56 h whatever comes next
        ("2026-02-25 08:00", "under way, already longer", 8),
    ],
)
def test_work_under_way_longer_than_planned_is_told_apart(start, outcome, actual_d):
    """Boundary value: the working time from the actual start to the status date, against the 56 h planned."""
    row = only_row(duration_cuts(updates_after_cut(active("K", act_start_date=start))))

    assert row["outcome"] == outcome
    assert row["actual_d"] == pytest.approx(actual_d)


@pytest.mark.parametrize(
    ("resume", "actual_d"),
    [
        # Wed 4, Thu 5, Fri 6 March suspended: 64 h - 24 h = 40 h
        pytest.param("", 5, id="no resume date"),
        # a resume after the status date takes off no more than the same 24 h
        pytest.param("2026-03-16 08:00", 5, id="resumes after the status date"),
        # Wed 4 and Thu 5 March suspended: 64 h - 16 h = 48 h
        pytest.param("2026-03-06 08:00", 6, id="resumed before the status date"),
    ],
)
def test_suspended_time_is_taken_off_work_under_way(resume, actual_d):
    """Equivalence partitions of the resume date: started Wednesday 25 February (64 h elapsed), suspended 4 March."""
    suspended = active("L", act_start_date="2026-02-25 08:00", suspend_date="2026-03-04 08:00", resume_date=resume)

    row = only_row(duration_cuts(updates_after_cut(suspended)))

    assert row["outcome"] == "under way"
    assert row["actual_d"] == pytest.approx(actual_d)


# --- outcome of a finished task ----------------------------------------------------------------------------------


def test_a_cut_is_kept_when_the_work_took_the_duration_planned():
    """Boundary value: Mon 9 to Fri 13 (5 days), Mon 16, Tue 17 February 17:00 = 7 days = 56 h, the 56 h planned."""
    row = only_row(duration_cuts(updates_after_cut(finished("C", "2026-02-17 17:00"))))

    assert row["outcome"] == "kept"
    assert row["actual_d"] == pytest.approx(7)


def test_a_cut_is_partly_kept_when_the_work_took_longer_than_planned_and_less_than_at_first():
    """Equivalence partition: one day after the kept case, Wed 18 February 17:00 = 8 days = 64 h, 56 < 64 < 80."""
    row = only_row(duration_cuts(updates_after_cut(finished("D", "2026-02-18 17:00"))))

    assert row["outcome"] == "partly kept"
    assert row["actual_d"] == pytest.approx(8)


@pytest.mark.parametrize(
    ("finish", "outcome"),
    [
        ("2026-02-20 17:00", "lost"),  # Mon 9 to Fri 20 February: 10 days = 80 h, the first duration
        ("2026-02-20 16:00", "partly kept"),  # 79 h
    ],
)
def test_a_cut_is_lost_when_the_work_took_the_first_duration(finish, outcome):
    """Boundary value on the first duration, 80 h; decided in hours (79 h is 9.9 days)."""
    assert only_row(duration_cuts(updates_after_cut(finished("E", finish))))["outcome"] == outcome


@pytest.mark.parametrize(
    ("finish", "outcome"),
    [
        ("2026-02-18 08:01", "kept"),  # 7 days and 1 minute: 56 h + 1 minute
        ("2026-02-18 08:02", "partly kept"),  # 56 h + 2 minutes
        ("2026-02-20 16:58", "partly kept"),  # 80 h - 2 minutes
        ("2026-02-20 16:59", "lost"),  # 80 h - 1 minute
    ],
)
def test_the_outcome_has_one_minute_of_tolerance(finish, outcome):
    """Boundary values: threshold plus or minus one minute, on the planned and on the first duration."""
    assert only_row(duration_cuts(updates_after_cut(finished("E", finish))))["outcome"] == outcome


def test_one_minute_over_is_not_read_as_more_by_the_noise_of_decimal_hours():
    """Boundary value: 16 h cut to 8 h, Mon 9 February 08:00 to Tue 10 08:01 = 8 h + 1 minute, kept.

    8 h + 1 minute is 8.01666... h: less 8, times 60, a computer gives 1.00000000000005 minute.
    """
    updates = three_updates([todo("N", **hours(16))], [todo("N", **hours(8))], [finished("N", "2026-02-10 08:01")])

    assert only_row(duration_cuts(updates))["outcome"] == "kept"


@pytest.mark.parametrize(
    ("resume", "outcome", "actual_d"),
    [
        # Wed 11 and Thu 12 February suspended: 72 h - 16 h = 56 h
        pytest.param("2026-02-13 08:00", "kept", 7, id="both dates"),
        # the end of the stop is unknown: nothing is taken off, 72 h
        pytest.param("", "partly kept", 9, id="no resume date"),
    ],
)
def test_suspended_time_is_taken_off_finished_work(resume, outcome, actual_d):
    """Equivalence partitions: Mon 9 to Thu 19 February 17:00 = 9 days = 72 h, suspended on Wed 11 at 08:00."""
    stopped = finished("G", "2026-02-19 17:00", suspend_date="2026-02-11 08:00", resume_date=resume)

    row = only_row(duration_cuts(updates_after_cut(stopped)))

    assert row["outcome"] == outcome
    assert row["actual_d"] == pytest.approx(actual_d)


def test_a_finished_task_without_an_actual_finish_has_no_outcome():
    """Equivalence partition: the file is read with the date missing, so no actual duration can be counted."""
    updates = updates_after_cut(finished("M", ""))
    read = updates[-1].by_code.loc["M"]
    assert read["status_code"] == "TK_Complete"
    assert pd.isna(read["act_end_date"])

    row = only_row(duration_cuts(updates))

    assert row["outcome"] == "actual dates missing"
    assert pd.isna(row["actual_d"])


def test_a_stop_after_the_status_date_takes_nothing_off():
    """Equivalence partition: started Monday 2 March, 5 days to the status date, a stop entered for Wed 11 March."""
    stops_later = active("L", act_start_date="2026-03-02 08:00", suspend_date="2026-03-11 08:00")

    assert only_row(duration_cuts(updates_after_cut(stops_later)))["actual_d"] == pytest.approx(5)


def test_an_update_without_a_status_date_gives_no_actual_duration_to_work_under_way():
    """Error partition: nothing says until when the task was worked, so it is not said longer than planned."""
    first, second, _ = updates_after_cut(todo("B", **hours(56)))
    undated = snap([active("B", act_start_date="2026-02-09 08:00")], data_date="")
    assert undated.data_date is None

    row = only_row(duration_cuts([first, second, undated]))

    assert row["outcome"] == "under way"
    assert pd.isna(row["actual_d"])


def test_durations_are_counted_on_the_calendar_of_the_task():
    """Equivalence partition, calendar of 10 h a day (08:00-18:00): 80 h cut to 50 h, Mon 9 to Mon 16 February 18:00.

    6 days of 10 h = 60 h, between 50 and 80: partly kept. In days of 10 h: 8, 5, cut 3, actual 6. Counted on the
    8 h calendar of the project the same dates hold 48 h, and the cut would read as kept.
    """
    ten_hours = {"clndr_id": "C10"}
    updates = three_updates(
        [todo("T", **hours(80), **ten_hours)],
        [todo("T", **hours(50), **ten_hours)],
        [finished("T", "2026-02-16 18:00", **ten_hours)],
    )

    row = only_row(duration_cuts(updates))

    assert row["outcome"] == "partly kept"
    assert days_of(row) == pytest.approx([8, 5, 3])
    assert row["actual_d"] == pytest.approx(6)


def test_suspended_time_is_counted_on_the_calendar_of_the_task():
    """Equivalence partition, 10 h a day: 80 h cut to 50 h, Mon 9 to Mon 16 February 18:00 = 60 h, stopped 2 days.

    Suspended Wed 11 and Thu 12: 60 h - 20 h = 40 h, 4 days, kept. On the 8 h calendar of the project the stop would
    take off 16 h: 44 h, 4.4 days.
    """
    ten_hours = {"clndr_id": "C10"}
    stopped = finished(
        "T", "2026-02-16 18:00", suspend_date="2026-02-11 08:00", resume_date="2026-02-13 08:00", **ten_hours
    )
    updates = three_updates([todo("T", **hours(80), **ten_hours)], [todo("T", **hours(50), **ten_hours)], [stopped])

    row = only_row(duration_cuts(updates))

    assert row["outcome"] == "kept"
    assert row["actual_d"] == pytest.approx(4)


def test_days_are_those_of_the_calendar_in_the_last_update():
    """State transition, 8 h then 10 h a day: 80 h and 50 h read in days of 10 h, 8 and 5, cut 3."""
    last = todo("T", **hours(50), clndr_id="C10")
    updates = three_updates([todo("T", **hours(80))], [last], [last])

    assert days_of(only_row(duration_cuts(updates))) == pytest.approx([8, 5, 3])


# --- what is a cut -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "remaining_hr",
    [
        pytest.param((80, 56, 80), id="cut undone"),
        pytest.param((80, 80, 80), id="no cut"),
        pytest.param((56, 80, 80), id="increase"),
        pytest.param((80, 79.99, 79.99), id="36 seconds"),  # 0.01 h = 0.6 minute, under the tolerance of 1 minute
    ],
)
def test_a_duration_not_shorter_than_at_first_is_no_cut(remaining_hr):
    """Equivalence partitions and boundary value: first less last remaining duration is one minute at most."""
    updates = three_updates(*[[todo("F", **hours(duration))] for duration in remaining_hr])

    assert duration_cuts(updates).empty


def test_a_cut_of_six_minutes_is_a_cut():
    """Boundary value: 80 h - 79.9 h = 0.1 h = 6 minutes, over the tolerance of 1 minute."""
    updates = three_updates(*[[todo("F", **hours(duration))] for duration in (80, 79.9, 79.9)])

    assert only_row(duration_cuts(updates))["outcome"] == "to come"


def test_a_cut_made_in_two_steps_is_one_cut():
    """Metamorphic, against 80 then 56 h: 80, 72, 56 h, all not started, is one row: first 10, planned 7, cut 3."""
    updates = three_updates(*[[todo("S", **hours(duration))] for duration in (80, 72, 56)])

    assert days_of(only_row(duration_cuts(updates))) == pytest.approx([10, 7, 3])


@pytest.mark.parametrize(
    "first",
    [
        pytest.param(todo("P", **hours(80)), id="started in the second update"),
        pytest.param(active("P", act_start_date="2026-01-26 08:00", remain_drtn_hr_cnt="80"), id="started before"),
    ],
)
def test_progress_is_no_cut(first):
    """State transition: a remaining duration that falls once the task is started (80, 56, 24 h) is work done."""
    start = first.get("act_start_date", "2026-02-04 08:00")
    second = active("P", act_start_date=start, remain_drtn_hr_cnt="56")
    third = active("P", act_start_date=start, remain_drtn_hr_cnt="24")

    assert duration_cuts(three_updates([first], [second], [third])).empty


@pytest.mark.parametrize(
    "task_type",
    [
        pytest.param({"task_type": "TT_LOE"}, id="level of effort"),
        pytest.param({"task_type": "TT_WBS"}, id="WBS summary"),
        # P6 gives a milestone no duration; one is written here so that only its type leaves it out
        pytest.param({"task_type": FM["task_type"]}, id="finish milestone"),
        pytest.param({"task_type": SM["task_type"]}, id="start milestone"),
    ],
)
def test_only_the_durations_of_tasks_are_followed(task_type):
    """Equivalence partitions of the activity type: 80 h then 56 h, as the cut of task A, but not a task."""
    updates = three_updates(*[[todo("X", **hours(duration), **task_type)] for duration in (80, 56, 56)])

    assert duration_cuts(updates).empty


def test_a_task_deleted_from_the_update_read_is_left_out():
    """State transition: cut in the second update, gone from the third; the task that stays was not cut."""
    stays = todo("STAYS", **hours(80))
    updates = three_updates([todo("GONE", **hours(80)), stays], [todo("GONE", **hours(56)), stays], [stays])

    assert duration_cuts(updates).empty


def test_a_task_added_later_is_followed_from_its_first_update():
    """State transition: first seen in the second update at 56 h, 40 h in the third: first 7, planned 5, cut 2.

    The task comes first in the file, so OLD changes ``task_id`` between the updates: a task is its Activity ID.
    """
    old = todo("OLD", **hours(80))
    updates = three_updates([old], [todo("NEW", **hours(56)), old], [todo("NEW", **hours(40)), old])

    row = only_row(duration_cuts(updates))

    assert (row["task_code"], row["outcome"]) == ("NEW", "to come")
    assert days_of(row) == pytest.approx([7, 5, 2])


def test_one_update_holds_no_cut():
    """Boundary value, one update: first and last remaining duration are the same; the columns are there."""
    cuts = duration_cuts([snap([todo("A", **hours(80))], data_date=STATUS_DATES[0])])

    assert cuts.empty
    assert list(cuts.columns) == COLUMNS


# --- the table ---------------------------------------------------------------------------------------------------


def test_rows_come_by_outcome_then_largest_cut_then_activity_id():
    """Decision table, one row per outcome: the open cuts first, then the finished ones from kept to unknown.

    Cuts of 3 days, but I-LARGE and B-LOST (80 h to 40 h, 5 days): among the cuts to come I-LARGE is first, then G
    before H; B-LOST stays under the smaller cuts of the outcomes before it. The file gives the opposite order.
    """
    last_rows = [
        finished("A-MISSING", ""),
        finished("B-LOST", "2026-02-20 17:00"),  # 80 h
        finished("C-PARTLY", "2026-02-18 17:00"),  # 64 h
        finished("D-KEPT", "2026-02-17 17:00"),  # 56 h
        active("E-UNDER-WAY", act_start_date="2026-03-02 08:00"),  # 40 h
        active("F-LONGER", act_start_date="2026-02-25 08:00"),  # 64 h
        todo("H-SMALL", **hours(56)),
        todo("G-SMALL", **hours(56)),
        todo("I-LARGE", **hours(40)),
    ]
    planned_hr = {"B-LOST": 40, "I-LARGE": 40}
    codes = [row["task_code"] for row in last_rows]
    updates = three_updates(
        [todo(code, **hours(80)) for code in codes],
        [todo(code, **hours(planned_hr.get(code, 56))) for code in codes],
        last_rows,
    )

    cuts = duration_cuts(updates)

    assert list(zip(cuts["task_code"], cuts["outcome"], strict=True)) == [
        ("I-LARGE", "to come"),
        ("G-SMALL", "to come"),
        ("H-SMALL", "to come"),
        ("F-LONGER", "under way, already longer"),
        ("E-UNDER-WAY", "under way"),
        ("D-KEPT", "kept"),
        ("C-PARTLY", "partly kept"),
        ("B-LOST", "lost"),
        ("A-MISSING", "actual dates missing"),
    ]


def test_an_update_given_twice_changes_nothing():
    """Metamorphic: first and last remaining duration before the start do not depend on a repeated update."""
    first, second, third = updates_after_cut(
        todo("A", **hours(56)),
        active("B", act_start_date="2026-03-02 08:00"),
        finished("C", "2026-02-17 17:00"),
        finished("D", "2026-02-18 17:00"),
        finished("E", "2026-02-20 17:00"),
        finished("G", "2026-02-19 17:00", suspend_date="2026-02-11 08:00", resume_date="2026-02-13 08:00"),
    )

    cuts = duration_cuts([first, second, third])

    assert len(cuts) == 6
    pd.testing.assert_frame_equal(duration_cuts([first, second, second, third]), cuts)


# --- the finish without the cuts to come -------------------------------------------------------------------------


def updates_before_successor(planned_hr: float, last_row: dict) -> list[Snapshot]:
    """Task A cut from 80 h to ``planned_hr``, then as ``last_row``; Z (40 h) starts when A finishes."""
    successor = todo("Z", **hours(40))
    return three_updates(
        [todo("A", **hours(80)), successor],
        [todo("A", **hours(planned_hr)), successor],
        [last_row, successor],
        links=[("A", "Z", "FS", 0)],
    )


def test_a_cut_to_come_put_back_moves_the_finish():
    """Equivalence partition, a cut to come, read on Monday 9 March.

    With 56 h A ends on Tue 17 March and Z (Wed 18 to Tue 24) on Tue 24. With 80 h A ends on Fri 20 and Z (Mon 23
    to Fri 27) on Fri 27 March 17:00: Wed 25, Thu 26 and Fri 27 are the 3 days lost, negative.
    """
    updates = updates_before_successor(56, todo("A", **hours(56)))

    without_cuts = finish_without_cuts(updates[-1], duration_cuts(updates))

    assert without_cuts.date == pd.Timestamp("2026-03-27 17:00")
    assert without_cuts.shift_wd == pytest.approx(-3.0)


def test_a_cut_is_put_back_to_the_hour():
    """Boundary value: 80 h cut to 57 h is 23 h, 2.875 days; put back, A ends on Fri 20 and Z on Fri 27 March 17:00.

    2.9 days, the cut rounded, would be 23.2 h: Z would end on Mon 30 March at 08:12.
    """
    updates = updates_before_successor(57, todo("A", **hours(57)))

    assert finish_without_cuts(updates[-1], duration_cuts(updates)).date == pd.Timestamp("2026-03-27 17:00")


def test_a_cut_is_put_back_in_hours_of_the_calendar_of_the_task():
    """Equivalence partition, 10 h a day: 80 h cut to 50 h, not started on Monday 9 March.

    With 80 h, 8 days: Mon 9 to Fri 13, Mon 16, Tue 17, Wed 18 March 18:00. With 50 h, Fri 13 March 18:00: Mon 16,
    Tue 17 and Wed 18 are the 3 days lost. The cut of 3 days counted at 8 h a day would end on Wed 18 at 12:00.
    """
    ten_hours = {"clndr_id": "C10"}
    cut = todo("T", **hours(50), **ten_hours)
    updates = three_updates([todo("T", **hours(80), **ten_hours)], [cut], [cut])

    without_cuts = finish_without_cuts(updates[-1], duration_cuts(updates))

    assert without_cuts.date == pd.Timestamp("2026-03-18 18:00")
    assert without_cuts.shift_wd == pytest.approx(-3.0)


def test_a_cut_put_back_gives_the_finish_of_the_update_never_cut():
    """Metamorphic, at the limit of a rounding: 80 h and just under half a minute, cut to 56 h, then put back.

    The cut is 24.008333 h = 3.001041625 days. Read back from days kept to a millionth, it would be 24.008336 h, just
    over half a minute, and the finish one minute later.
    """
    updates = updates_before_successor(56, todo("A", **hours(56)))
    never_cut = [todo("A", **hours(80.008333)), todo("Z", **hours(40))]
    first, last = (
        snap(never_cut, [("A", "Z", "FS", 0)], data_date=date) for date in (STATUS_DATES[0], STATUS_DATES[2])
    )

    without_cuts = finish_without_cuts(updates[-1], duration_cuts([first, *updates[1:]]))

    assert without_cuts.date == schedule(last).finish


def test_a_cut_made_by_an_expected_finish_is_put_back():
    """Decision table, expected finish applied: 80 h, then 56 h by an expected finish on Tue 17 March 17:00.

    Read on Monday 9 March, the 80 h put back end on Fri 20 March 17:00: Wed 18, Thu 19 and Fri 20 are the 3 days
    lost. An expected finish applied again would bring the task back to Tue 17 and show no day lost.
    """
    cut = todo("A", **hours(56), expect_end_date="2026-03-17 17:00")
    update_read = snap([cut], data_date=STATUS_DATES[2], sched={"sched_use_expect_end_flag": "Y"})
    first = snap([todo("A", **hours(80))], data_date=STATUS_DATES[0])

    without_cuts = finish_without_cuts(update_read, duration_cuts([first, update_read]))

    assert without_cuts.date == pd.Timestamp("2026-03-20 17:00")
    assert without_cuts.shift_wd == pytest.approx(-3.0)


@pytest.mark.parametrize(
    ("last_row", "finish"),
    [
        # 56 h left from Monday 9 March: A ends on Tue 17, Z on Tue 24 March
        pytest.param(
            active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="56"), "2026-03-24 17:00", id="under way"
        ),
        # A is over: Z runs from Monday 9 to Friday 13 March
        pytest.param(finished("A", "2026-02-20 17:00"), "2026-03-13 17:00", id="lost"),
    ],
)
def test_a_cut_under_way_or_past_is_not_put_back(last_row, finish):
    """State transition: once the task is started its cut is no longer to come, the finish stays the finish."""
    updates = updates_before_successor(56, last_row)
    cuts = duration_cuts(updates)
    assert len(cuts) == 1

    without_cuts = finish_without_cuts(updates[-1], cuts)

    assert without_cuts.date == pd.Timestamp(finish)
    assert without_cuts.shift_wd == 0.0


def test_an_update_that_cannot_be_scheduled_is_left_to_the_caller():
    """Error partition: A and Z wait for each other, no finish can be calculated."""
    updates = updates_after_cut(todo("A", **hours(56)), todo("Z", **hours(56)))
    loop = snap(
        [todo("A", **hours(56)), todo("Z", **hours(56))],
        [("A", "Z", "FS", 0), ("Z", "A", "FS", 0)],
        data_date=STATUS_DATES[2],
    )
    cuts = duration_cuts([*updates[:2], loop])

    with pytest.raises(ScheduleError):
        finish_without_cuts(loop, cuts)


# --- the finished tasks that were not cut ------------------------------------------------------------------------


def test_the_finished_tasks_neither_cut_nor_increased_are_counted():
    """Decision table: H and J count, one of the two in the duration planned; C was cut, I increased.

    H, 80 h, Mon 9 to Fri 20 February 17:00: 10 days = 80 h, no longer than planned. J, 80 h, to Tue 24 February
    17:00: 12 days = 96 h, longer.
    """
    updates = three_updates(
        [todo("H", **hours(80)), todo("J", **hours(80)), todo("C", **hours(80)), todo("I", **hours(56))],
        [todo("H", **hours(80)), todo("J", **hours(80)), todo("C", **hours(56)), todo("I", **hours(80))],
        [
            finished("H", "2026-02-20 17:00"),
            finished("J", "2026-02-24 17:00"),
            finished("C", "2026-02-17 17:00"),
            finished("I", "2026-02-20 17:00"),
        ],
    )

    assert uncut_durations_kept(updates) == (1, 2)


def test_suspended_time_is_taken_off_the_uncut_tasks_too():
    """Boundary value: Mon 9 to Tue 24 February 17:00 = 96 h, less Wed 11 and Thu 12 (16 h) = 80 h, the 80 h planned."""
    stopped = finished("J", "2026-02-24 17:00", suspend_date="2026-02-11 08:00", resume_date="2026-02-13 08:00")

    assert uncut_durations_kept(updates_without_cut(stopped)) == (1, 1)


@pytest.mark.parametrize(
    "left_out",
    [
        pytest.param(finished("X", ""), id="no actual finish"),
        pytest.param(finished("X", "2026-02-20 17:00", task_type="TT_LOE"), id="level of effort"),
        pytest.param(active("X", act_start_date="2026-03-02 08:00"), id="under way"),
        pytest.param(todo("X", **hours(80)), id="not started"),
    ],
)
def test_only_finished_tasks_with_their_actual_dates_are_counted(left_out):
    """Equivalence partitions: H alone counts (80 h planned, 80 h worked), whatever stands beside it."""
    assert uncut_durations_kept(updates_without_cut(finished("H", "2026-02-20 17:00"), left_out)) == (1, 1)


@pytest.mark.parametrize(
    ("planned_hr", "counts"),
    [
        (79.99, (1, 1)),  # 0.01 h = 0.6 minute: the same duration
        (79.9, (0, 0)),  # 0.1 h = 6 minutes: a cut
    ],
)
def test_a_duration_changed_by_one_minute_at_most_is_not_cut(planned_hr, counts):
    """Boundary value on the tolerance of 1 minute: 80 h, then ``planned_hr``, worked 79 h to Fri 20 February 16:00."""
    updates = three_updates(
        [todo("H", **hours(80))], [todo("H", **hours(planned_hr))], [finished("H", "2026-02-20 16:00")]
    )

    assert uncut_durations_kept(updates) == counts


@pytest.mark.parametrize(
    ("finish", "counts"),
    [
        ("2026-02-23 08:01", (1, 1)),  # Mon 9 to Fri 20 February = 80 h, and 1 minute on Mon 23
        ("2026-02-23 08:02", (0, 1)),  # 80 h + 2 minutes
    ],
)
def test_an_uncut_task_has_one_minute_of_tolerance(finish, counts):
    """Boundary value: threshold plus one minute, on the 80 h planned."""
    assert uncut_durations_kept(updates_without_cut(finished("H", finish))) == counts


def test_nothing_is_counted_when_no_task_is_finished():
    """Boundary value, an empty population: one update alone, or three where the task has not started."""
    not_started = updates_without_cut(todo("H", **hours(80)))

    assert uncut_durations_kept(not_started[:1]) == (0, 0)
    assert uncut_durations_kept(not_started) == (0, 0)
