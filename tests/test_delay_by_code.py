"""Slip due to progress by activity code (analysis/updates/delay_by_code.py): hand cases, known delays, the page.

Calendar C8 (Mon-Fri 8 h, Friday 3 April 2026 off), earlier status date Monday 2 March 2026 08:00.
Shifts are working days, days lost negative. The expected values are computed by hand, or by
``planned_days``, a forward pass in whole days that shares nothing with the engine.
"""

import random

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_page_golden import APP
from xerkit import SM, active, done, hours, labour_assignment, snap, todo, xer_text

from xerscope.analysis.schedule.cpm import Recalculation, ScheduleError, early_dates, schedule
from xerscope.analysis.updates import delay_by_code as delay_by_code_module
from xerscope.analysis.updates.delay_by_code import NO_VALUE, delay_by_code, own_delays
from xerscope.analysis.updates.forensics import progressed

TWO_WEEKS_LATER = "2026-03-16 08:00"
M_CIV_E_ELEC = [("M", "Discipline", "CIV"), ("E", "Discipline", "ELEC")]


def finished(code: str, start: str, end: str, duration_hr: int, **columns) -> dict:
    """A complete activity, from ``start`` 08:00 to ``end`` 17:00 (days of March 2026)."""
    dates = dict(act_start_date=f"2026-03-{start} 08:00", act_end_date=f"2026-03-{end} 17:00")
    return done(code, target_drtn_hr_cnt=str(duration_hr), **dates, **columns)


def under_way(code: str, start: str, duration_hr: int, remaining_hr: int) -> dict:
    return active(
        code,
        act_start_date=f"2026-03-{start} 08:00",
        target_drtn_hr_cnt=str(duration_hr),
        remain_drtn_hr_cnt=str(remaining_hr),
    )


def read(old_tasks, new_tasks, links=(), codes=M_CIV_E_ELEC):
    old = snap(old_tasks, links, codes=codes)
    return delay_by_code(old, snap(new_tasks, links, codes=codes, data_date=TWO_WEEKS_LATER), "Discipline")


def alone(result) -> dict[str, float]:
    return result.values.set_index("code_value")["alone_wd"].to_dict()


def own_moves(result) -> dict[str, tuple[float, float]]:
    rows = result.tasks[["task_code", "start_move_d", "duration_move_d"]].itertuples(index=False)
    return {code: (start, duration) for code, start, duration in rows}


# --- hand cases ---------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_a_period_without_change_delays_nobody():
    plan = snap([todo("M", **hours(40)), todo("E", **hours(40))], [("M", "E", "FS", 0)], codes=M_CIV_E_ELEC)
    result = delay_by_code(plan, plan, "Discipline")
    assert result.values.empty and result.tasks.empty
    assert (result.slip_wd, result.together_wd, result.overlap_wd, result.unattributed_wd) == (0, 0, 0, 0)


PARALLEL_LINKS = [("M", "Z", "FS", 0), ("E", "Z", "FS", 0)]
PARALLEL_PLAN = [todo("M", **hours(80)), todo("E", **hours(48)), todo("Z", **hours(40))]
PARALLEL_LATER = [under_way("M", "02", 80, 64), under_way("E", "02", 48, 48), todo("Z", **hours(40))]


@pytest.mark.oracle("property")
def test_parallel_delays_overlap():
    """M: 10 days, on the critical path; E: 6 days, 4 of float; Z after both.

    After 10 working days M still needs 8 (8 lost) and E 6 (10 lost, 4 in its float). Alone: -8 and -6;
    together the finish moves once, -8; overlap -8 + 14 = 6.
    """
    result = read(PARALLEL_PLAN, PARALLEL_LATER, PARALLEL_LINKS)
    assert alone(result) == {"CIV": -8.0, "ELEC": -6.0}
    assert result.slip_wd == result.together_wd == -8.0
    assert result.overlap_wd == 6.0 and result.unattributed_wd == 0.0


