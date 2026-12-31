"""The documentation holds together: every relative link and anchor of the Markdown kept in git
leads to a file and a heading that exist, every path under docs/ cited in code and configuration
exists, each translated page has the heading levels of its English page, and each test that a
decision record or a reference cites exists.

Only tracked files count (``git ls-files``): a new file is seen once it is added to git.
"""

import ast
import posixpath
import re
import subprocess
from functools import cache
from pathlib import Path
from urllib.parse import unquote

import pytest

pytestmark = pytest.mark.oracle("property")

ROOT = Path(__file__).resolve().parent.parent

FENCE = re.compile(r"\s*(`{3,}|~{3,})")
HEADING = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
# A list item, a table row or a heading ends the block before it: a code span cannot cross it.
BLOCK_START = re.compile(r"\s*([-*+] |\d+[.)] |\||#)")
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
# The target of `](target)` or `](target "title")`; the label may start on an earlier line.
INLINE_TARGET = re.compile(r"""\]\([ \t\n]*(<[^<>\n]*>|(?:[^()\s]|\([^()\s]*\))+)(?:[ \t\n]+"[^"]*")?[ \t\n]*\)""")
REFERENCE_TARGET = re.compile(r"^ {0,3}\[[^\]^]+\]:[ \t]+(\S+)", re.M)
HTML_TARGET = re.compile(r"""\b(?:href|src)[ \t]*=[ \t]*["']([^"']*)["']""")
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
LINE_ANCHOR = re.compile(r"L\d+(-L\d+)?")

# A path under docs/ that is not the end of a longer path or of a web address.
CITATION = re.compile(r"(?<![\w/.\-])docs/[\w./\\#-]*")
SHORT_RECORD = re.compile(r"docs/adr/\d{4}")
CITING_FOLDERS = ("src/", "tests/", "scripts/", "deploy/", ".github/")
CITING_FILES = ("compose.yaml", "pyproject.toml")


@cache
def tracked_files() -> frozenset[str]:
    """The paths git keeps, relative to the repository root, with forward slashes."""
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
    return frozenset(path for path in listing.stdout.decode("utf-8").split("\0") if path)


