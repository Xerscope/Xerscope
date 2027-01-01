"""Anonymised XER and tables: nothing of the original comes out, every result stays the same.

Same results = on the demo series and on the pinned third-party P6 exports, the anonymised
file gives the same activity dates, floats, durations and progress (matched through the new
Activity IDs), the same CPM differences against the stored dates, and the same status,
counts and flagged items for every check of every built-in standard.
"""

import hashlib
import hmac
import io
import re
import secrets
import zipfile
from pathlib import Path

import pandas as pd
import pytest
from conftest import REFERENCE_HINT, missing
from xerkit import DD, ROOT_WBS, done, todo, xer_text

from xerscope.analysis import AnalysisContext, Baseline, builtin_standards, run_standard
from xerscope.analysis.against_baseline.evm import evm_series
from xerscope.analysis.against_baseline.variance_by_group import PROJECT_LEVEL
from xerscope.analysis.schedule.cpm import compare_with_stored
from xerscope.analysis.schedule.ev_techniques import EV_TECHNIQUES
from xerscope.analysis.updates.delay_by_code import NO_VALUE
from xerscope.analysis.updates.progress import ppc_series
from xerscope.anonymize import Anonymizer, LeakError
from xerscope.app.debug import diagnostic
from xerscope.export import zip_tables
from xerscope.own_words import EV_COMPUTE_TYPES
from xerscope.store import SnapshotStore
from xerscope.xer import build_snapshot, load_snapshot
from xerscope.xer.parser import parse_bytes, parse_text, read_xer

STANDARDS = builtin_standards()
REFERENCE = Path(__file__).parent / "reference" / "data"
REFERENCE_FILES = [
    "pv/20-kW-residential-pv-p6.xer",  # P6 25.12
    "p6viewer/TERMINAL BUILDING-AIRPORT.xer",  # P6 5.0, resources, activity codes
    "xereditor/sample.xer",  # P6 20.12
    "p6-heldout/validation/held-out/H16/import/H16-all.xer",  # P6 23.12, 12 projects
]
SAME_COLUMNS = ["status", "start", "finish", "total_float_hr_cnt", "free_float_hr_cnt", "remain_drtn_hr_cnt",
                "target_drtn_hr_cnt", "pct_complete", "labor_budget_hr", "labor_actual_hr", "is_critical"]  # fmt: skip


def anonymised(raws):
    anonymizer = Anonymizer.from_raws(raws)
    return anonymizer, [load_snapshot(anonymizer.xer(raw), name=f"anon{i}.xer") for i, raw in enumerate(raws)]


def check_rows(results, anonymizer=None):
    rows = []
    for result in results:
        flagged = result.flagged
        if anonymizer is not None and not flagged.empty:
            flagged = anonymizer.frame(flagged)
        links = zip(flagged.get("pred_code", []), flagged.get("succ_code", []), strict=True)
        codes = sorted(f"{pred}->{succ}" for pred, succ in links) or sorted(map(str, flagged.get("task_code", [])))
        rows.append((result.metric.id, result.status, result.numerator, result.denominator, codes))
    return rows


def assert_same_snapshot(anonymizer, original, copy):
    mapped = original.activities.assign(task_code=original.activities["task_code"].map(anonymizer.codes["A"]))
    left = mapped.set_index("task_code")[SAME_COLUMNS].sort_index()
    right = copy.activities.set_index("task_code")[SAME_COLUMNS].sort_index()
    pd.testing.assert_frame_equal(left, right, check_index_type=False)
    assert (original.data_date, original.finish_date) == (copy.data_date, copy.finish_date)
    assert len(compare_with_stored(original)) == len(compare_with_stored(copy))


def assert_same_checks(anonymizer, original, copy, store=None, copy_store=None, baseline=None, copy_baseline=None):
    for standard in STANDARDS.values():
        before = run_standard(standard, AnalysisContext(original, store, baseline))
        after = run_standard(standard, AnalysisContext(copy, copy_store, copy_baseline))
        assert check_rows(before, anonymizer) == check_rows(after), standard.id


def test_demo_series_gives_the_same_results(sample_dir):
    paths = sorted(sample_dir.glob("*.xer"))
    raws = [read_xer(path) for path in paths]
    anonymizer, copies = anonymised(raws)
    store, copy_store = SnapshotStore.from_paths(paths), SnapshotStore(copies)
    baseline, copy_baseline = Baseline.from_snapshot(store.first), Baseline.from_snapshot(copy_store.first)
    for original, copy in zip(store, copy_store, strict=True):
        assert_same_snapshot(anonymizer, original, copy)
        assert_same_checks(anonymizer, original, copy, store, copy_store, baseline, copy_baseline)
    numbers = ["pv_hr", "ev_hr", "ac_hr", "eac_hr", "spi"]
    pd.testing.assert_frame_equal(evm_series(store, baseline)[numbers], evm_series(copy_store, copy_baseline)[numbers])
    ppc = ["ppc_start", "ppc_finish", "ppc_week"]
    pd.testing.assert_frame_equal(ppc_series(store)[ppc], ppc_series(copy_store)[ppc])


@pytest.mark.parametrize("name", REFERENCE_FILES)
def test_p6_exports_give_the_same_results(name):
    path = REFERENCE / name
    if not path.exists():
        missing("reference", REFERENCE_HINT)
    raw = read_xer(path)
    anonymizer, (copy,) = anonymised([raw])
    original = load_snapshot(path)
    assert len(copy.warnings) == len(original.warnings)
    assert_same_snapshot(anonymizer, original, copy)
    assert_same_checks(anonymizer, original, copy)


@pytest.mark.parametrize("name", REFERENCE_FILES)
def test_no_text_value_of_the_original_is_left(name):
    """Searched as substrings of the whole file, not only as whole fields."""
    path = REFERENCE / name
    if not path.exists():
        missing("reference", REFERENCE_HINT)
    raw = read_xer(path)
    anonymizer = Anonymizer.from_raws([raw])
    text = anonymizer.xer(raw).decode("cp1252" if raw.encoding.startswith("cp1252") else "utf-8")
    names = set(raw.table("TASK")["task_name"]) | set(raw.table("PROJWBS")["wbs_name"]) | set(raw.header[3:6])
    assert [value for value in names if len(value) >= 4 and value in text and value != "dbxDatabaseNoName"] == []
    generated = {"Activity", "WBS", "Resource", "Role", "Calendar", "Project", "ANON"}  # words of the new labels
    assert not [value for value in anonymizer.secrets_ if len(value) >= 6 and value in text and value not in generated]


def _file(
    tasks,
    preds=(),
    header="ERMHDR\t23.12\t2026-03-02\tProject\tjdoe\tJane Doe\tACME_PROD\tProject Management\tEUR",
    **kw,
):
    lines = xer_text(tasks, preds, **kw).splitlines()
    return "\n".join([header, *lines[1:]]) + "\n"


def test_header_loses_user_and_database():
    raw = parse_text(_file([todo("A1")]), source="Site Nord - planning.xer")
    out = Anonymizer.from_raws([raw]).xer(raw).decode()
    assert out.splitlines()[0].split("\t") == [
        "ERMHDR", "23.12", "2026-03-02", "Project", "ANON", "ANON", "dbxDatabaseNoName", "Project Management", "EUR",
    ]  # fmt: skip
    assert "jdoe" not in out and "Jane Doe" not in out and "ACME_PROD" not in out and "Site Nord" not in out


