"""One task code filter for the session: picked on the Gantt, PPC & progress or Earned value, it is in force on the
three, each says it in view, and one button removes it. The Debug page keeps its own.

Written from the specification of the change, a design decision of 2 January 2027. The pages are reached as the menu
does (``switch_page``, then a run), and the widgets are found by their labels: no test reads where the filter is held.

AppTest runs the real session state of Streamlit, which forgets the widgets of a page left. It does not prove what the
browser sends back: that a list drawn again shows the picks, that a text typed then Enter stays a typed text, that the
sentence is on the screen without scrolling, or a click on a row (the selection is given in its place). These are
checked in Chromium.

Five tasks of 40 h, planned from Tuesday 3 to Friday 6 March 2026 in the baseline (the first update). A, B and D are
done as planned in the second, 9 March; C and E have not started. Each commits a start and a finish:

                    tasks       PPC      SPI (earned / planned)
    whole project   A B C D E   6 / 10   120 / 200 = 0.60
    Trade CIV       A B C       4 / 6     80 / 120 = 0.67
    Trade ELEC      D           2 / 2     40 /  40 = 1.00
    no trade        E           0 / 2      0 /  40 = 0.00
    CIV, no trade   A B C E     4 / 8     80 / 160 = 0.50
    Area North      A E         2 / 4     40 /  80 = 0.50
"""

from itertools import permutations
from types import SimpleNamespace

import pytest
from conftest import file_boxes, files_done, folder_input, open_files
from test_app import _ask, _gantt_data, _ok, _run
from test_earned_schedule import planned, progressed
from test_no_value_pages import BOX, choose_code, pick, tick, values_box
from test_no_value_pages import box as box_of_the_tasks_without_value
from test_ppc_page_code_filter import DD0, DD1, DD2, counts_line, plan
from test_user_fields_pages import LOT, show_week
from xerkit import todo, xer_text

from xerscope.app.base import ui

pytestmark = pytest.mark.oracle("property")

PAGES = ("gantt", "ppc", "earned_value")
EACH_PAGE = pytest.mark.parametrize("page", PAGES)
CIV, NORTH = "CIV · Trade CIV", "North · Area North"  # as the list names them
WHOLE = {"gantt": {"A", "B", "C", "D", "E"}, "ppc": "6 / 10", "earned_value": "0.60"}
OF_CIV = {"gantt": {"A", "B", "C"}, "ppc": "4 / 6", "earned_value": "0.67"}
WITHOUT_TRADE = {"gantt": {"E"}, "ppc": "0 / 2", "earned_value": "0.00"}
OF_CIV_OR_NONE = {"gantt": {"A", "B", "C", "E"}, "ppc": "4 / 8", "earned_value": "0.50"}
OF_NORTH = {"gantt": {"A", "E"}, "ppc": "2 / 4", "earned_value": "0.50"}
CODES = [("A", "Trade", "CIV"), ("B", "Trade", "CIV"), ("C", "Trade", "CIV"), ("D", "Trade", "ELEC"),
         ("A", "Area", "North"), ("E", "Area", "North")]  # fmt: skip
CLEAR = "Clear the filter"
TEXTS = {"caption", "markdown", "info", "warning", "success"}
FIGURES = {"metric", "plotly_chart", "bidi_component", "dataframe", "arrow_data_frame"}
OPENED_BY_A_CLICK = {"expander", "expandable", "popover"}


def five_tasks(finished: str, name_of_e: str = "E") -> list[dict]:
    """The tasks A to E; those of ``finished`` are complete, on their planned dates."""
    tasks = [planned(code, "2026-03-03 08:00", "2026-03-06 17:00") for code in "ABCDE"]
    tasks[-1]["task_name"] = name_of_e
    return [progressed(task, 100) if task["task_code"] in finished else task for task in tasks]


