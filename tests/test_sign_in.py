"""A reader's sign-in on the remote stack (app/access/sign_in.py, ADR-0031).

Expected values come from the text of OWASP ASVS 5.0.0 (tag v5.0.0) and the limits ADR-0031 sets:
7.3.1 an inactivity timeout (30 min), 7.3.2 an absolute lifetime (8 h), 7.4.2 / 7.4.5 a reader
disabled or removed loses their sessions, 7.4.3 / 7.5.2 a reader sees and ends their sessions,
10.5.2 the reader is named by the claim sub.
Boundaries are checked at the limit and one second past it: a limit reached is still accepted,
one exceeded is refused.
"""

import ast
import asyncio
import gc
import weakref
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import idtoken
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest

from xerscope import cli
from xerscope.app.access import sign_in
from xerscope.sample import generate

APP = str(Path(sign_in.__file__).parents[1] / "streamlit_app.py")
HOUR = 3600
MINUTE = 60


ANN = "11111111-aaaa-4aaa-8aaa-111111111111"  # placeholder subs, Pocket ID's are UUIDs
BOB = "22222222-bbbb-4bbb-8bbb-222222222222"


def _reader(signed_in: int, sub: str = ANN) -> sign_in.Reader:
    """A reader whose token outlives every limit of the session: the token's own expiry has its tests below."""
    return sign_in.Reader(sub, signed_in, "Firefox", expires=signed_in + 24 * HOUR, connection="tab 1")


@pytest.fixture
def started(monkeypatch):
    """The app started at t=1 000 000; sign-ins after it."""
    monkeypatch.setattr(sign_in, "APP_STARTED", 1_000_000.0)
    return 1_000_000


@pytest.mark.oracle("standard")
def test_the_readers_file_is_read_like_oauth2_proxy_reads_it(tmp_path):
    readers = tmp_path / "emails.txt"
    readers.write_bytes(f"# the readers, by sub\r\n{ANN.upper()}\r\n\n  {BOB}  \n   \n".encode())
    assert sign_in.readers_allowed(readers) == {ANN, BOB}
    assert sign_in.readers_allowed(tmp_path / "missing.txt") == set()  # unreadable: nobody, never everybody


# Expected values from oauth2-proxy v7.15.6 validator.go (encoding/csv: a comment only with "#" first, the
# first field lowercased and trimmed, one field count for the whole file, quotes joining lines): the app
# accepts no sub the proxy would not read from that line.
@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("case", "line", "allowed"),
    [
        ("an email, the old format", "ann@example.com", {BOB}),
        ("a comment after the sub", f"{ANN} # Ann", {BOB}),
        ("a comma", f"{ANN},Ann", {BOB}),
        ("a comment not in the first column", "  # former readers", {BOB}),
        ("two words", f"{ANN} {ANN}", {BOB}),
        ("a byte order mark", "\ufeff" + ANN, {BOB}),
        ("a carriage return inside the line", f"{ANN}\r{ANN}", {BOB}),
        ("a line separator that is not CSV's", f"# note\u2028{ANN}", {BOB}),
        ("bytes that are not UTF-8", b"\xff\xfe".decode("latin-1"), {BOB}),
        ("a quoted sub", f'"{ANN}"', set()),
        ("a quote that opens a field", '"', set()),
    ],
)
def test_a_malformed_line_of_the_readers_file_is_never_read_as_a_reader(tmp_path, caplog, case, line, allowed):
    readers = tmp_path / "emails.txt"
    readers.write_bytes(f"{line}\n{BOB}\n".encode())
    with caplog.at_level("INFO", logger="xerscope.sign_in"):
        assert sign_in.readers_allowed(readers) == allowed, case
        assert sign_in.readers_allowed(readers) == allowed
    messages = [record.getMessage() for record in caplog.records if record.name == "xerscope.sign_in"]
    assert len(messages) == (0 if case == "a line separator that is not CSV's" else 1), case  # once per change
    for message in messages:
        assert "[1]" in message, case  # the line's number
        assert ANN not in message and "example.com" not in message and "Ann" not in message, case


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
        # 2.2.1: a sign-in time in the future would outlive every limit; two clocks may differ by 5 minutes
        ("signed in 5 min ahead of the clock", -5 * MINUTE, None, True, False, False),
        ("signed in 5 min and 1 s ahead", -5 * MINUTE - 1, None, True, False, True),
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
        registry.sign_ins[reader.sub] = {signed_in: sign_in.SignIn("Firefox", now - idle_s)}
    if ended:
        sign_in.end(reader.sub, [signed_in], registry)
    readers = {reader.sub} if allowed else {BOB}
    assert (sign_in.refusal(reader, now, readers, registry) is not None) is refused, case


