"""Text the app did not write (a file, a browser, an uploaded standard) is shown as written, and bounded.

OWASP ASVS 5.0.0: 1.2.1 (output encoding for the context), 1.3.7 (no template built from untrusted text),
3.2.2 (text shown as text, not as HTML), 2.2.1 and 2.4.1 (inputs validated and bounded), 15.2.2 (a costly
request does not take the app down).
"""

import ast
import importlib
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import todo, xer_text

import xerscope
from xerscope.analysis.quality.standards import (
    MAX_CHECKS,
    MAX_LONG_TEXT,
    MAX_SHORT_TEXT,
    builtin_standards,
    loads_standard,
)
from xerscope.analysis.schedule.cpm import ScheduleError
from xerscope.app.access import sign_in
from xerscope.app.files import loading
from xerscope.app.page import ask_field
from xerscope.sample import generate
from xerscope.viz.charts import build_activity_float, build_finish_trend

SOURCE = Path(xerscope.__file__).parent
APP = str(SOURCE / "app" / "streamlit_app.py")
LINK = "[sign in again](https://example.invalid/x)"
HTML_LINK = '<a href="https://example.invalid/x">sign in again</a>'


def _standard(checks: int = 1, name: str = "Mine", text: str = "") -> str:
    metric = '[[metric]]\nid = "M{}"\nname = {!r}\nrule = "missing_logic"\ntarget = "<= 5%"\n'
    metric += "description = {!r}\nsource = {!r}\ngroup = {!r}\n"
    head = f'[standard]\nid = "HOSTILE"\nname = {name!r}\ndescription = {text!r}\nsource = {text!r}\n'
    return head + "".join(metric.format(number, name, text, text, text) for number in range(checks))


def _markdown_texts(at: AppTest) -> list[str]:
    """Every text of the page that Streamlit reads as Markdown, labels and options included."""
    texts = [
        *(element.value for kind in (at.markdown, at.caption, at.info, at.warning, at.error) for element in kind),
        *(metric.label for metric in at.metric),
        *(expander.label for expander in at.expander),
    ]
    for group in at.get("button_group"):
        texts += [option.content for option in group.proto.options]
    return texts


@pytest.mark.oracle("property")
def test_a_standard_s_own_text_is_shown_as_written(sample_dir, tmp_path, monkeypatch):
    folder = tmp_path / "standards"
    folder.mkdir()
    (folder / "hostile.toml").write_text(_standard(name=f"Mine {LINK}", text=LINK), encoding="utf-8")
    monkeypatch.setenv("XERSCOPE_DATA", str(sample_dir))
    monkeypatch.setenv("XERSCOPE_STANDARDS", str(folder))
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    seen = 0
    for page, picker in (("health", "health_std"), ("audit", "audit_std"), ("overview", None)):
        at.switch_page(f"views/{page}.py").run()
        if picker:
            at.session_state[picker] = "HOSTILE"
            at.run()
        assert not at.exception, page
        shown = [text for text in _markdown_texts(at) if "sign in again" in text]
        seen += len(shown)
        assert not [text for text in shown if LINK in text], page  # a link needs "](": both brackets escaped
    assert seen >= 5  # the standard was drawn: its option, caption, group, title and measure


@pytest.mark.oracle("property")
def test_the_browser_s_name_and_the_email_on_my_sessions_are_shown_as_written(monkeypatch, tmp_path):
    now = int(time.time())
    readers = tmp_path / "emails.txt"
    readers.write_text("ann-sub\n", encoding="utf-8")
    monkeypatch.setattr(sign_in, "APP_STARTED", float(now - 60))
    monkeypatch.setenv("XERSCOPE_SIGN_IN", "required")
    monkeypatch.setenv("XERSCOPE_READERS", str(readers))
    monkeypatch.setattr(sign_in, "REGISTRY", sign_in.Registry())
    monkeypatch.setattr(
        sign_in, "current_reader", lambda: sign_in.Reader("ann-sub", now - 30, f"Moz {LINK}", now + 60, "tab", LINK)
    )
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.switch_page("views/sessions.py").run()
    (line,) = [caption.value for caption in at.caption if "last action" in caption.value]
    assert "sign in again" in line and LINK not in line
    (label,) = [caption.value for caption in at.caption if caption.value.startswith("Signed in as ")]
    assert "sign in again" in label and LINK not in label


def _float_rows(code: str, link_type: str = "FS") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "data_date": pd.to_datetime(["2026-03-02", "2026-03-09"]),
            "task_code": code,
            "role": "task",
            "level": 0,
            "total_float_d": [5.0, 3.0],
            "early_finish": pd.to_datetime(["2026-04-01", "2026-04-03"]),
            "finish": pd.to_datetime(["2026-04-01", "2026-04-03"]),
            "link_type": link_type,
            "driving_link": True,
            "primary": None,
            "secondary": None,
        }
    )


