"""What the browser holds of a Gantt: the rows and the links of a drawing are sent to it once.

They weigh megabytes on a large schedule. Shared by the pages that draw the Gantt's component (Gantt & WBS, Tasks).
"""

from __future__ import annotations

import streamlit as st


def drawing_to_send(sent_key: str, drawing: str) -> dict:
    """Return the ``drawing`` and ``is_held`` of ``viz.gantt_data``: held when it is the last one sent.

    ``sent_key``: where the session keeps the last one sent, one key per chart.
    """
    is_held = st.session_state.get(sent_key) == drawing
    st.session_state[sent_key] = drawing
    return {"drawing": drawing, "is_held": is_held}


def send_again(sent_key: str) -> None:
    """Send the drawing whole on the next run: the browser did not get it (the component's trigger "missing")."""
    st.session_state.pop(sent_key, None)
