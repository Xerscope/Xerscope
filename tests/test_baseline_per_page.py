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

from pathlib import Path

import pytest
from conftest import baseline_box, notices, read_folder
from file_projects import two_projects
from streamlit.testing.v1 import AppTest
from test_file_baseline import _series_and_export
from xerkit import xer_text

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


def _update_with_baseline(data_date: str, baseline_finish: str, baseline_code: str) -> str:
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
    tasks = [
        {"task_code": "A1", "target_work_qty": "40"},
        {
            "task_code": "A1",
            "task_id": "101",
            "proj_id": "2",
            "target_work_qty": "40",
            "early_end_date": baseline_finish,
        },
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
