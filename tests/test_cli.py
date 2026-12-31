"""Every CLI command, run in-process on the demo series and on a P6 reference file."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import asklex
import pandas as pd
import pytest
from xerkit import ROOT_WBS, done, snap, todo, xer_text

from xerscope import cli
from xerscope.analysis import builtin_standards, compare_counts, query
from xerscope.analysis.updates.progress import committed
from xerscope.app.debug.diagnostic import p6_export_header


def stops(*argv) -> bool:
    """True when the command stops on its input with exit code 2 (cli.INPUT_ERROR)."""
    with pytest.raises(SystemExit) as stop:
        cli.main(list(argv))
    return stop.value.code == cli.INPUT_ERROR


def run(capsys, *argv) -> str:
    assert cli.main([str(a) for a in argv]) == 0
    return capsys.readouterr().out


def test_info(capsys, sample_dir):
    out = run(capsys, "info", sample_dir)
    assert "PRJ-ALPHA_2026-08-31.xer" in out and "forecast_finish" in out


@pytest.mark.parametrize("std", list(builtin_standards()))
def test_check_every_standard(capsys, sample_dir, tmp_path, std):
    dest = tmp_path / "out.csv"
    out = run(capsys, "check", sample_dir, "--standard", std, "--planned-baseline", "--out", dest)
    df = pd.read_csv(dest, keep_default_na=False)  # "n/a" is a status, not a missing value
    assert len(df) == len(builtin_standards()[std].metrics) * 8  # every metric on every week
    assert set(df["status"]) <= {"pass", "fail", "info", "n/a"}  # no rule raised
    assert "baseline planned dates" in out


def test_check_flagged_and_expect(capsys, sample_dir, tmp_path):
    """--flagged writes the items behind each count; --expect compares counts typed from a P6
    Check Schedule summary and fails the command on a difference."""
    first = sorted(sample_dir.glob("*.xer"))[0]
    dest = tmp_path / "out.csv"
    run(capsys, "check", first, "--standard", "P6", "--flagged", tmp_path / "flagged", "--out", dest)
    df = pd.read_csv(dest, keep_default_na=False)
    listed = {p.stem.rsplit("_", 1)[1] for p in (tmp_path / "flagged").glob("*.csv")}
    assert listed == {r.id for r in df.itertuples() if r.found not in ("", "<NA>", "0")}
    row = df[df["id"] == "P6-01"].iloc[0]
    good = tmp_path / "expect.csv"
    good.write_text(f"id,found,total\nP6-01,{row['found']},{row['total']}\n")
    assert "all counts match" in run(capsys, "check", first, "--standard", "P6", "--expect", good)
    bad = tmp_path / "wrong.csv"
    bad.write_text(f"id,found,total\nP6-01,{int(row['found']) + 1},{row['total']}\n")
    assert cli.main(["check", str(first), "--standard", "P6", "--expect", str(bad)]) == 1
    assert "1 difference(s)" in capsys.readouterr().err
    # Same found, total one higher: the total alone is a difference.
    total_off = tmp_path / "wrong_total.csv"
    total_off.write_text(f"id,found,total\nP6-01,{row['found']},{int(row['total']) + 1}\n")
    assert cli.main(["check", str(first), "--standard", "P6", "--expect", str(total_off)]) == 1
    assert "1 difference(s)" in capsys.readouterr().err


@pytest.mark.oracle("property")
def test_compare_counts_leaves_untyped_lines_out():
    got = pd.DataFrame(
        {"id": ["A", "B", "C", "E"], "check": ["a", "b", "c", "e"], "found": [1, 2, None, 4], "total": [9, 9, None, 9]}
    )
    got[["found", "total"]] = got[["found", "total"]].astype("Int64")
    typed = pd.DataFrame({"id": ["A", "B", "C", "D", "E"], "found": [1, 3, None, 0, 4], "total": [9, 9, None, 5, 10]})
    r = compare_counts(got, typed)
    assert list(r["id"]) == ["A", "B", "D", "E"]  # C: nothing typed, not part of the report
    # B: found differs; D: no such check; E: same found (4 = 4), total differs (10 vs 9)
    assert list(r["match"]) == [True, False, False, False]


def test_check_with_baseline_file(capsys, sample_dir):
    first = sorted(sample_dir.glob("*.xer"))[0]
    out = run(capsys, "check", sample_dir, "--standard", "P6", "--baseline", first)
    assert f"baseline BL 2026-08-31 · {first.name}" in out


def test_check_reads_the_p6_project_baseline_of_each_file(capsys, tmp_path):
    """a.xer holds its P6 Project Baseline, b.xer none. By hand (file_projects.two_projects): A1 and A2
    forecast 03-13 against a baseline finish 03-06, 2 late of 2 (P6-12); 0 of the 2 baseline activities
    complete (P6-13). Without the option P6-12 / P6-13 are n/a; b.xer falls back on --planned-baseline."""
    from file_projects import two_projects

    (tmp_path / "a.xer").write_text(two_projects(data_date="2026-03-02 08:00"))
    (tmp_path / "b.xer").write_text(two_projects(pointer="", data_date="2026-03-09 08:00", with_baseline=False))
    dest = tmp_path / "out.csv"

    def rows():
        frame = pd.read_csv(dest, keep_default_na=False)
        frame = frame[frame["id"].isin(["P6-12", "P6-13"])].set_index(["file", "id"])
        return {key: (row.status, row.found, row.total) for key, row in frame.iterrows()}

    run(capsys, "check", tmp_path, "--standard", "P6", "--out", dest)
    assert {status for status, _, _ in rows().values()} == {"n/a"}
    out = run(capsys, "check", tmp_path, "--standard", "P6", "--baseline-in-file", "--planned-baseline", "--out", dest)
    assert "a.xer · data date 2026-03-02 · baseline BL (P6 Project Baseline in a.xer)" in out
    assert "b.xer · data date 2026-03-09 · baseline planned dates (target_*) of" in out
    got = rows()
    assert got[("a.xer", "P6-12")][1:] == (2, 2) and got[("a.xer", "P6-13")][1:] == (0, 2)


def test_check_baseline_in_file_refuses_two_files_of_one_name(capsys, tmp_path):
    for folder in ("w1", "w2"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.xer").write_text(xer_text([todo("A1")]))
    assert stops("check", str(tmp_path / "w1"), str(tmp_path / "w2"), "--baseline-in-file")
    assert "distinct file names" in capsys.readouterr().err


def test_check_rejects_unknown_standard(capsys, sample_dir):
    assert stops("check", str(sample_dir), "--standard", "nope")
    assert "unknown standard" in capsys.readouterr().err


def test_standards_list_rules_and_template(capsys, tmp_path):
    assert "P6-14" in run(capsys, "standards")
    assert "missing_logic" in run(capsys, "standards", "--rules")
    dest = tmp_path / "mine.toml"
    run(capsys, "standards", "--template", dest)
    assert "[standard]" in dest.read_text(encoding="utf-8")
    assert "[standard]" in run(capsys, "standards", "--template")


def test_recalc_reproduces_p6_and_writes_csv(capsys, tmp_path, require_reference):
    path = require_reference("p6viewer/TERMINAL BUILDING-AIRPORT.xer")
    dest = tmp_path / "recalc.csv"
    out = run(capsys, "recalc", path, "--out", dest)
    assert "66 / 66      identical" in out and "248 / 248 stored dates identical" in out
    assert len(pd.read_csv(dest)) == 66


@pytest.mark.oracle("property")
def test_recalc_report_prints_the_differences_by_shape_only_when_asked(capsys, tmp_path):
    """One activity stored on 2020-01-01 while the data date is 2026-03-02. Three stored values are
    compared (early start, early finish, total float); by hand the two dates cannot be reproduced and the
    float is, so 2 of 3 are wrong: 67 %, in the one shape of the activity (not started, no links)."""
    path = tmp_path / "stale.xer"
    path.write_text(xer_text([todo("A", early_start_date="2020-01-01 08:00", early_end_date="2020-01-01 17:00")]))
    header = "differences by activity shape (status \u00b7 type \u00b7 constraint \u00b7 links \u00b7 option):"
    assert header in run(capsys, "recalc", path, "--report")
    shape = "not started \u00b7 task dependent \u00b7 pred none \u00b7 succ none"
    row = f"{shape}       3      2   67% early_end_date, early_start_date       A"
    assert row in run(capsys, "recalc", path, "--report")
    assert "differences by activity shape" not in run(capsys, "recalc", path)


@pytest.mark.oracle("property")
def test_recalc_of_a_folder_writes_one_csv_per_file(capsys, tmp_path):
    """A folder given alone holds two files: each gets its own CSV, named after it, as with two paths.
    Counting the arguments instead of the files wrote both to the one path, the second over the first."""
    folder = tmp_path / "updates"
    folder.mkdir()
    (folder / "a.xer").write_text(xer_text([todo("A")]))
    (folder / "b.xer").write_text(xer_text([todo("B"), todo("C")]))
    dest = tmp_path / "recalc.csv"
    run(capsys, "recalc", folder, "--out", dest)
    assert not dest.exists()
    rows = {name: len(pd.read_csv(tmp_path / f"{name}_recalc.csv")) for name in ("a", "b")}
    assert rows == {"a": 1, "b": 2}


def test_recalc_and_check_survive_a_file_without_data_date(capsys, tmp_path):
    path = tmp_path / "nodate.xer"
    path.write_text(xer_text([todo("A")], project={"last_recalc_date": "", "plan_start_date": ""}))
    assert "recalculated finish" in run(capsys, "recalc", path)
    assert "P6 Check Schedule" in run(capsys, "check", path)


def test_changelog(capsys, sample_dir, tmp_path):
    a, b = sorted(sample_dir.glob("*.xer"))[:2]
    dest = tmp_path / "log.csv"
    out = run(capsys, "changelog", a, b, "--out", dest)
    assert "category" in out and len(pd.read_csv(dest)) > 0


def test_export_csv(capsys, sample_dir, tmp_path):
    out = run(capsys, "export", sample_dir, "--out", tmp_path / "bi", "--format", "csv")
    assert "fact_activity" in out
    assert (tmp_path / "bi" / "dim_snapshot.csv").is_file()


def test_sample(capsys, tmp_path):
    out = run(capsys, "sample", "--out", tmp_path / "demo", "--weeks", 2)
    assert len(list((tmp_path / "demo").glob("*.xer"))) == 2 and ".xer" in out


def test_app_stays_on_localhost_and_uses_the_packaged_theme(monkeypatch, sample_dir):
    seen = {}

    def fake_call(cmd, env, cwd):
        seen.update(cmd=cmd, env=env, cwd=cwd)
        return 0

    monkeypatch.setattr(cli.subprocess, "call", fake_call)
    assert cli.main(["app", "--data", str(sample_dir)]) == 0
    cmd = seen["cmd"]
    assert cmd[cmd.index("--server.address") + 1] == "localhost"
    assert (seen["cwd"] / ".streamlit" / "config.toml").is_file()
    assert seen["env"]["XERSCOPE_DATA"] == str(sample_dir.resolve())


THIS_COMPUTER = "localhost 127.0.0.1 ::1"


@pytest.mark.oracle("standard")
@pytest.mark.parametrize(
    ("host", "set_by_the_user", "handed_to_streamlit"),
    [
        ("localhost", None, THIS_COMPUTER),
        ("127.0.0.1", None, THIS_COMPUTER),
        ("::1", None, THIS_COMPUTER),
        ("0.0.0.0", None, None),  # the names a network reaches the app by are not known here
        ("localhost", "planning.example", "planning.example"),
        ("127.0.0.1", "planning.example", "planning.example"),
        ("::1", "planning.example", "planning.example"),
        ("0.0.0.0", "planning.example", "planning.example"),
    ],
)
def test_app_on_this_computer_names_the_hosts_it_answers_to(monkeypatch, host, set_by_the_user, handed_to_streamlit):
    """Decision table, --host by a list already set. OWASP ASVS 5.0.0 4.4.2: the Origin of the WebSocket handshake is
    checked against a list; Streamlit's `server.allowedHosts` is that list, empty (any host) by default."""
    monkeypatch.delenv("STREAMLIT_SERVER_ALLOWED_HOSTS", raising=False)
    if set_by_the_user:
        monkeypatch.setenv("STREAMLIT_SERVER_ALLOWED_HOSTS", set_by_the_user)
    seen = {}
    monkeypatch.setattr(cli.subprocess, "call", lambda command, env, cwd: seen.update(env))
    cli.main(["app", "--host", host])
    assert seen.get("STREAMLIT_SERVER_ALLOWED_HOSTS") == handed_to_streamlit


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("statuses", "fail_on", "exit_code"),
    [
        (["pass", "error"], "error", 1),  # an error is what --fail-on error stops on
        (["pass", "error"], "fail", 1),  # --fail-on fail also stops on an error: the rule did not run
        (["pass", "fail"], "error", 0),  # a failed check is not an error
        (["pass", "fail"], "fail", 1),
        (["error", "fail"], "none", 0),  # none never stops the command
    ],
)
def test_check_exit_code_names_the_statuses_that_stop_it(capsys, statuses, fail_on, exit_code):
    """cli.FAIL_ON: none stops on nothing, fail on fail and error, error on error only."""
    assert cli._check_exit_code(pd.DataFrame({"status": statuses}), None, fail_on) == exit_code
    assert ("result(s) with status" in capsys.readouterr().err) == bool(exit_code)


