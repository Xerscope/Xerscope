"""An event typed by the planner, inserted in a plan as new activities, or refused with a reason.

Written from the source texts and the public contract, without the body of ``with_event``.

Sources:
- UFGS 01 32 01.00 10 (August 2026), 3.8.5 Fragmentary Network (Fragnet): "Prepare a proposed fragnet for time
  impact analysis consisting of a sequence of new activities that are proposed to be added to the project schedule
  [...]. Clearly show how the proposed fragnet is to be tied into the project schedule including all predecessors
  and successors to the fragnet activities."
- UFGS 01 32 01.00 10, 3.8.3 Time Impact Analysis: "Unless approved by the Contracting Officer, no other changes may
  be incorporated into the schedule being used to justify the time impact."
- NJDOT Construction Scheduling Manual 2013, 8.2: "Existing relationships and activities should be left intact".
- Oracle P6 Professional 24 help, Start on or after constraint
  (https://docs.oracle.com/cd/F88968_01/client_help/en_US/start_on_or_after_constraint.htm): "A restriction you
  impose on an activity that limits the earliest time it can begin. [...] The early start date of an activity with a
  start on or after constraint cannot be earlier than the imposed date, although the network logic may cause the
  early start to occur later."
- No source settles the tie (finish to start, no lag) nor the words of a refusal: both are xerscope's own contract.

The plan of every test, by hand on calendar 8 (Mon-Fri 08:00-12:00 and 13:00-17:00, 8 h a day), status date Monday
2026-03-02 08:00: A 24 h = 3 days, Mon 2 to Wed 4 March 17:00; B 16 h = 2 days after it, Thu 5 to Fri 6 March 17:00.
"""

import warnings
from dataclasses import replace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from xerkit import done, hours, snap, todo

from xerscope.analysis import cpm
from xerscope.analysis.schedule import event_fragnet

T = pd.Timestamp
FIRST_DAY = T("2026-03-02")
PLAN_FINISH = T("2026-03-06 17:00")


def plan_of_two_tasks():
    """Return the plan of the module docstring: A 24 h, then B 16 h."""
    return snap([todo("A", **hours(24)), todo("B", **hours(16))], [("A", "B", "FS", 0)])


def late_approval(**changes) -> event_fragnet.Event:
    """Return event EV1: 2 days then 1 day, after A, holding B, from Monday 2 March; ``changes`` replace fields."""
    event = event_fragnet.Event(
        code="EV1",
        name="Late approval",
        first_day=FIRST_DAY,
        steps=(event_fragnet.EventStep("Wait for the approval", 2), event_fragnet.EventStep("Order again", 1)),
        predecessors=("A",),
        successors=("B",),
    )
    return replace(event, **changes)


def one_step(duration_d: float) -> tuple[event_fragnet.EventStep, ...]:
    """Return the steps of an event made of one activity of ``duration_d`` days."""
    return (event_fragnet.EventStep("Wait for the approval", duration_d),)


def tasks_by_code(plan) -> pd.DataFrame:
    """Return the tasks of ``plan`` indexed by Activity ID."""
    return plan.tasks.set_index("task_code")


def is_blank(value) -> bool:
    """Tell whether a cell holds nothing: an empty text or a missing value."""
    return pd.isna(value) or value == ""


# --- what is added to the plan ------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_steps_of_the_event_are_added_after_the_tasks_of_the_plan():
    """Equivalence partition, a valid event of two steps. UFGS 3.8.5: "a sequence of new activities [...] added to the
    project schedule": 2 tasks + 2 steps = 4, the steps numbered from the event's code."""
    assert late_approval().step_codes == ("EV1-1", "EV1-2")

    impacted = event_fragnet.with_event(plan_of_two_tasks(), late_approval())

    assert impacted.tasks["task_code"].tolist() == ["A", "B", "EV1-1", "EV1-2"]
    assert impacted.tasks["task_id"].tolist()[2:] == ["EV1-1", "EV1-2"]
    assert impacted.tasks["task_name"].tolist()[2:] == ["Wait for the approval", "Order again"]