def test_codes_follow_the_activity_across_files_whatever_their_order():
    week_1 = parse_text(_file([todo("FDN-020"), todo("FDN-010")]), source="w1.xer")
    week_2 = parse_text(_file([todo("FDN-010"), todo("ROOF-1")], data_date="2026-03-09 08:00"), source="w2.xer")
    key = bytes(32)
    forward = Anonymizer.from_raws([week_1, week_2], key=key)
    backward = Anonymizer.from_raws([week_2, week_1], key=key)
    assert forward.codes["A"] == backward.codes["A"]
    assert set(forward.codes["A"]) == {"FDN-010", "FDN-020", "ROOF-1"}
    assert all(re.fullmatch(r"XA[0-9A-F]{12}", code) for code in forward.codes["A"].values())
    assert len(set(forward.codes["A"].values())) == 3
    names = parse_bytes(forward.xer(week_2)).table("TASK")[["task_code", "task_name"]].values.tolist()
    roof, fdn = forward.codes["A"]["ROOF-1"], forward.codes["A"]["FDN-010"]
    assert names == [[fdn, f"Activity {fdn}"], [roof, f"Activity {roof}"]]


def test_one_update_read_alone_gets_the_codes_of_the_whole_series():
    """Same session key: a download made from one file names an activity as one made from all."""
    week_1 = parse_text(_file([todo("FDN-020"), todo("FDN-010")]), source="w1.xer")
    week_2 = parse_text(_file([todo("FDN-010"), todo("ROOF-1")], data_date="2026-03-09 08:00"), source="w2.xer")
    key = secrets.token_bytes(32)
    series, alone = Anonymizer.from_raws([week_1, week_2], key=key), Anonymizer.from_raws([week_2], key=key)
    assert alone.codes["A"] == {code: series.codes["A"][code] for code in ("FDN-010", "ROOF-1")}
    other_session = Anonymizer.from_raws([week_2])
    assert set(other_session.codes["A"].values()).isdisjoint(alone.codes["A"].values())


def test_two_ids_on_one_new_code_are_refused(monkeypatch):
    from xerscope import anonymize

    monkeypatch.setitem(anonymize.WIDTH, "A", 1)  # 16 possible codes for 40 activities
    raw = parse_text(_file([todo(f"A{n}") for n in range(40)]), source="w.xer")
    with pytest.raises(anonymize.CodeClash):
        Anonymizer.from_raws([raw])


# Under this key the first draw of E1010 is XA69C305070C59: its hex digits spell the Activity ID C3050.
SPELLING_KEY = (488).to_bytes(32, "big")


def test_a_code_spelling_an_original_id_is_drawn_again():
    first = hmac.new(SPELLING_KEY, b"A:E1010", hashlib.sha256).hexdigest().upper()[:12]
    assert first == "69C305070C59"
    raw = parse_text(_file([todo("E1010"), todo("C3050")]), source="w.xer")
    anonymizer = Anonymizer.from_raws([raw], key=SPELLING_KEY)
    text = anonymizer.xer(raw).decode()
    assert "C3050" not in text and "E1010" not in text
    new = anonymizer.codes["A"]["E1010"]
    assert re.fullmatch(r"XA[0-9A-F]{12}", new) and new != "XA69C305070C59"


def test_an_original_code_inside_a_field_is_refused():
    raw = parse_text(_file([todo("E1010"), todo("C3050")]), source="w.xer")
    anonymizer = Anonymizer.from_raws([raw])
    origin = anonymizer.secrets_["C3050"]  # TASK.task_code or TASK.task_name (xerkit names it by its code)
    assert anonymizer.leaks(["XA69C305070C59", "Activity C3050"]) == {origin: 2}
    anonymizer.codes["A"]["E1010"] = "XA69C305070C59"  # as the first draw under SPELLING_KEY
    with pytest.raises(LeakError, match=origin):
        anonymizer.xer(raw)


def _original_codes_left(anonymizer, raw):
    """Original codes found inside the fields of the anonymised file that xerscope writes (kept
    fields are the original's own: enumerations, dates)."""
    out = parse_bytes(anonymizer.xer(raw))
    fields = {value for frame in out.tables.values() for value in frame.to_numpy().ravel()} - anonymizer.kept
    return [code for code in anonymizer.original_codes for value in fields if code in value]


def test_no_new_code_holds_an_original_value_whatever_the_key(sample_dir):
    """Demo series, 3,000 keys: six of them gave, on the first draw, a code spelling an original."""
    raws = [read_xer(path) for path in sorted(sample_dir.glob("*.xer"))]
    found = Anonymizer.from_raws(raws)
    for seed in range(3000):
        anonymizer = Anonymizer(key=seed.to_bytes(32, "big"), secrets_=found.secrets_)
        for kind, mapping in found.codes.items():
            for original in mapping:
                anonymizer.code(kind, original)
        for kind, mapping in anonymizer.codes.items():
            assert len(set(mapping.values())) == len(mapping), (seed, kind)
            for new in mapping.values():
                spelled = [value for value in found.secrets_ if len(value) >= 3 and value in new]
                assert spelled == [], (seed, new)
    for seed in (488, 521, 1562):
        anonymizer = Anonymizer.from_raws(raws, key=seed.to_bytes(32, "big"))
        assert all(_original_codes_left(anonymizer, raw) == [] for raw in raws), seed


@pytest.mark.oracle("characterization")
def test_a_code_spelling_a_three_character_original_is_drawn_again():
    """Anonymizer.code: the first draw is the first 12 hex digits of HMAC-SHA256(key, "A:E0"), the next
    ones of "A:E0:<n>", and a draw holding an original of three characters or more is replaced by the
    next. With the key of seed 216 the first draw is 3A0F33D36614, which spells the original 0F3
    (found by scanning seeds); the second, D385F543060A, spells no 3-character original."""
    key = (216).to_bytes(32, "big")

    def draw(message: str) -> str:
        return hmac.new(key, message.encode(), hashlib.sha256).hexdigest().upper()[:12]

    assert draw("A:E0") == "3A0F33D36614" and draw("A:E0:1") == "D385F543060A"
    anonymizer = Anonymizer(key=key, secrets_={"0F3": "TASK.task_code"})
    assert anonymizer.code("A", "E0") == "XAD385F543060A"


@pytest.mark.parametrize("name", REFERENCE_FILES)
def test_no_original_code_is_left_whatever_the_key(name):
    path = REFERENCE / name
    if not path.exists():
        missing("reference", REFERENCE_HINT)
    raw = read_xer(path)
    for seed in range(5):
        anonymizer = Anonymizer.from_raws([raw], key=seed.to_bytes(32, "big"))
        assert _original_codes_left(anonymizer, raw) == [], seed
        for mapping in anonymizer.codes.values():
            assert len(set(mapping.values())) == len(mapping)


def test_unknown_tables_and_columns_are_left_out_and_named():
    text = _file([todo("A1", wbs_id="")]).replace(
        "%E\n", "%T\tTASKMEMO\n%F\tmemo_id\ttask_memo\n%R\t1\tCall Jane re. crane\n%E\n"
    )
    raw = parse_text(text, source="x.xer")
    raw.tables["TASK"]["new_p6_column"] = "Crane hire by Smith Ltd"
    anonymizer = Anonymizer.from_raws([raw])
    out = parse_bytes(anonymizer.xer(raw))
    assert "TASKMEMO" not in out.tables and anonymizer.report.dropped_tables == {"TASKMEMO"}
    assert "TASK.new_p6_column" in anonymizer.report.emptied_columns
    assert "Call Jane" not in anonymizer.xer(raw).decode() and "Smith" not in anonymizer.xer(raw).decode()


