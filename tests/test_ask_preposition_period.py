"""The Ask field: a preposition before a week or a month ("due by next week", "avant le mois prochain").

clauses.py states the rule for every date X, a week and a month included: before X = [-, X.from),
after X = [X.to, -), by X = [-, X.to), since X = [X.from, -), in X = [X.from, X.to), on the column
the anchor names (start, finish). Data date of every case: Monday 19 October 2026, so this week is
[19/10, 26/10), next week [26/10, 02/11), last month [01/09, 01/10), next month [01/11, 01/12).
"""

import askkit
import pandas as pd
import pytest

from xerscope.analysis.ask.grammar import Atom
from xerscope.analysis.query import Vocabulary

DATA_DATE = "2026-10-19 08:00"


def read(text: str) -> askkit.Read:
    return askkit.read(text, Vocabulary(wbs={}, words=frozenset(), data_date=pd.Timestamp(DATA_DATE)))


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("text", "column", "start", "end"),
    [
        ("due by next week", "finish", None, "2026-11-02"),  # by X = [-, X.to)
        ("due until next month", "finish", None, "2026-12-01"),
        ("due no later than next week", "finish", None, "2026-11-02"),
        ("starting before next month", "start", None, "2026-11-01"),  # before X = [-, X.from)
        ("finishing after this week", "finish", "2026-10-26", None),  # after X = [X.to, -)
        ("due since last month", "finish", "2026-09-01", None),  # since X = [X.from, -)
        ("starting from next week", "start", "2026-10-26", None),
        ("due during next week", "finish", "2026-10-26", "2026-11-02"),  # in X = X
        ("finissent avant le mois prochain", "finish", None, "2026-11-01"),
        ("finissent d'ici la semaine prochaine", "finish", None, "2026-11-02"),
    ],
)
def test_a_preposition_before_a_week_or_a_month_bounds_the_date_the_anchor_names(text, column, start, end):
    """Each sentence is one date clause on the anchor's column, and no word is left out."""
    low, high = (None if day is None else pd.Timestamp(day) for day in (start, end))
    got = read(text)
    assert [atom for _, atom in got.clauses] == [Atom("date", (column, low, high))]
    assert got.unread == ()


@pytest.mark.oracle("standard")
def test_the_chip_of_a_bounded_week_says_before_its_end():
    assert read("due by next week").labels == ("Finish before 02/11/2026",)


@pytest.mark.oracle("standard")
def test_a_week_or_a_month_without_preposition_is_read_as_before():
    """Controls: the period alone keeps its range, and a preposition before a day or a month its bound."""
    next_week = (pd.Timestamp("2026-10-26"), pd.Timestamp("2026-11-02"))
    assert read("starting next week").clauses[0][1] == Atom("date", ("start", *next_week))
    assert read("next week").clauses[0][1] == Atom("date", ("start", *next_week))  # the first of three offered
    before_december = Atom("date", ("finish", None, pd.Timestamp("2026-12-01")))
    assert read("finishing before december").clauses[0][1] == before_december
