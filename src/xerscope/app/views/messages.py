"""Messages: what reading the files said.

One row per message with the files it comes from (``SnapshotStore.messages``), and each file's own line on demand.
"""

import pandas as pd
import streamlit as st

from xerscope.app import ui
from xerscope.app.session import counted
from xerscope.app.state import page_header, require_store
from xerscope.store import Message
from xerscope.xer.load_warnings import CATEGORIES, LoadWarning

HELP_MESSAGE_CATEGORY = (
    "What the message is about: calendars, codes (a P6 code in another case, or none), dates, values, "
    "structure (keys, tables, projects of the file), limits (what xerscope reads differently from P6)."
)
CATEGORY_COLUMN = {"category": st.column_config.TextColumn("Category", help=HELP_MESSAGE_CATEGORY)}


def message_rows(messages: list[Message]) -> pd.DataFrame:
    """One row per message: its category, its words, how many files said it and which, its rows."""
    rows = [
        {
            "category": message.category,
            "message": message.message,
            "file_count": len(message.files),
            "file_names": ", ".join(message.files),
            "rows": message.rows,
        }
        for message in messages
    ]
    return pd.DataFrame(rows, columns=["category", "message", "file_count", "file_names", "rows"]).astype(
        {"rows": "Int64"}
    )


def file_rows(lines: list[LoadWarning]) -> pd.DataFrame:
    """One row per line of a file, in the order of the series: what that file said, with its own rows."""
    rows = [
        {"source": line.file, "category": line.category, "message": line.message, "rows": line.rows} for line in lines
    ]
    return pd.DataFrame(rows, columns=["source", "category", "message", "rows"]).astype({"rows": "Int64"})


store = require_store()
page_header(
    "Messages",
    store,
    store.latest,
    lead="What reading the files said: one row per message, with the files it comes from. A file that P6 "
    "would not write still loads; each line says what was read and how.",
)

if not store.messages:
    ui.need("Reading the files said nothing: every value was read as P6 writes it.")
    st.stop()
categories_said = {message.category for message in store.messages}
present = [category for category in CATEGORIES if category in categories_said]
picked = st.multiselect(
    "Categories",
    present,
    key="messages_categories",
    placeholder="all",
    help=f"Shows the messages of the categories picked; none picked shows all. {HELP_MESSAGE_CATEGORY}",
)
shown = [message for message in store.messages if not picked or message.category in picked]
lines = [line for line in store.load_warnings if not picked or line.category in picked]  # in the order of the series

ui.section("By message", "The same words from several files are one row; Rows sums what each file counts.")
ui.table(
    message_rows(shown),
    key="messages",
    reading="messages",
    overrides=CATEGORY_COLUMN,
)
with st.expander(f"By file · {counted(len(lines), 'line')}"):
    ui.table(
        file_rows(lines),
        key="messages_by_file",
        reading="messages_by_file",
        overrides=CATEGORY_COLUMN,
    )
