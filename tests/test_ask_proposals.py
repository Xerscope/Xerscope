"""Ask gives each word its readings and lets the reader pick (analysis/ask/proposals.py, names.py).

The project, in English as most schedules are, has two data halls that repeat the same branches, so a
name said ("commissioning") is several WBS nodes, an activity code value and a word of a task name:

    task  WBS                    code                  start       finish      name
    A1    DH1 / Commissioning    Phase Commissioning   2026-05-04  2026-05-08  L3 functional test CRAH
    A2    DH2 / Commissioning    Phase Commissioning   2026-05-18  2026-05-20  L4 integrated test
    A3    DH2 / Commissioning    none                  2026-04-20  2026-05-15  L2 delivery check
    B1    DH1 / Electrical       Trade Electrical      2026-05-05  2026-05-29  Busbar installation
    B2    DH2 / Electrical       none                  2026-06-02  2026-06-19  Cable pulling
    C1    Civil works            none                  2026-05-05  2026-05-09  Pour slab
    C2    Civil works            none                  2026-05-11  2026-05-12  Commissioning plan approval

Every expected set is read by hand on that table. The status date is 2026-04-01.
"""

import random
from collections import Counter
from dataclasses import replace

import pytest
from xerkit import ROOT_WBS, snap, todo

from xerscope.analysis import query
from xerscope.analysis.ask import funnel
from xerscope.analysis.ask.glossary import GLOSSARY
from xerscope.analysis.ask.lexicon import lexicon_from_groups
from xerscope.analysis.schedule.wbs import tree

pytestmark = pytest.mark.oracle("property")


def _node(wbs_id, parent, code, name):
    return {
        "wbs_id": wbs_id,
        "proj_id": "1",
        "parent_wbs_id": parent,
        "wbs_short_name": code,
        "wbs_name": name,
        "proj_node_flag": "N",
    }


NODES = [
    *ROOT_WBS,
    _node("20", "10", "DH1", "Data Hall 1"),
    _node("21", "20", "COM", "Commissioning"),
    _node("22", "20", "ELE", "Electrical installation"),
    _node("30", "10", "DH2", "Data Hall 2"),
    _node("31", "30", "COM", "Commissioning"),
    _node("32", "30", "ELE", "Electrical installation"),
    _node("40", "10", "CIV", "Civil works"),
]


def _task(code, name, wbs_id, start, finish):
    dates = {"early_start_date": f"{start} 08:00", "early_end_date": f"{finish} 17:00"}
    planned = {"target_start_date": f"{start} 08:00", "target_end_date": f"{finish} 17:00"}
    return todo(code, task_name=name, wbs_id=wbs_id, **dates, **planned)


TASKS = [
    _task("A1", "L3 functional test CRAH", "21", "2026-05-04", "2026-05-08"),
    _task("A2", "L4 integrated test", "31", "2026-05-18", "2026-05-20"),
    _task("A3", "L2 delivery check", "31", "2026-04-20", "2026-05-15"),
    _task("B1", "Busbar installation", "22", "2026-05-05", "2026-05-29"),
    _task("B2", "Cable pulling", "32", "2026-06-02", "2026-06-19"),
    _task("C1", "Pour slab", "40", "2026-05-05", "2026-05-09"),
    _task("C2", "Commissioning plan approval", "40", "2026-05-11", "2026-05-12"),
]
CODES = [("A1", "Phase", "Commissioning"), ("A2", "Phase", "Commissioning"), ("B1", "Trade", "Electrical")]


@pytest.fixture(scope="module")
def update():
    return snap(TASKS, wbs=NODES, codes=CODES, data_date="2026-04-01 08:00")


def _ask(update, sentence):
    """The sentence read, and the population it filters."""
    nodes = tree(update)
    vocabulary = query.vocabulary(update, nodes)
    population = query.Population(update.activities, update, nodes, None, vocabulary)
    return query.propose(sentence, vocabulary, nodes), population


def _readings(asked, word):
    slot = next(slot for slot in asked.slots if slot.word == word)
    return [reading.label for reading in slot.readings]


def _tasks(asked, population, **picked):
    """The tasks of the likeliest picks, ``picked``: {word: label} instead of its own."""
    picks = query.likeliest(asked, population)
    picks |= {slot.at: picked[slot.word] for slot in asked.slots if slot.word in picked}
    return "".join(sorted(query.funnel_of(asked, picks, population).rows["task_code"]))


