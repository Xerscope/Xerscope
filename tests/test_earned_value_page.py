"""The Earned value page's "Show as % of BAC" toggle redraws the S-curve over the BAC."""

import base64
import csv
import io
import json
from pathlib import Path

import numpy as np
import pytest
from conftest import baseline_box, read_folder
from pmxmlkit import activity, baseline, pmxml_bytes
from streamlit.testing.v1 import AppTest
from xerkit import xer_text

import xerscope
from xerscope.app.base.session import BL_EACH
from xerscope.app.page import downloads, sets

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")


def s_curve(app) -> dict:
    """The plotly spec of the S-curve: the chart that draws the trace "EV (earned)"."""
    specs = [json.loads(chart.proto.spec) for chart in app.get("plotly_chart")]
    return next(spec for spec in specs if "EV (earned)" in [trace.get("name") for trace in spec["data"]])


def last_earned_value(spec: dict) -> float:
    """The y of the last point of the EV trace (plotly sends numbers as base64 arrays)."""
    trace = next(trace for trace in spec["data"] if trace["name"] == "EV (earned)")
    y = trace["y"]
    values = np.frombuffer(base64.b64decode(y["bdata"]), dtype=y["dtype"]) if isinstance(y, dict) else y
    return float(values[-1])


@pytest.mark.oracle("property")
def test_the_percent_toggle_draws_the_s_curve_as_a_share_of_the_bac(sample_dir):
    """The KPI "Percent complete" is EV / BAC of the update shown (P6: Earned Value Labor Units / Budget At
    Completion). With the toggle on, the S-curve's last EV point, the update shown, is that same share and
    the axis reads "% of BAC"; with it off, the point is in labor hours, EV = share x BAC."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XERSCOPE_DATA", str(sample_dir))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
        app.switch_page("views/earned_value.py").run()
        assert not app.exception
        percent_complete = next(m for m in app.metric if m.label == "Percent complete")
        share = float(percent_complete.value.removesuffix(" %"))  # shown with one decimal
        hours_spec = s_curve(app)
        assert hours_spec["layout"]["yaxis"]["title"]["text"] == "labor hours"
        hours = last_earned_value(hours_spec)

        app.toggle(key="ev_pct_toggle").set_value(True).run()
        assert not app.exception
        percent_spec = s_curve(app)
    assert percent_spec["layout"]["yaxis"]["title"]["text"] == "% of BAC"
    assert last_earned_value(percent_spec) == pytest.approx(share, abs=0.05)
    assert hours != pytest.approx(share, abs=0.05)  # without the toggle the point is in hours, not the share


@pytest.mark.oracle("property")
def test_a_baseline_made_under_way_adds_the_indices_since_it_was_made(sample_dir):
    """The demo series against its first update (work not started) has no figure since the baseline; against its
    third, made with work under way, the page shows SPI and SPI(t) since then, and the cumulative ones stay."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XERSCOPE_DATA", str(sample_dir))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
        app.switch_page("views/earned_value.py").run()
        labels = [metric.label for metric in app.metric]
        assert "SPI since the baseline" not in labels
        third = app.session_state["store"].labels[2]
        baseline_box(app, "bl_choice").select(third)
        assert not app.exception, [error.value for error in app.exception]
        shown = {metric.label: metric.value for metric in app.metric}
    assert {"SPI (labor units)", "SPI(t)", "SPI since the baseline", "SPI(t) since the baseline"} <= set(shown)
    assert float(shown["SPI since the baseline"]) > 0


def _update(data_date: str, codes: tuple[str, ...], finish: str = "2026-03-13 17:00", **project) -> str:
    tasks = [
        {"task_code": code, "task_name": f"Pipework {code}", "target_work_qty": "40", "early_end_date": finish}
        for code in codes
    ]
    return xer_text(tasks, data_date=data_date, project={"proj_id": "1", **project})


def _probable_baseline(folder: Path, monkeypatch) -> AppTest:
    """An update of 6 April whose pointer names a loaded update, a probable baseline: A1 and A3 are past their
    baseline finish, A2 has been deleted since."""
    old = _update("2026-02-02 08:00", ("A1", "A2", "A3"), proj_id="150", proj_short_name="SECRETPLAN")
    old = old.replace("\t1\t", "\t150\t")
    (folder / "secretfile.xer").write_text(old)
    new = _update("2026-04-06 08:00", ("A1", "A3"), "2026-04-17 17:00", proj_short_name="NEW", sum_base_proj_id="150")
    (folder / "new.xer").write_text(new)
    held = baseline("999", "Unrelated", [activity("A1", "9991", "2026-03-02T08:00:00", "2026-03-13T17:00:00", 40)])
    (folder / "export.xml").write_bytes(pmxml_bytes([held], current_baseline="999"))
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    baseline_box(app, "bl_choice").select(BL_EACH)
    baseline_box(app, "bl_folder_file").select("export.xml")
    app.session_state["files_open"] = False
    return app.run()


