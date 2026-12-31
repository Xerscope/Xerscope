"""The "Never in" column of CONTRIBUTING.md (Where a change goes), read in the code of src/xerscope.

Five rows of that table can be checked without running anything: no branch on a standard's
identity, no join of two files on ``task_id``, no hours-to-days division outside
xer/calendar/, no calculation and no chart built in a page, no fixed card help or section
caption written in the app.
"""

import ast
from collections import Counter
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src" / "xerscope"
VIEWS = SRC / "app" / "views"

STANDARD_NAMES = {"standard", "standard_id"}
JOIN_METHODS = {"merge", "join"}
JOIN_KEYS = {"on", "left_on", "right_on"}
# Joins on ``task_id`` across two files. ``task_id`` is renumbered when a project is copied or
# re-imported, so two files are matched on ``task_code`` (xer/model.py). An entry is a join whose
# purpose is that very renumbering; none is added for a join that could use ``task_code``.
TWO_FILE_JOINS_ON_TASK_ID = {
    (
        "analysis/updates/progress/renumbering.py",
        "_renumbered_by_task_id",
    ),  # task_id that changed code between two files
}
# Divisions by ``hours_per_day`` outside xer/calendar/ on main at 43d5c06. A count only goes
# down: the division moves to ``calendar.hours_to_days``, which rounds the same way everywhere.
MAX_BARE_DIVISIONS = {
    "analysis/schedule/cpm/critical_path_test.py": 1,
    "analysis/quality/dcma/fourteen_point.py": 1,
    "analysis/against_baseline/evm/plan_reached.py": 1,
    "analysis/updates/forensics/finish_holder.py": 1,
}
CALCULATIONS = {"groupby", "agg", "cumsum", "pivot_table"}
PLOTTING_LIBRARIES = {"plotly", "altair", "matplotlib"}


def modules(folder=SRC):
    """(path relative to src/xerscope, parsed tree) of every Python file under ``folder``."""
    for path in sorted(folder.rglob("*.py")):
        yield path.relative_to(SRC).as_posix(), ast.parse(path.read_text(encoding="utf-8"))


def last_name(node):
    """The last name of ``a.b.name`` or ``name``; an empty string for any other expression."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def is_standard_identity(node):
    """Whether the expression is a standard or its identifier: ``standard``, ``x.standard_id``, ``standard.id``."""
    if last_name(node) in STANDARD_NAMES:
        return True
    return isinstance(node, ast.Attribute) and node.attr in {"id", "name"} and last_name(node.value) in STANDARD_NAMES


def is_literal_collection(node):
    """Whether the expression is a tuple, a list or a set written out: ``("P6", "DCMA")``."""
    return isinstance(node, ast.Tuple | ast.List | ast.Set)


def is_identity_test(left, operator, right):
    """Whether ``left operator right`` tests which standard it is: ``standard_id == "P6"``, ``standard.id in ("P6",)``.

    ``standard is None`` (no standard chosen) and ``standard.id in found`` (a duplicate among loaded
    files) are not: they name no standard.
    """
    if isinstance(operator, ast.Eq | ast.NotEq):
        return is_standard_identity(left) or is_standard_identity(right)
    if isinstance(operator, ast.In | ast.NotIn):
        return is_standard_identity(left) and is_literal_collection(right)
    return False


def is_branch_on_a_standard(node):
    """Whether the node compares a standard's identity with a value written in the code."""
    if not isinstance(node, ast.Compare):
        return False
    lefts = [node.left, *node.comparators[:-1]]
    return any(is_identity_test(*test) for test in zip(lefts, node.ops, node.comparators, strict=True))


def branches_on_a_standard():
    """``file:line`` of every comparison of a standard's identity in src/xerscope."""
    found = []
    for name, tree in modules():
        found += [f"{name}:{node.lineno}" for node in ast.walk(tree) if is_branch_on_a_standard(node)]
    return found


@pytest.mark.oracle("property")
def test_no_code_branches_on_the_identity_of_a_standard():
    found = branches_on_a_standard()
    assert not found, (
        f"a rule for one standard is a parameterised @rule in analysis/quality/rules.py, not a branch: {found}"
    )


def text_constants(node):
    """Every string written in the expression: ``"task_id"`` gives one, ``["proj_id", "task_id"]`` two."""
    return {part.value for part in ast.walk(node) if isinstance(part, ast.Constant) and isinstance(part.value, str)}


def is_join_on_task_id(node):
    """Whether the node is a ``.merge(...)`` or ``.join(...)`` call keyed on the literal ``task_id``."""
    if not isinstance(node, ast.Call) or last_name(node.func) not in JOIN_METHODS:
        return False
    keys = [keyword.value for keyword in node.keywords if keyword.arg in JOIN_KEYS]
    return any("task_id" in text_constants(key) for key in keys)


