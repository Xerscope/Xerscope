"""Ask the schedule: a whole name of the file that begins with a small word ("Phase 2", "Lot 3", "A-1000") is found.

docs/user-guide.md: "A word the file does not hold is named and left out", so a name the file holds is not dropped
in silence. ``analysis/ask/vocab.py``, ``Vocabulary.ids``: "an ID said is that activity exactly".

Expected tasks, read by hand on ``NODES`` and ``TASKS``: a branch holds the tasks under it, and every task has zero
total float, so is critical. A-10001 and B-1000 hold the digits of A-1000 and are not that activity.
"""

from __future__ import annotations

import time

import pytest
from askkit import kept, read
from xerkit import done, snap, todo

from xerscope.analysis import query
from xerscope.analysis.schedule import wbs
from xerscope.viz import categorise

pytestmark = pytest.mark.oracle("property")

# wbs_id, short name, name: the project node first, the others its children
NODES = [
    {
        "wbs_id": wbs_id,
        "proj_id": "1",
        "parent_wbs_id": "" if wbs_id == "1" else "1",
        "wbs_short_name": short_name,
        "wbs_name": name,
        "proj_node_flag": "Y" if wbs_id == "1" else "N",
    }
    for wbs_id, short_name, name in [
        ("1", "T", "Tower"),
        ("2", "P1", "Phase 1"),
        ("3", "P2", "Phase 2"),
        ("4", "L3", "Lot 3"),
        ("5", "PA", "Partie A"),
        ("6", "CO", "Commissioning"),
    ]
]
TASKS = {  # Activity ID: (name, wbs_id)
    "A-1000": ("Survey", "2"),
    "A-1010": ("Excavate", "3"),
    "D-300": ("Design review", "3"),
    "A-10001": ("Backfill", "4"),
    "B-1000": ("Fence", "5"),
    "C-1": ("Handover", "6"),
}


def kept_tasks(text: str) -> set[str]:
    rows = [todo(code, task_name=name, wbs_id=node, total_float_hr_cnt="0") for code, (name, node) in TASKS.items()]
    snapshot = snap(rows, wbs=NODES)
    tasks = snapshot.activities.assign(category=categorise(snapshot.activities))  # what "critical" reads on a page
    return kept(text, snapshot, tasks=tasks)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("phase 2", {"A-1010", "D-300"}),
        ("critical phase 2", {"A-1010", "D-300"}),
        ("critiques phase 2", {"A-1010", "D-300"}),
        ("lot 3", {"A-10001"}),
        ("le lot 3", {"A-10001"}),
        ("partie a", {"B-1000"}),
        ("la partie A", {"B-1000"}),
        ("lot 3 or phase 1", {"A-10001", "A-1000"}),
        ("lot 3 ou phase 1", {"A-10001", "A-1000"}),
        ("not phase 2", {"A-1000", "A-10001", "B-1000", "C-1"}),
        ("pas phase 2", {"A-1000", "A-10001", "B-1000", "C-1"}),
    ],
)
def test_a_branch_whose_name_begins_with_a_small_word_is_found(text, expected):
    """Equivalence classes (a phase, a lot, a part; English and French) and the operators OR and NOT."""
    assert kept_tasks(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("A-1000", {"A-1000"}), ("a-1010", {"A-1010"}), ("D-300", {"D-300"}), ("critiques A-1000", {"A-1000"})],
)
def test_an_activity_id_with_a_one_letter_prefix_is_that_activity(text, expected):
    """Boundary beside it: A-10001 and B-1000 hold the same digits."""
    assert kept_tasks(text) == expected


@pytest.mark.parametrize(("text", "expected"), [("A-1000", {"A-1000"}), ("1000", {"1000"})])
def test_an_activity_id_that_holds_another_is_read_whole(text, expected):
    """Error guessing: "1000" is an Activity ID too, and "A-1000" is not that one."""
    assert kept(text, snap([todo("A-1000"), todo("1000"), todo("A-2")])) == expected


