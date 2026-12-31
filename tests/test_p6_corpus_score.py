"""The held-out score counts every activity P6 scheduled, even one xerscope's recalculation loses.

``p6_heldout_score`` measures the share of P6's values xerscope reproduces. An activity P6 scheduled
and xerscope did not is six values xerscope got wrong; leaving it out would raise the share. WBS
summary activities are the one exception, by name: xerscope schedules none (``Snapshot.activities``).

The set folder is built here in the corpus layout (p6-results.csv, cases/<case>.xer), with no corpus
and no Java. P6's values are worked by hand: A 8 h -> B 8 h -> C 8 h, finish to start, on xerkit's
C8 calendar (Mon-Fri 08:00-12:00, 13:00-17:00) from the data date Mon 2 Mar 2026 08:00. Each takes
one working day; with no constraint the project finishes when C does, so every late date equals the
early one and every float is 0 h.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from xerkit import hours, todo, xer_text

from xerscope.cli import main
from xerscope.verify.p6_corpus import p6_heldout_score

pytestmark = pytest.mark.oracle("property")

CASE = "H0-01"

# case, task_code, status, early_start, early_finish, late_start, late_finish, total_float_hr, free_float_hr
P6_RESULTS = [
    (CASE, "A", "TK_NotStart", "2026-03-02 08:00", "2026-03-02 17:00", "2026-03-02 08:00", "2026-03-02 17:00", 0, 0),
    (CASE, "B", "TK_NotStart", "2026-03-03 08:00", "2026-03-03 17:00", "2026-03-03 08:00", "2026-03-03 17:00", 0, 0),
    (CASE, "C", "TK_NotStart", "2026-03-04 08:00", "2026-03-04 17:00", "2026-03-04 08:00", "2026-03-04 17:00", 0, 0),
]
# the WBS summary over A, B and C: P6 spans it from A's start to C's finish
WBS_SUMMARY_RESULT = (
    CASE, "W", "TK_NotStart", "2026-03-02 08:00", "2026-03-04 17:00", "2026-03-02 08:00", "2026-03-04 17:00", 0, 0,
)  # fmt: skip
HEADER = "case,task_code,status,early_start,early_finish,late_start,late_finish,total_float_hr,free_float_hr"


def _set_folder(tmp_path, with_wbs_summary: bool = False):
    """Write a one-case set in the corpus layout and return its folder."""
    set_folder = tmp_path / "H0"
    (set_folder / "cases").mkdir(parents=True)
    tasks = [todo("A", **hours(8)), todo("B", **hours(8)), todo("C", **hours(8))]
    results = list(P6_RESULTS)
    if with_wbs_summary:
        tasks.append(todo("W", task_type="TT_WBS", **hours(24)))
        results.append(WBS_SUMMARY_RESULT)
    links = [("A", "B", "FS", 0), ("B", "C", "FS", 0)]
    (set_folder / "cases" / f"{CASE}.xer").write_text(xer_text(tasks, links), encoding="cp1252")
    lines = [HEADER] + [",".join(str(value) for value in result) for result in results]
    (set_folder / "p6-results.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return set_folder


def _lose_activity(monkeypatch, task_code: str) -> None:
    """Make xerscope's recalculation drop one activity from its results."""
    from xerscope.analysis.schedule import cpm

    schedule = cpm.schedule

    def schedule_without_activity(*args, **kwargs):
        result = schedule(*args, **kwargs)
        return replace(result, frame=result.frame.drop(index=task_code))

    monkeypatch.setattr(cpm, "schedule", schedule_without_activity)


def test_every_activity_p6_scheduled_is_scored(tmp_path):
    """Control: three activities, six values each, all equal to the hand values."""
    score = p6_heldout_score(_set_folder(tmp_path))
    assert len(score) == 18
    assert sorted(set(score["task_code"])) == ["A", "B", "C"]
    assert score["agree"].all(), score[~score["agree"]][["task_code", "field", "p6", "xerscope"]]


def test_an_activity_xerscope_loses_is_six_values_that_differ(tmp_path, monkeypatch):
    """C is lost by the recalculation: its six P6 values count as six that differ, so the share is 12/18."""
    _lose_activity(monkeypatch, "C")
    score = p6_heldout_score(_set_folder(tmp_path))
    lost = score[score["task_code"] == "C"]
    assert len(score) == 18
    assert len(lost) == 6 and not lost["agree"].any()
    assert lost["xerscope"].isna().all()
    assert score["agree"].mean() == pytest.approx(12 / 18)


def test_a_wbs_summary_activity_is_left_out_by_name(tmp_path):
    """P6 gives dates for a WBS summary; xerscope schedules none, so they are not scored."""
    score = p6_heldout_score(_set_folder(tmp_path, with_wbs_summary=True))
    assert "W" not in set(score["task_code"])
    assert len(score) == 18
    assert score["agree"].all()


@pytest.mark.parametrize(
    ("record", "end_id"),
    [({"float_path_end": "B"}, "2"), ({"float_path_end": None}, ""), ({}, "77")],
    ids=["an activity code", "none held", "not recorded"],
)
def test_the_end_of_the_float_paths_p6_held_is_laid_over_the_case(tmp_path, record, end_id):
    """The options of the file name an id of another database (77): P6's record replaces it with the id of the
    activity it held, or empties it; a record that says nothing leaves it."""
    from xerscope.verify.p6_corpus import _apply_p6_import
    from xerscope.xer import read_xer

    path = tmp_path / "case.xer"
    tasks = [todo("A", **hours(8)), todo("B", **hours(8))]
    path.write_text(xer_text(tasks, sched={"key_activity_for_multiple_longest_paths": "77"}), encoding="cp1252")
    (tmp_path / "case.json").write_text(json.dumps(record), encoding="utf-8")
    raw = read_xer(path)
    _apply_p6_import(raw, tmp_path / "case.json")
    assert list(raw.tables["SCHEDOPTIONS"]["key_activity_for_multiple_longest_paths"]) == [end_id]


def test_a_case_xerscope_cannot_schedule_is_six_values_that_differ_per_activity(tmp_path):
    """H0-02 is A -> B -> A, a logic loop: its two activities are twelve values that differ beside the
    error row that names the case, so ``crosscheck --p6`` reads 18 of 30 and exits 1."""
    set_folder = _set_folder(tmp_path)
    tasks = [todo("A", **hours(8)), todo("B", **hours(8))]
    loop = xer_text(tasks, [("A", "B", "FS", 0), ("B", "A", "FS", 0)])
    (set_folder / "cases" / "H0-02.xer").write_text(loop, encoding="cp1252")
    with (set_folder / "p6-results.csv").open("a", encoding="utf-8") as results:
        for row in P6_RESULTS[:2]:
            results.write(",".join(str(value) for value in ("H0-02", *row[1:])) + "\n")
    score = p6_heldout_score(set_folder)
    assert list(score.loc[score["field"] == "error", "case"]) == ["H0-02"]
    values = score[score["field"] != "error"]
    assert len(values) == 30 and int(values["agree"].sum()) == 18
    assert main(["crosscheck", "--p6", str(set_folder)]) == 1


def test_a_case_without_its_file_stops_the_score(tmp_path, capsys):
    """p6-results.csv names H0-01: without cases/H0-01.xer the command ends with the file named, exit 2."""
    set_folder = _set_folder(tmp_path)
    (set_folder / "cases" / f"{CASE}.xer").unlink()
    with pytest.raises(SystemExit) as stop:
        main(["crosscheck", "--p6", str(set_folder)])
    assert stop.value.code == 2
    assert f"{CASE}.xer" in capsys.readouterr().err
