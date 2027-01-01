from pathlib import Path

import pandas as pd
import pytest
from rulekit import STANDARDS, codes, run
from xerkit import active, done, hours, snap, todo, xer_text

from xerscope.analysis.schedule.cpm import FLOAT_TYPE, Options, schedule
from xerscope.xer import HEADER_TABLES, Snapshot, XerError, build_snapshot, parse_text, read_header, read_xer, xer_files
from xerscope.xer.model import CONSTRAINT, FLOAT_TYPES, filled_cells
from xerscope.xer.model.hierarchy import chain_to_top


def test_snapshot_identity(store):
    s = store.first
    assert s.project_code == "PRJ-ALPHA"
    assert s.project_name == "Usine de traitement – Phase 1"  # from the PROJWBS project node
    assert s.data_date == pd.Timestamp("2026-08-31 08:00")
    assert s.finish_date is not None


def test_types_and_units(store):
    t = store.first.tasks
    assert pd.api.types.is_datetime64_any_dtype(t["early_start_date"])
    fab = t.set_index("task_code").loc["P2030"]
    assert fab["original_d"] == 60  # 480 h / 8 h per day
    assert fab["type"] == "Task dependent"


def test_wbs_path(store):
    t = store.first.tasks.set_index("task_code")
    assert t.loc["E1010", "wbs_code"] == "ENG"
    assert t.loc["E1010", "wbs_l1"] == "ENG · Ingénierie"
    # siblings follow P6 seq_num (ENG before PRC before CIV), not the alphabet
    assert t.loc["E1010", "wbs_sort"] < t.loc["P2010", "wbs_sort"] < t.loc["C3010", "wbs_sort"]


# --- WBS paths: every lookup goes by wbs_id ----------------------------------------------------


def _node(wbs_id, parent, *, seq="1", root="N", proj="1", short=None):
    return {
        "wbs_id": wbs_id,
        "proj_id": proj,
        "wbs_short_name": short or wbs_id,
        "wbs_name": f"name {wbs_id}",
        "proj_node_flag": root,
        "parent_wbs_id": parent,
        "seq_num": seq,
    }


def _wbs_paths(nodes, task_wbs=()):
    """wbs_id -> (wbs_code, wbs_l1, wbs_sort) of the snapshot built on ``nodes``."""
    tasks = [todo(f"T{i}", wbs_id=w) for i, w in enumerate(task_wbs)] or [todo("T0")]
    s = build_snapshot(parse_text(xer_text(tasks, wbs=nodes), source="w.xer"))
    return {row.wbs_id: (row.wbs_code, row.wbs_l1, row.wbs_sort) for row in s.wbs.itertuples()}, s


def test_wbs_path_goes_by_id_not_by_short_name():
    """Three nodes share one short name, as P6 allows under different parents: each path is built
    from the node's own id up, so B (child of A) is S.S and C (child of the root) is S."""
    paths, _ = _wbs_paths(
        [_node("R", "", root="Y"), _node("A", "R", short="S"), _node("B", "A", short="S"), _node("C", "R", short="S")]
    )
    assert paths["A"] == ("S", "S · name A", "000001")
    assert paths["B"] == ("S.S", "S · name A", "000001.000001")
    assert paths["C"] == ("S", "S · name C", "000001")


def test_wbs_path_stops_at_the_project_node_and_sorts_by_seq_num():
    """The project node (proj_node_flag Y) is not part of the path; siblings sort by seq_num, so
    Z (seq 1) comes before A (seq 2) whatever their names."""
    paths, _ = _wbs_paths([_node("R", "", root="Y"), _node("Z", "R", seq="1"), _node("A", "R", seq="2")])
    assert paths["R"] == ("", "", "")
    assert paths["Z"][2] < paths["A"][2]


@pytest.mark.parametrize(
    ("case", "nodes", "expected"),
    [
        (
            "parent not in the file: the path stops at the last known node",
            [_node("R", "", root="Y"), _node("A", "GONE"), _node("B", "A")],
            {"A": "A", "B": "A.B"},
        ),
        (
            "parent in another project: not followed",
            [_node("R", "", root="Y"), _node("X", "", proj="2"), _node("A", "X")],
            {"A": "A"},
        ),
        (
            "no project node: the path runs to the top",
            [_node("A", ""), _node("B", "A"), _node("C", "B")],
            {"A": "A", "B": "A.B", "C": "A.B.C"},
        ),
        (
            "a node its own parent: one step, the walk does not spin",
            [_node("R", "", root="Y"), _node("A", "A")],
            {"A": "A"},
        ),
        (
            "two nodes each the other's parent: the walk stops on the first node seen twice",
            [_node("R", "", root="Y"), _node("A", "B"), _node("B", "A")],
            {"A": "B.A", "B": "A.B"},
        ),
    ],
)
def test_wbs_path_on_a_damaged_tree(case, nodes, expected):
    """P6 writes a tree under one project node; a hand-edited file may not. Each shape ends, in a
    path built from the ids that exist, and never reads a node of another project."""
    paths, _ = _wbs_paths(nodes)
    assert {wbs_id: paths[wbs_id][0] for wbs_id in expected} == expected, case


def test_a_wbs_loop_is_named_in_the_warnings():
    """P6 refuses a hierarchy loop (Oracle error reference PRM 009009044: "You cannot create a
    hierarchy loop"), so a loop comes from a damaged or hand-edited file. Its paths are then
    made up (A shows under B and B under A, neither under the project) and so are the groupings
    by top level: the loop is named, the file still loads. None of the 394 reference exports has one."""
    _, s = _wbs_paths([_node("R", "", root="Y"), _node("A", "B"), _node("B", "A"), _node("C", "R")])
    assert [w for w in s.warnings if "WBS" in w] == [
        "w.xer: WBS loop through ['A', 'B']: their paths and top levels are not reliable"
    ]
    _, s = _wbs_paths([_node("R", "", root="Y"), _node("A", "A")])  # its own parent: a loop of one
    assert [w for w in s.warnings if "WBS" in w] == [
        "w.xer: WBS loop through ['A']: their paths and top levels are not reliable"
    ]
    # a node leading into the loop is not part of it: only A and B are named
    _, s = _wbs_paths([_node("R", "", root="Y"), _node("A", "B"), _node("B", "A"), _node("D", "A")])
    assert [w for w in s.warnings if "WBS" in w] == [
        "w.xer: WBS loop through ['A', 'B']: their paths and top levels are not reliable"
    ]
    _, s = _wbs_paths([_node("R", "", root="Y"), _node("A", "R"), _node("B", "A")])
    assert not [w for w in s.warnings if "WBS" in w]