@pytest.mark.parametrize(("text", "expected"), [("phase 4", {"T1"}), ("lot 4", {"T2"})])
def test_a_code_value_and_a_resource_whose_name_begins_with_a_small_word_are_found(text, expected):
    """Equivalence classes (the other places a file holds a name); T3 has neither."""
    snapshot = snap(
        [todo("T1"), todo("T2"), todo("T3")],
        codes=[("T1", "Stage", "Phase 4")],
        resources=[{"rsrc_id": "R1", "rsrc_short_name": "L4", "rsrc_name": "Lot 4"}],
        rsrc=["T2"],
    )
    assert kept(text, snapshot) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("the design", {"D-300"}), ("le commissioning", {"C-1"}), ("the commissioning phase", {"C-1"})],
)
def test_a_small_word_before_a_name_that_is_not_whole_is_passed_over(text, expected):
    """Control: "the design" is no name of the file, "design" is a word of one."""
    assert kept_tasks(text) == expected


@pytest.mark.parametrize("text", ["lot mécanique", "phase fence"])
def test_a_small_word_is_not_part_of_a_name_the_file_does_not_hold_whole(text):
    """Control: the label shows the name read without the small word."""
    snapshot = snap([todo("T1", task_name="Mécanique fence")])
    vocab = query.vocabulary(snapshot, wbs.tree(snapshot))
    assert read(text, vocab).labels == (f'Name contains "{text.split()[1].replace("é", "e")}"',)


@pytest.mark.parametrize("text", ["à 1000", "critiques à 1000", "de 1000 à 1010", "from a 1000", "d 300"])
def test_a_preposition_before_a_number_is_not_the_prefix_of_an_activity_id(text):
    """Error guessing: "à" folds to "a", and A-1000 begins with it; an ID with such a prefix is written whole."""
    rows = [todo(code, task_name=name) for code, (name, _) in TASKS.items()]
    snapshot = snap(rows)
    labels = read(text, query.vocabulary(snapshot, wbs.tree(snapshot))).labels
    assert not [label for label in labels if label.startswith("Activity ID")]


@pytest.mark.parametrize("text", ["all zones", "every zones", "toutes les zones"])
def test_all_before_a_name_asks_for_all_of_them(text):
    """Control: a branch called "All Zones" does not narrow "all zones", which asks for every zone."""
    branches = [("2", "All Zones"), ("3", "Zones East")]
    nodes = [NODES[0], *({**NODES[1], "wbs_id": wbs_id, "wbs_name": name} for wbs_id, name in branches)]
    snapshot = snap([todo("T1", wbs_id="2"), todo("T2", wbs_id="3")], wbs=nodes)
    assert kept(text, snapshot) == {"T1", "T2"}


def branches(*names: str) -> list[dict]:
    """Return ``NODES``' project node and a child per name, "2" onwards; the name is also its code."""
    children = [
        {**NODES[1], "wbs_id": str(i), "wbs_short_name": n, "wbs_name": n} for i, n in enumerate(names, start=2)
    ]
    return [NODES[0], *children]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("the design review", {"T2"}), ("the site fence", {"T4"}), ("the design", {"T1"}), ("A-1000 pump", {"A-1000"})],
)
def test_a_longer_name_that_starts_one_word_later_wins(text, expected):
    """Error guessing: "The Design" does not take the word "design" from "design review"; a written ID stays whole."""
    tasks = [
        todo("T1", task_name="Drawings", wbs_id="2"),
        todo("T2", task_name="Design review", wbs_id="4"),
        todo("T3", task_name="Fence", wbs_id="3"),
        todo("T4", task_name="Site fence", wbs_id="4"),
        todo("A-1000", task_name="Valve pump", wbs_id="4"),
        todo("T5", task_name="1000 pump", wbs_id="4"),
    ]
    assert kept(text, snap(tasks, wbs=branches("The Design", "The Site", "Rest"))) == expected


@pytest.mark.parametrize("place", ["branch", "code value", "resource"])
@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("à 5 jours", "A-5"),
        ("marge a 5 jours", "A-5"),
        ("float a 5 days", "A-5"),
        ("à 5", "A 5"),
        ("de 5 jours", "DE-5"),
    ],
)
def test_a_preposition_before_a_number_is_not_the_start_of_a_name(text, name, place):
    """Every place a file holds a name: "a 5" is the name "A-5" only as the file writes it."""
    where = {
        "branch": {"wbs": branches(name)},
        "code value": {"codes": [("T1", "Stage", name)]},
        "resource": {"resources": [{"rsrc_id": "R1", "rsrc_short_name": name, "rsrc_name": name}], "rsrc": ["T1"]},
    }[place]
    snapshot = snap([todo("T1", wbs_id="2"), todo("T2")], **where)
    vocab = query.vocabulary(snapshot, wbs.tree(snapshot))
    assert not [label for label in read(text, vocab).labels if name in label]
    assert kept(name.lower(), snapshot) == {"T1"}  # written as the file writes it


