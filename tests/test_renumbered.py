"""Tasks renumbered between a baseline and an update, found by TASK.guid, and the option that links them."""

import pandas as pd
import pytest
from conftest import notices, widget_named
from xerkit import active, snap, todo

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import ev_point
from xerscope.analysis.schedule.baseline import relinked, renumbered_by_guid, under_earlier_ids
from xerscope.analysis.schedule.task_filters import CodeFilter

WEEK = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-13 17:00", "target_work_qty": "80"}


def _codes(frame):
    return list(zip(frame["old_code"], frame["new_code"], strict=True))


def test_a_task_with_the_same_guid_under_a_new_activity_id_is_renumbered():
    # B becomes B2 with its GUID; A keeps code and GUID; C is deleted; D is new with its own GUID
    old = snap([todo("A", guid="g1"), todo("B", guid="g2"), todo("C", guid="g3")])
    new = snap([todo("A", guid="g1"), todo("B2", guid="g2"), todo("D", guid="g4")])
    assert _codes(renumbered_by_guid(old, new)) == [("B", "B2")]


def test_blank_and_shared_guids_and_codes_still_present_are_left_out():
    # E and F share a GUID in the old file, G has none, H keeps its code but its GUID moved to H2:
    # H is still in the update, so H2 is a new task that copied a GUID, not H renumbered
    old = snap([todo("E", guid="dup"), todo("F", guid="dup"), todo("G"), todo("H", guid="g8")])
    new = snap([todo("E2", guid="dup"), todo("G2"), todo("H", guid="g9"), todo("H2", guid="g8")])
    assert renumbered_by_guid(old, new).empty


@pytest.mark.oracle("characterization")
def test_a_new_code_already_used_in_the_old_file_is_not_a_renumbering():
    # A's GUID now sits on B, an Activity ID the old file already held (B has left with its own GUID):
    # "the new one not in old" (renumbered docstring), so this is a reuse of B, not A renumbered
    old = snap([todo("A", guid="ga"), todo("B", guid="gb")])
    new = snap([todo("B", guid="ga")])
    assert renumbered_by_guid(old, new).empty
    # control: the same GUID under a code the old file never held is the renumbering A -> A2
    assert _codes(renumbered_by_guid(old, snap([todo("A2", guid="ga")]))) == [("A", "A2")]


def test_a_file_without_guid_column_finds_nothing():
    assert renumbered_by_guid(snap([todo("A")]), snap([todo("A2")])).empty


@pytest.mark.oracle("property")
def test_a_later_update_is_read_under_the_earlier_ids_with_its_activity_codes():
    """B becomes B2 and keeps its code value CIV; A and the added C keep their IDs."""
    earlier = snap([todo("A", guid="g1"), todo("B", guid="g2")])
    later = snap(
        [todo("A", guid="g1"), todo("B2", guid="g2"), todo("C", guid="g3")],
        codes=[("A", "Lot", "ELEC"), ("B2", "Lot", "CIV"), ("C", "Lot", "CIV")],
    )
    read = under_earlier_ids(earlier, later)
    assert list(read.activities["task_code"]) == ["A", "B", "C"]
    assert CodeFilter("Lot", ("CIV",)).tasks(read) == {"B", "C"}
    assert list(later.activities["task_code"]) == ["A", "B2", "C"]  # the update itself is not changed
    assert under_earlier_ids(earlier, earlier) is earlier


def test_linking_by_guid_counts_the_renumbered_task_as_p6_does_when_the_baseline_was_renumbered():
    """Baseline A and B, 80 h each over 10 working days; update at day 2 holds A and B2 (B's GUID).
    Without the link B counts as deleted (PV 16 h, B2 not baselined); with it, B2 takes B's
    baseline row: BAC 160 h, PV 2 x 80 x 2/10 = 32 h, nothing deleted."""
    baseline = Baseline.from_snapshot(snap([todo("A", guid="g1", **WEEK), todo("B", guid="g2", **WEEK)]))
    update = snap([todo("A", guid="g1"), todo("B2", guid="g2")], data_date="2026-03-04 08:00")
    alone = ev_point(update, baseline)
    assert (alone.bac_hr, alone.pv_hr) == pytest.approx((80, 16)) and (alone.deleted, alone.unbaselined) == (
        ["B"],
        ["B2"],
    )
    linked = relinked(baseline, update)
    point = ev_point(update, linked)
    assert (point.bac_hr, point.pv_hr) == pytest.approx((160, 32)) and (point.deleted, point.unbaselined) == ([], [])
    assert "B2" in linked.frame.index and "B" not in linked.frame.index
    assert linked.frame.loc["B2", "ev_start"] == pd.Timestamp("2026-03-02 08:00")


