"""The baselines side by side in the window, before one is chosen: what each makes of the latest update.

The same work reads late on one plan and nearly on time on another. The window shows how much before the choice,
and says that the baseline to take is the one in force, not the one with the best figure.
"""

from __future__ import annotations

import pandas as pd
import pytest
from conftest import baseline_upload, widget_named
from file_projects import two_projects
from pmxmlkit import activity, baseline, pmxml_bytes
from test_baseline_choice import _read, _started
from test_evm_weekly import FRIDAYS, PLAN_1, PLAN_2, PROGRESS, plan, tasks_at
from xerkit import snap, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.against_baseline.ev_since_baseline import compared_baselines, comparison_reading
from xerscope.app.base.session import BL_FILE

pytestmark = pytest.mark.oracle("standard")


def test_the_update_is_measured_on_each_baseline_oldest_first():
    """U4, Friday 20 March: A and B done, C at 50 %, 100 h of 160. Plan 1 asked for all four, 160 h: 0.625. Plan
    2, made on 6 March, asked for A, B and C, 120 h: 0.833."""
    update = snap(tasks_at(PLAN_1, PROGRESS[4]), data_date=FRIDAYS[4])
    later = Baseline.from_snapshot(snap(tasks_at(PLAN_2, {}), data_date=FRIDAYS[2]))
    table = compared_baselines(update, {"amended": later, "contract": plan(PLAN_1)})
    assert table["baseline"].tolist() == ["contract", "amended"]
    assert table["pv_hr"].tolist() == [160.0, 120.0]
    assert table["spi"].tolist() == [pytest.approx(0.625), pytest.approx(100 / 120)]
    assert table["bl_finish"].tolist() == [pd.Timestamp("2026-03-20 17:00"), pd.Timestamp("2026-03-27 17:00")]
    assert table["data_date"].tolist() == [pd.Timestamp("2026-02-23 08:00"), pd.Timestamp(FRIDAYS[2])]


STATUS_DATE = pd.Timestamp("2026-10-19 08:00")


def _table(**spis: float | None) -> pd.DataFrame:
    """Baselines alike but for their SPI: 30 tasks held, 8,000 h, the same finish."""
    table = pd.DataFrame({"baseline": list(spis), "spi": pd.Series(list(spis.values()), dtype=float)})
    return table.assign(tasks_held=30, bac_hr=8000.0, bl_finish=pd.Timestamp("2027-03-09"))


def test_the_reading_gives_the_two_ends_and_does_not_choose():
    text = comparison_reading(_table(contract=0.68, draft=0.75, amended=0.93, empty=None), STATUS_DATE)
    assert text == (
        "The same update reads SPI 0.68 on contract and 0.93 on amended. Take the baseline in force on 19 Oct "
        "2026, the update's status date, not the one with the best figure."
    )


def test_the_reading_says_when_the_choice_changes_nothing_or_cannot_be_read():
    assert comparison_reading(_table(a=0.681, b=0.684), STATUS_DATE) == (
        "The SPI of the update is 0.68 on every baseline, on the earned value basis picked."
    )
    assert comparison_reading(_table(a=0.68), STATUS_DATE) == ""
    assert comparison_reading(_table(a=None, b=None), STATUS_DATE) == ""


def test_equal_indices_on_plans_that_finish_apart_do_not_read_as_no_matter():
    table = _table(contract=0.5, amended=0.5)
    table.loc[1, ["bl_finish", "bac_hr"]] = [pd.Timestamp("2027-03-16"), 8360.0]
    assert comparison_reading(table, STATUS_DATE).endswith(
        "but the planned finish goes from 09 Mar 2027 to 16 Mar 2027 and the BAC from 8,000 to 8,360 h: the choice "
        "still counts."
    )


@pytest.mark.parametrize(("held", "is_compared"), [(15, True), (14, False)])
def test_a_baseline_holding_under_half_the_tasks_is_not_an_end(held, is_compared):
    table = _table(contract=0.62, amended=0.7, other=1.0)
    table.loc[2, "tasks_held"] = held
    said = comparison_reading(table, STATUS_DATE)
    assert ("1.00 on other" in said) == is_compared
    assert ("other holds few of its tasks" in said) != is_compared


def _toggle(at):
    return next(toggle for toggle in at.toggle if "bl_compare" in (toggle.key or ""))


def _compared(at) -> pd.DataFrame | None:
    return next((frame.value for frame in at.dataframe if {"spi", "tasks_held"} <= set(frame.value.columns)), None)


def test_the_window_compares_the_updates_before_the_latest_before_any_choice(sample_dir, monkeypatch):
    """The demo, 19 October, on current dates: values read apart from this code (BAC, PV, SPI)."""
    at = _read(_started(sample_dir, monkeypatch), 8)
    assert _compared(at) is None  # nothing is computed until asked
    widget_named(at, "ev_basis").set_value("budgeted_current").run()
    _toggle(at).set_value(True).run()
    assert not at.exception, [error.value for error in at.exception]
    table = _compared(at)
    assert len(table) == 7  # the latest update is no baseline of itself
    figures = table.assign(day=table["data_date"].astype(str).str[:10]).set_index("day")[["bac_hr", "pv_hr", "spi"]]
    assert figures.loc["2026-08-31"].round(2).tolist() == [8040, 2480, 0.68]
    assert figures.loc["2026-09-28"].round(2).tolist() == [8360, 2240, 0.75]
    assert figures.loc["2026-10-12"].round(2).tolist()[::2] == [8360, 0.93]
    assert widget_named(at, "bl_choice").value is None  # comparing chooses nothing
    assert at.button(key="files_done").disabled


