"""Command line of ``xerscope``.

``xerscope {app,info,check,standards,recalc,changelog,export,report,crosscheck,pv-compare,dalux,sample,lexicon}``.
"""

from __future__ import annotations

import argparse
import ipaddress
import math
import os
import subprocess
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

from xerscope.config import DATE_FMT, DATETIME_FMT, DEFAULT_SETTINGS
from xerscope.xer import Snapshot, xer_files

if TYPE_CHECKING:
    from xerscope.analysis import Baseline

APP_PATH = Path(__file__).parent / "app" / "streamlit_app.py"
REMOTE_APP_PATH = APP_PATH.with_name("remote_server.py")
# --fail-on: the statuses that make `check` exit 1 (a CI job or script stops on a schedule that misses the standard)
FAIL_ON = {"none": set(), "fail": {"fail", "error"}, "error": {"error"}}

# Exit codes: 0 done, 1 a finding (--fail-on, --expect), 2 the input could not be used. A script
# can then tell a schedule that misses the standard from a file that could not be read.
INPUT_ERROR = 2
DALUX_LISTED = 20  # how many room and lot pairs `dalux --xer` lists as not linked


# What a terminal obeys rather than shows (C0, DEL, C1), the line feed and the tab left aside: written as \xNN, so
# that a name of a file cannot erase or repaint what was printed (CWE-150).
SHOWN_CONTROLS = {code: f"\\x{code:02x}" for code in [*range(32), *range(127, 160)] if chr(code) not in "\n\t"}


class _TerminalStream:
    """Stdout or stderr as the command line writes them: control characters visible, and a reader that closes the
    pipe (``| head``) ends the printing only, so the files are written and the exit code is the command's own."""

    def __init__(self, stream) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        self._send(self._stream.write, text.translate(SHOWN_CONTROLS))
        return len(text)

    def flush(self) -> None:
        self._send(self._stream.flush)

    def _send(self, operation, *values) -> None:
        try:
            operation(*values)
        except BrokenPipeError:  # as the Python documentation of signal does: what follows goes nowhere
            with open(os.devnull, "wb") as nowhere:
                os.dup2(nowhere.fileno(), self._stream.fileno())

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


def _shown(stream) -> _TerminalStream | None:
    """A stream the caller closed stays None: ``print`` to it writes nothing."""
    return None if stream is None else _TerminalStream(stream)


