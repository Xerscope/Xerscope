"""The Baseline window helps to settle an undecided update: one choice for the updates naming one baseline, the
candidates side by side, the baseline a copy made at the update's status date points to, and what each gives."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import baseline_box, notices, open_baseline, read_folder, widget_named
from pmxmlkit import NAMESPACE, _fields, activity, baseline, calendar
from streamlit.testing.v1 import AppTest
from test_baseline_choice import _read, _started
from test_baseline_of_earlier_updates import _choose, _hours, _show
from test_file_baseline import _series_and_export
from xerkit import todo, xer_text

import xerscope
from xerscope.app.base.session import BL_EACH, BL_FILE, BL_NONE, BL_PLANNED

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


UNCERTAIN, WAITING = "compared to an uncertain baseline", "without a baseline: pick one in the Baseline window"
EXPORT_ASKED = "add the P6 XML export of the baselines"


def _choice_in_force(tmp_path, monkeypatch, mode: str) -> AppTest:
    """The four updates of ``_series_and_export`` (a probable, b and d exact, c undecided) with the export of the
    folder, ``mode`` picked for the latest update."""
    _series_and_export(tmp_path)
    at = _read(_started(tmp_path, monkeypatch), 4)
    at = _choose(at, bl_choice=BL_EACH, bl_folder_file="export.xml")
    if mode == "a loaded update":
        mode = at.session_state["store"].labels[0]
    return _choose(at, bl_choice=mode)  # as BL_FILE, the export itself is the separate file


@pytest.mark.parametrize("mode", [BL_FILE, "a loaded update", BL_NONE])
def test_whatever_is_picked_for_the_latest_the_earlier_updates_say_what_they_rest_on(tmp_path, monkeypatch, mode):
    """ADR-0019 and ADR-0039: a probable baseline is said on every page, and the earlier updates are looked for
    in the export whatever the window picked. a is probable, c undecided; d is the latest, as picked."""
    at = _choice_in_force(tmp_path, monkeypatch, mode)
    said = notices(at.sidebar)
    assert [text for text in said if UNCERTAIN in text][0].startswith("1 update ")
    assert [text for text in said if WAITING in text][0].startswith("1 update ")
    assert not any("trends mix plans" in text for text in said)
    # "None" leaves d, the latest, without a baseline: a choice, for which no export is asked of c
    asked = [text for text in said if EXPORT_ASKED in text]
    assert not asked if mode != BL_NONE else asked[0].startswith("No baseline in 1 update of 4")
    at = at.switch_page("views/earned_value.py").run()
    _show(at, "a.xer")
    text = next(caption.value for caption in at.caption if caption.value.startswith("Each update is read"))
    assert "but 1 update on an uncertain baseline: see the Baseline window." in text
    open_baseline(at)
    box = widget_named(at, "bl_undecided:c.xer")
    assert list(box.options) == [
        "None: not measured",
        "Baseline 201, held by version 200",
        "Baseline 401, held by version 400",
    ]
    at = _choose(at, **{"bl_undecided:c.xer": "401"})
    assert any("on a baseline chosen by hand" in text for text in notices(at.sidebar))
    assert not any(WAITING in text for text in notices(at.sidebar))
    assert _hours(at)[2] == 48


def test_planned_dates_say_nothing_of_the_export(tmp_path, monkeypatch):
    at = _choice_in_force(tmp_path, monkeypatch, BL_PLANNED)
    assert not any(UNCERTAIN in text or WAITING in text for text in notices(at.sidebar))
    open_baseline(at)
    assert widget_named(at, "bl_undecided:c.xer") is None


def test_the_fallback_chosen_for_an_undecided_update_is_not_lost_in_another_mode(tmp_path, monkeypatch):
    """ "The fallback above" is offered in the per-file mode only; opening the window in another mode keeps it."""
    at = _choice_in_force(tmp_path, monkeypatch, BL_EACH)
    at = _choose(at, **{"bl_undecided:c.xer": "fallback"})
    at = _choose(at, bl_choice=BL_NONE)
    at = _choose(at, bl_choice=BL_NONE)
    assert dict(at.session_state["bl_undecided"])["c.xer"] == "fallback"
    at = _choose(at, bl_choice=BL_EACH)
    assert dict(at.session_state["bl_undecided"])["c.xer"] == "fallback"


def test_an_undecided_update_read_on_the_baseline_picked_for_it_is_not_asked_a_choice(tmp_path, monkeypatch):
    """ADR-0039: an earlier update keeps the baseline picked when it was the latest. c, undecided, was read on a.xer
    (40 h) while it was the latest: once d is read, a candidate chosen for c would change nothing outside the per-file
    mode, so none is offered there and no choice is asked for."""
    _series_and_export(tmp_path)
    at = _read(_started(tmp_path, monkeypatch), 3)
    open_baseline(at)
    a_xer = next(option for option in widget_named(at, "bl_choice").options if option.endswith("a.xer"))
    at = _choose(at, bl_choice=a_xer)
    at = _choose(_read(at, 4), bl_choice=BL_NONE)
    assert _hours(at)[2] == 40
    assert not any(WAITING in text for text in notices(at.sidebar))
    open_baseline(at)
    assert widget_named(at, "bl_undecided:c.xer") is None


def test_none_leaves_an_undecided_latest_update_counted_without_a_baseline(tmp_path, monkeypatch):
    """c.xer is the latest and undecided. "None" is a choice for it, so no choice is asked, and it is one of the
    updates without a baseline, as any other latest update."""
    _series_and_export(tmp_path)
    (tmp_path / "d.xer").unlink()
    at = _choose(_read(_started(tmp_path, monkeypatch), 3), bl_choice=BL_NONE)
    said = notices(at.sidebar)
    assert not any(WAITING in text for text in said)
    assert [text for text in said if EXPORT_ASKED in text][0].startswith("No baseline in 1 update of 3")
