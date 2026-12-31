import re
from datetime import date

import pandas as pd
import pytest
from xerkit import CALENDAR_IDS, MON_FRI_8H, clndr_data, snap, todo, xer_text
from xerkit import hours as duration

from xerscope.analysis import builtin_standards, loads_standard, template_text
from xerscope.analysis.schedule.cpm import schedule
from xerscope.xer import XerError, build_snapshot, parse_text
from xerscope.xer.calendar import LIMIT_MARK, WorkCalendar, parse_clndr_data

# --- calendars ------------------------------------------------------------------------------


def hours(periods):
    return sum(end - start for start, end in periods) / 60


def test_p6_day_numbers_start_on_sunday():
    week, exc = parse_clndr_data(MON_FRI_8H)
    assert [hours(day) for day in week] == [8, 8, 8, 8, 8, 0, 0]  # Mon..Sun
    assert exc == {date(2026, 4, 3): ()}  # Excel serial 46115, non-working


def test_working_exception_and_midnight_end():
    blob = (
        "(0||CalendarData()((0||DaysOfWeek()((0||1()((0||0(s|00:00|f|00:00)())))"
        "(0||2()())(0||3()())(0||4()())(0||5()())(0||6()())(0||7()())))"
        "(0||Exceptions()((0||0(d|46118)((0||0(s|08:00|f|12:00)())))))))"
    )
    cal = WorkCalendar.from_row(pd.Series({"clndr_id": "X", "day_hr_cnt": "24", "clndr_data": blob}))
    assert hours(cal.periods(date(2026, 3, 1))) == 24  # Sunday, 00:00 -> 00:00 = whole day
    assert hours(cal.periods(date(2026, 4, 6))) == 4  # Monday exception with its own hours
    assert hours(cal.periods(date(2026, 4, 7))) == 0


def test_a_period_ending_at_or_before_its_start_is_no_work_and_one_across_midnight_is_named():
    """Only "f|00:00" ends at midnight (MPXJ, LocalTimeHelper.getMillisecondsInRange: an end at
    MIDNIGHT runs to the end of the day, any other end is end - start). 13:00-13:00 is empty.
    22:00-06:00 crosses midnight: P6's dialog enters a night shift day by day and no reference
    file holds one. It counts no work, as MPXJ reads it (0 h), the file still loads, and the
    period is named with the limit mark (overview, "Limits")."""
    periods = "(0||0(s|08:00|f|12:00)())(0||1(s|13:00|f|13:00)())(0||2(s|22:00|f|06:00)())"
    late = "(0||0(s|22:00|f|00:00)())"
    blob = f"(0||CalendarData()((0||DaysOfWeek()((0||2()({periods}))(0||3()({late}))))))"
    cal = WorkCalendar.from_row(pd.Series({"clndr_id": "X", "day_hr_cnt": "4", "clndr_data": blob}))
    assert cal.week[0] == ((480, 720),)  # Monday: 08:00-12:00 only
    assert cal.week[1] == ((1320, 1440),)  # Tuesday: 22:00 to midnight
    note = f"working period 22:00-06:00 crosses midnight: no work counted; {LIMIT_MARK}"
    assert cal.notes == (note,)
    snapshot = snap([{"task_code": "A"}], calendars=[{"clndr_id": "40", "day_hr_cnt": "4", "clndr_data": blob}])
    assert f"test.xer: calendar 40 (): {note}" in snapshot.warnings


def test_work_hours_are_exact_within_days():
    cal = WorkCalendar.from_row(pd.Series({"clndr_id": "C", "day_hr_cnt": "8", "clndr_data": MON_FRI_8H}))
    mon8, fri17 = pd.Timestamp("2026-03-02 08:00"), pd.Timestamp("2026-03-06 17:00")
    assert cal.work_hours(mon8, fri17) == 40
    assert cal.work_hours(mon8, pd.Timestamp("2026-03-02 12:30")) == 4  # lunch is not work
    assert cal.work_hours(fri17, mon8) == -40
    assert cal.work_hours(pd.Timestamp("2026-04-02 17:00"), pd.Timestamp("2026-04-06 08:00")) == 0  # Good Friday


