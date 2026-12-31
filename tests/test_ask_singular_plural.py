"""Ask the schedule: a word and its plural keep the same tasks, whichever start of the app reads the sentence.

docs/architecture.md, Ask: "The grammar gives the same steps on the same sentences". Python draws the hash seed of
strings at each start (Python 3.13, Command line and environment, PYTHONHASHSEED: "If this variable is not set or set
to random, a random value is used to seed the hashes of str and bytes objects."), and the seed orders the sets (Data
model, object.__hash__: "Changing hash values affects the iteration order of sets."): the answer may not follow it.

Expected tasks, counted by hand on the five names of ``NAMES``:

- "slab" is written in T3 "Pour slab" and T5 "Pour slab roof", "slabs" in T4 "Slabs curing": T3, T4, T5;
- "test" is written in T1 "Pressure test riser", "tests" in T2 "Leak tests basement": T1, T2.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from askkit import kept
from xerkit import snap, todo

import xerscope

pytestmark = pytest.mark.oracle("property")

NAMES = {
    "T1": "Pressure test riser",
    "T2": "Leak tests basement",
    "T3": "Pour slab",
    "T4": "Slabs curing",
    "T5": "Pour slab roof",
}
SLAB_TASKS = ["T3", "T4", "T5"]
TEST_TASKS = ["T1", "T2"]

# One start of the app: a new Python process, which prints the tasks each word keeps.
ONE_START = """
import json
from test_ask_singular_plural import kept_tasks
print(json.dumps({word: kept_tasks(word) for word in ("slab", "test")}))
"""


def kept_tasks(text: str) -> list[str]:
    """Return the Activity IDs ``text`` keeps among the five tasks, in order."""
    snapshot = snap([todo(code, task_name=name) for code, name in NAMES.items()])
    return sorted(kept(text, snapshot))


def kept_tasks_of_one_start(hash_seed: int) -> dict[str, list[str]]:
    """Return what ``ONE_START`` prints in a process whose strings are hashed with ``hash_seed``.

    The child is given the two folders it imports from, the tests and the package under test: the whole import
    path of this process can be longer than one environment variable may be.
    """
    folders = [Path(__file__).parent, Path(xerscope.__file__).parents[1]]
    search_path = os.pathsep.join(str(folder) for folder in folders)
    environment = {**os.environ, "PYTHONHASHSEED": str(hash_seed), "PYTHONPATH": search_path}
    command = [sys.executable, "-c", ONE_START]
    start = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
    assert start.returncode == 0, start.stderr
    return json.loads(start.stdout)


@pytest.mark.parametrize(
    ("singular", "plural", "expected"),
    [("slab", "slabs", SLAB_TASKS), ("test", "tests", TEST_TASKS)],
)
def test_a_singular_and_its_plural_keep_the_same_tasks(singular, plural, expected):
    """Equivalence classes (singular, plural) and metamorphic relation: adding the final "s" changes no task."""
    assert {word: kept_tasks(word) for word in (singular, plural)} == {singular: expected, plural: expected}


def test_a_french_word_keeps_the_tasks_of_both_english_forms():
    """Equivalence class (the other language): "essais" is French for "tests", so T1 "test" and T2 "tests"."""
    assert kept_tasks("essais") == TEST_TASKS


def test_a_word_keeps_the_same_tasks_at_every_start():
    """Metamorphic relation over the hash seed (0, 1 and 2): another start, the same tasks."""
    expected = {"slab": SLAB_TASKS, "test": TEST_TASKS}
    assert {seed: kept_tasks_of_one_start(seed) for seed in (0, 1, 2)} == {0: expected, 1: expected, 2: expected}
