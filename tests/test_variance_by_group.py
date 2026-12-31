"""Who carries the schedule variance: EV - PV shared out by task code value or by WBS level 1.

The groups share the tasks BAC, PV and EV total, so their SV adds up to the SV of the page, whatever the group.
The update is the one of ``test_evm_code_filter``, Friday 13 March 17:00, five tasks of 40 h whose plan is over:
A done, B and C at 50 %, D not started, E done. CIV holds A and B, MEC holds C and D, E has no discipline.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest
from conftest import baseline_box, read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP
from test_earned_schedule import planned, progressed
from test_evm_code_filter import DISCIPLINE, PLAN, WEEK_1, WEEK_2, end_of_week_2, the_plan
from xerkit import xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.evm import earned, ev_point
from xerscope.analysis.against_baseline.variance_by_group import (
    WBS_LEVEL_1,
    group_of_tasks,
    variance_by_group,
    variance_reading,
)
from xerscope.anonymize import Anonymizer

pytestmark = pytest.mark.oracle("standard")


NO_FLOAT = pd.Series(dtype=float)  # no total float at hand


def _by_discipline(update, baseline) -> pd.DataFrame:
    return variance_by_group(earned(update, baseline), group_of_tasks(update, "Discipline"), NO_FLOAT)


def test_the_variance_is_shared_out_by_work_part():
    """CIV: 40 + 20 earned of 80 planned, -20, SPI 0.75. MEC: 20 + 0 of 80, -60, SPI 0.25. No discipline: E, on
    plan. The value furthest behind comes first; its largest gap is D, 40 h."""
    table = _by_discipline(end_of_week_2(), the_plan()).set_index("work_part")
    assert table.index.tolist() == ["MEC", "CIV", "(no value)"]
    assert table["sv_hr"].tolist() == [-60.0, -20.0, 0.0]
    assert table["spi"].tolist() == [0.25, 0.75, 1.0]
    assert table["bac_hr"].tolist() == [80.0, 80.0, 40.0]
    assert table["tasks_held"].tolist() == [2, 2, 1]
    assert table["tasks_behind"].tolist() == [2, 1, 0]
    assert table["furthest_behind"].tolist() == ["D", "B", ""]


def test_the_lowest_float_of_the_late_tasks_says_whether_the_finish_is_at_risk():
    """MEC is late by C (3 days of float) and D (-2): -2. CIV by B alone (10), not A (0), which is done."""
    update = end_of_week_2()
    floats = pd.Series({"A": 0.0, "B": 10.0, "C": 3.0, "D": -2.0, "E": 5.0})
    table = variance_by_group(earned(update, the_plan()), group_of_tasks(update, "Discipline"), floats)
    lowest = table.set_index("work_part")["lowest_float_d"]
    assert (lowest["MEC"], lowest["CIV"]) == (-2.0, 10.0)
    assert pd.isna(lowest["(no value)"])


def test_tasks_on_the_project_node_have_a_name():
    update = end_of_week_2()
    update = replace(update, tasks=update.tasks.assign(wbs_l1=""))
    assert set(group_of_tasks(update, WBS_LEVEL_1)) == {"(project level)"}


@pytest.mark.parametrize("group", ["Discipline", WBS_LEVEL_1])
def test_the_groups_add_up_to_the_figures_of_the_page(group):
    """BAC 200, PV 200, EV 120: SV -80, by any group."""
    update, baseline = end_of_week_2(), the_plan()
    table = variance_by_group(earned(update, baseline), group_of_tasks(update, group), NO_FLOAT)
    point = ev_point(update, baseline)
    sums = table[["bac_hr", "pv_hr", "ev_hr", "sv_hr"]].sum().tolist()
    assert sums == [point.bac_hr, point.pv_hr, point.ev_hr, point.ev_hr - point.pv_hr] == [200.0, 200.0, 120.0, -80.0]


def test_a_task_deleted_from_the_update_is_in_no_group():
    """The plan holds X, 40 h, no longer in the update: P6 totals the tasks of the update, so do the groups."""
    plan = the_plan()
    extra = plan.frame.loc[["A"]].rename(index={"A": "X"})
    held = Baseline(pd.concat([plan.frame, extra]), plan.label, plan.snapshot)
    assert _by_discipline(end_of_week_2(), held)["bac_hr"].sum() == 200.0


def test_a_group_with_nothing_to_earn_is_left_out_and_one_not_due_has_no_spi():
    values = pd.DataFrame(
        {
            "in_snapshot": True,
            "bl_labor_hr": [0.0, 40.0],
            "pv_hr": 0.0,
            "ev_hr": 0.0,
            "task_name": "",
        },
        index=pd.Index(["A", "B"], name="task_code"),
    )
    table = variance_by_group(values, pd.Series({"A": "milestones", "B": "later"}), NO_FLOAT)
    assert table["work_part"].tolist() == ["later"]
    assert table["spi"].isna().all()


def test_an_anonymised_export_codes_the_groups_and_names_none():
    """A code value can be a company: each is told apart by its code of the session."""
    table = _by_discipline(end_of_week_2(), the_plan())
    table.insert(0, "split_by", "Discipline")
    anonymous = Anonymizer().frame(table)
    groups = anonymous["work_part"].tolist()
    assert groups[2] == "(no value)" and groups[0] != groups[1] and not {"MEC", "CIV"} & set(groups)
    assert set(anonymous["split_by"]) == {""}
    assert not Anonymizer.SAFE_TEXT & set(table)


def _table(**gaps: float) -> pd.DataFrame:
    return pd.DataFrame({"work_part": list(gaps), "sv_hr": list(gaps.values())}).sort_values("sv_hr")


def test_the_reading_names_who_carries_most_of_the_hours_behind():
    assert variance_reading(_table(MEC=-60.0, CIV=-20.0)) == "80 h behind plan: MEC carries 60 h of them (75 %)."


def test_the_reading_says_what_the_total_hides():
    """-60 and +50: the page's SV reads -10 h, a sixth of what MEC is behind."""
    text = variance_reading(_table(MEC=-60.0, CIV=50.0))
    assert text == (
        "MEC is 60 h behind plan. Others are 50 h ahead, so the SV of the whole reads -10 h: it hides part of "
        "what is behind."
    )


