"""Site items: a Dalux list export against the latest update, its alerts first (ADR-0032 to 0034)."""

from functools import partial

import streamlit as st

from xerscope.analysis.site_alerts import (
    FINISHED_STILL_OPEN,
    OPEN_ON_PATH,
    SiteAlerts,
    by_activity,
    latest_update,
    site_alerts,
)
from xerscope.analysis.site_links import LINKED, NOT_LINKED, TO_CONFIRM
from xerscope.app import ui
from xerscope.app.cache import memo
from xerscope.app.downloads import csv_download, download_text
from xerscope.app.session import _digest
from xerscope.app.state import open_in_gantt, page_header, require_store
from xerscope.config import DEFAULT_SETTINGS
from xerscope.dalux import DaluxExport, load_columns, read_dalux_export, template_text

EXPORT, COLUMN_FILE = "site_export", "site_columns"  # uploads kept while other pages are visited: (name, bytes)
MAX_DAYS = "site_max_open_days"
ALERT_COLUMNS = ["alert", "note", "room", "lot", "task_code", "task_name", "subject", "created", "number", "row"]
CHECK_COLUMNS = [column for column in ALERT_COLUMNS if column != "alert"]
NOTE = {"note": st.column_config.TextColumn("Note", width="large", help="Why the alert, or why the item has none.")}


def _keep(name: str) -> None:
    """Keep the file just uploaded, or forget it when it was removed: a widget's value goes with its page."""
    upload = st.session_state[f"{name}_upload"]
    st.session_state[name] = (upload.name, upload.getvalue()) if upload is not None else None


def _forget(name: str) -> None:
    st.session_state[name] = None


def _uploader(name: str, label: str, suffix: str, help_text: str) -> tuple[str, bytes] | None:
    """Show one upload and return the file kept for it, None without one."""
    st.file_uploader(label, type=[suffix], key=f"{name}_upload", on_change=_keep, args=(name,), help=help_text)
    kept = st.session_state.get(name)
    if kept is not None and st.session_state.get(f"{name}_upload") is None:
        st.button(
            f"Forget {ui.md_text(kept[0])}",
            key=f"{name}_forget",
            on_click=_forget,
            args=(name,),
            help="The file uploaded earlier in this session is still read; this drops it.",
        )
    return kept


def _read(export_file: tuple[str, bytes], column_file: tuple[str, bytes] | None, max_open_days: int):
    """Return the export and its alerts; ``ValueError`` when a file cannot be used."""
    toml_name, toml = column_file or ("", None)
    columns = load_columns(toml, toml_name)
    export_name, content = export_file
    export = read_dalux_export(content, columns, export_name)
    return export, site_alerts(latest, export.items, columns.links, max_open_days, export.export_date)


def show_counts(export: DaluxExport, found: SiteAlerts, max_open_days: int) -> None:
    """Show how many items raise each alert, could not be judged, and found a task."""
    links, alerts = found.rows["link"].value_counts(), found.rows["alert"].value_counts()
    is_open = export.items["is_open"]
    ui.kpis(
        [
            (
                "Open item, finished task",
                int(alerts.get(FINISHED_STILL_OPEN, 0)),
                None,
                f"{FINISHED_STILL_OPEN}: the task is complete in the update, the item is still open in the export",
            ),
            (
                "Old item on the longest path",
                int(alerts.get(OPEN_ON_PATH, 0)),
                None,
                f"{OPEN_ON_PATH}: created more than {max_open_days} calendar days before the status date, task not "
                f"complete and on the longest path ({found.path_source})",
            ),
            (
                "Not judged",
                len(found.not_judged),
                None,
                "Items without alert because something is missing: status not in the column file, no task found, "
                "no creation date, or several tasks of which only some would raise the alert",
            ),
            ("Items", len(is_open), None, f"{int(is_open.sum())} open, {int((~is_open).sum())} closed"),
            ("Linked to one task", int(links.get(LINKED, 0)), None, "One task has the item's room and lot"),
            ("To confirm", int(links.get(TO_CONFIRM, 0)), None, "Several tasks have the item's room and lot"),
            ("Not linked", int(links.get(NOT_LINKED, 0)), None, "No task has the item's room and lot"),
        ]
    )


