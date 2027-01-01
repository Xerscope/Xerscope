"""``info``, ``changelog``, ``export``, ``sample``: what the files hold, what changed, the tables of them.

``info`` prints one line per update given. ``changelog`` compares an older file with a newer one. ``export``
writes the BI tables of a folder of updates. ``sample`` writes demo files to try the rest on. Each command is its
arguments, then what it does.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..xer import Snapshot
from .common import (
    add_out,
    add_paths,
    add_project,
    input_files,
    print_load_warnings,
    printed_date,
    require_folder,
    whole_number,
    write_csv,
)


def add_info_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope info``."""
    add_paths(parser)
    add_project(parser, "project short name, if files hold several")


def run_info(args: argparse.Namespace) -> int:
    """Print one line per update: data date, forecast finish and its shift, counts."""
    from ..store import SnapshotStore

    store = SnapshotStore.from_paths(input_files(args.paths), project_code=args.project)
    columns = [
        "data_date",
        "source",
        "forecast_finish",
        "finish_shift_wd",
        "activities",
        "complete",
        "critical",
        "relationships",
    ]
    print(store.summary[columns].round({"finish_shift_wd": 1}).to_string(index=False))
    print_load_warnings(store.warnings)
    return 0


def add_changelog_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope changelog``."""
    parser.add_argument("old")
    parser.add_argument("new")
    add_project(parser)
    add_out(parser, "write the full changelog to this CSV")


def run_changelog(args: argparse.Namespace) -> int:
    """Print how many changes of each kind lie between two files; write them all to ``--out``."""
    from ..analysis.updates.changelog import changelog, summary
    from ..store import project_code_warnings
    from ..xer import load_snapshot

    old, new = load_snapshot(args.old, args.project), load_snapshot(args.new, args.project)
    print_load_warnings(old.warnings + new.warnings + [str(line) for line in project_code_warnings([old, new])])
    _print_compared_files(old, new)
    changes = changelog(old, new)
    counts = summary(changes)
    # the project's own dates and totals are in the CSV only: a new status date is not counted here
    print("no change (the project's dates and totals aside)" if counts.empty else counts.to_string(index=False))
    if args.out:
        write_csv(changes, args.out)
        print(f"\nwritten {args.out} ({len(changes)} changes)")
    return 0


def _print_compared_files(old: Snapshot, new: Snapshot) -> None:
    """Say which files, projects and data dates are compared, and warn when the older one comes second."""
    named = [
        f"{Path(update.source).name} ({update.project_code}, data date {printed_date(update.data_date)})"
        for update in (old, new)
    ]
    print(" -> ".join(named))
    if _is_older_file_second(old, new):
        print("warning: the first file is the later one: a change reads backwards", file=sys.stderr)


def _is_older_file_second(old: Snapshot, new: Snapshot) -> bool:
    """Say whether both files have a data date and the first one's is the later."""
    return old.data_date is not None and new.data_date is not None and old.data_date > new.data_date


def add_export_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope export``."""
    parser.add_argument("folder")
    parser.add_argument("--out", default="export")
    parser.add_argument("--format", choices=["parquet", "csv"], default="parquet")
    add_project(parser)


def run_export(args: argparse.Namespace) -> int:
    """Write the BI tables of the folder of updates and print the files written."""
    from ..export import write_tables
    from ..store import SnapshotStore

    require_folder(args.folder)
    store = SnapshotStore.from_folder(args.folder, project_code=args.project)
    print_load_warnings(store.warnings)
    for written_path in write_tables(store, args.out, args.format):
        print(written_path)
    return 0


def add_sample_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope sample``."""
    parser.add_argument("--out", default="data/sample")
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument(
        "--units", type=whole_number(1), default=1, help="process units of the project: 120 make over 3,000 activities"
    )


def run_sample(args: argparse.Namespace) -> int:
    """Write the demo series and print its files."""
    from ..sample import generate

    for sample_path in generate(args.out, weeks=args.weeks, units=args.units):
        print(sample_path)
    return 0
