"""The baseline chosen for an update stays its own, with its file, when the next update is read.

The maintainer's rule (2026-12-23): the weekly updates are a chain, each true until the next one, and the baseline
selected follows, its file included. The budgets are those of each file's single task, by hand: 40 h in the updates,
50 h in baseline X, 60 h in baseline Y.
"""

from __future__ import annotations

import io
import math
import zipfile

import pytest
from conftest import open_baseline, open_files
from pmxmlkit import activity, baseline, pmxml_bytes
from test_baseline_choice import DATES, _read, _started
from test_baseline_of_earlier_updates import _choose, _show
from test_file_baseline import _series_and_export
from xerkit import xer_text

from xerscope.analysis.schedule.baseline import KIND_EXACT, KIND_FALLBACK, KIND_NONE, KIND_PICKED
from xerscope.app.base.session import BL_EACH, BL_FILE, BL_NONE, BL_PLANNED
from xerscope.app.baseline.baseline_file import baseline_files_tag, baseline_items
from xerscope.app.baseline.kept_baselines import KEPT_BASELINES, kept_by_update, kept_in_use

pytestmark = pytest.mark.oracle("standard")


@pytest.fixture
def folder(tmp_path):
    """Three updates of 40 h that hold and name no baseline, and two baseline files in ``baselines/``."""
    (tmp_path / "baselines").mkdir()
    for number, data_date in enumerate(DATES):
        (tmp_path / f"w{number}.xer").write_text(_schedule(40, data_date, "Pump"))
    (tmp_path / "baselines" / "x.xer").write_text(_schedule(50, "2026-02-23 08:00", "Named in X only"))
    (tmp_path / "baselines" / "y.xer").write_text(_schedule(60, "2026-02-23 08:00", "Named in Y only"))
    return tmp_path


def _schedule(budget_hr: int, data_date: str, task_name: str, project: dict | None = None) -> str:
    tasks = [{"task_code": "A1", "task_name": task_name, "target_work_qty": str(budget_hr)}]
    return xer_text(tasks, data_date=data_date, project=project or {})


def _hours(at) -> list[float]:
    """The budget at completion of each update on Earned value, nan without a baseline: read on the latest."""
    _show(at.switch_page("views/earned_value.py").run(), at.session_state["store"].labels[-1])
    assert not at.exception, [error.value for error in at.exception]
    series = [result for key, result in at.session_state["_memo"].items() if "evm_series" in str(key)]
    return series[-1]["bac_hr"].tolist()


def _pick(at, name: str):
    return _choose(at, bl_choice=BL_FILE, bl_folder_file=name)


def test_each_update_keeps_the_baseline_chosen_when_it_was_the_latest(folder, monkeypatch):
    """w1 on X, then w2 on Y: 50 and 60 h. w0 was never the latest: none is known for it."""
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    assert _hours(at)[1:] == [50, 60]
    assert math.isnan(_hours(at)[0])
    _show(at, "w1.xer")
    used = at.button(key="context_banner").help.replace("\\", "")
    assert "BL baselines/x.xer (" in at.button(key="context_banner").label.replace("\\", "")
    assert "picked when this update was the latest" in used


def test_the_latest_update_never_takes_the_kept_one(folder, monkeypatch):
    """Back to two files, w1 is the latest again: it is asked its baseline, and takes the one picked now."""
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    at = open_files(at) or at
    next(box for box in at.checkbox if "w2.xer" in (box.label or "")).uncheck().run()
    at.button(key="files_done").click().run()
    at = _pick(at, "baselines/y.xer")
    assert _hours(at)[1] == 60


def _x_kept_for_w1(folder, monkeypatch):
    """Three updates, w1 read on X and w2 on Y."""
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    return _pick(_read(at, 3), "baselines/y.xer")


def _kept_files(at) -> set[str]:
    return {kept.file_name for kept in at.session_state[KEPT_BASELINES].values()}


def _tick_w1(at, is_ticked: bool):
    at = open_files(at) or at
    next(box for box in at.checkbox if "w1.xer" in (box.label or "")).set_value(is_ticked).run()
    return at.button(key="files_done").click().run()


def test_an_update_unticked_takes_its_kept_baseline_out_of_the_session(folder, monkeypatch):
    """w1 unticked: X and its contents leave the session. Ticked again, w1 has no baseline."""
    at = _x_kept_for_w1(folder, monkeypatch)
    assert _kept_files(at) == {"baselines/x.xer", "baselines/y.xer"}
    at = _tick_w1(at, False)
    assert _kept_files(at) == {"baselines/y.xer"}
    at = _pick(_tick_w1(at, True), "baselines/y.xer")
    hours = _hours(at)
    assert math.isnan(hours[1]) and hours[2] == 60


