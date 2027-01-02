"""The list "Code values" on each page that has it: the entry "(no value)", the number of tasks of each value, and what
PPC says of a week with nothing forecast.

Written from the specification of the change, a design decision of 2 January 2027. The number is the tasks the value
keeps in the update shown, before the page's other filters; it is display only, so every test sets and reads the picks
without it. Every list, count and ratio below is worked out by hand on the schedule beside it.
"""

import re

import pytest
from test_app import _app_on_two_disciplines, _gantt_data, _ok, _run
from test_ppc_not_completed_page import SECTION, missed_grids, opened, section, texts, under_way
from test_ppc_not_completed_page import pick_week as show_week_ending
from test_ppc_not_completed_page import ppc_page as ppc_on
from test_ppc_page_code_filter import DD0, DD1, DD2, DONE, counts_line, plan
from xerkit import done, todo, xer_text

pytestmark = pytest.mark.oracle("property")

NO_VALUE = "(no value)"
NOTHING_FORECAST = "forecast to start or finish this week"
KINDS = {"codes": "Trade", "user_fields": "Trade (user defined field)"}
BOTH_KINDS = pytest.mark.parametrize("file_part", list(KINDS))


def label(file_part: str, value: str) -> str:
    """A value as the list names it: an Activity Code with its description, a user defined field alone."""
    return f"{value} · Trade {value}" if file_part == "codes" else value


def trades(assigned: str) -> list[tuple[str, str, str]]:
    """ "A:CIV B:ELEC" as the assignments of the code Trade."""
    return [(task, "Trade", value) for task, value in (pair.split(":") for pair in assigned.split())]


def write(folder, name: str, tasks: list[dict], data_date: str, file_part: str, assigned: str) -> None:
    text = xer_text(tasks, data_date=data_date, **{file_part: trades(assigned)})
    (folder / f"{name}.xer").write_text(text, encoding="utf-8")


def page_on(folder, monkeypatch, page: str):
    at = _run(folder, monkeypatch).switch_page(f"views/{page}.py").run()
    _ok(at)
    return at


def choose_code(at, code_type: str) -> None:
    next(box for box in at.selectbox if box.label.startswith("Task code")).set_value(code_type).run()
    _ok(at)


def values_box(at):
    return next(box for box in at.multiselect if box.label == "Code values")


def pick(at, *picks: str) -> None:
    values_box(at).set_value(list(picks)).run()
    _ok(at)


