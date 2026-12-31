"""load_series (app/files/loading.py) without AppTest: the session is a dict standing in for st.session_state,
the files are two of the demo series, read in the call (XERSCOPE_SYNC_LOAD, set by conftest)."""

import os
from pathlib import Path

import pytest
import streamlit as st
from conftest import file_boxes, open_files, read_folder
from streamlit.testing.v1 import AppTest
from xerkit import todo, xer_text

import xerscope
from xerscope.app.base import session as app_session
from xerscope.app.baseline.baseline_file import folder_baseline_names
from xerscope.app.files.loading import load_series
from xerscope.store import SnapshotStore


@pytest.fixture
def upload(sample_dir, monkeypatch):
    """Return the session holding an upload of two demo files, and the files."""
    files = [(path.name, path.read_bytes()) for path in sorted(sample_dir.glob("*.xer"))[:2]]
    session = {"files_source": ("upload", files)}
    monkeypatch.setattr(st, "session_state", session)
    return session, files


@pytest.mark.oracle("characterization")
def test_load_series_reads_the_upload_and_fills_the_session(upload):
    session, files = upload
    store = load_series(lambda index, count, name: None)
    assert isinstance(store, SnapshotStore) and len(store) == 2
    assert session["store"] is store
    assert session["items"] == files
    assert session["errors"] == []
    assert session["signature"][0] == "upload" and len(session["signature"]) == 3
    assert session["_load_job"] is None


@pytest.mark.oracle("characterization")
def test_load_series_tells_the_count_then_each_file(upload):
    _, files = upload
    told = []
    load_series(lambda index, count, name: told.append((index, count, name)))
    assert told == [(0, 2, None), (0, 2, files[0][0]), (1, 2, files[1][0])]


@pytest.mark.oracle("characterization")
def test_load_series_does_not_read_the_same_source_again(upload):
    session, _ = upload
    store = load_series(lambda index, count, name: None)
    parsed_keys = set(session["_parsed"])
    told = []
    again = load_series(lambda index, count, name: told.append(name))
    assert again is store
    assert told == []
    assert set(session["_parsed"]) == parsed_keys


@pytest.mark.oracle("characterization")
def test_load_series_without_a_source_returns_no_store(monkeypatch):
    session = {}
    monkeypatch.setattr(st, "session_state", session)
    assert load_series(lambda index, count, name: None) is None
    assert session["store"] is None and session["signature"] == () and session["_load_job"] is None


APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A folder of two weekly files, the one the app reads."""
    for name, date in (("w0.xer", "2026-03-02 08:00"), ("w1.xer", "2026-03-09 08:00")):
        (tmp_path / name).write_text(xer_text([todo("A1")], data_date=date), encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return tmp_path


def _refuse(monkeypatch, *refused: Path) -> list[Path]:
    """Make opening or listing one of the paths raise PermissionError, as rights the app lacks would (the
    tests may run as root, which no right binds). Return the list, to empty once the rights are given back."""
    held = list(refused)

    def guarded(method):
        real = getattr(Path, method)

        def call(path, *arguments, **options):
            if path in held:
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *arguments, **options)

        monkeypatch.setattr(Path, method, call)

    for method in ("open", "read_bytes", "iterdir"):
        guarded(method)
    real_below = app_session._descriptor_below  # a file of a folder is opened name by name, not through Path

    def below(root, names):
        if root.joinpath(*names) in held:
            raise PermissionError(13, "Permission denied", str(root.joinpath(*names)))
        return real_below(root, names)

    monkeypatch.setattr(app_session, "_descriptor_below", below)
    return held


def _folder_session(monkeypatch, folder, *names) -> dict:
    session = {"files_source": ("folder", str(folder), names)}
    monkeypatch.setattr(st, "session_state", session)
    return session


def _read() -> None:
    load_series(lambda index, count, name: None)


@pytest.mark.oracle("property")
def test_a_ticked_file_that_cannot_be_opened_is_said_so_and_the_others_load(folder, monkeypatch):
    _refuse(monkeypatch, folder / "w1.xer")
    session = _folder_session(monkeypatch, folder, "w0.xer", "w1.xer")
    _read()
    assert session["errors"] == ["w1.xer: cannot be opened; the file is skipped"]
    assert [snapshot.source for snapshot in session["store"]] == ["w0.xer"]


@pytest.mark.oracle("property")
def test_a_ticked_file_gone_from_the_folder_keeps_its_sentence(folder, monkeypatch):
    session = _folder_session(monkeypatch, folder, "w0.xer", "w9.xer")
    _read()
    assert session["errors"] == ["w9.xer: no longer in the folder; the file is skipped"]


@pytest.mark.oracle("property")
def test_a_folder_that_cannot_be_listed_is_said_out_of_reach(folder, monkeypatch):
    _refuse(monkeypatch, folder)
    session = _folder_session(monkeypatch, folder, "w0.xer", "w1.xer")
    _read()
    assert session["errors"] == ["The folder of the updates cannot be reached: 2 files not read"]
    assert session["signature"] == ("folder", str(folder))  # something is chosen still: kept baselines stay
    assert folder_baseline_names(session) == []


def _refuse_search(monkeypatch, folder: Path) -> None:
    """Make reaching anything inside ``folder`` raise PermissionError, its names still listed: the right to read
    a folder without the right to search it (mode r--)."""
    real = os.stat

    def stat(path, *arguments, **options):
        if not isinstance(path, int) and os.path.dirname(path) == str(folder):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *arguments, **options)

    monkeypatch.setattr(os, "stat", stat)


@pytest.mark.oracle("property")
def test_a_folder_that_can_be_listed_but_not_searched_is_said_out_of_reach(folder, monkeypatch):
    # POSIX path resolution: search permission on a folder is what reaches the files it names
    _refuse_search(monkeypatch, folder)
    session = _folder_session(monkeypatch, folder, "w0.xer", "w1.xer")
    _read()
    assert session["errors"] == ["The folder of the updates cannot be reached: 2 files not read"]
    assert session["signature"] == ("folder", str(folder))


@pytest.mark.oracle("property")
def test_an_unlistable_baselines_subfolder_hides_its_own_files_alone(folder, monkeypatch):
    (folder / "export.xml").write_bytes(b"<x/>")
    held = folder / "baselines"
    held.mkdir()
    (held / "bl.xer").write_bytes((folder / "w0.xer").read_bytes())
    _refuse(monkeypatch, held)
    assert folder_baseline_names({"files_source": ("folder", str(folder), ())}) == ["export.xml"]


@pytest.mark.oracle("property")
def test_a_baseline_file_that_cannot_be_opened_is_not_offered(folder, monkeypatch):
    held = folder / "baselines"
    held.mkdir()
    (held / "bl.xer").write_bytes((folder / "w0.xer").read_bytes())
    (folder / "export.xml").write_bytes(b"<x/>")
    _refuse(monkeypatch, folder / "export.xml", held / "bl.xer")
    assert folder_baseline_names({"files_source": ("folder", str(folder), ())}) == []


@pytest.mark.oracle("property")
def test_an_unreadable_file_of_the_folder_stops_no_page_and_is_read_once_released(folder, monkeypatch):
    contents = (folder / "w0.xer").read_bytes()
    held = _refuse(monkeypatch, folder / "w1.xer")
    at = open_files(AppTest.from_file(APP, default_timeout=120).run())
    assert not at.exception, [e.value for e in at.exception]
    w0, w1 = file_boxes(at)
    assert (w0.disabled, w1.disabled) == (False, True) and "unreadable" in w1.label
    assert at.button(key="files_done")
    at.session_state["files_open"] = False
    read_folder(at, count=1)
    (folder / "w2.xer").write_bytes(contents)  # arrives while the series is drawn, and cannot be opened
    held.append(folder / "w2.xer")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.session_state["store"]) == 1
    held.clear()  # released by the program that held them: nothing of the refusal was kept
    open_files(at)
    assert "unreadable" not in "".join(box.label for box in file_boxes(at))
