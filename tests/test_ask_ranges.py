"""A range or a bound of dates is read whole: both days of "du 3 au 12 mars" are in it.

Status date Monday 2 March 2026; one-day tasks to do: T02 on 2 March, T03 on 3, T05 on 5, T12 on 12, T13 on 13, T20
on 20 March and T31 on 10 April. Ranges are half open, [A.from, B.to), as analysis/ask/clauses.py defines them.
Expected sets read by hand.
"""

import pytest
from askkit import funnel, read
from xerkit import snap, todo

from xerscope.analysis import query
from xerscope.analysis.schedule.wbs import tree

pytestmark = pytest.mark.oracle("standard")

DAYS = {"T02": "03-02", "T03": "03-03", "T05": "03-05", "T12": "03-12", "T13": "03-13", "T20": "03-20", "T31": "04-10"}
EVERY = set(DAYS)


def _day(code, day):
    start, finish = f"2026-{day} 08:00", f"2026-{day} 17:00"
    planned = {"target_start_date": start, "target_end_date": finish}
    return todo(code, early_start_date=start, early_end_date=finish, **planned)


@pytest.fixture(scope="module")
def update():
    return snap([_day(code, day) for code, day in DAYS.items()], data_date="2026-03-02 08:00")


def _kept(sentence, update):
    return set(funnel(sentence, update, tasks=update.activities.assign(category="Critical")).rows["task_code"])


def _unread(sentence, update):
    nodes = tree(update)
    return read(sentence, query.vocabulary(update, nodes), nodes).unread


@pytest.mark.parametrize(
    "sentence",
    [
        "du 3 au 12 mars",
        "du 3 mars au 12 mars",
        "le 3 au 12 mars",
        "from 3 to 12 march",
        "from 3 march to 12 march",
        "3 to 12 march",
        "starting from 03/03 to 12/03",
        "starting from 03/03 until 12/03",
        "démarrent du 03/03 au 12/03",
        "du 3 mars jusqu'au 12 mars",
        "between 3 and 12 march",
        "entre le 3 et le 12 mars",
        "Start 03/03/2026–12/03/2026",
        "03/03-12/03",
        "2026-03-03 to 2026-03-12",
        "finissent du 3 au 12 mars",
    ],
)
def test_every_way_to_write_a_range_keeps_both_days_and_names_nothing(update, sentence):
    assert _kept(sentence, update) == {"T03", "T05", "T12"}
    assert _unread(sentence, update) == ()


SINCE = {"T12", "T13", "T20", "T31"}
BY = {"T02", "T03", "T05"}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("depuis le 12 mars", SINCE),
        ("since the 12 march", SINCE),
        ("from the 12 march", SINCE),
        ("starting no earlier than 12 march", SINCE),
        ("not earlier than 12 march", SINCE),
        ("au plus tôt le 12 mars", SINCE),
        ("à partir du 12 mars", SINCE),
        ("starting after the 12 march", SINCE - {"T12"}),
        ("before the 12 march", BY),
        ("by the 5 march", BY),
        ("finishing not later than 5 march", BY),
        ("de mars à avril", EVERY),
        ("from this week to next week", EVERY - {"T20", "T31"}),
        ("du 3 mars au 12 mars 2027", EVERY - {"T02"}),
        ("critique du 3 au 12 mars", {"T03", "T05", "T12"}),
        ("not from 3 to 12 march", EVERY - {"T03", "T05", "T12"}),
        ("le 3 mars", {"T03"}),
        ("en mars", EVERY - {"T31"}),
        ("until 12 march", {"T02", "T03", "T05", "T12"}),
    ],
)
def test_bounds_and_longer_ranges(update, sentence, tasks):
    assert _kept(sentence, update) == tasks
    assert _unread(sentence, update) == ()


@pytest.mark.parametrize(
    ("sentence", "named"),
    [
        ("du 31/02 au 12/03", ("31/02", "12/03")),
        ("du 28 au 3 mars", ("28", "3", "mars")),
        ("du 12/03/2026 au 03/03/2026", ("12/03/2026", "03/03/2026")),
        ("du 3 au 31 avril", ("3", "31", "avril")),
    ],
)
def test_a_range_that_is_none_filters_no_date_and_names_both_ends(update, sentence, named):
    assert _kept(sentence, update) == EVERY
    assert _unread(sentence, update) == named


def test_a_refused_range_leaves_the_status_said_before_it(update):
    assert _unread("démarré du 28 au 3 mars", update) == ("28", "3", "mars")
    assert _kept("démarré du 28 au 3 mars", update) == set()  # no task is in progress


def test_a_range_of_days_is_no_range_of_a_measure(update):
    assert _kept("float between 1 and 5 days", update) == set()


@pytest.mark.parametrize("sentence", ["lot 3 au 12 mars", "level 3 to 12 march", "critical 3 au 12 mars"])
def test_a_number_that_no_word_of_a_range_precedes_is_no_day_of_the_month(update, sentence):
    """A number after "lot" is not a day: "lot 3 au 12 mars" is lot 3 as at 12 March, the 3 kept or named."""
    assert _kept(sentence, update) == {"T12"}
    assert "3" in _unread(sentence, update)
