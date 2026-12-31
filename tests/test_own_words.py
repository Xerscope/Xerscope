"""An anonymised table keeps the words xerscope writes itself, and not one that comes from the schedule.

The words are a closed list (``xerscope/own_words.py``). Two updates whose names are words of that list, numbers and
dates show that a name never passes for one of them; every download of the demo, compared with its plain table,
shows that no word is missing from the list.
"""

import ast
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from xerkit import MON_FRI_8H, MON_FRI_10H, ROOT_WBS, active, done, labour_assignment, todo, xer_text

import xerscope
from xerscope import own_words
from xerscope.analysis.schedule.ev_techniques import EV_TECHNIQUES, ev_technique
from xerscope.analysis.updates import changelog as changelog_module
from xerscope.analysis.updates import forensics, longest_path
from xerscope.analysis.updates.changelog import CATEGORIES, changelog
from xerscope.anonymize import Anonymizer, LeakError
from xerscope.viz.gantt import CATEGORY_ORDER
from xerscope.xer import build_snapshot
from xerscope.xer.parser import parse_text, read_xer

APP = str(Path(xerscope.__file__).parent / "app" / "streamlit_app.py")

# --- two updates that change everything the changelog reads, under names chosen to pass for something else ----------

WBS = (
    *ROOT_WBS,
    {"wbs_id": "11", "proj_id": "1", "parent_wbs_id": "10", "wbs_short_name": "12", "wbs_name": "Building 12"},
    {"wbs_id": "12", "proj_id": "1", "parent_wbs_id": "10", "wbs_short_name": "yes", "wbs_name": "Late finish"},
)
RECODED = {"wbs_id": "13", "proj_id": "1", "parent_wbs_id": "10", "wbs_name": "Area"}  # "wd", then "units"
RESOURCES = tuple(
    {"rsrc_id": rsrc_id, "rsrc_short_name": name, "rsrc_name": f"Firm {name}", "rsrc_type": "RT_Labor"}
    for rsrc_id, name in (("R1", "wd"), ("R2", "35"), ("R3", "2026-05-01"))
)
# the words of these codes are words of the changelog: a file like that is an ordinary one, and is not refused
CODES = [("A", "Criticality", word) for word in ("Critical", "Progress", "finish moved", "units", "Durations")]
START = {"act_start_date": "2026-02-23 08:00"}


def _calendar(blob: str) -> dict:
    return {"clndr_id": "20", "clndr_name": "status date", "day_hr_cnt": "8", "week_hr_cnt": "40", "clndr_data": blob}


def _update(tasks: list[dict], preds: list[tuple], assign: list[dict], blob: str, data_date: str, retained: str):
    short_name = "wd" if retained == "Y" else "units"  # one WBS element re-coded between the two
    text = xer_text(
        tasks, preds, data_date=data_date, wbs=(*WBS, RECODED | {"wbs_short_name": short_name}),
        resources=RESOURCES, assign=assign, codes=CODES,
        calendars=(_calendar(blob),), sched={"sched_retained_logic": retained, "sched_progress_override": "N"},
    )  # fmt: skip
    return parse_text(text, source=f"{data_date[:10]}.xer")


def _tasks_before() -> list[dict]:
    return [
        todo("A", task_name="Foundations"),
        todo("B", task_name="Roof"),
        todo("C", task_name="Walls"),
        todo("MOVED", wbs_id="11"),
        todo("TYPE"),
        todo("CAL"),
        todo("LONGER"),
        todo("CUT"),
        todo("GONE", task_name="Not started"),
        todo("STARTED"),
        active("FINISHED"),
        done("REVERTED"),
        active("RESTARTED"),
        done("REFINISHED"),
        todo("CRITICAL", total_float_hr_cnt="80"),
        todo("RELAXED", total_float_hr_cnt="0"),
        todo("FREE"),
        todo("HELD", cstr_type="CS_MSOA", cstr_date="2026-03-02 08:00", cstr_type2="CS_MEOB", cstr_date2="2026-05-01"),
        todo("SHIFTED", cstr_type="CS_MSOA", cstr_date="2026-03-02", cstr_type2="CS_MEOB", cstr_date2="2026-05-01"),
    ]


