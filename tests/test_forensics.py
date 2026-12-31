"""Half-step reading of one week (analysis/updates/forensics/): hand-checked shifts, invariants.

Source: AACE RP 29R-03 (rev. April 25, 2011) MIP 3.4, Observational / Dynamic / Contemporaneous
Split, 3.4.K.4 (bifurcation: the progress-only half-step update).

Every schedule is on the C8 calendar (Mon-Fri, 08:00-12:00 and 13:00-17:00), data date
Monday 2 March 2026 08:00 unless stated: a 40 h activity runs Monday to Friday 17:00.
"""

from dataclasses import fields, replace
from pathlib import Path

import pandas as pd
import pytest
import xerkit
from conftest import P6_CORPUS_HINT, missing
from xerkit import FM, MON_FRI_8H, active, clndr_data, done, labour_assignment, snap, todo, xer_text

from xerscope.analysis.schedule.cpm import LINK_COLUMNS, NOT_READ, CycleError, has_same_inputs, schedule
from xerscope.analysis.updates.changelog import changelog
from xerscope.analysis.updates.forensics import (
    AS_SCHEDULED,
    BEYOND_LOOKAHEAD,
    LAST_ACTIVITY,
    MANDATORY_FINISH,
    MUST_FINISH_BY,
    STEP_NAMES,
    STEPS,
    WITHIN_LOOKAHEAD,
    engine_gap_wd,
    finish_case,
    half_step,
    half_step_series,
    longest_path_float_d,
    revisions_by_horizon,
)
from xerscope.analysis.updates.forensics import reading as half_step_reading
from xerscope.store import SnapshotStore
from xerscope.xer import Snapshot, build_snapshot, read_xer

WEEK_LATER = "2026-03-09 08:00"  # the Monday after the default data date


def week(duration_hr: int = 40) -> dict:
    return dict(target_drtn_hr_cnt=str(duration_hr), remain_drtn_hr_cnt=str(duration_hr))


def chain(*codes: str) -> list[tuple]:
    return [(before, after, "FS", 0) for before, after in zip(codes, codes[1:], strict=False)]


def shifts(read) -> dict[str, float]:
    return read.steps.set_index("step")["shift_wd"].to_dict()


# --- the week read step by step -------------------------------------------------------------------

THREE_WEEKS = snap([todo("A", **week()), todo("B", **week()), todo("C", **week())], chain("A", "B", "C"))


@pytest.mark.oracle("property")
def test_a_week_without_change_moves_nothing():
    """Metamorphic: the same file twice, every step 0.0 (never -0.0) and no residual."""
    read = half_step(THREE_WEEKS, THREE_WEEKS)
    assert read.steps["step"].tolist() == [AS_SCHEDULED, *STEP_NAMES]
    assert read.steps["shift_wd"].iloc[1:].tolist() == [0.0] * len(STEP_NAMES)
    assert read.residual_wd == 0.0 and read.slip_wd == 0.0 and read.replanning_wd == 0.0
    assert (read.matched, read.added, read.deleted) == (3, 0, 0)


@pytest.mark.oracle("standard")
def test_a_delay_absorbed_by_compression_reads_as_slip_then_replanning():
    """AACE 29R-03 MIP 3.4 (3.4.K.4.d to f): the slip due to progress and the one due to revisions, read apart.

    Hand calculation. Earlier: A Mon 2 - Fri 6, B Mon 9 - Fri 13, C Mon 16 - Fri 20 17:00. Later,
    data date Mon 9: A still has 16 h, so finishes Tue 10 17:00; B Wed 11 - Tue 17; C Wed 18 - Tue
    24: progress alone loses 2 wd. B is then cut to 24 h (Wed 11 - Fri 13), C back to Mon 16 - Fri
    20: the durations step gains the 2 wd. The finish shown has not moved.
    """
    later = snap(
        [
            active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="16", target_drtn_hr_cnt="40"),
            todo("B", **week(24)),
            todo("C", **week()),
        ],
        chain("A", "B", "C"),
        data_date=WEEK_LATER,
    )
    read = half_step(THREE_WEEKS, later)
    assert read.old_finish == read.new_finish == pd.Timestamp("2026-03-20 17:00")
    assert read.finish_before_replanning == pd.Timestamp("2026-03-24 17:00")
    assert shifts(read)["progress"] == -2.0 and shifts(read)["durations"] == 2.0
    assert read.slip_wd == -2.0 and read.replanning_wd == 2.0 and read.residual_wd == 0.0
    by_step = read.steps.set_index("step")["changes"]
    assert by_step["progress"] == 2  # A started, A % complete
    assert by_step["durations"] == 2  # B: original duration changed, remaining duration cut


@pytest.mark.oracle("standard")
def test_a_link_added_moves_the_finish_at_the_logic_step():
    """A and B in parallel end Fri 6; linked A -> B, B runs Mon 9 - Fri 13: 5 wd lost, at logic alone."""
    parallel = snap([todo("A", **week()), todo("B", **week())])
    linked = snap([todo("A", **week()), todo("B", **week())], chain("A", "B"))
    read = half_step(parallel, linked)
    assert shifts(read)["logic"] == -5.0
    assert read.steps.set_index("step").loc[["progress", "scope", "durations", "constraints"], "shift_wd"].eq(0).all()
    assert read.residual_wd == 0.0


@pytest.mark.oracle("standard")
def test_an_activity_added_at_the_end_moves_the_finish_at_the_scope_step():
    """D (40 h) after A enters with its link at the scope step: Mon 9 - Fri 13, 5 wd lost there."""
    one = snap([todo("A", **week())])
    two = snap([todo("A", **week()), todo("D", **week())], chain("A", "D"))
    read = half_step(one, two)
    assert shifts(read)["scope"] == -5.0 and shifts(read)["logic"] == 0.0
    assert (read.matched, read.added, read.deleted) == (1, 1, 0)


@pytest.mark.oracle("standard")
def test_a_start_on_constraint_moves_the_finish_at_the_constraints_step():
    """Start On Mon 9 on A: A runs Mon 9 - Fri 13 instead of Mon 2 - Fri 6, 5 wd lost at constraints."""
    free = snap([todo("A", **week())])
    held = snap([todo("A", cstr_type="CS_MSO", cstr_date="2026-03-09 08:00", **week())])
    read = half_step(free, held)
    assert shifts(read)["constraints"] == -5.0 and read.residual_wd == 0.0


@pytest.mark.oracle("standard")
def test_a_calendar_change_moves_the_finish_at_the_last_step():
    """A moved to 10 h days: 40 h end Thu 5 18:00, read on the project calendar (8 h days) as 1 wd gained."""
    eight = snap([todo("A", **week())])
    ten = snap([todo("A", clndr_id="C10", **week())])
    read = half_step(eight, ten)
    assert shifts(read)["calendars and options"] == 1.0 and read.residual_wd == 0.0


