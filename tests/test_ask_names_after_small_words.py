"""Ask the schedule: a whole name of the file that begins with a small word ("Phase 2", "Lot 3", "A-1000") is found.

docs/user-guide.md: "A word the file does not hold is named and left out", so a name the file holds is not dropped
in silence. ``analysis/ask/vocab.py``, ``Vocabulary.ids``: "an ID said is that activity exactly".

Expected tasks, read by hand on ``NODES`` and ``TASKS``: a branch holds the tasks under it, and every task has zero
total float, so is critical. A-10001 and B-1000 hold the digits of A-1000 and are not that activity.
"""

from __future__ import annotations

import pytest
from askkit import kept, read
from xerkit import snap, todo

from xerscope.analysis import query, wbs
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
