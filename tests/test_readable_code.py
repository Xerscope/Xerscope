"""Readable-code rules of CONTRIBUTING.md (Reading, Names), counted over src/xerscope.

Each counter is a debt measured with ast on main at 43d5c06. A count above its ceiling fails
and shows the count of every file, so the file that grew is found; a count below fails too,
until the ceiling is lowered to it. A ceiling is never raised.
"""

import ast
import builtins
from collections import Counter
from functools import cache
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src" / "xerscope"
MAX_NESTING = 2
YES_NO_PREFIXES = ("is_", "has_", "can_")
BUILTIN_NAMES = frozenset(dir(builtins))
BLOCKS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.TryStar, ast.Match)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)

CEILINGS = {
    # Reading 2 (CONTRIBUTING.md line 80): "One level of nesting, two at most."
    "functions nested deeper than two levels": 39,
    # Names 1 (line 96): "Whole words, not letters"; `i` and `_` are let through.
    "bindings of a one-letter name": 154,
    # Names 6 (line 103): "A table is named after its rows, never `df`."
    "bindings of the name df": 5,
    # pyproject.toml, ruff rule A (line 109): "a name never hides a Python built-in".
    "names hiding a Python builtin": 4,
    # Reading 5 (line 87): "No nested comprehension".
    "comprehensions holding a comprehension": 20,
    # Reading 5 (line 87): "no chained conditional expression".
    "chained conditional expressions": 7,
    # Names 5 (line 102): "A yes/no function starts with `is_`, `has_` or `can_`."
    "yes/no functions without is_, has_ or can_": 32,
}


def bodies_under(block: ast.stmt) -> list[list[ast.stmt]]:
    """Return the statement lists one level under ``block``: body, else, finally, handlers, cases."""
    bodies = [getattr(block, field, []) for field in ("body", "orelse", "finalbody")]
    bodies += [handler.body for handler in getattr(block, "handlers", [])]
    bodies += [case.body for case in getattr(block, "cases", [])]
    return bodies


def is_elif(block: ast.stmt) -> bool:
    """Tell whether ``block`` is an ``if`` whose else part is one ``if``: an elif, which nests no deeper."""
    return isinstance(block, ast.If) and len(block.orelse) == 1 and isinstance(block.orelse[0], ast.If)


def nesting_depth(statements: list[ast.stmt], level: int = 0) -> int:
    """Return the deepest block level reached in ``statements``, inner functions and classes left out."""
    deepest = level
    for statement in statements:
        if is_elif(statement):
            deepest = max(deepest, nesting_depth(statement.body, level + 1), nesting_depth(statement.orelse, level))
        elif isinstance(statement, BLOCKS):
            deepest = max(deepest, *(nesting_depth(body, level + 1) for body in bodies_under(statement)))
    return deepest


def binding_of(node: ast.AST) -> tuple[str, int, bool] | None:
    """Return (name, line, whether it is a def or a class) when ``node`` binds a name, else None.

    Assignment, loop, comprehension and ``with`` targets, parameters (lambda included) and
    ``except ... as`` names are bindings; imports are not, their name is someone else's.
    """
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return node.id, node.lineno, False
    if isinstance(node, ast.arg):
        return node.arg, node.lineno, False
    if isinstance(node, ast.ExceptHandler) and node.name:
        return node.name, node.lineno, False
    if isinstance(node, (*FUNCTIONS, ast.ClassDef)):
        return node.name, node.lineno, True
    return None


def name_debts(name: str, is_definition: bool):
    """Yield the counters of CEILINGS that the bound ``name`` adds one to."""
    if not is_definition and len(name) == 1 and name not in ("i", "_"):
        yield "bindings of a one-letter name"
    if not is_definition and name == "df":
        yield "bindings of the name df"
    if name in BUILTIN_NAMES and not name.startswith("__"):
        yield "names hiding a Python builtin"


def is_unprefixed_yes_no(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Tell whether ``function`` is annotated ``-> bool`` and named without a yes/no prefix (dunders aside)."""
    returns_bool = isinstance(function.returns, ast.Name) and function.returns.id == "bool"
    is_dunder = function.name.startswith("__") and function.name.endswith("__")
    return returns_bool and not is_dunder and not function.name.lstrip("_").startswith(YES_NO_PREFIXES)


def has_inner_comprehension(comprehension: ast.AST) -> bool:
    """Tell whether ``comprehension`` holds another comprehension anywhere inside it."""
    return any(node is not comprehension and isinstance(node, COMPREHENSIONS) for node in ast.walk(comprehension))


def is_chained_conditional(node: ast.AST) -> bool:
    """Tell whether ``node`` is a conditional expression with another one as its value or its else part."""
    if not isinstance(node, ast.IfExp):
        return False
    return isinstance(node.body, ast.IfExp) or isinstance(node.orelse, ast.IfExp)


def shape_debts(node: ast.AST):
    """Yield the counters of CEILINGS that the shape of ``node`` adds one to."""
    if isinstance(node, FUNCTIONS):
        if nesting_depth(node.body) > MAX_NESTING:
            yield "functions nested deeper than two levels"
        if is_unprefixed_yes_no(node):
            yield "yes/no functions without is_, has_ or can_"
    elif isinstance(node, COMPREHENSIONS) and has_inner_comprehension(node):
        yield "comprehensions holding a comprehension"
    elif is_chained_conditional(node):
        yield "chained conditional expressions"


def debts(source: str):
    """Yield one counter of CEILINGS per defect of ``source``; a name bound twice on a line counts once."""
    nodes = list(ast.walk(ast.parse(source)))
    bindings = {binding_of(node) for node in nodes} - {None}
    for name, _, is_definition in sorted(bindings):
        yield from name_debts(name, is_definition)
    for node in nodes:
        yield from shape_debts(node)


@cache
def counts_by_file() -> dict[str, Counter]:
    """Return, for each counter of CEILINGS, the count of every file of src/xerscope that has one."""
    found = {counter: Counter() for counter in CEILINGS}
    for path in sorted(SRC.rglob("*.py")):
        for counter in debts(path.read_text(encoding="utf-8")):
            found[counter][path.relative_to(SRC).as_posix()] += 1
    return found


@pytest.mark.oracle("property")
@pytest.mark.parametrize("counter", CEILINGS)
def test_readability_debt_only_shrinks(counter):
    """The count equals its ceiling: above, new code broke the rule; below, the ceiling comes down."""
    by_file = counts_by_file()[counter]
    count, ceiling = sum(by_file.values()), CEILINGS[counter]
    per_file = "\n".join(f"  {count_of_file:4d} {file}" for file, count_of_file in sorted(by_file.items()))
    assert count <= ceiling, (
        f"{counter}: {count}, {ceiling} allowed (CONTRIBUTING.md, Readable code). "
        f"Rewrite the new code; the ceiling is not raised. Count per file:\n{per_file}"
    )
    assert count == ceiling, f"{counter}: {count}, lower its ceiling in CEILINGS from {ceiling} to {count}"
