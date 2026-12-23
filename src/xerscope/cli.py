"""Command line: ``xerscope {app,info,check,recalc,standards,changelog,export,report,crosscheck,dalux,sample}``."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

from xerscope.config import DATE_FMT, DATETIME_FMT, DEFAULT_SETTINGS
from xerscope.xer import Snapshot, xer_files

if TYPE_CHECKING:
    from xerscope.analysis import Baseline

APP_PATH = Path(__file__).parent / "app" / "streamlit_app.py"
# --fail-on: the statuses that make `check` exit 1 (a CI job or script stops on a schedule that misses the standard)
FAIL_ON = {"none": set(), "fail": {"fail", "error"}, "error": {"error"}}

# Exit codes: 0 done, 1 a finding (--fail-on, --expect), 2 the input could not be used. A script
# can then tell a schedule that misses the standard from a file that could not be read.
INPUT_ERROR = 2
DALUX_LISTED = 20  # how many room and lot pairs `dalux --xer` lists as not linked


def fail(message: str) -> NoReturn:
    """Stop on input that cannot be used: one line on stderr, exit code 2, no traceback."""
    print(f"xerscope: {message}", file=sys.stderr)
    raise SystemExit(INPUT_ERROR)


def _expand(paths: list[str]) -> list[Path]:
    """Files as given; folders -> their *.xer, sorted. Nothing to read stops with exit 2 (``fail``)."""
    found: list[Path] = []
    for path in (Path(raw_path).expanduser() for raw_path in paths):
        if path.is_dir():
            found += xer_files(path)
        elif path.is_file():
            found.append(path)
        else:
            fail(f"{path}: no such file or folder")
    if not found:
        fail(f"no .xer file in {', '.join(paths)}")
    return found


def _add_paths(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("paths", nargs="+")


def _add_project(parser: argparse.ArgumentParser, help_text: str | None = None) -> None:
    parser.add_argument("--project", help=help_text)


def _add_out(parser: argparse.ArgumentParser, help_text: str) -> None:
    parser.add_argument("--out", help=help_text)


def _write_csv(frame, path, *, index: bool = False) -> None:
    from .export import csv_bytes

    Path(path).write_bytes(csv_bytes(frame, index=index))


def _cmd_app(args: argparse.Namespace) -> int:
    env = dict(os.environ)
    for flag, var in (
        ("data", "XERSCOPE_DATA"),
        ("baseline", "XERSCOPE_BASELINE"),
        ("standards", "XERSCOPE_STANDARDS"),
    ):
        if getattr(args, flag):
            env[var] = str(Path(getattr(args, flag)).expanduser().resolve())
    # The start of the app for the sign-in (app/sign_in.py), taken here because Streamlit imports
    # that module only at the first page run, after the first reader signed in.
    env["XERSCOPE_STARTED"] = str(int(time.time()))
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(APP_PATH),
        "--server.address",
        args.host,
        "--server.port",
        str(args.port),
        "--browser.gatherUsageStats",
        "false",
    ]
    # Streamlit reads .streamlit/config.toml from the working directory: run from the app
    # folder so the packaged theme and server settings apply wherever xerscope is started.
    return subprocess.call(cmd, env=env, cwd=APP_PATH.parent)


def _args_app(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", help="folder of weekly .xer files listed at start (tick them in Files to read)")
    parser.add_argument("--baseline", help="baseline .xer, or a P6 XML export holding the baseline")
    parser.add_argument("--standards", help="folder of your own standard .toml files")
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument(
        "--host",
        default="localhost",
        help="interface to listen on; default localhost. 0.0.0.0 exposes your schedules to the network",
    )


def _when(timestamp, fmt: str = DATE_FMT) -> str:
    """A date for printing; files without a data date or a finish exist."""
    import pandas as pd  # the CLI imports pandas lazily, so `xerscope app` starts fast

    return "-" if timestamp is None or pd.isna(timestamp) else f"{timestamp:{fmt}}"


def _args_info(parser: argparse.ArgumentParser) -> None:
    _add_paths(parser)
    _add_project(parser, "project short name, if files hold several")


def _cmd_info(args: argparse.Namespace) -> int:
    from .store import SnapshotStore

    store = SnapshotStore.from_paths(_expand(args.paths), project_code=args.project)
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
    for warning in store.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


def _standard(spec: str):
    from .analysis import builtin_standards, load_standard

    found = builtin_standards()
    if spec.upper() in found:
        return found[spec.upper()]
    if Path(spec).is_file():
        return load_standard(spec)
    fail(f"unknown standard {spec!r}: use {', '.join(found)} or a .toml file")


def _baseline_snapshot(path: str, update: Snapshot) -> Snapshot:
    """Return the baseline ``update`` is measured against in the file ``path`` (.xer or P6 XML export).

    An export can hold several baselines: the one the update names (PROJECT.sum_base_proj_id) is read, as the
    app does, else the export's Project Baseline.
    """
    from .xer import is_pmxml, load_snapshot
    from .xer.pmxml import index_pmxml

    data, name = Path(path).read_bytes(), Path(path).name
    if not is_pmxml(data):
        return load_snapshot(data, name=name)
    index = index_pmxml(data, name)
    pointer = update.file_baseline.proj_id
    project_id = pointer if pointer in index.baseline_spans else None
    return load_snapshot(data, name=name, project_id=project_id, pmxml_index=index)


def _baseline_read_once(path: str | None, update: Snapshot, read: dict[str, Baseline]) -> Baseline | None:
    """Return the baseline of ``update`` from ``read``, by the id it names; read and kept there the first time.

    None without a baseline file.
    """
    from .analysis import Baseline

    if not path:
        return None
    pointer = update.file_baseline.proj_id
    if pointer not in read:
        read[pointer] = Baseline.from_snapshot(_baseline_snapshot(path, update))
    return read[pointer]


def _args_check(parser: argparse.ArgumentParser) -> None:
    _add_paths(parser)
    parser.add_argument("--standard", default="P6", help="P6, DCMA or path to your .toml")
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
    _add_project(parser)
    _add_out(parser, "write all results to this CSV")
    parser.add_argument(
        "--flagged", metavar="DIR", help="write the items found by each check, one CSV per file and check"
    )
    parser.add_argument(
        "--expect",
        metavar="CSV",
        help="counts typed from P6's Check Schedule summary (id,found,total[,file]); exit 1 on a difference",
    )
    parser.add_argument(
        "--fail-on",
        choices=list(FAIL_ON),
        default="none",
        help="exit 1 when a check fails (fail) or cannot run (error); default: always 0",
    )


def _cmd_check(args: argparse.Namespace) -> int:
    import pandas as pd

    from .analysis import AnalysisContext, Baseline, results_frame, run_standard
    from .analysis.baseline import baseline_in_file
    from .store import SnapshotStore

    standard = _standard(args.standard)
    baselines_read: dict[str, Baseline] = {}  # by the id the update names
    files = _expand(args.paths)
    by_name = {path.name: path for path in files}  # Snapshot.source is the file name
    if args.baseline_in_file and len(by_name) < len(files):
        fail("--baseline-in-file needs distinct file names")
    # one series, so checks against the previous update (DECM 06A504, 06A506c) can run
    store = SnapshotStore.from_paths(files, args.project)
    frames = []
    for snapshot in store:
        file_name = Path(snapshot.source).name
        in_file = baseline_in_file(snapshot, by_name[snapshot.source].read_bytes()) if args.baseline_in_file else None
        baseline_file = _baseline_read_once(args.baseline, snapshot, baselines_read)
        # first found: the baseline the file holds, the baseline file, the file's own planned dates
        baseline = in_file or baseline_file or (Baseline.planned(snapshot) if args.planned_baseline else None)
        results = run_standard(standard, AnalysisContext(snapshot, store, baseline=baseline))
        frame = results_frame(results)
        frame.insert(0, "file", file_name)
        frame.insert(1, "data_date", snapshot.data_date)
        frames.append(frame)
        if args.flagged:
            _write_flagged(results, Path(args.flagged), Path(snapshot.source).stem)
        print(
            f"\n{standard.name} · {file_name} · data date {_when(snapshot.data_date)}"
            f" · baseline {baseline.label if baseline else 'none'}"
        )
        columns = ["id", "check", "target", "actual", "found", "total", "status"]
        print(frame[columns].to_string(index=False, float_format="{:.2f}".format))
    every_result = pd.concat(frames)
    if args.out:
        _write_csv(every_result, args.out)
        print(f"\nwritten {args.out}")
    return _check_exit_code(every_result, args.expect, args.fail_on)


def _write_flagged(results, out_dir: Path, file_stem: str) -> None:
    """The items behind each count, one CSV per check that found some: to diff against P6's own lists."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for result in results:
        if not result.flagged.empty:
            _write_csv(result.flagged, out_dir / f"{file_stem}_{result.metric.id}.csv")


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