def _plan_in_xml(number: str, name: str, dates: dict, codes: str = "ABCD") -> str:
    activities = [
        activity(code, f"{number}{index}", *(f"{date.replace(' ', 'T')}:00" for date in dates[code]), 40)
        for index, code in enumerate(codes)
    ]
    return baseline(number, name, activities)


def _two_updates(folder, names: str = "") -> None:
    """The updates of 13 and 20 March of plan 1; ``names``: the baseline the latest one names in P6."""
    for index in (3, 4):
        project = {"sum_base_proj_id": names}
        text = xer_text(tasks_at(PLAN_1, PROGRESS[index]), data_date=FRIDAYS[index], project=project)
        (folder / f"w{index}.xer").write_text(text, encoding="utf-8")


def _spi_by_name(at) -> dict[str, float]:
    assert not at.exception, [error.value for error in at.exception]
    table = _compared(at)
    return dict(zip(table["baseline"], table["spi"].round(3), strict=True))


@pytest.fixture
def _mondays_to_fridays(monkeypatch):
    monkeypatch.setattr("pmxmlkit.EXCEPTIONS", [])


@pytest.mark.usefixtures("_mondays_to_fridays")
def test_the_baselines_of_a_p6_xml_export_are_compared_with_the_updates(tmp_path, monkeypatch):
    """Two updates and an export of two baselines, plan 1 and plan 2: three rows, the one P6 names marked."""
    held = [_plan_in_xml("370", "Contract", PLAN_1), _plan_in_xml("380", "Amended", PLAN_2)]
    (tmp_path / "export.xml").write_bytes(pmxml_bytes(held, current_baseline="370"))
    _two_updates(tmp_path, names="380")
    at = _read(_started(tmp_path, monkeypatch), 2)
    _toggle(at).set_value(True).run()
    spis = _spi_by_name(at)
    assert len(spis) == 3
    assert [spi for name, spi in spis.items() if "370" in name] == [0.625]
    assert [spi for name, spi in spis.items() if "380" in name] == [0.833]
    marked = _compared(at).set_index("baseline")["named_in_p6"]
    assert [name for name, by in marked.items() if by == "latest update"] == [
        name for name in marked.index if "380" in name
    ]
    assert any("Take the baseline in force on 20 Mar 2026" in said.value for said in at.info)


@pytest.mark.usefixtures("_mondays_to_fridays")
def test_a_baseline_that_cannot_be_read_leaves_the_others(tmp_path, monkeypatch):
    held = [_plan_in_xml("370", "Contract", PLAN_1), _plan_in_xml("390", "Empty", PLAN_1, codes="")]
    (tmp_path / "export.xml").write_bytes(pmxml_bytes(held))
    _two_updates(tmp_path)
    at = _read(_started(tmp_path, monkeypatch), 2)
    _toggle(at).set_value(True).run()
    assert [spi for name, spi in _spi_by_name(at).items() if "370" in name] == [0.625]
    assert any("390" in caption.value and "is not compared" in caption.value for caption in at.caption)


@pytest.mark.usefixtures("_mondays_to_fridays")
def test_the_file_uploaded_is_compared_not_the_one_of_the_folder(tmp_path, monkeypatch):
    """The folder holds plan 1; plan 2 is uploaded and not applied yet: plan 2 is what Done would take."""
    (tmp_path / "export.xml").write_bytes(pmxml_bytes([_plan_in_xml("370", "Contract", PLAN_1)]))
    _two_updates(tmp_path)
    at = _read(_started(tmp_path, monkeypatch), 2)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    widget_named(at, "bl_folder_file").set_value("").run()
    upload = ("up.xml", pmxml_bytes([_plan_in_xml("380", "Amended", PLAN_2)]), "text/xml")
    baseline_upload(at).set_value(upload).run()
    _toggle(at).set_value(True).run()
    names = list(_spi_by_name(at))
    assert any("380" in name for name in names) and not any("370" in name for name in names)


def test_a_separate_xer_is_compared(tmp_path, monkeypatch):
    """Plan 2 in an XER of the baselines folder: 0.833, as from an export."""
    _two_updates(tmp_path)
    (tmp_path / "baselines").mkdir()
    (tmp_path / "baselines" / "bl.xer").write_text(xer_text(tasks_at(PLAN_2, {}), data_date=FRIDAYS[2]), "utf-8")
    at = _read(_started(tmp_path, monkeypatch), 2)
    widget_named(at, "bl_choice").set_value(BL_FILE).run()
    box = widget_named(at, "bl_folder_file")
    box.set_value(next(option for option in box.options if "bl.xer" in option)).run()
    _toggle(at).set_value(True).run()
    assert [spi for name, spi in _spi_by_name(at).items() if "separate file" in name] == [0.833]


def test_the_baseline_the_latest_file_holds_is_compared(tmp_path, monkeypatch):
    for index, data_date in enumerate(("2026-03-02 08:00", "2026-03-09 08:00")):
        (tmp_path / f"w{index}.xer").write_text(two_projects(data_date=data_date), "utf-8")
    at = _read(_started(tmp_path, monkeypatch), 2)
    _toggle(at).set_value(True).run()
    table = _compared(at).set_index("baseline")
    assert table["named_in_p6"].to_dict()["BL (2) · in the latest file"] == "latest update" and len(table) == 2