def test_an_activity_on_an_unknown_wbs_gets_no_path():
    """TASK.wbs_id naming no PROJWBS row: blank path, the activity is kept."""
    _, s = _wbs_paths([_node("R", "", root="Y"), _node("A", "R")], task_wbs=["A", "NOPE"])
    t = s.tasks.set_index("task_code")
    assert t.loc["T0", "wbs_code"] == "A" and t.loc["T1", "wbs_code"] == "" and len(t) == 2


def test_relationships_use_codes_and_days(store):
    r = store.first.relationships
    lead = r[(r["pred_code"] == "E1040") & (r["succ_code"] == "E1050")].iloc[0]
    assert lead["type"] == "FS"
    assert lead["lag_d"] == -3


def test_hard_constraint_flag(store):
    t = store.first.tasks.set_index("task_code")
    assert t.loc["X4050", "has_hard_constraint"]  # CS_MEOB = finish on or before
    assert not t.loc["P2040", "has_hard_constraint"]  # CS_MSOA = soft


def test_completed_tasks_have_no_float(store):
    t = store.latest.activities
    assert t.loc[t["is_complete"], "total_float_d"].isna().all()


def test_blank_data_date_falls_back_to_planned_start():
    xer = (
        "ERMHDR\t23.12\t2026-10-20\n"
        "%T\tPROJECT\n%F\tproj_id\tproj_short_name\tlast_recalc_date\tplan_start_date\n"
        "%R\t1\tP\t\t2026-09-01 08:00\n"
        "%T\tTASK\n%F\ttask_id\tproj_id\ttask_code\ttask_name\ttask_type\tstatus_code\n"
        "%R\t1\t1\tA\tA\tTT_Task\tTK_NotStart\n"
        "%E\n"
    )
    s = build_snapshot(parse_text(xer))
    assert s.data_date == pd.Timestamp("2026-09-01 08:00")
    assert s.data_date_source == "plan_start_date"


def _xer(project_extra: dict, sched: dict | None = None, tasks=None, preds=None):
    """Minimal XER text (see xerkit.xer_text); ``project_extra`` overrides PROJECT columns."""
    return xer_text(tasks or [], preds or (), project=project_extra, sched=sched)


TASKS = [  # A is critical by float and on the driving path, B is 40 h and C 48 h from critical
    {"task_code": "A", "clndr_id": "C8", "total_float_hr_cnt": "0", "driving_path_flag": "Y"},
    {"task_code": "B", "clndr_id": "C10", "total_float_hr_cnt": "40", "driving_path_flag": "N"},
    {"task_code": "C", "clndr_id": "C8", "total_float_hr_cnt": "48", "driving_path_flag": "Y"},
]


def test_critical_uses_project_float_threshold_in_hours():
    s = build_snapshot(
        parse_text(_xer({"critical_path_type": "CT_TotFloat", "critical_drtn_hr_cnt": "40"}, tasks=TASKS))
    )
    crit = s.activities.set_index("task_code")["is_critical"].to_dict()
    assert crit == {"A": True, "B": True, "C": False}  # 0 h, 40 h <= 40 h; 48 h > 40 h


def test_critical_can_be_longest_path():
    s = build_snapshot(
        parse_text(_xer({"critical_path_type": "CT_DrivPath", "critical_drtn_hr_cnt": "0"}, tasks=TASKS))
    )
    crit = s.activities.set_index("task_code")["is_critical"].to_dict()
    assert crit == {"A": True, "B": False, "C": True}  # driving_path_flag, not float


def test_options_keep_the_raw_project_fields_they_derive_from():
    """``options["project"]`` holds the PROJECT strings as written, "" when absent, so a page
    can tell a stored CT_TotFloat from the default one."""
    s = build_snapshot(
        parse_text(_xer({"critical_path_type": "CT_TotFloat", "critical_drtn_hr_cnt": "40"}, tasks=TASKS))
    )
    assert s.options["project"] == {
        "critical_path_type": "CT_TotFloat",
        "critical_drtn_hr_cnt": "40",
        "plan_end_date": "",
    }
    s = build_snapshot(parse_text(_xer({}, tasks=TASKS)))
    assert s.options["project"]["critical_path_type"] == "" and s.options["critical_path_type"] == "CT_TotFloat"


def test_scheduling_options_of_another_project_only_warn_that_p6_defaults_are_used():
    """SCHEDOPTIONS holds a row for project 1 (Actual Dates) and none for project 2: project 2
    is scheduled under P6's defaults (Retained Logic), and the file says so."""
    from xerkit import with_second_project

    text = with_second_project(
        xer_text([todo("A")], sched={"sched_retained_logic": "N", "sched_progress_override": "N"}),
        "B",
        ["X"],
        "2026-03-02 08:00",
    )
    first = build_snapshot(parse_text(text, source="t.xer"), project_code="T")
    assert first.options["progressed"] == "actual_dates"
    assert not any("SCHEDOPTIONS" in w for w in first.warnings)
    second = build_snapshot(parse_text(text, source="t.xer"), project_code="B")
    assert second.options["progressed"] == "retained_logic" and second.options["sched"] == {}
    assert "t.xer: SCHEDOPTIONS has no row for project B: P6's default scheduling options used" in second.warnings
    assert "has_schedoptions" not in second.options


def test_critical_defaults_to_zero_float_when_project_is_silent():
    s = build_snapshot(parse_text(_xer({}, tasks=TASKS)))
    assert s.activities.set_index("task_code")["is_critical"].to_dict() == {"A": True, "B": False, "C": False}


@pytest.mark.parametrize("setting", ["rcal_Predecessor", "rcal_Successor", "rcal_24Hour", "rcal_ProjDefault"])
def test_lag_days_use_the_predecessor_calendar_whatever_the_lag_calendar(setting):
    """Oracle (Schedule Options): "Lag entered in a unit other than hours is converted to
    hours based on the predecessor activity's calendar." The lag calendar option only
    decides where the CPM counts the lag (analysis/schedule/cpm/)."""
    lag_days = 30 / 8  # pred A on C8
    xer = _xer(
        {},
        {"sched_calendar_on_relationship_lag": setting},
        tasks=TASKS,
        preds=[("A", "B", "FS", 30)],
    )
    s = build_snapshot(parse_text(xer))
    assert s.options["lag_calendar"] == setting
    assert s.relationships.loc[0, "lag_d"] == pytest.approx(lag_days)


