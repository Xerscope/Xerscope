"""The relationships of the Gantt: what is drawn, what changed, the longest path.

Expected values are read off the hand-made networks below. The line styles are P6's Trace Logic (solid =
driving); the DCMA checks named are those of the 14-Point Assessment on leads (2), lags (3) and types (4).
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from xerkit import hours, snap, todo

from xerscope.analysis.schedule.wbs import rollup
from xerscope.analysis.updates.relationship_changes import (
    relationship_changes,
    relationships_awaited,
)
from xerscope.viz import categorise, gantt_assets, gantt_data, gantt_rows
from xerscope.viz.gantt_logic import DRIVING, ON_PATH, P6_DRIVING, dcma_notes

FIRST, SECOND = "2026-03-02 08:00", "2026-03-09 08:00"


@pytest.fixture(scope="module")
def two_updates():
    """A (40 h) -> B (8 h) -> C (8 h) and D (8 h) -> B, E (8 h) alone; then D -> B goes, B -> C becomes FF with
    2 days of lag, and E, now 80 h, is tied to C: the longest path ran A, B, C and now runs E, C."""
    tasks = {code: todo(code, **hours(40 if code == "A" else 8)) for code in "ABCDE"}
    old = snap(list(tasks.values()), [("A", "B", "FS", 0), ("B", "C", "FS", 0), ("D", "B", "FS", 0)], data_date=FIRST)
    tasks["E"] = todo("E", **hours(80))
    new = snap(list(tasks.values()), [("A", "B", "FS", 0), ("B", "C", "FF", 16), ("E", "C", "FS", 0)],
               data_date=SECOND)  # fmt: skip
    return old, new


def _data(old, new) -> dict:
    tasks = new.activities.assign(category=categorise(new.activities))
    changes = relationship_changes(old, new)
    return gantt_data(gantt_rows(tasks, rollup(new)), links=changes.links, path=changes.path)


@pytest.mark.oracle("property")
def test_each_link_says_what_changed_and_whether_it_drives(two_updates):
    """D (8 h) does not drive B, which waits for A (40 h). E -> C is on the longest path; the deleted link
    never is. A deleted link breaks no check any more: it carries no note."""
    links = {(link[0][2:], link[1][2:]): link[2:] for link in _data(*two_updates)["links"]}
    assert links["A", "B"] == ["FS", "FS", "", DRIVING | P6_DRIVING, []]
    assert links["E", "C"] == ["FS", "FS", "added", DRIVING | ON_PATH | P6_DRIVING, []]
    assert links["D", "B"] == ["FS", "FS", "deleted", 0, []]
    link_type, label, change, _, notes = links["B", "C"]
    assert (link_type, label, change) == ("FF", "FS → FF+2d", "changed")
    assert notes == ["lag (DCMA-03)", "FF, not FS (DCMA-04)"]


@pytest.mark.oracle("property")
def test_rows_say_what_entered_and_left_the_longest_path(two_updates):
    rows = {row["code"]: row for row in _data(*two_updates)["rows"] if row["kind"] == "task"}
    assert {code: row["path_change"] for code, row in rows.items()} == {
        "A": "left", "B": "left", "C": "", "D": "", "E": "entered",
    }  # fmt: skip
    assert [code for code, row in sorted(rows.items()) if row["path"]] == ["C", "E"]


@pytest.mark.oracle("property")
def test_an_update_compared_with_itself_changes_nothing(two_updates):
    data = _data(two_updates[1], two_updates[1])
    assert {link[4] for link in data["links"]} == {""}
    assert {row.get("path_change", "") for row in data["rows"]} == {""}


@pytest.mark.oracle("property")
def test_a_pair_tied_twice_is_two_lines_and_a_change_is_said_once():
    """SS and FF between the same two activities, as P6 allows: one line each, on its own ends."""
    tasks = [todo(code, **hours(40)) for code in "AB"]
    old = snap(tasks, [("A", "B", "FS", 0)])
    new = snap(tasks, [("A", "B", "SS", 0), ("A", "B", "FF", 0)])
    same = [link[2:5] for link in _data(new, new)["links"]]
    assert same == [["FF", "FF", ""], ["SS", "SS", ""]]
    changed = [link[2:5] for link in _data(old, new)["links"]]
    assert changed == [["FF", "FS → FF, SS", "changed"], ["SS", "", "changed"]]


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("FS", []),
        ("FS+3d", ["lag (DCMA-03)"]),
        ("FS-0.5d", ["lead (DCMA-02)"]),
        ("SS", ["SS, not FS (DCMA-04)"]),
        ("FF-2d, SS+1d", ["lead (DCMA-02)", "FF, not FS (DCMA-04)", "lag (DCMA-03)", "SS, not FS (DCMA-04)"]),
    ],
)
def test_the_dcma_checks_a_relationship_is_read_by(label, expected):
    """DCMA 14-Point: 2 leads (negative lag), 3 lags (positive), 4 relationship types (FS expected)."""
    assert dcma_notes(label) == expected


HELPERS = """
const link = (from, to, flags, change = "") => readLink([from, to, "FS", "FS", change, flags, []]);
const at = (x, y) => ({ x, y, half: 6 });
console.log(JSON.stringify({
  path: [...drivingPathOf("C", [link("A", "B", 1), link("B", "C", 3), link("C", "A", 1), link("D", "C", 0),
                                link("E", "C", 1, "deleted")])].sort(),
  basis: [[1, true], [4, true], [5, true], [1, false], [4, false]].map(([flags, hasP6Driving]) => {
    const read = readLink(["A", "B", "FS", "FS", "", flags, []], hasP6Driving);
    return [read.isDriving, read.isRecalculatedDriving];
  }),
  family: [link("A", "B", 3, "added"), link("A", "B", 3), link("A", "B", 1), link("A", "B", 0)].map(linkFamily),
  down: linkCorners("FS", at(10, 13), at(50, 65), 0, 26),
  back: linkCorners("FS", at(50, 13), at(10, 65), 0, 26),
  finish: linkCorners("FF", at(50, 13), at(80, 65), 1, 26),
  spans: mergedSpans([[5, 9], [0, 3], [20, 30]], 2),
}));
"""


@pytest.mark.oracle("property")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_helpers_of_the_browser():
    """Run by node, by hand: C is driven by B, itself by A (a loop ends); D does not drive, E's link is gone.
    A change colours before the path, the path before driving. FS into a later bar comes down on its top edge
    (65 - 6), into an earlier one along the row's edge (65 - 13); FF goes round both finishes, one lane out
    (80 + 9 + 5). Spans 2 apart are one. What drives is read on P6's dates (flag 4) when the update has them,
    on the recalculation (flag 1) when it has none."""
    helpers = gantt_assets()["js"].split("export default", 1)[0]
    read_by_node = helpers + HELPERS  # on its standard input: a Windows command line stops at 32,767 characters
    printed = subprocess.run(
        ["node", "-"], input=read_by_node, capture_output=True, encoding="utf-8", check=True
    ).stdout
    assert json.loads(printed) == {
        "path": ["A", "B", "C"],
        "basis": [[False, True], [True, False], [True, True], [True, True], [False, False]],
        "family": ["added", "path", "driving", "other"],
        "down": [[10, 13], [54, 13], [54, 59]],
        "back": [[50, 13], [59, 13], [59, 52], [1, 52], [1, 65], [10, 65]],
        "finish": [[50, 13], [94, 13], [94, 65], [80, 65]],
        "spans": [[0, 9], [20, 30]],
    }


@pytest.mark.oracle("property")
def test_a_first_drawing_has_the_link_bar_and_no_link(two_updates):
    """Nothing to compute: no link, no path, the driving flags not known, and the chart told to ask for them."""
    new = two_updates[1]
    awaited = relationships_awaited()
    rows = gantt_rows(new.activities.assign(category=categorise(new.activities)), rollup(new))
    data = gantt_data(rows, links=awaited.links, path=awaited.path, logic_request=3)
    assert data["links"] == [] and awaited.path == {}
    assert data["isLogicPending"] and data["logicRequest"] == 3 and data["hasLogic"] and not data["isDrivingKnown"]
    assert not data["hasP6Driving"]
    assert not gantt_data(rows)["isLogicPending"]


# --- two relationships between the same two tasks, each read on its own ----------------------------------
#
# docs/user-guide.md, Driving relationships: "A relationship drives when the date it allows reaches the date of
# its successor". A from Mon 2 March, B tied to it twice, SS and FF. A 80 h, B 16 h: SS lets B start on 2 March,
# FF asks B to finish with A, Fri 13 17:00, so B starts Thu 12: FF holds it. A 16 h, B 80 h: B ends Fri 13 and
# FF asks only Tue 3 17:00: SS holds it.

TWICE = [("A", "B", "SS", 0), ("A", "B", "FF", 0)]
LONG_A = [todo("A", **hours(80)), todo("B", early_start_date="2026-03-12 08:00", **hours(16))]
LONG_B = [todo("A", early_end_date="2026-03-03 17:00", **hours(16)), todo("B", **hours(80))]


def _lines_of(old, new) -> dict:
    """Type -> (label, flags, notes) of the lines drawn."""
    return {link[2]: (link[3], link[5], link[6]) for link in _data(old, new)["links"]}


@pytest.mark.oracle("property")
@pytest.mark.parametrize("tasks, driving, other", [(LONG_A, "FF", "SS"), (LONG_B, "SS", "FF")])
def test_only_the_relationship_that_drives_is_drawn_driving(tasks, driving, other):
    update = snap(tasks, TWICE)
    flags = {link_type: line[1] for link_type, line in _lines_of(update, update).items()}
    assert flags == {driving: DRIVING | ON_PATH | P6_DRIVING, other: 0}


@pytest.mark.oracle("property")
def test_a_deleted_pair_keeps_which_of_its_relationships_drove():
    lines = _lines_of(snap(LONG_A, TWICE), snap(LONG_A, data_date=SECOND))
    assert {link_type: line[1] for link_type, line in lines.items()} == {"FF": DRIVING, "SS": 0}


@pytest.mark.oracle("property")
def test_each_line_of_a_changed_pair_has_its_own_flags_and_notes():
    lines = _lines_of(snap(LONG_A, TWICE), snap(LONG_A, [("A", "B", "SS", 0), ("A", "B", "FF", 8)]))
    assert lines["FF"][0] == "FF, SS → FF+1d, SS"
    assert lines["FF"][1] & DRIVING and lines["FF"][2] == ["lag (DCMA-03)", "FF, not FS (DCMA-04)"]
    assert lines["SS"][1] == 0 and lines["SS"][2] == ["SS, not FS (DCMA-04)"]
