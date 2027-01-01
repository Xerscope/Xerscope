"""``check`` asks which checks of a standard each update passes, ``standards`` which checks there are.

Example: ``xerscope check W01.xer W02.xer --standard P6 --fail-on fail`` prints one table per file (check,
target, actual, found, total, status). When 2 results have status fail and 1 has status error, it says
"3 result(s) with status error/fail" and exits 1; with ``--fail-on error`` it counts 1, and exits 1 too.

In order: the arguments, ``run_check`` (one update at a time, then the exit code, then ``--expect``), then
``run_standards``.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..xer import Snapshot
from .common import (
    add_out,
    add_paths,
    add_project,
    baseline_snapshot,
    fail,
    input_files,
    print_load_warnings,
    printed_date,
    require_distinct_outputs,
    write_csv,
)

if TYPE_CHECKING:
    from ..analysis import Baseline
    from ..store import SnapshotStore

# --fail-on: the statuses that make `check` exit 1 (a CI job or script stops on a schedule that misses the standard)
FAIL_ON = {"none": set(), "fail": {"fail", "error"}, "error": {"error"}}


def add_check_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope check``."""
    add_paths(parser)
    parser.add_argument("--standard", default="P6", help="P6, DCMA, DECM, INTEGRITY or the path to your .toml")
    _add_baseline_arguments(parser)
    add_project(parser)
    _add_result_arguments(parser)


def _add_baseline_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--baseline", help="baseline .xer (or P6 XML) for BEI / missed / late checks")
    parser.add_argument(
        "--planned-baseline", action="store_true", help="no baseline file: use each file's planned dates (target_*)"
    )
    parser.add_argument(
        "--baseline-in-file",
        action="store_true",
        help="use the P6 Project Baseline each file holds (sum_base_proj_id), as Check Schedule does; "
        "a file without a usable one falls back on --baseline / --planned-baseline, else none",
    )


def _add_result_arguments(parser: argparse.ArgumentParser) -> None:
    """Add what is written, compared and counted as a failure."""
    add_out(parser, "write all results to this CSV")
    parser.add_argument(
        "--flagged",
        metavar="DIR",
        help="write the items to correct, one CSV per file and check: those found, or, for a minimum target, "
        "those that miss it",
    )
    parser.add_argument(
        "--expect",
        metavar="CSV",
        help="counts typed from P6's Check Schedule summary (id,found,total[,file]); exit 1 on a difference, "
        "2 when it holds no count",
    )
    parser.add_argument(
        "--fail-on",
        choices=list(FAIL_ON),
        default="none",
        help="exit 1 when a check fails (fail) or cannot run (error); default: always 0",
    )


@dataclass
class _CheckRun:
    """One ``xerscope check``: what each update is checked with."""

    args: argparse.Namespace
    standard: object
    store: SnapshotStore
    files_by_name: dict[str, Path]  # Snapshot.source is the file name
    baselines_read: dict[str, Baseline] = field(default_factory=dict)  # by the id the update names


def run_check(args: argparse.Namespace) -> int:
    """Check every update against the standard and return the exit code."""
    import pandas as pd

    run = _prepare_check(args)
    every_result = pd.concat([_check_update(run, snapshot) for snapshot in run.store])
    if args.out:
        write_csv(every_result, args.out)
        print(f"\nwritten {args.out}")
    return _check_exit_code(every_result, args.expect, args.fail_on)


def _prepare_check(args: argparse.Namespace) -> _CheckRun:
    """Read the standard and the files; stop when the file names cannot serve the options."""
    from ..store import SnapshotStore

    standard = _standard(args.standard)
    files = input_files(args.paths)
    files_by_name = {path.name: path for path in files}
    if args.baseline_in_file and len(files_by_name) < len(files):
        fail("--baseline-in-file needs distinct file names")
    if args.flagged:
        require_distinct_outputs(files, "--flagged")
    # one series, so checks against the previous update (DECM 06A504, 06A506c) can run
    store = SnapshotStore.from_paths(files, args.project)
    print_load_warnings(store.warnings)
    return _CheckRun(args, standard, store, files_by_name)


def _standard(spec: str):
    """Return the built-in standard ``spec`` names, or the one of the .toml file it is the path of."""
    from ..analysis import builtin_standards, load_standard

    found = builtin_standards()
    if spec.upper() in found:
        return found[spec.upper()]
    if not Path(spec).is_file():
        fail(f"unknown standard {spec!r}: use {', '.join(found)} or a .toml file")
    return load_standard(spec)