@pytest.mark.oracle("standard")
def test_a_remaining_duration_increased_on_started_work_is_a_revision_not_progress():
    """3.4.K.4: a decreased remaining duration is progress data (b.iv), an increase is a non-progress revision.

    A started Mon 2 with 40 h left; a week later still 48 h left. Progress alone: the 40 h run from Mon 9,
    finish Fri 13 (5 wd lost). Durations: 48 h = 6 days, Mon 9 to Mon 16 17:00 (1 wd more).
    """
    earlier = snap([active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="40", target_drtn_hr_cnt="40")])
    later = snap(
        [active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="48", target_drtn_hr_cnt="40")],
        data_date=WEEK_LATER,
    )
    read = half_step(earlier, later)
    assert shifts(read)["progress"] == -5.0 and shifts(read)["durations"] == -1.0
    assert read.period_wd == 5.0 and read.is_slip_beyond_period is False


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("kind", "percent_now", "progress_wd", "durations_wd", "cuts"),
    [
        pytest.param("CP_Phys", 20, -5.0, 10.0, 1, id="physical-unchanged"),
        pytest.param("cp_phys", 20, -5.0, 10.0, 1, id="physical-any-case"),
        pytest.param("CP_Phys", 30, 5.0, 0.0, 0, id="physical-increased"),
        pytest.param("CP_Drtn", 20, 5.0, 0.0, 0, id="duration-type"),
        pytest.param("CP_Units", 20, 5.0, 0.0, 0, id="units-type"),
    ],
)
def test_a_remaining_duration_cut_without_physical_progress_is_a_revision(
    kind, percent_now, progress_wd, durations_wd, cuts
):
    """3.4.K.4: a remaining duration "changed without a change in percent complete" is a non-progress revision.

    A started Mon 23 February, 120 h left on Mon 2 March (finish Fri 20), 40 h a week later. Cut with the Physical
    % complete still 20: progress alone runs the 120 h from Mon 9 to Fri 27 (5 wd lost), the durations bring 40 h,
    Fri 13 (10 wd gained), and the changelog lists the cut. Otherwise the 40 h are progress: Fri 13, 5 wd gained.
    """
    shared = dict(act_start_date="2026-02-23 08:00", target_drtn_hr_cnt="160", complete_pct_type=kind)
    earlier = snap([active("A", remain_drtn_hr_cnt="120", phys_complete_pct="20", **shared)])
    later = snap(
        [active("A", remain_drtn_hr_cnt="40", phys_complete_pct=str(percent_now), **shared)], data_date=WEEK_LATER
    )
    read = half_step(earlier, later)
    assert (shifts(read)["progress"], shifts(read)["durations"]) == (progress_wd, durations_wd)
    assert (changelog(earlier, later)["change"] == "remaining duration cut").sum() == cuts
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_the_remaining_duration_of_started_level_of_effort_falls_without_being_a_revision():
    """P6 computes the duration of level of effort from its relationships: nobody revises it, and no % is entered."""
    shared = dict(task_type="TT_LOE", act_start_date="2026-02-23 08:00", complete_pct_type="CP_Phys")
    earlier = snap([active("L", remain_drtn_hr_cnt="120", **shared)])
    later = snap([active("L", remain_drtn_hr_cnt="80", **shared)], data_date=WEEK_LATER)
    assert "remaining duration cut" not in set(changelog(earlier, later)["change"])


@pytest.mark.oracle("standard")
def test_a_remaining_duration_with_a_fraction_of_an_hour_is_carried_onto_whole_hours():
    """A file whose durations are all whole hours reads them as integers; the next update holds 19.2 h.
    The value must be carried as it is, not refused nor rounded.

    A started Mon 2 with 40 h left (finish Fri 6 17:00). A week later, status date Mon 9 08:00, 19.2 h
    left: Mon 8 h, Tue 8 h, Wed 3.2 h, finish Wed 11 at 11:12. From Fri 6 17:00 that is 19.2 working
    hours, 2.4 wd lost, all of it progress (a decreased remaining duration, 3.4.K.4.b).
    """
    earlier = snap([active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="40", target_drtn_hr_cnt="40")])
    later = snap(
        [active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="19.2", target_drtn_hr_cnt="40")],
        data_date=WEEK_LATER,
    )
    read = half_step(earlier, later)
    assert read.finish_before_replanning == pd.Timestamp("2026-03-11 11:12")
    assert shifts(read)["progress"] == -2.4 and shifts(read)["durations"] == 0.0
    assert read.residual_wd == 0.0


# --- progress on resource-dependent work ------------------------------------------------------------
#
# "The activity's duration is determined by the availability of resources to work on the activity" (Oracle P6
# Professional 24 help, Resource dependent activity): the remaining duration of such work is the remaining units of its
# assignments / units per hour. docs/formulas.md 5.1 reads a decreased remaining duration of started work as progress
# and every other change of it as a revision, so the assignments go where the remaining duration goes.
# One resource on C8; 80 h from Mon 2 March end Fri 13 March 17:00.

CREW = [{"rsrc_id": "R1", "rsrc_short_name": "CREW", "rsrc_type": "RT_Labor", "clndr_id": "C8"}]


def crew_units(task_code: str, remaining_units: float, units_per_hour: float = 1) -> dict:
    """The crew's assignment on an 80 unit activity, ``remaining_units`` left, the rest of the 80 spent."""
    spent_units = max(0, 80 - remaining_units)
    assignment = labour_assignment(task_code, "R1", 80, units_per_hour)
    return assignment | {"remain_qty": f"{remaining_units:g}", "act_reg_qty": f"{spent_units:g}"}


def started_monday(task_code: str, remaining_hr: float, task_type: str = "TT_Rsrc") -> dict:
    """An 80 h activity started Mon 2 March 08:00 with ``remaining_hr`` left."""
    columns = dict(target_drtn_hr_cnt="80", remain_drtn_hr_cnt=f"{remaining_hr:g}", task_type=task_type)
    return active(task_code, act_start_date="2026-03-02 08:00", **columns)


def crew_week(remaining_units: float, units_per_hour: float = 1, task_type: str = "TT_Rsrc"):
    """The half-step of A, 80 h planned from Mon 2 March, read a week after its start."""
    remaining_hr = remaining_units / units_per_hour
    start = {"plan_start_date": "2026-03-02 08:00"}
    planned = [todo("A", task_type=task_type, **week(80))]
    earlier = snap(planned, resources=CREW, assign=[crew_units("A", 80)], project=start)
    later = snap(
        [started_monday("A", remaining_hr, task_type)],
        resources=CREW,
        assign=[crew_units("A", remaining_units, units_per_hour)],
        project=start,
        data_date=WEEK_LATER,
    )
    return half_step(earlier, later)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("remaining_units", "units_per_hour", "progress_wd", "durations_wd"),
    [
        # 40 h from Mon 9: Fri 13 17:00, the planned finish.
        pytest.param(40, 1, 0.0, 0.0, id="on-plan"),
        # 56 h = 7 days from Mon 9: Tue 17 17:00, 2 days after Fri 13.
        pytest.param(56, 1, -2.0, 0.0, id="late"),
        # An increase is a revision. Progress leaves the 80 h, from Mon 9: Fri 20, 5 days. Then 88 h: Mon 23, 1 more.
        pytest.param(88, 1, -5.0, -1.0, id="increased"),
        # 40 units / 2 per hour = 20 h (8 + 8 + 4): Wed 11 12:00. To Fri 13 17:00: 4 + 8 + 8 = 20 h = 2.5 days gained.
        # Convention: the rate goes with the remaining duration it gives.
        pytest.param(40, 2, 2.5, 0.0, id="rate-raised"),
    ],
)
def test_progress_on_resource_dependent_work_is_read_at_the_progress_step(
    remaining_units, units_per_hour, progress_wd, durations_wd
):
    """Equivalence classes of the remaining work a week after the start: on plan, late, increased, rate changed."""
    read = crew_week(remaining_units, units_per_hour)
    assert (shifts(read)["progress"], shifts(read)["durations"]) == (progress_wd, durations_wd)
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
@pytest.mark.parametrize("remaining_units", [40, 56])
def test_resource_dependent_work_reads_as_its_task_dependent_twin(remaining_units):
    """Metamorphic: at 1 unit per hour on the activity's own calendar, units and hours are the same work, so the
    activity type changes no step."""
    resource_dependent = shifts(crew_week(remaining_units))
    task_dependent = shifts(crew_week(remaining_units, task_type="TT_Task"))
    assert [resource_dependent[step] for step in STEP_NAMES] == [task_dependent[step] for step in STEP_NAMES]


@pytest.mark.oracle("property")
def test_a_week_of_resource_dependent_progress_alone_is_not_rescheduled_for_the_durations_step(monkeypatch):
    """State transition: once progress has carried A's assignment, no later step changes an input of the engine.

    Three recalculations: the earlier update, the progress step, the later update.
    """
    scheduled = []
    monkeypatch.setattr(half_step_reading, "schedule", lambda plan: scheduled.append(plan) or schedule(plan))
    crew_week(40)
    assert len(scheduled) == 3