@pytest.mark.oracle("standard")
def test_a_sign_in_without_a_reader_or_from_before_the_start_is_refused(started):
    registry, readers = sign_in.Registry(), {ANN}
    assert sign_in.refusal(None, started + 10, readers, registry) == "No reader is signed in."
    # the registry is memory: a sign-in from before a restart cannot have been ended or timed out here
    assert sign_in.refusal(_reader(started - 1), started + 10, readers, registry) is not None
    assert sign_in.refusal(_reader(started), started + 10, readers, registry) is None


@pytest.mark.oracle("standard")
def test_ending_one_sign_in_leaves_the_others_and_other_readers(started):
    registry, now = sign_in.Registry(), started + 1000
    laptop, phone = _reader(started + 10), _reader(started + 20)
    bob = _reader(started + 10, sub=BOB)
    for reader in (laptop, phone, bob):
        sign_in.record(reader.sub, reader.signed_in, reader.device, now, registry)
    sign_in.end(laptop.sub, [phone.signed_in], registry)
    readers = {ANN, BOB}
    assert sign_in.refusal(phone, now, readers, registry) is not None
    assert sign_in.refusal(laptop, now, readers, registry) is None
    assert sign_in.refusal(bob, now, readers, registry) is None
    assert list(sign_in.sign_ins_of(laptop.sub, now, registry)) == [laptop.signed_in]


@pytest.mark.oracle("standard")
def test_a_sign_in_past_the_lifetime_leaves_the_list(started):
    registry = sign_in.Registry()
    old, new = _reader(started + 10), _reader(started + 10 + 8 * HOUR + 1)
    sign_in.record(old.sub, old.signed_in, old.device, started + 20, registry)
    sign_in.record(new.sub, new.signed_in, new.device, new.signed_in, registry)
    assert list(sign_in.sign_ins_of(new.sub, new.signed_in, registry)) == [new.signed_in]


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
    readers.write_text(f"{ANN}\n", encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(readers))
    monkeypatch.setenv("XERSCOPE_PATH", "abc123")
    monkeypatch.setattr(sign_in, "REGISTRY", sign_in.Registry())
    reader = _reader(now - 30)
    monkeypatch.setattr(sign_in, "current_reader", lambda: reader)  # AppTest cannot seed request headers
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception
    assert [link.label for link in at.sidebar.get("link_button")] == ["Sign out"]
    assert reader.signed_in in sign_in.sign_ins_of(reader.sub, time.time(), sign_in.REGISTRY)
    readers.write_text("", encoding="utf-8")  # the admin removes the reader: the next rerun is refused
    at.run()
    assert [title.value for title in at.title] == ["Sign in again"]


@pytest.mark.oracle("standard")
def test_each_sign_in_event_is_logged_once_and_a_crafted_email_cannot_forge_a_line(started, caplog):
    """ASVS 16.3.1 (authentication operations logged, successful and unsuccessful), 16.3.2 (failed
    authorization logged), 16.4.1 (log injection): a sign-in is logged when first seen, not at every
    rerun; ending sessions is logged with the reader and the iat; a newline in the email stays escaped."""
    registry, now = sign_in.Registry(), started + 1000
    reader = _reader(started + 10, sub="ann\nFORGED refused")
    with caplog.at_level("INFO", logger="xerscope.sign_in"):
        sign_in.record(reader.sub, reader.signed_in, reader.device, now, registry)
        sign_in.record(reader.sub, reader.signed_in, reader.device, now + 5, registry)
        sign_in.end(reader.sub, [reader.signed_in], registry)
    messages = [record.getMessage() for record in caplog.records if record.name == "xerscope.sign_in"]
    assert len(messages) == 2  # accepted once, ended once
    assert messages[0].startswith("sign-in accepted: reader='ann\\nFORGED refused'")
    assert messages[1] == f"sessions ended from My sessions: reader={reader.sub!r} iat=[{reader.signed_in}]"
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


# Every fragment and dialog of the app, and the check its reruns go through. Streamlit 1.67 reruns a
# fragment or a dialog alone (st.dialog is a fragment), without the require_reader call at the top of
# the app: without its own check, an open panel would outlive the limits of ADR-0031 ("Session
# limits"). A poll is checked but is not an action, or an open page would never go idle (ASVS 7.3.1).
FRAGMENTS = {
    "access.sign_in._watch_the_sign_in": "polled",
    "baseline.baseline_window.baseline_dialog": "sign_in.checked",
    "files.files_window._files_dialog": "sign_in.checked",
    "files.loading._poll_load": "sign_in.polled",
    "views.gantt.chart_and_task": "sign_in.checked",
    "views.health.show_check_sets": "sign_in.checked",
    "views.overview.poll_scores": "sign_in.polled",
    "views.tasks.tree_and_details": "sign_in.checked",
}
FRAGMENT_MAKERS = {"st.fragment", "st.dialog"}
READER_CHECKS = {"sign_in.checked", "sign_in.polled", "polled"}  # sign_in names its own without the prefix


