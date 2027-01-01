"""A reader's sign-in on the remote stack (ADR-0031): who reads, and whether they still may.

oauth2-proxy and Caddy authenticate each HTTP request, but a Streamlit page lives on one WebSocket
opened at the first request: a session that expires, a reader removed from the readers file, a
session ended from "My sessions" would keep their open page. The app checks again at every rerun,
from the ID token Caddy copied from oauth2-proxy into the WebSocket handshake (``Authorization: Bearer``).
The token names the reader (``sub``, never reassigned to another account: OWASP ASVS 5.0.0 10.5.2) and the
sign-in (``iat``: one per browser, shared by its tabs). Its ``email`` is a label on "My sessions", nothing more.
``id_token`` verifies it first; no other header names anyone.

Refused, in this order (``refusal``; the numbers are OWASP ASVS 5.0.0's): no reader, or a token ``id_token``
refuses; a reader no longer in the readers file (7.4.2, 7.4.5); a sign-in ahead of the clock (2.2.1); a sign-in
older than the app's start (``XERSCOPE_STARTED``, set by `xerscope app`), since what follows is kept in memory;
a sign-in older than ``sign_in_max_hours`` (7.3.2); a sign-in idle for more than ``sign_in_idle_minutes``
(7.3.1); a sign-in ended (7.4.1, 7.4.3, 7.4.5, 7.5.2): by "Sign out", from "My sessions", or because the
reader's line left the readers file, even if it is back since. A refusal that cannot end by itself drops what
the page holds of the series (14.2.2), and an open page looks at its sign-in every minute, so that an untouched one
is refused too. "My sessions" ends another session only just after a sign-in (7.5.2, ``is_recent_sign_in``).

The same rule holds for every HTTP request (``ReaderOnly``: static files, /media/, uploads; 7.4.1), which
Caddy lets through as long as oauth2-proxy's cookie lasts. Such a request is not an action.

Refused too: a connection opened with an expired token (``expiry_refusal``; 9.2.1). The token is good for one hour and
opens the page; the limits above then hold for that page. A new tab, a reload or a reconnection is a new opening.

Off when XERSCOPE_SIGN_IN is unset: on a workstation nobody signs in. ``required`` turns it on
(deploy/compose.yaml); any other value, or a reader named while it is unset, shows no page
(``setting_refusal``): a mistyped or deleted line must not drop the checks in silence.
"""

from __future__ import annotations

import functools
import html
import logging
import os
import re
import threading
import time
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import ParamSpec, TypeVar, cast

import streamlit as st
from starlette.datastructures import Headers
from starlette.responses import HTMLResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from streamlit.runtime.fragment import FragmentStorage
from streamlit.runtime.scriptrunner import get_script_run_ctx
from streamlit.runtime.scriptrunner_utils.script_run_context import ScriptRunContext
from streamlit.runtime.state import SessionState

from xerscope.app.access.id_token import Refused, issuer_from_environment, verified_claims
from xerscope.config import DEFAULT_SETTINGS

# When `xerscope app` launched the server (cli/web_app.py), not when Streamlit first imported this
# module: that import happens at the first page run, after the first reader signed in. A whole
# second, like the token's iat, so a sign-in in the same second as the start is not refused.
APP_STARTED = int(os.environ.get("XERSCOPE_STARTED", time.time()))

# How far ahead of the app's clock a sign-in may be: what oauth2-proxy v7.15.6 allows its own cookie
# (pkg/encryption/utils.go), for two machines whose clocks differ.
AHEAD_OF_CLOCK_SECONDS = 5 * 60

# A reader ends another session within this long of a sign-in, which asked for the passkey (id_token): "having
# authenticated again", OWASP ASVS 5.0.0 7.5.2. Later, "My sessions" asks them to sign in again first.
RECENT_SIGN_IN_SECONDS = 5 * 60

# How often an open page looks again at its sign-in (require_reader), so that an untouched one lets its data go.
WATCH_SECONDS = 60

