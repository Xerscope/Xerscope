"""What `xerscope app` serves with XERSCOPE_SIGN_IN set: the app, every HTTP request checked (ADR-0031).

`streamlit run` finds the ``st.App`` below and serves it with uvicorn, with the same options, TLS
certificate and ``.streamlit/config.toml`` as the script alone (Streamlit 1.69.0, web/cli.py
and web/server/app_discovery.py). Without XERSCOPE_SIGN_IN, `xerscope app` runs
streamlit_app.py itself and this file is never read.

The sessions of closed tabs are freed here too (ADR-0051). Streamlit 1.69.0 marks a disconnected session
expired after server.disconnectedSessionTTL, drops it only when something else is written to its store
(runtime/caching/ttl_cache.py) and never shuts it down: the files of the last reader of the day stayed in
memory. A task of the server's event loop, where Streamlit's runtime lives, looks for them. It reads private
attributes of Streamlit, which a release can move (tests/test_closed_sessions.py fails then); the server goes
on. For one of the runtime or its store, the task says so and ends; for the session's fragment storage, each
closed session is logged as not freed, and the task goes on.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

import streamlit as st
from starlette.middleware import Middleware
from streamlit.runtime import Runtime
from streamlit.runtime.app_session import AppSession
from streamlit.runtime.session_manager import SessionInfo

from xerscope.app.access.sign_in import ReaderOnly

EVERY_S = 5  # under server.disconnectedSessionTTL (15 s): each stored session is seen before it expires
LOG = logging.getLogger(__name__)
JOB_SLOTS = ("_load_job", "_score_job")  # session_state: the threads that work for one session


def _empty(session: AppSession) -> None:
    """Stop the session's threads, then drop its uploaded files, the files it served, its state and its fragments.

    The closures of the fragments hold what a page drew: the Files window and the series it listed.
    """
    state = session.session_state
    for slot in JOB_SLOTS:
        if slot in state and state[slot] is not None:
            state[slot].cancelled = True
    session.shutdown()
    state.clear()
    session._fragment_storage.clear()


def free_closed_sessions(runtime: Runtime, seen: dict[str, SessionInfo]) -> dict[str, SessionInfo]:
    """Empty each session of ``seen`` that is neither stored nor connected any more; return those stored now.

    ``seen``: the disconnected sessions of the previous call. Kept here since a write of Streamlit's own
    drops the expired entries of its store without shutting their sessions down.
    """
    manager = runtime._session_mgr
    store = manager._session_storage._cache
    closed = seen | dict(store.expire())
    stored = dict(store.items())
    for session_id in closed.keys() - stored.keys():
        if manager.is_active_session(session_id):  # the tab came back
            continue
        try:
            _empty(closed[session_id].session)
        except Exception as error:  # noqa: BLE001 - the others are still freed
            LOG.warning("a closed session was not freed: %s", type(error).__name__)  # no value of the session
    return stored


async def _watch(runtime: Runtime) -> None:
    """Free the closed sessions every ``EVERY_S`` seconds, until the server stops."""
    seen: dict[str, SessionInfo] = {}
    while True:
        await asyncio.sleep(EVERY_S)
        try:
            seen = free_closed_sessions(runtime, seen)
        except (AttributeError, TypeError):
            LOG.warning("closed sessions are not freed: this release of Streamlit keeps them elsewhere")
            return


@contextlib.asynccontextmanager
async def lifespan(_app: object) -> AsyncIterator[None]:
    """Run the watch for as long as the server serves (``st.App``'s ``lifespan``)."""
    watch = asyncio.create_task(_watch(Runtime.instance()))
    try:
        yield
    finally:
        watch.cancel()


app = st.App("streamlit_app.py", middleware=[Middleware(ReaderOnly)], lifespan=lifespan)
