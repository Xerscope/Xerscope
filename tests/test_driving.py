"""Driving relationships: the links that set their successor's early date.

Oracle, P6 EPPM web services, Relationship field Driving: "The flag indicating if this
relationship determines the early dates for the successor activity". P6 computes it when it
schedules and does not export it (XER data map, TASKPRED: no driving field), so no P6 output
names the driving links one by one. Two checks stand in for it:

- hand cases on calendar C8 (tests/xerkit.py: Mon-Fri 08:00-12:00 / 13:00-17:00), the
  working time between the date a link allows and the successor's date written out;
- on P6's own dates (its exports, and the results of the 23.12 corpus), the rule applied to
  the dates P6 stored gives the same links as on the recalculated dates wherever those are
  P6's: the recalculation adds no difference of its own.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from conftest import P6_CORPUS_HINT, REFERENCE_HINT, missing
from xerkit import FM, done, hours, snap, todo

from xerscope.analysis.schedule import cpm
from xerscope.xer import Snapshot, build_snapshot, load_snapshot
from xerscope.xer.parser import read_xer

REF = Path(__file__).parent / "reference" / "data"
HELD_OUT = REF / "p6-heldout" / "validation" / "held-out"
REFERENCE = ["p6viewer/Hotel Project.xer", "p6viewer/TERMINAL BUILDING-AIRPORT.xer", "pv/20-kW-residential-pv-p6.xer"]
HELD_OUT_SETS = [f"H{number}" for number in range(1, 31)]


def driving(tasks, preds, **kw) -> dict[tuple[str, str], bool]:
    links = cpm.schedule(snap(tasks, preds, **kw)).links
    return dict(zip(zip(links["pred_code"], links["succ_code"], strict=True), links["driving"], strict=True))


# --- hand cases --------------------------------------------------------------------------


@pytest.mark.oracle("property")
@pytest.mark.parametrize("link_type", ["FS", "SS", "FF", "SF"])
def test_a_lag_that_leaves_the_calendar_is_refused_the_same_way_on_p6s_dates(link_type):
    """A lag of 1 000 000 h, the longest accepted, is 125 000 days of 8 h: past the year 2262 on C8. The dates
    P6 stored are read with the same typed refusal as a recalculation."""
    stored = dict(early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00")
    snapshot = snap([todo("A", **stored), todo("B", **stored)], [("A", "B", link_type, cpm.MAX_HOURS)])
    for read_links in (cpm.schedule, cpm.driving_on_p6_dates):
        with pytest.raises(cpm.ScheduleError, match="schedulable range"):
            read_links(snapshot)


@pytest.mark.oracle("standard")
def test_fs_over_a_weekend_drives():
    """A (40 h) from Mon 2026-03-02 08:00 finishes Fri 03-06 17:00; B FS 0 starts Mon 03-09 08:00.
    Working time between Fri 17:00 and Mon 08:00 on C8: 0 -> A->B drives."""
    links = driving([todo("A", **hours(40)), todo("B", **hours(8))], [("A", "B", "FS", 0)])
    assert links == {("A", "B"): True}


@pytest.mark.oracle("standard")
def test_only_the_latest_of_two_predecessors_drives():
    """A1 (40 h) finishes Fri 03-06 17:00, A2 (8 h) Mon 03-02 17:00; both FS 0 into B.
    B starts Mon 03-09 08:00: A1's bound reaches it, A2's is 4 working days short."""
    links = driving(
        [todo("A1", **hours(40)), todo("A2", **hours(8)), todo("B", **hours(8))],
        [("A1", "B", "FS", 0), ("A2", "B", "FS", 0)],
    )
    assert links == {("A1", "B"): True, ("A2", "B"): False}


@pytest.mark.oracle("standard")
def test_two_predecessors_finishing_together_both_drive():
    """A1 and A2 (16 h each) both finish Tue 03-03 17:00; B FS 0 starts Wed 08:00. Either
    link alone sets that date: both determine it, both drive."""
    links = driving(
        [todo("A1", **hours(16)), todo("A2", **hours(16)), todo("B", **hours(8))],
        [("A1", "B", "FS", 0), ("A2", "B", "FS", 0)],
    )
    assert links == {("A1", "B"): True, ("A2", "B"): True}


@pytest.mark.oracle("standard")
def test_one_working_hour_short_does_not_drive():
    """A finishes Fri 03-06 17:00; B held by Start On or After Mon 03-09 09:00 starts there.
    Working time between: Mon 08:00-09:00 = 1 h -> the constraint sets B, A->B does not drive."""
    links = driving(
        [todo("A", **hours(40)), todo("B", cstr_type="CS_MSOA", cstr_date="2026-03-09 09:00", **hours(8))],
        [("A", "B", "FS", 0)],
    )
    assert links == {("A", "B"): False}


@pytest.mark.oracle("standard")
def test_ff_link_drives_the_successor_finish():
    """A (40 h) finishes Fri 03-06 17:00; B (8 h) FF 0 cannot finish before: B finishes Fri 17:00
    (starts Fri 08:00), its finish is set by the link -> A->B drives."""
    links = driving([todo("A", **hours(40)), todo("B", **hours(8))], [("A", "B", "FF", 0)])
    assert links == {("A", "B"): True}


@pytest.mark.oracle("standard")
def test_a_link_a_mandatory_finish_overrides_does_not_drive():
    """A (40 h) finishes Fri 03-06 17:00; B (8 h) FF 0 under Mandatory Finish Tue 03-03 17:00
    finishes there, before the link allows: the constraint sets B's finish, A->B does not drive."""
    links = driving(
        [todo("A", **hours(40)), todo("B", cstr_type="CS_MANDFIN", cstr_date="2026-03-03 17:00", **hours(8))],
        [("A", "B", "FF", 0)],
    )
    assert links == {("A", "B"): False}


