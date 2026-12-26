"""The demo project repeated by process unit (``xerscope sample --units``): a large project of consistent dates."""

import pytest

from xerscope.analysis.schedule.cpm import schedule
from xerscope.sample import generate
from xerscope.xer import load_snapshot


@pytest.mark.oracle("property")
def test_120_units_make_over_3000_activities_dated_as_they_schedule(tmp_path):
    """By hand: 29 activities at the first update, 3 of them for the whole project, so 29 + 119 x 26 = 3,123."""
    (path,) = generate(tmp_path, weeks=1, units=120)
    update = load_snapshot(path)
    assert len(update.tasks) == 3123 and update.tasks["task_code"].is_unique
    assert set(update.tasks["wbs_id"]) <= set(update.wbs["wbs_id"])
    recalculated = schedule(update).frame["ef"]
    stored = update.by_code["early_end_date"]
    assert (recalculated == stored.reindex(recalculated.index)).all()


@pytest.mark.oracle("property")
def test_the_first_unit_of_a_large_project_is_the_demo_with_its_findings(tmp_path):
    """The demo's 28 activities of the first unit keep their names and durations; at the last update the vendor's
    delay still leaves its mechanical completion a negative float (sample.py, weeks 4 to 6)."""
    demo, large = (load_snapshot(generate(tmp_path / str(units), units=units)[-1]).by_code for units in (1, 3))
    first_unit = demo.index.drop(["M9999", "L0001"])  # these two follow every unit
    columns = ["task_name", "original_d", "wbs_id"]
    assert demo.loc[first_unit, columns].equals(large.loc[first_unit, columns])
    assert "C3045" in first_unit and large.loc["X4050", "total_float_d"] < 0