@pytest.mark.oracle("property")
def test_check_expect_of_several_files_needs_a_file_column(capsys, sample_dir, tmp_path):
    """Two files checked, one count line without a file: ambiguous, so the command stops (exit 2).
    With a file column each line is compared with its own file, and one wrong count is one difference."""
    first, second = sorted(sample_dir.glob("*.xer"))[:2]
    dest = tmp_path / "out.csv"
    run(capsys, "check", first, second, "--standard", "P6", "--out", dest)
    frame = pd.read_csv(dest, keep_default_na=False)
    frame = frame[frame["id"] == "P6-01"].set_index("file")
    counts = {name: (frame.loc[name, "found"], frame.loc[name, "total"]) for name in (first.name, second.name)}
    assert counts[first.name] != counts[second.name]  # so a merge on id alone could not match both
    no_file = tmp_path / "no_file.csv"
    no_file.write_text(f"id,found,total\nP6-01,{counts[first.name][0]},{counts[first.name][1]}\n")
    assert stops("check", str(first), str(second), "--standard", "P6", "--expect", str(no_file))
    assert "add a 'file' column, 2 files were checked" in capsys.readouterr().err

    def expect_file(second_found: int) -> str:
        path = tmp_path / f"expect_{second_found}.csv"
        path.write_text(
            "file,id,found,total\n"
            f"{first.name},P6-01,{counts[first.name][0]},{counts[first.name][1]}\n"
            f"{second.name},P6-01,{second_found},{counts[second.name][1]}\n"
        )
        return str(path)

    right = expect_file(int(counts[second.name][0]))
    assert "all counts match" in run(capsys, "check", first, second, "--standard", "P6", "--expect", right)
    wrong = expect_file(int(counts[second.name][0]) + 1)
    assert cli.main(["check", str(first), str(second), "--standard", "P6", "--expect", wrong]) == 1
    assert "1 difference(s)" in capsys.readouterr().err