@pytest.mark.oracle("standard")
def test_ff_link_short_of_the_successor_finish_does_not_drive():
    """A (8 h) finishes Mon 03-02 17:00; B (40 h) FF 0 finishes Fri 03-06 17:00 on its own duration.
    The link allows a finish 4 working days earlier: it bounds B's finish, not its start, and
    does not drive (compared with B's start, Mon 08:00, it would)."""
    links = driving([todo("A", **hours(8)), todo("B", **hours(40))], [("A", "B", "FF", 0)])
    assert links == {("A", "B"): False}


@pytest.mark.oracle("standard")
def test_a_predecessor_finished_at_the_data_date_drives_nothing():
    """A finished Fri 02-13 17:00; data date Mon 02-16 08:00, the same working instant on C8.
    B starts at the data date, which A's link reaches, yet A is finished: Oracle (P6 help,
    Activity Network: a driving relationship's activity "does not have an Actual Finish date")."""
    links = driving([done("A"), todo("B", **hours(8))], [("A", "B", "FS", 0)], data_date="2026-02-16 08:00")
    assert links == {("A", "B"): False}


@pytest.mark.oracle("standard")
def test_a_finished_predecessor_drives_nothing():
    """A finished Fri 02-13 17:00, before the data date (Mon 03-02 08:00): B starts at the data
    date, which A's link does not reach; a finished activity's link is never driving."""
    links = driving([done("A"), todo("B", **hours(8)), todo("Z", **FM)], [("A", "B", "FS", 0), ("B", "Z", "FS", 0)])
    assert links == {("A", "B"): False, ("B", "Z"): True}


@pytest.mark.oracle("property")
def test_only_the_plain_recalculation_lists_the_links():
    """A run with a delay (the critical path test, a what-if) reads no link: it lists none and does
    not pay for them. The plain recalculation of the same network lists its one link."""
    snapshot = snap([todo("A", **hours(40)), todo("B", **hours(8))], [("A", "B", "FS", 0)])
    assert len(cpm.schedule(snapshot).links) == 1
    delayed = cpm.schedule(snapshot, extra_hours={"A": 8})
    assert delayed.links.empty and list(delayed.links.columns) == cpm.LINK_COLS