@pytest.mark.oracle("characterization")
def test_working_days_of_a_fractional_day_length_are_whole_when_the_hours_are_a_whole_number_of_days():
    """hours_to_days (calendar.py): 3 days of 8.2 h are 24.6 h, and 24.6 / 8.2 is 3.0000000000000004 in
    binary floating point; the days are rounded so that 3 days count as exactly 3, not more."""
    cal = WorkCalendar.from_row(pd.Series({"clndr_id": "C", "day_hr_cnt": "8.2", "clndr_data": MON_FRI_8H}))
    mon8, thu8_36 = pd.Timestamp("2026-03-02 08:00"), pd.Timestamp("2026-03-05 08:36")
    assert cal.work_hours(mon8, thu8_36) == 24.6  # Mon, Tue, Wed 8 h each + 36 min of Thursday
    assert 24.6 / 8.2 != 3  # the plain division is the trap
    assert cal.working_days(mon8, thu8_36) == 3
    assert cal.working_days(thu8_36, mon8) == -3


def test_missing_blob_infers_workweek_from_hour_counts():
    seven = WorkCalendar.from_row(pd.Series({"clndr_id": "7", "day_hr_cnt": "8", "week_hr_cnt": "56"}))
    assert [hours(day) for day in seven.week] == [8] * 7
    five = WorkCalendar.from_row(pd.Series({"clndr_id": "5", "day_hr_cnt": "10", "week_hr_cnt": ""}))
    assert [hours(day) for day in five.week] == [10] * 5 + [0, 0]


@pytest.mark.oracle("characterization")
@pytest.mark.parametrize(
    ("week_hr_cnt", "working_days"),
    [("37.5", 5), ("33", 4)],  # 37.5 / 8 = 4.6875 rounds up to 5; 33 / 8 = 4.125 rounds down to 4
)
def test_inferred_workweek_rounds_the_week_hours_to_the_nearest_day(week_hr_cnt, working_days):
    """calendar.py from_row: n = round(week_hr_cnt / day_hr_cnt), a whole number of days between 1 and 7."""
    cal = WorkCalendar.from_row(pd.Series({"clndr_id": "R", "day_hr_cnt": "8", "week_hr_cnt": week_hr_cnt}))
    assert [hours(day) for day in cal.week] == [8] * working_days + [0] * (7 - working_days)


def test_a_blob_without_a_working_weekday_keeps_its_exceptions():
    """The work week is inferred from the hour counts, as when the blob is missing; the blob's
    holiday and working exception still apply (MPXJ, ProjectCalendarHelper.ensureWorkingTime)."""
    blob = clndr_data(range(0), [("08:00", "12:00")], (46115,)).replace(
        "Exceptions()((0||0(d|46115)()))", "Exceptions()((0||0(d|46115)())(0||1(d|46117)((0||0(s|08:00|f|12:00)()))))"
    )
    cal = WorkCalendar.from_row(
        pd.Series({"clndr_id": "X", "day_hr_cnt": "8", "week_hr_cnt": "40", "clndr_data": blob})
    )
    assert [hours(day) for day in cal.week] == [8] * 5 + [0, 0]
    assert hours(cal.periods(date(2026, 4, 3))) == 0  # Friday holiday
    assert hours(cal.periods(date(2026, 4, 5))) == 4  # Sunday worked by exception
    assert cal.notes == ("no working weekday in clndr_data; workweek inferred from the hour counts",)