def read_texts(paths: list[str]) -> dict[str, str]:
    """Each path with its text; a file that is not UTF-8 text is left out."""
    texts = {}
    for path in paths:
        try:
            texts[path] = (ROOT / path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    return texts


@cache
def markdown_documents() -> dict[str, str]:
    """Every tracked Markdown file with its text."""
    return read_texts(sorted(path for path in tracked_files() if path.endswith(".md")))


def is_citing_file(path: str) -> bool:
    """True for the code and configuration files whose docs/ citations are checked."""
    name = posixpath.basename(path)
    return path.startswith(CITING_FOLDERS) or name.startswith("Dockerfile") or path in CITING_FILES


@cache
def citing_texts() -> dict[str, str]:
    """Every tracked code and configuration file that may cite a document, with its text."""
    return read_texts(sorted(path for path in tracked_files() if is_citing_file(path)))


def is_present(path: str, tracked: frozenset[str]) -> bool:
    """True when ``path`` is a tracked file or a folder holding one, in the same letter case."""
    if path in (".", ""):
        return True
    folder = path.rstrip("/") + "/"
    return path in tracked or any(name.startswith(folder) for name in tracked)


def lines_outside_fences(text: str) -> list[str]:
    """The lines of ``text``, each fence and fenced line made empty so that line numbers hold."""
    lines = []
    fence = ""
    for line in text.split("\n"):
        mark = FENCE.match(line)
        if not fence:
            fence = mark[1] if mark else ""
            lines.append("" if mark else line)
            continue
        if mark and mark[1].startswith(fence) and not line[mark.end() :].strip():
            fence = ""
        lines.append("")
    return lines


def headings(text: str) -> list[tuple[int, int, str]]:
    """(line number, level, source text) of each heading outside fences, in order."""
    found = []
    for number, line in enumerate(lines_outside_fences(text), start=1):
        heading = HEADING.match(line)
        if heading:
            found.append((number, len(heading[1]), heading[2]))
    return found


def rendered_part(part: str) -> str:
    """A code span without its backquotes; other text with link labels kept and markup removed."""
    if part.startswith("`"):
        return part.strip("`")
    labels = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", part)
    words = re.sub(r"<[^>]*>", "", labels).replace("*", "")
    return re.sub(r"(?<!\w)_+(.+?)_+(?!\w)", r"\1", words)


def rendered_text(heading: str) -> str:
    """The heading as the page shows it: link labels kept; targets, backquotes and emphasis marks gone."""
    return "".join(rendered_part(part) for part in re.split(r"(`[^`]*`)", heading))


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading, before numbering repeats.

    Source: docs.github.com, "Basic writing and formatting syntax", "Section links": lower case,
    spaces to hyphens, other whitespace and punctuation removed, leading and trailing whitespace
    removed, formatting removed. Letters with accents, digits, hyphens and underscores stay.
    """
    text = rendered_text(heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(text: str) -> set[str]:
    """The anchors of one Markdown file: a repeated one gets -1, -2 in order, over all levels."""
    found: set[str] = set()
    for _, _, heading in headings(text):
        base = slug(heading)
        anchor = base
        repeat = 0
        while anchor in found:
            repeat += 1
            anchor = f"{base}-{repeat}"
        found.add(anchor)
    return found


def blank_code_span(span: re.Match) -> str:
    """The code span reduced to its line breaks."""
    return "\n" * span[0].count("\n")


def text_without_code(text: str) -> str:
    """``text`` without fenced blocks and inline code spans, its line numbers kept."""
    blocks: list[list[str]] = [[]]
    for line in lines_outside_fences(text):
        if not line.strip() or BLOCK_START.match(line):
            blocks.append([])
        blocks[-1].append(line)
    cleaned = [CODE_SPAN.sub(blank_code_span, "\n".join(block)) for block in blocks if block]
    return "\n".join(cleaned)


def link_targets(text: str) -> list[tuple[int, str]]:
    """(line number, target) of each relative link, image, reference definition and HTML href or src."""
    cleaned = text_without_code(text)
    found = []
    for pattern in (INLINE_TARGET, REFERENCE_TARGET, HTML_TARGET):
        for match in pattern.finditer(cleaned):
            target = match[1].strip("<>")
            if not SCHEME.match(target):
                found.append((cleaned.count("\n", 0, match.start(1)) + 1, target))
    return sorted(found)


def anchor_defect(path: str, anchor: str, documents: dict[str, str]) -> str:
    """Why ``#anchor`` does not lead anywhere in ``path``, or "" when it does."""
    if not anchor:
        return ""
    if path not in documents:
        return "" if LINE_ANCHOR.fullmatch(anchor) else "anchor on a file without headings"
    return "" if anchor in anchors(documents[path]) else "no such heading"


def link_defect(source: str, target: str, documents: dict[str, str], tracked: frozenset[str]) -> str:
    """Why the link ``target`` written in ``source`` is broken, or "" when it holds."""
    path, _, anchor = target.partition("#")
    path = unquote(path.partition("?")[0])
    resolved = source
    if path:
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    if resolved == ".." or resolved.startswith("../"):
        return "leaves the repository"
    if not is_present(resolved, tracked):
        return "no such file"
    return anchor_defect(resolved, unquote(anchor), documents)


def broken_links(documents: dict[str, str], tracked: frozenset[str]) -> list[str]:
    """One "file:line: target (reason)" per relative link that leads nowhere."""
    broken = []
    for source, text in documents.items():
        for number, target in link_targets(text):
            reason = link_defect(source, target, documents, tracked)
            if reason:
                broken.append(f"{source}:{number}: {target} ({reason})")
    return broken


def citations(text: str) -> list[tuple[int, str]]:
    """(line number, path) of each docs/ path cited in ``text``, escapes and final punctuation removed."""
    found = []
    for number, line in enumerate(text.split("\n"), start=1):
        for match in CITATION.finditer(line):
            unescaped = re.sub(r"\\+(?=[^\w\\])", "", match[0]).partition("\\")[0]
            found.append((number, unescaped.rstrip(".-#/")))
    return found


def citation_defect(cited: str, documents: dict[str, str], tracked: frozenset[str]) -> str:
    """Why a cited path is wrong, or "". ``docs/adr/`` and four digits stand for the one record of that number."""
    path, _, anchor = cited.partition("#")
    if SHORT_RECORD.fullmatch(path):
        records = [name for name in tracked if name.startswith(path + "-")]
        if len(records) != 1:
            return f"{len(records)} records have this number"
        path = records[0]
    if not is_present(path, tracked):
        return "no such file"
    return anchor_defect(path, anchor, documents)


def broken_citations(texts: dict[str, str], documents: dict[str, str], tracked: frozenset[str]) -> list[str]:
    """One "file:line: path (reason)" per cited path that does not exist."""
    broken = []
    for source, text in texts.items():
        for number, cited in citations(text):
            reason = citation_defect(cited, documents, tracked)
            if reason:
                broken.append(f"{source}:{number}: {cited} ({reason})")
    return broken


def translated_pairs(documents: dict[str, str]) -> list[tuple[str, str]]:
    """(French page, English page) for each tracked ``X.fr.md``."""
    return [(path, path.removesuffix(".fr.md") + ".md") for path in documents if path.endswith(".fr.md")]


def heading_at(found: list[tuple[int, int, str]], position: int) -> str:
    """ "line N: ## text" of the heading at ``position``, or "no heading" past the end."""
    if position >= len(found):
        return "no heading"
    number, level, text = found[position]
    return f"line {number}: {'#' * level} {text}"


def first_level_difference(french: str, english: str) -> str:
    """The first position where the two heading level sequences differ, with both headings, or ""."""
    french_headings, english_headings = headings(french), headings(english)
    french_levels = [level for _, level, _ in french_headings]
    english_levels = [level for _, level, _ in english_headings]
    if french_levels == english_levels:
        return ""
    position = 0
    while french_levels[position : position + 1] == english_levels[position : position + 1]:
        position += 1
    return (
        f"heading {position + 1}: French {heading_at(french_headings, position)}; "
        f"English {heading_at(english_headings, position)}"
    )


def differing_pairs(documents: dict[str, str]) -> list[str]:
    """One message per translated page whose English page is missing or has other heading levels."""
    differing = []
    for french, english in translated_pairs(documents):
        if english not in documents:
            differing.append(f"{french}: no {english}")
            continue
        difference = first_level_difference(documents[french], documents[english])
        if difference:
            differing.append(f"{french}: {difference}")
    return differing


def test_every_relative_link_and_anchor_leads_somewhere():
    """No tracked Markdown file links to a missing file or heading."""
    documents = markdown_documents()
    assert any(link_targets(text) for text in documents.values()), "no link read at all"
    broken = broken_links(documents, tracked_files())
    assert not broken, "broken links:\n" + "\n".join(broken)


def test_every_cited_docs_path_exists():
    """No source, test, script, deployment or workflow file cites a document that is not there."""
    texts = citing_texts()
    assert any(citations(text) for text in texts.values()), "no citation read at all"
    broken = broken_citations(texts, markdown_documents(), tracked_files())
    assert not broken, "broken citations:\n" + "\n".join(broken)


def test_each_translated_page_has_the_heading_levels_of_the_english_one():
    """``X.fr.md`` and ``X.md`` have the same sequence of heading levels."""
    documents = markdown_documents()
    assert translated_pairs(documents), "no translated page found"
    differing = differing_pairs(documents)
    assert not differing, "translated pages that differ:\n" + "\n".join(differing)


# Expected anchors written by hand from the published rule (see ``slug``).
@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("Time: `TimeAxis` (`xer/calendar.py`)", "time-timeaxis-xercalendarpy"),
        ("Q1 — Confirmed bugs", "q1--confirmed-bugs"),
        ("1. The host", "1-the-host"),
        ("Écarts connus et risques d'exploitation", "écarts-connus-et-risques-dexploitation"),
        ("`task_code` is the **identity**", "task_code-is-the-identity"),
        ("[Unreleased]", "unreleased"),
        ("See [the guide](user-guide.md), _in full_", "see-the-guide-in-full"),
        ('The Gantt "Ask" field', "the-gantt-ask-field"),
    ],
)
def test_anchor_of_a_heading(heading, anchor):
    """The anchor follows GitHub's rule."""
    assert slug(heading) == anchor


