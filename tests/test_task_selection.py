"""A set of tasks that travels between the pages: cut by a funnel, widened to the tasks linked to it.

The invariants hold on any funnel and any network, whichever page makes the set and whichever shows it.
"""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from xerscope.analysis.quality.task_selection import TaskSelection, left_after, selection_of, with_sequence
from xerscope.analysis.schedule.populations import Funnel
from xerscope.analysis.updates.activity_trail import BOTH, DOWNSTREAM, UPSTREAM, linked_chain

pytestmark = pytest.mark.oracle("property")

CODES = [f"T{number}" for number in range(8)]


@st.composite
def funnels(draw) -> Funnel:
    """A funnel over at most eight rows (a task can hold two), of zero to four steps."""
    funnel = Funnel(pd.DataFrame({"task_code": draw(st.lists(st.sampled_from(CODES), max_size=8))}, dtype=object))
    for number in range(draw(st.integers(0, 4))):
        kept = draw(st.sets(st.sampled_from(CODES)))
        funnel.keep(f"step {number}", "xerscope", lambda rows, kept=kept: rows["task_code"].isin(kept))
    return funnel


ends = st.tuples(st.sampled_from(CODES), st.sampled_from(CODES), st.booleans())
networks = st.lists(ends, max_size=16).map(  # loops included
    lambda links: pd.DataFrame(links, columns=["pred_code", "succ_code", "driving"])
)
picks = st.lists(st.sampled_from(CODES), unique=True, max_size=4).map(tuple)
walks = st.tuples(st.sampled_from([UPSTREAM, DOWNSTREAM, BOTH]), st.integers(0, 4), st.booleans())


@given(funnels())
def test_each_step_shares_out_the_rows_left_before_it(funnel):
    """What a step left and what it removed are the rows it received: none lost, none twice."""
    received = list(left_after(funnel, -1).index)
    assert received == list(range(funnel.start))
    for position, step in enumerate(funnel.steps):
        left = left_after(funnel, position)
        assert len(left) == step.left
        assert sorted([*left.index, *step.removed.index]) == received
        received = list(left.index)
        assert received == sorted(received)  # in the order they came in


@given(funnels())
def test_a_selection_names_each_task_of_its_rows_once(funnel):
    selection = selection_of("a check", funnel.rows)
    assert set(selection.tasks) == set(funnel.rows["task_code"])
    assert len(set(selection.tasks)) == len(selection.tasks)


@given(picks, networks, walks)
def test_the_sequence_adds_tasks_and_leaves_the_selected_ones(tasks, links, walk):
    widened = with_sequence(TaskSelection("a check", tasks), links, *walk)
    assert (widened.label, widened.tasks) == ("a check", tasks)
    assert not set(widened.linked) & set(tasks)
    assert set(widened.shown) == {code for task in tasks for code in linked_chain(links, task, *walk)}


@given(picks, networks, walks, walks)
def test_a_second_sequence_replaces_the_first(tasks, links, first, second):
    """Going back and forth never piles the sequences up."""
    selection = TaskSelection("a check", tasks)
    assert with_sequence(with_sequence(selection, links, *first), links, *second) == with_sequence(
        selection, links, *second
    )


@pytest.mark.parametrize(
    ("tasks", "walk", "linked"),
    [
        (("C",), (UPSTREAM, 1, False), {"B"}),
        (("C",), (UPSTREAM, 2, False), {"A", "B"}),
        (("C",), (DOWNSTREAM, 1, True), set()),  # C > D does not drive
        (("B", "C"), (BOTH, 1, False), {"A", "D", "E"}),  # B and C are linked, and stay selected
    ],
)
def test_the_sequence_on_a_network_drawn_by_hand(tasks, walk, linked):
    """A > B > C > D and B > E; only A > B and B > C drive."""
    links = pd.DataFrame({"pred_code": list("ABCB"), "succ_code": list("BCDE"), "driving": [True, True, False, False]})
    assert set(with_sequence(TaskSelection("by hand", tasks), links, *walk).linked) == linked
