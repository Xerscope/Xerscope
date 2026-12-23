"""ESmin, ESmax and their finishes put into words (``readings.es_min_max_reading``).

Hand cases: one sentence per path, the most delayed then the most advanced, each from the figures given. The
bounds are the words of Ballesteros-Pérez et al., Automation in Construction 103 (2019) 279-290: ESmin gives
"an average upper-bound of the project duration", ESmax "an average lower-bound"; they are said only when
both finishes are forecast.
"""

import pytest

from xerscope.analysis.readings import es_min_max_reading

pytestmark = pytest.mark.oracle("standard")

BOUNDS = (
    "In the article the first finish is on average an upper bound of the project duration, the second a lower bound."
)


def test_each_path_gives_its_task_its_position_and_its_finish_then_the_bounds():
    assert es_min_max_reading(35.0, "P2030", "22 Mar 2027", 38.75, "C3020", "19 Mar 2027") == (
        "The most delayed path, set by P2030, stands at 35.0 wd on the baseline: if what is left goes as planned, "
        "the plan ends on 22 Mar 2027. "
        "The most advanced path, set by C3020, stands at 38.8 wd on the baseline: if what is left goes as planned, "
        "the plan ends on 19 Mar 2027. " + BOUNDS
    )


def test_a_finish_from_es_min_before_the_one_from_es_max_is_said():
    text = es_min_max_reading(12.0, "A", "02 Mar 2027", 9.0, "B", "05 Mar 2027", is_es_min_finish_earlier=True)
    assert text.endswith(BOUNDS + " Here the first is the earlier of the two.")


def test_a_path_at_or_past_the_plan_finish_forecasts_no_finish_and_the_bounds_are_left_out():
    assert es_min_max_reading(2.5, "DAY", "11 Mar 2026", 5.0, "CREW", "") == (
        "The most delayed path, set by DAY, stands at 2.5 wd on the baseline: if what is left goes as planned, "
        "the plan ends on 11 Mar 2026. "
        "The most advanced path, set by CREW, stands at 5.0 wd on the baseline, at or past the plan finish: it "
        "forecasts no finish."
    )


def test_a_figure_not_computed_says_why():
    assert es_min_max_reading(None, "", "", None, "", "") == (
        "No ESmin: no task below 100 % holds a baseline total float. No ESmax: no task is above 0 %."
    )
