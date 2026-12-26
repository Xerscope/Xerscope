"""Trace Logic's history: one task from update to update, and which updates changed each of its neighbours.

Three hand-made updates of A -> B, a week apart, on the Mon-Fri 8 h calendar (C8). Expected values are
counted by hand below; a finish that goes later reads negative, as in the changelog.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import hours, snap, todo

from xerscope.analysis.updates.logic_history import ABSENT, CHANGED, FIRST, SAME, change_by_update, task_by_update
from xerscope.store import SnapshotStore
from xerscope.viz import logic_graph_data
from xerscope.viz.logic_graph import _task_columns


def _b(finish: str, float_hr: int) -> dict:
    return todo(
        "B", early_start_date="2026-03-09 08:00", early_end_date=finish, total_float_hr_cnt=float_hr, **hours(8)
    )


@pytest.fixture(scope="module")
def store() -> SnapshotStore:
    """Update 1: A -> B (FS), B finishes Mon 9 March, 16 h of float.
    Update 2: nothing moves on B; C is added, with no link.
    Update 3: B finishes Wed 11 March (2 working days later), 0 h of float; A -> B becomes SS, and C -> B
    is added."""
    a = todo("A", **hours(8))
    c = todo("C", **hours(8))
    first = snap([a, _b("2026-03-09 17:00", 16)], [("A", "B", "FS", 0)], data_date="2026-03-02 08:00")
    second = snap([a, _b("2026-03-09 17:00", 16), c], [("A", "B", "FS", 0)], data_date="2026-03-09 08:00")
    third = snap(
        [a, _b("2026-03-11 17:00", 0), c], [("A", "B", "SS", 0), ("C", "B", "FS", 0)], data_date="2026-03-16 08:00"
    )
    return SnapshotStore([first, second, third])


@pytest.mark.oracle("property")
def test_a_task_reads_first_same_then_changed(store):
    """B: first update, then identical, then its finish, its float and its links change.
    A: its link to B changes type in update 3 (FS, then SS). C: absent, first, then linked."""
    states = change_by_update(store, ["A", "B", "C", "Z"])
    assert states["B"] == [FIRST, SAME, CHANGED]
    assert states["A"] == [FIRST, SAME, CHANGED]
    assert states["C"] == [ABSENT, FIRST, CHANGED]
    assert states["Z"] == [ABSENT, ABSENT, ABSENT]  # in no update


@pytest.mark.oracle("property")
def test_finish_variance_is_counted_in_working_days_and_a_later_finish_is_negative(store):
    """Mon 9 March 17:00 -> Wed 11 March 17:00 on C8 = 2 working days later = -2; the float goes from
    16 h / 8 = 2 wd to 0."""
    by_update = task_by_update(store, "B")
    assert by_update["snapshot_idx"].tolist() == [0, 1, 2]
    assert pd.isna(by_update["finish_variance_wd"].iloc[0])  # nothing before the first update
    assert by_update["finish_variance_wd"].tolist()[1:] == [0.0, -2.0]
    assert by_update["total_float_d"].tolist() == [2.0, 2.0, 0.0]


@pytest.mark.oracle("property")
def test_links_are_counted_against_the_update_before(store):
    """Update 3, on B: A -> B goes from FS to SS, one relationship changed as in the Gantt and the changelog
    (the key is the pair, not its type); C -> B FS is new: 1 added, 0 deleted, 1 changed."""
    by_update = task_by_update(store, "B")
    counts = by_update[["links_added", "links_deleted", "links_changed"]]
    assert counts.iloc[1].tolist() == [0, 0, 0]
    assert counts.iloc[2].tolist() == [1, 0, 1]


@pytest.mark.oracle("property")
def test_the_changes_of_an_update_are_those_the_changelog_writes(store):
    """Each count can be opened: the pair, its relationships before and after, and the changelog's word."""
    detail = task_by_update(store, "B")["link_changes"]
    assert detail.iloc[0] == detail.iloc[1] == []
    assert [tuple(change) for change in detail.iloc[2]] == [
        ("A", "B", "FS", "SS", "type changed"),
        ("C", "B", "", "FS", "added"),
    ]


