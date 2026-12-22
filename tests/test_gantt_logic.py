"""The relationships of the Gantt: what is drawn, what changed, the longest path and the update strip.

Expected values are read off the hand-made networks below. The line styles are P6's Trace Logic (solid =
driving); the DCMA checks named are those of the 14-Point Assessment on leads (2), lags (3) and types (4).
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess

import pytest
from xerkit import hours, snap, todo

from xerscope.analysis.relationship_changes import (
    changes_by_update,
    relationship_changes,
    relationships_awaited,
    updates_listed,
)
from xerscope.analysis.wbs import rollup
from xerscope.store import SnapshotStore
from xerscope.viz import categorise, gantt_assets, gantt_data, gantt_rows
from xerscope.viz.gantt_logic import DRIVING, ON_PATH, dcma_notes, update_strip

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
    assert links["A", "B"] == ["FS", "FS", "", DRIVING, []]
    assert links["E", "C"] == ["FS", "FS", "added", DRIVING | ON_PATH, []]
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


@pytest.mark.oracle("property")
def test_the_strip_counts_each_update_against_the_one_before(two_updates):
    """One link added, one deleted, one changed in the second update; nothing on the first."""
    old, new = (dataclasses.replace(update, source=name) for update, name in zip(two_updates, "ab", strict=True))
    store = SnapshotStore([old, new])
    updates = changes_by_update(store)
    assert updates[["added", "deleted", "changed"]].values.tolist() == [[0, 0, 0], [1, 1, 1]]
    first, second = update_strip(updates, store.labels[1])
    assert (first["shift"], first["shown"], second["shown"]) == (None, False, True)
    assert second["date"] == "09 Mar 2026" and second["shift"] == round(store.summary["finish_shift_wd"].iloc[1], 1)
    json.dumps([first, second])


HELPERS = """
const link = (from, to, flags, change = "") => readLink([from, to, "FS", "FS", change, flags, []]);
const at = (x, y) => ({ x, y, half: 6 });
console.log(JSON.stringify({
  path: [...drivingPathOf("C", [link("A", "B", 1), link("B", "C", 3), link("C", "A", 1), link("D", "C", 0),
                                link("E", "C", 1, "deleted")])].sort(),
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
    (80 + 9 + 5). Spans 2 apart are one."""
    helpers = gantt_assets()["js"].split("export default", 1)[0]
    printed = subprocess.run(["node", "-e", helpers + HELPERS], capture_output=True, text=True, check=True).stdout
    assert json.loads(printed) == {
        "path": ["A", "B", "C"],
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
    assert not gantt_data(rows)["isLogicPending"]


@pytest.mark.oracle("property")
def test_the_updates_of_a_first_drawing_are_listed_without_their_tallies(two_updates):
    """Same updates, dates and move of the finish as ``changes_by_update``; the tallies are None, not 0."""
    store = SnapshotStore(list(two_updates))
    counted, listed = (
        update_strip(changes_by_update(store), store.labels[-1]),
        update_strip(updates_listed(store), store.labels[-1]),
    )
    for key in ("date", "shift", "shown"):
        assert [update[key] for update in listed] == [update[key] for update in counted]
    assert [(update["added"], update["deleted"], update["changed"]) for update in listed] == [(None, None, None)] * 2
    assert counted[1]["deleted"] == 1  # D -> B went: a tally the first drawing must not show as 0
