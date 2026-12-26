"""Move modules of src/xerscope into other packages, and rewrite everything that names them.

    uv run python scripts/move_modules.py analysis.rain_days=analysis.weather.rain_days \\
        analysis.wind_days=analysis.weather.wind_days --doc "analysis.weather=An update with the weather."

Each ``old=new`` pair names a module or a package below ``xerscope``, before and after; it keeps its
own name. The files move with ``git mv``, and what the script changed is staged, nothing is committed.

What follows a module:

- the ``from`` imports of every Python file of src/, tests/ and scripts/, a relative import staying
  relative, and the relative imports of the moved module itself, counted from its new package;
- in every tracked text file, its dotted name (``analysis.rain_days``, with ``xerscope.`` before it or
  not) and its path (``analysis/rain_days.py``): a patched name, a rule of the layers, a key of a
  baseline, a line of the documentation.

A heading that names the module changes with it, and the links to that heading follow.

What does not: the records of what was decided and released and the files that hold computed values
(LEFT_ALONE). And what the script cannot decide, which it prints for a reader:
a bare file name (``rain_days.py``: its folder is not said), an old path followed by a dot and a name
(``analysis/rain_days.count``: a file beside the module is written like it), an import kept in a string
or in an example (code run elsewhere, which the tests may never run) and a moved module that reads
``__file__``.

The modules named in this file and in its tests are made up, so that no move rewrites them.

Afterwards: ruff (the order of the imports, the format), scripts/codemap.py, the lists of
tests/test_architecture.py, then scripts/same_code.py, which proves that only the place changed.
The same command on a later ``main`` gives the same move again: a branch that waited is made anew.
"""

import argparse
import ast
import contextlib
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).parents[1]
SRC = "src"
TOP = "xerscope"
PYTHON_FOLDERS = ("src/", "tests/", "scripts/")
TEXT_SUFFIXES = {".py", ".md", ".toml", ".json", ".yml", ".yaml", ".txt", ".cfg", ".sh"}
TEXT_NAMES = {"CODEOWNERS"}
# Records of their day (releases, decisions, audits, the proposal the decision replaced) and files of
# computed values. A move rewrites none of them.
LEFT_ALONE = (
    "CHANGELOG.md",
    "docs/adr/",
    "docs/refactor-front",
    "docs/structure-proposal.md",
    "tests/golden/",
    "uv.lock",
)
HEADING = re.compile(r"#{1,6}\s+(.+)")


class MoveError(Exception):
    """A move that cannot be made. Nothing was changed."""


@dataclass
class Report:
    """What a move did, and what it leaves to a reader."""

    moved: list[str] = field(default_factory=list)  # the files moved, where they are now
    rewritten: list[str] = field(default_factory=list)  # the other files whose text changed
    bare_names: list[str] = field(default_factory=list)  # "file:line: name.py", a file named without its folder
    old_paths: list[str] = field(default_factory=list)  # "file:line: what is written", an old path the rules left
    reads_its_own_path: list[str] = field(default_factory=list)  # "file:line" of a moved module reading __file__


def new_name(name: str, moves: dict[str, str]) -> str:
    """``name`` after the moves: under the new name of the module it is, or is below; else as it was."""
    for old, new in moves.items():
        if name == old or name.startswith(f"{old}."):
            return new + name[len(old) :]
    return name


# --- imports ------------------------------------------------------------------------------------


def relative_module(package: tuple[str, ...], target: tuple[str, ...]) -> str:
    """``target`` as a module of ``package`` imports it relatively: ``..longest_path``, ``.``."""
    shared = 0
    while shared < min(len(package), len(target)) and package[shared] == target[shared]:
        shared += 1
    return "." * (len(package) - shared + 1) + ".".join(target[shared:])


def import_origin(node: ast.ImportFrom, package: tuple[str, ...]) -> tuple[str, ...]:
    """Where a ``from`` import takes its names, absolute: xerscope.crane for ``from ..crane import x`` in the
    package xerscope.yard."""
    above = package[: len(package) - node.level + 1] if node.level else ()
    return (*above, *(node.module.split(".") if node.module else ()))


def names_by_origin(node: ast.ImportFrom, package: tuple[str, ...], moves: dict[str, str]) -> dict:
    """The names of a ``from`` import, by where each is taken from after the moves, in their order."""
    origin = import_origin(node, package)
    groups: dict[tuple[str, ...], list[ast.alias]] = {}
    for alias in node.names:
        moved = new_name(".".join((*origin, alias.name)), moves)
        groups.setdefault(tuple(moved.split(".")[:-1]), []).append(alias)
    return groups


