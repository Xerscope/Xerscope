"""A reader's sign-in on the remote stack (ADR-0031): who reads, and whether they still may.

oauth2-proxy and Caddy authenticate each HTTP request, but a Streamlit page lives on one WebSocket
opened at the first request: a session that expires, a reader removed from the readers file, a
session ended from "My sessions" would keep their open page. The app checks again at every rerun,
from the ID token Caddy copied from oauth2-proxy into the WebSocket handshake (``Authorization: Bearer``).
The token names the reader (``email``) and the sign-in (``iat``: one per browser, shared by its tabs).
``id_token`` verifies it first; no other header names anyone.

Refused, in this order (``refusal``; the numbers are OWASP ASVS 5.0.0's): no reader, or a token ``id_token``
refuses; a reader no longer in the readers file (7.4.2, 7.4.5); a sign-in ahead of the clock (2.2.1); a sign-in
older than the app's start (``XERSCOPE_STARTED``, set by `xerscope app`), since what follows is kept in memory;
a sign-in older than ``sign_in_max_hours`` (7.3.2); a sign-in idle for more than ``sign_in_idle_minutes``
(7.3.1); a sign-in ended (7.4.1, 7.4.3, 7.4.5, 7.5.2): by "Sign out", from "My sessions", or because the
reader's line left the readers file, even if it is back since.

Refused too: a connection opened with an expired token (``expiry_refusal``; 9.2.1). The token is good for one hour and
opens the page; the limits above then hold for that page. A new tab, a reload or a reconnection is a new opening.

Off when XERSCOPE_SIGN_IN is unset: on a workstation nobody signs in. ``required`` turns it on
(deploy/compose.yaml); any other value, or a reader named while it is unset, shows no page
(``setting_refusal``): a mistyped or deleted line must not drop the checks in silence.
"""

from __future__ import annotations

import functools
import logging
import os
import threading
import time
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import ParamSpec, TypeVar

import streamlit as st

from xerscope.app.id_token import Refused, issuer_from_environment, verified_claims
from xerscope.config import DEFAULT_SETTINGS

# When `xerscope app` launched the server (cli._cmd_app), not when Streamlit first imported this
# module: that import happens at the first page run, after the first reader signed in. A whole
# second, like the token's iat, so a sign-in in the same second as the start is not refused.
APP_STARTED = int(os.environ.get("XERSCOPE_STARTED", time.time()))

# How far ahead of the app's clock a sign-in may be: what oauth2-proxy v7.15.6 allows its own cookie
# (pkg/encryption/utils.go), for two machines whose clocks differ.
AHEAD_OF_CLOCK_SECONDS = 5 * 60

OPENED_WITH = "sign_in_opened_with"  # session state: the sign-in and the connection a valid token opened

# The security events of the sign-in (OWASP ASVS 5.0.0 16.3.1 to 16.3.3): a sign-in first seen, each
# refusal with its reason, each session ended and how. To the container's log, beside
# Caddy's and Pocket ID's; the email is written with repr() so a crafted value cannot forge a line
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

    email: str
    signed_in: int
    device: str
    expires: int
    connection: str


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

    def is_ended(self, email: str, signed_in: int) -> bool:
        """Return whether this sign-in was ended. The caller holds the lock."""
        limit = self.not_before.get(email)
        too_old = limit is not None and signed_in < limit.time and signed_in != limit.kept
        return too_old or (email, signed_in) in self.ended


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
        email=str(claims["email"]).strip().lower(),
        signed_in=claims["iat"],
        device=lowered.get("user-agent", "")[:160],
        expires=claims["exp"],
        connection=lowered.get("sec-websocket-key", ""),
    )