def gantt_tasks(at) -> set[str]:
    return {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"}


def show_update(at, position: int) -> None:
    at.selectbox(key="gantt_snap").set_value(at.selectbox(key="gantt_snap").options[position]).run()
    _ok(at)


def assert_no_number_is_kept(at) -> None:
    """Nothing the session keeps for the list holds a number of tasks: "CIV (2)"."""
    state = at.session_state._state.filtered_state
    kept = {key: str(value) for key, value in state.items() if "code_values" in str(key)}
    assert kept
    assert not [key for key, value in kept.items() if re.search(r"\(\d+\)", value)], kept


# --- the Gantt ---------------------------------------------------------------------------------------------


@pytest.fixture
def three_updates(tmp_path):
    """Trade of each task, one update a week; L is a level of effort, which the Gantt hides at first.

         A     B      C      D           L      CIV        ELEC     none
    1    CIV   CIV    -      CIV, ELEC   -      A B D = 3  D = 1    C L = 2
    2    CIV   -      -      ELEC        -      A = 1      D = 1    B C L = 3
    3    CIV   CIV    ELEC   ELEC        ELEC   A B = 2    C D L=3  none, not offered
    """

    def files(file_part: str):
        tasks = [todo(code) for code in "ABCD"] + [todo("L", task_type="TT_LOE")]
        write(tmp_path, "a", tasks, DD0, file_part, "A:CIV B:CIV D:CIV D:ELEC")
        write(tmp_path, "b", tasks, DD1, file_part, "A:CIV D:ELEC")
        write(tmp_path, "c", tasks, DD2, file_part, "A:CIV B:CIV C:ELEC D:ELEC L:ELEC")
        return tmp_path

    return files


def shown_labels(file_part: str, **counts: int) -> list[str]:
    return [f"{label(file_part, value)} ({count})" for value, count in counts.items()]


@BOTH_KINDS
def test_the_list_gives_the_tasks_of_each_value_then_those_without(three_updates, monkeypatch, file_part):
    """D, of two values, counts in both. "(no value)" comes last, and only when a task is in that case."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    for position, expected in (
        (0, [*shown_labels(file_part, CIV=3, ELEC=1), "(no value) (2)"]),
        (1, [*shown_labels(file_part, CIV=1, ELEC=1), "(no value) (3)"]),
        (2, shown_labels(file_part, CIV=2, ELEC=3)),
    ):
        show_update(at, position)
        choose_code(at, KINDS[file_part])
        assert values_box(at).options == expected


def test_a_value_no_task_carries_counts_none(tmp_path, monkeypatch):
    """B1 is the parent of the value of A: kept exactly, it has no task of its own."""
    (tmp_path / "a.xer").write_text(xer_text([todo("A")], codes=[("A", "Zone", "B1/L1")]), encoding="utf-8")
    at = page_on(tmp_path, monkeypatch, "gantt")
    choose_code(at, "Zone")
    assert values_box(at).options == ["B1 · Zone B1 (0)", "B1 / L1 · Zone B1/L1 (1)"]


def test_the_number_ignores_the_other_filters_of_the_page_and_the_help_says_so(three_updates, monkeypatch):
    """L is hidden and the search keeps A alone: the numbers of update 1 stay those of the whole update."""
    at = page_on(three_updates("user_fields"), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS["user_fields"])
    next(box for box in at.text_input if box.label == "Search").set_value("A").run()
    _ok(at)
    assert gantt_tasks(at) == {"A"}
    assert values_box(at).options == ["CIV (3)", "ELEC (1)", "(no value) (2)"]
    said = values_box(at).help
    assert "number of tasks" in said and "other filters" in said and NO_VALUE in said


@BOTH_KINDS
def test_the_gantt_keeps_the_tasks_without_value_alone_and_with_another_pick(three_updates, monkeypatch, file_part):
    """Update 1, L hidden: C alone; with CIV, A, B, C and D."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS[file_part])
    pick(at, NO_VALUE)
    assert gantt_tasks(at) == {"C"}
    pick(at, label(file_part, "CIV"), NO_VALUE)
    assert gantt_tasks(at) == {"A", "B", "C", "D"}


@BOTH_KINDS
def test_no_value_stays_picked_when_the_update_changes(three_updates, monkeypatch, file_part):
    """Picked on update 1 (2 tasks), read on update 2 (3), on update 3 where it is not offered, then back."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS[file_part])
    pick(at, NO_VALUE)
    for position, tasks in ((1, {"B", "C"}), (2, set()), (0, {"C"})):
        show_update(at, position)
        assert values_box(at).value == [NO_VALUE]
        assert gantt_tasks(at) == tasks
        assert_no_number_is_kept(at)


@BOTH_KINDS
def test_a_value_stays_picked_without_its_number_when_the_number_changes(three_updates, monkeypatch, file_part):
    """CIV is 3 tasks, then 1, then 2: the number of one update never reaches the filter of the next."""
    civ = label(file_part, "CIV")
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS[file_part])
    pick(at, civ)
    assert values_box(at).options[0] == f"{civ} (3)"
    for position, count, tasks in ((1, 1, {"A"}), (2, 2, {"A", "B"}), (0, 3, {"A", "B", "D"})):
        show_update(at, position)
        assert values_box(at).value == [civ]
        assert values_box(at).options[0] == f"{civ} ({count})"
        assert gantt_tasks(at) == tasks
        assert_no_number_is_kept(at)


def test_no_value_typed_where_it_is_not_offered_means_the_same(three_updates, monkeypatch):
    """Update 3 has no task without value: typed there, it keeps nothing, then C on update 1."""
    at = page_on(three_updates("user_fields"), monkeypatch, "gantt")
    show_update(at, 2)
    choose_code(at, KINDS["user_fields"])
    assert NO_VALUE not in " ".join(values_box(at).options)
    pick(at, NO_VALUE)
    assert gantt_tasks(at) == set()
    show_update(at, 0)
    assert gantt_tasks(at) == {"C"}


def test_a_text_typed_on_the_gantt_searches_neither_the_words_nor_the_numbers(three_updates, monkeypatch):
    """Update 1: "iv" finds CIV; "no", "value" and "(3)", which the list shows, find nothing."""
    at = page_on(three_updates("user_fields"), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS["user_fields"])
    assert "CIV (3)" in values_box(at).options
    for typed, tasks in (("iv", {"A", "B", "D"}), ("no", set()), ("value", set()), ("(3)", set())):
        pick(at, typed)
        assert gantt_tasks(at) == tasks


# --- PPC & progress ------------------------------------------------------------------------------------------


@BOTH_KINDS
def test_ppc_counts_the_commitments_without_a_trade(tmp_path, monkeypatch, file_part):
    """Trade in each update, and what the week does (a start and a finish each):

              update 1   update 2   update 3   week 1                    week 2
        A     no code    CIV        CIV        planned, done             complete
        B     in the     -          ELEC       planned, not done         planned, done
        C     file       ELEC       ELEC       planned later             planned, not done

    The commitments are read in the update before the week. Week 1: every task is without trade in update 1: 2 kept of
    4, and none is of CIV. Week 2: B alone is without trade in update 2, 2 of 2, though update 3 gives every task one;
    ELEC is C, 0 of 2."""
    first = [todo("A", **plan("03", "06")), todo("B", **plan("03", "06")), todo("C", **plan("17", "20"))]
    (tmp_path / "a.xer").write_text(xer_text(first, data_date=DD0), encoding="utf-8")
    second = [todo("A", **DONE), todo("B", **plan("10", "13")), todo("C", **plan("10", "13"))]
    write(tmp_path, "b", second, DD1, file_part, "A:CIV C:ELEC")
    b_done = done("B", act_start_date="2026-03-10 08:00", act_end_date="2026-03-13 17:00")
    write(tmp_path, "c", [todo("A", **DONE), b_done, todo("C", **plan("17", "20"))], DD2, file_part,
          "A:CIV B:ELEC C:ELEC")  # fmt: skip
    at = page_on(tmp_path, monkeypatch, "ppc")
    show_week_ending(at, "2026-03-09")
    choose_code(at, KINDS[file_part])
    assert values_box(at).options == [*shown_labels(file_part, CIV=1, ELEC=1), "(no value) (1)"]
    pick(at, NO_VALUE)
    assert "PPC W/W−1 = 2 / 4 = " in counts_line(at)
    assert [code for grid in missed_grids(at) for code in grid.value["task_code"]] == ["B", "B"]

    show_week_ending(at, "2026-03-16")
    assert values_box(at).value == [NO_VALUE]
    assert values_box(at).options == shown_labels(file_part, CIV=1, ELEC=2)
    assert "PPC W/W−1 = 2 / 2 = " in counts_line(at)
    pick(at, label(file_part, "ELEC"))
    assert "PPC W/W−1 = 0 / 2 = " in counts_line(at)
    assert_no_number_is_kept(at)

    show_week_ending(at, "2026-03-09")
    assert values_box(at).value == [label(file_part, "ELEC")]
    assert_says_nothing_was_forecast(at)


def assert_says_nothing_was_forecast(at) -> None:
    """Said once on the whole page, in the section, in place of "No commitment missed"."""
    said = [text for text in texts(at.main) if NOTHING_FORECAST in text]
    assert len(said) == 1 and re.search(rf"\bnothing\b.* {NOTHING_FORECAST}", said[0], re.IGNORECASE), said
    assert said[0] in texts(section(at, SECTION))
    assert not any("No commitment missed" in text for text in texts(at.main))
    assert missed_grids(at) == []


FRIDAY = "2026-03-06 17:00"


def test_a_week_with_nothing_forecast_says_so_once(tmp_path, monkeypatch):
    """LATER is forecast to start on 17 March, a week after the week read."""
    later = [opened("LATER", "2026-03-17 08:00")]
    assert_says_nothing_was_forecast(ppc_on(monkeypatch, tmp_path, [(DD0, later), (DD1, later)], "2026-03-09"))


def test_a_picked_trade_with_nothing_forecast_is_not_read_as_all_kept(tmp_path, monkeypatch):
    """A (CIV) is kept in the week, B (ELEC) is forecast later: CIV has nothing missed, ELEC nothing forecast."""
    later = todo("B", **plan("17", "20"))
    write(tmp_path, "a", [todo("A", **plan("03", "06")), later], DD0, "codes", "A:CIV B:ELEC")
    write(tmp_path, "b", [todo("A", **DONE), later], DD1, "codes", "A:CIV B:ELEC")
    at = page_on(tmp_path, monkeypatch, "ppc")
    choose_code(at, "Trade")
    pick(at, "civ")
    assert texts(section(at, SECTION)).count("No commitment missed.") == 1
    assert not any(NOTHING_FORECAST in text for text in texts(at.main))
    pick(at, "elec")
    assert_says_nothing_was_forecast(at)


@pytest.mark.parametrize(
    ("outcome", "missed"),
    [([done("T", act_end_date=FRIDAY)], []), ([under_way("T", "2026-03-10 17:00")], ["T"]), ([], [])],
    ids=["kept", "missed", "deleted"],
)
def test_a_week_with_something_forecast_never_says_that_nothing_was(tmp_path, monkeypatch, outcome, missed):
    """One finish forecast on Friday 6, kept, missed or deleted since (a scope change, not a miss): it was forecast."""
    later = opened("X", "2026-03-17 08:00")
    at = ppc_on(monkeypatch, tmp_path, [(DD0, [under_way("T", FRIDAY), later]), (DD1, [*outcome, later])], "2026-03-09")
    assert not any(NOTHING_FORECAST in text for text in texts(at.main))
    assert [code for grid in missed_grids(at) for code in grid.value["task_code"]] == missed
    assert ("No commitment missed." in texts(section(at, SECTION))) == (not missed)


# --- Earned value and Debug ------------------------------------------------------------------------------------


def discipline_page(tmp_path, monkeypatch, page: str):
    """A, B: CIV; C, D: MEC; E has no discipline. 40 h planned each, all due; earned 40, 20, 20, 0 and 40 h."""
    at = _app_on_two_disciplines(tmp_path, monkeypatch).switch_page(f"views/{page}.py").run()
    _ok(at)
    choose_code(at, "Discipline")
    assert values_box(at).options == ["CIV · Discipline CIV (2)", "MEC · Discipline MEC (2)", "(no value) (1)"]
    return at


def test_earned_value_measures_the_tasks_without_a_discipline(tmp_path, monkeypatch):
    """E: 40 h earned of 40, SPI 1.00. With CIV: 60 + 40 = 100 of 120, 83.3 %, SPI 0.83."""
    at = discipline_page(tmp_path, monkeypatch, "earned_value")
    for picks, cards in (((NO_VALUE,), ("100.0 %", "1.00")), ((NO_VALUE, "civ"), ("83.3 %", "0.83"))):
        pick(at, *picks)
        shown = {metric.label: metric.value for metric in at.metric}
        assert (shown["Percent complete"], shown["SPI (labor units)"]) == cards
    assert_no_number_is_kept(at)


def test_debug_measures_the_tasks_without_a_discipline(tmp_path, monkeypatch):
    """E: BAC, PV and EV of 40 h. With MEC (80, 80, 20): 120, 120 and 60."""
    at = discipline_page(tmp_path, monkeypatch, "debug")
    for picks, hours in (((NO_VALUE,), [40.0, 40.0, 40.0]), ((NO_VALUE, "mec"), [120.0, 120.0, 60.0])):
        pick(at, *picks)
        table = next(table.value for table in at.dataframe if "ev_left_out_hr" in table.value)
        assert table[["bac_hr", "pv_hr", "ev_hr"]].iloc[0].tolist() == hours
    assert_no_number_is_kept(at)
