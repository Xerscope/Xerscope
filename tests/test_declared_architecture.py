"""docs/architecture.toml against the code: the file decides, and each way of leaving it is refused.

The refusals are read on a small package written here (two pages, a command, a panel, three calculations),
changed in one place per test.
"""

import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import architecture  # noqa: E402
import code_graph  # noqa: E402

pytestmark = pytest.mark.oracle("property")

SMALL_PACKAGE = {
    "__init__.py": "",
    "analysis/__init__.py": "",
    "analysis/dates.py": "def finish(plan):\n    return _last(plan)\n\ndef _last(plan):\n    return plan[-1]\n",
    "analysis/checks/__init__.py": "from .score import score\n",
    "analysis/checks/score.py": "def score(plan):\n    return len(plan)\n",
    "analysis/checks/rules.py": (
        "from ..dates import finish\n\n@rule('late')\ndef late(plan):\n    return limit(plan)\n\n"
        "def limit(plan):\n    return finish(plan)\n"
    ),
    "app/__init__.py": "",
    "app/access/__init__.py": "",
    "app/access/sign_in.py": "def account():\n    return {'Account': [st.Page('sessions.py', title='My sessions')]}\n",
    "app/base/__init__.py": "",
    "app/base/header.py": "from ...analysis import checks\n\ndef header(plan):\n    return checks.score(plan)\n",
    "app/streamlit_app.py": (
        "from .access import sign_in\n\ndef main():\n"
        "    st.navigation({'Overview': [st.Page(VIEWS / 'overview.py', title='Overview')], **sign_in.account()})\n"
    ),
    "app/views/overview.py": (
        "from xerscope.analysis.dates import finish\nfrom xerscope.app.base.header import header\n\n"
        "header(plan)\nst.write(finish(plan))\n"
    ),
    "app/views/sessions.py": "st.write('one session')\n",
    "cli.py": (
        "from .analysis.checks import score\n\ndef _cmd_check(plan):\n    return _printed(plan)\n\n"
        "def _printed(plan):\n    return score(plan)\n\n"
        "COMMANDS = {'check': ('run the checks', None, _cmd_check)}\n"
    ),
}
DECLARED = """
[layers.analysis]
role = "The calculations."
uses = []

[pages.overview]
title = "Overview"
section = "Overview"
question = "Where does the project finish?"
panels = ["app.base.header"]
uses = ["analysis.dates.finish"]

[pages.sessions]
title = "My sessions"
section = "Account"
question = "Who is signed in?"
panels = []
uses = []

[commands.check]
help = "run the checks"
panels = []
uses = ["analysis.checks.score.score"]

[panels."app.base.header"]
uses = ["analysis.checks.score.score"]
"""


def differences(folder, changes=(), declared=DECLARED):
    """What is refused once ``changes`` (file, text, new text) are made; an empty text adds at the end."""
    files = dict(SMALL_PACKAGE)
    for name, old, new in changes:
        before = files.get(name, "")
        assert old in before, f"{old!r} is not in {name}: the change is not made"
        files[name] = before.replace(old, new) if old else before + new
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return architecture.differences(tomllib.loads(declared), code_graph.read_code(folder))


def test_the_code_is_as_declared():
    """The rule itself: change the code, or declare the change in docs/architecture.toml."""
    found = architecture.differences(architecture.declared(), code_graph.read_code(architecture.SRC))
    assert not found, architecture.report(found)


def test_the_small_package_is_as_declared(tmp_path):
    assert differences(tmp_path) == []


