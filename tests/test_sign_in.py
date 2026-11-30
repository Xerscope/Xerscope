"""A reader's sign-in on the remote stack (app/sign_in.py, ADR-0031).

Expected values come from the text of OWASP ASVS 5.0.0 (tag v5.0.0) and the limits ADR-0031 sets:
7.3.1 an inactivity timeout (30 min), 7.3.2 an absolute lifetime (8 h), 7.4.2 / 7.4.5 a reader
disabled or removed loses their sessions, 7.4.3 / 7.5.2 a reader sees and ends their sessions.
Boundaries are checked at the limit and one second past it: a limit reached is still accepted,
one exceeded is refused.
"""

import base64
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from xerscope.app import sign_in

APP = str(Path(sign_in.__file__).with_name("streamlit_app.py"))
HOUR = 3600
MINUTE = 60


def _token(claims: dict) -> str:
    """An ID token as oauth2-proxy passes it: header.payload.signature, base64url without padding."""
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"Bearer eyJhbGciOiJFUzI1NiJ9.{part}.c2lnbmF0dXJl"


def _reader(signed_in: int | None, email: str = "ann@example.com") -> sign_in.Reader:
    return sign_in.Reader(email=email, signed_in=signed_in, device="Firefox")


@pytest.fixture
def started(monkeypatch):
    """The app started at t=1 000 000; sign-ins after it."""
    monkeypatch.setattr(sign_in, "APP_STARTED", 1_000_000.0)
    return 1_000_000


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("authorization", "expected"),
    [
        (_token({"iat": 1_000_500, "sub": "x"}), 1_000_500),
        ("bearer " + _token({"iat": 7}).split(" ")[1], 7),  # the scheme is case-insensitive (RFC 9110 §11.1)
        (_token({"sub": "x"}), None),  # no iat
        (_token({"iat": True}), None),  # a JSON boolean is not a time
        (_token({"iat": "1000500"}), None),  # a string is not a NumericDate (RFC 7519 §2)
        ("Basic dXNlcjpwYXNz", None),
        ("Token " + _token({"iat": 7}).split(" ")[1], None),  # a readable JWT under another scheme
        ("Bearer only.two", None),
        ("Bearer a.!!!.c", None),  # not base64url
        ("Bearer a.WzFd.c", None),  # JSON, but a list
        ("", None),
    ],
)
def test_the_sign_in_is_named_by_the_id_token_iat(authorization, expected):
    assert sign_in.token_issued_at(authorization) == expected


@pytest.mark.oracle("standard")
def test_the_reader_comes_from_the_headers_caddy_copied():
    headers = {
        "x-auth-request-email": " Ann@Example.com ",
        "Authorization": _token({"iat": 5}),
        "User-Agent": "Firefox",
    }
    assert sign_in.reader_from_headers(headers) == sign_in.Reader("ann@example.com", 5, "Firefox")
    assert sign_in.reader_from_headers({"Authorization": _token({"iat": 5})}) is None  # nobody named


@pytest.mark.oracle("standard")
def test_the_readers_file_is_read_like_oauth2_proxy_reads_it(tmp_path):
    readers = tmp_path / "emails.txt"
    readers.write_text("# the readers\nAnn@Example.com\n\n  bob@example.com  \n", encoding="utf-8")
    assert sign_in.readers_allowed(readers) == {"ann@example.com", "bob@example.com"}
    assert sign_in.readers_allowed(tmp_path / "missing.txt") == set()  # unreadable: nobody, never everybody


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("case", "reader_age_s", "idle_s", "allowed", "ended", "refused"),
    [
        # 7.4.2: the reader is in the readers file, or refused
        ("allowed, fresh", 0, None, True, False, False),
        ("removed from the readers file", 0, None, False, False, True),
        # 7.3.2: 8 hours from the sign-in, the limit itself still accepted
        ("8 h exactly", 8 * HOUR, None, True, False, False),
        ("8 h and 1 s", 8 * HOUR + 1, None, True, False, True),
        # 7.3.1: 30 minutes since the last action
        ("idle 30 min exactly", HOUR, 30 * MINUTE, True, False, False),
        ("idle 30 min and 1 s", HOUR, 30 * MINUTE + 1, True, False, True),
        # 7.4.3 / 7.5.2: ended from My sessions
        ("ended", 0, None, True, True, True),
    ],
)
def test_refusal_decision_table(started, case, reader_age_s, idle_s, allowed, ended, refused):
    signed_in = started + 100
    now = signed_in + reader_age_s
    registry = sign_in.Registry()
    reader = _reader(signed_in)
    if idle_s is not None:
        registry.sign_ins[reader.email] = {signed_in: sign_in.SignIn("Firefox", now - idle_s)}
    if ended:
        sign_in.end(reader.email, [signed_in], registry)
    readers = {reader.email} if allowed else {"bob@example.com"}
    assert (sign_in.refusal(reader, now, readers, registry) is not None) is refused, case


@pytest.mark.oracle("standard")
def test_a_sign_in_without_a_reader_or_from_before_the_start_is_refused(started):
    registry, readers = sign_in.Registry(), {"ann@example.com"}
    assert sign_in.refusal(None, started + 10, readers, registry) == "No reader is signed in."
    assert sign_in.refusal(_reader(None), started + 10, readers, registry) is not None  # no iat
    # the registry is memory: a sign-in from before a restart cannot have been ended or timed out here
    assert sign_in.refusal(_reader(started - 1), started + 10, readers, registry) is not None
    assert sign_in.refusal(_reader(started), started + 10, readers, registry) is None