def test_unknown_task_calendar_falls_back_to_the_project_calendar():
    """A clndr_id absent from CALENDAR: hours per day from the project's calendar, as
    Snapshot.calendar resolves it, and the file is flagged."""
    snapshot = snap(
        [{"task_code": "A", "clndr_id": "999"}, {"task_code": "B", "clndr_id": "C10"}],
        project={"clndr_id": "C10"},
    )
    tasks = snapshot.tasks.set_index("task_code")
    assert snapshot.calendar("999").hours_per_day == 10.0  # the project's calendar, not 8 h
    assert tasks.at["A", "hours_per_day"] == 10.0
    assert tasks.at["A", "original_d"] == tasks.at["B", "original_d"]  # same stored duration
    assert any("999" in warning for warning in snapshot.warnings)


@pytest.mark.oracle("characterization")
def test_unknown_task_and_project_calendars_fall_back_to_the_files_first_calendar():
    """xer/model/inputs.py fallback_hours_per_day: project calendar, then the file's first calendar, then the
    standard 8 h. Here the project's calendar (777) is not in the file either, and the 8 h calendar is
    removed so that the first one left is the 10 h calendar."""
    text = xer_text([{"task_code": "A", "clndr_id": "999"}], project={"clndr_id": "777"})
    lines = [line for line in text.splitlines() if not line.startswith("%R\t8\tMon-Fri 8h")]
    assert len(lines) == len(text.splitlines()) - 1
    snapshot = build_snapshot(parse_text("\n".join(lines), source="test.xer"))
    assert snapshot.tasks.set_index("task_code").at["A", "hours_per_day"] == 10.0
    assert snapshot.calendar("999").hours_per_day == 10.0
    assert any("999" in warning for warning in snapshot.warnings)


# A global calendar with two holidays, Fri 3 and Mon 6 April 2026 (Excel serials 46115, 46118),
# and project calendars built on it: P6's "Inherit Holidays and Exceptions from Global Calendar".
GLOBAL = {
    "clndr_id": "30",
    "clndr_name": "Global",
    "clndr_type": "CA_Base",
    "day_hr_cnt": "8",
    "week_hr_cnt": "40",
    "clndr_data": clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")], (46115, 46118)),
}
# its own exception on 6 April: a working morning, which wins over the base's holiday
OWN_MORNING = "(0||0(d|46118)((0||0(s|08:00|f|12:00)())))"
DERIVED = {
    **GLOBAL,
    "clndr_id": "31",
    "clndr_name": "Project",
    "clndr_type": "CA_Project",
    "base_clndr_id": "30",
    "clndr_data": clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")]).replace(
        "Exceptions()()", f"Exceptions()({OWN_MORNING})"
    ),
}
DERIVED_TWICE = {**DERIVED, "clndr_id": "32", "base_clndr_id": "31", "clndr_data": DERIVED["clndr_data"]}


def test_a_derived_calendar_inherits_the_holidays_of_its_base():
    """Oracle: "Assign a base calendar to determine holidays and exceptions for the selected
    project calendar." MPXJ (ProjectCalendar.getException) looks in the base when the calendar
    has no exception of its own on the date, up the chain of bases."""
    snapshot = snap([{"task_code": "A", "clndr_id": "31"}], calendars=[GLOBAL, DERIVED, DERIVED_TWICE])
    derived, twice = snapshot.calendar("31"), snapshot.calendar("32")
    for calendar in (derived, twice):
        assert hours(calendar.periods(date(2026, 4, 3))) == 0  # the base's holiday
        assert hours(calendar.periods(date(2026, 4, 6))) == 4  # its own exception wins
        assert hours(calendar.periods(date(2026, 4, 7))) == 8  # its own work week
    assert hours(snapshot.calendar("30").periods(date(2026, 4, 6))) == 0  # the base is unchanged
    assert [w for w in snapshot.warnings if "inherited" in w] == [
        "test.xer: calendar 31: 1 holiday or exception inherited from base calendar 30",
        "test.xer: calendar 32: 1 holiday or exception inherited from base calendar 31",
    ]