@pytest.mark.oracle("property")
def test_units_left_as_they_were_beside_progressed_work_are_not_rescheduled(monkeypatch):
    """State transition, two activities: A progresses, the units of B, not started, do not move.

    A's assignment comes first in both files and must not pass behind B's: the durations step would then see
    another table. Three recalculations: the earlier update, the progress step, the later update.
    """
    scheduled = []
    monkeypatch.setattr(half_step_reading, "schedule", lambda plan: scheduled.append(plan) or schedule(plan))
    start = {"plan_start_date": "2026-03-02 08:00"}
    after_a = todo("B", task_type="TT_Rsrc", **week(40))
    units_of_b = labour_assignment("B", "R1", 40)
    planned = [todo("A", task_type="TT_Rsrc", **week(80)), after_a]
    earlier = snap(planned, chain("A", "B"), resources=CREW, assign=[crew_units("A", 80), units_of_b], project=start)
    later = snap(
        [started_monday("A", 40), after_a],
        chain("A", "B"),
        resources=CREW,
        assign=[crew_units("A", 40), units_of_b],
        project=start,
        data_date=WEEK_LATER,
    )
    half_step(earlier, later)
    assert len(scheduled) == 3


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("units", "durations_wd"),
    [
        pytest.param(120, -5.0, id="increased"),  # 15 days from Mon 2: Fri 20, 5 days after Fri 13
        pytest.param(40, 5.0, id="decreased"),  # 5 days from Mon 2: Fri 6, 5 days before Fri 13
    ],
)
def test_units_changed_on_work_not_started_are_a_revision(units, durations_wd):
    """Boundary of the rule: without an actual start no change of the remaining work is progress, a decrease included.

    Same status date in both updates, so the units are the only change.
    """
    planned, revised = (
        snap(
            [todo("A", task_type="TT_Rsrc", **week(hours_left))],
            resources=CREW,
            assign=[labour_assignment("A", "R1", hours_left)],
        )
        for hours_left in (80, units)
    )
    read = half_step(planned, revised)
    assert (shifts(read)["progress"], shifts(read)["durations"]) == (0.0, durations_wd)
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_progress_on_one_activity_does_not_carry_the_units_revised_on_another():
    """Decision table, both rules in one week: A progressed (progress), B not started and re-estimated (durations).

    A 80 h: Mon 2 - Fri 13; B 40 h after it: Mon 16 - Fri 20. A week later A has 40 h left and still ends
    Fri 13: progress 0. B now needs 80 h: Mon 16 - Fri 27, 5 days lost at the durations step.
    """
    earlier = snap(
        [todo("A", task_type="TT_Rsrc", **week(80)), todo("B", task_type="TT_Rsrc", **week(40))],
        chain("A", "B"),
        resources=CREW,
        assign=[crew_units("A", 80), labour_assignment("B", "R1", 40)],
    )
    later = snap(
        [started_monday("A", 40), todo("B", task_type="TT_Rsrc", **week(80))],
        chain("A", "B"),
        resources=CREW,
        assign=[crew_units("A", 40), labour_assignment("B", "R1", 80)],
        data_date=WEEK_LATER,
    )
    read = half_step(earlier, later)
    assert (shifts(read)["progress"], shifts(read)["durations"]) == (0.0, -5.0)
    assert read.residual_wd == 0.0


@pytest.mark.oracle("standard")
def test_a_slip_beyond_the_period_is_flagged():
    """3.4.K.4.g: a progress variance larger than the update period is suspect. A not started, 40 h,
    no actual start a week later: the 40 h run from Mon 9 instead of Mon 2, 5 wd lost in a 5 wd
    period, not flagged; the same with a Start On Mon 9 in the earlier file is not a progress loss.
    An 11-day period on a 7-day calendar project would be the flagged case; here the bound is read."""
    earlier = snap([todo("A", **week())])
    later = snap([todo("A", **week())], data_date=WEEK_LATER)
    read = half_step(earlier, later)
    assert shifts(read)["progress"] == -5.0 and read.period_wd == 5.0
    assert read.is_slip_beyond_period is False


@pytest.mark.oracle("standard")
def test_a_progress_slip_larger_than_the_period_is_flagged():
    """3.4.K.4.g, flagged case. A, 40 h on the 7-day 8 h calendar (C7D, 08:00-16:00 every day), not started.

    Hand calculation. Earlier, data date Fri 6 08:00: A runs Fri 6, Sat 7, Sun 8, Mon 9, Tue 10 16:00.
    Later, data date Mon 9 08:00, still not started: Mon 9 to Fri 13 16:00. The finish loses Tue 10 16:00
    to Fri 13 16:00 = 3 wd on the project calendar (C8), while the period Fri 6 to Mon 9 holds 1 wd:
    3 > 1 + 0.005, flagged.
    """
    earlier = snap([todo("A", clndr_id="C7D", **week())], data_date="2026-03-06 08:00")
    later = snap([todo("A", clndr_id="C7D", **week())], data_date=WEEK_LATER)
    read = half_step(earlier, later)
    assert read.old_finish == pd.Timestamp("2026-03-10 16:00")
    assert read.period_wd == 1.0
    assert shifts(read)["progress"] == -3.0
    assert read.is_slip_beyond_period is True


@pytest.mark.oracle("standard")
def test_a_slip_equal_to_the_period_is_not_flagged_at_the_boundary():
    """3.4.K.4.g boundary: a slip of exactly the period (5 wd lost in 5 wd) is not beyond it."""
    earlier = snap([todo("A", **week())])
    later = snap([todo("A", **week())], data_date=WEEK_LATER)
    read = half_step(earlier, later)
    assert shifts(read)["progress"] == -read.period_wd == -5.0
    assert read.is_slip_beyond_period is False


# --- a step that changes nothing is not rescheduled -----------------------------------------------

SITE = {"clndr_id": "9", "clndr_name": "Site", "day_hr_cnt": "8", "week_hr_cnt": "40"}
EIGHT_HOURS = [("08:00", "12:00"), ("13:00", "17:00")]


def on_site(blob: str, **calendar) -> Snapshot:
    """A then B, one week each, on a calendar of the file."""
    tasks = [todo("A", clndr_id="9", **week()), todo("B", clndr_id="9", **week())]
    return snap(tasks, chain("A", "B"), calendars=[{**SITE, "clndr_data": blob, **calendar}])


def with_cell(plan: Snapshot, table: str, column: str, value) -> Snapshot:
    """``plan`` with one value of one table changed, on its first row."""
    frame = getattr(plan, table).copy()
    frame[column] = [value, *frame[column].tolist()[1:]]
    return replace(plan, **{table: frame})


@pytest.mark.oracle("property")
def test_every_field_of_a_snapshot_counts_as_an_input_of_the_engine():
    """A field added to ``Snapshot`` one day counts too; only the raw calendar table does not."""
    plan = on_site(MON_FRI_8H)

    def changed(name: str):
        value = getattr(plan, name)
        if not isinstance(value, pd.DataFrame):
            return {} if name == "work_calendars" else object()
        return value.iloc[:0] if len(value) else pd.DataFrame({"any": [1]})

    seen = {
        read.name
        for read in fields(Snapshot)
        if not has_same_inputs(plan, replace(plan, **{read.name: changed(read.name)}))
    }
    assert seen == {read.name for read in fields(Snapshot)} - {"calendars"}
    assert has_same_inputs(plan, on_site(MON_FRI_8H)) and has_same_inputs(plan, replace(plan, tasks=plan.tasks.copy()))


