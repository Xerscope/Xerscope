"""Which baseline each page reads (docs/architecture.md, the context banner).

Each update is read against its own baseline: what a file says is true at its status date. Health, Audit
and the Gantt read the P6 Project Baseline assigned in the update's file when it holds one, whatever the
window picked: P6 Check Schedule and the DCMA 14-Point Assessment define their items on it. A baseline
picked in the window applies to the latest update alone, never to the updates before it.

The series: two updates, each holding its own baseline copy, A1 of 40 h on calendar C8 (Monday to Friday,
8 h). a.xer, status date 2026-03-02 08:00, baseline A1 03-02 08:00 to 03-06 17:00; b.xer, status date
2026-03-09 08:00, baseline A1 03-02 08:00 to 03-20 17:00. Hand values at b's status date: against a's
baseline the task is past its finish, PV = 40 h, 100 %; against b's, 5 of 15 working days elapsed,
PV = 40 × 5 / 15 = 13.3 h, 33.3 %.
"""

import os
from pathlib import Path

import pytest
from conftest import baseline_box, file_boxes, notices, open_files, read_folder
from file_projects import two_projects
from streamlit.testing.v1 import AppTest
from test_file_baseline import _series_and_export
from xerkit import done, xer_text

import xerscope
from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import earned_schedule, ev_point
from xerscope.app.base import ui
from xerscope.app.base.session import BL_EACH
from xerscope.store import SnapshotStore
from xerscope.xer import load_snapshot

pytestmark = pytest.mark.oracle("standard")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
CHECK_PAGES = ("views/health.py", "views/audit.py", "views/gantt.py")
PERCENT_SCHEDULED = "Percent scheduled"
START = "2026-03-02 08:00"


def _update_with_baseline(data_date: str, baseline_finish: str, baseline_code: str, codes=("A1",)) -> str:
    """One file: project 1 (UPD, A1 of 40 h) names project 2, its baseline copy: A1 of 40 h to ``baseline_finish``."""
    analysed = {"proj_short_name": "UPD", "sum_base_proj_id": "2", "orig_proj_id": "", "last_baseline_update_date": ""}
    copy = {
        "proj_id": "2",
        "proj_short_name": baseline_code,
        "last_recalc_date": START,
        "plan_start_date": START,
        "clndr_id": "C8",
        "orig_proj_id": "1",
    }
    tasks = [{"task_code": code, "target_work_qty": "40"} for code in codes]
    tasks += [
        {
            "task_code": code,
            "task_id": str(101 + i),
            "proj_id": "2",
            "target_work_qty": "40",
            "early_end_date": baseline_finish,
        }
        for i, code in enumerate(codes)
    ]
    lines = xer_text(tasks, project=analysed, data_date=data_date).splitlines()
    fields = lines[lines.index("%T\tPROJECT") + 1].split("\t")[1:]
    lines.insert(lines.index("%T\tPROJECT") + 3, "%R\t" + "\t".join(copy.get(field, "") for field in fields))
    return "\n".join(lines) + "\n"


def _app(folder, monkeypatch) -> AppTest:
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


@pytest.fixture
def two_baselines(tmp_path, monkeypatch) -> AppTest:
    (tmp_path / "a.xer").write_text(_update_with_baseline("2026-03-02 08:00", "2026-03-06 17:00", "BL1"))
    (tmp_path / "b.xer").write_text(_update_with_baseline("2026-03-09 08:00", "2026-03-20 17:00", "BL2"))
    return _app(tmp_path, monkeypatch)


def _on_second_update(at: AppTest, page: str) -> AppTest:
    at = at.switch_page(page).run()
    picker = next(box for box in at.selectbox if box.key.endswith("_snap"))
    picker.select(next(option for option in picker.options if option.startswith("2026-03-09")))
    at.run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _banner_label(at: AppTest) -> str:
    return at.button(key="context_banner").label.replace("\\", "")


def _baseline_used(at: AppTest) -> str:
    lines = at.button(key="context_banner").help.replace("\\", "").split("  \n")
    return next(line for line in lines if line.startswith("Baseline used for 2026-03-09: ")).split(": ", 1)[1]


