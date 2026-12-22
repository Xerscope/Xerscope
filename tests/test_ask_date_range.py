"""The Ask field's date ranges ("between 15/12 and 15/01") written without a year, across a change of year.

clauses.py reads a date without a year as the one nearest the data date. For the two ends of a range that
rule is applied to each end on its own, so from mid-June to mid-July "15/12" is the coming December and
"15/01" the January already past: a range that ends before it starts, which no activity can be in.
"""

import pandas as pd
import pytest

from xerscope.analysis import query
from xerscope.analysis.query import Vocabulary


def date_clause(data_date: str, text: str) -> tuple[str, tuple]:
    """The label and the (column, from, to) of the one date clause read from ``text``."""
    vocab = Vocabulary(wbs={}, words=frozenset(), data_date=pd.Timestamp(data_date))
    ((label, atom),) = query.parse_keywords(text, vocab).clauses
    assert atom.kind == "date"
    return label, atom.value


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("data_date", "text", "start", "end"),
    [
        # 30 Jun 2026: 15 Dec 2026 is 168 days ahead (15 Dec 2025: 197 back), so the range opens on
        # 15 Dec 2026. The nearest 15 Jan is 2026 (166 days back; 2027: 199 ahead), before that start:
        # the 15 Jan that closes a range opened on 15 Dec 2026 is 15 Jan 2027, kept whole: [.., 16 Jan).
        ("2026-06-30", "finish between 15/12 and 15/01", "2026-12-15", "2027-01-16"),
        # 1 Nov 2026 is 124 days ahead; the nearest 28 Feb is 2026 (122 back): the end is 28 Feb 2027
        ("2026-06-30", "finish between 01/11 and 28/02", "2026-11-01", "2027-03-01"),
        # months and month edges follow the same rule
        ("2026-06-30", "finish between december and february", "2026-12-01", "2027-03-01"),
        ("2026-06-30", "finishing between end of november and end of january", "2026-11-30", "2027-02-01"),
        # the start carries its year, the end does not
        ("2026-06-30", "finish between 15/12/2026 and 15/01", "2026-12-15", "2027-01-16"),
        # 15 Jul 2027: 1 Dec 2027 is 139 days ahead, the nearest 28 Feb is 2027 (137 back). The end is
        # 28 Feb 2028, a leap year: the day after it is 29 Feb, not 1 Mar
        ("2027-07-15", "finish between 01/12 and 28/02", "2027-12-01", "2028-02-29"),
    ],
)
def test_a_range_without_years_ends_on_the_first_such_date_after_its_start(data_date, text, start, end):
    """A range [from, to) holds dates only when to is after from: the end of "between A and B", written
    without a year, is the first B after A, not the B nearest the data date when that one is before A."""
    _, (column, low, high) = date_clause(data_date, text)
    assert (column, low, high) == ("finish", pd.Timestamp(start), pd.Timestamp(end))


@pytest.mark.oracle("property")
def test_the_chip_of_a_range_across_new_year_shows_the_two_years():
    label, _ = date_clause("2026-06-30", "finish between 15/12 and 15/01")
    assert label == "Finish 15/12/2026–15/01/2027"


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("data_date", "text", "start", "end"),
    [
        # both ends nearest the data date and in order: nothing to move
        ("2026-10-19", "finish between 01/11 and 30/11", "2026-11-01", "2026-12-01"),
        ("2026-06-30", "finish between 01/03 and 30/04", "2026-03-01", "2026-05-01"),
        # 16 Dec 2026: 15 Dec 2026 is the day before, 15 Jan 2027 is 30 days ahead
        ("2026-12-16", "finish between 15/12 and 15/01", "2026-12-15", "2027-01-16"),
        # a year written on the end is the year read
        ("2026-06-30", "finish between 15/12 and 15/01/2028", "2026-12-15", "2028-01-16"),
    ],
)
def test_a_range_already_in_order_is_read_as_before(data_date, text, start, end):
    _, (column, low, high) = date_clause(data_date, text)
    assert (column, low, high) == ("finish", pd.Timestamp(start), pd.Timestamp(end))