# A line of the readers file: one sub (Pocket ID's is a UUID). No space, comma, quote, "#" or "@".
SUB = re.compile(r"[A-Za-z0-9._-]{1,255}")
_BAD_LINES: dict[Path, tuple[list[int], list[int]]] = {}  # what was last reported of each readers file

JOB_SLOTS = ("_load_job", "_score_job")  # session state: the threads that work for one session
OPENED_WITH = "sign_in_opened_with"  # session state: the sign-in and the connection a valid token opened

# The security events of the sign-in (OWASP ASVS 5.0.0 16.3.1 to 16.3.3): a sign-in first seen, each
# refusal with its reason, each session ended and how. To the container's log, beside
# Caddy's and Pocket ID's; the sub is written with repr() so a crafted value cannot forge a line
# (16.4.1). No token is ever logged, only its iat.
LOG = logging.getLogger("xerscope.sign_in")
if not LOG.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    LOG.addHandler(_handler)
    LOG.setLevel(logging.INFO)


@dataclass(frozen=True)
class Reader:
    """Who the ID token names, the sign-in it belongs to (its ``iat``), when it expires, and the page's connection.

    ``connection`` is the handshake's ``Sec-WebSocket-Key``, random for each one (RFC 6455 §4.1).
    """

    sub: str
    signed_in: int
    device: str
    expires: int
    connection: str
    email: str = ""  # a label for "My sessions": it identifies nobody


@dataclass
class SignIn:
    """One sign-in as the app saw it: its browser and the time of its last rerun."""

    device: str
    last_seen: float


@dataclass(frozen=True)
class NotBefore:
    """A reader's sign-ins older than ``time`` are ended, but ``kept`` (the browser that ended the others)."""

    time: int
    kept: int | None


@dataclass
class Registry:
    """Every reader's sign-ins seen since the app started, and the ones ended."""

    sign_ins: dict[str, dict[int, SignIn]] = field(default_factory=dict)
    ended: set[tuple[str, int]] = field(default_factory=set)
    not_before: dict[str, NotBefore] = field(default_factory=dict)
    readers: set[str] = field(default_factory=set)  # the readers file at the last check
    lock: threading.Lock = field(default_factory=threading.Lock)

    def is_ended(self, sub: str, signed_in: int) -> bool:
        """Return whether this sign-in was ended. The caller holds the lock."""
        limit = self.not_before.get(sub)
        too_old = limit is not None and signed_in < limit.time and signed_in != limit.kept
        return too_old or (sub, signed_in) in self.ended


REGISTRY = Registry()  # one per process: every Streamlit session of the app shares it


def _setting() -> str:
    return os.environ.get("XERSCOPE_SIGN_IN", "").strip().lower()


def is_required() -> bool:
    """Return whether every page needs a signed-in reader (XERSCOPE_SIGN_IN=required)."""
    return _setting() == "required"


def setting_refusal(headers: dict[str, str]) -> str | None:
    """Return why the app may show no page at all, None when XERSCOPE_SIGN_IN is sound for this request."""
    if is_required():
        return None
    if _setting():
        return f"XERSCOPE_SIGN_IN={_setting()!r} is neither unset nor 'required'"
    if any(name.lower() == "x-auth-request-email" and value.strip() for name, value in headers.items()):
        return "a sign-in proxy names a reader, but XERSCOPE_SIGN_IN is not 'required'"
    return None


def reader_from_headers(headers: dict[str, str]) -> Reader | None:
    """Return the reader the request's ID token names, None without a token that ``id_token`` accepts."""
    lowered = {name.lower(): value for name, value in headers.items()}
    authorization = lowered.get("authorization", "")
    if not authorization:
        return None
    try:
        claims = verified_claims(authorization, issuer_from_environment())
    except Refused as refused:
        LOG.warning("ID token not accepted: %s", refused)
        return None
    return Reader(
        sub=str(claims["sub"]).strip().lower(),  # lowercased as oauth2-proxy compares it (validator.go)
        email=str(claims["email"]).strip(),
        signed_in=claims["iat"],
        device=lowered.get("user-agent", "")[:160],
        expires=claims["exp"],
        connection=lowered.get("sec-websocket-key", ""),
    )