def test_start_finish_follow_p6_columns_after_leveling():
    """Oracle: Start = actual start, else the remaining early start once scheduled; leveling
    moves the remaining early dates away from the early dates."""
    s = snap(
        [
            todo(
                "A",
                early_start_date="2026-03-02 08:00",
                early_end_date="2026-03-13 17:00",
                restart_date="2026-03-09 08:00",
                reend_date="2026-03-20 17:00",
            ),
            active(
                "B", early_start_date="2026-03-02 08:00", restart_date="2026-03-02 08:00", reend_date="2026-03-06 17:00"
            ),
        ]
    )
    a = s.activities.set_index("task_code")
    assert a.at["A", "start"] == pd.Timestamp("2026-03-09 08:00")
    assert a.at["A", "finish"] == pd.Timestamp("2026-03-20 17:00")
    assert a.at["B", "start"] == pd.Timestamp("2026-02-23 08:00")  # actual start
    assert a.at["B", "finish"] == pd.Timestamp("2026-03-06 17:00")


def test_parser_reports_rows_longer_than_their_header():
    raw = parse_text("ERMHDR\t23.12\n%T\tX\n%F\ta\tb\n%R\t1\t2\textra\n%R\t3\n", source="t.xer")
    assert raw.tables["X"].values.tolist() == [["1", "2"], ["3", ""]]
    assert any("more fields" in w for w in raw.warnings)


# --- minimal XERs: columns missing from a table ------------------------------------


def drop_column(text: str, table: str, column: str) -> str:
    """Remove one column from one table of an XER text (its %F field and every %R value)."""
    out, in_table, idx = [], False, -1
    for line in text.split("\n"):
        parts = line.split("\t")
        if parts[0] == "%T":
            in_table = parts[1] == table
        elif in_table and parts[0] == "%F":
            idx = parts.index(column) if column in parts else -1
            if idx >= 0:
                del parts[idx]
        elif in_table and parts[0] == "%R" and idx >= 0:
            del parts[idx]
        out.append("\t".join(parts))
    return "\n".join(out)


def _linked_text() -> str:
    return xer_text([active("A"), active("B"), active("C")], [("A", "B", "FS", 8), ("B", "C", "SS", 16)])


def _rels(s):
    return s.relationships[["pred_code", "succ_code", "type", "lag_hr", "is_external"]].values.tolist()


@pytest.mark.parametrize("column", ["proj_id", "pred_proj_id"])
def test_taskpred_without_project_column_is_derived(column):
    full = build_snapshot(parse_text(_linked_text(), source="t.xer"))
    s = build_snapshot(parse_text(drop_column(_linked_text(), "TASKPRED", column), source="t.xer"))
    assert _rels(s) == _rels(full) and len(s.relationships) == 2
    assert any(f"TASKPRED.{column} missing" in w for w in s.warnings)


def test_task_without_proj_id_takes_the_only_project():
    s = build_snapshot(parse_text(drop_column(_linked_text(), "TASK", "proj_id"), source="t.xer"))
    assert len(s.activities) == 3 and len(s.relationships) == 2
    assert any("TASK.proj_id missing" in w for w in s.warnings)


def test_task_without_proj_id_and_several_projects_raises():
    project_row = next(line for line in _linked_text().split("\n") if line.startswith("%R\t1\tT\t"))
    text = _linked_text().replace(project_row, f"{project_row}\n%R\t2\tU", 1)  # a second project, no task
    with pytest.raises(XerError, match=r"t\.xer.*TASK.*proj_id"):
        build_snapshot(parse_text(drop_column(text, "TASK", "proj_id"), source="t.xer"))


def test_task_without_task_code_raises_xer_error():
    with pytest.raises(XerError, match="table TASK has no column task_code"):
        build_snapshot(parse_text(drop_column(_linked_text(), "TASK", "task_code"), source="t.xer"))


@pytest.mark.parametrize(
    ("table", "column", "loads"),
    [
        ("TASK", "task_id", False),
        ("TASK", "task_code", False),
        ("TASK", "proj_id", True),
        ("TASK", "status_code", True),
        ("TASKPRED", "task_id", False),
        ("TASKPRED", "pred_task_id", False),
        ("TASKPRED", "proj_id", True),
        ("TASKPRED", "pred_proj_id", True),
        ("PROJECT", "proj_id", False),
        ("PROJECT", "proj_short_name", True),
        ("CALENDAR", "clndr_id", False),
        ("PROJWBS", "proj_id", False),
        ("PROJWBS", "wbs_id", False),
        ("TASKRSRC", "task_id", False),
    ],
)
def test_a_missing_column_loads_or_is_refused_by_its_name(table, column, loads):
    text = xer_text(
        [active("A"), active("B")],
        [("A", "B", "FS", 0)],
        rsrc=["A"],
        wbs=[{"wbs_id": "10", "proj_id": "1", "wbs_short_name": "W", "wbs_name": "W", "proj_node_flag": "Y"}],
    )
    raw = parse_text(drop_column(text, table, column), source="t.xer")
    if loads:
        assert len(build_snapshot(raw).tasks) == 2
        return
    with pytest.raises(XerError, match=f"table {table} has no column {column}"):
        build_snapshot(raw)


def test_parser_keeps_only_the_tables_asked_for():
    text = xer_text([{"task_code": "A"}, {"task_code": "B"}])
    full, light = parse_text(text), parse_text(text, keep=HEADER_TABLES)
    assert set(light.tables) == {"PROJECT", "TASK"} < set(full.tables)
    assert light.table("PROJECT").equals(full.table("PROJECT"))
    task = full.table("TASK")  # projected columns stay in file order
    assert light.table("TASK").equals(task[[c for c in task.columns if c in ("task_id", "task_code", "proj_id")]])
    assert light.warnings == full.warnings


def _two_projects(main: dict, other: dict) -> str:
    """One file, two projects: ``main`` (proj_id 1, 3 tasks) and ``other`` (proj_id 2, 2 tasks)."""
    tasks = [{"task_code": c} for c in ("A1", "A2", "A3")]
    tasks += [{"task_code": c, "task_id": str(100 + i), "proj_id": "2"} for i, c in enumerate(("B1", "B2"))]
    text = xer_text(tasks, project=main)
    second = xer_text([], project={"proj_id": "2", **other}).splitlines()
    row = second[second.index("%T\tPROJECT") + 2]
    lines = text.splitlines()
    lines.insert(lines.index("%T\tPROJECT") + 3, row)
    return "\n".join(lines) + "\n"


HEADER_CASES = {
    "one project": xer_text([{"task_code": "A"}], data_date="2026-03-02 08:00"),
    "no recalc date": xer_text(
        [{"task_code": "A"}], project={"last_recalc_date": "", "plan_start_date": "2026-01-05 08:00"}
    ),
    "two projects": _two_projects(
        {"proj_short_name": "UPD"}, {"proj_short_name": "BL", "last_recalc_date": "2025-12-01 08:00"}
    ),
}