def _tasks_after() -> list[dict]:
    moved = dict(early_start_date="2026-03-09 08:00", early_end_date="2026-03-20 17:00")
    return [
        todo("A", task_name="Complete", **moved),
        todo("B", task_name="2026-05-01"),
        todo("C", task_name="12"),
        todo("MOVED", wbs_id="12"),
        todo("TYPE", task_type="TT_Rsrc"),
        todo("CAL", clndr_id="20"),
        todo("LONGER", target_drtn_hr_cnt="120", remain_drtn_hr_cnt="120"),
        todo("CUT", remain_drtn_hr_cnt="40"),
        todo("NEW", task_name="Finish on"),
        active("STARTED", phys_complete_pct="25", complete_pct_type="CP_Phys"),
        done("FINISHED", **START),
        active("REVERTED", act_start_date="2026-02-02 08:00"),
        active("RESTARTED", act_start_date="2026-02-24 08:00"),
        done("REFINISHED", act_end_date="2026-02-16 17:00"),
        todo("CRITICAL", total_float_hr_cnt="0"),
        todo("RELAXED", total_float_hr_cnt="80"),
        todo("FREE", cstr_type="CS_MSOA", cstr_date="2026-03-02", cstr_type2="CS_MEOB", cstr_date2="2026-05-01"),
        todo("HELD"),
        todo("SHIFTED", cstr_type="CS_MSOA", cstr_date="2026-03-03", cstr_type2="CS_MEOB", cstr_date2="2026-05-04"),
        todo("UNSTARTED"),
    ]


PREDS_BEFORE = [("A", "B", "FS", 0), ("B", "C", "FS", 0), ("C", "CAL", "FS", 0)]
PREDS_AFTER = [("A", "B", "SS", 0), ("B", "C", "FS", 16), ("CAL", "CUT", "FF", -8)]


@pytest.fixture(scope="module")
def raws():
    lost_start = active("UNSTARTED", target_drtn_hr_cnt="80")
    before = [labour_assignment("A", "R1", 40), labour_assignment("B", "R2", 40)]
    after = [labour_assignment("A", "R1", 1240.5), labour_assignment("B", "R3", 40)]
    return [
        _update([*_tasks_before(), lost_start], PREDS_BEFORE, before, MON_FRI_8H, "2026-03-02 08:00", "Y"),
        _update(_tasks_after(), PREDS_AFTER, after, MON_FRI_10H, "2026-03-09 08:00", "N"),
    ]


@pytest.fixture(scope="module")
def logs(raws):
    """The changelog of the two updates, plain and anonymised."""
    plain = changelog(*map(build_snapshot, raws))
    return plain, Anonymizer.from_raws(raws).frame(plain)


@pytest.mark.oracle("property")
def test_the_two_updates_hold_every_kind_of_change_of_the_list(logs, inputs_log):
    """Both ways: no change the changelog writes is out of the list, none of the list is out of the changelog."""
    plain, _ = logs
    assert set(plain["change"]) | set(inputs_log["change"]) == set(own_words.CHANGES)
    assert set(plain["category"]) == set(own_words.CHANGELOG)


@pytest.mark.oracle("property")
def test_the_anonymised_changelog_says_what_changed(logs):
    plain, anonymised = logs
    for column in ("category", "change", "unit"):
        assert anonymised[column].tolist() == plain[column].tolist()
    pd.testing.assert_series_equal(anonymised["delta"], plain["delta"])
    names = plain["category"].isin(["Scope", "Calendars"]) | plain["change"].isin(
        ["renamed", "moved to another WBS", "WBS code changed", "calendar changed"]
    )
    for column in ("before", "after"):
        assert anonymised.loc[~names, column].tolist() == plain.loc[~names, column].tolist()
        assert set(anonymised.loc[names, column]) == {""}
        assert set(plain.loc[names, column]) != {""}