def write(folder, name: str, tasks: list[dict], data_date: str, **file_parts) -> None:
    (folder / f"{name}.xer").write_text(xer_text(tasks, data_date=data_date, **file_parts), encoding="utf-8")


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The app on the schedule of the module."""
    write(tmp_path, "a", five_tasks(""), DD0, codes=CODES)
    write(tmp_path, "b", five_tasks("ABD", "Rebar"), DD1, codes=CODES)
    return _run(tmp_path, monkeypatch)


# --- what a page shows ---------------------------------------------------------------------------------------


def go(at, page: str):
    at.switch_page(f"views/{page}.py").run()
    _ok(at)
    return at


def figure(at, page: str):
    """What tells the tasks ``page`` counts: those drawn, the commitments kept, or the SPI."""
    if page == "gantt":
        return {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"}
    if page == "ppc":
        return counts_line(at).split("PPC W/W−1 = ")[1].split(" = ")[0]
    return next(metric.value for metric in at.metric if metric.label == "SPI (labor units)")


def leaves(block, is_in_view: bool = True):
    """Each element under ``block`` top to bottom, and whether it is seen without opening anything."""
    for child in block.children.values():
        if hasattr(child, "children"):
            yield from leaves(child, is_in_view and child.type not in OPENED_BY_A_CLICK)
        else:
            yield child, is_in_view


def plain(element) -> str:
    return str(element.value).replace("\\", "").replace("*", "")


def is_filter_sentence(element) -> bool:
    return element.type in TEXTS and "Filtered on" in plain(element)


def is_clear_button(element) -> bool:
    return element.type == "button" and element.label == CLEAR


def filter_sentence(at) -> str:
    """The sentence of the filter: once on the page, in view with its one button, above the first figure."""
    shown = list(leaves(at.main))
    first_figure = next((place for place, (element, _) in enumerate(shown) if element.type in FIGURES), len(shown))
    sentences = [place for place, (element, _) in enumerate(shown) if is_filter_sentence(element)]
    buttons = [place for place, (element, _) in enumerate(shown) if is_clear_button(element)]
    assert len(sentences) == 1, "the page does not say, once, that it is filtered"
    assert len(buttons) == 1, f"one button {CLEAR!r} is expected"
    for place in (*sentences, *buttons):
        assert shown[place][1], "inside a part the reader has to open"
        assert place < first_figure, "under the first figure"
    return plain(shown[sentences[0]][0])


def says_it_is_filtered(at) -> bool:
    return any(is_filter_sentence(element) or is_clear_button(element) for element, _ in leaves(at.main))


def assert_filtered(at, page: str, expected: dict, *words: str) -> None:
    """The figure of ``page`` is the one ``expected``, and its sentence holds ``words``."""
    assert figure(at, page) == expected[page]
    said = filter_sentence(at)
    assert [word for word in words if word.lower() not in said.lower()] == [], said


def assert_whole(at, page: str) -> None:
    assert figure(at, page) == WHOLE[page]
    assert not says_it_is_filtered(at)


def code_box(at):
    return next(box for box in at.selectbox if box.label.startswith("Task code"))


def clear(at) -> None:
    buttons = [button for button in at.button if button.label == CLEAR]
    assert len(buttons) == 1, f"one button {CLEAR!r} is expected"
    buttons[0].click().run()
    _ok(at)


def others(page: str) -> list[str]:
    return [other for other in PAGES if other != page]


# --- kept from page to page ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("first", "second"), permutations(PAGES, 2))
def test_a_value_picked_on_a_page_is_in_force_on_another_and_on_coming_back(site, first, second):
    """The figures, the sentence and the widgets, which show the code and the value picked."""
    go(site, first)
    choose_code(site, "Trade")
    pick(site, CIV)
    assert_filtered(site, first, OF_CIV, "Trade", "CIV")
    for page in (second, first):
        go(site, page)
        assert_filtered(site, page, OF_CIV, "Trade", "CIV")
        assert (code_box(site).value, values_box(site).value) == ("Trade", [CIV])


def test_the_filter_outlives_a_round_of_the_pages_and_the_pages_without_it(site):
    """Two rounds, by pages that draw no widget of the filter: what is not drawn is forgotten by Streamlit."""
    go(site, "ppc")
    choose_code(site, "Trade")
    pick(site, CIV)
    for page in ("gantt", "health", "earned_value", "ppc", "overview", "ppc", "earned_value", "gantt"):
        go(site, page)
        if page in PAGES:
            assert_filtered(site, page, OF_CIV, "Trade", "CIV")
            site.run()  # a run that changes nothing, as any other widget of the page causes
            _ok(site)
            assert_filtered(site, page, OF_CIV, "Trade", "CIV")


@EACH_PAGE
def test_a_text_typed_is_kept_on_the_other_pages(site, page):
    """ "iv" is part of CIV alone."""
    go(site, page)
    choose_code(site, "Trade")
    pick(site, "iv")
    for other in (*others(page), page):
        go(site, other)
        assert_filtered(site, other, OF_CIV, "Trade", "iv")
        assert values_box(site).value == ["iv"]


@EACH_PAGE
def test_the_box_alone_is_kept_on_the_other_pages(site, page):
    """E alone has no trade; a value picked on the last page is then added on the three."""
    go(site, page)
    choose_code(site, "Trade")
    tick(site)
    for other in (*others(page), page):
        go(site, other)
        assert_filtered(site, other, WITHOUT_TRADE, "Trade", "without a value")
        assert box_of_the_tasks_without_value(site).value
        assert values_box(site).value == []
    pick(site, CIV)
    for other in (*others(page), page):
        go(site, other)
        assert_filtered(site, other, OF_CIV_OR_NONE, "Trade", "CIV", "without a value")


def lot_page(tmp_path, monkeypatch):
    """A is of Lot 10 in the first two updates, when B has no lot; in the third, A is of Lot 1 and B of Lot 10. A and B
    are planned in each week, and done in none: in the last, read in the second update, A commits a start and a
    finish to Lot 10."""
    only_10, with_1 = [("A", "Lot", "Lot 10")], [("A", "Lot", "Lot 1"), ("B", "Lot", "Lot 10")]
    weeks = (("a", "03", "06", DD0, only_10), ("b", "10", "13", DD1, only_10), ("c", "17", "20", DD2, with_1))
    for name, start, end, data_date, lots in weeks:
        tasks = [todo(code, **plan(start, end)) for code in "AB"]
        write(tmp_path, name, tasks, data_date, user_fields=lots)
    return go(_run(tmp_path, monkeypatch), "gantt")


def starts_kept(at) -> str:
    return next(metric.value for metric in at.metric if metric.label == "Starts kept")


def test_a_value_picked_stays_that_value_on_the_page_where_it_is_not_in_the_list(tmp_path, monkeypatch):
    """Lot 1, picked on the third update, is not in the second: PPC reads none of its tasks there, not those of Lot 10,
    and neither does the Gantt on the first update."""
    at = lot_page(tmp_path, monkeypatch)
    show_week(at, "gantt_snap", -1)
    choose_code(at, LOT)
    pick(at, "Lot 1")
    go(at, "ppc")
    assert starts_kept(at) == "0 / 0"
    go(at, "gantt")
    show_week(at, "gantt_snap", 0)
    assert figure(at, "gantt") == set()
    go(at, "ppc")
    go(at, "gantt")
    assert figure(at, "gantt") == set()


def test_a_text_typed_stays_a_text_on_the_page_where_it_is_a_value(tmp_path, monkeypatch):
    """Typed on the first update, which has no Lot 1, the text keeps Lot 10: on PPC, where the last update holds the
    value Lot 1, A's start of Lot 10 is still counted; on the Gantt, A then B, both lots of the third update."""
    at = lot_page(tmp_path, monkeypatch)
    show_week(at, "gantt_snap", 0)
    choose_code(at, LOT)
    pick(at, "Lot 1")
    assert figure(at, "gantt") == {"A"}
    go(at, "ppc")
    last_week = next(week for week in at.selectbox(key="ppc_week").options if "2026-03-16" in week)
    at.selectbox(key="ppc_week").set_value(last_week).run()
    _ok(at)
    assert starts_kept(at) == "0 / 1"
    go(at, "gantt")
    show_week(at, "gantt_snap", -1)
    assert figure(at, "gantt") == {"A", "B"}