# --- on the dates P6 stored, nothing recalculated -----------------------------------------


def p6_driving(tasks, preds, aref: dict | None = None, **kw) -> dict[tuple[str, str], bool]:
    """The flag of each link on the stored dates; ``aref``: P6's date of the relationship, by (pred, succ)."""
    snapshot = snap(tasks, preds, **kw)
    links = snapshot.relationships
    written = [(aref or {}).get(pair) for pair in zip(links["pred_code"], links["succ_code"], strict=True)]
    snapshot = replace(snapshot, relationships=links.assign(aref=pd.to_datetime(pd.Series(written, index=links.index))))
    found = cpm.driving_on_p6_dates(snapshot)
    return dict(zip(zip(found["pred_code"], found["succ_code"], strict=True), found["driving"], strict=True))


def _dated(code: str, start: str, finish: str, **fields) -> dict:
    return todo(code, early_start_date=start, early_end_date=finish, **fields)


MONDAY_TO_FRIDAY = ("2026-03-02 08:00", "2026-03-06 17:00")


@pytest.mark.oracle("standard")
def test_the_p6_dates_say_what_drives_even_where_the_recalculation_says_otherwise():
    """A ends Fri 17:00 and P6 stored B at Wed 11 Mar 08:00: two working days (Mon, Tue) lie between, A does not
    hold B in P6. Recalculated from the data date, B starts Mon 9 Mar right after A: A drives it there."""
    tasks = [
        _dated("A", *MONDAY_TO_FRIDAY, **hours(40)),
        _dated("B", "2026-03-11 08:00", "2026-03-11 17:00", **hours(8)),
    ]
    links = [("A", "B", "FS", 0)]
    assert p6_driving(tasks, links) == {("A", "B"): False}
    assert driving(tasks, links) == {("A", "B"): True}


@pytest.mark.oracle("standard")
@pytest.mark.parametrize("start, drives", [("2026-03-09 08:00", True), ("2026-03-09 09:00", False)])
def test_the_p6_dates_drive_over_a_weekend_and_not_one_working_hour_short(start, drives):
    """A ends Fri 17:00: Mon 08:00 is the same working minute, Mon 09:00 one working hour later."""
    tasks = [_dated("A", *MONDAY_TO_FRIDAY, **hours(40)), _dated("B", start, "2026-03-09 17:00", **hours(8))]
    assert p6_driving(tasks, [("A", "B", "FS", 0)]) == {("A", "B"): drives}


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("aref, drives", [("2026-03-10 17:00", True), ("2026-03-10 16:00", False)])
def test_the_date_p6_wrote_on_the_relationship_is_read_before_the_rule(aref, drives):
    """TASKPRED.aref is the start the link allows, written as a finish (Tue 17:00 for Wed 08:00): it settles the
    link, here FF, whatever the ends' dates say."""
    tasks = [
        _dated("A", *MONDAY_TO_FRIDAY, **hours(40)),
        _dated("B", "2026-03-11 08:00", "2026-03-11 17:00", **hours(8)),
    ]
    assert p6_driving(tasks, [("A", "B", "FF", 0)], {("A", "B"): aref}) == {("A", "B"): drives}


@pytest.mark.oracle("standard")
def test_the_p6_dates_drive_nothing_out_of_finished_work_nor_past_a_mandatory_date():
    """D is finished. M must finish on Wed 4 Mar, before what A (Fri 6 Mar) allows: its constraint sets it."""
    tasks = [
        _dated("A", *MONDAY_TO_FRIDAY, **hours(40)),
        done("D"),
        _dated("B", "2026-03-02 08:00", "2026-03-02 17:00", **hours(8)),
        _dated(
            "M",
            "2026-03-04 08:00",
            "2026-03-04 17:00",
            cstr_type="CS_MANDFIN",
            cstr_date="2026-03-04 17:00",
            **hours(8),
        ),
    ]
    assert p6_driving(tasks, [("D", "B", "FS", 0), ("A", "M", "FS", 0)]) == {("D", "B"): False, ("A", "M"): False}