def readers_allowed(path: Path) -> set[str]:
    """Return the ``sub`` values of the readers file, lowercased; blank lines and lines starting with ``#`` skipped.

    The file oauth2-proxy reads as CSV (``--authenticated-emails-file``, v7.15.6 validator.go): an unreadable
    file allows nobody, and so does a quote outside a comment, which may join lines there. Any other line that
    is not one ``sub`` (a comma, a trailing comment, an email) is ignored. Both are logged by line number.
    """
    subs, ignored, quoted = set(), [], []
    for number, value in _data_lines(path):
        if '"' in value:
            quoted.append(number)
        elif SUB.fullmatch(value):
            subs.add(value.lower())
        else:
            ignored.append(number)
    _report_bad_lines(path, ignored, quoted)
    return set() if quoted else subs


def _data_lines(path: Path) -> list[tuple[int, str]]:
    """Return the number and text of each line of the readers file that is neither blank nor a comment."""
    try:
        text = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return []
    # split on CSV's line ends, not str.splitlines'
    lines = [(number, line, line.strip(" \t\r")) for number, line in enumerate(text.split("\n"), start=1)]
    return [(number, value) for number, line, value in lines if value and not line.startswith("#")]


def _report_bad_lines(path: Path, ignored: list[int], quoted: list[int]) -> None:
    """Tell the administrator which lines of the readers file are wrong, once per change, never what they hold."""
    if _BAD_LINES.get(path, ([], [])) == (ignored, quoted):
        return
    _BAD_LINES[path] = (ignored, quoted)
    if quoted:
        LOG.error("readers file: a quote on line(s) %s: nobody may read until it is removed", quoted)
    if ignored:
        LOG.warning(
            "readers file: line(s) %s ignored: one sub per line, a comment on its own line starting with '#' "
            "(a comma can stop oauth2-proxy from reading the whole file: at its next start, nobody gets in)",
            ignored,
        )


def is_idle(sign_in: SignIn, now: float) -> bool:
    """Return whether this sign-in has passed the idle limit: it is over (ASVS 5.0.0 7.3.1)."""
    return now - sign_in.last_seen > DEFAULT_SETTINGS.sign_in_idle_minutes * 60


def refusal(reader: Reader | None, now: float, allowed: set[str], registry: Registry) -> str | None:
    """Return why this request may not read the app, None when it may."""
    if reader is None:
        return "No reader is signed in."
    if reader.sub not in allowed:
        return "This account may no longer read the app."
    if reader.signed_in - now > AHEAD_OF_CLOCK_SECONDS:
        return "The sign-in time is ahead of the clock."
    if reader.signed_in < APP_STARTED:
        return "The app restarted since you signed in."
    if now - reader.signed_in > DEFAULT_SETTINGS.sign_in_max_hours * 3600:
        return f"Sessions last {DEFAULT_SETTINGS.sign_in_max_hours:g} hours at most."
    with registry.lock:
        seen = registry.sign_ins.get(reader.sub, {}).get(reader.signed_in)
        if seen is not None and is_idle(seen, now):
            return f"No action for {DEFAULT_SETTINGS.sign_in_idle_minutes:g} minutes."
        if registry.is_ended(reader.sub, reader.signed_in):
            return "This session was ended."
    return None


def expiry_refusal(reader: Reader, now: float, session: MutableMapping) -> str | None:
    """Return why an expired token may not open this page, None while it is valid or when it was at the opening.

    ``session`` is the page's own state. Streamlit gives it back to a page that reconnects, so it remembers the
    connection the token opened, not only the token.
    """
    opening = (reader.signed_in, reader.connection)
    if now < reader.expires:  # refused "on or after" it, RFC 7519 §4.1.4
        session[OPENED_WITH] = opening
        return None
    if reader.connection and session.get(OPENED_WITH) == opening:
        return None
    return "A page opened over an hour after you signed in needs your passkey again. Your other tabs will sign out too."


