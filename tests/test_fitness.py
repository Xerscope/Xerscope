"""scripts/fitness.py --check: a measure worse than the baseline fails, a better one is listed."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from fitness import compare  # noqa: E402


def module(**changes):
    row = {
        "mi": 45.0,
        "mi_rank": "A",
        "cc_max": 12,
        "cc_over_15": 0,
        "cognitive_max": 14,
        "cognitive_over_15": 0,
        "clones": 0,
        "near_clones": 0,
    }
    return row | changes


GLOBAL = {"mypy_errors": 100, "deptry_violations": 9, "import_contracts": 11, "import_contracts_broken": 0}


def result(modules, **changes):
    return {"modules": modules, "global": GLOBAL | changes}


BASELINE = result({"a.py": module(), "big.py": module(mi=0.0, mi_rank="C", cc_max=42, cc_over_15=11)})


def test_same_measures_pass():
    assert compare(BASELINE, BASELINE) == ([], [])


def test_module_leaving_rank_a_fails_while_mi_inside_the_rank_is_free():
    assert compare(result({"a.py": module(mi=21.0), "big.py": BASELINE["modules"]["big.py"]}), BASELINE) == ([], [])
    worse, _ = compare(result({"a.py": module(mi=19.0, mi_rank="B")}), BASELINE)
    assert worse == ["a.py mi_rank: A -> B"]


def test_each_count_or_maximum_that_goes_up_fails():
    current = result(
        {"a.py": module(cc_over_15=1, cc_max=16, cognitive_max=20, cognitive_over_15=1, clones=2)},
        mypy_errors=101,
        deptry_violations=10,
        import_contracts_broken=1,
    )
    worse, better = compare(current, BASELINE)
    assert sorted(worse) == [
        "a.py cc_max: 12 -> 16",
        "a.py cc_over_15: 0 -> 1",
        "a.py clones: 0 -> 2",
        "a.py cognitive_max: 14 -> 20",
        "a.py cognitive_over_15: 0 -> 1",
        "global deptry_violations: 9 -> 10",
        "global import_contracts_broken: 0 -> 1",
        "global mypy_errors: 100 -> 101",
    ]
    assert better == []


def test_near_clones_and_the_contract_count_are_reported_not_checked():
    current = result({"a.py": module(near_clones=5)}, import_contracts=12)
    assert compare(current, BASELINE) == ([], [])


def test_improvements_are_listed_and_pass():
    current = result({"big.py": module(mi=12.0, mi_rank="B", cc_max=30, cc_over_15=4)}, mypy_errors=90)
    worse, better = compare(current, BASELINE)
    assert worse == []
    assert sorted(better) == [
        "big.py cc_max: 42 -> 30",
        "big.py cc_over_15: 11 -> 4",
        "big.py mi_rank: C -> B",
        "global mypy_errors: 100 -> 90",
    ]


def test_new_module_must_be_rank_a_without_complex_function_or_clone():
    assert compare(result({"new.py": module(cc_max=15, cognitive_max=15)}), BASELINE) == ([], [])
    worse, _ = compare(result({"new.py": module(mi_rank="B", cc_over_15=1, cognitive_over_15=2, clones=1)}), BASELINE)
    assert sorted(worse) == [
        "new.py (new) cc_over_15: 1",
        "new.py (new) clones: 1",
        "new.py (new) cognitive_over_15: 2",
        "new.py (new) mi_rank: B",
    ]


def test_removed_module_is_not_a_regression():
    assert compare(result({}), BASELINE) == ([], [])


def test_the_summary_gives_what_remains_whatever_the_baseline_allows():
    from fitness import markdown, remaining

    measured = result(
        {
            "a.py": module(cc_over_15=2, cognitive_over_15=3, clones=1),
            "b.py": module(mi_rank="C", cc_over_15=1),
        },
        mypy_errors=169,
    )
    assert remaining(measured) == {
        "mypy errors": 169,
        "functions over 15, cyclomatic": 3,
        "functions over 15, cognitive": 3,
        "cloned functions": 1,
        "modules below rank A": 1,
    }
    summary = markdown(measured)  # no regression, no improvement: the totals are still there
    assert "### What remains" in summary and "| mypy errors | 169 |" in summary
    assert summary.index("### What remains") < summary.index("### By module")


def test_the_summary_lists_the_regressions_and_improvements_against_the_baseline():
    """scripts/fitness.py markdown: the "Against the baseline" section, after the per-module table, holds one
    "- worse: ..." line per regression and one "- better: ..." line per improvement; none when there is
    neither."""
    from fitness import markdown

    measured = result({"a.py": module()})
    summary = markdown(measured, worse=["a.py cc_over_15: 0 -> 2"], better=["b.py clones: 3 -> 1"])
    assert "### Against the baseline" in summary
    assert "- worse: a.py cc_over_15: 0 -> 2" in summary
    assert "- better: b.py clones: 3 -> 1" in summary
    assert summary.index("### By module") < summary.index("### Against the baseline")
    assert "### Against the baseline" not in markdown(measured)


@pytest.mark.oracle("property")
def test_a_module_beside_the_baseline_is_named_and_fails_nothing(tmp_path, monkeypatch, capsys):
    """A module the baseline does not list is only held to the rule of a new one (ADR-0012), and one it lists
    that no longer exists is compared with nothing: --check names both and keeps its verdict."""
    import fitness

    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(result({"a.py": module(), "gone.py": module()})), encoding="utf-8")
    monkeypatch.setattr(fitness, "measure", lambda: result({"a.py": module(), "new.py": module()}))
    assert fitness.main(["--out", str(tmp_path / "out.json"), "--check", str(baseline)]) == 0
    assert capsys.readouterr().out.splitlines() == ["not in the baseline: new.py", "gone: gone.py"]


@pytest.mark.oracle("property")
def test_a_checked_measure_the_baseline_does_not_hold_is_a_regression():
    """EVD-05, ratchets only move up: a measure deleted from the baseline, of a module or global, is one the
    ratchet no longer holds. near_clones is reported only (ADR-0012), so it is free."""
    row = {key: value for key, value in module(cognitive_max=28).items() if key not in ("cognitive_max", "near_clones")}
    baseline = {"modules": {"a.py": row}, "global": {k: v for k, v in GLOBAL.items() if k != "mypy_errors"}}
    worse, _ = compare(result({"a.py": module(cognitive_max=28)}), baseline)
    assert worse == ["a.py cognitive_max: not in the baseline", "global mypy_errors: not in the baseline"]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("comment", ["", "  # complexipy: ignore", "  # noqa: complexipy"])
def test_a_function_that_asks_complexipy_to_skip_it_is_still_scored(tmp_path, comment):
    """Seven nested loops score 1 + 2 + ... + 7 = 28 in cognitive complexity, whatever the comment says."""
    from fitness import cognitive_scores

    loops = "".join(f"{'    ' * depth}for i{depth} in x:\n" for depth in range(1, 8))
    path = tmp_path / "deep.py"
    path.write_text(f"def deep(x):{comment}\n{loops}{'    ' * 8}pass\n", encoding="utf-8")
    assert cognitive_scores(path) == [28]
