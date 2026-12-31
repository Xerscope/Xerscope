"""Read the code of xerscope as a graph: which function or class names which.

Nothing is run: the files are parsed (``ast``) and each name is followed, through the imports and the
packages that pass names on, to the function or class it stands for. ``architecture.py`` compares the
graph with docs/architecture.toml.

Not seen: a method called on a value (``snapshot.working_days()``, its type is not known here), a constant,
and a function found by its name while running (``getattr``), but for the rules, marked by ``@rule``.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from codemap import PACKAGE, module_name

# A function or a class: its module and its name. The body of a module has the name "".
Key = tuple[str, str]
FUNCTION_OR_CLASS = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


@dataclass
class CodeGraph:
    trees: dict[str, ast.Module]  # the parsed file of each module, by dotted name: "xer.parser"
    packages: set[str]  # the modules that are the __init__.py of a folder
    meanings: dict[str, dict[str, Key]] = field(default_factory=dict)  # what each name of a module stands for
    uses: dict[Key, set[Key]] = field(default_factory=dict)  # what each function, class or module body names
    rules: set[Key] = field(default_factory=set)  # the checks a standard calls by name

    def in_module(self, module: str) -> set[Key]:
        """The body of a module, its functions and its classes."""
        return {key for key in self.uses if key[0] == module}

    def reached(self, starts: set[Key]) -> set[Key]:
        """``starts``, all that they name, and what those name in turn."""
        seen = set(starts)
        waiting = list(seen)
        while waiting:
            named = self.uses[waiting.pop()] - seen
            seen |= named
            waiting += named
        return seen


def read_code(source: Path) -> CodeGraph:
    """The graph of the package found in the folder ``source``."""
    paths = {module_name(path.relative_to(source)): path for path in sorted(source.rglob("*.py"))}
    graph = CodeGraph(
        trees={module: ast.parse(path.read_text(encoding="utf-8")) for module, path in paths.items()},
        packages={module for module, path in paths.items() if path.name == "__init__.py"},
    )
    for module, tree in graph.trees.items():
        graph.meanings[module] = {**imported_meanings(graph, module), **defined_meanings(module, tree)}
        graph.rules |= {(module, node.name) for node in definitions(tree) if is_rule(node)}
    parts = {key: nodes for module, tree in graph.trees.items() for key, nodes in parts_of(module, tree).items()}
    graph.uses = {key: set() for key in parts}  # ``resolved`` looks here for what is a function or a class
    for key, nodes in parts.items():
        graph.uses[key] = {used for node in nodes for used in named_in(graph, key[0], node)}
    return graph


# --- What a file defines ---


def definitions(tree: ast.Module) -> list[FUNCTION_OR_CLASS]:
    return [node for node in tree.body if isinstance(node, FUNCTION_OR_CLASS)]


def defined_meanings(module: str, tree: ast.Module) -> dict[str, Key]:
    return {node.name: (module, node.name) for node in definitions(tree)}


def is_rule(node: FUNCTION_OR_CLASS) -> bool:
    return any(ast.unparse(decorator).split("(")[0] == "rule" for decorator in node.decorator_list)


def parts_of(module: str, tree: ast.Module) -> dict[Key, list[ast.stmt]]:
    """The statements of each function and class, and those of the module's own body under the name ""."""
    parts = {(module, node.name): [node] for node in definitions(tree)}
    parts[module, ""] = [node for node in tree.body if not isinstance(node, FUNCTION_OR_CLASS)]
    return parts


# --- What a name stands for ---


def inside(module: str, name: str) -> str:
    """The dotted name of ``name`` in a package; the root package is not written."""
    return name if module == PACKAGE else f"{module}.{name}"


def without_root(dotted: str) -> str | None:
    """``xerscope.xer.parser`` as ``xer.parser``, ``xerscope`` as itself; None for a library."""
    if dotted == PACKAGE:
        return PACKAGE
    return dotted.removeprefix(f"{PACKAGE}.") if dotted.startswith(f"{PACKAGE}.") else None


def imported_from(graph: CodeGraph, module: str, node: ast.ImportFrom) -> str | None:
    """The module that ``from ... import`` reads; None for a library."""
    if not node.level:
        return without_root(node.module)
    package = [] if module == PACKAGE else module.split(".")
    if module not in graph.packages:
        package = package[:-1]
    package = package[: len(package) - node.level + 1]
    return ".".join([*package, *filter(None, [node.module])]) or PACKAGE


def imported_meanings(graph: CodeGraph, module: str) -> dict[str, Key]:
    """What each imported name stands for, the imports written inside a function included."""
    meanings = {}
    for node in ast.walk(graph.trees[module]):
        if isinstance(node, ast.Import):
            for alias in node.names:
                read = without_root(alias.name)
                if read is not None:  # ``import xerscope.xer`` gives the name ``xerscope``, with ``as`` the module
                    meanings[alias.asname or PACKAGE] = (read if alias.asname else PACKAGE, "")
        elif isinstance(node, ast.ImportFrom):
            read = imported_from(graph, module, node)
            if read is not None:
                meanings |= {alias.asname or alias.name: (read, alias.name) for alias in node.names}
    return meanings


def resolved(graph: CodeGraph, key: Key) -> Key | None:
    """Where a name is defined, followed from package to package; None for a constant or a library's name.

    A module is given with the name "".
    """
    passed = set()
    while key not in passed:
        passed.add(key)
        module, name = key
        if not name or key in graph.uses:
            return key
        following = graph.meanings.get(module, {}).get(name)
        if following is None or following == key:  # no other meaning: a file of the folder, or a constant
            submodule = inside(module, name)
            return (submodule, "") if submodule in graph.trees else None
        key = following
    return None


# --- What a piece of code names ---


def named_in(graph: CodeGraph, module: str, root: ast.stmt) -> Iterator[Key]:
    """The functions and classes of xerscope that a statement names; an import alone names nothing."""
    for node in ast.walk(root):
        if isinstance(node, ast.Name | ast.Attribute):
            key = meaning_of(graph, module, node)
            if key is not None and key[1]:
                yield key


def meaning_of(graph: CodeGraph, module: str, node: ast.expr) -> Key | None:
    """What ``name`` or ``package.module.name`` stands for; None as soon as one step is a value."""
    if isinstance(node, ast.Name):
        key = graph.meanings[module].get(node.id)
        return None if key is None else resolved(graph, key)
    if isinstance(node, ast.Attribute):
        owner = meaning_of(graph, module, node.value)
        if owner is not None and not owner[1]:
            return resolved(graph, (owner[0], node.attr))
    return None