def _dotted_name(node: ast.expr) -> str:
    """The name a decorator or a call is written with (``st.fragment`` for ``st.fragment(run_every=1)``), else ''."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return f"{node.value.id}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


def _decorated_parts(tree: ast.Module) -> dict[str, str]:
    """Each function under ``@st.fragment`` or ``@st.dialog``, and the check right above its ``def`` ('' if none)."""
    parts = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        decorators = [_dotted_name(decorator) for decorator in node.decorator_list]
        if FRAGMENT_MAKERS & set(decorators):
            closest = decorators[-1]
            parts[node.name] = closest if closest in READER_CHECKS else ""
    return parts


def _called_parts(tree: ast.Module) -> dict[str, str]:
    """Each function passed to ``st.fragment(...)``, and the check it is wrapped in ('' if none)."""
    parts = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _dotted_name(node) != "st.fragment" or not node.args:
            continue
        part = node.args[0]
        check = ""
        if isinstance(part, ast.Call) and _dotted_name(part) in READER_CHECKS:
            check = _dotted_name(part)
            part = part.args[0]
        parts[ast.unparse(part)] = check
    return parts


def _fragments_of(source: str) -> dict[str, str]:
    """Every fragment and dialog a module writes, and the reader check its reruns go through ('' if none)."""
    tree = ast.parse(source)
    return _decorated_parts(tree) | _called_parts(tree)


@pytest.mark.oracle("standard")
def test_every_fragment_and_dialog_of_the_app_checks_the_reader_first():
    """ASVS 5.0.0 7.3.1, 7.3.2, 7.4.2, 7.4.3, 7.4.5 (ADR-0031): every rerun checks the reader, a part
    rerun alone included. The two polls go through ``polled``: checked, not counted as an action."""
    app = Path(sign_in.__file__).parents[1]
    found = {}
    for path in sorted(app.rglob("*.py")):
        module = ".".join(path.relative_to(app).with_suffix("").parts)
        for name, check in _fragments_of(path.read_text(encoding="utf-8")).items():
            found[f"{module}.{name}"] = check
    assert found == FRAGMENTS


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('@st.dialog("Files")\n@sign_in.checked\ndef window(): ...', {"window": "sign_in.checked"}),
        ("@sign_in.checked\n@st.fragment\ndef chart(): ...", {"chart": ""}),  # checked once, not at each rerun
        ("@st.fragment(run_every=1.0)\ndef poll(): ...", {"poll": ""}),
        ("st.fragment(sign_in.checked(poll), run_every=1.0)()", {"poll": "sign_in.checked"}),
        ("st.fragment(sign_in.polled(poll), run_every=1.0)()", {"poll": "sign_in.polled"}),
        ("st.fragment(other, run_every=1.0)()", {"other": ""}),
        ("@st.cache_data\n@sign_in.checked\ndef table(): ...", {}),  # not a fragment
    ],
)
def test_the_reader_of_fragments_sees_each_form_and_each_miss(source, expected):
    assert _fragments_of(source) == expected


class _Rerun(Exception):
    """Raised by the st.rerun of these tests, as Streamlit's own: the rest of the call does not happen."""


@pytest.fixture
def remote(monkeypatch, tmp_path, started):
    """Sign-in required, Ann in the readers file and signed in 100 s after the start; the clock of
    sign_in.py at her sign-in, and st.rerun replaced by one that keeps its scope."""
    readers = tmp_path / "emails.txt"
    readers.write_text(f"{ANN}\n", encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(readers))
    monkeypatch.setattr(sign_in, "REGISTRY", sign_in.Registry())
    reader = _reader(started + 100)
    monkeypatch.setattr(sign_in, "current_reader", lambda: reader)
    page = SimpleNamespace(reader=reader, readers=readers, now=float(reader.signed_in), reruns=[], calls=[])
    monkeypatch.setattr(sign_in, "time", SimpleNamespace(time=lambda: page.now))

    def rerun(*, scope="app"):
        page.reruns.append(scope)
        raise _Rerun

    monkeypatch.setattr(sign_in.st, "rerun", rerun)
    return page


def _last_action(page) -> float | None:
    seen = sign_in.REGISTRY.sign_ins.get(page.reader.sub, {}).get(page.reader.signed_in)
    return seen.last_seen if seen else None


@pytest.mark.oracle("standard")
def test_a_fragment_rerun_checks_the_reader_and_counts_as_an_action(remote, monkeypatch):
    """ASVS 7.4.2 / 7.4.5: a reader removed from the readers file is refused at their next click in a
    panel; 7.3.1: a click in a panel is an action. A refused part does not run: a full run of the app
    shows "Sign in again" and logs why (require_reader)."""

    def pick(task_code):
        remote.calls.append(task_code)
        return task_code

    part = sign_in.checked(pick)
    remote.now += 10 * MINUTE
    assert part("A1000") == "A1000"
    assert remote.calls == ["A1000"]
    assert _last_action(remote) == remote.now
    remote.readers.write_text("", encoding="utf-8")
    remote.now += MINUTE
    with pytest.raises(_Rerun):
        part("A1010")
    assert remote.reruns == ["app"]
    assert remote.calls == ["A1000"]
    assert _last_action(remote) == remote.now - MINUTE  # a refused click is not an action
    monkeypatch.delenv("XERSCOPE_SIGN_IN")  # a workstation: nobody signs in, the part runs
    assert part("A1020") == "A1020"
    assert remote.calls == ["A1000", "A1020"]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("wrapper", ["checked", "polled"])
