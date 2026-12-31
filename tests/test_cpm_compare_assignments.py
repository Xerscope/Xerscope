"""``compare_assignments``: what it says of a hand case, and that its table is built once per snapshot.

The expected values are hand calculations: data date Monday 2 March 2026 08:00, C8 = 8 h days.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import hours, labour_assignment, snap, todo

from xerscope.analysis.schedule import cpm

pytestmark = pytest.mark.oracle("property")

RESOURCE = {"rsrc_id": "R1", "rsrc_short_name": "R1", "rsrc_type": "RT_Labor", "clndr_id": "C8"}


def two_assigned_activities():
    """A and B, 16 h each on R1; the file stores A's remaining finish as Tuesday 17:00, nothing for B."""
    stored = dict(labour_assignment("A", "R1", 16), restart_date="2026-03-02 08:00", reend_date="2026-03-03 17:00")
    tasks = [todo("A", **hours(16)), todo("B", **hours(16))]
    return snap(tasks, resources=[RESOURCE], assign=[stored, labour_assignment("B", "R1", 16)])


def test_each_date_of_each_assignment_is_set_against_the_recalculation():
    table = cpm.compare_assignments(two_assigned_activities()).set_index(["task_code", "field"])
    assert len(table) == 8
    finish = table.loc[("A", "reend_date")]
    assert (finish["computed"], finish["gap_hr"], finish["agree"]) == (pd.Timestamp("2026-03-03 17:00"), 0, True)
    assert not table.loc[("B", "reend_date"), "agree"]  # nothing stored


def test_the_table_is_built_once_per_snapshot_and_each_caller_gets_a_copy(monkeypatch):
    """Health Integrity then Debug ask for it: each of the four fields compared once, not twice."""
    built = []
    original = cpm.comparison._compared_field
    monkeypatch.setattr(cpm.comparison, "_compared_field", lambda *field: built.append(1) or original(*field))
    snapshot = two_assigned_activities()
    first = cpm.compare_assignments(snapshot)
    first["agree"] = None
    second = cpm.compare_assignments(snapshot)
    assert len(built) == 4
    assert second["agree"].notna().all()


def test_a_delayed_recalculation_is_compared_but_not_kept():
    snapshot = two_assigned_activities()
    delayed = cpm.compare_assignments(snapshot, cpm.schedule(snapshot, extra_hours={"A": 8}))
    plain = cpm.compare_assignments(snapshot)
    assert not delayed["computed"].equals(plain["computed"])
