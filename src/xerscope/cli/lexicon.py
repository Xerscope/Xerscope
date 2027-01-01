"""``lexicon`` shows which trade words the Ask field reads as one.

``xerscope lexicon FOLDER`` prints the groups of a folder of *.toml files, such as "fondation, fondations",
and exits 1 on a bad file. ``xerscope lexicon build XERS --out ROOT`` writes ROOT/generated/: the variants
found in the files' own words, and a report to review. The output of a build counts, it never prints a word.

In order: the arguments, ``run_lexicon`` (listing), the build, the exports it reads, its report.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

from ..xer import xer_files
from .common import INPUT_ERROR, fail

# Per export read by `lexicon build`: a 40 MB export peaks at about 1 GB parsed (docs/deploy.md §7),
# so 64 MB stays under lexicon-init's default 2 GB memory cap.
LEXICON_MAX_BYTES = 64 * 2**20


def add_lexicon_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope lexicon``."""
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


def run_lexicon(args: argparse.Namespace) -> int:
    """List the trade words the Ask field reads as one, or build the files' variants (``build``).

    The groups are a folder's (XERSCOPE_LEXICON's curated/; none ships with the package); a bad file is named
    (exit 1). ``lexicon build FOLDER --out ROOT`` is the init service of the lexicon folder (``_build_lexicon``);
    its output prints counts, never a word.
    """
    from ..analysis import query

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
        _print_word(lexicon, args.word)
    else:
        _print_groups(lexicon, args.folder)
        _print_column_groups(folders)
    return 1 if errors else 0


def _print_word(lexicon, word: str) -> None:
    """Print the words read as ``word``."""
    from ..analysis import query

    print(f"{query.fold(word)}: {', '.join(lexicon.get(query.fold(word), ())) or '(no group)'}")


def _print_groups(lexicon, folder: str) -> None:
    """Print each group once, then how many groups and words there are."""
    groups = {tuple(sorted({word, *others})) for word, others in lexicon.items()}
    for group in sorted(groups):
        print(", ".join(group))
    print(f"{len(groups)} group(s), {len(lexicon)} word(s)" + (f" in {folder}" if folder else ""))


def _print_column_groups(folders: list[str]) -> None:
    """Say how many groups of the folder are read within one column; nothing when none is."""
    from ..analysis import query

    if found := sum(query.variant_counts(query.load_variants(*folders)).values()):
        print(f"{found} group(s) read within one column")


# --- lexicon build ---


def _build_lexicon(source: str, out: str) -> int:
    """Write ROOT/generated/ from SOURCE's XER files: variants.toml and report.txt (``_write_generated``).

    Only generated/ is written; missing, it is named (exit 1), never created (owned by root under Docker, the app
    could not write it). No export passes the check: generated/ is left as it is (exit 1). The output names no
    export: their names are often the project's.
    """
    from ..analysis import query

    if not source or not out:
        print("usage: xerscope lexicon build FOLDER --out LEXICON_FOLDER")
        return INPUT_ERROR
    generated = Path(out) / query.GENERATED
    if not generated.is_dir():
        print(f"error: create {generated} owned by the app account, see docs/deploy.md §10")
        return 1
    started = datetime.now(UTC)  # the report's time: when the build starts, not when the reading ends
    found, read, skipped = _terms_of_exports(source)
    if not read:
        print(f"error: no valid XER file in the source folder ({len(skipped)} skipped), generated/ left as it is")
        return 1
    _write_generated(generated, started, found, read, skipped)
    return 0


def _write_generated(generated: Path, started: datetime, found, read: int, skipped: list[str]) -> None:
    """Replace variants.toml and report.txt whole (temporary file, rename, 0600) and print the counts.

    variants.toml holds the variants of each source column; report.txt is ``_lexicon_report``.
    """
    from ..analysis import query
    from ..analysis.ask.generated import near_spellings_from, variants_from
    from ..analysis.ask.lexicon import write_private

    groups, near = variants_from(found), near_spellings_from(found)
    new = _groups_not_in(groups, query.load_variants(generated))
    write_private(generated / "variants.toml", query.variants_toml(groups))
    write_private(generated / "report.txt", _lexicon_report(started, read, skipped, groups, new, near))
    _print_build_counts(groups, new, read, skipped)