def test_check_exit_code_follows_fail_on(capsys, sample_dir):
    assert cli.main(["check", str(sample_dir), "--standard", "P6"]) == 0  # reports only, by default
    assert cli.main(["check", str(sample_dir), "--standard", "P6", "--fail-on", "fail"]) == 1  # the demo misses some
    assert cli.main(["check", str(sample_dir), "--standard", "P6", "--fail-on", "error"]) == 0  # every rule ran
    capsys.readouterr()


def test_paths_with_nothing_to_read_stop_with_a_message(capsys, tmp_path):
    assert stops("check", str(tmp_path))
    assert "no .xer file" in capsys.readouterr().err
    assert stops("info", str(tmp_path / "missing.xer"))
    assert "no such file" in capsys.readouterr().err


@pytest.mark.oracle("property")
def test_lexicon_names_a_column_that_gives_no_words_and_counts_the_column_groups(capsys, tmp_path):
    (tmp_path / "v.toml").write_text(
        '[[group]]\ncolumn = "PROJWBS.wbs_name"\nwords = ["slab", "slabs"]\n'
        '[[group]]\ncolumn = "PROJWBS.wbsname"\nwords = ["slab", "slabs"]\n',
        encoding="utf-8",
    )
    assert cli.main(["lexicon", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "error: v.toml: group #2 names a column that gives no words" in out
    assert "1 group(s) read within one column" in out


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        ("empty file", "not an XER file"),
        ("cut short", "no %E end line"),
        ("task_id twice", "table TASK has duplicate task_id"),
    ],
)
@pytest.mark.parametrize("command", ["info", "check", "recalc", "export"])
def test_an_unusable_file_stops_with_one_line_and_exit_2(capsys, tmp_path, command, damage, message):
    """An unusable .xer printed a Python traceback and exited 1, the code --fail-on and --expect
    use for a finding: a script could not tell a bad file from a schedule that misses the
    standard. Now: one line on stderr naming the file, exit 2."""
    text = xer_text([todo("A1"), todo("A2")])
    if damage == "empty file":
        text = ""
    elif damage == "cut short":
        text = text[: text.index("%E")]
    else:
        text = text.replace("%R\t2\t1\t", "%R\t1\t1\t", 1)
    folder = tmp_path / "exports"
    folder.mkdir()
    (folder / "bad.xer").write_text(text)
    # export reads a folder of weekly files; the others take the file itself
    target = [str(folder), "--out", str(tmp_path / "bi")] if command == "export" else [str(folder / "bad.xer")]
    assert stops(command, *target)
    err = capsys.readouterr().err
    assert err.startswith("xerscope: bad.xer: ") and message in err and "Traceback" not in err


