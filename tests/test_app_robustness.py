"""The app under inputs that change between reruns or come from a crafted file: no page crashes,
and what it shows stays true to the files read."""

import sys
from pathlib import Path

import pytest
from conftest import baseline_box, baseline_upload, files_done, files_upload, open_files, read_folder
from rulekit import STANDARDS, run
from streamlit.testing.v1 import AppTest
from xerkit import FM, snap, todo

import xerscope
from xerscope.analysis import Baseline
from xerscope.analysis.quality.explain import explain
from xerscope.xer import xer_files

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")


@pytest.fixture
def app(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=120).run())


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.oracle("property")
def test_a_page_run_again_adds_nothing_to_the_import_path(app):
    """Streamlit runs the script at each interaction, in one process for all the sessions: an entry
    added per run slows every later import and is never freed."""
    before = list(sys.path)
    app.run()
    app.run()
    _ok(app)
    assert sys.path == before


def test_export_offers_a_new_extract_once_a_baseline_file_is_chosen(app, sample_dir):
    """The anonymised extract holds the files read when it was built. A baseline file chosen after
    it is not in it: the page must not offer the old extract (nor crash on its report)."""
    app.switch_page("views/export.py").run()
    app.button(key="anon_build").click().run()
    _ok(app)
    assert [b.proto.label for b in app.get("download_button") if b.key == "anon_download"]

    baseline_box(app).select("Separate baseline file")
    data = sorted(sample_dir.glob("*.xer"))[0].read_bytes()
    baseline_upload(app).set_value([("bl.xer", data, "text/plain")]).run()
    files_done(app)
    app.switch_page("views/export.py").run()
    _ok(app)
    assert not [b for b in app.get("download_button") if b.key == "anon_download"]
    assert app.button(key="anon_build")


def test_an_anonymizer_is_not_served_for_a_baseline_file_replaced_under_the_same_name(monkeypatch):
    """The leak check compares an output with the text of the files read: a baseline file replaced
    under the same name is other text, so the anonymizer of the old one does not serve it."""
    from xerkit import todo, xer_text

    from xerscope.app.base import session
    from xerscope.app.page import downloads

    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    update = xer_text([todo("A1")]).encode()
    session = {
        "signature": ("folder", "x", ("a.xer", "d")),
        "items": [("a.xer", update)],
        "bl_choice": session.BL_FILE,
        "bl_file": ("bl.xer", xer_text([todo("A1", task_name="First name")]).encode()),
    }
    assert downloads.anonymizer(prepare=True, session=session) is not None
    session["bl_file"] = ("bl.xer", xer_text([todo("A1", task_name="Second name")]).encode())
    assert downloads.anonymizer(session=session) is None
    assert "Second name" in downloads.anonymizer(prepare=True, session=session).secrets_


CRAFTED = "![x](https://example.invalid/p.png)"


def test_text_from_a_crafted_file_and_its_name_are_shown_literally(tmp_path, monkeypatch):
    """A table name and a file name are the file's text: shown as written, never as a Markdown
    image or link (which the browser would fetch, or show as a link the file chose)."""
    from conftest import file_boxes, open_files

    name = "![y](p).xer"
    (tmp_path / name).write_text(f"ERMHDR\t23.12\t2026-03-02\n%T\tPROJECT\n%F\t{CRAFTED}\t{CRAFTED}\n")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    _ok(at)
    (box,) = file_boxes(at)
    assert box.label.startswith(r"\!\[y\](p).xer") and r"\!\[x\]\(https" in box.help  # a label: ui.label_text
    assert box.disabled  # unreadable: the choice is set as a session that kept it would hold it
    at.session_state["files_source"] = ("folder", str(tmp_path), (name,))
    at.run()
    _ok(at)
    (error,) = [e.value for e in at.sidebar.error]
    assert r"\!\[y\]\(p\)" in error and r"\!\[x\]\(https" in error
    assert "![" not in error


def _folder_of(tmp_path, sample_dir, count):
    for path in sorted(sample_dir.glob("*.xer"))[:count]:
        (tmp_path / path.name).write_bytes(path.read_bytes())
    return sorted(tmp_path.glob("*.xer"))