@pytest.mark.oracle("property")
def test_one_of_two_links_of_a_pair_deleted_is_one_changed_link():
    """A -> B by FS and SS, then by FS alone: the pair stays linked, so 1 changed, and none deleted."""
    tasks = [todo("A", **hours(8)), todo("B", **hours(8))]
    series = SnapshotStore(
        [
            snap(tasks, [("A", "B", "FS", 0), ("A", "B", "SS", 0)], data_date="2026-03-02 08:00"),
            snap(tasks, [("A", "B", "FS", 0)], data_date="2026-03-09 08:00"),
        ]
    )
    last = task_by_update(series, "A").iloc[-1]
    assert [last["links_added"], last["links_deleted"], last["links_changed"]] == [0, 0, 1]
    assert [(change.before, change.after) for change in last["link_changes"]] == [("FS, SS", "FS")]


@pytest.mark.oracle("property")
def test_a_lag_alone_changed_is_a_changed_link():
    """Same link, 8 h of lag added: 0 added, 0 deleted, 1 changed; and both ends read CHANGED."""
    tasks = [todo("A", **hours(8)), todo("B", **hours(8))]
    series = SnapshotStore(
        [
            snap(tasks, [("A", "B", "FS", 0)], data_date="2026-03-02 08:00"),
            snap(tasks, [("A", "B", "FS", 8)], data_date="2026-03-09 08:00"),
        ]
    )
    last = task_by_update(series, "B").iloc[-1]
    assert [last["links_added"], last["links_deleted"], last["links_changed"]] == [0, 0, 1]
    assert change_by_update(series, ["A", "B"]) == {"A": [FIRST, CHANGED], "B": [FIRST, CHANGED]}


@pytest.mark.oracle("property")
def test_a_task_deleted_then_back_is_first_again():
    """B is in updates 1 and 3 only: absent in 2, and first again in 3 (nothing to compare with)."""
    a, b = todo("A", **hours(8)), todo("B", **hours(8))
    series = SnapshotStore(
        [
            snap([a, b], data_date="2026-03-02 08:00"),
            snap([a], data_date="2026-03-09 08:00"),
            snap([a, b], data_date="2026-03-16 08:00"),
        ]
    )
    assert change_by_update(series, ["B"])["B"] == [FIRST, ABSENT, FIRST]
    assert task_by_update(series, "B")["snapshot_idx"].tolist() == [0, 2]


@pytest.mark.oracle("property")
def test_the_history_writes_the_variance_with_its_sign_and_its_tone(store):
    """-2 wd is a loss, 0 reads "0 wd" without a sign, the first update a dash."""
    columns = _task_columns(task_by_update(store, "B"))
    assert [(column["variance"], column["tone"]) for column in columns] == [("–", ""), ("0 wd", ""), ("-2 wd", "loss")]
    assert [column["float"] for column in columns] == ["2 wd", "2 wd", "0 wd"]
    assert columns[2]["links"] == [1, 0, 1]
    assert columns[1]["linkChanges"] == []
    assert columns[2]["linkChanges"] == [
        {"from": "A", "to": "B", "state": "changed", "label": "FS → SS", "change": "type changed"},
        {"from": "C", "to": "B", "state": "added", "label": "+ FS", "change": "added"},
    ]


@pytest.mark.oracle("property")
def test_the_payload_carries_the_strip_of_each_card_and_the_layers(store):
    from xerscope.analysis.updates.changelog import changelog
    from xerscope.analysis.updates.logic_graph import links_with_driving, logic_graph

    old, new = store[1], store[2]
    graph = logic_graph(old, new, links_with_driving(old, new), changelog(old, new), "B", 2, False, 0)
    assert set(graph.nodes["task_code"]) == {"A", "B", "C"}  # no successor asked: depth_after 0
    by_update = {
        "updates": [update.data_date for update in store],
        "states": change_by_update(store, graph.nodes["task_code"].tolist()),
        "task": task_by_update(store, "B"),
    }
    payload = logic_graph_data(graph.nodes, graph.links, graph.changes, "", by_update, (2, 0))
    strips = {card["code"]: card["strip"] for card in payload["nodes"]}
    assert strips["C"] == [ABSENT, FIRST, CHANGED]
    assert payload["updates"] == ["2 Mar 26", "9 Mar 26", "16 Mar 26"]
    assert payload["layers"] == [2, 0] and len(payload["byUpdate"]) == 3