def test_a_derived_calendar_moves_the_cpm_dates():
    """16 h from Thu 2 April 08:00 on a calendar whose base has Good Friday off: P6's holiday,
    so the finish is Mon 6 April 17:00 (MPXJ gives the same, tests/test_crosscheck_mpxj.py)."""
    from xerscope.analysis.schedule.cpm import schedule

    week = clndr_data(range(2, 7), [("08:00", "12:00"), ("13:00", "17:00")])  # no exception of its own
    derived = {**DERIVED, "base_clndr_id": CALENDAR_IDS["C8"], "clndr_data": week}
    a = todo("A", clndr_id="31", cstr_type="CS_MSOA", cstr_date="2026-04-02 08:00", **duration(16))
    frame = schedule(snap([a], calendars=[derived])).frame
    assert frame.at["A", "ef"] == pd.Timestamp("2026-04-06 17:00")


def test_a_missing_base_or_a_loop_of_bases_is_flagged_and_reads_the_calendar_alone():
    missing = {**DERIVED, "base_clndr_id": "99"}
    snapshot = snap([{"task_code": "A", "clndr_id": "31"}], calendars=[missing])
    assert hours(snapshot.calendar("31").periods(date(2026, 4, 3))) == 8
    assert "test.xer: calendar 31: base calendar 99 is not in the file" in snapshot.warnings
    loop = [{**GLOBAL, "base_clndr_id": "31"}, DERIVED]
    snapshot = snap([{"task_code": "A", "clndr_id": "31"}], calendars=loop)
    assert hours(snapshot.calendar("31").periods(date(2026, 4, 3))) == 0  # 30's holiday, read once
    assert any("loop" in w and "31" in w for w in snapshot.warnings)


# --- standards as data ---------------------------------------------------------------------


def test_builtin_standards():
    std = builtin_standards()
    assert set(std) >= {"P6", "DCMA", "DECM", "INTEGRITY"}
    assert len(std["DCMA"].metrics) == 14
    # the 14 of the help + out of sequence, dangling start and finish; Invalid Progress Dates on two lines
    assert len(std["P6"].metrics) == 18
    assert len(std["DECM"].metrics) == 16
    assert std["DCMA"]["DCMA-13"].threshold == 0.95
    assert std["P6"]["P6-05"].rule == "p6_05_long_lags"


def test_template_is_a_valid_standard():
    s = loads_standard(template_text())
    assert s.id == "CUSTOM" and len(s.metrics) >= 10


HEAD = '[standard]\nid = "X"\nname = "X"\n'


@pytest.mark.parametrize(
    "metric,error",
    [
        ('rule = "nope"', "unknown rule 'nope'"),
        ('rule = "float"\nparams = { treshold = 3 }', "no parameter(s) ['treshold']"),
        ('rule = "float"\nparams = { exclude = ["finished"] }', "unknown value(s) ['finished']"),
        ('rule = "float"\ntarget = "about 5"', "write e.g."),
        ('rule = "bei"\ntarget = "<= 5%"', "is a percentage but the metric unit is 'ratio'"),
        ('rule = "lag"\nparams = { links = "some" }', "lag.links: 'some' is not one of"),
        ('rule = "float"\ncolour = "red"', "unknown key(s) ['colour']"),
        ('rule = "float"\nparams = { op = "=>" }', "float.op: '=>' is not one of"),
        ('rule = "float"\nparams = { value = "352" }', "float.value: expected a number"),
        ('rule = "float"\nparams = { exclude = "complete" }', "float.exclude: expected a list of names"),
        ('rule = "lag"\nparams = { exclude_loe = "yes" }', "lag.exclude_loe: expected true or false"),
        ('rule = "constraints"\nparams = { types = ["CS_MANDATORY"] }', "constraints.types: unknown"),
        ('rule = "constraints"', "constraints.types: name at least one constraint type"),
        ('rule = "constraints"\nparams = { types = [] }', "constraints.types: name at least one constraint type"),
        (
            'rule = "constraints"\nparams = { exclude = ["loe"] }',
            "constraints.types: name at least one constraint type",
        ),
        ('rule = "bei"\nunit = "count"\ntarget = "<= 5"', "unit 'count' does not fit rule 'bei'"),
    ],
)
def test_invalid_standard_fails_loudly(metric, error):
    text = HEAD + f'[[metric]]\nid = "X-1"\nname = "m"\n{metric}\n'
    with pytest.raises(ValueError, match=re.escape(error)):
        loads_standard(text)


