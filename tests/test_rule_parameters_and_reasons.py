"""Custom rules on external links, unread settings and reasons; each schedule is counted by hand."""

import pytest
from xerkit import DD, todo, with_second_project, xer_text

from xerscope.analysis import AnalysisContext
from xerscope.analysis.quality.rules import RULES
from xerscope.analysis.quality.standards import loads_standard
from xerscope.xer import build_snapshot, parse_text


def with_links_to_another_project(main: str, links_out: list[tuple[str, str]]):
    """``main`` plus, in project 2, one successor for each (task_id of project 1, pred_type) of ``links_out``."""
    codes = [f"X{number}" for number in range(len(links_out))]
    lines = with_second_project(main, "P2", codes, DD).splitlines()
    at = lines.index("%T\tTASKPRED")
    header = lines[at + 1].split("\t")[1:]
    for number, (predecessor_id, pred_type) in enumerate(links_out):
        row = dict.fromkeys(header, "")
        row.update(task_pred_id=str(900 + number), task_id=str(100 + number), pred_task_id=predecessor_id)
        row.update(proj_id="2", pred_proj_id="1", pred_type=pred_type, lag_hr_cnt="0")
        lines.insert(at + 2, "%R\t" + "\t".join(row[column] for column in header))
    return build_snapshot(parse_text("\n".join(lines) + "\n", source="t.xer"), "T")


def links_across_projects():
    """S starts A and C; B, D and E end on Z. A -> B is SS, and A drives a task of project 2 by FS. C only
    drives a task of project 2, by SS. D's only predecessor is an FF link from a project not in the file;
    E has an FF link from B and an SS link from a project not in the file. Task ids follow the list: A is 2."""
    main = xer_text(
        [
            todo("S", early_start_date="2026-02-23 08:00"),  # alone on the earliest start: the first task
            todo("A"),
            todo("B"),
            todo("C"),
            todo("D"),
            todo("E"),
            todo("Z", early_end_date="2026-03-31 17:00"),  # alone on the latest finish: the last task
        ],
        [
            ("S", "A", "FS", 0),
            ("A", "B", "SS", 0),
            ("S", "C", "FS", 0),
            ("B", "E", "FF", 0),
            ("B", "Z", "FS", 0),
            ("D", "Z", "FS", 0),
            ("E", "Z", "FS", 0),
            ("Y1", "D", "FF", 0, "3"),
            ("Y2", "E", "SS", 0, "3"),
        ],
    )
    return with_links_to_another_project(main, [("2", "PR_FS"), ("4", "PR_SS")])


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(("end", "flagged"), [("finish", ["C"]), ("start", ["D"])])
def test_dangling_counts_a_link_to_another_project_by_its_type(end, flagged):
    """DECM 06A204b, assumptions 1 and 2: an open start has "only finish to finish, start to finish, or
    blanks for predecessor", an open finish "only start to start, start to finish, or blanks for successor",
    with no distinction of project. A's FS successor closes its finish; C has only SS; D only FF; E has SS."""
    result = RULES["dangling"].function(AnalysisContext(links_across_projects()), end=end, exclude=[])

    assert sorted(result.flagged["task_code"]) == flagged


@pytest.mark.oracle("standard")
def test_missing_logic_dangling_reads_an_external_link_as_dangling_does():
    """The same schedule and source (DECM 06A204b, assumptions 1 and 2). By hand: S has no predecessor, Z no
    successor, C drives by SS only, D is driven by FF only."""
    result = RULES["missing_logic"].function(AnalysisContext(links_across_projects()), exclude=[], dangling=True)

    assert dict(zip(result.flagged["task_code"], result.flagged["reason"], strict=True)) == {
        "S": "no predecessor",
        "Z": "no successor",
        "C": "dangling finish (no FS/FF successor)",
        "D": "dangling start (no FS/SS predecessor)",
    }


@pytest.mark.oracle("property")
def test_bei_from_the_baseline_refuses_the_setting_it_does_not_read():
    """A setting a rule would ignore is refused when the standard is read, as ``value_max`` is."""
    text = """
[standard]
id = "T"
name = "t"
[[metric]]
id = "T-1"
name = "BEI"
rule = "bei"
target = ">= 0.95"
params = { due_from = "baseline", missing_baseline = "ignore" }
"""
    with pytest.raises(ValueError, match=r"T-1.*bei\.missing_baseline"):
        loads_standard(text)
    loads_standard(text.replace('due_from = "baseline", ', ""))  # read there: accepted
