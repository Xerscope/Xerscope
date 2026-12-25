"""deploy/logs/certificates.py: the daily look at the certificates of the stack (ADR-0046).

The certificates are made here with exact dates; Certificate Transparency's search is a server of this test that
answers as Cert Spotter's API documents (sslmate.com/help/reference/ct_search_api_v1: a list of issuances with
``id``, ``pubkey_sha256``, ``not_after``; the next page asked with ``after``; an empty list at the end).
Expected values: ADR-0046 (a quarter of a public certificate's lifetime, 30 days of an internal one, the public
key and never the serial number) and the maintainer's requirement of 2026-12-24 that a check which could not be
made is never taken for one that passed.
"""

import datetime
import http.server
import importlib.util
import json
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

pytestmark = pytest.mark.oracle("standard")
pytest.importorskip("syslog", reason="the script runs on the Linux host only")

SCRIPT = Path(__file__).parents[1] / "deploy" / "logs" / "certificates.py"
spec = importlib.util.spec_from_file_location("certificates", SCRIPT)
certificates = importlib.util.module_from_spec(spec)
sys.modules["certificates"] = certificates  # its dataclass reads its module there
spec.loader.exec_module(certificates)

APP, AUTH = "xerscope.example.ts.net", "xerscope-auth.example.ts.net"
NOW = datetime.datetime(2026, 12, 24, 12, tzinfo=datetime.UTC)
DAY = datetime.timedelta(days=1)
SECOND = datetime.timedelta(seconds=1)


def make_certificate(path: Path, start: datetime.datetime, end: datetime.datetime) -> str:
    """Write a certificate valid from ``start`` to ``end``; return the SHA-256 of its public key, as CT gives it."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, path.stem)])
    builder = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
    builder = builder.serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(builder.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))
    public = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    digest = hashes.Hash(hashes.SHA256())
    digest.update(public)
    return digest.finalize().hex()


class Stack:
    """A project folder with its certificates, and the search's answers per name."""

    def __init__(self, folder: Path):
        self.folder, self.pages, self.status, self.asked = folder, {}, 200, []
        self.keys = {name: self.public(name, NOW - 30 * DAY, NOW + 60 * DAY) for name in (APP, AUTH)}
        make_certificate(folder / "pki" / "ca.crt", NOW - DAY, NOW + 300 * DAY)
        for name, key in self.keys.items():
            self.logged(name, [key])

    def public(self, name: str, start: datetime.datetime, end: datetime.datetime) -> str:
        node = "app" if name == APP else "auth"
        path = self.folder / "caddy-data" / node / "caddy" / "certificates" / "acme" / name / f"{name}.crt"
        return make_certificate(path, start, end)

    def logged(self, name: str, *pages: list[str]):
        items = iter(range(1, 1000))
        self.pages[name] = [
            [{"id": str(next(items)), "pubkey_sha256": key, "not_after": "2027-02-22T00:00:00Z"} for key in page]
            for page in pages
        ]

    def look(self, now: datetime.datetime = NOW) -> str:
        return certificates.look(self.folder, [APP, AUTH], self.url, now.timestamp())


class Search(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        stack = self.server.stack
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))
        stack.asked.append(query | {"authorization": self.headers.get("Authorization")})
        pages, after = stack.pages[query["domain"]], query["after"]
        seen = [
            index for index, page in enumerate(pages) if isinstance(page, list) and page and page[-1]["id"] == after
        ]
        start = seen[0] + 1 if seen else 0
        page = pages[start] if start < len(pages) else []
        body = page if isinstance(page, bytes) else json.dumps(page).encode()
        self.send_response(stack.status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *arguments):
        pass


@pytest.fixture
def stack(tmp_path):
    made = Stack(tmp_path)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Search)
    server.stack = made
    threading.Thread(target=server.serve_forever, daemon=True).start()
    made.url = f"http://127.0.0.1:{server.server_address[1]}/v1/issuances"
    yield made
    server.shutdown()


def test_every_certificate_well_and_known_is_ok(stack):
    assert stack.look() == f"ok: {APP} 60 days, {AUTH} 60 days; no unknown certificate"
    assert {query["domain"] for query in stack.asked} == {APP, AUTH}
    assert {query["match_wildcards"] for query in stack.asked} == {"true"}
    assert {query["authorization"] for query in stack.asked} == {None}
    assert set((stack.folder / "caddy-data" / "known-keys").read_text().split()) == set(stack.keys.values())


def test_an_account_s_key_is_sent_when_there_is_one(stack):
    (stack.folder / "caddy-data" / "certspotter-token").write_text("k2_example\n")
    stack.look()
    assert {query["authorization"] for query in stack.asked} == {"Bearer k2_example"}