@pytest.mark.oracle("property")
def test_the_float_chart_s_template_does_not_depend_on_the_activity_id():
    """Plotly fills %{...} of a hover template: an Activity ID written into it could name a field."""
    plain, crafted = (build_activity_float(_float_rows(code)).data[0] for code in ("A1", "A1%{x}<b>"))
    assert crafted.hovertemplate == plain.hovertemplate


@pytest.mark.oracle("property")
def test_file_text_reaches_plotly_as_text():
    summary = pd.DataFrame(
        {
            "data_date": pd.to_datetime(["2026-03-02"]),
            "forecast_finish": pd.to_datetime(["2026-05-01"]),
            "finish_shift_wd": [None],
            "source": [HTML_LINK],
        }
    )
    for figure in (build_finish_trend(summary), build_activity_float(_float_rows("A1", HTML_LINK))):
        hover = " ".join(str(value) for value in figure.data[0].customdata.ravel())
        assert "<a " not in hover and "&lt;a href=" in hover


@pytest.mark.oracle("property")
def test_raw_html_reaches_a_page_from_the_known_calls_only():
    """A new st.html or unsafe_allow_html is a new place to escape: it is reviewed, then added here."""
    calls = set()
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "html":
                calls.add(path.relative_to(SOURCE).as_posix())
            assert not (isinstance(node, ast.keyword) and node.arg == "unsafe_allow_html"), path
    assert calls == {"app/base/theme.py", "app/page/activity_details.py"}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "refused"),
    [
        (_standard(MAX_CHECKS), None),
        (_standard(MAX_CHECKS + 1), f"{MAX_CHECKS + 1} checks"),
        (_standard(name="n" * MAX_SHORT_TEXT, text="t" * 40), None),
        (_standard(name="n" * (MAX_SHORT_TEXT + 1)), "name"),
        (_standard().replace("description = ''", f"description = '{'d' * (MAX_LONG_TEXT + 1)}'", 1), "description"),
    ],
)
def test_a_standard_is_bounded(text, refused):
    if refused is None:
        assert loads_standard(text).id == "HOSTILE"
    else:
        with pytest.raises(ValueError, match=refused):
            loads_standard(text)


@pytest.mark.oracle("property")
def test_the_built_in_standards_fit_the_bounds():
    assert all(len(standard.metrics) <= MAX_CHECKS for standard in builtin_standards().values())


