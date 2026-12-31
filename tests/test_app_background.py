"""The two threads of the app: the series read on worker processes, and the Overview scores.
conftest sets XERSCOPE_SYNC_LOAD for every other test; here it is lifted and the thread joined before
the next run, which is what the sidebar's polling fragment does in a browser."""

import threading
import time
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from conftest import file_boxes, files_done, open_files, read_folder
from streamlit.testing.v1 import AppTest
from xerkit import todo, xer_text

import xerscope
from xerscope.analysis.quality.checks import run_standard
from xerscope.app.base import reading
from xerscope.app.files import loading
from xerscope.app.files.files_window import most_recent_first
from xerscope.app.page import cache

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


def _joined(at, key: str):
    job = at.session_state[key]
    assert job is not None and job.thread is not None
    job.thread.join(timeout=300)
    assert job.done
    return job


def test_the_pages_wait_for_the_whole_series_then_draw_once(sample_dir, monkeypatch):
    """No page is drawn on a partial series: they redrew on every file read. The pages show the reading, then
    the complete series, its baseline still to choose."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")  # the worker processes, not the in-thread fallback
    at = read_folder(AppTest.from_file(APP, default_timeout=300).run())
    _ok(at)
    assert at.session_state["store"] is None
    assert any(i.value.startswith("Reading 8 updates") for i in at.info)  # in place of the page
    job = _joined(at, "_load_job")
    assert len(job.results) == len(list(sample_dir.glob("*.xer")))
    at.run()
    _ok(at)
    assert len(at.session_state["store"]) == len(list(sample_dir.glob("*.xer")))
    assert at.session_state["_load_job"] is None and not at.get("progress")
    assert not any(i.value.startswith("Reading") for i in at.info)
    assert at.session_state["bl_choice"] is None
    files_done(at)  # the window opened on its Baseline section: the pages wait for Done
    # the parse cache keeps the files of this series only
    assert {key[0] for key in at.session_state["_parsed"]} == {p.name for p in sample_dir.glob("*.xer")}
    # the Overview then computes the four scores in a thread and fills the cards as they come
    assert any(c.value.startswith("Computing the scores") for c in at.caption)
    _joined(at, "_score_job")
    at.run()
    _ok(at)
    cards = [m for m in at.metric if m.label.endswith(" score")]
    assert len(cards) == 4 and all(m.value.endswith("%") for m in cards)
    assert not any(c.value.startswith("Computing the scores") for c in at.caption)


def test_a_new_choice_of_files_stops_the_reading_and_forgets_the_previous_series(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    at = read_folder(AppTest.from_file(APP, default_timeout=300).run())
    first_job = at.session_state["_load_job"]
    at.session_state["_memo"] = {("stale",): 1}
    open_files(at)  # a new choice while the first one is read: the first three files only
    for box in file_boxes(at)[3:]:
        box.uncheck()
    files_done(at)
    _ok(at)
    assert first_job.cancelled
    assert "_memo" not in at.session_state or ("stale",) not in at.session_state["_memo"]
    job = _joined(at, "_load_job")
    assert len(job.items) == 3


def test_most_recent_first_orders_by_status_date_unreadable_last(sample_dir):
    items = [(p.name, p.read_bytes()) for p in sorted(sample_dir.glob("*.xer"))]
    items.append(("broken.xer", b"not an xer"))
    ordered = [name for name, _ in most_recent_first(items)]
    dates = sorted((p.name for p in sample_dir.glob("*.xer")), reverse=True)
    assert ordered == [*dates, "broken.xer"]
    assert pd.Timestamp(dates[0][-14:-4]) > pd.Timestamp(dates[-1][-14:-4])


def _cards(at):
    return {m.label: (m.value, m.delta) for m in at.metric if m.label.endswith(" score")}


def test_a_standard_finished_while_the_overview_is_shown_fills_its_card_without_an_app_rerun(sample_dir, monkeypatch):
    """The score cards are a fragment that polls the job: a standard finishing between two polls
    fills its card, and the app is never asked to rerun (it was once per standard, each run drawing
    the whole page again). The cards then hold the values the "Compute scores" button gives."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    synchronous = read_folder(AppTest.from_file(APP, default_timeout=300).run())
    expected = _cards(synchronous.button(key="overview_scores").click().run())
    assert len(expected) == 4 and all(value.endswith("%") for value, _ in expected.values())

    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    gate = threading.Semaphore(0)  # one permit per standard allowed to finish

    def gated(standard, context, **options):
        gate.acquire()
        return run_standard(standard, context, **options)

    monkeypatch.setattr(cache, "run_standard", gated)
    real_score_job = cache.score_job

    def score_job(*args):
        # the page has collected what was in; one more standard finishes before the next poll
        job = real_score_job(*args)
        if len(job.results) < len(job.standards):
            before = len(job.results)
            gate.release()
            deadline = time.monotonic() + 300
            while len(job.results) == before and time.monotonic() < deadline:
                time.sleep(0.01)
        return job

    monkeypatch.setattr(cache, "score_job", score_job)
    at = read_folder(AppTest.from_file(APP, default_timeout=300).run())
    _joined(at, "_load_job")
    files_done(at.run())  # the window opened on its Baseline section once the series was read
    reruns = []
    real_rerun = st.rerun

    def rerun(*args, **kwargs):
        reruns.append(kwargs.get("scope", args[0] if args else "app"))
        real_rerun(*args, **kwargs)

    monkeypatch.setattr(st, "rerun", rerun)
    filled = [sum(value.endswith("%") for value, _ in _cards(at).values())]  # the run Done made: the first poll
    for _ in range(6):
        at.run()
        _ok(at)
        filled.append(sum(value.endswith("%") for value, _ in _cards(at).values()))
        if filled[-1] == 4:
            break
    assert reruns == []
    assert filled == [0, 1, 2, 3, 4]
    assert _cards(at) == expected