@pytest.mark.parametrize(
    ("case", "age_s", "idle_s", "ended"),
    [
        ("ended from My sessions", MINUTE, None, True),  # 7.4.3
        ("8 h and 1 s", 8 * HOUR + 1, None, False),  # 7.3.2
        ("idle 30 min and 1 s", HOUR, 30 * MINUTE + 1, False),  # 7.3.1
    ],
)
def test_each_ending_stops_a_part_rerun_alone(remote, wrapper, case, age_s, idle_s, ended):
    """The other endings of ADR-0031, each one second past its limit; nothing recorded for a refusal."""
    remote.now = remote.reader.signed_in + age_s
    if idle_s is not None:
        sign_in.record(remote.reader.sub, remote.reader.signed_in, "Firefox", remote.now - idle_s, sign_in.REGISTRY)
    if ended:
        sign_in.end(remote.reader.sub, [remote.reader.signed_in], sign_in.REGISTRY)
    before = _last_action(remote)
    part = getattr(sign_in, wrapper)(lambda: remote.calls.append("ran"))
    with pytest.raises(_Rerun):
        part()
    assert (remote.reruns, remote.calls) == (["app"], []), case
    assert _last_action(remote) == before, case


@pytest.mark.oracle("standard")
def test_a_poll_is_not_an_action_for_the_idle_limit(remote):
    """ASVS 7.3.1, ADR-0031 (30 min without action): the Overview polls every second while a score is
    missing, maybe for good. A full run at T, then only polls: the last action stays T, and the first
    poll past T + 30 min is refused like a click would be."""
    started_at = remote.now + 5
    remote.now = started_at
    assert sign_in.require_reader() == remote.reader
    poll = sign_in.polled(lambda: remote.calls.append("poll"))
    remote.now = started_at + 29 * MINUTE
    poll()
    assert remote.calls == ["poll"]
    assert _last_action(remote) == started_at
    remote.now = started_at + 30 * MINUTE + 1
    with pytest.raises(_Rerun):
        poll()
    assert (remote.reruns, remote.calls) == (["app"], ["poll"])


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("case", "opened_s", "then_s", "connection", "refused"),
    [
        # 9.2.1: accepted within the token's validity only; RFC 7519 4.1.4: refused on or after the expiry
        ("opened 1 s before the expiry", None, HOUR - 1, "tab 1", False),
        ("opened at the expiry", None, HOUR, "tab 1", True),
        # the page a valid token opened then lives by the session's limits, 7.3.1 and 7.3.2
        ("open since the sign-in", 0, HOUR + 1, "tab 1", False),
        # Streamlit gives a page that reconnects its state back: the connection is new all the same
        ("the same page, reconnected", 0, HOUR + 1, "tab 1 again", True),
        ("no key in the handshake", 0, HOUR + 1, "", True),
    ],
)
def test_an_expired_token_opens_no_page(started, case, opened_s, then_s, connection, refused):
    session = {}
    signed_in = started + 100

    def reader(connection):
        return sign_in.Reader("ann@example.com", signed_in, "Firefox", signed_in + HOUR, connection)

    if opened_s is not None:
        opened_as = connection and "tab 1"  # without a key, the opening had none either
        assert sign_in.expiry_refusal(reader(opened_as), signed_in + opened_s, session) is None
    reason = sign_in.expiry_refusal(reader(connection), signed_in + then_s, session)
    assert (reason is not None) is refused, case


@pytest.mark.oracle("standard")
def test_an_expired_token_of_another_sign_in_is_not_taken_for_the_one_that_opened_the_page(started):
    session = {}
    first = sign_in.Reader("ann@example.com", started + 100, "Firefox", started + 100 + HOUR, "tab 1")
    other = sign_in.Reader("ann@example.com", started + 50, "Firefox", started + 50 + HOUR, "tab 1")
    assert sign_in.expiry_refusal(first, started + 200, session) is None
    assert sign_in.expiry_refusal(other, started + 2 * HOUR, session) is not None


@pytest.mark.oracle("standard")
def test_the_whole_app_refuses_a_page_opened_with_an_expired_token(signed_in_app):
    """The page already open goes on; a new tab shows the way to sign in and nothing of the data."""
    reader = signed_in_app.reader
    signed_in_app.reader = replace(reader, expires=signed_in_app.now + HOUR)
    page = AppTest.from_file(APP, default_timeout=120).run()
    signed_in_app.reader = replace(reader, expires=signed_in_app.now - 1)
    page.run()
    assert _shown(page) != ["Sign in again"]
    new_tab = AppTest.from_file(APP, default_timeout=120).run()
    assert _shown(new_tab) == ["Sign in again"]
    assert "files_open" not in new_tab.session_state  # the loader never ran