def readers_allowed(path: Path) -> set[str]:
    """Return the emails of the readers file, lowercased; blank lines and ``#`` comments skipped.

    The file oauth2-proxy reads (``--authenticated-emails-file``): an unreadable file allows nobody.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    return {line.strip().lower() for line in lines if line.strip() and not line.strip().startswith("#")}


def refusal(reader: Reader | None, now: float, allowed: set[str], registry: Registry) -> str | None:
    """Return why this request may not read the app, None when it may."""
    if reader is None:
        return "No reader is signed in."
    if reader.email not in allowed:
        return "This account may no longer read the app."
    if reader.signed_in - now > AHEAD_OF_CLOCK_SECONDS:
        return "The sign-in time is ahead of the clock."
    if reader.signed_in < APP_STARTED:
        return "The app restarted since you signed in."
    if now - reader.signed_in > DEFAULT_SETTINGS.sign_in_max_hours * 3600:
        return f"Sessions last {DEFAULT_SETTINGS.sign_in_max_hours:g} hours at most."
    with registry.lock:
        seen = registry.sign_ins.get(reader.email, {}).get(reader.signed_in)
        if seen is not None and now - seen.last_seen > DEFAULT_SETTINGS.sign_in_idle_minutes * 60:
            return f"No action for {DEFAULT_SETTINGS.sign_in_idle_minutes:g} minutes."
        if registry.is_ended(reader.email, reader.signed_in):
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


def record(email: str, signed_in: int, device: str, now: float, registry: Registry) -> None:
    """Record a rerun of an accepted sign-in: its browser and the time, for the idle limit and "My sessions".

    A sign-in past the maximum lifetime is dropped from the reader's list: it can never be accepted again.
    """
    oldest = now - DEFAULT_SETTINGS.sign_in_max_hours * 3600
    with registry.lock:
        sign_ins = registry.sign_ins.setdefault(email, {})
        if signed_in not in sign_ins:
            LOG.info("sign-in accepted: reader=%r iat=%d device=%r", email, signed_in, device)
        for expired in [kept for kept in sign_ins if kept < oldest]:
            del sign_ins[expired]
        sign_ins[signed_in] = SignIn(device, now)


def sign_ins_of(email: str, registry: Registry) -> dict[int, SignIn]:
    """Return a copy of a reader's sign-ins that are not ended, by ``iat``."""
    with registry.lock:
        return {
            signed_in: SignIn(seen.device, seen.last_seen)
            for signed_in, seen in registry.sign_ins.get(email, {}).items()
            if not registry.is_ended(email, signed_in)
        }


def end(email: str, signed_in_list: list[int], registry: Registry) -> None:
    """End these sign-ins of a reader: their next rerun is refused, and so is every page they open."""
    with registry.lock:
        registry.ended.update((email, signed_in) for signed_in in signed_in_list)
    LOG.warning("sessions ended from My sessions: reader=%r iat=%s", email, sorted(signed_in_list))


def end_all_but(email: str, kept: int | None, now: float, registry: Registry) -> None:
    """End every sign-in of a reader but one, those that opened no page since the app started included."""
    with registry.lock:
        registry.not_before[email] = NotBefore(int(now), kept)
    LOG.warning("sessions ended from My sessions: reader=%r all but iat=%s", email, kept)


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
        for email in removed:
            registry.not_before[email] = NotBefore(int(now), None)
    for email in sorted(removed):
        LOG.warning("sessions ended, reader removed from the readers file: reader=%r", email)


def sign_out(reader: Reader | None, registry: Registry) -> None:
    """End this sign-in in the app: its other tabs keep a WebSocket that oauth2-proxy never sees again."""
    if reader is None:
        return
    with registry.lock:
        registry.ended.add((reader.email, reader.signed_in))
    LOG.info("signed out: reader=%r iat=%d", reader.email, reader.signed_in)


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


def _refusal_now() -> tuple[Reader | None, float, str | None]:
    """Return this run's reader, the time, and why the reader may not read the app (None when they may)."""
    reader = current_reader()
    now = time.time()
    allowed = readers_allowed(Path(os.environ.get("XERSCOPE_READERS", "")))
    end_sign_ins_of_removed_readers(allowed, now, REGISTRY)
    reason = refusal(reader, now, allowed, REGISTRY)
    if reason is None and reader is not None:  # refusal() covers the second
        reason = expiry_refusal(reader, now, st.session_state)
    return reader, now, reason


def _checked_reader() -> tuple[Reader | None, str | None]:
    """Return this run's reader and why they are refused (None when accepted), an accepted run recorded as an action."""
    reader, now, reason = _refusal_now()
    if reason is None and reader is not None:  # refusal() covers the second
        record(reader.email, reader.signed_in, reader.device, now, REGISTRY)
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
            reader.email if reader else None,
            reader.signed_in if reader else None,
        )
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
    return reader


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


def account_section(views: Path, signed_in: bool) -> dict[str, list]:
    """Return the navigation's "Account" section (My sessions) for a signed-in reader, else nothing."""
    if not signed_in:
        return {}
    return {"Account": [st.Page(views / "sessions.py", title="My sessions", icon=":material/devices:")]}