def _check_update(run: _CheckRun, snapshot: Snapshot):
    """Check one update, print its table and return its results, with its file and data date.

    With ``--flagged``, also write the CSVs of the items to correct (``_write_flagged``), which removes those an
    earlier run left for a check that now lists nothing.
    """
    from ..analysis import AnalysisContext, results_frame, run_standard

    file_name = Path(snapshot.source).name
    baseline = _update_baseline(run, snapshot)
    results = run_standard(run.standard, AnalysisContext(snapshot, run.store, baseline=baseline))
    frame = results_frame(results)
    frame.insert(0, "file", file_name)
    frame.insert(1, "data_date", snapshot.data_date)
    if run.args.flagged:
        _write_flagged(results, Path(run.args.flagged), Path(snapshot.source).stem)
    _print_results(run.standard, snapshot, baseline, frame)
    return frame


def _update_baseline(run: _CheckRun, snapshot: Snapshot) -> Baseline | None:
    """Return the first found: the baseline the file holds, the baseline file, the file's own planned dates."""
    from ..analysis import Baseline
    from ..analysis.schedule.baseline import baseline_in_file

    in_file = None
    if run.args.baseline_in_file:
        in_file = baseline_in_file(snapshot, run.files_by_name[snapshot.source].read_bytes())
    from_baseline_file = _baseline_read_once(run.args.baseline, snapshot, run.baselines_read)
    return in_file or from_baseline_file or (Baseline.planned(snapshot) if run.args.planned_baseline else None)


def _baseline_read_once(path: str | None, update: Snapshot, read: dict[str, Baseline]) -> Baseline | None:
    """Return the baseline of ``update`` from ``read``, by the id it names; read and kept there the first time.

    None without a baseline file.
    """
    from ..analysis import Baseline

    if not path:
        return None
    pointer = update.file_baseline.proj_id
    if pointer not in read:
        read[pointer] = Baseline.from_snapshot(baseline_snapshot(path, update))
    return read[pointer]


def _write_flagged(results, out_dir: Path, file_stem: str) -> None:
    """Write the items to correct, one CSV per check that lists some, to diff against P6's own lists.

    Those found, or, for a minimum target, those that miss it. A check of this run that lists nothing removes
    the file of its name, which an earlier run left.
    """
    from ..export import make_owner_only_folder

    make_owner_only_folder(out_dir)
    for result in results:
        listed = out_dir / f"{file_stem}_{result.metric.id}.csv"
        if result.flagged.empty:
            listed.unlink(missing_ok=True)
        else:
            write_csv(result.flagged, listed)


def _print_results(standard, snapshot: Snapshot, baseline: Baseline | None, frame) -> None:
    """Print the table of one update under its file, data date and baseline."""
    print(
        f"\n{standard.name} · {Path(snapshot.source).name} · data date {printed_date(snapshot.data_date)}"
        f" · baseline {baseline.label if baseline else 'none'}"
    )
    # ``actual`` as the pages write it, so that it never contradicts the status beside it
    columns = ["id", "check", "target", "actual", "found", "total", "status"]
    shown = frame.assign(actual=frame["result"])
    print(shown[columns].to_string(index=False, float_format="{:.2f}".format))


def _check_exit_code(every_result, expect_csv: str | None, fail_on: str) -> int:
    """1 when the counts differ from those expected, or a result has a status ``--fail-on`` names; else 0."""
    if expect_csv and _expect_differs(every_result, expect_csv):
        return 1
    statuses = FAIL_ON[fail_on]
    hits = every_result[every_result["status"].isin(statuses)]
    if len(hits):
        print(f"\n{len(hits)} result(s) with status {'/'.join(sorted(statuses))}", file=sys.stderr)
        return 1
    return 0


# --- --expect: the counts typed from P6 ---


def _expect_differs(results, expect_csv: str) -> bool:
    """Compare found / total with the counts typed from a P6 Check Schedule summary.

    The CSV has columns id, found, total, and file when several files were checked (the
    file name without its folder). Prints every expected line as expected / got.
    """
    from ..analysis import compare_counts

    run_ids = set(results["id"])
    expected = _expected_counts(expect_csv, run_ids)
    keys = ["file", "id"] if "file" in expected.columns else ["id"]
    if "file" not in expected.columns and results["file"].nunique() > 1:
        fail(f"{expect_csv}: add a 'file' column, {results['file'].nunique()} files were checked")
    compared = compare_counts(results, expected, keys)
    print(f"\nExpected (from {expect_csv}) vs xerscope:")
    print(compared.to_string(index=False))
    _say_unknown_checks(compared, run_ids)
    differences = int((~compared["match"]).sum())
    if differences:
        print(f"\n{differences} difference(s)", file=sys.stderr)
    else:
        print("\nall counts match")
    return differences > 0


