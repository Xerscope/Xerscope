"""docs/engineering-standards.md holds together: each identifier is defined once, each guard it
cites exists, each enforced rule is in the matrix, each ADR it cites exists."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs" / "engineering-standards.md"
WORKFLOWS = ROOT / ".github" / "workflows"

RULE_ID = r"(?:EVD|DOM|ARC|COD|TST|SEC|SUP|PRIV|ACC|DEL|PRV|ADP|Q)-\d{2}|D\d"
GUARDED_SECTIONS = ("## 2.", "## 3.", "## 4.", "## 5.", "## 6.", "## 7.", "## 8.", "## 9.")
MATRIX_HEADING = "### 10.1"


def _sections(text):
    """Each `## ` or `### ` heading of the page with the lines under it, in order."""
    sections = []
    for line in text.splitlines():
        if line.startswith(("## ", "### ")):
            sections.append((line, []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def _cells(line):
    """The cells of one Markdown table row, stripped."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _rule_rows(text):
    """(identifier, cells, heading) for every table row whose first cell is a rule identifier."""
    rows = []
    for heading, lines in _sections(text):
        for line in lines:
            if not line.startswith("| "):
                continue
            cells = _cells(line)
            if re.fullmatch(RULE_ID, cells[0]):
                rows.append((cells[0], cells, heading))
    return rows


def _is_guarded_section(heading):
    """True for the sections whose rules must carry a guard that exists (2 to 9)."""
    return heading.startswith(GUARDED_SECTIONS)


def _guarded_rules(text):
    """(identifier, guard cell) of every rule listed as enforced, sections 2 to 9."""
    enforced = []
    current = ""
    for identifier, cells, heading in _rule_rows(text):
        if heading.startswith("## "):
            current = heading
        if _is_guarded_section(current) and len(cells) == 5:
            enforced.append((identifier, cells[4]))
    return enforced


def _section_of(text, prefix):
    """The lines under the heading that starts with prefix."""
    for heading, lines in _sections(text):
        if heading.startswith(prefix):
            return lines
    raise AssertionError(f"no section {prefix}")


def _missing_reason(reference):
    """Why a guard reference does not exist, or "" when it does."""
    if "::" in reference:
        path, name = reference.split("::")
        if not (ROOT / path).is_file():
            return f"no file {path}"
        if f"def {name}(" not in (ROOT / path).read_text(encoding="utf-8"):
            return f"no test {name} in {path}"
        return ""
    job_reference = re.fullmatch(r"([\w-]+\.yml):([\w-]+)", reference)
    if job_reference:
        workflow = WORKFLOWS / job_reference.group(1)
        if not workflow.is_file():
            return f"no workflow {job_reference.group(1)}"
        if f"\n  {job_reference.group(2)}:\n" not in workflow.read_text(encoding="utf-8"):
            return f"no job {job_reference.group(2)} in {job_reference.group(1)}"
        return ""
    if not (ROOT / reference).exists():
        return f"no path {reference}"
    return ""


def _is_path_like(reference):
    """True when a back-quoted text names a file, a test or a job rather than a code word."""
    if " " in reference:
        return False
    return "/" in reference or "::" in reference or re.fullmatch(r"[\w-]+\.yml:[\w-]+", reference) is not None


def _guard_references(guard):
    """The back-quoted files, tests and jobs of a guard cell."""
    return [reference for reference in re.findall(r"`([^`]+)`", guard) if _is_path_like(reference)]


@pytest.fixture(scope="module")
def page():
    return PAGE.read_text(encoding="utf-8")


@pytest.mark.oracle("property")
def test_each_identifier_is_defined_once(page):
    identifiers = [identifier for identifier, _, _ in _rule_rows(page)]
    repeated = sorted({identifier for identifier in identifiers if identifiers.count(identifier) > 1})
    assert identifiers and not repeated, repeated


@pytest.mark.oracle("property")
def test_each_identifier_cited_is_defined(page):
    defined = {identifier for identifier, _, _ in _rule_rows(page)}
    cited = set(re.findall(rf"\b(?:{RULE_ID})\b", page))
    assert not cited - defined, sorted(cited - defined)


@pytest.mark.oracle("property")
def test_each_enforced_rule_has_a_guard_that_exists(page):
    problems = []
    for identifier, guard in _guarded_rules(page):
        references = _guard_references(guard)
        if not references and "Review" not in guard:
            problems.append(f"{identifier}: no guard")
        problems += [f"{identifier}: {reason}" for reason in map(_missing_reason, references) if reason]
    assert not problems, "\n".join(problems)


@pytest.mark.oracle("property")
def test_each_enforced_rule_is_in_the_matrix(page):
    matrix = "\n".join(_section_of(page, MATRIX_HEADING))
    in_matrix = set(re.findall(rf"\b(?:{RULE_ID})\b", matrix))
    enforced = {identifier for identifier, _ in _guarded_rules(page)}
    assert enforced and not enforced - in_matrix, sorted(enforced - in_matrix)


@pytest.mark.oracle("property")
def test_each_guard_of_the_matrix_exists(page):
    matrix = _section_of(page, MATRIX_HEADING)
    guards = [_cells(line)[0] for line in matrix if line.startswith("| `")]
    references = [reference for guard in guards for reference in _guard_references(guard)]
    missing = [reason for reason in map(_missing_reason, references) if reason]
    assert references and not missing, missing


@pytest.mark.oracle("property")
def test_each_adr_cited_exists(page):
    numbers = set(re.findall(r"ADR-(\d{4})", page))
    missing = [number for number in sorted(numbers) if not list((ROOT / "docs" / "adr").glob(f"{number}-*.md"))]
    assert numbers and not missing, missing


@pytest.mark.oracle("standard")
def test_the_documents_asvs_asks_for_are_linked_and_hold_their_section(page):
    """ADP-18, the documentation requirements of ASVS 5.0.0: each written one is linked from the row, and
    the page it names still has the passage."""
    row = next(line for line in page.splitlines() if line.startswith("| ADP-18 |"))
    sections = {
        "security.md": ["## Who may do what", "## What the data is", "## What is logged", "## Keys and secrets"],
        "../SECURITY.md": ["Time to fix, counted from"],
        "rewrite-study.md": ["**RTO and RPO are open"],
    }
    for target, openings in sections.items():
        assert f"]({target})" in row, target
        text = (PAGE.parent / target).read_text(encoding="utf-8")
        for opening in openings:
            assert re.search(rf"^.*{re.escape(opening)}", text, re.M), f"{target}: {opening}"
