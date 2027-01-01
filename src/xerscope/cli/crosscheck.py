"""``crosscheck`` and ``pv-compare`` ask whether another tool finds what xerscope finds.

Three comparisons under ``crosscheck``: the reading of the files against MPXJ's; with ``--cpm``, the
recalculation against MPXJ's scheduler; with ``--p6``, against what P6 23.12 scheduled. ``pv-compare`` sets the
PV and EV labour units of an update against a P6 Activities export.
Example: ``--cpm`` on a file where 3 open values differ from MPXJ, 2 of them excused by a listed cause, prints
"1 difference(s) no listed cause explains" and exits 1.

In order: ``run_crosscheck`` (reading, then P6, then MPXJ's scheduler), then ``run_pv_compare``.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .common import (
    add_out,
    add_paths,
    add_project,
    baseline_snapshot,
    fail,
    finite_number,
    input_files,
    print_load_warnings,
    printed_date,
    tolerance_hours,
    whole_number,
    write_csv,
)


def add_crosscheck_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope crosscheck``."""
    add_paths(parser)
    add_out(parser, "write every comparison to this CSV")
    parser.add_argument(
        "--cpm",
        action="store_true",
        help="compare the recalculation with MPXJ's scheduler (build it: tests/reference/mpxj_cpm.py)",
    )
    parser.add_argument(
        "--p6",
        action="store_true",
        help="paths are held-out set folders (tests/reference/data/p6-heldout/validation/held-out/H1 ...): "
        "compare the recalculation with what P6 23.12 scheduled",
    )
    parser.add_argument("--show", type=whole_number(0), default=20, help="differences to print")


def run_crosscheck(args: argparse.Namespace) -> int:
    """Run the comparison the options name and return its exit code."""
    if args.p6:
        return _crosscheck_p6(args)
    if args.cpm:
        return _crosscheck_cpm(args)
    return _crosscheck_reading(args)


def _crosscheck_reading(args: argparse.Namespace) -> int:
    """Compare what xerscope reads from the files with what MPXJ reads."""
    from ..crosscheck import compare_paths

    checks = compare_paths(input_files(args.paths))
    if args.out:
        write_csv(checks, args.out)
    per_file = checks.groupby("file")["agree"].agg(agree="sum", checks="count")
    print(per_file.to_string())
    disagreeing = checks[~checks["agree"]]
    print(f"\n{len(disagreeing)} disagreement(s) out of {len(checks)} checks")
    if len(disagreeing):
        print(disagreeing.groupby("field").size().to_string())
        print(disagreeing.head(30).to_string(index=False))
    return 1 if len(disagreeing) else 0


# --- --p6: the held-out corpus ---


def _crosscheck_p6(args: argparse.Namespace) -> int:
    """Compare the CPM with P6 23.12's own results on the held-out corpus (set folders as paths)."""
    scores, errors = _heldout_scores(args.paths)
    for set_name, set_scores in scores.groupby("set"):
        _print_set_score(set_name, set_scores)
    for error in errors.itertuples():
        print(f"  {error.set} {error.case}: cannot schedule: {error.xerscope}")
    if args.out:
        write_csv(scores, args.out)
    differing = scores[~scores["agree"]]
    if len(differing) and args.show:
        columns = ["set", "case", "task_code", "status", "field", "p6", "xerscope"]
        print(differing[columns].head(args.show).to_string(index=False))
    return 0 if differing.empty else 1


def _heldout_scores(folders: list[str]) -> tuple:
    """Return the values compared in every set folder, and the cases that could not be scheduled."""
    import pandas as pd

    from ..crosscheck import p6_heldout_score

    frames = [p6_heldout_score(Path(folder).expanduser()) for folder in folders]
    scores = pd.concat(frames, ignore_index=True)
    errors = scores[scores["field"] == "error"]
    return scores[scores["field"] != "error"], errors


def _print_set_score(set_name: str, set_scores) -> None:
    """Print the share of values of one set identical to P6, then the share of each field."""
    by_field = set_scores.groupby("field")["agree"].mean().mul(100).round(1)
    print(
        f"{set_name}: {set_scores['agree'].mean():.1%} of {len(set_scores)} values identical to P6"
        + _resource_dependent_share(set_scores)
    )
    print("   " + "  ".join(f"{field_name} {agreement}%" for field_name, agreement in by_field.items()))


