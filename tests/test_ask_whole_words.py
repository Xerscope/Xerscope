"""Ask reads a word of the names as a whole word, its singular and its plural alike."""

from collections import Counter

import pytest
from askkit import kept, read
from xerkit import snap, todo

from xerscope.analysis import query
from xerscope.analysis.ask import funnel as ask_funnel
from xerscope.analysis.schedule import wbs

# Activity ID -> name
NAMES = {
    "T1": "Latest review E20",
    "T2": "Pressure test riser",
    "T3": "Leak tests basement",
    "E2-01": "Pour",
    "S1": "Pour slab",
    "S2": "Slabs curing",
    "S3": "Slabstair precast",
    "B1": "Box culvert",
    "B2": "Junction boxes",
    "F1": "Bureau 1",
    "F2": "Bureaux 2",
    "X1": "Axe B",
    "X2": "Axes C",
}


@pytest.fixture(scope="module")
def file():
    return snap([todo(code, task_name=name) for code, name in NAMES.items()])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("word", "tasks"),
    [
        ("test", {"T2", "T3"}),  # not "Latest"
        ("tests", {"T2", "T3"}),
        ("e2", {"E2-01"}),  # a word of the ID; not "E20"
        ("e20", {"T1"}),
        ("slab", {"S1", "S2"}),  # not "Slabstair"
        ("box", {"B1", "B2"}),
        ("bureau", {"F1", "F2"}),
        ("axe", {"X1", "X2"}),
    ],
)
def test_a_word_keeps_the_tasks_that_hold_it_whole_singular_or_plural(file, word, tasks):
    nodes = wbs.tree(file)
    rows = file.activities
    vocab = query.vocabulary(file, nodes, {})
    assert read(word, vocab, nodes).labels == (f'Name contains "{word}"',)
    assert kept(word, file, tasks=rows, nodes=nodes, vocab=vocab) == tasks


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("word", "name"),
    [
        ("facility", "Facilities fit out"),
        ("facilities", "Facility fit out"),
        ("delivery", "Deliveries to site"),
        ("box", "Junction boxes"),
        ("boxes", "Box culvert"),
        ("local", "Locaux techniques"),
        ("locaux", "Local technique"),
        ("signal", "Signaux ferroviaires"),
        ("travail", "Travaux façade"),
        ("vantaux", "Vantail coulissant"),  # "travaux" alone filters nothing (proposals.FILLER)
    ],
)
def test_a_word_finds_its_other_number_when_no_name_writes_the_one_typed(word, name):
    """English -y/-ies and -es, French -al/-aux and travail/travaux, by hand: one task, one word of the two."""
    file = snap([todo("T1", task_name=name), todo("T2", task_name="Pour")])
    nodes = wbs.tree(file)
    vocab = query.vocabulary(file, nodes, {})
    assert kept(word, file, tasks=file.activities, nodes=nodes, vocab=vocab) == {"T1"}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("word", "other"),
    [("gas", "GA drawings"), ("ups", "UP pipework"), ("bms", "BM panel")],
)
def test_two_letters_are_not_the_singular_of_three(word, other):
    file = snap([todo("T1", task_name=f"{word} riser"), todo("T2", task_name=other)])
    nodes = wbs.tree(file)
    vocab = query.vocabulary(file, nodes, {})
    assert kept(word, file, tasks=file.activities, nodes=nodes, vocab=vocab) == {"T1"}


@pytest.mark.oracle("property")
def test_the_names_are_cut_into_words_once_for_a_sentence_of_several_words(file, monkeypatch):
    """The page reads the sentence at every interaction: its cost must not grow as words x names."""
    nodes = wbs.tree(file)
    vocab = query.vocabulary(file, nodes, {})
    population = query.Population(file.activities, file, nodes, None, vocab)
    cut: Counter[str] = Counter()
    words_of = ask_funnel.words_of

    def counted_words_of(text):
        cut[text] += 1
        return words_of(text)

    monkeypatch.setattr(ask_funnel, "words_of", counted_words_of)
    asked = query.propose("slab or box or test or riser", vocab, nodes)
    picks = query.likeliest(asked, population)
    query.funnel_of(asked, picks, population)
    for slot in asked.slots:
        query.counts(asked, slot, picks, population)
    assert len(asked.slots) == 4
    assert {name: cut[name] for name in NAMES.values()} == dict.fromkeys(NAMES.values(), 1)