def _shown(at: AppTest) -> list[str]:
    return [title.value for title in at.title]


def _click(at: AppTest, label: str) -> None:
    """Click a link button: AppTest has no class for it, so its trigger is sent as the browser does."""
    from streamlit.proto.WidgetStates_pb2 import WidgetStates

    link = next(link for link in at.get("link_button") if link.proto.label == label)
    assert link.proto.id, f"the click on {label!r} never reaches the app"
    states = WidgetStates()
    states.widgets.add(id=link.proto.id, trigger_value=True)
    at._run(widget_state=states)


@pytest.fixture
def signed_in_app(monkeypatch, tmp_path):
    """The whole app, started a minute ago, Ann in the readers file; the test sets who opens the page."""
    import time

    now = int(time.time())
    readers = tmp_path / "emails.txt"
    readers.write_text(f"{ANN}\n", encoding="utf-8")
    monkeypatch.setattr(sign_in, "APP_STARTED", float(now - 60))
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(readers))
    monkeypatch.setattr(sign_in, "REGISTRY", sign_in.Registry())
    page = SimpleNamespace(now=now, readers=readers, reader=_reader(now - 30))
    monkeypatch.setattr(sign_in, "current_reader", lambda: page.reader)
    return page


@pytest.mark.oracle("standard")
def test_sign_out_ends_the_sign_in_in_every_tab(signed_in_app):
    """ASVS 5.0.0 7.4.1: after a logout the session is of no further use. The WebSocket of a tab outlives
    the cookie oauth2-proxy drops, so the click must end the sign-in in the app too."""
    clicked = AppTest.from_file(APP, default_timeout=120).run()
    other_tab = AppTest.from_file(APP, default_timeout=120).run()
    assert "Sign in again" not in _shown(clicked) + _shown(other_tab)
    _click(clicked, "Sign out")
    other_tab.run()
    assert _shown(clicked) == _shown(other_tab) == ["Sign in again"]
    signed_in_app.reader = _reader(signed_in_app.now - 5)  # the passkey again: a new sign-in, a new iat
    assert _shown(AppTest.from_file(APP, default_timeout=120).run()) != ["Sign in again"]


@pytest.mark.oracle("standard")
def test_a_reader_put_back_in_the_file_does_not_get_the_earlier_sign_ins_back(started):
    """ASVS 5.0.0 7.4.5: an administrator ends one reader's sessions, by taking their line out and putting it back."""
    registry, now = sign_in.Registry(), started + 1000
    ann, bob = _reader(started + 10), _reader(started + 10, BOB)
    both = {ann.sub, bob.sub}
    sign_in.end_sign_ins_of_removed_readers(both, now, registry)
    sign_in.end_sign_ins_of_removed_readers({bob.sub}, now + 1, registry)
    sign_in.end_sign_ins_of_removed_readers(both, now + 2, registry)
    assert sign_in.refusal(ann, now + 3, both, registry) is not None
    assert sign_in.refusal(bob, now + 3, both, registry) is None
    assert sign_in.refusal(_reader(int(now) + 2), now + 3, both, registry) is None  # signed in since


@pytest.mark.oracle("property")
def test_an_emptied_readers_file_refuses_everybody_but_ends_nothing_for_good(started):
    """An editor can truncate the file before it writes it: that moment must not sign everybody out."""
    registry, now, ann = sign_in.Registry(), started + 1000, _reader(started + 10)
    sign_in.end_sign_ins_of_removed_readers({ann.sub}, now, registry)
    sign_in.end_sign_ins_of_removed_readers(set(), now + 1, registry)
    assert sign_in.refusal(ann, now + 1, set(), registry) is not None
    sign_in.end_sign_ins_of_removed_readers({ann.sub}, now + 2, registry)
    assert sign_in.refusal(ann, now + 2, {ann.sub}, registry) is None


@pytest.mark.oracle("standard")
def test_ending_all_other_sessions_reaches_the_ones_the_app_never_saw(started):
    """ASVS 5.0.0 7.4.3: all the other sessions, those that opened no page since the app started included."""
    registry, now = sign_in.Registry(), started + 1000
    allowed = {ANN, BOB}
    sign_in.end_all_but(ANN, started + 20, now, registry)
    refused = {
        (reader.sub, reader.signed_in): sign_in.refusal(reader, now + 5, allowed, registry) is not None
        for reader in (
            _reader(started + 10),  # another browser, never seen
            _reader(started + 20),  # this browser, kept
            _reader(int(now) + 1),  # signed in after the click
            _reader(started + 10, BOB),
        )
    }
    assert list(refused.values()) == [True, False, False, False]