def test_linking_changes_nothing_without_renumbered_tasks():
    baseline = Baseline.from_snapshot(snap([todo("A", guid="g1", **WEEK)]))
    assert relinked(baseline, snap([todo("A", guid="g1")])) is baseline


def _app(tmp_path, monkeypatch):
    """a (2026-03-02): A and B; b (2026-03-09): A and B renumbered B2. No baseline in the files,
    so the first update is the default baseline."""
    from pathlib import Path

    from conftest import read_folder
    from streamlit.testing.v1 import AppTest
    from xerkit import xer_text

    import xerscope

    (tmp_path / "a.xer").write_text(
        xer_text([todo("A", guid="g1", **WEEK), todo("B", guid="g2", **WEEK)], data_date="2026-03-02 08:00")
    )
    (tmp_path / "b.xer").write_text(
        xer_text([todo("A", guid="g1", **WEEK), todo("B2", guid="g2", **WEEK)], data_date="2026-03-09 08:00")
    )
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120)
    return read_folder(at.run())


def _guid_warnings(at):
    return [said for said in notices(at.sidebar, "warning") if "GUID" in said]


def test_the_sidebar_names_renumbered_tasks_and_the_option_links_them(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch)
    assert not at.exception
    (warning,) = _guid_warnings(at)
    assert "1 task" in warning and "b.xer" in warning
    assert "tick Link renumbered tasks by GUID in the Baseline window" in warning
    at.button(key="baseline_button").click()
    at.run()
    widget_named(at, "guid_link").check()
    at.run()
    at.button(key="files_done").click()
    at.run()
    assert not at.exception and not _guid_warnings(at)
    renumbering = [caption.value for caption in at.sidebar.caption if "renumbered" in caption.value]
    assert renumbering == ["1 task renumbered since the baseline, matched by GUID."]


@pytest.mark.oracle("property")
def test_the_renumbered_warning_follows_the_baseline_chosen(tmp_path, monkeypatch):
    """Against the first update, B2 of b.xer is its B renumbered: one warning. Against each file's own planned
    dates there is no other file to match, so the warning goes; back on the first update, it returns."""
    from xerscope.app.base.session import BL_PLANNED

    at = _app(tmp_path, monkeypatch)
    first_update = at.session_state["bl_choice"]
    assert first_update != BL_PLANNED and len(_guid_warnings(at)) == 1
    at.session_state["bl_choice"] = BL_PLANNED
    at.run()
    assert not at.exception and not _guid_warnings(at)
    at.session_state["bl_choice"] = first_update
    at.run()
    assert not at.exception and len(_guid_warnings(at)) == 1


def test_no_guid_warning_when_nothing_is_renumbered(tmp_path, monkeypatch):
    from pathlib import Path

    from conftest import read_folder
    from streamlit.testing.v1 import AppTest
    from xerkit import xer_text

    import xerscope

    for name, day in (("a.xer", "2026-03-02 08:00"), ("b.xer", "2026-03-09 08:00")):
        (tmp_path / name).write_text(xer_text([todo("A", guid="g1", **WEEK)], data_date=day))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120)
    at = read_folder(at.run())
    assert not at.exception and not _guid_warnings(at)


