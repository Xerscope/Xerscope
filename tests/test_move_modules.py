"""scripts/move_modules.py: every way a module is named follows it, and nothing else changes."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from move_modules import (  # noqa: E402
    MoveError,
    Report,
    move,
    old_paths,
    rewritten_imports,
    rewritten_text,
    summary,
    with_anchors,
)

GATE = {
    "xerscope.yard.gate_alerts": "xerscope.yard.gate.gate_alerts",
    "xerscope.yard.gate_links": "xerscope.yard.gate.gate_links",
}
TOWER = {"xerscope.yard.tower": "xerscope.yard.high.tower"}


def imports(source, module, moves=GATE):
    """``source`` as the module ``module`` (its name before the moves) holds it after them."""
    return rewritten_imports(source, module, moves)


# --- imports ------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("module", "before", "after"),
    [
        (  # absolute, from another layer
            "xerscope.office.views.board",
            "from xerscope.yard.gate_alerts import by_activity\n",
            "from xerscope.yard.gate.gate_alerts import by_activity\n",
        ),
        (  # relative, from a module that stays: still relative, inside a function too
            "xerscope.desk",
            "def run():\n    from .yard.gate_alerts import latest_update\n    return latest_update\n",
            "def run():\n    from .yard.gate.gate_alerts import latest_update\n    return latest_update\n",
        ),
        (  # relative, from another layer, two levels up
            "xerscope.post.month",
            "from ..yard.gate_links import LINKED\n",
            "from ..yard.gate.gate_links import LINKED\n",
        ),
        (  # the module itself, taken from its package
            "xerscope.office.views.board",
            "from xerscope.yard import gate_alerts\n",
            "from xerscope.yard.gate import gate_alerts\n",
        ),
        (  # the same, relative, from a module beside it that stays
            "xerscope.yard.stock",
            "from . import gate_links\n",
            "from .gate import gate_links\n",
        ),
        (  # after text that is not ASCII on its line: the syntax tree counts in bytes, the text in characters
            "xerscope.office.views.board",
            'SEASON = "été"; from xerscope.yard.gate_alerts import by_activity  # trié\n',
            'SEASON = "été"; from xerscope.yard.gate.gate_alerts import by_activity  # trié\n',
        ),
        (  # the names of a parenthesised import are left as they are written
            "xerscope.office.views.board",
            "from xerscope.yard.gate_alerts import (\n    FINISHED,  # kept\n    by_activity,\n)\n",
            "from xerscope.yard.gate.gate_alerts import (\n    FINISHED,  # kept\n    by_activity,\n)\n",
        ),
    ],
)
def test_an_import_of_a_moved_module_follows_it(module, before, after):
    assert imports(before, module) == after


@pytest.mark.oracle("property")
def test_the_relative_imports_of_a_moved_module_are_counted_from_its_new_package():
    before = (
        "from ..crane import Hook\n"  # another layer: one more level up
        "from .fence import UNKNOWN\n"  # a module that stays: now in the parent package
        "from .gate_links import NOT_LINKED\n"  # a module that moves with it: still beside it
        "from . import gate_links\n"
        "from . import shelf\n"
        "from .. import rules\n"
    )
    after = (
        "from ...crane import Hook\n"
        "from ..fence import UNKNOWN\n"
        "from .gate_links import NOT_LINKED\n"
        "from . import gate_links\n"
        "from .. import shelf\n"
        "from ... import rules\n"
    )
    assert imports(before, "xerscope.yard.gate_alerts") == after


@pytest.mark.oracle("property")
def test_names_taken_from_one_package_are_split_when_only_some_move():
    before = "from . import stock, gate_alerts, gate_links as links\n"
    after = "from . import stock\nfrom .gate import gate_alerts, gate_links as links\n"
    assert imports(before, "xerscope.yard.shelf") == after


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "source",
    [
        "from xerscope.yard.gate_alerts_page import by_activity\n",  # a longer name
        "from .gate_linkset import gate_links\n",
        "from xerscope.yard.stock import counted\n",  # nothing of it moves
        "from .stock import gate_alerts\n",  # a name of a module that stays, whatever it is called
        "import os\nfrom pathlib import Path\n",
    ],
)
def test_an_import_of_anything_else_is_left(source):
    assert imports(source, "xerscope.yard.shelf") == source


@pytest.mark.oracle("property")
def test_a_package_moves_with_the_modules_below_it():
    assert imports("from .tower import steps\n", "xerscope.yard.__init__", TOWER) == ("from .high.tower import steps\n")
    assert imports("from xerscope.yard.tower.steps import step_01\n", "xerscope.desk", TOWER) == (
        "from xerscope.yard.high.tower.steps import step_01\n"
    )
    inside = "from ...ground import Snapshot\nfrom ..ledger import entry\nfrom . import steps\n"
    assert imports(inside, "xerscope.yard.tower.__init__", TOWER) == (
        "from ....ground import Snapshot\nfrom ...ledger import entry\nfrom . import steps\n"
    )
    assert imports("from ..ledger import entry\n", "xerscope.yard.tower.steps", TOWER) == (
        "from ...ledger import entry\n"
    )


# --- everything that is not an import -------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("before", "after"),
    [
        (  # a patched name, a module loaded by name
            'monkeypatch.setattr("xerscope.yard.gate_alerts.latest_update", fake)',
            'monkeypatch.setattr("xerscope.yard.gate.gate_alerts.latest_update", fake)',
        ),
        ("import xerscope.yard.gate_alerts as alerts", "import xerscope.yard.gate.gate_alerts as alerts"),
        (
            '"yard.gate_links.LINKED",  # a rule of the layers',
            '"yard.gate.gate_links.LINKED",  # a rule of the layers',
        ),
        ('"src/xerscope/yard/gate_alerts.py" = ["D103"]', '"src/xerscope/yard/gate/gate_alerts.py" = ["D103"]'),
        ("| `yard/gate_links.py:12` | the match |", "| `yard/gate/gate_links.py:12` | the match |"),
    ],
)
def test_a_dotted_name_and_a_path_follow_the_module(before, after):
    assert rewritten_text(before, GATE) == after


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "text",
    [
        "xerscope.yard.gate_alerts_page.rows",  # a longer name
        "yard/gate_alerts_page.py",
        "myyard/gate_alerts.py",  # another folder that ends alike
        "the_yard.gate_alerts",
        "result.yard.gate_alerts",  # an attribute of something else
        "gate_alerts.py reads gate_links.py",  # a bare file name: which layer is not said
        "``gate_alerts.by_activity``",  # module.name, true wherever the module is
        "yard/gate_alerts.css",  # a file beside the module, which does not move with it
        "yard/gate_alerts.alerts",  # written like that file: reported for a reader, not decided here
    ],
)
def test_a_text_that_only_looks_like_the_module_is_left(text):
    assert rewritten_text(text, GATE) == text


@pytest.mark.oracle("property")
def test_a_package_path_follows_with_what_is_below_it():
    assert rewritten_text("yard/tower/steps.py and `yard/tower/`", TOWER) == (
        "yard/high/tower/steps.py and `yard/high/tower/`"
    )
    assert rewritten_text("yard/tower_notes.md", TOWER) == "yard/tower_notes.md"


@pytest.mark.oracle("property")
def test_a_module_of_the_top_level_is_followed_by_its_full_name_only():
    moves = {"xerscope.crane": "xerscope.port.crane"}
    assert rewritten_text("`xerscope.crane.Hook` in src/xerscope/crane.py", moves) == (
        "`xerscope.port.crane.Hook` in src/xerscope/port/crane.py"
    )
    # its own name alone is a word like any other: a crane on site, a folder called crane
    for text in ["the crane driver", "tests/crane/items.csv", "crane.py", "``crane.Hook``"]:
        assert rewritten_text(text, moves) == text


@pytest.mark.oracle("property")
@pytest.mark.parametrize("written", ["tests/test_move_modules.py", "scripts/move_modules.py"])
def test_the_script_and_its_tests_name_no_module_a_move_would_rewrite(written):
    """A move rewrites the text files of the repository, these two included: the modules they name are made
    up, so that the script and what its tests expect stay as written whatever moves."""
    repository = Path(__file__).parents[1]
    source = repository / "src"
    files = {path.relative_to(source).with_suffix("").as_posix().replace("/", ".") for path in source.rglob("*.py")}
    modules = {name.removesuffix(".__init__") for name in files} - {"xerscope"}
    moves = {name: f"{name.rpartition('.')[0]}.elsewhere.{name.rpartition('.')[2]}" for name in modules}
    before = (repository / written).read_text(encoding="utf-8").splitlines()
    after = rewritten_text("\n".join(before), moves).splitlines()
    assert [line for line, moved in zip(before, after, strict=True) if line != moved] == []


# --- a whole repository -----------------------------------------------------------------------------

FILES = {
    "src/xerscope/__init__.py": "",
    "src/xerscope/desk.py": "def run():\n    from .yard.gate_alerts import alerts\n\n    return alerts()\n",
    "src/xerscope/crane.py": "NAMES = ('a',)\n",
    "src/xerscope/yard/__init__.py": '"""The yard."""\n\nfrom .gate_alerts import alerts  # noqa: F401\n',
    "src/xerscope/yard/fence.py": "UNKNOWN = 'unknown'\n",
    "src/xerscope/yard/gate_links.py": "from ..crane import NAMES\n\n\ndef links():\n    return list(NAMES)\n",
    "src/xerscope/yard/gate_alerts.py": (
        "from .fence import UNKNOWN\nfrom .gate_links import links\n\n\ndef alerts():\n    return [*links(), UNKNOWN]\n"
    ),
    "tests/test_gate.py": (
        "from xerscope.yard.gate_alerts import alerts\n\n\n"
        "def test_alerts(monkeypatch):\n"
        '    monkeypatch.setattr("xerscope.yard.gate_alerts.links", lambda: ["b"])\n'
        '    assert alerts() == ["b", "unknown"]\n'
    ),
    "docs/architecture.md": "`yard/gate_alerts.py` reads `yard/gate_links.py`.\n",
    # a heading that names the file, and a link to it from another page
    "docs/formulas.md": "# Formulas\n\n## 2. Alerts (yard/gate_alerts.py, `desk.py`)\n\nSee [above](#formulas).\n",
    "docs/formula-sheet.md": "[2](formulas.md#2-alerts-yardgate_alertspy-deskpy), [top](formulas.md#formulas)\n",
    # generated by a script, with lines written by hand among them
    "docs/codemap.md": "Where to go: `yard/gate_links.py`.\n",
    "docs/adr/0001-layered-architecture-one-way-data-flow.md": "Then: `yard/gate_alerts.py`.\n",
    "CHANGELOG.md": "- `yard/gate_alerts.py` added.\n",
    "pyproject.toml": '[tool.x]\n"src/xerscope/yard/gate_links.py" = ["D103"]\n',
    # not Python on purpose, as the text a test feeds a parser: its mentions follow all the same
    "tests/not_python.py": "def broken(:\n    'xerscope.yard.gate_links.links'\n",
}


@pytest.fixture
def repository(tmp_path):
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "start"], check=True)
    return tmp_path


def read(repository, name):
    return (repository / name).read_text(encoding="utf-8")


def contents(repository):
    """Every file of the repository outside .git, with its bytes."""
    return {path: path.read_bytes() for path in repository.rglob("*") if path.is_file() and ".git" not in path.parts}


def run_python(repository, code):
    """The standard output of ``code`` run in a new interpreter that imports the repository's package."""
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=repository / "src", capture_output=True, text=True, check=False
    )
    return done.stdout.strip() or done.stderr.strip().splitlines()[-1]