def test_duplicate_ids_rejected():
    m = '[[metric]]\nid = "A"\nname = "a"\nrule = "float"\n'
    with pytest.raises(ValueError, match="duplicate id"):
        loads_standard(HEAD + m + m)


def test_standard_files_in_utf16_and_bom_load(tmp_path):
    from xerscope.analysis import load_standard

    for enc in ("utf-16", "utf-8-sig"):
        p = tmp_path / f"{enc}.toml"
        p.write_text(template_text(), encoding=enc)
        assert load_standard(p).id == "CUSTOM"


def test_time_axis_values_survive_growing_backwards():
    """A work value taken before the axis grew must still map to the same instant."""
    from datetime import date

    import pandas as pd
    from xerkit import snap, todo

    from xerscope.xer.calendar import TimeAxis

    T = pd.Timestamp
    ax = TimeAxis(snap([todo("A")]).calendar(CALENDAR_IDS["C8"]), date(2026, 3, 2), date(2026, 3, 31))
    w = ax.work(T("2026-03-10 10:00"))
    assert ax.work(T("2025-01-06 08:00")) < 0  # the axis grew a year back
    assert ax.at(w, finish=True) == T("2026-03-10 10:00")
    assert ax.add(T("2026-03-02 08:00"), -5 * 480, finish=False) == T("2026-02-23 08:00")
    assert ax.between(T("2026-02-27 17:00"), T("2026-03-02 17:00")) == 480


def test_overlapping_periods_count_once():
    from xerscope.xer.calendar import parse_clndr_data

    blob = (
        "(0||CalendarData()((0||DaysOfWeek()((0||2()((0||0(s|08:00|f|12:00)())(0||1(s|10:00|f|14:00)())"
        "(0||2(s|14:00|f|16:00)())))))))"
    )
    week, _ = parse_clndr_data(blob)
    assert week[0] == ((480, 960),)  # 08:00-16:00 once, not 4 + 4 + 2 hours


def test_threshold_defaults_of_the_rules_equal_the_standard_files():
    """A threshold lives in the standard file and as the rule's default; the two never disagree, and
    every built-in metric states each threshold its rule takes, so the explanation shows 'standard'."""
    from xerscope.analysis.quality.rules import RULES

    checked = 0
    for standard in builtin_standards().values():
        for metric in standard.metrics:
            for name, default in RULES[metric.rule].params.items():
                if not name.endswith(("_hours", "_days", "_wd")):
                    continue
                assert name in metric.params, (metric.id, name)
                assert metric.params[name] == default, (metric.id, name, metric.params[name], default)
                checked += 1
    assert checked == 13  # P6-04/05/06, DCMA-06/08/12, 06A211a, 06A401a, 06A504a, 06A504b, 06A506c (3 parameters)