@pytest.mark.oracle("standard")
def test_each_way_of_ending_a_sign_in_is_logged_once(started, caplog):
    """ASVS 5.0.0 16.3.1 and 16.4.1: the event, its reader, and no line a crafted email could forge."""
    registry, now = sign_in.Registry(), started + 1000
    crafted = _reader(started + 10, "ann\nFORGED")
    with caplog.at_level("INFO", logger="xerscope.sign_in"):
        sign_in.sign_out(crafted, registry)
        sign_in.end_all_but(crafted.sub, started + 20, now, registry)
        sign_in.end_sign_ins_of_removed_readers({crafted.sub, BOB}, now, registry)
        sign_in.end_sign_ins_of_removed_readers({BOB}, now, registry)
    assert [record.getMessage() for record in caplog.records if record.name == "xerscope.sign_in"] == [
        f"signed out: reader={crafted.sub!r} iat={crafted.signed_in}",
        f"sessions ended from My sessions: reader={crafted.sub!r} all but iat={started + 20}",
        f"sessions ended, reader removed from the readers file: reader={crafted.sub!r}",
    ]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("value", ["true", "1", "yes", "off", "requierd"])
def test_an_unknown_sign_in_setting_shows_no_page(monkeypatch, value):
    """XERSCOPE_SIGN_IN=true is the natural mistake; read as "off", it would drop every check in silence."""
    monkeypatch.setenv("XERSCOPE_SIGN_IN", value)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert _shown(at) == ["The app is not set up"]
    assert "files_open" not in at.session_state  # the loader never ran


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("setting", "headers", "refused"),
    [
        ("", {}, False),  # a workstation
        (" Required ", {}, False),
        ("", {"X-Auth-Request-Email": "ann@example.com"}, True),  # behind oauth2-proxy, the line deleted
        ("required", {"X-Auth-Request-Email": "ann@example.com"}, False),
    ],
)
def test_the_sign_in_setting_is_sound_or_refused(monkeypatch, setting, headers, refused):
    monkeypatch.setenv("XERSCOPE_SIGN_IN", setting)
    assert (sign_in.setting_refusal(headers) is not None) is refused
    assert sign_in.is_required() is (setting.strip().lower() == "required")


@pytest.mark.oracle("standard")
def test_the_reader_is_the_token_s_sub_and_the_email_only_a_label(monkeypatch, tmp_path, started):
    """ASVS 5.0.0 10.5.2: the claim sub, which is never reassigned, identifies the reader. An address taken
    over by another account does not inherit its access."""
    issuer = idtoken.write_keys(tmp_path / "jwks.json")
    monkeypatch.setenv("XERSCOPE_ISSUER", idtoken.ISSUER)
    monkeypatch.setenv("XERSCOPE_OIDC_CLIENT_ID", idtoken.CLIENT)
    monkeypatch.setenv("XERSCOPE_ISSUER_KEYS", str(issuer))
    readers = tmp_path / "emails.txt"
    readers.write_text(f"{ANN}\n", encoding="utf-8")

    def opened_by(sub):
        token = idtoken.bearer(idtoken.claims(started + 10, sub=sub, email="Ann@example.com"))
        return sign_in.reader_from_headers({"Authorization": token})

    ann, taken_over = opened_by(ANN.upper()), opened_by(BOB)
    assert (ann.sub, ann.email) == (ANN, "Ann@example.com")
    allowed = sign_in.readers_allowed(readers)
    assert sign_in.refusal(ann, started + 20, allowed, sign_in.Registry()) is None
    assert sign_in.refusal(taken_over, started + 20, allowed, sign_in.Registry()) is not None


@pytest.fixture
def http(monkeypatch, tmp_path, started):
    """``ReaderOnly`` in front of an app that answers "served"; Ann listed, signed in 100 s after the start."""
    readers = tmp_path / "emails.txt"
    readers.write_text(f"{ANN}\n", encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(readers))
    monkeypatch.setattr(sign_in, "REGISTRY", sign_in.Registry())
    reader = sign_in.Reader(ANN, started + 100, "Firefox", expires=started + 100 + HOUR, connection="")
    page = SimpleNamespace(reader=reader, readers=readers, now=float(reader.signed_in))
    monkeypatch.setattr(sign_in, "reader_from_headers", lambda headers: page.reader)
    monkeypatch.setattr(sign_in, "time", SimpleNamespace(time=lambda: page.now))
    return page


