"""scripts/check_value_justification.py on made-up base/head files and pull request descriptions."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "check_value_justification.py"
_spec = importlib.util.spec_from_file_location("check_value_justification", SCRIPT)
cvj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cvj)

GOLDEN = cvj.GOLDEN
FLOORS = cvj.FLOORS_FILE
DCMA = "src/xerscope/standards/dcma.toml"


def golden(value, status="pass", flagged=("K5040",)):
    metric = {"flagged": list(flagged), "status": status, "value": value}
    return json.dumps({"demo": {"A_2026-08-31.xer": {"DCMA/DCMA-01": metric}}})


def floors_file(**floors):
    return f'"""doc"""\n\nimport pytest\n\nFLOORS = {floors!r}\n\nDATES = ["early_start"]\n'


def standard(target="<= 5%", source="PAM 200.1 §4.1", params=None):
    params_line = f"params = {{ max_days = {params} }}\n" if params is not None else ""
    return (
        '[standard]\nid = "DCMA"\nname = "DCMA 14-Point"\n\n'
        f'[[metric]]\nid = "DCMA-01"\nname = "Logic"\nrule = "dcma_01_logic"\ntarget = "{target}"\n'
        f'{params_line}source = "{source}"\n'
    )


def test_nothing_moved_needs_no_line():
    files = {GOLDEN: (golden(4.17), golden(4.17)), FLOORS: (floors_file(H1=1.0), floors_file(H1=1.0))}
    assert cvj.check(files, "") == ([], [])


def test_a_moved_golden_value_needs_its_line():
    files = {GOLDEN: (golden(4.17), golden(8.33, flagged=("K5040", "K5050")))}
    lowered, missing = cvj.check(files, "")
    assert lowered == []
    assert missing == [
        'demo/A_2026-08-31.xer/DCMA/DCMA-01/flagged: ["K5040"] -> ["K5040", "K5050"] — <source>',
        "demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — <source>",
    ]


def test_the_printed_line_completed_with_a_source_justifies_the_value():
    files = {GOLDEN: (golden(4.17, status="pass"), golden(8.33, status="fail"))}
    body = """## Change

- demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — PAM 200.1 §4.1, hand count in test_rules.py
* demo/A_2026-08-31.xer/DCMA/DCMA-01/status: "pass" -> "fail" — same
"""
    assert cvj.check(files, body) == ([], [])


def test_a_line_without_source_or_with_other_values_does_not_count():
    files = {GOLDEN: (golden(4.17), golden(8.33))}
    for body in (
        "demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33",  # no source
        "demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — <source>".replace("<source>", ""),
        "demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 9.0 — P6 export",  # not the new value
        "DCMA-01: 4.17 -> 8.33 — P6 export",  # not the value's ID
    ):
        assert cvj.check(files, body)[1] == ["demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — <source>"], body


@pytest.mark.oracle("property")
@pytest.mark.parametrize("source", ["<source>", "<source> TODO", "see <source>", ".", "?!", "—"])
def test_a_source_left_to_write_is_no_source(source):
    """The printed line says "<source> replaced by its evidence": left in place, or with no letter or digit
    in its stead, the value has no evidence."""
    files = {GOLDEN: (golden(4.17), golden(8.33))}
    line = "demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — "
    assert cvj.check(files, line + source)[1] == [line + "<source>"]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("source", ["P6 export", "same", "§4", "7", "été 2026"])
def test_a_source_with_a_letter_or_a_digit_counts(source):
    files = {GOLDEN: (golden(4.17), golden(8.33))}
    body = f"demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — {source}"
    assert cvj.check(files, body) == ([], [])


def test_a_line_inside_an_html_comment_does_not_count():
    files = {FLOORS: (floors_file(H10=0.96), floors_file(H10=0.97))}
    body = "<!-- e.g.\nFLOORS/H10: 0.96 -> 0.97 — held-out corpus\n-->"
    assert cvj.check(files, body)[1] == ["FLOORS/H10: 0.96 -> 0.97 — <source>"]


def test_added_and_removed_golden_values_read_absent():
    old = json.dumps({"demo": {"A.xer": {"P6/P6-01": {"value": 1.0}}}})
    new = json.dumps({"demo": {"A.xer": {"P6/P6-02": {"value": 2.0}}}})
    assert cvj.check({GOLDEN: (old, new)}, "")[1] == [
        "demo/A.xer/P6/P6-01/value: 1.0 -> absent — <source>",
        "demo/A.xer/P6/P6-02/value: absent -> 2.0 — <source>",
    ]


def test_a_floor_raised_needs_its_line_and_is_not_lowered():
    files = {FLOORS: (floors_file(H1=0.99, H2=0.9), floors_file(H1=1.0, H2=0.9))}
    assert cvj.check(files, "") == ([], ["FLOORS/H1: 0.99 -> 1.0 — <source>"])
    assert cvj.check(files, "FLOORS/H1: 0.99 -> 1.0 — test_p6_heldout on corpus pin abc123") == ([], [])


def test_a_floor_lowered_or_removed_fails_even_when_justified():
    files = {FLOORS: (floors_file(H1=0.99, H2=0.9), floors_file(H1=0.98))}
    body = "FLOORS/H1: 0.99 -> 0.98 — regression accepted\nFLOORS/H2: 0.9 -> absent — set dropped"
    lowered, missing = cvj.check(files, body)
    assert lowered == ["FLOORS/H1: 0.99 -> 0.98 lowered", "FLOORS/H2: 0.9 removed"]
    assert missing == []


def test_a_standard_target_and_param_need_a_line_prose_does_not():
    files = {DCMA: (standard(params=44), standard(target="<= 4%", source="PAM 200.1 §4.1, reworded", params=45))}
    assert cvj.check(files, "")[1] == [
        "dcma/DCMA-01.params.max_days: 44 -> 45 — <source>",
        'dcma/DCMA-01.target: "<= 5%" -> "<= 4%" — <source>',
    ]


def test_a_new_standard_file_lists_its_values_from_absent():
    lines = cvj.check({"src/xerscope/standards/new.toml": (None, standard())}, "")[1]
    assert lines == [
        'new.id: absent -> "DCMA" — <source>',
        'new/DCMA-01.rule: absent -> "dcma_01_logic" — <source>',
        'new/DCMA-01.target: absent -> "<= 5%" — <source>',
    ]


def test_the_command_reads_the_base_commit_and_the_description(tmp_path):
    """End to end in a throwaway repository: a lowered floor and an unjustified golden value fail."""

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path, check=True)

    (tmp_path / "tests" / "golden").mkdir(parents=True)
    (tmp_path / "src" / "xerscope" / "standards").mkdir(parents=True)
    (tmp_path / GOLDEN).write_text(golden(4.17), encoding="utf-8")
    (tmp_path / FLOORS).write_text(floors_file(H1=0.99), encoding="utf-8")
    (tmp_path / DCMA).write_text(standard(), encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True)
    base = base.stdout.strip()

    def run(body):
        env = {**os.environ, "PR_BODY": body}
        return subprocess.run(
            [sys.executable, str(SCRIPT), base], cwd=tmp_path, capture_output=True, text=True, env=env, check=False
        )

    assert run("").returncode == 0
    (tmp_path / GOLDEN).write_text(golden(8.33), encoding="utf-8")
    (tmp_path / FLOORS).write_text(floors_file(H1=0.98), encoding="utf-8")
    out = run("")
    assert out.returncode == 1
    assert "FLOORS/H1: 0.99 -> 0.98 lowered" in out.stdout
    assert "demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — <source>" in out.stdout
    (tmp_path / FLOORS).write_text(floors_file(H1=0.99), encoding="utf-8")
    assert run("demo/A_2026-08-31.xer/DCMA/DCMA-01/value: 4.17 -> 8.33 — P6 export").returncode == 0
    # a lowered floor alone fails the command, even with its justification line: "FLOORS only go up"
    (tmp_path / GOLDEN).write_text(golden(4.17), encoding="utf-8")
    (tmp_path / FLOORS).write_text(floors_file(H1=0.98), encoding="utf-8")
    out = run("FLOORS/H1: 0.99 -> 0.98 — reason")
    assert out.returncode == 1
    assert "FLOORS/H1: 0.99 -> 0.98 lowered" in out.stdout
    assert "Every moved value is justified" not in out.stdout


FITNESS = cvj.FITNESS


def baseline(mypy=100, **module):
    row = {"mi": 45.0, "mi_rank": "A", "cc_max": 12, "cc_over_15": 0, "clones": 0, "near_clones": 0} | module
    return json.dumps(
        {"modules": {"analysis/schedule/cpm.py": row}, "global": {"mypy_errors": mypy, "import_contracts": 11}}
    )


def test_a_fitness_measure_that_gets_worse_needs_its_line():
    files = {FITNESS: (baseline(), baseline(mypy=102, cc_max=14))}
    assert cvj.check(files, "") == (
        [],
        [
            "fitness/analysis/schedule/cpm.py.cc_max: 12 -> 14 — <source>",
            "fitness/global.mypy_errors: 100 -> 102 — <source>",
        ],
    )
    body = (
        "fitness/analysis/schedule/cpm.py.cc_max: 12 -> 14 — one more branch, PR3\n"
        "fitness/global.mypy_errors: 100 -> 102 — PR1"
    )
    assert cvj.check(files, body) == ([], [])


def test_a_fitness_measure_that_improves_needs_no_line():
    assert cvj.check({FITNESS: (baseline(mypy=100, cc_max=12), baseline(mypy=90, cc_max=9))}, "") == ([], [])


def test_a_lower_maintainability_rank_needs_its_line_and_a_better_one_does_not():
    assert cvj.check({FITNESS: (baseline(), baseline(mi_rank="B"))}, "") == (
        [],
        ['fitness/analysis/schedule/cpm.py.mi_rank: "A" -> "B" — <source>'],
    )
    assert cvj.check({FITNESS: (baseline(mi_rank="C"), baseline(mi_rank="A"))}, "") == ([], [])


def test_measures_fitness_reports_without_checking_are_free():
    head = json.loads(baseline(mi=12.0, near_clones=3))
    head["global"]["import_contracts"] = 12
    assert cvj.check({FITNESS: (baseline(), json.dumps(head))}, "") == ([], [])


def test_a_new_module_is_held_to_the_new_module_rule_and_a_removed_one_is_free():
    new = json.loads(baseline())
    new["modules"]["viz/new.py"] = {"mi": 9.0, "mi_rank": "C", "cc_max": 20, "cc_over_15": 1, "clones": 0}
    assert cvj.check({FITNESS: (baseline(), json.dumps(new))}, "") == (
        [],
        [
            "fitness/viz/new.py.cc_max: absent -> 20 — <source>",
            "fitness/viz/new.py.cc_over_15: absent -> 1 — <source>",
            'fitness/viz/new.py.mi_rank: absent -> "C" — <source>',
        ],
    )
    assert cvj.check({FITNESS: (json.dumps(new), baseline())}, "") == ([], [])


def test_the_baseline_is_watched_owned_and_blocking():
    """The check reads the baseline at the base commit, its owner is asked for review, and the
    fitness job fails the run when a measure is worse."""
    assert FITNESS in cvj.watched("HEAD")
    assert "/tests/fitness_baseline.json" in (ROOT / ".github" / "CODEOWNERS").read_text()
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    job = workflow[workflow.index("\n  fitness:") :]
    job = job[: job.index("\n  audit:")]
    assert "continue-on-error" not in job and "--check tests/fitness_baseline.json" in job


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("maximum", "needs_a_line"), [(15, False), (16, True)])
def test_a_new_module_has_free_functions_up_to_15(maximum, needs_a_line):
    """ADR-0012, the rule scripts/fitness.py applies to a new module: rank A, no function above 15, no clone."""
    head = json.loads(baseline())
    head["modules"]["viz/new.py"] = {"mi_rank": "A", "cc_max": maximum, "cognitive_max": 1, "cc_over_15": 0}
    missing = cvj.check({FITNESS: (baseline(), json.dumps(head))}, "")[1]
    assert missing == ([f"fitness/viz/new.py.cc_max: absent -> {maximum} — <source>"] if needs_a_line else [])


@pytest.mark.oracle("property")
def test_the_row_of_a_module_that_is_still_in_src_needs_its_lines_to_go():
    """Without its row, a module is only held to the rule of a new one: what it carried is no longer held."""
    without = json.loads(baseline())
    del without["modules"]["analysis/schedule/cpm.py"]
    files = {FITNESS: (baseline(), json.dumps(without))}
    assert cvj.check(files, "", modules={"analysis/schedule/cpm.py"})[1] == [
        f"fitness/analysis/schedule/cpm.py.{measure}: {old} -> absent — <source>"
        for measure, old in (("cc_max", 12), ("cc_over_15", 0), ("clones", 0), ("mi_rank", '"A"'))
    ]
    assert cvj.check(files, "", modules=set())[1] == []
    assert "analysis/schedule/cpm.py" in cvj.source_modules()


MUTATION = "tests/mutation_baseline.json"
READABLE = "tests/test_readable_code.py"
MARKERS = "tests/test_oracle_marker_ceiling.py"
DOCSTRINGS = "tests/test_docstrings.py"
ARCHITECTURE = "tests/test_architecture.py"


def mutation(**modules):
    """A mutation baseline of {module: (killed, mutants)}."""
    return json.dumps({name: {"mutants": mutants, "killed": killed} for name, (killed, mutants) in modules.items()})


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "head",
    [(599, 1000), (600, 1001), (0, 1000), (0, 0)],
    ids=["one mutant less killed", "one mutant more", "none killed", "no mutant"],
)
def test_a_lower_mutation_share_needs_its_line(head):
    """600 killed of 1000 in the base: each head has a lower share (ADR-0013, the score never drops)."""
    files = {MUTATION: (mutation(a=(600, 1000)), mutation(a=head))}
    line = f'mutation/a: "600/1000" -> "{head[0]}/{head[1]}"'
    assert cvj.check(files, "") == ([], [f"{line} — <source>"])
    assert cvj.check(files, f"{line} — why, and the pull request that brings it back") == ([], [])


@pytest.mark.oracle("property")
@pytest.mark.parametrize("head", [(600, 1000), (300, 500), (601, 1000), (600, 999)])
def test_a_mutation_share_that_holds_or_rises_is_free(head):
    assert cvj.check({MUTATION: (mutation(a=(600, 1000)), mutation(a=head))}, "") == ([], [])


@pytest.mark.oracle("property")
def test_a_module_that_leaves_the_mutation_baseline_needs_its_line_and_a_new_one_does_not():
    one, two = mutation(a=(6, 10)), mutation(a=(6, 10), b=(1, 10))
    assert cvj.check({MUTATION: (one, two)}, "") == ([], [])
    assert cvj.check({MUTATION: (two, one)}, "") == ([], ['mutation/b: "1/10" -> absent — <source>'])
    assert cvj.check({MUTATION: (one, None)}, "") == ([], ['mutation/a: "6/10" -> absent — <source>'])


def marker_ceiling(value):
    return f"MAX_UNMARKED = {value}\n"


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "later",
    [
        'FLOORS = {"H1": 0.5}',
        'FLOORS["H1"] = 0.5',
        "FLOORS.update(H1=0.5)",
        'FLOORS.pop("H1")',
        'FLOORS |= {"H1": 0.5}',
        'del FLOORS["H1"]',
    ],
)
def test_a_floor_changed_after_its_dict_fails(later):
    """The value the test reads is the last one, not the dict literal this script reads."""
    files = {FLOORS: (floors_file(H1=0.99), floors_file(H1=0.99) + later + "\n")}
    assert cvj.check(files, "") == (["FLOORS: bound or changed in more than one place"], [])


@pytest.mark.oracle("property")
@pytest.mark.parametrize("later", ["for name, floor in FLOORS.items():\n    pass", 'FLOORS.get("H1")'])
def test_a_floor_only_read_passes(later):
    files = {FLOORS: (floors_file(H1=0.99), floors_file(H1=0.99) + later + "\n")}
    assert cvj.check(files, "") == ([], [])


@pytest.mark.oracle("property")
def test_the_floors_of_the_repository_are_bound_once():
    head = (ROOT / FLOORS).read_text(encoding="utf-8")
    assert cvj.check({FLOORS: (head, head)}, "") == ([], [])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("path", "base", "head", "refused"),
    [
        (MARKERS, marker_ceiling(10), marker_ceiling(11), "MAX_UNMARKED: 10 -> 11 raised"),
        (MARKERS, marker_ceiling(10), "", "MAX_UNMARKED: 10 removed"),
        (MARKERS, marker_ceiling(10), None, "MAX_UNMARKED: 10 removed"),
        (READABLE, 'CEILINGS = {"a": 3}\n', 'CEILINGS = {"a": 4}\n', "CEILINGS/a: 3 -> 4 raised"),
        (READABLE, 'CEILINGS = {"a": 3, "b": 1}\n', 'CEILINGS = {"a": 3}\n', "CEILINGS/b: 1 removed"),
        (DOCSTRINGS, "MAX_DEBT = 5\n", "MAX_DEBT = 6\n", "MAX_DEBT: 5 -> 6 raised"),
        (DOCSTRINGS, 'LONG = {"a.py:f"}\n', 'LONG = {"a.py:f", "a.py:g"}\n', "LONG: a.py:g added"),
        (DOCSTRINGS, 'LONG = {"a.py:f"}\n', 'LONG = {"a.py:g"}\n', "LONG: a.py:g added"),
        (DOCSTRINGS, "MAX_LINES = 12\n", "MAX_LINES = 13\n", "MAX_LINES: 12 -> 13 raised"),
        (DOCSTRINGS, "MAX_LINES = 12\nMAX_DEBT = 5\n", "MAX_DEBT = 5\n", "MAX_LINES: 12 removed"),
        (READABLE, "MAX_NESTING = 2\n", "MAX_NESTING = 3\n", "MAX_NESTING: 2 -> 3 raised"),
        (ARCHITECTURE, "FOLDER_LIMIT = 10\n", "FOLDER_LIMIT = 11\n", "FOLDER_LIMIT: 10 -> 11 raised"),
    ],
)
def test_a_test_ceiling_loosened_fails_even_when_justified(path, base, head, refused):
    """ "A ceiling is never raised" (test_readable_code), "never raised" (MAX_UNMARKED), "only shrinks"
    (MAX_DEBT, LONG), and the limits of CONTRIBUTING.md ("two at most", "At most 12 lines") and of
    test_architecture (modules in one folder): a justification line changes nothing."""
    body = f"{refused.replace(' raised', '')} — reason"
    assert cvj.check({path: (base, head)}, body) == ([f"{path}: {refused}"], [])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("path", "base", "head"),
    [
        (MARKERS, marker_ceiling(10), marker_ceiling(10)),
        (MARKERS, marker_ceiling(10), marker_ceiling(9)),
        (MARKERS, None, marker_ceiling(10)),
        (READABLE, 'CEILINGS = {"a": 3}\n', 'CEILINGS = {"a": 2, "b": 7}\n'),
        (DOCSTRINGS, 'LONG = {"a.py:f", "a.py:g"}\n', 'LONG = {"a.py:f"}\n'),
        (DOCSTRINGS, 'LONG = {"a.py:f"}\n', 'LONG = {"b/a.py:f"}\n'),
        (DOCSTRINGS, "MAX_LINES = 12\n", "MAX_LINES = 11\n"),
    ],
    ids=["same", "lowered", "new file", "new counter", "docstring shortened", "module moved", "limit lowered"],
)
def test_a_test_ceiling_kept_lowered_or_new_passes(path, base, head):
    assert cvj.check({path: (base, head)}, "") == ([], [])


@pytest.mark.oracle("property")
def test_the_ratchets_of_the_repository_are_read():
    """A renamed or computed constant would be read as absent, and then nothing would hold it."""
    watched = cvj.watched("HEAD")
    assert len(cvj.mutation_values(watched[MUTATION][1])) == 3
    readable = cvj.ceilings(READABLE, watched[READABLE][1])
    assert len(readable) == 8 and "MAX_NESTING" in readable
    assert set(cvj.ceilings(MARKERS, watched[MARKERS][1])) == {"MAX_UNMARKED"}
    assert set(cvj.ceilings(DOCSTRINGS, watched[DOCSTRINGS][1])) == {"MAX_DEBT", "MAX_LINES"}
    assert set(cvj.ceilings(ARCHITECTURE, watched[ARCHITECTURE][1])) == {"FOLDER_LIMIT"}
    assert cvj.long_docstrings(watched[DOCSTRINGS][1])