def test_a_night_shift_split_at_midnight_as_p6_writes_it_runs_through_midnight():
    """P6 enters a night shift day by day: 22:00-24:00 on the evening, 00:00-06:00 on the next
    day ("we highlight 12 am to 6 am" on the following day, Ten Six, How to Create a Night Shift
    Calendar in P6). Read that way, the work runs on across midnight with no gap."""
    evening, morning = "(0||0(s|22:00|f|00:00)())", "(0||0(s|00:00|f|06:00)())"
    days = {1: evening, 2: morning + evening[:-1].replace("(0||0", "(0||1") + ")", 3: morning}
    week = "".join(f"(0||{d}()({days.get(d, '')}))" for d in range(1, 8))
    blob = f"(0||CalendarData()((0||DaysOfWeek()({week}))(0||Exceptions()())))"
    cal = WorkCalendar.from_row(pd.Series({"clndr_id": "N", "day_hr_cnt": "8", "clndr_data": blob}))
    sunday_22, monday_06 = pd.Timestamp("2026-03-01 22:00"), pd.Timestamp("2026-03-02 06:00")
    assert cal.work_hours(sunday_22, monday_06) == 8  # 2 h before midnight, 6 h after
    assert cal.axis().add(sunday_22, 8 * 60) == monday_06  # an 8 h task ends at 06:00
    assert cal.work_hours(monday_06, pd.Timestamp("2026-03-02 22:00")) == 0  # the day off-shift
    assert cal.notes == ()


NO_WEEK_NOTE = "no work periods in clndr_data; workweek inferred from the hour counts"
EMPTY_WEEK_NOTE = "no working weekday in clndr_data; workweek inferred from the hour counts"


def _from_row(**row):
    return WorkCalendar.from_row(pd.Series({"clndr_id": "K", "day_hr_cnt": "8", "week_hr_cnt": "40", **row}))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("row", "note"),
    [
        ({}, NO_WEEK_NOTE),
        ({"clndr_data": ""}, NO_WEEK_NOTE),
        ({"clndr_data": float("nan")}, NO_WEEK_NOTE),
        ({"clndr_data": "hello"}, NO_WEEK_NOTE),
        ({"clndr_data": "(0||CalendarData()())"}, NO_WEEK_NOTE),
        ({"clndr_data": "(0||CalendarData()((0||DaysOfWeek()())))"}, EMPTY_WEEK_NOTE),
    ],
)
def test_an_inferred_work_week_is_said(row, note):
    cal = _from_row(**row)
    assert cal.notes == (note,) and not cal.from_data
    assert [len(day) for day in cal.week] == [1, 1, 1, 1, 1, 0, 0]  # 40 h a week / 8 h a day = 5 days


@pytest.mark.oracle("property")
def test_an_inferred_work_week_is_a_calendar_warning_naming_the_calendar():
    calendar = {"clndr_id": "5", "clndr_name": "No week", "day_hr_cnt": "8", "week_hr_cnt": "40", "clndr_data": ""}
    snapshot = snap([todo("A")], calendars=[calendar])
    said = [warning for warning in snapshot.load_warnings if NO_WEEK_NOTE in warning.message]
    assert [(warning.category, warning.message) for warning in said] == [
        ("calendars", f"calendar 5 (No week): {NO_WEEK_NOTE}")
    ]


def _blob(*nodes: str) -> str:
    return f"(0||CalendarData()({''.join(nodes)}))"


EMPTY_WEEK = "(0||DaysOfWeek()())"
GOOD_FRIDAY = "(0||Exceptions()((0||0(d|46115)())))"  # 46115 = Friday 2026-04-03, no periods
# 46117 = Sunday 2026-04-05, worked 08:00-12:00
WORKED_SUNDAY = "(0||Exceptions()((0||0(d|46117)((0||0(s|08:00|f|12:00)())))))"


@pytest.mark.oracle("mpxj")
def test_the_exceptions_of_a_blob_without_a_work_week_are_kept():
    """MPXJ 16.12 TableContextReader.processCalendar reads the exceptions whether or not a week was
    read; the week is inferred: 40 h a week / 8 h a day."""
    cal = _from_row(clndr_data=_blob(GOOD_FRIDAY))
    days = [cal.periods(date(2026, 4, day)) for day in (2, 3, 6)]  # Thursday, Friday, Monday
    assert days == [((480, 960),), (), ((480, 960),)]
    assert cal.notes == (EMPTY_WEEK_NOTE,) and not cal.from_data


