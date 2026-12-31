"""The time a predecessor sat suspended is not elapsed SS / SF lag (CPM engine).

Source of the rule and of the values: P6 Professional 23.12.1, the probes
``validation/p6-probes/susp-lag-rb-break-2026-10-18`` of the pinned cpp-cpm-engine corpus (README.md, "What
P6 does", and p6-values.json; projects ZZ-CPP-SPLR, -SPLO, -SPLN):
- "The elapsed part of an SS or SF lag is the working time from the predecessor's actual start to the data
  date, less the time it sat suspended in between: from the suspend date to the resume date, or to the data
  date when it has none."
- "A completed predecessor counts the same way".
- "The anchor is unchanged: the restart under retained logic, and the data date under progress override or,
  for SS, "SS lag from Actual Start"".
- "An FS lag is laid in full from the finish".
No Oracle page speaks of the lag; the project's reference, 26.8, is not measured. The backward pass counts the
whole elapsed time, the suspension included: ``tests/test_p6_heldout.py`` (``PINNED``) holds it on the corpus.

Every case is the network of the probes, on xerkit's calendar C8 = Mon-Fri 08:00-12:00 / 13:00-17:00, data date
Wednesday 2026-12-09 08:00. Each predecessor P started Mon 30 Nov 08:00 and has 40 h left (P8 is finished),
each successor S is 8 h, not started. All of them but P8 run into the finish milestone FIN.
From Mon 30 Nov 08:00 to the data date there are 7 working days, 56 h. Hand calculation, pair by pair:

    pair  suspended      resumed        link      sat suspended        elapsed  left of the lag
    1     Thu 3 17:00    Mon 14 08:00   SS +48 h  Fri 4 to Tue 8 = 24  32 h     16 h
    2     Wed 2 17:00    Mon 7 08:00    SS +48 h  Thu 3, Fri 4 = 16    40 h     8 h
    3     Thu 3 17:00    no date        SS +48 h  Fri 4 to Tue 8 = 24  32 h     16 h
    4     Thu 3 17:00    Mon 14 08:00   SS +16 h  24                   32 h     none
    5     Thu 3 17:00    Mon 14 08:00   SF +48 h  24                   32 h     16 h
    6     Thu 3 17:00    Mon 14 08:00   FS +16 h  (the whole lag, from the finish)
    7     never                         SS +48 h  0                    56 h     none
    8     Tue 1 17:00    Mon 7 08:00    SS +48 h  Wed 2 to Fri 4 = 24  32 h     16 h  (finished Tue 8 17:00)
    9     Thu 3 17:00    Mon 14 10:30   SS +48 h  24                   32 h     16 h

The successor starts at the anchor plus what is left. The remaining work restarts on the resume date when it is
after the data date, else at the data date.
"""

import pandas as pd
import pytest
from xerkit import FM, active, done, hours, snap, todo

from xerscope.analysis.schedule.cpm import schedule

DATA_DATE = "2026-12-09 08:00"
ACTUAL_START = "2026-11-30 08:00"

OPTIONS = {
    "early-start": {
        "sched_retained_logic": "Y",
        "sched_progress_override": "N",
        "sched_lag_early_start_flag": "Y",
    },
    "progress-override": {
        "sched_retained_logic": "N",
        "sched_progress_override": "Y",
        "sched_lag_early_start_flag": "Y",
    },
    "actual-start": {
        "sched_retained_logic": "Y",
        "sched_progress_override": "N",
        "sched_lag_early_start_flag": "N",
    },
}


def under_way(code: str, suspend_date: str = "", resume_date: str = "") -> dict:
    """A predecessor started Mon 30 Nov 08:00 with 40 h left, suspended and resumed on the dates given."""
    return active(code, act_start_date=ACTUAL_START, suspend_date=suspend_date, resume_date=resume_date)


def finished(code: str, suspend_date: str = "", resume_date: str = "") -> dict:
    """A predecessor started Mon 30 Nov 08:00 and finished Tue 8 Dec 17:00."""
    return done(
        code,
        act_start_date=ACTUAL_START,
        act_end_date="2026-12-08 17:00",
        suspend_date=suspend_date,
        resume_date=resume_date,
    )


PREDECESSORS = [
    under_way("P1", "2026-12-03 17:00", "2026-12-14 08:00"),
    under_way("P2", "2026-12-02 17:00", "2026-12-07 08:00"),
    under_way("P3", "2026-12-03 17:00"),
    under_way("P4", "2026-12-03 17:00", "2026-12-14 08:00"),
    under_way("P5", "2026-12-03 17:00", "2026-12-14 08:00"),
    under_way("P6", "2026-12-03 17:00", "2026-12-14 08:00"),
    under_way("P7"),
    finished("P8", "2026-12-01 17:00", "2026-12-07 08:00"),
    under_way("P9", "2026-12-03 17:00", "2026-12-14 10:30"),
]
LAGGED_LINKS = [
    ("P1", "S1", "SS", 48),
    ("P2", "S2", "SS", 48),
    ("P3", "S3", "SS", 48),
    ("P4", "S4", "SS", 16),
    ("P5", "S5", "SF", 48),
    ("P6", "S6", "FS", 16),
    ("P7", "S7", "SS", 48),
    ("P8", "S8", "SS", 48),
    ("P9", "S9", "SS", 48),
]