def test_the_debug_table_names_the_pairs_against_the_baseline_and_the_previous_update():
    from xerscope.app.debug.diagnostic import renumbered_table

    week1 = snap([todo("A", guid="g1"), todo("B", guid="g2")], data_date="2026-03-02 08:00")
    week2 = snap([todo("A", guid="g1"), todo("B2", guid="g2")], data_date="2026-03-09 08:00")
    week3 = snap([todo("A3", guid="g1"), todo("B2", guid="g2")], data_date="2026-03-16 08:00")
    table = renumbered_table(week3, Baseline.from_snapshot(week1), week2)
    assert table.values.tolist() == [["baseline", "A", "A3"], ["baseline", "B", "B2"], ["previous update", "A", "A3"]]
    assert renumbered_table(week1, None, None).empty


def test_a_baseline_without_guid_draws_no_renumbering_line(tmp_path, monkeypatch):
    """A P6 XML baseline carries no GUID (xer/pmxml/tables.py writes it blank), so no renumbered task can be found
    against it, with the option on or off. The sidebar used to warn "no task is linked" with nothing
    renumbered; it now says nothing rather than invent a renumbering it cannot see (maintainer's decision,
    2026-11-22)."""
    from pathlib import Path

    from conftest import read_folder
    from pmxmlkit import activity, baseline, pmxml_bytes
    from streamlit.testing.v1 import AppTest
    from xerkit import xer_text

    import xerscope

    data = tmp_path / "updates"
    data.mkdir()
    (data / "a.xer").write_text(xer_text([todo("A", guid="g1", **WEEK)], data_date="2026-03-09 08:00"))
    a = activity("A", "1001", "2026-03-02T08:00:00", "2026-03-13T17:00:00", 80)
    (tmp_path / "export.xml").write_bytes(pmxml_bytes([baseline("370", "BL-1", [a])], current_baseline="370"))
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    monkeypatch.setenv("XERSCOPE_BASELINE", str(tmp_path / "export.xml"))
    at = AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120)
    at = read_folder(at.run())
    assert not at.exception and not _guid_warnings(at)  # option off: nothing to say
    at.button(key="baseline_button").click()
    at.run()
    widget_named(at, "guid_link").check()
    at.run()
    at.button(key="files_done").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert not _guid_warnings(at)
    assert not [caption.value for caption in at.sidebar.caption if "renumbered" in caption.value]


def test_linking_renames_the_tasks_of_the_baseline_file_too_so_the_checks_counting_them_agree():
    """Baseline A and B; update A and B2 (B's GUID), both complete. P6 renumbers the baseline with the
    activity ("Renumber Selected Activities in Baselines"), so its task list holds B2, not B: P6-13 counts
    2 completed / 2 baseline tasks, none gone; the BEI whose due tasks are counted in the baseline finds 2."""
    from xerscope.analysis.quality.rules import RULES, AnalysisContext

    done = dict(act_start_date="2026-03-02 08:00", act_end_date="2026-03-03 17:00", status_code="TK_Complete")
    baseline = Baseline.from_snapshot(snap([todo("A", guid="g1", **WEEK), todo("B", guid="g2", **WEEK)]))
    update = snap([todo("A", guid="g1", **done), todo("B2", guid="g2", **done)], data_date="2026-03-16 08:00")
    linked = relinked(baseline, update)
    assert sorted(linked.snapshot.activities["task_code"]) == ["A", "B2"]
    p6_13 = RULES["p6_13_bei"].function(AnalysisContext(update, None, linked))
    assert (p6_13.numerator, p6_13.denominator) == (2, 2) and "no longer" not in p6_13.note
    bei = RULES["bei"].function(AnalysisContext(update, None, linked), due_from="baseline")
    assert (bei.numerator, bei.denominator) == (2, 2)


# --- Changelog and Delay analysis pages: the join stays the Activity ID, and the page says what it reads -----

PAGES = ["views/changelog.py", "views/forensics.py"]


def _series_app(tmp_path, monkeypatch, before: list[dict], after: list[dict]):
    """The app on two updates a week apart."""
    from pathlib import Path

    from conftest import read_folder
    from streamlit.testing.v1 import AppTest
    from xerkit import xer_text

    import xerscope

    for name, day, tasks in (("a.xer", "2026-03-02 08:00", before), ("b.xer", "2026-03-09 08:00", after)):
        (tmp_path / name).write_text(xer_text(tasks, data_date=day))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120)
    return read_folder(at.run())