def test_a_file_gone_from_the_folder_is_named_and_the_others_stay_read(tmp_path, sample_dir, monkeypatch):
    """A ticked file removed from the folder (an export moved on the share) is named in the sidebar;
    the series is read again without it."""
    files = _folder_of(tmp_path, sample_dir, 3)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    assert len(at.session_state["store"]) == 3
    files[1].unlink()
    at.run()
    _ok(at)
    assert [s.source for s in at.session_state["store"]] == [files[0].name, files[2].name]
    assert [e.value.replace("\\", "") for e in at.sidebar.error] == [
        f"{files[1].name}: no longer in the folder; the file is skipped"
    ]
    at.run()  # the message stays while the choice is the same
    assert len(at.sidebar.error) == 1


@pytest.mark.oracle("property")
def test_a_folder_out_of_reach_is_said_once_and_read_again_when_it_answers(tmp_path, sample_dir, monkeypatch):
    """The share drops: one message, not one per file, and the series comes back with the folder."""
    folder = tmp_path / "exports"
    folder.mkdir()
    _folder_of(folder, sample_dir, 3)
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    away = folder.rename(tmp_path / "away")
    for _ in range(2):  # the message stays while the folder does not answer
        at.run()
        _ok(at)
        assert at.session_state["store"] is None
        assert [e.value.replace("\\", "") for e in at.sidebar.error] == [
            "The folder of the updates cannot be reached: 3 files not read"
        ]
    away.rename(folder)
    at.run()
    _ok(at)
    assert len(at.session_state["store"]) == 3 and not at.sidebar.error


@pytest.mark.oracle("property")
def test_every_file_gone_from_the_folder_is_named(tmp_path, sample_dir, monkeypatch):
    files = _folder_of(tmp_path, sample_dir, 2)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    for path in files:
        path.unlink()
    at.run()
    _ok(at)
    assert [e.value.replace("\\", "") for e in at.sidebar.error] == [
        f"{path.name}: no longer in the folder; the file is skipped" for path in files
    ]


def test_a_file_gone_between_the_listing_and_its_reading_does_not_crash_the_page(tmp_path, sample_dir, monkeypatch):
    """The folder is listed, then each file is read: a file removed in between (os.stat fails) is
    named, as one gone before the listing."""
    from xerscope.app.files import files_window, loading

    files = _folder_of(tmp_path, sample_dir, 2)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    listed = xer_files(tmp_path)
    monkeypatch.setattr(files_window, "xer_files", lambda root: listed)
    monkeypatch.setattr(loading, "xer_files", lambda root: listed)
    files[0].unlink()
    at.run()
    _ok(at)
    assert [s.source for s in at.session_state["store"]] == [files[1].name]
    assert [e.value.replace("\\", "") for e in at.sidebar.error] == [
        f"{files[0].name}: no longer in the folder; the file is skipped"
    ]
    open_files(at)  # the window lists the folder: the stale entry is described, not stat'ed blindly
    _ok(at)


def test_two_uploads_of_the_same_name_are_refused_until_one_is_unticked(sample_dir, monkeypatch):
    """The series is read by file name: two different files named a.xer would overwrite each other.
    Done stays off and the window names the file until one of them is unticked."""
    for name in ("XERSCOPE_DATA", "XERSCOPE_BASELINE", "XERSCOPE_DATA_LOCKED"):
        monkeypatch.delenv(name, raising=False)
    from xerscope.xer import load_snapshot

    first, second = sorted(sample_dir.glob("*.xer"))[:2]
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    uploads = [("a.xer", first.read_bytes(), "text/plain"), ("a.xer", second.read_bytes(), "text/plain")]
    files_upload(at).set_value(uploads).run()
    _ok(at)
    assert at.button(key="files_done").disabled
    assert [e.value.replace("\\", "") for e in at.error] == ["2 files named a.xer: untick all but one"]
    keep = [box for box in at.checkbox if box.key.startswith("keep:")]
    keep[1].uncheck()
    at.run()
    assert not at.error and not at.button(key="files_done").disabled
    files_done(at)
    _ok(at)
    (read,) = at.session_state["store"]
    assert read.source == "a.xer" and read.data_date == load_snapshot(first.read_bytes(), name="a.xer").data_date