@pytest.mark.oracle("property")
def test_what_is_not_compared_is_not_read_by_the_engine():
    plan = on_site(MON_FRI_8H)
    bare = replace(plan, relationships=plan.relationships[LINK_COLUMNS], **dict.fromkeys(NOT_READ))
    pd.testing.assert_frame_equal(schedule(bare).frame, schedule(plan).frame)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("table", "column", "value"),
    [
        ("tasks", "task_type", "TT_Rsrc"),
        ("tasks", "status_code", "TK_Active"),
        ("tasks", "clndr_id", "C10"),
        ("tasks", "remain_drtn_hr_cnt", 41.0),
        ("tasks", "is_loe", True),
        ("tasks", "is_wbs_summary", True),
        ("tasks", "act_start_date", pd.Timestamp("2026-03-02 08:00")),
        ("tasks", "act_end_date", pd.Timestamp("2026-03-02 08:00")),
        ("tasks", "cstr_type", "CS_MSO"),
        ("tasks", "cstr_date", pd.Timestamp("2026-03-09 08:00")),
        ("tasks", "cstr_type2", "CS_MEOB"),
        ("tasks", "cstr_date2", pd.Timestamp("2026-03-09 08:00")),
        ("tasks", "expect_end_date", pd.Timestamp("2026-03-09 08:00")),
        ("tasks", "external_early_start_date", pd.Timestamp("2026-03-09 08:00")),
        ("tasks", "external_late_end_date", pd.Timestamp("2026-03-09 08:00")),
        ("tasks", "resume_date", pd.Timestamp("2026-03-09 08:00")),
        ("relationships", "pred_code", "B"),
        ("relationships", "succ_code", "A"),
        ("relationships", "type", "SS"),
        ("relationships", "lag_hr", 8.0),
    ],
)
def test_one_value_the_engine_reads_changed_alone_is_seen(table, column, value):
    plan = on_site(MON_FRI_8H)
    assert not has_same_inputs(plan, with_cell(plan, table, column, value))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "other",
    [
        on_site(clndr_data(range(2, 7), EIGHT_HOURS, (46115, 46084))),  # a holiday more: Tue 3 March 2026
        on_site(clndr_data(range(2, 7), EIGHT_HOURS)),  # a holiday less
        on_site(clndr_data(range(2, 8), EIGHT_HOURS, (46115,))),  # Saturday worked
        on_site(MON_FRI_8H, day_hr_cnt="10"),
    ],
    ids=["holiday added", "holiday removed", "working day added", "hours per day"],
)
def test_a_calendar_changed_alone_is_seen(other):
    plan = on_site(MON_FRI_8H)
    assert not has_same_inputs(plan, replace(plan, work_calendars=other.work_calendars))


@pytest.mark.oracle("property")
def test_the_order_of_the_calendars_is_seen_the_first_one_is_the_default():
    plan = snap([todo("A", **week()), todo("B", clndr_id="C10", **week())])
    turned = dict(reversed(plan.work_calendars.items()))
    assert len(turned) > 1 and not has_same_inputs(plan, replace(plan, work_calendars=turned))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "option",
    [
        {"progressed": "progress_override"},
        {"lag_calendar": "rcal_24Hour"},
        {"must_finish_by": pd.Timestamp("2026-03-09 17:00")},
        {"sched": {"sched_float_type": "FT_SF"}},
        {"export": {"version": "26.8"}},
    ],
    ids=lambda option: next(iter(option)),
)
def test_a_scheduling_option_changed_alone_is_seen(option):
    plan = on_site(MON_FRI_8H)
    assert not has_same_inputs(plan, replace(plan, options={**plan.options, **option}))


@pytest.mark.oracle("standard")
def test_a_holiday_added_alone_moves_the_finish_at_the_last_step():
    """A and B, 40 h each, Mon 2 - Fri 13 March; Tue 3 becomes a holiday: Mon 16 17:00, 1 wd lost."""
    read = half_step(on_site(MON_FRI_8H), on_site(clndr_data(range(2, 7), EIGHT_HOURS, (46115, 46084))))
    assert shifts(read)["calendars and options"] == -1.0 and read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_a_step_that_changes_nothing_is_not_rescheduled(monkeypatch):
    """Both updates, then one recalculation per step that changes an input: progress and logic here."""
    tasks, start = [todo("A", **week()), todo("B", **week())], {"plan_start_date": "2026-03-02 08:00"}
    earlier = snap(tasks, project=start)
    later = snap(tasks, chain("A", "B"), project=start, data_date=WEEK_LATER)
    scheduled = []
    monkeypatch.setattr(half_step_reading, "schedule", lambda plan: scheduled.append(plan) or schedule(plan))
    read = half_step(earlier, later)
    assert len(scheduled) == 4
    assert shifts(read)["progress"] == -5.0 and shifts(read)["logic"] == -5.0 and read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_a_change_no_step_carries_is_left_as_the_residual(monkeypatch):
    """Conservation (3.4.K.4.f): shifts + residual = the whole recalculated move of the finish.

    A, 40 h, not started, a week later: Mon 2 - Fri 6 becomes Mon 9 - Fri 13 17:00, 5 wd lost, all at the
    progress step. With every step made blind (it carries nothing), no step moves the finish, so the
    whole -5.0 wd is left over as the residual and the steps sum to 0.0.
    """
    monkeypatch.setattr(
        half_step_reading, "STEPS", [replace(step, apply=lambda derivation, before: before) for step in STEPS]
    )
    earlier = snap([todo("A", **week())])
    later = snap([todo("A", **week())], data_date=WEEK_LATER)
    read = half_step(earlier, later)
    assert read.steps["shift_wd"].iloc[1:].sum() == 0.0
    assert read.residual_wd == -5.0
    assert read.steps["shift_wd"].iloc[1:].sum() + read.residual_wd == -5.0


@pytest.mark.oracle("property")
def test_the_steps_add_up_to_the_recalculated_move_of_the_finish():
    """Metamorphic (3.4.K.4.f, 3.4.E.13): every kind of change at once, the shifts sum to the move between
    the two recalculated finishes (on the later update's project calendar) and the residual is 0."""
    earlier = snap(
        [todo("A", **week()), todo("B", **week()), todo("C", **week()), todo("GONE", **week())], chain("A", "B", "C")
    )
    later = snap(
        [
            done("A", act_start_date="2026-03-02 08:00", act_end_date="2026-03-04 17:00", target_drtn_hr_cnt="40"),
            todo("B", clndr_id="C10", cstr_type="CS_MSO", cstr_date="2026-03-16 08:00", **week(60)),
            todo("C", **week(16)),
            todo("NEW", **week()),
        ],
        [*chain("A", "B"), ("B", "C", "SS", 8), ("C", "NEW", "FS", 0)],
        data_date=WEEK_LATER,
    )
    read = half_step(earlier, later)
    expected = 0.0 - later.project_working_days(schedule(earlier).finish, schedule(later).finish)
    assert round(read.steps["shift_wd"].iloc[1:].sum(), 2) == round(expected, 2)
    assert read.residual_wd == 0.0
    assert (read.matched, read.added, read.deleted) == (3, 1, 1)


# --- the engine against the file -------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_engine_gap_is_zero_when_the_recalculated_finish_is_the_files_and_signed_otherwise():
    """A, 40 h from Mon 2, recalculates to Fri 6 17:00. A file that stores Fri 6 17:00 is reproduced
    (0.0); one that stores Thu 5 17:00 reads -1.0 (recalculated one working day later than the file);
    one that stores Mon 9 17:00 reads +1.0."""
    stored = {"reproduced": "2026-03-06 17:00", "earlier": "2026-03-05 17:00", "later": "2026-03-09 17:00"}
    gaps = {name: engine_gap_wd(snap([todo("A", early_end_date=date, **week())])) for name, date in stored.items()}
    assert gaps == {"reproduced": 0.0, "earlier": -1.0, "later": 1.0}


@pytest.mark.oracle("standard")
def test_a_reading_is_flagged_when_either_update_is_not_reproduced():
    """The flag holds for both ends of the week: the earlier file here stores another finish than the
    recalculation gives, the later one its own."""
    good = dict(early_end_date="2026-03-06 17:00", **week())
    reproduced = half_step(snap([todo("A", **good)]), snap([todo("A", **good)]))
    assert reproduced.is_finish_reproduced and reproduced.new_engine_gap_wd == 0.0
    off = half_step(snap([todo("A", early_end_date="2026-03-05 17:00", **week())]), snap([todo("A", **good)]))
    assert not off.is_finish_reproduced and (off.old_engine_gap_wd, off.new_engine_gap_wd) == (-1.0, 0.0)