def probe_frame(option: str, predecessors: list[dict] = PREDECESSORS) -> pd.DataFrame:
    """The recalculated activities of the probe network, under one of ``OPTIONS``."""
    successors = [todo(successor, **hours(8)) for _, successor, _, _ in LAGGED_LINKS]
    unfinished = [row["task_code"] for row in [*predecessors, *successors] if row["task_code"] != "P8"]
    into_the_finish = [(code, "FIN", "FS", 0) for code in unfinished]
    tasks = [*predecessors, *successors, todo("FIN", **FM)]
    links = [*LAGGED_LINKS, *into_the_finish]
    return schedule(snap(tasks, links, data_date=DATA_DATE, sched=OPTIONS[option])).frame


def start_of_successor(predecessor: dict, lag_hr: int) -> pd.Timestamp:
    """Early start of S (8 h) behind ``predecessor`` (code P), SS + ``lag_hr``, Retained Logic, Early Start."""
    tasks = [predecessor, todo("S", **hours(8))]
    links = [("P", "S", "SS", lag_hr)]
    return schedule(snap(tasks, links, data_date=DATA_DATE, sched=OPTIONS["early-start"])).frame.at["S", "es"]


# --- forward pass: the values P6 printed -------------------------------------------------------------


@pytest.mark.oracle("p6")
@pytest.mark.parametrize(
    ("option", "successor", "early_start"),
    [
        # Retained Logic, lag from Early Start: the restart of the predecessor plus the lag left
        pytest.param("early-start", "S1", "2026-12-16 08:00", id="early-start-S1"),  # Mon 14 + 16 h
        pytest.param("early-start", "S2", "2026-12-10 08:00", id="early-start-S2"),  # Wed 9 + 8 h
        pytest.param("early-start", "S3", "2026-12-11 08:00", id="early-start-S3"),  # Wed 9 + 16 h
        pytest.param("early-start", "S4", "2026-12-14 08:00", id="early-start-S4"),  # Mon 14, nothing left
        pytest.param("early-start", "S7", "2026-12-09 08:00", id="early-start-S7"),  # Wed 9, nothing left
        pytest.param("early-start", "S8", "2026-12-11 08:00", id="early-start-S8"),  # Wed 9 + 16 h
        pytest.param("early-start", "S9", "2026-12-16 10:30", id="early-start-S9"),  # Mon 14 10:30 + 16 h
        # Progress Override: the data date plus the lag left
        pytest.param("progress-override", "S1", "2026-12-11 08:00", id="progress-override-S1"),  # Wed 9 + 16 h
        pytest.param("progress-override", "S2", "2026-12-10 08:00", id="progress-override-S2"),  # Wed 9 + 8 h
        pytest.param("progress-override", "S3", "2026-12-11 08:00", id="progress-override-S3"),  # Wed 9 + 16 h
        pytest.param("progress-override", "S4", "2026-12-09 08:00", id="progress-override-S4"),  # nothing left
        pytest.param("progress-override", "S7", "2026-12-09 08:00", id="progress-override-S7"),  # nothing left
        pytest.param("progress-override", "S8", "2026-12-11 08:00", id="progress-override-S8"),  # Wed 9 + 16 h
        pytest.param("progress-override", "S9", "2026-12-11 08:00", id="progress-override-S9"),  # Wed 9 + 16 h
        # Retained Logic, lag from Actual Start: the data date plus the lag left
        pytest.param("actual-start", "S1", "2026-12-11 08:00", id="actual-start-S1"),  # Wed 9 + 16 h
        pytest.param("actual-start", "S2", "2026-12-10 08:00", id="actual-start-S2"),  # Wed 9 + 8 h
        pytest.param("actual-start", "S3", "2026-12-11 08:00", id="actual-start-S3"),  # Wed 9 + 16 h
        pytest.param("actual-start", "S4", "2026-12-09 08:00", id="actual-start-S4"),  # nothing left
        pytest.param("actual-start", "S7", "2026-12-09 08:00", id="actual-start-S7"),  # nothing left
        pytest.param("actual-start", "S8", "2026-12-11 08:00", id="actual-start-S8"),  # Wed 9 + 16 h
        pytest.param("actual-start", "S9", "2026-12-11 08:00", id="actual-start-S9"),  # Wed 9 + 16 h
    ],
)
def test_the_suspension_is_left_out_of_the_elapsed_start_to_start_lag(option, successor, early_start):
    """Decision table: state of the predecessor by scheduling option. Values: README.md, "What P6 does"."""
    assert probe_frame(option).at[successor, "es"] == pd.Timestamp(early_start)


