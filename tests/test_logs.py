"""deploy/logs/: the lines of the app's machine reach the logs machine, whole and once it is back (ADR-0045).

Two rsyslogd run here on the files of deploy/logs/, one as each machine: only the addresses, the ports and
the folders are replaced. Expected values: OWASP ASVS 5.0.0 16.4.2 (a line sent cannot be changed) and 16.4.3
(sent securely to a separate system, for alerting), and the choice of the maintainer of 2026-12-24.
"""

import re
import shutil
import socket
import socketserver
import subprocess
import threading
import time
from pathlib import Path

import pytest
from conftest import missing

pytestmark = pytest.mark.oracle("standard")

LOGS = Path(__file__).parents[1] / "deploy" / "logs"
# the shape of caddy-auth's access log (deploy/Caddyfile.auth: console wrapper), addresses of RFC 5737
CADDY = (
    'INFO http.log.access.log0 handled request {{"request": {{"client_ip": "203.0.113.7", "method": "POST", '
    '"uri": "{uri}", "headers": {{"User-Agent": ["test"]}}}}, "size": 60, "status": {status}}}'
)
PASSKEY = "/api/webauthn/login/finish"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait(is_true, seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if is_true():
            return True
        time.sleep(0.1)
    return False


class _Mailbox(socketserver.ThreadingTCPServer):
    """An SMTP server that keeps what it is given."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.mails: list[str] = []
        super().__init__(("127.0.0.1", 0), _SmtpSession)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class _SmtpSession(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 test\r\n")
        while line := self.rfile.readline():
            if line.upper().startswith(b"DATA"):
                self.wfile.write(b"354 go\r\n")
                mail = b""
                while not mail.endswith(b"\r\n.\r\n"):
                    mail += self.rfile.readline()
                self.server.mails.append(mail.decode())
            self.wfile.write(b"250 ok\r\n")


class _Machines:
    """The app's machine and the logs one, each an rsyslogd on its file of deploy/logs/."""

    def __init__(self, folder: Path):
        self.folder, self.port, self.mailbox, self.running = folder, _free_port(), _Mailbox(), {}
        shutil.copy(LOGS / "certs.sh", folder)
        subprocess.run(["sh", "certs.sh"], cwd=folder, check=True, capture_output=True)
        for name in ("app", "logs"):
            (folder / f"spool-{name}").mkdir()

    def start(self, name: str, pki: str | None = None):
        file = {"app": "send.conf", "logs": "receive.conf"}[name]
        text = (LOGS / file).read_text(encoding="utf-8")
        for old, new in {
            "/etc/rsyslog.d/xerscope": str(self.folder / "log-pki" / (pki or name)),
            "/var/log/xerscope": str(self.folder / "received"),
            "<logs-address>": "127.0.0.1",
            'port="6514"': f'port="{self.port}"',
            'port="25"': f'port="{self.mailbox.server_address[1]}"',
            'action.resumeInterval="30"': 'action.resumeInterval="1"',
        }.items():
            text = text.replace(old, new)
        head = f'global(workDirectory="{self.folder}/spool-{name}")\n'
        if name == "app":
            head += f'module(load="imuxsock" SysSock.Use="off")\ninput(type="imuxsock" Socket="{self.folder}/log")\n'
        config = self.folder / f"{name}.conf"
        config.write_text(head + text, encoding="utf-8")
        if name == "app":  # the socket of a run whose power was cut
            (self.folder / "log").unlink(missing_ok=True)
        command = ["rsyslogd", "-n", "-f", str(config), "-i", str(self.folder / f"{name}.pid")]
        output = (self.folder / f"{name}.out").open("a")
        self.running[name] = subprocess.Popen(command, stdout=output, stderr=output)
        if name == "app":
            assert _wait((self.folder / "log").exists), (self.folder / "app.out").read_text()

    def stop(self, name: str):
        process = self.running.pop(name)
        process.terminate()
        process.wait(timeout=20)

    def cut_the_power_of(self, name: str):
        process = self.running.pop(name)
        process.kill()
        process.wait(timeout=20)
        (self.folder / f"{name}.pid").unlink()

    def log(self, *lines: str):
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            client.connect(str(self.folder / "log"))
            for line in lines:
                client.send(f"<30>caddy-auth: {line}".encode())

    def received(self) -> str:
        return "".join(path.read_text() for path in sorted((self.folder / "received").glob("*.log")))


@pytest.fixture
def machines(tmp_path):
    if not shutil.which("rsyslogd") or not list(Path("/usr/lib").glob("*/rsyslog/omrelp.so")):
        missing("rsyslog", "apt-get install rsyslog rsyslog-relp")
    pair = _Machines(tmp_path)
    yield pair
    for name in list(pair.running):
        pair.stop(name)
    pair.mailbox.shutdown()


def _lines_across_an_outage(machines, during) -> set[str]:
    """Lines 0-99 while the logs machine is on, 100-199 while it is off, 200-299 once it is back: those received."""
    machines.start("logs")
    machines.start("app")
    machines.log(*(f"line-{number:03}" for number in range(100)))
    assert _wait(lambda: "line-099" in machines.received()), (machines.folder / "app.out").read_text()
    machines.cut_the_power_of("logs")
    machines.log(*(f"line-{number:03}" for number in range(100, 200)))
    time.sleep(4)  # the sender tries, fails and keeps them
    during()
    machines.start("logs")
    machines.log(*(f"line-{number:03}" for number in range(200, 300)))
    assert _wait(lambda: "line-299" in machines.received())
    return set(re.findall(r"line-\d{3}", machines.received()))


def test_no_line_is_lost_while_the_logs_machine_is_off(machines):
    assert len(_lines_across_an_outage(machines, during=lambda: None)) == 300


@pytest.mark.parametrize("end", ["stop", "cut_the_power_of"])
def test_a_restart_of_the_app_machine_meanwhile_loses_two_lines_at_most(machines, end):
    """The line refused when the connection broke and the one being retried; the app's own journal keeps both."""

    def restart():
        getattr(machines, end)("app")
        machines.start("app")

    assert len(_lines_across_an_outage(machines, during=restart)) >= 298


def test_five_failed_sign_ins_send_one_mail_without_the_address(machines):
    """Four refusals: no mail. A success and another page's 404 do not count. The fifth refusal: one mail."""
    machines.start("logs")
    machines.start("app")
    code = "/api/one-time-access-token/REDACTED"
    refusals = [(PASSKEY, 400), (PASSKEY, 429), (code, 404), (code, 400)]
    others = [(PASSKEY, 200), ("/favicon.ico", 404)]
    machines.log(*(CADDY.format(uri=uri, status=status) for uri, status in refusals + others), "four")
    assert _wait(lambda: "four" in machines.received())
    assert not _wait(lambda: machines.mailbox.mails, 1)
    machines.log(CADDY.format(uri=PASSKEY, status=400))
    assert _wait(lambda: machines.mailbox.mails)
    assert not _wait(lambda: len(machines.mailbox.mails) > 1, 1)
    assert "Subject: xerscope: repeated failed sign-ins" in machines.mailbox.mails[0]
    assert "203.0.113.7" not in machines.mailbox.mails[0]


def test_a_sender_without_the_app_certificate_is_refused(machines):
    """The logs machine's own certificate comes from the same authority: the name on it is what refuses it."""
    machines.start("logs")
    machines.start("app", pki="logs")
    machines.log("intruder")
    assert not _wait(lambda: "intruder" in machines.received(), 4)


def test_a_line_break_in_a_message_does_not_make_a_second_line(machines):
    """ASVS 16.4.1: a sender cannot write a line that looks like another one's."""
    machines.start("logs")
    machines.start("app")
    machines.log("first\n2026-12-24T00:00:00+00:00 forged")
    assert _wait(lambda: "forged" in machines.received())
    assert len(machines.received().splitlines()) == 1


def test_the_logs_are_kept_as_long_as_the_sign_ins_of_pocket_id():
    compose = (LOGS.parent / "compose.yaml").read_text(encoding="utf-8")
    days = re.search(r'AUDIT_LOG_RETENTION_DAYS: "(\d+)"', compose)[1]
    assert f"e /var/log/xerscope - - - m:{days}d" in (LOGS / "retention.conf").read_text(encoding="utf-8")