def _metric(at: AppTest, label: str) -> str:
    return next(metric for metric in at.metric if metric.label == label).value


def _pv_pct_against(folder, update_name: str, baseline_name: str) -> str:
    """Percent scheduled of update ``update_name`` against the baseline copy held by ``baseline_name``."""
    update = load_snapshot(folder / update_name)
    baseline = Baseline.from_snapshot(load_snapshot(folder / baseline_name, project_id="2"))
    return f"{ev_point(update, baseline).as_row()['pv_pct']:.1f} %"


@pytest.mark.parametrize("page", CHECK_PAGES)
def test_health_audit_and_gantt_read_the_baseline_assigned_in_the_update_whatever_is_picked(
    two_baselines, tmp_path, page
):
    at = two_baselines
    first_update = next(option for option in baseline_box(at).options if option.startswith("2026-03-02"))
    baseline_box(at).select(first_update)
    at = _on_second_update(at, page)
    assert " · BL in file (assigned in this update) · " in _banner_label(at)
    assert _baseline_used(at).startswith("P6 Project Baseline in the file (BL2, ")


def test_earned_value_reads_each_update_on_its_own_baseline(two_baselines, tmp_path):
    """b on its own baseline: a third scheduled (100 % on a's, the baseline of the first update). The updates'
    table holds a on BL1 and b on BL2: 0 and 13.3 h planned."""
    at = two_baselines
    assert baseline_box(at).value == BL_EACH
    at = _on_second_update(at, "views/earned_value.py")
    assert " · BL in file (assigned in this update) · " in _banner_label(at)
    assert _baseline_used(at).startswith("P6 Project Baseline in the file (BL2, ")
    assert _pv_pct_against(tmp_path, "b.xer", "a.xer") == "100.0 %"
    assert _metric(at, PERCENT_SCHEDULED) == _pv_pct_against(tmp_path, "b.xer", "b.xer") == "33.3 %"
    updates = next(frame for frame in at.dataframe if {"data_date", "pv_hr"} <= set(frame.value.columns)).value
    assert updates["pv_hr"].tolist() == pytest.approx([0, 40 * 5 / 15])


def test_the_overview_plans_the_latest_update_on_its_own_baseline(two_baselines, tmp_path):
    # against the first update's baseline the task would be past its finish: 100 % planned
    at = two_baselines.switch_page("views/overview.py").run()
    assert not at.exception, [error.value for error in at.exception]
    percent = next(metric for metric in at.metric if metric.label == "Percent complete")
    planned = _pv_pct_against(tmp_path, "b.xer", "b.xer")
    assert percent.delta == f"{planned} planned" == "33.3 % planned"


def test_a_picked_baseline_applies_to_the_latest_update_alone(tmp_path, monkeypatch):
    """Neither file holds its baseline; the first update is picked for the latest. The first one is not
    measured: the page says why, and the latest's table leaves its row blank."""
    for name, data_date in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        tasks = [{"task_code": "A1", "target_work_qty": "40"}]
        (tmp_path / name).write_text(xer_text(tasks, data_date=data_date))
    at = _app(tmp_path, monkeypatch)
    baseline_box(at).select(at.session_state["store"].labels[0])
    at = _on_second_update(at, "views/earned_value.py")
    assert " · BL update 2026-03-02 (the window's choice) · " in _banner_label(at)
    updates = next(frame for frame in at.dataframe if {"data_date", "pv_hr"} <= set(frame.value.columns)).value
    assert updates["pv_hr"].isna().tolist() == [True, False]
    assert any("Left blank, without a baseline at hand: 1 update." in caption.value for caption in at.caption)
    picker = at.selectbox(key="ev_snap")
    picker.select(next(option for option in picker.options if option.startswith("2026-03-02"))).run()
    assert not at.exception, [error.value for error in at.exception]
    assert not at.metric
    assert any("applies to the latest update only" in said for said in notices(at.main, "info"))