def test_a_repeated_heading_is_numbered_over_all_levels():
    """Three headings of the same text get the bare anchor, then -1 and -2; a fenced line is none."""
    text = "# Run\n## Run\n```\n# Run\n```\n### Run\n"
    assert anchors(text) == {"run", "run-1", "run-2"}


# Sample paths are put together so that the citation check does not read them in this file.
DOCS = "docs/"
PAGE = DOCS + "a.md"
GUIDE = DOCS + "Guide.md"
SAMPLE_FILES = frozenset({PAGE, GUIDE, DOCS + "adr/0001-first.md"})


def sample_link_defects(line: str) -> list[str]:
    """What is reported for a sample page holding ``line`` under one heading, the page's name cut off."""
    documents = {PAGE: f"# Title\n\n{line}\n", GUIDE: "# Guide\n"}
    return [defect.removeprefix(PAGE + ":") for defect in broken_links(documents, SAMPLE_FILES)]


@pytest.mark.parametrize(
    ("line", "reported"),
    [
        ("[x](gone.md)", "3: gone.md (no such file)"),
        ("[x](Guide.md#gone)", "3: Guide.md#gone (no such heading)"),
        ("[x](#gone)", "3: #gone (no such heading)"),
        ("[x](guide.md)", "3: guide.md (no such file)"),
        ("[x](../../out.md)", "3: ../../out.md (leaves the repository)"),
        ("[a label\nover two lines](gone.md)", "4: gone.md (no such file)"),
        ('![x](gone.png "title")', "3: gone.png (no such file)"),
        ("[x]: gone.md", "3: gone.md (no such file)"),
        ('<img src="gone.png">', "3: gone.png (no such file)"),
    ],
)
def test_a_broken_link_is_reported(line, reported):
    """Each kind of defect in a link is reported with its line and target."""
    assert sample_link_defects(line) == [reported]