@pytest.mark.oracle("property")
def test_the_score_cards_stop_polling_once_every_score_is_shown(sample_dir, monkeypatch):
    """A fragment's timer only goes with a full run of the page. Once the four scores were shown the
    cards went on polling every second for as long as the Overview stayed open, each poll reading the
    63 checks from the cache. A poll that finds nothing missing asks for that full run, once: the
    page it draws no longer polls."""
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=300).run())
    _joined(at, "_load_job")
    files_done(at.run())
    _joined(at, "_score_job")
    at.run()  # the poll that collects the four standards
    shown = _cards(at)
    assert len(shown) == 4 and all(value.endswith("%") for value, _ in shown.values())

    # the next poll, as the browser's timer makes it: the page had found a score missing when it
    # armed the fragment, the fragment now finds them all
    page_saw_one_missing = []
    held = cache.standard_results_held

    def held_after_the_page_looked(standard, snapshot):
        if not page_saw_one_missing:
            page_saw_one_missing.append(standard.name)
            return None
        return held(standard, snapshot)

    monkeypatch.setattr(cache, "standard_results_held", held_after_the_page_looked)
    reruns = []
    real_rerun = st.rerun

    def rerun(*args, **kwargs):
        reruns.append(kwargs.get("scope", args[0] if args else "app"))
        real_rerun(*args, **kwargs)

    monkeypatch.setattr(st, "rerun", rerun)
    at.run()
    _ok(at)
    assert reruns == ["app"]  # one full run, in which the page finds every score and does not poll
    assert _cards(at) == shown


