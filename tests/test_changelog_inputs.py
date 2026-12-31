"""Changelog rows for what the recalculation reads (analysis/updates/changelog.py).

One field changed between two updates, one row: an input of the recalculation that moves the finish must
not leave the delay analysis with a step that counts no change (docs/formulas.md 5).
Status date Mon 2 March 2026, calendar Mon-Fri 8 h: 40 h end Fri 6 March 17:00.
"""

import pytest
from xerkit import active, clndr_data, labour_assignment, snap, todo

from xerscope.analysis.updates.changelog import changelog
from xerscope.analysis.updates.forensics import half_step

FIVE_DAYS = dict(target_drtn_hr_cnt="40", remain_drtn_hr_cnt="40")
CREW = {"rsrc_id": "R1", "rsrc_short_name": "CREW", "rsrc_type": "RT_Labor", "clndr_id": "8"}


def rows(old, new) -> list[tuple]:
    log = changelog(old, new)
    log = log[log["category"] != "Project"]
    columns = ["category", "change", "before", "after"]
    return [tuple(row) for row in log[columns].fillna("").to_numpy()]


def task(**columns):
    return snap([todo("A", **FIVE_DAYS | columns)])


DATE_INPUTS = [
    ("expect_end_date", "Durations", "expected finish changed"),
    ("suspend_date", "Progress", "suspend date changed"),
    ("resume_date", "Progress", "resume date changed"),
    ("external_early_start_date", "Progress", "external early start changed"),
    ("external_late_end_date", "Progress", "external late finish changed"),
]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("column, category, change", DATE_INPUTS)
def test_a_date_the_engine_reads_is_listed(column, category, change):
    first, second = "2026-03-06 17:00", "2026-03-13 17:00"
    blank = task(**{column: ""})
    assert rows(blank, blank) == []
    assert rows(blank, task(**{column: second})) == [(category, change, "", second)]
    assert rows(task(**{column: first}), task(**{column: second})) == [(category, change, first, second)]
    assert rows(task(**{column: first}), blank) == [(category, change, first, "")]


@pytest.mark.oracle("property")
def test_an_expected_finish_of_finished_work_is_not_read():
    finished = dict(status_code="TK_Complete", remain_drtn_hr_cnt="0", act_start_date="2026-02-23 08:00",
                    act_end_date="2026-02-27 17:00")  # fmt: skip
    old = task(**finished, expect_end_date="2026-03-06 17:00")
    assert rows(old, task(**finished, expect_end_date="2026-03-13 17:00")) == []


def crewed(*assignments: dict, resource: dict = CREW, task_columns: dict | None = None, **kw):
    columns = {"task_type": "TT_Rsrc"} | FIVE_DAYS | (task_columns or {})
    return snap([todo("A", **columns)], resources=[resource], assign=list(assignments), **kw)


def assignment(**columns) -> dict:
    return labour_assignment("A", "R1", 40) | columns


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "column, change, before, after",
    [
        ("remain_qty_per_hr", "remaining units per hour changed", "1", "0.5"),
        ("relag_drtn_hr_cnt", "assignment lag changed", "0", "8"),
        ("remain_qty", "remaining units changed", "40", "80"),
        ("rollup_dates_flag", "assignment drives dates changed", "yes", "no"),
    ],
)
def test_an_assignment_input_is_listed(column, change, before, after):
    file_values = {"yes": "Y", "no": "N"}
    old = crewed(assignment(**{column: file_values.get(before, before)}))
    new = crewed(assignment(**{column: file_values.get(after, after)}))
    assert rows(old, new) == [("Resources", change, before, after)]


@pytest.mark.oracle("property")
def test_remaining_units_that_follow_the_budget_are_one_row():
    new = crewed(assignment(target_qty="80", remain_qty="80"))
    changes = [row[1] for row in rows(crewed(assignment()), new)]
    assert changes == ["budgeted labour hours changed", "budgeted units changed"]


@pytest.mark.oracle("property")
def test_remaining_units_of_started_work_are_progress():
    started = dict(status_code="TK_Active", act_start_date="2026-03-02 08:00")
    old = crewed(assignment(), task_columns=started)
    assert rows(old, crewed(assignment(remain_qty="20"), task_columns=started)) == []


@pytest.mark.oracle("property")
def test_remaining_units_that_grew_on_started_work_are_listed():
    """8 h a day of one crew: 200 units left in place of 40 move the finish and are not progress."""
    started = dict(status_code="TK_Active", act_start_date="2026-03-02 08:00")
    old = crewed(assignment(), task_columns=started)
    new = crewed(assignment(remain_qty="200"), task_columns=started)
    assert rows(old, new) == [("Resources", "remaining units changed", "40", "200")]
    steps = half_step(old, new).steps.set_index("step")
    assert steps.at["durations", "shift_wd"] < 0 and steps.at["durations", "changes"] == 1


@pytest.mark.oracle("property")
def test_a_calendar_of_the_resource_is_listed():
    other = CREW | {"clndr_id": "7"}
    assert rows(crewed(assignment()), crewed(assignment(), resource=other)) == [
        ("Resources", "resource calendar changed", "Mon-Fri 8h", "7 days 8h")
    ]