def test_a_missing_baseline_file_stops_with_exit_2(capsys, sample_dir, tmp_path):
    assert stops("check", str(sample_dir), "--baseline", str(tmp_path / "absent.xer"))
    assert "absent.xer" in capsys.readouterr().err


def test_same_data_date_twice_stops_with_the_files(capsys, sample_dir, tmp_path):
    first = sorted(sample_dir.glob("*.xer"))[0]
    folder = tmp_path / "exports"
    folder.mkdir()
    for name in (first.name, "zz-copy.xer"):
        (folder / name).write_bytes(first.read_bytes())
    assert stops("export", str(folder), "--out", str(tmp_path / "bi"))
    assert re.search(f"several files per status date.*{first.name}, zz-copy.xer", capsys.readouterr().err)


def test_pv_compare_writes_the_five_tables_from_the_disk(capsys, tmp_path):
    """Block 10 without the app: the update, a baseline file and a P6 Activities CSV on the disk.
    Fixture of tests/test_pv_p6.py: xerscope PV 76 h (A 40, E 12, F 16, G 8), P6 PV 103 h over its six
    rows; H is in the update but not in the baseline, D in neither file."""
    from test_pv_p6 import BASELINE, UPDATE, WED

    (tmp_path / "bl.xer").write_text(xer_text(BASELINE))
    (tmp_path / "w.xer").write_text(xer_text(UPDATE, data_date=WED))
    headers = (
        "Activity ID,Planned Value Labor Units,Earned Value Labor Units,Schedule % Complete,BL Project Labor Units"
    )
    rows = [
        "A,50,62.5,40%,125", "C,16,0,40%,40", "D,8,0,20%,40", "F,16,0,40%,40", "G,8,0,40%,20", "H,5,0,40%,10",
    ]  # fmt: skip
    (tmp_path / "p6.csv").write_text("\n".join([headers, *rows]) + "\n")
    out = tmp_path / "cmp"
    text = run(
        capsys, "pv-compare", tmp_path / "w.xer", "--baseline", tmp_path / "bl.xer", "--p6", tmp_path / "p6.csv",
        "--out", out, "--p6-total", "110",
    )  # fmt: skip
    assert "activities in gap" in text and "P6 total - export rows" in text
    names = sorted(p.name for p in out.iterdir())
    assert names == [
        "10_pv_p6_activities_in_gap.csv", "10_pv_p6_by_calendar.csv", "10_pv_p6_by_schedule_pct.csv",
        "10_pv_p6_gap_causes.csv", "10_pv_p6_totals.csv",
    ]  # fmt: skip
    totals = pd.read_csv(out / "10_pv_p6_totals.csv").set_index("group")
    assert totals.loc["all", ["pv_xerscope_hr", "pv_p6_hr"]].tolist() == [76.0, 103.0]
    assert totals.loc["P6 total - export rows", "pv_p6_hr"] == 7.0
    in_gap = pd.read_csv(out / "10_pv_p6_activities_in_gap.csv")
    assert "A" in set(in_gap["task_code"]) and "F" not in set(in_gap["task_code"])


def test_pv_compare_names_the_missing_column_and_accepts_a_mapping(capsys, tmp_path):
    from test_pv_p6 import BASELINE, UPDATE, WED

    (tmp_path / "bl.xer").write_text(xer_text(BASELINE))
    (tmp_path / "w.xer").write_text(xer_text(UPDATE, data_date=WED))
    (tmp_path / "p6.csv").write_text("Activity ID,PV,Earned Value Labor Units,Schedule % Complete\nA,50,62.5,40%\n")
    assert stops(
        "pv-compare", str(tmp_path / "w.xer"), "--baseline", str(tmp_path / "bl.xer"),
        "--p6", str(tmp_path / "p6.csv"),
    )  # fmt: skip
    assert "pv_hr" in capsys.readouterr().err
    text = run(
        capsys, "pv-compare", tmp_path / "w.xer", "--planned-baseline", "--p6", tmp_path / "p6.csv",
        "--column", "pv_hr=PV", "--out", tmp_path / "cmp",
    )  # fmt: skip
    assert "activities in gap" in text


def test_lexicon_command(capsys, tmp_path):
    out = run(capsys, "lexicon")
    assert out.strip() == "0 group(s), 0 word(s)"  # no lexicon ships with the package
    asklex.write(tmp_path)
    out = run(capsys, "lexicon", str(tmp_path))
    assert "meca, mecanique, mechanical" in out and "group(s)" in out
    out = run(capsys, "lexicon", str(tmp_path), "--word", "Mécanique")
    assert out.startswith("mecanique: ") and "mechanical" in out
    (tmp_path / "bad.toml").write_text("[[group]\n", encoding="utf-8")
    assert cli.main(["lexicon", str(tmp_path)]) == 1
    assert "error: bad.toml" in capsys.readouterr().out


def _without_table(text: str, name: str) -> str:
    """An XER text less one table (its %T, %F and %R lines)."""
    lines, kept, skipping = text.split("\n"), [], False
    for line in lines:
        if line.startswith("%T\t"):
            skipping = line == f"%T\t{name}"
        elif not line.startswith(("%F", "%R")):
            skipping = False
        if not skipping:
            kept.append(line)
    return "\n".join(kept)