@pytest.mark.oracle("characterization")
def test_a_name_that_reads_like_a_word_a_number_or_a_date_is_emptied(logs):
    """The task renamed "Complete", "2026-05-01" or "12", the WBS "yes", the calendar "status date"."""
    plain, anonymised = logs
    cells = ["field", "before", "after"]
    renamed = plain["change"] == "renamed"
    assert plain.loc[renamed, "after"].tolist() == ["Complete", "2026-05-01", "12"]
    assert anonymised.loc[renamed, cells].to_numpy().tolist() == [["task_name", "", ""]] * 3
    calendar = plain["category"] == "Calendars"
    assert plain.loc[calendar, cells].to_numpy().tolist() == [["status date"] * 3]
    assert anonymised.loc[calendar, cells].to_numpy().tolist() == [["", "", ""]]
    resources = plain["change"].isin(["resource assigned", "resource removed", "budgeted units changed"])
    assert sorted(plain.loc[resources, "field"]) == ["assignment 2026-05-01", "assignment 35", "assignment wd"]
    assert set(anonymised.loc[resources, "field"]) == {""}  # which resource: a name; how many units: a quantity
    assert anonymised.loc[plain["change"] == "budgeted units changed", ["before", "after"]].iloc[0].tolist() == [
        "40",
        "1,240.5",
    ]


@pytest.mark.oracle("characterization")
def test_the_same_value_under_a_field_that_names_nothing_is_kept():
    """The decision is the row's: "12" and "2026-05-01" are a duration and a date here."""
    log = pd.DataFrame(
        [
            ("Durations", "original duration", "12", "15.5"),
            ("Dates", "start", "2026-05-01 08:00", "2026-05-04 08:00"),
            ("Dates", "start", "12", "Phase 2"),
            ("Constraints", "primary constraint", "CS_MSOA 2026-05-01 08:00", "CS_MSOA Phase 2"),
            ("Relationships", "A → B", "FS, SS+2d", "FS Phase 2"),
            ("Options", "Use Expected Finish Dates", "Yes", "SD_Both"),
            ("Phase 2", "start", "2026-05-01 08:00", "2026-05-04 08:00"),
        ],
        columns=["category", "field", "before", "after"],
    )
    assert Anonymizer().frame(log).to_numpy().tolist() == [
        ["Durations", "original duration", "12", "15.5"],
        ["Dates", "start", "2026-05-01 08:00", "2026-05-04 08:00"],
        ["Dates", "start", "", ""],
        ["Constraints", "primary constraint", "CS_MSOA 2026-05-01 08:00", ""],
        ["Relationships", "", "FS, SS+2d", ""],
        ["Options", "Use Expected Finish Dates", "Yes", ""],
        ["", "", "", ""],
    ]


@pytest.mark.oracle("characterization")
def test_before_and_after_without_the_field_of_their_row_are_emptied():
    links = pd.DataFrame({"before": ["FS"], "after": ["12"]})
    anonymizer = Anonymizer()
    assert anonymizer.frame(links).to_numpy().tolist() == [["", ""]]
    assert anonymizer.report.emptied_columns == {"table.before", "table.after"}


# --- the P6 enumerations -----------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_a_text_written_in_place_of_a_p6_enumeration_does_not_leave():
    """An exporter other than P6 can write any text there, and the model shows a code it does not know as it is."""
    tasks = [todo("A", cstr_type="Dupont SA", cstr_date="2026-03-02 08:00"), todo("B", task_type="Dupont SA")]
    raw = parse_text(xer_text(tasks), source="w1.xer")
    activities = build_snapshot(raw).activities
    columns = ["task_code", "type", "task_type", "constraint", "cstr_type", "status"]
    assert "Dupont SA" in set(activities["constraint"]) & set(activities["type"])
    anonymizer = Anonymizer.from_raws([raw])
    shown = anonymizer.frame(activities[columns])
    assert "Dupont" not in shown.to_string()
    assert shown["type"].tolist() == ["Task dependent", ""] and set(shown["status"]) == {"Not started"}
    assert {"table.type", "table.constraint"} <= anonymizer.report.emptied_columns


