"""A start planned at the status date belongs to the next week: the rule, and every caller that counts commitments.

Decision D11 of the maintainer, 26 December 2026: "un début prévu à la date d'état compte dans la semaine suivante"
(a start planned at the status date counts in the next week). Written from that decision, not from the code:

    commitment  made by W-1 for the week W closes   without the commitments late at W-1, also
    start       start < status date of W            start >= status date of W-1
    finish      finish <= status date of W          finish > status date of W-1

So each date belongs to one week. Status dates: Mondays 23 February, 2, 9 and 16 March 2026, 08:00. Every case is
counted by hand in its docstring; "former rule" is the one before D11, where a start at the status date was committed.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest
from xerkit import FM, SM, active, snap, todo

from xerscope.analysis.updates.longest_path import path_churn, path_commitments
from xerscope.analysis.updates.progress import (
    committed,
    committed_milestones,
    lookahead_of_week,
    lookahead_series,
    missed_commitments,
    planned_for_week,
    ppc_series,
)
from xerscope.store import SnapshotStore

pytestmark = pytest.mark.oracle("standard")

FEB_23, MAR_2, MAR_9, MAR_16 = "2026-02-23 08:00", "2026-03-02 08:00", "2026-03-09 08:00", "2026-03-16 08:00"
FAR = "2026-03-27 17:00"  # after every week read here
AROUND_MAR_9 = {"BEFORE": "2026-03-09 07:59", "AT": "2026-03-09 08:00", "AFTER": "2026-03-09 08:01"}


def to_start(task_code: str, start: str, **columns) -> dict:
    """A task not started, planned to start at ``start``; its finish is far."""
    return todo(task_code, early_start_date=start, early_end_date=FAR, **columns)


def started(task_code: str, start: str, **columns) -> dict:
    return active(task_code, act_start_date=start, early_end_date=FAR, **columns)


def to_finish(task_code: str, finish: str) -> dict:
    """A task under way, planned to finish at ``finish``: its start is no longer a commitment."""
    return active(task_code, early_end_date=finish)


def series(*updates: tuple[str, list[dict]]) -> SnapshotStore:
    return SnapshotStore([replace(snap(tasks, data_date=date), source=f"{date[:10]}.xer") for date, tasks in updates])


def codes(commitments: pd.DataFrame) -> list[str]:
    return sorted(commitments["task_code"])


# The rule ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("include_overdue", [True, False])
@pytest.mark.parametrize(
    ("planned", "expected"),
    [(to_start, ["BEFORE"]), (to_finish, ["AT", "BEFORE"])],
    ids=["starts", "finishes"],
)
def test_the_week_that_closes_takes_the_starts_before_its_status_date_and_the_finishes_up_to_it(
    planned, expected, include_overdue
):
    """Boundary values, a minute each side of 9 March 08:00, in the week 2 to 9 March. None is late on 2 March, so
    the box changes nothing. The former rule took the start AT too."""
    tasks = [planned(code, date) for code, date in AROUND_MAR_9.items()]
    store = series((MAR_2, tasks), (MAR_9, tasks))
    assert codes(committed(store[0], store[1], include_overdue)) == expected


@pytest.mark.parametrize(
    ("planned", "include_overdue", "expected"),
    [
        (to_start, True, ["AFTER", "AT", "BEFORE"]),
        (to_start, False, ["AFTER", "AT"]),
        (to_finish, True, ["AFTER", "AT", "BEFORE"]),
        (to_finish, False, ["AFTER"]),
    ],
    ids=["starts, late ones too", "starts of the week", "finishes, late ones too", "finishes of the week"],
)
def test_the_next_week_takes_the_start_planned_at_the_status_date_that_opens_it(planned, include_overdue, expected):
    """The same dates, still open on 9 March, read in the week 9 to 16 March. With the late ones all three are due.
    Without: a start at 9 March 08:00 is of this week, the one a minute before was late; a finish at 9 March 08:00 was
    of the week before."""
    tasks = [planned(code, date) for code, date in AROUND_MAR_9.items()]
    store = series((MAR_9, tasks), (MAR_16, tasks))
    assert codes(committed(store[0], store[1], include_overdue)) == expected


@pytest.mark.parametrize("planned", [to_start, to_finish], ids=["starts", "finishes"])
def test_without_the_late_ones_every_date_is_of_one_week_and_one_only(planned):
    """Partition: three dates around 9 March, none done. The weeks to 9 and to 16 March share them out, each once."""
    tasks = [planned(code, date) for code, date in AROUND_MAR_9.items()]
    store = series((MAR_2, tasks), (MAR_9, tasks), (MAR_16, tasks))
    weeks = [codes(committed(store[index - 1], store[index], False)) for index in (1, 2)]
    assert sorted(weeks[0] + weeks[1]) == ["AFTER", "AT", "BEFORE"]


def test_a_start_made_at_the_status_date_still_keeps_a_commitment_of_the_week():
    """Only the planned date moves to the next week: EARLY, planned on 5 March, starts on 9 March 08:00, the status
    date, and is kept; LATE starts a minute after and is missed."""
    plan = [to_start(code, "2026-03-05 08:00") for code in ("EARLY", "LATE")]
    store = series((MAR_2, plan), (MAR_9, [started("EARLY", MAR_9), started("LATE", "2026-03-09 08:01")]))
    week = committed(store[0], store[1])
    assert dict(zip(week["task_code"], week["kept"], strict=True)) == {"EARLY": True, "LATE": False}


# Its callers ---------------------------------------------------------------------------------------


def test_the_ppc_series_moves_the_start_to_the_next_week():
    """A planned 5 March, started; S planned 9 March 08:00, started on the 10th. Week to 9 March: A alone, 1 / 1 = 100 %
    (former rule: 1 / 2 = 50 %). Week to 16 March: S, 1 / 1, late commitments or not."""
    a, s = started("A", "2026-03-05 08:00"), to_start("S", MAR_9)
    store = series(
        (MAR_2, [to_start("A", "2026-03-05 08:00"), s]),
        (MAR_9, [a, s]),
        (MAR_16, [a, started("S", "2026-03-10 08:00")]),
    )
    for include_overdue in (True, False):
        ppc = ppc_series(store, include_overdue)
        assert ppc["starts_committed"].tolist() == [1, 1]
        assert ppc["starts_kept"].tolist() == [1, 1]
        assert ppc["ppc_week"].tolist() == [100.0, 100.0]


def test_a_start_milestone_follows_the_starts_and_a_finish_milestone_the_finishes():
    """Both milestones planned 9 March 08:00 and not reached. Week to 9 March: the finish milestone alone. Week to 16
    March: both with the late ones, the start milestone alone without."""
    milestones = [
        todo("SM", early_start_date=MAR_9, early_end_date=MAR_9, **SM),
        todo("FM", early_start_date=MAR_9, early_end_date=MAR_9, **FM),
    ]
    store = series((MAR_2, milestones), (MAR_9, milestones), (MAR_16, milestones))
    for include_overdue, next_week in ((True, ["FM", "SM"]), (False, ["SM"])):
        assert codes(committed_milestones(store[0], store[1], include_overdue)) == ["FM"]
        assert codes(committed_milestones(store[1], store[2], include_overdue)) == next_week


def lookahead_store() -> SnapshotStore:
    """Week 2 to 9 March, read in the plans of 2 March (the weekly plan) and 23 February (one update before).

    OPENS starts at 2 March 08:00 and CLOSES at 9 March 08:00 in both plans; A on 4 March in both; E on 5 March, but on
    12 March in the earlier plan; ENDED finishes at 2 March 08:00 in both. Only A starts."""
    a, opens, closes = to_start("A", "2026-03-04 08:00"), to_start("OPENS", MAR_2), to_start("CLOSES", MAR_9)
    ended = to_finish("ENDED", MAR_2)
    return series(
        (FEB_23, [a, opens, closes, ended, to_start("E", "2026-03-12 08:00")]),
        (MAR_2, [a, opens, closes, ended, to_start("E", "2026-03-05 08:00")]),
        (MAR_9, [started("A", "2026-03-04 08:00"), opens, closes, ended, to_start("E", "2026-03-12 08:00")]),
    )


@pytest.mark.parametrize("horizon", [0, 1])
def test_the_plan_of_an_earlier_update_reads_the_week_as_the_weekly_plan_does(horizon):
    """Without the late ones: A and OPENS, and E at horizon 0. CLOSES is of the next week, ENDED of the one before. With
    them ENDED joins."""
    in_week = ["A", "E", "OPENS"] if horizon == 0 else ["A", "OPENS"]
    store = lookahead_store()
    assert codes(planned_for_week(store, 2, horizon, False)) == in_week
    assert codes(planned_for_week(store, 2, horizon, True)) == sorted([*in_week, "ENDED"])


@pytest.mark.parametrize(
    ("include_overdue", "weekly", "anticipated", "lookahead"), [(False, 3, 2, 2), (True, 4, 3, 3)], ids=["week", "late"]
)
def test_tasks_anticipated_and_made_ready_count_the_same_week(include_overdue, weekly, anticipated, lookahead):
    """Weekly plan A, E, OPENS (and ENDED): the plan before held all but E. It held 2 (3), of which A was done.
    TA = 2 / 3 (3 / 4), TMR = 1 / 2 (1 / 3)."""
    row = lookahead_of_week(lookahead_series(lookahead_store(), include_overdue=include_overdue), 2).iloc[0]
    assert (row["wwp"], row["anticipated"]) == (weekly, anticipated)
    assert (row["lookahead"], row["lookahead_kept"]) == (lookahead, 1)
    assert row["ta_pct"] == pytest.approx(100 * anticipated / weekly)
    assert row["tmr_pct"] == pytest.approx(100 / lookahead)


def test_the_missed_commitments_of_a_month_do_not_count_the_start_twice():
    """S, planned 9 March 08:00, has not started on the 9th nor on the 16th: missed once, in the week to 16
    March (former rule: in both weeks, twice)."""
    plan = [to_start("S", MAR_9)]
    missed = missed_commitments(series((MAR_2, plan), (MAR_9, plan), (MAR_16, [to_start("S", "2026-03-17 08:00")])))
    assert missed[["task_code", "commitment", "times_missed"]].values.tolist() == [["S", "Start", 1]]
    assert missed["first_planned"].tolist() == [pd.Timestamp(MAR_9)]


def test_the_commitments_on_the_longest_path_leave_it_out():
    """P and Q on the path; Q, planned 5 March, started; P, planned 9 March 08:00, not: 1 / 1 on the path and in all
    (former rule: 1 / 2)."""
    on_path = dict(driving_path_flag="Y")
    p = to_start("P", MAR_9, **on_path)
    store = series(
        (MAR_2, [p, to_start("Q", "2026-03-05 08:00", **on_path)]),
        (MAR_9, [p, started("Q", "2026-03-05 08:00", **on_path)]),
    )
    assert codes(path_commitments(store[0], store[1])) == ["Q"]
    row = path_churn(store).iloc[0]
    assert (row["path_committed"], row["path_kept"], row["ppc_path"], row["ppc_week"]) == (1, 1, 100.0, 100.0)