def test_the_reading_says_when_nothing_is_behind():
    assert variance_reading(_table(MEC=0.2, CIV=50.0)) == "No group is behind plan."


def _shown(folder, monkeypatch) -> AppTest:
    """Earned value on the files of ``folder``, the first update as the baseline of the latest."""
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    baseline_box(at).set_value(at.session_state["store"].labels[0]).run()
    at.switch_page("views/earned_value.py").run()
    assert not at.exception, [error.value for error in at.exception]
    return at


def _variances(at: AppTest) -> dict[str, float]:
    table = next(frame.value for frame in at.dataframe if "tasks_behind" in frame.value)
    return dict(zip(table["work_part"], table["sv_hr"], strict=True))


def test_earned_value_shares_the_variance_by_wbs_level_1(sample_dir, monkeypatch):
    """On the demo the rows add up to the SV card."""
    at = _shown(sample_dir, monkeypatch)
    card = next(metric.value for metric in at.metric if metric.label == "SV")
    variances = _variances(at)
    assert f"{sum(variances.values()):+,.0f} h" == card
    assert any(f"{next(iter(variances))} carries" in said.value for said in at.info)


def test_earned_value_shares_the_variance_by_the_task_code_picked(tmp_path, monkeypatch):
    """The plan, then the end of week 2 with B not started: CIV 40 - 80 = -40, MEC 0 - 80 = -80, E 0 - 40 = -40."""
    codes = [(code, "Discipline", value) for code, value in DISCIPLINE.items()]
    tasks = [planned(code, *dates) for code, dates in PLAN.items()]
    started = [progressed(tasks[0], 100), *tasks[1:]]
    for name, held, date in (("w0", tasks, WEEK_1[0]), ("w2", started, WEEK_2[1])):
        (tmp_path / f"{name}.xer").write_text(xer_text(held, codes=codes, data_date=date), encoding="utf-8")
    at = _shown(tmp_path, monkeypatch)
    box = next(box for box in at.selectbox if box.key == "ev_variance_group")
    code_type = next(option for option in box.options if "Discipline" in option)
    box.set_value(code_type).run()
    assert not at.exception
    assert sorted(_variances(at).values()) == [-80.0, -40.0, -40.0]
    assert any(name.startswith("MEC") for name in _variances(at))