def test_no_file_chosen_leaves_no_kept_baseline(folder, monkeypatch):
    at = _x_kept_for_w1(folder, monkeypatch)
    at.session_state["files_source"] = None
    at.run()
    assert _kept_files(at) == set()


def test_a_folder_out_of_reach_for_a_moment_loses_no_kept_baseline(folder, monkeypatch):
    """The share drops, then answers again: the reader removed nothing, w1 is still read on X."""
    at = _x_kept_for_w1(folder, monkeypatch)
    away = folder.rename(folder.with_name("away"))
    at.run()
    assert not at.exception and at.session_state["store"] is None
    away.rename(folder)
    assert _hours(at.run())[1:] == [50, 60]


def test_the_series_read_again_in_a_thread_loses_no_kept_baseline(folder, monkeypatch):
    """w1 corrected, 44 h: no series is held while the thread reads, which takes no update out of it."""
    at = _x_kept_for_w1(folder, monkeypatch)
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD")
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    (folder / "w1.xer").write_text(_schedule(44, DATES[1], "Pump"))
    at.run()
    assert at.session_state["store"] is None
    at.session_state["_load_job"].thread.join(timeout=60)
    monkeypatch.setenv("XERSCOPE_SYNC_LOAD", "1")
    assert _hours(at.run())[1:] == [50, 60]


@pytest.mark.parametrize("choice", [BL_NONE, BL_PLANNED])
def test_a_choice_that_is_no_picked_baseline_is_not_kept(folder, monkeypatch, choice):
    at = _choose(_read(_started(folder, monkeypatch), 2), bl_choice=choice)
    at = _pick(_read(at, 3), "baselines/y.xer")
    hours = _hours(at)
    assert hours[2] == 60 and math.isnan(hours[1])


def test_an_update_exported_again_keeps_its_baseline(folder, monkeypatch):
    """One update per status date: w1 corrected, 44 h, is still the update of 9 March, read on X."""
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    (folder / "w1.xer").write_text(_schedule(44, DATES[1], "Pump"))
    assert _hours(at.run())[1:] == [50, 60]


def test_another_project_of_the_same_date_does_not_inherit(folder, monkeypatch):
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    (folder / "w1.xer").write_text(_schedule(40, DATES[1], "Pump", {"proj_short_name": "OTHER"}))
    hours = _hours(at.run())
    assert math.isnan(hours[1]) and hours[2] == 60


def test_the_kept_baseline_follows_the_earned_value_basis(folder, monkeypatch):
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    at = _choose(at, ev_basis="budgeted_current")
    assert _hours(at)[1:] == [50, 60]
    (kept,) = kept_in_use(at.session_state)
    assert kept.baseline.ev_basis == "budgeted_planned"  # rebuilt when read, the one kept is not replaced