def _say_unknown_checks(compared, run_ids: set) -> None:
    """Name the typed ids that no check of this run bears."""
    unknown = sorted(set(compared["id"]) - run_ids)
    if unknown:
        named = ", ".join(typed_id or "a line without id" for typed_id in unknown)
        print(f"not a check of this run: {named}", file=sys.stderr)


def _expected_counts(expect_csv: str, run_ids):
    """Return the counts typed in ``expect_csv`` (comma, semicolon or tab), its ids as the run writes them.

    Stops when the file cannot be read, lacks a column, holds a count that is not a whole number, or no count.
    """
    typed = _typed_table(expect_csv)
    counts = _whole_counts(typed, expect_csv)
    counts["id"] = _ids_as_the_run_writes_them(counts["id"], run_ids)
    if "file" in typed.columns:
        counts["file"] = typed["file"].str.strip()
    return counts


def _typed_table(expect_csv: str):
    """Return the CSV as text, its column names stripped; stop when a column of the counts is missing."""
    import csv

    import pandas as pd

    try:
        typed = pd.read_csv(expect_csv, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    except (ValueError, csv.Error) as error:  # pandas.errors.ParserError is a ValueError
        fail(f"{expect_csv}: not a readable CSV: {error}")
    typed = typed.rename(columns=str.strip)
    missing = {"id", "found", "total"} - set(typed.columns)
    if missing:
        fail(f"{expect_csv}: columns {', '.join(sorted(missing))} missing")
    return typed


def _whole_counts(typed, expect_csv: str):
    """Return id, found and total of each typed line, the counts as whole numbers."""
    from ..analysis.quality.checks import checked_counts

    try:
        counts = checked_counts(typed)
    except ValueError as error:
        fail(f"{expect_csv}: found and total must be whole numbers: {error}")
    if counts[["found", "total"]].isna().all(axis=None):
        fail(f"{expect_csv}: no count to compare")
    return counts


def _ids_as_the_run_writes_them(typed_ids, run_ids) -> list:
    """Return the ids, one typed in another case taking the run's; one no check bears stays as typed."""
    by_upper = {run_id.upper(): run_id for run_id in run_ids}
    return [typed_id if typed_id in run_ids else by_upper.get(typed_id.upper(), typed_id) for typed_id in typed_ids]


# --- xerscope standards ---


def add_standards_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope standards``."""
    parser.add_argument("--rules", action="store_true", help="list rules and their parameters")
    parser.add_argument(
        "--template",
        nargs="?",
        const="-",
        metavar="FILE",
        help="write a standard template to FILE (UTF-8), or print it",
    )


def run_standards(args: argparse.Namespace) -> int:
    """List the standards, or the rules (``--rules``), or give the template (``--template``)."""
    if args.template:
        _give_template(args.template)
    elif args.rules:
        _print_rules()
    else:
        _print_standards()
    return 0


def _give_template(destination: str) -> None:
    """Print the template of a standard, or write it to the file ``destination``."""
    from ..analysis import template_text

    if destination == "-":
        print(template_text(), end="")
    else:
        Path(destination).write_text(template_text(), encoding="utf-8")
        print(f"written {destination}")


def _print_rules() -> None:
    """Print each rule: its unit, its parameters and what it says of itself."""
    from ..analysis import RULES

    for rule in RULES.values():
        params = ", ".join(f"{name}={value!r}" for name, value in rule.params.items())
        print(f"{rule.name}  [{rule.unit}{', needs baseline' if rule.needs_baseline else ''}]\n  ({params})")
        print("  " + rule.doc.replace("\n", "\n  ") + "\n")


def _print_standards() -> None:
    """Print each built-in standard and its checks."""
    from ..analysis import builtin_standards

    for standard in builtin_standards().values():
        print(f"{standard.id:6} {standard.name} ({len(standard.metrics)} metrics)")
        for metric in standard.metrics:
            print(f"   {metric.id:8} {metric.name:42} {metric.threshold_label:10} rule={metric.rule}")
    print("\nYour own: xerscope standards --template my.toml, then --standard my.toml")