def test_a_check_that_errors_is_counted_as_an_error_not_as_not_applicable(app, monkeypatch):
    """A rule that raises is a defect of the check, not a check with no population: the KPIs count it
    under Errors, as the Results table does, and its header shows "error"."""
    from dataclasses import replace

    from xerscope.analysis import builtin_standards
    from xerscope.analysis.quality.rules import RULES

    def boom(context, **params):
        raise ValueError("rule failed")

    name = builtin_standards()["P6"]["P6-01"].rule
    monkeypatch.setitem(RULES, name, replace(RULES[name], function=boom))
    app.switch_page("views/health.py").run()
    app.get("button_group")[0].set_value("P6").run()
    _ok(app)
    status = app.dataframe[0].value["status"]
    shown = {metric.label: metric.value for metric in app.metric}
    assert (status == "Error").sum() == 1 and shown["Errors"] == "1"
    assert shown["Not applicable"] == str((status == "N/A").sum())
    (header,) = [e.label for e in app.expander if "P6-01" in e.label]
    assert "— error" in header


@pytest.fixture
def bad_lexicon(tmp_path, monkeypatch):
    """XERSCOPE_LEXICON names a folder with a malformed file beside a valid one (no lexicon ships with
    the package); the lexicon is read once per process, so it is read again for this test and after it."""
    from xerscope.app.files import loading

    folder = tmp_path / "lexicon"
    (folder / "curated").mkdir(parents=True)
    (folder / "curated" / "bad.toml").write_text("[[group]\nwords = [\n")
    (folder / "curated" / "good.toml").write_text('[[group]]\nwords = ["béton", "concrete"]\n', encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_LEXICON", str(folder))
    loading.lexicon_and_errors.cache_clear()
    yield
    loading.lexicon_and_errors.cache_clear()


@pytest.mark.usefixtures("bad_lexicon")
def test_lexicon_load_errors_show_on_the_debug_page_of_every_session(sample_dir, monkeypatch):
    """A malformed lexicon file is skipped, and said so on the Debug page, in each session (the
    lexicon is loaded once for the process, not once per session)."""
    from xerscope.app.files.loading import lexicon

    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    assert lexicon()  # the valid file's words are still read
    for _ in range(2):
        at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
        at.switch_page("views/debug.py").run()
        _ok(at)
        assert any("bad.toml" in w.value.replace("\\", "") for w in at.warning)


LINK_ID = "[sign in again](https://example.invalid/x)"  # an Activity ID shaped as a Markdown link


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("project", "is_planned_baseline", "status", "elements"),
    [({"plan_end_date": "2026-03-25 17:00"}, False, "pass", 1), ({}, True, "info", 2)],
    ids=["must-finish-by", "planned-baseline-info"],
)
def test_a_check_note_holding_an_activity_id_is_shown_literally_in_the_calculation(
    project, is_planned_baseline, status, elements
):
    """DCMA-13 names the activity its critical path ends on. With a Must Finish By the CPLI is judged: the note
    is in the formula only. Against the planned dates and without one, it is reported for review: the
    verdict repeats the note."""
    end = todo(LINK_ID, **FM, total_float_hr_cnt="0", early_end_date="2026-03-27 17:00")
    tasks = [todo("A", total_float_hr_cnt="0"), todo("B", total_float_hr_cnt="0"), end]
    snapshot = snap(tasks, [("A", "B", "FS", 0), ("B", LINK_ID, "FS", 0)], project=project)
    baseline = Baseline.planned(snapshot) if is_planned_baseline else None
    result = run(STANDARDS["DCMA"], "DCMA-13", snapshot, baseline)
    assert result.status == status and LINK_ID in result.note

    def page(result, explanation):
        from xerscope.app.page.explanation_panel import show_calculation

        show_calculation(result, explanation)

    at = AppTest.from_function(page, args=(result, explain(result)), default_timeout=60).run()
    _ok(at)
    shown = [element.value for element in at.markdown if "sign in again" in element.value]
    assert len(shown) == elements, shown
    assert [value for value in shown if LINK_ID in value] == []
    assert all(r"\[sign in again\]" in value for value in shown)
