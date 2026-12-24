"""No name of src/ that nothing in src/ reads: what vulture (CONTRIBUTING.md, Verification) cannot see.

vulture compares bare names: ``COLS`` of one module counts as used as soon as another module reads its own
``COLS``. Here each read is traced to the module that defines the name, through the imports.
"""

import ast
from pathlib import Path
from typing import NamedTuple

import pytest

SRC = Path(__file__).parents[1] / "src" / "xerscope"
WHITELIST = Path(__file__).with_name("vulture_whitelist.py")

pytestmark = pytest.mark.oracle("property")


class Name(NamedTuple):
    """A name at the top level of a module: ``Name("xerscope.store", "SnapshotStore")``."""

    module: str
    name: str


class Module:
    """The names a module defines and imports, read from its source."""

    def __init__(self, dotted: str, text: str, is_package: bool = False):
        self.dotted = dotted
        self.package = dotted.split(".") if is_package else dotted.split(".")[:-1]
        self.tree = ast.parse(text)
        self.defined = {name: node for node in self.tree.body for name in _names_defined(node)}
        self.imported = {}  # name in this module -> what it stands for
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module != "__future__":
                self.imported |= {
                    alias.asname or alias.name: Name(self._source(node), alias.name) for alias in node.names
                }

    def _source(self, node: ast.ImportFrom) -> str:
        """The module a ``from ... import`` reads, absolute."""
        parents = self.package[: len(self.package) - node.level + 1] if node.level else []
        return ".".join([*parents, *filter(None, [node.module])])


def _names_defined(node: ast.stmt) -> list[str]:
    """The names a top-level statement defines; none for a rule, called through RULES (``@rule``)."""
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        is_rule = any(ast.unparse(decorator).startswith("rule(") for decorator in node.decorator_list)
        return [] if is_rule else [node.name]
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return [part.id for target in targets for part in ast.walk(target) if isinstance(part, ast.Name)]
    return []


def _modules() -> dict[str, Module]:
    """Every module of src/xerscope by its dotted name."""
    found = {}
    for path in SRC.rglob("*.py"):
        parts = ["xerscope", *path.relative_to(SRC).with_suffix("").parts]
        is_package = parts[-1] == "__init__"
        dotted = ".".join(parts[:-1] if is_package else parts)
        found[dotted] = Module(dotted, path.read_text(encoding="utf-8"), is_package)
    return found


def _definition(read: Name, modules: dict[str, Module]) -> Name:
    """Where a name is defined, followed through the packages that import it again."""
    module = modules.get(read.module)
    while module and read.name not in module.defined and read.name in module.imported:
        read = module.imported[read.name]
        module = modules.get(read.module)
    return read


def _names_read(module: Module, statement: ast.stmt) -> set[Name]:
    """The names a top-level statement reads, alone (``COLS``) or through a module (``evm.COLS``)."""
    found = set()
    for node in ast.walk(statement):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            found.add(Name(module.dotted, node.id))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in module.imported:
            package, name = module.imported[node.value.id]
            found.add(Name(f"{package}.{name}", node.attr))
    return found


def unread_names(modules: dict[str, Module]) -> set[Name]:
    """The names defined at the top level of a module that no other statement reads."""
    read = set()
    for module in modules.values():
        for statement in module.tree.body:
            own = {Name(module.dotted, name) for name in _names_defined(statement)}
            read |= {_definition(name, modules) for name in _names_read(module, statement)} - own
    defined = {Name(module.dotted, name) for module in modules.values() for name in module.defined}
    return {name for name in defined - read if not name.name.startswith("__")}


def _whitelisted() -> set[str]:
    """The names used outside src/, each with its reason in the whitelist."""
    return {node.id for node in ast.walk(ast.parse(WHITELIST.read_text("utf-8"))) if isinstance(node, ast.Name)}


def test_every_name_of_src_is_read_in_src():
    assert {name for name in unread_names(_modules()) if name.name not in _whitelisted()} == set()


def test_a_name_is_traced_to_the_module_that_defines_it():
    """``b.COLS`` is read, ``a.COLS`` is not, which vulture cannot tell; a function only it calls is unread."""
    modules = {
        "x.a": Module("x.a", "COLS = [1]\ndef again():\n    return again()\n"),
        "x.b": Module("x.b", "COLS = [2]\n"),
        "x": Module("x", "from .b import COLS\n", is_package=True),
        "x.page": Module("x.page", "from x import COLS\nprint(COLS)\n"),
    }
    assert unread_names(modules) == {Name("x.a", "COLS"), Name("x.a", "again")}
