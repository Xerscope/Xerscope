"""Tests without an oracle marker are a debt that only shrinks (docs/adr/0008, Oracle marker).

ADR-0008: "The marker is not yet on every test; the report shows how many remain unmarked"
and "Many tests do not yet carry the marker; the report counts them, nothing enforces it."
Here the count is held: a new test carries ``@pytest.mark.oracle(kind)``, on itself, on its
class or in the ``pytestmark`` of its module.
"""

import ast
from collections import Counter
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
# Test functions without a marker on main at 43d5c06. Lowered when tests are marked, never raised.
MAX_UNMARKED = 1495


def has_oracle_mark(expressions: list[ast.expr]) -> bool:
    """Tell whether one of ``expressions`` (decorators, or a ``pytestmark`` value) names the oracle marker."""
    return any(
        isinstance(node, ast.Attribute) and node.attr == "oracle"
        for expression in expressions
        for node in ast.walk(expression)
    )


def is_pytestmark_assignment(statement: ast.stmt) -> bool:
    """Tell whether ``statement`` assigns to the name ``pytestmark``."""
    if not isinstance(statement, ast.Assign):
        return False
    return any(isinstance(target, ast.Name) and target.id == "pytestmark" for target in statement.targets)


def has_pytestmark_oracle(body: list[ast.stmt]) -> bool:
    """Tell whether ``body`` (of a module or a class) assigns an oracle marker to ``pytestmark``."""
    return has_oracle_mark([statement.value for statement in body if is_pytestmark_assignment(statement)])


def unmarked_in(body: list[ast.stmt]) -> list[str]:
    """Return the names of the test functions directly in ``body`` that no decorator marks."""
    return [
        statement.name
        for statement in body
        if isinstance(statement, FUNCTIONS)
        and statement.name.startswith("test_")
        and not has_oracle_mark(statement.decorator_list)
    ]


def unmarked_tests(source: str) -> list[str]:
    """Return the test functions and methods of ``source`` that carry no oracle marker at any level."""
    module = ast.parse(source)
    if has_pytestmark_oracle(module.body):
        return []
    unmarked = unmarked_in(module.body)
    for statement in module.body:
        if not isinstance(statement, ast.ClassDef) or not statement.name.startswith("Test"):
            continue
        if not has_oracle_mark(statement.decorator_list) and not has_pytestmark_oracle(statement.body):
            unmarked += [f"{statement.name}.{name}" for name in unmarked_in(statement.body)]
    return unmarked


def unmarked_by_file() -> Counter:
    """Return the number of unmarked tests of every test_*.py file under tests/ that has one."""
    found = Counter()
    for path in sorted(TESTS.rglob("test_*.py")):
        found[path.relative_to(TESTS).as_posix()] = len(unmarked_tests(path.read_text(encoding="utf-8")))
    return +found


@pytest.mark.oracle("property")
def test_unmarked_tests_only_shrink():
    """The count equals MAX_UNMARKED: above, a new test has no marker; below, the ceiling comes down."""
    by_file = unmarked_by_file()
    count = sum(by_file.values())
    per_file = "\n".join(f"  {count_of_file:4d} {file}" for file, count_of_file in sorted(by_file.items()))
    assert count <= MAX_UNMARKED, (
        f"{count} tests without an oracle marker, {MAX_UNMARKED} allowed: mark the new test with its "
        f"oracle kind, @pytest.mark.oracle(kind), kind one of ORACLE_KINDS (tests/conftest.py). "
        f"Count per file:\n{per_file}"
    )
    assert count == MAX_UNMARKED, f"{count} tests without an oracle marker: lower MAX_UNMARKED from {MAX_UNMARKED}"