# --- removed, changed ----------------------------------------------------------------------------------------


@EACH_PAGE
def test_cleared_on_a_page_it_is_gone_on_the_three(site, page):
    """Picked on another page, with the box, and cleared with the button: no value, no tick, no sentence."""
    go(site, others(page)[0])
    choose_code(site, "Trade")
    pick(site, CIV)
    tick(site)
    go(site, page)
    clear(site)
    assert_whole(site, page)
    for shown in (*others(page), page):
        go(site, shown)
        assert_whole(site, shown)
        assert [box.value for box in site.multiselect if box.label == "Code values"] in ([], [[]])
        assert not [box for box in site.checkbox if box.label == BOX and box.value]


@EACH_PAGE
def test_emptied_by_hand_on_a_page_it_is_gone_on_the_three(site, page):
    go(site, others(page)[0])
    choose_code(site, "Trade")
    pick(site, CIV)
    go(site, page)
    pick(site)
    assert_whole(site, page)
    for other in (*others(page), page):
        go(site, other)
        assert_whole(site, other)


def test_a_filter_cleared_can_be_picked_again(site):
    go(site, "gantt")
    choose_code(site, "Trade")
    pick(site, CIV)
    clear(site)
    assert_whole(site, "gantt")
    choose_code(site, "Trade")
    pick(site, CIV)
    assert_filtered(site, "gantt", OF_CIV, "Trade", "CIV")