def is_recent_sign_in(reader: Reader, now: float) -> bool:
    """Return whether the reader gave their passkey lately enough to end another session."""
    return now - reader.signed_in <= RECENT_SIGN_IN_SECONDS


def record(sub: str, signed_in: int, device: str, now: float, registry: Registry) -> None:
    """Record a rerun of an accepted sign-in: its browser and the time, for the idle limit and "My sessions".

    A sign-in past the maximum lifetime is dropped from the reader's list: it can never be accepted again.
    """
    oldest = now - DEFAULT_SETTINGS.sign_in_max_hours * 3600
    with registry.lock:
        sign_ins = registry.sign_ins.setdefault(sub, {})
        if signed_in not in sign_ins:
            LOG.info("sign-in accepted: reader=%r iat=%d device=%r", sub, signed_in, device)
        for expired in [kept for kept in sign_ins if kept < oldest]:
            del sign_ins[expired]
        sign_ins[signed_in] = SignIn(device, now)


def sign_ins_of(sub: str, now: float, registry: Registry) -> dict[int, SignIn]:
    """Return a copy of a reader's sign-ins that are neither ended nor idle past the limit, by ``iat``."""
    with registry.lock:
        return {
            signed_in: SignIn(seen.device, seen.last_seen)
            for signed_in, seen in registry.sign_ins.get(sub, {}).items()
            if not registry.is_ended(sub, signed_in) and not is_idle(seen, now)
        }


def end(sub: str, signed_in_list: list[int], registry: Registry) -> None:
    """End these sign-ins of a reader: their next rerun is refused, and so is every page they open."""
    with registry.lock:
        registry.ended.update((sub, signed_in) for signed_in in signed_in_list)
    LOG.warning("sessions ended from My sessions: reader=%r iat=%s", sub, sorted(signed_in_list))


def end_all_but(sub: str, kept: int | None, now: float, registry: Registry) -> None:
    """End every sign-in of a reader but one, those that opened no page since the app started included."""
    with registry.lock:
        _end_all_of(sub, kept, now, registry)
    LOG.warning("sessions ended from My sessions: reader=%r all but iat=%s", sub, kept)


def _end_all_of(sub: str, kept: int | None, now: float, registry: Registry) -> None:
    """End a reader's sign-ins but ``kept``: each one seen, and each older than now. The caller holds the lock.

    A sign-in seen may be ahead of the clock (``AHEAD_OF_CLOCK_SECONDS``), so no time limit ends them all.
    One the app never saw and that is ahead of its clock is not ended.
    """
    registry.not_before[sub] = NotBefore(int(now), kept)
    registry.ended.update((sub, signed_in) for signed_in in registry.sign_ins.get(sub, {}) if signed_in != kept)


def end_sign_ins_of_removed_readers(allowed: set[str], now: float, registry: Registry) -> None:
    """End for good the sign-ins of each reader whose line left the readers file since the last check.

    Put back, the line gives the access, not the old sessions. A file without any reader ends nothing:
    an editor may empty it for the moment it takes to write it.
    """
    if not allowed:
        return
    with registry.lock:
        removed = registry.readers - allowed
        registry.readers = allowed
        for sub in removed:
            _end_all_of(sub, None, now, registry)
    for sub in sorted(removed):
        LOG.warning("sessions ended, reader removed from the readers file: reader=%r", sub)


def sign_out(reader: Reader | None, registry: Registry) -> None:
    """End this sign-in in the app: its other tabs keep a WebSocket that oauth2-proxy never sees again."""
    if reader is None:
        return
    with registry.lock:
        registry.ended.add((reader.sub, reader.signed_in))
    LOG.info("signed out: reader=%r iat=%d", reader.sub, reader.signed_in)


def sign_out_url() -> str:
    """Return the sign-out link, relative to the host.

    oauth2-proxy drops its cookie, ends the grant at Pocket ID (``--backend-logout-url``), then comes
    back to the app, where Pocket ID asks for the passkey again (``--prompt=login``).
    """
    prefix = os.environ.get("XERSCOPE_PATH", "").strip("/")
    return f"/{prefix}/oauth2/sign_out?rd=/{prefix}/"


