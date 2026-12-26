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

from xerscope.analysis.updates.delay_by_code import NO_VALUE, delay_by_code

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
                bounds.append((finishes if kind == "FS" else starts)[predecessor] + lag)
        starts[code] = max(0, max(bounds) + start_delays.get(code, 0))
        finishes[code] = starts[code] + duration + overruns.get(code, 0)
    return starts, finishes


def drawn_network(seed: int):
    """Durations, links, injected delays and code value of a small random network."""
    draw = random.Random(seed)
    codes = [f"A{i}" for i in range(draw.randint(3, 7))]
    durations = {code: draw.randint(2, 8) for code in codes}
    pairs = [(before, after) for i, after in enumerate(codes) for before in codes[:i] if draw.random() < 0.45]
    links = [(before, after, draw.choice(["FS", "SS"]), draw.choice([0, 0, 1, 2])) for before, after in pairs]
    start_delays = {code: draw.randint(1, 4) for code in codes if draw.random() < 0.3}
    overruns = {code: draw.choice([-1, 1, 2, 3]) for code in codes if draw.random() < 0.3}
    values = {code: draw.choice(["CIV", "ELEC"]) for code in codes}
    return durations, links, start_delays, overruns, values


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", range(60))
def test_injected_delays_are_found_again(seed):
    """Every activity runs with its injected delays, to the end: each value's shift is the forward pass's."""
    durations, links, start_delays, overruns, values = drawn_network(seed)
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