@pytest.mark.oracle("property")
def test_a_successor_pushed_by_a_late_predecessor_is_not_charged():
    """M ends Tue 10 instead of Fri 6 (2 days); E starts the next day and keeps its duration."""
    result = read(
        [todo("M", **hours(40)), todo("E", **hours(40))],
        [finished("M", "02", "10", 40), under_way("E", "11", 40, 16)],
        [("M", "E", "FS", 0)],
    )
    assert alone(result) == {"CIV": -2.0}
    assert own_moves(result) == {"M": (0.0, -2.0)}


@pytest.mark.oracle("property")
def test_a_start_to_start_successor_follows_the_late_start_not_the_overrun():
    """M starts 1 day late and runs 2 over; E, linked start to start, loses the day of the start only."""
    result = read(
        [todo("M", **hours(40)), todo("E", **hours(80))],
        [finished("M", "03", "11", 40), under_way("E", "03", 80, 8)],
        [("M", "E", "SS", 0)],
    )
    assert alone(result) == {"CIV": -1.0}
    assert own_moves(result) == {"M": (-1.0, -2.0)}


@pytest.mark.oracle("property")
def test_a_start_to_start_successor_follows_an_early_start():
    """M, planned after Q (2 days), starts with it: the 2 days E gains through its link are M's."""
    result = read(
        [todo("Q", **hours(16)), todo("M", **hours(40)), todo("E", **hours(80))],
        [finished("Q", "02", "03", 16), finished("M", "02", "06", 40), under_way("E", "02", 80, 0)],
        [("Q", "M", "FS", 0), ("M", "E", "SS", 0)],
    )
    assert alone(result) == {"CIV": 2.0}
    assert own_moves(result) == {"M": (2.0, 0.0)}


@pytest.mark.oracle("property")
def test_work_free_to_start_and_not_started_loses_the_period():
    """E could start on 2 March and has not on 16 March: 10 working days, all its own."""
    result = read([todo("E", **hours(40))], [todo("E", **hours(40))], codes=M_CIV_E_ELEC[1:])
    assert alone(result) == {"ELEC": -10.0} and own_moves(result) == {"E": (-10.0, 0.0)}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("slot", ["", "2"])
def test_a_late_start_counts_from_the_start_constraint(slot):
    """Start On or After Wed 4, started Fri 6: 2 days late, not 4, whichever constraint holds the date."""
    held = {f"cstr_type{slot}": "CS_MSOA", f"cstr_date{slot}": "2026-03-04 08:00"}
    if slot:
        held |= dict(cstr_type="CS_MEOB", cstr_date="2026-06-30 17:00")
    late = under_way("E", "06", 80, 32) | held
    result = read([todo("E", **held, **hours(80))], [late], codes=M_CIV_E_ELEC[1:])
    assert own_moves(result) == {"E": (-2.0, 0.0)} and alone(result) == {"ELEC": -2.0}


@pytest.mark.oracle("property")
def test_a_late_milestone_carries_the_delay_of_the_work_it_releases():
    """M, a start milestone (drawings received), comes Thu 5 instead of Mon 2: 3 days, M's and not E's."""
    received = {**SM, "act_start_date": "2026-03-05 08:00", "act_end_date": "2026-03-05 08:00"}
    result = read(
        [todo("M", **SM), todo("E", **hours(80))],
        [done("M") | received, under_way("E", "05", 80, 24)],
        [("M", "E", "FS", 0)],
    )
    assert alone(result) == {"CIV": -3.0}


@pytest.mark.oracle("property")
def test_delays_that_move_the_finish_only_once_added_up():
    """M then E, 5 days each, beside L, 14 days: 4 of float.

    M ends Wed 11 (3 lost); E could start Thu 12 and has not on Mon 16 (2 lost). Alone, each stays
    within the float; together 3 + 2 - 4 = 1.
    """
    result = read(
        [todo("M", **hours(40)), todo("E", **hours(40)), todo("L", **hours(112))],
        [finished("M", "02", "11", 40), todo("E", **hours(40)), under_way("L", "02", 112, 32)],
        [("M", "E", "FS", 0)],
    )
    assert alone(result) == {"CIV": 0.0, "ELEC": 0.0}
    assert result.together_wd == -1.0 and result.overlap_wd == -1.0


