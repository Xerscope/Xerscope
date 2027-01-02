"""With "Make open-ended activities critical" and Retained Logic, finished work without successor is an open end:
it hands its predecessors the date it carries.

P6 23.12.1, probes ``oc-edges-xc-2026-10-18`` of the pinned corpus repository (OEL, OEP, OER: E1's total float);
held-out corpus H26-09 A1200 (pinned in tests/test_p6_heldout.py). 26.8 and Actual Dates are not measured.

The network of the probes, on C8 (Monday to Friday, 08:00 to 17:00), data date Monday 7 December 2026 08:00:
A1 (16 h) -FS-> A2 (40 h) -FS-> FIN; A2 -FS-> Z (8 h); A1 -FS-> E1 (8 h) -FS-> E1C (finished); A1 -FS-> E1B (8 h)
-FS-> E1BC (finished) -FS-> FIN. A1 runs Monday 7 to Tuesday 8, A2 to Tuesday 15, Z ends the project on
Wednesday 16; E1 and E1B run on Wednesday 9.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import FM, done, hours, snap, todo

from xerscope.analysis.schedule.cpm import schedule

DATA_DATE = "2026-12-07 08:00"
FINISHED = {"act_start_date": "2026-12-03 08:00", "act_end_date": "2026-12-04 17:00"}
RETAINED_LOGIC = {"sched_retained_logic": "Y", "sched_progress_override": "N"}
PROGRESS_OVERRIDE = {"sched_retained_logic": "N", "sched_progress_override": "Y"}


def _frame(mode: dict, *, critical: str = "Y", must_finish: str = "", after_e1c: bool = False) -> pd.DataFrame:
    tasks = [
        todo("A1", **hours(16)),
        todo("A2", **hours(40)),
        todo("Z", **hours(8)),
        todo("E1", **hours(8)),
        done("E1C", **FINISHED),
        todo("E1B", **hours(8)),
        done("E1BC", **FINISHED),
        todo("FIN", **FM),
    ]
    finish_to_start = [("A1", "A2"), ("A2", "FIN"), ("A2", "Z"), ("A1", "E1"), ("E1", "E1C"), ("A1", "E1B"),
                       ("E1B", "E1BC"), ("E1BC", "FIN")]  # fmt: skip
    links = [(predecessor, successor, "FS", 0) for predecessor, successor in finish_to_start]
    if after_e1c:
        tasks.append(done("E1D", **FINISHED))
        links.append(("E1C", "E1D", "FS", 0))
    project = {"plan_end_date": must_finish} if must_finish else None
    sched = {**mode, "sched_open_critical_flag": critical}
    return schedule(snap(tasks, links, data_date=DATA_DATE, sched=sched, project=project)).frame


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("mode", "must_finish", "e1_float", "e1b_float"),
    [
        (RETAINED_LOGIC, "", 0, 32),  # OER
        (PROGRESS_OVERRIDE, "", 40, 40),  # OEP
        (RETAINED_LOGIC, "2026-12-25 17:00", 0, 32),  # OEL: FIN, an open end too, stays at its early finish
    ],
    ids=["retained logic", "progress override", "must finish by"],
)
def test_finished_work_without_successor_is_an_open_end_under_retained_logic(mode, must_finish, e1_float, e1b_float):
    frame = _frame(mode, must_finish=must_finish)
    assert frame.at["E1", "tf_hr"] == e1_float
    assert frame.at["E1B", "tf_hr"] == e1b_float


@pytest.mark.oracle("property")
@pytest.mark.parametrize("mode", [RETAINED_LOGIC, PROGRESS_OVERRIDE], ids=["retained logic", "progress override"])
def test_without_the_option_finished_work_hands_back_the_project_finish(mode):
    assert _frame(mode, critical="N").at["E1", "tf_hr"] == 40


@pytest.mark.oracle("property")
def test_the_open_end_is_never_past_the_must_finish_by():
    """Must Finish By Tuesday 8 December 17:00, before the date E1C carries: E1 has -8 h."""
    frame = _frame(RETAINED_LOGIC, must_finish="2026-12-08 17:00")
    assert (frame.at["E1", "lf"], frame.at["E1", "tf_hr"]) == (pd.Timestamp("2026-12-08 17:00"), -8)


@pytest.mark.oracle("property")
def test_the_date_passes_through_two_finished_activities():
    assert _frame(RETAINED_LOGIC, after_e1c=True).at["E1", "tf_hr"] == 0