@pytest.mark.oracle("standard")
def test_ending_one_sign_in_leaves_the_others_and_other_readers(started):
    registry, now = sign_in.Registry(), started + 1000
    laptop, phone = _reader(started + 10), _reader(started + 20)
    bob = _reader(started + 10, email="bob@example.com")
    for reader in (laptop, phone, bob):
        sign_in.record(reader.email, reader.signed_in, reader.device, now, registry)
    sign_in.end(laptop.email, [phone.signed_in], registry)
    readers = {"ann@example.com", "bob@example.com"}
    assert sign_in.refusal(phone, now, readers, registry) is not None
    assert sign_in.refusal(laptop, now, readers, registry) is None
    assert sign_in.refusal(bob, now, readers, registry) is None
    assert list(sign_in.sign_ins_of(laptop.email, registry)) == [laptop.signed_in]


@pytest.mark.oracle("standard")
def test_a_sign_in_past_the_lifetime_leaves_the_list(started):
    registry = sign_in.Registry()
    old, new = _reader(started + 10), _reader(started + 10 + 8 * HOUR + 1)
    sign_in.record(old.email, old.signed_in, old.device, started + 20, registry)
    sign_in.record(new.email, new.signed_in, new.device, new.signed_in, registry)
    assert list(sign_in.sign_ins_of(new.email, registry)) == [new.signed_in]


@pytest.mark.oracle("standard")
def test_the_sign_out_link_goes_through_oauth2_proxy_and_back_to_the_app(monkeypatch):
    monkeypatch.setenv("XERSCOPE_PATH", "abc123")
    assert sign_in.sign_out_url() == "/abc123/oauth2/sign_out?rd=/abc123/"


@pytest.mark.oracle("standard")
def test_without_a_reader_the_remote_app_shows_only_the_way_to_sign_in(monkeypatch, tmp_path):
    """XERSCOPE_SIGN_IN=required and no header from Caddy: no sidebar, no page, the data never read."""
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(tmp_path / "emails.txt"))
    monkeypatch.setenv("XERSCOPE_PATH", "abc123")
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert [title.value for title in at.title] == ["Sign in again"]
    assert [button.label for button in at.get("link_button")] == ["Sign in"]
    assert not at.sidebar.get("link_button")  # no sidebar: neither the loader nor the sign-out link
    assert "files_open" not in at.session_state  # the loader never ran


@pytest.mark.oracle("standard")
def test_a_signed_in_reader_gets_the_sign_out_link_and_my_sessions(monkeypatch, tmp_path):
    """The run reads the real clock: the app started a minute ago, the reader signed in since."""
    import time

    now = int(time.time())
    monkeypatch.setattr(sign_in, "APP_STARTED", float(now - 60))
    readers = tmp_path / "emails.txt"
    readers.write_text("ann@example.com\n", encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(readers))
    monkeypatch.setenv("XERSCOPE_PATH", "abc123")
    monkeypatch.setattr(sign_in, "REGISTRY", sign_in.Registry())
    reader = _reader(now - 30)
    monkeypatch.setattr(sign_in, "current_reader", lambda: reader)  # AppTest cannot seed request headers
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception
    assert [link.label for link in at.sidebar.get("link_button")] == ["Sign out"]
    assert reader.signed_in in sign_in.sign_ins_of(reader.email, sign_in.REGISTRY)
    readers.write_text("", encoding="utf-8")  # the admin removes the reader: the next rerun is refused
    at.run()
    assert [title.value for title in at.title] == ["Sign in again"]


@pytest.mark.oracle("standard")
def test_each_sign_in_event_is_logged_once_and_a_crafted_email_cannot_forge_a_line(started, caplog):
    """ASVS 16.3.1 (authentication operations logged, successful and unsuccessful), 16.3.2 (failed
    authorization logged), 16.4.1 (log injection): a sign-in is logged when first seen, not at every
    rerun; ending sessions is logged with the reader and the iat; a newline in the email stays escaped."""
    registry, now = sign_in.Registry(), started + 1000
    reader = _reader(started + 10, email="ann@example.com\nFORGED refused")
    with caplog.at_level("INFO", logger="xerscope.sign_in"):
        sign_in.record(reader.email, reader.signed_in, reader.device, now, registry)
        sign_in.record(reader.email, reader.signed_in, reader.device, now + 5, registry)
        sign_in.end(reader.email, [reader.signed_in], registry)
    messages = [record.getMessage() for record in caplog.records if record.name == "xerscope.sign_in"]
    assert len(messages) == 2  # accepted once, ended once
    assert messages[0].startswith("sign-in accepted: reader='ann@example.com\\nFORGED refused'")
    assert messages[1] == f"sessions ended from My sessions: reader={reader.email!r} iat=[{reader.signed_in}]"
    assert all("\n" not in message for message in messages)
    assert all("Bearer" not in message and "eyJ" not in message for message in messages)  # no token


@pytest.mark.oracle("standard")
def test_a_refused_run_is_logged_with_its_reason(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(tmp_path / "emails.txt"))  # missing: nobody may read
    with caplog.at_level("INFO", logger="xerscope.sign_in"):
        AppTest.from_file(APP, default_timeout=60).run()
    refused = [record.getMessage() for record in caplog.records if record.name == "xerscope.sign_in"]
    assert refused == ["sign-in refused: No reader is signed in. reader=None iat=None"]