def _same_as_snapshot(raw_full, raw_light):
    header, snapshot = read_header(raw_light), build_snapshot(raw_full)
    assert (header.project_code, header.selected_by, header.project_task_counts) == (
        snapshot.project_code,
        snapshot.selected_by,
        snapshot.project_task_counts,
    )
    assert (header.data_date, header.data_date_source) == (snapshot.data_date, snapshot.data_date_source)
    return header


@pytest.mark.parametrize("case", HEADER_CASES)
def test_header_takes_what_build_snapshot_takes(case):
    text = HEADER_CASES[case]
    header = _same_as_snapshot(parse_text(text, source=case), parse_text(text, source=case, keep=HEADER_TABLES))
    if case == "two projects":
        assert header.project_task_counts == {"1": 3, "2": 2} and header.selected_by == "most TASK rows"
        assert header.project_codes == {"1": "UPD", "2": "BL"}
    if case == "no recalc date":
        assert header.data_date_source == "plan_start_date"


def _default(text: str):
    snapshot = build_snapshot(parse_text(text, source="two.xer"))
    return snapshot.project_id, snapshot.selected_by


def test_a_baseline_copy_with_as_many_activities_is_not_the_default():
    from file_projects import two_projects

    # project 2 is named by project 1's sum_base_proj_id and copied from it (orig_proj_id)
    text = two_projects(baseline_date="2026-03-02 08:00")
    assert _default(text) == ("1", "only project not a baseline copy")


def test_a_baseline_copy_with_more_activities_and_the_same_code_is_not_the_default():
    from file_projects import two_projects

    text = two_projects(baseline_code="UPD", baseline_ids=("A1", "A2", "A3"), baseline_date="2026-03-02 08:00")
    assert _default(text) == ("1", "only project not a baseline copy")
    chosen = build_snapshot(parse_text(text, source="two.xer"), project_code="UPD")
    assert (chosen.project_id, chosen.selected_by) == ("1", "chosen")


def test_a_copy_named_only_by_orig_proj_id_is_set_aside():
    from file_projects import two_projects

    text = two_projects(pointer="", baseline_ids=("A1", "A2", "A3"), baseline_date="2026-03-02 08:00")
    assert _default(text)[0] == "1"


def test_of_two_unrelated_projects_the_most_tasks_win():
    from file_projects import two_projects

    # project 2 has a later data date but fewer activities (a small project of the portfolio)
    text = two_projects(pointer="", original="", baseline_ids=("B1",), baseline_date="2026-03-09 08:00")
    assert _default(text) == ("1", "most TASK rows")


def test_as_many_tasks_then_latest_data_date_then_file_order():
    from file_projects import two_projects

    text = two_projects(pointer="", original="", baseline_ids=("B1", "B2"), baseline_date="2026-03-09 08:00")
    assert _default(text) == ("2", "latest data date")
    text = two_projects(pointer="", original="", baseline_ids=("B1", "B2"), baseline_date="2026-03-02 08:00")
    assert _default(text) == ("1", "first in file")


def test_when_every_project_is_a_baseline_copy_the_most_tasks_win():
    from file_projects import two_projects

    # each names the other: no project is left, the old rule applies (TASK rows, then file order)
    text = two_projects(original="", baseline_ids=("B1", "B2", "B3"), baseline_date="2026-03-02 08:00")
    lines = text.splitlines()
    at = lines.index("%T\tPROJECT")
    fields = lines[at + 1].split("\t")[1:]
    for i in (at + 2, at + 3):
        row = dict(zip(fields, lines[i].split("\t")[1:], strict=True))
        row["sum_base_proj_id"] = "2" if row["proj_id"] == "1" else "1"
        lines[i] = "%R\t" + "\t".join(row[f] for f in fields)
    assert _default("\n".join(lines) + "\n") == ("2", "most TASK rows, every project a baseline copy")


def test_header_matches_build_snapshot_on_sample_and_reference_files(sample_dir):
    from reference.sources import FILES

    data = Path(__file__).parent / "reference" / "data"
    paths = xer_files(sample_dir) + [data / name for name in FILES if (data / name).suffix.lower() == ".xer"]
    checked = 0
    for path in paths:
        if not path.exists():
            continue
        try:
            full = read_xer(path)
            build_snapshot(full)
        except XerError:
            with pytest.raises(XerError):
                read_header(read_xer(path, keep=HEADER_TABLES))
            continue
        _same_as_snapshot(full, read_xer(path, keep=HEADER_TABLES))
        checked += 1
    assert checked >= len(xer_files(sample_dir))


# --- P6 activity codes (ACTVTYPE, ACTVCODE, TASKACTV) ----------------------------------------

CODES = [
    ("A", "Zone", "B1/L1"),
    ("A", "Discipline", "CIV"),
    ("B", "Zone", "B1/L2"),
    ("C", "Zone", "B2"),
    ("C", "Discipline", "MEC"),
]


def _value_id(s, code_type: str, value: str) -> str:
    values = s.code_values
    return values[(values["code_type"] == code_type) & (values["value"] == value)]["code_id"].iloc[0]


def test_activity_codes_are_read_per_activity_with_their_hierarchy():
    s = snap([todo("A"), todo("B"), todo("C"), todo("D")], codes=CODES)
    assert sorted(s.code_values["code_type"].unique()) == ["Discipline", "Zone"]
    zone = s.code_values[s.code_values["code_type"] == "Zone"].set_index("value")
    assert zone.loc["L1", "parent_id"] == zone.loc["B1", "code_id"] and zone.loc["B1", "parent_id"] == ""
    assert sorted(map(tuple, s.task_codes[["task_code", "code_type"]].to_numpy())) == [
        ("A", "Discipline"), ("A", "Zone"), ("B", "Zone"), ("C", "Discipline"), ("C", "Zone"),
    ]  # fmt: skip


def test_a_code_value_selects_the_activities_assigned_that_exact_value():
    # as P6's "equals": a parent value does not take the activities of its sub-values
    s = snap([todo("A"), todo("B"), todo("C"), todo("D")], codes=CODES)
    assert s.tasks_with_codes("Zone", [_value_id(s, "Zone", "L1")]) == {"A"}
    assert s.tasks_with_codes("Zone", [_value_id(s, "Zone", "B1")]) == set()  # B1 holds L1, L2: none is B1 itself
    assert s.tasks_with_codes("Discipline", [_value_id(s, "Discipline", v) for v in ("CIV", "MEC")]) == {"A", "C"}
    assert s.tasks_with_codes("Zone", []) == set()


def test_a_file_without_activity_codes_has_none():
    s = snap([todo("A")])
    assert s.code_values.empty and s.task_codes.empty
    assert s.tasks_with_codes("Zone", ["7000"]) == set()