def _resource_dependent_share(set_scores) -> str:
    """Return the same share on the resource-dependent activities alone, empty when the set has none."""
    dependent = set_scores[set_scores["resource_dependent"]]
    if not len(dependent):
        return ""
    return f" ({dependent['agree'].mean():.1%} on {dependent['task_code'].nunique()} resource-dependent activities)"


# --- --cpm: MPXJ's scheduler ---


@dataclass
class _CpmTally:
    """What the files compared with MPXJ's scheduler add up to."""

    comparisons: list = field(default_factory=list)
    unexplained: int = 0
    stopped: int = 0  # files MPXJ could not schedule


def _crosscheck_cpm(args: argparse.Namespace) -> int:
    """Compare xerscope's CPM with MPXJ's PrimaveraScheduler, and both with what P6 stored."""
    _print_mpxj_scheduler()
    tally = _compare_files_with_mpxj(input_files(args.paths), args.show)
    if args.out:
        _write_comparisons(tally.comparisons, args.out)
    print(f"\n{tally.unexplained} difference(s) no listed cause explains")
    if tally.stopped:
        print(f"{tally.stopped} file(s) MPXJ could not schedule")
    if tally.unexplained:
        return 1
    return 2 if tally.stopped else 0


def _print_mpxj_scheduler() -> None:
    """Say which MPXJ scheduler runs, and warn when it is not the pinned one."""
    from ..crosscheck import mpxj_scheduler_source

    source = mpxj_scheduler_source()
    print(f"MPXJ scheduler: {source}")
    if "mpxj-cpm-" not in source:
        print(
            "warning: MPXJ's released scheduler predates its out-of-sequence fix (#972); build the pinned one "
            "(tests/reference/mpxj_cpm.py) and set XERSCOPE_MPXJ_CPM_JAR to its path",
            file=sys.stderr,
        )


def _compare_files_with_mpxj(paths: list[Path], show: int) -> _CpmTally:
    """Compare and print each file; one MPXJ stops on is named and counted."""
    from ..crosscheck import MpxjError

    tally = _CpmTally()
    for path in paths:
        try:
            comparison, differences = _crosscheck_cpm_file(path, show)
        except MpxjError as error:
            _say_mpxj_stopped(path, error)
            tally.stopped += 1
            continue
        tally.comparisons.append(comparison)
        tally.unexplained += differences
    return tally


def _say_mpxj_stopped(path: Path, error: Exception) -> None:
    """Name a file MPXJ stops on, with the options of it that MPXJ does not model."""
    from ..crosscheck import mpxj_unsupported
    from ..xer import load_snapshot

    print(f"xerscope: {error}", file=sys.stderr)
    for option in mpxj_unsupported(load_snapshot(path)):
        print(f"  option MPXJ does not model: {option}", file=sys.stderr)


def _write_comparisons(comparisons: list, out: str) -> None:
    """Write every comparison.

    Written even when no file was compared: the CSV of an earlier run must not stand for this one.
    """
    import pandas as pd

    write_csv(pd.concat(comparisons) if comparisons else pd.DataFrame(), out)


def _crosscheck_cpm_file(path: Path, show: int):
    """Print one file against MPXJ; return the comparison and the number of differences nothing explains.

    Printed: the share of identical values per field, what explains a difference, then the rest.
    """
    from ..crosscheck import cpm_crosscheck
    from ..xer import load_snapshot

    snapshot = load_snapshot(path)
    comparison = cpm_crosscheck(path).assign(file=path.name)
    not_placed = comparison.attrs["not_placed"]  # each one is a difference: nothing explains it
    if comparison.empty:  # every activity is complete, a level of effort, or not placed by MPXJ
        print(f"\n{path.name} · nothing to compare: no open activity both engines place")
        _say_not_placed(not_placed)
        return comparison, len(not_placed)
    comparable = comparison[comparison["comparable"]]
    print(f"\n{path.name} · {comparable['task_code'].nunique()} open activities")
    _say_not_placed(not_placed)
    _print_agreement(comparable)
    is_file_explained = bool(_print_file_causes(snapshot, comparison))
    differing = comparable[~comparable["xs_mpxj_work"]]
    unexplained = _unexplained_differences(snapshot, differing, is_file_explained)
    if show and not unexplained.empty:
        print(unexplained[["task_code", "field", "p6", "xerscope", "mpxj"]].head(show).to_string(index=False))
    return comparison, len(unexplained) + len(not_placed)