@pytest.mark.oracle("property")
def test_another_project_calendar_is_listed():
    old = task()
    new = snap([todo("A", **FIVE_DAYS)], project={"clndr_id": "7"})
    assert rows(old, new) == [("Calendars", "project calendar changed", "Mon-Fri 8h", "7 days 8h")]


@pytest.mark.oracle("property")
def test_a_planned_start_is_listed_when_the_recalculation_reads_it():
    def planned(date: str):
        return snap([todo("A", **FIVE_DAYS)], project={"plan_start_date": date})

    before_status_date = planned("2026-02-16 08:00")
    assert rows(before_status_date, planned("2026-02-23 08:00")) == []
    assert rows(before_status_date, planned("2026-03-09 08:00")) == [
        ("Options", "project planned start changed", "2026-02-16 08:00", "2026-03-09 08:00")
    ]


# --- the delay analysis counts them at the step that moves ------------------------------------------


def step_read(read, step: str) -> tuple[float, int]:
    row = read.steps.set_index("step").loc[step]
    return row["shift_wd"], int(row["changes"])


STARTED = dict(status_code="TK_Active", act_start_date="2026-03-02 08:00")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "old, new, step, shift_wd",
    [
        # 40 h expected to finish Fri 13 in place of Fri 6: 5 days lost
        (task(expect_end_date="2026-03-06 17:00"), task(expect_end_date="2026-03-13 17:00"), "durations", -5.0),
        # 40 h under way, suspended then resumed Mon 16: Mon 16 to Fri 20, 10 days after Fri 6
        (
            snap([active("A", suspend_date="2026-03-02 08:00", **FIVE_DAYS)]),
            snap([active("A", suspend_date="2026-03-02 08:00", resume_date="2026-03-16 08:00", **FIVE_DAYS)]),
            "progress",
            -10.0,
        ),
        # an external early start on Mon 16: Fri 20 in place of Fri 6
        (task(), task(external_early_start_date="2026-03-16 08:00"), "progress", -10.0),
        # planned start Mon 9, after the status date: Fri 13
        (
            task(),
            snap([todo("A", **FIVE_DAYS)], project={"plan_start_date": "2026-03-09 08:00"}),
            "calendars and options",
            -5.0,
        ),
    ],
    ids=["expected finish", "resume date", "external early start", "planned start"],
)
def test_the_step_that_moves_counts_the_change(old, new, step, shift_wd):
    read = half_step(old, new)
    assert step_read(read, step) == (shift_wd, 1)
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_units_per_hour_move_and_count_at_the_durations_step():
    """80 units at 1 then 0.5 per hour: 160 h, Fri 27 in place of Fri 13 March."""
    columns = dict(target_drtn_hr_cnt="80", remain_drtn_hr_cnt="80")
    slow = labour_assignment("A", "R1", 80, 0.5)
    read = half_step(crewed(labour_assignment("A", "R1", 80), task_columns=columns), crewed(slow, task_columns=columns))
    assert step_read(read, "durations")[0] == -10.0 and step_read(read, "durations")[1] >= 1
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_the_calendar_of_a_resource_counts_at_the_durations_step():
    """80 units on a crew moved to 7 days 08:00-16:00: Wed 11 16:00 in place of Fri 13 17:00, 17 working hours
    of the project calendar gained."""
    columns = dict(target_drtn_hr_cnt="80", remain_drtn_hr_cnt="80")
    crew_work = labour_assignment("A", "R1", 80)
    read = half_step(
        crewed(crew_work, task_columns=columns),
        crewed(crew_work, resource=CREW | {"clndr_id": "7"}, task_columns=columns),
    )
    assert step_read(read, "durations") == (2.12, 1)
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_the_project_calendar_of_the_lags_moves_at_the_last_step():
    """A 40 h, B 40 h, FS with 40 h of lag counted on the project calendar, Mon-Fri 8 h then 7 days
    08:00-16:00. Lag on Mon-Fri: B Mon 16 to Fri 20 17:00. On 7 days: the lag ends Wed 11 at 16:00, B takes
    1 h that Wednesday, then 8 h a day to Wed 18. Read on the later project calendar, Thu 19 and Fri 20 are
    gained: +2.0."""
    lagged = dict(sched={"sched_calendar_on_relationship_lag": "rcal_ProjDefault"})
    tasks = [todo("A", **FIVE_DAYS), todo("B", **FIVE_DAYS)]
    preds = [("A", "B", "FS", 40)]
    week_8h = clndr_data(range(1, 8), [("08:00", "16:00")])
    other = {"clndr_id": "12", "clndr_name": "Every day", "day_hr_cnt": "8", "week_hr_cnt": "56",
             "clndr_data": week_8h}  # fmt: skip
    old = snap(tasks, preds, calendars=[other], **lagged)
    new = snap(tasks, preds, calendars=[other], project={"clndr_id": "12"}, **lagged)
    read = half_step(old, new)
    assert step_read(read, "calendars and options") == (2.0, 1)
    assert read.residual_wd == 0.0
