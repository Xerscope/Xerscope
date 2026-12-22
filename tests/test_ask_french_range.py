"""The Ask field: a French date range, written as French writes it, "entre le 01/11 et le 30/11".

The grammar reads "entre" as "between" (grammar.BETWEEN) and "le" before a day as "on"
(grammar.PREPOSITIONS, "in"). clauses.py: "between 01/11 and 30/11" is the half-open range from the
first day to the day after the last. French puts "le" before each day, so the same range is "entre
le 01/11 et le 30/11". Data date of every case: Monday 19 October 2026.
"""

import pandas as pd
import pytest

from xerscope.analysis import query
from xerscope.analysis.query import Vocabulary

DATA_DATE = "2026-10-19 08:00"


def read(text: str) -> query.Filter:
    return query.parse_keywords(text, Vocabulary(wbs={}, words=frozenset(), data_date=pd.Timestamp(DATA_DATE)))


def date_atom(column: str, start: str, end: str) -> query.Atom:
    return query.Atom("date", (column, pd.Timestamp(start), pd.Timestamp(end)))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("french", "english"),
    [
        ("finissent entre le 01/11 et le 30/11", "finishing between 01/11 and 30/11"),
        ("démarrent entre le 1 novembre et le 15 novembre", "starting between 1 november and 15 november"),
        ("entre le 15 novembre 2026 et le 15 janvier 2027", "between 15 november 2026 and 15 january 2027"),
    ],
)
def test_a_french_range_with_its_articles_is_the_english_range(french, english):
    """The same sentence in the other language names the same activities: one date clause, no word
    left out."""
    got, expected = read(french), read(english)
    assert [atom for _, atom in got.clauses] == [atom for _, atom in expected.clauses]
    assert got.ignored == expected.ignored == ()


@pytest.mark.oracle("standard")
def test_a_french_range_with_its_articles_runs_from_the_first_day_to_the_day_after_the_last():
    """clauses.py, between A and B = [A.from, B.to): 1 to 30 November is [01/11, 01/12); 15 November
    2026 to 15 January 2027 is [15/11/2026, 16/01/2027), on the column the anchor names."""
    assert [atom for _, atom in read("finissent entre le 01/11 et le 30/11").clauses] == [
        date_atom("finish", "2026-11-01", "2026-12-01")
    ]
    assert [atom for _, atom in read("démarrent entre le 15 novembre 2026 et le 15 janvier 2027").clauses] == [
        date_atom("start", "2026-11-15", "2027-01-16")
    ]
    assert read("finissent entre le 01/11 et le 30/11").matched == ("Finish 01/11/2026–30/11/2026",)


@pytest.mark.oracle("standard")
def test_ranges_and_days_read_before_are_read_the_same():
    """Controls: the range without articles, "le" before one day, and a range of total float."""
    assert [atom for _, atom in read("finissent entre 01/11 et 30/11").clauses] == [
        date_atom("finish", "2026-11-01", "2026-12-01")
    ]
    assert [atom for _, atom in read("finissent le 15 novembre").clauses] == [
        date_atom("finish", "2026-11-15", "2026-11-16")
    ]
    assert query.canonical(read("marge entre 0 et 10 jours"), Vocabulary(wbs={}, words=frozenset())) == (
        "tf<=10d & tf>=0d"
    )
