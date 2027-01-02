"""Characterization (golden) test: freeze what every page shows on the demo series.

For each page, in the order of the menu, the elements of the page are listed top to bottom, one
line each: texts in full, a metric with its value and delta, a widget with its label (and its
value when it is a choice), a table with its row count and columns, a chart with its trace
types. The lists are compared with tests/golden/pages.json. Colours and layout are not seen.

One app visits the pages in order, as a user would: what a page shows can depend on the pages
opened before it (the Overview scores are computed once Schedule health has been opened).

After an intended change of a page, regenerate and commit the file with the change:

    XERSCOPE_UPDATE_GOLDEN=1 uv run pytest tests/test_page_golden.py

That run rewrites the file and fails; the next run, without the variable, must pass.
"""

import difflib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import open_files, read_folder
from streamlit.testing.v1 import AppTest

import xerscope
from xerscope.app.base.columns import COLUMNS
from xerscope.app.base.ui import MISSING, TYPED_KINDS

pytestmark = pytest.mark.oracle("characterization")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
GOLDEN = Path(__file__).parent / "golden" / "pages.json"
PAGES = ["overview", "gantt", "tasks", "health", "audit", "changelog", "forensics", "earned_value",
         "milestones", "ppc", "pace", "site_items", "report", "export", "messages", "debug"]  # fmt: skip
TEXTS = {"title", "header", "subheader", "caption", "markdown", "info", "warning", "error", "success", "code"}
CHOICES = {"selectbox", "multiselect", "toggle", "checkbox", "text_input", "button_group"}
VIEWS = Path(APP).parent / "views"
LAYOUT = {"column", "flex_container", "empty"}  # hold or reserve a place, show nothing themselves


def page_file(page: str) -> str:
    """The path ``switch_page`` takes for a page named by its file name, whichever folder of ``views/`` holds it."""
    (path,) = VIEWS.rglob(f"{page}.py")
    return str(path.relative_to(VIEWS.parent))


def is_reading(element) -> bool:
    """The "How to read" popover of a chart or a table: listed by its label, its text is not (the texts are
    analysis/readings.py READINGS, held by tests/test_readings.py)."""
    return element.type == "popover" and element.proto.popover.label == "How to read"


def _line(element) -> str:
    kind = element.type
    if is_reading(element):
        return "popover: How to read"
    if kind in TEXTS:
        return f"{kind}: {element.value}"
    if kind == "metric":
        return f"metric: {element.label} = {element.value}" + (f" ({element.delta})" if element.delta else "")
    if kind == "dataframe":
        return f"dataframe: {len(element.value)} rows | " + ", ".join(map(str, element.value.columns))
    if kind == "plotly_chart":
        traces = json.loads(element.proto.spec)["data"]
        return "plotly_chart: " + ", ".join(sorted(trace.get("type", "scatter") for trace in traces))
    if not hasattr(element, "label"):
        return kind
    return f"{kind}: {element.label}" + (f" = {element.value}" if kind in CHOICES else "")


def shown(block) -> list[str]:
    """One line per element of ``block``, in the order of the page; layout containers are walked, not listed."""
    lines = []
    for element in getattr(block, "children", {}).values():
        if element.type not in LAYOUT:
            lines.append(_line(element))
        if not is_reading(element):
            lines += shown(element)
    return lines


def typed_columns_as_text(element) -> list[str]:
    """The columns of a table that ``ui.COLUMNS`` declares as numbers or dates and that hold text."""
    table = element.value
    return [
        column
        for column in table.columns
        if COLUMNS.get(column, ("", "", ""))[1] in TYPED_KINDS
        and any(isinstance(value, str) for value in table[column])
    ]


@pytest.fixture(scope="module")
def visited(sample_dir):
    """What each page lists, per place the numbers and dates its tables hold as text, and the table of the
    Files window."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XERSCOPE_DATA", str(sample_dir))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        patch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
        app = read_folder(AppTest.from_file(APP, default_timeout=180).run())
        observed = {"sidebar": shown(app.sidebar)}
        as_text = {}
        for page in PAGES:
            app.switch_page(page_file(page)).run()
            assert not app.exception, (page, [e.value for e in app.exception])
            observed[page] = shown(app.main)
            as_text[page] = {column for table in app.dataframe for column in typed_columns_as_text(table)}
        open_files(app)
        in_window = next(table for table in app.dataframe if "selected_by" in table.value.columns)
        as_text["Files window"] = set(typed_columns_as_text(in_window))
        yield observed, as_text, in_window


@pytest.fixture(scope="module")
def pages(visited):
    return visited[0]


def test_the_listing_reads_every_kind_of_element_the_pages_use(pages):
    """A page that shows nothing, or an element read as its bare kind, would freeze nothing: every page
    has a title, under the tabs of its section, and only two kinds have no text of their own."""
    for page in PAGES:
        first = next(line for line in pages[page] if not line.startswith("page_link: "))
        assert first.startswith("title: "), page
    bare = {line for lines in pages.values() for line in lines if ": " not in line}
    assert bare == {"popover", "bidi_component"}  # the help window of a block; the Gantt component


@pytest.mark.oracle("property")
@pytest.mark.parametrize("place", [*PAGES, "Files window"])
def test_a_number_or_a_date_reaches_a_table_as_such(visited, place):
    """A click on a heading sorts text letter by letter: -10 before -2, "02 Nov 2026" before "05 Oct 2026"."""
    assert visited[1][place] == set()


@pytest.mark.oracle("property")
def test_the_files_window_writes_the_status_date_with_its_month_in_letters_and_a_dash_when_missing(visited):
    """02 Nov 2026 reads the same everywhere, 11/02/2026 does not. The date is typed: without a placeholder
    st.dataframe writes "None"."""
    table = visited[2].proto
    assert json.loads(table.columns)["data_date"]["type_config"]["format"] == "DD MMM YYYY"
    assert table.placeholder == MISSING


def test_a_number_written_as_text_is_seen():
    """What the test above looks for, planted: one value written as text among the numbers is enough."""
    table = pd.DataFrame({"total_float_d": [-1.0, "–"], "finish": ["02 Nov 2026", None], "spi": [0.9, None]})
    assert typed_columns_as_text(SimpleNamespace(value=table)) == ["total_float_d", "finish"]


@pytest.mark.parametrize("page", ["sidebar", *PAGES])
def test_page_shows_what_the_golden_file_holds(pages, page):
    if os.environ.get("XERSCOPE_UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(pages, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        pytest.fail(f"{GOLDEN.name} rewritten; rerun without XERSCOPE_UPDATE_GOLDEN", pytrace=False)
    expected = json.loads(GOLDEN.read_text(encoding="utf-8")).get(page, [])
    diff = list(difflib.unified_diff(expected, pages[page], "golden", "now", lineterm="", n=1))
    assert not diff, f"{page}: the page differs from {GOLDEN.name}\n" + "\n".join(diff[:60])
