"""The network that leads to a finish: the ends of the tasks, and what gives each its date.

Read on the bounds the forward pass used (``Recalculation.early_bounds``), not on ``is_driving_link``, which answers
Oracle's question (which link drives an open task) and leaves out holds of the pass: work done out of sequence, and
the finish links of work under way under Progress Override. A change that one way through this network avoids cannot
bring the finish forward: along that way no date, duration or lag has changed (docs/formulas.md 5.7). Two
exceptions: an expected finish that a finish link puts aside (``has_expected_finish_put_aside``) applies again without
that link, and gives its task another duration; a task at 0 loses its expected finish, and its Mandatory Finish applies
again.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from functools import cached_property

import pandas as pd

from ....xer.model import CONSTRAINT
from ...cpm import MANDATORY, START_LIKE, Recalculation
from ...resource_placement import start_set_by_finish_bound

Node = tuple[str, str]  # Activity ID, then "start", "finish", or "carry": the date a complete task passes on
Arc = tuple[Node, Node]
Link = tuple[str, str, str]  # predecessor, successor, type
SOURCE: Node = ("", "source")  # what no task moves: the status date, a constraint
TARGET: Node = ("", "target")  # the finish looked at
STATUS_DATE = "the status date"


@dataclass(frozen=True)
class DrivingNetwork:
    """The arcs that lead from ``SOURCE`` to ``TARGET``, every one on a way to it."""

    arcs: frozenset[Arc]
    holds: dict[Node, tuple[str, ...]]  # an end that a date holds -> what holds it, in words
    lags: dict[Link, Arc]  # a link whose lag makes the date it gives later -> its arc

    @cached_property
    def next_nodes(self) -> dict[Node, list[Node]]:
        """The nodes each node leads to."""
        following = defaultdict(list)
        for origin, end in self.arcs:
            following[origin].append(end)
        return dict(following)

    @cached_property
    def open_tasks(self) -> list[str]:
        """The Activity IDs of the open tasks of the network, sorted."""
        return sorted({code for arc in self.arcs for code, end in arc if end in ("start", "finish")})

    def duration_arc(self, code: str) -> Arc:
        """Return the arc of a task's remaining duration.

        From its start, or from the source when an expected finish sets it.
        """
        from_start = ((code, "start"), (code, "finish"))
        return from_start if from_start in self.arcs else self.hold_arc((code, "finish"))

    def hold_arc(self, node: Node) -> Arc:
        """Return the arc of the dates that hold an end."""
        return SOURCE, node


@dataclass(frozen=True)
class Bound:
    """A date that one end of a task may not be before."""

    end: str
    origin: Node  # the node the date comes from
    date: pd.Timestamp
    words: str = ""  # what the date is, when it comes from no task
    lag_of: Link | None = None  # the link, when its lag makes the date later


def driving_network(run: Recalculation, milestone: str | None = None) -> DrivingNetwork:
    """Return the network that leads to ``milestone``, or to the tasks that finish last, after a forward pass."""
    last = _last_nodes(run) if milestone is None else [(milestone, "finish")]
    bounds_by_task = _bounds_by_task(run, [code for code, _ in last])
    arcs: set[Arc] = {(node, TARGET) for node in last}
    for code, bounds in bounds_by_task.items():
        arcs |= _own_arcs(run, code) | {(bound.origin, (code, bound.end)) for bound in bounds}
    leading = _nodes_that_lead_to_target(arcs)
    held = [((code, bound.end), bound) for code, bounds in bounds_by_task.items() for bound in bounds]
    held = [(node, bound) for node, bound in held if node in leading]
    return DrivingNetwork(
        arcs=frozenset(arc for arc in arcs if arc[1] in leading),
        holds=_words_by_node(held),
        lags={bound.lag_of: (bound.origin, node) for node, bound in held if bound.lag_of},
    )


def is_only_way(network: DrivingNetwork, arc: Arc) -> bool:
    """Tell whether every way from the source to the target takes ``arc``."""
    seen, pending = {SOURCE}, [SOURCE]
    while pending:
        node = pending.pop()
        following = {end for end in network.next_nodes.get(node, []) if (node, end) != arc} - seen
        if TARGET in following:
            return False
        seen |= following
        pending.extend(following)
    return True


def has_expected_finish_put_aside(run: Recalculation, code: str) -> bool:
    """Tell whether an open task has an expected finish that a link on its finish keeps from applying.

    The task then runs its own remaining duration, and can finish after the link's date: the link holds nothing, yet
    without it the expected finish would apply (``Recalculation.expected_finish``). An expected finish put aside
    because the task starts after it is another matter: what holds the start is in the network.
    """
    if run.kind(code) != "task" or not run.has_expected_finish(code) or code in run.duration_override:
        return False
    return any(bound.end == "finish" for bound in _link_bounds(run, code))


def constraint_words(constraint_type: str, date: pd.Timestamp) -> str:
    """Return a dated constraint as the reader sees it: "Start on or after 2026-12-04"."""
    return f"{CONSTRAINT[constraint_type]} {date:%Y-%m-%d}"


def _nodes_that_lead_to_target(arcs: set[Arc]) -> set[Node]:
    """Return ``TARGET`` and the nodes with a way to it.

    The walk back takes a task with its two ends, but under an expected finish the start can lead nowhere: the finish is
    on its date whatever comes before.
    """
    before = defaultdict(list)
    for origin, end in arcs:
        before[end].append(origin)
    leading, pending = {TARGET}, [TARGET]
    while pending:
        new = set(before[pending.pop()]) - leading
        leading |= new
        pending.extend(new)
    return leading


def _words_by_node(held: list[tuple[Node, Bound]]) -> dict[Node, tuple[str, ...]]:
    """Return what holds each end that a date holds, in words."""
    words = defaultdict(list)
    for node, bound in held:
        if bound.words:
            words[node].append(bound.words)
    return {node: tuple(said) for node, said in words.items()}


def _bounds_by_task(run: Recalculation, last: list[str]) -> dict[str, list[Bound]]:
    """Return the bounds that give each task its dates, from the ``last`` tasks back to the first."""
    bounds_of: dict[str, list[Bound]] = {}
    pending = list(last)
    while pending:
        code = pending.pop()
        if code in bounds_of:
            continue
        bounds_of[code] = _holding_bounds(run, code)
        pending.extend(bound.origin[0] for bound in bounds_of[code] if bound.origin != SOURCE)
    return bounds_of


def _holding_bounds(run: Recalculation, code: str) -> list[Bound]:
    """Return the bounds that give one task its dates; an open task always has one."""
    if run.status[code] == "TK_Complete":
        return _carried_bounds(run, code)
    mandatory_finish = _mandatory_finish(run, code)
    if mandatory_finish is not None:
        return [mandatory_finish]
    bounds = [*_dates_on_start(run, code), *_constraint_bounds(run, code), *_link_bounds(run, code)]
    if not _is_expected_finish_in_force(run, code):
        return _bounds_met(run, code, bounds)
    # the finish is the expected one whatever the start does; the start keeps its own holds
    expected = Bound("finish", SOURCE, run.early_finish[code], "its expected finish")
    return [expected, *_bounds_met(run, code, [bound for bound in bounds if bound.end == "start"])]


def _last_nodes(run: Recalculation) -> list[Node]:
    """Return the nodes at the project finish.

    The open tasks that finish last, and the complete ones that pass that date on under Retained Logic: the engine
    counts both (``Recalculation.forward``). To the minute, where ``longest_path_ends`` also takes a task that ends on
    Friday evening before a milestone on Monday morning: the date is the milestone's. Only work placed a second time
    (``Recalculation.first_placement``) shows a finish after it: it counts as last.
    """
    finishes = [(code, "finish") for code in run.open_ if run.early_finish[code] >= run.finish]
    return finishes + [(code, "carry") for code, date in run.carry.items() if date == run.finish]


def _own_arcs(run: Recalculation, code: str) -> set[Arc]:
    """Return the arcs between the two ends of a task: its duration, and the start that its finish pulls.

    None for a complete task, nor under an expected finish, which leaves the start alone.
    """
    if run.status[code] == "TK_Complete" or _is_expected_finish_in_force(run, code):
        return set()
    start, finish = (code, "start"), (code, "finish")
    return {(start, finish), (finish, start)}


def _is_expected_finish_in_force(run: Recalculation, code: str) -> bool:
    return run.duration_override.get(code, 0.0) > 0


def _end_read(predecessor: str, link_type: str) -> Node:
    """Return the end of the predecessor a link reads: the first letter of its type."""
    return predecessor, "finish" if link_type[0] == "F" else "start"


def _end_bounded(link_type: str) -> str:
    """Return the end of the successor a link bounds: the second letter of its type."""
    return "finish" if link_type[1] == "F" else "start"


def _carried_bounds(run: Recalculation, code: str) -> list[Bound]:
    """Return what gives a complete task the date it passes on under Retained Logic: the links into it."""
    carried = run.carry[code]
    bounds = [replace(bound, end="carry") for bound in _link_bounds(run, code) if bound.date >= carried]
    if carried <= run.data_date:
        bounds.append(Bound("carry", SOURCE, run.data_date, STATUS_DATE))
    return bounds


def _link_bounds(run: Recalculation, code: str) -> list[Bound]:
    """Return the bounds of the links the forward pass reads; none under a Mandatory Start, which replaces them."""
    if run.status[code] == "TK_NotStart" and "CS_MANDSTART" in dict(run.constraints(code)):
        return []
    started = run.status[code] == "TK_Active"
    finish_only = not run.is_start_bound_by_logic(started)
    bounds = []
    for predecessor, link_type, lag in run.preds[code]:
        end = _end_bounded(link_type)
        if finish_only and end == "start":
            continue
        if run.is_binding(predecessor, link_type, started, finish_only):
            date = run.pred_bound(code, predecessor, link_type, lag)
            is_moved_by_lag = run.pred_bound(code, predecessor, link_type, 0.0) < date
            lag_of = (predecessor, code, link_type) if is_moved_by_lag else None
            bounds.append(Bound(end, _origin(run, predecessor, link_type), date, lag_of=lag_of))
    return bounds


def _origin(run: Recalculation, predecessor: str, link_type: str) -> Node:
    """Return the node a link takes its date from.

    An end of an open predecessor, the date a complete one passes on, or the source when its actual dates are read.
    """
    if run.status[predecessor] != "TK_Complete":
        return _end_read(predecessor, link_type)
    return (predecessor, "carry") if run.retain else SOURCE


def _dates_on_start(run: Recalculation, code: str) -> list[Bound]:
    """Return the dates, constraints apart, that the start of an open task may not be before."""
    written = run.inputs[code]
    dates = {STATUS_DATE: run.data_date, "its expected finish": run.milestone_expected_finish(code)}
    if run.status[code] == "TK_Active":
        dates["its resume date"] = written.get("resume_date")
    if run.options.honor_external:
        dates["a link to another project"] = written.get("external_early_start_date")
    return [Bound("start", SOURCE, pd.Timestamp(date), words) for words, date in dates.items() if pd.notna(date)]


def _constraint_bounds(run: Recalculation, code: str) -> list[Bound]:
    """Return the constraints that keep an end from being earlier.

    None on work under way, none on a finish that is expected: the engine applies neither
    (``Recalculation.forward_constraints``).
    """
    if run.status[code] != "TK_NotStart":
        return []
    bounds = []
    for constraint_type, date in run.constraints(code):
        end = START_LIKE.get(constraint_type) or MANDATORY.get(constraint_type)
        words = constraint_words(constraint_type, date)
        if end == "start":
            bounds.append(Bound("start", SOURCE, date, words))
        elif end == "finish" and not run.has_expected_finish(code):
            bounds.append(_finish_floor(run, code, date, words))
    return bounds


def _finish_floor(run: Recalculation, code: str, date: pd.Timestamp, words: str) -> Bound:
    """Return the bound of a constraint on the finish.

    On resource-dependent work it holds the start, the remaining duration of the task before the date: the assignments
    run on from there, past the date when they last longer (``Recalculation.moved_by_finish_floors``).
    """
    if code not in run.rsrc_dep:
        return Bound("finish", SOURCE, date, words)
    axis = run.cal_ax[code]
    start = axis.add(axis.snap_finish(date), -run.dur_min(code), finish=False)
    return Bound("start", SOURCE, start, words)


def _mandatory_finish(run: Recalculation, code: str) -> Bound | None:
    """Return the bound a Mandatory Finish gives, the only one of its task; None when it does not apply.

    It holds the finish at its date. When the work left does not fit before that date, the engine starts the task at
    the status date and lets it run past; the calendars of its resources can also finish it on another day: the start
    is held then (``Recalculation.mandatory_finish_dates``).
    """
    if run.status[code] != "TK_NotStart" or run.has_expected_finish(code):
        return None
    date = dict(run.constraints(code)).get("CS_MANDFIN")
    if date is None:
        return None
    working_minute = run.cal_ax[code].work
    words = constraint_words("CS_MANDFIN", date)
    if working_minute(run.early_finish[code]) == working_minute(date):
        return Bound("finish", SOURCE, date, words)
    if working_minute(run.remaining_start[code]) == working_minute(run.data_date):
        return Bound("start", SOURCE, run.data_date, STATUS_DATE)
    return Bound("start", SOURCE, date, words)


def _bounds_met(run: Recalculation, code: str, bounds: list[Bound]) -> list[Bound]:
    """Return the bounds an end is at; the latest when the calendars of its resources place the work after them all."""
    met = [bound for bound in bounds if run.is_driven_by(code, "FS" if bound.end == "start" else "FF", bound.date)]
    return met or _latest_bounds(run, code, bounds)


def _latest_bounds(run: Recalculation, code: str, bounds: list[Bound]) -> list[Bound]:
    """Return the bounds of the latest working minute of the task's calendar, all those equal to it.

    A finish bound counts by the start it gives, and holds that start: the assignments run on from there on their own
    calendars, so that the bound "is met, not tight" (``Recalculation.rsrc_early``).
    """
    on_start = [bound if bound.end == "start" else _as_start_bound(run, code, bound) for bound in bounds]
    working_minute = run.cal_ax[code].work
    latest = max(working_minute(bound.date) for bound in on_start)
    return [bound for bound in on_start if working_minute(bound.date) == latest]


def _as_start_bound(run: Recalculation, code: str, bound: Bound) -> Bound:
    """Return the start a finish bound gives to resource-dependent work, its assignments counted back from it."""
    start = start_set_by_finish_bound(run.cal_ax[code], run.driving(code), run.assignment_minutes, bound.date)
    return replace(bound, end="start", date=start or bound.date)