@pytest.mark.oracle("property")
def test_a_task_without_value_and_one_with_two_are_named_not_guessed():
    codes = [("E", "Discipline", "ELEC"), ("E", "Discipline", "CIV")]
    result = read(PARALLEL_PLAN, PARALLEL_LATER, PARALLEL_LINKS, codes=codes)
    assert alone(result) == {NO_VALUE: -8.0, "CIV + ELEC": -6.0}


@pytest.mark.oracle("characterization")
def test_days_after_a_complete_project_are_not_attributed():
    """E ends 2 days late, Tue 10, all work done; the half-step's finish is the status date (Mon 16), 3 days on."""
    result = read([todo("E", **hours(40))], [finished("E", "02", "10", 40)], codes=M_CIV_E_ELEC[1:])
    assert alone(result) == {"ELEC": -2.0}
    assert result.slip_wd == -5.0 and result.unattributed_wd == -3.0


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("remaining_hr", "slip_wd", "by_code"),
    [
        pytest.param(40, 0.0, {}, id="on-plan"),  # 5 days from Mon 9: Fri 13, the planned finish
        pytest.param(56, -2.0, {"CIV": -2.0}, id="late"),  # 7 days from Mon 9: Tue 17, 2 days after Fri 13
    ],
)
def test_resource_dependent_work_is_charged_with_its_own_delay_only(remaining_hr, slip_wd, by_code):
    """Equivalence classes, on plan and late: M, resource dependent, one crew at 1 unit per hour, 80 h planned
    Mon 2 to Fri 13 March; started on time, read on Mon 9.

    Its duration is its assignment's remaining units (Oracle P6 Professional 24 help, Resource dependent
    activity), and a decreased remaining duration is progress (docs/formulas.md 5.1).
    """
    crew = [{"rsrc_id": "R1", "rsrc_short_name": "CREW", "rsrc_type": "RT_Labor", "clndr_id": "C8"}]
    planned_units = labour_assignment("M", "R1", 80)
    units_left = planned_units | {"remain_qty": str(remaining_hr), "act_reg_qty": str(80 - remaining_hr)}
    shared = dict(resources=crew, codes=M_CIV_E_ELEC[:1])
    old = snap([todo("M", task_type="TT_Rsrc", **hours(80))], assign=[planned_units], **shared)
    started = under_way("M", "02", 80, remaining_hr) | {"task_type": "TT_Rsrc"}
    new = snap([started], assign=[units_left], data_date="2026-03-09 08:00", **shared)
    result = delay_by_code(old, new, "Discipline")
    assert alone(result) == by_code
    assert (result.slip_wd, result.unattributed_wd) == (slip_wd, 0.0)


# --- random networks whose delays are known ------------------------------------------------------------

WORKING_DAYS = pd.bdate_range("2026-03-02", periods=300).drop("2026-04-03")


def planned_days(durations, links, start_delays, overruns) -> tuple[dict[str, int], dict[str, int]]:
    """First day and day after the last of each activity, day 0 being the status date."""
    starts, finishes = {}, {}
    for code, duration in durations.items():
        bounds = [0]
        for predecessor, successor, kind, lag in links:
            if successor == code:
                allowed = (finishes if kind in ("FS", "FF") else starts)[predecessor] + lag
                bounds.append(allowed - duration if kind in ("FF", "SF") else allowed)  # the finish it asks for
        starts[code] = max(0, max(bounds) + start_delays.get(code, 0))
        finishes[code] = starts[code] + duration + overruns.get(code, 0)
    return starts, finishes


def drawn_network(seed: int, kinds: tuple[str, ...] = ("FS", "SS")):
    """Durations, links, injected delays and code value of a small random network."""
    draw = random.Random(seed)
    codes = [f"A{i}" for i in range(draw.randint(3, 7))]
    durations = {code: draw.randint(2, 8) for code in codes}
    pairs = [(before, after) for i, after in enumerate(codes) for before in codes[:i] if draw.random() < 0.45]
    links = [(before, after, draw.choice(kinds), draw.choice([0, 0, 1, 2])) for before, after in pairs]
    start_delays = {code: draw.randint(1, 4) for code in codes if draw.random() < 0.3}
    overruns = {code: draw.choice([-1, 1, 2, 3]) for code in codes if draw.random() < 0.3}
    values = {code: draw.choice(["CIV", "ELEC"]) for code in codes}
    return durations, links, start_delays, overruns, values


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", range(60))
def test_injected_delays_are_found_again(seed):
    """Every activity runs with its injected delays, to the end: each value's shift is the forward pass's."""
    assert_injected_delays_are_found(drawn_network(seed))