@pytest.mark.parametrize(("code", "name"), [("", "blank"), ("TK_Suspended", "'TK_Suspended'")])
def test_unknown_status_code_warns_and_reads_as_started(code, name):
    s = snap([todo("A", status_code=code), todo("B", status_code=code), todo("C")])
    assert [w for w in s.warnings if "status_code" in w] == [
        f"test.xer: TASK.status_code {name} is not a P6 code: read as started (2 rows)"
    ]
    assert s.tasks.set_index("task_code")["is_started"].to_dict() == {"A": True, "B": True, "C": False}


def test_p6_status_codes_do_not_warn():
    s = snap([todo("A"), active("B"), done("C")])
    assert not [w for w in s.warnings if "not a P6 code" in w]


def test_unknown_percent_complete_type_warns_and_reads_as_physical():
    """Oracle names a fourth type, Scope (from Oracle Primavera Cloud; its XER code is not
    documented): any code but CP_Phys / CP_Drtn / CP_Units reads the physical %, and says so."""
    s = snap(
        [todo("A", complete_pct_type="CP_Scope", phys_complete_pct="30"), todo("B"), todo("C", complete_pct_type="")]
    )
    assert [w for w in s.warnings if "complete_pct_type" in w] == [
        "test.xer: TASK.complete_pct_type 'CP_Scope' is not a P6 code: % complete read as Physical (1 row)"
    ]
    assert s.tasks.set_index("task_code").at["A", "pct_complete"] == 30.0


def test_unknown_task_type_warns_once_per_code():
    """TT_TASK is P6's TT_Task in another case: read as it, and said (tests/test_reading_messages.py);
    TT_X is no P6 code: read as Task Dependent."""
    s = snap([todo("A", task_type="TT_TASK"), todo("B", task_type="TT_TASK"), todo("C", task_type="TT_X"), todo("D")])
    assert [w for w in s.warnings if "task_type" in w] == [
        "test.xer: TASK.task_type 'TT_TASK' read as TT_Task: P6 writes 'TT_Task' (2 rows)",
        "test.xer: TASK.task_type 'TT_X' is not a P6 code: read as Task Dependent (1 row)",
    ]
    assert not s.tasks[["is_milestone", "is_loe", "is_wbs_summary"]].any().any()


def test_unknown_pred_type_warns_and_keeps_its_code():
    s = snap([todo("A"), todo("B"), todo("C")], [("A", "B", "FS", 0), ("B", "C", "XX", 0)])
    assert [w for w in s.warnings if "pred_type" in w] == [
        "test.xer: TASKPRED.pred_type 'PR_XX' is not a P6 code: "
        "kept with its code, ignored by the recalculation (1 row)"
    ]
    assert sorted(s.relationships["type"]) == ["FS", "PR_XX"]


def test_taskrsrc_without_task_id_raises_xer_error():
    text = xer_text([todo("A")], rsrc=["A"])
    with pytest.raises(XerError, match="table TASKRSRC has no column task_id"):
        build_snapshot(parse_text(drop_column(text, "TASKRSRC", "task_id"), source="t.xer"))


def test_blank_task_units_fall_back_to_assignments_column_by_column():
    s = snap(
        [todo("A", target_work_qty="40"), todo("B"), todo("C"), todo("D", act_work_qty="5")],
        rsrc=["A", "B", "D"],
    )
    assert s.options["labor_source"] == "TASK+TASKRSRC"
    labour = s.activities.set_index("task_code")[["labor_budget_hr", "labor_actual_hr"]]
    assert labour.to_dict("index") == {
        "A": {"labor_budget_hr": 40, "labor_actual_hr": 0},
        "B": {"labor_budget_hr": 80, "labor_actual_hr": 0},
        "C": {"labor_budget_hr": 0, "labor_actual_hr": 0},
        "D": {"labor_budget_hr": 80, "labor_actual_hr": 5},
    }


def test_blank_task_units_without_assignments_are_zero():
    s = snap([todo("A", target_work_qty="40"), todo("B", act_work_qty="5")])
    assert s.options["labor_source"] == "TASK"
    labour = s.activities.set_index("task_code")[["labor_budget_hr", "labor_actual_hr"]]
    assert labour.to_dict("index") == {
        "A": {"labor_budget_hr": 40, "labor_actual_hr": 0},
        "B": {"labor_budget_hr": 0, "labor_actual_hr": 5},
    }


def _with_tables(text: str, extra: str) -> str:
    """``text`` with more %T tables before its end line (nothing after %E is read)."""
    return text.replace("%E", extra + "%E")


UDF_TYPES = (
    "%T\tUDFTYPE\n%F\tudf_type_id\ttable_name\tudf_type_label\tlogical_data_type\n"
    "%R\t7\tTASK\tLocation\tFT_TEXT\n%R\t8\tTASK\tCrew size\tFT_INT\n%R\t9\tTASKRSRC\tSupplier\tFT_TEXT\n"
)


def test_user_defined_fields_are_listed_with_their_values_and_the_activities_that_carry_one():
    """Three activities A, B, C (task_id 1, 2, 3). Location (text, on TASK): "Zone 1" on A and B, "Zone 2"
    on C and on an activity the file no longer holds (id 99), and one row of another project, left out: 4
    values, 2 different, 3 activities. Crew size (integer, on TASK): 4 on A, the row written twice: 2 values,
    1 different, 1 activity. Supplier (text, on TASKRSRC): one row whose object id is 1, an assignment's
    though it reads like A's: 1 value, 1 different, no activity."""
    values = (
        "%T\tUDFVALUE\n%F\tudf_type_id\tfk_id\tproj_id\tudf_date\tudf_number\tudf_text\tudf_code_id\n"
        "%R\t7\t1\t1\t\t\tZone 1\t\n%R\t7\t2\t1\t\t\tZone 1\t\n%R\t7\t3\t1\t\t\tZone 2\t\n"
        "%R\t7\t99\t1\t\t\tZone 2\t\n%R\t7\t1\t2\t\t\tZone 9\t\n"
        "%R\t8\t1\t1\t\t4\t\t\n%R\t8\t1\t1\t\t4\t\t\n%R\t9\t1\t1\t\t\tACME\t\n"
    )
    text = _with_tables(xer_text([todo("A"), todo("B"), todo("C")]), UDF_TYPES + values)
    fields = build_snapshot(parse_text(text, source="test.xer")).udf_fields
    assert fields.columns.tolist() == [
        "udf_type_id", "label", "table_name", "data_type", "values", "distinct_values", "tasks"
    ]  # fmt: skip
    assert fields.to_numpy().tolist() == [
        ["7", "Location", "TASK", "FT_TEXT", 4, 2, 3],
        ["8", "Crew size", "TASK", "FT_INT", 2, 1, 1],
        ["9", "Supplier", "TASKRSRC", "FT_TEXT", 1, 1, 0],
    ]


