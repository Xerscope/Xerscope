"""Calendars of two updates matched by name (analysis/updates/changelog.py), read through the changelog.

``clndr_id`` is P6's internal key: it holds within one database. Updates join on what the planner reads
(docs/adr/0003), here the calendar's name. Expected rows are hand counts of the differences planted.

Mon-Fri 8h is id 8 and Site, every day 8 h, id 9 unless a test says otherwise.
"""

import pytest
import xerkit
from xerkit import clndr_data, snap, todo

from xerscope.analysis.updates.changelog import changelog, with_earlier_calendar_ids

FULL_DAY = [("08:00", "12:00"), ("13:00", "17:00")]
SITE_WEEK = clndr_data(range(1, 8), FULL_DAY)
TUESDAY_3_MARCH = 46084  # P6's serial date


def site(clndr_id: str = "9", name: str = "Site", data: str = SITE_WEEK) -> dict:
    return {"clndr_id": clndr_id, "clndr_name": name, "day_hr_cnt": "8", "week_hr_cnt": "56", "clndr_data": data}


def plan(calendars=None, a: str = "9", b: str = "9"):
    calendars = [site()] if calendars is None else calendars
    return snap([todo("A", clndr_id=a), todo("B", clndr_id=b)], calendars=calendars)


def exchanged(monkeypatch, a: str, b: str):
    """The plan with the ids of its two calendars exchanged, in the file: Mon-Fri 8h is id 9 and Site id 8.
    ``a`` and ``b``: the calendar of each activity, "C8" for Mon-Fri 8h and "8" for Site."""
    with monkeypatch.context() as patch:
        patch.setitem(xerkit.CALENDAR_IDS, "C8", "9")
        return plan([site("8")], a=a, b=b)


def rows(old, new) -> list[tuple]:
    log = changelog(old, new)
    log = log[log["category"] != "Project"]
    return [tuple(row) for row in log[["change", "task_code", "field", "before", "after"]].fillna("").to_numpy()]


@pytest.mark.oracle("property")
def test_a_calendar_under_another_id_is_no_change():
    assert rows(plan(), plan([site("99")], a="99", b="99")) == []


@pytest.mark.oracle("property")
def test_a_holiday_is_listed_on_a_calendar_under_another_id():
    holiday = site("99", data=clndr_data(range(1, 8), FULL_DAY, (TUESDAY_3_MARCH,)))
    assert rows(plan(), plan([holiday], a="99", b="99")) == [("working time changed", "", "Site", "Site", "Site")]


@pytest.mark.oracle("property")
def test_two_calendars_that_exchange_their_ids_are_no_change(monkeypatch):
    old, new = plan(a="C8"), exchanged(monkeypatch, a="C8", b="8")
    assert new.calendar("9").name == "Mon-Fri 8h" and new.by_code.at["A", "clndr_id"] == "9"
    assert rows(old, new) == []


@pytest.mark.oracle("property")
def test_a_change_of_calendar_is_read_through_exchanged_ids(monkeypatch):
    """B moves from Site to Mon-Fri 8h the week the ids are exchanged: the one row of that change."""
    expected = [("calendar changed", "B", "clndr_id", "Site", "Mon-Fri 8h")]
    assert rows(plan(a="C8"), plan(a="C8", b="C8")) == expected
    assert rows(plan(a="C8"), exchanged(monkeypatch, a="C8", b="C8")) == expected


@pytest.mark.oracle("property")
def test_a_calendar_renamed_under_its_id_is_no_change():
    assert rows(plan(), plan([site(name="Site, new name")])) == []


@pytest.mark.oracle("property")
def test_a_new_calendar_on_an_id_already_used_reads_as_new():
    """The later file gives id 9 to a calendar the earlier one does not hold, and Site another id."""
    later = plan([site("12"), site("9", name="Night")], a="9", b="12")
    assert rows(plan(), later) == [("calendar changed", "A", "clndr_id", "Site", "Night")]


@pytest.mark.oracle("property")
def test_two_calendars_of_one_name_are_matched_by_id():
    twice = [site("9"), site("12")]
    assert rows(plan(twice, a="9", b="12"), plan(twice, a="9", b="12")) == []


@pytest.mark.oracle("property")
def test_every_reference_to_a_calendar_follows_its_new_number():
    """Project calendar, resource calendar and the parsed calendar itself (the engine keys its time axes on it)."""
    resources = [{"rsrc_id": "R1", "rsrc_short_name": "CREW", "rsrc_type": "RT_Labor", "clndr_id": "9"}]
    old = snap([todo("A")], calendars=[site()], project={"clndr_id": "9"}, resources=resources, rsrc=["A"])
    renumbered = [{**resources[0], "clndr_id": "99"}]
    new = snap([todo("A")], calendars=[site("99")], project={"clndr_id": "99"}, resources=renumbered, rsrc=["A"])
    aligned = with_earlier_calendar_ids(old, new)
    assert aligned.project_clndr_id == "9"
    assert aligned.assignments["rsrc_clndr_id"].tolist() == ["9"]
    assert aligned.work_calendars["9"].clndr_id == "9" and aligned.work_calendars["9"].name == "Site"


@pytest.mark.oracle("property")
def test_updates_numbered_alike_are_left_as_they_are():
    new = plan()
    assert with_earlier_calendar_ids(plan(), new) is new