def test_in_the_per_file_mode_a_kept_baseline_comes_after_the_one_the_file_names(tmp_path, monkeypatch):
    """The export holds what a, b and d name; c is undecided. a (40 h in the export) and c were the latest in turn and
    read on X, 50 h: per file, a goes back to its own 40 h, c, which has none, keeps X."""
    _series_and_export(tmp_path)
    (tmp_path / "baselines").mkdir()
    (tmp_path / "baselines" / "x.xer").write_text(_schedule(50, "2026-02-23 08:00", "Named in X only"))
    at = _pick(_read(_started(tmp_path, monkeypatch), 1), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/x.xer")
    at = _choose(_read(at, 4), bl_choice=BL_EACH, bl_folder_file="export.xml")
    hours = _hours(at)
    assert hours[0] == 40 and hours[2] == 50


def test_the_files_kept_are_anonymised_with_the_others(folder, monkeypatch):
    """X is no longer the file in use, yet w1 is read on it: its names are hidden, and a download made before asks
    to be built again."""
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    session = at.session_state
    assert [name for name, _ in baseline_items(session)] == ["baselines/y.xer", "baselines/x.xer"]
    assert [name for name, _ in baseline_files_tag(session)] == ["baselines/y.xer", "baselines/x.xer"]


def test_the_same_file_picked_again_is_listed_once(folder, monkeypatch):
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/x.xer")
    assert [name for name, _ in baseline_items(at.session_state)] == ["baselines/x.xer"]
    assert _hours(at)[1:] == [50, 50]


def test_a_loaded_update_kept_as_the_baseline_adds_no_file(folder, monkeypatch):
    """w0 picked for w1: it is read already."""
    at = _read(_started(folder, monkeypatch), 2)
    at = _choose(at, bl_choice=at.session_state["store"].labels[0])
    at = _pick(_read(at, 3), "baselines/y.xer")
    assert _hours(at)[1:] == [40, 60]
    assert [name for name, _ in baseline_items(at.session_state)] == ["baselines/y.xer"]


def _export(number: str, budget_hr: int, tasks: int = 1) -> bytes:
    """A P6 XML export holding baseline ``number``: ``budget_hr`` on A1, and no hour on the other ``tasks``."""
    dates = ("2026-03-02T08:00:00", "2026-03-13T17:00:00")
    others = [activity(f"Z{index}", f"{number}9{index}", *dates, 0) for index in range(tasks - 1)]
    held = baseline(number, f"Plan {number}", [activity("A1", f"{number}1", *dates, budget_hr), *others])
    return pmxml_bytes([held], current_baseline=number)


NEXT_EXPORTS = {
    "same baseline, revised": _export("370", 55),
    "another baseline, longer file": _export("380", 70, tasks=40),
    "another baseline, shorter file": _export("380", 7),
    "deleted": None,
}


def _next_export(folder, contents: bytes | None) -> None:
    if contents is None:
        (folder / "export.xml").unlink()
    else:
        (folder / "export.xml").write_bytes(contents)


@pytest.mark.parametrize("contents", NEXT_EXPORTS.values(), ids=NEXT_EXPORTS)
def test_the_export_of_next_week_under_the_same_name_changes_no_closed_week(folder, monkeypatch, contents):
    """w1 read on baseline 370, 50 h, of export.xml, which is then exported again or deleted: still 50 h, and the
    anonymised extract is built from the plan kept."""
    (folder / "export.xml").write_bytes(_export("370", 50, tasks=12))
    at = _pick(_read(_started(folder, monkeypatch), 2), "export.xml")
    _next_export(folder, contents)
    at = _pick(_read(at, 3), "baselines/y.xer")
    assert _hours(at)[1:] == [50, 60]
    at.switch_page("views/export.py").run()
    next(button for button in at.button if "Build anonymized extract" in button.label).click().run()
    assert not at.exception, [error.value for error in at.exception]
    with zipfile.ZipFile(io.BytesIO(at.session_state["anon_extract"][2].data)) as extract:
        names = extract.namelist()
        text = b"".join(extract.read(name) for name in names)
    assert len(names) == len(set(names)) == 5  # three updates, Y, and baseline 370 alone
    assert b"Plan 370" not in text


def test_a_baseline_found_in_the_export_stays_with_its_update(tmp_path, monkeypatch):
    """w0 and w1 name 370, held by the export, 50 h; w2 is given Y, 60 h."""
    (tmp_path / "baselines").mkdir()
    for number, data_date in enumerate(DATES):
        (tmp_path / f"w{number}.xer").write_text(_schedule(40, data_date, "Pump", {"sum_base_proj_id": "370"}))
    (tmp_path / "baselines" / "y.xer").write_text(_schedule(60, "2026-02-23 08:00", "Named in Y only"))
    (tmp_path / "export.xml").write_bytes(_export("370", 50))
    at = _choose(_read(_started(tmp_path, monkeypatch), 2), bl_choice=BL_EACH, bl_folder_file="export.xml")
    assert _hours(at) == [50, 50]
    at = _pick(_read(at, 3), "baselines/y.xer")
    assert _hours(at) == [50, 50, 60]


def test_the_window_compares_the_baseline_used_for_the_update_before(folder, monkeypatch):
    """w2 is asked its baseline: X, used for w1, is at hand though Y is the file picked."""
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    at = _pick(_read(at, 3), "baselines/y.xer")
    assert [snapshot.source for snapshot, _ in kept_by_update(at.session_state)] == ["w1.xer"]
    open_baseline(at)
    assert not at.exception, [error.value for error in at.exception]
    next(toggle for toggle in at.toggle if "bl_compare" in (toggle.key or "")).set_value(True).run()
    compared = next(frame.value for frame in at.dataframe if "baseline" in frame.value.columns)
    assert any("used for" in name for name in compared["baseline"])


def _window_rows(at) -> list[list]:
    """(measured_against, found) of the window's per-file table, and check it against what the pages read."""
    from xerscope.analysis.schedule.baseline import KIND_TEXT

    used = next(
        table.value
        for table in at.switch_page("views/debug.py").run().dataframe
        if "last_update" in table.value.columns
    )
    open_baseline(at)
    assert not at.exception, [error.value for error in at.exception]
    shown = next(table.value for table in at.dataframe if "measured_against" in table.value.columns)
    for row, kind, source in zip(shown.itertuples(), used["kind"], used["source"], strict=True):
        if kind == KIND_NONE:
            assert row.found_by == "not found" and row.measured_against.startswith("none")
        else:
            assert (row.found_by, row.measured_against) == (KIND_TEXT[kind], source)
    return used["kind"].tolist()


def _three_updates(folder, names: str = ""):
    """Three weekly updates of 40 h without their baseline, and x.xer, 50 h, in ``baselines/``."""
    (folder / "baselines").mkdir()
    for number, data_date in enumerate(DATES):
        (folder / f"w{number}.xer").write_text(_schedule(40, data_date, "Pump", {"sum_base_proj_id": names}))
    (folder / "baselines" / "x.xer").write_text(_schedule(50, "2026-02-23 08:00", "Named in X only"))


@pytest.mark.parametrize("fallback", ["separate file", "loaded update"])
def test_the_table_in_force_gives_a_fallback_to_the_latest_update_alone(tmp_path, monkeypatch, fallback):
    """ADR-0039: a separate file or a loaded update, also as the fallback, serves the latest update."""
    _three_updates(tmp_path, names="370")
    (tmp_path / "export.xml").write_bytes(_export("380", 70))  # not the one named: nothing is found
    at = _read(_started(tmp_path, monkeypatch), 3)
    choices = {"bl_fallback": BL_FILE, "bl_folder_file": "baselines/x.xer"}
    if fallback == "loaded update":
        choices = {"bl_fallback": at.session_state["store"].labels[0]}
    at = _choose(at, bl_choice=BL_EACH, bl_folder_file="export.xml")
    at = _choose(at, **choices)
    assert _window_rows(at) == [KIND_NONE, KIND_NONE, KIND_FALLBACK]


def test_the_table_in_force_shows_the_baseline_kept_for_a_closed_week(tmp_path, monkeypatch):
    _three_updates(tmp_path, names="370")
    (tmp_path / "export.xml").write_bytes(_export("380", 70))
    at = _choose(_read(_started(tmp_path, monkeypatch), 2), bl_choice=BL_FILE, bl_folder_file="baselines/x.xer")
    at = _choose(_read(at, 3), bl_choice=BL_EACH, bl_folder_file="export.xml")
    assert _window_rows(at)[1] == KIND_PICKED


def test_the_table_in_force_keeps_what_an_export_written_again_no_longer_holds(tmp_path, monkeypatch):
    """w0 and w1 were measured against the baseline they name, then the export is replaced by one without it."""
    _three_updates(tmp_path, names="370")
    (tmp_path / "export.xml").write_bytes(_export("370", 50))
    at = _read(_started(tmp_path, monkeypatch), 3)
    at = _choose(at, bl_choice=BL_EACH, bl_folder_file="export.xml")
    (tmp_path / "export.xml").write_bytes(_export("380", 70))
    assert _window_rows(at.run()) == [KIND_EXACT, KIND_EXACT, KIND_NONE]


def test_the_table_in_force_says_that_a_chosen_baseline_cannot_be_read(tmp_path, monkeypatch):
    """c.xer is undecided between 201 and 401; 201 holds no activity."""
    _series_and_export(tmp_path, empty=("201",))
    at = _read(_started(tmp_path, monkeypatch), 4)
    at = _choose(at, bl_choice=BL_EACH, bl_folder_file="export.xml")
    at = _choose(at, **{"bl_undecided:c.xer": "201"})
    assert _window_rows(at)[2] == KIND_NONE
    reason = next(table.value for table in at.dataframe if "measured_against" in table.value.columns)
    assert reason["measured_against"].tolist()[2] == "none (baseline 201 of the export cannot be read)"


def _picked_and_found(folder, monkeypatch):
    """w0 to w2 name 370, which the export holds with 55 h. w1 is read on X, 50 h, then w2 on Y, 60 h."""
    (folder / "baselines").mkdir(exist_ok=True)
    for number, data_date in enumerate(DATES):
        (folder / f"w{number}.xer").write_text(_schedule(40, data_date, "Pump", {"sum_base_proj_id": "370"}))
    (folder / "baselines" / "x.xer").write_text(_schedule(50, "2026-02-23 08:00", "Named in X only"))
    (folder / "baselines" / "y.xer").write_text(_schedule(60, "2026-02-23 08:00", "Named in Y only"))
    (folder / "export.xml").write_bytes(_export("370", 55))
    at = _pick(_read(_started(folder, monkeypatch), 2), "baselines/x.xer")
    return _pick(_read(at, 3), "baselines/y.xer")


def _per_file(at):
    return _choose(at, bl_choice=BL_EACH, bl_folder_file="export.xml")


def _same_hours(at, expected: list[float]) -> None:
    assert _hours(at) == pytest.approx(expected, nan_ok=True)


def test_a_baseline_picked_for_a_closed_week_comes_back_after_the_per_file_mode(tmp_path, monkeypatch):
    """User guide: the earlier updates keep the one picked for them when they were the latest, with its file. In
    the per-file mode the one a file names comes first (ADR-0039); w0, never picked, keeps the one found."""
    at = _picked_and_found(tmp_path, monkeypatch)
    _same_hours(at, [math.nan, 50, 60])
    at = _per_file(at)
    _same_hours(at, [55, 55, 55])
    at = _pick(at, "baselines/y.xer")
    _same_hours(at, [55, 50, 60])
    _same_hours(_per_file(at), [55, 55, 55])  # the same mode gives the same hours


def test_the_one_found_stays_too_when_the_export_is_written_again(tmp_path, monkeypatch):
    """ADR-0039: an export of the next week written under the same name changes no closed week."""
    at = _per_file(_picked_and_found(tmp_path, monkeypatch))
    _same_hours(at, [55, 55, 55])
    (tmp_path / "export.xml").write_bytes(_export("370", 70))
    assert _hours(at.run())[:2] == [55, 55]


def test_an_update_unticked_takes_the_picked_and_the_found_one_out(tmp_path, monkeypatch):
    at = _pick(_per_file(_picked_and_found(tmp_path, monkeypatch)), "baselines/y.xer")
    at = _pick(_tick_w1(_tick_w1(at, False), True), "baselines/y.xer")
    hours = _hours(at)
    assert math.isnan(hours[1]) and hours[2] == 60


def test_both_kept_files_are_anonymised(tmp_path, monkeypatch):
    """ADR-0039: what anonymizes a download reads the baselines kept too."""
    at = _pick(_per_file(_picked_and_found(tmp_path, monkeypatch)), "baselines/y.xer")
    names = {name for name, _ in baseline_items(at.session_state)}
    assert names == {"baselines/x.xer", "baselines/y.xer", "export.xml"}
    at.switch_page("views/export.py").run()
    next(button for button in at.button if "Build anonymized extract" in button.label).click().run()
    assert not at.exception, [error.value for error in at.exception]
    with zipfile.ZipFile(io.BytesIO(at.session_state["anon_extract"][2].data)) as extract:
        listed = extract.namelist()
        text = b"".join(extract.read(name) for name in listed)
    assert len(set(listed)) == 6  # three updates, X, Y and the baseline of the export
    for secret in (b"Named in X only", b"Named in Y only", b"Plan 370"):
        assert secret not in text


def test_two_baselines_kept_from_one_export_are_both_anonymised(folder, monkeypatch):
    """w0 names 370 and w1 names 380, both of export.xml; X is then picked, the export no longer in use: each
    baseline kept from it brings its own tables, and their names."""
    for number, named in enumerate(("370", "380", "380")):
        (folder / f"w{number}.xer").write_text(_schedule(40, DATES[number], "Pump", {"sum_base_proj_id": named}))
    dates = ("2026-03-02T08:00:00", "2026-03-13T17:00:00")
    held = [baseline(n, f"Plan {n}", [activity("A1", f"{n}1", *dates, 50)]) for n in ("370", "380")]
    (folder / "export.xml").write_bytes(pmxml_bytes(held, current_baseline="370"))
    at = _choose(_read(_started(folder, monkeypatch), 3), bl_choice=BL_EACH, bl_folder_file="export.xml")
    at = _pick(at, "baselines/x.xer")
    items = baseline_items(at.session_state)
    assert [name for name, _ in items].count("export.xml") == 2
