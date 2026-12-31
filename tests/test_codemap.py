"""docs/codemap.md against the code: every module listed, the file as the script writes it, cited files present."""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import codemap  # noqa: E402

SRC = ROOT / "src" / "xerscope"
MODULE_ROW = re.compile(r"^\| `([\w/]+\.py)` \|", re.M)
CITED_FILE = re.compile(r"`([\w/*.-]+\.(?:py|toml|json|md))`")


def listed_modules(text: str) -> list[str]:
    """The module paths the tables of section 2 list, one per row, in order."""
    section = text.split("## 2. Modules")[1].split("## 3.")[0]
    return MODULE_ROW.findall(section)


def cited_files(text: str) -> set[str]:
    """The files the "Where to go" block cites between backquotes, as written."""
    return set(CITED_FILE.findall(codemap.hand_written_blocks(text)["fixes"]))


def missing_files(cited: set[str]) -> list[str]:
    """The cited files that match nothing: ``test_*`` under tests/, ``scripts/``, ``tests/`` from the
    repository root, anything else under src/xerscope; a pattern (``test_cpm_*.py``) needs one match."""
    missing = []
    for name in sorted(cited):
        if name.startswith("test_"):
            base = ROOT / "tests"
        elif name.startswith(("scripts/", "tests/")):
            base = ROOT
        else:
            base = SRC
        if not list(base.glob(name)):
            missing.append(name)
    return missing


@pytest.mark.oracle("property")
def test_every_module_is_listed_once_and_nothing_else():
    """Each .py file under src/xerscope has exactly one row, and no row names a file that is not there."""
    listed = listed_modules(codemap.CODEMAP.read_text(encoding="utf-8"))
    on_disk = sorted(path.relative_to(SRC).as_posix() for path in SRC.rglob("*.py"))
    assert sorted(listed) == on_disk, {
        "missing": sorted(set(on_disk) - set(listed)),
        "not a module": sorted(set(listed) - set(on_disk)),
    }
    assert len(listed) == len(set(listed)), "a module is listed twice"


@pytest.mark.oracle("property")
def test_the_committed_map_is_what_the_script_writes():
    """docs/codemap.md equals the script's output on the current code: rerun scripts/codemap.py if not."""
    assert codemap.CODEMAP.read_text(encoding="utf-8") == codemap.expected_codemap(), (
        "docs/codemap.md is stale: run uv run python scripts/codemap.py"
    )


@pytest.mark.oracle("property")
def test_where_to_go_cites_files_that_exist():
    """Every file or test file the hand-written "Where to go to fix what" table cites is in the repository."""
    cited = cited_files(codemap.CODEMAP.read_text(encoding="utf-8"))
    assert cited, "the block cites no file: the pattern no longer reads it"
    assert not missing_files(cited)


@pytest.mark.oracle("property")
def test_hand_written_blocks_are_kept_as_written():
    """The script copies each hand-written block verbatim, wherever it was, and fills a missing one."""
    blocks = {"flows": "a | b\n\n`x`\n", "fixes": "anything\n"}
    text = codemap.codemap([], blocks, tests=ROOT / "tests")
    assert codemap.hand_written_blocks(text) == {**blocks, "hot-spots": codemap.EMPTY_BLOCK}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "text",
    [
        "<!-- hand-written:start flows -->\nkept\n<!-- hand-written:end flow -->\n",
        "<!-- hand-written:start flows-->\nkept\n<!-- hand-written:end flows -->\n",
        "<!-- hand-written:start flows -->\nkept\n",
        "<!-- hand-written:start a -->\none\n<!-- hand-written:end a -->\n" * 2,
    ],
    ids=["another name at the end", "a mistyped start", "no end", "the same name twice"],
)
def test_a_marker_that_closes_no_block_stops_the_script(text):
    """Rewriting would put "To write." in the place of the text under it."""
    with pytest.raises(ValueError, match="hand-written:"):
        codemap.hand_written_blocks(text)