@pytest.mark.oracle("standard")
def test_the_event_is_tied_to_its_predecessors_and_successors_and_the_links_of_the_plan_stay():
    """Equivalence partition, the same event. UFGS 3.8.5: tied "including all predecessors and successors"; NJDOT 8.2:
    "Existing relationships [...] should be left intact": A to B stays first. In sequence: A to EV1-1, EV1-1 to EV1-2,
    EV1-2 to B, so 1 + 3 = 4 links, finish to start without lag in hours or in days, all inside the project."""
    links = event_fragnet.with_event(plan_of_two_tasks(), late_approval()).relationships

    ends = list(zip(links["pred_code"], links["succ_code"], strict=True))
    assert ends[0] == ("A", "B")
    assert sorted(ends[1:]) == [("A", "EV1-1"), ("EV1-1", "EV1-2"), ("EV1-2", "B")]
    assert links["type"].tolist() == ["FS"] * 4
    assert links["lag_hr"].tolist() == [0] * 4
    assert links["lag_d"].tolist() == [0] * 4
    assert links["is_external"].tolist() == [False] * 4


@pytest.mark.oracle("standard")
def test_every_predecessor_and_every_successor_is_tied():
    """Equivalence partition, two tasks at each end. UFGS 3.8.5: "including all predecessors and successors": A and C
    to the only step, the step to B and E, so 4 links."""
    plan = snap([todo(code, **hours(8)) for code in ("A", "B", "C", "E")])
    event = late_approval(steps=one_step(1), predecessors=("A", "C"), successors=("B", "E"))

    links = event_fragnet.with_event(plan, event).relationships

    ends = sorted(zip(links["pred_code"], links["succ_code"], strict=True))
    assert ends == [("A", "EV1-1"), ("C", "EV1-1"), ("EV1-1", "B"), ("EV1-1", "E")]


@pytest.mark.oracle("standard")
def test_a_step_lasts_its_days_and_only_the_first_waits_for_the_first_day():
    """Equivalence partition, first step and later step. Calendar 8 has 8 h a day: 2 x 8 = 16 h, 1 x 8 = 8 h. Oracle:
    start on or after "limits the earliest time it can begin": CS_MSOA on the first day of the event, on the step that
    opens it only."""
    tasks = tasks_by_code(event_fragnet.with_event(plan_of_two_tasks(), late_approval()))
    first, second = tasks.loc["EV1-1"], tasks.loc["EV1-2"]

    assert (first["target_drtn_hr_cnt"], first["remain_drtn_hr_cnt"]) == (16, 16)
    assert (first["original_d"], first["remaining_d"]) == (2, 2)
    assert (first["cstr_type"], first["cstr_date"]) == ("CS_MSOA", T("2026-03-02 00:00"))
    assert (second["target_drtn_hr_cnt"], second["remain_drtn_hr_cnt"]) == (8, 8)
    assert (second["original_d"], second["remaining_d"]) == (1, 1)
    assert is_blank(second["cstr_type"])
    assert is_blank(second["cstr_date"])


@pytest.mark.oracle("property")
def test_a_step_is_work_not_started_on_the_calendar_of_the_project():
    """Equivalence partition, no calendar given: the project's, 8 (8 h a day). The activities are "proposed" (UFGS
    3.8.5): none is started, and none has an actual date."""
    steps = tasks_by_code(event_fragnet.with_event(plan_of_two_tasks(), late_approval())).loc[["EV1-1", "EV1-2"]]

    assert steps["clndr_id"].tolist() == ["8", "8"]
    assert steps["hours_per_day"].tolist() == [8, 8]
    assert steps["task_type"].tolist() == ["TT_Task", "TT_Task"]
    assert steps["type"].tolist() == ["Task dependent", "Task dependent"]
    assert steps["status_code"].tolist() == ["TK_NotStart", "TK_NotStart"]
    assert steps["status"].tolist() == ["Not started", "Not started"]
    assert steps[["act_start_date", "act_end_date"]].isna().all(axis=None)


