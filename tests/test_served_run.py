"""The real server of a sign-in, over TLS: what HTTP gives a reader before and after "Sign out" (ADR-0031).

OWASP ASVS 5.0.0 7.4.1: once a session is ended, the server allows no further use of it. oauth2-proxy's cookie
stays good until its 8 hours, so the app itself refuses the files: static files, /media/ (what a download
button serves) and uploads. 10.5.2: the reader is named by the claim sub; the email is a label.

The command is the one `xerscope app` builds; the browser is played over the page's WebSocket, the ID token is
the one oauth2-proxy would add to each request (tests/idtoken.py).
"""

import datetime
import os
import re
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.request

import idtoken
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from streamlit.proto.WidgetStates_pb2 import WidgetStates
from websockets.sync.client import connect

from xerscope import cli
from xerscope.sample import generate

SUB = "7f3c1a52-0000-4000-8000-000000000001"  # idtoken.claims' reader
REFUSED = 403


def _certificate(folder):
    """Write a key and a certificate for localhost, as deploy/pki.sh gives the app its own."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.UTC)
    builder = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
    builder = builder.serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
    builder = builder.not_valid_after(now + datetime.timedelta(days=1))
    builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
    pem = serialization.Encoding.PEM
    (folder / "app.crt").write_bytes(builder.sign(key, hashes.SHA256()).public_bytes(pem))
    private = serialization.PrivateFormat.PKCS8
    (folder / "app.key").write_bytes(key.private_bytes(pem, private, serialization.NoEncryption()))


class Server:
    """The app `xerscope app` starts with the sign-in required, on a free port of this machine."""

    def __init__(self, folder, monkeypatch):
        generate(folder / "data", weeks=2)
        idtoken.write_keys(folder / "jwks.json")
        (folder / "readers").write_text(f"# one sub per line\n{SUB}\n", encoding="utf-8")
        _certificate(folder)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        settings = {
            "XERSCOPE_SIGN_IN": "required",
            "XERSCOPE_READERS": str(folder / "readers"),
            "XERSCOPE_ISSUER": idtoken.ISSUER,
            "XERSCOPE_OIDC_CLIENT_ID": idtoken.CLIENT,
            "XERSCOPE_ISSUER_KEYS": str(folder / "jwks.json"),
            "XERSCOPE_PATH": "abc",
            "XERSCOPE_DATA": str(folder / "data"),
            "XERSCOPE_DATA_LOCKED": "true",
            "STREAMLIT_SERVER_SSL_CERT_FILE": str(folder / "app.crt"),
            "STREAMLIT_SERVER_SSL_KEY_FILE": str(folder / "app.key"),
        }
        for name, value in settings.items():
            monkeypatch.setenv(name, value)
        launched = {}
        monkeypatch.setattr(cli.subprocess, "call", lambda command, env, cwd: launched.update(c=command, e=env, d=cwd))
        cli.main(["app", "--port", str(self.port)])
        monkeypatch.undo()
        self.log = folder / "server.log"
        with self.log.open("w") as out:
            self.process = subprocess.Popen(launched["c"], env=launched["e"], cwd=launched["d"], stdout=out, stderr=out)
        self.tls = ssl.create_default_context(cafile=str(folder / "app.crt"))
        deadline = time.monotonic() + 60
        while True:
            try:
                self.get("/_stcore/health")
                return
            except OSError:
                assert self.process.poll() is None and time.monotonic() < deadline, self.log.read_text()
                time.sleep(0.2)

    def stop(self):
        """Stop the server this test started."""
        self.process.terminate()
        try:
            self.process.wait(20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(20)

    def get(self, path, authorization=None, method="GET"):
        """Return the status and the body of a request as Caddy would send it on."""
        headers = {"Authorization": authorization} if authorization else {}
        request = urllib.request.Request(f"https://localhost:{self.port}{path}", headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, context=self.tls, timeout=30) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


def open_socket(server, authorization):
    """Return the page's WebSocket, opened as the browser does from the app's own origin."""
    address = f"localhost:{server.port}"
    return connect(
        f"wss://{address}/_stcore/stream",
        ssl=server.tls,
        origin=f"https://{address}",
        subprotocols=["streamlit"],
        additional_headers={"Authorization": authorization},
        max_size=None,
    )


class Page:
    """One browser tab: what its last run drew, over its WebSocket."""

    def __init__(self, socket_):
        self.socket, self.pages, self.page = socket_, {}, ""

    def run(self, widgets=(), fragment="", page=None):
        """Rerun the script with these widget values; keep the elements drawn, with their fragment."""
        self.page = self.page if page is None else page
        message = BackMsg()
        message.rerun_script.page_script_hash = self.page
        message.rerun_script.fragment_id = fragment
        states = WidgetStates()
        for widget, field, value in widgets:
            setattr(states.widgets.add(id=widget), field, value)
        message.rerun_script.widget_states.CopyFrom(states)
        self.socket.send(message.SerializeToString())
        self.drawn = []
        while True:
            answer = ForwardMsg()
            answer.ParseFromString(self.socket.recv(timeout=60))
            kind = answer.WhichOneof("type")
            if kind == "navigation":
                self.pages = {entry.page_name: entry.page_script_hash for entry in answer.navigation.app_pages}
            if kind == "delta" and answer.delta.WhichOneof("type") == "new_element":
                element = answer.delta.new_element
                name = element.WhichOneof("type")
                self.drawn.append((name, getattr(element, name), answer.delta.fragment_id))
            if kind == "script_finished" and answer.script_finished != answer.FINISHED_EARLY_FOR_RERUN:
                return

    def find(self, kind, label=""):
        for name, element, fragment in self.drawn:
            if name == kind and getattr(element, "label", "").startswith(label):
                return element, fragment
        raise AssertionError(f"no {kind} {label!r} in {[name for name, _, _ in self.drawn]}")

    def click(self, kind, label, extra=()):
        element, fragment = self.find(kind, label)
        self.run([*extra, (element.id, "trigger_value", True)], fragment)

    def make_a_download(self) -> str:
        """Read the demo series and return the /media/ address a download button of the export page gives."""
        self.run()
        self.click("button", "Files")
        self.click("button", "Select all")
        self.click("button", "Done")  # the files; the Baseline window follows
        choice, fragment = self.find("selectbox", "Baseline")
        none = (choice.id, "string_value", "None")
        self.run([none], fragment)
        self.click("button", "Done", extra=[none])
        self.run(page=self.pages["Export for Power BI"])
        self.click("button", "Prepare")
        return self.find("download_button")[0].url


@pytest.mark.oracle("standard")
def test_the_files_are_served_while_the_reader_is_signed_in_and_refused_after_sign_out(tmp_path, monkeypatch):
    server, sockets = Server(tmp_path, monkeypatch), []
    try:
        time.sleep(1.1)  # a sign-in after the start, in whole seconds as the token's iat
        signed_in = int(time.time())
        token = idtoken.bearer(idtoken.claims(signed_in))
        status, index = server.get("/", token)
        assert status == 200
        script = re.search(r'src="\./(static/[^"]+\.js)"', index.decode()).group(1)
        sockets = [open_socket(server, token).__enter__() for _ in range(2)]
        download_tab, other_tab = (Page(each) for each in sockets)
        media = download_tab.make_a_download()
        assert media.startswith("/media/")
        font = "/app/static/IBMPlexSans-latin-wght.woff2"
        files = ["/", "/" + script, font, media]
        assert [server.get(path, token)[0] for path in files] == [200] * len(files)

        other_tab.run()
        other_tab.run(page=other_tab.pages["My sessions"])
        shown = "".join(getattr(element, "body", "") for _, element, _ in other_tab.drawn)
        assert "ann@example.com" in shown.replace("\u2060", "").replace(
            "\\", ""
        )  # the label, without md_text's escapes
        other_tab.click("link_button", "Sign out")  # the download tab does not run again: its file stays held

        assert [server.get(path, token)[0] for path in files] == [REFUSED] * len(files)
        assert server.get("/_stcore/upload_file/any/file", token, method="PUT")[0] == REFUSED
        status, body = server.get("/", token)
        assert status == REFUSED and b'href="/abc/oauth2/sign_out?rd=/abc/"' in body  # the way back in
        assert server.get("/_stcore/health") == (200, b"ok")  # the container's check, without a token
        assert server.get("/_stcore/host-config")[0] == 200  # server options: an open page reconnects through it
        assert [server.get(path)[0] for path in files] == [REFUSED] * len(files)  # no token: nothing
        stranger = idtoken.bearer(idtoken.claims(signed_in, sub="another-account"))  # the same email
        assert server.get(media, stranger)[0] == REFUSED
        again = idtoken.bearer(idtoken.claims(signed_in + 1))  # the passkey again: a new sign-in
        assert [server.get(path, again)[0] for path in ("/", media)] == [200, 200]  # the file was still there
        # read before the stop: uvicorn 0.58.0 writes a traceback when it is stopped while a page is closing
        assert "Traceback" not in server.log.read_text(encoding="utf-8")
    finally:
        for each in sockets:
            each.close()
        server.stop()
    log = server.log.read_text(encoding="utf-8")
    assert f"request refused: This session was ended. reader='{SUB}'" in log
    assert token.split()[1] not in log
    assert "ann@example.com" not in log
    assert os.path.basename(media) not in log