@pytest.mark.oracle("characterization")
def test_the_demo_series_is_reproduced_every_week(store):
    """The demo files store the dates the engine gives: no week of the series is flagged."""
    assert half_step_series(store)["engine_gap_wd"].abs().max() == 0.0


@pytest.mark.oracle("standard")
def test_a_lagged_link_of_the_demo_places_its_successor_at_the_lag_in_the_stored_dates(store):
    """Independent of the engine: the demo files carry dates the engine wrote, so the zero engine gap above
    cannot catch a lag the engine drops. The demo link E1010 -> E1040 is Start to Start with a 5 day lag
    (sample.LINKS) on the 7-day 08:00-16:00 calendar. E1010 is not started in the first update and starts
    on its status date, Mon 31 Aug 2026 08:00: the SS + 5 days puts E1040's start 5 working days later,
    Sat 5 Sep 2026 08:00 (without the lag it would start with E1010)."""
    first = store[0].tasks.set_index("task_code")
    assert first.loc["E1010", "early_start_date"] == pd.Timestamp("2026-08-31 08:00")
    assert first.loc["E1040", "early_start_date"] == pd.Timestamp("2026-09-05 08:00")


# --- how the finish is held -----------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_finish_case_last_activity_must_finish_by_and_mandatory_finish():
    """Oracle P6 help, Must Finish By: a project-level constraint on the late dates. Mandatory Finish:
    the date, whatever the logic (docs/cpm.md). Without either the finish is the latest early finish."""
    free = snap([todo("A", **week())])
    assert finish_case(free) == (LAST_ACTIVITY, pd.Timestamp("2026-03-06 17:00"))
    bounded = snap([todo("A", **week())], project={"plan_end_date": "2026-03-05 17:00"})
    assert finish_case(bounded) == (MUST_FINISH_BY, pd.Timestamp("2026-03-05 17:00"))
    pinned = snap(
        [todo("A", **week()), todo("M", cstr_type="CS_MANDFIN", cstr_date="2026-03-06 17:00", **FM)], chain("A", "M")
    )
    assert finish_case(pinned) == (MANDATORY_FINISH, pd.Timestamp("2026-03-06 17:00"))


@pytest.mark.oracle("standard")
def test_a_completed_mandatory_finish_does_not_hold_the_finish():
    """Oracle P6 help, Activity dates: a completed activity's finish is its Actual Finish, "not changed by
    the project scheduler", so its constraint binds nothing (docs/cpm.md, Complete). M, achieved Fri 13 Feb
    with a Mandatory Finish on that day and nothing after it, beside open A, Mon 2 - Fri 6 March: the finish
    is A's, Fri 6 March 17:00."""
    achieved = snap([done("M", cstr_type="CS_MANDFIN", cstr_date="2026-02-13 17:00", **FM), todo("A", **week())])
    assert finish_case(achieved) == (LAST_ACTIVITY, pd.Timestamp("2026-03-06 17:00"))


@pytest.mark.oracle("standard")
def test_a_mandatory_finish_holds_the_finish_before_a_must_finish_by():
    """Oracle P6 help, Mandatory finish constraint: it "sets its early and late finish dates equal to the date
    you specify", "regardless of its effect on network logic"; the project's Must Finish By is the project's
    late finish (Web Services reference, Project Fields). A ends Fri 6 March 17:00, then M, a finish
    milestone with a Mandatory Finish that day; Must Finish By Thu 5 March 17:00. The early finish is
    pinned by M: the finish is held by the Mandatory Finish, not by the Must Finish By."""
    both = snap(
        [todo("A", **week()), todo("M", cstr_type="CS_MANDFIN", cstr_date="2026-03-06 17:00", **FM)],
        chain("A", "M"),
        project={"plan_end_date": "2026-03-05 17:00"},
    )
    assert finish_case(both) == (MANDATORY_FINISH, pd.Timestamp("2026-03-06 17:00"))


@pytest.mark.oracle("standard")
def test_a_mandatory_finish_before_the_project_finish_holds_nothing():
    """Oracle P6 help, Activity Dates: "The end of the project is determined as the latest early finish date
    of all activities". M, an end point with a Mandatory Finish on Wed 4 March 17:00, beside open A, Mon 2 -
    Fri 6 March, with nothing between them: the project ends with A, Fri 6 March 17:00, which nothing holds."""
    earlier = snap([todo("A", **week()), todo("M", cstr_type="CS_MANDFIN", cstr_date="2026-03-04 17:00", **FM)])
    assert finish_case(earlier) == (LAST_ACTIVITY, pd.Timestamp("2026-03-06 17:00"))


@pytest.mark.oracle("standard")
def test_a_mandatory_finish_completed_on_the_project_finish_holds_nothing():
    """Oracle P6 help, Activity dates: a completed activity's finish is its Actual Finish, "not changed by the
    project scheduler". M completed Mon 2 March 08:00, the status date, with a Mandatory Finish then; X, an
    open finish milestone, also ends Mon 2 March 08:00. M's early finish equals the project's, yet M holds
    nothing: the finish is the last task's."""
    achieved = done(
        "M",
        act_start_date="2026-02-23 08:00",
        act_end_date="2026-03-02 08:00",
        cstr_type="CS_MANDFIN",
        cstr_date="2026-03-02 08:00",
        **FM,
    )
    assert finish_case(snap([achieved, todo("X", **FM)])) == (LAST_ACTIVITY, pd.Timestamp("2026-03-02 08:00"))


@pytest.mark.oracle("p6")
def test_longest_path_float_is_negative_past_a_must_finish_by():
    """A ends Fri 6 17:00, Must Finish By Thu 5 17:00: late finish Thu 17:00, total float -8 h = -1.0 d
    of the 8 h project calendar (P6 Professional, Must Finish By: negative float past the date)."""
    bounded = snap([todo("A", **week())], project={"plan_end_date": "2026-03-05 17:00"})
    assert longest_path_float_d(bounded) == -1.0
    assert longest_path_float_d(snap([todo("A", **week())])) == 0.0


# --- the series -----------------------------------------------------------------------------------


@pytest.mark.oracle("standard")
def test_half_step_series_reads_each_update_against_the_one_before():
    """Three updates: the first has no row; the second slips 2 wd and absorbs them; the third, unchanged
    but for its data date (A finished as replanned), slips nothing."""
    second = snap(
        [
            active("A", act_start_date="2026-03-02 08:00", remain_drtn_hr_cnt="16", target_drtn_hr_cnt="40"),
            todo("B", **week(24)),
            todo("C", **week()),
        ],
        chain("A", "B", "C"),
        data_date=WEEK_LATER,
    )
    third = snap(
        [
            done("A", act_start_date="2026-03-02 08:00", act_end_date="2026-03-10 17:00", target_drtn_hr_cnt="40"),
            active("B", act_start_date="2026-03-11 08:00", remain_drtn_hr_cnt="8", target_drtn_hr_cnt="24"),
            todo("C", **week()),
        ],
        chain("A", "B", "C"),
        data_date="2026-03-13 08:00",
    )
    series = half_step_series(SnapshotStore([THREE_WEEKS, second, third]))
    assert series["data_date"].tolist() == [pd.Timestamp(WEEK_LATER), pd.Timestamp("2026-03-13 08:00")]
    assert series["slip_wd"].tolist() == [-2.0, 0.0]
    assert series["replanning_wd"].tolist() == [2.0, 0.0]
    assert series["residual_wd"].tolist() == [0.0, 0.0]
    assert series["finish_case"].tolist() == [LAST_ACTIVITY, LAST_ACTIVITY]
    assert series["finish"].tolist() == [pd.Timestamp("2026-03-20 17:00")] * 2
    assert series["note"].tolist() == ["", ""]
    # All three updates hold A, B and C: every week matches 3 and adds or deletes none.
    assert series["tasks_matched"].tolist() == [3, 3]
    assert series["tasks_added"].tolist() == [0, 0] and series["tasks_deleted"].tolist() == [0, 0]
    # The finish is held by C's early finish, Fri 20 17:00 (finish_case LAST_ACTIVITY).
    assert series["held_by"].tolist() == [pd.Timestamp("2026-03-20 17:00")] * 2
    # Week 2: progress alone ends Tue 24 (the 2 wd slip, hand calculation of the test above); week 3 slips 0.
    assert series["finish_before_replanning"].tolist() == [
        pd.Timestamp("2026-03-24 17:00"),
        pd.Timestamp("2026-03-20 17:00"),
    ]
    # Status dates Mon 2 -> Mon 9 = 5 wd, Mon 9 -> Fri 13 = 4 wd on the Mon-Fri calendar.
    assert series["period_wd"].tolist() == [5.0, 4.0]


