"""What a change of baseline does to the dates and the figures, and what the baseline says of the finish.

A plan made again starts near zero: the days the project is late against the plan before are no longer in any
figure read on the new one. These readings put them back beside it.
"""

from __future__ import annotations

import pandas as pd
import pytest
from pmxmlkit import activity, baseline, pmxml_bytes
from test_baseline_choice import _done, _read, _started
from test_evm_weekly import FRIDAYS, PLAN_1, PLAN_2, PROGRESS, series, tasks_at, two_plans
from xerkit import snap, todo, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.evm import baseline_changes, plan_before
from xerscope.analysis.explain import baseline_change_text, p6_finish_reading
from xerscope.analysis.progress import milestone_slips, milestone_trend, milestones_against_baseline
from xerscope.app.session import BL_EACH
from xerscope.store import SnapshotStore
from xerscope.viz.charts import build_index_trend

pytestmark = pytest.mark.oracle("standard")


def _milestone(code: str, date: str, kind: str = "TT_FinMile") -> dict:
    dates = dict.fromkeys(["target_start_date", "target_end_date", "early_start_date", "early_end_date"], date)
    return todo(code, task_type=kind, target_drtn_hr_cnt="0", remain_drtn_hr_cnt="0", **dates)


def _on(date: str, kind: str = "TT_FinMile", data_date: str = "2026-03-02 08:00"):
    """A project whose milestone M is forecast, and planned, on ``date``."""
    return snap([_milestone("M", date, kind)], data_date=data_date)


def _slips(update) -> pd.DataFrame:
    store = SnapshotStore([update])
    return milestone_slips(milestone_trend(store), store)


def test_a_milestone_is_read_against_its_baseline_and_the_plan_before():
    """Forecast Wednesday 18 March, 17:00. Baseline Friday 13: 16, 17, 18 = 3 working days late. The plan before,
    Monday 9: 10 to 13, then 16 to 18 = 7. The new plan took 4 of the 7 out."""
    read = milestones_against_baseline(
        _slips(_on("2026-03-18 17:00")),
        _on("2026-03-18 17:00"),
        Baseline.from_snapshot(_on("2026-03-13 17:00")),
        Baseline.from_snapshot(_on("2026-03-09 17:00")),
    )
    row = read.set_index("task_code").loc["M"]
    assert row["bl_finish"] == pd.Timestamp("2026-03-13 17:00")
    assert (row["baseline_wd"], row["plan_before_wd"]) == (-3.0, -7.0)


def test_a_start_milestone_is_read_on_its_start_and_an_early_one_reads_positive():
    """Forecast Monday 9 March 08:00 for a baseline of Wednesday 11, 08:00: two working days early."""
    read = milestones_against_baseline(
        _slips(_on("2026-03-09 08:00", "TT_Mile")),
        _on("2026-03-09 08:00", "TT_Mile"),
        Baseline.from_snapshot(_on("2026-03-11 08:00", "TT_Mile")),
        None,
    )
    assert read["baseline_wd"].tolist() == [2.0]
    assert "plan_before_wd" not in read  # no plan before: no empty column


def test_a_milestone_the_baseline_does_not_hold_has_no_date_and_no_gap():
    other = Baseline.from_snapshot(snap([_milestone("N", "2026-03-13 17:00")], data_date="2026-03-02 08:00"))
    read = milestones_against_baseline(_slips(_on("2026-03-18 17:00")), _on("2026-03-18 17:00"), other, None)
    assert read["bl_finish"].isna().all() and read["baseline_wd"].isna().all()


def test_the_plan_before_is_the_last_one_that_differs():
    store, baseline_for = two_plans()
    assert plan_before(store, baseline_for) is baseline_for(store[2])


def test_there_is_no_plan_before_without_a_change_or_without_a_baseline():
    """One plan throughout, copied from week to week; and updates left blank but the latest."""
    store, baseline_for = series([PLAN_1] * 6)
    assert plan_before(store, baseline_for) is None
    store, baseline_for = two_plans()
    assert plan_before(store, lambda update: baseline_for(update) if update is store.latest else None) is None


def test_a_change_of_baseline_is_told_with_what_it_absorbed():
    """U3, Friday 13 March: 80 h earned. On plan 1 the work done reaches Monday 9, 4.375 days before; on plan 2 it
    is on time (the hand values of ``test_evm_weekly``). 160 h and four tasks in both."""
    store, baseline_for = two_plans()
    changes = baseline_changes(store, baseline_for)
    assert len(changes) == 1
    text = baseline_change_text(changes.iloc[0])
    assert text.startswith("13 Mar 2026: new baseline.")
    assert "BAC 160 h in both" in text
    assert "4 calendar days of lag out" in text


@pytest.mark.parametrize(
    ("p6", "at_pace", "said"),
    [
        ("2027-03-23", "2027-05-02", "40 calendar days later than P6's forecast"),
        ("2027-03-23", "2027-03-03", "20 calendar days earlier than P6's forecast"),
        ("2027-03-23", "2027-03-23", "the date P6 forecasts"),
    ],
)
def test_p6s_finish_is_set_against_the_pace_so_far(p6, at_pace, said):
    text = p6_finish_reading(pd.Timestamp(p6), pd.Timestamp(at_pace), 0.78)
    assert "0.78" in text and said in text


