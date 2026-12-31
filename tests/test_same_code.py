"""scripts/same_code.py: a move leaves no difference, any change to a definition is one."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from same_code import compare, differences, file_differences, report  # noqa: E402

BASE = {
    "pkg/model.py": '''"""The model."""
import math
from .calendar import hours

LIMIT = 15


def total(values, scale=1.0):
    """Return the sum of ``values``, scaled."""
    from .units import to_days  # deferred

    return to_days(sum(values)) * scale


class Snapshot:
    """One file."""

    def label(self):
        return "x"
''',
    "pkg/units.py": "def to_days(hours):\n    return hours / 8\n",
}


def moved(**changes) -> dict[str, str]:
    """BASE with ``total`` moved to a new module one package deeper, then ``changes`` applied to it."""
    text = BASE["pkg/model.py"]
    start, end = text.index("def total"), text.index("class Snapshot")
    function = text[start:end].replace("from .units import to_days", "from ..units import to_days")
    for old, new in changes.items():
        assert old in function, old
        function = function.replace(old, new)
    return {
        "pkg/model.py": text[:start] + text[end:],
        "pkg/sub/values.py": '"""Values."""\nfrom ..calendar import hours\n\n\n' + function,
        "pkg/units.py": BASE["pkg/units.py"],
    }


def test_a_move_with_its_imports_rewritten_is_the_same_code():
    assert compare(BASE, moved()) == []


def test_comments_and_layout_do_not_count():
    head = dict(BASE, **{"pkg/units.py": "def to_days(hours):  # 8 h a day\n\n    return hours / 8\n"})
    assert compare(BASE, head) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("sum(values)", "max(values)"),  # the body
        ("scale=1.0", "scale=2.0"),  # a default
        ("values, scale", "scale, values"),  # the order of the parameters
        ("import to_days", "import to_hours"),  # the name a deferred import brings in
    ],
)
def test_a_change_inside_a_moved_function_is_reported(old, new):
    assert compare(BASE, moved(**{old: new})) == ["changed: def total"]


def test_a_definition_removed_or_added_is_reported():
    head = dict(BASE, **{"pkg/units.py": "def to_weeks(hours):\n    return hours / 40\n"})
    assert compare(BASE, head) == ["removed: def to_days", "added: def to_weeks"]  # by name


def test_a_constant_and_a_method_count():
    text = BASE["pkg/model.py"]
    assert compare(BASE, dict(BASE, **{"pkg/model.py": text.replace("LIMIT = 15", "LIMIT = 16")})) == [
        "changed: LIMIT ="
    ]
    assert compare(BASE, dict(BASE, **{"pkg/model.py": text.replace('return "x"', 'return "y"')})) == [
        "changed: class Snapshot"
    ]


def test_a_decorator_counts():
    head = dict(BASE, **{"pkg/units.py": "@cache\ndef to_days(hours):\n    return hours / 8\n"})
    assert compare(BASE, head) == ["changed: def to_days"]


def test_docstrings_count_unless_left_out():
    head = moved(**{"Return the sum of ``values``, scaled.": "Sum ``values`` and scale the result."})
    assert compare(BASE, head) == ["changed: def total"]
    assert compare(BASE, head, ignore_docstrings=True) == []
    code = moved(**{"sum(values)": "max(values)"})
    assert compare(BASE, code, ignore_docstrings=True) == ["changed: def total"]  # the code still counts


def test_a_docstring_added_to_a_function_without_one_is_left_out_too():
    head = dict(BASE, **{"pkg/units.py": 'def to_days(hours):\n    """Convert."""\n    return hours / 8\n'})
    assert compare(BASE, head) == ["changed: def to_days"]
    assert compare(BASE, head, ignore_docstrings=True) == []


def test_the_same_definition_in_two_files_is_counted_twice():
    twice = dict(BASE, **{"pkg/other.py": BASE["pkg/units.py"]})
    assert compare(twice, BASE) == ["removed: def to_days"]


def test_the_report_says_where_a_definition_lives_and_which_lines_changed():
    text = report(differences(BASE, moved(**{"sum(values)": "max(values)"})))
    assert text.splitlines() == [
        "1 definition(s) differ: 1 changed",
        "",
        "CHANGED  def total  (was in pkg/model.py, now in pkg/sub/values.py)",
        "    before, line 12:  return to_days(sum(values)) * scale",
        "    after,  line 9:  return to_days(max(values)) * scale",
    ]


def test_the_report_names_the_file_of_a_removed_or_added_definition():
    head = dict(BASE, **{"pkg/units.py": "def to_weeks(hours):\n    return hours / 40\n"})
    assert report(differences(BASE, head)).splitlines() == [
        "2 definition(s) differ: 1 removed, 1 added",
        "",
        "REMOVED  def to_days  (was in pkg/units.py)",
        "",
        "ADDED  def to_weeks  (now in pkg/units.py)",
    ]


def test_a_change_in_place_names_the_file_once():
    text = BASE["pkg/model.py"].replace("LIMIT = 15", "LIMIT = 16")
    assert report(differences(BASE, dict(BASE, **{"pkg/model.py": text}))).splitlines()[2:] == [
        "CHANGED  LIMIT =  (in pkg/model.py)",
        "    before, line 5:  LIMIT = 15",
        "    after,  line 5:  LIMIT = 16",
    ]


def test_the_report_shows_a_deferred_import_only_when_its_names_change():
    lines = report(differences(BASE, moved(**{"import to_days": "import to_hours"}))).splitlines()
    assert lines[3:5] == [
        "    before, line 10:  from .units import to_days  # deferred",
        "    after,  line 7:  from ..units import to_hours  # deferred",
    ]


def test_a_definition_that_only_changed_its_name_is_a_rename():
    head = dict(BASE, **{"pkg/units.py": "def as_days(hours):\n    return hours / 8\n"})
    assert compare(BASE, head) == ["renamed: def to_days -> def as_days"]
    assert report(differences(BASE, head)).splitlines() == [
        "1 definition(s) differ: 1 renamed",
        "",
        "RENAMED  def to_days -> def as_days  (in pkg/units.py)",
    ]


def test_a_rename_with_another_body_is_a_removal_and_an_addition():
    head = dict(BASE, **{"pkg/units.py": "def as_days(hours):\n    return hours / 7\n"})
    assert compare(BASE, head) == ["added: def as_days", "removed: def to_days"]


def test_two_candidates_for_one_rename_are_not_guessed():
    base = dict(BASE, **{"pkg/other.py": "def in_days(hours):\n    return hours / 8\n"})
    head = dict(BASE, **{"pkg/units.py": "def as_days(hours):\n    return hours / 8\n"})
    assert compare(base, head) == ["added: def as_days", "removed: def in_days", "removed: def to_days"]


def test_the_report_names_the_method_a_changed_line_is_in():
    text = BASE["pkg/model.py"].replace('return "x"', 'return "y"')
    assert report(differences(BASE, dict(BASE, **{"pkg/model.py": text}))).splitlines()[2:] == [
        "CHANGED  class Snapshot  (in pkg/model.py)",
        "  in Snapshot.label",
        '    before, line 19:  return "x"',
        '    after,  line 19:  return "y"',
    ]


def test_the_report_shows_a_decorator_that_changed():
    base = dict(BASE, **{"pkg/units.py": "@cache\ndef to_days(hours):\n    return hours / 8\n"})
    head = dict(BASE, **{"pkg/units.py": "@lru_cache\ndef to_days(hours):\n    return hours / 8\n"})
    assert report(differences(base, head)).splitlines()[2:] == [
        "CHANGED  def to_days  (in pkg/units.py)",
        "    before, line 1:  @cache",
        "    after,  line 1:  @lru_cache",
    ]


def test_a_line_separator_inside_a_string_does_not_shift_the_lines():
    """U+2028 in a literal is not a new line for Python: the text kept for the definitions after it
    must still be theirs (xer/parser.py held one)."""
    text = 'SEPARATORS = " "\n\n\ndef first():\n    return 1\n\n\ndef second():\n    return 2\n'
    head = {"pkg/a.py": text.replace("return 2", "return 3")}
    assert report(differences({"pkg/a.py": text}, head)).splitlines()[2:] == [
        "CHANGED  def second  (in pkg/a.py)",
        "    before, line 9:  return 2",
        "    after,  line 9:  return 3",
    ]


def two_files(a: str, b: str) -> dict[str, str]:
    return {"pkg/a.py": a, "pkg/b.py": b}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("X = 1\nX = 2\n", "X = 2\nX = 1\n"),
        ("page = build()\npage.run()\n", "page.run()\npage = build()\n"),
        (
            "@rule\ndef first():\n    pass\n\n\n@rule\ndef second():\n    pass\n",
            "@rule\ndef second():\n    pass\n\n\n@rule\ndef first():\n    pass\n",
        ),
    ],
    ids=["two assignments", "a statement before its name", "decorated functions"],
)
def test_statements_reordered_in_a_file_are_reported(before, after):
    """A module runs from top to bottom: what runs at import changes with the order of its statements."""
    assert compare({"pkg/a.py": before}, {"pkg/a.py": after}) == ["reordered: pkg/a.py"]


@pytest.mark.oracle("property")
def test_plain_functions_reordered_and_statements_moved_away_are_the_same_code():
    one, two = "def one():\n    return 1\n", "def two():\n    return 2\n"
    assert compare({"pkg/a.py": one + two}, {"pkg/a.py": two + one}) == []
    head = two_files("A = 1\nC = 3\n", "B = 2\n")
    assert compare({"pkg/a.py": "A = 1\nB = 2\nC = 3\n"}, head) == []


@pytest.mark.oracle("property")
def test_two_files_that_exchange_a_definition_are_reported():
    base = two_files("DAYS = 14\n", "DAYS = 31\n")
    head = two_files("DAYS = 31\n", "DAYS = 14\n")
    assert compare(base, head) == ["exchanged: DAYS ="]
    assert report(differences(base, head)).splitlines()[2:] == ["EXCHANGED  DAYS =  (in pkg/a.py, pkg/b.py)"]


@pytest.mark.oracle("property")
def test_one_of_two_definitions_of_a_name_moved_to_a_third_file_is_the_same_code():
    base = two_files("DAYS = 14\n", "DAYS = 31\n")
    head = {"pkg/c.py": "DAYS = 14\n", "pkg/b.py": "DAYS = 31\n"}
    assert compare(base, head) == []


@pytest.mark.oracle("property")
def test_another_name_imported_under_the_same_alias_is_a_change():
    base = {"pkg/a.py": "def f(x):\n    from math import floor as snap\n\n    return snap(x)\n"}
    head = {"pkg/a.py": base["pkg/a.py"].replace("floor", "ceil")}
    assert compare(base, head) == ["changed: def f"]
    assert "before, line 2:  from math import floor as snap" in report(differences(base, head))


@pytest.mark.oracle("property")
def test_a_file_that_is_not_python_is_compared_by_its_content_wherever_it_lives():
    base = {"src/xerscope/viz/gantt.js": b"a()", "src/xerscope/x.toml": b"t = 1", "src/xerscope/old.css": b"c"}
    moved_js = {"src/xerscope/viz/js/gantt.js": b"a()", "src/xerscope/x.toml": b"t = 1", "src/xerscope/old.css": b"c"}
    assert file_differences(base, moved_js) == []
    head = {"src/xerscope/viz/gantt.js": b"b()", "src/xerscope/x.toml": b"t = 1", "src/xerscope/new.woff2": b"\xff"}
    assert file_differences(base, head) == [
        "added: src/xerscope/new.woff2",
        "removed: src/xerscope/old.css",
        "changed: src/xerscope/viz/gantt.js",
    ]


@pytest.mark.oracle("property")
def test_both_revisions_are_read_as_utf_8_whatever_the_locale(tmp_path):
    """Python's default text encoding is the locale's (io, "Text Encoding"): cp1252 on Windows before 3.15."""
    env = os.environ | {"PYTHONUTF8": "0", "LC_ALL": "POSIX", "PYTHONCOERCECLOCALE": "0", "PYTHONIOENCODING": "utf-8"}
    code = (
        "import sys; sys.path.insert(0, 'scripts'); import same_code; "
        "assert same_code.read_version('HEAD') and same_code.read_other_files('HEAD')"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, check=False)
    assert done.returncode == 0, done.stderr.decode()


@pytest.mark.oracle("property")
def test_the_command_fails_on_another_file_of_src_and_lists_what_it_does_not_compare(tmp_path, monkeypatch, capsys):
    """In a throwaway repository: the code is the same, a script of a page and a workflow are not."""
    import same_code

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path, check=True)

    page = tmp_path / "src" / "xerscope" / "page.js"
    page.parent.mkdir(parents=True)
    page.write_text("a()", encoding="utf-8")
    (tmp_path / "ci.yml").write_text("a: 1", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "base")
    monkeypatch.setattr(same_code, "ROOT", tmp_path)
    assert same_code.main(["HEAD"]) == 0
    (tmp_path / "ci.yml").write_text("a: 2", encoding="utf-8")
    assert same_code.main(["HEAD"]) == 0
    assert "  ci.yml" in capsys.readouterr().out.splitlines()
    page.write_text("b()", encoding="utf-8")
    assert same_code.main(["HEAD"]) == 1
    assert "changed: src/xerscope/page.js" in capsys.readouterr().out
