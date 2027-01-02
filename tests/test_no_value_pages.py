"""The checkbox "Tasks without a value" and the number of tasks of each value, on each page that picks a task code, and
what PPC says of a week with nothing forecast.

Written from the specification of the change, a design decision of 2 January 2027. The numbers are those of the update
shown, before the page's other filters. Every caption, set of tasks and ratio below is worked out by hand on the
schedule beside it.
"""

import pytest
from test_app import _app_on_two_disciplines, _gantt_data, _ok, _run
from test_ppc_not_completed_page import SECTION, missed_grids, opened, section, texts, under_way
from test_ppc_not_completed_page import pick_week as show_week_ending
from test_ppc_not_completed_page import ppc_page as ppc_on
from test_ppc_page_code_filter import DD0, DD1, DD2, DONE, counts_line, plan
from xerkit import FM, done, todo, with_user_fields, xer_text

pytestmark = pytest.mark.oracle("property")

BOX = "Tasks without a value"
NOTHING_FORECAST = "No task was forecast to start or finish this week, milestones and level of effort apart."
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


def box(at):
    """The checkbox of the page shown."""
    return next(box for box in at.checkbox if box.label == BOX)


def tick(at, is_ticked: bool = True) -> None:
    box(at).set_value(is_ticked).run()
    _ok(at)


def counts_said(at) -> list[str]:
    """The captions that count the tasks of the values, as the page writes them."""
    return [text for text in texts(at.main) if "without a value " in text]


def gantt_tasks(at) -> set[str]:
    return {row["code"] for row in _gantt_data(at)["rows"] if row["kind"] == "task"}


def show_update(at, position: int) -> None:
    at.selectbox(key="gantt_snap").set_value(at.selectbox(key="gantt_snap").options[position]).run()
    _ok(at)


# --- the Gantt ---------------------------------------------------------------------------------------------


@pytest.fixture
def three_updates(tmp_path):
    """Trade of each task, one update a week; L is a level of effort, which the Gantt hides at first.

         A     B      C      D           L      CIV     ELEC    without a value
    1    CIV   CIV    -      CIV, ELEC   -      A B D   D       C L
    2    CIV   -      -      ELEC        -      A       D       B C L
    3    CIV   CIV    ELEC   ELEC        ELEC   A B     C D L   none
    """

    def files(file_part: str):
        tasks = [todo(code) for code in "ABCD"] + [todo("L", task_type="TT_LOE")]
        write(tmp_path, "a", tasks, DD0, file_part, "A:CIV B:CIV D:CIV D:ELEC")
        write(tmp_path, "b", tasks, DD1, file_part, "A:CIV D:ELEC")
        write(tmp_path, "c", tasks, DD2, file_part, "A:CIV B:CIV C:ELEC D:ELEC L:ELEC")
        return tmp_path

    return files


def labels(file_part: str, *values: str) -> list[str]:
    return [label(file_part, value) for value in values]


COUNTS = (
    "Tasks in this update: CIV 3 · ELEC 1 · without a value 2",
    "Tasks in this update: CIV 1 · ELEC 1 · without a value 3",
    "Tasks in this update: CIV 2 · ELEC 3 · without a value 0",
)