ALL_KINDS = ("FS", "SS", "FF", "SF")


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", range(60, 100))
def test_injected_delays_are_found_again_behind_every_type_of_link(seed):
    assert_injected_delays_are_found(drawn_network(seed, ALL_KINDS))


def assert_injected_delays_are_found(network) -> None:
    durations, links, start_delays, overruns, values = network
    starts, finishes = planned_days(durations, links, start_delays, overruns)
    actual = [
        done(
            code,
            act_start_date=f"{WORKING_DAYS[starts[code]]:%Y-%m-%d} 08:00",
            act_end_date=f"{WORKING_DAYS[finishes[code] - 1]:%Y-%m-%d} 17:00",
        )
        for code in durations
    ]
    in_hours = [(before, after, kind, lag * 8) for before, after, kind, lag in links]
    codes = [(code, "Discipline", value) for code, value in values.items()]
    old = snap([todo(code, **hours(days * 8)) for code, days in durations.items()], in_hours, codes=codes)
    end = f"{WORKING_DAYS[max(finishes.values())]:%Y-%m-%d} 08:00"
    result = delay_by_code(old, snap(actual, in_hours, codes=codes, data_date=end), "Discipline")

    def shift(kept_values) -> float:
        kept = [{c: d for c, d in delays.items() if values[c] in kept_values} for delays in (start_delays, overruns)]
        planned_end = max(planned_days(durations, links, {}, {})[1].values())
        return float(planned_end - max(planned_days(durations, links, *kept)[1].values()))

    delayed_values = {values[code] for code in {*start_delays, *overruns}}
    assert alone(result) == {value: shift({value}) for value in delayed_values}
    assert result.together_wd == result.slip_wd == shift({"CIV", "ELEC"})
    assert set(result.tasks["task_code"]) == {*start_delays, *overruns}