@pytest.mark.oracle("property")
def test_the_remaining_dates_p6_stored_are_read_before_the_early_ones():
    """The remaining work of A ends Fri 17:00 and that of B starts Mon 08:00: A drives B. On the early dates (A to
    Wed, B from Wed 11 Mar) it would not, on either side alone neither. P6's exports carry both, equal but for 2 of
    4,360 open activities."""
    remaining_a = {"restart_date": MONDAY_TO_FRIDAY[0], "reend_date": MONDAY_TO_FRIDAY[1]}
    remaining_b = {"restart_date": "2026-03-09 08:00", "reend_date": "2026-03-09 17:00"}
    tasks = [
        _dated("A", "2026-03-02 08:00", "2026-03-04 17:00", **remaining_a, **hours(40)),
        _dated("B", "2026-03-11 08:00", "2026-03-11 17:00", **remaining_b, **hours(8)),
    ]
    assert p6_driving(tasks, [("A", "B", "FS", 0)]) == {("A", "B"): True}


@pytest.mark.oracle("property")
def test_a_link_p6_never_dated_is_left_out():
    """B carries no early date: nothing tells whether A drives it, and no flag is made up."""
    tasks = [_dated("A", *MONDAY_TO_FRIDAY, **hours(40)), todo("B", early_start_date="", early_end_date="", **hours(8))]
    assert p6_driving(tasks, [("A", "B", "FS", 0)]) == {}


# --- P6's exports: stored dates and recalculated dates give the same links ----------------


def _assert_same_links(path: Path) -> int:
    snapshot = load_snapshot(path)
    recalculated = cpm.schedule(snapshot).links.set_index(["pred_code", "succ_code", "type"])["driving"]
    on_stored = cpm.driving_on_p6_dates(snapshot).set_index(["pred_code", "succ_code", "type"])["driving"]
    assert on_stored.index.equals(recalculated.index), path.name  # P6 dated every open activity
    different = recalculated[recalculated != on_stored]
    assert different.empty, f"{path.name}: {different.head(10).to_dict()}"
    return int(recalculated.sum())


@pytest.mark.oracle("property")  # both sides are flags xerscope computes: P6 gives the dates only
@pytest.mark.parametrize("name", REFERENCE)
def test_reference_files_drive_the_same_on_stored_and_recalculated_dates(name):
    """Hotel, Terminal, PV: every relationship drives on the recalculated dates exactly when it
    drives on the dates P6 stored (measured 2026-11-25: 7,701 links, all equal)."""
    if not (REF / name).exists():
        missing("reference", REFERENCE_HINT)
    assert _assert_same_links(REF / name) > 0


def _corpus_cases(set_dir: Path) -> Iterator[tuple[str, Snapshot]]:
    """Each case of a set as P6 left it: the case files carry no date, P6's are in ``p6-results.csv``."""
    results = pd.read_csv(set_dir / "p6-results.csv", dtype=str)
    for case, rows in results.groupby("case"):
        raw = read_xer(set_dir / "cases" / f"{case}.xer")
        tasks, dates = raw.tables["TASK"], rows.drop_duplicates("task_code").set_index("task_code")
        for column, p6_column in (("early_start_date", "early_start"), ("early_end_date", "early_finish")):
            tasks[column] = tasks["task_code"].map(dates[p6_column]).fillna("")
        yield str(case), build_snapshot(raw)