@pytest.mark.oracle("property")
def test_the_moved_package_still_runs_and_every_mention_follows(repository):
    package_docs = {"xerscope.yard.gate": "What stands at the gate."}
    report = move(repository, GATE, package_docs)

    assert not (repository / "src/xerscope/yard/gate_alerts.py").exists()
    assert read(repository, "src/xerscope/yard/gate/__init__.py") == '"""What stands at the gate."""\n'
    assert read(repository, "src/xerscope/yard/gate/gate_alerts.py").startswith(
        "from ..fence import UNKNOWN\nfrom .gate_links import links\n"
    )
    assert read(repository, "src/xerscope/yard/gate/gate_links.py").startswith("from ...crane import NAMES\n")
    assert "from .gate.gate_alerts import alerts" in read(repository, "src/xerscope/yard/__init__.py")
    assert "from .yard.gate.gate_alerts import alerts" in read(repository, "src/xerscope/desk.py")
    assert 'setattr("xerscope.yard.gate.gate_alerts.links"' in read(repository, "tests/test_gate.py")
    assert read(repository, "docs/architecture.md") == "`yard/gate/gate_alerts.py` reads `yard/gate/gate_links.py`.\n"
    assert read(repository, "pyproject.toml") == '[tool.x]\n"src/xerscope/yard/gate/gate_links.py" = ["D103"]\n'
    assert "'xerscope.yard.gate.gate_links.links'" in read(repository, "tests/not_python.py")
    assert read(repository, "docs/codemap.md") == "Where to go: `yard/gate/gate_links.py`.\n"
    # a heading that names the file follows it, and so do the links to that heading
    assert "## 2. Alerts (yard/gate/gate_alerts.py, `desk.py`)\n" in read(repository, "docs/formulas.md")
    assert read(repository, "docs/formula-sheet.md") == (
        "[2](formulas.md#2-alerts-yardgategate_alertspy-deskpy), [top](formulas.md#formulas)\n"
    )
    # the records of what was decided and released keep the names of their day
    assert (
        read(repository, "docs/adr/0001-layered-architecture-one-way-data-flow.md")
        == FILES["docs/adr/0001-layered-architecture-one-way-data-flow.md"]
    )
    assert read(repository, "CHANGELOG.md") == FILES["CHANGELOG.md"]
    # the code runs from its new place, with the names it had
    assert run_python(repository, "from xerscope.desk import run; print(run())") == "['a', 'unknown']"
    assert run_python(repository, "import xerscope.yard as a; print(a.alerts.__module__)") == (
        "xerscope.yard.gate.gate_alerts"
    )
    # git sees two files moved, not two deleted and two added
    status = subprocess.run(
        ["git", "-C", str(repository), "status", "--short"], capture_output=True, text=True, check=True
    ).stdout
    assert "R  src/xerscope/yard/gate_alerts.py -> src/xerscope/yard/gate/gate_alerts.py" in status
    assert sorted(report.moved) == [
        "src/xerscope/yard/gate/gate_alerts.py",
        "src/xerscope/yard/gate/gate_links.py",
    ]


