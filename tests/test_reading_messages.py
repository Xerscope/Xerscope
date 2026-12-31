"""What reading a file said, grouped across the series, and P6 codes written in another case.

The expected texts and counts are written by hand from the files built here (xerkit): each file's
rows are counted in the test, never by the code under test.
"""

import pandas as pd
import pytest
from xerkit import FM, SM, clndr_data, done, labour_assignment, todo, xer_text

from xerscope.analysis.schedule.cpm import schedule
from xerscope.store import SnapshotStore
from xerscope.xer import build_snapshot, parse_text

CODED = ("task_type", "status_code", "complete_pct_type")
WEEK = [("08:00", "12:00"), ("13:00", "17:00")]
# a base calendar with three holidays (Fri 3, Mon 6 and Tue 7 April 2026) and a calendar derived from
# it that has none of its own: the derived one inherits the three (Oracle, "Assigning a Base Calendar")
BASE = {
    "clndr_id": "30",
    "clndr_name": "Global",
    "clndr_type": "CA_Base",
    "day_hr_cnt": "8",
    "week_hr_cnt": "40",
    "clndr_data": clndr_data(range(2, 7), WEEK, (46115, 46118, 46119)),
}
DERIVED = {
    **BASE,
    "clndr_id": "31",
    "clndr_name": "Project",
    "base_clndr_id": "30",
    "clndr_data": clndr_data(range(2, 7), WEEK),
}


def snapshot_of(text: str, source: str = "test.xer"):
    return build_snapshot(parse_text(text, source=source))


def small_schedule(case) -> str:
    """One of each kind P6 reads from a code: a complete task, a resource-dependent task, an LOE, a
    start and a finish milestone, a physical % task; ``case`` writes every coded value."""
    tasks = [
        done("A", task_type="TT_Task"),
        todo("B", task_type="TT_Rsrc", clndr_id="31"),
        todo("C", task_type="TT_LOE"),
        todo("S", **SM),
        todo("D", task_type="TT_Task", complete_pct_type="CP_Phys", phys_complete_pct="25"),
        todo("M", **FM),
    ]
    tasks = [
        {"status_code": "TK_NotStart", "complete_pct_type": "CP_Drtn", **task} for task in tasks
    ]  # xerkit's defaults, written out
    tasks = [{key: case(value) if key in CODED else value for key, value in task.items()} for task in tasks]
    links = [("A", "B", case("FS"), 0), ("S", "D", case("SS"), 0), ("B", "M", "FS", 0), ("D", "M", case("FF"), 8),
             ("S", "C", case("SS"), 0), ("M", "C", case("FF"), 0)]  # fmt: skip
    return xer_text(tasks, links, calendars=[BASE, DERIVED], assign=[labour_assignment("B", "R1", 40)])


def as_p6_writes(value: str) -> str:
    return value


TASK_READING = ["task_code", *CODED, "status", "type", "is_milestone", "is_start_milestone", "is_loe",
                "is_wbs_summary", "is_complete", "is_started", "pct_complete"]  # fmt: skip
CPM_READING = ["status_code", "es", "ef", "ls", "lf", "tf_hr", "ff_hr", "resource_dependent"]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("case", [str.upper, str.lower], ids=["upper", "lower"])
def test_a_code_written_in_another_case_reads_as_the_p6_code(case):
    """Metamorphic: the same schedule with its codes written in P6's case and in another case is read
    the same way, milestones, LOE, resource-dependent, statuses and CPM dates included."""
    p6 = snapshot_of(small_schedule(as_p6_writes))
    other = snapshot_of(small_schedule(case))
    p6_tasks = p6.tasks[TASK_READING].reset_index(drop=True)
    # not a comparison of two empty readings: the P6 file has what the codes say (counted by hand)
    assert p6_tasks["is_milestone"].sum() == 2 and p6_tasks["is_loe"].sum() == 1
    assert p6_tasks["is_complete"].sum() == 1
    pd.testing.assert_frame_equal(other.tasks[TASK_READING].reset_index(drop=True), p6_tasks)
    assert (
        sorted(other.relationships["type"]) == sorted(p6.relationships["type"]) == ["FF", "FF", "FS", "FS", "SS", "SS"]
    )
    p6_cpm = schedule(p6).frame[CPM_READING]
    assert p6_cpm.at["B", "resource_dependent"]
    pd.testing.assert_frame_equal(schedule(other).frame[CPM_READING], p6_cpm)