@pytest.mark.parametrize(
    ("held", "said"),
    [
        ({"pointer": "", "with_baseline": False}, "names no baseline in P6"),
        ({"pointer": "370", "with_baseline": False}, "own baseline is missing: add the P6 XML export"),
        ({"pointer": "1", "with_baseline": False}, "the pointer names the analysed project itself"),
        ({"original": "9", "baseline_code": "![x](y)"}, "project ![x](y) was copied from a project not in the file"),
    ],
    ids=["names none", "not in the file", "names itself", "a copy of another project"],
)
def test_an_earlier_update_without_a_baseline_says_which_reason_is_its_own(tmp_path, monkeypatch, held, said):
    """The P6 XML export is asked for only when the baseline named is in no file: it does not mend a pointer to the
    project itself, nor a copy of another project (the notes of ``xer.model.file_baseline``)."""
    (tmp_path / "a.xer").write_text(two_projects(**held))
    (tmp_path / "b.xer").write_text(two_projects(pointer="", with_baseline=False, data_date="2026-03-09 08:00"))
    at = _app(tmp_path, monkeypatch)
    baseline_box(at).select(at.session_state["store"].labels[0])
    at = at.run().switch_page("views/earned_value.py").run()
    picker = at.selectbox(key="ev_snap")
    picker.select(next(option for option in picker.options if option.startswith("2026-03-02"))).run()
    assert not at.exception, [error.value for error in at.exception]
    (message,) = [text for text in notices(at.main, "info") if "applies to the latest update only" in text]
    assert said in message
    assert ("P6 XML export" in message) == (held.get("pointer") == "370")
    assert not any("![" in element.value for element in at.main.markdown)


def test_a_probable_baseline_warns_on_its_own_update_only(tmp_path, monkeypatch):
    """a's baseline is probable (held by the versions around its project); d's own is exact."""
    _series_and_export(tmp_path)
    at = _app(tmp_path, monkeypatch)
    baseline_box(at, "bl_choice").select(BL_EACH)
    baseline_box(at, "bl_folder_file").select("export.xml")
    at = at.run().switch_page("views/earned_value.py").run()

    def is_warned(stamp: str) -> bool:
        picker = next(box for box in at.selectbox if box.key == "ev_snap")
        picker.select(next(option for option in picker.options if option.startswith(stamp)))
        at.run()
        assert not at.exception, [error.value for error in at.exception]
        return any("probable" in said for said in notices(at.main, "warning"))

    first = min(at.session_state["store"].labels)[:10]
    assert is_warned(first) and not is_warned("2026-03-23")


def test_on_the_demo_the_earned_value_page_reads_the_baseline_picked(sample_dir, monkeypatch):
    """The first update is picked for the latest of the demo: the page's cumulative figures are
    ``ev_point`` and ``earned_schedule`` of the update shown against ``Baseline.from_snapshot(store[0])``."""
    store = SnapshotStore.from_folder(sample_dir)
    origin = Baseline.from_snapshot(store[0])
    point, schedule = ev_point(store.latest, origin).as_row(), earned_schedule(store.latest, origin)
    at = _app(sample_dir, monkeypatch).switch_page("views/earned_value.py").run()
    assert not at.exception, [error.value for error in at.exception]
    assert _metric(at, "Percent complete") == f"{point['ev_pct']:.1f} %"
    assert _metric(at, PERCENT_SCHEDULED) == f"{point['pv_pct']:.1f} %"
    assert _metric(at, "Plan reached") == ui.fmt_date(schedule.es_date)
    updates = next(frame for frame in at.dataframe if {"data_date", "pv_hr"} <= set(frame.value.columns)).value
    assert len(updates) == len(store)