def _expect_differs(results, expect_csv: str) -> bool:
    """Compare found / total with the counts typed from a P6 Check Schedule summary.

    The CSV has columns id, found, total, and file when several files were checked (the
    file name without its folder). Prints every expected line as expected / got."""
    import pandas as pd

    from .analysis import compare_counts

    try:
        expected = pd.read_csv(expect_csv, dtype={"id": str, "file": str}).rename(columns=str.strip)
    except ValueError as exc:  # pandas.errors.ParserError is a ValueError
        fail(f"{expect_csv}: not a readable CSV: {exc}")
    missing = {"id", "found", "total"} - set(expected.columns)
    if missing:
        fail(f"{expect_csv}: columns {', '.join(sorted(missing))} missing")
    keys = ["file", "id"] if "file" in expected.columns else ["id"]
    if "file" not in expected.columns and results["file"].nunique() > 1:
        fail(f"{expect_csv}: add a 'file' column, {results['file'].nunique()} files were checked")
    try:
        merged = compare_counts(results, expected, keys)
    except (ValueError, TypeError) as exc:  # pyarrow.lib.ArrowInvalid is a ValueError
        fail(f"{expect_csv}: found and total must be whole numbers: {exc}")
    print(f"\nExpected (from {expect_csv}) vs xerscope:")
    print(merged.to_string(index=False))
    bad = int((~merged["match"]).sum())
    print(f"\n{bad} difference(s)" if bad else "\nall counts match", file=sys.stderr if bad else sys.stdout)
    return bad > 0