UNITS = ["%T\tUMEASURE", "%F\tunit_id\tseq_num\tunit_abbrev\tunit_name"]


def with_units(*rows: str) -> str:
    """``_file()`` with a UMEASURE table of these rows (unit_id, seq_num, abbreviation, name)."""
    return _file([todo("A1")]).replace("%E\n", "\n".join([*UNITS, *(f"%R\t{row}" for row in rows), "%E\n"]))


@pytest.mark.oracle("property")
@pytest.mark.parametrize("unit", ["day", "week", "month", "Activity", "count"])
def test_a_unit_named_like_a_word_of_the_output_refuses_no_download(unit):
    """A unit of measure is rewritten by construction, so its name is not looked for: "day" is also a part of the
    XER column day_hr_cnt, "count" a column of the Power BI tables."""
    text = with_units(f"7\t1\t{unit}\t{unit}")
    raw = parse_text(text, source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    copy = parse_bytes(anonymizer.xer(raw), "copy.xer")
    assert copy.table("UMEASURE")[["unit_abbrev", "unit_name"]].values.tolist() == [["Unit 1", "Unit 1"]]
    assert zip_tables(SnapshotStore([load_snapshot(text.encode(), name="x.xer")]), "csv", anonymizer.frame)


@pytest.mark.oracle("standard")
def test_units_of_measure_typed_by_the_user_come_out_numbered():
    """P6 help, Define the units of measure: the name and the abbreviation are typed by the administrator.
    Numbered in the order of their keys, the same in every file of the session."""
    first = parse_text(with_units("41\t2\tprecast\tZebulon precast element", "7\t1\tm3\tCubic metre"), "a.xer")
    second = parse_text(with_units("41\t1\tprecast\tZebulon precast element"), "b.xer")
    anonymizer = Anonymizer.from_raws([first, second])
    rows = [parse_bytes(anonymizer.xer(raw), "copy.xer").table("UMEASURE") for raw in (first, second)]
    assert rows[0][["unit_id", "unit_abbrev", "unit_name"]].values.tolist() == [
        ["41", "Unit 2", "Unit 2"],
        ["7", "Unit 1", "Unit 1"],
    ]
    assert rows[1]["unit_name"].tolist() == ["Unit 2"]
    assert b"Zebulon" not in anonymizer.xer(first) and b"precast" not in anonymizer.xer(first)
    # the copy of a copy is written too: "Unit 1" is the anonymiser's own label
    copy = parse_bytes(anonymizer.xer(first), "copy.xer")
    assert Anonymizer.from_raws([copy]).xer(copy)


def test_costs_are_zeroed_and_the_expense_kept():
    raw = parse_text(_file([todo("A1")], costs=["A1"]), source="x.xer")
    raw.tables["PROJCOST"]["target_cost"] = "1250.50"
    out = parse_bytes(Anonymizer.from_raws([raw]).xer(raw)).table("PROJCOST")
    assert out["target_cost"].tolist() == ["0"]


def test_diagnostic_costs_block_is_zeroed_as_the_extract_is():
    """The "Costs in the file" block of an anonymous download holds no amount: it reads as the
    anonymised XER does, every cost 0, row counts and "absent" kept."""
    from xerscope.app.debug.diagnostic import costs_table

    text = _file(
        [todo("A1")],
        assign=[{"task_code": "A1", "rsrc_id": "900", "target_cost": "1250.50", "cost_per_qty": "25.75"}],
        costs=[{"task_code": "A1", "target_cost": "300.25"}],
    )
    raw = parse_text(text, source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    plain = costs_table(build_snapshot(raw))
    with zipfile.ZipFile(io.BytesIO(anonymizer.zip_frames({"07_costs": plain}))) as archive:
        data = archive.read("07_costs.csv").decode("utf-8-sig")
    shown = pd.read_csv(io.StringIO(data))
    assert not {"1250.5", "25.75", "300.25"} & set(data.replace("\n", ",").split(","))
    extract = costs_table(build_snapshot(parse_bytes(anonymizer.xer(raw))))
    pd.testing.assert_frame_equal(shown.astype(object).fillna(""), extract.astype(object).fillna(""))
    assert shown["target_cost_total"].tolist() == [0.0, 0.0]


def test_diagnostic_ev_settings_block_renames_the_wbs_and_keeps_the_enumerations():
    from xerscope.analysis import builtin_standards
    from xerscope.app.debug.diagnostic import diagnostic_frames

    p6 = builtin_standards()["P6"]

    wbs = [
        {
            "wbs_id": "10",
            "proj_id": "1",
            "wbs_short_name": "SECRETWBS",
            "wbs_name": "Secret works",
            "proj_node_flag": "N",
            "parent_wbs_id": "",
            "seq_num": "1",
            "ev_compute_type": "EC_Cmp_pct",
            "ev_etc_compute_type": "EE_PF_1",
            "ev_etc_user_value": "1",
        }
    ]
    raw = parse_text(_file([todo("A1", wbs_id="10")], wbs=wbs), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    plain = diagnostic_frames(build_snapshot(raw), None, p6, anonymous=True)  # as the Debug page builds the zip
    with zipfile.ZipFile(io.BytesIO(anonymizer.zip_frames(plain))) as archive:
        data = {name: archive.read(name).decode("utf-8-sig") for name in archive.namelist()}
    assert "SECRETWBS" not in "".join(data.values())
    shown = pd.read_csv(io.StringIO(data["08_ev_settings.csv"]))
    extract = diagnostic_frames(build_snapshot(parse_bytes(anonymizer.xer(raw))), None, p6)["08_ev_settings"]
    assert shown["wbs_code"].tolist() == extract["wbs_code"].tolist() != [""]
    assert shown["ev_etc_compute_type"].tolist() == ["EE_PF_1"] and shown["etc_technique"].tolist() == ["PF = 1"]


def test_calendar_data_with_unknown_words_is_refused():
    raw = parse_text(_file([todo("A1")]), source="x.xer")
    calendars = raw.tables["CALENDAR"]
    calendars["clndr_data"] = "(0||CalendarData()(Christmas at ACME))"
    with pytest.raises(LeakError, match="clndr_data"):
        Anonymizer.from_raws([raw]).xer(raw)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("column", "cell"),
    [
        ("rsrc_id", "Zebulon Corp bridge"),
        ("total_float_hr_cnt", "Zebulon Corp bridge"),
        ("clndr_id", "Zebulon"),
        ("cstr_type", "Zebulon"),
        ("early_start_date", "Zebulon Corp bridge"),
        ("driving_path_flag", "Zebulon"),
    ],
)
def test_text_shifted_under_a_kept_column_does_not_leave(column, cell):
    """ADR-0015: a tab inside a name puts its end under the next columns, which are copied; a value that is
    no date, number, flag or P6 code is emptied and the column is reported."""
    raw = parse_text(_file([todo("A1")]), source="x.xer")
    raw.tables["TASK"][column] = cell
    anonymizer = Anonymizer.from_raws([raw])
    out = anonymizer.xer(raw)
    assert b"Zebulon" not in out
    assert parse_bytes(out).table("TASK")[column].tolist() == [""]
    assert f"TASK.{column}" in anonymizer.report.emptied_columns


@pytest.mark.oracle("property")
def test_the_values_p6_writes_under_kept_columns_are_copied():
    written = {
        "early_start_date": "2026-03-02 08:00",
        "total_float_hr_cnt": "-16.5",
        "driving_path_flag": "Y",
        "cstr_type": "CS_MSOA",
        "priority_type": "PT_Normal",
        "est_wt": "1,5",  # a decimal comma is a number too
    }
    raw = parse_text(_file([todo("A1", **written)]), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    row = parse_bytes(anonymizer.xer(raw)).table("TASK").iloc[0]
    assert {column: row[column] for column in written} == written


@pytest.mark.oracle("property")
@pytest.mark.parametrize("date", ["2026-03-02T08:00", "2026-03-02 08:00:00.000", "2026/03/02 08:00", "2026/03/02"])
def test_a_date_xerscope_reads_in_another_form_is_copied(date):
    """anonymize/ docstrings: xerscope computes the same dates on the copy. P6 does not write these forms,
    xerscope reads them (model.to_datetime, ISO 8601); they hold digits and separators only."""
    raw = parse_text(_file([todo("A1", cstr_date=date)]), source="x.xer")
    copy = parse_bytes(Anonymizer.from_raws([raw]).xer(raw))
    assert copy.table("TASK")["cstr_date"].tolist() == [date]


def test_a_table_with_original_text_is_refused():
    raw = parse_text(_file([todo("PUMP-7", task_name="Pump house")]), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    flagged = pd.DataFrame({"task_code": ["PUMP-7"], "task_name": ["Pump house"], "reason": ["Pump house"]})
    with pytest.raises(LeakError, match="TASK.task_name"):
        anonymizer.frame(flagged)  # "reason" is kept as written: here it carries a name


def test_flagged_csv_matches_check_on_the_anonymised_file():
    """What the app hands out for a check equals what xerscope finds in the anonymised file."""
    tasks = [done("A1"), todo("B2", early_start_date="2026-02-23 08:00"), todo("C3")]
    raw = parse_text(_file(tasks, [("A1", "B2", "PR_FS", 0)], data_date=DD), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    original, copy = load_snapshot(_file(tasks, [("A1", "B2", "PR_FS", 0)]).encode(), name="o.xer"), None
    copy = load_snapshot(anonymizer.xer(raw), name="a.xer")
    for standard in STANDARDS.values():
        for before, after in zip(
            run_standard(standard, AnalysisContext(original)),
            run_standard(standard, AnalysisContext(copy)),
            strict=True,
        ):
            if before.flagged.empty:
                continue
            shown = anonymizer.frame(before.flagged).reset_index(drop=True)
            expected = after.flagged.reset_index(drop=True)
            columns = [c for c in ("task_code", "task_name", "pred_code", "succ_code", "status") if c in shown.columns]
            pd.testing.assert_frame_equal(shown[columns], expected[columns], check_dtype=False)


def test_a_note_names_activities_and_files_by_their_new_names_only():
    """The notes of the rules hold an Activity ID or a file name; both are renamed, the rest is kept."""
    raw = parse_text(_file([todo("PUMP-7"), todo("PUMP-70")]), source="Plant-Alpha_2026-03-02.xer")
    anonymizer = Anonymizer.from_raws([raw])
    new = anonymizer.codes["A"]
    notes = pd.DataFrame(
        {
            "note": [
                "+600 wd on PUMP-7: forecast finish 2027-03-10 -> 2028-10-30",
                "29 of 29 activities matched in BL 2026-03-02 · Plant-Alpha_2026-03-02.xer",
                "no Must Finish By date",
                "",
            ]
        }
    )
    out = anonymizer.frame(notes)["note"].tolist()
    assert out[0] == f"+600 wd on {new['PUMP-7']}: forecast finish 2027-03-10 -> 2028-10-30"
    assert out[1] == "29 of 29 activities matched in BL 2026-03-02 · file.xer"
    assert out[2:] == ["no Must Finish By date", ""]
    assert "PUMP-70" not in "".join(out)


def test_the_sets_table_columns_come_out_with_new_codes():
    """pred_/succ_ WBS codes follow the WBS mapping, their status is kept, nothing else of the file is."""
    raw = parse_text(_file([todo("A1")]), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    wbs = "PLANT.CIVIL"
    anonymizer.wbs_paths[wbs] = "XW1.XW2"
    frame = pd.DataFrame(
        {
            "check_id": ["P6-07"],
            "set": ["counted"],
            "pred_code": ["A1"],
            "pred_wbs_code": [wbs],
            "pred_status": ["TK_NotStart"],
            "succ_status": ["TK_Active"],
        }
    )
    out = anonymizer.frame(frame)
    assert out["pred_code"][0] == anonymizer.codes["A"]["A1"]
    assert out["pred_wbs_code"][0] == "XW1.XW2"
    assert out[["check_id", "set", "pred_status", "succ_status"]].iloc[0].tolist() == [
        "P6-07",
        "counted",
        "TK_NotStart",
        "TK_Active",
    ]


def test_cost_amounts_of_the_earned_value_series_are_zero_in_anonymous_exports():
    """BAC 16500, PV 6600, EV 8000 are financial data: the anonymous CSV carries 0 for them and
    none of the raw amounts; the ratio stays (8000 / 6600 = 1.2121)."""
    week = {"early_start_date": "2026-03-02 08:00", "early_end_date": "2026-03-06 17:00"}
    assign = [{"task_code": "A", "rsrc_id": "R1", "rsrc_type": "RT_Labor", "target_qty": "100", "target_cost": "16500"}]
    text = xer_text([todo("A", **week)], assign=assign)
    baseline = Baseline.from_snapshot(build_snapshot(parse_text(text, source="b.xer")))
    update = build_snapshot(
        parse_text(xer_text([todo("A", **week, remain_drtn_hr_cnt="48", status_code="TK_Active",
                                  act_start_date="2026-03-02 08:00")], data_date="2026-03-04 08:00"), source="u.xer")
    )  # fmt: skip
    series = evm_series(SnapshotStore([update]), baseline)
    assert series.loc[0, "bac_cost"] == 16500 and series.loc[0, "pv_cost"] == pytest.approx(6600)
    assert series.loc[0, "ev_cost"] > 0
    anonymizer = Anonymizer.from_raws([parse_text(text, source="b.xer")])
    out = pd.read_csv(io.BytesIO(anonymizer.csv(series)))
    assert out[["bac_cost", "pv_cost", "ev_cost"]].iloc[0].tolist() == [0, 0, 0]
    assert out.loc[0, "spi_cost"] == pytest.approx(series.loc[0, "spi_cost"])
    raw_text = anonymizer.csv(series).decode("utf-8-sig")
    assert not re.search(r"16500|6600|8000", raw_text)


def test_diagnostic_block_09_holds_no_name_or_code():
    """Table names, counts and hour totals only: the anonymous zip is written, and no activity code or name of the
    file is in it."""
    from xerscope.analysis import Baseline, builtin_standards
    from xerscope.app.debug.diagnostic import diagnostic_frames

    tasks = [todo("SECRETCODE1", task_name="Secret name", early_start_date="2026-03-02 08:00",
                  early_end_date="2026-03-06 17:00", target_work_qty="40")]  # fmt: skip
    raw = parse_text(_file(tasks, assign=[{"task_code": "SECRETCODE1", "rsrc_id": "900", "target_qty": "40"}]), "x.xer")
    snapshot = build_snapshot(raw)
    frames = diagnostic_frames(snapshot, Baseline.planned(snapshot), builtin_standards()["P6"], anonymous=True)
    block = {name: frame for name, frame in frames.items() if name.startswith("09_")}
    assert len(block) == 7 and not block["09_pv_labor_check"].empty
    with zipfile.ZipFile(io.BytesIO(Anonymizer.from_raws([raw]).zip_frames(block))) as archive:
        text = "".join(archive.read(name).decode("utf-8-sig") for name in archive.namelist())
    assert "SECRETCODE1" not in text and "Secret name" not in text and "TASKRSRC" in text


def test_diagnostic_block_09_is_written_when_the_file_defines_user_fields():
    """UDFTYPE.table_name holds P6 table names ("TASK"), the same words block 09 lists: an enumeration,
    not a secret of the file. The user's label stays out."""
    from xerscope.analysis import Baseline, builtin_standards
    from xerscope.app.debug.diagnostic import diagnostic_frames

    tasks = [todo("A", early_start_date="2026-03-02 08:00", early_end_date="2026-03-06 17:00", target_work_qty="40")]
    udftype = "\n".join(
        [
            "%T\tUDFTYPE",
            "%F\tudf_type_id\ttable_name\tudf_type_name\tudf_type_label\tlogical_data_type\tsuper_flag",
            "%R\t5001\tTASK\tSecret Field\tSecret label\tFT_TEXT\tN",
        ]
    )
    raw = parse_text(_file(tasks).replace("%T\tTASK\n", udftype + "\n%T\tTASK\n", 1), "x.xer")
    snapshot = build_snapshot(raw)
    frames = diagnostic_frames(snapshot, Baseline.planned(snapshot), builtin_standards()["P6"], anonymous=True)
    block = {name: frame for name, frame in frames.items() if name.startswith("09_")}
    with zipfile.ZipFile(io.BytesIO(Anonymizer.from_raws([raw]).zip_frames(block))) as archive:
        text = "".join(archive.read(name).decode("utf-8-sig") for name in archive.namelist())
    assert "UDFTYPE" in text and "TASK" in text
    assert "Secret label" not in text and "Secret Field" not in text


def test_csv_exports_write_hours_to_four_decimals():
    """Floats are written with CSV_FLOAT_FORMAT: a BAC summed from P6's minute-based hours (12345.999999)
    reads 12346.0000 and a gap of 1e-13 reads 0.0000, in the plain download, the anonymised CSV and the
    diagnostic zip alike. Dates and text are untouched."""
    from xerscope.export import csv_bytes

    frame = pd.DataFrame({"data_date": ["2026-03-02 17:00:00"], "bac_hr": [12345.999999], "gap_hr": [6.9e-13]})
    plain = csv_bytes(frame).decode("utf-8-sig")
    assert plain.splitlines()[1] == "2026-03-02 17:00:00,12346.0000,0.0000"
    # the anonymised writers empty a text column they do not know (the date here): the numbers stay
    anonymizer = Anonymizer.from_raws([parse_text(_file([todo("A")]), "x.xer")])
    assert anonymizer.csv(frame).decode("utf-8-sig").splitlines()[1].endswith(",12346.0000,0.0000")
    with zipfile.ZipFile(io.BytesIO(anonymizer.zip_frames({"09_pv_labor_check": frame}))) as archive:
        text = archive.read("09_pv_labor_check.csv").decode("utf-8-sig")
    assert "12346.0000,0.0000" in text


def test_a_file_named_with_a_word_of_the_output_does_not_refuse_the_downloads():
    """A baseline exported as "Baseline.xml": "baseline" is a word of xerscope's own tables, so the bare
    stem is not searched (every table would be refused); the full name still is."""
    from xerscope.anonymize import Anonymizer
    from xerscope.xer import parse_text

    generic = Anonymizer.from_raws([parse_text(xer_text([todo("A1")]), source="Baseline.xml")])
    assert generic.leaks(["baseline file", "use_project_baseline_flag"]) == {}
    assert generic.leaks(["read from Baseline.xml"]) == {"file name": 1}


def test_a_distinctive_file_name_is_still_found_inside_any_text():
    from xerscope.anonymize import Anonymizer
    from xerscope.xer import parse_text

    distinctive = Anonymizer.from_raws([parse_text(xer_text([todo("A1")]), source="ACME-TOWER-B2_week12.xer")])
    assert distinctive.leaks(["see ACME-TOWER-B2_week12 here"]) == {"file name": 1}
    assert distinctive.leaks(["acme-tower-b2_week12"]) != {}


# --- project ids --------------------------------------------------------------------------------

PROJECT_IDS = {"1": "48213", "2": "48217", "3": "48299"}  # distinctive: looked for as whole numbers
ORIGINAL_PROJECT_ID = re.compile(r"(?<!\d)(?:48213|48217|48299)(?!\d)")


def _with_project_ids(text):
    """``text`` with the ids of PROJECT_IDS in every column whose name ends in proj_id."""
    lines, columns = [], []
    for line in text.splitlines():
        fields = line.split("\t")
        if fields[0] == "%F":
            columns = fields[1:]
        elif fields[0] == "%R":
            values = zip(columns, fields[1:], strict=True)
            fields = ["%R", *(PROJECT_IDS.get(v, v) if c.endswith("proj_id") else v for c, v in values)]
        lines.append("\t".join(fields))
    return "\n".join(lines) + "\n"


def _two_weeks():
    """Week 1: project 48213 and its Project Baseline 48217 in the file. Week 2: project 48213 again, its
    pointer to 48217 (not in this file), and a link from activity Z9 of project 48299."""
    from file_projects import two_projects

    week1 = _with_project_ids(two_projects())
    week2 = _with_project_ids(
        xer_text(
            [todo("A1"), todo("A2")],
            [("A1", "A2", "FS", 0), ("Z9", "A2", "FS", 0, "3")],
            project={"sum_base_proj_id": "2"},
            data_date="2026-03-09 08:00",
        )
    )
    return parse_text(week1, source="w1.xer"), parse_text(week2, source="w2.xer"), week1


def _anonymous_outputs(anonymizer, raw, baseline=None):
    """The anonymised XER, Debug zip, check summary (notes with the baseline) and flagged lists of ``raw``."""
    from xerscope.analysis.quality.checks import results_frame
    from xerscope.app.debug.diagnostic import diagnostic_frames

    texts = [anonymizer.xer(raw).decode()]
    snapshot = build_snapshot(raw)
    frames = diagnostic_frames(snapshot, baseline, STANDARDS["P6"], anonymous=True)
    with zipfile.ZipFile(io.BytesIO(anonymizer.zip_frames(frames))) as archive:
        texts += [archive.read(name).decode("utf-8-sig") for name in archive.namelist()]
    context = AnalysisContext(snapshot, None, baseline)
    results = [result for standard in STANDARDS.values() for result in run_standard(standard, context)]
    summary = results_frame(results).assign(
        baseline=[result.against for result in results], note=[result.note_with_baseline for result in results]
    )
    texts.append(anonymizer.csv(summary).decode("utf-8-sig"))
    texts += [anonymizer.csv(result.flagged).decode("utf-8-sig") for result in results if not result.flagged.empty]
    return texts


def test_no_original_project_id_is_left_in_any_anonymous_output():
    from xerscope.analysis.schedule.baseline import baseline_in_file

    week1, week2, text1 = _two_weeks()
    anonymizer = Anonymizer.from_raws([week1, week2])
    baseline = baseline_in_file(build_snapshot(week1), text1.encode())
    texts = _anonymous_outputs(anonymizer, week1, baseline) + _anonymous_outputs(anonymizer, week2)
    assert [match.group(0) for text in texts for match in ORIGINAL_PROJECT_ID.finditer(text)] == []
    # the ids are still there, renumbered (block 01b lists the file's projects by proj_id)
    assert any(anonymizer.project_ids["48217"] in text for text in texts)


def test_project_ids_are_renamed_alike_in_every_file_and_keep_their_pointers():
    week1, week2, _ = _two_weeks()
    anonymizer = Anonymizer.from_raws([week1, week2])
    new = anonymizer.project_ids
    assert sorted(new) == ["48213", "48217", "48299"]
    assert all(re.fullmatch(r"[1-9]\d{8}", value) for value in new.values()) and len(set(new.values())) == 3
    copy1 = parse_text(anonymizer.xer(week1).decode(), source="a1.xer")
    copy2 = parse_text(anonymizer.xer(week2).decode(), source="a2.xer")
    projects = copy1.table("PROJECT").set_index("proj_id")
    assert projects.loc[new["48213"], "sum_base_proj_id"] == new["48217"]
    assert projects.loc[new["48217"], "orig_proj_id"] == new["48213"]
    assert copy2.table("PROJECT")[["proj_id", "sum_base_proj_id"]].values.tolist() == [[new["48213"], new["48217"]]]
    for raw in (copy1, copy2):  # every proj_id-valued column of every table
        for frame in raw.tables.values():
            for column in (c for c in frame.columns if c.endswith("proj_id")):
                assert set(frame[column]) <= {"", *new.values()}, column
    assert set(copy2.table("TASKPRED")["pred_proj_id"]) == {new["48213"], new["48299"]}
    # the anonymised file still names its own baseline; one week read alone gets the same ids
    pointer = build_snapshot(copy1).file_baseline
    assert (pointer.usable, pointer.proj_id) == (True, new["48217"])
    assert Anonymizer.from_raws([week2], key=anonymizer.key).project_ids == {
        k: new[k] for k in ("48213", "48217", "48299")
    }


def test_a_new_project_id_equal_to_an_original_is_drawn_again():
    key = (7).to_bytes(32, "big")
    digest = hmac.new(key, b"proj_id:1", hashlib.sha256).digest()
    first_draw = str(100_000_000 + int.from_bytes(digest[:8], "big") % 900_000_000)
    raw = parse_text(xer_text([todo("A1")], project={"sum_base_proj_id": first_draw}), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw], key=key)
    assert anonymizer.project_ids["1"] not in {"1", first_draw}


# --- free text: names inside a sentence, column names, error messages ------------------------------

CALENDAR_NAME = "Acme Client Night Shift"


def _named_file():
    """A file whose calendar and one activity carry names the outputs must not hold."""
    raw = parse_text(_file([todo("PUMP-7", task_name="Pour slab level three")]), source="x.xer")
    raw.tables["CALENDAR"]["clndr_name"] = CALENDAR_NAME
    return raw


@pytest.mark.parametrize(
    "table",
    [
        pd.DataFrame({"task_code": ["PUMP-7"], "reason": ["blocked by Pour slab level three (FS)"]}),
        pd.DataFrame({"task_code": ["PUMP-7"], "Pour slab level three": [1]}),
        pd.DataFrame({"task_code": ["PUMP-7"], "status": [f"calendar '{CALENDAR_NAME}' has no working time"]}),
    ],
    ids=["inside a kept text", "column name", "inside a status"],
)
def test_a_name_inside_a_cell_or_a_column_name_is_refused(table):
    anonymizer = Anonymizer.from_raws([_named_file()])
    with pytest.raises(LeakError):
        anonymizer.frame(table)
    with pytest.raises(LeakError):
        anonymizer.zip_frames({"block": table})


def test_a_word_inside_a_longer_word_is_not_a_name():
    """Searched between a letter or digit and anything else: "Night" is not inside "Nightly"."""
    raw = parse_text(_file([todo("A1", task_name="Night")]), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    assert anonymizer.leaks(["Nightly works", "overnight"]) == {}
    assert anonymizer.leaks(["works at Night (2)"]) == {"TASK.task_name": 1}


def test_an_error_message_naming_a_calendar_leaves_with_the_name_hidden(monkeypatch):
    """A rule that raises: run_metric copies the message into the note (ValueError of
    WorkCalendar, "calendar '<clndr_name>' has no working time"). The summary CSV keeps the error
    and hides the name."""
    from dataclasses import replace

    from xerscope.analysis.quality.checks import results_frame, run_metric
    from xerscope.analysis.quality.rules import RULES

    raw = _named_file()
    metric = STANDARDS["P6"].metrics[0]

    def fails(context, **params):
        raise ValueError(f"calendar {CALENDAR_NAME!r} has no working time")

    monkeypatch.setitem(RULES, metric.rule, replace(RULES[metric.rule], function=fails))
    result = run_metric(metric, AnalysisContext(build_snapshot(raw)))
    assert result.status == "error" and CALENDAR_NAME in result.note
    text = Anonymizer.from_raws([raw]).csv(results_frame([result])).decode("utf-8-sig")
    assert CALENDAR_NAME not in text and "Night Shift" not in text
    assert "ValueError: calendar '[hidden]' has no working time" in text


def test_a_task_name_inside_a_note_leaves_hidden():
    """A note that quotes a task name inside a sentence (an error message copied by run_metric): the
    name is replaced by [hidden], whole or between other words, and the Task ID beside it is renamed.
    A longer word that only starts like the name is not a value of the file and stays."""
    raw = parse_text(_file([todo("PUMP-7", task_name="Pour slab level three")]), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    new = anonymizer.codes["A"]["PUMP-7"]
    notes = pd.DataFrame(
        {
            "note": [
                "ValueError: cannot read 'Pour slab level three' (PUMP-7)",
                "Pour slab level three",
                "late: Pour slab level three, since 2026-03-02",
                "Pour slab level threes",
            ]
        }
    )
    out = anonymizer.frame(notes)["note"].tolist()
    assert out == [
        f"ValueError: cannot read '[hidden]' ({new})",
        "[hidden]",
        "late: [hidden], since 2026-03-02",
        "Pour slab level threes",
    ]
    assert "Pour slab" not in anonymizer.csv(notes.iloc[:3]).decode("utf-8-sig")


def _debug_zip_inputs(**file_parts):
    """An anonymizer and the Debug page's tables for one hand-made file, with the packaged P6 standard."""
    from xerscope.app.debug.diagnostic import diagnostic_frames

    raw = parse_text(_file([todo("PUMP-7", task_name="Pump house")], **file_parts), source="x.xer")
    frames = diagnostic_frames(build_snapshot(raw), None, builtin_standards()["P6"], anonymous=True)
    return Anonymizer.from_raws([raw]), frames


def test_a_file_value_that_is_a_word_of_the_packaged_check_names_does_not_stop_the_debug_zip():
    """An activity code value "Late" is a word of "P6-12 · Late Activities", which the package writes
    for every file: the zip is written, and the table of check parameters is the packaged one."""
    from xerscope.app.debug.diagnostic import own_text

    anonymizer, frames = _debug_zip_inputs(codes=[("PUMP-7", "Phase", "Late")])
    assert anonymizer.secrets_["Late"] == "ACTVCODE.short_name"
    with pytest.raises(LeakError, match=r"table 04_check_parameters not written.*ACTVCODE\.short_name \(1\)"):
        anonymizer.zip_frames(frames)  # without the packaged texts named, the guard cannot tell
    with zipfile.ZipFile(io.BytesIO(anonymizer.zip_frames(frames, own_text()))) as archive:
        written = pd.read_csv(io.BytesIO(archive.read("04_check_parameters.csv")))
    assert written["check"].tolist() == frames["04_check_parameters"]["check"].tolist()
    assert "P6-12 · Late Activities" in written["check"].tolist()


def test_a_check_name_the_package_does_not_write_is_still_checked():
    """A cell of the check parameters that is not the packaged text (a renamed check, a custom
    standard) is searched as before: here it carries an activity name of the file."""
    from xerscope.app.debug.diagnostic import own_text

    anonymizer, frames = _debug_zip_inputs(codes=[("PUMP-7", "Phase", "Late")])
    renamed = frames["04_check_parameters"].copy()
    renamed.loc[0, "check"] = "P6-01 · Logic of Pump house"
    with pytest.raises(LeakError, match=r"table 04_check_parameters not written.*TASK\.task_name \(1\)"):
        anonymizer.zip_frames({**frames, "04_check_parameters": renamed}, own_text())


def test_the_packaged_text_of_one_table_is_checked_in_another():
    """The packaged check names are written as they are in the table of check parameters only."""
    from xerscope.app.debug.diagnostic import own_text

    anonymizer, frames = _debug_zip_inputs(codes=[("PUMP-7", "Phase", "Late")])
    other = pd.DataFrame({"note": ["P6-12 · Late Activities"]})
    with pytest.raises(LeakError, match=r"table 09_other not written.*ACTVCODE\.short_name \(1\)"):
        anonymizer.zip_frames({"04_check_parameters": frames["04_check_parameters"], "09_other": other}, own_text())


def test_every_table_holding_an_original_value_is_named_at_once():
    anonymizer, _ = _debug_zip_inputs()
    first = pd.DataFrame({"note": ["Pump house"]})
    second = pd.DataFrame({"note": ["see PUMP-7"]})
    with pytest.raises(LeakError) as refused:
        anonymizer.zip_frames({"01_first": first, "02_fine": pd.DataFrame({"count": [3]}), "03_second": second})
    assert "table 01_first not written" in str(refused.value) and "table 03_second not written" in str(refused.value)
    assert "02_fine" not in str(refused.value)


@pytest.mark.oracle("characterization")
def test_one_original_guid_gets_one_new_guid_and_two_originals_get_two():
    """anonymize/ docstrings: a GUID is replaced by a new random one, the same original always by the same
    new one (so matching tasks renumbered between two updates by GUID still works on an anonymised series)."""
    anonymizer = Anonymizer()
    original = "Xyz123ABCdefGHIjklMNOp"
    first, second = anonymizer.guid(original), anonymizer.guid(original)
    assert first == second
    assert first != original
    assert anonymizer.guid("another0GUID000000000") != first
    assert anonymizer.guid("") == ""


@pytest.mark.oracle("characterization")
def test_a_task_guid_shared_by_two_updates_stays_shared_when_anonymised():
    """Baseline and update both hold the GUID "g2" on a task, under codes B then B2 (renumbered): after one
    anonymizer has read both tables the two rows still carry the same GUID, and not the original."""
    anonymizer = Anonymizer()
    baseline = pd.DataFrame({"task_id": ["1"], "task_code": ["B"], "guid": ["g2"]})
    update = pd.DataFrame({"task_id": ["1"], "task_code": ["B2"], "guid": ["g2"]})
    before, after = anonymizer.table("TASK", baseline), anonymizer.table("TASK", update)
    assert before["guid"].iloc[0] == after["guid"].iloc[0]
    assert before["guid"].iloc[0] != "g2"


@pytest.mark.oracle("characterization")
def test_a_task_loaded_by_cost_alone_reads_as_not_loaded_in_the_copy():
    """The documented exception: ``MONEY`` writes costs as 0, so DCMA-10 loses a task loaded by an expense alone."""
    text = _file([todo("A"), todo("B")], rsrc=["B"], costs=[{"task_code": "A", "target_cost": "500"}])
    raw = parse_text(text, source="t.xer")
    _, (copy,) = anonymised([raw])
    assert build_snapshot(raw).activities["has_hours_or_cost"].tolist() == [True, True]
    assert copy.activities["has_hours_or_cost"].tolist() == [False, True]


def _values_of(anonymizer: Anonymizer, column: str, values: list) -> list:
    return anonymizer.frame(pd.DataFrame({column: values}))[column].tolist()


@pytest.mark.oracle("property")
def test_a_code_value_has_one_code_in_every_table_whatever_its_place():
    """Two tables of one session, the values in another order, as the CSV and the two reports write them."""
    first = _values_of(Anonymizer(key=b"k" * 32), "code_value", ["ACME", "BOREAL"])
    second = _values_of(Anonymizer(key=b"k" * 32), "work_part", ["BOREAL", "ACME", "ACME"])
    assert second == [first[1], first[0], first[0]]
    assert first[0] != first[1] and all(re.fullmatch(r"XV[0-9A-F]{8}", code) for code in first)


@pytest.mark.oracle("property")
def test_the_words_xerscope_writes_for_no_value_are_kept_and_several_values_are_coded_one_by_one():
    unnamed = [NO_VALUE, PROJECT_LEVEL]
    assert _values_of(Anonymizer(), "work_part", unnamed) == unnamed
    anonymizer = Anonymizer()
    one, other = _values_of(anonymizer, "code_value", ["CIV", "ELEC"])
    assert _values_of(anonymizer, "code_value", ["CIV + ELEC", None, ""]) == [f"{one} + {other}", "", ""]


def _with_names(*wbs_codes: str, task_name: str = "Pour raft") -> str:
    """A file with one activity C100 and a WBS node of each of ``wbs_codes``."""
    wbs = [
        {"wbs_id": str(11 + i), "proj_id": "1", "parent_wbs_id": "10", "wbs_short_name": code, "wbs_name": "x"}
        for i, code in enumerate(wbs_codes)
    ]
    return xer_text([todo("C100", task_name=task_name)], wbs=[*ROOT_WBS, *wbs])


@pytest.mark.oracle("property")
@pytest.mark.parametrize("name", ["Complete", "Task", "In progress", "Not started"])
def test_an_activity_named_as_a_word_of_p6_does_not_refuse_the_table_that_writes_it(name):
    anonymizer = Anonymizer.from_raws([parse_text(_with_names(task_name=name), source="w.xer")])
    table = pd.DataFrame({"task_code": ["C100"] * 3, "status": ["Complete", "In progress", "Not started"],
                          "type": ["Task dependent"] * 3})  # fmt: skip
    written = anonymizer.frame(table)
    assert written[["status", "type"]].equals(table[["status", "type"]])


@pytest.mark.oracle("property")
def test_the_name_of_an_activity_is_still_refused_outside_the_column_of_p6_s_words():
    anonymizer = Anonymizer.from_raws([parse_text(_with_names(task_name="Complete"), source="w.xer")])
    with pytest.raises(LeakError):
        anonymizer.frame(pd.DataFrame({"reason": ["Complete"]}))
    anonymizer = Anonymizer.from_raws([parse_text(_with_names(task_name="Pour raft"), source="w.xer")])
    with pytest.raises(LeakError):  # not a word of P6: searched as any cell
        anonymizer.frame(pd.DataFrame({"status": ["Pour raft"]}))


@pytest.mark.oracle("property")
@pytest.mark.parametrize("code", ["Act", "WBS", "Cal", "Not", "Project", "ANO", "Man"])
def test_a_wbs_code_spelt_inside_the_anonymiser_s_own_words_refuses_nothing(code):
    """ "Activity XA…", "WBS XW…", "Calendar 8", "Not started" and the header are not text of the file."""
    text = _with_names(code).replace("23.12\t2026-03-02", "23.12\t2026-03-02\tProject\tu\tu\tdb\tProject Management")
    raw = parse_text(text, source="w.xer")
    anonymizer = Anonymizer.from_raws([raw])
    assert anonymizer.xer(raw)
    table = pd.DataFrame({"task_code": ["C100"], "task_name": ["Pour raft"], "status": ["Not started"]})
    assert anonymizer.frame(table)["task_name"].iloc[0].startswith("Activity XA")


@pytest.mark.oracle("property")
def test_a_wbs_code_in_a_sentence_of_the_rules_is_still_refused():
    anonymizer = Anonymizer.from_raws([parse_text(_with_names("Act"), source="w.xer")])
    with pytest.raises(LeakError):
        anonymizer.frame(pd.DataFrame({"reason": ["Act is late"]}))


@pytest.fixture(scope="module")
def typed_against() -> Anonymizer:
    tasks = [todo("CIV-20"), todo("710120"), todo("120", task_name="Design"),
             todo("X9", task_name="Pump house Zebulon")]  # fmt: skip
    return Anonymizer.from_raws([parse_text(xer_text(tasks), source="w.xer")])


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("CIV-20 is late.", ["CIV-20"]),
        ("civ-20 is late.", ["civ-20"]),  # another case
        ("710120 is late.", ["710120"]),  # an ID of digits
        ("1710120 h", []),  # digits inside a longer number
        ("Delay of 120 h", ["120"]),  # an ID equal to a quantity: refused, and named
        ("In 2026, two weeks lost", []),
        ("The PUMP house zebulon is late.", ["PUMP house zebulon"]),  # several words
        ("the design is late", []),  # a value of one word is compared exactly, by leaks
    ],
)
def test_a_typed_text_is_read_whatever_the_case_of_an_id_or_of_a_name_of_several_words(typed_against, text, named):
    assert typed_against.names_in([text]) == [named]
    assert not typed_against.leaks(["the design is late"]) and typed_against.leaks(["Design is late"])


@pytest.mark.oracle("property")
def test_the_names_of_several_typed_texts_are_given_text_by_text(typed_against):
    """One call reads them all: the list of names of the files is built once."""
    texts = ["civ-20 is late.", "All is well.", "710120 then civ-20"]
    assert typed_against.names_in(texts) == [["civ-20"], [], ["710120", "civ-20"]]


@pytest.mark.oracle("property")
def test_a_p6_code_in_another_case_is_copied_and_the_copy_computes_the_same():
    """The reader takes "tt_task" and "cs_mso" for P6's codes: a copy without them would compute other dates.
    A word that is no code of P6, in the same column, is still emptied."""
    dated = {"cstr_date": "2026-04-01 08:00"}
    text = _file([todo("A", task_type="tt_task", cstr_type="cs_mso", **dated), todo("B", cstr_type="cs_client")])
    raw = parse_text(text, source="t.xer")
    _, (copy,) = anonymised([raw])
    original = build_snapshot(raw).activities
    assert copy.activities["task_type"].tolist() == original["task_type"].tolist()
    assert copy.activities["cstr_type"].tolist() == ["CS_MSO", ""]


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    "code, origin, extra",
    [
        ("710120", "TASK.task_code", {}),
        ("4100", "PROJWBS.wbs_short_name", {}),
        ("900", "RSRC.rsrc_short_name", {"rsrc_id": "R1", "rsrc_name": "Crane"}),
    ],
)
def test_a_code_without_a_letter_in_an_unlisted_column_is_refused(code, origin, extra):
    """ADR-0015: every output is searched for every original code; here a cell that is exactly one."""
    task = todo(code if origin == "TASK.task_code" else "A1")
    wbs = [*ROOT_WBS, {"wbs_id": "2", "parent_wbs_id": "10", "wbs_short_name": "4100", "wbs_name": "Area"}]
    resources = [{**extra, "rsrc_short_name": "900"}] if extra else []
    raw = parse_text(_file([task], wbs=wbs, resources=resources), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    with pytest.raises(LeakError, match=origin):
        anonymizer.zip_frames({"t": pd.DataFrame({"unlisted": [code]})})


@pytest.mark.oracle("property")
def test_a_number_that_is_no_code_cell_refuses_no_table():
    """A database key, a count held as a number and a code inside a text are not taken for the Activity ID."""
    anonymizer = Anonymizer.from_raws([parse_text(_file([todo("710120"), todo("12")]), source="x.xer")])
    table = pd.DataFrame({"clndr_id": ["710120"], "rows": [710120], "note": ["12"], "hours": ["7101200"]})
    assert anonymizer.zip_frames({"t": table})
    assert not anonymizer.frame(pd.DataFrame({"count": ["710120"]})).empty


@pytest.mark.oracle("property")
def test_a_numeric_code_equal_to_an_option_or_a_quantity_refuses_no_table():
    """A setting or a quantity written as text holds no code, though it reads as one."""
    wbs = [*ROOT_WBS, {"wbs_id": "2", "parent_wbs_id": "10", "wbs_short_name": "100", "wbs_name": "Area"}]
    raw = parse_text(_file([todo("A1", wbs_id="2")], wbs=wbs, project={"critical_drtn_hr_cnt": "100"}), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    options = diagnostic.options_table(build_snapshot(raw))
    assert "100" in options["raw"].tolist()
    quantities = pd.DataFrame({"ev_etc_user_value": ["100"], "day_lengths_from_periods": ["100"]})
    assert anonymizer.zip_frames({"01_options": options, "t": quantities})


@pytest.mark.oracle("property")
def test_the_power_bi_columns_keep_what_tells_rows_apart():
    """ADR-0015: P6 enumerations kept, resource and WBS level 1 renamed as in the XER copy."""
    wbs = [*ROOT_WBS, {"wbs_id": "11", "parent_wbs_id": "10", "wbs_short_name": "STR", "wbs_name": "Structure"}]
    resources = [{"rsrc_id": "R1", "rsrc_short_name": "CRANE", "rsrc_name": "Tower crane"}]
    raw = parse_text(_file([todo("A1", wbs_id="11")], wbs=wbs, resources=resources), source="x.xer")
    anonymizer = Anonymizer.from_raws([raw])
    table = pd.DataFrame(
        {
            "wbs_l1": ["STR · Structure", ""],
            "wbs_code": ["STR", ""],
            "rsrc_short_name": ["CRANE", ""],
            "ev_compute_type": ["EC_Cmp_pct", "Crane hire"],
        }
    )
    out = anonymizer.frame(table)
    assert out["wbs_l1"].tolist() == [out["wbs_code"].iloc[0], ""] and out["wbs_l1"].iloc[0].startswith("XW")
    assert out["rsrc_short_name"].iloc[0] == anonymizer.code("R", "CRANE")
    assert out["ev_compute_type"].tolist() == ["EC_Cmp_pct", ""]


@pytest.mark.oracle("property")
def test_the_ev_codes_an_anonymised_table_keeps_are_those_read():
    assert set(EV_COMPUTE_TYPES) == set(EV_TECHNIQUES)