def _renumbering_notices(at) -> list[str]:
    return [said for said in notices(at.main, "warning") if "Task ID" in said]


@pytest.mark.oracle("property")
def test_the_changelog_and_the_delay_analysis_name_a_renumbered_task(tmp_path, monkeypatch):
    """A100*[1] becomes X100 with its GUID: both pages say so and name the pair, shown literally."""
    at = _series_app(tmp_path, monkeypatch, [todo("A100*[1]", guid="g1")], [todo("X100", guid="g1")])
    for page in PAGES:
        at.switch_page(page).run()
        assert not at.exception
        (said,) = _renumbering_notices(at)
        assert said.startswith("1 Task ID changed since the update compared with: read as deleted and added.")
        assert "A100*[1] → X100" in said


def _weekly_progress(at) -> pd.DataFrame:
    """The "Progress by task" table of the PPC page, by Activity ID."""
    shown = next(frame.value for frame in at.dataframe if "earned_hr_week" in frame.value and "pct_prev" in frame.value)
    return shown.set_index("task_code")


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("is_linked", "expected"),
    [
        # one task read in both updates, under the Activity ID of W-1: 100 h x (60 - 50) %
        (True, {"OLD": (50, 60, 10)}),
        # deleted, its 50 h given back; NEW is not in the baseline (docs/formulas.md, "Progress delta")
        (False, {"OLD": (50, 0, -50), "NEW": (0, 60, 0)}),
    ],
)
def test_the_week_of_a_renumbered_task_earns_the_change_in_ev(is_linked, expected, tmp_path, monkeypatch):
    """OLD, 100 h at 50 %, becomes NEW at 60 % with its GUID. Linked, EV goes from 50 to 60 h: the week earned 10,
    not the 60 of a task that would start from nothing."""
    task = {"guid": "g1", "target_work_qty": "100", "complete_pct_type": "CP_Phys"}
    before = [active("OLD", phys_complete_pct="50", **task)]
    after = [active("NEW", phys_complete_pct="60", **task)]
    at = _series_app(tmp_path, monkeypatch, before, after)
    at.button(key="baseline_button").click()
    at.run()
    widget_named(at, "guid_link").set_value(is_linked)
    at.run()
    at.button(key="files_done").click()
    at.run()
    at.switch_page("views/ppc.py").run()
    assert not at.exception
    progress = _weekly_progress(at)[["pct_prev", "pct_now", "earned_hr_week"]]
    assert {code: tuple(row) for code, row in progress.iterrows()} == expected


@pytest.mark.oracle("property")
def test_what_one_page_reads_as_renumbered_does_not_depend_on_the_page_opened_before(tmp_path, monkeypatch):
    """A100 becomes X100 without a GUID, under P6's same task_id: the PPC follows the task_id too, the changelog
    the GUID alone. Each says the same whichever page the reader comes from."""
    at = _series_app(tmp_path, monkeypatch, [todo("A100", guid="", task_id="7")], [todo("X100", guid="", task_id="7")])
    said = {"views/ppc.py": [], "views/changelog.py": []}
    for page in ("views/changelog.py", "views/ppc.py", "views/changelog.py"):
        at.switch_page(page).run()
        assert not at.exception
        said[page].append(len(_renumbering_notices(at)))
    assert said == {"views/ppc.py": [1], "views/changelog.py": [0, 0]}


@pytest.mark.oracle("property")
def test_a_task_deleted_and_an_unrelated_one_added_are_no_renumbering(tmp_path, monkeypatch):
    """Neither the GUID nor the P6 task_id links them."""
    before, after = [todo("A100", guid="g1", task_id="1")], [todo("X100", guid="g2", task_id="2")]
    at = _series_app(tmp_path, monkeypatch, before, after)
    for page in PAGES:
        at.switch_page(page).run()
        assert not at.exception and not _renumbering_notices(at)