def test_a_file_without_user_defined_field_values_lists_none():
    """No UDFVALUE table, then UDFTYPE alone (fields defined, none filled): nothing to list either way."""
    assert snap([todo("A")]).udf_fields.empty
    text = _with_tables(xer_text([todo("A")]), UDF_TYPES)
    assert build_snapshot(parse_text(text, source="test.xer")).udf_fields.empty


def test_a_user_defined_field_value_whose_field_is_not_in_the_file_is_still_counted():
    """UDFVALUE without UDFTYPE (a truncated export): the row is counted, its label, table and type blank,
    and no activity is claimed since the table of its objects is unknown."""
    values = "%T\tUDFVALUE\n%F\tudf_type_id\tfk_id\tproj_id\tudf_text\n%R\t7\t1\t1\tZone 1\n"
    text = _with_tables(xer_text([todo("A")]), values)
    fields = build_snapshot(parse_text(text, source="test.xer")).udf_fields
    assert fields.to_numpy().tolist() == [["7", "", "", "", 1, 1, 0]]


@pytest.mark.oracle("property")
def test_a_missing_predecessor_without_pred_proj_id_is_a_corrupt_link_not_an_external_one():
    """With TASKPRED.pred_proj_id absent, a predecessor that has no TASK row gets no project: the link is
    corrupt (warned, ignored), not a link to another project (dropped without a word, counted apart)."""
    text = drop_column(
        xer_text([active("A"), active("B")], [("A", "B", "FS", 0), ("99", "B", "FS", 0)]), "TASKPRED", "pred_proj_id"
    )
    s = build_snapshot(parse_text(text, source="t.xer"))
    assert any("1 relationship(s) to a task not in the file" in w for w in s.warnings)
    assert s.external_links_dropped == 0
    assert _rels(s) == [["A", "B", "FS", 0, False]]


@pytest.mark.oracle("standard")
def test_a_secondary_hard_constraint_sets_the_hard_constraint_flag():
    """HARD_CONSTRAINTS (xer/model/codes.py: MSO, MFO, SNLT, FNLT, mandatory start and finish) read on the primary
    or the secondary constraint: Start on or after (soft) + Finish on or before (hard) is hard."""
    tasks = [
        todo("A", cstr_type="CS_MSOA", cstr_type2="CS_MEOB"),  # soft primary, hard secondary
        todo("B", cstr_type="", cstr_type2="CS_MSOA"),  # soft secondary only
        todo("C", cstr_type="CS_MSOB", cstr_type2=""),  # hard primary only
        todo("D", cstr_type="", cstr_type2=""),  # none
    ]
    flags = snap(tasks).tasks.set_index("task_code")["has_hard_constraint"]
    assert flags.to_dict() == {"A": True, "B": False, "C": True, "D": False}


@pytest.mark.oracle("property")
def test_a_completed_task_has_neither_total_nor_free_float():
    """A finished activity has no float to give; an open one with the same 16 h on the 8 h calendar has 2 days."""
    float_hours = {"total_float_hr_cnt": "16", "free_float_hr_cnt": "16"}
    tasks = [done("A", **float_hours), todo("B", **float_hours)]
    rows = snap(tasks).tasks.set_index("task_code")
    assert rows.loc["B", "total_float_d"] == 2.0 and rows.loc["B", "free_float_d"] == 2.0
    assert pd.isna(rows.loc["A", "total_float_d"]) and pd.isna(rows.loc["A", "free_float_d"])


# one activity per constraint code, dated, the same code in the slot under test
CONSTRAINED = {f"T{i}": code for i, code in enumerate(CONSTRAINT)}


def _constrained(slot: str, spelled) -> Snapshot:
    date_column = "cstr_date" if slot == "cstr_type" else "cstr_date2"
    tasks = [
        todo(code, **{slot: spelled(cstr_type), date_column: "2026-04-01 08:00"}, **hours(8))
        for code, cstr_type in CONSTRAINED.items()
    ]
    return snap(tasks)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("slot", ["cstr_type", "cstr_type2"])
def test_a_constraint_code_in_another_case_reads_as_p6s(slot):
    as_p6, lower = _constrained(slot, str), _constrained(slot, str.lower)
    pd.testing.assert_frame_equal(lower.activities, as_p6.activities)
    pd.testing.assert_frame_equal(schedule(lower).frame, schedule(as_p6).frame)
    for standard in STANDARDS.values():
        for metric in standard.metrics:
            given, expected = (run(standard, metric.id, s) for s in (lower, as_p6))
            assert (given.value, given.numerator, given.status) == (expected.value, expected.numerator, expected.status)
    assert sorted(w for w in lower.warnings if f"TASK.{slot} " in w) == sorted(
        f"test.xer: TASK.{slot} {code.lower()!r} read as {code}: P6 writes {code!r} (1 row)" for code in CONSTRAINT
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("cstr_type", "cstr_date", "column", "expected"),
    [
        # 8 h activity, data date Mon 2026-03-02 08:00; a mandatory start on Wed 1 April 08:00
        ("cs_mandstart", "2026-04-01 08:00", "es", "2026-04-01 08:00"),
        # finish on Wed 1 April 17:00, 8 h after its 08:00 start
        ("cs_meo", "2026-04-01 17:00", "ef", "2026-04-01 17:00"),
    ],
)
def test_a_constraint_code_in_another_case_moves_the_dates(cstr_type, cstr_date, column, expected):
    s = snap([todo("A", cstr_type=cstr_type, cstr_date=cstr_date, **hours(8))])
    assert schedule(s).frame.loc["A", column] == pd.Timestamp(expected)


@pytest.mark.oracle("standard")
def test_hard_constraints_written_in_another_case_are_counted():
    """Check Schedule help (P6 Professional 24): "Hard constraints are Mandatory Start, Start On,
    Mandatory Finish, and Finish On." Start On or After is not."""
    written = ["cs_mso", "cs_meo", "cs_mandstart", "cs_mandfin", "cs_msoa"]
    s = snap([todo(f"T{i}", cstr_type=code, cstr_date="2026-04-01 08:00") for i, code in enumerate(written)])
    assert codes(run(STANDARDS["P6"], "P6-02", s)) == ["T0", "T1", "T2", "T3"]