def test_lexicon_build_skips_each_refused_export_and_names_it_in_the_report_only(capsys, tmp_path, monkeypatch):
    """Each export is checked before the generation: read without error, TASK and PROJWBS
    present, a project to select, at most LEXICON_MAX_BYTES. A refused one is skipped, the others
    are read; report.txt names it with a fixed reason, never its text nor an exception's
    message; the output counts it, never names it (the file name is often the project's)."""
    good = xer_text([todo("A1", task_name="Fondation pile"), todo("A2", task_name="Fondations")], wbs=ROOT_WBS)
    source = tmp_path / "xer"
    source.mkdir()
    (source / "a.xer").write_text(good, newline="\n")
    (source / "b-secretname.xer").write_text("qwfpsecret, not an export", newline="\n")
    (source / "c.xer").write_text(_without_table(good, "TASK"), newline="\n")
    (source / "d.xer").write_text(_without_table(good, "PROJWBS"), newline="\n")
    (source / "e.xer").write_text(_without_table(good, "PROJECT"), newline="\n")
    (source / "f.xer").write_text(good.removesuffix("%E\n"), newline="\n")
    monkeypatch.setattr(cli, "LEXICON_MAX_BYTES", len(good.encode()) + 10, raising=False)
    (source / "g.xer").write_text(good + " " * 20, newline="\n")
    (tmp_path / "generated").mkdir()
    out = run(capsys, "lexicon", "build", source, "--out", tmp_path)
    assert "TASK.task_name: 1 group(s), 1 new" in out and "6 file(s) skipped" in out
    assert "1 group(s) from 1 file(s) written" in out
    assert not re.search(r"[a-g](-secretname)?\.xer|secret", out)
    report = (tmp_path / "generated" / "report.txt").read_text(encoding="utf-8")
    assert report.split("skipped (not read):\n", 1)[1].splitlines()[:6] == [
        "b-secretname.xer: unreadable",
        "c.xer: missing table TASK",
        "d.xer: missing table PROJWBS",
        "e.xer: no project",
        "f.xer: incomplete",
        "g.xer: too large",
    ]
    assert "qwfpsecret" not in report and "TASK.task_name: fondation, fondations" in report


def _lexicon_source(tmp_path):
    """Three exports whose groups and pairs to review each join words of two files."""
    names = [
        ["Fondation pile", "Instalation pompe", "Gybsum partition"],
        ["Fondations radier", "Mec. support", "Screed floor"],
        ["Installation pompe", "Mechanical test", "Screen wall", "Gypsum board", "Screeds L2"],
    ]
    source = tmp_path / "xer"
    source.mkdir()
    for number, file_names in enumerate(names):
        tasks = [todo(f"A{number}{i}", task_name=name) for i, name in enumerate(file_names)]
        (source / f"{number}.xer").write_text(xer_text(tasks, wbs=ROOT_WBS))
    (tmp_path / "generated").mkdir()
    return source


def test_lexicon_build_holds_one_export_in_memory_at_a_time(capsys, tmp_path, monkeypatch):
    """A parsed 40 MB export holds about 0.75 GB (docs/deploy.md §7): the build keeps each
    export's words only, so no snapshot outlives the next export read (lexicon-init's 2 GB cap)."""
    import weakref

    source, read, alive = _lexicon_source(tmp_path), cli._lexicon_export, []
    refs: list[weakref.ref] = []

    def tracked(path):
        alive.append(sum(ref() is not None for ref in refs))  # snapshots still held, before this read
        snapshot = read(path)
        refs.append(weakref.ref(snapshot))
        return snapshot

    monkeypatch.setattr(cli, "_lexicon_export", tracked)
    run(capsys, "lexicon", "build", source, "--out", tmp_path)
    assert alive == [0, 0, 0]


def test_lexicon_build_writes_the_groups_and_pairs_of_every_export_together(capsys, tmp_path):
    """Read one export at a time, the build writes what the files give read together: groups and
    pairs to review that join words of two files."""
    source = _lexicon_source(tmp_path)
    snapshots = [cli._lexicon_export(path) for path in sorted(source.glob("*.xer"))]
    groups, near = query.variants(snapshots), query.near_spellings_from(query.terms(snapshots))
    assert groups == {"TASK.task_name": [["fondation", "fondations"], ["mec", "mechanical"], ["screed", "screeds"]]}
    assert near == {"TASK.task_name": [("gybsum", "gypsum"), ("instalation", "installation"), ("screed", "screen")]}
    run(capsys, "lexicon", "build", source, "--out", tmp_path)
    generated = tmp_path / "generated"
    assert (generated / "variants.toml").read_text(encoding="utf-8") == query.variants_toml(groups)
    report = (generated / "report.txt").read_text(encoding="utf-8")
    to_review = report.split("to review (one letter apart, not used):\n", 1)[1].splitlines()
    assert to_review == [f"TASK.task_name: {a}, {b}" for a, b in near["TASK.task_name"]]
    assert "3 file(s) read, 0 skipped" in report


def test_lexicon_build_with_no_valid_export_leaves_generated_as_it_was(capsys, tmp_path):
    """No export passes the check (or none at all): generated/ is left untouched, the exit code
    is 1 and the output names no file."""
    source = tmp_path / "xer"
    source.mkdir()
    (tmp_path / "generated").mkdir()
    before = {"variants.toml": "# kept\n", "report.txt": "kept\n"}
    for name, text in before.items():
        (tmp_path / "generated" / name).write_text(text, encoding="utf-8")
    for files in ({}, {"b-secretname.xer": "qwfpsecret"}):
        for name, text in files.items():
            (source / name).write_text(text)
        assert cli.main(["lexicon", "build", str(source), "--out", str(tmp_path)]) == 1
        out = capsys.readouterr().out
        assert "no valid XER file" in out and "generated/ left as it is" in out
        assert "secret" not in out and ".xer" not in out
        assert {p.name: p.read_text(encoding="utf-8") for p in (tmp_path / "generated").iterdir()} == before


