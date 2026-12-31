"""Every value a pull request moves in the golden file, FLOORS or a standard TOML is justified
in its description, and so is every measure it lets get worse in the fitness baseline and every
mutation share it lowers; no FLOORS value goes down and none of the test ceilings named below is
loosened.

    PR_BODY="..." python scripts/check_value_justification.py BASE_SHA

Compares the files at BASE_SHA with the working tree. Each moved value needs one line of the
description, copied from what this script prints and completed with its evidence:

    ID: old -> new — source

``old`` and ``new`` are written as JSON (``absent`` for a value added or removed). Prose fields
of a standard (name, description, source) are not values. In tests/fitness_baseline.json only a
measure that gets worse needs a line (a count or a maximum that goes up, a maintainability rank
that drops, as scripts/fitness.py reads them): an improvement is free. A new module needs one only
where it breaks fitness.py's rule for a new module, and a measure that leaves the baseline needs one
while its module is still in src/xerscope. FLOORS is bound once. In tests/mutation_baseline.json
only a share of killed mutants that falls, or a module removed, needs a line, as scripts/mutation.py
compares them. CEILINGS, MAX_NESTING, MAX_UNMARKED, MAX_DEBT, MAX_LINES, FOLDER_LIMIT and LONG of the
tests take no line: a rise, a removed ceiling or an added docstring fails. The tables of allowances
(MAX_BARE_DIVISIONS, CROWDED) are not read. Standard library only: the CI job runs it without
installing the project.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tomllib

GOLDEN = "tests/golden/standards.json"
FLOORS_FILE = "tests/test_p6_heldout.py"
STANDARDS_DIR = "src/xerscope/standards/"
PROSE = frozenset({"name", "description", "source"})
ABSENT = "absent"
PLACEHOLDER = "<source>"  # in each printed line, for the author to replace
FITNESS = "tests/fitness_baseline.json"
MUTATION = "tests/mutation_baseline.json"
DOCSTRINGS = "tests/test_docstrings.py"
# the numbers and tables of numbers each of these test files never raises
CEILING_NAMES = {
    "tests/test_readable_code.py": ("CEILINGS", "MAX_NESTING"),
    "tests/test_oracle_marker_ceiling.py": ("MAX_UNMARKED",),
    DOCSTRINGS: ("MAX_DEBT", "MAX_LINES"),
    "tests/test_architecture.py": ("FOLDER_LIMIT",),
}
# as scripts/fitness.py: measures it reports without checking, and the order of the ranks
FITNESS_UNCHECKED = frozenset({"mi", "near_clones", "import_contracts"})
RANKS = "ABC"
LIMIT = 15
MAXIMA = frozenset({"cc_max", "cognitive_max"})
SOURCE_DIR = "src/xerscope"
# the dict methods that change it
DICT_MUTATORS = frozenset({"update", "pop", "popitem", "setdefault", "clear", "__setitem__", "__delitem__", "__ior__"})


def _show(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _leaves(node, prefix: str, sep: str = "/") -> dict[str, str]:
    """{path: JSON text} of every non-dict value under ``node``; a list is one value."""
    if not isinstance(node, dict):
        return {prefix: _show(node)}
    out = {}
    for key, value in node.items():
        out |= _leaves(value, f"{prefix}{sep}{key}" if prefix else str(key), sep)
    return out


def golden_values(text: str | None) -> dict[str, str]:
    """Values of tests/golden/standards.json, by path: ``demo/<file>/DCMA/DCMA-01/value``."""
    return _leaves(json.loads(text), "") if text else {}


def standard_values(stem: str, text: str | None) -> dict[str, str]:
    """Values of a standard TOML, by ``<file stem>/<metric id>.<field>`` (``<file stem>.<field>``
    for the [standard] table); prose fields left out."""
    if not text:
        return {}
    data = tomllib.loads(text)
    out = {}
    for key, value in data.get("standard", {}).items():
        if key not in PROSE:
            out |= _leaves(value, f"{stem}.{key}", ".")
    for metric in data.get("metric", []):
        for key, value in metric.items():
            if key not in PROSE and key != "id":
                out |= _leaves(value, f"{stem}/{metric['id']}.{key}", ".")
    return out


def literal(text: str | None, name: str):
    """The literal ``name`` is assigned at the top level of the Python source ``text``; None without one."""
    for node in ast.parse(text or "").body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    return None


def floors(text: str | None) -> dict[str, float]:
    """The FLOORS dict literal of tests/test_p6_heldout.py."""
    return literal(text, "FLOORS") or {}


def ceilings(path: str, text: str | None) -> dict[str, int]:
    """The ceilings the test file ``path`` holds, by ``CEILINGS/<counter>`` or by its name."""
    out = {}
    for name in CEILING_NAMES[path]:
        value = literal(text, name)
        if isinstance(value, dict):
            out |= {f"{name}/{key}": count for key, count in value.items()}
        elif value is not None:
            out[name] = value
    return out


def long_docstrings(text: str | None) -> set[str]:
    """The LONG set of tests/test_docstrings.py, ``path:name`` of each docstring over the limit."""
    return literal(text, "LONG") or set()


def mutation_values(text: str | None) -> dict[str, str]:
    """``killed/mutants`` of each module of the mutation baseline, by ``mutation/<module>``."""
    if not text:
        return {}
    return {f"mutation/{name}": _show(f"{row['killed']}/{row['mutants']}") for name, row in json.loads(text).items()}


def floor_values(text: str | None) -> dict[str, str]:
    return {f"FLOORS/{key}": _show(value) for key, value in floors(text).items()}


def fitness_values(text: str | None) -> dict[str, str]:
    """Checked measures of the fitness baseline, by ``fitness/<module>.<measure>`` (``fitness/global.<measure>``)."""
    if not text:
        return {}
    data = json.loads(text)
    rows = {**data.get("modules", {}), "global": data.get("global", {})}
    return {
        f"fitness/{name}.{measure}": _show(value)
        for name, row in rows.items()
        for measure, value in row.items()
        if measure not in FITNESS_UNCHECKED
    }


def _is_over_new_module_limit(measure: str, value) -> bool:
    """What a measure without a former value may hold: rank A, maxima up to 15, every count 0."""
    if measure == "mi_rank":
        return value != "A"
    return value > (LIMIT if measure in MAXIMA else 0)


def _worse(key: str, old: str, new: str, modules: frozenset[str] | set[str]) -> bool:
    """A fitness measure went the wrong way, or left the baseline while its module is still there."""
    name, measure = key.removeprefix("fitness/").rsplit(".", 1)
    if new == ABSENT:
        return name in modules
    if old == ABSENT:
        return _is_over_new_module_limit(measure, json.loads(new))
    if measure == "mi_rank":
        return RANKS.index(json.loads(new)) > RANKS.index(json.loads(old))
    return json.loads(new) > json.loads(old)


def _lower_share(old: str, new: str) -> bool:
    """A module left the mutation baseline, or its share of killed mutants fell; a new module is free."""
    if old == ABSENT or new == ABSENT:
        return new == ABSENT
    killed_before, mutants_before = map(int, json.loads(old).split("/"))
    killed_now, mutants_now = map(int, json.loads(new).split("/"))
    if not mutants_now:
        return mutants_before > 0
    # compared without a division, as scripts/mutation.py does
    return killed_now * mutants_before < killed_before * mutants_now


def moved(old: dict[str, str], new: dict[str, str]) -> list[tuple[str, str, str]]:
    """(id, old, new) of each value that differs, ``absent`` on the side that lacks it."""
    return [
        (key, old.get(key, ABSENT), new.get(key, ABSENT))
        for key in sorted(old.keys() | new.keys())
        if old.get(key) != new.get(key)
    ]


def is_source(text: str) -> bool:
    """A source names something: a letter or a digit, and the placeholder is gone."""
    return PLACEHOLDER not in text and any(character.isalnum() for character in text)


def justified(body: str) -> set[str]:
    """The ``ID: old -> new`` part of each description line that ends with ``— source`` (``is_source``);
    the template's HTML comments (its examples) do not count."""
    out = set()
    for raw in re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).splitlines():
        line = re.sub(r"^\s*(?:[-*]\s+)?", "", raw).strip()
        match = re.fullmatch(r"(.+? -> .+?)\s+—\s+(\S.*)", line)
        if match and is_source(match.group(2)):
            out.add(match.group(1))
    return out


