"""The session of a closed tab is freed without waiting for another one (ADR-0051), on a served app.

OWASP ASVS 5.0.0 14.2.2: sensitive data cached on the server is purged after use. A clean-up tested on
Streamlit's store alone passes while the server keeps the data, so a real server is run here, one browser tab
played over its WebSocket, with a page whose session holds an object that leaves a file behind when collected.
"""

import asyncio
import inspect
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from streamlit.runtime.app_session import AppSession
from streamlit.runtime.caching.ttl_cache import TTLCache
from streamlit.runtime.memory_session_storage import MemorySessionStorage
from websockets.sync.client import connect

from xerscope.app import remote_server

PAGE = """
import pathlib, weakref
import streamlit as st

class Held:
    pass

def marked(kind):
    held = Held()
    weakref.finalize(held, pathlib.Path(__file__).with_name(f"{kind}-{id(held)}").touch)
    return held

def draw():
    held = marked("drawn")  # in the closure of a fragment alone, as a window holds the series it lists
    st.fragment(lambda: held.__class__)()

if "held" not in st.session_state:
    st.session_state["held"] = marked("freed")
    draw()
"""
SERVER = """
import streamlit as st
from xerscope.app import remote_server

remote_server.EVERY_S = 0.5
app = st.App("page.py", lifespan=remote_server.lifespan)
"""
TTL_S = 2


@pytest.fixture
def port(tmp_path):
    """A server of the page, a disconnected session kept ``TTL_S`` seconds."""
    (tmp_path / "page.py").write_text(PAGE, encoding="utf-8")
    (tmp_path / "server.py").write_text(SERVER, encoding="utf-8")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        number = free.getsockname()[1]
    options = ["--server.port", str(number), "--server.headless", "true", "--server.address", "127.0.0.1"]
    options += ["--server.disconnectedSessionTTL", str(TTL_S), "--browser.gatherUsageStats", "false"]
    with (tmp_path / "server.log").open("w") as log:
        command = [sys.executable, "-m", "streamlit", "run", "server.py", *options]
        process = subprocess.Popen(command, cwd=tmp_path, stdout=log, stderr=log)
    deadline = time.monotonic() + 60
    while True:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{number}/_stcore/health", timeout=5).close()
            break
        except OSError:
            assert process.poll() is None and time.monotonic() < deadline, (tmp_path / "server.log").read_text()
            time.sleep(0.2)
    yield number
    process.terminate()
    process.wait(20)


def _open(port: int, session_id: str = ""):
    """Run the page in one tab and return its WebSocket and session id (``session_id``: a tab that comes back)."""
    origin = f"http://127.0.0.1:{port}"
    subprotocols = ["streamlit", "PLACEHOLDER_AUTH_TOKEN", session_id] if session_id else ["streamlit"]
    tab = connect(f"ws://127.0.0.1:{port}/_stcore/stream", origin=origin, subprotocols=subprotocols, max_size=None)
    message = BackMsg()
    message.rerun_script.page_script_hash = ""
    tab.send(message.SerializeToString())
    while True:
        answer = ForwardMsg()
        answer.ParseFromString(tab.recv(timeout=60))
        if answer.WhichOneof("type") == "new_session":
            session_id = answer.new_session.initialize.session_id
        if answer.WhichOneof("type") == "script_finished":
            return tab, session_id


def _freed(folder, within_s: float, sessions: int = 1) -> int:
    """Return how many sessions have been freed, what they hold and what they drew, waiting up to ``within_s``
    for ``sessions`` of them."""

    def counted() -> int:
        return min(len(list(folder.glob(f"{kind}-*"))) for kind in ("freed", "drawn"))

    deadline = time.monotonic() + within_s
    while counted() < sessions and time.monotonic() < deadline:
        time.sleep(0.2)
    return counted()


