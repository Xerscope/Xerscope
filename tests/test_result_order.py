"""The order of what two updates compared give does not follow the hash seed of the process."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

CODES = "ABCDEFGH"
SCRIPT = """
from xerkit import active, hours, snap, todo
from xerscope.analysis.updates.delay_by_code import half_step_and_delays
from xerscope.analysis.updates.logic_graph import links_with_driving
from xerscope.analysis.updates.relationship_changes import relationship_changes

codes = "ABCDEFGH"
plan = snap([todo(code, **hours(40)) for code in codes])
running = dict(act_start_date="2026-03-02 08:00", target_drtn_hr_cnt="40", remain_drtn_hr_cnt="40")
later = snap([active(code, **running) for code in codes], data_date="2026-03-16 08:00")
print("".join(half_step_and_delays(plan, later)[1].duration_hr))
print("".join(relationship_changes(plan, later).path))
tied = snap(
    [todo("A", **hours(40)), todo("B", **hours(40))],
    [("A", "B", kind, 0) for kind in ("FS", "SS", "FF", "SF")],
)
print(" ".join(links_with_driving(tied, tied)["by_type"].iloc[0]))
"""


@pytest.mark.oracle("property")
@pytest.mark.parametrize("seed", ["1", "2", "3"])
def test_delays_paths_and_link_types_come_in_sorted_order_whatever_the_hash_seed(seed):
    """Eight parallel 5 day activities, none of which advanced in two weeks: each has a delay and each is on a
    longest path. Two activities tied by the four link types. Every list reads in sorted order."""
    environment = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=os.pathsep.join(sys.path))
    printed = subprocess.run(
        [sys.executable, "-c", SCRIPT], env=environment, capture_output=True, text=True, check=True
    )
    delayed, path, link_types = printed.stdout.splitlines()
    assert delayed == CODES
    assert path == CODES
    assert link_types == "FF FS SF SS"