def _files_offered(app: AppTest, page: str, only: str = "") -> dict[str, tuple[str, str]]:
    """The CSV downloads of ``page`` whose name starts with ``only``: file name -> (the file as it is, the file
    anonymised), as text."""
    offered = {}

    def recording(frame, filename, *args, sources=None, **kwargs):
        if not filename.startswith(only):
            return
        anonymiser = downloads.anonymizer(prepare=True, sources=sources)
        offered[filename] = (downloads.csv_bytes(frame).decode("utf-8-sig"), anonymiser.csv(frame).decode("utf-8-sig"))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(downloads, "csv_download", recording)
        patch.setattr(sets, "csv_download", recording)
        app.switch_page(page).run()
        if page == "views/health.py":
            app.toggle(key="health_expand").set_value(True).run()
    assert not app.exception, [error.value for error in app.exception]
    return offered


def _notes(text: str) -> set[str]:
    return {row["note"] for row in csv.DictReader(io.StringIO(text))}


BASIS = "EV basis: Budgeted values with planned dates"


@pytest.mark.oracle("property")
def test_the_files_of_earned_value_say_which_baseline_they_were_read_on(tmp_path, monkeypatch):
    """ADR-0019: a probable baseline is said on every page, warning and download. With the switch on, the names
    of the baseline, its file and its project are replaced, the rest of the note stays."""
    app = _probable_baseline(tmp_path, monkeypatch)
    offered = _files_offered(app, "views/earned_value.py")
    stamp = "2026-04-06"
    for name in (f"earned_{stamp}.csv", f"earned_deleted_{stamp}.csv", f"variance_{stamp}.csv"):
        plain, anonymised = offered[name]
        for text in (plain, anonymised):
            (note,) = _notes(text)
            assert note.startswith("probable: ") and note.endswith(BASIS), (name, note)
        assert "secretfile" in plain
        assert not [secret for secret in ("secretfile", "SECRETPLAN", "Pipework") if secret in anonymised], name


@pytest.mark.oracle("property")
def test_what_the_baseline_asks_for_says_which_baseline_it_was_read_on(tmp_path, monkeypatch):
    """ADR-0019: PPC & progress's list of what the baseline asks for holds its dates and the tasks overdue
    against it."""
    plain, anonymised = _files_offered(_probable_baseline(tmp_path, monkeypatch), "views/ppc.py", only="asked_")[
        "asked_by_baseline_2026-04-06.csv"
    ]
    for text in (plain, anonymised):
        (note,) = _notes(text)
        assert note.startswith("probable: ") and note.endswith(BASIS), note
    assert "secretfile" in plain
    assert not [secret for secret in ("secretfile", "SECRETPLAN", "Pipework") if secret in anonymised]


@pytest.mark.oracle("property")
def test_the_lists_of_a_check_that_reads_a_baseline_name_it(tmp_path, monkeypatch):
    """P6-12, late activities, is read against the baseline; P6-01, missing logic, reads none."""
    offered = _files_offered(_probable_baseline(tmp_path, monkeypatch), "views/health.py")
    for name in ("P6-12_2026-04-06.csv",):
        for text in offered[name]:
            (note,) = _notes(text)
            assert note.startswith("baseline: probable: "), note
        assert "secretfile" not in offered[name][1] and "SECRETPLAN" not in offered[name][1]
    assert "note" not in offered["P6-01_2026-04-06.csv"][0].splitlines()[0]
    trail = next(text for name, (text, _) in offered.items() if name.endswith("_flagged.csv"))
    by_check = {(row["check_id"], row["note"].split(":")[0]) for row in csv.DictReader(io.StringIO(trail))}
    assert ("P6-12", "baseline") in by_check and ("P6-01", "") in by_check


@pytest.mark.oracle("property")
def test_the_sets_of_a_check_that_reads_a_baseline_name_it(tmp_path, monkeypatch):
    app = _probable_baseline(tmp_path, monkeypatch)
    app.switch_page("views/audit.py").run()
    app.selectbox(key="audit_check:P6").set_value("P6-12").run()
    offered = _files_offered(app, "views/audit.py")
    sets_offered = [text for name, (text, _) in offered.items() if name.startswith("P6-12_")]
    assert sets_offered and all(all(n.startswith("baseline: probable: ") for n in _notes(t)) for t in sets_offered)