def floor_bindings(text: str | None) -> int:
    """How many places of the Python source bind FLOORS, write into it or take a method that changes it."""

    def is_floors(node) -> bool:
        return isinstance(node, ast.Name) and node.id == "FLOORS"

    count = 0
    for node in ast.walk(ast.parse(text or "")):
        if is_floors(node) or (isinstance(node, ast.Subscript) and is_floors(node.value)):
            count += not isinstance(node.ctx, ast.Load)
        elif isinstance(node, ast.Attribute) and is_floors(node.value):
            count += node.attr in DICT_MUTATORS
    return count


def lowered_floors(old_text: str | None, new_text: str | None) -> list[str]:
    """FLOORS entries lower at the head than at the base, or removed."""
    old, new = floors(old_text), floors(new_text)
    out = []
    for key in sorted(old):
        if key not in new:
            out.append(f"FLOORS/{key}: {old[key]} removed")
        elif new[key] < old[key]:
            out.append(f"FLOORS/{key}: {old[key]} -> {new[key]} lowered")
    return out


def raised_ceilings(path: str, old_text: str | None, new_text: str | None) -> list[str]:
    """Ceilings of the test file ``path`` higher at the head than at the base, or removed."""
    old, new = ceilings(path, old_text), ceilings(path, new_text)
    out = []
    for key in sorted(old):
        if key not in new:
            out.append(f"{path}: {key}: {old[key]} removed")
        elif new[key] > old[key]:
            out.append(f"{path}: {key}: {old[key]} -> {new[key]} raised")
    return out