@pytest.mark.oracle("p6")
def test_half_step_series_reads_the_longest_path_float_of_the_later_update():
    """The series' longest path float is the later update's, not the earlier one's: the earlier file has no
    Must Finish By (float 0.0), the later one Thu 5 17:00 against a finish of Fri 6 17:00 (-1.0 d, as in
    test_longest_path_float_is_negative_past_a_must_finish_by)."""
    earlier = snap([todo("A", **week())], data_date="2026-02-23 08:00")
    later = snap([todo("A", **week())], project={"plan_end_date": "2026-03-05 17:00"})
    series = half_step_series(SnapshotStore([earlier, later]))
    assert series["longest_path_float_d"].tolist() == [-1.0]


@pytest.mark.oracle("characterization")
def test_the_demo_series_has_no_residual(store):
    """On the demo series every week's steps account for the whole move of the finish: the changelog
    sees every kind of change the engine reads."""
    series = half_step_series(store)
    assert len(series) == len(store) - 1
    assert series["residual_wd"].abs().max() == 0.0


HELD_OUT = Path(__file__).parent / "reference" / "data" / "p6-heldout" / "validation" / "held-out"
HELD_OUT_SETS = [f"H{number}" for number in range(1, 31)]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("name", HELD_OUT_SETS)
def test_no_residual_between_two_schedules_of_the_p6_corpus(name):
    """Metamorphic, on schedules this project did not write: cases 11 and 12 of each held-out set are
    two different schedules sharing most Activity IDs, so every kind of change is there at once
    (progress, scope, durations, logic, links to other projects, constraints, calendars, options).
    Once every step is applied the finish must be the later schedule's own: residual 0. A pair
    whose intermediate steps close a logic loop is not read (CycleError), which is said, not hidden.
    """
    if not HELD_OUT.is_dir():
        missing("p6-corpus", P6_CORPUS_HINT)
    cases = HELD_OUT / name / "cases"
    earlier, later = (build_snapshot(read_xer(cases / f"{name}-{number}.xer")) for number in ("11", "12"))
    try:
        assert half_step(earlier, later).residual_wd == 0.0
    except CycleError:
        pytest.skip("a step closes a logic loop between these two unrelated schedules")


@pytest.mark.oracle("standard")
def test_a_week_that_cannot_be_scheduled_keeps_its_row_in_the_series():
    """A loop in the later update (A -> B -> A): the row stays, with the reason and no figure."""
    looped = snap(
        [todo("A", **week()), todo("B", **week())], [*chain("A", "B"), ("B", "A", "FS", 0)], data_date=WEEK_LATER
    )
    series = half_step_series(
        SnapshotStore([snap([todo("A", **week()), todo("B", **week())], chain("A", "B")), looped])
    )
    assert len(series) == 1 and series["note"].iloc[0].startswith("not read:")
    assert pd.isna(series["slip_wd"].iloc[0])


# --- changelog: the two categories the steps need -------------------------------------------------


@pytest.mark.oracle("standard")
def test_changelog_lists_a_scheduling_option_and_a_must_finish_by_that_changed():
    """SCHEDOPTIONS retained logic -> progress override, a Must Finish By set, the critical definition
    from Longest Path to a total float of 120 h: one Options row each, the option and its values under
    the names of P6's Schedule Options dialog (Oracle P6 Professional 24 help, General tab), not the
    codes the file writes."""
    before = snap(
        [todo("A", **week())],
        sched={"sched_retained_logic": "Y", "sched_progress_override": "N"},
        project={"critical_path_type": "CT_DrivPath", "critical_drtn_hr_cnt": "80"},
    )
    after = snap(
        [todo("A", **week())],
        sched={"sched_retained_logic": "N", "sched_progress_override": "Y"},
        project={
            "plan_end_date": "2026-03-05 17:00",
            "critical_path_type": "CT_TotFloat",
            "critical_drtn_hr_cnt": "120",
        },
    )
    options = changelog(before, after).query("category == 'Options'").set_index("field")
    read = {field: options.loc[field, ["before", "after"]].tolist() for field in options.index}
    assert read == {
        "When scheduling progressed activities use": ["Retained Logic", "Progress Override"],
        "Define critical activities as": ["Longest Path", "Total Float less than or equal to"],
        "Total Float less than or equal to (h)": ["80", "120"],
        "Must Finish By": ["", "2026-03-05 17:00"],
    }
    assert changelog(before, before).query("category == 'Options'").empty


@pytest.mark.oracle("standard")
def test_a_step_counts_only_the_changes_it_carries():
    """A is renamed (no input of the recalculation: no step), B becomes a finish milestone (scope),
    C moves to the 10 h calendar (calendars and options). One change each at scope and at the last
    step, none for the rename."""
    earlier = snap([todo("A", **week()), todo("B", **week()), todo("C", **week())])
    later = snap(
        [todo("A", task_name="A renamed", **week()), todo("B", **FM), todo("C", clndr_id="C10", **week())],
    )
    changes = half_step(earlier, later).steps.set_index("step")["changes"]
    assert changes["scope"] == 1 and changes["calendars and options"] == 1
    assert changes["progress"] == 0 and changes["logic"] == 0 and changes["constraints"] == 0


@pytest.mark.oracle("property")
def test_a_must_finish_by_is_counted_at_the_step_that_applies_it():
    """A Must Finish By set, and retained logic changed for progress override: the constraints step applies
    and counts the first, the last step counts the other scheduling option only."""
    tasks = [todo("A", **week())]
    earlier = snap(tasks, sched={"sched_retained_logic": "Y", "sched_progress_override": "N"})
    later = snap(
        tasks,
        project={"plan_end_date": "2026-03-31 17:00"},
        sched={"sched_retained_logic": "N", "sched_progress_override": "Y"},
    )
    changes = half_step(earlier, later).steps.set_index("step")["changes"]
    assert (changes["constraints"], changes["calendars and options"]) == (1, 1)


@pytest.mark.oracle("standard")
def test_revisions_are_split_by_where_the_revised_activity_starts():
    """Status date Mon 9 March 2026, lookahead 6 weeks: the limit is Mon 20 April 08:00. NEAR starts
    Mon 2 March (within), FAR starts Mon 1 June (beyond). NEAR goes from 40 h to 80 h: two Durations
    rows within (original changed, remaining increased). FAR goes from 40 h to 24 h: two beyond
    (original changed, remaining cut). A link NEAR -> FAR is added: the Relationships row names the
    successor, FAR: one beyond. Durations 2 / 2 (50 %), logic 0 / 1 (100 %), all 2 / 3 (60 %)."""
    far = {"early_start_date": "2026-06-01 08:00", "early_end_date": "2026-06-05 17:00"}
    earlier = snap([todo("NEAR", **week()), todo("FAR", **far, **week())])
    later = snap(
        [todo("NEAR", **week(80)), todo("FAR", **far, **week(24))], [("NEAR", "FAR", "FS", 0)], data_date=WEEK_LATER
    )
    horizon = revisions_by_horizon(earlier, later, lookahead_weeks=6).set_index("step")
    rows = {step: (row[WITHIN_LOOKAHEAD], row[BEYOND_LOOKAHEAD], row["beyond_pct"]) for step, row in horizon.iterrows()}
    assert rows["durations"] == (2, 2, 50.0)
    assert rows["logic"] == (0, 1, 100.0)
    assert rows["all"] == (2, 3, 60.0)
    assert rows["scope"][:2] == (0, 0) and pd.isna(rows["scope"][2])  # nothing revised: no share
    with_a_longer_lookahead = revisions_by_horizon(earlier, later, lookahead_weeks=13).set_index("step")
    assert with_a_longer_lookahead.loc["all", BEYOND_LOOKAHEAD] == 0  # FAR starts within 13 weeks