def alias_text(alias: ast.alias) -> str:
    return alias.name if alias.asname is None else f"{alias.name} as {alias.asname}"


def import_after(node: ast.ImportFrom, statement: str, indent: str, packages: tuple, moves: dict[str, str]) -> str:
    """One ``from`` import as it reads after the moves; ``packages`` are its file's, before and after.

    The names keep their layout when they all come from one place: only the module is rewritten. When
    only some of them moved, the import is written again as one statement per place.
    """
    package_before, package_after = packages
    groups = names_by_origin(node, package_before, moves)
    written = {origin: relative_module(package_after, origin) if node.level else ".".join(origin) for origin in groups}
    if len(groups) == 1:
        was = "." * node.level + (node.module or "")
        (now,) = written.values()
        return re.sub(rf"(from\s+){re.escape(was)}(\s+import\b)", rf"\g<1>{now}\g<2>", statement, count=1)
    statements = [
        f"from {written[origin]} import {', '.join(alias_text(alias) for alias in aliases)}"
        for origin, aliases in groups.items()
    ]
    return f"\n{indent}".join(statements)


def rewritten_imports(source: str, module: str, moves: dict[str, str]) -> str:
    """``source``, the text of ``module`` (its dotted name before the moves), its ``from`` imports following them."""
    package_before = tuple(module.split(".")[:-1])
    packages = (package_before, tuple(new_name(module, moves).split(".")[:-1]))
    lines = source.split("\n")
    nodes = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)]
    # from the last one up: what is above keeps its line and column
    for node in sorted(nodes, key=lambda node: (node.lineno, node.col_offset), reverse=True):
        if node.level and not package_before:
            continue  # a relative import outside the package: not this script's to read
        first, last = node.lineno - 1, node.end_lineno - 1
        # the syntax tree counts columns in UTF-8 bytes
        head = lines[first].encode()[: node.col_offset].decode()
        tail = lines[last].encode()[node.end_col_offset :].decode()
        block = "\n".join(lines[first : last + 1])
        statement = block[len(head) : len(block) - len(tail)]
        lines[first : last + 1] = (head + import_after(node, statement, head, packages, moves) + tail).split("\n")
    return "\n".join(lines)


# --- every other mention ------------------------------------------------------------------------------


def as_written(old: str, new: str) -> tuple[str, str]:
    """``old`` and ``new`` as a text names them, without ``xerscope.``; in full for a module of the top level, whose
    name alone ("cli") is a word of any sentence."""
    short_old, short_new = old.removeprefix(f"{TOP}."), new.removeprefix(f"{TOP}.")
    return (short_old, short_new) if "." in short_old else (old, new)


def text_rules(moves: dict[str, str]) -> list[tuple[re.Pattern, str]]:
    """What to find in a text and what to write in its place, for each move: two dotted names and a path.

    A name is found whole: not inside a longer one (``rain_days_page``), not as the attribute of
    something else (``result.analysis.rain_days``), not in a folder that only ends alike.
    """
    rules = []
    for old, new in moves.items():
        rules.append((re.compile(rf"(?<![\w.]){re.escape(old)}(?!\w)"), new))
        short_old, short_new = as_written(old, new)
        if short_old != old:
            rules.append((re.compile(rf"(?<![\w.]){re.escape(short_old)}(?!\w)"), short_new))
        old_path, new_path = short_old.replace(".", "/"), short_new.replace(".", "/")
        rules.append((re.compile(rf"(?<![\w.-]){re.escape(old_path)}(?=\.py\b|/|(?![\w.-]))"), new_path))
    return rules


def rewritten_text(text: str, moves: dict[str, str]) -> str:
    """``text`` with the dotted names and the paths of the moved modules following them."""
    for pattern, replacement in text_rules(moves):
        text = pattern.sub(replacement, text)
    return text


