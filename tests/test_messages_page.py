"""The Messages page, the Overview line that leads to it and the sidebar count, on a series of eight files
that each say the same two things (tests/test_reading_messages.py builds it and counts its rows)."""

from pathlib import Path

import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_reading_messages import FILES, weekly_series

import xerscope

pytestmark = pytest.mark.oracle("characterization")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
CALENDAR = "calendar 31: 3 holidays or exceptions inherited from base calendar 30"
CODE = "TASK.task_type 'TT_TASK' read as TT_Task: P6 writes 'TT_Task'"


@pytest.fixture
def app(tmp_path, monkeypatch):
    weekly_series(tmp_path)
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    at = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    assert not at.exception, [error.value for error in at.exception]
    return at


def link_labels(block) -> list[str]:
    return [link.proto.label for link in block.get("page_link")]


def test_the_sidebar_counts_the_messages(app):
    # after the menu of a narrow screen (one link per page), the sidebar's own link to the messages
    assert link_labels(app.sidebar)[-1] == "Messages · 2"
    assert link_labels(app.sidebar).count("Messages · 2") == 1


def test_the_overview_leads_to_the_messages_instead_of_showing_them(app):
    assert link_labels(app.main) == ["2 messages while reading the files, 0 to check → Messages"]
    said = [box.value for box in app.main.warning]
    assert not [text for text in said if "inherited" in text or "TT_TASK" in text]


def test_the_messages_page_lists_one_row_per_message_with_its_files(app):
    app.switch_page("views/messages.py").run()
    assert not app.exception, [error.value for error in app.exception]
    names = ", ".join(f"week{week}.xer" for week in range(1, FILES + 1))
    messages = app.main.dataframe[0].value
    assert messages[["category", "message", "file_count", "file_names"]].to_dict("records") == [
        {"category": "calendars", "message": CALENDAR, "file_count": 8, "file_names": names},
        {"category": "codes", "message": CODE, "file_count": 8, "file_names": names},
    ]
    assert (
        messages["rows"].isna().tolist() == [True, False] and messages["rows"].iloc[1] == 36
    )  # no row count: a calendar
    detail = app.main.dataframe[1].value
    assert len(detail) == 2 * FILES
    assert detail[detail["message"] == CODE]["rows"].tolist() == list(range(1, FILES + 1))  # 1 + ... + 8 = 36


def test_the_messages_page_filters_by_category(app):
    app.switch_page("views/messages.py").run()
    app.multiselect(key="messages_categories").set_value(["codes"]).run()
    assert not app.exception, [error.value for error in app.exception]
    assert app.main.dataframe[0].value["message"].tolist() == [CODE]
    assert set(app.main.dataframe[1].value["message"]) == {CODE}