@pytest.mark.oracle("property")
def test_moving_twice_changes_nothing_more(repository):
    move(repository, GATE, {"xerscope.yard.gate": "What stands at the gate."})
    first = contents(repository)
    with pytest.raises(MoveError, match="gate_alerts"):  # the module is no longer where the move takes it from
        move(repository, GATE, {})
    assert contents(repository) == first


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("moves", "message"),
    [
        ({"xerscope.yard.nothing": "xerscope.yard.gate.nothing"}, "no module"),
        ({"xerscope.yard.gate_links": "xerscope.yard.gate.links"}, "keeps its name"),
        ({"xerscope.yard.gate_links": "xerscope.yard.gate_links.gate_links"}, "inside itself"),
        (
            {
                "xerscope.yard.gate_links": "xerscope.yard.gate.gate_links",
                "xerscope.yard.gate": "xerscope.x.gate",
            },
            "twice",
        ),
    ],
)
def test_a_move_that_cannot_be_made_changes_nothing(repository, moves, message):
    before = contents(repository)
    with pytest.raises(MoveError, match=message):
        move(repository, moves, {})
    assert contents(repository) == before


@pytest.mark.oracle("property")
def test_a_package_the_move_creates_needs_its_docstring(repository):
    before = contents(repository)
    with pytest.raises(MoveError, match=r"xerscope\.yard\.gate needs its docstring"):
        move(repository, GATE, {})
    assert contents(repository) == before


