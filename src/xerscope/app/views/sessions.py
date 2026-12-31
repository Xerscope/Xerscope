"""My sessions: the reader's sign-ins on this app, each browser on its line, and a way to end the others.

OWASP ASVS 5.0.0 7.5.2 (view the active sessions and, having authenticated again, end any) and
7.4.3 (end the others after a passkey changed). oauth2-proxy has no way to ask for the passkey inside a
session, so a session is ended within 5 minutes of a sign-in: later, the page offers to sign in again, which
ends this browser's sign-in first. Shown on the remote stack only (XERSCOPE_SIGN_IN=required); the list lives in
the app's memory and starts empty when the app restarts, which also ends every sign-in
(``sign_in.refusal``).
"""

import time
from datetime import UTC, datetime

import streamlit as st

from xerscope.app.access import sign_in
from xerscope.app.base import ui


def _when(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d %H:%M UTC")


reader = sign_in.current_reader()  # streamlit_app.main has accepted it already
st.title("My sessions")
if reader is None:
    st.write("Nobody signs in on this instance.")
    st.stop()

st.caption(f"Signed in as {ui.md_text(reader.email)}.")  # a label: the token's sub is what names the reader
st.caption(
    "Each line is a browser signed in with your account. After changing or removing a passkey, "
    "end the sessions you do not recognise, or all the others."
)
now = time.time()
sessions = sign_in.sign_ins_of(reader.sub, now, sign_in.REGISTRY)
can_end = sign_in.is_recent_sign_in(reader, now)
for signed_in, seen in sorted(sessions.items(), reverse=True):
    this_one = signed_in == reader.signed_in
    with st.container(border=True):
        st.markdown(f"**{'This browser' if this_one else 'Another browser'}** · signed in {_when(signed_in)}")
        st.caption(
            f"{ui.md_text(seen.device or 'unknown browser')} · last action {int((now - seen.last_seen) // 60)} min ago"
        )
        if (
            can_end
            and not this_one
            and st.button(
                "End this session",
                key=f"end_{signed_in}",
                help="Signs that browser out at its next click, and refuses any page it opens until it signs in again.",
            )
        ):
            sign_in.end(reader.sub, [signed_in], sign_in.REGISTRY)
            st.rerun()
if not can_end:
    st.write(
        "To end a session, sign in again with your passkey, then come back to this page within 5 minutes. "
        "This browser is signed out first."
    )
    st.link_button(
        "Sign in again to end sessions",
        sign_in.sign_out_url(),
        type="primary",
        icon=":material/login:",
        on_click=sign_in.sign_out,
        args=(reader, sign_in.REGISTRY),
    )
elif st.button(
    "End all other sessions",
    type="primary",
    help="Signs out every browser but this one, listed above or not. Do it after changing or removing a passkey.",
):
    sign_in.end_all_but(reader.sub, reader.signed_in, now, sign_in.REGISTRY)
    st.rerun()
st.link_button(
    "Sign out of this browser",
    sign_in.sign_out_url(),
    icon=":material/logout:",
    on_click=sign_in.sign_out,
    args=(reader, sign_in.REGISTRY),
)