@pytest.mark.parametrize("text", ["compare A-10001 à 1000", "compare A-10001 a 1000", "XA-1000 a 1000"])
def test_a_written_id_is_not_found_inside_another_word(text):
    """Boundary: no letter or digit touches the ID on either side."""
    snapshot = snap([todo("A-1000"), todo("A-10001")])
    labels = read(text, query.vocabulary(snapshot, wbs.tree(snapshot))).labels
    assert "Activity ID: A-1000" not in labels


def test_the_readings_without_the_small_word_stay_offered_after_the_whole_name():
    """The reader can pick what "the design" meant before the branch "The Design" was looked up."""
    snapshot = snap([todo("T1", task_name="Design review", wbs_id="2")], wbs=branches("The Design"))
    nodes = wbs.tree(snapshot)
    [slot] = query.propose("the design", query.vocabulary(snapshot, nodes), nodes).slots
    assert [reading.label for reading in slot.readings] == [
        "WBS: The Design",
        'WBS name contains "design"',
        'Name contains "design"',
    ]


def test_an_id_that_holds_another_is_read_whole_whatever_its_prefix():
    """Error guessing: "100" is an Activity ID too, and "EL-100" is not that one."""
    snapshot = snap([todo("EL-100"), todo("100")])
    assert read("EL-100", query.vocabulary(snapshot, wbs.tree(snapshot))).labels == ("Activity ID: EL-100",)


def test_a_run_of_small_words_that_are_names_is_answered_quickly():
    """Hostile end: branches "de de" to "de de de de de de" and a sentence of 100 "de" (bound: test_linear_time.py)."""
    snapshot = snap([todo("T1", wbs_id="2")], wbs=branches(*(" ".join(["de"] * size) for size in range(2, 7))))
    nodes = wbs.tree(snapshot)
    vocab = query.vocabulary(snapshot, nodes)
    start = time.process_time()
    query.propose("de " * 100, vocab, nodes)
    assert time.process_time() - start < 1.0


@pytest.mark.parametrize(
    ("text", "expected"),
    [("lot 12 terminé", set()), ("phase 10 terminé", set()), ("lot 12", {"T1"}), ("phase 10", {"T2"})],
)
def test_the_number_of_a_phase_or_a_lot_is_never_read_on_its_own(text, expected):
    """Error guessing: nothing is complete in "Lot 12" nor "Phase 10"; "Valve 12" and "Valve 10" are not theirs."""
    rows = [
        todo("T1", task_name="Weld", wbs_id="2"),
        todo("T2", task_name="Paint", wbs_id="3"),
        done("T3", task_name="Valve 12", wbs_id="4"),
        done("T4", task_name="Valve 10", wbs_id="4"),
    ]
    snapshot = snap(rows, wbs=branches("Lot 12", "Phase 10", "Rest"))
    tasks = snapshot.activities.assign(category=categorise(snapshot.activities))
    assert kept(text, snapshot, tasks=tasks) == expected


def test_a_lot_is_found_however_the_file_spells_it():
    """Equivalence class: "Lot-3" is "lot 3"; "lot", "phase" and "partie" need no written form before a number."""
    assert kept("lot 3", snap([todo("T1", wbs_id="2"), todo("T2")], wbs=branches("Lot-3"))) == {"T1"}


def test_an_activity_id_after_a_small_word_is_said_apart():
    """Decision table: "100" is an Activity ID, so "lot 100" reads it, as for a name that begins otherwise."""
    snapshot = snap([todo("100"), todo("T1", wbs_id="2")], wbs=branches("Lot 100"))
    assert kept("lot 100", snapshot) == {"100"}


def test_an_activity_id_offers_no_reading_without_its_prefix():
    """Error guessing: "1000" alone would keep other tasks than the activity "A-1000" said."""
    snapshot = snap([todo("A-1000"), todo("B-1000")])
    nodes = wbs.tree(snapshot)
    [slot] = query.propose("A-1000", query.vocabulary(snapshot, nodes), nodes).slots
    assert [reading.label for reading in slot.readings] == ["Activity ID: A-1000"]
