"""A start constraint on resource-dependent work pins a late finish (CPM engine).

Source of the rule: P6 Professional 23.12.1. Under a Mandatory Start, a Start On or a Start On or Before on
resource-dependent work not started, the late finish is the date's next opening on the activity calendar plus the
span, on that calendar, of the work's first early placement; the assignments run back from it. Observed, not
explained: the rule is the one P6's values of the held-out corpus follow (``PINNED`` in
``tests/test_p6_heldout.py``), and the public probes ZZ-CPP-QE4 (``h28-causes-2026-10-20``), -RE1
(``round18-2026-10-20``) and -MX1 (``round23-2026-10-21``) of the same corpus. A file exported by P6 26 or later
keeps the former pin: the rule is not measured there.

The networks of the probes are rebuilt here with their values as P6 printed them; the others are hand
calculations from the rule. C8 = Mon-Fri 08:00-12:00 / 13:00-17:00; C7D = every day 08:00-16:00.
"""

import pandas as pd
import pytest
from xerkit import FM, clndr_data, hours, labour_assignment, snap, todo

from xerscope.analysis.cpm import schedule

DATA_DATE = "2026-03-02 08:00"  # Monday


def resource(rsrc_id: str, calendar: str) -> dict:
    return {"rsrc_id": rsrc_id, "rsrc_short_name": rsrc_id, "rsrc_type": "RT_Labor", "clndr_id": calendar}


def constrained_work(cstr_type: str, resource_calendar: str = "C7D", task_type: str = "TT_Rsrc", **options):
    """T (C8, 24 h, 24 h of work on one resource) under ``cstr_type`` Fri 6 March 08:00, beside E (C8, 80 h),
    which ends the project Fri 13 March 17:00."""
    task = todo("T", task_type=task_type, cstr_type=cstr_type, cstr_date="2026-03-06 08:00", **hours(24))
    network = snap(
        [task, todo("E", **hours(80))],
        resources=[resource("R1", resource_calendar)],
        assign=[labour_assignment("T", "R1", 24)],
        data_date=DATA_DATE,
        **options,
    )
    return schedule(network).frame.loc["T"]


def late_dates(activity: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp, float]:
    return activity["ls"], activity["lf"], activity["tf_hr"]