@BOTH_KINDS
def test_the_list_holds_the_values_only_and_the_caption_counts_the_tasks(three_updates, monkeypatch, file_part):
    """One caption, the same whatever is picked: D, of two trades, counts in both. Nothing before a code is picked."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    assert counts_said(at) == []
    assert not [box for box in at.checkbox if box.label == BOX]
    for position, expected in enumerate(COUNTS):
        show_update(at, position)
        choose_code(at, KINDS[file_part])
        assert values_box(at).options == labels(file_part, "CIV", "ELEC")
        assert counts_said(at) == [expected]
    pick(at, label(file_part, "CIV"))
    assert counts_said(at) == [COUNTS[2]]


def test_a_value_no_task_carries_counts_none(tmp_path, monkeypatch):
    """B1 is the parent of the value of A: kept exactly, it has no task of its own. Every task has a value."""
    (tmp_path / "a.xer").write_text(xer_text([todo("A")], codes=[("A", "Zone", "B1/L1")]), encoding="utf-8")
    at = page_on(tmp_path, monkeypatch, "gantt")
    choose_code(at, "Zone")
    assert values_box(at).options == ["B1 · Zone B1", "B1 / L1 · Zone B1/L1"]
    assert counts_said(at) == ["Tasks in this update: B1 0 · B1 / L1 1 · without a value 0"]


def test_the_counts_ignore_the_other_filters_of_the_page(three_updates, monkeypatch):
    """L is hidden and the search keeps A alone: the counts stay those of the whole update 1."""
    at = page_on(three_updates("user_fields"), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS["user_fields"])
    next(box for box in at.text_input if box.label == "Search").set_value("A").run()
    _ok(at)
    assert gantt_tasks(at) == {"A"}
    assert counts_said(at) == [COUNTS[0]]


@BOTH_KINDS
def test_each_count_is_the_tasks_the_gantt_then_keeps(three_updates, monkeypatch, file_part):
    """Update 1 with the level of effort shown: 3, 1 and 2 rows."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    next(box for box in at.toggle if box.label == "Hide LOE").set_value(False).run()
    choose_code(at, KINDS[file_part])
    for value, tasks in (("CIV", {"A", "B", "D"}), ("ELEC", {"D"})):
        pick(at, label(file_part, value))
        assert gantt_tasks(at) == tasks
    pick(at)
    tick(at)
    assert gantt_tasks(at) == {"C", "L"}


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (20, "Tasks in this update: " + "".join(f"V{i:02} 1 · " for i in range(20)) + "without a value 2"),
        (21, "In this update: 21 values · tasks without a value 2"),
    ],
)
def test_more_than_20_values_are_numbered_not_listed(tmp_path, monkeypatch, number, expected):
    """One task for each value, and two without."""
    tasks = [todo(f"T{i:02}") for i in range(number)] + [todo("X"), todo("Y")]
    write(tmp_path, "a", tasks, DD0, "user_fields", " ".join(f"T{i:02}:V{i:02}" for i in range(number)))
    at = page_on(tmp_path, monkeypatch, "gantt")
    choose_code(at, KINDS["user_fields"])
    assert counts_said(at) == [expected]


def test_a_value_holding_markdown_is_shown_as_typed(tmp_path, monkeypatch):
    """Each character Markdown reads is escaped: no link, no emphasis."""
    fields = [("A", "Trade", "[*x*](http://a.b)")]
    (tmp_path / "a.xer").write_text(xer_text([todo("A")], user_fields=fields), encoding="utf-8")
    at = page_on(tmp_path, monkeypatch, "gantt")
    choose_code(at, KINDS["user_fields"])
    (said,) = [caption.value for caption in at.caption if "without a value " in caption.value]
    assert said.startswith("Tasks in this update: \\[\\*x\\*\\]\\(http\u2060")  # the word joiner breaks the address
    assert said.endswith(" 1 · without a value 0")