@pytest.mark.oracle("property")
def test_health_says_what_gives_the_update_shown_a_baseline(tmp_path, monkeypatch):
    """ADR-0039: the baseline picked in the window serves the latest update alone. So the latest is told to
    choose one, an earlier update whose file names none to add the export, and a measured one nothing."""
    for name, data_date in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        tasks = [{"task_code": "A1", "target_work_qty": "40"}]
        (tmp_path / name).write_text(xer_text(tasks, data_date=data_date))
    at = _app(tmp_path, monkeypatch)
    first = at.session_state["store"].labels[0]
    baseline_box(at).select("None")
    at = at.run().switch_page("views/health.py").run()

    def said() -> list[str]:
        assert not at.exception, [error.value for error in at.exception]
        return [text for text in notices(at.main, "info") if "checks against the baseline" in text]

    (latest,) = said()
    assert "Choose a baseline from the sidebar's Baseline line" in latest
    baseline_box(at).select(first)
    at.run()
    assert not said()
    at.selectbox(key="health_snap").select(first).run()
    (earlier,) = said()
    assert "put the P6 XML export next to the files" in earlier and "Choose a baseline" not in earlier


@pytest.mark.oracle("property")
def test_no_page_sends_the_reader_to_a_picker_in_the_sidebar():
    sources = Path(xerscope.__file__).parent / "app"
    assert not [path.name for path in sources.rglob("*.py") if "Pick one in the sidebar" in path.read_text("utf-8")]


PARTIAL = "of tasks are in the baseline"
REASSURED = "No figure crossed a threshold in this update."


def _latest_on(tmp_path, monkeypatch, planned: int, baselined: int, baseline_date: str = START) -> AppTest:
    """Two updates of ``planned`` tasks, the first ``baselined`` of them in the baseline the server names."""
    folder = tmp_path / "updates"
    folder.mkdir()
    tasks = [{"task_code": f"A{i}", "target_work_qty": "40"} for i in range(planned)]
    for name, data_date in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        (folder / name).write_text(xer_text(tasks, data_date=data_date))
    held = tasks[:baselined] or [{"task_code": "OTHER", "target_work_qty": "40"}]
    (tmp_path / "baseline.xer").write_text(xer_text(held, data_date=baseline_date))
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "baseline.xer"))
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def _said_on(at: AppTest, page: str) -> str:
    at = at.switch_page(page).run()
    assert not at.exception, [error.value for error in at.exception]
    return " ".join([*notices(at.main), *(element.value.replace("\\", "") for element in at.main.markdown)])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("planned", "baselined", "share"),
    [(4, 1, "25 %"), (4, 0, "0 %"), (9, 8, "89 %"), (10, 9, None)],
    ids=["1 of 4", "none", "8 of 9", "9 of 10"],
)
def test_overview_and_gantt_say_that_the_baseline_finds_part_of_the_tasks(
    tmp_path, monkeypatch, planned, baselined, share
):
    """docs/architecture.md: said below 90 % of the update's activities, on every page that shows the SPI."""
    at = _latest_on(tmp_path, monkeypatch, planned, baselined)
    overview = _said_on(at, "views/overview.py")
    assert (f"Only {share} {PARTIAL}: the SPI is partial" in overview) == bool(share)
    reassurances = [caption.value for caption in at.caption if caption.value == REASSURED]
    assert not (share and reassurances)
    gantt = _said_on(at, "views/gantt.py")
    assert (f"Only {share} {PARTIAL}" in gantt) == bool(share)
    assert (PARTIAL in gantt) == bool(share)


@pytest.mark.oracle("property")
def test_gantt_says_that_the_baseline_is_dated_after_the_update(tmp_path, monkeypatch):
    at = _latest_on(tmp_path, monkeypatch, 4, 4, baseline_date="2026-04-06 08:00")
    assert "Baseline dated after this update" in _said_on(at, "views/gantt.py")


@pytest.mark.oracle("property")
def test_overview_still_says_nothing_crossed_a_threshold_without_a_baseline(tmp_path, monkeypatch):
    (tmp_path / "a.xer").write_text(xer_text([{"task_code": "A1"}]))
    at = _app(tmp_path, monkeypatch)
    baseline_box(at).select("None")
    at = at.run().switch_page("views/overview.py").run()
    assert REASSURED in [caption.value for caption in at.caption]