@pytest.mark.oracle("property")
def test_a_module_whose_package_gives_its_name_to_something_else_is_not_moved(repository):
    """``from xerscope.yard import gate_links`` then gives a function: the script cannot follow the module there."""
    init = repository / "src/xerscope/yard/__init__.py"
    init.write_text(
        init.read_text(encoding="utf-8") + "from .gate_links import links as gate_links\n", encoding="utf-8"
    )
    before = contents(repository)
    with pytest.raises(MoveError, match="gives the name gate_links"):
        move(repository, GATE, {"xerscope.yard.gate": "What stands at the gate."})
    assert contents(repository) == before


@pytest.mark.oracle("property")
def test_a_package_that_imports_its_own_module_lets_it_move(repository):
    init = repository / "src/xerscope/yard/__init__.py"
    init.write_text(init.read_text(encoding="utf-8") + "from . import gate_links\n", encoding="utf-8")
    move(repository, GATE, {"xerscope.yard.gate": "What stands at the gate."})
    assert "from .gate import gate_links\n" in read(repository, "src/xerscope/yard/__init__.py")
    assert run_python(repository, "from xerscope.yard import gate_links; print(gate_links.links())") == "['a']"


@pytest.mark.oracle("property")
def test_a_module_does_not_take_the_place_of_another(repository):
    taken = repository / "src/xerscope/yard/gate/gate_links.py"
    taken.parent.mkdir()
    taken.write_text("", encoding="utf-8")
    before = contents(repository)
    with pytest.raises(MoveError, match="already"):
        move(repository, GATE, {})
    assert contents(repository) == before


@pytest.mark.oracle("property")
def test_a_link_follows_its_own_heading_and_its_repeats_only():
    """GitHub numbers the repeats of a heading -1, -2; an anchor that only begins alike is another heading's."""
    text = "[1](#2-alerts) [2](f.md#2-alerts-1) [3](f.md#2-alerts-by-yard) [4](#2-alertsyard) [5](#2-alerts_old)"
    assert with_anchors(text, {"2-alerts": "2-bells"}) == (
        "[1](#2-bells) [2](f.md#2-bells-1) [3](f.md#2-alerts-by-yard) [4](#2-alertsyard) [5](#2-alerts_old)"
    )