def test_lexicon_build_rewrites_generated_only(capsys, sample_dir, tmp_path):
    """`lexicon build SOURCE --out ROOT`: ROOT/generated/variants.toml and report.txt, each
    replaced whole (temporary file, then rename) and 0600; nothing else is written; the output
    prints counts, never a word."""
    import stat

    for folder in ("generated", "curated"):
        (tmp_path / folder).mkdir()
    out = run(capsys, "lexicon", "build", sample_dir, "--out", tmp_path)
    assert "group(s) from 8 file(s) written, 0 new" in out
    generated = tmp_path / "generated"
    written = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert written == ["generated/report.txt", "generated/variants.toml"]
    owner_only = 0o666 if sys.platform == "win32" else 0o600  # Windows reports read-only or not, no owner mode
    assert all(stat.S_IMODE(p.stat().st_mode) == owner_only for p in generated.iterdir())
    assert (generated / "variants.toml").read_text(encoding="utf-8").startswith("# Variants generated from the files")
    assert "new since the last run" in (generated / "report.txt").read_text(encoding="utf-8")
    assert cli.main(["lexicon", "build", str(sample_dir)]) == 2  # --out required


def test_lexicon_build_reports_the_groups_new_since_the_last_run(capsys, tmp_path):
    source = tmp_path / "xer"
    source.mkdir()
    (source / "a.xer").write_text(
        xer_text([todo("A1", task_name="Fondation pile"), todo("A2", task_name="Fondations")], wbs=ROOT_WBS)
    )
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "variants.toml").write_text("", encoding="utf-8")
    out = run(capsys, "lexicon", "build", source, "--out", tmp_path)
    assert "TASK.task_name: 1 group(s), 1 new" in out and "fondation" not in out
    report = (tmp_path / "generated" / "report.txt").read_text(encoding="utf-8")
    assert "TASK.task_name: fondation, fondations" in report
    out = run(capsys, "lexicon", "build", source, "--out", tmp_path)
    assert "TASK.task_name: 1 group(s), 0 new" in out


@pytest.mark.oracle("property")
def test_lexicon_refuses_a_folder_that_does_not_exist(capsys, tmp_path):
    assert stops("lexicon", str(tmp_path / "nosuch"))
    assert "nosuch: no such folder" in capsys.readouterr().err


@pytest.mark.oracle("property")
def test_report_refuses_an_unknown_layout_and_lists_the_known_ones(capsys, sample_dir):
    assert stops("report", str(sample_dir), "--layout", "nosuch")
    said = capsys.readouterr().err
    assert "unknown layout 'nosuch': use weekly, " in said and "monthly_delay or a .toml file" in said


@pytest.mark.oracle("property")
def test_dalux_refuses_a_file_that_does_not_exist(capsys, tmp_path):
    assert stops("dalux", str(tmp_path / "nofile.xlsx"))
    assert capsys.readouterr().err.endswith("nofile.xlsx: no such file\n")


@pytest.mark.oracle("property")
def test_report_says_that_a_layout_file_does_not_exist(capsys, sample_dir, tmp_path):
    assert stops("report", str(sample_dir), "--layout", str(tmp_path / "nofile.toml"))
    assert capsys.readouterr().err.endswith("nofile.toml: no such file\n")


@pytest.mark.oracle("property")
@pytest.mark.skipif(not Path("/dev/fd").is_dir(), reason="no /dev/fd: a pipe has no path on this system")
def test_report_reads_a_layout_given_through_a_pipe(capsys, sample_dir, tmp_path):
    """``--layout <(command)``: a path that is no regular file."""
    read_end, write_end = os.pipe()
    with os.fdopen(write_end, "w", encoding="utf-8") as pipe:
        pipe.write('[report]\ntitle = "Through a pipe"\n[[section]]\nkind = "attention"\n')
    out = tmp_path / "report.html"
    try:
        run(capsys, "report", sample_dir, "--layout", f"/dev/fd/{read_end}", "--out", out)
    finally:
        os.close(read_end)
    assert "Through a pipe" in out.read_text(encoding="utf-8")


@pytest.mark.oracle("property")
def test_dalux_says_that_a_folder_is_not_a_file(capsys, tmp_path):
    assert stops("dalux", str(tmp_path))
    assert capsys.readouterr().err.endswith(": is a folder, not a file\n")


@pytest.mark.oracle("property")
def test_crosscheck_without_its_extra_is_refused(capsys, sample_dir, monkeypatch):
    """Exit code 2 and one sentence: 1 means a finding."""
    monkeypatch.setitem(sys.modules, "jpype", None)  # the import then fails, as without the extra
    assert stops("crosscheck", str(sample_dir))
    assert capsys.readouterr().err == "xerscope: crosscheck needs the optional extra: uv sync --extra crosscheck\n"