def _assigned(own_type: str, resource_type: str = "") -> Snapshot:
    """A has one 8 h assignment of R1 and blank TASK hours."""
    return snap(
        [todo("A", **hours(8))],
        assign=[{"task_code": "A", "rsrc_id": "R1", "rsrc_type": own_type, "target_qty": "8"}],
        resources=[{"rsrc_id": "901", "rsrc_type": resource_type}],
    )


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("own_type", "resource_type"), [("rt_labor", ""), ("", "rt_labor")])
def test_a_resource_type_in_another_case_counts_its_hours(own_type, resource_type):
    s = _assigned(own_type, resource_type)
    assert s.activities["labor_budget_hr"].tolist() == [8.0]
    assert s.assignments["rsrc_type"].tolist() == ["RT_Labor"]
    assert [w for w in s.warnings if "rsrc_type" in w] == [
        "test.xer: TASKRSRC or RSRC rsrc_type 'rt_labor' read as RT_Labor: P6 writes 'RT_Labor' (1 row)"
    ]


@pytest.mark.oracle("property")
@pytest.mark.parametrize("own_type", ["RT_BOGUS", "Role"])
def test_an_unknown_resource_type_is_said_and_counted_in_neither_column(own_type):
    s = _assigned(own_type)
    activity = s.activities.iloc[0]
    assert (activity["labor_budget_hr"], activity["nonlabor_budget_qty"]) == (0.0, 0.0)
    assert s.assignments["rsrc_type"].tolist() == [own_type]
    assert [w for w in s.warnings if "rsrc_type" in w] == [
        f"test.xer: TASKRSRC or RSRC rsrc_type {own_type!r} is not a P6 code: "
        "kept with its code, its hours counted neither as labour nor as nonlabour (1 row)"
    ]


@pytest.mark.oracle("property")
def test_a_blank_resource_type_and_a_role_without_resource_are_silent():
    role = {"task_code": "A", "rsrc_id": "", "role_id": "5", "rsrc_type": "RT_BOGUS", "target_qty": "8"}
    s = snap([todo("A", **hours(8))], assign=[role])
    assert s.assignments["rsrc_type"].tolist() == ["role"] and s.activities["labor_budget_hr"].tolist() == [8.0]
    for snapshot in (s, _assigned("")):
        assert not [w for w in snapshot.warnings if "rsrc_type" in w]


@pytest.mark.oracle("property")
def test_an_unknown_constraint_code_is_said_and_is_not_hard():
    s = snap([todo("A", cstr_type="CS_BOGUS", cstr_date="2026-04-01 08:00", **hours(8))])
    assert s.activities["cstr_type"].tolist() == ["CS_BOGUS"] and not s.activities["has_hard_constraint"].any()
    assert schedule(s).frame.loc["A", "es"] == pd.Timestamp("2026-03-02 08:00")
    assert [w for w in s.warnings if "cstr_type" in w] == [
        "test.xer: TASK.cstr_type 'CS_BOGUS' is not a P6 code: "
        "kept with its code, not a hard constraint, ignored by the recalculation (1 row)"
    ]


def _lag_case(sched=None, project=None, driving_path_flag="N") -> Snapshot:
    """A in progress -> B, finish-to-start, 16 h lag; A carries ``driving_path_flag``."""
    tasks = [active("A", driving_path_flag=driving_path_flag, **hours(8)), todo("B", **hours(8))]
    return snap(tasks, [("A", "B", "FS", 16)], sched=sched, project=project)


# (where the file writes the code, the column, each code of P6's but the default one)
OPTION_CODES = [
    ("project", "critical_path_type", "CT_DrivPath"),
    *[("sched", "sched_calendar_on_relationship_lag", c) for c in ("rcal_Predecessor", "rcal_24Hour")],
    ("sched", "sched_calendar_on_relationship_lag", "rcal_ProjDefault"),
    *[("sched", "sched_float_type", c) for c in ("FT_SS", "FT_Min", "FT_Start", "FT_Total")],
    ("sched", "sched_retained_logic", "Y"),
    ("sched", "sched_progress_override", "Y"),
    ("sched", "sched_open_critical_flag", "Y"),
    ("sched", "sched_lag_early_start_flag", "Y"),
    ("sched", "sched_use_expect_end_flag", "Y"),
    ("sched", "enable_multiple_longest_path_calc", "Y"),
    ("sched", "sched_outer_depend_type", "SD_None"),
]


def _with_option(where: str, column: str, code: str) -> Snapshot:
    return _lag_case(**{where: {column: code}})


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("where", "column", "code"), OPTION_CODES)
def test_a_scheduling_option_in_another_case_reads_as_p6s(where, column, code):
    as_p6, lower = _with_option(where, column, code), _with_option(where, column, code.lower())
    assert Options.from_snapshot(lower) == Options.from_snapshot(as_p6)
    assert lower.options["sched"] == as_p6.options["sched"]
    pd.testing.assert_frame_equal(schedule(lower).frame, schedule(as_p6).frame)
    assert lower.activities["is_critical"].tolist() == as_p6.activities["is_critical"].tolist()
    table = "PROJECT" if where == "project" else "SCHEDOPTIONS"
    said = f"test.xer: {table}.{column} {code.lower()!r} read as {code}: P6 writes {code!r} (1 row)"
    assert [w for w in lower.warnings if "P6 writes" in w] == [said]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("column", "reading"),
    [
        ("sched_calendar_on_relationship_lag", "successor activity calendar used"),
        ("sched_float_type", "read as finish float"),
        ("sched_retained_logic", "read as not set"),
        ("sched_progress_override", "read as not set"),
        ("sched_open_critical_flag", "read as no"),
        ("sched_lag_early_start_flag", "read as no"),
        ("sched_use_expect_end_flag", "read as no"),
        ("enable_multiple_longest_path_calc", "read as no"),
    ],
)
def test_an_unknown_scheduling_option_is_said(column, reading):
    s = _lag_case(sched={column: "x"})
    assert [w for w in s.warnings if "not a P6 code" in w] == [
        f"test.xer: SCHEDOPTIONS.{column} 'x' is not a P6 code: {reading} (1 row)"
    ]


@pytest.mark.oracle("property")
def test_an_unknown_critical_path_type_is_said():
    s = _lag_case(project={"critical_path_type": "CT_Bogus", "critical_drtn_hr_cnt": "0"})
    assert [w for w in s.warnings if "not a P6 code" in w] == [
        "test.xer: PROJECT.critical_path_type 'CT_Bogus' is not a P6 code: read as total float (1 row)"
    ]
    assert s.activities["is_critical"].all()  # total float 0, the threshold


