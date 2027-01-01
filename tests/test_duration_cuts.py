"""Remaining durations shortened before the start (analysis/updates/duration_cuts.py): hand-checked schedules.

Sources of the expected values:

- Duration planned before the start: Oracle, P6 EPPM 26 help, Durations Columns
  (https://docs.oracle.com/cd/G48897_01/p6help/en/47223.htm), Remaining Duration: "Before the activity is started,
  the remaining duration is the same as the planned duration."
- No source defines the list nor the finish without the cuts: every test carries the oracle kind ``property`` and
  counts its hours by hand.

Calendar C8 unless stated: Monday to Friday, 08:00-12:00 and 13:00-17:00, 8 h a day, no holiday in the period.
Three updates, status dates Monday 2 February, Monday 9 February and Monday 9 March 2026, 08:00. Unless stated, a
task has 80 h (10 days) left in the first and 56 h (7 days) in the second, not started in both: a cut of 24 h.
"""

import pandas as pd
import pytest
from test_shortened_durations_page import delay_analysis, only_sentence, path_tasks
from xerkit import FM, SM, active, done, hours, snap, todo

from xerscope.analysis.schedule.cpm import ScheduleError, schedule
from xerscope.analysis.updates.duration_cuts import duration_cuts, finish_without_cuts
from xerscope.xer import Snapshot

pytestmark = pytest.mark.oracle("property")

STATUS_DATES = ("2026-02-02 08:00", "2026-02-09 08:00", "2026-03-09 08:00")
COLUMNS = ["task_code", "task_name", "first_d", "planned_d", "cut_d", "cut_hr"]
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


# --- the tasks not started ---------------------------------------------------------------------------------------


def test_a_task_not_started_with_a_shorter_remaining_duration_is_listed():
    """State transition, not started: 80 h / 8 = 10 days, 56 h / 8 = 7 days, cut 3 days = 24 h."""
    row = only_row(duration_cuts(updates_after_cut(todo("A", **hours(56)))))

    assert (row["task_code"], row["task_name"]) == ("A", "A")
    assert days_of(row) == pytest.approx([10, 7, 3])
    assert row["cut_hr"] == pytest.approx(24)


@pytest.mark.parametrize(
    "last_row",
    [
        pytest.param(active("B", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="16"), id="under way"),
        pytest.param(finished("B", "2026-02-17 17:00"), id="finished"),
    ],
)
def test_a_task_started_since_its_cut_is_no_longer_listed(last_row):
    """State transition: cut on 9 February, started or finished on 9 March; A, not started, stays alone."""
    assert only_row(duration_cuts(updates_after_cut(last_row, todo("A", **hours(56)))))["task_code"] == "A"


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
        pytest.param((56, 80, 70), id="increase partly taken back"),  # the first is the reference, not the largest
        pytest.param((80, 79.99, 79.99), id="36 seconds"),  # 0.01 h = 0.6 minute, under the tolerance of 1 minute
    ],
)
def test_a_duration_not_shorter_than_at_first_is_no_cut(remaining_hr):
    """Equivalence partitions and boundary value: first less last remaining duration is one minute at most."""
    updates = three_updates(*[[todo("F", **hours(duration))] for duration in remaining_hr])

    assert duration_cuts(updates).empty


@pytest.mark.parametrize(
    ("first_hr", "count"),
    [
        # 8 h + 1 minute is 8.01666... h: less 8, times 60, a computer gives 1.00000000000005 minute
        pytest.param(8 + 1 / 60, 0, id="1 minute"),
        pytest.param(8 + 2 / 60, 1, id="2 minutes"),
    ],
)
def test_a_cut_is_over_one_minute(first_hr, count):
    """Boundary value on the tolerance of 1 minute, decided in minutes and not by the noise of decimal hours."""
    updates = three_updates(*[[todo("F", **hours(duration))] for duration in (first_hr, 8, 8)])

    assert len(duration_cuts(updates)) == count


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
    ("last_hr", "cut"),
    [
        pytest.param(56, [], id="unchanged since"),
        pytest.param(40, [[7, 5, 2]], id="shorter since"),  # 56 h / 8 = 7 days, 40 h / 8 = 5 days
    ],
)
def test_a_task_set_back_to_not_started_is_followed_from_that_update(last_hr, cut):
    """State transition, in progress then not started: the 80 h left under way are not its first duration."""
    under_way = active("A", act_start_date="2026-01-26 08:00", remain_drtn_hr_cnt="80")
    cuts = duration_cuts(three_updates([under_way], [todo("A", **hours(56))], [todo("A", **hours(last_hr))]))

    assert cuts[["first_d", "planned_d", "cut_d"]].to_numpy().tolist() == cut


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

    assert row["task_code"] == "NEW"
    assert days_of(row) == pytest.approx([7, 5, 2])


def test_one_update_holds_no_cut():
    """Boundary value, one update: first and last remaining duration are the same; the columns are there."""
    cuts = duration_cuts([snap([todo("A", **hours(80))], data_date=STATUS_DATES[0])])

    assert cuts.empty
    assert list(cuts.columns) == COLUMNS


# --- the table ---------------------------------------------------------------------------------------------------


def test_rows_come_by_largest_cut_then_activity_id():
    """Ordering: I-LARGE (80 h to 40 h, 5 days) first, then G before H (3 days each). The file gives the opposite."""
    planned_hr = {"H-SMALL": 56, "G-SMALL": 56, "I-LARGE": 40}
    last = [todo(code, **hours(duration)) for code, duration in planned_hr.items()]
    updates = three_updates([todo(code, **hours(80)) for code in planned_hr], last, last)

    assert list(duration_cuts(updates)["task_code"]) == ["I-LARGE", "G-SMALL", "H-SMALL"]


