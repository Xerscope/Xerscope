"""Ask offers sets of filters, never one reading forced (analysis/ask/proposals.py).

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

import pytest
from xerkit import ROOT_WBS, snap, todo

from xerscope.analysis import query
from xerscope.analysis.wbs import tree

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


def _ask(update, sentence, answers=None):
    nodes = tree(update)
    vocabulary = query.vocabulary(update, nodes)
    return query.propose(sentence, vocabulary, update.activities, update, nodes, answers=answers or {})


def _sets(asked):
    """{the filters' labels: the tasks they give}, in the order offered."""
    return {offer.labels: "".join(sorted(offer.funnel.rows["task_code"])) for offer in asked.offers}


COMMISSIONING_IN_MAY = {
    ("WBS: Commissioning (2 branches)", "Start 01/05/2026–31/05/2026"): "A1A2",
    ("Phase: Commissioning", "Start 01/05/2026–31/05/2026"): "A1A2",
    ('Name contains "commissioning"', "Start 01/05/2026–31/05/2026"): "C2",
    ("WBS: Commissioning (2 branches)", "Active 01/05/2026–31/05/2026"): "A1A2A3",
}


def test_a_name_and_a_month_offer_each_set_of_filters_they_may_mean(update):
    offered = _sets(_ask(update, "je veux voir tout le commissioning du mois de mai"))
    assert next(iter(offered)) == ("WBS: Commissioning (2 branches)", "Start 01/05/2026–31/05/2026")
    assert COMMISSIONING_IN_MAY.items() <= offered.items()


def test_french_and_english_ask_the_same_filters_of_an_english_schedule(update):
    french = _sets(_ask(update, "je veux voir la mise en service du mois de mai"))
    english = _sets(_ask(update, "show me all the commissioning in May"))
    assert french == english
    assert COMMISSIONING_IN_MAY.items() <= english.items()


def test_a_french_plural_finds_the_english_branch(update):
    offered = _sets(_ask(update, "les travaux électriques qui commencent en juin"))
    assert next(iter(offered.items())) == (
        ('WBS name contains "electrical" (2 branches)', "Start 01/06/2026–30/06/2026"),
        "B2",
    )


@pytest.mark.parametrize("sentence", ["les starts du commissioning en mai", "commissioning starts in May"])
def test_the_date_said_is_the_only_one_offered(update, sentence):
    offered = _sets(_ask(update, sentence))
    assert {labels[-1].split()[0] for labels in offered} == {"Start"}


def test_two_names_narrow_each_other_instead_of_adding_up(update):
    # the electrical work OF data hall 2, not data hall 2 or any electrical work
    offered = _sets(_ask(update, "électricité data hall 2"))
    assert next(iter(offered.values())) == "B2"


def test_two_branches_joined_by_and_add_up(update):
    offered = _sets(_ask(update, "civil works and commissioning"))
    assert next(iter(offered.values())) == "A1A2A3C1C2"


def test_a_name_close_to_a_word_is_asked_never_applied(update):
    asked = _ask(update, "commisionning en mai")
    assert asked.offers == ()
    assert asked.question.word == "commisionning"
    assert "commissioning" in asked.question.options
    offered = _sets(_ask(update, "commisionning en mai", {"commisionning": "commissioning"}))
    assert COMMISSIONING_IN_MAY.items() <= offered.items()


def test_a_name_held_by_several_branches_asks_which_one(update):
    asked = _ask(update, "commissioning en mai")
    assert asked.question.word == "commissioning"
    assert {"Data Hall 1 › Commissioning", "Data Hall 2 › Commissioning"} <= set(asked.question.options)
    answered = _ask(update, "commissioning en mai", {"commissioning": "Data Hall 2 › Commissioning"})
    assert answered.question is None
    offered = _sets(answered)
    assert next(iter(offered.items())) == (
        ("WBS: Data Hall 2 › Commissioning", "Start 01/05/2026–31/05/2026"),
        "A2",
    )


def test_a_word_nothing_holds_is_named_and_no_task_set_is_passed_for_it(update):
    asked = _ask(update, "ascenseurs en mai")
    assert asked.unread == ("ascenseurs",)
    assert asked.offers == ()


def test_a_set_of_filters_that_gives_no_task_is_not_offered(update):
    # in April, A3 alone starts, then is under way: no task coded Commissioning, none of that name
    assert set(_sets(_ask(update, "commissioning in April")).values()) == {"A3"}


def test_a_period_without_any_task_offers_the_names_whenever_they_run(update):
    offered = _sets(_ask(update, "commissioning in September"))
    assert next(iter(offered.items())) == (("WBS: Commissioning (2 branches)",), "A1A2A3")
    assert all(len(labels) == 1 for labels in offered)


def test_each_filter_is_a_step_of_the_funnel(update):
    offer = _ask(update, "commissioning en mai").offers[0]
    assert tuple(step.label for step in offer.funnel.steps) == offer.labels
    assert [step.left for step in offer.funnel.steps] == [3, 2]
    assert offer.funnel.start == len(TASKS)


def test_what_the_grammar_says_stays_in_every_set(update):
    offered = _sets(_ask(update, "not started commissioning in May"))
    assert offered
    assert all("Not started" in labels for labels in offered)


def test_a_question_in_plain_words_leaves_nothing_unread(update):
    asked = _ask(update, "what starts in data hall 2 next month")
    assert asked.unread == ()
    assert next(iter(_sets(asked).items())) == (("WBS: Data Hall 2", "Start 01/05/2026–31/05/2026"), "A2")


def test_a_singular_and_its_plural_are_one_filter(update):
    assert len(_ask(update, "essais du data hall 1").offers) == 1


@pytest.mark.parametrize(("halls", "asked"), [(6, True), (7, False)])
def test_which_branch_is_asked_only_when_every_one_can_be_listed(halls, asked):
    nodes = [_node(f"H{n}", "10", f"DH{n}", f"Data Hall {n}") for n in range(1, halls + 1)]
    nodes += [_node(f"C{n}", f"H{n}", "COM", "Commissioning") for n in range(1, halls + 1)]
    task = _task("A1", "Test", "C1", "2026-05-04", "2026-05-08")
    question = _ask(snap([task], wbs=[*ROOT_WBS, *nodes], data_date="2026-04-01 08:00"), "commissioning").question
    assert (question is not None and len(question.options) == halls) is asked


def test_a_filter_taken_off_leaves_the_others_applied(update):
    offer = _ask(update, "commissioning en mai").offers[0]
    left = query.kept(offer, {"Start 01/05/2026–31/05/2026"}, update.activities, update, tree(update))
    assert [step.label for step in left.steps] == ["WBS: Commissioning (2 branches)"]
    assert "".join(sorted(left.rows["task_code"])) == "A1A2A3"


@pytest.mark.parametrize(("sentence", "named"), [("LOE en mai", True), ("commissioning en mai", False)])
def test_a_sentence_naming_level_of_effort_is_known_before_the_page_hides_it(sentence, named):
    effort = {**_task("L1", "Management", "40", "2026-05-04", "2026-05-08"), "task_type": "TT_LOE"}
    update = snap([*TASKS, effort], wbs=NODES, data_date="2026-04-01 08:00")
    assert query.names_level_of_effort(sentence, query.vocabulary(update, tree(update))) is named