def _say_not_placed(task_codes: list[str]) -> None:
    """Name the open activities MPXJ's scheduler left out of its result."""
    if task_codes:
        print(f"  open activities MPXJ did not place: {', '.join(task_codes)}")


def _print_agreement(comparable) -> None:
    """Print, per field, the share of values identical between xerscope, MPXJ and what P6 stored."""
    agreement = comparable.groupby("field")[["xs_mpxj_work", "xs_p6", "mpxj_p6"]].mean().mul(100).round(2)
    agreement.columns = ["xerscope = MPXJ %", "xerscope = stored %", "MPXJ = stored %"]
    print(agreement.to_string())


def _print_file_causes(snapshot, comparison) -> list:
    """Print what in this file sets MPXJ apart and return those causes: any of them explains the whole file."""
    from ..crosscheck import (
        P6_SETTLED,
        UNRESOLVED,
        mpxj_inconsistent,
        mpxj_unsupported,
        settled_patterns,
        unresolved_patterns,
    )

    unsupported = mpxj_unsupported(snapshot)
    settled = settled_patterns(snapshot)
    unresolved = unresolved_patterns(snapshot)
    for option in unsupported:
        print(f"  option MPXJ does not model: {option}")
    for pattern in sorted(settled):
        print(f"  MPXJ differs from P6 here: {P6_SETTLED[pattern]}")
    for pattern in sorted(unresolved):
        print(f"  open question present: {UNRESOLVED[pattern]}")
    contradicted = mpxj_inconsistent(snapshot, comparison)
    if contradicted:
        print(f"  MPXJ contradicts itself on: {', '.join(sorted(contradicted)[:8])}")
    return [*unresolved, *settled, *contradicted, *unsupported]


def _unexplained_differences(snapshot, differing, is_file_explained: bool):
    """Return the rows of ``differing`` no listed cause excuses, none when a cause explains the whole file.

    Prints the cause of each free float excused by itself and how many differences were excused.
    """
    from ..crosscheck import P6_SETTLED, excused_row

    row_causes = [
        excused_row(snapshot, task_code, field_name)
        for task_code, field_name in zip(differing["task_code"], differing["field"], strict=True)
    ]
    for pattern in sorted({cause for cause in row_causes if cause}):
        print(f"  MPXJ differs from P6 here: {P6_SETTLED[pattern]}")
    unexplained = differing[[cause is None and not is_file_explained for cause in row_causes]]
    if len(differing) > len(unexplained):
        print(f"  {len(differing) - len(unexplained)} difference(s) excused by a listed cause")
    return unexplained


# --- pv-compare ---