# --- the page -------------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_page_reads_the_slip_by_the_code_picked(tmp_path, monkeypatch):
    for name, tasks, date in (("a", PARALLEL_PLAN, "2026-03-02 08:00"), ("b", PARALLEL_LATER, TWO_WEEKS_LATER)):
        text = xer_text(tasks, PARALLEL_LINKS, codes=M_CIV_E_ELEC, data_date=date)
        (tmp_path / f"{name}.xer").write_text(text, encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    app.switch_page("views/forensics.py").run()
    assert not any(metric.label == "Not attributed" for metric in app.metric)  # nothing computed before a pick
    app.selectbox(key="forensics_code_type").set_value("Discipline").run()
    assert not app.exception
    table = next(table.value for table in app.dataframe if "alone_wd" in table.value)
    assert table.set_index("code_value")["alone_wd"].to_dict() == {"CIV": -8.0, "ELEC": -6.0}
    figures = {metric.label: metric.value for metric in app.metric}
    assert figures["Overlap between values"] == "+6.0 wd" and figures["Not attributed"] == "+0.0 wd"


@pytest.mark.oracle("property")
def test_a_second_task_code_of_the_same_week_does_not_search_the_delays_again(tmp_path, monkeypatch):
    """The search of own delays reads no task code: two codes picked on one week, one search."""
    codes = [*M_CIV_E_ELEC, ("M", "Contractor", "ONE"), ("E", "Contractor", "TWO")]
    for name, tasks, date in (("a", PARALLEL_PLAN, "2026-03-02 08:00"), ("b", PARALLEL_LATER, TWO_WEEKS_LATER)):
        text = xer_text(tasks, PARALLEL_LINKS, codes=codes, data_date=date)
        (tmp_path / f"{name}.xer").write_text(text, encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    searches = []
    monkeypatch.setattr(delay_by_code_module, "own_delays", lambda *both: searches.append(1) or own_delays(*both))
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    app.switch_page("views/forensics.py").run()
    for code_type in ("Discipline", "Contractor"):
        app.selectbox(key="forensics_code_type").set_value(code_type).run()
        assert not app.exception
    table = next(table.value for table in app.dataframe if "alone_wd" in table.value)
    assert table.set_index("code_value")["alone_wd"].to_dict() == {"ONE": -8.0, "TWO": -6.0}
    assert len(searches) == 1


# --- work held by its finish --------------------------------------------------------------------------
#
# M (CIV) 80 h and E (ELEC) 40 h, E tied to M finish to finish: M runs Mon 2 to Fri 13 March, E Mon 9 to
# Fri 13. Read on Thursday 12, M on plan with 16 h left.

FINISH_TOGETHER = [("M", "E", "FF", 0)]
THURSDAY = "2026-03-12 08:00"
M_ON_PLAN = under_way("M", "02", 80, 16)


def read_on_thursday(e_later: dict, links=FINISH_TOGETHER, m_later: dict = M_ON_PLAN, plan=None, more=()):
    plan = plan or [todo("M", **hours(80)), todo("E", **hours(40))]
    old = snap([*plan, *more], links, codes=M_CIV_E_ELEC)
    new = snap([m_later, e_later, *more], links, codes=M_CIV_E_ELEC, data_date=THURSDAY)
    return delay_by_code(old, new, "Discipline")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "start, remaining_hr, slip_wd, moves",
    [
        ("09", 24, -1.0, (0.0, -1.0)),  # 24 h from Thu 12 end Mon 16: a day over
        ("11", 32, -2.0, (-2.0, 0.0)),  # 32 h end Tue 17: two days late
        ("10", 32, -2.0, (-1.0, -1.0)),  # a day late and a day over
        ("11", 16, 0.0, (-2.0, 2.0)),  # two days late, two recovered: ends Fri 13
    ],
    ids=["overrun", "late start", "both", "recovered"],
)
def test_a_delay_behind_a_finish_to_finish_link_is_its_own(start, remaining_hr, slip_wd, moves):
    result = read_on_thursday(under_way("E", start, 40, remaining_hr))
    assert own_moves(result) == {"E": moves} and alone(result) == {"ELEC": slip_wd}
    assert (result.slip_wd, result.together_wd, result.unattributed_wd) == (slip_wd, slip_wd, 0.0)


@pytest.mark.oracle("property")
def test_the_successor_of_work_held_by_its_finish_is_not_charged_for_it():
    links = [*FINISH_TOGETHER, ("E", "Z", "FS", 0)]
    result = read_on_thursday(under_way("E", "09", 40, 24), links, more=[todo("Z", **hours(40))])
    assert own_moves(result) == {"E": (0.0, -1.0)} and alone(result) == {"ELEC": -1.0}
    assert result.unattributed_wd == 0.0


@pytest.mark.oracle("property")
def test_a_late_predecessor_is_charged_for_the_finish_it_holds():
    result = read_on_thursday(under_way("E", "09", 40, 24), m_later=under_way("M", "02", 80, 24))
    assert own_moves(result) == {"M": (0.0, -1.0)} and alone(result) == {"CIV": -1.0}


@pytest.mark.oracle("property")
def test_a_start_to_start_link_of_the_same_plan_gives_the_same_reading():
    result = read_on_thursday(under_way("E", "09", 40, 24), [("M", "E", "SS", 40)])
    assert own_moves(result) == {"E": (0.0, -1.0)} and alone(result) == {"ELEC": -1.0}


@pytest.mark.oracle("property")
def test_a_finish_link_between_two_calendars():
    """E, 50 h on 08:00-18:00, planned to end with M on Fri 13 17:00; started Mon 9 with 30 h left it ends
    Mon 16 18:00: 1 h then 10 h of its 10 h days."""
    plan = [todo("M", **hours(80)), todo("E", clndr_id="C10", **hours(50))]
    later = under_way("E", "09", 50, 30) | {"clndr_id": "C10"}
    result = read_on_thursday(later, plan=plan)
    assert own_moves(result) == {"E": (-0.1, -1.0)} and result.unattributed_wd == 0.0


# M 80 h, E 40 h, E ends 40 h after M (FF with lag): E planned Mon 16 to Fri 20 March. E is complete out of
# sequence on Wed 11 while M is open: under Retained Logic the lag still holds the finish (docs/cpm.md).


@pytest.mark.oracle("property")
@pytest.mark.parametrize("remaining_hr, slip_wd", [(16, 0.0), (24, -1.0)], ids=["on plan", "a day late"])
@pytest.mark.parametrize("lag_hr", [8, 40])
def test_work_complete_ahead_of_its_open_predecessor_keeps_the_lag(lag_hr, remaining_hr, slip_wd):
    e_done = finished("E", "05", "11", 40)
    m_later = under_way("M", "02", 80, remaining_hr)
    result = read_on_thursday(e_done, [("M", "E", "FF", lag_hr)], m_later=m_later)
    assert (result.slip_wd, result.together_wd, result.unattributed_wd) == (slip_wd, slip_wd, 0.0)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("lag_hr", [0, 8, 40])
def test_the_successor_of_work_complete_after_it_is_not_charged(lag_hr):
    """F, tied finish to finish to E and complete on Wed 11 too, passes on what M still imposes on E."""
    links = [("M", "E", "FF", 40), ("E", "F", "FF", lag_hr), ("F", "G", "FS", 0)]
    plan = [todo(code, **hours(duration)) for code, duration in (("M", 80), ("E", 40), ("F", 40), ("G", 40))]
    old = snap(plan, links, codes=M_CIV_E_ELEC)
    later = [M_ON_PLAN, finished("E", "05", "11", 40), finished("F", "05", "11", 40), plan[3]]
    result = delay_by_code(old, snap(later, links, codes=M_CIV_E_ELEC, data_date=THURSDAY), "Discipline")
    charged_late = set(result.tasks.loc[result.tasks["start_move_d"] < 0, "task_code"])
    assert "G" not in charged_late and result.unattributed_wd == 0.0


@pytest.mark.oracle("property")
def test_work_complete_ahead_under_progress_override_frees_the_finish():
    """Without Retained Logic complete work passes nothing on: the lag of M no longer holds the finish."""
    override = {"sched_progress_override": "Y", "sched_retained_logic": "N"}
    links = [("M", "E", "FF", 40)]
    old = snap([todo("M", **hours(80)), todo("E", **hours(40))], links, codes=M_CIV_E_ELEC, sched=override)
    later = [M_ON_PLAN, finished("E", "05", "11", 40)]
    new = snap(later, links, codes=M_CIV_E_ELEC, sched=override, data_date=THURSDAY)
    result = delay_by_code(old, new, "Discipline")
    assert (result.slip_wd, result.together_wd, result.unattributed_wd) == (5.0, 5.0, 0.0)


# --- a successor of work that started or was done early -------------------------------------------------
#
# Behind SS out of work under way, the early start of M is larger than the lag not yet elapsed. N follows
# M, whose remaining work, or whose open predecessor, still holds it: N is not charged with a delay it
# does not have. Read on Monday 23 March, from Monday 9. H is not finished: the remaining work of R,
# which it holds, waits for it.

MONDAY = "2026-03-09 08:00"


def read_behind_held_work(old, new, links, **options):
    codes = [(task["task_code"], "Discipline", task["task_code"]) for task in old]
    project = dict(codes=codes, sched={"sched_lag_early_start_flag": "Y", **options})
    old = snap(old, links, data_date=MONDAY, **project)
    return delay_by_code(old, snap(new, links, data_date="2026-03-23 08:00", **project), "Discipline")


@pytest.mark.oracle("property")
def test_a_successor_of_work_done_early_is_not_charged_for_the_hold_it_passes_on():
    """H -FS-> R -SS 12 days-> M -FF 15 days-> N. M is done 13 to 18 March, weeks early. N has not started
    and keeps its 6 days: planned 21 to 28 April, it is 17 to 24 April in the half-step, so it lost nothing."""
    links = [("H", "R", "FS", 8), ("R", "M", "SS", 96), ("M", "N", "FF", 120)]
    n_planned = todo("N", **hours(48))
    result = read_behind_held_work(
        [todo("H", **hours(72)), under_way("R", "06", 16, 16), todo("M", **hours(32)), n_planned],
        [under_way("H", "09", 72, 72), under_way("R", "06", 16, 8), finished("M", "13", "18", 32), n_planned],
        links,
    )
    assert alone(result)["N"] >= 0.0


@pytest.mark.oracle("property")
def test_a_successor_pushed_by_work_started_early_is_not_charged():
    """H -FS-> R -SS-> M -SF 30 days-> N. M started on 11 March, ahead of R's remaining work. N has not
    started and keeps its 4 days: it is later in the half-step only because M's remaining work waits."""
    links = [("H", "R", "FS", -8), ("R", "M", "SS", 4), ("M", "N", "SF", 240)]
    r_under_way = active("R", act_start_date="2026-02-26 08:00", **hours(24))
    m_started = active("M", act_start_date="2026-03-11 08:00", target_drtn_hr_cnt="32", remain_drtn_hr_cnt="96")
    n_planned = todo("N", **hours(32))
    result = read_behind_held_work(
        [todo("H", **hours(80)), r_under_way, todo("M", **hours(32)), n_planned],
        [under_way("H", "09", 80, 80), r_under_way, m_started, n_planned],
        links,
        sched_calendar_on_relationship_lag="rcal_Successor",
    )
    assert alone(result)["N"] >= 0.0


# --- the replays compute early dates only --------------------------------------------------------------


def chain_of_late_work():
    """Three 40 h activities in a chain, each a day longer than planned: one replay per own delay."""
    links = [("A", "B", "FS", 0), ("B", "C", "FS", 0)]
    old = snap([todo(code, **hours(40)) for code in "ABC"], links)
    later = [finished("A", "02", "09", 40), finished("B", "10", "17", 40), finished("C", "18", "25", 40)]
    return old, snap(later, links, data_date="2026-03-30 08:00")


@pytest.mark.oracle("property")
def test_the_search_of_own_delays_runs_no_backward_pass(monkeypatch):
    """Own delays are read on early dates alone: the backward pass of each replay would be read by nobody."""
    old, new = chain_of_late_work()
    half = progressed(old, new)
    schedule(old), schedule(half)  # the two updates are fully scheduled, outside the count
    calls, backward = [], Recalculation.backward
    monkeypatch.setattr(Recalculation, "backward", lambda self: calls.append(backward(self)))
    assert own_delays(old, half).duration_hr == {"A": 8.0, "B": 8.0, "C": 8.0}
    assert calls == []


def drawn_plan(seed: int, alap: bool = False):
    """The plan of ``drawn_network`` and the hours it delays; ``alap``: its first activity As Late As Possible."""
    durations, links, _, overruns, _ = drawn_network(seed)
    tasks = [todo(code, **hours(days * 8)) for code, days in durations.items()]
    if alap:
        tasks[0]["cstr_type"] = "CS_ALAP"
    in_hours = [(before, after, kind, lag * 8) for before, after, kind, lag in links]
    return snap(tasks, in_hours), {code: days * 8.0 for code, days in overruns.items()}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("alap", [False, True])
@pytest.mark.parametrize("seed", range(10))
def test_early_dates_are_those_of_a_full_recalculation(seed, alap):
    plan, extra_hours = drawn_plan(seed, alap)
    early = early_dates(plan, extra_hours, base=early_dates(plan))
    full = schedule(plan, extra_hours, base=schedule(plan))
    columns = ["es", "ef", "rem_override_hr"]
    pd.testing.assert_frame_equal(early.frame[columns], full.frame[columns])
    assert early.finish == full.finish


@pytest.mark.oracle("property")
def test_early_dates_are_not_held_as_the_recalculation_of_the_update():
    plan, _ = drawn_plan(0)
    early_dates(plan)
    assert schedule(plan).frame[["ls", "lf", "tf_hr"]].notna().all().all()


@pytest.mark.oracle("property")
def test_early_dates_refuse_a_logic_loop():
    loop = snap([todo("A"), todo("B")], [("A", "B", "FS", 0), ("B", "A", "FS", 0)])
    with pytest.raises(ScheduleError):
        early_dates(loop)