@pytest.mark.oracle("property")
def test_a_closed_tab_s_session_is_freed_with_no_other_session(port, tmp_path):
    """State transition (open, closed, expired) and its neighbour, an open tab, which is left alone."""
    stays, _ = _open(port)
    closed, _ = _open(port)
    assert _freed(tmp_path, TTL_S + 2) == 0  # open tabs, even idle
    closed.close()
    assert _freed(tmp_path, TTL_S + 8) == 1
    time.sleep(1)
    assert _freed(tmp_path, 0) == 1
    stays.close()  # the last tab of the server: nothing else will ever touch the store
    assert _freed(tmp_path, TTL_S + 8, sessions=2) == 2


@pytest.mark.oracle("property")
def test_a_tab_back_within_the_limit_keeps_its_session(port, tmp_path):
    tab, session_id = _open(port)
    tab.close()
    time.sleep(0.7)  # seen disconnected by the watch
    tab, back = _open(port, session_id)
    assert back == session_id
    assert _freed(tmp_path, TTL_S + 3) == 0
    tab.close()


@pytest.mark.oracle("characterization")
def test_the_attributes_of_streamlit_read_are_there():
    """When this fails after an update of Streamlit: look at ``Runtime._session_mgr``, the manager's
    ``_session_storage`` and ``is_active_session``, that storage's ``_cache`` (a ``TTLCache``) and
    ``AppSession._fragment_storage``."""
    from streamlit.runtime import Runtime, RuntimeConfig
    from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage
    from streamlit.runtime.memory_uploaded_file_manager import MemoryUploadedFileManager

    config = RuntimeConfig(
        script_path=__file__,
        media_file_storage=MemoryMediaFileStorage("/media"),
        uploaded_file_manager=MemoryUploadedFileManager("/upload"),
    )
    previous, Runtime._instance = Runtime._instance, None
    try:
        manager = Runtime(config)._session_mgr
    finally:
        Runtime._instance = previous
    assert callable(manager.is_active_session)
    assert isinstance(manager._session_storage, MemorySessionStorage)
    assert isinstance(manager._session_storage._cache, TTLCache)
    assert "_fragment_storage" in inspect.getsource(AppSession.__init__)


class _Job:
    cancelled = False


class _Session:
    def __init__(self, state, failing=False):
        self.session_state, self.failing, self.shut = state, failing, False
        self._fragment_storage = {}

    def shutdown(self):
        if self.failing:
            raise ValueError("secret.xer")
        self.shut = True


class _Runtime:
    """The attributes read, with a store a test fills."""

    def __init__(self):
        self._session_mgr = self
        self._session_storage = self
        self._cache = TTLCache(maxsize=4, ttl=60)

    def is_active_session(self, session_id):
        return session_id == "back"


@pytest.mark.oracle("property")
def test_a_disconnected_session_not_expired_is_left_whole():
    """Its tab can still come back: stored, not connected, seen by the previous pass too."""
    session = _Session({"kept": 1})
    info = type("Info", (), {"session": session})
    runtime = _Runtime()
    runtime._cache["waiting"] = info
    assert remote_server.free_closed_sessions(runtime, {"waiting": info}) == {"waiting": info}
    assert session.session_state == {"kept": 1} and not session.shut


@pytest.mark.oracle("property")
def test_a_session_s_threads_are_stopped_and_one_that_fails_keeps_no_other(caplog):
    """The log names the error's class only: a session holds file names."""
    jobs = {"_load_job": _Job(), "_score_job": None}
    broken, sound, back = _Session({}, failing=True), _Session(dict(jobs)), _Session({"kept": 1})
    sessions = {"a": broken, "b": sound, "back": back}
    seen = {key: type("Info", (), {"session": value}) for key, value in sessions.items()}
    assert remote_server.free_closed_sessions(_Runtime(), seen) == {}
    assert jobs["_load_job"].cancelled and sound.shut and sound.session_state == {}
    assert back.session_state == {"kept": 1} and not back.shut
    assert "ValueError" in caplog.text and "secret" not in caplog.text


@pytest.mark.oracle("property")
def test_a_store_that_moved_ends_the_watch_and_not_the_server(caplog, monkeypatch):
    monkeypatch.setattr(remote_server, "EVERY_S", 0)
    asyncio.run(asyncio.wait_for(remote_server._watch(object()), 5))
    assert "not freed" in caplog.text