def anchor(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation removed, each space a hyphen."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def moved_anchors(before: str, after: str) -> dict[str, str]:
    """Old anchor to new one, for each heading the moves rewrote in a Markdown text, read before and after."""
    changed = [pair for pair in zip(before.split("\n"), after.split("\n"), strict=True) if pair[0] != pair[1]]
    headings = [(HEADING.fullmatch(old), HEADING.fullmatch(new)) for old, new in changed]
    return {anchor(old[1]): anchor(new[1]) for old, new in headings if old and new}


def with_anchors(text: str, anchors: dict[str, str]) -> str:
    """``text`` with each link to a renamed heading following it (and to its repeats, numbered -1, -2 by GitHub)."""
    for old, new in anchors.items():
        text = re.sub(rf"#{re.escape(old)}(?=(?:-\d+)?(?![\w-]))", f"#{new}", text)
    return text


# --- a repository -------------------------------------------------------------------------------------


def module_path(name: str) -> str:
    """The path, without suffix, of the dotted module or package ``name``: src/xerscope/rain_days."""
    return f"{SRC}/{name.replace('.', '/')}"


def module_of(path: str) -> str:
    """The dotted name of a Python file: xerscope.rain_days below src/, the bare file name elsewhere."""
    if path.startswith(f"{SRC}/{TOP}/"):
        return path.removeprefix(f"{SRC}/").removesuffix(".py").replace("/", ".")
    return Path(path).stem


def path_after(path: str, moves: dict[str, str]) -> str:
    """Where the file ``path`` is after the moves: a moved module, a file of a moved package, or itself."""
    for old, new in moves.items():
        before, after = module_path(old), module_path(new)
        if path == f"{before}.py":
            return f"{after}.py"
        if path.startswith(f"{before}/"):
            return after + path[len(before) :]
    return path


def new_packages(root: Path, moves: dict[str, str]) -> list[str]:
    """The packages the moves create: those above a new place that hold no ``__init__.py`` yet."""
    created = set()
    for new in moves.values():
        parts = new.split(".")
        for depth in range(2, len(parts)):
            package = ".".join(parts[:depth])
            if not (root / module_path(package) / "__init__.py").exists():
                created.add(package)
    return sorted(created)


def names_given_elsewhere(init: str) -> set[str]:
    """The names the text of an ``__init__.py`` binds to something that is not a module of its own package."""
    names = set()
    for node in ast.parse(init).body:
        if isinstance(node, ast.ImportFrom) and not (node.level == 1 and node.module is None):
            names |= {alias.asname or alias.name for alias in node.names}
        elif isinstance(node, ast.FunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names |= {target.id for target in node.targets if isinstance(target, ast.Name)}
    return names


def refusal(root: Path, moves: dict[str, str], package_docs: dict[str, str]) -> str:
    """Why the moves cannot be made, or an empty string."""
    for old, new in moves.items():
        there = (root / f"{module_path(old)}.py").is_file() or (root / module_path(old) / "__init__.py").is_file()
        if not there:
            return f"no module {old}"
        if old.split(".")[-1] != new.split(".")[-1]:
            return f"{old} -> {new}: a module keeps its name"
        if new.startswith(f"{old}."):
            return f"{old} cannot move inside itself"
        twice = [other for other in moves if other != old and (f"{new}.".startswith(f"{other}."))]
        nested = [other for other in moves if other != old and old.startswith(f"{other}.")]
        if twice or nested:
            return f"{old} would move twice: {(twice or nested)[0]} moves too"
        if (root / f"{module_path(new)}.py").exists() or (root / module_path(new)).exists():
            return f"{new} is already there"
        package, _, stem = old.rpartition(".")
        if stem in names_given_elsewhere((root / module_path(package) / "__init__.py").read_text(encoding="utf-8")):
            return f"{package} gives the name {stem} to something else: an import of it from there cannot be followed"
    missing = [package for package in new_packages(root, moves) if package not in package_docs]
    return f"the new package {missing[0]} needs its docstring (--doc)" if missing else ""


def tracked_text_files(root: Path) -> list[str]:
    """The tracked files a move may rewrite: text, and not one of LEFT_ALONE."""
    listed = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=True).stdout
    return [
        path
        for path in listed.splitlines()
        if (Path(path).suffix in TEXT_SUFFIXES or Path(path).name in TEXT_NAMES) and not path.startswith(LEFT_ALONE)
    ]


def text_after(path: str, text: str, moves: dict[str, str]) -> str:
    """The text of the file ``path`` after the moves."""
    if path.endswith(".py") and path.startswith(PYTHON_FOLDERS):
        with contextlib.suppress(SyntaxError):  # a file a test keeps that is not Python on purpose: its text only
            text = rewritten_imports(text, module_of(path), moves)
    return rewritten_text(text, moves)


def lines_matching(pattern: re.Pattern, path: str, text: str) -> list[str]:
    """ "path:line: match" for each match of ``pattern`` in ``text``."""
    return [
        f"{path}:{number}: {match.group()}"
        for number, line in enumerate(text.split("\n"), start=1)
        for match in pattern.finditer(line)
    ]


def bare_names(moves: dict[str, str], texts: dict[str, str]) -> list[str]:
    """ "path:line: name.py" where ``texts`` (path -> text) name a moved module's file without its folder."""
    stems = [new.split(".")[-1] for new in moves.values() if f"{module_path(new)}.py" in texts]
    if not stems:
        return []
    named_alone = re.compile(rf"(?<![\w/.-])(?:{'|'.join(map(re.escape, stems))})\.py(?!\w)")
    return [found for path in sorted(texts) for found in lines_matching(named_alone, path, texts[path])]


def old_paths(moves: dict[str, str], texts: dict[str, str]) -> list[str]:
    """ "path:line: what is written" where ``texts``, rewritten, still give a moved module its old path.

    Two forms the rules leave: the path, then a dot and a name (``yard/gate_alerts.alerts``), which a file beside the
    module is written like (``yard/gate_alerts.css``); an import that is no statement of its file (``from xerscope.yard
    import gate_alerts`` in a string, in an example of the documentation).
    """
    paths = [as_written(old, new)[0].replace(".", "/") for old, new in moves.items()]
    forms = [rf"(?<![\w.-])(?:{'|'.join(map(re.escape, paths))})(?![\w/-])[\w.]*"]
    for old in moves:
        package, _, name = old.rpartition(".")
        forms.append(rf"\bfrom {re.escape(package)} import [\w, ]*\b{re.escape(name)}\b")
    left = re.compile("|".join(forms))
    return [found for path in sorted(texts) for found in lines_matching(left, path, texts[path])]


def git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(root), *arguments], check=True)