def _ask(path: str = "/media/abc.csv", kind: str = "http") -> int | str:
    """Send one request through ``ReaderOnly``; return the status of its refusal, or "served"."""
    sent = []

    async def app(scope, receive, send):
        sent.append("served")

    async def send(message):
        if message["type"] == "http.response.start":
            sent.append(message["status"])

    scope = {"type": kind, "path": path, "method": "GET", "headers": []}
    asyncio.run(sign_in.ReaderOnly(app)(scope, None, send))
    (answer,) = sent
    return answer


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("case", "age_s", "idle_s", "ended", "answer"),
    [
        ("seen and live", MINUTE, MINUTE, False, "served"),
        ("not seen by the app yet", MINUTE, None, False, "served"),
        ("past the token's hour, the page still open", HOUR + 1, MINUTE, False, "served"),
        ("idle 30 min exactly", HOUR, 30 * MINUTE, False, "served"),
        ("idle 30 min and 1 s", HOUR, 30 * MINUTE + 1, False, 403),  # 7.3.1
        ("8 h and 1 s", 8 * HOUR + 1, None, False, 403),  # 7.3.2
        ("ended", MINUTE, MINUTE, True, 403),  # 7.4.1
    ],
)
def test_an_http_request_follows_the_rule_of_the_page_and_is_not_an_action(http, case, age_s, idle_s, ended, answer):
    http.now = http.reader.signed_in + age_s
    if idle_s is not None:
        sign_in.record(ANN, http.reader.signed_in, "Firefox", http.now - idle_s, sign_in.REGISTRY)
    if ended:
        sign_in.end(ANN, [http.reader.signed_in], sign_in.REGISTRY)
    before = {iat: seen.last_seen for iat, seen in sign_in.REGISTRY.sign_ins.get(ANN, {}).items()}
    assert _ask() == answer, case
    assert {iat: seen.last_seen for iat, seen in sign_in.REGISTRY.sign_ins.get(ANN, {}).items()} == before, case


@pytest.mark.oracle("standard")
def test_without_a_reader_only_the_paths_a_reconnection_needs_are_answered(http, monkeypatch):
    http.reader = None
    for path in ("/", "/index.html", "/media/abc.csv", "/static/js/a.js", "/_stcore/upload_file/s/f",
                 "/_stcore/host-config/x", "/_stcore/health/../media/abc.csv"):  # fmt: skip
        assert _ask(path) == 403, path
    assert _ask("/_stcore/health") == "served"  # the container's check
    assert _ask("/_stcore/host-config") == "served"  # an open page asks it before it reconnects
    assert _ask("/_stcore/stream", kind="websocket") == "served"  # the page checks itself at every run
    monkeypatch.delenv("XERSCOPE_SIGN_IN")  # nobody signs in: no effect
    assert _ask() == "served"


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("setting", "script"), [(None, "streamlit_app.py"), ("required", "remote_server.py")])
def test_only_a_sign_in_changes_what_xerscope_app_runs(monkeypatch, setting, script):
    """On a workstation the command is the one it was; with a sign-in, the app behind ``ReaderOnly``."""
    launched = []
    monkeypatch.setattr(cli.web_app, "_serve", lambda command, env, cwd: launched.append((command, cwd)) or 0)
    monkeypatch.delenv("XERSCOPE_SIGN_IN", raising=False)
    if setting:
        monkeypatch.setenv("XERSCOPE_SIGN_IN", setting)
    assert cli.main(["app"]) == 0
    ((command, cwd),) = launched
    app = Path(sign_in.__file__).parents[1]
    assert command[1:5] == ["-m", "streamlit", "run", str(app / script)]
    assert cwd == app


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("ahead_s", [-1, 0, 1, sign_in.AHEAD_OF_CLOCK_SECONDS])
@pytest.mark.parametrize("ending", ["all other sessions", "reader removed"])
def test_ending_sessions_in_bulk_reaches_a_sign_in_at_or_ahead_of_the_clock(started, ending, ahead_s):
    """ASVS 5.0.0 7.4.3 and 7.4.5: a sign-in the app accepted, up to 5 minutes ahead of its clock, ends too."""
    registry, now = sign_in.Registry(), started + 1000
    ahead, kept = _reader(now + ahead_s), _reader(started + 20)
    sign_in.end_sign_ins_of_removed_readers({ANN}, now, registry)
    for reader in (ahead, kept):
        sign_in.record(reader.sub, reader.signed_in, reader.device, now, registry)
    assert sign_in.refusal(ahead, now, {ANN}, registry) is None
    if ending == "all other sessions":
        sign_in.end_all_but(ANN, kept.signed_in, now, registry)
        assert sign_in.refusal(kept, now, {ANN}, registry) is None
    else:
        sign_in.end_sign_ins_of_removed_readers({BOB}, now, registry)
    assert sign_in.refusal(ahead, now, {ANN}, registry) is not None


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("idle_s", "listed"), [(30 * MINUTE, True), (30 * MINUTE + 1, False)])
def test_my_sessions_lists_only_the_sign_ins_still_accepted(started, idle_s, listed):
    """ASVS 5.0.0 7.5.2 (active sessions): past the idle limit of 7.3.1 a sign-in is over."""
    registry, now = sign_in.Registry(), started + HOUR
    reader = _reader(started + 10)
    sign_in.record(reader.sub, reader.signed_in, reader.device, now - idle_s, registry)
    assert (reader.signed_in in sign_in.sign_ins_of(reader.sub, now, registry)) is listed