@EACH_PAGE
def test_another_code_on_a_page_is_the_code_of_the_three(site, page):
    """CIV is no area: the code changed, nothing is picked and no page is filtered; then North, A and E."""
    go(site, others(page)[0])
    choose_code(site, "Trade")
    pick(site, CIV)
    go(site, page)
    choose_code(site, "Area")
    for other in (*others(page), page):
        go(site, other)
        assert_whole(site, other)
        assert code_box(site).value == "Area"
    pick(site, NORTH)
    for other in (*others(page), page):
        go(site, other)
        assert_filtered(site, other, OF_NORTH, "Area", "North")
        assert "Trade" not in filter_sentence(site)


# --- said in view --------------------------------------------------------------------------------------------


@EACH_PAGE
def test_the_sentence_is_there_when_the_page_is_filtered_and_only_then(site, page):
    """A code alone filters nothing: no sentence. ``filter_sentence`` holds where it stands."""
    go(site, page)
    assert_whole(site, page)
    choose_code(site, "Trade")
    assert_whole(site, page)
    pick(site, CIV, "elec")
    said = filter_sentence(site)
    assert "Trade" in said and "CIV" in said and "elec" in said.lower()
    assert "without a value" not in said.lower()
    pick(site)
    assert_whole(site, page)


@EACH_PAGE
def test_a_value_and_a_code_holding_markdown_are_said_as_typed(tmp_path, monkeypatch, page):
    """Text of the file and text typed reach the page escaped: no emphasis, no link."""
    codes = [("A", "*Trade*", "[x](http://a.b)")]
    write(tmp_path, "a", five_tasks(""), DD0, codes=codes)
    write(tmp_path, "b", five_tasks("ABD"), DD1, codes=codes)
    at = go(_run(tmp_path, monkeypatch), page)
    choose_code(at, "*Trade*")
    pick(at, "[x](http://a.b)")
    filter_sentence(at)
    (said,) = [element.value for element, _ in leaves(at.main) if is_filter_sentence(element)]
    assert "\\*Trade\\*" in said and "\\[x\\]\\(" in said


def test_the_figures_of_the_gantt_say_they_are_of_the_whole_project_under_a_filter(site):
    """60.0 % is 120 h of 200, the five tasks, beside three rows drawn."""

    def figures():
        return next(part for part in site.expander if part.label.startswith("Figures"))

    go(site, "gantt")
    choose_code(site, "Trade")
    pick(site, CIV)
    shown = figures()
    complete = next(metric.value for metric in shown.metric if metric.label == "% complete")
    assert complete == "60.0 %"
    said = [plain(element) for element, is_in_view in leaves(shown) if is_in_view and element.type in TEXTS]
    assert any("whole project" in text.lower() for text in (shown.label, *said))


# --- another update, another series --------------------------------------------------------------------------


def assert_figure_and_sentence_agree(at, page: str) -> bool:
    """Either the whole project and no sentence, or Trade CIV and its sentence; returns which (True: filtered)."""
    is_filtered = figure(at, page) != WHOLE[page]
    if is_filtered:
        assert_filtered(at, page, OF_CIV, "Trade", "CIV")
    else:
        assert_whole(at, page)
    return is_filtered


