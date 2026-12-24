"""The readings the Gantt's Ask field offers when the file holds the same label under two kinds."""

from datetime import date
from pathlib import Path

import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import ROOT_WBS, done, todo, xer_text

import xerscope

pytestmark = pytest.mark.oracle("property")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
CRANE_NODE = {
    "wbs_id": "20",
    "proj_id": "1",
    "parent_wbs_id": "10",
    "wbs_short_name": "CRANE",
    "wbs_name": "",
    "proj_node_flag": "N",
}
CRANE_RESOURCE = {"rsrc_id": "R1", "rsrc_short_name": "CRANE", "rsrc_name": "CRANE", "rsrc_type": "RT_Labor"}


def test_a_wbs_node_and_a_resource_with_the_same_label_are_each_offered(tmp_path, monkeypatch):
    """A WBS node coded CRANE (no name, so its label is "CRANE") and a resource short-named CRANE:
    "crnae" is close to both, so the list holds both, told apart by their kind, and the page draws."""
    text = xer_text(
        [todo("A", wbs_id="20")],
        wbs=[*ROOT_WBS, CRANE_NODE],
        resources=[CRANE_RESOURCE],
        rsrc=["A"],
    )
    (tmp_path / "a.xer").write_text(text)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    app = AppTest.from_file(str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py"), default_timeout=120)
    app = read_folder(app.run())
    app.switch_page("views/gantt.py").run()
    app.text_input(key="gantt_ask").set_value("crnae").run()
    assert not app.exception, [element.value for element in app.exception]
    (offered,) = [box for box in app.selectbox if str(box.key).startswith("gantt_ask_slot:")]
    named = [option.rsplit(" · ", 1)[0] for option in offered.options if "CRANE" in option]
    assert sorted(named) == ["Resource: CRANE", "WBS: CRANE"]


def test_the_gantt_draws_the_tasks_whose_date_falls_in_the_period(tmp_path, monkeypatch):
    """A: early finish 6 March, late finish 20 March; B: 13 and 13 March; C, done, has no late date.

    The week of 9 to 13 March keeps B on either date; the 16th to the 20th keeps A, on its late finish only."""

    def dates(early: str, late: str) -> dict:
        return {"early_start_date": "2026-03-02 08:00", "early_end_date": early, "late_end_date": late}

    tasks = [
        todo("A", **dates("2026-03-06 17:00", "2026-03-20 17:00")),
        todo("B", **dates("2026-03-13 17:00", "2026-03-13 17:00")),
        done("C", early_end_date="2026-02-27 17:00", late_end_date=""),
    ]
    (tmp_path / "p.xer").write_text(xer_text(tasks), encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    at.switch_page("views/gantt.py").run()

    def period_caption(date_read: str, first: int, last: int) -> list[str]:
        at.selectbox(key="gantt_period_date").set_value(date_read).run()
        at.date_input(key="gantt_period").set_value((date(2026, 3, first), date(2026, 3, last))).run()
        assert not at.exception
        return [caption.value for caption in at.caption if "tasks drawn" in caption.value or " from " in caption.value]

    def drawn_tasks() -> list[str]:
        return [option for option in at.selectbox(key="gantt_task_pick_0").options if " · " in option]

    late_week = period_caption("Late finish", 16, 20)
    assert late_week[0] == "Late finish from 2026-03-16 to 2026-03-20; 1 without this date left out."
    assert late_week[1].startswith("1 of 3 tasks drawn")
    assert drawn_tasks() == ["A · A"]
    period_caption("Early finish", 9, 13)
    assert drawn_tasks() == ["B · B"]
    at.date_input(key="gantt_period").set_value((date(2026, 3, 9),)).run()  # half picked: nothing is filtered yet
    assert not at.exception and not any("tasks drawn" in caption.value for caption in at.caption)
