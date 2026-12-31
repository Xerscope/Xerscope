""" "terminées en mars" asks what "terminé en mars" asks: one word, agreed with "activités".

Status date 20 April 2026. D1 done 2 February to 10 March, D2 done 2 March to 10 April, F1 to do 4 May to 5 June,
F2 to do 27 April to 8 May. Expected sets counted by hand: D1 alone finishes in March, D2 alone starts in it.
"""

import pytest
from askkit import kept
from xerkit import done, snap, todo

from xerscope.analysis import query
from xerscope.analysis.schedule.wbs import tree

pytestmark = pytest.mark.oracle("property")


def _done(code, start, finish):
    return done(code, act_start_date=f"{start} 08:00", act_end_date=f"{finish} 17:00")


def _todo(code, start, finish):
    return todo(code, early_start_date=f"{start} 08:00", early_end_date=f"{finish} 17:00")


TASKS = [
    _done("D1", "2026-02-02", "2026-03-10"),
    _done("D2", "2026-03-02", "2026-04-10"),
    _todo("F1", "2026-05-04", "2026-06-05"),
    _todo("F2", "2026-04-27", "2026-05-08"),
]


@pytest.fixture(scope="module")
def update():
    return snap(TASKS, data_date="2026-04-20 08:00")


def _dates_offered(sentence, update):
    nodes = tree(update)
    asked = query.propose(sentence, query.vocabulary(update, nodes), nodes)
    slot = next(slot for slot in asked.slots if slot.word == "Dates")
    return [reading.label.split()[0] for reading in slot.readings]


AGREEMENTS = [f"{stem}{end}" for stem in ("terminé", "achevé", "finalisé", "fini") for end in ("", "e", "s", "es")]


@pytest.mark.parametrize("word", AGREEMENTS)
def test_every_agreement_keeps_the_tasks_finished_in_the_month(update, word):
    assert kept(f"{word} en mars", update) == {"D1"}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("complete in March", {"D1"}),
        ("done in March", {"D1"}),
        ("finished in March", {"D1"}),
        ("in March", {"D2"}),
        ("commencent en mars", {"D2"}),
        ("terminées", {"D1", "D2"}),
        ("terminées en mai", {"D1", "D2"}),
    ],
)
def test_the_word_that_says_complete_reads_the_finish_and_no_other_sentence_does(update, sentence, tasks):
    assert kept(sentence, update) == tasks


@pytest.mark.parametrize(
    ("sentence", "offered"),
    [
        ("terminées en mars", ["Finish", "Start", "Active"]),
        ("% complete > 50 in March", ["Start", "Active", "Finish"]),
        ("in March", ["Start", "Active", "Finish"]),
    ],
)
def test_the_three_dates_stay_offered(update, sentence, offered):
    assert _dates_offered(sentence, update) == offered