def test_an_update_without_the_code_is_read_whole_then_the_pages_agree(tmp_path, monkeypatch):
    """The first update holds no code. Shown after a pick on the second, it is whole, says nothing and does not fail.

    Back on the second, whether the filter comes back is left to the guide: what is checked is that the three pages
    do the same, and that none is filtered in silence."""
    write(tmp_path, "a", five_tasks("ABD"), DD0)
    write(tmp_path, "b", five_tasks("ABD"), DD1, codes=CODES)
    at = go(_run(tmp_path, monkeypatch), "gantt")
    choose_code(at, "Trade")
    pick(at, CIV)
    show_week(at, "gantt_snap", 0)
    assert_whole(at, "gantt")
    waiting = "The task code Trade is not in this update"
    assert any(element.type in TEXTS and plain(element).startswith(waiting) for element, _ in leaves(at.main))
    for page in ("earned_value", "ppc", "gantt"):  # Earned value is on the update the Gantt shows
        go(at, page)
        if page != "ppc":  # its weeks start at the second update
            assert not says_it_is_filtered(at)
    show_week(at, "gantt_snap", -1)
    is_filtered = figure(at, "gantt") != WHOLE["gantt"]
    if is_filtered:
        assert_filtered(at, "gantt", OF_CIV, "Trade", "CIV")
    else:
        assert_whole(at, "gantt")
    for page in ("earned_value", "ppc", "gantt"):
        go(at, page)
        assert says_it_is_filtered(at) == is_filtered
        if is_filtered:
            assert "CIV" in filter_sentence(at)


def test_a_week_whose_update_lost_the_code_is_read_whole_on_the_three_pages(tmp_path, monkeypatch):
    """The code is in the first update alone, picked there: on the latest, PPC and Earned value read every task."""
    write(tmp_path, "a", five_tasks(""), DD0, codes=CODES)
    write(tmp_path, "b", five_tasks("ABD"), DD1)
    at = go(_run(tmp_path, monkeypatch), "gantt")
    show_week(at, "gantt_snap", 0)
    choose_code(at, "Trade")
    pick(at, CIV)
    assert_filtered(at, "gantt", OF_CIV, "Trade", "CIV")
    show_week(at, "gantt_snap", -1)
    for page in PAGES:
        go(at, page)
        assert_whole(at, page)


@pytest.mark.parametrize("has_the_code", [True, False], ids=["with the code", "without it"])
def test_another_series_is_never_filtered_in_silence(site, tmp_path, has_the_code):
    """The same five tasks in another folder, read in the Files window. Without the code: whole, and no sentence."""
    folder = tmp_path / "other"
    folder.mkdir()
    codes = {"codes": CODES} if has_the_code else {}
    write(folder, "c", five_tasks(""), DD0, **codes)
    write(folder, "d", five_tasks("ABD"), DD1, **codes)
    go(site, "ppc")
    choose_code(site, "Trade")
    pick(site, CIV)
    open_files(site)
    folder_input(site).input(str(folder)).run()
    for box in file_boxes(site):
        box.check()
    site.run()  # Done waits for the ticks, a browser sends each at once
    files_done(site)
    _ok(site)
    assert [update.source for update in site.session_state["store"]] == ["c.xer", "d.xer"]
    states = set()
    for page in (*PAGES, *PAGES):
        go(site, page)
        states.add(assert_figure_and_sentence_agree(site, page))
    assert len(states) == 1, "the pages do not agree on the filter"
    assert has_the_code or states == {False}


# --- a task asked for is shown -------------------------------------------------------------------------------


def filtered_on_civ(at) -> None:
    """On the Gantt, which then hides D and E."""
    go(at, "gantt")
    choose_code(at, "Trade")
    pick(at, CIV)
    assert_filtered(at, "gantt", OF_CIV, "Trade", "CIV")


def test_a_row_opened_from_a_table_is_drawn_though_the_filter_would_hide_it(site, monkeypatch):
    """A check of Schedule health lists C and E, still open: the row of E opens it in the Gantt, whole project in view
    (``state.open_in_gantt``). AppTest cannot select a row: the selection is given in its place."""
    filtered_on_civ(site)
    drawn = ui.st.dataframe

    def with_the_row_of_e_selected(data=None, **options):
        shown = drawn(data, **options)
        frame = getattr(data, "data", data)
        if "on_select" not in options or "task_code" not in frame or "E" not in set(frame["task_code"]):
            return shown
        return SimpleNamespace(selection=SimpleNamespace(rows=[list(frame["task_code"]).index("E")]))

    with monkeypatch.context() as patch:
        patch.setattr(ui.st, "dataframe", with_the_row_of_e_selected)
        go(site, "health")
        next(button for button in site.button if button.label == "Open E in the Gantt").click().run()
    go(site, "gantt")
    assert site.session_state["gantt_task"] == "E"
    assert figure(site, "gantt") == WHOLE["gantt"]
    assert not says_it_is_filtered(site)