def move_files(root: Path, moves: dict[str, str]) -> None:
    """``git mv`` each module (a file) or package (a folder) to its new place."""
    for old, new in moves.items():
        suffix = ".py" if (root / f"{module_path(old)}.py").is_file() else ""
        (root / module_path(new)).parent.mkdir(parents=True, exist_ok=True)
        git(root, "mv", f"{module_path(old)}{suffix}", f"{module_path(new)}{suffix}")


def move(root: Path, moves: dict[str, str], package_docs: dict[str, str]) -> Report:
    """Make ``moves`` (dotted names, old to new) in the repository at ``root``; MoveError before any change."""
    reason = refusal(root, moves, package_docs)
    if reason:
        raise MoveError(reason)
    before = {path: (root / path).read_text(encoding="utf-8") for path in tracked_text_files(root)}
    after = {path_after(path, moves): text_after(path, text, moves) for path, text in before.items()}
    anchors: dict[str, str] = {}
    for path, text in before.items():
        if path.endswith(".md"):
            anchors |= moved_anchors(text, after[path_after(path, moves)])
    after = {path: with_anchors(text, anchors) for path, text in after.items()}
    to_write = {
        f"{module_path(package)}/__init__.py": f'"""{package_docs[package]}"""\n'
        for package in new_packages(root, moves)
    }
    report = Report()
    for path, text in before.items():
        now = path_after(path, moves)
        if now != path:
            report.moved.append(now)
        elif after[now] != text:
            report.rewritten.append(now)
        if after[now] != text:
            to_write[now] = after[now]
    move_files(root, moves)
    for path, text in to_write.items():
        (root / path).write_text(text, encoding="utf-8")
        git(root, "add", path)
    report.bare_names = bare_names(moves, after)
    report.old_paths = old_paths(moves, after)
    reads_its_path = re.compile("__file__")
    report.reads_its_own_path = [
        found.rsplit(": ", 1)[0]
        for path in sorted(report.moved)
        for found in lines_matching(reads_its_path, path, after[path])
    ]
    return report


def summary(report: Report) -> str:
    """What was done and what is left to read, as the lines the command prints."""
    lines = [f"moved {len(report.moved)} file(s), rewrote {len(report.rewritten)} other(s)"]
    if report.bare_names:
        lines += ["", "A file named without its folder, to read by hand:", *report.bare_names]
    if report.old_paths:
        lines += ["", "An old path still written, in a form this script leaves, to read by hand:", *report.old_paths]
    if report.reads_its_own_path:
        lines += ["", "A moved module reads its own path, which changed:", *report.reads_its_own_path]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "moves", nargs="+", metavar="old=new", help="a module or package below xerscope, before and after"
    )
    parser.add_argument(
        "--doc", action="append", default=[], metavar="package=docstring", help="for a package the move creates"
    )
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository to work in (default: this one)")
    arguments = parser.parse_args(argv)
    moves = {f"{TOP}.{old}": f"{TOP}.{new}" for old, new in (pair.split("=", 1) for pair in arguments.moves)}
    docs = {f"{TOP}.{package}": text for package, text in (pair.split("=", 1) for pair in arguments.doc)}
    try:
        report = move(arguments.root, moves, docs)
    except MoveError as error:
        print(f"not moved: {error}", file=sys.stderr)
        return 1
    print(summary(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
