"""``dalux`` says what a Dalux list holds, and which of its open items sit on finished or critical work.

``xerscope dalux list.xlsx`` counts the items by status and lot, never printing an item's text.
``--xer updates/`` sets them against the latest update: links, then the alerts DX-01 (item open, activity
finished) and DX-02 (item open for more than ``--max-open-days`` days on the longest path).

In order: the arguments, ``run_dalux``, the counts, then the links and alerts.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..config import DEFAULT_SETTINGS
from ..xer import Snapshot
from .common import add_out, add_project, fail, input_files, print_load_warnings, printed_date, write_csv

DALUX_LISTED = 20  # how many room and lot pairs `dalux --xer` lists as not linked


def add_dalux_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope dalux``."""
    parser.add_argument("file", nargs="?", help="the XLSX file exported from a Dalux list")
    parser.add_argument("--columns", metavar="TOML", help="your column file (default: the built-in titles)")
    parser.add_argument("--template", metavar="FILE", help="write the column file to edit to FILE (UTF-8)")
    parser.add_argument(
        "--xer", metavar="UPDATE", help="set the items against this XER file, or the latest one of a folder"
    )
    limit = DEFAULT_SETTINGS.site_item_max_open_days
    parser.add_argument("--max-open-days", type=int, default=limit, help=f"for the alert DX-02 (default {limit})")
    add_project(parser)
    add_out(parser, "with --xer, write each item and task, with the alert, to this CSV (no subject)")


def run_dalux(args: argparse.Namespace) -> int:
    """Count the items of the export; with ``--xer``, link them to the schedule and print the alerts."""
    from ..dalux import load_columns, read_dalux_export

    if args.template:
        _write_column_file(args.template)
        return 0
    _require_readable_export(args)
    columns = load_columns(args.columns)
    export = read_dalux_export(args.file, columns)
    _print_dalux_counts(export)
    if args.xer:
        _print_dalux_alerts(export, columns.links, args)
    return 0


def _write_column_file(destination: str) -> None:
    """Write the column file to edit."""
    from ..dalux import template_text

    Path(destination).write_text(template_text(), encoding="utf-8")
    print(f"written {destination}")


def _require_readable_export(args: argparse.Namespace) -> None:
    """Stop when no XLSX file is given to read, or ``--out`` has no update to write links of."""
    if not args.file:
        fail("dalux: give the XLSX file to read, or --template FILE")
    if args.out and not args.xer:
        fail("dalux: --out writes the links to an update, give it with --xer")
    if not Path(args.file).exists():
        fail(f"{args.file}: no such file")
    if Path(args.file).is_dir():
        fail(f"{args.file}: is a folder, not a file")


def _print_dalux_counts(export) -> None:
    """Print counts, statuses and lots only: a subject can name people."""
    is_open = export.items["is_open"]
    opened, closed, unknown = int(is_open.sum()), int((~is_open).sum()), int(is_open.isna().sum())
    print(f"{export.source}  export date {printed_date(export.export_date)}")
    print(f"{len(is_open)} items: {opened} open, {closed} closed, {unknown} of unknown status")
    print(f"without a room: {int((export.items['room'] == '').sum())}")
    for column in ("status", "lot"):
        _print_value_counts(export.items, column)
    for warning in export.warnings:
        print(f"warning: {warning}", file=sys.stderr)


def _print_value_counts(items, column: str) -> None:
    """Print how many items bear each value of ``column``."""
    print(f"\n{column}")
    for value, count in items[column].value_counts().items():
        print(f"  {count:6} {value or '(empty)'}")


def _print_dalux_alerts(export, link_names, args: argparse.Namespace) -> None:
    """Print the links and alerts of the items against the latest update; write them all to ``--out``."""
    from ..analysis.site.site_alerts import by_activity, site_alerts

    snapshot, file_count = _latest_update(args.xer, args.project)
    found = site_alerts(snapshot, export.items, link_names, args.max_open_days, export.export_date)
    print(f"\n{snapshot.source}  data date {printed_date(snapshot.data_date)}  (latest of {file_count})")
    _print_links(found)
    _print_alerts(found, args.max_open_days)
    for warning in found.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.out:
        write_csv(by_activity(found.rows, snapshot), args.out)
        print(f"\nwritten {args.out} ({len(found.rows)} items)")


def _latest_update(path: str, project: str | None) -> tuple[Snapshot, int]:
    """Return the update of latest status date among the files of ``path`` (a file or a folder), and their number."""
    from ..analysis.site.site_alerts import latest_update
    from ..store import SnapshotStore

    store = SnapshotStore.from_paths(input_files([path]), project)
    latest = latest_update(store)
    print_load_warnings(latest.warnings)
    projects = sorted({str(snapshot.project_code) for snapshot in store})
    if len(projects) > 1:
        print(f"warning: several project codes in {path}: {projects}", file=sys.stderr)
    return latest, len(store)


def _print_links(found) -> None:
    """Print how many items are linked to the schedule, then the first room and lot pairs that are not."""
    from ..analysis.site.site_links import LINKED, NOT_LINKED, TO_CONFIRM

    links = found.rows["link"].value_counts()
    print(", ".join(f"{links.get(link, 0)} {link}" for link in (LINKED, TO_CONFIRM, NOT_LINKED)))
    for name in found.names_not_linked.head(DALUX_LISTED).itertuples(index=False):
        print(f"  {name.items:6} {name.reason}: room {name.room or '(empty)'}, lot {name.lot or '(empty)'}")


def _print_alerts(found, max_open_days: int) -> None:
    """Print the number of each alert, the first items alerted and why others were not judged."""
    from ..analysis.site.site_alerts import FINISHED_STILL_OPEN, OPEN_ON_PATH

    alerts = found.rows["alert"].value_counts()
    print(f"\n{alerts.get(FINISHED_STILL_OPEN, 0)} {FINISHED_STILL_OPEN}: open item, finished activity")
    print(
        f"{alerts.get(OPEN_ON_PATH, 0)} {OPEN_ON_PATH}: item open for more than {max_open_days} days, "
        f"longest path: {found.path_source}"
    )
    _print_alerted_items(found.rows)
    for note, count in found.not_judged["note"].value_counts().items():
        print(f"  {count:6} not judged: {note}")


def _print_alerted_items(rows) -> None:
    """Print the first items that bear an alert, with their activities."""
    alerted = rows[rows["alert"] != ""]
    for row in alerted.head(DALUX_LISTED).itertuples(index=False):
        link = f" ({row.reason})" if row.reason else ""
        print(f"  {row.alert} row {row.row} room {row.room}: {', '.join(row.activities)}: {row.note}{link}")