OVERVIEW = "app/views/overview.py"
SCORE = "analysis.checks.score.score"
REFUSED = {
    "a page uses one more calculation, through the package that passes it on": (
        [(OVERVIEW, "", "from xerscope.analysis.checks import score\nscore(plan)\n")],
        [f"pages.overview uses {SCORE}: in the code, not declared"],
    ),
    "the same, the package imported whole": (
        [(OVERVIEW, "", "import xerscope.analysis.checks\nxerscope.analysis.checks.score(plan)\n")],
        [f"pages.overview uses {SCORE}: in the code, not declared"],
    ),
    "the same, the module imported under another name": (
        [(OVERVIEW, "", "import xerscope.analysis.checks.score as points\npoints.score(plan)\n")],
        [f"pages.overview uses {SCORE}: in the code, not declared"],
    ),
    "the same, from inside a function of the page": (
        [(OVERVIEW, "", "def later():\n    from xerscope.analysis import checks\n    return checks.score\n")],
        [f"pages.overview uses {SCORE}: in the code, not declared"],
    ),
    "the same, from a package that names its own module": (
        [("analysis/__init__.py", "", "from . import dates, checks\n"), (OVERVIEW, "", "analysis.checks.score(plan)\n")]
        + [(OVERVIEW, "", "from xerscope import analysis\n")],
        [f"pages.overview uses {SCORE}: in the code, not declared"],
    ),
    "an attribute of a function, not the function of that name in its file": (
        [(OVERVIEW, "", "from xerscope.analysis.checks.rules import late\nlate.limit(plan)\n")],
        ["pages.overview uses analysis.checks.rules.late: in the code, not declared"],
    ),
    "a page no longer uses a calculation": (
        [(OVERVIEW, "st.write(finish(plan))\n", "")],
        ["pages.overview uses analysis.dates.finish: declared, not in the code"],
    ),
    "a page no longer uses a panel": (
        [(OVERVIEW, "header(plan)\n", "")],
        ["pages.overview panels app.base.header: declared, not in the code"],
    ),
    "a page takes another title": (
        [("app/streamlit_app.py", "title='Overview'", "title='Home'")],
        ["pages.overview title: 'Home' in the code, 'Overview' declared"],
    ),
    "a page moves in the menu": (
        [("app/streamlit_app.py", "{'Overview'", "{'Project'")],
        ["pages.overview section: 'Project' in the code, 'Overview' declared"],
    ),
    "a page is added to the menu": (
        [
            ("app/access/sign_in.py", "[st.Page(", "[st.Page('keys.py', title='Keys'), st.Page("),
            ("app/views/keys.py", "", ""),
        ],
        ["pages.keys: in the code, not declared"],
    ),
    "a page is added to the menu on a condition": (
        [
            (
                "app/streamlit_app.py",
                "**sign_in",
                "**({'More': [st.Page('keys.py', title='Keys')]} if more else {}), **sign_in",
            )
        ],
        ["pages.keys: in the code, not declared"],
    ),
    "a page is in the menu twice": (
        [("app/access/sign_in.py", "[st.Page(", "[st.Page('overview.py', title='Again'), st.Page(")],
        ["pages.overview (opened twice): in the code, not declared"],
    ),
    "a file of a page that the menu does not open": (
        [("app/views/old.py", "", "X = 1\n")],
        ["app.views.old: the file of a page, and the menu does not open it"],
    ),
    "a command is renamed": (
        [("cli.py", "'check':", "'verify':")],
        ["commands.check: declared, gone from the code", "commands.verify: in the code, not declared"],
    ),
    "a command calculates something else, in a function it calls": (
        [
            ("cli.py", "return score(plan)", "return score(plan) + dates.finish(plan)"),
            ("cli.py", "", "from .analysis import dates\n"),
        ],
        ["commands.check uses analysis.dates.finish: in the code, not declared"],
    ),
    "a command's help changes": (
        [("cli.py", "'run the checks'", "'check a file'")],
        ["commands.check help: 'check a file' in the code, 'run the checks' declared"],
    ),
    "a panel calculates something new": (
        [
            (
                "app/base/header.py",
                "",
                "from ...analysis import dates\n\ndef foot(plan):\n    return dates.finish(plan)\n",
            )
        ],
        ["panels.app.base.header uses analysis.dates.finish: in the code, not declared"],
    ),
    "a calculation that nothing uses": (
        [("analysis/dates.py", "", "\ndef start(plan):\n    return plan[0]\n")],
        ["analysis.dates.start: public, and no page, command or rule reaches it"],
    ),
}


@pytest.mark.parametrize("name", REFUSED)
def test_leaving_the_declaration_is_refused(tmp_path, name):
    """Each change gives exactly the lines written beside it, by hand, from the declaration above."""
    changes, expected = REFUSED[name]
    assert differences(tmp_path, changes) == expected


ACCEPTED = {
    "a page reads a constant": [
        ("app/base/colours.py", "", "LATE = 'red'\n"),
        (OVERVIEW, "", "from xerscope.app.base import colours\nst.write(colours.LATE)\n"),
    ],
    "a private function is not used": [("analysis/dates.py", "", "\ndef _first(plan):\n    return plan[0]\n")],
    "a calculation calls another one": [
        ("analysis/checks/score.py", "len(plan)", "finish(plan)"),
        ("analysis/checks/score.py", "", "from ..dates import finish\n"),
    ],
}


@pytest.mark.parametrize("name", ACCEPTED)
def test_what_is_not_declared_is_free(tmp_path, name):
    """What is not a feature's own use of a public calculation needs no line in the file."""
    assert differences(tmp_path, ACCEPTED[name]) == []


@pytest.mark.parametrize(("declaration", "code"), [({}, 1), (architecture.declared(), 0)])
def test_the_command_fails_on_a_difference(monkeypatch, capsys, declaration, code):
    monkeypatch.setattr(architecture, "declared", lambda: declaration)
    assert architecture.main() == code
    assert "docs/architecture.toml" in capsys.readouterr().out


def test_a_calculation_kept_unused_says_why(tmp_path):
    """``unattached`` accepts a function nothing uses, once, with its reason, and only while it is so."""
    unused = [("analysis/dates.py", "", "\ndef start(plan):\n    return plan[0]\n")]
    kept = DECLARED + '\n[unattached."analysis.dates.start"]\nwhy = "{}"\n'
    assert differences(tmp_path / "said", unused, kept.format("For the next page.")) == []
    assert differences(tmp_path / "empty", unused, kept.format("")) == ["unattached.analysis.dates.start why: to write"]
    assert differences(tmp_path / "gone", (), kept.format("For the next page.")) == [
        "unattached.analysis.dates.start: declared, and it is used or gone"
    ]


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ('role = "The calculations."', "layers.analysis role: to write"),
        ('question = "Who is signed in?"', "pages.sessions question: to write"),
    ],
)
def test_the_sentences_a_reader_needs_are_written(tmp_path, written, expected):
    assert differences(tmp_path, declared=DECLARED.replace(written, "")) == [expected]


def test_a_rule_and_what_it_needs_are_in_use(tmp_path):
    """``late`` is called by the name a standard gives it; without ``@rule`` nothing reaches it, nor ``limit``."""
    change = [("analysis/checks/rules.py", "@rule('late')\n", "")]
    assert differences(tmp_path, change) == [
        "analysis.checks.rules.late: public, and no page, command or rule reaches it",
        "analysis.checks.rules.limit: public, and no page, command or rule reaches it",
    ]