@pytest.mark.oracle("property")
def test_the_days_of_the_event_are_days_of_the_calendar_it_names():
    """Equivalence partition, calendar 10 named (Mon-Fri 08:00-18:00, 10 h a day): 2 x 10 = 20 h, 1 x 10 = 10 h."""
    steps = tasks_by_code(event_fragnet.with_event(plan_of_two_tasks(), late_approval(clndr_id="10"))).loc[
        ["EV1-1", "EV1-2"]
    ]

    assert steps["clndr_id"].tolist() == ["10", "10"]
    assert steps["hours_per_day"].tolist() == [10, 10]
    assert steps["target_drtn_hr_cnt"].tolist() == [20, 10]
    assert steps["remain_drtn_hr_cnt"].tolist() == [20, 10]


# --- what the event does to the dates -----------------------------------------------------------


@pytest.mark.oracle("standard")
def test_the_event_moves_the_work_it_holds_by_its_duration():
    """Calculation by hand. A ends Wed 4 March 17:00. EV1-1, 2 days after it: Thu 5 08:00 to Fri 6 17:00 (its first day,
    Mon 2, is past: Oracle, "the network logic may cause the early start to occur later"). EV1-2, 1 day: over the
    weekend, Mon 9 08:00 to 17:00. B, 2 days: Tue 10 and Wed 11, ends 17:00."""
    dates = cpm.schedule(event_fragnet.with_event(plan_of_two_tasks(), late_approval())).frame

    assert dates.loc["A", "ef"] == T("2026-03-04 17:00")
    assert (dates.loc["EV1-1", "es"], dates.loc["EV1-1", "ef"]) == (T("2026-03-05 08:00"), T("2026-03-06 17:00"))
    assert (dates.loc["EV1-2", "es"], dates.loc["EV1-2", "ef"]) == (T("2026-03-09 08:00"), T("2026-03-09 17:00"))
    assert dates.loc["B", "ef"] == T("2026-03-11 17:00")


@pytest.mark.oracle("standard")
def test_an_event_of_no_duration_after_the_first_day_moves_nothing():
    """Boundary value, 0 days, the shortest event accepted. A ends Wed 4 March 17:00, the event adds no hour and its
    first day (Mon 2) is past: B keeps Thu 5 and Fri 6, the finish stays Fri 6 March 17:00."""
    plan = plan_of_two_tasks()
    assert cpm.schedule(plan).finish == PLAN_FINISH

    impacted = event_fragnet.with_event(plan, late_approval(steps=one_step(0)))

    assert cpm.schedule(impacted).finish == PLAN_FINISH


@pytest.mark.oracle("standard")
def test_an_event_does_not_start_before_its_first_day():
    """Boundary value, 0 days, first day after the end of A. Oracle: the early start "cannot be earlier than the imposed
    date": the event stands at Tue 10 March 08:00, the first working hour of its first day; B, 2 days, takes Tue 10 and
    Wed 11, ends 17:00."""
    event = late_approval(steps=one_step(0), first_day=T("2026-03-10"))

    dates = cpm.schedule(event_fragnet.with_event(plan_of_two_tasks(), event)).frame

    assert dates.loc["EV1-1", "es"] == T("2026-03-10 08:00")
    assert dates.loc["B", "ef"] == T("2026-03-11 17:00")


@pytest.mark.oracle("standard")
def test_the_hour_typed_with_the_first_day_is_not_read():
    """Equivalence partition, a first day with an hour: Tue 10 March 14:00, 0 days. An event begins on a day, so the
    constraint is that day at 00:00 and the dates are those of the test above: EV1-1 Tue 10 March 08:00, B ends Wed 11
    March 17:00. Read as an hour, it would hold EV1-1 to 14:00 and B, 16 h, to Thu 12 March 14:00."""
    event = late_approval(steps=one_step(0), first_day=T("2026-03-10 14:00"))

    impacted = event_fragnet.with_event(plan_of_two_tasks(), event)

    assert tasks_by_code(impacted).loc["EV1-1", "cstr_date"] == T("2026-03-10 00:00")
    dates = cpm.schedule(impacted).frame
    assert dates.loc["EV1-1", "es"] == T("2026-03-10 08:00")
    assert dates.loc["B", "ef"] == T("2026-03-11 17:00")


