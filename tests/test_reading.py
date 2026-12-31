"""The files read on worker processes (app/base/reading.py): same snapshots as one after the other, an
unreadable file reported without stopping the others, and a stop that drops the files not started."""

import functools
import sys
import threading
import types
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import pytest
from xerkit import todo, xer_text

import xerscope
from xerscope.app.base import reading
from xerscope.app.base.reading import read_update, read_updates, worker_count
from xerscope.app.files import loading
from xerscope.xer import load_snapshot


@pytest.fixture(scope="module")
def items(sample_dir):
    return [(p.name, p.read_bytes()) for p in sorted(sample_dir.glob("*.xer"))[:4]]


def test_worker_count_follows_the_variable_and_never_exceeds_the_files(monkeypatch):
    monkeypatch.setattr("os.cpu_count", lambda: 8)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")
    assert worker_count(10) == 2 and worker_count(1) == 1
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "1")
    assert worker_count(10) == 1


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("asked", "expected"), [("3", 3), ("4", 4), ("5", 4), ("16", 4)])
def test_a_value_above_two_is_followed_up_to_one_process_per_core(monkeypatch, asked, expected):
    # the host's owner raises it with the memory cap (docs/deploy.md section 7); past the cores it only costs memory
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", asked)
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    assert worker_count(10) == expected
    assert worker_count(2) == 2


@pytest.mark.oracle("property")
def test_without_the_variable_two_files_at_most_are_read_at_once(monkeypatch):
    # each process holds the file it reads, about 1.1 GB for a 40 MB export: a small PC is not filled by default
    monkeypatch.delenv("XERSCOPE_LOAD_WORKERS", raising=False)
    monkeypatch.setattr("os.cpu_count", lambda: 32)
    assert worker_count(10) == 2


@pytest.mark.parametrize("asked", ["", "0", "-1", "two", "\u00b2", "1.5"])
def test_an_unusable_variable_falls_back_to_the_default(monkeypatch, asked):
    # "\u00b2".isdigit() is True but int() refuses it: the reading thread died on it, the series half read
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", asked)
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    assert worker_count(10) == 2
    monkeypatch.setattr("os.cpu_count", lambda: 1)
    assert worker_count(10) == 1


@pytest.fixture
def on_workers(monkeypatch):
    """The names ``_read_on_workers`` yielded: the files that went through a worker process. The serial
    loop of ``read_updates`` reads the others in the calling process and is not counted.

    ``__main__`` is an empty module here: AppTest leaves its script there, and a worker started by ``spawn`` would run
    that script again and die."""
    monkeypatch.setitem(sys.modules, "__main__", types.ModuleType("__main__"))
    names = []
    real = reading._read_on_workers

    def counting(*args):
        for result in real(*args):
            names.append(result[0])
            yield result

    monkeypatch.setattr(reading, "_read_on_workers", counting)
    return names


@pytest.mark.parametrize("workers", ["1", "2"])
def test_every_file_is_read_as_one_after_the_other(items, monkeypatch, workers, on_workers):
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", workers)
    results = {name: snapshot for name, snapshot, _ in read_updates(items, {})}
    # one worker reads here; two workers read every file in a worker process, not the serial fallback
    assert sorted(on_workers) == (sorted(name for name, _ in items) if workers == "2" else [])
    assert set(results) == {name for name, _ in items}
    for name, data in items:
        expected = load_snapshot(data, name=name)
        assert results[name].data_date == expected.data_date
        assert results[name].activities["task_code"].tolist() == expected.activities["task_code"].tolist()


def test_an_unreadable_file_is_named_and_the_others_load(items, monkeypatch):
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")
    results = {name: snapshot for name, snapshot, _ in read_updates([*items, ("broken.xer", b"not an xer")], {})}
    assert isinstance(results["broken.xer"], str) and results["broken.xer"].startswith("broken.xer: ")
    assert all(not isinstance(results[name], str) for name, _ in items)


@pytest.mark.parametrize("workers", ["1", "2"])
def test_a_stop_drops_the_files_not_started(items, monkeypatch, workers, on_workers):
    """The first file is read, then stopped() is true before each next one: by hand, exactly 1 of the 4
    files is yielded, on the serial loop with one worker and on the pool (which stops its own loop) with two."""
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", workers)
    read = []
    for name, _, _ in read_updates(items, {}, stopped=lambda: len(read) >= 1):
        read.append(name)
    assert len(read) == 1
    assert len(on_workers) == (1 if workers == "2" else 0)  # the pool path ran, and stopped after one


@pytest.mark.oracle("property")
def test_a_stopped_load_keeps_its_turn_until_the_files_under_way_are_read(monkeypatch):
    """``Executor.shutdown``: "Any futures that are completed or running won't be cancelled". The next load starts its
    own processes, so the turn is given back once these have ended. Two workers: w0 is read, the others are held, and
    the load is replaced by the time w0 is handed back."""
    release, started = threading.Event(), []

    def held(name, data, chosen_project):
        started.append(name)
        if name != "w0.xer":
            release.wait(30)
        return name, "read", {}

    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")
    monkeypatch.setattr("os.cpu_count", lambda: 2)
    monkeypatch.setattr(reading, "ProcessPoolExecutor", lambda workers, mp_context: ThreadPoolExecutor(workers))
    monkeypatch.setattr(reading, "read_update", held)
    job = loading.LoadJob([(f"w{week}.xer", b"") for week in range(6)], {})
    real_read_updates = reading.read_updates
    monkeypatch.setattr(
        loading, "read_updates", lambda items, choices, _: real_read_updates(items, choices, lambda: True)
    )
    thread = threading.Thread(target=job.run, daemon=True)
    thread.start()
    thread.join(1)
    waiting = thread.is_alive(), loading._ONE_LOAD.locked()
    release.set()
    thread.join(30)
    assert waiting == (True, True)
    assert job.done and not loading._ONE_LOAD.locked()
    assert not {"w4.xer", "w5.xer"} & set(started)  # the files still queued are never read