def test_an_update_given_twice_changes_nothing():
    """Metamorphic: the first and the last remaining duration do not depend on a repeated update."""
    first, second, third = updates_after_cut(todo("A", **hours(56)), todo("B", **hours(40)))

    cuts = duration_cuts([first, second, third])

    assert len(cuts) == 2
    pd.testing.assert_frame_equal(duration_cuts([first, second, second, third]), cuts)


# --- the finish without the cuts ---------------------------------------------------------------------------------


def updates_before_successor(planned_hr: float, last_row: dict) -> list[Snapshot]:
    """Task A cut from 80 h to ``planned_hr``, then as ``last_row``; Z (40 h) starts when A finishes."""
    successor = todo("Z", **hours(40))
    return three_updates(
        [todo("A", **hours(80)), successor],
        [todo("A", **hours(planned_hr)), successor],
        [last_row, successor],
        links=[("A", "Z", "FS", 0)],
    )


def test_a_cut_put_back_moves_the_finish():
    """Equivalence partition, read on Monday 9 March.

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
        pytest.param(finished("A", "2026-02-20 17:00"), "2026-03-13 17:00", id="finished"),
    ],
)
def test_the_cut_of_a_task_started_since_is_not_put_back(last_row, finish):
    """State transition: once the task is started there is no cut left, the finish stays the finish."""
    updates = updates_before_successor(56, last_row)

    without_cuts = finish_without_cuts(updates[-1], duration_cuts(updates))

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


# --- the sentence of the Delay analysis page ---------------------------------------------------------------------


def test_the_page_says_when_the_first_duration_would_not_move_the_finish(tmp_path, monkeypatch):
    """Boundary value, one task and a shift of 0: B, tied to nothing, 24 h then 16 h from Monday 18 May 2026.

    B would end on Wed 20 May with 24 h. A (Mon 18, Tue 19) then Z (Wed 20, Thu 21) end on 21 May either way.
    """
    first = [*path_tasks(16, "2026-05-14 17:00"), todo("B", **hours(24))]
    second = [*path_tasks(16, "2026-05-21 17:00"), todo("B", **hours(16))]

    sentence = only_sentence(delay_analysis(tmp_path, [first, second], monkeypatch))

    assert sentence.endswith(
        "The remaining duration of 1 task not started is shorter than in the first update loaded (11 May 2026). "
        "With its first duration the finish would still be 21 May 2026."
    )


@pytest.mark.parametrize(
    ("first_hr", "z_hr", "finish", "first_finish", "brought"),
    [
        # 60 minutes = 0.125 day: A ends on Wed 20 at 09:00, Z has 7 h on Wed and 5 h on Thu, lunch from 12:00 to 13:00
        pytest.param(17, 12, "2026-05-21 12:00", "at 14:00 on 21 May 2026", "0.1 wd earlier, to 12:00", id="same day"),
        pytest.param(
            16 + 2 / 60,
            12,
            "2026-05-21 12:00",
            "at 13:02 on 21 May 2026",
            "less than 0.1 wd earlier, to 12:00",
            id="same day, 2 minutes",
        ),
        # Z ends on Thu 21 at 17:00: any minute more is on Fri 22, and 2 minutes = 0.004 day are 0.00 once rounded
        pytest.param(
            16 + 2 / 60,
            16,
            "2026-05-21 17:00",
            "22 May 2026",
            "less than 0.1 wd earlier, to 21 May 2026",
            id="next day, 2 minutes",
        ),
        pytest.param(  # 0.044 day
            16 + 21 / 60,
            16,
            "2026-05-21 17:00",
            "22 May 2026",
            "less than 0.1 wd earlier, to 21 May 2026",
            id="next day, 21 minutes",
        ),
        pytest.param(  # 0.05 day
            16 + 24 / 60,
            16,
            "2026-05-21 17:00",
            "22 May 2026",
            "0.1 wd earlier, to 21 May 2026",
            id="next day, 24 minutes",
        ),
    ],
)
def test_the_page_never_sets_a_finish_against_itself(
    tmp_path, monkeypatch, first_hr, z_hr, finish, first_finish, brought
):
    """Boundary values under one day, read on Monday 18 May 2026: A has 16 h left (Mon 18, Tue 19), Z follows it."""
    first, second = (
        [todo("A", **hours(a_hr)), todo("Z", **hours(z_hr), early_end_date=finish)] for a_hr in (first_hr, 16)
    )

    sentence = only_sentence(delay_analysis(tmp_path, [first, second], monkeypatch))

    assert sentence.endswith(
        f"With its first duration the finish would be {first_finish}: the shorter duration brings it {brought}."
    )


def test_the_page_gives_a_finish_moved_over_days_the_project_does_not_work(tmp_path, monkeypatch):
    """Boundary value, another day and 0 working day: S works 7 days a week from Monday 18 May 2026, 8 h a day.

    A and Z end on Thu 21 May. With 48 h S ends on Sat 23, with 56 h on Sun 24 May: no working day of the project
    calendar, Monday to Friday.
    """
    first, second = (
        [
            *path_tasks(16, "2026-05-21 17:00"),
            todo("S", **hours(s_hr), clndr_id="C7D", early_end_date="2026-05-23 16:00"),
        ]
        for s_hr in (56, 48)
    )

    sentence = only_sentence(delay_analysis(tmp_path, [first, second], monkeypatch))

    assert sentence.endswith(
        "the finish would be 24 May 2026: the shorter duration brings it less than 0.1 wd earlier, to 23 May 2026."
    )
