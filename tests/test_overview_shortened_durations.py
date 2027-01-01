"""Overview, "To look at": the remaining durations shortened before the start, with the way to Delay analysis.

Decision of the maintainer, 1 January 2027: a manager who reads "3 working days gained" on Overview has to learn there
that remaining durations were shortened. The line gives the count that Delay analysis gives, in the same words, and no
finish: that takes a recalculation. The series, its dates and its counts are those of
``test_shortened_durations_page``: A and B shortened on 18 May 2026, unchanged on 25 May.
"""

import pytest
from test_shortened_durations_page import (
    FINISHES,
    FIRST_SENTENCE_OF_ONE,
    delay_analysis,
    lines_of,
    path_tasks,
    shortened_updates,
)
from xerkit import active, hours, todo

pytestmark = pytest.mark.oracle("property")

BEGINNING = "The remaining duration of "
OF_TWO = "The remaining duration of 2 tasks not started is shorter than in the first update loaded (11 May 2026)."


def overview_of(folder, updates, patch):
    """The Overview page on ``updates``, and the sentence Delay analysis had on them, None without one."""
    app = delay_analysis(folder, updates, patch)
    there = [line for line in lines_of(app) if BEGINNING in line]
    app.switch_page("views/overview.py").run()
    assert not app.exception
    return app, there


def alerts(app) -> list[str]:
    """The lines of Overview on the shortened remaining durations."""
    return [line for line in lines_of(app) if BEGINNING in line]


@pytest.mark.parametrize("read", [2, 3])
def test_overview_gives_the_count_of_delay_analysis_and_leads_to_it(tmp_path, monkeypatch, read):
    """State transition: shortened in the last update, or in the one before, the line stays as long as they are."""
    app, there = overview_of(tmp_path, shortened_updates()[:read], monkeypatch)
    (line,) = alerts(app)
    assert line.endswith(OF_TWO)
    assert len(there) == 1 and OF_TWO in there[0]
    assert "Remaining durations" in line
    after = lines_of(app)[lines_of(app).index(line) + 1]
    assert "See Delay analysis" in after


def test_one_task_is_written_in_the_singular(tmp_path, monkeypatch):
    """Equivalence partition: A alone is shortened."""
    updates = [path_tasks(hr, finish) for hr, finish in zip((40, 16), FINISHES, strict=False)]
    app, _ = overview_of(tmp_path, updates, monkeypatch)
    assert [line.endswith(FIRST_SENTENCE_OF_ONE) for line in alerts(app)] == [True]


@pytest.mark.parametrize(
    "updates",
    [
        pytest.param(shortened_updates()[:1], id="one update"),
        pytest.param([path_tasks(16, finish) for finish in FINISHES[:2]], id="nothing shortened"),
        pytest.param(
            [
                [todo("A", **hours(40)), todo("Z", **hours(16), early_end_date=FINISHES[0])],
                [active("A", **hours(16)), todo("Z", **hours(16), early_end_date=FINISHES[1])],
            ],
            id="shorter because work began",
        ),
    ],
)
def test_overview_says_nothing_without_a_shortened_duration(tmp_path, monkeypatch, updates):
    """Equivalence partitions without one; progress is no cut."""
    app, there = overview_of(tmp_path, updates, monkeypatch)
    assert alerts(app) == there == []