def _shown(rows, items):
    """Return ``rows`` as the tables list them: one per item and task, with the item's subject."""
    return by_activity(rows, latest).merge(items[["row", "subject"]], on="row")


def show_alerts(found: SiteAlerts, items) -> None:
    """Show the alerts, then the CSV of every item, which holds no subject."""
    ui.section(
        "Alerts",
        "One line per item and task. An open item does not prove the task unfinished: each line asks for a check.",
    )
    ui.table(
        _shown(found.rows[found.rows["alert"] != ""], items),
        columns=ALERT_COLUMNS,
        key="site_alerts",
        reading="site_alerts",
        overrides=NOTE,
        open_task=partial(open_in_gantt, snapshot=latest),
        empty="No alert among the items that could be judged; the count Not judged says how many could not.",
    )
    csv_download(
        by_activity(found.rows, latest),
        f"site_items_{ui.stamp(latest.data_date)}.csv",
        "Download every item (CSV)",
        key="site_items_csv",
        sources=[latest.source],
    )


def show_rest(found: SiteAlerts, items) -> None:
    """Show the items with a task and no verdict, then the rooms and lots that found no task."""
    not_judged = found.not_judged[found.not_judged["link"] != NOT_LINKED]
    with st.expander(f"Linked, not judged ({len(not_judged)})"):
        ui.table(
            _shown(not_judged, items),
            columns=CHECK_COLUMNS,
            key="site_not_judged",
            reading="site_not_judged",
            overrides=NOTE,
            empty="Every item with a task was judged.",
        )
    unlinked = found.names_not_linked
    with st.expander(f"Rooms and lots without a task ({len(unlinked)})"):
        ui.table(
            unlinked,
            key="site_unlinked",
            reading="site_unlinked",
            empty="Every item has at least one task.",
        )


store = require_store()
page_header(
    "Site items",
    store,
    store.latest,
    lead="A Dalux list export (XLSX) read against the latest update only: open items on finished tasks, and items "
    "open for long on the longest path. A task is found by its room and lot activity codes, never by likeness. The "
    "files stay in this session's memory.",
)
try:
    latest = latest_update(store)
except ValueError as error:
    st.error(ui.md_text(error), icon=":material/block:")
    st.stop()

export_column, file_column, days_column = st.columns([2, 2, 1], gap="large")
with export_column:
    export_file = _uploader(
        EXPORT,
        "Dalux export (.xlsx)",
        "xlsx",
        "The Excel export of a Dalux list, with the columns Pièces, Sujet and Statut at least. Its date is read in "
        "its name (YYYY-MM-DD).",
    )
with file_column:
    column_file = _uploader(
        COLUMN_FILE,
        "Column file (.toml)",
        "toml",
        "Your column titles, the open and closed statuses, the two activity codes that hold the room and the lot, "
        "and the lots whose names differ in P6. The same file as `xerscope dalux --columns`.",
    )
    download_text(
        "Column file to edit",
        template_text(),
        "dalux.toml",
        "application/toml",
        help_text="The built-in column file. Fill the statuses and the activity codes, then upload it above.",
    )
max_open_days = days_column.number_input(
    "Open for more than (days)",
    min_value=0,
    value=st.session_state.get(MAX_DAYS, DEFAULT_SETTINGS.site_item_max_open_days),
    step=1,
    help="Calendar days from the item's creation to the status date, past which an open item on the longest path "
    "is an alert. No standard sets it: 14 is this project's default.",
)
st.session_state[MAX_DAYS] = max_open_days
if export_file is None:
    st.info("Upload a Dalux export to compare it with the latest update.")
    st.stop()

try:
    export, found = memo(
        (
            "site_items",
            export_file[0],
            _digest(export_file[1]),
            column_file and _digest(column_file[1]),
            max_open_days,
        ),
        _read,
        export_file,
        column_file,
        max_open_days,
        baseline=False,
    )
except ValueError as error:
    st.error(ui.md_text(error), icon=":material/block:")
    code_types = sorted(set(latest.code_values["type_name"]))
    st.caption(f"Activity codes of this update: {ui.md_text(', '.join(code_types) or 'none')}.")
    st.stop()

for warning in export.warnings + found.warnings:
    st.warning(ui.md_text(warning), icon=":material/warning:")
show_counts(export, found, max_open_days)
show_alerts(found, export.items)
show_rest(found, export.items)
