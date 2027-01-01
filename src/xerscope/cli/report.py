"""``report``: one HTML page on the latest update of a folder, or on one month.

``xerscope report updates/`` writes ``report.html``: the last update read against the one before. With
``--layout monthly`` the page reads a whole month, from the update it starts on to the one it ends on.

In order: the arguments, ``run_report``, what is asked for (layout, month, updates), then the page.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ..xer import Snapshot
from .common import add_project, baseline_snapshot, fail, print_load_warnings, require_folder

if TYPE_CHECKING:
    from ..analysis import Baseline


def add_report_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope report``."""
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
    add_project(parser)
    parser.add_argument("--out", default="report.html", help="the HTML file to write (default report.html)")


def run_report(args: argparse.Namespace) -> int:
    """Write the report of the folder of updates to ``--out``."""
    from ..export import write_output
    from ..store import SnapshotStore

    layout = _layout(args.layout)
    require_folder(args.folder)
    store = SnapshotStore.from_folder(args.folder, project_code=args.project)
    print_load_warnings(store.warnings)
    _require_reportable(store, layout, args.month)
    span = _report_month(store, args.month) if layout.period == "month" else None
    _require_task_code(store, span, args.code)
    baseline = _report_baseline(args.baseline, store, span)
    page = _report_page(layout, store, baseline, args.code, span)
    write_output(args.out, page.encode("utf-8"))
    print(f"written {args.out}")
    return 0


def _layout(spec: str):
    """Return the report layout ``spec`` names, or reads from the .toml file it is the path of."""
    from ..report.layout import LAYOUT_NAMES, builtin_layout, loads_layout

    if spec in LAYOUT_NAMES:
        return builtin_layout(spec)
    path = Path(spec)
    if path.suffix.lower() == ".toml" and not path.exists():
        fail(f"{spec}: no such file")
    if path.is_dir() or not path.exists():  # not is_file(): a pipe holds a layout too
        fail(f"unknown layout {spec!r}: use {', '.join(LAYOUT_NAMES)} or a .toml file")
    return loads_layout(path.read_bytes(), path.name)


def _require_reportable(store, layout, month: str | None) -> None:
    """Stop when the folder or the options cannot give the report of ``layout``."""
    if len(store) < 2:
        fail("a report compares two updates: the folder holds one")
    if month and layout.period != "month":
        fail("--month needs a monthly layout: --layout monthly, for instance")
    if layout.period != "month":  # a month is made of the dated updates only; these read the last two
        _require_data_dates(store)


def _require_data_dates(store) -> None:
    """Stop when an update has no data date: it sorts last, though which update is the latest is not known."""
    undated = [snapshot.source for snapshot in store if snapshot.data_date is None]
    if undated:
        fail(f"{', '.join(undated)}: no data date, so the latest update is not known")


def _report_month(store, wanted: str | None):
    """Return the month asked for, the last one by default; stop when the folder cannot give it."""
    from ..report.month import months

    spans = {str(span.month): span for span in months(store)}
    if not spans:
        fail("a monthly report needs two updates of a month, or one and the update before it")
    if wanted and wanted not in spans:
        fail(f"no report can be made of {wanted!r}; the folder gives: {', '.join(spans)}")
    return spans[wanted or list(spans)[-1]]


def _compared_updates(store, span) -> tuple[Snapshot, Snapshot]:
    """Return the earlier and the later update of the report: the last two, or those the month spans."""
    return (store[-2], store[-1]) if span is None else (store[span.start], store[span.end])


def _require_task_code(store, span, code: str | None) -> None:
    """Stop when the earlier update does not hold the task code of ``--code``."""
    old, _ = _compared_updates(store, span)
    held = sorted(set(old.code_values["code_type"]))
    if code and code not in held:
        fail(f"no task code {code!r} in the earlier update; it holds: {', '.join(held) or 'none'}")


def _report_baseline(path: str | None, store, span) -> Baseline | None:
    """Return the baseline of the later update read from ``--baseline``, None without one."""
    from ..analysis import Baseline

    if not path:
        return None
    _, new = _compared_updates(store, span)
    return Baseline.from_snapshot(baseline_snapshot(path, new))


def _report_page(layout, store, baseline: Baseline | None, code: str | None, span) -> str:
    """Return the HTML of the report: of the last two updates, or of the month ``span``."""
    from ..report.figures import check_results, gather
    from ..report.html import render
    from ..report.month import gather_month, reasons_unplaced

    def baseline_for(_update: Snapshot) -> Baseline | None:
        return baseline  # the one of the latest update printed, for every update

    if span is None:
        return render(layout, gather(store, check_results(store, baseline), baseline_for, code))
    results = check_results(store, baseline, span.start, span.end)
    figures = gather_month(store, results, baseline_for, code, span)
    page = render(layout, figures)
    _say_left_out(len(reasons_unplaced(figures, layout.reasons)))
    return page


def _say_left_out(count: int) -> None:
    """Say on stderr how many of the draft's reasons no change bears any more."""
    if count:
        noun = "reason" if count == 1 else "reasons"
        print(f"{count} {noun} not printed: written for an earlier version of a file", file=sys.stderr)
