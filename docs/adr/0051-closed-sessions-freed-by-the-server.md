# ADR-0051: The server frees the sessions of closed tabs itself

| | |
|---|---|
| Status | Proposed |
| Date | 2026-12-26 |
| Scope | `src/xerscope/app/remote_server.py`, `app/.streamlit/config.toml`, `tests/test_closed_sessions.py` |
| Sources | The maintainer's decision of 2026-11-24 (15 s, the clean-up forced by the app, not awaited); Streamlit 1.69.0, `runtime/caching/ttl_cache.py`, `runtime/websocket_session_manager.py`, `runtime/app_session.py`; OWASP ASVS 5.0.0, 14.2.2 |

## Context

A session holds what its reader loaded: the files, the parsed series, results, texts typed, files uploaded and
downloads made. A disconnected session can be taken up again for `server.disconnectedSessionTTL` (15 s). Past it
Streamlit reports it absent and removes it only when something else is written to its store, or its length is asked,
and never shuts it down: the files of the last tab closed stayed in memory until another one closed. Streamlit has no
public hook for the end of a session.

## Options considered

| Option | Cost |
|---|---|
| **A task on the server's event loop, started by `st.App`'s `lifespan` (chosen)** | reads private attributes: `Runtime._session_mgr`, its `_session_storage`, that storage's `_cache`, `AppSession._fragment_storage` |
| A daemon thread that asks the store's length | the store is not thread-safe, and the last session stays held |
| The heavy objects in a registry of the app's own, `session_state` holding a key | public API only, but every cache of the app changes |

## Decision

Every 5 s, a task of `remote_server` takes the sessions it saw stored, and those just expired, that are now neither
stored nor connected. For each it cancels the load and score jobs, shuts the session down (uploaded files, files
served), empties its state and its fragments. The fragments matter: their closures hold what a window drew, the parsed
series with it.

A release of Streamlit that moves one of these attributes fails `tests/test_closed_sessions.py`; a server running
anyway goes on serving. An attribute of the runtime or of its store moved: one line is logged and the task ends.
`AppSession._fragment_storage` moved: one line is logged for each closed session, whose fragments stay, and the task
goes on. An error is logged by its class name alone.

## Consequences

- Measured on a served app, one tab, two demo files, disconnected limit 3 s: 2 parsed files held 20 s after the tab
  closed without the task, 0 with it.
- `xerscope app` without a sign-in runs the script directly, has no `st.App`, and keeps Streamlit's behaviour.
- A tab cut for more than 15 s starts a new session; past the ID token's hour it asks for the passkey again.
- A session that expires and is dropped by a write of Streamlit's own before the task has ever seen it stored is not
  shut down: the task looks every 5 s, under the 15 s limit, so this needs a limit set under 5 s.
- An idle but open tab of a workstation keeps its data. With a sign-in, a session refused for good releases it,
  the tab left open (ADR-0031).
