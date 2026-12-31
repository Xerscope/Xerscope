"""The baseline picked for the latest update leaves the earlier ones on their own, whatever is picked.

The series is ``test_file_baseline._series_and_export``: four updates of 40 h beside an export. a and b find a
baseline of 40 h in it, c is left undecided (201, 40 h, or 401, 48 h), d names 401. Expected values by hand.
"""

from __future__ import annotations

import math

import pytest
from conftest import open_baseline, widget_named
from file_projects import two_projects
from test_baseline_choice import DATES, _done, _is_waiting, _read, _started
from test_file_baseline import _export_of_versions, _series_and_export

from xerscope.app.base.session import BL_EACH, BL_FILE, BL_NONE

pytestmark = pytest.mark.oracle("standard")

NONE = math.nan  # the budget of an update without a baseline


def _choose(at, **choices):
    """Open the Baseline window when it is shut, set each choice in turn, press Done."""
    if not any(button.key == "files_done" for button in at.button):
        open_baseline(at)
    for name, value in choices.items():
        widget_named(at, name).set_value(value).run()
    return _done(at)


def _choose_for_the_undecided(at, baseline_id: str):
    """In the per-file mode, pick ``baseline_id`` for the undecided update c.xer and press Done."""
    _choose(at, bl_choice=BL_EACH)
    open_baseline(at)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:undecided:c.xer"))
    box.set_value(baseline_id).run()
    return _done(at)


def _show(at, name: str):
    """Show on Earned value the update whose label holds ``name``."""
    box = next(box for box in at.selectbox if box.key == "ev_snap")
    return box.set_value(next(option for option in box.options if name in option)).run()


def _hours(at) -> list[float]:
    """The budget at completion of each update on Earned value, nan for an update without a baseline.

    Read on the first update: the page draws nothing for one without a baseline."""
    _show(at.switch_page("views/earned_value.py").run(), at.session_state["store"].labels[0])
    assert not at.exception, [error.value for error in at.exception]
    kept = [result for key, result in at.session_state["_memo"].items() if "evm_series" in str(key)]
    return kept[-1]["bac_hr"].tolist()


def _is_blank(at) -> bool:
    """Tell whether the page says that the update shown has no baseline."""
    return any("No baseline for this update" in said.value for said in [*at.info, *at.warning])


def _sidebar(at) -> list[str]:
    return [warning.value.replace("\\", "") for warning in at.sidebar.warning]


@pytest.fixture
def series(tmp_path, monkeypatch):
    """The four updates read, the Baseline window open with nothing chosen."""
    _series_and_export(tmp_path)
    return _read(_started(tmp_path, monkeypatch), 4)


@pytest.mark.parametrize(("first", "latest"), [(BL_FILE, 48.0), (BL_NONE, NONE), ("a.xer", 40.0)])
def test_the_earlier_updates_keep_the_baseline_they_name(series, first, latest):
    """a and b stay on 40 h and c undecided, whether d is measured on the export's 401, on nothing or on a.xer."""
    choice = next(option for option in widget_named(series, "bl_choice").options if first in option)
    at = _choose(series, bl_choice=choice)
    assert _hours(at) == pytest.approx([40.0, 40.0, NONE, latest], nan_ok=True)


def test_none_leaves_the_earlier_updates_the_baseline_their_file_holds(tmp_path, monkeypatch):
    """Two files that each hold their baseline: None is said of the latest, the first is still measured."""
    for name, data_date in zip(("a.xer", "b.xer"), DATES, strict=False):
        (tmp_path / name).write_text(two_projects(data_date=data_date))
    at = _choose(_read(_started(tmp_path, monkeypatch), 2), bl_choice=BL_NONE)
    at.switch_page("views/earned_value.py").run()
    first, latest = at.session_state["store"].labels
    assert [_is_blank(_show(at, first)), _is_blank(_show(at, latest))] == [False, True]


def test_a_baseline_decided_later_for_an_earlier_update_is_shown(series):
    """c is blank while undecided. Baseline 201 chosen for it, then d's own picked again: c is on 40 h, not on
    the blank kept from the first time."""
    at = _choose(series, bl_choice=BL_FILE)
    assert math.isnan(_hours(at)[2])
    _choose_for_the_undecided(at, "201")
    _show(_choose(at, bl_choice=BL_FILE).switch_page("views/earned_value.py").run(), "c.xer")
    assert at.metric and not [metric.label for metric in at.metric if "nan" in metric.value]


def test_the_sidebar_asks_a_choice_of_an_undecided_update_not_an_export(series):
    """a and b are measured on the export and d on the baseline picked. c, undecided, waits for a choice among the
    export's candidates: it is not one the export is asked for."""
    said = _sidebar(_choose(series, bl_choice=BL_FILE))
    assert any(text.startswith("1 update without a baseline: pick one in the Baseline window.") for text in said)
    assert not any(text.startswith("No baseline in") for text in said)


@pytest.mark.parametrize("choices", [{"bl_choice": BL_FILE}, {"bl_choice": BL_FILE, "bl_folder_file": ""}])
def test_a_separate_file_not_given_yet_keeps_done_waiting(tmp_path, monkeypatch, choices):
    """No export in the folder, or two and none picked: there is no file to read the baseline from."""
    _series_and_export(tmp_path)
    export = (tmp_path / "export.xml").read_bytes()
    (tmp_path / "export.xml").unlink()
    if "bl_folder_file" in choices:
        (tmp_path / "one.xml").write_bytes(export)
        (tmp_path / "two.xml").write_bytes(export)
    at = _read(_started(tmp_path, monkeypatch), 4)
    for name, value in choices.items():
        widget_named(at, name).set_value(value).run()
    assert at.button(key="files_done").disabled
    assert any("Upload or pick the baseline file" in caption.value for caption in at.caption)