@pytest.mark.oracle("property")
def test_overview_says_the_spi_is_not_measured_when_the_baseline_gives_none(tmp_path, monkeypatch):
    """No labor hours anywhere, so no planned value and no SPI: the heading "To look at" still says one thing.
    The one task is planned after both updates, so no commitment and no PPC either."""
    later = {"task_code": "A1", "early_start_date": "2027-03-01 08:00", "early_end_date": "2027-03-12 17:00"}
    folder = tmp_path / "updates"
    folder.mkdir()
    for name, data_date in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        (folder / name).write_text(xer_text([later], data_date=data_date))
    (tmp_path / "baseline.xer").write_text(xer_text([later]))
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "baseline.xer"))
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run()).switch_page("views/overview.py").run()
    assert not at.exception
    said = [caption.value for caption in at.caption]
    assert "The SPI is not measured on this baseline; no other figure crossed a threshold in this update." in said
    assert REASSURED not in said


@pytest.mark.oracle("property")
def test_gantt_says_which_figures_a_partial_baseline_concerns(tmp_path, monkeypatch):
    """The update holds its own baseline, so BEI and CPLI are read on it; the SPI follows the one picked, which
    finds 1 of the 4 tasks."""
    folder = tmp_path / "updates"
    folder.mkdir()
    update = _update_with_baseline("2026-03-02 08:00", "2026-03-06 17:00", "BL1", codes=("A1", "A2", "A3", "A4"))
    (folder / "a.xer").write_text(update)
    (tmp_path / "baseline.xer").write_text(xer_text([{"task_code": "A1", "target_work_qty": "40"}]))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "baseline.xer"))
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    gantt = _said_on(at, "views/gantt.py")
    assert f"Only 25 % {PARTIAL}: late tasks, BEI and EV are partial. Concerns the SPI." in gantt
    assert "Concerns BEI and CPLI" not in gantt


@pytest.mark.oracle("property")
def test_overview_does_not_reassure_when_the_baseline_gives_no_spi(tmp_path, monkeypatch):
    """No task of the baseline has labor units: every task is found in it, and no SPI can be measured. The task
    is complete in both updates, so that nothing else is to look at."""
    for name, data_date in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        (tmp_path / name).write_text(xer_text([done("A1")], data_date=data_date))
    at = _app(tmp_path, monkeypatch)
    baseline_box(at).select(at.session_state["store"].labels[0])
    at = at.run().switch_page("views/overview.py").run()
    assert not at.exception, [error.value for error in at.exception]
    assert REASSURED not in [caption.value for caption in at.caption]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("head", [b"ERMHDR", b'<?xml version="1.0"?><APIBusinessObjects>'], ids=["xer", "xml"])
@pytest.mark.parametrize("folder_searched", [True, False], ids=["file", "folder"])
def test_a_server_baseline_file_that_cannot_be_opened_is_said_and_stops_no_page(
    tmp_path, monkeypatch, head, folder_searched
):
    """XERSCOPE_BASELINE names a file the app has no right to, or one in a folder it may not search (the stat of
    the file is refused too): a message with the file's name, never its path (CWE-209), and no traceback. The
    refusals are made by Path.open and os.stat, since the tests may run as root."""
    folder = tmp_path / "updates"
    folder.mkdir()
    (folder / "a.xer").write_text(xer_text([{"task_code": "A1"}]))
    held = tmp_path / "locked.xer"
    held.write_bytes(head)
    real_open = Path.open

    def guarded(path, *arguments, **options):
        if path == held:
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, *arguments, **options)

    monkeypatch.setattr(Path, "open", guarded)
    real_stat = os.stat

    def unsearched(path, *arguments, **options):
        if not isinstance(path, int) and os.fspath(path) == str(held):
            raise PermissionError(13, "Permission denied", str(path))
        return real_stat(path, *arguments, **options)

    if not folder_searched:
        monkeypatch.setattr(os, "stat", unsearched)
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(held))
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    for box in file_boxes(at):
        box.check()
    at.run().button(key="files_done").click()
    at.run()
    assert at.button(key="files_done").disabled  # the file of the server is the choice, and nothing is read of it
    baseline_box(at).set_value(at.session_state["store"].labels[0])
    at.run().button(key="files_done").click()
    at = at.run().switch_page("views/overview.py").run()
    assert not at.exception, [error.value for error in at.exception]
    said = notices(at.sidebar, "error")
    assert any("locked.xer: cannot be read (Permission denied)" in message for message in said), said
    assert not any(str(tmp_path) in message for message in said)