@pytest.mark.oracle("p6")
def test_the_suspension_is_left_out_of_the_elapsed_start_to_finish_lag():
    """Decision table, the SF row, Retained Logic (ZZ-CPP-SPLR, S5).

    Restart Mon 14 Dec 08:00 + 16 h left = S5 finishes no earlier than Tue 15 Dec 17:00, so its 8 h start Tue
    15 Dec 08:00.
    """
    assert probe_frame("early-start").at["S5", "es"] == pd.Timestamp("2026-12-15 08:00")


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("option", OPTIONS)
def test_a_finish_to_start_lag_is_laid_in_full_after_suspended_work(option):
    """Decision table, the FS row (S6 in the three projects): no part of an FS lag elapses before the finish.

    P6 restarts Mon 14 Dec 08:00, its 40 h end Fri 18 Dec 17:00; + 16 h (Mon 21, Tue 22) = Wed 23 Dec 08:00.
    """
    assert probe_frame(option).at["S6", "es"] == pd.Timestamp("2026-12-23 08:00")


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("option", ["early-start", "actual-start"])
@pytest.mark.parametrize("predecessor", ["P1", "P2", "P3", "P9"])
def test_the_free_float_of_suspended_work_takes_back_the_same_lag(option, predecessor):
    """Decision table: free float 0 in ZZ-CPP-SPLR and -SPLN (p6-values.json, ``ff_hr``).

    The SS link alone sets the successor's early start, so the predecessor cannot slip without moving it. A
    free float that counted the suspension as elapsed would find the lag left (8 or 16 h) free.
    """
    assert probe_frame(option).at[predecessor, "ff_hr"] == 0


# --- the suspension ends at the data date ------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "suspend_date",
    [
        pytest.param(DATA_DATE, id="at-the-data-date"),
        pytest.param("2026-12-16 08:00", id="a-week-after"),
    ],
)
def test_a_suspension_from_the_data_date_on_takes_nothing_off_the_elapsed_lag(suspend_date):
    """Boundary value on the suspend date: nothing before the data date was spent suspended.

    SS +72 h: 56 h elapsed, 16 h left, S starts Wed 9 + 16 h = Fri 11 Dec 08:00, as without a suspend date. The
    lag is longer than the 56 h so that a suspension counted beyond the data date shows.
    """
    never_suspended = start_of_successor(under_way("P"), 72)
    assert never_suspended == pd.Timestamp("2026-12-11 08:00")
    assert start_of_successor(under_way("P", suspend_date), 72) == never_suspended


@pytest.mark.oracle("property")
def test_a_resume_at_the_data_date_counts_as_no_resume_date():
    """Boundary value on the resume date: the suspension runs to the data date in both cases.

    Suspended Thu 3 Dec 17:00, SS +48 h: 32 h elapsed, 16 h left, S starts Wed 9 + 16 h = Fri 11 Dec 08:00.
    """
    resumed = start_of_successor(under_way("P", "2026-12-03 17:00", DATA_DATE), 48)
    assert resumed == start_of_successor(under_way("P", "2026-12-03 17:00"), 48) == pd.Timestamp("2026-12-11 08:00")


@pytest.mark.oracle("p6")
def test_an_hour_worked_between_the_resume_and_the_data_date_has_elapsed():
    """Boundary value on the resume date, one hour before the data date; hand calculation from the README's rule.

    Suspended Thu 3 Dec 17:00, resumed Tue 8 Dec 16:00, SS +48 h: 32 + 1 = 33 h elapsed, 15 h left, S starts
    Wed 9 (8 h) + 7 h of Thu 10 = Thu 10 Dec 16:00.
    """
    predecessor = under_way("P", "2026-12-03 17:00", "2026-12-08 16:00")
    assert start_of_successor(predecessor, 48) == pd.Timestamp("2026-12-10 16:00")


# --- without a suspension nothing changes ------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize("option", OPTIONS)
def test_without_suspend_dates_every_start_to_start_lag_has_elapsed(option):
    """Metamorphic relation: with every suspend and resume date removed, each SS pair is pair 7.

    56 h elapsed cover the 48 h and the 16 h lags: every successor starts at the data date.
    """
    never_suspended = [{**row, "suspend_date": "", "resume_date": ""} for row in PREDECESSORS]
    starts = probe_frame(option, never_suspended)["es"]
    successors = [successor for _, successor, link_type, _ in LAGGED_LINKS if link_type == "SS"]
    assert starts[successors].to_dict() == dict.fromkeys(successors, pd.Timestamp(DATA_DATE))