def _flush_streams() -> None:
    """Flush stdout and stderr, where the caller left them open."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.flush()


def fail(message: str) -> NoReturn:
    """Stop on input that cannot be used: one line on stderr, exit code 2, no traceback."""
    print(f"xerscope: {message}", file=sys.stderr)
    raise SystemExit(INPUT_ERROR)


def _print_load_warnings(warnings: list[str]) -> None:
    """Say on stderr what was repaired or left out when the files were read (ADR-0002)."""
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)


def _is_leveling(message: str) -> bool:
    """Say whether a load warning is the one on leveled dates (``xer.model``), which ``recalc`` prints with its own."""
    return "(resource leveling?)" in message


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


def _need_distinct_outputs(files: list[Path], option: str) -> None:
    """Stop when two files would write one output of ``option``.

    Outputs are named after the file without its extension, and compared without letter case, as Windows
    compares file names.
    """
    named: dict[str, Path] = {}
    for path in files:
        other = named.setdefault(path.stem.casefold(), path)
        if other != path:
            fail(f"{option} needs distinct file names: {other} and {path}")


def _need_folder(path: str) -> None:
    """Stop when a file is given where the folder of the updates is expected."""
    if Path(path).expanduser().is_file():
        fail(f"{path}: is a file, give the folder of the updates")


def _whole_number(least: int, most: int | None = None):
    """Return the argparse type of a whole number from ``least``, up to ``most`` when it is given."""
    expected = f"a whole number of {least} or more" if most is None else f"a whole number from {least} to {most}"

    def whole_number(text: str) -> int:
        try:
            number = int(text)
        except ValueError:
            number = least - 1
        if number < least or (most is not None and number > most):
            raise argparse.ArgumentTypeError(f"{text!r} is not {expected}")
        return number

    return whole_number


def _add_paths(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("paths", nargs="+")


def _add_project(parser: argparse.ArgumentParser, help_text: str | None = None) -> None:
    parser.add_argument("--project", help=help_text)


def _add_out(parser: argparse.ArgumentParser, help_text: str) -> None:
    parser.add_argument("--out", help=help_text)


def _write_csv(frame, path, *, index: bool = False) -> None:
    from .export import csv_bytes, write_output

    write_output(path, csv_bytes(frame, index=index))


def _cmd_app(args: argparse.Namespace) -> int:
    env = dict(os.environ)
    for flag, var in (
        ("data", "XERSCOPE_DATA"),
        ("baseline", "XERSCOPE_BASELINE"),
        ("standards", "XERSCOPE_STANDARDS"),
    ):
        if getattr(args, flag):
            env[var] = str(Path(getattr(args, flag)).expanduser().resolve())
    # The start of the app for the sign-in (app/access/sign_in.py), taken here because Streamlit imports
    # that module only at the first page run, after the first reader signed in.
    env["XERSCOPE_STARTED"] = str(int(time.time()))
    # Without this list Streamlit accepts a WebSocket under any host name, so a web page whose name is made to
    # resolve to 127.0.0.1 (DNS rebinding) could drive the app. Streamlit splits the variable on spaces.
    names_of_this_computer = ("localhost", "127.0.0.1", "::1")
    if args.host in names_of_this_computer:
        env.setdefault("STREAMLIT_SERVER_ALLOWED_HOSTS", " ".join(names_of_this_computer))
    _lock_off_this_computer(env, args.host)
    # with a sign-in, the same app behind a check of every HTTP request (app/remote_server.py)
    script = REMOTE_APP_PATH if env.get("XERSCOPE_SIGN_IN", "").strip() else APP_PATH
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(script),
        "--server.address",
        args.host,
        "--server.port",
        str(args.port),
        "--browser.gatherUsageStats",
        "false",
    ]
    # Streamlit reads .streamlit/config.toml from the working directory: run from the app
    # folder so the packaged theme and server settings apply wherever xerscope is started.
    return _serve(cmd, env=env, cwd=APP_PATH.parent)


def _is_loopback(host: str) -> bool:
    """Say whether only this computer can reach ``host``; a name other than localhost may be any interface."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _lock_off_this_computer(env: dict[str, str], host: str) -> None:
    """Start the app locked (``app.base.session.data_locked``) when others can reach it, unless the variable is set
    (docs/engineering-standards.md, ADP-15)."""
    if env.get("XERSCOPE_DATA_LOCKED", "").strip() or _is_loopback(host):  # empty says nothing: locked
        return
    env["XERSCOPE_DATA_LOCKED"] = "true"
    print(
        f"xerscope: {host} may be reached from other computers: no folder field, no upload, no Debug page. "
        "Set XERSCOPE_DATA_LOCKED=false to keep them.",
        file=sys.stderr,
    )


def _serve(command: list[str], env: dict[str, str], cwd: Path) -> int:
    """Run the server ``command`` and return its exit code.

    On POSIX it takes the place of this process, so a signal sent to ``xerscope app`` (kill, ``docker stop``,
    where it is process 1) reaches Streamlit, which stops. On Windows it runs as a child: exec returns at once there.
    """
    if os.name == "posix":
        _flush_streams()
        os.chdir(cwd)
        os.execve(command[0], command, env)
    return subprocess.call(command, env=env, cwd=cwd)


