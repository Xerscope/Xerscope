"""Tasks Anticipated and Tasks Made Ready, checked by hand on tiny weekly XER.

Hamzeh, Ballard & Tommelein (2012), "Rethinking Lookahead Planning to Optimize Construction Workflow",
Lean Construction Journal, figure 5: TA = tasks of the weekly work plan anticipated on the lookahead
plan / tasks of the weekly work plan (14/18 = 78 %); TMR(i, 0) = tasks of the lookahead plan i weeks
ahead done at the end of the week / tasks of that lookahead plan (11/20 = 55 %); PPC = done / weekly
work plan (13/18 = 72 %). Here a commitment (Start or Finish) is the unit, as for xerscope's PPC.

Four Monday 08:00 updates: U0 02-09, U1 02-16, U2 02-23 (W-1, the weekly work plan) and U3 03-02 (W).
The week is 02-23 08:00 to 03-02 08:00. Every finish is planned after 03-02: only starts commit.
"""

from __future__ import annotations

import pandas as pd
import pytest
from xerkit import active, snap, todo

from xerscope.analysis.updates import progress
from xerscope.analysis.updates.progress import lookahead_of_week, lookahead_series, planned_for_week
from xerscope.store import SnapshotStore

pytestmark = pytest.mark.oracle("standard")

MONDAYS = ["2026-02-09 08:00", "2026-02-16 08:00", "2026-02-23 08:00", "2026-03-02 08:00"]
LATER = "2026-03-20 17:00"


def planned(code: str, start: str) -> dict:
    return todo(code, early_start_date=start, early_end_date=LATER)


def started(code: str, start: str) -> dict:
    return active(code, act_start_date=start, early_end_date=LATER)


def series() -> SnapshotStore:
    """U0 plans A 02-24, B 02-25, D 02-26 in the week, C 03-10 after it; G 02-20, before the week,
    everywhere. U1 pushes B to 03-16 and pulls C to 02-27. U2, the weekly work plan, adds E 02-27 and
    F 02-26. U3: A and C started on their day, D and E not started, F gone, B and G not started."""
    g = planned("G", "2026-02-20 08:00")
    a, d = planned("A", "2026-02-24 08:00"), planned("D", "2026-02-26 08:00")
    b_pushed, c_pulled = planned("B", "2026-03-16 08:00"), planned("C", "2026-02-27 08:00")
    u0 = snap([g, a, planned("B", "2026-02-25 08:00"), planned("C", "2026-03-10 08:00"), d], data_date=MONDAYS[0])
    u1 = snap([g, a, b_pushed, c_pulled, d], data_date=MONDAYS[1])
    e, f = planned("E", "2026-02-27 08:00"), planned("F", "2026-02-26 08:00")
    u2 = snap([g, a, b_pushed, c_pulled, d, e, f], data_date=MONDAYS[2])
    u3 = snap(
        [
            g,
            started("A", "2026-02-24 08:00"),
            b_pushed,
            started("C", "2026-02-27 08:00"),
            planned("D", "2026-03-04 08:00"),
            planned("E", "2026-03-05 08:00"),
        ],
        data_date=MONDAYS[3],
    )
    return SnapshotStore([u0, u1, u2, u3])


def test_the_week_only_anticipated_and_made_ready_at_one_and_two_updates():
    """Week to U3 without overdue dates. Weekly work plan (U2, in U3): A, C, D, E starts; F is gone,
    out of the count; G is before the week. Kept: A, C: PPC 2/4 = 50 %.
    One update before (U1): A, C, D planned in the week. TA(1) = {A, C, D} / 4 = 75 %; TMR(1) = A and
    C kept of 3 = 66.7 %. Two before (U0): A, B, D. TA(2) = {A, D} / 4 = 50 %; TMR(2) = A of 3 = 33.3 %
    (B, moved out of the week since, counts as not made ready)."""
    rows = lookahead_of_week(lookahead_series(series(), include_overdue=False), 3)
    assert rows["horizon"].tolist() == [1, 2]
    assert rows["lookahead_date"].tolist() == [pd.Timestamp(MONDAYS[1]), pd.Timestamp(MONDAYS[0])]
    assert rows["wwp"].tolist() == [4, 4] and rows["ppc_week"].tolist() == [50.0, 50.0]
    assert rows["anticipated"].tolist() == [3, 2] and rows["ta_pct"].tolist() == [75.0, 50.0]
    assert rows["lookahead"].tolist() == [3, 3] and rows["lookahead_kept"].tolist() == [2, 1]
    assert rows["tmr_pct"].tolist() == pytest.approx([200 / 3, 100 / 3])