@pytest.mark.oracle("standard")
def test_a_blank_lag_calendar_is_the_successors_and_silent():
    """Schedule Options help: "If you do not select a calendar, Successor Activity Calendar is used
    to calculate lag." """
    blank = _lag_case(sched={"sched_calendar_on_relationship_lag": ""})
    assert blank.options["lag_calendar"] == "rcal_Successor"
    assert not [w for w in blank.warnings if "SCHEDOPTIONS" in w]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("retained", "override", "progressed"),
    # the reading of P6's spelling; a code that is none reads as a blank
    [
        ("y", "n", "retained_logic"),
        ("n", "y", "progress_override"),
        ("n", "n", "actual_dates"),
        ("y", "y", "retained_logic"),
        ("", "y", "progress_override"),
        ("x", "y", "progress_override"),
        ("n", "x", "retained_logic"),
        ("", "", "retained_logic"),
    ],
)
def test_the_progressed_work_option_in_another_case(retained, override, progressed):
    s = _lag_case(sched={"sched_retained_logic": retained, "sched_progress_override": override})
    assert s.options["progressed"] == progressed


@pytest.mark.oracle("property")
def test_a_longest_path_flag_in_another_case_is_on_the_longest_path():
    s = _lag_case(project={"critical_path_type": "ct_drivpath"}, driving_path_flag="y")
    assert s.activities.set_index("task_code")["is_critical"].to_dict() == {"A": True, "B": False}
    assert s.activities["on_longest_path"].tolist() == [True, False]
    bogus = _lag_case(driving_path_flag="x")
    assert [w for w in bogus.warnings if "driving_path_flag" in w] == [
        "test.xer: TASK.driving_path_flag 'x' is not a P6 code: read as not on the longest path (1 row)"
    ]


@pytest.mark.oracle("property")
def test_the_external_relationships_option_is_said_only_for_its_case():
    assert Options.from_snapshot(_lag_case(sched={"sched_outer_depend_type": "sd_both"})).honor_external
    other = _lag_case(sched={"sched_outer_depend_type": "SD_Finish"})
    assert not Options.from_snapshot(other).honor_external
    assert not [w for w in other.warnings if "sched_outer_depend_type" in w]


@pytest.mark.oracle("property")
def test_the_float_codes_of_the_model_are_those_of_the_engine():
    assert set(FLOAT_TYPES) == set(FLOAT_TYPE)


def test_a_wrong_assignment_cost_is_warned_of_and_read_as_blank():
    """``act_reg_cost`` is read for DCMA-10 alone, by the loader's number reader: a text in it does not stop the
    load, is warned of, and counts for nothing."""
    s = snap([todo("A")], assign=[{"task_code": "A", "target_qty": "0", "act_reg_cost": "abc"}])
    assert not s.activities["has_hours_or_cost"].iloc[0]
    assert any("TASKRSRC.act_reg_cost" in warning for warning in s.warnings)


@pytest.mark.oracle("property")
def test_an_unreadable_expense_cost_is_warned_of_by_activity_id():
    """CONTRIBUTING.md, identity: a warning names the task by its Activity ID; a PROJCOST row carries the
    task_id alone."""
    s = snap([todo("A")], costs=[{"task_code": "A", "target_cost": "abc"}])
    messages = [warning for warning in s.warnings if "PROJCOST.target_cost" in warning]
    assert messages == ["test.xer: PROJCOST.target_cost: 1 value(s) unreadable or out of range, read as blank ['A']"]


@pytest.mark.oracle("property")
def test_a_file_without_a_schedoptions_table_says_that_p6_defaults_are_used():
    """docs/cpm.md, "Options read from the file": a file without a SCHEDOPTIONS row for the project
    is scheduled with P6's defaults, with a warning."""
    message = "SCHEDOPTIONS has no row for project T: P6's default scheduling options used"
    assert f"test.xer: {message}" in snap([todo("A")]).warnings
    assert f"test.xer: {message}" not in snap([todo("A")], sched={"sched_float_type": "FT_Total"}).warnings


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("tasks", "critical_path_type", "warned"),
    [
        ([todo("A", driving_path_flag="")], "CT_DrivPath", True),
        ([todo("A", driving_path_flag="N")], "CT_DrivPath", True),
        ([todo("A", driving_path_flag="Y"), todo("B")], "CT_DrivPath", False),
        ([todo("A", driving_path_flag="")], "CT_TotFloat", False),
        ([done("A", driving_path_flag="")], "CT_DrivPath", False),
    ],
    ids=["blank", "all N", "one Y", "total float", "all complete"],
)
def test_longest_path_as_critical_without_any_flag_is_said(tasks, critical_path_type, warned):
    snapshot = snap(tasks, project={"critical_path_type": critical_path_type})
    assert any("Longest Path flag" in warning for warning in snapshot.warnings) == warned, snapshot.warnings


@pytest.mark.oracle("property")
@pytest.mark.parametrize("cell", ["2080", "2026-03", "202603"])
def test_a_cell_that_is_not_a_year_month_day_date_reads_as_blank_and_is_named(cell):
    """XER dates are "YYYY-MM-DD HH:MM": a shorter ISO 8601 text, a number shifted into a date
    column for one, names no day and is no date."""
    snapshot = snap([todo("A", act_start_date=cell)])
    assert pd.isna(snapshot.tasks["act_start_date"].iloc[0])
    assert any("TASK.act_start_date: 1 value(s) unreadable" in warning for warning in snapshot.warnings)


@pytest.mark.oracle("property")
def test_filled_cells_are_the_cells_that_are_not_blank():
    table = pd.DataFrame({"a": ["x", "", "  ", "\t", "\xa0", " y "], "b": [None, "0", "", "", "", ""]}, dtype=object)
    assert filled_cells(table) == {"a": 2, "b": 1}


@pytest.mark.oracle("property")
def test_filled_cells_runs_no_pandas_operation_per_column(monkeypatch):
    """Several of them a column cost more than the cells of a small file."""

    def conversions(columns: int) -> int:
        table = pd.DataFrame({f"c{number}": ["x"] for number in range(columns)}, dtype=object)
        calls = []
        original = pd.Series.astype
        with monkeypatch.context() as patch:
            patch.setattr(pd.Series, "astype", lambda *args, **kwargs: calls.append(1) or original(*args, **kwargs))
            filled_cells(table)
        return len(calls)

    assert conversions(1) == conversions(20)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("element", "parents", "expected"),
    [
        ("room", {"room": "level", "level": "building", "building": "site"}, ["room", "level", "building"]),
        ("room", {"level": "building"}, []),  # not an element of the table
        ("a", {"a": "b", "b": "a"}, ["a", "b"]),  # a cycle of a broken file: each element once
    ],
)
def test_the_chain_to_the_top_stops_at_the_last_element_or_at_a_cycle(element, parents, expected):
    assert chain_to_top(element, parents) == expected