@pytest.mark.parametrize("pages", [1, 2], ids=["first page", "second page"])
def test_a_certificate_with_a_key_we_do_not_hold_is_a_problem(stack, pages):
    ours, other = stack.keys[APP], "ab" * 32
    stack.logged(APP, *([[ours, other]] if pages == 1 else [[ours], [other]]))
    line = stack.look()
    assert line.startswith(f"problem: a certificate for {APP} with a key we do not hold, {other}")
    assert ours not in line


def test_a_key_accepted_by_hand_or_held_before_a_renewal_is_ours(stack):
    assert stack.look().startswith("ok:")
    before = stack.keys[APP]
    renewed = stack.public(APP, NOW, NOW + 90 * DAY)  # Caddy makes a new key at each renewal
    (stack.folder / "caddy-data" / "known-keys").open("a").write("cd" * 32 + " tailscaled's, before the move\n")
    stack.logged(APP, [before, "cd" * 32, renewed])
    assert stack.look().startswith("ok:")


@pytest.mark.parametrize(
    ("status", "page", "said"),
    [
        (429, [], "HTTP Error 429"),
        (502, b"<html>bad gateway</html>", "HTTP Error 502"),
        (200, b"<html>", "the search failed"),
        (200, b'{"code": "rate_limited"}', "something else than a list"),
        (200, b'[{"id": "1"}]', "lacks 'pubkey_sha256'"),
        (200, [], "does not show our own certificate"),
    ],
    ids=["limit", "error", "truncated", "not a list", "a field gone", "our certificate absent"],
)
def test_a_search_that_fails_or_says_nothing_of_ours_is_never_ok(stack, status, page, said):
    stack.status, stack.pages[APP], stack.pages[AUTH] = status, [page], [page]
    line = stack.look()
    assert line.startswith("could not look: ") and said in line, line


def test_a_search_that_is_not_there_is_never_ok(stack):
    stack.url = "http://127.0.0.1:1/v1/issuances"
    assert stack.look().startswith("could not look: the search failed")


def test_an_answer_without_end_is_not_trusted(stack):
    stack.logged(APP, *[[stack.keys[APP]]] * (certificates.PAGES + 1))
    assert stack.look() == f"could not look: more than {certificates.PAGES} pages for {APP}"


def test_one_name_that_cannot_be_looked_at_does_not_hide_the_other(stack):
    stack.logged(APP)  # nothing, not even ours
    stack.logged(AUTH, [stack.keys[AUTH], "ab" * 32])
    line = stack.look()
    assert line.startswith("problem: ") and "ab" * 32 in line and f"could not look: the answer for {APP}" in line


@pytest.mark.parametrize(("left", "word"), [(SECOND, "ok:"), (-SECOND, "problem:")], ids=["over", "under"])
def test_a_public_certificate_under_a_quarter_of_its_lifetime_is_a_problem(stack, left, word):
    lifetime = 64 * DAY
    end = NOW + lifetime / 4 + left
    stack.logged(APP, [stack.public(APP, end - lifetime, end)])
    assert stack.look().startswith(word)


@pytest.mark.parametrize(("left", "word"), [(SECOND, "ok:"), (-SECOND, "problem:")], ids=["over", "under"])
def test_an_internal_certificate_within_30_days_of_its_end_is_a_problem(stack, left, word):
    make_certificate(stack.folder / "pki" / "app.crt", NOW - 300 * DAY, NOW + 30 * DAY + left)
    line = stack.look()
    assert line.startswith(word) and ("pki/app.crt" in line) == (word == "problem:")


def test_a_missing_certificate_is_a_problem_and_its_name_is_still_searched(stack):
    next(stack.folder.glob(f"caddy-data/*/caddy/certificates/*/{APP}/{APP}.crt")).unlink()
    stack.logged(APP, ["ab" * 32])
    line = stack.look()
    assert line.startswith(f"problem: no certificate for {APP} in caddy-data/") and "ab" * 32 in line
    (stack.folder / "pki" / "ca.crt").unlink()
    assert "no certificate in pki/" in stack.look()


def test_an_unreadable_certificate_logs_one_line_that_is_not_ok(stack, capsys, monkeypatch):
    logged = []
    monkeypatch.setattr(certificates.syslog, "openlog", lambda name, **kwargs: logged.append(name))
    monkeypatch.setattr(certificates.syslog, "syslog", lambda priority, line: logged.append(line))
    (stack.folder / "pki" / "ca.crt").write_text("not a certificate\n")
    assert certificates.main([str(stack.folder), APP, AUTH, "--search", stack.url]) == 1
    line = capsys.readouterr().out.strip()
    assert line.startswith("could not look: CalledProcessError") and "\n" not in line
    assert logged == ["xerscope-certificates", line]