@pytest.mark.parametrize(
    "line",
    [
        "[x](Guide.md#guide) and [y](adr/) and [z](https://example.org/gone.md)",
        "`[[group]](gone.md)` in code",
        "``a ` b [x](gone.md)``",
        "1. step\n\n   ```sh\n   [x](gone.md)\n   ```",
        "~~~\n[x](gone.md)\n~~~",
    ],
)
def test_a_sound_link_and_text_in_code_are_not_reported(line):
    """Existing targets, web addresses and links written as code are left alone."""
    assert sample_link_defects(line) == []


def test_a_missing_cited_path_or_record_is_reported():
    """A path that is gone, an unknown record number and a gone anchor are reported; the rest is not."""
    cited = [
        DOCS + "gone.md.",
        DOCS + "adr/0002",
        PAGE + "#gone",
        f"{PAGE}#title, {DOCS}adr/0001, {DOCS}adr and {DOCS}a\\\\.md",
        f"https://example.org/{DOCS}gone.md",
    ]
    reported = broken_citations({"src/x.py": "\n".join(cited)}, {PAGE: "# Title\n"}, SAMPLE_FILES)
    assert reported == [
        f"src/x.py:1: {DOCS}gone.md (no such file)",
        f"src/x.py:2: {DOCS}adr/0002 (0 records have this number)",
        f"src/x.py:3: {PAGE}#gone (no such heading)",
    ]


def test_a_pair_with_a_level_that_differs_is_reported():
    """The first differing heading is named; a French page without its English page is reported."""
    documents = {
        "a.md": "# T\n## One\n## Two\n",
        "a.fr.md": "# T\n## Un\n### Deux\n",
        "b.fr.md": "# T\n",
    }
    assert differing_pairs(documents) == [
        "a.fr.md: heading 3: French line 3: ### Deux; English line 3: ## Two",
        "b.fr.md: no b.md",
    ]


# A test file, or a test name alone or after "::". A file named sets the file of the "::" names after it.
TEST_CITATION = re.compile(
    r"\b(?P<file>test_\w+\.py)\b(?:::(?P<name>\w+))?|::(?P<next>test_\w+)|(?<![\w./])(?P<bare>test_\w+)"
)
TEMPLATE_FILE = "test_x.py"  # docs/engineering-standards.md writes the form of a citation with it
# The records and the references kept up to date; a dated plan or proposal may name a test that is gone.
CITING_DOCUMENTS = ("docs/adr/", "docs/architecture.md", "docs/cpm.md", "docs/standards.md",
                    "docs/formulas.md", "docs/formula-sheet.md", "docs/formula-sheet.fr.md")  # fmt: skip


def defined_tests(sources: dict[str, str]) -> dict[str, set[str]]:
    """Return the functions and classes of each test file, by file name."""
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {
        posixpath.basename(path): {node.name for node in ast.walk(ast.parse(text)) if isinstance(node, kinds)}
        for path, text in sources.items()
    }


