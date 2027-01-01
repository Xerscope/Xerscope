"""XER-01: a cell the file fills but the reader cannot type reads as blank, as before, and is now warned of.

Hand cases: a decimal comma, a month 13, a year past the readable range (1900-2200) and an infinite number
are each read as blank and named, by table, column, count and Activity ID; a file P6 writes clean gives
no such warning; an unreadable status date says where the status date was taken from instead.
"""

import pandas as pd
import pytest
from xerkit import MON_FRI_8H, hours, snap, todo, with_second_project, xer_text

from xerscope.analysis.schedule.cpm import schedule
from xerscope.xer import build_snapshot, load_snapshot, parse_text
from xerscope.xer.validate import placeholder_clashes

pytestmark = pytest.mark.oracle("property")

WARNING = "unreadable or out of range"


def _snapshot(tasks, **kwargs):
    return load_snapshot(xer_text(tasks, **kwargs).encode(), name="a.xer")


def _unreadable(snapshot) -> list[str]:
    return [warning for warning in snapshot.warnings if WARNING in warning]


def test_each_unreadable_cell_is_read_blank_and_named():
    snapshot = _snapshot(
        [
            todo("A1", target_drtn_hr_cnt="8,5"),
            todo("A2", act_start_date="2026-13-01 08:00", target_work_qty="1e400"),
            todo("A3", act_start_date="2301-01-01 08:00"),
            todo("A4", target_drtn_hr_cnt="16"),
        ]
    )
    tasks = snapshot.activities.set_index("task_code")
    assert tasks.loc["A1", "target_drtn_hr_cnt"] != tasks.loc["A1", "target_drtn_hr_cnt"]  # NaN, as before
    assert tasks.loc[["A2", "A3"], "act_start_date"].isna().all()
    assert sorted(_unreadable(snapshot)) == [
        f"a.xer: TASK.act_start_date: 2 value(s) {WARNING}, read as blank ['A2', 'A3']",
        f"a.xer: TASK.target_drtn_hr_cnt: 1 value(s) {WARNING}, read as blank ['A1']",
        f"a.xer: TASK.target_work_qty: 1 value(s) {WARNING}, read as blank ['A2']",
    ]


def test_a_clean_file_gives_no_such_warning():
    snapshot = _snapshot([todo("A1", target_drtn_hr_cnt="8.5", act_start_date="2026-03-02 08:00")])
    assert _unreadable(snapshot) == []


def test_an_unreadable_status_date_says_where_the_status_date_comes_from():
    """last_recalc_date unreadable: the reader falls back on plan_start_date, as before, and says so."""
    snapshot = _snapshot([todo("A1")], project={"last_recalc_date": "2026-02-30 08:00"})
    assert any(
        "PROJECT.last_recalc_date '2026-02-30 08:00' unreadable or out of range: status date taken from "
        "plan_start_date" in warning
        for warning in snapshot.warnings
    ), snapshot.warnings


def test_an_unreadable_status_date_with_no_fallback_says_none_was_read():
    """last_recalc_date unreadable and no plan_start_date to fall back on (validate.unreadable_status_date:
    taken_from "" reads "none read"): the warning says no status date was read, not "taken from " nothing."""
    snapshot = _snapshot([todo("A1")], project={"last_recalc_date": "03/02/2026", "plan_start_date": ""})
    assert (
        "a.xer: PROJECT.last_recalc_date '03/02/2026' unreadable or out of range: status date none read"
        in snapshot.warnings
    )
    assert not any(warning.endswith("status date taken from ") for warning in snapshot.warnings)


def test_a_blank_only_cell_is_empty_not_unreadable():
    """validate.unreadable_cells counts a cell only if "the file fills" it: spaces or a tab are blank, so A1's
    three cells read blank with no warning; A2's "8,5" is the one unreadable value, named alone."""
    snapshot = _snapshot(
        [
            todo("A1", act_start_date="   ", target_drtn_hr_cnt="  ", target_work_qty="\t"),
            todo("A2", target_drtn_hr_cnt="8,5"),
        ]
    )
    tasks = snapshot.activities.set_index("task_code")
    assert pd.isna(tasks.loc["A1", "act_start_date"]) and pd.isna(tasks.loc["A1", "target_drtn_hr_cnt"])
    assert _unreadable(snapshot) == [f"a.xer: TASK.target_drtn_hr_cnt: 1 value(s) {WARNING}, read as blank ['A2']"]


def test_a_warning_names_the_first_five_offending_ids_and_counts_all():
    """Seven activities with a decimal comma: the count is 7, only the first five Activity IDs, in file order,
    are named (validate.LISTED = 5). The same cap for the Activity IDs that clash with a placeholder name."""
    snapshot = _snapshot([todo(f"A{number}", target_drtn_hr_cnt="8,5") for number in range(1, 8)])
    assert _unreadable(snapshot) == [
        f"a.xer: TASK.target_drtn_hr_cnt: 7 value(s) {WARNING}, read as blank ['A1', 'A2', 'A3', 'A4', 'A5']"
    ]
    clashing = pd.Series([f"[ext]{number}" for number in range(1, 8)])
    warnings: list = []
    placeholder_clashes(clashing, clashing, "a.xer", warnings)
    assert len(warnings) == 1
    assert "activity ID(s) ['[ext]1', '[ext]2', '[ext]3', '[ext]4', '[ext]5'] are also the placeholder names" in str(
        warnings[0]
    )


def _file(**kwargs):
    """A -> B, 8 h each, A finish-to-start B: the two-activity schedule of the cells below."""
    tasks = [todo("A", **hours(8)), todo("B", **hours(8))]
    kwargs.setdefault("preds", [("A", "B", "FS", 0)])
    return snap(tasks, **kwargs)