IN_MAY = "01/05/2026–31/05/2026"


def test_a_name_is_read_in_every_place_that_holds_it_and_each_branch_alone(update):
    asked, _ = _ask(update, "je veux voir tout le commissioning du mois de mai")
    assert _readings(asked, "commissioning") == [
        "WBS: Commissioning (2 branches)",
        "Phase: Commissioning",
        'Name contains "commissioning"',
        "WBS: Data Hall 1 › Commissioning",
        "WBS: Data Hall 2 › Commissioning",
    ]
    assert _readings(asked, "Dates") == [f"Start {IN_MAY}", f"Active {IN_MAY}", f"Finish {IN_MAY}"]


@pytest.mark.parametrize(
    ("picked", "tasks"),
    [
        ({}, "A1A2"),  # every branch of that name, started in May
        ({"Dates": f"Active {IN_MAY}"}, "A1A2A3"),
        ({"commissioning": "Phase: Commissioning"}, "A1A2"),
        ({"commissioning": 'Name contains "commissioning"'}, "C2"),
        ({"commissioning": "WBS: Data Hall 2 › Commissioning"}, "A2"),
        ({"Dates": None}, "A1A2A3"),  # the period left out
        ({"commissioning": None}, "A1A2B1C1C2"),
    ],
)
def test_the_picks_give_the_tasks_read_by_hand(update, picked, tasks):
    assert _tasks(*_ask(update, "commissioning en mai"), **picked) == tasks


@pytest.mark.parametrize(
    "sentence",
    [
        "commissioning en mai",
        "electrical or civil works",
        "not civil works in May",
        "not (civil works or electrical) in May",
        "critical or not started or commissioning",
    ],
)
def test_the_count_beside_each_reading_is_the_funnel_it_gives(update, sentence):
    asked, population = _ask(update, sentence)
    if "critical" in sentence:
        population = replace(population, tasks=population.tasks.assign(category="Critical"))
    picks = query.likeliest(asked, population)
    for slot in asked.slots:
        for label, count in query.counts(asked, slot, picks, population).items():
            assert count == len(query.funnel_of(asked, {**picks, slot.at: label}, population).rows), (slot.word, label)


def test_french_and_english_ask_the_same_filters_of_an_english_schedule(update):
    french = _ask(update, "je veux voir la mise en service du mois de mai")
    english = _ask(update, "show me all the commissioning in May")
    assert _readings(french[0], "mise en service") == _readings(english[0], "commissioning")
    assert _tasks(*french) == _tasks(*english) == "A1A2"


def test_a_french_plural_finds_the_english_branch(update):
    assert _tasks(*_ask(update, "les travaux électriques qui commencent en juin")) == "B2"


@pytest.mark.parametrize("sentence", ["les starts du commissioning en mai", "commissioning starts in May"])
def test_the_date_said_is_the_only_one_offered(update, sentence):
    assert _readings(_ask(update, sentence)[0], "Dates") == [f"Start {IN_MAY}"]


def test_two_names_narrow_each_other_instead_of_adding_up(update):
    # the electrical work OF data hall 2, not data hall 2 or any electrical work
    assert _tasks(*_ask(update, "électricité data hall 2")) == "B2"


def test_two_branches_joined_by_and_add_up(update):
    assert _tasks(*_ask(update, "civil works and commissioning")) == "A1A2A3C1C2"


def test_an_activity_id_is_read_as_that_task(update):
    assert _tasks(*_ask(update, "B1")) == "B1"


def test_a_name_close_to_a_word_is_offered_never_picked(update):
    asked, population = _ask(update, "commisionning en mai")
    slot = asked.slots[0]
    assert slot.is_guess
    assert query.likeliest(asked, population)[slot.at] is None
    assert "WBS: Commissioning (2 branches)" in _readings(asked, "commisionning")


def test_a_word_nothing_holds_is_named_and_the_others_still_filter(update):
    asked, population = _ask(update, "ascenseurs en mai")
    assert asked.unread == ("ascenseurs",)
    assert _tasks(asked, population) == "A1A2B1C1C2"