@pytest.mark.oracle("property")
def test_what_the_script_cannot_decide_is_reported(repository):
    guide = "Open gate_alerts.py, then `gate_links.py`.\nSee yard/gate_alerts.py: `yard/gate_alerts.alerts` counts.\n"
    (repository / "docs/user-guide.md").write_text(guide, encoding="utf-8")
    alerts = repository / "src/xerscope/yard/gate_alerts.py"
    alerts.write_text(alerts.read_text(encoding="utf-8") + "\nHERE = __file__\n", encoding="utf-8")
    cli = repository / "src/xerscope/desk.py"  # stays where it is: its own path does not change
    cli.write_text(cli.read_text(encoding="utf-8") + "\nHERE = __file__\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)

    report = move(repository, GATE, {"xerscope.yard.gate": "What stands at the gate."})

    assert report.bare_names == ["docs/user-guide.md:1: gate_alerts.py", "docs/user-guide.md:1: gate_links.py"]
    assert report.old_paths == ["docs/user-guide.md:2: yard/gate_alerts.alerts"]  # the path before it followed
    assert report.reads_its_own_path == ["src/xerscope/yard/gate/gate_alerts.py:8"]


@pytest.mark.oracle("property")
def test_an_old_path_left_is_reported_whole_and_only_for_the_module():
    moves = {**GATE, "xerscope.crane": "xerscope.yard.crane"}
    text = (
        "`yard/gate_links.LINKED` and xerscope/crane.NAMES\n"
        "crane.NAMES is true wherever the module is\n"
        "yard/gate_alerts_page.count, myyard/gate_alerts.count, yard/gate_alerts-old.count\n"
    )
    assert old_paths(moves, {"docs/user-guide.md": text}) == [
        "docs/user-guide.md:1: yard/gate_links.LINKED",
        "docs/user-guide.md:1: xerscope/crane.NAMES",
    ]


@pytest.mark.oracle("property")
def test_an_import_kept_in_a_text_is_reported(repository):
    """Code in a string, run elsewhere: no rule rewrites it, and the tests may never run it."""
    source = 'SLOWED = """\nfrom xerscope.yard import fence, gate_alerts\n"""\nfrom xerscope.yard import gate_links\n'
    (repository / "tests/test_slowed.py").write_text(source, encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)

    report = move(repository, GATE, {"xerscope.yard.gate": "What stands at the gate."})

    assert report.old_paths == ["tests/test_slowed.py:2: from xerscope.yard import fence, gate_alerts"]


@pytest.mark.oracle("property")
def test_only_an_import_of_the_module_itself_is_reported():
    moves = {**GATE, "xerscope.crane": "xerscope.yard.crane"}
    text = (
        "`from xerscope import crane` then `from xerscope.yard import gate_links`\n"
        "from xerscope.yard import gate_links_page, old_gate_links\n"
        "from xerscope.yards import gate_links\n"
        "from xerscope.port import crane\n"
    )
    assert old_paths(moves, {"docs/user-guide.md": text}) == [
        "docs/user-guide.md:1: from xerscope import crane",
        "docs/user-guide.md:1: from xerscope.yard import gate_links",
    ]


@pytest.mark.oracle("property")
def test_what_is_left_to_a_reader_is_printed_under_its_reason():
    report = Report(
        moved=["src/xerscope/yard/gate/gate_alerts.py"],
        rewritten=["docs/user-guide.md", "tests/test_gate.py"],
        bare_names=["docs/user-guide.md:1: gate_alerts.py"],
        old_paths=["docs/user-guide.md:2: yard/gate_alerts.alerts"],
        reads_its_own_path=["src/xerscope/yard/gate/gate_alerts.py:8"],
    )
    assert summary(report).split("\n") == [
        "moved 1 file(s), rewrote 2 other(s)",
        "",
        "A file named without its folder, to read by hand:",
        "docs/user-guide.md:1: gate_alerts.py",
        "",
        "An old path still written, in a form this script leaves, to read by hand:",
        "docs/user-guide.md:2: yard/gate_alerts.alerts",
        "",
        "A moved module reads its own path, which changed:",
        "src/xerscope/yard/gate/gate_alerts.py:8",
    ]
    assert summary(Report(moved=["src/xerscope/yard/gate/gate_alerts.py"])) == "moved 1 file(s), rewrote 0 other(s)"