def test_overdue_dates_join_the_weekly_work_plan_and_the_lookahead_when_asked():
    """With overdue dates (the default of the PPC), G, planned 02-20 and still not started, is in the
    weekly work plan and in every earlier plan: plan 5, kept 2, PPC 40 %; U1 holds A, C, D, G: TA(1) =
    4/5 = 80 %, TMR(1) = 2/4 = 50 %; U0 holds A, B, D, G: TA(2) = 3/5 = 60 %, TMR(2) = 1/4 = 25 %."""
    rows = lookahead_of_week(lookahead_series(series()), 3)
    assert rows["wwp"].tolist() == [5, 5] and rows["ppc_week"].tolist() == [40.0, 40.0]
    assert rows["ta_pct"].tolist() == [80.0, 60.0] and rows["tmr_pct"].tolist() == [50.0, 25.0]


def test_a_horizon_the_series_does_not_reach_has_no_row():
    """Four updates: the week to U1 has no earlier plan, the week to U2 has one (U0), the week to U3
    two. Horizons 4 and 8 are not reached."""
    table = lookahead_series(series())
    assert list(zip(table["snapshot_idx"], table["horizon"], strict=True)) == [(2, 1), (3, 1), (3, 2)]
    assert lookahead_of_week(table, 1).empty


def test_the_plan_of_an_earlier_update_for_the_week_is_its_commitments_due_by_w():
    """At horizon 0 the plan is the weekly work plan itself: `committed` (W-1, W). At horizon 2,
    U0's A, B, D (and G with overdue dates), their outcome read in U3."""
    store = series()
    assert planned_for_week(store, 3, 0, False)["task_code"].tolist() == ["A", "C", "D", "E", "F"]
    two_before = planned_for_week(store, 3, 2, False)
    assert two_before["task_code"].tolist() == ["A", "B", "D"] and two_before["kept"].tolist() == [True, False, False]
    assert sorted(planned_for_week(store, 3, 2, True)["task_code"]) == ["A", "B", "D", "G"]


@pytest.mark.parametrize(("index", "horizon"), [(3, 3), (1, 1), (0, 0)])
def test_the_plan_of_an_update_before_the_first_is_refused(index, horizon):
    """The plan read is update index - 1 - horizon: -1 here. The series holds none, and a negative position
    is not one counted from its end."""
    with pytest.raises(ValueError, match="before the first update"):
        planned_for_week(series(), index, horizon, False)


def test_a_start_on_the_data_date_that_opens_the_week_is_in_it():
    """The week runs from W-1's data date 02-23 08:00 to W's 03-02 08:00: a start at 02-23 08:00 is in it (H), a
    start at 03-02 08:00 is the next week's (I). With or without the overdue dates."""
    h, a, i = planned("H", MONDAYS[2]), planned("A", "2026-02-24 08:00"), planned("I", MONDAYS[3])
    updates = [snap([a, h, i], data_date=monday) for monday in MONDAYS[:3]]
    updates.append(snap([started("A", "2026-02-24 08:00"), h, i], data_date=MONDAYS[3]))
    store = SnapshotStore(updates)
    for include_overdue in (False, True):
        assert sorted(planned_for_week(store, 3, 2, include_overdue)["task_code"]) == ["A", "H"]