def test_the_first_picks_give_a_task_when_any_do(update):
    # no task named commissioning, nor of a branch of that name, starts in June; in September nothing runs
    assert _tasks(*_ask(update, "commissioning in September")) == "A1A2A3"  # the period let go
    assert _tasks(*_ask(update, "electrical in April")) != ""


def test_a_sentence_of_many_periods_is_answered(update):
    """Each period has three dates: the choices of twelve are 3 to the power 12, times the periods let go. No task falls
    in 2030 or 2031, so every period is let go and the name alone filters."""
    months = ["january", "february", "march", "april", "may", "june"]
    periods = " ".join(f"in {month} {year}" for year in (2030, 2031) for month in months)
    asked, population = _ask(update, f"cable {periods}")
    picks = query.likeliest(asked, population)
    assert len(asked.slots) == 13
    assert [label is None for label in picks.values()] == [False] + [True] * 12
    assert not query.funnel_of(asked, picks, population).rows.empty


def test_each_filter_is_a_step_of_the_funnel(update):
    asked, population = _ask(update, "commissioning en mai")
    funnel = query.funnel_of(asked, query.likeliest(asked, population), population)
    assert [(step.label, step.left) for step in funnel.steps] == [
        ("WBS: Commissioning (2 branches)", 3),
        (f"Start {IN_MAY}", 2),
    ]
    assert funnel.start == len(TASKS)


def test_a_question_in_plain_words_leaves_nothing_unread(update):
    asked, population = _ask(update, "what starts in data hall 2 next month")
    assert asked.unread == ()
    assert _tasks(asked, population) == "A2"


def test_a_singular_and_its_plural_are_one_reading(update):
    assert _readings(_ask(update, "essais")[0], "essais") == ['Name contains "tests"']


@pytest.mark.parametrize(("sentence", "named"), [("LOE en mai", True), ("commissioning en mai", False)])
def test_a_sentence_naming_level_of_effort_is_known_before_the_page_hides_it(sentence, named):
    effort = {**_task("L1", "Management", "40", "2026-05-04", "2026-05-08"), "task_type": "TT_LOE"}
    update = snap([*TASKS, effort], wbs=NODES, data_date="2026-04-01 08:00")
    assert query.names_level_of_effort(sentence, query.vocabulary(update, tree(update))) is named


TRADE_TASKS = [
    todo("T1", task_name="Electrical rough-in"),
    todo("T2", task_name="CFO cabling"),
    todo("T3", task_name="Zorg"),
    todo("T4", task_name="Blip"),
]


def _trade_labels(word, *groups):
    """The readings of ``word`` on the trade schedule with a company's lexicon of ``groups``."""
    schedule = snap(TRADE_TASKS)
    nodes = tree(schedule)
    vocabulary = query.vocabulary(schedule, nodes, lexicon_from_groups(groups))
    return [reading.label for slot in query.propose(word, vocabulary, nodes).slots for reading in slot.readings]


@pytest.mark.parametrize(
    ("word", "groups", "labels"),
    [
        ("électricité", [], ['Name contains "electrical"']),
        ("électricité", [["électricité", "CFO"]], ['Name contains "cfo"', 'Name contains "electrical"']),
        ("machin", [["machin", "Zorg"], ["machins", "Blip"]], ['Name contains "zorg"', 'Name contains "blip"']),
        ("électricité", [["électricité", "electrical"]], ['Name contains "electrical"']),
        ("bidule", [], []),
    ],
)
def test_a_company_group_adds_to_the_built_in_words_and_comes_first(word, groups, labels):
    assert _trade_labels(word, *groups) == labels


def test_a_group_on_a_built_in_word_takes_no_reading_away():
    held = [word for word, others in GLOSSARY.items() if "electrical" in others]
    assert held
    for word in held:
        assert set(_trade_labels(word)) <= set(_trade_labels(word, [word, "Zorg"])), word


def _floors(electrical_codes=("ELE", "ELE")):
    """Two data halls, each with a ground floor and an electrical branch: T1 under the first, T2 under the second."""
    nodes = [
        *ROOT_WBS,
        _node("20", "10", "DH1", "Data Hall 1"),
        _node("30", "10", "DH2", "Data Hall 2"),
        _node("21", "20", "L1", "Ground floor"),
        _node("31", "30", "L1", "Ground floor"),
        _node("22", "21", electrical_codes[0], "Electrical"),
        _node("32", "31", electrical_codes[1], "Electrical"),
    ]
    return snap([todo("T1", wbs_id="22"), todo("T2", wbs_id="32")], wbs=nodes)


