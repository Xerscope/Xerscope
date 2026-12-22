"""The logic explorer: the activities around one activity, what changed on them, and how they are placed.

Expected values are read off the hand-made networks below; the wording of a change is the changelog's
(tests/test_weekly.py), a driving link's flag the recalculation's (tests/test_driving.py).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
from xerkit import hours, snap, todo

from xerscope.analysis.changelog import changelog, links_compared
from xerscope.analysis.logic_graph import COLUMN_MAX, LogicGraph, links_with_driving, logic_graph
from xerscope.viz import logic_graph as graph_module
from xerscope.viz import logic_graph_assets, logic_graph_data

FIRST, SECOND = "2026-03-02 08:00", "2026-03-09 08:00"


def _graph(old, new, task_code: str, depth: int = 1, driving_only: bool = False) -> LogicGraph:
    return logic_graph(old, new, links_with_driving(old, new), changelog(old, new), task_code, depth, driving_only)


def _payload(graph: LogicGraph) -> dict:
    return logic_graph_data(graph.nodes, graph.links, graph.changes, graph.hidden, "02 Mar 2026")


@pytest.fixture(scope="module")
def two_updates():
    """A -> B -> C, D -> B; then D and its link are deleted, E is added after B, and B -> C goes from FS to
    SS with 2 days of lag. A is 40 h, the others 8 h."""
    tasks = {code: todo(code, **hours(40 if code == "A" else 8)) for code in "ABCDE"}
    old = snap([tasks[code] for code in "ABCD"], [("A", "B", "FS", 0), ("B", "C", "FS", 0), ("D", "B", "FS", 0)],
               data_date=FIRST)  # fmt: skip
    new = snap([tasks[code] for code in "ABCE"], [("A", "B", "FS", 0), ("B", "C", "SS", 16), ("B", "E", "FS", 0)],
               data_date=SECOND)  # fmt: skip
    return old, new


@pytest.mark.oracle("property")
def test_links_compared_words_each_pair_as_the_changelog(two_updates):
    links = links_compared(*two_updates)
    assert links.values.tolist() == [
        ["A", "B", "FS", "FS", ""],
        ["B", "C", "FS", "SS+2d", "type changed"],
        ["B", "E", "", "FS", "added"],
        ["D", "B", "FS", "", "deleted"],
    ]
    log = changelog(*two_updates)
    logged = log[log["category"] == "Relationships"]
    changed = links[links["change"] != ""]
    assert sorted(zip(logged["field"], logged["change"], logged["before"], logged["after"], strict=True)) == [
        (f"{link.pred_code} → {link.succ_code}", link.change, link.before, link.after) for link in changed.itertuples()
    ]


@pytest.mark.oracle("property")
def test_the_graph_holds_the_logic_of_both_updates(two_updates):
    """The deleted task and its link are still there, beside the added ones."""
    graph = _graph(*two_updates, "B")
    nodes = graph.nodes.set_index("task_code")
    assert nodes["level"].to_dict() == {"B": 0, "A": -1, "D": -1, "C": 1, "E": 1}
    assert nodes.loc["D", "state"] == "deleted" and nodes.loc["E", "state"] == "added"
    assert nodes.loc["D", "task_name"] == two_updates[0].by_code.loc["D", "task_name"]
    assert len(graph.links) == 4 and not graph.hidden


@pytest.mark.oracle("property")
def test_an_update_compared_with_itself_has_no_change(two_updates):
    _, new = two_updates
    graph = _graph(new, new, "B")
    assert set(graph.nodes["state"]) == {"unchanged"} and set(graph.links["change"]) == {""}
    assert graph.changes.empty


@pytest.mark.oracle("property")
def test_driving_only_follows_a_link_driving_in_either_update():
    """A (40 h) drives B, D (8 h) does not. In the second update A is cut to 8 h and D grows to 40 h: the
    roles are exchanged, so both links are followed; compared with itself, the first keeps A alone."""
    links = [("A", "B", "FS", 0), ("D", "B", "FS", 0)]
    old = snap([todo("A", **hours(40)), todo("B", **hours(8)), todo("D", **hours(8))], links, data_date=FIRST)
    new = snap([todo("A", **hours(8)), todo("B", **hours(8)), todo("D", **hours(40))], links, data_date=FIRST)
    assert set(_graph(old, old, "B", driving_only=True).nodes["task_code"]) == {"B", "A"}
    graph = _graph(old, new, "B", driving_only=True)
    assert set(graph.nodes["task_code"]) == {"B", "A", "D"}
    sent = {link["from"]: (link["driving"], link["drivingChange"]) for link in _payload(graph)["links"]}
    assert sent == {"A": (False, "no longer driving"), "D": (True, "now driving")}


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("depth", "expected"), [(1, {"B": 0, "A": -1, "C": 1}), (2, {"B": 0, "A": -1, "C": 1, "D": 2})]
)
def test_levels_and_a_task_linked_twice(depth, expected):
    """A -> B -> C -> D and A -> C: C stays at level 1, A is not also a second-level neighbour through C."""
    links = [("A", "B", "FS", 0), ("B", "C", "FS", 0), ("C", "D", "FS", 0), ("A", "C", "FS", 0)]
    update = snap([todo(code, **hours(8)) for code in "ABCD"], links)
    graph = _graph(update, update, "B", depth)
    assert dict(zip(graph.nodes["task_code"], graph.nodes["level"], strict=True)) == expected
    assert ("A", "C") in set(zip(graph.links["pred_code"], graph.links["succ_code"], strict=True))


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("extra", "hidden"), [(0, {}), (1, {1: 1})])
def test_a_crowded_level_keeps_the_changed_tasks_and_counts_the_others(extra, hidden):
    """A hub with COLUMN_MAX successors draws them all; one more and one is left out, not the renamed one,
    though it is the last by Activity ID."""
    codes = [f"S{index:02d}" for index in range(COLUMN_MAX + extra)]
    links = [("H", code, "FS", 0) for code in codes]
    old = snap([todo(code, **hours(8)) for code in ["H", *codes]], links)
    new = snap([todo(code, **hours(16 if code == codes[-1] else 8)) for code in ["H", *codes]], links)
    graph = _graph(old, new, "H")
    assert (graph.nodes["level"] == 1).sum() == COLUMN_MAX
    assert codes[-1] in set(graph.nodes["task_code"]) and graph.hidden == hidden


@pytest.mark.oracle("property")
def test_payload_places_words_and_signs_the_changes(two_updates):
    """One column per level left to right; B, which starts a week later in the second update, reads a loss
    on its finish; the links carry their sign and both texts when changed."""
    payload = _payload(_graph(*two_updates, "B"))
    cards = {card["code"]: card for card in payload["nodes"]}
    assert cards["A"]["x"] == cards["D"]["x"] < cards["B"]["x"] < cards["C"]["x"] == cards["E"]["x"]
    assert cards["B"]["y"] == (cards["A"]["y"] + cards["D"]["y"]) / 2  # centred
    assert [column["title"] for column in payload["columns"]] == ["Predecessors", "Task", "Successors"]
    labels = {(link["from"], link["to"]): (link["state"], link["label"]) for link in payload["links"]}
    assert labels == {
        ("A", "B"): ("unchanged", "FS"),
        ("B", "C"): ("changed", "FS → SS+2d"),
        ("B", "E"): ("added", "+ FS"),
        ("D", "B"): ("deleted", "− FS"),
    }


@pytest.mark.oracle("property")
def test_a_later_finish_reads_as_a_loss_and_comes_first():
    """A 8 h becomes 24 h: B, after it, finishes 2 working days later (8 h a day), written -2 wd, and loses
    80 - 64 = 16 h of float; its start, which moved with its finish, comes last."""
    links = [("A", "B", "FS", 0)]
    old = snap([todo("A", early_start_date="2026-03-02 08:00", early_end_date="2026-03-02 17:00", **hours(8)),
                todo("B", early_start_date="2026-03-03 08:00", early_end_date="2026-03-03 17:00",
                     total_float_hr_cnt=80, **hours(8))],
               links)  # fmt: skip
    new = snap([todo("A", early_start_date="2026-03-02 08:00", early_end_date="2026-03-04 17:00", **hours(24)),
                todo("B", early_start_date="2026-03-05 08:00", early_end_date="2026-03-05 17:00",
                     total_float_hr_cnt=64, **hours(8))],
               links)  # fmt: skip
    cards = {card["code"]: card for card in _payload(_graph(old, new, "A"))["nodes"]}
    assert cards["B"]["changes"][0] == {
        "text": "finish -2 wd",
        "detail": "2026-03-03 17:00 → 2026-03-05 17:00",
        "tone": "loss",
    }
    assert [line["text"] for line in cards["B"]["changes"]] == ["finish -2 wd", "total float -2 wd", "start -2 wd"]


@pytest.mark.oracle("property")
def test_payload_is_plain_json_and_keeps_a_hostile_name_as_text():
    hostile = "<img src=x onerror=alert(1)>"
    update = snap([todo("A", task_name=hostile, **hours(8)), todo("B", **hours(8))], [("A", "B", "FS", 0)])
    sent = json.loads(json.dumps(_payload(_graph(update, update, "B")), allow_nan=False))
    assert hostile in [node["name"] for node in sent["nodes"]]


@pytest.mark.oracle("property")
def test_script_never_parses_text_as_html_nor_calls_out():
    script = (Path(graph_module.__file__).parent / "logic_graph.js").read_text(encoding="utf-8")
    banned = r"innerHTML|outerHTML|insertAdjacent|document\.write|eval\(|Function\(|fetch\(|XMLHttpRequest|WebSocket"
    assert not re.search(banned + r"|sendBeacon|import\(|DOMParser|setAttribute\(\"on|javascript:|innerText", script)
    assert script.count(".textContent =") == 1
    assert "<img" not in "".join(logic_graph_assets().values())


@pytest.mark.oracle("property")
def test_a_task_of_another_project_has_no_value():
    """``[ext]`` neighbours are in neither update's tasks: a card with the ID alone."""
    update = snap([todo("B", **hours(8))])
    links = pd.DataFrame(
        [("[ext] X", "B", "FS", "FS", "", None, None)],
        columns=["pred_code", "succ_code", "before", "after", "change", "driving_before", "driving"],
    )
    graph = logic_graph(update, update, links, changelog(update, update), "B")
    card = next(card for card in _payload(graph)["nodes"] if card["code"] == "[ext] X")
    assert (card["state"], card["facts"], card["category"]) == ("external", "", None)