def test_from_an_earlier_plan_only_the_week_and_the_work_late_at_w_1_are_read():
    """X is put off a week at each update: dated 02-10, 02-17, then 02-24 by W-1, started that day: never dated
    in the week before W-1, not late at W-1. Y, dated 02-17 by U0, was started that day, before the week. Z,
    dated 02-18, has not started: late at W-1 (02-23). Weekly work plan: X and Z. The earlier plans are read
    for Z alone at one and two updates: TA 1/2, TMR 0/1."""
    z = planned("Z", "2026-02-18 08:00")
    done = started("Y", "2026-02-17 08:00")
    u0 = snap([planned("X", "2026-02-10 08:00"), planned("Y", "2026-02-17 08:00"), z], data_date=MONDAYS[0])
    u1 = snap([planned("X", "2026-02-17 08:00"), done, z], data_date=MONDAYS[1])
    u2 = snap([planned("X", "2026-02-24 08:00"), done, z], data_date=MONDAYS[2])
    u3 = snap([started("X", "2026-02-24 08:00"), done, z], data_date=MONDAYS[3])
    store = SnapshotStore([u0, u1, u2, u3])
    for horizon in (1, 2):
        assert planned_for_week(store, 3, horizon, True)["task_code"].tolist() == ["Z"]
        assert planned_for_week(store, 3, horizon, False).empty
    rows = lookahead_of_week(lookahead_series(store), 3)
    assert rows["wwp"].tolist() == [2, 2] and rows["ta_pct"].tolist() == [50.0, 50.0]
    assert rows["lookahead"].tolist() == [1, 1] and rows["tmr_pct"].tolist() == [0.0, 0.0]


# --- the long horizons, ten weekly updates U0 (02-09) to U9 (04-13) ------------------------------
TEN_MONDAYS = [f"{monday:%Y-%m-%d} 08:00" for monday in pd.date_range("2026-02-09", periods=10, freq="7D")]


def ten_weeks(count: int = 10) -> SnapshotStore:
    """The week read is the one to U9, 04-06 to 04-13; finishes are later. A is planned on 04-07 in every
    update and started that day; B is planned on 04-08 from U4 on, after the week before that, and not
    started."""
    updates = []
    for index, data_date in enumerate(TEN_MONDAYS[:count]):
        a = planned("A", "2026-04-07 08:00") if index < 9 else started("A", "2026-04-07 08:00")
        b = planned("B", "2026-04-08 08:00" if index >= 4 else "2026-05-04 08:00")
        updates.append(snap([{**a, "early_end_date": "2026-06-19 17:00"}, {**b, "early_end_date": "2026-06-19 17:00"}],
                            data_date=data_date))  # fmt: skip
    return SnapshotStore(updates)


def test_tasks_anticipated_and_made_ready_four_and_eight_updates_before():
    """Weekly work plan (U8): A and B. Four updates before (U4) it held both: TA 100 %; A kept of 2: TMR 50 %.
    Eight before (U0) it held A alone: TA 50 %, TMR 1 of 1."""
    rows = lookahead_of_week(lookahead_series(ten_weeks(), include_overdue=False), 9).set_index("horizon")
    assert rows.loc[[4, 8], "ta_pct"].tolist() == [100.0, 50.0]
    assert rows.loc[[4, 8], "tmr_pct"].tolist() == [50.0, 100.0]


def test_nine_updates_reach_four_updates_back_and_not_eight():
    rows = lookahead_of_week(lookahead_series(ten_weeks(9)), 8)
    assert 4 in rows["horizon"].tolist() and 8 not in rows["horizon"].tolist()


def test_the_series_reads_each_plan_of_a_week_once(monkeypatch):
    """Ten updates, the weeks to U2 ... U9 with rows: 8 weekly work plans, and 8 + 7 + 5 + 1 = 21 plans of
    1, 2, 4 and 8 updates before them: 29 pairs of updates."""
    store = ten_weeks()
    expected = lookahead_series(store)
    pairs = []
    committed = progress.committed

    def counted(previous, current, *options):
        pairs.append((previous.data_date, current.data_date))
        return committed(previous, current, *options)

    monkeypatch.setattr(progress.lookahead, "committed", counted)
    pd.testing.assert_frame_equal(lookahead_series(store), expected)
    assert len(pairs) == len(set(pairs)) == 29
