"""``recalc`` says whether xerscope schedules each file as P6 did.

Each file is scheduled again and set against the dates stored in it, field by field. Example of a printed
line: ``early_finish 118 / 120 identical`` says 120 activities store an early finish, and the recalculation
finds the same one for 118; the 2 others are listed (``--show`` of them).

In order: the arguments, ``run_recalc``, one file (``_recalculate_file``), then what is printed and written.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..config import DATETIME_FMT
from ..xer import Snapshot
from .common import (
    INPUT_ERROR,
    add_out,
    add_paths,
    add_project,
    input_files,
    print_load_warnings,
    printed_date,
    require_distinct_outputs,
    whole_number,
    write_csv,
)


def add_recalc_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope recalc``."""
    add_paths(parser)
    add_project(parser)
    add_out(parser, "write the recalculated dates and float to this CSV")
    parser.add_argument("--report", action="store_true", help="group the differences by activity shape")
    parser.add_argument("--show", type=whole_number(0), default=20, help="differences to print")


def run_recalc(args: argparse.Namespace) -> int:
    """Recalculate every file and return the worst exit code."""
    paths = input_files(args.paths)
    if args.out and len(paths) > 1:
        require_distinct_outputs(paths, "--out")
    # several files, given or found in a folder: one CSV each, named after its file
    return max([_recalculate_file(path, args, len(paths) == 1) for path in paths])


def _recalculate_file(path: Path, args: argparse.Namespace, is_only_file: bool) -> int:
    """Recalculate one file, print the comparison and return the file's exit code.

    ``INPUT_ERROR``, said on stderr, when it cannot be scheduled.
    """
    from ..analysis.schedule.cpm import ScheduleError, schedule
    from ..xer import load_snapshot

    snapshot = load_snapshot(path, args.project)
    # the leveling line is printed with the recalculation's own warnings, below
    print_load_warnings([str(line) for line in snapshot.load_warnings if not _is_leveling(line.message)])
    try:
        recalculated = schedule(snapshot)
    except ScheduleError as error:  # this file only: the next ones are still recalculated
        print(f"xerscope: {path}: {error}", file=sys.stderr)
        return INPUT_ERROR
    _print_comparison(path, snapshot, recalculated, args)
    if args.out:
        _write_recalculated(snapshot, recalculated, _output_path(path, args.out, is_only_file))
    return 0


def _is_leveling(message: str) -> bool:
    """Say whether a load warning is the one on leveled dates (``xer.model``), which ``recalc`` prints with its own."""
    return "(resource leveling?)" in message


def _print_comparison(path: Path, snapshot: Snapshot, recalculated, args: argparse.Namespace) -> None:
    """Print the file, the stored dates of activities and assignments reproduced, and the warnings."""
    from ..analysis.schedule.cpm import compare_assignments, compare_with_stored

    comparison = compare_with_stored(snapshot, recalculated)
    stored = comparison[comparison["stored"].notna()]
    print(
        f"\n{path.name} · {len(snapshot.activities)} activities"
        f" · data date {printed_date(snapshot.data_date, DATETIME_FMT)}"
        f" · recalculated finish {printed_date(recalculated.finish, DATETIME_FMT)}"
    )
    if stored.empty:
        print("  no stored dates to compare (never scheduled in P6?)")
    else:
        _print_stored_dates(snapshot, comparison, stored, args.show, args.report)
    _print_stored_assignment_dates(compare_assignments(snapshot, recalculated), args.show)
    _print_recalculation_warnings(snapshot, recalculated)


def _print_stored_dates(snapshot, comparison, stored, show: int, by_shape: bool) -> None:
    """How many stored dates of each field the recalculation reproduces, then the first that differ."""
    identical = stored.groupby("field")["agree"].agg(["sum", "count"])
    for field, row in identical.iterrows():
        print(f"  {field:20} {int(row['sum']):>7} / {int(row['count']):<7} identical")
    differing = stored[~stored["agree"]]
    if differing.empty:
        return
    if show:
        print(differing.head(show).to_string(index=False))
    if by_shape:
        _print_differences_by_shape(snapshot, comparison)


def _print_differences_by_shape(snapshot, comparison) -> None:
    """Print the differences grouped by the shape of the activity (``--report``)."""
    from ..verify.shapes import difference_report

    report = difference_report(snapshot, comparison)
    report["share"] = report["share"].map("{:.0%}".format)
    print("\n  differences by activity shape (status · type · constraint · links · option):")
    print(report.to_string(index=False))


def _print_stored_assignment_dates(comparison, show: int) -> None:
    """Print the same count for the remaining dates of the assignments; nothing when the file stores none."""
    stored = comparison[comparison["stored"].notna()]
    if stored.empty:
        return
    print(
        f"  assignments ({stored['taskrsrc_id'].nunique()}): "
        f"{int(stored['agree'].sum())} / {len(stored)} stored dates identical"
    )
    differing = stored[~stored["agree"]]
    if len(differing) and show:
        print(differing.head(show).to_string(index=False))


def _print_recalculation_warnings(snapshot: Snapshot, recalculated) -> None:
    """Print the warnings of the recalculation, then the leveled dates said at loading."""
    leveling = [str(line) for line in snapshot.load_warnings if _is_leveling(line.message)]
    for warning in recalculated.warnings + leveling:
        print(f"  warning: {warning}")


def _output_path(path: Path, out: str, is_only_file: bool) -> Path:
    """Return ``--out`` for a single file, else the same name with the file's own before it."""
    return Path(out) if is_only_file else Path(out).with_name(f"{path.stem}_{Path(out).name}")


def _write_recalculated(snapshot: Snapshot, recalculated, destination: Path) -> None:
    """Write the recalculated dates and float of each activity, with its name."""
    names = snapshot.activities.set_index("task_code")[["task_name"]]
    write_csv(recalculated.frame.join(names), destination, index=True)
    print(f"  written {destination}")