@pytest.mark.oracle("standard")
def test_an_event_without_predecessor_starts_on_its_first_day():
    """Equivalence partition, no predecessor (the field left out). First day Mon 9 March, 1 day: Mon 9 08:00 to 17:00;
    B, 2 days: Tue 10 and Wed 11, ends 17:00."""
    event = event_fragnet.Event("EV1", "Late approval", T("2026-03-09"), one_step(1), successors=("B",))

    dates = cpm.schedule(event_fragnet.with_event(plan_of_two_tasks(), event)).frame

    assert (dates.loc["EV1-1", "es"], dates.loc["EV1-1", "ef"]) == (T("2026-03-09 08:00"), T("2026-03-09 17:00"))
    assert dates.loc["B", "ef"] == T("2026-03-11 17:00")


@pytest.mark.oracle("property")
def test_a_complete_predecessor_is_accepted():
    """Equivalence partition, a predecessor already complete: D done, the event after it holds B. Only a complete
    successor has nothing left to hold."""
    plan = snap([done("D"), todo("B", **hours(16))])

    links = event_fragnet.with_event(plan, late_approval(steps=one_step(1), predecessors=("D",))).relationships

    assert list(zip(links["pred_code"], links["succ_code"], strict=True)) == [("D", "EV1-1"), ("EV1-1", "B")]


# --- what stays as it was -----------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_event_without_duration_is_the_same_event_at_zero_days():
    """Metamorphic relation: every step at 0 days, every other field equal; the event it comes from keeps 2 and 1."""
    event = late_approval()

    without = event.without_duration()

    assert without == late_approval(
        steps=(event_fragnet.EventStep("Wait for the approval", 0), event_fragnet.EventStep("Order again", 0))
    )
    assert [step.duration_d for step in event.steps] == [2, 1]


@pytest.mark.oracle("property")
def test_the_plan_given_is_left_as_it_was():
    """Invariant (UFGS 3.8.3, "no other changes"): the plan keeps its 2 tasks and 1 link, cell for cell, and its finish.
    ``replace`` gives a snapshot without the cached calculation, so the second finish is calculated again."""
    plan = plan_of_two_tasks()
    tasks_before, links_before = plan.tasks.copy(deep=True), plan.relationships.copy(deep=True)

    event_fragnet.with_event(plan, late_approval())

    assert (len(plan.tasks), len(plan.relationships)) == (2, 1)
    assert_frame_equal(plan.tasks, tasks_before)
    assert_frame_equal(plan.relationships, links_before)
    assert cpm.schedule(replace(plan)).finish == PLAN_FINISH


@pytest.mark.oracle("property")
def test_the_tasks_of_the_plan_keep_every_value_in_the_plan_with_the_event():
    """Invariant (NJDOT 8.2, activities "left intact"): the rows of A and B are those of the plan. An integer column may
    become a decimal one: the values are compared, not the types."""
    plan = plan_of_two_tasks()

    impacted = event_fragnet.with_event(plan, late_approval())

    kept = impacted.tasks.iloc[:2].reset_index(drop=True)
    assert_frame_equal(kept, plan.tasks.reset_index(drop=True), check_dtype=False)


@pytest.mark.oracle("property")
def test_the_date_columns_keep_their_type():
    """Invariant: a date column of the tasks has the same type with the event as without."""
    plan = plan_of_two_tasks()
    date_columns = plan.tasks.select_dtypes("datetime").columns
    assert {"cstr_date", "act_start_date", "start", "finish"} <= set(date_columns)

    impacted = event_fragnet.with_event(plan, late_approval())

    assert impacted.tasks[date_columns].dtypes.to_dict() == plan.tasks[date_columns].dtypes.to_dict()