def _start_of_three(tmp_path, monkeypatch):
    """Three updates without a baseline in the folder, the first two read and the first picked for the second."""
    from test_baseline_choice import _update

    for number, data_date in enumerate(DATES):
        (tmp_path / f"w{number}.xer").write_text(_update(data_date))
    at = _read(_started(tmp_path, monkeypatch), 2)
    return _choose(at, bl_choice=at.session_state["store"].labels[0])


def test_other_files_ask_again_and_offer_the_last_choice(tmp_path, monkeypatch):
    at = _start_of_three(tmp_path, monkeypatch)
    label = at.session_state["bl_choice"]
    at = _read(at, 3)
    assert _is_waiting(at)
    assert any(
        "For 09 Mar 2026 you chose update 2026-03-02" in caption.value.replace("\\", "") for caption in at.caption
    )
    at.button(key="bl_use_again").click()
    at.run()
    assert widget_named(at, "bl_choice").value == label
    assert not any(button.key == "bl_use_again" for button in at.button)
    assert _done(at).session_state["bl_choice"] == label


def test_a_choice_made_for_the_files_before_is_not_ticked_for_the_new_ones(tmp_path, monkeypatch):
    """The third file ticked, then a baseline chosen in the window still asking for the second update's."""
    from conftest import file_boxes, open_files

    at = _start_of_three(tmp_path, monkeypatch)
    second = at.session_state["store"].labels[1]
    open_files(at)
    file_boxes(at)[2].check()
    at.run()
    at.button(key="window_link").click()
    at.run()
    assert "09 Mar 2026" in widget_named(at, "bl_choice").label
    widget_named(at, "bl_choice").set_value(second).run()
    _done(at)
    assert "16 Mar 2026" in widget_named(at, "bl_choice").label
    assert _is_waiting(at)


def test_a_last_choice_no_longer_offered_is_not_proposed(tmp_path, monkeypatch):
    """The first update, picked as the baseline, is taken out of the series."""
    from conftest import file_boxes, open_files

    at = _start_of_three(tmp_path, monkeypatch)
    open_files(at)
    file_boxes(at)[0].uncheck()
    file_boxes(at)[2].check()
    at.run()
    _done(at)
    assert _is_waiting(at)
    assert not any(button.key == "bl_use_again" for button in at.button)


def _picked_from_the_export(tmp_path, monkeypatch, other_export: bytes):
    """Baseline 101 of export.xml chosen for the third update; then the export replaced and the fourth file read."""
    at = _read(_started(tmp_path, monkeypatch), 3)
    at = _choose(at, bl_choice=BL_FILE, bl_file_project="101")
    (tmp_path / "export.xml").write_bytes(other_export)
    return _read(at, 4)


def test_the_last_choice_names_the_baseline_read_in_the_export(tmp_path, monkeypatch):
    _series_and_export(tmp_path)
    at = _picked_from_the_export(tmp_path, monkeypatch, (tmp_path / "export.xml").read_bytes())
    assert any("you chose baseline 101 of export.xml" in caption.value.replace("\\", "") for caption in at.caption)
    at.button(key="bl_use_again").click().run()
    assert widget_named(at, "bl_file_project").value == "101"


def test_a_last_choice_whose_file_changed_is_not_proposed(tmp_path, monkeypatch):
    """The export under the same name holds another plan under the same id: not what was chosen."""
    _series_and_export(tmp_path)
    at = _picked_from_the_export(tmp_path, monkeypatch, _export_of_versions({"100": ("101", 99)}, ()))
    assert _is_waiting(at)
    assert not any(button.key == "bl_use_again" for button in at.button)


@pytest.mark.parametrize("choice", [BL_NONE, "a.xer"])
def test_an_export_that_cannot_be_read_is_said_whatever_is_picked(tmp_path, monkeypatch, choice):
    _series_and_export(tmp_path)
    export = tmp_path / "export.xml"
    export.write_bytes(export.read_bytes()[:-200])
    at = _read(_started(tmp_path, monkeypatch), 4)
    picked = next(option for option in widget_named(at, "bl_choice").options if choice in option)
    at = _choose(at, bl_choice=picked)
    assert any("Baselines export not read" in error.value for error in at.sidebar.error)


def test_a_separate_file_missing_does_not_keep_other_files_from_being_read(tmp_path, monkeypatch):
    """The choice is asked again for the new files: a draft that Done would drop does not block it."""
    from conftest import file_boxes

    at = _start_of_three(tmp_path, monkeypatch)
    open_baseline(at)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    at.button(key="window_link").click().run()
    file_boxes(at)[2].check()
    at.run()
    assert not at.button(key="files_done").disabled
    assert _is_waiting(_done(at))


def test_the_folder_is_listed_no_more_for_another_figure(series, monkeypatch):
    """What the figures are kept for is read once a run: Overview keeps some sixty of them."""
    from xerscope.app.baseline import baseline_file

    at = _choose(series, bl_choice=BL_NONE).switch_page("views/overview.py").run()
    listings, listed = [], baseline_file.folder_baseline_names
    monkeypatch.setattr(baseline_file, "folder_baseline_names", lambda *held: listings.append(1) or listed(*held))
    at.run()
    assert not at.exception and len(listings) <= 5
