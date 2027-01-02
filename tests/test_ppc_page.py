"""The PPC page draws the target the user types."""

import json
from pathlib import Path

import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import done, todo, xer_text

import xerscope

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")


def target_line(app) -> tuple[list[float], list[str]]:
    """The heights of the dotted horizontal lines of the PPC chart and the texts that label them."""
    specs = [json.loads(chart.proto.spec) for chart in app.get("plotly_chart")]
    layout = specs[0]["layout"]  # the one chart of the page: percent plan complete by week
    heights = [shape["y0"] for shape in layout.get("shapes", []) if shape["y0"] == shape["y1"]]
    return heights, [note["text"] for note in layout.get("annotations", [])]


@pytest.mark.oracle("property")
def test_the_ppc_target_input_moves_the_chart_target_line(sample_dir):
    """ "PPC target (%)" is "the dotted line of the chart" (its own help text): 80 by default
    (PPC_TARGET), and the line follows the value typed, here 60."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XERSCOPE_DATA", str(sample_dir))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
        app.switch_page("views/ppc.py").run()
        assert not app.exception
        by_default = target_line(app)
        app.number_input[0].set_value(60).run()
        assert not app.exception
        typed = target_line(app)
    assert by_default[0] == [80] and "target 80%" in by_default[1]
    assert typed[0] == [60] and "target 60%" in typed[1]


@pytest.mark.oracle("standard")
def test_a_committed_milestone_deleted_since_is_not_a_miss(tmp_path, monkeypatch):
    """Three finish milestones forecast in the week of 2 March: M1 achieved, M2 not, M3 deleted by the update of
    the 9th. A deleted commitment is a scope change (docs/formulas.md section 4): 1 kept of 2, the three listed."""
    week = {"task_type": "TT_FinMile", "target_drtn_hr_cnt": "0", "remain_drtn_hr_cnt": "0"}
    week |= {"early_start_date": "2026-03-04 17:00", "early_end_date": "2026-03-04 17:00"}
    before = [todo(code, **week) for code in ("M1", "M2", "M3")]
    achieved = done("M1", act_start_date="2026-03-04 17:00", act_end_date="2026-03-04 17:00", task_type="TT_FinMile")
    for name, tasks, data_date in [
        ("w0", before, "2026-03-02 08:00"),
        ("w1", [achieved, before[1]], "2026-03-09 08:00"),
    ]:
        (tmp_path / f"{name}.xer").write_text(xer_text(tasks, data_date=data_date), encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    app.switch_page("views/ppc.py").run()
    assert not app.exception
    said = next(caption.value for caption in app.caption if caption.value.startswith("Read as the commitments above"))
    assert "1 kept of 2, deleted ones left out." in said
    listed = next(frame.value for frame in app.dataframe if "M3" in frame.value.to_string())
    assert len(listed) == 3