def test_the_tasks_of_a_check_are_all_drawn_though_the_filter_would_hide_one(site):
    """The button "Show the 2 tasks in the Gantt" of a check, C and E, still open: both are drawn."""
    filtered_on_civ(site)
    go(site, "health")
    next(button for button in site.button if button.label == "Show the 2 tasks in the Gantt").click().run()
    go(site, "gantt")
    assert figure(site, "gantt") == {"C", "E"}
    assert not says_it_is_filtered(site)


def test_back_from_the_gantt_the_page_left_says_what_it_reads(site):
    """After a set opened in the Gantt, "Back to" leads to Schedule health, then the three pages agree."""
    filtered_on_civ(site)
    go(site, "health")
    next(button for button in site.button if button.label == "Show the 2 tasks in the Gantt").click().run()
    go(site, "gantt")
    site.button(key="gantt_back").click().run()
    _ok(site)
    states = {assert_figure_and_sentence_agree(go(site, page), page) for page in ("ppc", "earned_value")}
    assert len(states) == 1


def test_back_from_the_gantt_the_filter_of_the_page_left_is_in_force_again(site, monkeypatch):
    """PPC on CIV, left for the Gantt by the row of C, not started: whole there, CIV again by "Back to"."""
    go(site, "ppc")
    choose_code(site, "Trade")
    pick(site, CIV)
    drawn = ui.st.dataframe

    def with_the_first_row_selected(data=None, **options):
        shown = drawn(data, **options)
        return SimpleNamespace(selection=SimpleNamespace(rows=[0])) if "on_select" in options else shown

    with monkeypatch.context() as patch:
        patch.setattr(ui.st, "dataframe", with_the_first_row_selected)
        site.run()
        next(button for button in site.button if button.label == "Open C in the Gantt").click().run()
    go(site, "gantt")
    assert_whole(site, "gantt")
    site.button(key="gantt_back").click().run()
    _ok(site)
    for page in ("ppc", "gantt", "earned_value"):
        go(site, page)
        assert_filtered(site, page, OF_CIV, "Trade", "CIV")


def test_a_task_the_filter_hides_is_found_by_ask_once_the_filter_said_in_view_is_cleared(site):
    """The word "rebar" is the name of E alone, which has no trade. On the Gantt a sentence and the filters of the
    page add up, as on PPC (test_a_sentence_and_the_task_code_filter_add_up): when Ask finds no task, the filter that
    hides E is still said above, and its button is all it takes."""
    filtered_on_civ(site)
    _ask(site, "rebar")
    if site.button(key="gantt_ask_apply").disabled:
        assert "CIV" in filter_sentence(site)
        clear(site)
    site.button(key="gantt_ask_apply").click().run()
    _ok(site)
    assert figure(site, "gantt") == {"E"}


# --- the Debug page apart ------------------------------------------------------------------------------------


def debug_earned_hours(at) -> list[float]:
    """EV of the Earned Schedule row of the Debug page."""
    return next(table.value for table in at.dataframe if "es_plan_d" in table.value)["ev_hr"].tolist()


def test_the_debug_page_keeps_its_own_filter(site):
    """A, B, D earned: 120 h. PPC on CIV leaves Debug whole; Debug on ELEC (D, 40 h) leaves the three pages on CIV."""
    go(site, "ppc")
    choose_code(site, "Trade")
    pick(site, CIV)
    go(site, "debug")
    assert code_box(site).value is None
    assert debug_earned_hours(site) == [120.0]
    choose_code(site, "Trade")
    pick(site, "elec")
    assert debug_earned_hours(site) == [40.0]
    for page in PAGES:
        go(site, page)
        assert_filtered(site, page, OF_CIV, "Trade", "CIV")
    clear(site)
    for page in PAGES:
        go(site, page)
        assert_whole(site, page)


def test_a_filter_picked_on_the_debug_page_filters_no_other(site):
    go(site, "debug")
    choose_code(site, "Trade")
    pick(site, CIV)
    assert debug_earned_hours(site) == [80.0]
    for page in PAGES:
        go(site, page)
        assert_whole(site, page)
        assert code_box(site).value is None