@pytest.mark.parametrize("sync", ["1", "0"])
def test_both_load_paths_give_the_same_errors_for_the_same_bad_files(sample_dir, tmp_path, monkeypatch, sync):
    """Files read in the script run (XERSCOPE_SYNC_LOAD) or in a thread:
    one reader (reading.read_update) and one series builder (reading.store_of), so the same bad
    files give the same sidebar errors, each naming its file once. The order may differ: the thread
    reads the latest file first."""
    for path in sorted(sample_dir.glob("*.xer"))[:2]:
        (tmp_path / path.name).write_bytes(path.read_bytes())
    data = sorted(sample_dir.glob("*.xer"))[0].read_bytes()
    (tmp_path / "cut.xer").write_bytes(data[: len(data) // 2])
    (tmp_path / "junk.xer").write_bytes(b"not an xer")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.setenv("XERSCOPE_SYNC_LOAD", sync)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    at = AppTest.from_file(APP, default_timeout=300).run()
    names = tuple(sorted(path.name for path in tmp_path.glob("*.xer")))  # the window disables a bad file's box
    at.session_state["files_source"] = ("folder", str(tmp_path), names)  # a choice in force, as a kept one is
    at.run()
    if sync == "0":
        _joined(at, "_load_job")
        at.run()
    _ok(at)
    assert sorted(at.session_state["errors"]) == [
        "cut.xer: incomplete file, no %E end line (still being copied, or cut short)",
        "junk.xer: not an XER file (no ERMHDR header, no tables)",
    ]
    assert len(at.session_state["store"]) == 2


def _weekly_files(count: int) -> list[tuple[str, bytes]]:
    """Return ``count`` updates of one task, a week apart, named w0.xer, w1.xer…"""
    dates = pd.date_range("2026-03-02 08:00", periods=count, freq="7D")
    return [
        (f"w{week}.xer", xer_text([todo("A1")], data_date=f"{date:%Y-%m-%d %H:%M}").encode("cp1252"))
        for week, date in enumerate(dates)
    ]


def _load_in_the_thread(session: dict, files: list[tuple[str, bytes]]):
    """Return the store of ``files`` chosen in ``session``: read in the thread, then collected by the next run."""
    session["files_source"] = ("upload", files)
    loading.load_series(lambda index, count, name: None)
    job = session["_load_job"]
    if job is not None:  # None: the thread was quick, the same run collected it
        job.thread.join(timeout=300)
    return loading.load_series(lambda index, count, name: None)


@pytest.mark.oracle("property")
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
@pytest.mark.parametrize("read_before_it_dies", [2, 0])
def test_a_file_the_reading_never_reached_is_named(monkeypatch, read_before_it_dies):
    """State transition (reading, thread dead) and its boundary, no file read: the files chosen are the files
    shown and the files named, 5 = 2 + 3 and 5 = 0 + 5. A series short of an update passed for the complete one."""
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    session = {}
    monkeypatch.setattr(st, "session_state", session)
    files = _weekly_files(5)
    read_updates = loading.read_updates

    def reader_that_dies(items, choices, stopped):
        yield from read_updates(items[:read_before_it_dies], choices, stopped)
        raise MemoryError

    monkeypatch.setattr(loading, "read_updates", reader_that_dies)
    store = _load_in_the_thread(session, files)
    shown = [snapshot.source for snapshot in store or ()]
    named = [error.partition(": not read; ")[0] for error in session["errors"]]
    assert (len(shown), len(named)) == (read_before_it_dies, 5 - read_before_it_dies)
    assert sorted([*shown, *named]) == [name for name, _ in files]


@pytest.mark.oracle("property")
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_an_unread_file_is_read_once_unticked_then_ticked_again(monkeypatch):
    """State transition (unread, unticked, read): the message says what brings the file back, and it does. Done on
    the same files would not: a choice that did not change is not read again."""
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    session = {}
    monkeypatch.setattr(st, "session_state", session)
    files = _weekly_files(3)

    def reader_that_dies(*_):
        raise MemoryError

    with monkeypatch.context() as failing:
        failing.setattr(loading, "read_updates", reader_that_dies)
        _load_in_the_thread(session, files)
    advice = "not read; untick it and press Done, then tick it and press Done again"
    assert sorted(session["errors"]) == [f"{name}: {advice}" for name, _ in files]
    assert _load_in_the_thread(session, files) is None  # Done again on the same choice
    _load_in_the_thread(session, files[:2])
    assert [snapshot.source for snapshot in _load_in_the_thread(session, files)] == [name for name, _ in files]
    assert session["errors"] == []


def _choose_nothing() -> None:
    """Press Done with no file ticked, as the next run of the script sees it."""
    st.session_state["files_source"] = None
    loading.load_series(lambda index, count, name: None)


@pytest.mark.oracle("property")
def test_nothing_chosen_stops_the_reading(monkeypatch):
    """State transition (reading, nothing chosen): of 5 files, the one under way alone is read; before the change
    the thread read the 4 others for nobody, and another reader's load waited behind them."""
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    session, started, release, read = {}, threading.Event(), threading.Event(), []
    monkeypatch.setattr(st, "session_state", session)

    def held(name, data, chosen_project):
        read.append(name)
        started.set()
        release.wait(30)
        return name, "read", {}

    monkeypatch.setattr(reading, "read_update", held)
    session["files_source"] = ("upload", _weekly_files(5))
    loading.load_series(lambda index, count, name: None)
    job = session["_load_job"]
    assert started.wait(30)
    _choose_nothing()
    release.set()
    job.thread.join(30)
    assert job.cancelled and len(read) == 1
    assert session["_load_job"] is None and session["store"] is None


@pytest.mark.oracle("property")
def test_nothing_chosen_forgets_the_series_read_once(monkeypatch):
    """State transition (series read, nothing chosen) and its boundary, the runs that follow: nothing of the files
    stays, and a session with nothing chosen forgets nothing again."""
    session = {}
    monkeypatch.setattr(st, "session_state", session)
    session["files_source"] = ("upload", _weekly_files(2))
    loading.load_series(lambda index, count, name: None)
    session["_memo"] = {("of the series",): 1}
    assert len(session["_parsed"]) == 2
    forgotten, forget = [], loading._forget_previous_series
    monkeypatch.setattr(loading, "_forget_previous_series", lambda: (forgotten.append(1), forget()))
    for _ in range(3):
        _choose_nothing()
    assert (session["_parsed"], "_memo" in session, session["store"], forgotten) == ({}, False, None, [1])


@pytest.mark.oracle("property")
def test_one_file_chosen_alone_waits_its_turn(monkeypatch):
    """ADR-0017, one series read at a time: with another reader's load under way, one file is parsed neither by the
    page run nor beside it. Before the change the page run parsed it there and then."""
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    session, read = {}, []
    monkeypatch.setattr(st, "session_state", session)
    real = reading.read_update

    def recorded(name, data, chosen_project, **options):
        read.append(name)
        return real(name, data, chosen_project, **options)

    monkeypatch.setattr(reading, "read_update", recorded)
    monkeypatch.setattr(loading, "read_update", recorded)  # the name the page run calls
    session["files_source"] = ("upload", _weekly_files(1))
    with loading._ONE_LOAD:
        store = loading.load_series(lambda index, count, name: None)
        time.sleep(0.2)
        assert (store, read) == (None, [])
    session["_load_job"].thread.join(30)
    assert [snapshot.source for snapshot in loading.load_series(lambda index, count, name: None)] == ["w0.xer"]


@pytest.mark.oracle("property")
def test_a_choice_of_files_parsed_already_is_drawn_in_the_same_run(monkeypatch):
    """Nothing to parse: no turn to wait for, no poll. One of the two files read is left out."""
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    session, files = {}, _weekly_files(3)
    monkeypatch.setattr(st, "session_state", session)
    _load_in_the_thread(session, files)
    session["files_source"] = ("upload", files[:2])
    with loading._ONE_LOAD:  # another reader's load: it does not hold this run back
        store = loading.load_series(lambda index, count, name: None)
    assert [snapshot.source for snapshot in store] == ["w0.xer", "w1.xer"] and session["_load_job"] is None


@pytest.mark.oracle("property")
def test_one_file_read_in_the_thread_is_told_in_the_singular(sample_dir, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.delenv("XERSCOPE_SYNC_LOAD", raising=False)
    with loading._ONE_LOAD:  # held so that the run that follows Done still finds the file unread
        at = read_folder(AppTest.from_file(APP, default_timeout=300).run(), count=1)
        _ok(at)
        assert at.info[0].value == "Reading 1 update… Progress in the sidebar."
    _joined(at, "_load_job")
    at.run()
    _ok(at)
    assert len(at.session_state["store"]) == 1


def test_a_score_job_cancelled_during_a_standard_runs_none_of_its_other_checks(monkeypatch):
    """Another baseline replaced the data set while a standard's checks run: the job stops after the check
    under way, keeps no result of that standard and starts no other."""
    from xerkit import snap

    from xerscope.analysis import builtin_standards
    from xerscope.app.page import cache
    from xerscope.store import SnapshotStore

    snapshot = snap([{"task_code": "A1"}])
    standards = {key: builtin_standards()[key] for key in ("P6", "DCMA")}
    job = cache.ScoreJob((), snapshot, SnapshotStore([snapshot]), None, standards)
    checks_run = []

    def run_metric(metric, context):
        checks_run.append(metric)
        job.cancelled = True  # replaced while this check runs

    monkeypatch.setattr("xerscope.analysis.quality.checks.running.run_metric", run_metric)
    job.run()
    assert len(checks_run) == 1
    assert job.results == {}
    assert job.done