@pytest.mark.oracle("property")
def test_two_readers_loads_run_one_after_the_other(monkeypatch):
    """Each load parses exports at about a gigabyte each: two at once would pass the memory cap."""
    running, most, lock = 0, 0, threading.Lock()

    def read_updates(waiting, choices, cancelled):
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        yield from ((name, "read", {}) for name, _ in waiting)

    monkeypatch.setattr(loading, "read_updates", read_updates)
    jobs = [loading.LoadJob([(f"{number}.xer", b"")], {}) for number in range(4)]
    threads = [threading.Thread(target=job.run) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert most == 1 and all(job.done and len(job.results) == 1 for job in jobs)


@pytest.mark.oracle("property")
def test_a_load_cancelled_while_it_waits_reads_nothing(monkeypatch):
    read = []
    monkeypatch.setattr(loading, "read_updates", lambda waiting, *_: read.append(waiting) or iter(()))
    job = loading.LoadJob([("a.xer", b"")], {}, cancelled=True)
    job.run()
    assert job.done and not read


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("cell", ["-1", "1.5", "many", "99999999999999999999"])
def test_a_report_count_that_is_not_a_count_is_named_and_refused(cell):
    """ASVS 5.0.0 2.2.1: a count is a whole number of zero or more; the message names the check."""
    from xerscope.analysis.quality.checks import checked_counts

    typed = pd.DataFrame({"id": ["P6-01", "P6-02"], "found": ["3", cell], "total": ["10", ""]})
    with pytest.raises(ValueError, match=re.escape("P6-02, found")):
        checked_counts(typed)
    assert checked_counts(typed.head(1)).iloc[0].to_dict() == {"id": "P6-01", "found": 3, "total": 10}


@pytest.mark.oracle("standard")
def test_the_packaged_server_settings_keep_their_protections():
    """ASVS 5.0.0 3.5.1 (cross-site requests), 3.4.2 (CORS), 13.4.2 (no debug feature), 14.2.3 (no tracker)."""
    config = tomllib.loads((SOURCE / "app" / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    server = config["server"]
    assert server["enableXsrfProtection"] is True and server["enableCORS"] is True
    assert server["address"] == "localhost"  # a local run listens to this computer only
    assert config["browser"] == {"gatherUsageStats": False}
    assert config["client"] == {"toolbarMode": "viewer", "disableDataExport": True}


@pytest.mark.oracle("standard")
def test_a_session_whose_tab_is_gone_can_be_taken_up_again_for_15_seconds():
    """ASVS 5.0.0 14.2.2 and the maintainer's decision of 2026-11-24 (15 s, Streamlit's default is 120). Read through
    Streamlit's own option, from the folder the app is run in, so that a renamed option fails."""
    asked = "from streamlit import config; print(config.get_option('server.disconnectedSessionTTL'))"
    environment = {key: value for key, value in os.environ.items() if not key.startswith("STREAMLIT_")}
    run = subprocess.run(
        [sys.executable, "-c", asked], cwd=SOURCE / "app", env=environment, capture_output=True, text=True, check=True
    )
    assert run.stdout.strip() == "15"


@pytest.mark.oracle("property")
def test_every_text_field_of_the_app_is_bounded():
    """A field without ``max_chars`` takes any length. The folder field is hidden on the remote stack."""
    unbounded = []
    for path in (SOURCE / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            is_field = isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("text_input", "text_area")
            if is_field and "max_chars" not in {keyword.arg for keyword in node.keywords}:
                unbounded.append(path.name)
    assert unbounded == ["files_window.py"]


@pytest.mark.oracle("property")
def test_a_word_of_the_ask_field_heads_its_list_as_written(monkeypatch):
    """A list's label reads Markdown: a word of the sentence is not to draw a link or an image there."""
    labels = []
    column = SimpleNamespace(selectbox=lambda label, *_, **__: labels.append(label))
    monkeypatch.setattr(ask_field.query, "counts", lambda *_: {None: 0})
    monkeypatch.setattr(ask_field.st, "session_state", {})
    for is_guess in (False, True):
        slot = SimpleNamespace(at=0, word=LINK, readings=(), is_guess=is_guess)
        ask_field._show_slot(column, None, slot, {0: None}, None, "gantt")
    assert len(labels) == 2 and not [label for label in labels if LINK in label]


# A link and an image without a scheme: ``ui.without_addresses`` takes out http(s) and www addresses only.
TRAP = "![i](//example.invalid/p.png) [a](//example.invalid/x)"


def _hostile_series(folder: Path, preds=()) -> None:
    """Two updates of the same two tasks whose WBS, Task IDs, calendar and file names hold a link and an image."""
    rows = [todo(f"A {TRAP}", wbs_id="W"), todo(f"B {TRAP}", wbs_id="W")]
    wbs = [
        {"wbs_id": "R", "proj_id": "1", "proj_node_flag": "Y", "wbs_short_name": "R", "wbs_name": f"Root {TRAP}"},
        {
            "wbs_id": "W",
            "proj_id": "1",
            "parent_wbs_id": "R",
            "wbs_short_name": f"W {TRAP}",
            "wbs_name": f"Zone {TRAP}",
        },
    ]
    calendars = [{"clndr_id": "H", "clndr_name": TRAP, "day_hr_cnt": "8"}]
    for number, date in enumerate(("2026-03-02 08:00", "2026-03-09 08:00")):
        text = xer_text(rows, preds, data_date=date, wbs=wbs, calendars=calendars)
        (folder / f"[w](x) {number}.xer").write_text(text, encoding="utf-8")


def _page_texts(at: AppTest) -> list[str]:
    """``_markdown_texts`` and the value and help of each figure, which Streamlit reads as Markdown too."""
    return _markdown_texts(at) + [text for metric in at.metric for text in (metric.value, metric.proto.help)]


def _drawn_as_links(at: AppTest) -> list[str]:
    return [text for text in _page_texts(at) if "](" in text and ("example.invalid" in text or "[w]" in text)]


def _hostile_app(folder: Path, monkeypatch) -> AppTest:
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return read_folder(AppTest.from_file(APP, default_timeout=300).run())


@pytest.mark.oracle("standard")
def test_a_file_s_wbs_and_names_are_shown_as_written_on_the_gantt_and_changelog(tmp_path, monkeypatch):
    """OWASP ASVS 1.3.5: the Focus figure and its help, and the sentences of the empty tables (two updates with no
    change between them, a filter of the Gantt that keeps nothing)."""
    _hostile_series(tmp_path)
    at = _hostile_app(tmp_path, monkeypatch).switch_page("views/gantt.py").run()
    next(box for box in at.selectbox if box.label == "WBS").set_value("W").run()
    assert any("Zone" in metric.proto.help for metric in at.metric)  # the branch is focused
    assert not _drawn_as_links(at)
    next(box for box in at.text_input if box.label == "Search").set_value("no such task").run()
    assert any("No task of" in text for text in _page_texts(at))
    assert not _drawn_as_links(at)
    at.switch_page("views/changelog.py").run()
    assert sum("No change" in text for text in _page_texts(at)) >= 2
    assert not _drawn_as_links(at)


@pytest.mark.oracle("standard")
def test_a_loop_s_task_ids_are_shown_as_written_on_delay_analysis(tmp_path, monkeypatch):
    first, second = f"A {TRAP}", f"B {TRAP}"
    _hostile_series(tmp_path, preds=[(first, second, "FS", 0), (second, first, "FS", 0)])
    at = _hostile_app(tmp_path, monkeypatch).switch_page("views/forensics.py").run()
    assert any("cannot be compared" in box.value for box in at.error)
    assert not _drawn_as_links(at)


@pytest.mark.oracle("standard")
def test_a_refused_reading_by_task_code_is_shown_as_written(tmp_path, monkeypatch):
    """No small schedule is refused by the reading by task code and read by the plain one (the same engine on the
    same files): the refusal is raised in its place."""

    def refused(*_):
        raise ScheduleError(f"loop through {TRAP}")

    monkeypatch.setattr(importlib.import_module("xerscope.analysis.updates.delay_by_code"), "delay_by_code", refused)
    rows = [todo("A1")]
    for number, date in enumerate(("2026-03-02 08:00", "2026-03-09 08:00")):
        text = xer_text(rows, data_date=date, codes=[("A1", "Trade", "X")])
        (tmp_path / f"[w](x) {number}.xer").write_text(text, encoding="utf-8")
    at = _hostile_app(tmp_path, monkeypatch).switch_page("views/forensics.py").run()
    at.selectbox(key="forensics_code_type").select("Trade").run()
    assert any("by task code" in text for text in _page_texts(at))
    assert not _drawn_as_links(at)


# the columns of an export whose text a page may show
FILE_TEXT_COLUMNS = {
    "TASK": ("task_code", "task_name"),
    "PROJWBS": ("wbs_short_name", "wbs_name"),
    "CALENDAR": ("clndr_name",),
    "RSRC": ("rsrc_short_name", "rsrc_name"),
    "ACTVTYPE": ("actv_code_type",),
    "ACTVCODE": ("short_name", "actv_code_name"),
}
# The pages on which the demo series, as opened, puts text of a file into Markdown beyond the lines every
# page carries. On the others the test reads only those lines.
PAGES_SHOWING_FILE_TEXT = {"earned_value", "gantt", "health", "milestones", "ppc"}


def _trapped(export: str) -> str:
    """The XER text ``export`` with ``TRAP`` after every value of ``FILE_TEXT_COLUMNS``."""
    lines, columns, header = [], (), []
    for line in export.split("\r\n"):
        kind, *cells = line.split("\t")
        if kind == "%T":
            columns = FILE_TEXT_COLUMNS.get(cells[0], ())
        elif kind == "%F":
            header = cells
        elif kind == "%R":
            cells = [f"{v} {TRAP}" if v and name in columns else v for name, v in zip(header, cells, strict=False)]
        lines.append("\t".join([kind, *cells]))
    return "\r\n".join(lines)


@pytest.mark.oracle("standard")
def test_no_page_draws_a_link_from_the_text_of_a_file(tmp_path, monkeypatch):
    """OWASP ASVS 1.3.5, on every page of views/: the demo series, its names, codes and file names holding a
    link and an image. My sessions is left out: it shows nothing of a file."""
    for number, path in enumerate(generate(tmp_path / "demo")):
        export = _trapped(path.read_bytes().decode("cp1252"))
        (tmp_path / f"[w](x) {number}.xer").write_bytes(export.encode("cp1252"))
    at = _hostile_app(tmp_path, monkeypatch)
    of_file = {}
    for view in sorted((SOURCE / "app" / "views").glob("*.py")):
        if view.stem == "sessions":
            continue
        at.switch_page(f"views/{view.name}").run()
        assert not at.exception, view.stem
        texts = _page_texts(at) + [button.label for button in at.button]
        texts += [option for radio in at.radio for option in radio.options]
        assert not [text for text in texts if "](" in text and ("example.invalid" in text or "[w]" in text)], view.stem
        of_file[view.stem] = {text for text in texts if "example" in text or "[w]" in text.replace("\\", "")}
    on_every_page = set.intersection(*of_file.values())
    assert {page for page, texts in of_file.items() if texts - on_every_page} == PAGES_SHOWING_FILE_TEXT