class PoolWithOneFailure:
    """Stand for the process pool: each file read at once, but the third future raises ``error``."""

    error: Exception

    def __init__(self, *_, **__):
        self.submitted = 0

    def submit(self, function, *arguments):
        self.submitted += 1
        future = Future()
        if self.submitted == 3:
            future.set_exception(self.error)
        else:
            future.set_result(function(*arguments))
        return future

    def shutdown(self, **_):
        """Nothing to stop: no process was started."""


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("error", "from_the_pool"),
    [
        (MemoryError(), ["w0.xer", "w1.xer", "w3.xer", "w4.xer"]),
        (TypeError("cannot pickle"), ["w0.xer", "w1.xer", "w3.xer", "w4.xer"]),
        (BrokenProcessPool(), ["w0.xer", "w1.xer"]),
        (OSError(), ["w0.xer", "w1.xer"]),
        (RuntimeError(), ["w0.xer", "w1.xer"]),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else None,
)
def test_no_file_is_lost_when_a_worker_cannot_hand_it_back(monkeypatch, on_workers, error, from_the_pool):
    """Decision table on what the third of five futures raises ("If the call raised an exception, this method will
    raise the same exception", Python 3.13, Future.result). A snapshot that cannot be pickled back concerns that
    file alone: only it is read here. A pool that fails ends there: the third file and the next two are read here."""
    files = [(f"w{week}.xer", xer_text([todo("A1")]).encode("cp1252")) for week in range(5)]
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")
    monkeypatch.setattr("os.cpu_count", lambda: 2)
    monkeypatch.setattr(PoolWithOneFailure, "error", error, raising=False)
    monkeypatch.setattr(reading, "ProcessPoolExecutor", PoolWithOneFailure)
    monkeypatch.setattr(reading, "as_completed", iter)  # the files finish in the order they were handed out
    results = {name: snapshot for name, snapshot, _ in read_updates(files, {})}
    assert on_workers == from_the_pool
    assert sorted(results) == [name for name, _ in files]
    assert [name for name, snapshot in results.items() if isinstance(snapshot, str)] == []


def _out_of_memory_on_the_third(data, name, project_id):
    """Parse as ``load_snapshot`` does, but raise a ``MemoryError`` without text on w2.xer."""
    if name == "w2.xer":
        raise MemoryError
    return load_snapshot(data, name=name, project_id=project_id)


@pytest.mark.oracle("property")
def test_a_file_the_memory_cannot_hold_says_so(monkeypatch):
    """The third result cannot be handed back, then the read in the thread runs out of memory too: the line of that
    file gives the cause, where ``str(MemoryError())`` is empty."""
    files = [(f"w{week}.xer", xer_text([todo("A1")]).encode("cp1252")) for week in range(5)]
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")
    monkeypatch.setattr("os.cpu_count", lambda: 2)
    monkeypatch.setattr(PoolWithOneFailure, "error", MemoryError(), raising=False)
    monkeypatch.setattr(reading, "ProcessPoolExecutor", PoolWithOneFailure)
    monkeypatch.setattr(reading, "as_completed", iter)
    monkeypatch.setattr(reading, "read_update", functools.partial(read_update, parse=_out_of_memory_on_the_third))
    results = {name: result for name, result, _ in read_updates(files, {})}
    assert results["w2.xer"] == "w2.xer: not enough memory to read the file"
    assert [name for name, result in results.items() if isinstance(result, str)] == ["w2.xer"]


@pytest.mark.oracle("property")
def test_an_error_without_text_is_named_by_its_type():
    assert reading.error_text("a.xer", RecursionError()) == "a.xer: RecursionError"


def test_the_parse_cache_entries_name_the_file_and_its_content(items):
    name, snapshot, cache = read_update(*items[0], None)
    ((key, cached),) = cache.items()
    assert key[0] == name and len(key[1]) == 64 and key[2] is None and cached is snapshot


def test_a_worker_does_not_run_the_app_script(items, monkeypatch, capfd, on_workers):
    """Streamlit installs the app script as ``__main__`` (a module with no spec, ``__file__`` the
    script); a ``spawn`` worker runs that file again as ``__mp_main__`` before its first task. The
    script must draw nothing there: it ran the whole app with no session, one "missing
    ScriptRunContext" warning per Streamlit call, in every worker."""
    app = types.ModuleType("__main__")
    app.__file__ = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
    monkeypatch.setitem(sys.modules, "__main__", app)
    monkeypatch.setenv("XERSCOPE_LOAD_WORKERS", "2")
    results = {name: snapshot for name, snapshot, _ in read_updates(items, {})}
    assert all(not isinstance(snapshot, str) for snapshot in results.values()) and len(results) == len(items)
    assert len(on_workers) == len(items)  # every file really went through a worker, so the check below means something
    assert "ScriptRunContext" not in capfd.readouterr().err


def test_an_error_names_its_file_once():
    from xerscope.app.base.reading import error_text
    from xerscope.xer import XerError

    assert error_text("a.xer", XerError("a.xer: PROJECT or TASK table missing")) == (
        "a.xer: PROJECT or TASK table missing"
    )
    assert error_text("a.xer", KeyError("task_id")) == "a.xer: 'task_id'"