def function_of_each_node(tree):
    """node -> name of the innermost function that holds it (nodes at module level are absent)."""
    holder = {}
    for function in ast.walk(tree):  # outer functions come first, so an inner one overwrites
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            holder.update(dict.fromkeys(ast.walk(function), function.name))
    return holder


def joins_on_task_id():
    """(file, function) of every join keyed on ``task_id`` in src/xerscope."""
    found = set()
    for name, tree in modules():
        holder = function_of_each_node(tree)
        found |= {(name, holder.get(node, "<module>")) for node in ast.walk(tree) if is_join_on_task_id(node)}
    return found


@pytest.mark.oracle("property")
def test_two_files_are_joined_on_task_id_only_where_listed():
    found = joins_on_task_id()
    new = found - TWO_FILE_JOINS_ON_TASK_ID
    assert not new, f"task_id changes between two files, join on task_code (xer/model.py): {sorted(new)}"
    gone = TWO_FILE_JOINS_ON_TASK_ID - found
    assert not gone, f"no longer joins on task_id, remove from TWO_FILE_JOINS_ON_TASK_ID: {sorted(gone)}"


def is_division_by_hours_per_day(node):
    """Whether the node is ``... / hours_per_day`` or ``... / x.hours_per_day``."""
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
        return False
    return last_name(node.right) == "hours_per_day"


def bare_divisions():
    """file -> number of divisions by ``hours_per_day``, xer/calendar/ left out."""
    counts = Counter()
    for name, tree in modules():
        if not name.startswith("xer/calendar/"):
            counts[name] = sum(is_division_by_hours_per_day(node) for node in ast.walk(tree))
    return {name: count for name, count in counts.items() if count}


@pytest.mark.oracle("property")
def test_hours_become_days_through_the_calendar():
    counts = bare_divisions()
    over = {name: count for name, count in counts.items() if count > MAX_BARE_DIVISIONS.get(name, 0)}
    assert not over, f"use calendar.hours_to_days (xer/calendar/), not `/ hours_per_day`: {over}"
    under = {name: ceiling for name, ceiling in MAX_BARE_DIVISIONS.items() if counts.get(name, 0) < ceiling}
    assert not under, f"fewer divisions than recorded, lower MAX_BARE_DIVISIONS: {under}"


def is_calculation(node):
    """Whether the node calls a method that aggregates a table (``.groupby``, ``.agg``, ...)."""
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CALCULATIONS


def imported_libraries(tree):
    """The top-level package of every import of the tree (relative imports give none)."""
    libraries = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            libraries |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            libraries.add(node.module.split(".")[0])
    return libraries


@pytest.mark.oracle("property")
def test_a_page_composes_and_does_not_compute():
    pages = dict(modules(VIEWS))
    assert pages, "no page found under app/views"
    found = []
    for name, tree in pages.items():
        found += [f"{name}:{node.lineno} .{node.func.attr}" for node in ast.walk(tree) if is_calculation(node)]
    assert not found, f"a calculation goes in analysis/, the page shows its result: {found}"


@pytest.mark.oracle("property")
def test_a_page_builds_no_chart_itself():
    found = {name: sorted(imported_libraries(tree) & PLOTTING_LIBRARIES) for name, tree in modules(VIEWS)}
    assert found, "no page found under app/views"
    importers = {name: libraries for name, libraries in found.items() if libraries}
    assert not importers, f"a chart is built in viz/, the page shows the figure: {importers}"


def is_fixed_text(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def fixed_texts_of_cards_and_sections(tree):
    """Lines of a card of a ``kpis`` list given a fixed help, or a ``section`` given a fixed caption.

    A card is (label, value, delta, help, ...): only one written in the list of the call is seen.
    """
    lines = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or not call.args:
            continue
        if last_name(call.func) == "kpis" and isinstance(call.args[0], ast.List):
            cards = [node for node in ast.walk(call.args[0]) if isinstance(node, ast.Tuple) and len(node.elts) > 3]
            lines += [card.lineno for card in cards if is_fixed_text(card.elts[0]) and is_fixed_text(card.elts[3])]
        if last_name(call.func) == "section" and len(call.args) > 1 and is_fixed_text(call.args[1]):
            lines.append(call.lineno)
    return lines


@pytest.mark.oracle("property")
def test_the_fixed_text_of_a_card_or_a_section_is_in_readings():
    found = {name: fixed_texts_of_cards_and_sections(tree) for name, tree in modules(SRC / "app")}
    assert found, "no module found under app"
    written = {name: lines for name, lines in found.items() if lines}
    assert not written, f"a fixed card help goes in readings.KPI_HELP, a section caption in SECTION_CAPTIONS: {written}"