def test_branches_under_parents_of_the_same_name_are_each_offered():
    update = _floors()
    asked, population = _ask(update, "electrical")
    first, second = "WBS: Data Hall 1 › Ground floor › Electrical", "WBS: Data Hall 2 › Ground floor › Electrical"
    assert _readings(asked, "electrical") == ["WBS: Electrical (2 branches)", first, second]
    assert _tasks(asked, population, electrical=first) == "T1"
    assert _tasks(asked, population, electrical=second) == "T2"
    assert _readings(_ask(update, "ground floor")[0], "ground floor") == [
        "WBS: Ground floor (2 branches)",
        "WBS: Data Hall 1 › Ground floor",
        "WBS: Data Hall 2 › Ground floor",
    ]


def test_siblings_of_one_name_are_told_apart_by_their_code():
    nodes = [*ROOT_WBS, _node("20", "10", "Z", "Zone")]
    nodes += [_node("21", "20", "E1", "Electrical"), _node("22", "20", "E2", "Electrical")]
    update = snap([todo("T1", wbs_id="21"), todo("T2", wbs_id="22")], wbs=nodes)
    assert _readings(_ask(update, "electrical")[0], "electrical") == [
        "WBS: Electrical (2 branches)",
        "WBS: Zone › Electrical (Z.E1)",
        "WBS: Zone › Electrical (Z.E2)",
    ]


@pytest.mark.parametrize("seed", range(5))
def test_every_branch_of_a_name_can_be_picked_alone(seed):
    """A tree of depth 3 whose names are drawn from two words: one reading per node of the name typed."""
    draw = random.Random(seed)
    nodes, above = [*ROOT_WBS], ["10"]
    for depth in range(3):
        ids = [f"{depth}{parent}-{child}" for parent in above for child in range(3)]
        for wbs_id in ids:
            parent = wbs_id[1:].rsplit("-", 1)[0]
            nodes.append(_node(wbs_id, parent, wbs_id, draw.choice(["Pumps", "Valves"])))
        above = ids
    update = snap([todo("T1", wbs_id=above[0])], wbs=nodes)
    alone = [label for label in _readings(_ask(update, "pumps")[0], "pumps") if "›" in label or "top level" in label]
    assert len(alone) == len({*alone}) == sum(node["wbs_name"] == "Pumps" for node in nodes[1:])


def test_parents_that_go_round_do_not_hold_the_sentence():
    update = _floors()
    nodes = tree(update)
    loop = {"20": "22", "30": "32"}  # each data hall under its own electrical branch
    nodes["parent"] = [
        loop.get(wbs_id, parent) for wbs_id, parent in zip(nodes["wbs_id"], nodes["parent"], strict=True)
    ]
    asked = query.propose("electrical", query.vocabulary(update, nodes), nodes)
    assert len(_readings(asked, "electrical")) == 3


def test_each_part_of_a_sentence_is_read_once_for_all_the_lists(update, monkeypatch):
    read_again = Counter()

    def counted(kind, read):
        def atom(rows, value, context):
            read_again[kind, value] += 1
            return read(rows, value, context)

        return atom

    for kind, read in funnel.ATOMS.items():
        monkeypatch.setitem(funnel.ATOMS, kind, counted(kind, read))
    asked, population = _ask(update, "electrical or civil works or commissioning")
    picks = query.likeliest(asked, population)
    for slot in asked.slots:
        query.counts(asked, slot, picks, population)
    assert read_again and set(read_again.values()) == {1}


def test_two_sets_of_rows_of_one_update_each_give_their_own_counts(update):
    asked, population = _ask(update, "electrical or civil works")
    first_rows = replace(population, tasks=update.activities[update.activities["task_code"] == "B1"])
    picks = {slot.at: slot.readings[0].label for slot in asked.slots}
    slot = asked.slots[0]
    every_row = query.counts(asked, slot, picks, population)[picks[slot.at]]
    one_row = query.counts(asked, slot, picks, first_rows)[picks[slot.at]]
    assert (every_row, one_row) == (4, 1)  # B1 B2 C1 C2; B1