def current_reader() -> Reader | None:
    """Return the reader this run's headers name, None when signing in is off or nobody is named."""
    return reader_from_headers(dict(st.context.headers.items())) if is_required() else None


def _refusal_of(reader: Reader | None, now: float) -> str | None:
    """Return why this reader may not read the app (None when they may), the readers file read again."""
    allowed = readers_allowed(Path(os.environ.get("XERSCOPE_READERS", "")))
    end_sign_ins_of_removed_readers(allowed, now, REGISTRY)
    return refusal(reader, now, allowed, REGISTRY)


def _refusal_now() -> tuple[Reader | None, float, str | None]:
    """Return this run's reader, the time, and why the reader may not read the app (None when they may)."""
    reader = current_reader()
    now = time.time()
    reason = _refusal_of(reader, now)
    if reason is None and reader is not None:  # refusal() covers the second
        reason = expiry_refusal(reader, now, st.session_state)
    return reader, now, reason


def _checked_reader() -> tuple[Reader | None, str | None]:
    """Return this run's reader and why they are refused (None when accepted), an accepted run recorded as an action."""
    reader, now, reason = _refusal_now()
    if reason is None and reader is not None:  # refusal() covers the second
        record(reader.sub, reader.signed_in, reader.device, now, REGISTRY)
    return reader, reason


def require_reader() -> Reader | None:
    """Return the signed-in reader, or stop the run with the way to sign in again; None when signing in is off.

    Called first on every run of the whole app, before the sidebar and the page: a refused run shows
    nothing of the data. A fragment's or a dialog's rerun goes through ``checked`` or ``polled`` instead.
    """
    unsound = setting_refusal(dict(st.context.headers.items()))
    if unsound is not None:
        LOG.error("no page shown: %s", unsound)
        st.title("The app is not set up")
        st.write("Its sign-in setting is wrong. The administrator finds the reason in the app's log.")
        st.stop()
    if not is_required():
        return None
    reader, reason = _checked_reader()
    if reason is not None or reader is None:
        LOG.warning(
            "sign-in refused: %s reader=%r iat=%s",
            reason,
            reader.sub if reader else None,
            reader.signed_in if reader else None,
        )
        _release_refused_page(reader)
        st.title("Sign in again")
        st.write(reason)
        st.link_button(
            "Sign in",
            sign_out_url(),
            type="primary",
            icon=":material/login:",
            on_click=sign_out,
            args=(reader, REGISTRY),
        )
        st.stop()
        return None  # st.stop raises; for the type checker
    st.sidebar.link_button(
        "Sign out", sign_out_url(), icon=":material/logout:", on_click=sign_out, args=(reader, REGISTRY)
    )
    with st.sidebar:
        _watch_the_sign_in()
    return reader


def _release_refused_page(reader: Reader | None) -> None:
    """Drop what the page holds of the series, as for a closed tab (ADR-0051), when the refusal cannot end by itself.

    Kept while no reader is named or the readers file has no reader: the file may be being written. A sign-in
    ahead of the clock is released although that refusal ends with time: it takes the app's clock stepping back
    by more than ``AHEAD_OF_CLOCK_SECONDS``, and letting the data go is the safe side.
    """
    if reader is None or not readers_allowed(Path(os.environ.get("XERSCOPE_READERS", ""))):
        return
    page = cast(ScriptRunContext, get_script_run_ctx())  # a page's run has one
    page.uploaded_file_mgr.remove_session_files(page.session_id)
    release(st.session_state, page.fragment_storage)


def release(state: MutableMapping | SessionState, fragments: FragmentStorage) -> None:
    """Stop the threads that work for a session, then empty its state and its fragments (ADR-0051).

    The closures of the fragments hold what a page drew: the Files window and the series it listed.
    """
    for slot in JOB_SLOTS:
        if slot in state and state[slot] is not None:
            state[slot].cancelled = True
    state.clear()
    fragments.clear()


