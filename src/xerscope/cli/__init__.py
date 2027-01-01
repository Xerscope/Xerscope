"""Command line of ``xerscope``: one command per question asked of XER files.

``xerscope {app,info,check,standards,recalc,changelog,export,report,crosscheck,pv-compare,dalux,sample,lexicon}``.

The user names a command and files, gets text on the terminal (and the files an option asks for) and an exit
code: 0 done, 1 a finding (--fail-on, --expect), 2 the input could not be used. A script can then tell a
schedule that misses the standard from a file that could not be read.

Read this file first (``main``, then the ``COMMANDS`` table), then ``common.py`` (what every command shares),
then the file of the command: ``web_app``, ``files``, ``check``, ``recalc``, ``report``, ``crosscheck``,
``dalux``, ``lexicon``.
"""

from __future__ import annotations

import argparse
import sys
from contextlib import redirect_stderr, redirect_stdout

from .check import add_check_arguments, add_standards_arguments, run_check, run_standards
from .common import INPUT_ERROR, fail, flush_streams, terminal_stream
from .crosscheck import add_crosscheck_arguments, add_pv_compare_arguments, run_crosscheck, run_pv_compare
from .dalux import add_dalux_arguments, run_dalux
from .files import (
    add_changelog_arguments,
    add_export_arguments,
    add_info_arguments,
    add_sample_arguments,
    run_changelog,
    run_export,
    run_info,
    run_sample,
)
from .lexicon import add_lexicon_arguments, run_lexicon
from .recalc import add_recalc_arguments, run_recalc
from .report import add_report_arguments, run_report
from .web_app import add_app_arguments, run_app

__all__ = ["COMMANDS", "INPUT_ERROR", "fail", "main"]

# name: (help, adds its arguments, runs); the order is the order of `xerscope --help`
COMMANDS = {
    "app": ("launch the web app", add_app_arguments, run_app),
    "info": ("summarise one or more XER files / folders", add_info_arguments, run_info),
    "check": ("run a standard (P6, DCMA or a .toml) on XER files", add_check_arguments, run_check),
    "standards": ("list standards and rules, or print the template", add_standards_arguments, run_standards),
    "recalc": ("reschedule like P6 and compare with the dates stored in the file", add_recalc_arguments, run_recalc),
    "changelog": ("what changed between two XER files", add_changelog_arguments, run_changelog),
    "export": ("write BI tables (Power BI star schema)", add_export_arguments, run_export),
    "report": ("write the report of the latest update (HTML, prints to PDF)", add_report_arguments, run_report),
    "crosscheck": ("compare xerscope with MPXJ on XER files (needs Java)", add_crosscheck_arguments, run_crosscheck),
    "pv-compare": (
        "PV and EV labour units against a P6 Activities export (CSV)",
        add_pv_compare_arguments,
        run_pv_compare,
    ),
    "dalux": ("read a Dalux list export (XLSX) and count its items", add_dalux_arguments, run_dalux),
    "sample": ("generate demo weekly XER files", add_sample_arguments, run_sample),
    "lexicon": (
        "list or check the trade words the Ask field reads as one; `build` writes the files' own variants",
        add_lexicon_arguments,
        run_lexicon,
    ),
}


def main(argv: list[str] | None = None) -> int:
    """Run the command ``argv`` names (the command line by default) and return its exit code."""
    _keep_every_letter_printable()
    with redirect_stdout(terminal_stream(sys.stdout)), redirect_stderr(terminal_stream(sys.stderr)):
        try:
            return _run_command(argv)
        finally:  # a closed pipe is met here, not when the interpreter exits
            flush_streams()


def _keep_every_letter_printable() -> None:
    """Write what the terminal cannot encode as an escape.

    A pipe or a file in cp1252 (Windows) lacks letters a schedule holds.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


def _run_command(argv: list[str] | None) -> int:
    """Read the arguments, run the command they name and return its exit code."""
    args = _argument_parser().parse_args(argv)
    try:
        return args.run(args)
    except (ValueError, OSError) as error:
        # an unusable input is a message, not a traceback: XerError and DuplicateDataDate, an invalid
        # standard, pandas.errors.ParserError and pyarrow.lib.ArrowInvalid are ValueError subclasses
        fail(str(error))


def _argument_parser() -> argparse.ArgumentParser:
    """Return the parser of ``xerscope``, one sub-command per row of ``COMMANDS``."""
    parser = argparse.ArgumentParser(prog="xerscope", description="Weekly P6 XER analysis")
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    for name, (help_text, add_arguments, run) in COMMANDS.items():
        command_parser = subparsers.add_parser(name, help=help_text)
        add_arguments(command_parser)
        command_parser.set_defaults(run=run)
    return parser
