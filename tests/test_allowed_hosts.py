"""The app of a workstation, served without a sign-in, answers under the names of this computer only.

OWASP ASVS 5.0.0 4.4.2: "during the initial HTTP WebSocket handshake, the Origin header field is checked against a
list of origins allowed for the application". Streamlit accepts an Origin equal to the request's Host, whatever the
Host, so a page whose name is made to resolve to 127.0.0.1 (DNS rebinding) is the app's own origin. The rebinding is
not staged: the client dials 127.0.0.1 and sends the two headers a browser would send for that name.
"""

import socket
import subprocess
import time

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from xerscope import cli

HANDSHAKE_DONE, REFUSED = 101, 403


def _free_port() -> int:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


def _launch(port, log, monkeypatch) -> subprocess.Popen:
    """Start the command `xerscope app` builds, with nothing of the caller's own settings."""
    for name in ("STREAMLIT_SERVER_ALLOWED_HOSTS", "XERSCOPE_SIGN_IN"):
        monkeypatch.delenv(name, raising=False)
    launched = {}
    monkeypatch.setattr(cli.subprocess, "call", lambda command, **options: launched.update(options, args=command))
    cli.main(["app", "--port", str(port)])
    return subprocess.Popen(**launched, stdout=log, stderr=log)


def _wait_until_it_listens(process, port):
    deadline = time.monotonic() + 60
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=5).close()
            return
        except OSError:
            assert process.poll() is None and time.monotonic() < deadline, "the app did not start"
            time.sleep(0.2)


def _stop(process):
    """Stop the server this test started, killed when it is slow, so that the test's own result is the one shown."""
    process.terminate()
    try:
        process.wait(20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(20)


def _handshake_status(name, port) -> int:
    """Return the HTTP status of the page's WebSocket when Host and Origin both carry this name."""
    try:
        with connect(
            f"ws://{name}:{port}/_stcore/stream",
            sock=socket.create_connection(("127.0.0.1", port)),
            origin=f"http://{name}:{port}",
            subprotocols=["streamlit"],
        ) as page:
            return page.response.status_code
    except InvalidStatus as refusal:
        return refusal.response.status_code


@pytest.mark.oracle("standard")
def test_the_served_app_opens_no_session_under_a_name_that_is_not_this_computer(tmp_path, monkeypatch):
    """Equivalence classes of Host = Origin: the three names of this computer (handshake done, 101),
    a foreign name and one that only begins with localhost (refused, 403)."""
    port = _free_port()
    with (tmp_path / "server.log").open("w") as log:
        process = _launch(port, log, monkeypatch)
        try:
            _wait_until_it_listens(process, port)
            own = {name: _handshake_status(name, port) for name in ("localhost", "127.0.0.1", "[::1]")}
            foreign = {name: _handshake_status(name, port) for name in ("rebind.example", "localhost.rebind.example")}
        finally:
            _stop(process)
    assert own == dict.fromkeys(own, HANDSHAKE_DONE)
    assert foreign == dict.fromkeys(foreign, REFUSED)