def is_defined(name: str, names: set[str]) -> bool:
    """True when ``name`` is one of ``names``, or ends in "_" and starts one of them."""
    return name in names or (name.endswith("_") and any(known.startswith(name) for known in names))


def missing_tests(text: str, defined: dict[str, set[str]]) -> list[str]:
    """Return one "line: citation" per test file or test name cited in ``text`` that does not exist."""
    anywhere = set().union(*defined.values()) | {file.removesuffix(".py") for file in defined}
    missing, current = [], ""
    for number, line in enumerate(text.split("\n"), start=1):
        for match in TEST_CITATION.finditer(line):
            current = match["file"] or current
            if current == TEMPLATE_FILE:
                continue
            name = match["name"] or match["next"]
            if match["bare"]:
                is_held = is_defined(match["bare"], anywhere)
            else:
                is_held = current in defined and (name is None or is_defined(name, defined[current]))
            if not is_held:
                missing.append(f"{number}: {match[0]}")
    return missing


def test_every_test_cited_in_a_record_or_a_reference_exists():
    """No decision record and no reference names a test file or a test that is gone."""
    defined = defined_tests(read_texts(sorted(path for path in tracked_files() if path.startswith("tests/test_"))))
    broken = [
        f"{path}:{defect}"
        for path, text in markdown_documents().items()
        if path.startswith(CITING_DOCUMENTS)
        for defect in missing_tests(text, defined)
    ]
    assert not broken, "tests cited that do not exist:\n" + "\n".join(broken)


def test_a_missing_cited_test_is_reported():
    """A gone file, a gone name after its file and a gone bare name are reported; a prefix and the rest hold."""
    defined = {"test_a.py": {"test_one", "test_two_words"}}
    text = "`tests/test_a.py::test_one`, `::test_gone`, `test_two_`\n`tests/test_b.py` and test_nowhere"
    assert missing_tests(text, defined) == ["1: ::test_gone", "2: test_b.py", "2: test_nowhere"]


# Coverage of docs/doc-map.md, the table of the documentation overhaul. Delete this whole block with
# that page at step 6 of the overhaul: nothing above reads it.
DOC_MAP = "docs/doc-map.md"
MAP_ACTIONS = ("move", "split", "merge", "link", "archive", "drop", "keep")


def map_rows(doc_map: str) -> list[list[str]]:
    """The cells of each table row under "Where each section goes", escaped bars restored."""
    table = doc_map.split("\n## Where each section goes\n")[1].split("\n## ")[0]
    rows = []
    for line in table.splitlines():
        if line.startswith("| `"):
            cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
            rows.append([cell.strip().replace("\\|", "|") for cell in cells])
    return rows


def unlisted_sections(path: str, text: str, listed: set[str]) -> list[str]:
    """The level-2 headings of ``path`` without a row, unless one row stands for the whole file."""
    if listed & {"(whole file)", "(generated: whole file)"}:
        return []
    return [f"{path}: ## {heading}" for _, level, heading in headings(text) if level == 2 and heading not in listed]


def doc_map_defects(documents: dict[str, str]) -> list[str]:
    """Malformed rows, level-2 headings without a row, and documents the map does not name."""
    rows = map_rows(documents[DOC_MAP])
    defects = [
        f"row without six cells or with an unknown action: {row}"
        for row in rows
        if len(row) != 6 or row[5].partition(":")[0] not in MAP_ACTIONS
    ]
    sections: dict[str, set[str]] = {}
    targets = set()
    for row in rows:
        sections.setdefault(row[0].strip("`"), set()).add(row[1])
        targets.add(row[-2].strip("`"))
    for path, text in documents.items():
        if path in sections:
            defects += unlisted_sections(path, text, sections[path])
        # Left out: the map itself, and a decision record written after it, which stays where it is.
        elif path not in targets and path != DOC_MAP and not path.startswith("docs/adr/"):
            defects.append(f"{path}: document not named")
    return defects


def test_every_section_has_its_row_in_the_documentation_map():
    """Nothing is forgotten by the overhaul: each level-2 heading and each document is in the table."""
    documents = markdown_documents()
    assert map_rows(documents[DOC_MAP]), "no row read"
    defects = doc_map_defects(documents)
    assert not defects, f"add a row to {DOC_MAP}:\n" + "\n".join(defects)