@BOTH_KINDS
def test_the_gantt_keeps_the_tasks_without_value_alone_and_with_a_pick(three_updates, monkeypatch, file_part):
    """Update 1, L hidden: C alone; with CIV, A, B, C and D; unticked, CIV alone, then every task."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS[file_part])
    assert not box(at).value
    tick(at)
    assert gantt_tasks(at) == {"C"}
    pick(at, label(file_part, "CIV"))
    assert gantt_tasks(at) == {"A", "B", "C", "D"}
    tick(at, False)
    assert gantt_tasks(at) == {"A", "B", "D"}
    pick(at)
    assert gantt_tasks(at) == {"A", "B", "C", "D"}


@BOTH_KINDS
def test_the_box_stays_ticked_when_the_update_changes(three_updates, monkeypatch, file_part):
    """Ticked on update 1, read on update 2, on update 3 where every task has a value, then back."""
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS[file_part])
    tick(at)
    for position, tasks in ((1, {"B", "C"}), (2, set()), (0, {"C"})):
        show_update(at, position)
        assert box(at).value
        assert gantt_tasks(at) == tasks


def test_another_code_starts_unticked(tmp_path, monkeypatch):
    """A has a trade, B an area."""
    codes = [("A", "Trade", "CIV"), ("B", "Area", "North")]
    (tmp_path / "a.xer").write_text(xer_text([todo("A"), todo("B")], codes=codes), encoding="utf-8")
    at = page_on(tmp_path, monkeypatch, "gantt")
    choose_code(at, "Trade")
    tick(at)
    assert gantt_tasks(at) == {"B"}
    choose_code(at, "Area")
    assert not box(at).value
    assert gantt_tasks(at) == {"A", "B"}


@BOTH_KINDS
def test_a_value_stays_picked_when_the_update_changes(three_updates, monkeypatch, file_part):
    """Picked on update 1, CIV keeps A alone on update 2, A and B on update 3, then A, B and D again."""
    civ = label(file_part, "CIV")
    at = page_on(three_updates(file_part), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS[file_part])
    pick(at, civ)
    assert values_box(at).options[0] == civ
    for position, tasks in ((1, {"A"}), (2, {"A", "B"}), (0, {"A", "B", "D"})):
        show_update(at, position)
        assert values_box(at).value == [civ]
        assert values_box(at).options[0] == civ
        assert gantt_tasks(at) == tasks


def test_a_text_typed_on_the_gantt_never_adds_the_tasks_without_value(three_updates, monkeypatch):
    """Update 1: "iv" finds CIV and "e" ELEC; "no" and the words of the tables are in no value."""
    at = page_on(three_updates("user_fields"), monkeypatch, "gantt")
    show_update(at, 0)
    choose_code(at, KINDS["user_fields"])
    for typed, tasks in (("iv", {"A", "B", "D"}), ("e", {"D"}), ("no", set()), ("(no value)", set())):
        pick(at, typed)
        assert gantt_tasks(at) == tasks
        assert not box(at).value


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
    assert counts_said(at) == ["Tasks in this update: CIV 1 · ELEC 1 · without a value 1"]
    tick(at)
    assert "PPC W/W−1 = 2 / 4 = " in counts_line(at)
    assert [code for grid in missed_grids(at) for code in grid.value["task_code"]] == ["B", "B"]

    show_week_ending(at, "2026-03-16")
    assert box(at).value
    assert counts_said(at) == ["Tasks in this update: CIV 1 · ELEC 2 · without a value 0"]
    assert "PPC W/W−1 = 2 / 2 = " in counts_line(at)
    tick(at, False)
    pick(at, label(file_part, "ELEC"))
    assert "PPC W/W−1 = 0 / 2 = " in counts_line(at)

    show_week_ending(at, "2026-03-09")
    assert values_box(at).value == [label(file_part, "ELEC")]
    assert_says_nothing_was_forecast(at)


def test_a_trade_typed_no_reads_its_commitments_alone(tmp_path, monkeypatch):
    """A (North) is planned and done; B, without trade, is planned and not done: "no" is 2 of 2, the whole 2 of 4."""
    write(tmp_path, "a", [todo("A", **plan("03", "06")), todo("B", **plan("03", "06"))], DD0, "user_fields", "A:North")
    write(tmp_path, "b", [todo("A", **DONE), todo("B", **plan("10", "13"))], DD1, "user_fields", "A:North")
    at = page_on(tmp_path, monkeypatch, "ppc")
    choose_code(at, KINDS["user_fields"])
    assert "PPC W/W−1 = 2 / 4 = " in counts_line(at)
    pick(at, "no")
    assert "PPC W/W−1 = 2 / 2 = " in counts_line(at)
    tick(at)
    assert "PPC W/W−1 = 2 / 4 = " in counts_line(at)


def test_two_codes_of_one_name_are_counted_as_ppc_reads_them(tmp_path, monkeypatch):
    """Two fields "Trade": A is CIV in the first, B in the second, C in neither. PPC reads both by their name: CIV is
    A and B, and C alone is without value. The Gantt reads the field picked, the first: CIV is A; B and C have none."""
    fields = [("7", "Trade", "TASK", "FT_TEXT"), ("8", "Trade", "TASK", "FT_TEXT")]
    values = [("7", "1", "1", {"udf_text": "CIV"}), ("8", "2", "1", {"udf_text": "CIV"})]
    for name, data_date in (("a", DD0), ("b", DD1)):
        text = xer_text([todo(code, **plan("03", "06")) for code in "ABC"], data_date=data_date)
        (tmp_path / f"{name}.xer").write_text(with_user_fields(text, fields, values), encoding="utf-8")
    for page, counts, kept in (("ppc", "CIV 2 · without a value 1", 1), ("gantt", "CIV 1 · without a value 2", 2)):
        at = page_on(tmp_path, monkeypatch, page)
        choose_code(at, next(box for box in at.selectbox if box.label.startswith("Task code")).options[0])
        assert counts_said(at) == [f"Tasks in this update: {counts}"]
        tick(at)
        if page == "ppc":
            assert f"PPC W/W−1 = 0 / {2 * kept} = " in counts_line(at)  # a start and a finish each
        else:
            assert len(gantt_tasks(at)) == kept


def assert_says_nothing_was_forecast(at) -> None:
    """Said once on the whole page, in the section, in place of "No commitment missed"."""
    said = [text for text in texts(at.main) if NOTHING_FORECAST in text]
    assert said == [NOTHING_FORECAST]
    assert said[0] in texts(section(at, SECTION))
    assert not any("No commitment missed" in text for text in texts(at.main))
    assert missed_grids(at) == []


FRIDAY = "2026-03-06 17:00"


def test_a_week_with_nothing_forecast_says_so_once(tmp_path, monkeypatch):
    """LATER is forecast to start on 17 March, a week after the week read."""
    later = [opened("LATER", "2026-03-17 08:00")]
    assert_says_nothing_was_forecast(ppc_on(monkeypatch, tmp_path, [(DD0, later), (DD1, later)], "2026-03-09"))


def test_a_week_where_only_a_milestone_was_forecast_speaks_of_tasks(tmp_path, monkeypatch):
    """MS2, a finish milestone, is forecast on 5 March and missed; LATER starts a week after the week read.

    No task commits, and the milestone is counted apart on the same page: 0 kept of 1."""
    later = opened("LATER", "2026-03-17 08:00")
    early, late = (todo("MS2", **FM, early_end_date=f"2026-03-{day} 17:00") for day in ("05", "12"))
    at = ppc_on(monkeypatch, tmp_path, [(DD0, [early, later]), (DD1, [late, later])], "2026-03-09")
    assert_says_nothing_was_forecast(at)
    assert any("out of the PPC counts: 0 kept of 1." in text for text in texts(at.main))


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
    assert values_box(at).options == ["CIV · Discipline CIV", "MEC · Discipline MEC"]
    assert counts_said(at) == ["Tasks in this update: CIV 2 · MEC 2 · without a value 1"]
    return at


def test_earned_value_measures_the_tasks_without_a_discipline(tmp_path, monkeypatch):
    """E: 40 h earned of 40, SPI 1.00. With CIV: 60 + 40 = 100 of 120, 83.3 %, SPI 0.83."""
    at = discipline_page(tmp_path, monkeypatch, "earned_value")
    tick(at)
    for picks, cards in (((), ("100.0 %", "1.00")), (("civ",), ("83.3 %", "0.83"))):
        pick(at, *picks)
        shown = {metric.label: metric.value for metric in at.metric}
        assert (shown["Percent complete"], shown["SPI (labor units)"]) == cards


def test_debug_measures_the_tasks_without_a_discipline(tmp_path, monkeypatch):
    """E: BAC, PV and EV of 40 h. With MEC (80, 80, 20): 120, 120 and 60."""
    at = discipline_page(tmp_path, monkeypatch, "debug")
    tick(at)
    for picks, hours in (((), [40.0, 40.0, 40.0]), (("mec",), [120.0, 120.0, 60.0])):
        pick(at, *picks)
        table = next(table.value for table in at.dataframe if "ev_left_out_hr" in table.value)
        assert table[["bac_hr", "pv_hr", "ev_hr"]].iloc[0].tolist() == hours