def _args_app(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", help="folder of weekly .xer files listed at start (tick them in Files to read)")
    parser.add_argument("--baseline", help="baseline .xer, or a P6 XML export holding the baseline")
    parser.add_argument("--standards", help="folder of your own standard .toml files")
    parser.add_argument("--port", type=_whole_number(1, 65535), default=8501)
    parser.add_argument(
        "--host",
        default="localhost",
        help="interface to listen on; default localhost. 0.0.0.0 exposes your schedules to the network; with another "
        "interface than this computer's own, the app starts without folder field nor upload (XERSCOPE_DATA_LOCKED)",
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
    _print_load_warnings(store.warnings)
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
    if is_pmxml(data):
        index = index_pmxml(data, name)
        pointer = update.file_baseline.proj_id
        project_id = pointer if pointer in index.baseline_spans else None
        baseline = load_snapshot(data, name=name, project_id=project_id, pmxml_index=index)
    else:
        baseline = load_snapshot(data, name=name)
    _print_load_warnings(baseline.warnings)
    return baseline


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
    parser.add_argument("--standard", default="P6", help="P6, DCMA, DECM, INTEGRITY or the path to your .toml")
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


def _cmd_check(args: argparse.Namespace) -> int:
    import pandas as pd

    from .analysis import AnalysisContext, Baseline, results_frame, run_standard
    from .analysis.schedule.baseline import baseline_in_file
    from .store import SnapshotStore

    standard = _standard(args.standard)
    baselines_read: dict[str, Baseline] = {}  # by the id the update names
    files = _expand(args.paths)
    by_name = {path.name: path for path in files}  # Snapshot.source is the file name
    if args.baseline_in_file and len(by_name) < len(files):
        fail("--baseline-in-file needs distinct file names")
    if args.flagged:
        _need_distinct_outputs(files, "--flagged")
    # one series, so checks against the previous update (DECM 06A504, 06A506c) can run
    store = SnapshotStore.from_paths(files, args.project)
    _print_load_warnings(store.warnings)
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
        # ``actual`` as the pages write it, so that it never contradicts the status beside it
        columns = ["id", "check", "target", "actual", "found", "total", "status"]
        shown = frame.assign(actual=frame["result"])
        print(shown[columns].to_string(index=False, float_format="{:.2f}".format))
    every_result = pd.concat(frames)
    if args.out:
        _write_csv(every_result, args.out)
        print(f"\nwritten {args.out}")
    return _check_exit_code(every_result, args.expect, args.fail_on)


def _write_flagged(results, out_dir: Path, file_stem: str) -> None:
    """The items to correct, one CSV per check that lists some: those found, or, for a minimum target, those
    that miss it. To diff against P6's own lists.

    A check of this run that lists nothing removes the file of its name, which an earlier run left.
    """
    from .export import make_owner_only_folder

    make_owner_only_folder(out_dir)
    for result in results:
        listed = out_dir / f"{file_stem}_{result.metric.id}.csv"
        if result.flagged.empty:
            listed.unlink(missing_ok=True)
        else:
            _write_csv(result.flagged, listed)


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


def _expected_counts(expect_csv: str, run_ids):
    """Return the counts typed in ``expect_csv`` (comma, semicolon or tab), its ids as the run writes them.

    Stops when the file cannot be read, lacks a column, holds a count that is not a whole number, or no count."""
    import csv

    import pandas as pd

    from .analysis.quality.checks import checked_counts

    try:
        typed = pd.read_csv(expect_csv, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    except (ValueError, csv.Error) as exc:  # pandas.errors.ParserError is a ValueError
        fail(f"{expect_csv}: not a readable CSV: {exc}")
    typed = typed.rename(columns=str.strip)
    missing = {"id", "found", "total"} - set(typed.columns)
    if missing:
        fail(f"{expect_csv}: columns {', '.join(sorted(missing))} missing")
    try:
        counts = checked_counts(typed)
    except ValueError as exc:
        fail(f"{expect_csv}: found and total must be whole numbers: {exc}")
    if counts[["found", "total"]].isna().all(axis=None):
        fail(f"{expect_csv}: no count to compare")
    # an id typed in another case; one that no check of the run bears stays as typed
    by_upper = {run_id.upper(): run_id for run_id in run_ids}
    counts["id"] = [
        typed_id if typed_id in run_ids else by_upper.get(typed_id.upper(), typed_id) for typed_id in counts["id"]
    ]
    if "file" in typed.columns:
        counts["file"] = typed["file"].str.strip()
    return counts


def _expect_differs(results, expect_csv: str) -> bool:
    """Compare found / total with the counts typed from a P6 Check Schedule summary.

    The CSV has columns id, found, total, and file when several files were checked (the
    file name without its folder). Prints every expected line as expected / got."""
    from .analysis import compare_counts

    run_ids = set(results["id"])
    expected = _expected_counts(expect_csv, run_ids)
    keys = ["file", "id"] if "file" in expected.columns else ["id"]
    if "file" not in expected.columns and results["file"].nunique() > 1:
        fail(f"{expect_csv}: add a 'file' column, {results['file'].nunique()} files were checked")
    merged = compare_counts(results, expected, keys)
    print(f"\nExpected (from {expect_csv}) vs xerscope:")
    print(merged.to_string(index=False))
    unknown = sorted(set(merged["id"]) - run_ids)
    if unknown:
        named = ", ".join(typed_id or "a line without id" for typed_id in unknown)
        print(f"not a check of this run: {named}", file=sys.stderr)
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
    parser.add_argument("--show", type=_whole_number(0), default=20, help="differences to print")


def _cmd_recalc(args: argparse.Namespace) -> int:
    paths = _expand(args.paths)
    if args.out and len(paths) > 1:
        _need_distinct_outputs(paths, "--out")
    # several files, given or found in a folder: one CSV each, named after its file
    return max([_recalculate_file(path, args, len(paths) == 1) for path in paths])


def _recalculate_file(path: Path, args: argparse.Namespace, is_only_file: bool) -> int:
    """Recalculate one file and print the comparison. The exit code of the file: ``INPUT_ERROR``, said on stderr,
    when it cannot be scheduled."""
    from .analysis.schedule.cpm import ScheduleError, compare_assignments, compare_with_stored, schedule
    from .xer import load_snapshot

    snapshot = load_snapshot(path, args.project)
    # the leveling line is printed with the recalculation's own warnings, below
    _print_load_warnings([str(line) for line in snapshot.load_warnings if not _is_leveling(line.message)])
    try:
        recalculated = schedule(snapshot)
    except ScheduleError as error:  # this file only: the next ones are still recalculated
        print(f"xerscope: {path}: {error}", file=sys.stderr)
        return INPUT_ERROR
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
    leveling = [str(line) for line in snapshot.load_warnings if _is_leveling(line.message)]
    for warning in recalculated.warnings + leveling:
        print(f"  warning: {warning}")
    if args.out:
        out = recalculated.frame.join(snapshot.activities.set_index("task_code")[["task_name"]])
        dest = Path(args.out) if is_only_file else Path(args.out).with_name(f"{path.stem}_{Path(args.out).name}")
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
    if show:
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
    if len(wrong) and show:
        print(wrong.head(show).to_string(index=False))


def _args_changelog(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("old")
    parser.add_argument("new")
    _add_project(parser)
    _add_out(parser, "write the full changelog to this CSV")


def _cmd_changelog(args: argparse.Namespace) -> int:
    from .analysis.updates.changelog import changelog, summary
    from .store import project_code_warnings
    from .xer import load_snapshot

    old, new = load_snapshot(args.old, args.project), load_snapshot(args.new, args.project)
    _print_load_warnings(old.warnings + new.warnings + [str(line) for line in project_code_warnings([old, new])])
    _print_compared_files(old, new)
    log = changelog(old, new)
    counts = summary(log)
    # the project's own dates and totals are in the CSV only: a new status date is not counted here
    print("no change (the project's dates and totals aside)" if counts.empty else counts.to_string(index=False))
    if args.out:
        _write_csv(log, args.out)
        print(f"\nwritten {args.out} ({len(log)} changes)")
    return 0


def _print_compared_files(old: Snapshot, new: Snapshot) -> None:
    """Say which files, projects and data dates are compared, and warn when the older one comes second."""
    named = [
        f"{Path(update.source).name} ({update.project_code}, data date {_when(update.data_date)})"
        for update in (old, new)
    ]
    print(" -> ".join(named))
    if old.data_date is not None and new.data_date is not None and old.data_date > new.data_date:
        print("warning: the first file is the later one: a change reads backwards", file=sys.stderr)


def _args_export(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("folder")
    parser.add_argument("--out", default="export")
    parser.add_argument("--format", choices=["parquet", "csv"], default="parquet")
    _add_project(parser)


def _cmd_export(args: argparse.Namespace) -> int:
    from .export import write_tables
    from .store import SnapshotStore

    _need_folder(args.folder)
    store = SnapshotStore.from_folder(args.folder, project_code=args.project)
    _print_load_warnings(store.warnings)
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


def _layout(spec: str):
    """Return the report layout ``spec`` names, or reads from the .toml file it is the path of."""
    from .report.layout import LAYOUT_NAMES, builtin_layout, loads_layout

    if spec in LAYOUT_NAMES:
        return builtin_layout(spec)
    path = Path(spec)
    if path.suffix.lower() == ".toml" and not path.exists():
        fail(f"{spec}: no such file")
    if path.is_dir() or not path.exists():  # not is_file(): a pipe holds a layout too
        fail(f"unknown layout {spec!r}: use {', '.join(LAYOUT_NAMES)} or a .toml file")
    return loads_layout(path.read_bytes(), path.name)


def _need_data_dates(store) -> None:
    """Stop when an update has no data date: it sorts last, though which update is the latest is not known."""
    undated = [snapshot.source for snapshot in store if snapshot.data_date is None]
    if undated:
        fail(f"{', '.join(undated)}: no data date, so the latest update is not known")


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
    from .export import write_output
    from .report.figures import check_results, gather
    from .report.html import render
    from .report.month import gather_month, reasons_unplaced
    from .store import SnapshotStore

    layout = _layout(args.layout)
    _need_folder(args.folder)
    store = SnapshotStore.from_folder(args.folder, project_code=args.project)
    _print_load_warnings(store.warnings)
    if len(store) < 2:
        fail("a report compares two updates: the folder holds one")
    if args.month and layout.period != "month":
        fail("--month needs a monthly layout: --layout monthly, for instance")
    if layout.period != "month":  # a month is made of the dated updates only; these read the last two
        _need_data_dates(store)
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
    write_output(args.out, page.encode("utf-8"))
    print(f"written {args.out}")
    return 0


def _finite(text: str) -> float:
    """A number typed on the command line that other numbers can be compared with."""
    try:
        number = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError(f"{text!r} is not a finite number")
    return number


def _tolerance(text: str) -> float:
    """A gap in hours: a finite number of 0 or more."""
    number = _finite(text)
    if number < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is below 0")
    return number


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
    parser.add_argument(
        "--tolerance", type=_tolerance, default=None, metavar="H", help="gap under which an activity agrees"
    )
    parser.add_argument("--p6-total", type=_finite, default=None, metavar="H", help="PV labor units total shown by P6")
    _add_project(parser)
    _add_out(parser, "write the five tables to this folder (default pv_compare)")


def _p6_export_columns(p6_csv: str, raw, named: list[str]) -> dict:
    """The column of the P6 export holding each field, those ``--column FIELD=HEADER`` names first.

    Stops when a named field is unknown, a named header is not in the export or a required field has no column."""
    from .app.debug import diagnostic

    chosen = {}
    for item in named:
        field, _, header = item.partition("=")
        if field not in diagnostic.P6_EXPORT_FIELDS or not header:
            fail(f"--column {item!r}: expected FIELD=HEADER with FIELD among {' '.join(diagnostic.P6_EXPORT_FIELDS)}")
        chosen[field] = diagnostic.p6_export_header(raw, header)
        if chosen[field] is None:
            fail(f'{p6_csv}: no column "{header}" for {field}; headers read: {", ".join(raw.columns)}')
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
    from .app.debug import diagnostic
    from .export import make_owner_only_folder
    from .xer import load_snapshot

    snapshot = load_snapshot(args.path, args.project)
    _print_load_warnings(snapshot.warnings)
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
    make_owner_only_folder(out)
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
    parser.add_argument("--show", type=_whole_number(0), default=20, help="differences to print")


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

    from .crosscheck import MpxjError, mpxj_scheduler_source

    source = mpxj_scheduler_source()
    print(f"MPXJ scheduler: {source}")
    if "mpxj-cpm-" not in source:
        print(
            "warning: MPXJ's released scheduler predates its out-of-sequence fix (#972); build the pinned one "
            "(tests/reference/mpxj_cpm.py) and set XERSCOPE_MPXJ_CPM_JAR to its path",
            file=sys.stderr,
        )
    frames, unexplained, stopped = [], 0, 0
    for path in _expand(args.paths):
        try:
            comparison, differences = _crosscheck_cpm_file(path, args.show)
        except MpxjError as error:
            _say_mpxj_stopped(path, error)
            stopped += 1
            continue
        frames.append(comparison)
        unexplained += differences
    if args.out:
        # written even when no file was compared: the CSV of an earlier run must not stand for this one
        _write_csv(pd.concat(frames) if frames else pd.DataFrame(), args.out)
    print(f"\n{unexplained} difference(s) no listed cause explains")
    if stopped:
        print(f"{stopped} file(s) MPXJ could not schedule")
    if unexplained:
        return 1
    return 2 if stopped else 0


def _say_mpxj_stopped(path: Path, error: Exception) -> None:
    """Name a file MPXJ stops on, with the options of it that MPXJ does not model."""
    from .crosscheck import mpxj_unsupported
    from .xer import load_snapshot

    print(f"xerscope: {error}", file=sys.stderr)
    for option in mpxj_unsupported(load_snapshot(path)):
        print(f"  option MPXJ does not model: {option}", file=sys.stderr)


def _crosscheck_cpm_file(path: Path, show: int):
    """One file against MPXJ, printed: the share of identical values per field, what explains a
    difference, then the differences nothing explains. Returns the comparison and their number."""
    from .crosscheck import (
        P6_SETTLED,
        UNRESOLVED,
        cpm_crosscheck,
        mpxj_inconsistent,
        mpxj_unsupported,
        settled_patterns,
        unresolved_patterns,
    )
    from .xer import load_snapshot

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
    is_file_explained = bool(unresolved or settled or contradicted or unsupported)
    unexplained = _unexplained_differences(snapshot, differing, is_file_explained)
    if show and not unexplained.empty:
        print(unexplained[["task_code", "field", "p6", "xerscope", "mpxj"]].head(show).to_string(index=False))
    return comparison, len(unexplained) + len(not_placed)


def _unexplained_differences(snapshot, differing, is_file_explained: bool):
    """The rows of ``differing`` no listed cause excuses, none when a cause explains the whole file.
    Prints the cause of each free float excused by itself and how many differences were excused."""
    from .crosscheck import P6_SETTLED, excused_row

    row_causes = [
        excused_row(snapshot, task_code, field)
        for task_code, field in zip(differing["task_code"], differing["field"], strict=True)
    ]
    for pattern in sorted({cause for cause in row_causes if cause}):
        print(f"  MPXJ differs from P6 here: {P6_SETTLED[pattern]}")
    unexplained = differing[[cause is None and not is_file_explained for cause in row_causes]]
    if len(differing) > len(unexplained):
        print(f"  {len(differing) - len(unexplained)} difference(s) excused by a listed cause")
    return unexplained


def _say_not_placed(task_codes: list[str]) -> None:
    """Name the open activities MPXJ's scheduler left out of its result."""
    if task_codes:
        print(f"  open activities MPXJ did not place: {', '.join(task_codes)}")


def _args_sample(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--out", default="data/sample")
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument(
        "--units", type=_whole_number(1), default=1, help="process units of the project: 120 make over 3,000 activities"
    )


def _cmd_sample(args: argparse.Namespace) -> int:
    from .sample import generate

    for sample_path in generate(args.out, weeks=args.weeks, units=args.units):
        print(sample_path)
    return 0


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
        help="with build: the lexicon folder (XERSCOPE_LEXICON): rewrites generated/",
    )


def _print_column_groups(folders: list[str]) -> None:
    """Say how many groups of the folder are read within one column; nothing when none is."""
    from .analysis import query

    if found := sum(query.variant_counts(query.load_variants(*folders)).values()):
        print(f"{found} group(s) read within one column")


def _cmd_lexicon(args: argparse.Namespace) -> int:
    """The trade words the Ask field reads as one: a folder's groups (XERSCOPE_LEXICON's curated/;
    none ships with the package); a bad file is named (exit 1). ``lexicon build FOLDER --out
    ROOT``: the init service of the lexicon folder (``_build_lexicon``); the output prints
    counts, never a word."""
    from .analysis import query

    if args.folder == "build":
        return _build_lexicon(args.source, args.out)
    if args.folder and not Path(args.folder).expanduser().is_dir():
        fail(f"{args.folder}: no such folder")
    folders = [args.folder] if args.folder else []
    lexicon, errors = query.load_lexicon(*folders)
    errors += query.load_refusals(*folders)[1]
    for error in errors:
        print(f"error: {error}")
    if args.word:
        print(f"{query.fold(args.word)}: {', '.join(lexicon.get(query.fold(args.word), ())) or '(no group)'}")
    else:
        groups = {tuple(sorted({w, *others})) for w, others in lexicon.items()}
        for group in sorted(groups):
            print(", ".join(group))
        print(f"{len(groups)} group(s), {len(lexicon)} word(s)" + (f" in {args.folder}" if args.folder else ""))
        _print_column_groups(folders)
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
    by Ask, and the exports skipped (``_lexicon_export``) with their reason.
    Only generated/ is written; missing, it is named (exit 1), never created (owned by root under
    Docker, the app could not write it). No export passes the check: generated/ is left as it
    is (exit 1). The output names no export: their names are often the project's."""
    from datetime import UTC, datetime

    from .analysis import query
    from .analysis.ask.generated import near_spellings_from, variants_from
    from .analysis.ask.lexicon import write_private

    if not source or not out:
        print("usage: xerscope lexicon build FOLDER --out LEXICON_FOLDER")
        return 2
    generated, now = Path(out) / query.GENERATED, datetime.now(UTC)
    if not generated.is_dir():
        print(f"error: create {generated} owned by the app account, see docs/deploy.md §10")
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
    return 0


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
    _add_out(parser, "with --xer, write each item and task, with the alert, to this CSV (no subject)")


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
    if not Path(args.file).exists():
        fail(f"{args.file}: no such file")
    if Path(args.file).is_dir():
        fail(f"{args.file}: is a folder, not a file")
    columns = load_columns(args.columns)
    export = read_dalux_export(args.file, columns)
    _print_dalux_counts(export)
    if args.xer:
        _print_dalux_alerts(export, columns.links, args)
    return 0


def _latest_update(path: str, project: str | None) -> tuple[Snapshot, int]:
    """Return the update of latest status date among the files of ``path`` (a file or a folder), and their number."""
    from .analysis.site.site_alerts import latest_update
    from .store import SnapshotStore

    store = SnapshotStore.from_paths(_expand([path]), project)
    latest = latest_update(store)
    _print_load_warnings(latest.warnings)
    projects = sorted({str(snapshot.project_code) for snapshot in store})
    if len(projects) > 1:
        print(f"warning: several project codes in {path}: {projects}", file=sys.stderr)
    return latest, len(store)


def _print_dalux_alerts(export, names, args: argparse.Namespace) -> None:
    """Print the links and alerts of the items against the latest update; write them all to ``--out``."""
    from .analysis.site.site_alerts import FINISHED_STILL_OPEN, OPEN_ON_PATH, by_activity, site_alerts
    from .analysis.site.site_links import LINKED, NOT_LINKED, TO_CONFIRM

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
        link = f" ({row.reason})" if row.reason else ""
        print(f"  {row.alert} row {row.row} room {row.room}: {', '.join(row.activities)}: {row.note}{link}")
    for note, count in found.not_judged["note"].value_counts().items():
        print(f"  {count:6} not judged: {note}")
    for warning in found.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.out:
        _write_csv(by_activity(rows, snapshot), args.out)
        print(f"\nwritten {args.out} ({len(rows)} items)")


def _print_dalux_counts(export) -> None:
    """Print counts, statuses and lots only: a subject can name people."""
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
    "lexicon": (
        "list or check the trade words the Ask field reads as one; `build` writes the files' own variants",
        _args_lexicon,
        _cmd_lexicon,
    ),
}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # a pipe or a file in cp1252 (Windows) lacks letters a schedule holds
            stream.reconfigure(errors="backslashreplace")
    with redirect_stdout(_shown(sys.stdout)), redirect_stderr(_shown(sys.stderr)):
        try:
            return _run_command(argv)
        finally:  # a closed pipe is met here, not when the interpreter exits
            _flush_streams()


def _run_command(argv: list[str] | None) -> int:
    """Read the arguments, run the command they name and return its exit code."""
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
