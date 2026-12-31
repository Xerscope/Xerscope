"""The Site items page: a Dalux export uploaded against the latest update (app/views/site_items.py)."""

from pathlib import Path

import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_site_alerts import COLUMNS, DATA_DATE, ON_PATH
from xerkit import done, todo, xer_text
from xlsxkit import xlsx_bytes

import xerscope

pytestmark = pytest.mark.oracle("property")

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER = ["Pièces", "Sujet", "Statut", "Créé le"]
EXPORT = xlsx_bytes(
    [
        HEADER,
        ["R1", "Leak", "Ouvert", "10/02/2026"],  # A1200, finished on 13/02 in the latest update only
        ["R2", "Crack", "Ouvert", "12/02/2026"],  # A1400, on the longest path: 18 days
        ["R3", "Paint", "Ouvert", "12/02/2026"],  # A1500 finished, A1510 not
        ["R9", "Door", "Ouvert", "12/02/2026"],  # no such room
    ]
)
CODES = [("A1200", "Room", "R1"), ("A1400", "Room", "R2"), ("A1500", "Room", "R3"), ("A1510", "Room", "R3")]


@pytest.fixture
def page(tmp_path, monkeypatch):
    """The page on two updates; in the earlier one A1200 is not finished."""
    rest = [todo("A1400", **ON_PATH), done("A1500"), todo("A1510")]
    for name, data_date, first in (("b", "2026-02-02 08:00", todo("A1200")), ("a", DATA_DATE, done("A1200"))):
        (tmp_path / f"{name}.xer").write_text(xer_text([first, *rest], codes=CODES, data_date=data_date))
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=60).run())
    return checked(app.switch_page("views/site_items.py").run())


def checked(app):
    assert not app.exception, [error.value for error in app.exception]
    return app


def upload(app, export=EXPORT, columns=COLUMNS):
    app.file_uploader(key="site_columns_upload").set_value(("mine.toml", columns.encode(), "application/toml"))
    return checked(app.file_uploader(key="site_export_upload").set_value(("2026-03-02.xlsx", export, XLSX)).run())


def counts(app):
    return {metric.label: metric.value for metric in app.main.metric}


def test_the_alerts_are_those_of_the_latest_update(page):
    app = upload(page)
    shown = counts(app)
    assert (shown["Open item, finished task"], shown["Old item on the longest path"]) == ("1", "1")
    assert (shown["To confirm"], shown["Not linked"], shown["Not judged"]) == ("1", "1", "2")
    alerts, not_judged, unlinked = (table.value for table in app.main.dataframe)
    assert alerts[["alert", "task_code", "subject"]].to_numpy().tolist() == [
        ["DX-01", "A1200", "Leak"],
        ["DX-02", "A1400", "Crack"],
    ]
    assert not_judged["task_code"].tolist() == ["A1500", "A1510"]
    assert unlinked["room"].tolist() == ["R9"]
    assert not app.main.warning


def test_the_days_typed_move_the_limit(page):
    app = upload(page)
    checked(app.main.number_input[0].set_value(18).run())
    assert counts(app)["Old item on the longest path"] == "0"


def test_the_files_and_the_days_are_kept_while_another_page_is_visited(page):
    app = upload(page)
    app.main.number_input[0].set_value(18).run()
    app.switch_page("views/overview.py").run()
    checked(app.switch_page("views/site_items.py").run())
    assert counts(app)["Open item, finished task"] == "1" and app.main.number_input[0].value == 18
    checked(app.button(key="site_export_forget").click().run())
    assert not app.main.metric and app.main.info


def test_an_unusable_file_is_said_without_a_traceback(page):
    app = upload(page, export=b"not a workbook")
    assert "2026" in app.main.error[0].value and not app.main.metric


def test_a_column_file_without_a_room_code_lists_the_codes_of_the_update(page):
    app = upload(page, columns=COLUMNS.replace('room_code = "Room"', ""))
    assert "room" in app.main.error[0].value
    assert any("Room" in caption.value for caption in app.main.caption)


def test_each_number_of_days_typed_is_the_limit(page):
    """A1400's item was created 18 days before the status date; DX-02 asks for more than the limit."""
    app = upload(page)
    for days, alerts in ((18, "0"), (20, "0"), (17, "1")):  # 18 > 18 and 18 > 20 are false, 18 > 17 holds
        checked(app.main.number_input[0].set_value(days).run())
        assert (app.main.number_input[0].value, counts(app)["Old item on the longest path"]) == (days, alerts)
    app.switch_page("views/overview.py").run()
    checked(app.switch_page("views/site_items.py").run())
    assert (app.main.number_input[0].value, counts(app)["Old item on the longest path"]) == (17, "1")


def test_an_alert_found_by_the_room_alone_is_said_to_be(page):
    lots = [HEADER + ["Flux de travail"], ["R1", "Leak", "Ouvert", "10/02/2026", "Peinture"]]
    # no [p6] lot_code: the lots of the export are not read
    columns = COLUMNS.replace("[status]", 'lot = "Flux de travail"\n[status]')
    app = upload(page, export=xlsx_bytes(lots), columns=columns)
    assert any("room alone" in warning.value for warning in app.main.warning)
    assert app.main.dataframe[0].value["reason"].tolist() == ["by the room alone"]


def kept_entries(app):
    """The names of the analyses whose results the session keeps."""
    return [key[3] for key in app.session_state["_memo"]]


def test_forget_drops_what_was_read_from_the_export(page):
    app = upload(page)
    app.main.number_input[0].set_value(18).run()
    assert kept_entries(app).count("site_items") == 2
    app.switch_page("views/overview.py").run()
    checked(app.switch_page("views/site_items.py").run())
    checked(app.button(key="site_csv_build").click().run())
    checked(app.button(key="site_export_forget").click().run())
    assert "site_items" not in kept_entries(app) and "site_items_built" not in app.session_state


@pytest.mark.parametrize("new", [None, ("2026-03-02.xlsx", xlsx_bytes([HEADER]), XLSX)], ids=["removed", "replaced"])
def test_a_removed_or_replaced_export_is_dropped(new, page):
    app = upload(page)
    first = [key for key in app.session_state["_memo"] if key[3] == "site_items"]
    checked(app.file_uploader(key="site_export_upload").set_value(new).run())
    assert not set(first) & set(app.session_state["_memo"])


def test_the_csv_of_every_item_is_built_on_request(page, monkeypatch):
    """by_activity on every row runs for the build alone: a plain rerun makes the tables shown only."""
    from xerscope.analysis.site import site_alerts

    sizes, by_activity = [], site_alerts.by_activity

    def counted(rows, snapshot):
        sizes.append(len(rows))
        return by_activity(rows, snapshot)

    monkeypatch.setattr(site_alerts, "by_activity", counted)
    app = upload(page)
    assert max(sizes) == 2 and not app.get("download_button")[1:]  # the column file to edit is the only one
    checked(app.button(key="site_csv_build").click().run())
    assert 4 in sizes
    labels = [button.proto.label for button in app.get("download_button")]
    assert "Download every item (CSV) · anonymized" in labels
    checked(app.sidebar.toggle(key="anon_exports").set_value(False).run())
    assert "Download every item (CSV) · anonymized" not in [b.proto.label for b in app.get("download_button")]
