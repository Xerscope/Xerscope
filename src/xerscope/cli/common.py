r"""What every command shares: how it prints, how it stops, how it reads its files and options.

The user gets the same answers from every command. A file or folder that cannot be used is one line on stderr
and exit code 2. A control character in a name is printed as ``\xNN``. ``xerscope ... | head`` still writes the
files and keeps the exit code of the command.

In order: printing and stopping, the files and folders given, the options, the files read and written.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
from pathlib import Path
from typing import NoReturn

from ..config import DATE_FMT
from ..xer import Snapshot, xer_files

INPUT_ERROR = 2  # the exit code of an input that could not be used

# What a terminal obeys rather than shows (C0, DEL, C1), the line feed and the tab left aside: written as \xNN, so
# that a name of a file cannot erase or repaint what was printed (CWE-150).
SHOWN_CONTROLS = {code: f"\\x{code:02x}" for code in [*range(32), *range(127, 160)] if chr(code) not in "\n\t"}


class _TerminalStream:
    """Stdout or stderr as the command line writes them: control characters visible.

    A reader that closes the pipe (``| head``) ends the printing only, so the files are written and the exit code
    is the command's own.
    """

    def __init__(self, stream) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        """Write ``text`` with its control characters visible."""
        self._send(self._stream.write, text.translate(SHOWN_CONTROLS))
        return len(text)

    def flush(self) -> None:
        """Flush the stream, where its reader is still there."""
        self._send(self._stream.flush)

    def _send(self, operation, *values) -> None:
        try:
            operation(*values)
        except BrokenPipeError:  # as the Python documentation of signal does: what follows goes nowhere
            with open(os.devnull, "wb") as nowhere:
                os.dup2(nowhere.fileno(), self._stream.fileno())

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


def terminal_stream(stream) -> _TerminalStream | None:
    """Return ``stream`` as the command line writes it.

    A stream the caller closed stays None: ``print`` to it writes nothing.
    """
    return None if stream is None else _TerminalStream(stream)


def flush_streams() -> None:
    """Flush stdout and stderr, where the caller left them open."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.flush()


def fail(message: str) -> NoReturn:
    """Stop on input that cannot be used: one line on stderr, exit code 2, no traceback."""
    print(f"xerscope: {message}", file=sys.stderr)
    raise SystemExit(INPUT_ERROR)


def print_load_warnings(warnings: list[str]) -> None:
    """Say on stderr what was repaired or left out when the files were read (ADR-0002)."""
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)


def printed_date(timestamp, fmt: str = DATE_FMT) -> str:
    """Return a date as printed, "-" when there is none: files without a data date or a finish exist."""
    import pandas as pd  # the CLI imports pandas lazily, so `xerscope app` starts fast

    return "-" if timestamp is None or pd.isna(timestamp) else f"{timestamp:{fmt}}"


# --- The files and folders given ---


def input_files(paths: list[str]) -> list[Path]:
    """Files as given; folders -> their *.xer, sorted. Nothing to read stops with exit 2 (``fail``)."""
    found: list[Path] = []
    for path in (Path(raw_path).expanduser() for raw_path in paths):
        found += _files_at(path)
    if not found:
        fail(f"no .xer file in {', '.join(paths)}")
    return found


def _files_at(path: Path) -> list[Path]:
    """Return the file ``path`` itself, or the XER files of the folder ``path``; stop when it is neither."""
    if path.is_dir():
        return xer_files(path)
    if path.is_file():
        return [path]
    fail(f"{path}: no such file or folder")


def require_distinct_outputs(files: list[Path], option: str) -> None:
    """Stop when two files would write one output of ``option``.

    Outputs are named after the file without its extension, and compared without letter case, as Windows
    compares file names.
    """
    named: dict[str, Path] = {}
    for path in files:
        other = named.setdefault(path.stem.casefold(), path)
        if other != path:
            fail(f"{option} needs distinct file names: {other} and {path}")


def require_folder(path: str) -> None:
    """Stop when a file is given where the folder of the updates is expected."""
    if Path(path).expanduser().is_file():
        fail(f"{path}: is a file, give the folder of the updates")


# --- The options ---


def whole_number(least: int, most: int | None = None):
    """Return the argparse type of a whole number from ``least``, up to ``most`` when it is given."""
    expected = f"a whole number of {least} or more" if most is None else f"a whole number from {least} to {most}"

    def parsed_number(text: str) -> int:
        try:
            number = int(text)
        except ValueError:
            number = least - 1
        if number < least or (most is not None and number > most):
            raise argparse.ArgumentTypeError(f"{text!r} is not {expected}")
        return number

    return parsed_number


def tolerance_hours(text: str) -> float:
    """Return a gap in hours: a finite number of 0 or more."""
    number = finite_number(text)
    if number < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is below 0")
    return number


def finite_number(text: str) -> float:
    """Return a number typed on the command line that other numbers can be compared with."""
    try:
        number = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError(f"{text!r} is not a finite number")
    return number


def add_paths(parser: argparse.ArgumentParser) -> None:
    """Add the XER files and folders the command reads."""
    parser.add_argument("paths", nargs="+")


def add_project(parser: argparse.ArgumentParser, help_text: str | None = None) -> None:
    """Add ``--project``."""
    parser.add_argument("--project", help=help_text)


def add_out(parser: argparse.ArgumentParser, help_text: str) -> None:
    """Add ``--out``."""
    parser.add_argument("--out", help=help_text)


# --- The files read and written ---


def write_csv(frame, path, *, index: bool = False) -> None:
    """Write ``frame`` as every CSV of xerscope is written (``export.csv_bytes``)."""
    from ..export import csv_bytes, write_output

    write_output(path, csv_bytes(frame, index=index))


def baseline_snapshot(path: str, update: Snapshot) -> Snapshot:
    """Return the baseline ``update`` is measured against in the file ``path`` (.xer or P6 XML export)."""
    from ..xer import is_pmxml, load_snapshot

    data, name = Path(path).read_bytes(), Path(path).name
    if is_pmxml(data):
        baseline = _baseline_of_export(data, name, update)
    else:
        baseline = load_snapshot(data, name=name)
    print_load_warnings(baseline.warnings)
    return baseline


def _baseline_of_export(data: bytes, name: str, update: Snapshot) -> Snapshot:
    """Return the baseline of a P6 XML export.

    An export can hold several baselines: the one the update names (PROJECT.sum_base_proj_id) is read, as the
    app does, else the export's Project Baseline.
    """
    from ..xer import load_snapshot
    from ..xer.pmxml import index_pmxml

    index = index_pmxml(data, name)
    pointer = update.file_baseline.proj_id
    project_id = pointer if pointer in index.baseline_spans else None
    return load_snapshot(data, name=name, project_id=project_id, pmxml_index=index)