@pytest.mark.oracle("property")  # both sides are flags xerscope computes: P6 gives the dates only
@pytest.mark.parametrize("name", HELD_OUT_SETS)
def test_p6_corpus_drives_the_same_wherever_the_recalculated_dates_are_p6s(name):
    """P6 23.12 held-out corpus, the rule on P6's dates against the rule on the recalculated ones. Measured
    2026-12-23 on the 30 sets: 20,187 links, 280 apart, each with an end the recalculation dates otherwise
    than P6 (tests/test_p6_heldout.py counts those dates). None apart between two activities dated as P6."""
    if not HELD_OUT.is_dir():
        missing("p6-corpus", P6_CORPUS_HINT)
    compared = 0
    for case, snapshot in _corpus_cases(HELD_OUT / name):
        recalculated, on_p6 = cpm.schedule(snapshot), cpm.driving_on_p6_dates(snapshot)
        stored = snapshot.by_code
        same_start = recalculated.frame["es"].eq(stored["early_start_date"])
        same_dates = same_start & recalculated.frame["ef"].eq(stored["early_end_date"])
        both = on_p6.merge(recalculated.links, on=["pred_code", "succ_code", "type"], suffixes=("_p6", "_recalculated"))
        both = both[both["pred_code"].map(same_dates) & both["succ_code"].map(same_dates)]
        different = both[both["driving_p6"] != both["driving_recalculated"]]
        assert different.empty, f"{case}: {different.head(10).to_dict('records')}"
        compared += len(both)
    assert compared > 0


# --- P6's own relationship date: TASKPRED.aref ------------------------------------------------
#
# P6 Professional writes aref on every relationship of the Hotel, Terminal, PV and xereditor
# exports (the P6 23.12 corpus leaves it blank). Oracle documents it for links to projects
# outside the database only (web services, Relationship.Aref: "Adjusted Relationship Early
# Finish"), yet on these files it holds, for every link, the start the link allows its
# successor, written as P6 writes a finish (16:00 the evening before 08:00). A link drives
# exactly when that start is the successor's remaining start in working time: the one
# relationship-level value P6 exports that the driving rule can be checked against.


def _aref_drives(path: Path) -> tuple[pd.Series, pd.Series]:
    """Per open link (pred_code, succ_code, type): the recalculated driving flag, and whether P6's
    aref reaches the successor's remaining start on the successor's calendar."""
    raw = read_xer(path)
    snapshot = build_snapshot(raw)
    recalculated = cpm.schedule(snapshot)
    tasks, frame = snapshot.by_code, recalculated.frame
    code_of = dict(zip(snapshot.activities["task_id"], snapshot.activities["task_code"], strict=True))
    axes = cpm.CalendarAxes(snapshot, *cpm.axis_date_range(snapshot))
    stored = {}
    for row in raw.tables["TASKPRED"].itertuples():
        predecessor, successor = code_of.get(row.pred_task_id), code_of.get(row.task_id)
        if predecessor is None or successor is None or not row.aref:
            continue
        if tasks.at[predecessor, "is_complete"] or tasks.at[successor, "is_complete"]:
            continue
        start = frame.at[successor, "remaining_start"]
        start = frame.at[successor, "es"] if pd.isna(start) else start
        axis = axes.of(tasks.at[successor, "clndr_id"])
        stored[(predecessor, successor, row.pred_type.removeprefix("PR_"))] = axis.work(
            pd.Timestamp(row.aref)
        ) >= axis.work(start)
    p6 = pd.Series(stored, dtype=bool)
    links = recalculated.links.set_index(["pred_code", "succ_code", "type"])["driving"]
    p6 = p6[p6.index.isin(links.index)]  # a level-of-effort's links place it; they are not in Schedule.links
    return links.reindex(p6.index), p6


@pytest.mark.oracle("p6")
@pytest.mark.parametrize("name", [*REFERENCE, "xereditor/sample.xer"])
def test_driving_links_are_those_p6s_aref_says_set_the_successor_start(name):
    """Measured 2026-11-25: 7,742 open links (Hotel 7,586, Terminal 84, PV 31, xereditor 41), 4,929
    driving, every one equal; the 7 links into As Late As Possible work of Hotel included. The links
    of the xereditor sample's level-of-effort activities are not in Schedule.links (they place the
    LOE): P6's aref says each reaches its successor."""
    if not (REF / name).exists():
        missing("reference", REFERENCE_HINT)
    recalculated, p6 = _aref_drives(REF / name)
    assert len(p6) > 0
    different = p6[recalculated != p6]
    assert different.empty, different.head(10).to_dict()