Arguments = ParamSpec("Arguments")
Result = TypeVar("Result")


def checked(part: Callable[Arguments, Result]) -> Callable[Arguments, Result]:
    """Return ``part`` checking the reader first, its rerun recorded as an action, for a fragment or a dialog.

    Streamlit reruns a fragment or a dialog alone, without ``require_reader``. A refused reader gets a
    run of the whole app instead, which shows "Sign in again" and logs why. Goes right above the def,
    under Streamlit's st.fragment or st.dialog decorator.
    """

    @functools.wraps(part)
    def checked_part(*args: Arguments.args, **kwargs: Arguments.kwargs) -> Result:
        if is_required():
            _, reason = _checked_reader()
            if reason is not None:
                st.rerun(scope="app")
        return part(*args, **kwargs)

    return checked_part


def polled(part: Callable[Arguments, Result]) -> Callable[Arguments, Result]:
    """Return ``part`` checking the reader first, like ``checked``, its rerun not recorded, for a fragment on a timer.

    A poll is not the reader's action: counted as one, an open page would never go idle (ASVS 5.0.0 7.3.1).
    """

    @functools.wraps(part)
    def polled_part(*args: Arguments.args, **kwargs: Arguments.kwargs) -> Result:
        if is_required():
            _, _, reason = _refusal_now()
            if reason is not None:
                st.rerun(scope="app")
        return part(*args, **kwargs)

    return polled_part


@st.fragment(run_every=WATCH_SECONDS)
@polled
def _watch_the_sign_in() -> None:
    """Draw nothing: ``polled`` reruns the app once the reader is refused, a click or not."""


def account_section(views: Path, signed_in: bool) -> dict[str, list]:
    """Return the navigation's "Account" section (My sessions) for a signed-in reader, else nothing."""
    if not signed_in:
        return {}
    return {"Account": [st.Page(views / "sessions.py", title="My sessions", icon=":material/devices:")]}


# Answered without a reader, neither holds data: the container's check asks the first without a token ("ok"); an open
# page asks both before it reconnects, and without the second it never says "Sign in again" after a restart
# (server options only: Streamlit 1.69.0, starlette_routes.py).
OPEN_PATHS = frozenset({"/_stcore/health", "/_stcore/host-config"})


class ReaderOnly:
    """ASGI middleware: an HTTP request is answered only for a reader the page would accept, else 403.

    The rule of ``refusal`` (OWASP ASVS 5.0.0 7.4.1): oauth2-proxy's cookie outlives the sign-in the app ended.
    Nothing is recorded: a request is not the reader's action (7.3.1), and a sign-in not seen yet passes without
    being listed. The token's expiry is not judged: an open page asks for files past it (``expiry_refusal``).
    """

    def __init__(self, app: ASGIApp) -> None:
        """Keep the app the accepted requests go to."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass one connection on, or answer 403 for an HTTP request of no accepted reader."""
        if scope["type"] == "http" and is_required() and scope["path"] not in OPEN_PATHS:
            reader = reader_from_headers(dict(Headers(scope=scope)))
            reason = _refusal_of(reader, time.time())
            if reason is not None:
                await _refused_response(reader, reason)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _refused_response(reader: Reader | None, reason: str) -> HTMLResponse:
    """Log a refused HTTP request and return its answer: the reason and the way to sign in again, nothing kept.

    A reload of an ended session stops here, before the page: without the link it could not sign in again
    until the cookie ends. The path is not logged.
    """
    LOG.warning(
        "request refused: %s reader=%r iat=%s",
        reason,
        reader.sub if reader else None,
        reader.signed_in if reader else None,
    )
    page = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Sign in again</title>'
        f'<h1>Sign in again</h1><p>{html.escape(reason)}</p><p><a href="{html.escape(sign_out_url())}">Sign in</a></p>'
    )
    return HTMLResponse(page, status_code=403, headers={"Cache-Control": "no-store"})
