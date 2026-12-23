"""The CLI reads, in a P6 XML export of several baselines, the one the update names.

Source: Oracle, P6 Professional help, "Check Schedule": the baseline is the Project Baseline assigned to
the project, which an XER names in PROJECT.sum_base_proj_id. The export's own project can name another
one: its Project Baseline at the time of the export, not of the update.
"""

from __future__ import annotations

import pandas as pd
import pytest
from pmxmlkit import activity, baseline, pmxml_bytes
from xerkit import todo, xer_text

from xerscope import cli

pytestmark = pytest.mark.oracle("standard")

NAMED, OTHER, ABSENT = "50", "60", "70"
# the status date of each baseline, by which the command labels it
NAMED_DATE, OTHER_DATE = "2026-02-23", "2026-01-26"


def write_update(folder, name: str, pointer: str) -> str:
    """Write an update at 2 March 2026 whose task A runs from 2 to 6 March and that names ``pointer``."""
    task = todo("A", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00")
    path = folder / f"{name}.xer"
    project = {"sum_base_proj_id": pointer}
    path.write_text(xer_text([task], data_date="2026-03-02 08:00", project=project), encoding="cp1252")
    return str(path)


@pytest.fixture
def export(tmp_path) -> str:
    """Two baselines of A: the first holds 40 h and the second, the export's Project Baseline, 80 h."""
    named = baseline(NAMED, "BL-NAMED", [activity("A", "501", "2026-03-02T08:00:00", "2026-03-06T17:00:00", 40)])
    other = baseline(OTHER, "BL-OTHER", [activity("A", "601", "2026-02-02T08:00:00", "2026-02-13T17:00:00", 80)],
                     data_date="2026-01-26T08:00:00")  # fmt: skip
    path = tmp_path / "baselines.xml"
    path.write_bytes(pmxml_bytes([named, other], current_baseline=OTHER))
    return str(path)


def baselines_printed(capsys) -> list[str]:
    return [line.rsplit("· baseline ", 1)[1] for line in capsys.readouterr().out.splitlines() if "· baseline " in line]


def test_check_reads_the_baseline_each_update_names(capsys, tmp_path, export):
    updates = [write_update(tmp_path, "named", NAMED), write_update(tmp_path, "other", OTHER)]
    for update, status_date in zip(updates, (NAMED_DATE, OTHER_DATE), strict=True):
        assert cli.main(["check", update, "--baseline", export]) == 0
        assert [status_date in label for label in baselines_printed(capsys)] == [True]


@pytest.mark.parametrize("pointer", ["", ABSENT])
def test_check_reads_the_project_baseline_of_the_export_when_the_update_names_none_of_it(
    capsys, tmp_path, export, pointer
):
    assert cli.main(["check", write_update(tmp_path, "update", pointer), "--baseline", export]) == 0
    assert OTHER_DATE in baselines_printed(capsys)[0]


def test_check_counts_no_late_activity_against_the_baseline_named(tmp_path, export):
    """P6-12 (late activities): A finishes on 6 March as in the baseline named, not on 13 February as in the other."""
    out = tmp_path / "out.csv"
    cli.main(["check", write_update(tmp_path, "update", NAMED), "--baseline", export, "--out", str(out)])
    late = pd.read_csv(out).set_index("id").loc["P6-12"]
    assert (int(late["found"]), int(late["total"])) == (0, 1)


def test_pv_compare_plans_the_hours_of_the_baseline_named(capsys, tmp_path, export):
    """At 2 March 08:00 the baseline named has nothing planned yet (PV 0); the other had its 80 h done."""
    p6 = tmp_path / "p6.csv"
    p6.write_text("Activity ID,Planned Value Labor Units,Earned Value Labor Units,Schedule % Complete\nA,0,0,0\n")
    update = write_update(tmp_path, "update", NAMED)
    out = tmp_path / "pv"
    cli.main(["pv-compare", update, "--baseline", export, "--p6", str(p6), "--out", str(out)])
    assert pd.read_csv(out / "10_pv_p6_activities_in_gap.csv").empty