@pytest.mark.oracle("property")
def test_check_help_names_every_built_in_standard(capsys):
    with pytest.raises(SystemExit):
        cli.main(["check", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    listed = said.split("--standard STANDARD ")[-1].split(" or the path to your .toml")[0]
    assert sorted(listed.split(", ")) == sorted(builtin_standards())


@pytest.mark.oracle("property")
def test_the_head_of_the_module_names_every_command():
    listed = re.search(r"\{(.*)\}", cli.__doc__)[1].split(",")
    assert listed == list(cli.COMMANDS)


@pytest.mark.oracle("standard")
def test_check_prints_a_value_on_the_side_of_its_status(capsys, tmp_path):
    """BEI (P6-13) of 21 activities finished out of 22 due: 0.9545, which passes > 0.95 and is not written 0.95."""
    due = dict(target_start_date="2026-02-02 08:00", target_end_date="2026-02-13 17:00")
    tasks = [done(f"D{i}", **due) for i in range(21)] + [todo("OPEN", **due)]
    (tmp_path / "a.xer").write_text(xer_text(tasks))
    out = run(capsys, "check", tmp_path / "a.xer", "--standard", "P6", "--planned-baseline")
    bei = next(line for line in out.splitlines() if line.split()[:1] == ["P6-13"])
    assert "0.955" in bei and "pass" in bei


# Activity A1's remaining duration is beyond any bound: the file is read with 0 and says so (ADR-0002,
# "the user must read the warnings").
REPAIRED = "read as 0"


def repaired_updates(folder: Path) -> list[str]:
    """Two updates of a repaired file in ``folder``; their paths."""
    folder.mkdir()
    paths = []
    for name, data_date in (("w0.xer", "2026-03-02 08:00"), ("w1.xer", "2026-03-09 08:00")):
        tasks = [todo("A1", remain_drtn_hr_cnt="2000000000"), todo("A2")]
        (folder / name).write_text(xer_text(tasks, data_date=data_date))
        paths.append(str(folder / name))
    return paths


@pytest.mark.oracle("property")
@pytest.mark.parametrize("command", ["info", "check", "recalc", "changelog", "export", "report"])
def test_every_command_that_computes_on_a_file_says_what_was_repaired(capsys, tmp_path, command):
    old, new = repaired_updates(tmp_path / "updates")
    folder = str(tmp_path / "updates")
    arguments = {
        "info": [folder],
        "check": [folder],
        "recalc": [old, new],
        "changelog": [old, new],
        "export": [folder, "--out", str(tmp_path / "bi"), "--format", "csv"],
        "report": [folder, "--out", str(tmp_path / "r.html")],
    }[command]
    assert cli.main([command, *arguments]) == 0
    said = capsys.readouterr().err.splitlines()
    for name in ("w0.xer", "w1.xer"):
        assert len([line for line in said if line.startswith(f"warning: {name}: ") and REPAIRED in line]) == 1


@pytest.mark.oracle("property")
def test_recalc_says_on_stderr_what_was_repaired_in_a_file_whose_name_holds_leveling(capsys, tmp_path):
    """The leveling line is told by its message: the file name in front of every line is not read."""
    path = tmp_path / "leveling.xer"
    path.write_text(xer_text([todo("A1", remain_drtn_hr_cnt="2000000000")]))
    assert cli.main(["recalc", str(path)]) == 0
    said = capsys.readouterr()
    assert "warning: leveling.xer: " in said.err and REPAIRED in said.err
    assert REPAIRED not in said.out


@pytest.mark.oracle("property")
def test_a_repaired_baseline_file_is_named_and_so_is_pv_compare_s_update(capsys, tmp_path):
    update, baseline = repaired_updates(tmp_path / "updates")
    export = tmp_path / "p6.csv"
    export.write_text("Activity ID,Planned Value Labor Units,Earned Value Labor Units,Schedule % Complete\n")
    export.write_text(export.read_text() + "A1,0,0,0%\n")
    command = ["pv-compare", update, "--baseline", baseline, "--p6", str(export), "--out", str(tmp_path / "cmp")]
    assert cli.main(command) == 0
    said = capsys.readouterr().err
    assert "warning: w0.xer: " in said and "warning: w1.xer: " in said
    assert cli.main(["check", update, "--baseline", baseline]) == 0
    assert "warning: w1.xer: " in capsys.readouterr().err


@pytest.mark.oracle("property")
def test_changelog_says_that_the_two_files_bear_two_project_codes(capsys, tmp_path):
    for name, code in (("old.xer", "OLD"), ("new.xer", "NEW")):
        (tmp_path / name).write_text(xer_text([todo("A1")], project={"proj_short_name": code}))
    run(capsys, "changelog", tmp_path / "old.xer", tmp_path / "new.xer")
    assert cli.main(["changelog", str(tmp_path / "old.xer"), str(tmp_path / "new.xer")]) == 0
    assert "warning: project code differs across snapshots" in capsys.readouterr().err


@pytest.mark.oracle("property")
def test_a_file_read_as_written_brings_no_warning(capsys, sample_dir):
    assert cli.main(["check", str(sample_dir)]) == 0
    assert "warning:" not in capsys.readouterr().err


LAYOUTS_OF_TWO_UPDATES = ("weekly", "management", "delay")
EVERY_LAYOUT = (*LAYOUTS_OF_TWO_UPDATES, "monthly", "monthly_short", "monthly_delay")


@pytest.mark.oracle("property")
@pytest.mark.parametrize("layout", LAYOUTS_OF_TWO_UPDATES)
def test_report_refuses_an_undated_file_whose_place_in_the_series_is_not_known(capsys, tmp_path, layout):
    """A file without a data date sorted last and was read as the latest update."""
    (tmp_path / "a.xer").write_text(xer_text([todo("A1")]))
    (tmp_path / "undated.xer").write_text(xer_text([todo("A1")], data_date=""))
    assert stops("report", str(tmp_path), "--layout", layout, "--out", str(tmp_path / "r.html"))
    said = capsys.readouterr().err.splitlines()[-1]
    assert said == "xerscope: undated.xer: no data date, so the latest update is not known"


@pytest.mark.oracle("property")
@pytest.mark.parametrize("layout", EVERY_LAYOUT)
def test_report_is_written_when_the_latest_update_holds_wbs_summaries_only(capsys, tmp_path, layout):
    (tmp_path / "a.xer").write_text(xer_text([todo("A1")]))
    (tmp_path / "b.xer").write_text(xer_text([todo("S1", task_type="TT_WBS")], data_date="2026-03-09 08:00"))
    out = tmp_path / "r.html"
    run(capsys, "report", tmp_path, "--layout", layout, "--out", out)
    assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


@pytest.mark.oracle("property")
@pytest.mark.filterwarnings("error")  # pandas announces that a fill it warns about here will raise
def test_a_commitment_of_a_task_that_left_an_update_without_activities_is_still_listed():
    """A1 (2 to 13 March) was to start and finish by W's status date; W holds a WBS summary only."""
    before = snap([todo("A1")])
    after = snap([todo("S1", task_type="TT_WBS")], data_date="2026-03-16 08:00")
    listed = committed(before, after)
    assert listed[["task_code", "commitment", "status_now"]].values.tolist() == [
        ["A1", "Finish", "deleted"],
        ["A1", "Start", "deleted"],
    ]
    assert not listed["kept"].any() and not listed["in_update"].any()


# Two files of two folders whose names differ at most by their suffix or their letter case write one
# output name: the user guide promises one CSV per file.
CLASHING = [("week.xer", "week.xer"), ("week.xer", "week.XER"), ("Week.xer", "week.xer")]


def two_files(tmp_path: Path, first: str, second: str) -> list[str]:
    paths = []
    for folder, name, data_date in (("w1", first, "2026-03-02 08:00"), ("w2", second, "2026-03-09 08:00")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text(xer_text([todo("A1")], data_date=data_date))
        paths.append(str(tmp_path / folder / name))
    return paths


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("first", "second"), CLASHING)
@pytest.mark.parametrize(("command", "option"), [("recalc", "--out"), ("check", "--flagged")])
def test_two_files_that_would_write_one_output_are_refused(capsys, tmp_path, command, option, first, second):
    paths = two_files(tmp_path, first, second)
    out = tmp_path / "out"
    out.mkdir()
    target = out / "r.csv" if command == "recalc" else out
    assert stops(command, *paths, option, str(target))
    said = capsys.readouterr().err
    assert said == f"xerscope: {option} needs distinct file names: {paths[0]} and {paths[1]}\n"
    assert not list(out.iterdir())


@pytest.mark.oracle("property")
def test_two_files_of_one_name_run_when_nothing_is_written_for_each(capsys, tmp_path):
    paths = two_files(tmp_path, "week.xer", "week.xer")
    run(capsys, "recalc", *paths)
    run(capsys, "check", *paths, "--out", tmp_path / "all.csv")
    # the same file twice writes the same thing twice
    run(capsys, "recalc", paths[0], paths[0], "--out", tmp_path / "r.csv")


def pv_export(tmp_path: Path, headers: str) -> list[str]:
    """``pv-compare`` of the update of tests/test_pv_p6.py against an export whose activity A shows 1 h under the
    first column after the Activity ID and 160 h under the second."""
    from test_pv_p6 import BASELINE, UPDATE, WED

    (tmp_path / "bl.xer").write_text(xer_text(BASELINE))
    (tmp_path / "w.xer").write_text(xer_text(UPDATE, data_date=WED))
    text = f"Activity ID,{headers},Earned Value Labor Units,Schedule % Complete\nA,1,160,0,0\n"
    (tmp_path / "p6.csv").write_text(text)
    return ["pv-compare", str(tmp_path / "w.xer"), "--baseline", str(tmp_path / "bl.xer"),
            "--p6", str(tmp_path / "p6.csv"), "--out", str(tmp_path / "cmp")]  # fmt: skip


@pytest.mark.oracle("property")
@pytest.mark.parametrize("default", ["Planned Value Labor Units", "Some column"])
@pytest.mark.parametrize("typed", ["PV real", "pv  REAL"])
def test_pv_compare_reads_the_column_named_whatever_its_case_and_spaces(capsys, tmp_path, default, typed):
    command = pv_export(tmp_path, f"{default},PV real")
    run(capsys, *command, "--column", f"pv_hr={typed}")
    totals = pd.read_csv(tmp_path / "cmp" / "10_pv_p6_totals.csv").set_index("group")
    assert totals.loc["all", "pv_p6_hr"] == 160.0


@pytest.mark.oracle("property")
@pytest.mark.parametrize("default", ["Planned Value Labor Units", "Some column"])
@pytest.mark.parametrize("item", ["pv_hr=PV reel", "bl_hr=My BLL"])
def test_pv_compare_refuses_a_column_the_export_does_not_hold(capsys, tmp_path, default, item):
    command = pv_export(tmp_path, f"{default},PV real")
    assert stops(*command, "--column", item)
    said = capsys.readouterr().err
    field, header = item.split("=")
    assert f'no column "{header}" for {field}; headers read: Activity ID, ' in said
    assert not (tmp_path / "cmp").exists()


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("option", "value", "refused"),
    [
        ("--tolerance", "-0.01", True),
        ("--tolerance", "0", False),
        ("--tolerance", "0.01", False),
        ("--tolerance", "nan", True),
        ("--tolerance", "inf", True),
        ("--tolerance", "ten", True),
        ("--p6-total", "nan", True),
        ("--p6-total", "inf", True),
        ("--p6-total", "-5", False),
        ("--p6-total", "0", False),
    ],
)
def test_pv_compare_takes_hours_that_can_be_compared(capsys, tmp_path, option, value, refused):
    command = [*pv_export(tmp_path, "Planned Value Labor Units,PV real"), f"{option}={value}"]
    if refused:
        assert stops(*command)
        assert f"argument {option}: " in capsys.readouterr().err
    else:
        run(capsys, *command)


@pytest.mark.oracle("property")
@pytest.mark.parametrize("typed", ["Activity ID", "activity id"])
def test_a_column_typed_exactly_is_read_when_another_differs_by_its_case_only(typed):
    export = pd.DataFrame(columns=["Activity ID", "activity id"])
    assert p6_export_header(export, typed) == typed