@pytest.mark.oracle("mpxj")
def test_a_holiday_of_a_blob_without_a_work_week_is_not_worked_by_the_recalculation():
    """16 h from Thursday 2026-04-02 08:00, days of 08:00-16:00: Thursday 8 h, Friday off, Monday 8 h."""
    calendar = {"clndr_id": "5", "day_hr_cnt": "8", "week_hr_cnt": "40", "clndr_data": _blob(GOOD_FRIDAY)}
    task = todo("A", clndr_id="5", **duration(16))
    snapshot = snap([task], calendars=[calendar], data_date="2026-04-02 08:00")
    assert schedule(snapshot).frame.loc["A", "ef"] == pd.Timestamp("2026-04-06 16:00")


@pytest.mark.oracle("mpxj")
def test_a_worked_day_of_a_blob_without_a_work_week_is_kept():
    assert _from_row(clndr_data=_blob(WORKED_SUNDAY)).periods(date(2026, 4, 5)) == ((480, 720),)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("exceptions", [GOOD_FRIDAY, WORKED_SUNDAY])
def test_an_empty_work_week_and_an_absent_one_give_the_same_calendar(exceptions):
    empty = _from_row(clndr_data=_blob(EMPTY_WEEK, exceptions))
    absent = _from_row(clndr_data=_blob(exceptions))
    assert (absent.week, absent.exceptions, absent.notes) == (empty.week, empty.exceptions, empty.notes)


@pytest.mark.oracle("property")
def test_a_blob_holds_nothing_without_a_week_or_exceptions():
    assert parse_clndr_data(_blob()) is None
    assert parse_clndr_data(_blob(EMPTY_WEEK)) == (((),) * 7, {})
    assert parse_clndr_data(_blob(GOOD_FRIDAY)) == (((),) * 7, {date(2026, 4, 3): ()})


def _one_metric(rule: str, params: str, target: str = "<= 0"):
    return loads_standard(
        f'[standard]\nid = "X"\nname = "X"\n[[metric]]\nid = "X1"\nname = "x"\nrule = "{rule}"\n'
        f'target = "{target}"\nparams = {{ {params} }}\n'
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "rule, target, name, refused, accepted",
    [
        ("dcma_12_critical_path_test", "pass", "slip_days", ["-5", "0"], ["1"]),
        ("decm_06a504b_actual_finishes_changed", "<= 0", "status_period_days", ["-14", "0", "1e9"], ["1"]),
        ("dcma_06_high_float", "<= 5%", "limit_days", ["-1"], ["0"]),
        ("p6_04_large_durations", "<= 5%", "limit_hours", ["-1"], ["0"]),
        ("late_vs_baseline", "<= 5%", "tolerance_hours", ["-1"], ["0"]),
        ("decm_06a506c_riding_status_date", "<= 0", "riding_window_wd", ["-1"], ["0"]),
        ("decm_06a506c_riding_status_date", "<= 0", "remaining_tolerance_wd", ["-1"], ["0"]),
    ],
)
def test_a_standard_with_a_meaningless_number_of_days_or_hours_is_refused(rule, target, name, refused, accepted):
    """Boundaries of each setting in days or hours. Below zero it means nothing; a slip of 0 delays nothing and
    passes, a status period of 0 or less compares an update with itself or a later one, and one past the longest
    span of time pandas holds cannot be subtracted from a date."""
    for value in refused:
        with pytest.raises(ValueError, match=name):
            _one_metric(rule, f"{name} = {value}", target)
    for value in accepted:
        assert _one_metric(rule, f"{name} = {value}", target)["X1"].params[name] == float(value)


@pytest.mark.oracle("property")
def test_a_standard_with_an_upper_bound_no_rule_reads_is_refused():
    """``value_max`` bounds a band: under another operator it was accepted and ignored. A negative value stays
    legal where the measure can be negative (float, lag)."""
    with pytest.raises(ValueError, match="value_max"):
        _one_metric("float", 'op = ">", value = 7, value_max = 30')
    assert _one_metric("float", 'op = "between", value = -5, value_max = 0')
    assert _one_metric("lag", 'op = "<", value = -1')