def _args_standards(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--rules", action="store_true", help="list rules and their parameters")
    parser.add_argument(
        "--template",
        nargs="?",
        const="-",
        metavar="FILE",
        help="write a standard template to FILE (UTF-8), or print it",
    )


def _cmd_standards(args: argparse.Namespace) -> int:
    from .analysis import RULES, builtin_standards, template_text

    if args.template:
        if args.template == "-":
            print(template_text(), end="")
        else:
            Path(args.template).write_text(template_text(), encoding="utf-8")
            print(f"written {args.template}")
        return 0
    if args.rules:
        for rule in RULES.values():
            params = ", ".join(f"{name}={value!r}" for name, value in rule.params.items())
            print(f"{rule.name}  [{rule.unit}{', needs baseline' if rule.needs_baseline else ''}]\n  ({params})")
            print("  " + rule.doc.replace("\n", "\n  ") + "\n")
        return 0
    for standard in builtin_standards().values():
        print(f"{standard.id:6} {standard.name} ({len(standard.metrics)} metrics)")
        for metric in standard.metrics:
            print(f"   {metric.id:8} {metric.name:42} {metric.threshold_label:10} rule={metric.rule}")
    print("\nYour own: xerscope standards --template my.toml, then --standard my.toml")
    return 0


def _args_recalc(parser: argparse.ArgumentParser) -> None:
    _add_paths(parser)
    _add_project(parser)
    _add_out(parser, "write the recalculated dates and float to this CSV")
    parser.add_argument("--report", action="store_true", help="group the differences by activity shape")
    parser.add_argument("--show", type=int, default=20, help="differences to print")


def _cmd_recalc(args: argparse.Namespace) -> int:
    from .analysis.cpm import compare_assignments, compare_with_stored, schedule
    from .xer import load_snapshot

    paths = _expand(args.paths)
    for path in paths:
        snapshot = load_snapshot(path, args.project)
        recalculated = schedule(snapshot)
        comparison = compare_with_stored(snapshot, recalculated)
        stored = comparison[comparison["stored"].notna()]
        print(
            f"\n{path.name} · {len(snapshot.activities)} activities"
            f" · data date {_when(snapshot.data_date, DATETIME_FMT)}"
            f" · recalculated finish {_when(recalculated.finish, DATETIME_FMT)}"
        )
        if stored.empty:
            print("  no stored dates to compare (never scheduled in P6?)")
        else:
            _print_stored_dates(snapshot, comparison, stored, args.show, args.report)
        _print_stored_assignment_dates(compare_assignments(snapshot, recalculated), args.show)
        for warning in recalculated.warnings + [warning for warning in snapshot.warnings if "leveling" in warning]:
            print(f"  warning: {warning}")
        if args.out:
            out = recalculated.frame.join(snapshot.activities.set_index("task_code")[["task_name"]])
            one_file = len(paths) == 1  # several files, given or found in a folder: one CSV each, named after its file
            dest = Path(args.out) if one_file else Path(args.out).with_name(f"{path.stem}_{Path(args.out).name}")
            _write_csv(out, dest, index=True)
            print(f"  written {dest}")
    return 0


def _print_stored_dates(snapshot, comparison, stored, show: int, by_shape: bool) -> None:
    """How many stored dates of each field the recalculation reproduces, then the first that differ."""
    identical = stored.groupby("field")["agree"].agg(["sum", "count"])
    for field, row in identical.iterrows():
        print(f"  {field:20} {int(row['sum']):>7} / {int(row['count']):<7} identical")
    wrong = stored[~stored["agree"]]
    if wrong.empty:
        return
    print(wrong.head(show).to_string(index=False))
    if by_shape:
        from .verify.shapes import difference_report

        report = difference_report(snapshot, comparison)
        report["share"] = report["share"].map("{:.0%}".format)
        print("\n  differences by activity shape (status · type · constraint · links · option):")
        print(report.to_string(index=False))


def _print_stored_assignment_dates(comparison, show: int) -> None:
    """The same count for the remaining dates of the assignments; nothing when the file stores none."""
    stored = comparison[comparison["stored"].notna()]
    if stored.empty:
        return
    print(
        f"  assignments ({stored['taskrsrc_id'].nunique()}): "
        f"{int(stored['agree'].sum())} / {len(stored)} stored dates identical"
    )
    wrong = stored[~stored["agree"]]
    if len(wrong):
        print(wrong.head(show).to_string(index=False))


def _args_changelog(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("old")
    parser.add_argument("new")
    _add_project(parser)
    _add_out(parser, "write the full changelog to this CSV")


def _cmd_changelog(args: argparse.Namespace) -> int:
    from .analysis.changelog import changelog, summary
    from .xer import load_snapshot

    old, new = load_snapshot(args.old, args.project), load_snapshot(args.new, args.project)
    log = changelog(old, new)
    print(summary(log).to_string(index=False))
    if args.out:
        _write_csv(log, args.out)
        print(f"\nwritten {args.out} ({len(log)} changes)")
    return 0


def _args_export(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("folder")
    parser.add_argument("--out", default="export")
    parser.add_argument("--format", choices=["parquet", "csv"], default="parquet")
    _add_project(parser)


def _cmd_export(args: argparse.Namespace) -> int:
    from .export import write_tables
    from .store import SnapshotStore

    store = SnapshotStore.from_folder(args.folder, project_code=args.project)
    for written_path in write_tables(store, args.out, args.format):
        print(written_path)
    return 0


def _args_report(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "folder", help="the folder of the updates; a weekly report reads the latest against the one before"
    )
    parser.add_argument(
        "--layout",
        default="weekly",
        help="weekly, management, delay, monthly, monthly_short, monthly_delay, or a .toml saved from the Report page",
    )
    parser.add_argument("--month", metavar="YYYY-MM", help="the month of a monthly layout (default: the last one)")
    parser.add_argument("--code", metavar="NAME", help="the task code the slip is read by, e.g. Discipline")
    parser.add_argument("--baseline", help="baseline .xer (or P6 XML) for the SPI and the checks that read one")
    _add_project(parser)
    parser.add_argument("--out", default="report.html", help="the HTML file to write (default report.html)")


def _report_month(store, wanted: str | None):
    """Return the month asked for, the last one by default; stop when the folder cannot give it."""
    from .report.month import months

    spans = {str(span.month): span for span in months(store)}
    if not spans:
        fail("a monthly report needs two updates of a month, or one and the update before it")
    if wanted and wanted not in spans:
        fail(f"no report can be made of {wanted!r}; the folder gives: {', '.join(spans)}")
    return spans[wanted or list(spans)[-1]]


def _say_left_out(count: int) -> None:
    """Say on stderr how many of the draft's reasons no change bears any more."""
    if count:
        noun = "reason" if count == 1 else "reasons"
        print(f"{count} {noun} not printed: written for an earlier version of a file", file=sys.stderr)


def _cmd_report(args: argparse.Namespace) -> int:
    from .analysis import Baseline
    from .report.figures import check_results, gather
    from .report.html import render
    from .report.layout import LAYOUT_NAMES, builtin_layout, loads_layout
    from .report.month import gather_month, reasons_unplaced
    from .store import SnapshotStore

    path = Path(args.layout)
    layout = builtin_layout(args.layout) if args.layout in LAYOUT_NAMES else loads_layout(path.read_bytes(), path.name)
    store = SnapshotStore.from_folder(args.folder, project_code=args.project)
    if len(store) < 2:
        fail("a report compares two updates: the folder holds one")
    if args.month and layout.period != "month":
        fail("--month needs a monthly layout: --layout monthly, for instance")
    span = _report_month(store, args.month) if layout.period == "month" else None
    old, new = (store[-2], store[-1]) if span is None else (store[span.start], store[span.end])
    held = sorted(set(old.code_values["code_type"]))
    if args.code and args.code not in held:
        fail(f"no task code {args.code!r} in the earlier update; it holds: {', '.join(held) or 'none'}")
    baseline = Baseline.from_snapshot(_baseline_snapshot(args.baseline, new)) if args.baseline else None

    def baseline_for(_update: Snapshot) -> Baseline | None:
        return baseline  # the one of the latest update printed, for every update

    if span is None:
        page = render(layout, gather(store, check_results(store, baseline), baseline_for, args.code))
    else:
        results = check_results(store, baseline, span.start, span.end)
        figures = gather_month(store, results, baseline_for, args.code, span)
        page = render(layout, figures)
        _say_left_out(len(reasons_unplaced(figures, layout.reasons)))
    Path(args.out).write_text(page, encoding="utf-8")
    print(f"written {args.out}")
    return 0


def _args_pv_compare(parser: argparse.ArgumentParser) -> None:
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
    parser.add_argument("--tolerance", type=float, default=None, metavar="H", help="gap under which an activity agrees")
    parser.add_argument("--p6-total", type=float, default=None, metavar="H", help="PV labor units total shown by P6")
    _add_project(parser)
    _add_out(parser, "write the five tables to this folder (default pv_compare)")


def _p6_export_columns(p6_csv: str, raw, named: list[str]) -> dict:
    """The column of the P6 export holding each field, those ``--column FIELD=HEADER`` names first.

    Stops when a named field is unknown or a required one has no column."""
    from .app import diagnostic

    chosen = {}
    for item in named:
        field, _, header = item.partition("=")
        if field not in diagnostic.P6_EXPORT_FIELDS or not header:
            fail(f"--column {item!r}: expected FIELD=HEADER with FIELD among {' '.join(diagnostic.P6_EXPORT_FIELDS)}")
        chosen[field] = header
    columns = diagnostic.p6_export_columns(raw, chosen)
    missing = [
        field for field, (_, required) in diagnostic.P6_EXPORT_FIELDS.items() if required and columns[field] is None
    ]
    if missing:
        fail(
            f"{p6_csv}: column(s) not found for {', '.join(missing)}; headers read: {', '.join(raw.columns)}. "
            "Name them with --column FIELD=HEADER."
        )
    return columns


def _cmd_pv_compare(args: argparse.Namespace) -> int:
    """Block 10 of the diagnostic from the disk: PV and EV labour units of the update against a P6
    Activities export, nothing kept. Four tables without code or name, and the activities in gap."""
    from .analysis import Baseline
    from .app import diagnostic
    from .xer import load_snapshot

    snapshot = load_snapshot(args.path, args.project)
    if args.baseline:
        baseline = Baseline.from_snapshot(_baseline_snapshot(args.baseline, snapshot))
    elif args.planned_baseline:
        baseline = Baseline.planned(snapshot)
    else:
        fail("pv-compare: give --baseline BL.xer or --planned-baseline")
    if snapshot.data_date is None:
        fail(f"{args.path}: no data date")
    try:
        raw = diagnostic.read_p6_export(args.p6, Path(args.p6).read_bytes())
    except ValueError as exc:
        fail(f"{args.p6}: {exc}")
    columns = _p6_export_columns(args.p6, raw, args.column)
    tolerance = diagnostic.PV_P6_TOLERANCE_HR if args.tolerance is None else args.tolerance
    comparison, notes = diagnostic.compare_p6_export(snapshot, baseline, raw, columns, tolerance, args.p6_total)
    out = Path(args.out or "pv_compare")
    out.mkdir(parents=True, exist_ok=True)
    frames = {**diagnostic.pv_p6_frames(comparison), "10_pv_p6_activities_in_gap": comparison.activities}
    for name, frame in frames.items():
        _write_csv(frame, out / f"{name}.csv")
    set_aside = ", ".join(f"{count} {what.replace('_', ' ')}" for what, count in notes.items() if count)
    print(f"{args.path} at {_when(snapshot.data_date)} against {args.p6} (tolerance {tolerance:g} h)")
    if set_aside:
        print(f"set aside: {set_aside}")
    print(comparison.totals.to_string(index=False))
    print(f"\n{len(comparison.activities)} activities in gap; tables written to {out}/")
    return 0


def _args_crosscheck(parser: argparse.ArgumentParser) -> None:
    _add_paths(parser)
    _add_out(parser, "write every comparison to this CSV")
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
    parser.add_argument("--show", type=int, default=20, help="differences to print")


def _cmd_crosscheck(args: argparse.Namespace) -> int:
    if args.p6:
        return _cmd_crosscheck_p6(args)
    if args.cpm:
        return _cmd_crosscheck_cpm(args)
    from .crosscheck import compare_paths

    checks = compare_paths(_expand(args.paths))
    if args.out:
        _write_csv(checks, args.out)
    summary = checks.groupby("file")["agree"].agg(agree="sum", checks="count")
    print(summary.to_string())
    wrong = checks[~checks["agree"]]
    print(f"\n{len(wrong)} disagreement(s) out of {len(checks)} checks")
    if len(wrong):
        print(wrong.groupby("field").size().to_string())
        print(wrong.head(30).to_string(index=False))
    return 1 if len(wrong) else 0


def _cmd_crosscheck_p6(args: argparse.Namespace) -> int:
    """The CPM against P6 23.12's own results on the held-out corpus (set folders as paths)."""
    import pandas as pd

    from .crosscheck import p6_heldout_score

    frames = [p6_heldout_score(Path(folder).expanduser()) for folder in args.paths]
    scores = pd.concat(frames, ignore_index=True)
    errors = scores[scores["field"] == "error"]
    scores = scores[scores["field"] != "error"]
    for name, group in scores.groupby("set"):
        by_field = group.groupby("field")["agree"].mean().mul(100).round(1)
        dependent = group[group["resource_dependent"]]
        print(
            f"{name}: {group['agree'].mean():.1%} of {len(group)} values identical to P6"
            + (
                f" ({dependent['agree'].mean():.1%} on {dependent['task_code'].nunique()} resource-dependent"
                " activities)"
                if len(dependent)
                else ""
            )
        )
        print("   " + "  ".join(f"{field} {agreement}%" for field, agreement in by_field.items()))
    for error in errors.itertuples():
        print(f"  {error.set} {error.case}: cannot schedule: {error.xerscope}")
    if args.out:
        _write_csv(scores, args.out)
    wrong = scores[~scores["agree"]]
    if len(wrong) and args.show:
        print(
            wrong[["set", "case", "task_code", "status", "field", "p6", "xerscope"]]
            .head(args.show)
            .to_string(index=False)
        )
    return 0 if wrong.empty else 1


def _cmd_crosscheck_cpm(args: argparse.Namespace) -> int:
    """xerscope's CPM against MPXJ's PrimaveraScheduler, and both against what P6 stored."""
    import pandas as pd

    from .crosscheck import mpxj_scheduler_source

    source = mpxj_scheduler_source()
    print(f"MPXJ scheduler: {source}")
    if "mpxj-cpm-" not in source:
        print(
            "warning: MPXJ's released scheduler predates its out-of-sequence fix (#972); build the pinned one "
            "(tests/reference/mpxj_cpm.py) and set XERSCOPE_MPXJ_CPM_JAR to its path",
            file=sys.stderr,
        )
    frames, unexplained = [], 0
    for path in _expand(args.paths):
        comparison, differences = _crosscheck_cpm_file(path, args.show)
        frames.append(comparison)
        unexplained += differences
    if args.out:
        _write_csv(pd.concat(frames), args.out)
    print(f"\n{unexplained} difference(s) no listed cause explains")
    return 1 if unexplained else 0


def _crosscheck_cpm_file(path: Path, show: int):
    """One file against MPXJ, printed: the share of identical values per field, what explains a
    difference, then the differences nothing explains. Returns the comparison and their number."""
    from .crosscheck import (
        P6_SETTLED,
        UNRESOLVED,
        cpm_crosscheck,
        excused_row,
        mpxj_inconsistent,
        mpxj_unsupported,
        settled_patterns,
        unresolved_patterns,
    )
    from .xer import load_snapshot

    snapshot = load_snapshot(path)
    comparison = cpm_crosscheck(path).assign(file=path.name)
    if comparison.empty:  # every activity is complete, a level of effort, or not placed by MPXJ
        print(f"\n{path.name} · nothing to compare: no open activity both engines place")
        return comparison, 0
    comparable = comparison[comparison["comparable"]]
    print(f"\n{path.name} · {comparable['task_code'].nunique()} open activities")
    agreement = comparable.groupby("field")[["xs_mpxj_work", "xs_p6", "mpxj_p6"]].mean().mul(100).round(2)
    agreement.columns = ["xerscope = MPXJ %", "xerscope = stored %", "MPXJ = stored %"]
    print(agreement.to_string())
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
    differing = comparable[~comparable["xs_mpxj_work"]]
    not_excused = [
        excused_row(snapshot, task_code, field) is None
        for task_code, field in zip(differing["task_code"], differing["field"], strict=True)
    ]
    differing = differing[not_excused]
    if differing.empty or unresolved or settled or contradicted or unsupported:  # a listed cause explains the file
        return comparison, 0
    print(differing[["task_code", "field", "p6", "xerscope", "mpxj"]].head(show).to_string(index=False))
    return comparison, len(differing)


def _args_sample(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--out", default="data/sample")
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument(
        "--units", type=int, default=1, help="process units of the project: 120 make over 3,000 activities"
    )


def _cmd_sample(args: argparse.Namespace) -> int:
    from .sample import generate

    for sample_path in generate(args.out, weeks=args.weeks, units=args.units):
        print(sample_path)
    return 0


def _args_ask_bench(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", help="an XER file or a folder of them (the latest update is read)")
    parser.add_argument("--cases", action="append", default=[], help="TOML of [[case]] sentences; repeatable")
    parser.add_argument(
        "--self",
        action="store_true",
        help="score the file's own lexicon: every WBS node, resource, status and float, said every way the "
        "grammar should read; prints the labels it cannot name (what a lexicon file should add)",
    )
    parser.add_argument(
        "--anonymize",
        action="store_true",
        help="score on the anonymised copy of the file: the output and the sentences carry "
        "the new codes only; a sentence still holding an original value is refused (real schedules)",
    )
    parser.add_argument(
        "--lexicon", default="", help="a folder of *.toml synonym groups to add (XERSCOPE_LEXICON/curated)"
    )
    parser.add_argument("--show", type=int, default=20, help="sentences missed to print per set")


def _anonymised_bench(path: Path, cases: list[dict]):
    """The anonymised file's snapshot and the cases rewritten for it: a WBS code, a resource, a
    code value or a name in a sentence or an expectation becomes its new code; a case that
    searches activity names is set aside (their words are rebuilt labels, not words); a
    sentence that still holds an original text value is refused. Returns (snapshot, cases,
    set aside, refused)."""
    from .analysis import query
    from .anonymize import Anonymizer
    from .xer import build_snapshot, parse_bytes, read_xer

    raw = read_xer(path)
    real = build_snapshot(raw)
    anonymous = Anonymizer.from_raws([raw])
    copy = parse_bytes(anonymous.xer(raw), source=anonymous.xer_name(raw, real.data_date))
    snapshot = build_snapshot(copy)
    names = []  # (original text, new code) longest first: what a sentence may say, and what it becomes
    for label in query.vocabulary(real).wbs.values():
        code, _, name = label.partition(" · ")
        names += [(code, anonymous.code("W", code)), (name, anonymous.code("W", code))]
    for short, name in query.vocabulary(real).resources.values():
        names += [(short, anonymous.code("R", short)), (name, anonymous.code("R", short))]
    names = [(text, new) for text, new in names if text and new]
    names.sort(key=lambda pair: -len(pair[0]))

    rewritten, refused = [], 0
    aside: dict[str, int] = {}  # reason a case is set aside -> how many
    for case in cases:
        outcome = _anonymised_case(case, names, anonymous)
        if isinstance(outcome, dict):
            rewritten.append(outcome)
        elif outcome == REFUSED:
            refused += 1  # counted, never printed: it holds an original value
        else:
            aside[outcome] = aside.get(outcome, 0) + 1
    return snapshot, rewritten, aside, refused


SEARCHES_NAMES = "searching activity names or code values"
NAMES_BY_SYNONYM = "naming a node or a resource by a synonym or a part of its name"
REFUSED = "refused"


def _anonymised_case(case: dict, names: list[tuple[str, str]], anonymous) -> dict | str:
    """One case rewritten for the anonymised file, or why it is not scored: ``SEARCHES_NAMES``,
    ``NAMES_BY_SYNONYM`` (set aside) or ``REFUSED`` (it still holds an original value)."""
    if case.get("search") or case.get("codes"):
        return SEARCHES_NAMES
    text = case["text"]
    for original, new in names:
        text = re.sub(rf"(?<![\w])(?:{re.escape(original)})(?![\w])", new, text, flags=re.IGNORECASE)
    if anonymous.leaks([text]):
        return REFUSED
    new_case = {**case, "text": text}
    if case.get("wbs"):
        new_case["wbs"] = anonymous.code("W", case["wbs"])
    if case.get("resources"):
        new_case["resources"] = [anonymous.code("R", name) for name in case["resources"]]
    wanted = [new_case.get("wbs") or "", *new_case.get("resources", [])]
    if any(code and code not in text for code in wanted):  # "mécanique", "achats": a synonym or a part of a name
        return NAMES_BY_SYNONYM
    return new_case


def _cmd_ask_bench(args: argparse.Namespace) -> int:
    """Share of sentences the Gantt Ask field turns into the right filters, per set and per field:
    the keyword grammar. The exit code is 0 whatever the
    ratios: tests/test_ask_bench.py holds the floors."""
    from .store import SnapshotStore

    files = _expand([args.path])
    real = SnapshotStore.from_paths(files).latest
    latest = next(file for file in files if file.name == real.source or str(file).endswith(real.source))
    if not args.cases and not args.self:
        raise SystemExit("xerscope ask-bench: give --cases FILE and/or --self")
    if args.self:
        _print_own_coverage(real, args.lexicon, args.show, names_shown=not args.anonymize)
    for cases_path in args.cases:
        _print_scores(cases_path, real, latest if args.anonymize else None, args.lexicon, args.show)
    return 0


def _bench_lexicon(folder: str):
    """The lexicon of ``folder`` (none when ""), its load errors printed."""
    from .analysis import query

    lexicon, errors = query.load_lexicon(*([folder] if folder else []))
    for error in errors:
        print(f"  lexicon error: {error}")
    return lexicon


def _print_own_coverage(real, lexicon_folder: str, show: int, names_shown: bool) -> None:
    """``--self``: how many labels of the file the grammar reaches, and the phrases that miss the others.

    ``names_shown`` False (``--anonymize``): the labels missed are counted by kind, and neither they nor
    the file is named.
    """
    from .analysis import query

    vocab = query.vocabulary(real, lexicon=_bench_lexicon(lexicon_folder))
    scored, missed = query.coverage(vocab)
    labels = scored["label"].nunique()
    print(f"\n{real.source if names_shown else 'the file'}: {len(scored)} phrases for {labels} labels of the file")
    print(f"  labels covered: {labels - len(missed)}/{labels} = {(labels - len(missed)) / labels:.0%}")
    if not names_shown:
        kinds = Counter(label.split(" ", 1)[0] for label in missed)
        print("  not reached: " + (", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items())) or "none"))
        return
    for label in missed:
        phrases = scored.loc[(scored["label"] == label) & ~scored["exact"], "text"].tolist()
        print(f"  not reached: {label}: {', '.join(repr(phrase) for phrase in phrases[:show])}")


def _print_scores(cases_path: str, real, file_to_anonymise: Path | None, lexicon_folder: str, show: int) -> None:
    """One set of sentences scored on the file, or on its anonymised copy: the share right per
    field and per confidence, then the first sentences missed."""
    from .analysis import query

    cases = query.load_cases(cases_path)
    snapshot = real
    if file_to_anonymise is not None:
        snapshot, cases, aside, refused = _anonymised_bench(file_to_anonymise, cases)
        print(f"\n{cases_path}: anonymised copy {snapshot.source}; {len(cases)} sentences scored")
        for reason, count in aside.items():
            print(f"  set aside: {count} {reason} (not expressible with the new codes)")
        if refused:
            print(f"  refused: {refused} still holding an original value after rewriting")
    else:
        print(f"\n{cases_path}: {len(cases)} sentences on {snapshot.source}")
    vocab = query.vocabulary(snapshot, lexicon=_bench_lexicon(lexicon_folder))
    scored = query.score(cases, vocab)
    shares = "  ".join(f"{field} {share:.0%}" for field, share in query.ratios(scored).items())
    print(f"  keywords  {shares}")
    by_confidence = [
        f"{name}: {int(row['sentences'])} sentences, {row['exact']:.0%} right"
        for name, row in query.by_confidence(scored).iterrows()
        if row["sentences"]
    ]
    print("            " + "  ".join(by_confidence))
    missed = scored[~scored["exact"]]
    for _, row in missed.head(show).iterrows():
        wrong = ", ".join(field for field in query.FIELDS if not row[field])
        print(f"    missed: {row['text']!r} ({wrong}; confidence {row['confidence']:.2f})")


def _args_lexicon(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "folder",
        nargs="?",
        default="",
        help="a folder of *.toml groups to check (XERSCOPE_LEXICON/curated); or `build`, then a folder of XER files",
    )
    parser.add_argument("source", nargs="?", default="", help="with build: the folder of XER files to read")
    parser.add_argument("--word", default="", help="print the words read as this one")
    parser.add_argument(
        "--out",
        default="",
        help="with build: the lexicon folder (XERSCOPE_LEXICON): rewrites generated/, purges suggested/",
    )


def _cmd_lexicon(args: argparse.Namespace) -> int:
    """The trade words the Ask field reads as one: a folder's groups (XERSCOPE_LEXICON's curated/;
    none ships with the package); a bad file is named (exit 1). ``lexicon build FOLDER --out
    ROOT``: the init service of the lexicon folder (``_build_lexicon``); the output prints
    counts, never a word."""
    from .analysis import query

    if args.folder == "build":
        return _build_lexicon(args.source, args.out)
    lexicon, errors = query.load_lexicon(*([args.folder] if args.folder else []))
    for error in errors:
        print(f"error: {error}")
    if args.word:
        print(f"{query.fold(args.word)}: {', '.join(lexicon.get(query.fold(args.word), ())) or '(no group)'}")
    else:
        groups = {tuple(sorted({w, *others})) for w, others in lexicon.items()}
        for group in sorted(groups):
            print(", ".join(group))
        print(f"{len(groups)} group(s), {len(lexicon)} word(s)" + (f" in {args.folder}" if args.folder else ""))
    return 1 if errors else 0


# Per export read by `lexicon build`: a 40 MB export peaks at about 1 GB parsed (docs/deploy.md §7),
# so 64 MB stays under lexicon-init's default 2 GB memory cap.
LEXICON_MAX_BYTES = 64 * 2**20


def _lexicon_export(path: Path):
    """The snapshot of one export for `lexicon build`, or the fixed reason it is skipped:
    "too large", "unreadable", "incomplete" (no %E end line), "missing table TASK", "missing
    table PROJWBS", "no project" (none to select). Never an exception's message: it quotes the
    file or names it."""
    from .xer import build_snapshot, parse_bytes, read_header

    try:
        if path.stat().st_size > LEXICON_MAX_BYTES:
            return "too large"
        raw = parse_bytes(path.read_bytes(), source=path.name)
    except (OSError, ValueError):  # XerError and UnicodeDecodeError are ValueErrors
        return "unreadable"
    if not raw.ended:
        return "incomplete"
    for table in ("TASK", "PROJWBS"):
        if raw.table(table).empty:
            return f"missing table {table}"
    try:
        read_header(raw)
    except ValueError:
        return "no project"
    try:
        return build_snapshot(raw)
    except ValueError:
        return "unreadable"


def _lexicon_terms(path: Path, found) -> str | None:
    """Adds the terms of one export to ``found``, or returns why it is skipped
    (``_lexicon_export``). The snapshot is released on return: one export in memory at a time."""
    from .analysis.ask.generated import add_terms

    read = _lexicon_export(path)
    if isinstance(read, str):
        return read
    add_terms(found, read)
    return None


def _build_lexicon(source: str, out: str) -> int:
    """ROOT/generated/variants.toml: the variants of each source column of SOURCE's XER files,
    replaced whole (temporary file, rename, 0600); ROOT/generated/report.txt: the groups per
    column, those new since the last run and the pairs one letter apart, to review, never read
    by Ask, and the exports skipped (``_lexicon_export``) with their reason; ROOT/suggested/: the
    suggestions not copied into ROOT/curated/ after the retention purged. Only generated/ and
    suggested/ are written; a missing one is named (exit 1), never created (owned by root under
    Docker, the app could not write it). No export passes the check: generated/ is left as it
    is (exit 1). The output names no export: their names are often the project's."""
    from datetime import UTC, datetime

    from .analysis import query
    from .analysis.ask.generated import near_spellings_from, variants_from
    from .analysis.ask.lexicon import write_private

    if not source or not out:
        print("usage: xerscope lexicon build FOLDER --out LEXICON_FOLDER")
        return 2
    root, now = Path(out), datetime.now(UTC)
    generated = root / query.GENERATED
    for folder in (generated, root / query.SUGGESTED):
        if not folder.is_dir():
            print(f"error: create {folder} owned by the app account, see docs/deploy.md §10")
            return 1
    found, read, skipped = _terms_of_exports(source)
    if not read:
        print(f"error: no valid XER file in the source folder ({len(skipped)} skipped), generated/ left as it is")
        return 1
    groups, near = variants_from(found), near_spellings_from(found)
    new = _groups_not_in(groups, query.load_variants(generated))
    write_private(generated / "variants.toml", query.variants_toml(groups))
    write_private(generated / "report.txt", _lexicon_report(now, read, skipped, groups, new, near))
    for column, count in query.variant_counts(groups).items():
        print(f"{column}: {count} group(s), {len(new[column])} new")
    total = sum(len(column_groups) for column_groups in groups.values())
    added = sum(len(column_groups) for column_groups in new.values())
    print(f"{total} group(s) from {read} file(s) written, {added} new")
    if skipped:
        print(f"{len(skipped)} file(s) skipped, named in generated/report.txt")
    return _purge_suggestions(root, now)


def _groups_not_in(groups: dict, earlier_groups: dict) -> dict:
    """Per column, the groups the last run had not written."""
    earlier = {column: {tuple(group) for group in column_groups} for column, column_groups in earlier_groups.items()}
    return {
        column: [group for group in column_groups if tuple(group) not in earlier.get(column, set())]
        for column, column_groups in groups.items()
    }


def _terms_of_exports(source: str):
    """The terms of every export of ``source`` that passes the check, how many were read, and the
    others as "name: reason" lines for the report."""
    from .analysis.ask.generated import Terms

    found: Terms = {}
    read, skipped = 0, []
    for path in xer_files(source):
        reason = _lexicon_terms(path, found)
        if reason is None:
            read += 1
        else:
            skipped.append(f"{path.name}: {reason}")
    return found, read, skipped


def _lexicon_report(now, read: int, skipped: list[str], groups: dict, new: dict, near: dict) -> str:
    """The text of generated/report.txt: groups per column, those new since the last run, the
    pairs one letter apart to review, the exports skipped."""
    from .analysis import query

    lines = [f"xerscope lexicon build, {now:%Y-%m-%d %H:%M} UTC, {read} file(s) read, {len(skipped)} skipped"]
    lines += ["", "column: groups, new"]
    lines += [
        f"{column}: {count} group(s), {len(new[column])} new" for column, count in query.variant_counts(groups).items()
    ]
    lines += ["", "new since the last run:"]
    lines += [f"{column}: {', '.join(group)}" for column in sorted(new) for group in new[column]] or ["(none)"]
    lines += ["", "to review (one letter apart, not used):"]
    lines += [f"{column}: {first}, {second}" for column in sorted(near) for first, second in near[column]] or ["(none)"]
    if skipped:
        lines += ["", "skipped (not read):", *skipped]
    return "\n".join(lines) + "\n"


def _purge_suggestions(root: Path, now) -> int:
    """The suggestions past their retention and not copied into curated/ purged; 1 when their file is not TOML."""
    from .analysis import query
    from .analysis.ask import suggested

    curated, _ = query.load_lexicon(root / query.CURATED)
    try:
        kept, purged = suggested.purge(root / query.SUGGESTED, curated, now)
    except ValueError:  # tomllib.TOMLDecodeError: the file was edited by hand
        print(f"suggestions: {suggested.FILE} is not TOML, left as it is")
        return 1
    print(f"suggestions: {kept} kept, {purged} purged")
    return 0


def _args_dalux(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", nargs="?", help="the XLSX file exported from a Dalux list")
    parser.add_argument("--columns", metavar="TOML", help="your column file (default: the built-in titles)")
    parser.add_argument("--template", metavar="FILE", help="write the column file to edit to FILE (UTF-8)")
    parser.add_argument(
        "--xer", metavar="UPDATE", help="set the items against this XER file, or the latest one of a folder"
    )
    limit = DEFAULT_SETTINGS.site_item_max_open_days
    parser.add_argument("--max-open-days", type=int, default=limit, help=f"for the alert DX-02 (default {limit})")
    _add_project(parser)
    _add_out(parser, "with --xer, write each item and task, with the alert, to this CSV (no subject, no description)")


def _cmd_dalux(args: argparse.Namespace) -> int:
    from .dalux import load_columns, read_dalux_export, template_text

    if args.template:
        Path(args.template).write_text(template_text(), encoding="utf-8")
        print(f"written {args.template}")
        return 0
    if not args.file:
        fail("dalux: give the XLSX file to read, or --template FILE")
    if args.out and not args.xer:
        fail("dalux: --out writes the links to an update, give it with --xer")
    columns = load_columns(args.columns)
    export = read_dalux_export(args.file, columns)
    _print_dalux_counts(export)
    if args.xer:
        _print_dalux_alerts(export, columns.links, args)
    return 0


def _latest_update(path: str, project: str | None) -> tuple[Snapshot, int]:
    """Return the update of latest status date among the files of ``path`` (a file or a folder), and their number."""
    from .analysis.site_alerts import latest_update
    from .store import SnapshotStore

    store = SnapshotStore.from_paths(_expand([path]), project)
    latest = latest_update(store)
    projects = sorted({str(snapshot.project_code) for snapshot in store})
    if len(projects) > 1:
        print(f"warning: several project codes in {path}: {projects}", file=sys.stderr)
    return latest, len(store)


def _print_dalux_alerts(export, names, args: argparse.Namespace) -> None:
    """Print the links and alerts of the items against the latest update; write them all to ``--out``."""
    from .analysis.site_alerts import FINISHED_STILL_OPEN, OPEN_ON_PATH, by_activity, site_alerts
    from .analysis.site_links import LINKED, NOT_LINKED, TO_CONFIRM

    snapshot, file_count = _latest_update(args.xer, args.project)
    found = site_alerts(snapshot, export.items, names, args.max_open_days, export.export_date)
    rows = found.rows
    links, alerts = rows["link"].value_counts(), rows["alert"].value_counts()
    print(f"\n{snapshot.source}  data date {_when(snapshot.data_date)}  (latest of {file_count})")
    print(", ".join(f"{links.get(link, 0)} {link}" for link in (LINKED, TO_CONFIRM, NOT_LINKED)))
    for name in found.names_not_linked.head(DALUX_LISTED).itertuples(index=False):
        print(f"  {name.items:6} {name.reason}: room {name.room or '(empty)'}, lot {name.lot or '(empty)'}")
    print(f"\n{alerts.get(FINISHED_STILL_OPEN, 0)} {FINISHED_STILL_OPEN}: open item, finished activity")
    print(
        f"{alerts.get(OPEN_ON_PATH, 0)} {OPEN_ON_PATH}: item open for more than {args.max_open_days} days, "
        f"longest path: {found.path_source}"
    )
    for row in rows[rows["alert"] != ""].head(DALUX_LISTED).itertuples(index=False):
        print(f"  {row.alert} row {row.row} room {row.room}: {', '.join(row.activities)}: {row.note}")
    for note, count in found.not_judged["note"].value_counts().items():
        print(f"  {count:6} not judged: {note}")
    for warning in found.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.out:
        _write_csv(by_activity(rows, snapshot), args.out)
        print(f"\nwritten {args.out} ({len(rows)} items)")


def _print_dalux_counts(export) -> None:
    """Print counts, statuses and lots only: a subject or a description can name people."""
    is_open = export.items["is_open"]
    opened, closed, unknown = int(is_open.sum()), int((~is_open).sum()), int(is_open.isna().sum())
    print(f"{export.source}  export date {_when(export.export_date)}")
    print(f"{len(is_open)} items: {opened} open, {closed} closed, {unknown} of unknown status")
    print(f"without a room: {int((export.items['room'] == '').sum())}")
    for column in ("status", "lot"):
        print(f"\n{column}")
        for value, count in export.items[column].value_counts().items():
            print(f"  {count:6} {value or '(empty)'}")
    for warning in export.warnings:
        print(f"warning: {warning}", file=sys.stderr)


# name: (help, adds its arguments, runs); the order is the order of `xerscope --help`
COMMANDS = {
    "app": ("launch the web app", _args_app, _cmd_app),
    "info": ("summarise one or more XER files / folders", _args_info, _cmd_info),
    "check": ("run a standard (P6, DCMA or a .toml) on XER files", _args_check, _cmd_check),
    "standards": ("list standards and rules, or print the template", _args_standards, _cmd_standards),
    "recalc": ("reschedule like P6 and compare with the dates stored in the file", _args_recalc, _cmd_recalc),
    "changelog": ("what changed between two XER files", _args_changelog, _cmd_changelog),
    "export": ("write BI tables (Power BI star schema)", _args_export, _cmd_export),
    "report": ("write the report of the latest update (HTML, prints to PDF)", _args_report, _cmd_report),
    "crosscheck": ("compare xerscope with MPXJ on XER files (needs Java)", _args_crosscheck, _cmd_crosscheck),
    "pv-compare": ("PV and EV labour units against a P6 Activities export (CSV)", _args_pv_compare, _cmd_pv_compare),
    "dalux": ("read a Dalux list export (XLSX) and count its items", _args_dalux, _cmd_dalux),
    "sample": ("generate demo weekly XER files", _args_sample, _cmd_sample),
    "ask-bench": (
        "score the Gantt Ask field's parsers on sentences with known filters",
        _args_ask_bench,
        _cmd_ask_bench,
    ),
    "lexicon": (
        "list or check the trade words the Ask field reads as one; `build` writes the files' own variants",
        _args_lexicon,
        _cmd_lexicon,
    ),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="xerscope", description="Weekly P6 XER analysis")
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    for name, (help_text, add_arguments, run) in COMMANDS.items():
        command_parser = subparsers.add_parser(name, help=help_text)
        add_arguments(command_parser)
        command_parser.set_defaults(fn=run)
    args = parser.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError) as exc:
        # an unusable input is a message, not a traceback: XerError and DuplicateDataDate, an invalid
        # standard, pandas.errors.ParserError and pyarrow.lib.ArrowInvalid are ValueError subclasses
        fail(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