@pytest.mark.oracle("property")
def test_the_yes_no_columns_stay_yes_no_and_are_false_on_the_steps():
    """Invariant: a boolean column of the tasks is still boolean, and a step is none of what they flag (not complete,
    not started, no milestone, no level of effort...)."""
    plan = plan_of_two_tasks()
    flags = plan.tasks.select_dtypes("bool").columns
    assert {"is_complete", "is_started", "is_milestone", "is_loe", "is_wbs_summary"} <= set(flags)

    impacted = event_fragnet.with_event(plan, late_approval())

    assert set(impacted.tasks.select_dtypes("bool").columns) == set(flags)
    assert not impacted.tasks[flags].iloc[2:].any(axis=None)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("table", ["tasks", "relationships"])
def test_no_text_of_the_plan_with_the_event_is_missing(table):
    """Invariant: a text column without a missing value in the plan has none with the event. What the event does not
    say (WBS, second constraint, P6's own link number...) is an empty text, as in a plan read from a file."""
    plan = plan_of_two_tasks()
    rows = getattr(plan, table)
    text_columns = [column for column in rows.columns if pd.api.types.is_string_dtype(rows[column])]
    assert not rows[text_columns].isna().any(axis=None)

    impacted = event_fragnet.with_event(plan, late_approval())

    assert not getattr(impacted, table)[text_columns].isna().any(axis=None)
    unsaid = {"tasks": "wbs_code", "relationships": "task_pred_id"}[table]
    assert getattr(impacted, table)[unsaid].tolist()[-2:] == ["", ""]


@pytest.mark.oracle("property")
def test_inserting_an_event_raises_no_warning():
    """Invariant: no warning of pandas or numpy, turned into errors here, comes from the insertion."""
    plan = plan_of_two_tasks()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        impacted = event_fragnet.with_event(plan, late_approval())

    assert len(impacted.tasks) == 4


# --- what is refused ----------------------------------------------------------------------------

UNKNOWN_TASK = "not in the update of 2026-03-02: Q."
UNKNOWN_CALENDAR = "its calendar is not in the update of 2026-03-02."
NO_STEP = "an event needs at least one activity."
BAD_DURATION = "a duration is a number of days, 0 or more."
NO_SUCCESSOR = "pick at least one task it holds: without one it moves nothing."
CODE_TAKEN = "already a Task ID of the plan: EV1-1."
LOE_AT_AN_END = "a level of effort or a WBS summary drives nothing: L."
SUMMARY_AT_AN_END = "a level of effort or a WBS summary drives nothing: W."
COMPLETE_SUCCESSOR = "already complete, nothing left to hold: D."


def plan_of_refusals(*more_codes: str):
    """Return a plan of 2026-03-02 with A and B to do, D complete, L a level of effort, W a WBS summary, and
    ``more_codes`` to do."""
    return snap(
        [
            todo("A", **hours(24)),
            todo("B", **hours(16)),
            done("D"),
            todo("L", task_type="TT_LOE"),
            todo("W", task_type="TT_WBS"),
            *(todo(code) for code in more_codes),
        ],
        [("A", "B", "FS", 0)],
    )


