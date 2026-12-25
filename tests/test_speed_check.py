"""scripts/speed_check.py: which measures of a run are slower than the base lets them be.

The browser run itself is the workflow speed.yml; nothing here opens a browser.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from speed_check import FLOOR_MS, TOLERANCE, allowance, markdown, slower_measures  # noqa: E402

pytestmark = pytest.mark.oracle("property")


def test_the_allowance_is_the_tolerance_and_the_floor_of_the_kind():
    """Hand calculation: 1,000 ms of a page run may take 1,000 x 1.30 + 100; 10 ms in the Gantt, 10 x 1.30 + 16."""
    assert (TOLERANCE, FLOOR_MS) == (0.30, {"page": 100.0, "gantt": 16.0})
    assert allowance("page health", 1000.0) == pytest.approx(1400.0)
    assert allowance("gantt click to sheet", 10.0) == pytest.approx(29.0)


@pytest.mark.parametrize(("now_ms", "is_slower"), [(1400.0, False), (1400.5, True), (200.0, False)])
def test_a_measure_is_slower_past_its_allowance_only(now_ms, is_slower):
    """Boundary: the allowance itself passes, half a millisecond more does not; a faster run passes."""
    lines = slower_measures({"page health": 1000.0}, {"page health": now_ms})
    assert bool(lines) is is_slower
    if is_slower:
        assert lines == ["page health: 1000 -> 1400 ms (allowed 1400)"]


def test_a_first_opening_and_a_new_measure_are_not_judged():
    """One sample of a first opening varies too much to judge; a page the base does not have has no base time."""
    base = {"page health": 1000.0, "first opening of health": 1000.0}
    head = {"page health": 1000.0, "first opening of health": 9000.0, "page added": 9000.0}
    assert slower_measures(base, head) == []


def test_the_table_shows_the_base_beside_each_measure():
    table = markdown({"page health": 687.4, "page added": 12.0}, {"page health": 700.0})
    assert table.splitlines()[2:] == ["| page health | 700 | 687 |", "| page added | – | 12 |"]
    assert markdown({"page health": 687.4}, None).splitlines()[2] == "| page health | – | 687 |"