def add_pv_compare_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope pv-compare``."""
    parser.add_argument("path", help="the update .xer")
    parser.add_argument("--baseline", help="baseline .xer or P6 XML (else --planned-baseline)")
    parser.add_argument("--planned-baseline", action="store_true", help="use the update's planned dates (target_*)")
    parser.add_argument("--p6", required=True, metavar="CSV", help="P6 Activities view saved as CSV")
    parser.add_argument(
        "--column",
        action="append",
        default=[],
        metavar="FIELD=HEADER",
        help="a column the export names otherwise, e.g. pv_hr='PV Labor Units' (fields: "
        "task_code pv_hr ev_hr schedule_pct bl_hr status bl_start bl_finish start finish)",
    )
    parser.add_argument(
        "--tolerance", type=tolerance_hours, default=None, metavar="H", help="gap under which an activity agrees"
    )
    parser.add_argument(
        "--p6-total", type=finite_number, default=None, metavar="H", help="PV labor units total shown by P6"
    )
    add_project(parser)
    add_out(parser, "write the five tables to this folder (default pv_compare)")


def run_pv_compare(args: argparse.Namespace) -> int:
    """Compare the PV and EV labour units of the update with a P6 Activities export, nothing kept.

    Block 10 of the diagnostic from the disk: four tables without code or name, and the activities in gap.
    """
    from ..app.debug import diagnostic
    from ..xer import load_snapshot

    snapshot = load_snapshot(args.path, args.project)
    print_load_warnings(snapshot.warnings)
    baseline = _pv_baseline(args, snapshot)
    if snapshot.data_date is None:
        fail(f"{args.path}: no data date")
    export = _p6_export(args.p6)
    columns = _p6_export_columns(args.p6, export, args.column)
    tolerance_hr = diagnostic.PV_P6_TOLERANCE_HR if args.tolerance is None else args.tolerance
    comparison, notes = diagnostic.compare_p6_export(snapshot, baseline, export, columns, tolerance_hr, args.p6_total)
    out = Path(args.out or "pv_compare")
    _write_pv_tables(comparison, out)
    print(f"{args.path} at {printed_date(snapshot.data_date)} against {args.p6} (tolerance {tolerance_hr:g} h)")
    _print_pv_summary(comparison, notes, out)
    return 0


def _pv_baseline(args: argparse.Namespace, snapshot):
    """Return the baseline of ``--baseline``, else the planned dates; stop when neither is asked for."""
    from ..analysis import Baseline

    if not args.baseline and not args.planned_baseline:
        fail("pv-compare: give --baseline BL.xer or --planned-baseline")
    if args.baseline:
        return Baseline.from_snapshot(baseline_snapshot(args.baseline, snapshot))
    return Baseline.planned(snapshot)


def _p6_export(p6_csv: str):
    """Return the table of the P6 export; stop when it cannot be read."""
    from ..app.debug import diagnostic

    try:
        return diagnostic.read_p6_export(p6_csv, Path(p6_csv).read_bytes())
    except ValueError as error:
        fail(f"{p6_csv}: {error}")


def _p6_export_columns(p6_csv: str, export, named: list[str]) -> dict:
    """Return the column of the P6 export holding each field, those ``--column FIELD=HEADER`` names first.

    Stops when a named field is unknown, a named header is not in the export or a required field has no column.
    """
    from ..app.debug import diagnostic

    columns = diagnostic.p6_export_columns(export, _named_columns(p6_csv, export, named))
    missing = [
        name for name, (_, required) in diagnostic.P6_EXPORT_FIELDS.items() if required and columns[name] is None
    ]
    if missing:
        fail(
            f"{p6_csv}: column(s) not found for {', '.join(missing)}; headers read: {', '.join(export.columns)}. "
            "Name them with --column FIELD=HEADER."
        )
    return columns


def _named_columns(p6_csv: str, export, named: list[str]) -> dict:
    """Return the header of the export each ``--column FIELD=HEADER`` gives to its field."""
    from ..app.debug import diagnostic

    chosen = {}
    for item in named:
        name, _, header = item.partition("=")
        if name not in diagnostic.P6_EXPORT_FIELDS or not header:
            fail(f"--column {item!r}: expected FIELD=HEADER with FIELD among {' '.join(diagnostic.P6_EXPORT_FIELDS)}")
        chosen[name] = diagnostic.p6_export_header(export, header)
        if chosen[name] is None:
            fail(f'{p6_csv}: no column "{header}" for {name}; headers read: {", ".join(export.columns)}')
    return chosen


def _write_pv_tables(comparison, out: Path) -> None:
    """Write the five tables into the folder ``out``."""
    from ..app.debug import diagnostic
    from ..export import make_owner_only_folder

    make_owner_only_folder(out)
    frames = {**diagnostic.pv_p6_frames(comparison), "10_pv_p6_activities_in_gap": comparison.activities}
    for name, frame in frames.items():
        write_csv(frame, out / f"{name}.csv")


def _print_pv_summary(comparison, notes: dict, out: Path) -> None:
    """Print what was set aside, the totals and the number of activities in gap."""
    set_aside = ", ".join(f"{count} {what.replace('_', ' ')}" for what, count in notes.items() if count)
    if set_aside:
        print(f"set aside: {set_aside}")
    print(comparison.totals.to_string(index=False))
    print(f"\n{len(comparison.activities)} activities in gap; tables written to {out}/")
