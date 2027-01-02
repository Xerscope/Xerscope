"""The sheet beside the Gantt: the task picked, all its predecessors and successors, as the browser receives it.

Expected values are read off the hand-made network below; a driving link's flag is the recalculation's
(tests/test_driving.py).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
from xerkit import hours, snap, todo

from xerscope.app.page.activity_details import logic
from xerscope.viz import gantt
from xerscope.viz.dates import span_text
from xerscope.viz.task_sheet import task_sheet


def _sheet(update, task_code: str) -> dict:
    task = update.activities.set_index("task_code", drop=False).loc[task_code]
    return task_sheet(task, logic(update, task_code), updates=2)


@pytest.fixture(scope="module")
def update():
    """A (40 h) and D (8 h) before B, B before C with two days of lag; A alone sets the start of B."""
    tasks = [todo(code, **hours(40 if code == "A" else 8)) for code in "ABCD"]
    return snap(tasks, [("D", "B", "FS", 0), ("A", "B", "FS", 0), ("B", "C", "SS", 16)])


@pytest.mark.oracle("property")
def test_the_sheet_lists_every_neighbour_the_driving_one_first(update):
    """D comes first in the file and A drives: A is written first. 16 h at 8 h a day: a lag of 2 days."""
    sheet = _sheet(update, "B")
    assert [(near["code"], near["relation"], near["isDriving"]) for near in sheet["predecessors"]] == [
        ("A", "FS", True),
        ("D", "FS", False),
    ]
    assert [(near["code"], near["relation"]) for near in sheet["successors"]] == [("C", "SS+2d")]
    assert sheet["updates"] == 2


@pytest.mark.oracle("property")
def test_a_task_alone_has_two_empty_lists(update):
    alone = snap([todo("B", **hours(8))])
    sheet = _sheet(alone, "B")
    assert sheet["predecessors"] == sheet["successors"] == []


@pytest.mark.oracle("property")
def test_a_hub_shows_all_its_predecessors():
    codes = [f"P{index:02d}" for index in range(40)]
    hub = snap([todo(code, **hours(8)) for code in [*codes, "H"]], [(code, "H", "FS", 0) for code in codes])
    assert sorted(near["code"] for near in _sheet(hub, "H")["predecessors"]) == codes


@pytest.mark.oracle("property")
def test_the_sheet_is_plain_json_and_keeps_a_hostile_name_as_text(update):
    hostile = "<img src=x onerror=alert(1)>"
    named = snap([todo("A", task_name=hostile, **hours(8)), todo("B", **hours(8))], [("A", "B", "FS", 0)])
    sent = json.loads(json.dumps(_sheet(named, "B"), allow_nan=False))
    assert sent["predecessors"][0]["name"] == hostile


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("start", "finish", "text"),
    [
        ("2026-10-15 08:00", "2026-10-30 17:00", "15 Oct to 30 Oct 26"),
        ("2026-12-29 08:00", "2027-01-12 17:00", "29 Dec 26 to 12 Jan 27"),
        ("2026-10-05 08:00", "2026-10-05 17:00", "5 Oct 26"),
        (None, "2026-10-05 17:00", "– to 5 Oct 26"),
        (None, None, "– to –"),
    ],
)
def test_a_span_says_its_year_once_unless_it_crosses_one(start, finish, text):
    assert span_text(pd.Timestamp(start or pd.NaT), pd.Timestamp(finish or pd.NaT)) == text


@pytest.mark.oracle("property")
def test_the_two_lists_are_titled_with_the_words_of_p6():
    """Each list holds every relationship of its side, driving or not: a title may not say that the task drives them."""
    script = Path(gantt.__file__).with_name("gantt_side.js").read_text(encoding="utf-8")
    assert re.findall(r'neighbourList\("([^"]+)", task\.(\w+),', script) == [
        ("Predecessors", "predecessors"),
        ("Successors", "successors"),
    ]