@pytest.mark.oracle("standard")
def test_remaining_hours_left_on_a_completed_activity_are_not_a_replan():
    """3.4.K.4 (b.iv): an increase of the remaining duration is a revision of work still to do. A completed
    activity has nothing left to do, so the hours a file keeps on it are not one.

    A1000 completes while its stored remaining hours go from 8 to 16: no "remaining duration increased" row,
    its status row stays. Control A1010, still under way, goes from 8 h to 16 h on 8 h days: one row, 1 d
    before, 2 d after, delta 2 - 8/8 = +1 wd.
    """
    earlier = snap(
        [
            active("A1000", remain_drtn_hr_cnt="8", target_drtn_hr_cnt="40"),
            active("A1010", remain_drtn_hr_cnt="8", target_drtn_hr_cnt="40"),
        ]
    )
    later = snap(
        [
            done("A1000", remain_drtn_hr_cnt="16", target_drtn_hr_cnt="40"),
            active("A1010", remain_drtn_hr_cnt="16", target_drtn_hr_cnt="40"),
        ],
        data_date=WEEK_LATER,
    )
    log = changelog(earlier, later)
    grew = log[log["change"] == "remaining duration increased"]
    assert grew["task_code"].tolist() == ["A1010"]
    assert (grew["before"].iloc[0], grew["after"].iloc[0], grew["delta"].iloc[0]) == ("1", "2", 1.0)
    assert "A1000" in log.loc[log["category"] == "Progress", "task_code"].tolist()


@pytest.mark.oracle("standard")
def test_a_blank_scheduling_option_and_an_absent_one_read_equal():
    """changelog/project.py, _option_value: "None when absent or blank, so a blank and an absent option read equal".
    A file holding the option empty against one without it is no change, in either direction; a blank
    against a real code is one."""
    blank = snap([todo("A", **week())], sched={"sched_retained_logic": "Y", "sched_outer_depend_type": ""})
    absent = snap([todo("A", **week())], sched={"sched_retained_logic": "Y"})
    coded = snap([todo("A", **week())], sched={"sched_retained_logic": "Y", "sched_outer_depend_type": "Y"})
    assert changelog(blank, absent).query("category == 'Options'").empty
    assert changelog(absent, blank).query("category == 'Options'").empty
    assert len(changelog(blank, coded).query("category == 'Options'")) == 1


@pytest.mark.oracle("standard")
def test_changelog_lists_a_calendar_whose_working_time_changed():
    """The same calendar id with a holiday added: one Calendars row, none when the blobs are equal."""
    week_calendar = {"clndr_id": "9", "clndr_name": "Site", "day_hr_cnt": "8", "week_hr_cnt": "40"}
    with_holiday = clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], (46115, 46116))
    before = snap([todo("A", clndr_id="9", **week())], calendars=[{**week_calendar, "clndr_data": MON_FRI_8H}])
    after = snap([todo("A", clndr_id="9", **week())], calendars=[{**week_calendar, "clndr_data": with_holiday}])
    rows = changelog(before, after).query("category == 'Calendars'")
    assert rows["change"].tolist() == ["working time changed"] and rows["field"].tolist() == ["Site"]
    assert changelog(before, before).query("category == 'Calendars'").empty


def compressed_weekly(left_of_a_hr: list[int], b_hr: list[int]) -> pd.DataFrame:
    """``half_step_series`` of five weekly updates of A -FS-> B, from Monday 2 March: A with ``left_of_a_hr``
    left, started after the first, and B not started, ``b_hr`` long."""
    updates = []
    for index, (left_hr, long_hr) in enumerate(zip(left_of_a_hr, b_hr, strict=True)):
        a = todo("A", **week(200))
        if index:
            a = active(
                "A", act_start_date="2026-03-02 08:00", target_drtn_hr_cnt="200", remain_drtn_hr_cnt=str(left_hr)
            )
        data_date = f"{pd.Timestamp('2026-03-02 08:00') + pd.Timedelta(weeks=index):%Y-%m-%d %H:%M}"
        updates.append(snap([a, todo("B", **week(long_hr))], chain("A", "B"), data_date=data_date))
    return half_step_series(SnapshotStore(updates))


@pytest.mark.oracle("standard")
def test_a_delay_absorbed_every_week_draws_two_flat_lines():
    """Each week A gets 24 h done in 40 h (2 wd lost) and B is cut by 16 h (2 wd). A ends after 25 + 2k working
    days from 2 March and B lasts 25 - 2k: 50 in all, Monday 11 May (Good Friday 3 April is off). Without that
    week's cut, 2 working days later: Wednesday 13 May, every week. The slips add up to -8 wd."""
    series = compressed_weekly([200, 176, 152, 128, 104], [200, 184, 168, 152, 136])
    assert series["finish"].tolist() == [pd.Timestamp("2026-05-11 17:00")] * 4
    assert series["finish_before_replanning"].tolist() == [pd.Timestamp("2026-05-13 17:00")] * 4
    assert series["slip_wd"].tolist() == [-2.0] * 4 and series["replanning_wd"].tolist() == [2.0] * 4
    assert series["residual_wd"].tolist() == [0.0] * 4


@pytest.mark.oracle("standard")
def test_replanning_that_adds_delay_puts_the_finish_before_it_earlier_than_shown():
    """A on plan (40 h done each week), B 16 h longer each week: no slip, 2 wd added by each replanning."""
    series = compressed_weekly([200, 160, 120, 80, 40], [200, 216, 232, 248, 264])
    assert series["slip_wd"].tolist() == [0.0] * 4 and series["replanning_wd"].tolist() == [-2.0] * 4
    assert (series["finish_before_replanning"] < series["finish"]).all()


@pytest.mark.oracle("property")
def test_the_split_between_kinds_of_revision_depends_on_their_order(monkeypatch):
    """A 80 h -FS-> B 80 h, then the link deleted and B cut to 40 h. Durations first: 20, 15, 10 working days.
    Logic first: 20, 10, 10. The total of the revisions and the slip do not change."""
    earlier = snap([todo("A", **week(80)), todo("B", **week(80))], chain("A", "B"))
    later = snap([todo("A", **week(80)), todo("B", **week(40))])
    shipped = half_step(earlier, later)
    assert (shifts(shipped)["durations"], shifts(shipped)["logic"]) == (5.0, 5.0)
    by_name = {step.name: step for step in STEPS}
    order = ["progress", "scope", "logic", "durations", "constraints", "calendars and options"]
    monkeypatch.setattr(half_step_reading, "STEPS", [by_name[name] for name in order])
    monkeypatch.setattr(half_step_reading, "STEP_NAMES", order)
    permuted = half_step(earlier, later)
    assert (shifts(permuted)["logic"], shifts(permuted)["durations"]) == (10.0, 0.0)
    for read in (shipped, permuted):
        assert (read.slip_wd, read.replanning_wd, read.residual_wd) == (0.0, 10.0, 0.0)


# --- work added on a calendar the earlier update does not hold ---------------------------------------
#
# docs/formulas.md 5.1: the scope step carries the activities added, and the calendar definitions of the
# activities in both updates stay with the last step. A (40 h, Mon-Fri 8h) ends Fri 6 March 17:00; B (80 h on
# Site, every day 8 h) after it runs Sat 7 to Mon 16 March 17:00: 6 working days of the project calendar.

SITE_WEEK = clndr_data(range(1, 8), [("08:00", "12:00"), ("13:00", "17:00")])


def site(clndr_id: str = "9", data: str = SITE_WEEK) -> dict:
    return {"clndr_id": clndr_id, "clndr_name": "Site", "day_hr_cnt": "8", "week_hr_cnt": "56", "clndr_data": data}