def test_no_pace_or_no_finish_says_nothing():
    assert p6_finish_reading(pd.Timestamp("2027-03-23"), None, None) == ""
    assert p6_finish_reading(None, pd.Timestamp("2027-03-23"), 1.0) == ""


def test_the_index_chart_marks_the_change_of_baseline():
    table = pd.DataFrame({"data_date": pd.to_datetime(FRIDAYS), "spi": [1.0, 0.5, 0.75, 1.0, 0.8, 0.9]})
    unmarked = build_index_trend(table, {"spi": "SPI"})
    marked = build_index_trend(table, {"spi": "SPI"}, [pd.Timestamp(FRIDAYS[3])])
    assert len(marked.layout.shapes) == len(unmarked.layout.shapes) + 1
    assert "New baseline" in [note.text for note in marked.layout.annotations]


def _export(plans: dict[str, dict]) -> bytes:
    """A P6 XML export of one baseline per plan, by id."""
    held = []
    for number, (baseline_id, dates) in enumerate(plans.items()):
        activities = [
            activity(code, f"{number}{index}", *(f"{date.replace(' ', 'T')}:00" for date in dates[code]), 40)
            for index, code in enumerate("ABCD")
        ]
        held.append(baseline(baseline_id, f"BL-{number + 1}", activities))
    return pmxml_bytes(held, current_baseline=next(iter(plans)))


def _app(folder, monkeypatch, plans: dict[str, dict], named: list[str]):
    """The six updates of ``test_evm_weekly``, each naming a baseline of the export, read on their own."""
    monkeypatch.setattr("pmxmlkit.EXCEPTIONS", [])  # Monday to Friday, without the half Saturday of the kit
    (folder / "export.xml").write_bytes(_export(plans))
    for index, (friday, percents, name) in enumerate(zip(FRIDAYS, PROGRESS, named, strict=True)):
        update = xer_text(tasks_at(plans[name], percents), data_date=friday, project={"sum_base_proj_id": name})
        (folder / f"w{index}.xer").write_text(update, encoding="utf-8")
    at = _read(_started(folder, monkeypatch), 6)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:bl_choice"))
    box.set_value(BL_EACH).run()
    at = _done(at).switch_page("views/earned_value.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _told(at) -> list[str]:
    return [said.value for said in [*at.info, *at.caption, *at.warning] if "new baseline" in said.value]


def test_earned_value_tells_the_change_of_baseline(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch, {"370": PLAN_1, "380": PLAN_2}, ["370"] * 3 + ["380"] * 3)
    assert len(_told(at)) == 1 and "13 Mar 2026: new baseline" in _told(at)[0]


def test_a_copy_of_the_baseline_is_no_change(tmp_path, monkeypatch):
    """The weekly copy of the project carries the same baseline under another id."""
    at = _app(tmp_path, monkeypatch, {"370": PLAN_1, "380": PLAN_1}, ["370"] * 3 + ["380"] * 3)
    assert not _told(at)


def test_earned_value_sets_p6s_finish_beside_the_pace_so_far(tmp_path, monkeypatch):
    """Friday 27 March, on plan 1 (20 days, over since the 20th): 140 h earned, 17.5 days of plan in 25: SPI(t)
    0.70. The 2.5 days left take 3.57 at that pace: Thursday 2 April. P6's finish is the plan's, 20 March: the
    updates carry no forecast of their own."""
    at = _app(tmp_path, monkeypatch, {"370": PLAN_1}, ["370"] * 6)
    cards = {metric.label: metric.value for metric in at.metric}
    assert (cards["SPI(t)"], cards["Forecast finish (P6)"]) == ("0.700", "20 Mar 2026")
    assert cards["Forecast finish (pace so far)"] == "02 Apr 2026"
    assert any("13 calendar days later than P6's forecast" in said.value for said in at.info)


def test_the_milestone_page_shows_the_baseline(tmp_path, monkeypatch):
    """M is planned on Friday 13 March in the first update, picked as the baseline, and forecast on the 18th."""
    for number, (day, date) in enumerate((("02", "2026-03-13 17:00"), ("09", "2026-03-18 17:00"))):
        text = xer_text([_milestone("M", date)], data_date=f"2026-03-{day} 08:00")
        (tmp_path / f"w{number}.xer").write_text(text, encoding="utf-8")
    at = _read(_started(tmp_path, monkeypatch), 2)
    box = next(box for box in at.selectbox if (box.key or "").startswith("baseline:bl_choice"))
    box.set_value(at.session_state["store"].labels[0]).run()
    at = _done(at).switch_page("views/milestones.py").run()
    assert not at.exception, [error.value for error in at.exception]
    slips = next(frame.value for frame in at.dataframe if "baseline_wd" in frame.value.columns)
    assert slips["baseline_wd"].tolist() == [-3.0]
