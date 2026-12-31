"""The choices of a page are kept while other pages are read, and forgotten when the files change."""

import ast
import shutil
from pathlib import Path

import pytest
from conftest import files_done, read_folder
from streamlit.testing.v1 import AppTest
from test_app import APP, _ok

import xerscope

pytestmark = pytest.mark.oracle("property")

APP_FOLDER = Path(xerscope.__file__).parent / "app"
CHOICES = {"selectbox", "multiselect", "toggle", "checkbox", "radio", "segmented_control", "pills", "text_input"}
CHOICES |= {"number_input", "date_input", "slider", "select_slider", "text_area"}
# the modules that draw on a page. Not here: the sidebar and the windows, never left
PAGE_PARTS = [
    "base/code_picker.py",
    "base/ui.py",
    "page/ask_field.py",
    "page/sets.py",
    "page/state.py",
    "page/task_panel.py",
]
# What the page saves by hand (the texts and sections of a report, the milestones followed, the age limit of
# Site items), and the two fields of Debug that map the file uploaded there, which goes with its page
KEPT_BY_HAND = {
    "report.py": {
        "field_key(index, 'shown')",
        "field_key(index, 'title')",
        "field_key(index, 'text')",
        "reason_key(change)",
        "head_key('title')",
        "head_key('text')",
        "PERIOD",
    },
    "milestones.py": {"'mta_pick'"},
    "site_items.py": {"'site_max_open_days_input'"},
    "debug.py": {"f'debug_p6_{field}'", "'debug_p6_tolerance'", "'debug_p6_total'"},
}


def is_kept(call: ast.Call, file: str) -> bool:
    """Whether the widget ``call`` takes its key from ``ui.kept``, or is listed as saved by hand."""
    spread = [ast.unparse(keyword.value) for keyword in call.keywords if keyword.arg is None]
    key = next((ast.unparse(keyword.value) for keyword in call.keywords if keyword.arg == "key"), "")
    return any("kept(" in value for value in spread) or key in KEPT_BY_HAND.get(file, set())


def test_every_choice_of_a_page_is_kept_one_way():
    """Streamlit drops a widget's value when its page is left unless it has persist_state (Widget behavior)."""
    files = [APP_FOLDER / name for name in PAGE_PARTS] + sorted((APP_FOLDER / "views").glob("*.py"))
    missing = [
        f"{path.name}:{node.lineno} {ast.unparse(node.func)}"
        for path in files
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CHOICES
        if "column_config" not in ast.unparse(node.func) and not is_kept(node, path.name)
    ]
    assert missing == []


def read(app: AppTest, page: str) -> AppTest:
    app.switch_page(f"views/{page}.py").run()
    _ok(app)
    return app


def set_the_choices(app: AppTest) -> dict:
    """Set one choice or more on several pages, none at its default; return them by session key."""
    read(app, "ppc")
    weeks = app.selectbox(key="ppc_week").options
    app.selectbox(key="ppc_week").set_value(weeks[1])
    app.number_input(key="ppc_target").set_value(60)
    app.checkbox(key="ppc_overdue").uncheck().run()
    read(app, "changelog")
    updates = app.selectbox(key="cl_new").options
    app.selectbox(key="cl_new").set_value(updates[2]).run()
    read(app, "gantt")
    app.selectbox(key="gantt_cmp").set_value("None")
    app.text_input(key="gantt_search").set_value("slab")
    app.toggle(key="gantt_hide_loe").set_value(False).run()
    read(app, "tasks")
    app.text_input(key="tasks_ask").set_value("critical").run()
    return {
        "ppc_week": weeks[1],
        "ppc_target": 60,
        "ppc_overdue": False,
        "cl_new": updates[2],
        "gantt_cmp": "None",
        "gantt_search": "slab",
        "gantt_hide_loe": False,
        "tasks_ask": "critical",
    }


def shown_choices(app: AppTest, keys) -> dict:
    """The value each page shows for the widgets of ``keys``."""
    shown = {}
    for page in ("ppc", "changelog", "gantt", "tasks"):
        read(app, page)
        for kind in (app.selectbox, app.number_input, app.checkbox, app.text_input, app.toggle):
            shown |= {widget.key: widget.value for widget in kind if widget.key in keys}
    return shown


def take_a_file_out(app: AppTest, folder: Path) -> None:
    """Another set of files: the first update is gone, and the Baseline window asks for Done again."""
    sorted(folder.glob("*.xer"))[0].unlink()
    read(app, "overview")
    files_done(app)


@pytest.fixture
def folder(sample_dir, tmp_path, monkeypatch) -> Path:
    """A copy of the demo series, so a file can be taken out of it."""
    copy = shutil.copytree(sample_dir, tmp_path / "series")
    monkeypatch.setenv("XERSCOPE_DATA", str(copy))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    return copy


def test_the_choices_of_a_page_are_kept_until_the_files_change(folder):
    app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    chosen = set_the_choices(app)
    read(app, "overview")
    assert shown_choices(app, chosen) == chosen

    take_a_file_out(app, folder)
    shown = shown_choices(app, chosen)

    latest = app.session_state["store"].labels[-1]
    assert shown["ppc_week"] == latest and shown["cl_new"] == latest
    assert (shown["ppc_target"], shown["ppc_overdue"], shown["gantt_hide_loe"]) == (80, True, True)
    assert shown["gantt_cmp"] == "Previous update" and shown["gantt_search"] == shown["tasks_ask"] == ""


def test_the_update_picked_goes_back_to_the_latest_when_the_files_change(folder):
    app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
    read(app, "health")
    earlier = app.selectbox(key="health_snap").options[1]
    app.selectbox(key="health_snap").set_value(earlier).run()
    assert read(app, "tasks").selectbox(key="tasks_snap").value == earlier

    take_a_file_out(app, folder)

    assert read(app, "tasks").selectbox(key="tasks_snap").value == app.session_state["store"].labels[-1]