def added_long_docstrings(old_text: str | None, new_text: str | None) -> list[str]:
    """Entries LONG gains. An entry whose function left under another path is the same one, its module moved."""
    old, new = long_docstrings(old_text), long_docstrings(new_text)
    moved_names = {entry.partition(":")[2] for entry in old - new}
    return [
        f"{DOCSTRINGS}: LONG: {entry} added"
        for entry in sorted(new - old)
        if entry.partition(":")[2] not in moved_names
    ]


def values(path: str, text: str | None) -> dict[str, str]:
    if path == GOLDEN:
        return golden_values(text)
    if path == FLOORS_FILE:
        return floor_values(text)
    if path == FITNESS:
        return fitness_values(text)
    if path == MUTATION:
        return mutation_values(text)
    return standard_values(path.removeprefix(STANDARDS_DIR).removesuffix(".toml"), text)


def is_free(path: str, key: str, old: str, new: str, modules: frozenset[str] | set[str]) -> bool:
    """A baseline moved the right way needs no line; every other moved value needs one."""
    if path == FITNESS:
        return not _worse(key, old, new, modules)
    if path == MUTATION:
        return not _lower_share(old, new)
    return False


def check(
    files: dict[str, tuple[str | None, str | None]], body: str, modules: frozenset[str] | set[str] = frozenset()
) -> tuple[list[str], list[str]]:
    """(loosened ratchets, missing justification lines) for ``{path: (base text, head text)}``,
    None standing for a file absent on that side. ``modules`` are those of src/xerscope at the head.
    No line lifts a loosened ratchet."""
    loosened = lowered_floors(*files.get(FLOORS_FILE, (None, None)))
    if floor_bindings(files.get(FLOORS_FILE, (None, None))[1]) > 1:
        loosened.append("FLOORS: bound or changed in more than one place")
    loosened += added_long_docstrings(*files.get(DOCSTRINGS, (None, None)))
    done = justified(body)
    missing = []
    for path, (old_text, new_text) in sorted(files.items()):
        if path in CEILING_NAMES:
            loosened += raised_ceilings(path, old_text, new_text)
            continue
        for key, old, new in moved(values(path, old_text), values(path, new_text)):
            if not is_free(path, key, old, new, modules) and f"{key}: {old} -> {new}" not in done:
                missing.append(f"{key}: {old} -> {new} — {PLACEHOLDER}")
    return loosened, missing


def _git(*args: str) -> str | None:
    run = subprocess.run(["git", *args], check=False, capture_output=True, text=True, encoding="utf-8")
    return run.stdout if run.returncode == 0 else None


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def source_modules() -> set[str]:
    """The modules of src/xerscope in the working tree, as the fitness baseline names them."""
    found = set()
    for folder, _, names in os.walk(SOURCE_DIR):
        for name in names:
            if name.endswith(".py"):
                found.add(os.path.relpath(os.path.join(folder, name), SOURCE_DIR).replace(os.sep, "/"))
    return found


def watched(base: str) -> dict[str, tuple[str | None, str | None]]:
    """Base and head text of every watched file present on either side."""
    paths = {GOLDEN, FLOORS_FILE, FITNESS, MUTATION, *CEILING_NAMES}
    paths |= set((_git("ls-tree", "--name-only", base, STANDARDS_DIR) or "").split())
    paths |= {STANDARDS_DIR + name for name in os.listdir(STANDARDS_DIR)}
    return {p: (_git("show", f"{base}:{p}"), _read(p)) for p in paths if p.endswith((".json", ".py", ".toml"))}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    if _git("cat-file", "-e", f"{argv[1]}^{{commit}}") is None:
        print(f"base commit {argv[1]} not found (fetch it first)")
        return 2
    loosened, missing = check(watched(argv[1]), os.environ.get("PR_BODY") or "", source_modules())
    if loosened:
        print("Ratchets are never loosened (FLOORS only go up, the ceilings of the tests only down):")
        print("\n".join(loosened) + "\n")
    if missing:
        print("Values moved without a justification line. Add each line below to the pull request")
        print("description, <source> replaced by its evidence (P6 export, held-out corpus, MPXJ, standard text;")
        print("for a fitness measure or a mutation share, why it gets worse and what brings it back):\n")
        print("\n".join(missing))
    if loosened or missing:
        return 1
    print("Every moved value is justified; no ratchet loosened; no baseline worse without its line.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