def _two_updates_and_a_named_baseline(tmp_path, monkeypatch, held: Path) -> AppTest:
    """Two updates in a folder, XERSCOPE_BASELINE naming ``held``, the Files window left on its Done."""
    folder = tmp_path / "updates"
    folder.mkdir()
    for name, data_date in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        (folder / name).write_text(xer_text([{"task_code": "A1"}], data_date=data_date))
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(held))
    return AppTest.from_file(APP, default_timeout=120).run()


@pytest.mark.oracle("property")
def test_a_locked_server_asks_for_no_upload_when_its_baseline_file_cannot_be_opened(tmp_path, monkeypatch):
    """A locked server takes no upload (docs/architecture.md): the line beside Done asks for none."""
    held = tmp_path / "locked.xer"
    held.write_bytes(b"ERMHDR")
    real_open = Path.open

    def guarded(path, *arguments, **options):
        if path == held:
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, *arguments, **options)

    monkeypatch.setattr(Path, "open", guarded)
    monkeypatch.setenv("XERSCOPE_DATA_LOCKED", "1")
    at = open_files(_two_updates_and_a_named_baseline(tmp_path, monkeypatch, held))
    for box in file_boxes(at):
        box.check()
    at.run().button(key="files_done").click()
    at.run()
    assert at.button(key="files_done").disabled
    captions = [caption.value for caption in at.caption]
    assert "Pick the baseline file or another baseline" in captions
    assert not [caption for caption in captions if "Upload" in caption]


@pytest.mark.oracle("property")
def test_a_server_baseline_file_that_is_no_longer_there_is_said(tmp_path, monkeypatch):
    """Deleted during the session: the sidebar names it, by its name and never its path (CWE-209)."""
    held = tmp_path / "gone.xer"
    held.write_text(xer_text([{"task_code": "A1"}]))
    at = read_folder(_two_updates_and_a_named_baseline(tmp_path, monkeypatch, held))
    assert not notices(at.sidebar, "error")
    held.unlink()
    said = notices(at.run().sidebar, "error")
    assert any("gone.xer: no such file" in message for message in said), said
    assert not any(str(tmp_path) in message for message in said)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("changed", ["updates/b.xer", "baseline.xer"], ids=["update", "baseline"])
def test_an_extract_of_a_file_replaced_on_disk_is_refused_with_no_traceback(tmp_path, monkeypatch, changed):
    """The extract reads the files again: one that is no longer a schedule is named (never its path, CWE-209)."""
    held = tmp_path / "baseline.xer"
    held.write_text(xer_text([{"task_code": "A1"}]))
    at = read_folder(_two_updates_and_a_named_baseline(tmp_path, monkeypatch, held))
    at = at.switch_page("views/export.py").run()
    (tmp_path / changed).write_bytes(b"not a schedule")
    at.button(key="anon_build").click().run()
    assert not at.exception, [error.value for error in at.exception]
    refusals = [error.value.replace("\\", "") for error in at.main.error]
    assert any(Path(changed).name in refusal for refusal in refusals), refusals
    assert not any(str(tmp_path) in refusal for refusal in refusals)


@pytest.mark.oracle("property")
def test_earned_value_shows_a_dash_for_the_percentages_with_no_task_in_common(tmp_path, monkeypatch):
    """A baseline that holds none of the update's tasks leaves no budget: no percentage of it, not "nan %"."""
    at = _latest_on(tmp_path, monkeypatch, 4, 0).switch_page("views/earned_value.py").run()
    assert not at.exception, [error.value for error in at.exception]
    figures = {metric.label: metric.value for metric in at.metric}
    assert (figures["Percent complete"], figures["Percent scheduled"]) == ("–", "–")
    cells = [str(cell) for table in at.dataframe for cell in table.value.to_numpy().ravel()]
    assert not [cell for cell in cells if "nan %" in cell]