def refusal(plan, event: event_fragnet.Event) -> str:
    """Return the message ``with_event`` refuses ``event`` with."""
    with pytest.raises(event_fragnet.EventError) as refused:
        event_fragnet.with_event(plan, event)
    return str(refused.value)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("changes", "message"),
    [
        pytest.param({"predecessors": ("Q",)}, UNKNOWN_TASK, id="unknown predecessor"),
        pytest.param({"successors": ("Q",)}, UNKNOWN_TASK, id="unknown successor"),
        pytest.param(
            {"predecessors": ("Q",), "successors": ("R",)},
            "not in the update of 2026-03-02: Q, R.",
            id="unknown at both ends",
        ),
        pytest.param({"clndr_id": "99"}, UNKNOWN_CALENDAR, id="unknown calendar"),
        pytest.param({"steps": ()}, NO_STEP, id="no step"),
        pytest.param({"steps": one_step(-1)}, BAD_DURATION, id="negative duration"),
        pytest.param({"steps": one_step(float("nan"))}, BAD_DURATION, id="duration not a number"),
        pytest.param({"steps": one_step(float("inf"))}, BAD_DURATION, id="infinite duration"),
        pytest.param(
            {
                "steps": (
                    event_fragnet.EventStep("Wait for the approval", 2),
                    event_fragnet.EventStep("Order again", -1),
                )
            },
            BAD_DURATION,
            id="negative duration of a later step",
        ),
        pytest.param({"successors": ()}, NO_SUCCESSOR, id="no successor"),
        pytest.param({"predecessors": ("L",)}, LOE_AT_AN_END, id="level of effort before"),
        pytest.param({"successors": ("L",)}, LOE_AT_AN_END, id="level of effort after"),
        pytest.param({"predecessors": ("W",)}, SUMMARY_AT_AN_END, id="WBS summary before"),
        pytest.param({"successors": ("W",)}, SUMMARY_AT_AN_END, id="WBS summary after"),
        pytest.param({"successors": ("D",)}, COMPLETE_SUCCESSOR, id="complete successor"),
    ],
)
def test_an_event_that_cannot_be_read_on_the_plan_is_refused_with_its_reason(changes, message):
    """Decision table, one fault a row on an event otherwise valid: the event's name, then the reason."""
    assert refusal(plan_of_refusals(), late_approval(**changes)) == f"Late approval: {message}"


@pytest.mark.oracle("property")
def test_an_event_whose_code_is_taken_is_refused():
    """Decision table, last row: the plan already holds an activity EV1-1."""
    assert refusal(plan_of_refusals("EV1-1"), late_approval()) == f"Late approval: {CODE_TAKEN}"


@pytest.mark.oracle("property")
def test_a_duration_is_accepted_up_to_the_longest_the_engine_schedules():
    """Boundary value, ``cpm.MAX_HOURS`` = 1 000 000 h: on 8 h a day, 125 000 days = 1 000 000 h is accepted,
    125 001 days = 1 000 008 h is refused."""
    plan = plan_of_two_tasks()

    longest = event_fragnet.with_event(plan, late_approval(steps=one_step(125_000)))

    assert tasks_by_code(longest).loc["EV1-1", "remain_drtn_hr_cnt"] == 1_000_000
    assert refusal(plan, late_approval(steps=one_step(125_001))) == f"Late approval: {BAD_DURATION}"


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("changes", "message"),
    [
        pytest.param({"predecessors": ("Q",), "clndr_id": "99"}, UNKNOWN_TASK, id="task before calendar"),
        pytest.param({"clndr_id": "99", "steps": ()}, UNKNOWN_CALENDAR, id="calendar before steps"),
        pytest.param({"steps": (), "successors": ()}, NO_STEP, id="steps before successor"),
        pytest.param({"steps": one_step(-1), "successors": ()}, BAD_DURATION, id="duration before successor"),
        pytest.param({"successors": ()}, NO_SUCCESSOR, id="successor before code taken"),
        pytest.param({"predecessors": ("L",)}, CODE_TAKEN, id="code taken before level of effort"),
    ],
)
def test_the_first_of_two_faults_is_the_one_told(changes, message):
    """Decision table, two faults a row, neighbours in the order of the contract; the plan holds EV1-1 already."""
    assert refusal(plan_of_refusals("EV1-1"), late_approval(**changes)) == f"Late approval: {message}"


@pytest.mark.oracle("property")
def test_a_level_of_effort_is_told_before_a_complete_successor():
    """Decision table, the last two faults together: L is a level of effort, D is complete."""
    event = late_approval(successors=("L", "D"))

    assert refusal(plan_of_refusals(), event) == f"Late approval: {LOE_AT_AN_END}"