def _calendar(day_hr_cnt):
    return {
        "clndr_id": "1",
        "clndr_name": "C1",
        "day_hr_cnt": day_hr_cnt,
        "week_hr_cnt": "40",
        "clndr_data": MON_FRI_8H,
    }


# cell -> (the file that writes ``value`` in it, the warning expected for one unreadable value)
CELLS = {
    "lag": (
        lambda value: _file(preds=[("A", "B", "FS", value)]),
        f"test.xer: TASKPRED.lag_hr_cnt: 1 value(s) {WARNING}, read as 0 ['A->B']",
    ),
    "hours per day": (
        lambda value: _file(calendars=[_calendar(value)]),
        f"test.xer: CALENDAR.day_hr_cnt: 1 value(s) {WARNING}, read as 8 h/day ['1']",
    ),
    "critical float": (
        lambda value: _file(project={"critical_drtn_hr_cnt": value}),
        f"test.xer: PROJECT.critical_drtn_hr_cnt {{value!r}} {WARNING}: the threshold of the settings applies",
    ),
    "must finish by": (
        lambda value: _file(project={"plan_end_date": value}),
        f"test.xer: PROJECT.plan_end_date {{value!r}} {WARNING}: no Must Finish By",
    ),
    "expense cost": (
        lambda value: _file(costs=[{"task_code": "A", "target_cost": value}]),
        f"test.xer: PROJCOST.target_cost: 1 value(s) {WARNING}, read as blank ['A']",
    ),
}
VALID = {"must finish by": "2026-04-01 17:00"}
UNREADABLE = [(cell, value) for cell in CELLS for value in ("8,5", "abc", "1e400")]
UNREADABLE.append(("must finish by", "2026-02-30 08:00"))


@pytest.mark.parametrize(("cell", "value"), UNREADABLE)
def test_a_value_replaced_outside_task_is_said(cell, value):
    written, warning = CELLS[cell]
    assert _unreadable(written(value)) == [warning.format(value=value)]


@pytest.mark.parametrize("cell", list(CELLS))
def test_a_blank_or_valid_value_outside_task_is_silent(cell):
    written, _warning = CELLS[cell]
    assert _unreadable(written("")) == []
    assert _unreadable(written(VALID.get(cell, "8"))) == []


@pytest.mark.parametrize("cell", list(CELLS))
def test_the_warning_changes_no_value(cell):
    """Metamorphic: unreadable or blank, the typed schedule is the same."""
    written, _warning = CELLS[cell]
    unreadable, blank = written("abc"), written("")
    pd.testing.assert_frame_equal(unreadable.activities, blank.activities)
    # lag_hr_cnt is the cell as the file writes it, kept beside the typed lag_hr
    typed_links = [snapshot.relationships.drop(columns="lag_hr_cnt") for snapshot in (unreadable, blank)]
    pd.testing.assert_frame_equal(*typed_links)
    assert unreadable.work_calendars == blank.work_calendars
    assert unreadable.options["must_finish_by"] == blank.options["must_finish_by"]
    assert unreadable.options["critical_float_hr"] == blank.options["critical_float_hr"]


def test_several_unreadable_lags_are_one_warning_naming_five():
    codes = [f"T{i}" for i in range(7)]
    preds = [("T0", code, "FS", "abc") for code in codes[1:]]
    warnings = _unreadable(snap([todo(code) for code in codes], preds))
    listed = [f"T0->{code}" for code in codes[1:6]]
    assert warnings == [f"test.xer: TASKPRED.lag_hr_cnt: 6 value(s) {WARNING}, read as 0 {listed}"]


def _outbound_link(lag: str):
    """Project 1 holds A, project 2 holds X, and X follows A with ``lag`` (a link of the other project)."""
    main = xer_text([todo("A")])
    both = with_second_project(main, "U", ["X"], "2026-03-02 08:00").splitlines()
    both[-1:] = [
        "%T\tTASKPRED",
        "%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_proj_id\tpred_type\tlag_hr_cnt",
        f"%R\t1\t100\t1\t2\t1\tPR_FS\t{lag}",
        "%E",
    ]
    return build_snapshot(parse_text("\n".join(both) + "\n", source="test.xer"), project_id="1")


def test_the_lag_of_a_link_to_another_project_is_said_and_bounded():
    unreadable = _outbound_link("abc")
    assert _unreadable(unreadable) == [
        f"test.xer: TASKPRED.lag_hr_cnt: 1 value(s) {WARNING}, read as 0 ['A->[ext]100']"
    ]
    huge = _outbound_link("1e7")
    assert "test.xer: 1 relationship lag(s) not finite or above 1e+06 h ['A->[ext]100']; read as 0" in huge.warnings
    assert huge.external_links["lag_hr"].tolist() == [0.0]


@pytest.mark.parametrize(
    ("lag", "finish", "said"),
    # A: Mon 2 March 08:00-17:00, 8 h. B, 8 h: without lag Tue 3; after a 40 h lag (5 days, Tue 3
    # to Mon 9) on Tue 10 March.
    [("40,0", "2026-03-03 17:00", True), ("40.0", "2026-03-10 17:00", False)],
)
def test_a_lag_with_a_decimal_comma_is_recalculated_as_no_lag_and_said(lag, finish, said):
    snapshot = _file(preds=[("A", "B", "FS", lag)])
    assert schedule(snapshot).frame.loc["B", "ef"] == pd.Timestamp(finish)
    assert bool(_unreadable(snapshot)) is said