@pytest.mark.oracle("characterization")
def test_a_code_in_another_case_is_said_once_per_value_with_its_rows():
    """Upper case: A and D are TT_TASK (2 rows), A is TK_COMPLETE, the five others TK_NOTSTART, D is CP_PHYS
    and the five others CP_DRTN (xerkit's default); TASKPRED: SS twice, FF twice, the B->M FS in P6's case."""
    snapshot = snapshot_of(small_schedule(str.upper))
    codes = [str(warning) for warning in snapshot.load_warnings if warning.category == "codes"]
    assert codes == [
        "test.xer: TASK.status_code 'TK_COMPLETE' read as TK_Complete: P6 writes 'TK_Complete' (1 row)",
        "test.xer: TASK.status_code 'TK_NOTSTART' read as TK_NotStart: P6 writes 'TK_NotStart' (5 rows)",
        "test.xer: TASK.task_type 'TT_FINMILE' read as TT_FinMile: P6 writes 'TT_FinMile' (1 row)",
        "test.xer: TASK.task_type 'TT_MILE' read as TT_Mile: P6 writes 'TT_Mile' (1 row)",
        "test.xer: TASK.task_type 'TT_RSRC' read as TT_Rsrc: P6 writes 'TT_Rsrc' (1 row)",
        "test.xer: TASK.task_type 'TT_TASK' read as TT_Task: P6 writes 'TT_Task' (2 rows)",
        "test.xer: TASK.complete_pct_type 'CP_DRTN' read as CP_Drtn: P6 writes 'CP_Drtn' (5 rows)",
        "test.xer: TASK.complete_pct_type 'CP_PHYS' read as CP_Phys: P6 writes 'CP_Phys' (1 row)",
    ]
    assert not [
        warning for warning in snapshot_of(small_schedule(as_p6_writes)).load_warnings if warning.category == "codes"
    ]


@pytest.mark.oracle("characterization")
def test_a_relationship_type_in_another_case_is_said_with_its_rows():
    snapshot = snapshot_of(small_schedule(str.lower))
    links = [str(warning) for warning in snapshot.load_warnings if "TASKPRED" in warning.message]
    assert links == [
        "test.xer: TASKPRED.pred_type 'PR_ff' read as PR_FF: P6 writes 'PR_FF' (2 rows)",
        "test.xer: TASKPRED.pred_type 'PR_fs' read as PR_FS: P6 writes 'PR_FS' (1 row)",
        "test.xer: TASKPRED.pred_type 'PR_ss' read as PR_SS: P6 writes 'PR_SS' (2 rows)",
    ]


@pytest.mark.oracle("characterization")
def test_an_unknown_code_keeps_its_warning_and_its_reading():
    text = xer_text([todo("A", task_type="TT_X"), todo("B", task_type="TT_X"), todo("C", **FM)])
    snapshot = snapshot_of(text)
    assert [str(warning) for warning in snapshot.load_warnings if warning.category == "codes"] == [
        "test.xer: TASK.task_type 'TT_X' is not a P6 code: read as Task Dependent (2 rows)"
    ]
    assert snapshot.tasks["is_milestone"].tolist() == [False, False, True]


@pytest.mark.oracle("characterization")
def test_the_inherited_holidays_are_counted_in_words_that_agree():
    """Three holidays of the base reach the derived calendar: "3 holidays or exceptions"."""
    snapshot = snapshot_of(xer_text([todo("A")], calendars=[BASE, DERIVED]))
    assert [str(warning) for warning in snapshot.load_warnings if warning.category == "calendars"] == [
        "test.xer: calendar 31: 3 holidays or exceptions inherited from base calendar 30"
    ]


FILES = 8


def weekly_series(folder=None) -> list:
    """Eight weekly files sharing the derived calendar, file ``i`` (0-based) with ``i + 1`` TT_TASK rows."""
    texts = {}
    for week in range(FILES):
        data_date = (pd.Timestamp("2026-03-02 08:00") + pd.Timedelta(weeks=week)).strftime("%Y-%m-%d %H:%M")
        tasks = [todo(f"A{row}", task_type="TT_TASK", clndr_id="31") for row in range(week + 1)]
        options = {"sched_float_type": "FT_Total"}  # a file without the row is warned of
        texts[f"week{week + 1}.xer"] = xer_text(tasks, data_date=data_date, calendars=[BASE, DERIVED], sched=options)
    if folder is not None:
        for name, text in texts.items():
            (folder / name).write_text(text, encoding="utf-8")
    return [snapshot_of(text, source=name) for name, text in texts.items()]


@pytest.mark.oracle("characterization")
def test_the_store_gives_one_entry_per_message_with_the_files_it_comes_from():
    store = SnapshotStore(weekly_series())
    names = tuple(f"week{week}.xer" for week in range(1, FILES + 1))
    grouped = [(entry.category, entry.message, entry.files, entry.rows) for entry in store.messages]
    assert grouped == [
        ("calendars", "calendar 31: 3 holidays or exceptions inherited from base calendar 30", names, None),
        # 1 + 2 + ... + 8 = 36 rows
        ("codes", "TASK.task_type 'TT_TASK' read as TT_Task: P6 writes 'TT_Task'", names, 36),
    ]
    detail = store.messages[1].details
    assert [(warning.file, warning.rows) for warning in detail] == [(name, rows) for rows, name in enumerate(names, 1)]
    assert len(store.warnings) == 2 * FILES  # each file's own lines are kept, as written
    assert "week3.xer: TASK.task_type 'TT_TASK' read as TT_Task: P6 writes 'TT_Task' (3 rows)" in store.warnings