@pytest.mark.oracle("characterization")
def test_the_leak_check_still_reads_every_column_it_read_before():
    """Only the columns of the closed list are left out of the search, and their names are not; in a column of P6
    names, only a cell that is one of P6's words (``test_anonymize.py``)."""
    raw = parse_text(xer_text([todo("A", task_name="Complete"), todo("B", task_name="change")]), source="w1.xer")
    anonymizer = Anonymizer.from_raws([raw])
    assert anonymizer.frame(pd.DataFrame({"category": ["Complete"]}))["category"].tolist() == ["Complete"]
    for column, cell in (("reason", "Complete"), ("change", "started")):
        with pytest.raises(LeakError, match="task_name"):
            anonymizer.frame(pd.DataFrame({column: [cell]}))


# --- the list is the one the analyses write -------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_list_is_the_one_of_the_modules_that_write_the_words():
    assert set(own_words.CHANGELOG) == set(CATEGORIES)
    assert tuple(CATEGORY_ORDER) == own_words.GANTT_CATEGORIES
    assert (forensics.AS_SCHEDULED, *forensics.STEP_NAMES) == own_words.STEPS
    assert own_words.FINISH_CASES == (
        forensics.LAST_ACTIVITY,
        forensics.LAST_TASK_CONSTRAINT,
        forensics.MUST_FINISH_BY,
        forensics.MANDATORY_FINISH,
    )
    assert (*EV_TECHNIQUES.values(), ev_technique("a code of no table")) == own_words.EV_TECHNIQUES
    sources = (longest_path.P6_FLAG, longest_path.RECALCULATED, longest_path.UNKNOWN)
    pairs = [*sources, *(f"{one} / {other}" for one in sources for other in sources if one != other)]
    assert own_words.own_cells("path_source", pd.DataFrame({"path_source": pairs})) == pairs


