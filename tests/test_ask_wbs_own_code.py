"""A WBS code typed as P6 shows it in its row ("ELE", Oracle's PROJWBS.wbs_short_name, "WBS Code") keeps the tasks
of the branches that carry it.

Two data halls, each with a ground floor (L1) holding an electrical branch (ELE); commissioning (COM) under the first.
T1 under DH1.L1.ELE, T2 under DH2.L1.ELE, T3 under DH1.COM, T4 under DH1.L1. Expected sets counted by hand.
"""

import pytest
from askkit import kept, read
from xerkit import ROOT_WBS, snap, todo

from xerscope.analysis import query
from xerscope.analysis.schedule.wbs import tree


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
    _node("30", "10", "DH2", "Data Hall 2"),
    _node("21", "20", "L1", "Ground floor"),
    _node("31", "30", "L1", "Ground floor"),
    _node("22", "21", "ELE", "Electrical"),
    _node("32", "31", "ELE", "Electrical"),
    _node("23", "20", "COM", "Commissioning"),
]
TASKS = [todo(code, wbs_id=wbs_id) for code, wbs_id in (("T1", "22"), ("T2", "32"), ("T3", "23"), ("T4", "21"))]
EVERY = {"T1", "T2", "T3", "T4"}


def _update(nodes=NODES, tasks=TASKS):
    return snap(tasks, wbs=nodes)


def _readings(sentence, update):
    nodes = tree(update)
    asked = query.propose(sentence, query.vocabulary(update, nodes), nodes)
    return {reading.label: reading for slot in asked.slots for reading in slot.readings}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("ELE", {"T1", "T2"}),
        ("L1", {"T1", "T2", "T4"}),
        ("COM", {"T3"}),
        ("critical ELE", {"T1", "T2"}),
        ("DH1.L1.ELE", {"T1"}),
        ("DH1", {"T1", "T3", "T4"}),
    ],
)
def test_a_code_as_p6_shows_it_keeps_its_branches(sentence, tasks):
    update = _update()
    assert kept(sentence, update, tasks=update.activities.assign(category="Critical")) == tasks


@pytest.mark.oracle("property")
def test_the_union_of_the_branches_is_offered_first_then_each_alone():
    assert list(_readings("ELE", _update())) == [
        'WBS code "ele" (2 branches)',
        "WBS: Data Hall 1 › Ground floor › Electrical",
        "WBS: Data Hall 2 › Ground floor › Electrical",
    ]


@pytest.mark.oracle("property")
def test_one_code_under_two_names_keeps_both():
    update = _update([*NODES, _node("33", "30", "COM", "Communication rooms")], [*TASKS, todo("T5", wbs_id="33")])
    assert kept("COM", update) == {"T3", "T5"}
    assert list(_readings("COM", update)) == [
        'WBS code "com" (2 branches)',
        "WBS: Data Hall 1 › Commissioning",
        "WBS: Data Hall 2 › Communication rooms",
    ]


@pytest.mark.oracle("property")
def test_a_part_of_a_code_is_not_that_code():
    update = _update()
    nodes = tree(update)
    assert read("EL", query.vocabulary(update, nodes), nodes).unread == ("el",)


@pytest.mark.oracle("property")
def test_a_file_without_a_wbs_is_asked_as_before():
    update = snap([todo("T1", task_name="Cable")], wbs=())
    assert query.vocabulary(update).wbs_codes == {}
    assert kept("cable", update) == {"T1"}
    assert read("ele", query.vocabulary(update)).unread == ("ele",)
