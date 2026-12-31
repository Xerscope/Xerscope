"""The Baseline window helps to settle an undecided update: one choice for the updates naming one baseline, the
candidates side by side, the baseline a copy made at the update's status date points to, and what each gives."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import baseline_box, open_baseline, read_folder, widget_named
from pmxmlkit import NAMESPACE, _fields, activity, baseline, calendar
from streamlit.testing.v1 import AppTest
from xerkit import todo, xer_text

import xerscope
from xerscope.app.base.session import BL_EACH

pytestmark = pytest.mark.oracle("property")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
# version -> its baseline, that baseline's hours and finish, the version's status date and the date it was added
VERSIONS = {
    "200": ("201", 40, "2026-03-06T17:00:00", "2026-03-09T08:00:00", "2026-03-10T09:00:00"),
    "400": ("401", 80, "2026-03-20T17:00:00", "2026-03-17T08:00:00", "2026-03-18T09:00:00"),
}


def write_series(folder: Path) -> None:
    """c1 and c2, two weekly files of project 300, name baseline 301, which the export does not hold: the versions
    around the project (200, 400) hold different ones. Version 400 has the status date of c2 and was added after
    project 300 was: it can be a copy of it, and it holds 401."""
    for name, data_date in {"c1.xer": "2026-03-10 08:00", "c2.xer": "2026-03-17 08:00"}.items():
        project = {"proj_id": "300", "sum_base_proj_id": "301", "add_date": "2026-03-09 12:00"}
        text = xer_text([todo("A1", proj_id="300", target_work_qty="40")], project=project, data_date=data_date)
        (folder / name).write_text(text, encoding="utf-8")
    body = calendar()
    for version, (baseline_id, hours, finish, status_date, added) in VERSIONS.items():
        fields = {"ObjectId": version, "Id": f"V{version}", "CurrentBaselineProjectObjectId": baseline_id}
        body += f"<Project>{_fields({**fields, 'DataDate': status_date, 'DateAdded': added})}</Project>"
        planned = activity("A1", f"{baseline_id}1", "2026-03-02T08:00:00", finish, hours)
        body += baseline(baseline_id, f"V{version} - B1", [planned])
    export = f'<?xml version="1.0"?><APIBusinessObjects xmlns="{NAMESPACE}">{body}</APIBusinessObjects>'
    (folder / "export.xml").write_text(export, encoding="utf-8")


@pytest.fixture
def window(tmp_path, monkeypatch):
    """The app on the series, "Baseline in each file" in force with the export picked, its window open."""
    write_series(tmp_path)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    baseline_box(at, "bl_choice").select(BL_EACH)
    baseline_box(at, "bl_folder_file").select("export.xml")
    assert not at.exception, [error.value for error in at.exception]
    if widget_named(at, "bl_undecided:c1.xer") is None:
        open_baseline(at)
    return at


def candidates_shown(at):
    return next(table.value for table in at.dataframe if "evidence" in table.value.columns)


def test_two_updates_naming_one_baseline_have_one_choice_and_take_it_together(window):
    assert widget_named(window, "bl_undecided:c2.xer") is None
    assert widget_named(window, "bl_undecided:c1.xer").label == "Baseline of c1.xer and 1 other update (undecided)"
    baseline_box(window, "bl_undecided:c1.xer").select("201")
    assert dict(window.session_state["bl_undecided"]) == {"c1.xer": "201", "c2.xer": "201"}


def test_nothing_is_taken_before_the_user_says_so(window):
    assert widget_named(window, "bl_undecided:c1.xer").value == "none"
    assert set(dict(window.session_state["bl_undecided"]).values()) <= {"none"}


def test_the_candidates_are_told_apart_and_the_copy_of_the_same_date_is_suggested(window):
    shown = candidates_shown(window)
    assert shown["baseline"].tolist() == ["201", "401"]
    assert shown["version"].tolist() == ["200", "400"]
    assert shown["tasks"].tolist() == [1, 1]
    assert shown["evidence"].tolist() == ["", "suggested: held by a likely copy of the project, of this status date"]
    assert "spi" not in shown  # no baseline is read before it is asked for


def test_one_press_drafts_the_suggestion_and_done_applies_it_as_a_chosen_baseline(window):
    window.button(key="bl_take_suggested").click()
    window.run()
    assert widget_named(window, "bl_undecided:c1.xer").value == "401"
    assert "401" not in dict(window.session_state["bl_undecided"]).values()  # drafted only
    window.button(key="files_done").click()
    window.run()
    assert not window.exception, [error.value for error in window.exception]
    assert dict(window.session_state["bl_undecided"]) == {"c1.xer": "401", "c2.xer": "401"}


def test_the_earned_value_on_each_candidate_is_given_on_demand(window):
    """c2, status date Tuesday 03-17 08:00, A1 not started. On 201 (40 h, 03-02 to 03-06) all 40 h are planned.
    On 401 (80 h, 03-02 to 03-20) the calendar of pmxmlkit holds 15 working days and the Saturday morning of
    03-07: 124 h, of which 11 days and that morning, 92 h, have passed: PV = 80 x 92 / 124 = 59.35 h."""
    toggle = next(box for box in window.toggle if box.label == "Compare the earned value of c2.xer on each")
    toggle.set_value(True)
    window.run()
    assert not window.exception, [error.value for error in window.exception]
    shown = candidates_shown(window)
    assert shown["bac_hr"].tolist() == [40.0, 80.0]
    assert shown["pv_hr"].tolist() == pytest.approx([40.0, 80 * 92 / 124])
    assert shown["ev_hr"].tolist() == [0.0, 0.0]
