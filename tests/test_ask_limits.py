"""The Ask field under a hostile sentence: the cost of one parse stays bounded on a large file.

The vocabulary is synthetic (random words, 2 000 WBS nodes, 500 resources, 300 code values,
20 000 name words): the size of a large P6 project, no real schedule."""

import random
import string
import time

import pytest
from askkit import read

from xerscope.analysis.query import MAX_CHARS, Vocabulary

NODES = 2000
BOUND = 1.0  # seconds of CPU for one parse; measured well under it, the margin absorbs a slow CI runner


@pytest.fixture(scope="module")
def large():
    rng = random.Random(1)

    def word(n):
        return "".join(rng.choice(string.ascii_lowercase) for _ in range(n))

    return Vocabulary(
        wbs={f"w{i}": f"Z{i:04d} · {word(7).title()} {word(6)} {word(8)}" for i in range(NODES)},
        resources={f"r{i}": (f"R{word(4).upper()}", f"{word(6)} {word(7)}") for i in range(500)},
        codes={f"c{i}": ("Zone", f"Z{word(3)}", f"{word(5)} {word(6)}") for i in range(300)},
        words=frozenset(word(rng.randint(3, 10)) for _ in range(20_000)),
        ids={(f"a{i}",): f"A{i}" for i in range(5000)},
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize("sentence", ["nodes", "unknown words"])
def test_a_long_sentence_on_a_large_file_is_read_under_a_second(large, sentence):
    """MAX_CHARS characters of WBS codes, then of words the file does not hold: a typo is looked for
    on the first MAX_FUZZY words left out only."""
    rng = random.Random(2)
    unknown = " ".join("".join(rng.choice(string.ascii_lowercase) for _ in range(9)) for _ in range(60))
    text = " ".join(f"z{i:04d}" for i in range(NODES)) if sentence == "nodes" else unknown
    start = time.thread_time()  # the parse's own CPU time: what else the machine runs is not counted
    got = read(text, large)
    assert time.thread_time() - start < BOUND
    if sentence == "nodes":
        assert got.labels[0].startswith("WBS: ") and len(got.clauses) == 50 and not got.unread
    else:
        assert len(got.unread) + len(got.guessed) == MAX_CHARS // 10
