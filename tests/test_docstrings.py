"""Docstring standard of src/xerscope (CONTRIBUTING.md, Docstrings): what ruff does not check.

ruff checks the PEP 257 form (job lint). Here: a function or class docstring holds at most
MAX_LINES lines, the debt recorded in pyproject.toml only shrinks, and a name or a file a
docstring cites exists.
"""

import ast
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]
SRC = ROOT / "src" / "xerscope"
MAX_LINES = 12
# Docstrings over MAX_LINES on main at f98589e. An entry goes when its docstring is shortened
# (a worked example moves to docs/, next to the test that proves its values); none is added.
LONG = {
    "analysis/schedule/cpm.py:Recalculation.backward",
    "analysis/schedule/cpm.py:Recalculation.expected_finish",
    "analysis/schedule/cpm.py:Recalculation.floats",
    "analysis/schedule/cpm.py:Recalculation.forward",
    "analysis/schedule/cpm.py:Recalculation.level_of_effort",
    "analysis/schedule/cpm.py:Recalculation.pred_bounds",
    "analysis/schedule/cpm.py:Recalculation.rsrc_early",
    "analysis/schedule/cpm.py:_late",
    "analysis/schedule/cpm.py:schedule",
    "analysis/quality/dcma/fourteen_point.py:dcma_11_missed_tasks",
    "analysis/quality/dcma/fourteen_point.py:dcma_13_cpli",
    "analysis/quality/dcma/fourteen_point.py:dcma_14_bei",
    "analysis/quality/decm/schedule_metrics.py:decm_06a212a_out_of_sequence",
    "analysis/quality/decm/schedule_metrics.py:decm_06a506b_forecast_dates_before_status_date",
    "analysis/quality/decm/schedule_metrics.py:decm_06a506c_riding_status_date",
    "analysis/against_baseline/evm.py:pv_labor_check",
    "analysis/against_baseline/evm.py:pv_p6_comparison",
    "analysis/quality/integrity.py:int_08_unsatisfied_relationships",
    "analysis/quality/p6/check_schedule.py:p6_16_dangling_start",
    "analysis/quality/p6/check_schedule.py:p6_17_dangling_finish",
    "viz/charts.py:build_mta",
    "xer/calendar.py:TimeAxis",
}
MAX_DEBT = 239  # (file, rule) pairs of [tool.ruff.lint.per-file-ignores] under src/


def _docstrings(tree: ast.AST, prefix: str = ""):
    """Yield (qualified name, docstring line count) of every function and class of ``tree``."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            name = f"{prefix}{node.name}"
            text = ast.get_docstring(node)
            if text:
                yield name, len(text.splitlines())
            yield from _docstrings(node, f"{name}.")
        else:
            yield from _docstrings(node, prefix)


def over_limit() -> set[str]:
    found = set()
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found |= {
            f"{path.relative_to(SRC).as_posix()}:{name}" for name, lines in _docstrings(tree) if lines > MAX_LINES
        }
    return found


def test_no_new_docstring_over_the_limit():
    new = over_limit() - LONG
    assert not new, f"docstrings over {MAX_LINES} lines: {sorted(new)}"


def test_listed_long_docstrings_are_still_long():
    """A shortened docstring leaves LONG, so that it cannot grow back unseen."""
    gone = LONG - over_limit()
    assert not gone, f"no longer over {MAX_LINES} lines, remove from LONG: {sorted(gone)}"


def test_docstring_debt_only_shrinks():
    ignores = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["ruff"]["lint"][
        "per-file-ignores"
    ]
    debt = {(path, rule) for path, rules in ignores.items() if path.startswith("src/") for rule in rules}
    assert all(rule.startswith("D") for _, rule in debt), "src/ entries hold docstring rules only"
    assert all((ROOT / path).is_file() for path, _ in debt), "an entry names a file that is gone"
    assert len(debt) <= MAX_DEBT, f"{len(debt)} (file, rule) pairs, {MAX_DEBT} allowed: the debt only shrinks"
    assert len(debt) == MAX_DEBT, f"{len(debt)} (file, rule) pairs: lower MAX_DEBT from {MAX_DEBT}"


def _cited(text: str) -> tuple[set[str], set[str]]:
    """Return the code names (between double backquotes) and the repository paths ``text`` cites."""
    names = {ref for ref in re.findall(r"``([^`]+)``", text) if re.fullmatch(r"[A-Za-z_][\w.]*", ref)}
    paths = set(re.findall(r"\b((?:tests|docs|scripts|src)/[\w./-]+\.(?:py|md|toml|json))", text))
    return names, paths


def _names_of_the_code() -> set[str]:
    """Return every name src/xerscope defines or uses: modules, functions, variables, attributes, keys."""
    names: set[str] = set()
    for path in SRC.rglob("*.py"):
        names.update(path.relative_to(SRC).with_suffix("").parts)
        names.add(path.name)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                names.add(node.name)
            elif isinstance(node, ast.Name):
                names.add(node.id)
            elif isinstance(node, ast.arg | ast.keyword) and node.arg:
                names.add(node.arg)
            elif isinstance(node, ast.Attribute):
                names.add(node.attr)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                names.add(node.value)
    return names


def test_docstrings_cite_names_and_files_that_exist():
    """A name between double backquotes is a name of xerscope, a cited path a file of the repository.

    A renamed function, or a moved file, fails here until the docstrings that cite it follow.
    Another library's class is cited in plain text, with the library and its version.
    """
    known = _names_of_the_code()
    lost = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                continue
            names, paths = _cited(ast.get_docstring(node) or "")
            where = f"{path.relative_to(SRC).as_posix()}:{getattr(node, 'name', '<module>')}"
            lost += [
                f"{where}: ``{ref}``" for ref in sorted(names) if ref not in known and not set(ref.split(".")) <= known
            ]
            lost += [f"{where}: {ref}" for ref in sorted(paths) if not (ROOT / ref).exists()]
    assert not lost, "cited in a docstring, not found:\n" + "\n".join(lost)