def _groups_not_in(groups: dict, earlier_groups: dict) -> dict:
    """Per column, the groups the last run had not written."""
    earlier = {column: {tuple(group) for group in column_groups} for column, column_groups in earlier_groups.items()}
    return {
        column: [group for group in column_groups if tuple(group) not in earlier.get(column, set())]
        for column, column_groups in groups.items()
    }


def _print_build_counts(groups: dict, new: dict, read: int, skipped: list[str]) -> None:
    """Print how many groups were written, per column and in all, and how many files were skipped."""
    from ..analysis import query

    for column, count in query.variant_counts(groups).items():
        print(f"{column}: {count} group(s), {len(new[column])} new")
    total = sum(len(column_groups) for column_groups in groups.values())
    added = sum(len(column_groups) for column_groups in new.values())
    print(f"{total} group(s) from {read} file(s) written, {added} new")
    if skipped:
        print(f"{len(skipped)} file(s) skipped, named in generated/report.txt")


# --- The exports read by the build ---


def _terms_of_exports(source: str):
    """Return the terms of the exports of ``source`` that pass the check, their number and the others.

    The others are "name: reason" lines for the report.
    """
    from ..analysis.ask.generated import Terms

    found: Terms = {}
    read, skipped = 0, []
    for path in xer_files(source):
        reason = _lexicon_terms(path, found)
        if reason is None:
            read += 1
        else:
            skipped.append(f"{path.name}: {reason}")
    return found, read, skipped


def _lexicon_terms(path: Path, found) -> str | None:
    """Add the terms of one export to ``found``, or return why it is skipped (``_lexicon_export``).

    The snapshot is released on return: one export in memory at a time.
    """
    from ..analysis.ask.generated import add_terms

    read = _lexicon_export(path)
    if isinstance(read, str):
        return read
    add_terms(found, read)
    return None


def _lexicon_export(path: Path):
    """Return the snapshot of one export for `lexicon build`, or the fixed reason it is skipped.

    "too large", "unreadable", "incomplete" (no %E end line), "missing table TASK", "missing table PROJWBS",
    "no project" (none to select). Never an exception's message: it quotes the file or names it.
    """
    from ..xer import parse_bytes

    try:
        if path.stat().st_size > LEXICON_MAX_BYTES:
            return "too large"
        raw = parse_bytes(path.read_bytes(), source=path.name)
    except (OSError, ValueError):  # XerError and UnicodeDecodeError are ValueErrors
        return "unreadable"
    return _missing_part(raw) or _built_snapshot(raw)


def _missing_part(raw) -> str | None:
    """Return why a parsed export cannot give a schedule, None when it holds what is needed."""
    from ..xer import read_header

    if not raw.ended:
        return "incomplete"
    for table in ("TASK", "PROJWBS"):
        if raw.table(table).empty:
            return f"missing table {table}"
    try:
        read_header(raw)
    except ValueError:
        return "no project"
    return None


def _built_snapshot(raw):
    """Return the snapshot of a parsed export, or "unreadable"."""
    from ..xer import build_snapshot

    try:
        return build_snapshot(raw)
    except ValueError:
        return "unreadable"


# --- The report to review ---


def _lexicon_report(started: datetime, read: int, skipped: list[str], groups: dict, new: dict, near: dict) -> str:
    """Return the text of generated/report.txt.

    The groups per column, those new since the last run, the pairs one letter apart to review (never read by
    Ask), the exports skipped.
    """
    from ..analysis import query

    lines = [f"xerscope lexicon build, {started:%Y-%m-%d %H:%M} UTC, {read} file(s) read, {len(skipped)} skipped"]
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