def added_on_site(calendar: dict):
    tasks = [todo("A", **week()), todo("B", clndr_id=calendar["clndr_id"], **week(80))]
    return snap(tasks, chain("A", "B"), calendars=[calendar])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "before, after",
    [([], "9"), ([site()], "9"), ([site()], "19")],
    ids=["created with the work", "already there", "another database"],
)
def test_work_added_on_a_calendar_is_scheduled_on_it_from_the_scope_step(before, after):
    read = half_step(snap([todo("A", **week())], calendars=before), added_on_site(site(after)))
    assert shifts(read)["scope"] == -6.0 and shifts(read)["calendars and options"] == 0.0
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_work_added_on_a_new_calendar_that_takes_the_project_calendars_id(monkeypatch):
    """The later file numbers Mon-Fri 8h 9 and gives id 8, the earlier one's Mon-Fri 8h, to Site."""
    earlier = snap([todo("A", **week())])
    with monkeypatch.context() as patch:
        patch.setitem(xerkit.CALENDAR_IDS, "C8", "9")
        later = added_on_site(site("8"))
    read = half_step(earlier, later)
    assert shifts(read)["scope"] == -6.0 and shifts(read)["calendars and options"] == 0.0
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_a_new_calendar_of_a_resource_comes_with_the_assignment_at_the_durations_step():
    """D, resource dependent, 80 units, moves to a new resource on Site: Mon 2 to Wed 11 March in place of
    Fri 13, 2 working days gained."""
    night = {"rsrc_id": "R2", "rsrc_short_name": "NIGHT", "rsrc_type": "RT_Labor", "clndr_id": "9"}
    task = todo("D", task_type="TT_Rsrc", **week(80))
    old = snap([task], resources=CREW, assign=[labour_assignment("D", "R1", 80)])
    new = snap([task], resources=[*CREW, night], assign=[labour_assignment("D", "R2", 80)], calendars=[site()])
    read = half_step(old, new)
    assert shifts(read)["durations"] == 2.0 and shifts(read)["calendars and options"] == 0.0
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_a_calendar_both_updates_hold_is_changed_at_the_last_step():
    """A holiday on Tue 3 March (serial 46084): 80 h on Site end Thu 12 March in place of Wed 11."""
    holiday = clndr_data(range(1, 8), [("08:00", "12:00"), ("13:00", "17:00")], (46084,))
    tasks = [todo("A", clndr_id="9", **week(80))]
    read = half_step(snap(tasks, calendars=[site()]), snap(tasks, calendars=[site(data=holiday)]))
    assert shifts(read)["scope"] == 0.0 and shifts(read)["calendars and options"] == -1.0
    assert read.residual_wd == 0.0


@pytest.mark.oracle("property")
def test_a_new_calendar_of_a_resource_comes_with_the_progress_that_names_it():
    """D, resource dependent, started with 48 h left for a new resource on Site: Mon 9 to Sat 14 17:00, no
    working day of the project calendar lost from Fri 13 17:00."""
    night = {"rsrc_id": "R2", "rsrc_short_name": "NIGHT", "rsrc_type": "RT_Labor", "clndr_id": "9"}
    planned = todo("D", task_type="TT_Rsrc", **week(80))
    old = snap([planned], resources=CREW, assign=[labour_assignment("D", "R1", 80)])
    units = labour_assignment("D", "R2", 80) | {"remain_qty": "48", "act_reg_qty": "32"}
    later = dict(data_date=WEEK_LATER, resources=[*CREW, night], assign=[units], calendars=[site()])
    read = half_step(old, snap([started_monday("D", 48)], **later))
    assert shifts(read)["progress"] == 0.0 and shifts(read)["calendars and options"] == 0.0
    assert read.residual_wd == 0.0


# --- a constraint of the last task holding the finish -------------------------------------------------
#
# Oracle P6 Professional 24 help: Finish on or after, "ensuring that the finish of an activity is not scheduled
# before the specified date"; Finish on, "can delay an early finish or accelerate a late finish to satisfy the
# imposed date". A (40 h) then the finish milestone M: A ends Fri 6 March 17:00, 10 working days before Fri 20.

FRI_6 = pd.Timestamp("2026-03-06 17:00")
FRI_20 = pd.Timestamp("2026-03-20 17:00")


def ending_on(last: dict, before_hr: int = 40):
    return snap([todo("A", **week(before_hr)), todo("M", **last)], chain("A", "M"))


def finish_constraint(kind: str, date: str = "2026-03-20 17:00", **milestone) -> dict:
    return FM | {"cstr_type": kind, "cstr_date": date} | milestone


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "last, before_hr, case, held_by",
    [
        (finish_constraint("CS_MEOA"), 40, "constraint of the last task", FRI_20),
        (finish_constraint("CS_MEO"), 40, "constraint of the last task", FRI_20),
        (FM | {"cstr_type2": "CS_MEOA", "cstr_date2": "2026-03-20 17:00"}, 40, "constraint of the last task", FRI_20),
        (finish_constraint("CS_MEOB"), 40, LAST_ACTIVITY, FRI_6),
        (finish_constraint("CS_MEOA"), 160, LAST_ACTIVITY, pd.Timestamp("2026-03-27 17:00")),
        (finish_constraint("CS_MEOA", "2026-03-06 17:00"), 40, "constraint of the last task", FRI_6),
        (finish_constraint("CS_MEOA", "2026-03-06 16:59"), 40, LAST_ACTIVITY, FRI_6),
        (finish_constraint("CS_MEOA", "2026-03-21 12:00"), 40, "constraint of the last task", "2026-03-21 12:00"),
    ],
    ids=["on or after", "on", "secondary", "on or before", "logic later", "equal", "a minute before", "a Saturday"],
)
def test_finish_case_of_a_constraint_of_the_last_task(last, before_hr, case, held_by):
    assert finish_case(ending_on(last, before_hr)) == (case, pd.Timestamp(held_by))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "before_hr, case, held_by",
    [(40, "constraint of the last task", "2026-03-20 08:00"), (120, LAST_ACTIVITY, "2026-03-23 17:00")],
)
def test_finish_case_of_a_start_constraint_of_the_last_task(before_hr, case, held_by):
    """B, 8 h, Start On or After Fri 20 08:00: it holds B unless A, 120 h, ends that Friday."""
    last = week(8) | {"cstr_type": "CS_MSOA", "cstr_date": "2026-03-20 08:00"}
    assert finish_case(ending_on(last, before_hr)) == (case, pd.Timestamp(held_by))


@pytest.mark.oracle("property")
def test_a_constraint_before_the_project_finish_holds_nothing():
    constrained = todo("M", **finish_constraint("CS_MEOA", "2026-03-06 17:00"))
    longer = snap([constrained, todo("X", **week(80))])
    assert finish_case(longer) == (LAST_ACTIVITY, pd.Timestamp("2026-03-13 17:00"))


@pytest.mark.oracle("property")
def test_finish_case_reads_mandatory_then_constraint_then_must_finish_by():
    constrained = todo("M", **finish_constraint("CS_MEOA"))
    mandatory = todo("N", **finish_constraint("CS_MANDFIN"))
    assert finish_case(snap([constrained, mandatory])) == (MANDATORY_FINISH, FRI_20)
    bounded = snap([constrained], project={"plan_end_date": "2026-03-27 17:00"})
    assert finish_case(bounded) == ("constraint of the last task", FRI_20)


@pytest.mark.oracle("property")
def test_the_page_says_that_a_constraint_of_the_last_task_holds_the_finish(tmp_path, monkeypatch):
    from conftest import read_folder
    from streamlit.testing.v1 import AppTest

    import xerscope

    tasks = [todo("A", **week()), todo("M", **finish_constraint("CS_MEOA"))]
    for name, day in (("a.xer", "2026-03-02 08:00"), ("b.xer", WEEK_LATER)):
        (tmp_path / name).write_text(xer_text(tasks, chain("A", "M"), data_date=day))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    app = AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120)
    at = read_folder(app.run()).switch_page("views/forensics.py").run()
    assert not at.exception
    (said,) = [caption.value for caption in at.caption if caption.value.startswith("Finish held by")]
    assert "constraint of the last task" in said and "moves freely" not in said