@pytest.mark.oracle("property")
def test_every_word_written_out_in_the_changelog_is_in_the_list():
    """Read in its source: a kind of change the two updates above do not hold would otherwise go unseen."""
    calls = [
        node
        for path in sorted(Path(changelog_module.__file__).parent.glob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Change"
    ]
    assert len(calls) > 15
    known = {0: set(own_words.CHANGELOG), 1: set(own_words.CHANGES)}
    known[3] = {field for fields in own_words.CHANGELOG.values() for field in fields}
    for position, words in known.items():
        arguments = [call.args[position] for call in calls if len(call.args) > position]
        written = {node.value for node in arguments if isinstance(node, ast.Constant)}
        assert written - words == set()


# one value per input of the recalculation the changelog lists, on one task and its assignment
ENGINE_INPUTS = (
    "expect_end_date",
    "suspend_date",
    "resume_date",
    "external_early_start_date",
    "external_late_end_date",
)


def _inputs_update(date: str, calendar: str, assignment: dict):
    """One task with each date input set to ``date``, one assignment, and the calendars of the resource and project."""
    calendars = [
        _calendar(MON_FRI_8H) | {"clndr_id": key, "clndr_name": name} for key, name in (("20", "12"), ("30", "yes"))
    ]
    resource = RESOURCES[0] | {"clndr_id": calendar}
    columns = dict.fromkeys(ENGINE_INPUTS, date) | {"task_type": "TT_Rsrc", "clndr_id": "20"}
    text = xer_text(
        [todo("A", **columns)],
        calendars=calendars,
        resources=[resource],
        assign=[labour_assignment("A", "R1", 40) | assignment],
        project={"clndr_id": calendar, "plan_start_date": date},
        data_date="2026-03-02 08:00",
    )
    return build_snapshot(parse_text(text, source="w.xer"))


@pytest.fixture(scope="module")
def inputs_log():
    later = {"remain_qty": "80", "remain_qty_per_hr": "0.5", "relag_drtn_hr_cnt": "8", "rollup_dates_flag": "N"}
    log = changelog(_inputs_update("2026-03-09 08:00", "20", {}), _inputs_update("2026-03-16 08:00", "30", later))
    return log[log["category"] != "Project"]


@pytest.mark.oracle("property")
def test_the_rows_of_what_the_recalculation_reads_keep_their_words_and_no_calendar_name(inputs_log):
    """The two calendars are named "12" and "yes": a number and a word the other rows of an assignment may hold."""
    rows = inputs_log
    changes = rows["change"].tolist()
    assert len(changes) == len(ENGINE_INPUTS) + 7  # five of the assignment, the project calendar and planned start
    assert own_words.own_cells("change", rows) == changes
    named = rows["change"].isin(["resource calendar changed", "project calendar changed"])
    for column in ("before", "after"):
        assert own_words.own_cells(column, rows) == rows[column].mask(named, "").tolist()
    on_assignment = rows["field"].str.startswith("assignment ")  # the field names the resource
    assert own_words.own_cells("field", rows) == rows["field"].mask(on_assignment, "").tolist()
    assert Anonymizer().frame(rows)["change"].tolist() == changes  # through the download itself


# --- every download of the app ----------------------------------------------------------------------------------------

# Two are not reached from the demo: the tasks deleted since the baseline (the columns of the earned hours, reached) and
# the site items (tests/test_site_alerts.py). The Debug zip empties no column (``Anonymizer.zip_frames``).
# What an anonymised download of the demo loses, page by page: names of the schedule and ids of its database.
EMPTIED = {
    "export": {"source", "project", "wbs_sort", "clndr_id", "taskrsrc_id", "rsrc_id",
               "rsrc_name"},
    "earned_value": {"task_name", "split_by"},  # the task named is in ``furthest_behind``, under its new code
    "health": {"baseline", "taskrsrc_id", "resource"},
}  # fmt: skip
DOWNLOADS = {
    "export": {"Download PARQUET tables (.zip)"},
    "gantt": {"Download CSV"},
    "changelog": {"Download changelog (CSV)"},
    "earned_value": {"Download CSV", "Download the variance by group (CSV)"},
    "ppc": {"Download CSV", "Download variances (CSV)", "Download what the baseline asks for (CSV)"},
    "forensics": {"Download steps (CSV)", "Download tasks off plan (CSV)", "Download longest path (CSV)",
                  "Download series (CSV)"},
    "audit": {"Download CSV"},
    "health": {"Summary (CSV)", "All flagged items (CSV)", "Download list (CSV)", "All sets (CSV)", "All sets (ZIP)"},
}  # fmt: skip


def _renamed_as_numbers_and_dates(folder: Path, out: Path) -> set[str]:
    """Write the files of ``folder`` in ``out`` with each name and code turned into a number or a date; return them."""
    given: dict[str, str] = {}

    def renamed(value: str) -> str:
        if value and value not in given:
            rank = len(given)
            given[value] = f"{date(1950, 1, 1) + timedelta(days=rank)}" if rank % 2 else str(7_310_000 + rank)
        return given.get(value, "")

    names = {("PROJECT", "proj_short_name"), ("CALENDAR", "clndr_name"), ("PROJWBS", "wbs_short_name"),
             ("PROJWBS", "wbs_name"), ("RSRC", "rsrc_short_name"), ("RSRC", "rsrc_name"), ("TASK", "task_code"),
             ("TASK", "task_name")}  # fmt: skip
    for number, path in enumerate(sorted(folder.glob("*.xer")), 1):
        raw = read_xer(path)
        lines = ["\t".join(["ERMHDR", *raw.header])]
        for table, rows in raw.tables.items():
            columns = [rows[c].map(renamed) if (table, c) in names else rows[c] for c in rows.columns]
            lines += [f"%T\t{table}", "\t".join(["%F", *rows.columns])]
            lines += ["\t".join(["%R", *row]) for row in zip(*columns, strict=True)]
        lines += _code_tables(raw.table("TASK")["task_id"].tolist(), renamed)
        (out / f"w{number}.xer").write_text("\n".join([*lines, "%E"]) + "\n", encoding="utf-8")
    return set(given.values())


def _code_tables(task_ids: list[str], renamed) -> list[str]:
    """One task code of three values, given to the tasks in turn (the demo has none)."""
    lines = ["%T\tACTVTYPE", "%F\tactv_code_type_id\tactv_code_type\tactv_code_type_scope\tseq_num\tproj_id"]
    lines += [f"%R\t700\t{renamed('Discipline')}\tAS_Global\t1\t"]
    lines += ["%T\tACTVCODE", "%F\tactv_code_id\tparent_actv_code_id\tactv_code_type_id\tactv_code_name\tshort_name"]
    lines += [f"%R\t{7000 + n}\t\t700\t{renamed(f'Firm {n}')}\t{renamed(f'F{n}')}" for n in range(3)]
    lines += ["%T\tTASKACTV", "%F\ttask_id\tactv_code_type_id\tactv_code_id"]
    return lines + [f"%R\t{task_id}\t700\t{7000 + n % 3}" for n, task_id in enumerate(task_ids)]


class Walk:
    """The downloads of the pages, page by page: the tables before and after, and the buttons."""

    def __init__(self, at: AppTest):
        self.at, self.page = at, ""
        self.tables: dict[str, list[tuple[pd.DataFrame, pd.DataFrame]]] = defaultdict(list)
        self.buttons: dict[str, set[str]] = defaultdict(set)

    def go(self, page: str) -> None:
        self.page = page
        self.at.switch_page(f"views/{page}.py").run()
        self.seen()

    def seen(self) -> None:
        assert not self.at.exception, self.at.exception
        assert not [error.value for error in self.at.error if "not written" in error.value]
        self.buttons[self.page] |= {
            button.proto.label.removesuffix(" · anonymized")
            for button in self.at.get("download_button")
            if button.proto.label.endswith(" · anonymized")
        }

    def click(self, label: str) -> None:
        next(button for button in self.at.button if button.label.startswith(label)).click().run()
        self.seen()

    def pick(self, key: str, position: int) -> None:
        box = next(box for box in self.at.selectbox if box.key == key)
        box.select_index(position).run()
        self.seen()


@pytest.fixture(scope="module")
def walk(sample_dir, tmp_path_factory):
    """The demo under names that are all numbers or dates, every download prepared; the names given."""
    folder = tmp_path_factory.mktemp("numbered")
    names = _renamed_as_numbers_and_dates(sample_dir, folder)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XERSCOPE_DATA", str(folder))
        patch.delenv("XERSCOPE_BASELINE", raising=False)
        walked = Walk(read_folder(AppTest.from_file(APP, default_timeout=120).run()))
        real = Anonymizer.frame

        def recorded(self, frame):
            out = real(self, frame)
            walked.tables[walked.page].append((frame.copy(), out))
            return out

        patch.setattr(Anonymizer, "frame", recorded)
        walked.go("export")
        walked.click("Prepare anonymized downloads")  # from every file: serves the downloads of every page
        for page in ("gantt", "changelog", "earned_value"):
            walked.go(page)
        walked.pick("ev_variance_group", 1)
        walked.go("ppc")
        walked.go("forensics")
        walked.click("Compute the series")
        walked.pick("forensics_code_type", 0)
        walked.go("audit")
        walked.pick("audit_check:P6", 0)
        walked.go("health")
        for standard in walked.at.get("button_group")[0].proto.options:
            walked.at.get("button_group")[0].set_value(standard.content).run()
            walked.click("Prepare all sets")
    return walked, names


@pytest.mark.oracle("property")
def test_the_walk_reaches_the_downloads_of_every_page(walk):
    walked, _ = walk
    assert {page: labels for page, labels in walked.buttons.items() if labels} == DOWNLOADS


@pytest.mark.oracle("property")
def test_an_anonymised_download_empties_the_names_and_the_ids_and_nothing_else(walk):
    """Column by column against the plain table. A word a page writes and the list lacks shows here."""
    emptied = defaultdict(set)
    walked, _ = walk
    for page, tables in walked.tables.items():
        for plain, anonymised in tables:
            for column in plain.columns:
                pairs = zip(plain[column], anonymised[column], strict=True)
                if any(isinstance(old, str) and old != "" and new == "" for old, new in pairs):
                    emptied[page].add(column)
    assert emptied == EMPTIED


@pytest.mark.oracle("property")
def test_no_download_shows_a_name_that_is_a_number_or_a_date(walk):
    walked, names = walk
    text = "\n".join(anonymised.to_csv(index=False) for tables in walked.tables.values() for _, anonymised in tables)
    plain = "\n".join(frame.to_csv(index=False) for tables in walked.tables.values() for frame, _ in tables)
    assert sum(name in plain for name in names) > 60  # the names are in the tables of the pages
    assert sorted(name for name in names if name in text) == []