@pytest.mark.oracle("property")
def test_a_malformed_blob_of_exceptions_alone_is_refused_as_beside_a_week():
    with pytest.raises(XerError, match="CALENDAR K .*malformed exception date"):
        _from_row(clndr_data=_blob("(0||Exceptions()((0||0(d|abc)())))"))


@pytest.mark.oracle("property")
def test_the_packaged_standards_are_parsed_once_per_process(monkeypatch):
    """They do not change while the process runs (docs/refactor-front-plan.md, P7b): a later call parses
    nothing, and what a caller adds to or drops from its dict stays its own."""
    from xerscope.analysis.quality import standards

    builtin_standards().pop("P6")

    def refuse(*args):
        raise AssertionError("parsed again")

    monkeypatch.setattr(standards, "parse_standard", refuse)
    assert set(builtin_standards()) == {"DCMA", "DECM", "INTEGRITY", "P6"}


def calendar_row(**kw) -> pd.Series:
    return pd.Series({"clndr_id": "1", "clndr_name": "c", "day_hr_cnt": "8", "week_hr_cnt": "40", **kw})


@pytest.mark.oracle("mpxj")
def test_a_period_ending_at_24_00_runs_to_the_end_of_the_day():
    """MPXJ 16.10 reads 22:00-24:00 as 22:00-00:00, the end of the day: two hours."""
    week, _ = parse_clndr_data(clndr_data(range(2, 7), [("22:00", "24:00")]))
    assert week[0] == ((22 * 60, 24 * 60),)


@pytest.mark.oracle("characterization")
def test_the_last_exception_date_allowed_is_read_and_the_next_is_refused():
    """2259-04-08 is serial 131221 of the 1899-12-30 epoch, the last xerscope reads."""
    _, exceptions = parse_clndr_data(clndr_data(range(2, 7), [("08:00", "16:00")], (131221,)))
    assert list(exceptions) == [date(2259, 4, 8)]
    with pytest.raises(ValueError, match="out of range"):
        parse_clndr_data(clndr_data(range(2, 7), [("08:00", "16:00")], (131222,)))


@pytest.mark.oracle("characterization")
def test_a_day_of_one_minute_is_kept_and_a_shorter_one_is_the_default():
    assert WorkCalendar.from_row(calendar_row(day_hr_cnt=str(1 / 60))).hours_per_day == 1 / 60
    assert WorkCalendar.from_row(calendar_row(day_hr_cnt="0.0166")).hours_per_day == 8.0


@pytest.mark.oracle("characterization")
def test_a_week_of_one_day_of_hours_is_one_working_day():
    """week_hr_cnt 8 over day_hr_cnt 8: Monday alone."""
    calendar = WorkCalendar.from_row(calendar_row(week_hr_cnt="8"))
    assert [bool(periods) for periods in calendar.week] == [True] + [False] * 6


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("day_hr_cnt", "week_hr_cnt"),
    [("8", "inf"), ("8", "1e309"), ("0.02", "1e308"), ("inf", "40"), ("1e309", "40")],
)
def test_an_infinite_hour_count_reads_as_the_default_and_is_noted(day_hr_cnt, week_hr_cnt):
    """A count that is no number of hours takes the default (8 h a day, five days a week), as a
    missing one does: never an OverflowError."""
    calendar = WorkCalendar.from_row(calendar_row(day_hr_cnt=day_hr_cnt, week_hr_cnt=week_hr_cnt))
    assert sum(bool(periods) for periods in calendar.week) == 5
    assert calendar.hours_per_day == (0.02 if day_hr_cnt == "0.02" else 8.0)
    assert any("not a finite number" in note for note in calendar.notes), calendar.notes
