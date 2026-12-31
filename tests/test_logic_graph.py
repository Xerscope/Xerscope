"""The logic explorer: the activities around one activity, what changed on them, and how they are placed.

Expected values are read off the hand-made networks below; the wording of a change is the changelog's
(tests/test_weekly.py), a driving link's flag the recalculation's (tests/test_driving.py).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pandas as pd
import pytest
from xerkit import hours, snap, todo

from xerscope.analysis.updates.changelog import changelog, links_compared
from xerscope.analysis.updates.logic_graph import LogicGraph, links_with_driving, logic_graph
from xerscope.viz import logic_graph_assets, logic_graph_data

FIRST, SECOND = "2026-03-02 08:00", "2026-03-09 08:00"


def _graph(old, new, task_code: str, depth: int = 1, driving_only: bool = False) -> LogicGraph:
    return logic_graph(old, new, links_with_driving(old, new), changelog(old, new), task_code, depth, driving_only)


def _payload(graph: LogicGraph) -> dict:
    return logic_graph_data(graph.nodes, graph.links, graph.changes, "02 Mar 2026")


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
    assert len(graph.links) == 4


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
@pytest.mark.parametrize("side", ["before", "after"])
@pytest.mark.parametrize("count", [1, 12, 13, 80])
def test_every_neighbour_is_drawn_however_many_there_are(side, count):
    """A hub with ``count`` predecessors, or successors, shows them all at the first level: 12 used to be the
    most (13 is one past it), and the planner read a part of the logic as the whole. The one that changed
    comes first though it is the last by Task ID, and the column says how many it holds."""
    codes = [f"S{index:02d}" for index in range(count)]
    links = [(code, "H", "FS", 0) if side == "before" else ("H", code, "FS", 0) for code in codes]
    old = snap([todo(code, **hours(8)) for code in ["H", *codes]], links)
    new = snap([todo(code, **hours(16 if code == codes[-1] else 8)) for code in ["H", *codes]], links)
    graph = _graph(old, new, "H")
    level, title = (-1, "Predecessors") if side == "before" else (1, "Successors")
    drawn = graph.nodes.loc[graph.nodes["level"] == level, "task_code"].tolist()
    assert sorted(drawn) == codes and drawn[0] == codes[-1]
    payload = _payload(graph)
    assert len(payload["nodes"]) == count + 1 and len(payload["links"]) == count
    assert f"{title}, {count}" in [column["title"] for column in payload["columns"]]


def _overlaps(cards: list[dict], width: int, height: int) -> int:
    return sum(
        abs(one["x"] - other["x"]) < width and abs(one["y"] - other["y"]) < height
        for index, one in enumerate(cards)
        for other in cards[:index]
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("count", "folds"), [(12, 1), (13, 2), (80, 7)])
def test_a_crowded_level_is_folded_beside_the_task(count, folds):
    """12 cards in a column: 13 predecessors take two, 80 take seven (12 rows). No card covers another, all are
    left of the task, and the first ones are in the column nearest it."""
    codes = [f"P{index:02d}" for index in range(count)]
    update = snap([todo(code, **hours(8)) for code in [*codes, "H"]], [(code, "H", "FS", 0) for code in codes])
    payload = _payload(_graph(update, update, "H"))
    cards = {card["code"]: card for card in payload["nodes"]}
    before = [cards[code] for code in codes]
    assert len({card["x"] for card in before}) == folds
    assert not _overlaps(payload["nodes"], *payload["card"])
    assert max(card["x"] for card in before) == cards["P00"]["x"]
    assert cards["P00"]["x"] + payload["card"][0] < cards["H"]["x"]
    assert max(card["y"] for card in before) + payload["card"][1] <= payload["size"][1]


@pytest.mark.oracle("property")
def test_payload_places_words_and_signs_the_changes(two_updates):
    """One column per level left to right; B, which starts a week later in the second update, reads a loss
    on its finish; the links carry their sign and both texts when changed."""
    payload = _payload(_graph(*two_updates, "B"))
    cards = {card["code"]: card for card in payload["nodes"]}
    assert cards["A"]["x"] == cards["D"]["x"] < cards["B"]["x"] < cards["C"]["x"] == cards["E"]["x"]
    assert cards["B"]["y"] == (cards["A"]["y"] + cards["D"]["y"]) / 2  # centred
    assert [column["title"] for column in payload["columns"]] == ["Predecessors, 2", "Task", "Successors, 2"]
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
    script = logic_graph_assets()["js"]  # the shared parts and its own, as the browser receives them
    banned = r"innerHTML|outerHTML|insertAdjacent|document\.write|eval\(|Function\(|fetch\(|XMLHttpRequest|WebSocket"
    assert not re.search(banned + r"|sendBeacon|import\(|DOMParser|setAttribute\(\"on|javascript:|innerText", script)
    assert script.count(".textContent =") == 1
    assert "<img" not in "".join(logic_graph_assets().values())


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("change", "driving", "sent"),
    [
        ("", True, True),
        ("", False, False),
        ("", None, None),  # links_with_driving: the update cannot be scheduled, or a level of effort's link
        ("deleted", None, None),  # the flag of a deleted link is the older update's
    ],
)
def test_an_unknown_driving_flag_is_not_sent_as_not_driving(change, driving, sent):
    update = snap([todo("A", **hours(8)), todo("B", **hours(8))])
    before, after = (driving, True) if change == "deleted" else (True, driving)
    links = pd.DataFrame(
        [("A", "B", "FS", "FS", change, before, after, {"FS": (before, after, None)})],
        columns=["pred_code", "succ_code", "before", "after", "change", "driving_before", "driving", "by_type"],
    )
    graph = logic_graph(update, update, links, changelog(update, update), "B")
    assert _payload(graph)["links"][0]["driving"] is sent


@pytest.mark.oracle("property")
def test_a_task_of_another_project_has_no_value():
    """``[ext]`` neighbours are in neither update's tasks: a card with the ID alone."""
    update = snap([todo("B", **hours(8))])
    links = pd.DataFrame(
        [("[ext] X", "B", "FS", "FS", "", None, None, {"FS": (None, None, None)})],
        columns=["pred_code", "succ_code", "before", "after", "change", "driving_before", "driving", "by_type"],
    )
    graph = logic_graph(update, update, links, changelog(update, update), "B")
    card = next(card for card in _payload(graph)["nodes"] if card["code"] == "[ext] X")
    assert (card["state"], card["facts"], card["category"]) == ("external", "", None)