@pytest.mark.oracle("p6")
def test_a_start_on_or_before_pins_the_span_of_the_early_placement():
    """Hand calculation. Early: Mon 2 to Wed 4 March 16:00 on C7D, a span of 8 + 8 + 7 = 23 h on C8. Late finish:
    Fri 6 08:00 + 23 h on C8 = Tue 10 16:00. The assignment runs back 24 h on C7D (Tue, Mon, Sun): Sun 8 08:00.
    Total float Wed 4 16:00 to Tue 10 16:00 on C8 = 1 + 8 + 8 + 8 + 7 = 32 h.
    """
    assert late_dates(constrained_work("CS_MSOB")) == (
        pd.Timestamp("2026-03-08 08:00"),
        pd.Timestamp("2026-03-10 16:00"),
        32,
    )


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("cstr_type", ["CS_MSO", "CS_MANDSTART"])
def test_work_placed_early_from_its_date_is_pinned_on_that_placement(cstr_type):
    """Decision table. The early placement starts at the date and runs Fri 08:00 to Sun 16:00: 8 h on C8. Late
    finish Fri 17:00, the resource's last close before it Fri 16:00; late start Wed 4 08:00; finish float from
    Sun 16:00 back to Fri 16:00 = -1 h of C8.
    """
    assert late_dates(constrained_work(cstr_type)) == (
        pd.Timestamp("2026-03-04 08:00"),
        pd.Timestamp("2026-03-06 16:00"),
        -1,
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize("cstr_type", ["CS_MSOB", "CS_MSO", "CS_MANDSTART"])
def test_a_resource_on_the_activity_calendar_gives_the_late_dates_of_task_dependent_work(cstr_type):
    """Degenerate case: the span of the placement is then the duration."""
    assert late_dates(constrained_work(cstr_type, "C8")) == late_dates(constrained_work(cstr_type, "C8", "TT_Task"))


@pytest.mark.oracle("characterization")
def test_a_file_exported_by_p6_26_keeps_the_former_pin():
    """The rule is not measured on P6 26: the Start On or Before bounds the late start, Fri 6 08:00, and the 24 h
    run forward from it on C7D to Sun 8 16:00, which is Fri 6 16:00 once run back from the activity calendar.
    """
    assert late_dates(constrained_work("CS_MSOB", header="26.8\t2026-03-02")) == (
        pd.Timestamp("2026-03-04 08:00"),
        pd.Timestamp("2026-03-06 16:00"),
        16,
    )


# --- the probes of the corpus -------------------------------------------------------------------------

MON_SAT_8H = clndr_data(range(2, 8), [("08:00", "16:00")])


def crew_week(holidays: tuple[int, ...] = ()) -> str:
    """The probes' crew: Mon-Thu 07:00-12:00 and 13:00-17:30, Friday 07:00-11:00."""
    long_day = [("07:00", "12:00"), ("13:00", "17:30")]
    monday_to_thursday = clndr_data(range(2, 6), long_day, holidays)
    return monday_to_thursday.replace("(0||6()())", "(0||6()((0||0(s|07:00|f|11:00)())))")


def probe(data_date: str, constraints: dict, units_per_hour: float, duration_hr: int, holidays=(), sched=None):
    """R (resource dependent, on Mon-Sat) beside L (200 h), both into the finish milestone FIN."""
    calendars = [
        {"clndr_id": "61", "clndr_name": "Mon-Sat", "day_hr_cnt": "8", "clndr_data": MON_SAT_8H},
        {"clndr_id": "62", "clndr_name": "crew", "day_hr_cnt": "9.5", "clndr_data": crew_week(holidays)},
    ]
    work = todo("R", task_type="TT_Rsrc", clndr_id="61", **hours(duration_hr), **constraints)
    network = snap(
        [todo("L", clndr_id="61", **hours(200)), todo("FIN", clndr_id="61", **FM), work],
        [("L", "FIN", "FS", 0), ("R", "FIN", "FS", 0)],
        calendars=calendars,
        resources=[resource("R1", "62")],
        assign=[labour_assignment("R", "R1", duration_hr, units_per_hour)],
        data_date=data_date,
        project={"clndr_id": "61"},
        sched=sched or {},
    )
    return schedule(network).frame.loc["R"]


def p6_dates(activity: pd.Series) -> list:
    return [str(activity[column])[:16] for column in ("es", "ef", "ls", "lf")] + [activity["tf_hr"], activity["ff_hr"]]


@pytest.mark.oracle("p6")
def test_probe_qe4_start_on_or_before():
    """ZZ-CPP-QE4, ``p6-values.json``."""
    constraints = {"cstr_type": "CS_MSOB", "cstr_date": "2027-03-03 10:00"}
    assert p6_dates(probe("2027-03-01 08:00", constraints, 1, 4)) == [
        "2027-03-01 08:00", "2027-03-01 12:00", "2027-03-03 09:00", "2027-03-03 14:00", 18, 196,
    ]  # fmt: skip


@pytest.mark.oracle("p6")
def test_probe_re1_mandatory_start_and_an_earlier_start_on_or_before():
    """ZZ-CPP-RE1, ``p6-values.json``: the crew has Monday 8 March off."""
    constraints = {
        "cstr_type": "CS_MANDSTART",
        "cstr_date": "2027-03-08 08:00",
        "cstr_type2": "CS_MSOB",
        "cstr_date2": "2027-03-03 08:00",
    }
    assert p6_dates(probe("2027-03-01 08:00", constraints, 1, 4, holidays=(46454,))) == [
        "2027-03-09 08:00", "2027-03-09 12:00", "2027-03-03 07:00", "2027-03-03 11:00", -41, 0,
    ]  # fmt: skip


@pytest.mark.oracle("p6")
def test_probe_mx1_mandatory_start_with_an_expected_finish():
    """ZZ-CPP-MX1, ``p6-values.json``: the crew has Wednesday 10 March off; units per hour as P6 imported them."""
    constraints = {"cstr_type": "CS_MANDSTART", "cstr_date": "2027-03-10 08:00", "expect_end_date": "2027-03-13 16:00"}
    options = {
        "sched_float_type": "FT_Start",
        "sched_calendar_on_relationship_lag": "rcal_24Hour",
        "sched_use_expect_end_flag": "Y",
    }
    activity = probe("2027-02-28 08:00", constraints, 1.77777777777778, 24, holidays=(46456,), sched=options)
    assert p6_dates(activity) == [
        "2027-03-11 08:00", "2027-03-15 08:00", "2027-03-11 07:00", "2027-03-12 11:00", -13, 0,
    ]  # fmt: skip
