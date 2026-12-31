"""A sentence that says "not" another way keeps the tasks of its plain synonym, and names no word.

Nine tasks, status date 2 March 2026: T02, T05, T12, T20 and T31 to do, linked T02 -> T05 -> T12 finish-start; DONE1
complete; ACT1 in progress; L1 a level of effort to do; M1 a finish milestone to do. No constraint. Every expected
set is read by hand on that list.
"""

import pytest
from askkit import funnel, kept, read
from xerkit import ROOT_WBS, done, snap, todo

from xerscope.analysis import query
from xerscope.analysis.schedule.wbs import tree

pytestmark = pytest.mark.oracle("property")


def _day(code, day):
    return todo(code, early_start_date=f"{day} 08:00", early_end_date=f"{day} 17:00")


TASKS = [
    _day("T02", "2026-03-02"),
    _day("T05", "2026-03-05"),
    _day("T12", "2026-03-12"),
    _day("T20", "2026-03-20"),
    _day("T31", "2026-04-10"),
    done("DONE1"),
    todo("ACT1", status_code="TK_Active", act_start_date="2026-02-23 08:00"),
    todo("L1", task_type="TT_LOE", early_start_date="2026-03-02 08:00", early_end_date="2026-05-02 17:00"),
    todo("M1", task_type="TT_FinMile", early_end_date="2026-05-02 17:00"),
]
EVERY = {task["task_code"] for task in TASKS}
LINKS = [("T02", "T05", "PR_FS", 0), ("T05", "T12", "PR_FS", 0)]
NOT_STARTED = EVERY - {"DONE1", "ACT1"}


@pytest.fixture(scope="module")
def update():
    return snap(TASKS, LINKS, data_date="2026-03-02 08:00")


@pytest.mark.parametrize(
    ("sentences", "tasks"),
    [
        (["sans successeur", "sans aucun successeur", "without any successor"], EVERY - {"T02", "T05"}),
        (["sans prédécesseur", "sans aucun prédécesseur"], EVERY - {"T05", "T12"}),
        (["sans contrainte", "sans aucune contrainte"], EVERY),
        (
            [
                "not started",
                "not yet started",
                "hasn't started",
                "hasn’t started",
                "tasks that haven't started",
                "has not started",
                "has not been started",
                "pas encore commencé",
                "pas encore démarrée",
                "pas encore commencées",
            ],
            NOT_STARTED,
        ),
        (
            [
                "not complete",
                "isn't finished",
                "tasks that aren't complete",
                "n'est pas terminé",
                "pas encore terminé",
                "not yet complete",
            ],
            EVERY - {"DONE1"},
        ),
        (
            ["not milestones", "all but milestones", "everything but milestones", "all tasks but milestones"],
            EVERY - {"M1"},
        ),
        (["not LOE", "everything but LOE", "all activities but LOE", "tous sauf LOE"], EVERY - {"L1"}),
        (["pas non critique", "critique"], EVERY - {"DONE1"}),
    ],
)
def test_every_way_to_say_it_keeps_the_same_tasks(update, sentences, tasks):
    rows = update.activities.assign(category=["Critical"] * len(TASKS))
    rows.loc[rows["task_code"] == "DONE1", "category"] = "Complete"
    vocabulary = query.vocabulary(update, tree(update))
    for sentence in sentences:
        assert set(funnel(sentence, update, tasks=rows).rows["task_code"]) == tasks, sentence
        assert read(sentence, vocabulary, tree(update)).unread == (), sentence


def test_but_between_two_filters_still_joins_them(update):
    rows = update.activities.assign(category="Critical")
    joined = [
        set(funnel(f"critical {word} not started", update, tasks=rows).rows["task_code"]) for word in ("but", "and")
    ]
    assert joined == [NOT_STARTED, NOT_STARTED]


@pytest.mark.parametrize("verb", ["DO", "had", "has", "does"])
def test_a_wbs_code_spelt_like_an_auxiliary_is_still_looked_up(verb):
    """A word written around names filters nothing only when the file holds nothing of that spelling."""
    node = {
        "wbs_id": "20",
        "proj_id": "1",
        "parent_wbs_id": "10",
        "wbs_short_name": verb.upper(),
        "wbs_name": "Doors",
        "proj_node_flag": "N",
    }
    update = snap([todo("A", wbs_id="20"), todo("B")], wbs=[*ROOT_WBS, node])
    assert kept(verb, update) == {"A"}
    assert kept(f"wbs {verb}", update) == {"A"}