@pytest.mark.oracle("property")
def test_each_relationship_of_a_pair_says_whether_it_drives():
    """SS and FF from A (80 h) to B (16 h): FF holds B, SS does not; the pair's line stays a driving one."""
    update = snap([todo("A", **hours(80)), todo("B", **hours(16))], [("A", "B", "SS", 0), ("A", "B", "FF", 0)])
    (link,) = _payload(_graph(update, update, "B"))["links"]
    assert link["types"] == [["FF", True], ["SS", False]] and link["driving"] is True


@pytest.mark.oracle("property")
def test_the_flags_of_a_pair_that_cannot_be_scheduled_are_not_known():
    loop = snap([todo("A"), todo("B")], [("A", "B", "SS", 0), ("A", "B", "FF", 0), ("B", "A", "FS", 0)])
    links = _payload(_graph(loop, loop, "B"))["links"]
    (pair,) = [link for link in links if link["from"] == "A"]
    assert pair["types"] == [["FF", None], ["SS", None]] and pair["driving"] is None


@pytest.mark.oracle("property")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_tooltip_says_which_relationship_of_a_pair_drives():
    script = logic_graph_assets()["js"].split("export default", 1)[0]
    pair = {"from": "A", "to": "B", "label": "FF, SS", "state": "unchanged", "driving": True, "drivingChange": ""}
    pair["types"] = [["FF", True], ["SS", False]]
    read_by_node = script + f"console.log(JSON.stringify(relationshipHelp({json.dumps(pair)}).split('\\n')));"
    printed = subprocess.run(
        ["node", "-"], input=read_by_node, capture_output=True, encoding="utf-8", check=True
    ).stdout
    said = json.loads(printed)
    assert [line.split(":")[0] for line in said[1:]] == ["Finish to Finish", "Driving", "Start to Start", "Not driving"]


FAKE_PAGE = """
const node = () => ({
  dataset: {}, style: {}, attributes: {}, listeners: {}, children: [],
  append(...parts) { this.children.push(...parts); },
  setAttribute(name, value) { this.attributes[name] = value; },
  addEventListener(name, listener) { this.listeners[name] = listener; },
});
globalThis.document = { createElement: node, createElementNS: node };
const words = (part) => [part.textContent || "", ...part.children.map(words)].join(" ");
"""


@pytest.mark.oracle("standard")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_card_that_cannot_be_traced_takes_the_focus_and_does_not_say_click():
    """WCAG 2.2 SC 2.1.1: the card of a deleted or external task holds facts its tooltip shows under the
    keyboard's focus, so it is not ``disabled``; ARIA aria-disabled says it does nothing."""
    script = logic_graph_assets()["js"].split("export default", 1)[0]
    case = """
    const payload = { card: [240, 88], updates: [], links: [], since: "" };
    const read = ["unchanged", "deleted", "external"].map((state) => {
      const task = { code: state, name: "", state, level: 1, x: 0, y: 0, strip: [], changes: [] };
      let clicks = 0;
      const card = taskCard(task, payload, () => { clicks += 1; });
      card.listeners.click();
      const help = cardTip(task, payload).map(words).join(" ");
      return [Boolean(card.disabled), card.attributes["aria-disabled"] || "", clicks, help.includes(TRACE_HELP.card)];
    });
    console.log(JSON.stringify(read));
    """
    printed = subprocess.run(
        ["node", "-"], input=FAKE_PAGE + script + case, capture_output=True, encoding="utf-8", check=True
    ).stdout
    assert json.loads(printed) == [[False, "", 1, True], [False, "true", 0, False], [False, "true", 0, False]]