def _my_sessions(page, monkeypatch, age_s: int) -> AppTest:
    """My sessions, opened ``age_s`` seconds after Ann's sign-in, a second browser of hers in the list."""
    monkeypatch.setattr(sign_in, "APP_STARTED", float(page.now - HOUR))
    page.reader = _reader(page.now - age_s)
    sign_in.record(ANN, page.now - 50, "Safari", page.now, sign_in.REGISTRY)
    at = AppTest.from_file(APP, default_timeout=120).run()
    return at.switch_page("views/sessions.py").run()


def _other_is_ended(page) -> bool:
    return sign_in.refusal(_reader(page.now - 50), page.now, {ANN}, sign_in.REGISTRY) is not None


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("label", ["End this session", "End all other sessions"])
def test_ending_another_session_right_after_the_passkey_needs_no_other(signed_in_app, monkeypatch, label):
    """ASVS 5.0.0 7.5.2, "having authenticated again": ADR-0031 takes a sign-in of at most 5 minutes for it."""
    at = _my_sessions(signed_in_app, monkeypatch, 4 * MINUTE)
    next(button for button in at.button if button.label == label).click()
    at.run()
    assert _other_is_ended(signed_in_app)


@pytest.mark.oracle("standard")
def test_ending_another_session_later_asks_for_the_passkey_again(signed_in_app, monkeypatch):
    """ASVS 5.0.0 7.5.2: past the 5 minutes, no button ends a session, and signing in again is offered."""
    at = _my_sessions(signed_in_app, monkeypatch, 6 * MINUTE)
    assert [button.label for button in at.button if button.label.startswith("End")] == []
    _click(at, "Sign in again to end sessions")
    assert not _other_is_ended(signed_in_app)
    assert _shown(at) == ["Sign in again"]  # the old sign-in of this browser is over


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("age_s", "recent"), [(5 * MINUTE, True), (5 * MINUTE + 1, False)])
def test_a_sign_in_of_five_minutes_still_counts_as_authenticated_again(started, age_s, recent):
    assert sign_in.is_recent_sign_in(_reader(started), started + age_s) is recent


@pytest.mark.oracle("standard")
def test_a_click_that_comes_after_the_five_minutes_ends_nothing(signed_in_app, monkeypatch):
    """The page drawn in time still shows its buttons; the server decides at the click."""
    at = _my_sessions(signed_in_app, monkeypatch, 4 * MINUTE)
    next(button for button in at.button if button.label == "End all other sessions").click()
    monkeypatch.setattr(sign_in, "RECENT_SIGN_IN_SECONDS", 3 * MINUTE)  # the time has passed
    at.run()
    assert not _other_is_ended(signed_in_app)


def _end_the_session(page) -> None:
    sign_in.end(ANN, [page.reader.signed_in], sign_in.REGISTRY)


def _go_idle(page) -> None:
    sign_in.REGISTRY.sign_ins[ANN][page.reader.signed_in].last_seen -= 31 * MINUTE


def _remove_the_reader(page) -> None:
    page.readers.write_text(f"{BOB}\n", encoding="utf-8")


def _pass_eight_hours(page) -> None:
    page.reader = _reader(page.now - 8 * HOUR - 1)


def _series_held(page, monkeypatch) -> AppTest:
    """Ann's page with the two demo files read."""
    monkeypatch.setattr(sign_in, "APP_STARTED", float(page.now - 10 * HOUR))
    data = page.readers.parent / "exports"
    generate(data)
    monkeypatch.setenv("XERSCOPE_DATA", str(data))
    at = AppTest.from_file(APP, default_timeout=120).run()
    read_folder(at, 2)
    assert at.session_state["store"] is not None
    return at


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("ending", [_end_the_session, _go_idle, _remove_the_reader, _pass_eight_hours])
def test_a_refused_page_lets_its_series_go(signed_in_app, monkeypatch, ending):
    """ASVS 5.0.0 14.2.2, ADR-0051: the data of a session that is over is not kept, the fragments that
    drew it included, so nothing in the process still refers to the series."""
    at = _series_held(signed_in_app, monkeypatch)
    series = weakref.ref(at.session_state["store"])
    ending(signed_in_app)
    at.run()
    assert _shown(at) == ["Sign in again"]
    assert [key for key in ("store", "items", "_parsed", "_memo") if key in at.session_state] == []
    gc.collect()
    assert series() is None


@pytest.mark.oracle("property")
def test_a_page_refused_while_the_readers_file_is_empty_keeps_its_series(signed_in_app, monkeypatch):
    """An editor can truncate the file before it writes it: that refusal ends at the next run."""
    at = _series_held(signed_in_app, monkeypatch)
    signed_in_app.readers.write_text("", encoding="utf-8")
    at.run()
    assert _shown(at) == ["Sign in again"]
    signed_in_app.readers.write_text(f"{ANN}\n", encoding="utf-8")
    at.run()
    assert _shown(at) != ["Sign in again"]
    assert at.session_state["store"] is not None
